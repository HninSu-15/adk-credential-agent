"""Offline gate for the Twitch client-credentials demo.

No network, no Twitch account: checks the spec, the form-parameter token request,
the Client-Id header provider, and that the bridge fails cleanly when the app
credentials are absent.
"""

from __future__ import annotations

import pytest

from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import (
    OpenAPIToolset,
)
from twitch_demo.agent import (
    CONNECTION_ID,
    SPEC_PATH,
    build_auth,
    client_id_header,
    inject_bearer,
)
from twitch_demo.token_exchange import (
    clear_cache,
    credentials,
    token_request_params,
)

EXPECTED_TOOLS = {"get_top_games", "get_streams", "get_users"}


class FakeTool:
    def __init__(self, credential_key: str | None = CONNECTION_ID) -> None:
        self.credential_key = credential_key
        self.auth_credential = None

    def configure_auth_credential(self, credential) -> None:
        self.auth_credential = credential


@pytest.fixture()
def toolset() -> OpenAPIToolset:
    auth_scheme, auth_credential = build_auth()
    return OpenAPIToolset(
        spec_str=SPEC_PATH.read_text(encoding="utf-8"),
        spec_str_type="yaml",
        auth_scheme=auth_scheme,
        auth_credential=auth_credential,
        credential_key=CONNECTION_ID,
        header_provider=client_id_header,
    )


async def test_spec_produces_the_three_helix_tools(toolset):
    tools = await toolset.get_tools()

    assert {tool.name for tool in tools} == EXPECTED_TOOLS


def test_token_request_uses_form_parameters():
    params = token_request_params("id-123", "secret-456")

    assert params == {
        "client_id": "id-123",
        "client_secret": "secret-456",
        "grant_type": "client_credentials",
    }


def test_header_provider_supplies_client_id(monkeypatch):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "abc123")

    assert client_id_header(None) == {"Client-Id": "abc123"}


def test_header_provider_is_empty_without_configuration(monkeypatch):
    monkeypatch.delenv("TWITCH_CLIENT_ID", raising=False)

    assert client_id_header(None) == {}


async def test_bridge_reports_missing_credentials(monkeypatch):
    monkeypatch.delenv("TWITCH_CLIENT_ID", raising=False)
    monkeypatch.delenv("TWITCH_CLIENT_SECRET", raising=False)
    clear_cache()

    tool = FakeTool()
    result = await inject_bearer(tool, {}, None)

    assert isinstance(result, dict) and "error" in result
    assert "TWITCH_CLIENT_ID" in result["error"]
    assert tool.auth_credential is None


async def test_bridge_ignores_tools_of_other_connections():
    tool = FakeTool(credential_key="conn_other")

    assert await inject_bearer(tool, {}, None) is None
    assert tool.auth_credential is None


def test_credentials_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "env-id")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "env-secret")

    assert credentials() == ("env-id", "env-secret")
