"""Step 6 gate: run the Petstore agent end to end on DeepSeek.

What makes this different from a normal ADK demo:
    credentials    Runner(credential_service=LocalVaultCredentialService(...))
                   -> tools/petstore.py::vault_auth resolves conn_petstore
    sessions       SqliteSessionService(store/sessions.db) so a second run
                   continues the same conversation (falls back to memory)
    model          LiteLlm(model="deepseek/deepseek-chat") from .env

Run:
    .\\.venv\\Scripts\\python.exe run_cli.py

Prints CLI_OK on success. The API key is never printed: the vault logs only
lengths, and the model only sees tool results.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# Before any httpx client exists: this machine's SSL_CERT_FILE points at a
# cacert.pem that does not exist. See env_setup.py.
from env_setup import apply as apply_env_fixes  # noqa: E402

apply_env_fixes(verbose=True)

from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.genai import types  # noqa: E402

from app.agent import APP_NAME, build_root_agent  # noqa: E402
from credentials.service import LocalVaultCredentialService  # noqa: E402
from credentials.store import FileCredentialStore  # noqa: E402

USER_ID = "demo-user"  # must own the seeded connection
SESSION_ID = "demo-session"
TIMEOUT_SECONDS = 120.0

STORE_DIR = ROOT / "store"
SESSIONS_DB = STORE_DIR / "sessions.db"
CONNECTIONS_JSON = STORE_DIR / "connections.json"

# LiteLLM narrates every completion at INFO; keep the transcript readable.
logging.getLogger("LiteLLM").setLevel(logging.WARNING)


@dataclass
class Turn:
    """One prompt's observable effects."""

    final_text: str = ""
    tool_calls: list[str] = field(default_factory=list)
    tool_responses: list[str] = field(default_factory=list)


def make_session_service():
    """Persisted SQLite sessions, or memory if the sqlite backend is unusable."""
    try:
        from google.adk.sessions.sqlite_session_service import (
            SqliteSessionService,
        )

        STORE_DIR.mkdir(parents=True, exist_ok=True)
        service = SqliteSessionService(str(SESSIONS_DB))
        return service, f"sqlite ({SESSIONS_DB.name})"
    except Exception as exc:  # noqa: BLE001 - demo must still run
        print(f"[warn] sqlite sessions unavailable ({type(exc).__name__}: {exc})")
        print("[warn] falling back to in-memory sessions (not persisted)")
        return InMemorySessionService(), "memory"


async def ask(runner: Runner, prompt: str) -> Turn:
    """Sends one prompt and prints what the agent did."""
    print(f"\nuser> {prompt}")
    turn = Turn()
    async for event in runner.run_async(
        user_id=USER_ID,
        session_id=SESSION_ID,
        new_message=types.Content(role="user", parts=[types.Part(text=prompt)]),
    ):
        for call in event.get_function_calls():
            turn.tool_calls.append(call.name)
        for response in event.get_function_responses():
            turn.tool_responses.append(f"{response.name} -> {response.response}")
        if event.is_final_response() and event.content and event.content.parts:
            text = "".join(part.text for part in event.content.parts if part.text)
            if text.strip():
                turn.final_text = text.strip()

    for name in turn.tool_calls:
        print(f"tool> called {name}")
    for response in turn.tool_responses:
        print(f"tool> {response[:300]}")
    print(f"bot > {turn.final_text}")
    return turn



async def main() -> int:
    print("=" * 68)
    print("ADK + DeepSeek + Petstore :: end-to-end run (Step 6)")
    print("=" * 68)

    if not CONNECTIONS_JSON.exists():
        print(f"FAIL {CONNECTIONS_JSON} is missing -- run credentials/seed.py first")
        print("CLI_FAILED")
        return 1

    session_service, session_label = make_session_service()
    runner = Runner(
        agent=build_root_agent(),
        app_name=APP_NAME,
        session_service=session_service,
        credential_service=LocalVaultCredentialService(FileCredentialStore()),
        auto_create_session=True,
    )

    print("model      : deepseek/deepseek-chat (via LiteLLM)")
    print(f"sessions   : {session_label}")
    print(f"credentials: LocalVaultCredentialService -> {STORE_DIR}")
    print(f"user       : {USER_ID}   session: {SESSION_ID}")

    try:
        turn1 = await asyncio.wait_for(
            ask(runner, "Show me the store inventory."), timeout=TIMEOUT_SECONDS
        )
        turn2 = await asyncio.wait_for(
            ask(runner, "Get the details for order 3."), timeout=TIMEOUT_SECONDS
        )
    except Exception as exc:  # noqa: BLE001 - a demo reports, it does not crash
        print("-" * 68)
        print(f"FAIL {type(exc).__name__}: {exc}")
        print("CLI_FAILED")
        return 1
    finally:
        close = getattr(session_service, "close", None)
        if callable(close):
            try:
                await close()
            except Exception:  # noqa: BLE001 - closing must not mask the result
                pass

    # ------------------------------------------------------------ assertions
    problems: list[str] = []
    if "get_inventory" not in turn1.tool_calls:
        problems.append(f"turn 1 never called get_inventory: {turn1.tool_calls}")
    if any("error" in response.lower() for response in turn1.tool_responses):
        problems.append(f"turn 1 tool returned an error: {turn1.tool_responses}")
    if not turn1.final_text:
        problems.append("turn 1 produced no answer")
    if "get_order_by_id" not in turn2.tool_calls:
        problems.append(f"turn 2 never called get_order_by_id: {turn2.tool_calls}")
    if any("error" in response.lower() for response in turn2.tool_responses):
        problems.append(f"turn 2 tool returned an error: {turn2.tool_responses}")
    if not turn2.final_text:
        problems.append("turn 2 produced no answer")

    print("-" * 68)
    try:
        row = json.loads(CONNECTIONS_JSON.read_text(encoding="utf-8")).get(
            "conn_petstore", {}
        )
        print(
            f"audit      : status={row.get('status')} "
            f"last_used_at={row.get('last_used_at')} "
            f"last_error={row.get('last_error')}"
        )
    except Exception as exc:  # noqa: BLE001
        print(f"audit      : could not read {CONNECTIONS_JSON.name}: {exc}")

    if problems:
        for problem in problems:
            print(f"FAIL {problem}")
        blocked = any(
            "403" in response or "401" in response
            for response in turn1.tool_responses + turn2.tool_responses
        )
        if blocked:
            print(
                "hint       : the tool reached Petstore but the server refused the "
                "request.\n             petstore3.swagger.io answers 403 to this "
                "network for every header set\n             (see .tmp/probe_petstore.py). "
                "Our side is proven by:\n"
                "             pytest tests/test_petstore_live_local.py\n"
                "             (local stub: api_key header on the wire, HTTP 200)"
            )
        print("CLI_FAILED")
        return 1

    print("both turns answered from real tool calls; the vault supplied the key")
    print("CLI_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
