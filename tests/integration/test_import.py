import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from meter.batches import BUCKET, MAX_BYTES, Revision
from meter.cli import setup, upload, wait_for_receipt
from meter.emulators import (
    PUSH_URL,
    SUBSCRIPTION,
    TABLE,
    TOPIC,
    objects,
    publisher,
    receipts,
    subscriber,
    warehouse,
)
from meter.report import daily_report

DAY = "2026-09-01"


@pytest.fixture(autouse=True)
def clear_lab_receipts():
    # The test command owns an ephemeral Compose network and one ledger.
    for receipt in receipts().stream():
        receipt.reference.delete()


def readings(amount):
    return json.dumps({"meters": [{"id": "main", "watt_hours": amount}]}).encode()


def attrs(revision):
    return {
        "bucketId": BUCKET,
        "eventType": "OBJECT_FINALIZE",
        "objectId": revision.name,
        "objectGeneration": str(revision.generation),
    }


def push(attributes):
    envelope = json.dumps({"message": {"attributes": attributes}}).encode()
    req = Request(PUSH_URL, data=envelope, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=15) as response:
            return response.status
    except HTTPError as exc:
        return exc.code


def test_setup_can_run_twice():
    setup()
    assert objects().get_bucket(BUCKET).versioning_enabled
    with subscriber() as sub:
        config = sub.get_subscription(subscription=SUBSCRIPTION)
    assert config.topic == TOPIC
    assert config.push_config.push_endpoint == PUSH_URL


def test_storage_finalize_reaches_worker_without_a_manual_publish():
    r = upload("west", DAY, readings(27))
    record = wait_for_receipt(r)
    version = objects().bucket(BUCKET).get_blob(r.name, generation=r.generation)
    assert record == {
        "created": version.time_created.isoformat(),
        "site": "west",
        "day": DAY,
        "generation": r.generation,
        "meters": 1,
        "watt_hours": 27,
        "status": "accepted",
    }


def test_duplicate_pushes_share_one_firestore_create():
    r = upload("east", DAY, readings(22))
    wait_for_receipt(r)
    ref = receipts().document(r.key)
    ref.delete()
    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(push, [attrs(r)] * 6))
    # Firestore can abort a contending writer. Pub/Sub retries its 503 response.
    assert 204 in statuses and set(statuses) <= {204, 503}
    for status in statuses:
        if status == 503:
            assert push(attrs(r)) == 204
    before = ref.get()
    assert push(attrs(r)) == 204
    assert ref.get().update_time == before.update_time
    assert [doc.id for doc in receipts().stream()] == [r.key]


def test_replayed_pubsub_event_reads_its_original_generation():
    old = upload("south", DAY, readings(10))
    new = upload("south", DAY, readings(21))
    wait_for_receipt(old)
    wait_for_receipt(new)
    receipts().document(old.key).delete()
    pub = publisher()
    try:
        pub.publish(TOPIC, b"", **attrs(old)).result(timeout=10)
    finally:
        pub.stop()
    assert wait_for_receipt(old)["watt_hours"] == 10
    assert wait_for_receipt(new)["watt_hours"] == 21


def test_bad_batch_is_recorded_and_acknowledged():
    r = upload("reject", DAY, readings(-5))
    record = wait_for_receipt(r)
    assert record["status"] == "rejected" and "integer" in record["reason"]
    assert push(attrs(r)) == 204


def test_large_object_is_rejected():
    r = upload("large", DAY, readings(7) + b" " * MAX_BYTES)
    assert wait_for_receipt(r)["reason"] == "object exceeds 64 KiB"


def test_missing_generation_is_retryable():
    r = Revision(f"incoming/missing/{DAY}.json", "missing", DAY, 1)
    assert push(attrs(r)) == 503
    assert not receipts().document(r.key).get().exists


def test_unrelated_event_does_not_write_to_firestore():
    r = Revision(f"incoming/ignored/{DAY}.json", "ignored", DAY, 1)
    assert push({**attrs(r), "eventType": "OBJECT_DELETE"}) == 204
    assert list(receipts().stream()) == []


def test_report_replaces_snapshot_and_keeps_latest_valid_revision():
    for site, day, amount in [
        ("north", DAY, 75),
        ("north", DAY, 80),
        ("south", DAY, 20),
        ("north", DAY, -7),
        ("north", "2026-09-02", 12),
    ]:
        wait_for_receipt(upload(site, day, readings(amount)))
    expected = [
        {"day": date(2026, 9, 1), "sites": 2, "meters": 2, "watt_hours": 100},
        {"day": date(2026, 9, 2), "sites": 1, "meters": 1, "watt_hours": 12},
    ]
    assert daily_report() == expected
    assert daily_report() == expected
    (count,) = warehouse().query(f"SELECT COUNT(*) AS n FROM `{TABLE}`").result()
    assert count.n == 4


def test_empty_ledger_replaces_previous_report():
    r = upload("removed", DAY, readings(8))
    wait_for_receipt(r)
    assert daily_report()[0]["watt_hours"] == 8
    receipts().document(r.key).delete()
    assert daily_report() == []


def test_empty_file_is_recorded_as_invalid_json():
    r = upload("empty", DAY, b"")
    assert wait_for_receipt(r)["reason"] == "invalid UTF-8 JSON"


def test_generation_identifies_bytes_but_creation_time_orders_corrections():
    for generation, timestamp, total in [
        (55, "2026-09-02T09:00:00Z", 100),
        (12, "2026-09-02T10:00:00Z", 120),
    ]:
        receipts().document(f"reverse_{DAY}_{generation}").create(
            {
                "site": "reverse",
                "day": DAY,
                "generation": generation,
                "created": timestamp,
                "status": "accepted",
                "meters": 1,
                "watt_hours": total,
            }
        )
    assert daily_report() == [
        {"day": date(2026, 9, 1), "sites": 1, "meters": 1, "watt_hours": 120}
    ]
