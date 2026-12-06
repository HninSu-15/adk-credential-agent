"""Spotify catalog agent using the OAuth 2.0 client-credentials grant.

Run from the repo root:

    python -m google.adk.cli web . --port 8002
    → http://127.0.0.1:8002 → choose "spotify_demo"
    → ask: "find songs by Taylor Swift"

Machine-to-machine: the app authenticates with client_id/client_secret, gets a
short-lived token, and reads only the PUBLIC catalog. No user logs in, no consent
screen, no redirect URI, no user data.

Why the token bridge: `OpenAPIToolset` does not expose `get_auth_config()` in ADK
2.15.1, so `ToolAuthHandler` never reaches its exchanger and reports "pending".
`inject_bearer` fetches/caches the app token and hands it to the tool as an
HTTP bearer credential before the request is built.

One-time setup:
    1. https://developer.spotify.com/dashboard → Create app
       (the Redirect URI field is required by the form but unused in this flow)
    2. Put SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET in .env

No secret appears in this file.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi.openapi.models import (
    OAuth2,
    OAuthFlowClientCredentials,
    OAuthFlows,
)
from google.adk.agents import LlmAgent
from google.adk.auth.auth_credential import (
    AuthCredential,
    AuthCredentialTypes,
    HttpAuth,
    HttpCredentials,
    OAuth2Auth,
)
from google.adk.models.lite_llm import LiteLlm
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import (
    OpenAPIToolset,
)

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

# httpx reads SSL_CERT_FILE when it builds any client (see env_setup.py).
from env_setup import apply as apply_env_fixes  # noqa: E402

apply_env_fixes()

from .token_exchange import (  # noqa: E402
    TOKEN_URL,
    clear_cache,
    get_access_token,
)

MODEL_NAME = "deepseek/deepseek-chat"
AGENT_NAME = "spotify_assistant"
SPEC_PATH = Path(__file__).with_name("spotify_spec.yaml")

# Must match the credential_key given to the toolset, so the bridge only touches
# Spotify's tools.
CONNECTION_ID = "conn_spotify"

INSTRUCTION = """You are a Spotify catalog assistant. Use the tools for every
answer; never invent music data.

- search        -> "find songs/artists/albums by …" (type=track,artist,album, market=US)
- new_releases  -> "what's new", "latest albums"
- get_artist    -> artist details by Spotify id (take the id from a search result)

Report what the tools return, concisely. If a tool reports an error, say so plainly.
"""


def build_auth() -> tuple[OAuth2, AuthCredential]:
    """The client-credentials scheme plus the app credentials.

    Credentials are read here but not validated, so the agent still loads in the
    UI when .env is incomplete; the bridge then reports the missing values.
    """
    auth_scheme = OAuth2(
        flows=OAuthFlows(
            clientCredentials=OAuthFlowClientCredentials(
                tokenUrl=TOKEN_URL,
                scopes={},
            )
        )
    )
    auth_credential = AuthCredential(
        auth_type=AuthCredentialTypes.OAUTH2,
        oauth2=OAuth2Auth(
            client_id=os.environ.get("SPOTIFY_CLIENT_ID", "").strip(),
            client_secret=os.environ.get("SPOTIFY_CLIENT_SECRET", "").strip(),
        ),
    )
    return auth_scheme, auth_credential


async def inject_bearer(
    tool: BaseTool,
    args: dict,
    tool_context: object,
) -> dict | None:
    """before_tool_callback: attach a fresh app token to Spotify's tools.

    Args:
        tool: The tool about to run; only this connection's tools are touched.
        args: The model's arguments (unused).
        tool_context: ADK's ToolContext (unused here).

    Returns:
        None to let the tool run authenticated, or an {"error": …} dict to
        short-circuit with a message the model can relay.
    """
    del args, tool_context

    if getattr(tool, "credential_key", None) != CONNECTION_ID:
        return None

    try:
        token = await get_access_token()
    except Exception as exc:  # noqa: BLE001 - surfaced to the model, not raised
        return {"error": f"Could not obtain a Spotify app token: {exc}"}

    tool.configure_auth_credential(
        AuthCredential(
            auth_type=AuthCredentialTypes.HTTP,
            http=HttpAuth(
                scheme="bearer", credentials=HttpCredentials(token=token)
            ),
        )
    )
    return None


def build_root_agent() -> LlmAgent:
    """DeepSeek agent whose tools are the three public Spotify operations."""
    auth_scheme, auth_credential = build_auth()
    toolset = OpenAPIToolset(
        spec_str=SPEC_PATH.read_text(encoding="utf-8"),
        spec_str_type="yaml",
        auth_scheme=auth_scheme,
        auth_credential=auth_credential,
        credential_key=CONNECTION_ID,
    )
    return LlmAgent(
        name=AGENT_NAME,
        model=LiteLlm(model=MODEL_NAME),
        instruction=INSTRUCTION,
        tools=[toolset],
        before_tool_callback=inject_bearer,
    )


# ADK's loader looks for `root_agent` (or `app`) in the folder's agent.py.
root_agent = build_root_agent()

