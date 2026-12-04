# Design notes

## Which input needs an identity?

A notification can be delivered more than once. Two notifications for the same object version can even have different Pub/Sub message IDs. The business unit here is one site's file for one day. The storage generation identifies the particular revision being processed. The receipt key combines all three. The bucket is fixed and the parser limits the site and date syntax so two valid names cannot collide. [Input contract](../meter/batches.py)

Versioning keeps overwritten bytes available while a message is in flight. The storage fake's metadata includes a media URL that can point at the current file. The worker downloads through a fresh handle with both the notified generation and a matching-generation precondition. The replay test overwrites a file, removes the old receipt, republishes the old notification and checks the old watt-hour total. [Worker](../meter/worker.py) · [Replay test](../tests/integration/test_import.py)

## When can the worker acknowledge?

An existing receipt is enough. Otherwise the worker validates immutable bytes and attempts one Firestore create. If two workers see the document missing, one can commit first. A create conflict on an existing document is safe to acknowledge. A transient failure before the outcome is known gets a non-success HTTP response. A subsequent delivery checks the receipt again. The worker records permanent data errors in the same collection so invalid inputs can be inspected without repeated processing.

| Failure | Observable result |
| --- | --- |
| Negative reading, repeated meter ID or file over 64 KiB | A rejected receipt records the reason. The previous valid revision remains eligible for the report. |
| Notification arrives after a later upload | The worker reads exactly the generation in the event and records its original creation time. Arrival order has no effect on the report. |
| Firestore commits but the HTTP acknowledgement is lost | A redelivery sees the existing immutable receipt. Its update time and the report total stay the same. |
| Storage cannot serve the requested generation | The worker returns a failure. The report has no receipt for that version until a delivery succeeds. |
| Report process exits after staging its input | The Firestore ledger is intact. Running the report again can reuse the staged data and replace the reporting table. |

## Why a separate report?

Acknowledging a push requires one durable outcome in Firestore. It does not require a second commit to a warehouse. The report treats Firestore as its source, exports accepted receipts to a content-addressed object and waits for a BigQuery load job. The SQL includes one valid revision per site and day. A newer rejected file remains visible in Firestore without wiping a previous reading. [Reporting code](../meter/report.py) · [SQL](../meter/daily.sql)

Creation timestamps can tie. The generation tie-break is reproducible, but cannot recover a producer's intended sequence for simultaneous uploads. A real feed with a strict correction order should supply a source revision number. The current implementation also assumes one report writer. Two concurrent rebuilds with different input snapshots could finish in reverse order.

## What did the local run establish?

A real upload to the storage fake produced a Pub/Sub push, reached an HTTP listener on a nondefault port, committed a receipt to the Firestore emulator, and contributed to a load job and query in the BigQuery emulator. That exercises request formats, client libraries, storage preconditions and SQL on synthetic data. The private network has no route to a managed API. Cloud Run deployment, service identities, delivery guarantees under a regional outage, and BigQuery query plans or costs would require separate evidence.
