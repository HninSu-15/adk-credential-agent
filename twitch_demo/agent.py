"""Twitch Helix agent using the OAuth 2.0 client-credentials grant.

Run from the repo root:

    python -m google.adk.cli web . --port 8000
    → http://127.0.0.1:8000 → choose "twitch_demo"
    → ask: "who's live playing Minecraft?"

Machine-to-machine: the app authenticates with client_id/client_secret and reads
only public Twitch data. No user logs in, no consent screen, no redirect URI.

Twitch specifics handled here:
  * the token request uses FORM parameters (client_id, client_secret,
    grant_type=client_credentials) -- not HTTP Basic auth
  * every Helix call needs `Client-Id` as well as `Authorization: Bearer …`,
    supplied by `header_provider`

Why the token bridge: `OpenAPIToolset` exposes no `get_auth_config()` in ADK
2.15.1, so `ToolAuthHandler` never reaches its exchanger and reports "pending".
`inject_bearer` fetches/caches the app token and attaches it before the request.

One-time setup:
    1. https://dev.twitch.tv/console/apps → Register Your Application
       (OAuth Redirect URL is required by the form but unused here)
    2. Put TWITCH_CLIENT_ID / TWITCH_CLIENT_SECRET in .env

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
from google.adk.agents.readonly_context import ReadonlyContext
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
    client_id_for_header,
    get_access_token,
)

MODEL_NAME = "deepseek/deepseek-chat"
AGENT_NAME = "twitch_assistant"
SPEC_PATH = Path(__file__).with_name("twitch_spec.yaml")

# Must match the credential_key given to the toolset, so the bridge only touches
# Twitch's tools.
CONNECTION_ID = "conn_twitch"

INSTRUCTION = """You are a Twitch assistant. Use the tools for every answer; never
invent stream data.

- get_top_games  -> "what's trending", "most watched games" (first=5)
- get_streams    -> "who's live", "streams playing <game>" (pass game_id and/or first=5)
- get_users      -> "tell me about <streamer>", "profile of <login>"

Report what the tools return, concisely. If a tool reports an error, say so plainly.
"""


def build_auth() -> tuple[OAuth2, AuthCredential]:
    """The client-credentials scheme plus the app credentials.

    Credentials are read but not validated here, so the agent still loads in the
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
            client_id=os.environ.get("TWITCH_CLIENT_ID", "").strip(),
            client_secret=os.environ.get("TWITCH_CLIENT_SECRET", "").strip(),
        ),
    )
    return auth_scheme, auth_credential


def client_id_header(context: ReadonlyContext) -> dict[str, str]:
    """header_provider: Helix requires Client-Id on every request."""
    del context
    client_id = client_id_for_header()
    return {"Client-Id": client_id} if client_id else {}


async def inject_bearer(tool: BaseTool, args: dict, tool_context: object) -> dict | None:
    """before_tool_callback: attach a fresh app token to Twitch's tools."""
    del args, tool_context

    if getattr(tool, "credential_key", None) != CONNECTION_ID:
        return None

    try:
        token = await get_access_token()
    except Exception as exc:  # noqa: BLE001 - surfaced to the model, not raised
        return {"error": f"Could not obtain a Twitch app token: {exc}"}

    tool.configure_auth_credential(
        AuthCredential(
            auth_type=AuthCredentialTypes.HTTP,
            http=HttpAuth(scheme="bearer", credentials=HttpCredentials(token=token)),
        )
    )
    return None


def build_root_agent() -> LlmAgent:
    """DeepSeek agent whose tools are the three public Twitch operations."""
    auth_scheme, auth_credential = build_auth()
    toolset = OpenAPIToolset(
        spec_str=SPEC_PATH.read_text(encoding="utf-8"),
        spec_str_type="yaml",
        auth_scheme=auth_scheme,
        auth_credential=auth_credential,
        credential_key=CONNECTION_ID,
        header_provider=client_id_header,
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
