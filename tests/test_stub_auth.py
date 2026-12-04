"""The full real-world auth flow, locally: vault -> header -> server validates.

Three branches, all against the stub:
  * correct key  -> 200 + data
  * wrong key    -> 401 (the server refuses it, ADK surfaces an error)
  * no key sent  -> 401 (same check, without going through ADK)

This is what petstore3.swagger.io cannot demonstrate: it never checks the key.
"""

from __future__ import annotations

import httpx
import pytest

from app.stub import spec_with_base_url, start_stub
from credentials.seed import DEMO_API_KEY
from google.adk.auth.auth_credential import AuthCredential, AuthCredentialTypes
from tools.petstore import build_petstore_toolset

INVENTORY = {"available": 7, "pending": 2, "sold": 3}


@pytest.fixture()
def enforcing_stub():
    server = start_stub(0, expected_api_key=DEMO_API_KEY)
    try:
        yield server
    finally:
        server.stop()


def inventory_tool(server):
    toolset = build_petstore_toolset(
        spec_str=spec_with_base_url(server.base_url),
        allow_private_network_access=True,
    )
    tool = toolset.get_tool("get_inventory")
    assert tool is not None
    return tool


async def test_correct_key_gets_the_data(enforcing_stub):
    tool = inventory_tool(enforcing_stub)
    tool.configure_auth_credential(
        AuthCredential(auth_type=AuthCredentialTypes.API_KEY, api_key=DEMO_API_KEY)
    )

    result = await tool.run_async(args={}, tool_context=None)

    assert result == INVENTORY
    assert enforcing_stub.requests[-1][1] == DEMO_API_KEY


async def test_wrong_key_is_rejected_with_401(enforcing_stub):
    tool = inventory_tool(enforcing_stub)
    tool.configure_auth_credential(
        AuthCredential(auth_type=AuthCredentialTypes.API_KEY, api_key="not-the-key")
    )

    result = await tool.run_async(args={}, tool_context=None)

    assert isinstance(result, dict) and "error" in result
    assert "401" in result["error"]
    assert enforcing_stub.requests[-1][1] == "not-the-key"


def test_missing_key_is_rejected_with_401(enforcing_stub):
    response = httpx.get(f"{enforcing_stub.base_url}/store/inventory", timeout=10.0)

    assert response.status_code == 401
    assert response.json()["message"] == "Invalid API key"


def test_a_permissive_stub_still_accepts_any_key():
    """Default behaviour is unchanged: no expected key means no checking."""
    server = start_stub(0)
    try:
        response = httpx.get(
            f"{server.base_url}/store/inventory",
            headers={"api_key": "anything-at-all"},
            timeout=10.0,
        )
    finally:
        server.stop()

    assert response.status_code == 200
    assert response.json() == INVENTORY
