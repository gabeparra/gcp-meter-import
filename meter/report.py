"""Rebuild the reporting table from immutable Firestore receipts, then query it."""

import hashlib
import json
from pathlib import Path

from google.api_core.exceptions import PreconditionFailed
from google.cloud import bigquery

from meter.batches import BUCKET
from meter.emulators import TABLE, objects, receipts, warehouse

SCHEMA = [
    bigquery.SchemaField(name, kind, mode="REQUIRED")
    for name, kind in (
        ("site", "STRING"),
        ("day", "DATE"),
        ("generation", "INT64"),
        ("created", "TIMESTAMP"),
        ("meters", "INT64"),
        ("watt_hours", "INT64"),
    )
]


def daily_report() -> list[dict]:
    rows = []
    for receipt in receipts().stream():
        data = receipt.to_dict()
        if data["status"] == "accepted":
            rows.append({field.name: data[field.name] for field in SCHEMA})
    payload = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
    export = "reports/" + hashlib.sha256(payload).hexdigest() + ".ndjson"
    blob = objects().bucket(BUCKET).blob(export)
    try:
        blob.upload_from_string(
            payload, content_type="application/x-ndjson", if_generation_match=0
        )
    except PreconditionFailed:
        # The same snapshot is already staged at this content-addressed name.
        pass
    client = warehouse()
    job = client.load_table_from_uri(
        f"gs://{BUCKET}/{export}",
        TABLE,
        job_config=bigquery.LoadJobConfig(
            schema=SCHEMA,
            source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        ),
    )
    job.result(timeout=30)
    sql = Path(__file__).with_name("daily.sql").read_text()
    return [dict(row) for row in client.query(sql).result(timeout=30)]
