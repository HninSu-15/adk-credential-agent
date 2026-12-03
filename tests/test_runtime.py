"""Step 6 tests: the shared wiring really uses the vault.

`app/runtime.py` is the single place the Runner is built, so these tests pin the
one property that matters: the Runner carries our credential service (ADK's
built-in UIs hardcode `InMemoryCredentialService`, which is why they are not used
for the demo), and the agent's auth bridge is installed.

No network and no LLM call: building the runtime only parses the spec.
"""

from __future__ import annotations

from app.runtime import (
    AGENT_NAME,
    APP_NAME,
    DEFAULT_USER_ID,
    MODEL_NAME,
    build_runtime,
    read_vault_row,
)
from credentials.service import LocalVaultCredentialService


def test_runtime_uses_the_vault_not_an_in_memory_service(tmp_path):
    runtime = build_runtime(sessions_db=tmp_path / "sessions.db")

    assert isinstance(runtime.runner.credential_service, LocalVaultCredentialService)


def test_runtime_wires_the_agent_and_its_bridge(tmp_path):
    runtime = build_runtime(sessions_db=tmp_path / "sessions.db")

    assert runtime.runner.agent.name == AGENT_NAME
    assert runtime.runner.agent.model.model == MODEL_NAME
    assert runtime.runner.agent.before_tool_callback is not None


async def test_runtime_keeps_a_session_per_database(tmp_path):
    runtime = build_runtime(sessions_db=tmp_path / "sessions.db")

    assert runtime.session_label.startswith("sqlite")
    # The file appears on first use, not at construction.
    await runtime.session_service.create_session(
        app_name=APP_NAME, user_id=DEFAULT_USER_ID, session_id="matrix-session"
    )
    assert (tmp_path / "sessions.db").exists()
    await runtime.close()


def test_vault_row_reports_metadata_without_the_secret():
    row = read_vault_row()

    assert row["connection_id"] == "conn_petstore"
    assert "secret" not in str(row.get("last_error"))
    assert set(row) >= {"status", "user_id", "secret_present", "last_used_at"}
