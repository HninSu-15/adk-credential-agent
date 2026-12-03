"""Step 3 tests: FileCredentialStore + LocalVaultCredentialService.

These are the guarantees the rest of the demo leans on:
  * load returns the stored key for the owning user
  * load returns None for an unknown connection, a wrong user, or a revoked row
  * save persists a key, and save(None) deletes it
  * the metadata file never contains the secret
  * logs never contain the secret
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import pytest
from fastapi.openapi.models import APIKey

from credentials.service import LocalVaultCredentialService
from credentials.store import FileCredentialStore
from google.adk.auth.auth_credential import AuthCredential, AuthCredentialTypes
from google.adk.auth.auth_tool import AuthConfig

DEMO_CONNECTION = "conn_petstore"
DEMO_USER = "demo-user"
DEMO_KEY = "special-key"


@dataclass
class FakeContext:
    """Stands in for ADK's CallbackContext: we only read `user_id`."""

    user_id: str


def make_auth_config(
    credential_key: str = DEMO_CONNECTION,
    exchanged: AuthCredential | None = None,
) -> AuthConfig:
    return AuthConfig(
        auth_scheme=APIKey(**{"in": "header"}, name="api_key"),
        exchanged_auth_credential=exchanged,
        credential_key=credential_key,
    )


@pytest.fixture()
def store(tmp_path) -> FileCredentialStore:
    store = FileCredentialStore(tmp_path / "store")
    secret_ref = store.write_secret(DEMO_CONNECTION, DEMO_KEY)
    store.upsert_connection(
        DEMO_CONNECTION,
        user_id=DEMO_USER,
        provider="petstore",
        secret_ref=secret_ref,
    )
    return store


@pytest.fixture()
def service(store) -> LocalVaultCredentialService:
    return LocalVaultCredentialService(store)


# --------------------------------------------------------------------- load


async def test_load_returns_the_stored_key(service):
    credential = await service.load_credential(
        make_auth_config(), FakeContext(DEMO_USER)
    )
    assert credential is not None
    assert credential.auth_type == AuthCredentialTypes.API_KEY
    assert credential.api_key == DEMO_KEY


async def test_load_unknown_connection_returns_none(service):
    result = await service.load_credential(
        make_auth_config("conn_does_not_exist"), FakeContext(DEMO_USER)
    )
    assert result is None


async def test_load_refuses_another_users_connection(service):
    """The ownership guard: the whole point of owning the store."""
    result = await service.load_credential(
        make_auth_config(), FakeContext("someone-else")
    )
    assert result is None


async def test_load_returns_none_when_connection_not_active(service, store):
    store.mark(DEMO_CONNECTION, "revoked")
    result = await service.load_credential(
        make_auth_config(), FakeContext(DEMO_USER)
    )
    assert result is None


async def test_load_returns_none_when_secret_file_is_missing(service, store):
    store.delete_secret(store.get_connection(DEMO_CONNECTION)["secret_ref"])
    result = await service.load_credential(
        make_auth_config(), FakeContext(DEMO_USER)
    )
    assert result is None


async def test_load_records_last_used_at(service, store):
    assert store.get_connection(DEMO_CONNECTION)["last_used_at"] is None
    await service.load_credential(make_auth_config(), FakeContext(DEMO_USER))
    assert store.get_connection(DEMO_CONNECTION)["last_used_at"] is not None


# --------------------------------------------------------------------- save


async def test_save_then_load_roundtrip(service, store):
    new_key = "a-fresh-api-key"
    credential = AuthCredential(
        auth_type=AuthCredentialTypes.API_KEY, api_key=new_key
    )
    await service.save_credential(
        make_auth_config(exchanged=credential), FakeContext(DEMO_USER)
    )

    reloaded = await service.load_credential(
        make_auth_config(), FakeContext(DEMO_USER)
    )
    assert reloaded is not None
    assert reloaded.api_key == new_key
    assert store.get_connection(DEMO_CONNECTION)["status"] == "active"


async def test_save_none_deletes_the_secret(service, store):
    await service.save_credential(
        make_auth_config(exchanged=None), FakeContext(DEMO_USER)
    )

    assert store.get_connection(DEMO_CONNECTION)["status"] == "revoked"
    assert (
        store.read_secret(store.get_connection(DEMO_CONNECTION)["secret_ref"])
        is None
    )
    assert await service.load_credential(
        make_auth_config(), FakeContext(DEMO_USER)
    ) is None


async def test_save_refuses_unknown_connection(service):
    with pytest.raises(PermissionError):
        await service.save_credential(
            make_auth_config("conn_nope", exchanged=None), FakeContext(DEMO_USER)
        )


async def test_save_refuses_another_users_connection(service):
    with pytest.raises(PermissionError):
        await service.save_credential(
            make_auth_config(exchanged=None), FakeContext("someone-else")
        )


# ------------------------------------------------------------ secret hygiene


async def test_metadata_file_never_contains_the_secret(service, store):
    await service.load_credential(make_auth_config(), FakeContext(DEMO_USER))
    raw = (store.base_dir / "connections.json").read_text(encoding="utf-8")
    assert DEMO_KEY not in raw
    assert json.loads(raw)[DEMO_CONNECTION]["secret_ref"].endswith(".txt")


async def test_logs_never_contain_the_secret(service, caplog):
    with caplog.at_level(logging.DEBUG, logger="credentials.service"):
        await service.load_credential(make_auth_config(), FakeContext(DEMO_USER))

    combined = "\n".join(record.getMessage() for record in caplog.records)
    assert DEMO_KEY not in combined
    assert "credential loaded" in combined


def test_store_repr_does_not_leak(store):
    assert DEMO_KEY not in repr(store)
