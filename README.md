# gcp-meter-import

What happens to a daily energy report when a site corrects its meter readings and yesterday's upload notification arrives again? This personal Google Cloud (GCP) lab keeps each revision and rebuilds the report from the most recent valid upload for each site and day.

**Emulator only. I have never deployed this lab to real GCP.** The demo uses synthetic readings, an invented project ID and anonymous clients. It needs no Google account, service account key or billing setup. The HTTP worker follows the Cloud Run listening-port convention and runs in a local container. [Cloud Run container contract](https://docs.cloud.google.com/run/docs/container-contract)

## Run it

On Linux with Make and either Docker Compose or rootless Podman with Compose, run:

```sh
make demo
```

The first run downloads the images and Python packages. The command starts an isolated stack, creates a versioned bucket, topic and push subscription, uploads four files, prints the receipts and queries BigQuery. It removes its containers and network on exit. The services communicate inside a private Compose network with no published ports. Set `RUNTIME=podman` to select Podman explicitly.

The two sites initially report 100 and 70 Wh. The first site corrects its reading to 110 Wh and then sends a negative value. The report keeps the valid correction:

```text
north accepted: 100
south accepted: 70
north accepted: 110
north rejected: watt_hours must be an integer from 0 to 1000000000
[
  {
    "day": "2026-09-01",
    "sites": 2,
    "meters": 2,
    "watt_hours": 180
  }
]
```

## From object to report

| Step | What runs locally |
| --- | --- |
| Upload | A site replaces `incoming/<site>/<YYYY-MM-DD>.json` in a versioned Cloud Storage bucket. Each file is a complete daily reading for that site. The storage fake emits an `OBJECT_FINALIZE` notification. |
| Deliver | Google's Pub/Sub emulator pushes the notification over HTTP to the worker. Gunicorn listens on the injected `PORT`, set to 8087 in Compose. |
| Validate and record | The worker reads the **notified generation** of the object. It totals integer watt-hours or records why it rejected the file. Firestore's create precondition gives each site, day and generation one receipt across duplicate deliveries. |
| Report | An explicit reporting command stages accepted receipts as newline-delimited JSON in the bucket. A BigQuery load job replaces the reporting table. A SQL window selects the last valid upload for each site and day before summing across sites. |

For example, `incoming/north/2026-09-01.json` could contain:

```json
{"meters":[{"id":"main","watt_hours":75},{"id":"annex","watt_hours":35}]}
```

A file can contain up to 1,000 distinct meters and occupy up to 64 KiB. A bad row rejects the whole revision. A duplicate notification of an accepted or rejected revision leaves the receipt untouched. If the worker cannot read the named generation or reach Firestore, the push fails and Pub/Sub can retry it. An unrelated event is acknowledged and ignored. [Notification attributes](https://docs.cloud.google.com/storage/docs/pubsub-notifications)

Object generations identify exact bytes. The SQL orders revisions by the creation timestamp on the stored version. For identical timestamps, it picks the larger generation as a deterministic tie-breaker. The report sums watt-hours for the day and counts the sites and meters that contributed. [Cloud Storage object metadata](https://docs.cloud.google.com/storage/docs/metadata)

## Verification

```sh
make test         # needs uv, Make and Compose
make unit         # only uv and Make
make integration  # only Make and Compose
```

The [CI workflow](.github/workflows/ci.yml) calls the same test and demo targets. The 37 unit cases cover notification routing, calendar dates, generation bounds, malformed batches, meter IDs, numeric bounds and emulator configuration. The 12 integration tests run against all four services. They upload and overwrite actual objects, wait for push delivery, race duplicate requests, replay an older generation and compare the BigQuery output across two rebuilds. An empty rebuild also has to clear yesterday's data. [Integration tests](tests/integration/test_import.py)

| Service | Implementation exercised |
| --- | --- |
| Pub/Sub and Firestore | Google Cloud CLI emulators, version 594.0.0. [Pub/Sub](https://docs.cloud.google.com/pubsub/docs/emulator) · [Firestore](https://docs.cloud.google.com/firestore/native/docs/emulator) |
| Cloud Storage | Versioned objects, media downloads, preconditions and finalize notifications using [fake-gcs-server](https://github.com/fsouza/fake-gcs-server) 1.56.1. |
| BigQuery | Cloud Storage load jobs and GoogleSQL queries using [bigquery-emulator](https://github.com/goccy/bigquery-emulator) 0.8.1. |

## Limits

The local HTTP test covers the Cloud Run port and request contract. Managed deployment, IAM, authenticated push, TLS, autoscaling, quotas, cost and production throughput are untested. The emulators keep their state in memory for one run. No private or customer data is included.

The report is a full rebuild for a small data set, run by one caller at a time. A site with only rejected uploads contributes no reading. An old generation that disappears before import needs operator attention. This lab has no dead-letter subscription or reconciliation sweep for a lost notification. More detail on those trade-offs is in the [interview notes](docs/INTERVIEW_NOTES.md).

MIT. [License](LICENSE)
