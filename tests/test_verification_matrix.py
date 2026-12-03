"""Step 7: the acceptance matrix, as reproducible checks.

Rows that need a live public Petstore are covered elsewhere (the wire-level 200
is proved against a local stub in test_petstore_live_local.py) because
petstore3.swagger.io answers 403 to this network for every header set. These
rows are all decidable without that server:

    4  deleted secret        -> bridge refuses, tool never receives a credential
    5  another user          -> refused *before* the audit write (last_used_at stays null)
    6  restart               -> a fresh store/service instance still authorizes
    6b restart (sessions)    -> a reopened SQLite session service keeps state
    7  log/source scan       -> the key literal is absent from the runtime path
"""

from __future__ import annotations

from pathlib import Path

import pytest

from credentials.service import LocalVaultCredentialService
from credentials.store import FileCredentialStore
from google.adk.auth.auth_credential import AuthCredential, AuthCredentialTypes
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from tools.petstore import CONNECTION_ID, vault_auth

ROOT = Path(__file__).resolve().parents[1]

DEMO_USER = "demo-user"
DEMO_KEY = "special-key"


class FakeTool:
    """Only the two attributes vault_auth touches."""

    def __init__(self) -> None:
        self.credential_key = CONNECTION_ID
        self.auth_credential: AuthCredential | None = None

    def configure_auth_credential(self, credential: AuthCredential) -> None:
        self.auth_credential = credential


class FakeToolContext:
    """Delegates load_credential to the real service, like ADK's Context does."""

    def __init__(self, service: LocalVaultCredentialService, user_id: str) -> None:
        self._service = service
        self.user_id = user_id

    async def load_credential(self, auth_config):
        return await self._service.load_credential(auth_config, self)


@pytest.fixture()
def store(tmp_path) -> FileCredentialStore:
    store = FileCredentialStore(tmp_path / "store")
    secret_ref = store.write_secret(CONNECTION_ID, DEMO_KEY)
    store.upsert_connection(
        CONNECTION_ID, user_id=DEMO_USER, provider="petstore", secret_ref=secret_ref
    )
    return store


# --------------------------------------------------------- row 4: no secret


async def test_deleted_secret_refuses_before_the_tool_runs(store):
    service = LocalVaultCredentialService(store)
    store.delete_secret(store.get_connection(CONNECTION_ID)["secret_ref"])

    tool = FakeTool()
    result = await vault_auth(tool, {}, FakeToolContext(service, DEMO_USER))

    assert isinstance(result, dict) and "error" in result
    assert tool.auth_credential is None  # nothing was handed to the tool


# ------------------------------------------------------ row 5: another user


async def test_another_user_is_refused_before_the_audit_write(store):
    service = LocalVaultCredentialService(store)

    tool = FakeTool()
    result = await vault_auth(tool, {}, FakeToolContext(service, "someone-else"))

    assert isinstance(result, dict) and "error" in result
    assert tool.auth_credential is None
    # The ownership guard returns before touch(), so the audit trail stays clean.
    assert store.get_connection(CONNECTION_ID)["last_used_at"] is None


# ------------------------------------------------------------ row 6: restart


async def test_credentials_survive_a_restart(store):
    """A brand-new store + service (as after a process restart) still authorizes."""
    restarted_store = FileCredentialStore(store.base_dir)
    restarted_service = LocalVaultCredentialService(restarted_store)

    tool = FakeTool()
    assert await vault_auth(tool, {}, FakeToolContext(restarted_service, DEMO_USER)) is None
    assert tool.auth_credential is not None
    assert tool.auth_credential.auth_type == AuthCredentialTypes.API_KEY
    assert tool.auth_credential.api_key == DEMO_KEY


async def test_sessions_survive_a_restart(tmp_path):
    db_path = tmp_path / "sessions.db"

    first = SqliteSessionService(str(db_path))
    await first.create_session(
        app_name="adk_credential_agent",
        user_id=DEMO_USER,
        session_id="demo-session",
        state={"turn": "1"},
    )
    close = getattr(first, "close", None)
    if callable(close):
        await close()

    second = SqliteSessionService(str(db_path))
    session = await second.get_session(
        app_name="adk_credential_agent", user_id=DEMO_USER, session_id="demo-session"
    )
    close = getattr(second, "close", None)
    if callable(close):
        await close()

    assert session is not None
    assert session.state.get("turn") == "1"


# ------------------------------------------- row 7: the key is not in the code


def test_no_hardcoded_key_in_the_runtime_path():
    runtime_files = (
        "app/agent.py",
        "tools/petstore.py",
        "run_cli.py",
        "smoke_llm.py",
        "credentials/store.py",
        "credentials/service.py",
    )
    offenders = [
        relative
        for relative in runtime_files
        if DEMO_KEY in (ROOT / relative).read_text(encoding="utf-8")
    ]
    assert offenders == []
