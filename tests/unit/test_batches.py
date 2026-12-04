import json

import pytest

from meter.batches import (
    BUCKET,
    MAX_BYTES,
    InvalidBatch,
    Revision,
    revision_from_push,
    summarize,
)
from meter.emulators import require_emulators

ATTRS = {
    "eventType": "OBJECT_FINALIZE",
    "bucketId": BUCKET,
    "objectId": "incoming/north-2/2024-02-29.json",
    "objectGeneration": "123",
}


def test_parse_versioned_notification():
    actual = revision_from_push(
        {"message": {"attributes": ATTRS, "messageId": "delivery-1"}}
    )
    assert actual == Revision(ATTRS["objectId"], "north-2", "2024-02-29", 123)
    assert actual.key == "north-2_2024-02-29_123"


@pytest.mark.parametrize(
    "envelope", [None, [], {}, {"message": "x"}, {"message": {"attributes": []}}]
)
def test_malformed_push_is_ignored(envelope):
    assert revision_from_push(envelope) is None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("eventType", "OBJECT_DELETE"),
        ("bucketId", "other"),
        ("objectId", None),
        ("objectId", "incoming/north/2023-02-29.json"),
        ("objectId", "archive/north/2024-02-29.json"),
        ("objectId", "incoming/a/b/2024-02-29.json"),
        ("objectGeneration", ""),
        ("objectGeneration", 123),
        ("objectGeneration", "-2"),
        ("objectGeneration", "0"),
        ("objectGeneration", str(2**63)),
    ],
)
def test_ignore_unusable_notification(name, value):
    assert (
        revision_from_push({"message": {"attributes": {**ATTRS, name: value}}}) is None
    )


def test_integer_sum_includes_zero():
    raw = b'{"meters":[{"id":"off","watt_hours":0},{"id":"main","watt_hours":1000000000}]}'
    assert summarize(raw) == {"meters": 2, "watt_hours": 1_000_000_000}


@pytest.mark.parametrize(
    "raw",
    [
        b"\xff",
        b"{",
        b"[]",
        b"{}",
        b'{"meters":[]}',
        b'{"meters":{}}',
        b" " * (MAX_BYTES + 1),
    ],
)
def test_invalid_file(raw):
    with pytest.raises(InvalidBatch):
        summarize(raw)


@pytest.mark.parametrize(
    "row",
    [
        None,
        {},
        {"id": "m"},
        {"id": "a", "watt_hours": True},
        {"id": "a", "watt_hours": 1.5},
        {"id": "a", "watt_hours": -1},
        {"id": "a", "watt_hours": 1000000001},
        {"id": "a/b", "watt_hours": 1},
    ],
)
def test_invalid_meter_rejects_whole_batch(row):
    with pytest.raises(InvalidBatch):
        summarize(
            json.dumps({"meters": [{"id": "ok", "watt_hours": 10}, row]}).encode()
        )


def test_duplicate_meter_is_rejected():
    with pytest.raises(InvalidBatch, match="duplicate meter"):
        summarize(b'{"meters":[{"id":"x","watt_hours":3},{"id":"x","watt_hours":8}]}')


def test_maximum_meter_count():
    rows = [{"id": str(i), "watt_hours": 1} for i in range(1000)]
    assert summarize(json.dumps({"meters": rows}).encode())["meters"] == 1000
    with pytest.raises(InvalidBatch, match="1000"):
        summarize(
            json.dumps({"meters": rows + [{"id": "extra", "watt_hours": 1}]}).encode()
        )


@pytest.mark.parametrize(
    ("key", "override"),
    [("PUBSUB_EMULATOR_HOST", None), ("FIRESTORE_EMULATOR_HOST", "unrelated:8080")],
)
def test_emulator_configuration_is_required(monkeypatch, key, override):
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", "firestore:8080")
    monkeypatch.setenv("PUBSUB_EMULATOR_HOST", "pubsub:8085")
    if override is None:
        monkeypatch.delenv(key)
    else:
        monkeypatch.setenv(key, override)
    with pytest.raises(RuntimeError, match="Compose"):
        require_emulators()
