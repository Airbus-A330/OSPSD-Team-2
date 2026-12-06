"""Operator command to link a user's own S3-compatible bucket to Kickoff Handoff."""

import argparse
import base64
import json
import os
from collections.abc import Mapping
from urllib.parse import urlsplit

from app.database import configured_database, production_database, transaction
from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.storage_composition import S3_FIELDS


def bucket_connection(settings: Mapping[str, str]) -> ProviderConnection:
    """Collect only the five Team 6 settings from a trusted operator's environment."""
    values = {name: settings.get(name, "").strip() for name in S3_FIELDS}
    if not all(values.values()):
        raise ValueError("Supply all five S3 settings for this user's bucket.")
    endpoint = urlsplit(values["S3_ENDPOINT"])
    if (
        endpoint.scheme != "https"
        or not endpoint.hostname
        or endpoint.username
        or endpoint.password
        or endpoint.query
        or endpoint.fragment
    ):
        raise ValueError("The storage endpoint must be an HTTPS service URL.")
    values["STORAGE_BACKEND"] = "s3"
    return ProviderConnection(
        values["S3_BUCKET"], "", None, json.dumps(values).encode()
    )


def main() -> None:
    """Link or unlink a bucket using the owner's current non-secret connection-set ID."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "connection_set", help="Current connection-set ID of the verified bucket owner"
    )
    parser.add_argument(
        "--unlink",
        action="store_true",
        help="Remove this user's stored Team 6 credentials",
    )
    args = parser.parse_args()
    database = configured_database(
        "PROVIDER_CONNECTION_DATABASE", production_database()
    )
    if not database or not os.getenv("PROVIDER_ENCRYPTION_KEY"):
        parser.error("Use the API service's database and provider encryption key.")
    store = ProviderConnectionStore(
        database,
        base64.b64decode(
            os.environ["PROVIDER_ENCRYPTION_KEY"], altchars=b"-_", validate=True
        ),
    )
    with transaction(database) as db:
        row = db.execute(
            "SELECT owner FROM connection_sets WHERE set_id=$1", (args.connection_set,)
        ).fetchone()
    if row is None:
        parser.error("Unknown or outdated connection-set ID.")
    if args.unlink:
        store.disconnect(row[0], "storage_team6")
    else:
        try:
            grant = bucket_connection(os.environ)
        except ValueError as exc:
            parser.error(str(exc))
        store.connect(row[0], "storage_team6", grant)


if __name__ == "__main__":
    main()
