"""Seed the demo store with the Petstore connection.

Creates (under ../store by default):
    connections.json                 metadata row for conn_petstore
    secrets/conn_petstore.txt        the value `special-key`

Run:
    .\.venv\Scripts\python.exe credentials\seed.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from credentials.store import DEFAULT_BASE_DIR, FileCredentialStore  # noqa: E402

DEMO_CONNECTION_ID = "conn_petstore"
DEMO_USER_ID = "demo-user"
# Petstore's demo server accepts this placeholder; it is NOT a real secret.
DEMO_API_KEY = "special-key"


def main() -> int:
    store = FileCredentialStore(DEFAULT_BASE_DIR)
    secret_ref = store.write_secret(DEMO_CONNECTION_ID, DEMO_API_KEY)
    row = store.upsert_connection(
        DEMO_CONNECTION_ID,
        user_id=DEMO_USER_ID,
        provider="petstore",
        kind="api_key",
        status="active",
        secret_ref=secret_ref,
    )

    print(f"store      : {store.base_dir}")
    print(f"connection : {row['connection_id']} -> {row['provider']} ({row['status']})")
    print(f"user_id    : {row['user_id']}")
    print(f"secret_ref : {row['secret_ref']}  (value NOT printed)")
    print("SEED_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
