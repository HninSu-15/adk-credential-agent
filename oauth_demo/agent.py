"""GitHub OAuth2 (authorization-code) demo agent, hosted by `adk web`.

Run from the repo root:

    python -m google.adk.cli web . --port 8000
    → http://127.0.0.1:8000 → choose "oauth_demo"
    → ask: "who am I on GitHub?"

Why this is a SEPARATE agent from `app/`: it needs no custom credential service.
ADK's dev UI supplies `InMemoryCredentialService` and keeps the OAuth token in
session state, which is exactly what the interactive consent flow expects. The
vault-backed agent cannot be hosted by `adk web` for the same reason.

One-time setup:
    1. GitHub → Settings → Developer settings → OAuth Apps → New OAuth App
       Homepage URL: http://localhost:8000
       Redirect URI: http://127.0.0.1:8000/dev-ui/
       (exact match required -- 127.0.0.1 and localhost are different strings,
       and the port is part of it; leave wildcard matching / device flow off)
    2. Put GITHUB_CLIENT_ID / GITHUB_CLIENT_SECRET in .env

No secret appears in this file: both values are read from the environment.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi.openapi.models import (
    OAuth2,
    OAuthFlowAuthorizationCode,
    OAuthFlows,
)
from google.adk.agents import LlmAgent
from google.adk.auth import AuthCredential, AuthCredentialTypes, OAuth2Auth
from google.adk.models.lite_llm import LiteLlm
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import (
    OpenAPIToolset,
)

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

# httpx reads SSL_CERT_FILE when it builds any client (see env_setup.py).
from env_setup import apply as apply_env_fixes  # noqa: E402

apply_env_fixes()

MODEL_NAME = "deepseek/deepseek-chat"
AGENT_NAME = "github_assistant"
SPEC_PATH = Path(__file__).with_name("github_spec.yaml")

AUTHORIZATION_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
SCOPES = {"read:user": "Read the authenticated user's profile"}

# ADK's web UI overrides the redirect with its own dev-UI address, so BOTH the
# authorize request and the token exchange must use this exact value. It must be
# registered on the OAuth App as a Redirect URI -- and note that 127.0.0.1 and
# localhost are different strings to GitHub.
REDIRECT_URI = "http://127.0.0.1:8000/dev-ui/"


INSTRUCTION = """You are a GitHub assistant for an OAuth demo. Use the tools for
every answer; never invent GitHub data.

- get_authenticated_user  -> questions like "who am I", "my profile"
- list_my_repos           -> questions like "my repositories" (pass per_page, e.g. 3)

If a tool reports an error, say plainly what it said. If authorization is still
pending, tell the user to open the authorization link that the UI shows.
"""


def build_auth() -> tuple[OAuth2, AuthCredential]:
    """The authorization-code scheme plus the app's client credentials."""
    client_id = os.environ.get("GITHUB_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GITHUB_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise RuntimeError(
            "GITHUB_CLIENT_ID / GITHUB_CLIENT_SECRET are missing.\n"
            f"Create a GitHub OAuth App with Redirect URI {REDIRECT_URI} and put "
            "both values in .env, then restart."
        )

    auth_scheme = OAuth2(
        flows=OAuthFlows(
            authorizationCode=OAuthFlowAuthorizationCode(
                authorizationUrl=AUTHORIZATION_URL,
                tokenUrl=TOKEN_URL,
                scopes=SCOPES,
            )
        )
    )
    auth_credential = AuthCredential(
        auth_type=AuthCredentialTypes.OAUTH2,
        oauth2=OAuth2Auth(
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=REDIRECT_URI,
        ),
    )
    return auth_scheme, auth_credential



def build_root_agent() -> LlmAgent:
    """DeepSeek agent whose only tools are the two GitHub OAuth operations."""
    auth_scheme, auth_credential = build_auth()
    toolset = OpenAPIToolset(
        spec_str=SPEC_PATH.read_text(encoding="utf-8"),
        spec_str_type="yaml",
        auth_scheme=auth_scheme,
        auth_credential=auth_credential,
    )
    return LlmAgent(
        name=AGENT_NAME,
        model=LiteLlm(model=MODEL_NAME),
        instruction=INSTRUCTION,
        tools=[toolset],
    )


# ADK's loader looks for `root_agent` (or `app`) in the folder's agent.py.
# This raises a clear RuntimeError until .env has the two OAuth values.
root_agent = build_root_agent()
