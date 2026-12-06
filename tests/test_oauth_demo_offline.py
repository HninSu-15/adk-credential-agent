"""Offline gate for the GitHub OAuth demo: the spec yields exactly two tools.

No network, no consent screen, no real client credentials. This catches a spec
typo or a broken scheme *before* it fails in the middle of an OAuth flow.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.openapi.models import (
    OAuth2,
    OAuthFlowAuthorizationCode,
    OAuthFlows,
)
from google.adk.auth import AuthCredential, AuthCredentialTypes, OAuth2Auth
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import (
    OpenAPIToolset,
)

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "oauth_demo" / "github_spec.yaml"
AGENT = ROOT / "oauth_demo" / "agent.py"


@pytest.fixture()
def toolset() -> OpenAPIToolset:
    auth_scheme = OAuth2(
        flows=OAuthFlows(
            authorizationCode=OAuthFlowAuthorizationCode(
                authorizationUrl="https://github.com/login/oauth/authorize",
                tokenUrl="https://github.com/login/oauth/access_token",
                scopes={"read:user": "Read the authenticated user's profile"},
            )
        )
    )
    auth_credential = AuthCredential(
        auth_type=AuthCredentialTypes.OAUTH2,
        oauth2=OAuth2Auth(
            client_id="test-client-id", client_secret="test-client-secret"
        ),
    )
    return OpenAPIToolset(
        spec_str=SPEC.read_text(encoding="utf-8"),
        spec_str_type="yaml",
        auth_scheme=auth_scheme,
        auth_credential=auth_credential,
    )


async def test_spec_produces_exactly_two_tools(toolset):
    tools = await toolset.get_tools()

    assert {tool.name for tool in tools} == {
        "get_authenticated_user",
        "list_my_repos",
    }


def test_the_demo_reads_credentials_from_the_environment():
    source = AGENT.read_text(encoding="utf-8")

    assert 'os.environ.get("GITHUB_CLIENT_ID"' in source
    assert 'os.environ.get("GITHUB_CLIENT_SECRET"' in source
    assert "Iv1." not in source  # no GitHub client-id value pasted in


def test_the_spec_declares_the_authorization_code_flow():
    spec = SPEC.read_text(encoding="utf-8")

    assert "authorizationCode:" in spec
    assert "https://github.com/login/oauth/authorize" in spec
    assert "https://github.com/login/oauth/access_token" in spec
