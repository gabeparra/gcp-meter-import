"""Only the named services on the private Compose network are supported."""

import os

from google.auth.credentials import AnonymousCredentials
from google.cloud import bigquery, firestore, pubsub_v1, storage

PROJECT = "demo-meter-import"
TOPIC = f"projects/{PROJECT}/topics/finalized"
SUBSCRIPTION = f"projects/{PROJECT}/subscriptions/meter-import"
PUSH_URL = "http://worker:8087/events"
TABLE = f"{PROJECT}.usage.batch_revisions"


def require_emulators() -> None:
    # Pub/Sub and Firestore use these variables to select plaintext transports.
    # Refuse to construct their clients if a variable is absent or was redirected.
    if (
        os.environ.get("PUBSUB_EMULATOR_HOST") != "pubsub:8085"
        or os.environ.get("FIRESTORE_EMULATOR_HOST") != "firestore:8080"
    ):
        raise RuntimeError("run this command inside the lab Compose stack")


def receipts():
    require_emulators()
    return firestore.Client(
        project=PROJECT, credentials=AnonymousCredentials()
    ).collection("receipts")


def objects():
    require_emulators()
    return storage.Client(
        project=PROJECT,
        credentials=AnonymousCredentials(),
        client_options={"api_endpoint": "http://storage:4443"},
    )


def warehouse():
    require_emulators()
    return bigquery.Client(
        project=PROJECT,
        credentials=AnonymousCredentials(),
        client_options={"api_endpoint": "http://warehouse:9050"},
    )


def publisher():
    require_emulators()
    return pubsub_v1.PublisherClient(credentials=AnonymousCredentials())


def subscriber():
    require_emulators()
    return pubsub_v1.SubscriberClient(credentials=AnonymousCredentials())
