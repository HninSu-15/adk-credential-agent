"""Step 6 proof: the vault's key really goes on the wire, and the call returns 200.

The public Petstore hosts answer 403 to this network (site-wide, even with no
headers -- see the Step 6 report), so the HTTP round trip is proved against a
local stub of the same operation. This is the "echo server" check from the
plan, made mandatory by that block: without it we would be trusting that ADK
turns the injected AuthCredential into an `api_key` header on the wire.

No LLM and no key from .env are involved: the credential used here is exactly
what LocalVaultCredentialService returns for the seeded connection.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

from google.adk.auth.auth_credential import AuthCredential, AuthCredentialTypes
from tools.petstore import SPEC_PATH, build_petstore_toolset

DEMO_KEY = "special-key"
INVENTORY = {"available": 7, "sold": 3}


class _InventoryHandler(BaseHTTPRequestHandler):
    """Answers GET /store/inventory the way the Petstore does, and records it."""

    seen: list[dict] = []

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        type(self).seen.append({"path": self.path, "headers": dict(self.headers)})
        body = json.dumps(INVENTORY).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # keep pytest output clean
        pass


@pytest.fixture()
def mock_petstore(tmp_path):
    """A local Petstore stub plus a copy of the trimmed spec pointed at it."""
    handler = type("InventoryHandler", (_InventoryHandler,), {"seen": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]

    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    spec["servers"] = [{"url": f"http://127.0.0.1:{port}"}]
    spec_path = tmp_path / "petstore_local.yaml"
    spec_path.write_text(
        yaml.safe_dump(spec, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )

    try:
        yield spec_path, handler
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


async def test_the_vault_key_reaches_the_wire_and_returns_200(mock_petstore):
    spec_path, handler = mock_petstore
    toolset = build_petstore_toolset(spec_path, allow_private_network_access=True)
    tool = toolset.get_tool("get_inventory")
    assert tool is not None

    # Exactly what LocalVaultCredentialService.load_credential() hands over.
    tool.configure_auth_credential(
        AuthCredential(auth_type=AuthCredentialTypes.API_KEY, api_key=DEMO_KEY)
    )

    result = await tool.run_async(args={}, tool_context=None)

    assert result == INVENTORY
    assert len(handler.seen) == 1
    assert handler.seen[0]["path"] == "/store/inventory"
    assert handler.seen[0]["headers"].get("api_key") == DEMO_KEY


async def test_loopback_is_refused_without_the_opt_in(mock_petstore):
    """ADK's SSRF guard stays on by default; the stub is never contacted."""
    spec_path, handler = mock_petstore
    toolset = build_petstore_toolset(spec_path)  # allow_private_network_access=False
    tool = toolset.get_tool("get_inventory")
    assert tool is not None
    tool.configure_auth_credential(
        AuthCredential(auth_type=AuthCredentialTypes.API_KEY, api_key=DEMO_KEY)
    )

    result = await tool.run_async(args={}, tool_context=None)

    assert isinstance(result, dict) and "error" in result
    assert handler.seen == []
