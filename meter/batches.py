"""The input contract for one site's daily meter readings."""

import json
import re
from dataclasses import dataclass
from datetime import date

BUCKET = "meter-readings-local"
MAX_BYTES = 65536
OBJECT = re.compile(
    r"incoming/([a-z][a-z0-9-]{0,39})/(\d{4}-\d{2}-\d{2})\.json", re.ASCII
)


@dataclass(frozen=True)
class Revision:
    name: str
    site: str
    day: str
    generation: int

    @property
    def key(self) -> str:
        return f"{self.site}_{self.day}_{self.generation}"


def revision_from_push(envelope: object) -> Revision | None:
    """Ignore unrelated notifications and malformed routing attributes."""
    if not isinstance(envelope, dict):
        return None
    message = envelope.get("message")
    attrs = message.get("attributes") if isinstance(message, dict) else None
    if not isinstance(attrs, dict):
        return None
    if attrs.get("eventType") != "OBJECT_FINALIZE" or attrs.get("bucketId") != BUCKET:
        return None
    name, generation = attrs.get("objectId"), attrs.get("objectGeneration")
    match = OBJECT.fullmatch(name) if isinstance(name, str) else None
    if (
        not match
        or not isinstance(generation, str)
        or not re.fullmatch(r"[1-9][0-9]{0,18}", generation)
    ):
        return None
    site, day = match.groups()
    try:
        date.fromisoformat(day)
    except ValueError:
        return None
    if int(generation) > 2**63 - 1:
        return None
    return Revision(name, site, day, int(generation))


class InvalidBatch(ValueError):
    """A permanent defect in this object generation."""


def summarize(raw: bytes) -> dict[str, int]:
    if len(raw) > MAX_BYTES:
        raise InvalidBatch("object exceeds 64 KiB")
    try:
        batch = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise InvalidBatch("invalid UTF-8 JSON") from exc
    if not isinstance(batch, dict) or set(batch) != {"meters"}:
        raise InvalidBatch("expected a meters array")
    meters = batch["meters"]
    if not isinstance(meters, list) or not 1 <= len(meters) <= 1000:
        raise InvalidBatch("expected between 1 and 1000 meters")
    seen = set()
    total = 0
    for row in meters:
        if not isinstance(row, dict) or set(row) != {"id", "watt_hours"}:
            raise InvalidBatch("expected id and watt_hours")
        meter_id, amount = row["id"], row["watt_hours"]
        if not isinstance(meter_id, str) or not re.fullmatch(
            r"[A-Za-z0-9-]{1,40}", meter_id
        ):
            raise InvalidBatch("invalid meter id")
        if meter_id in seen:
            raise InvalidBatch("duplicate meter id")
        if type(amount) is not int or not 0 <= amount <= 1_000_000_000:
            raise InvalidBatch("watt_hours must be an integer from 0 to 1000000000")
        seen.add(meter_id)
        total += amount
    return {"meters": len(seen), "watt_hours": total}
