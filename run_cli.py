"""Step 6 gate: run the Petstore agent end to end on DeepSeek.

    .\\.venv\\Scripts\\python.exe run_cli.py --local   # local stub, works offline
    .\\.venv\\Scripts\\python.exe run_cli.py           # public host (403s here)

The wiring lives in `app/runtime.py`, shared with the Streamlit UI, so this gate
exercises exactly what the chat does: Runner(credential_service=
LocalVaultCredentialService) -> vault_auth -> Petstore tool. No key in this file.

Prints CLI_OK on success.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import uuid
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# Before any httpx client exists: this machine's SSL_CERT_FILE points at a
# cacert.pem that does not exist. See env_setup.py.
from env_setup import apply as apply_env_fixes  # noqa: E402

apply_env_fixes(verbose=True)

from app.runtime import (  # noqa: E402
    CONNECTIONS_JSON,
    DEFAULT_USER_ID,
    STORE_DIR,
    build_runtime,
    read_vault_row,
)
from app.stub import spec_with_base_url, start_stub  # noqa: E402
from credentials.seed import DEMO_API_KEY  # noqa: E402

TIMEOUT_SECONDS = 120.0

# LiteLLM narrates every completion at INFO; keep the transcript readable.
logging.getLogger("LiteLLM").setLevel(logging.WARNING)


async def main() -> int:
    parser = argparse.ArgumentParser(description="Petstore agent end-to-end gate")
    parser.add_argument(
        "--local",
        action="store_true",
        help="serve the spec's operations from the local stub instead of Petstore",
    )
    parser.add_argument(
        "--session",
        default=None,
        help=(
            "session id to resume. Default: a fresh id per run, because a "
            "resumed session carries earlier tool results and the model can "
            "then answer from history without calling any tool."
        ),
    )
    args = parser.parse_args()
    session_id = args.session or uuid.uuid4().hex[:8]

    print("=" * 68)
    print("ADK + DeepSeek + Petstore :: end-to-end run (Step 6)")
    print("=" * 68)

    if not CONNECTIONS_JSON.exists():
        print(f"FAIL {CONNECTIONS_JSON} is missing -- run credentials/seed.py first")
        print("CLI_FAILED")
        return 1

    stub = None
    try:
        if args.local:
            stub = start_stub(0, expected_api_key=DEMO_API_KEY)
            runtime = build_runtime(
                spec_str=spec_with_base_url(stub.base_url),
                allow_private_network_access=True,
            )
            print(
                f"server     : local stub {stub.base_url} "
                "(enforcing api_key: wrong key -> 401)"
            )
        else:
            runtime = build_runtime()
            print("server     : public petstore3.swagger.io (may answer 403)")

        print("model      : deepseek/deepseek-chat (via LiteLLM)")
        print(f"sessions   : {runtime.session_label}")
        print(f"credentials: LocalVaultCredentialService -> {STORE_DIR}")
        print(f"user       : {DEFAULT_USER_ID}   session: {session_id}")

        try:
            turn1 = await asyncio.wait_for(
                runtime.ask("Show me the store inventory.", session_id=session_id),
                timeout=TIMEOUT_SECONDS,
            )
            turn2 = await asyncio.wait_for(
                runtime.ask("Get the details for order 3.", session_id=session_id),
                timeout=TIMEOUT_SECONDS,
            )
        except Exception as exc:  # noqa: BLE001 - a gate reports, it does not crash
            print("-" * 68)
            print(f"FAIL {type(exc).__name__}: {exc}")
            print("CLI_FAILED")
            return 1
        finally:
            await runtime.close()

        for label, turn in (("turn 1", turn1), ("turn 2", turn2)):
            print("-" * 68)
            print(f"{label} prompt handled, tool calls: {turn.tool_calls}")
            for response in turn.tool_responses:
                print(f"  tool> {response[:300]}")
            print(f"{label} answer: {turn.final_text}")

        problems: list[str] = []
        for label, turn, expected in (
            ("turn 1", turn1, "get_inventory"),
            ("turn 2", turn2, "get_order_by_id"),
        ):
            if expected not in turn.tool_calls:
                problems.append(f"{label} never called {expected}: {turn.tool_calls}")
            if any("error" in response.lower() for response in turn.tool_responses):
                problems.append(f"{label} tool returned an error: {turn.tool_responses}")
            if not turn.final_text:
                problems.append(f"{label} produced no answer")
        if stub is not None:
            if not stub.requests:
                problems.append("the stub never saw a request")
            elif stub.requests[0][1] == "<absent>":
                problems.append(f"the stub received no api_key header: {stub.requests[0]}")

        print("-" * 68)
        vault = read_vault_row()
        print(
            f"audit      : status={vault['status']} "
            f"last_used_at={vault['last_used_at']} "
            f"last_error={vault['last_error']}"
        )
        if stub is not None:
            print(f"stub saw   : {stub.requests}")

        if problems:
            for problem in problems:
                print(f"FAIL {problem}")
            print("CLI_FAILED")
            return 1

        print("both turns answered from real tool calls; the vault supplied the key")
        print("CLI_OK")
        return 0
    finally:
        if stub is not None:
            stub.stop()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
