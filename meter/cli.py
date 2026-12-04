"""Create the local resources and run a small reproducible import."""

import argparse
import json
import time

from google.api_core.exceptions import AlreadyExists, Conflict

from meter.batches import BUCKET, Revision
from meter.emulators import (
    PUSH_URL,
    SUBSCRIPTION,
    TOPIC,
    objects,
    publisher,
    receipts,
    subscriber,
)
from meter.report import daily_report


def setup() -> None:
    with subscriber() as sub:
        pub = publisher()
        try:
            pub.create_topic(name=TOPIC)
        except AlreadyExists:
            pass
        finally:
            pub.stop()
        try:
            sub.create_subscription(
                request={
                    "name": SUBSCRIPTION,
                    "topic": TOPIC,
                    "push_config": {"push_endpoint": PUSH_URL},
                    "ack_deadline_seconds": 10,
                }
            )
        except AlreadyExists:
            pass
    bucket = objects().bucket(BUCKET)
    try:
        bucket.create()
    except Conflict:
        pass
    bucket.versioning_enabled = True
    bucket.patch()


def upload(site: str, day: str, raw: bytes) -> Revision:
    name = f"incoming/{site}/{day}.json"
    blob = objects().bucket(BUCKET).blob(name)
    blob.upload_from_string(raw, content_type="application/json")
    return Revision(name, site, day, int(blob.generation))


def wait_for_receipt(revision: Revision) -> dict:
    deadline = time.monotonic() + 30
    ref = receipts().document(revision.key)
    while time.monotonic() < deadline:
        result = ref.get(timeout=3).to_dict()
        if result is not None:
            return result
        time.sleep(0.2)
    raise TimeoutError(f"no receipt for {revision.key} after 30 seconds")


def demo() -> None:
    day = "2026-09-01"
    revisions = [
        upload("north", day, b'{"meters":[{"id":"A","watt_hours":100}]}'),
        upload("south", day, b'{"meters":[{"id":"B","watt_hours":70}]}'),
        upload("north", day, b'{"meters":[{"id":"A","watt_hours":110}]}'),
        upload("north", day, b'{"meters":[{"id":"A","watt_hours":-1}]}'),
    ]
    for revision in revisions:
        record = wait_for_receipt(revision)
        print(
            f"{revision.site} {record['status']}: {record.get('reason', record.get('watt_hours'))}"
        )
    print(json.dumps(daily_report(), default=str, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("setup", "demo", "report"))
    command = parser.parse_args().command
    if command == "setup":
        setup()
    elif command == "demo":
        demo()
    else:
        print(json.dumps(daily_report(), default=str, indent=2))
