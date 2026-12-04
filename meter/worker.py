from flask import Flask, request
from google.api_core.exceptions import AlreadyExists, GoogleAPICallError

from meter.batches import (
    BUCKET,
    MAX_BYTES,
    InvalidBatch,
    Revision,
    revision_from_push,
    summarize,
)
from meter.emulators import objects, receipts


def import_revision(revision: Revision, bucket, ledger) -> None:
    record = ledger.document(revision.key)
    if record.get(timeout=5).exists:
        return
    # A notification can arrive after a correction. Read the notified generation.
    metadata = bucket.blob(revision.name, generation=revision.generation)
    metadata.reload(timeout=5, retry=None)
    fields = {
        "site": revision.site,
        "day": revision.day,
        "generation": revision.generation,
        "created": metadata.time_created.isoformat(),
    }
    try:
        if metadata.size > MAX_BYTES:
            raise InvalidBatch("object exceeds 64 KiB")
        # The storage fake returns an unversioned mediaLink in its metadata.
        # A fresh handle builds the download URL with the requested generation.
        raw = bucket.blob(
            revision.name, generation=revision.generation
        ).download_as_bytes(
            raw_download=True,
            if_generation_match=revision.generation,
            timeout=5,
            retry=None,
        )
        fields.update(status="accepted", **summarize(raw))
    except InvalidBatch as exc:
        fields.update(status="rejected", reason=str(exc))
    try:
        record.create(fields, timeout=5)
    except AlreadyExists:
        # Another delivery of this immutable generation won the race.
        pass


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 128 * 1024
    bucket = objects().bucket(BUCKET)
    ledger = receipts()

    @app.get("/healthz")
    def health():
        return {"status": "up"}

    @app.post("/events")
    def on_push():
        revision = revision_from_push(request.get_json(silent=True))
        if revision is not None:
            try:
                import_revision(revision, bucket, ledger)
            except GoogleAPICallError as exc:
                app.logger.warning("retry %s: %s", revision.key, exc)
                return "", 503
        return "", 204

    return app
