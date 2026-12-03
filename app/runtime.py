"""One wiring path for every entrypoint: agent + vault + sessions.

`run_cli.py` and `streamlit_chat.py` both call `build_runtime()`, so the
credential path cannot drift between them.

What this buys over ADK's built-in UIs: `python -m google.adk.cli web` and
`... run` hardcode `InMemoryCredentialService` (cli/fast_api.py, cli/cli.py), so
`LocalVaultCredentialService` is never consulted there and `vault_auth` finds no
credential. Building the Runner ourselves is the only way the vault is used.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from credentials.service import LocalVaultCredentialService
from credentials.store import FileCredentialStore
from tools.petstore import CONNECTION_ID, build_petstore_toolset, vault_auth

ROOT = Path(__file__).resolve().parents[1]
STORE_DIR = ROOT / "store"
SESSIONS_DB = STORE_DIR / "sessions.db"
CONNECTIONS_JSON = STORE_DIR / "connections.json"

APP_NAME = "adk_credential_agent"
AGENT_NAME = "petstore_assistant"
MODEL_NAME = "deepseek/deepseek-chat"
DEFAULT_USER_ID = "demo-user"
DEFAULT_SESSION_ID = "demo-session"

INSTRUCTION = """You are the Petstore assistant for a credential-handling demo.
Answer only from tool results; never invent inventory, orders or users.

Tool choice:
- "what do you have", "inventory", "stock"  -> get_inventory
- "order <n>", "order details"              -> get_order_by_id (numeric id)
- "user <name>", "who is <name>"            -> get_user_by_name
- login_user / logout_user also exist; they need no API key

If a tool returns an error about credentials, say plainly that the Petstore
connection is unavailable and stop. Do not retry with made-up data and do not
ask the user for an API key.
"""


@dataclass
class Turn:
    """One prompt's observable effects."""

    final_text: str = ""
    tool_calls: list[str] = field(default_factory=list)
    tool_responses: list[str] = field(default_factory=list)


@dataclass
class Runtime:
    """A Runner wired to the vault, plus the session service it uses."""

    runner: Runner
    session_service: Any
    session_label: str
    user_id: str = DEFAULT_USER_ID

    async def ask(self, text: str, *, session_id: str = DEFAULT_SESSION_ID) -> Turn:
        """Sends one user message and collects text, tool calls and results."""
        turn = Turn()
        async for event in self.runner.run_async(
            user_id=self.user_id,
            session_id=session_id,
            new_message=types.Content(role="user", parts=[types.Part(text=text)]),
        ):
            for call in event.get_function_calls():
                turn.tool_calls.append(call.name)
            for response in event.get_function_responses():
                turn.tool_responses.append(f"{response.name} -> {response.response}")
            if event.is_final_response() and event.content and event.content.parts:
                chunks = [part.text for part in event.content.parts if part.text]
                if chunks:
                    turn.final_text = "".join(chunks).strip()
        return turn

    async def close(self) -> None:
        close = getattr(self.session_service, "close", None)
        if callable(close):
            try:
                await close()
            except Exception:  # noqa: BLE001 - closing must not mask results
                pass


def build_agent(
    *,
    spec_str: str | None = None,
    allow_private_network_access: bool = False,
) -> LlmAgent:
    """The agent, with the vault-backed Petstore toolset and the auth bridge."""
    toolset = build_petstore_toolset(
        spec_str=spec_str,
        allow_private_network_access=allow_private_network_access,
    )
    return LlmAgent(
        name=AGENT_NAME,
        model=LiteLlm(model=MODEL_NAME),
        instruction=INSTRUCTION,
        tools=[toolset],
        before_tool_callback=vault_auth,
    )


def build_runtime(
    *,
    spec_str: str | None = None,
    allow_private_network_access: bool = False,
    sessions_db: Path | str = SESSIONS_DB,
    user_id: str = DEFAULT_USER_ID,
) -> Runtime:
    """Builds the Runner with SQLite sessions (memory as fallback) and the vault."""
    agent = build_agent(
        spec_str=spec_str,
        allow_private_network_access=allow_private_network_access,
    )

    try:
        from google.adk.sessions.sqlite_session_service import SqliteSessionService

        Path(sessions_db).parent.mkdir(parents=True, exist_ok=True)
        session_service = SqliteSessionService(str(sessions_db))
        label = f"sqlite ({Path(sessions_db).name})"
    except Exception as exc:  # noqa: BLE001 - the demo must still run
        print(f"[warn] sqlite sessions unavailable ({type(exc).__name__}: {exc})")
        session_service = InMemorySessionService()
        label = "memory"

    runner = Runner(
        agent=agent,
        app_name=APP_NAME,
        session_service=session_service,
        credential_service=LocalVaultCredentialService(FileCredentialStore()),
        auto_create_session=True,
    )
    return Runtime(
        runner=runner,
        session_service=session_service,
        session_label=label,
        user_id=user_id,
    )


def read_vault_row(connection_id: str = CONNECTION_ID) -> dict:
    """The connection's metadata (never the secret) plus whether the file exists."""
    row: dict = {}
    if CONNECTIONS_JSON.exists():
        try:
            loaded = json.loads(CONNECTIONS_JSON.read_text(encoding="utf-8"))
            row = loaded.get(connection_id, {})
        except json.JSONDecodeError:
            row = {}
    secret_ref = row.get("secret_ref")
    return {
        "connection_id": connection_id,
        "user_id": row.get("user_id"),
        "provider": row.get("provider"),
        "status": row.get("status"),
        "secret_ref": secret_ref,
        "secret_present": bool(secret_ref) and (STORE_DIR / secret_ref).exists(),
        "last_used_at": row.get("last_used_at"),
        "last_error": row.get("last_error"),
    }

