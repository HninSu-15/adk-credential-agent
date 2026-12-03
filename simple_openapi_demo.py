"""The documented OpenAPI-toolset demo: one API key, one toolset, one agent.

This is the baseline from the ADK docs ("Authenticating with tools") -- simple
API-key auth that needs no token exchange, handed to `OpenAPIToolset` at
construction. Compare it with `app/agent.py`, which is the same thing with one
argument changed (`auth_credential=` -> `credential_key=`) so the key comes from
the credential store instead of from the code.

Two deviations from the doc snippet, both forced by this machine:
  * the key is read from PETSTORE_API_KEY / .env instead of being a literal
  * --local points the spec at a stdlib stub and passes
    allow_private_network_access=True, because ADK's SSRF guard refuses loopback
    by default and petstore3.swagger.io answers 403 to this network

Run:
    .\\.venv\\Scripts\\python.exe simple_openapi_demo.py --local
    .\\.venv\\Scripts\\python.exe simple_openapi_demo.py           # public host

Prints SIMPLE_DEMO_OK on success.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import threading
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

from env_setup import apply as apply_env_fixes  # noqa: E402

apply_env_fixes(verbose=True)

import yaml  # noqa: E402
from google.adk.agents import LlmAgent  # noqa: E402
from google.adk.models.lite_llm import LiteLlm  # noqa: E402
from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.adk.tools.openapi_tool.auth.auth_helpers import (  # noqa: E402
    token_to_scheme_credential,
)
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import (  # noqa: E402
    OpenAPIToolset,
)
from google.genai import types  # noqa: E402

APP_NAME = "adk_credential_agent"
USER_ID = "demo-user"
MODEL = "deepseek/deepseek-chat"
SPEC_PATH = ROOT / "data" / "petstore_trimmed.yaml"
TIMEOUT_SECONDS = 120.0

# Petstore's own demo values; neither is a real secret.
DEFAULT_API_KEY = "special-key"
INVENTORY = {"available": 7, "pending": 2, "sold": 3}
ORDER = {"id": 3, "petId": 1, "quantity": 2, "status": "approved"}


class _StubPetstore(BaseHTTPRequestHandler):
    """A stand-in for petstore3.swagger.io, which 403s this network."""

    requests: list[tuple[str, str]] = []

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        type(self).requests.append(
            (self.path, self.headers.get("api_key", "<absent>"))
        )
        if self.path.rstrip("/").endswith("/store/inventory"):
            payload = INVENTORY
        elif "/store/order/" in self.path:
            payload = ORDER
        else:
            payload = {"message": f"stub has no route for {self.path}"}
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # keep the transcript readable
        pass


def start_stub() -> tuple[ThreadingHTTPServer, str, type]:
    handler = type("StubPetstore", (_StubPetstore,), {"requests": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}", handler


def spec_text(base_url: str | None = None) -> str:
    """The trimmed Petstore spec, optionally repointed at another server."""
    if base_url is None:
        return SPEC_PATH.read_text(encoding="utf-8")
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    spec["servers"] = [{"url": base_url}]
    return yaml.safe_dump(spec, sort_keys=False, allow_unicode=True)



@dataclass
class Turn:
    final_text: str = ""
    tool_calls: list[str] = field(default_factory=list)
    tool_responses: list[str] = field(default_factory=list)


async def run_turn(spec: str, api_key: str, local: bool) -> Turn:
    """The doc snippet, plus one agent turn."""
    # --- exactly the documented pattern: API key, no token exchange -----------
    auth_scheme, auth_credential = token_to_scheme_credential(
        "apikey", "header", "api_key", api_key
    )
    toolset = OpenAPIToolset(
        spec_str=spec,
        spec_str_type="yaml",
        auth_scheme=auth_scheme,
        auth_credential=auth_credential,
        allow_private_network_access=local,  # only for the loopback stub
    )

    agent = LlmAgent(
        name="simple_petstore",
        model=LiteLlm(model=MODEL),
        instruction=(
            "You are a Petstore assistant. Use the tools for every answer and "
            "never invent data. For inventory questions call get_inventory."
        ),
        tools=[toolset],
    )

    session_service = InMemorySessionService()
    session_id = uuid.uuid4().hex[:8]
    await session_service.create_session(
        app_name=APP_NAME, user_id=USER_ID, session_id=session_id
    )
    runner = Runner(agent=agent, app_name=APP_NAME, session_service=session_service)

    turn = Turn()
    async for event in runner.run_async(
        user_id=USER_ID,
        session_id=session_id,
        new_message=types.Content(
            role="user", parts=[types.Part(text="Show me the store inventory.")]
        ),
    ):
        for call in event.get_function_calls():
            turn.tool_calls.append(call.name)
        for response in event.get_function_responses():
            turn.tool_responses.append(f"{response.name} -> {response.response}")
        if event.is_final_response() and event.content and event.content.parts:
            text = "".join(part.text for part in event.content.parts if part.text)
            if text.strip():
                turn.final_text = text.strip()
    return turn


async def main() -> int:
    parser = argparse.ArgumentParser(description="documented API-key demo")
    parser.add_argument(
        "--local",
        action="store_true",
        help="serve the spec's operations from a local stub (public host 403s here)",
    )
    args = parser.parse_args()

    print("=" * 68)
    print("ADK OpenAPI toolset :: documented API-key demo")
    print("=" * 68)

    api_key = os.environ.get("PETSTORE_API_KEY", DEFAULT_API_KEY)
    print(f"model      : {MODEL}")
    print(f"auth       : api key in header 'api_key' ({len(api_key)} chars, from env)")
    print(f"spec       : {SPEC_PATH.name}")

    server = None
    handler = None
    try:
        if args.local:
            server, base_url, handler = start_stub()
            spec = spec_text(base_url)
            print(f"server     : local stub {base_url} (public host unreachable)")
        else:
            spec = spec_text()
            print("server     : public petstore3.swagger.io (may answer 403)")

        try:
            turn = await asyncio.wait_for(
                run_turn(spec, api_key, args.local), timeout=TIMEOUT_SECONDS
            )
        except Exception as exc:  # noqa: BLE001 - a demo reports, it does not crash
            print("-" * 68)
            print(f"FAIL {type(exc).__name__}: {exc}")
            print("SIMPLE_DEMO_FAILED")
            return 1

        print("-" * 68)
        print(f"tool calls : {turn.tool_calls}")
        for response in turn.tool_responses:
            print(f"tool result: {response[:200]}")
        print(f"answer     : {turn.final_text}")
        if handler is not None:
            print(f"stub saw   : {handler.requests}")

        problems: list[str] = []
        if "get_inventory" not in turn.tool_calls:
            problems.append(f"the agent never called get_inventory: {turn.tool_calls}")
        if any("error" in response.lower() for response in turn.tool_responses):
            problems.append(f"the tool returned an error: {turn.tool_responses}")
        if not turn.final_text:
            problems.append("the agent produced no answer")
        if handler is not None:
            if not handler.requests:
                problems.append("the stub never saw a request")
            elif handler.requests[0][1] != api_key:
                problems.append(
                    f"the stub did not receive the api_key header: {handler.requests[0]}"
                )

        print("-" * 68)
        if problems:
            for problem in problems:
                print(f"FAIL {problem}")
            print("SIMPLE_DEMO_FAILED")
            return 1

        print("api key reached the server; the tool returned real data")
        print("SIMPLE_DEMO_OK")
        return 0
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
