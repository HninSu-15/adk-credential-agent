"""Offline gate for the Spotify client-credentials demo.

No network and no Spotify account: these check the spec, the Basic-auth header
building, and that the bridge fails cleanly (with a message the model can relay)
when the app credentials are absent.
"""

from __future__ import annotations

import base64

import pytest

from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import (
    OpenAPIToolset,
)
from spotify_demo.agent import CONNECTION_ID, SPEC_PATH, build_auth, inject_bearer
from spotify_demo.token_exchange import basic_auth_header, clear_cache, credentials

EXPECTED_TOOLS = {"search", "new_releases", "get_artist"}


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
    )


async def test_spec_produces_the_three_catalog_tools(toolset):
    tools = await toolset.get_tools()

    assert {tool.name for tool in tools} == EXPECTED_TOOLS


def test_basic_auth_header_matches_the_rfc_form():
    header = basic_auth_header("my-id", "my-secret")

    expected = base64.b64encode(b"my-id:my-secret").decode("ascii")
    assert header == f"Basic {expected}"


async def test_bridge_reports_missing_credentials(monkeypatch):
    monkeypatch.delenv("SPOTIFY_CLIENT_ID", raising=False)
    monkeypatch.delenv("SPOTIFY_CLIENT_SECRET", raising=False)
    clear_cache()

    tool = FakeTool()
    result = await inject_bearer(tool, {}, None)

    assert isinstance(result, dict) and "error" in result
    assert "SPOTIFY_CLIENT_ID" in result["error"]
    assert tool.auth_credential is None


async def test_bridge_ignores_tools_of_other_connections():
    tool = FakeTool(credential_key="conn_other")

    assert await inject_bearer(tool, {}, None) is None
    assert tool.auth_credential is None


def test_credentials_are_read_from_the_environment(monkeypatch):
    monkeypatch.setenv("SPOTIFY_CLIENT_ID", "env-id")
    monkeypatch.setenv("SPOTIFY_CLIENT_SECRET", "env-secret")

    assert credentials() == ("env-id", "env-secret")
