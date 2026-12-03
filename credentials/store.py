"""Tiny file-backed credential store ("fake vault") for the demo.

Layout mirrors what a real deployment does (DB row + secret manager), so the
swap to production later is a one-class change:

    store/
    +-- connections.json            metadata: connection_id -> user, provider,
    |                               status, secret_ref  (NEVER the secret)
    +-- secrets/
        +-- conn_petstore.txt       the secret value itself (one line)

Production mapping:
    connections.json  ->  `connections` DB table
    secrets/*.txt     ->  Vault / KMS / Secret Manager / encrypted column

The metadata file is safe to log or dump; the secret files are git-ignored.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_BASE_DIR = Path(__file__).resolve().parents[1] / "store"


def _utcnow() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


class FileCredentialStore:
    """Reads/writes connection metadata and secret values on disk."""

    def __init__(self, base_dir: Path | str = DEFAULT_BASE_DIR) -> None:
        self.base_dir = Path(base_dir)
        self.connections_path = self.base_dir / "connections.json"
        self.secrets_dir = self.base_dir / "secrets"
        self.secrets_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ meta
    def _read_all(self) -> dict:
        if not self.connections_path.exists():
            return {}
        raw = self.connections_path.read_text(encoding="utf-8").strip()
        return json.loads(raw) if raw else {}

    def _write_all(self, data: dict) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.connections_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        os.replace(tmp, self.connections_path)

    def get_connection(self, connection_id: str) -> dict | None:
        """Return the metadata row for a connection id, or None."""
        return self._read_all().get(connection_id)

    def list_connections(self) -> dict:
        return self._read_all()

    def upsert_connection(
        self,
        connection_id: str,
        *,
        user_id: str,
        provider: str,
        kind: str = "api_key",
        status: str = "active",
        secret_ref: str | None = None,
    ) -> dict:
        """Create or update a connection row. Never stores the secret itself."""
        data = self._read_all()
        existing = data.get(connection_id, {})
        row = {
            "connection_id": connection_id,
            "user_id": user_id,
            "provider": provider,
            "kind": kind,
            "status": status,
            "secret_ref": secret_ref or existing.get("secret_ref"),
            "created_at": existing.get("created_at", _utcnow()),
            "last_used_at": existing.get("last_used_at"),
            "last_error": existing.get("last_error"),
        }
        data[connection_id] = row
        self._write_all(data)
        return row

    def mark(self, connection_id: str, status: str, error: str | None = None) -> None:
        data = self._read_all()
        if connection_id not in data:
            return
        data[connection_id]["status"] = status
        data[connection_id]["last_error"] = error
        self._write_all(data)

    def touch(self, connection_id: str) -> None:
        data = self._read_all()
        if connection_id not in data:
            return
        data[connection_id]["last_used_at"] = _utcnow()
        self._write_all(data)

    # --------------------------------------------------------------- secrets
    def _resolve(self, secret_ref: str) -> Path:
        """Resolve a secret_ref, refusing anything outside the store directory."""
        path = (self.base_dir / secret_ref).resolve()
        if not str(path).startswith(str(self.base_dir.resolve())):
            raise ValueError(f"secret_ref escapes the store directory: {secret_ref}")
        return path

    def read_secret(self, secret_ref: str | None) -> str | None:
        if not secret_ref:
            return None
        path = self._resolve(secret_ref)
        if not path.exists():
            return None
        value = path.read_text(encoding="utf-8").strip()
        return value or None

    def write_secret(self, connection_id: str, value: str) -> str:
        """Write a secret atomically and return the secret_ref to store in metadata."""
        self.secrets_dir.mkdir(parents=True, exist_ok=True)
        path = self.secrets_dir / f"{connection_id}.txt"
        tmp = path.with_suffix(".txt.tmp")
        tmp.write_text(value.strip() + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return str(path.relative_to(self.base_dir)).replace("\\", "/")

    def delete_secret(self, secret_ref: str | None) -> None:
        if not secret_ref:
            return
        path = self._resolve(secret_ref)
        if path.exists():
            path.unlink()

    # ------------------------------------------------------------- redaction
    def __repr__(self) -> str:  # never leak secret values through repr
        return f"FileCredentialStore(base_dir={self.base_dir!s})"
