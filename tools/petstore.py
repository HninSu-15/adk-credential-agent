"""Petstore toolset wired to the local credential store.

The gap this module works around (ADK 2.15.1)
----------------------------------------------
`OpenAPIToolset` accepts `credential_key=` and builds an `AuthConfig` into
`self._auth_config`, but it never overrides `BaseToolset.get_auth_config()`
(that base method returns None; only `McpToolset` overrides it). The
framework's toolset-auth pipeline -- `flows/llm_flows/tools/_toolset_auth.py`,
the only caller of `CredentialManager` -> `Context.load_credential` -- therefore
skips OpenAPI toolsets entirely, so a custom credential service is never
consulted. The per-tool handler (`ToolAuthHandler`) then finds nothing in
session state and returns `{"pending": True, ...}` instead of calling the API.

`vault_auth` closes that gap as a `before_tool_callback`: it asks ADK for the
credential *by connection id* (which routes to `LocalVaultCredentialService`)
and hands the result to the tool before the tool builds its HTTP request.

Guarantees this module keeps:
  * no secret in code -- only a connection id and a header name
  * no secret in the agent, session, or event stream -- the credential object
    is handed to the tool instance for the duration of the call
  * no unauthenticated call -- if the store has nothing usable the tool is
    short-circuited with an error the model can report, never called bare
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from google.adk.auth.auth_credential import AuthCredential
from google.adk.auth.auth_tool import AuthConfig
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.openapi_tool.auth.auth_helpers import (
    token_to_scheme_credential,
)
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import (
    OpenAPIToolset,
)

SPEC_PATH = Path(__file__).resolve().parents[1] / "data" / "petstore_trimmed.yaml"

# Must match the connection seeded by credentials/seed.py.
CONNECTION_ID = "conn_petstore"
# The header name from the trimmed spec's `api_key` securityScheme.
API_KEY_HEADER = "api_key"

# What data/verify_toolset.py already proves the trimmed spec produces.
EXPECTED_TOOLS = frozenset(
    {
        "get_inventory",
        "get_order_by_id",
        "get_user_by_name",
        "login_user",
        "logout_user",
    }
)


def petstore_auth_scheme():
    """The Petstore API-key-in-header scheme, with no credential value attached."""
    scheme, _ = token_to_scheme_credential(
        "apikey", "header", API_KEY_HEADER, credential_value=None
    )
    return scheme


def petstore_auth_config() -> AuthConfig:
    """An AuthConfig that names the connection to resolve (never the secret)."""
    return AuthConfig(
        auth_scheme=petstore_auth_scheme(),
        credential_key=CONNECTION_ID,
    )


def build_petstore_toolset(
    spec_path: Path | str = SPEC_PATH,
    *,
    spec_str: str | None = None,
    allow_private_network_access: bool = False,
) -> OpenAPIToolset:
    """Builds the Petstore toolset with a connection id and no credential value.

    Args:
        spec_path: The trimmed OpenAPI document to expose as tools.
        spec_str: A spec given inline (used to point the servers at the local
            stub); takes precedence over `spec_path`.
        allow_private_network_access: Opt in to loopback/private targets. Only
            the stub in tests/test_petstore_live_local.py and the Streamlit UI
            need this; the real demo keeps ADK's SSRF guard on (its default).

    Returns:
        An `OpenAPIToolset` whose tools all report `connection_id` to ADK but
        carry no usable credential until `vault_auth` supplies one.
    """
    if spec_str is None:
        spec_str = Path(spec_path).read_text(encoding="utf-8")
    return OpenAPIToolset(
        spec_str=spec_str,
        spec_str_type="yaml",
        auth_scheme=petstore_auth_scheme(),
        credential_key=CONNECTION_ID,
        allow_private_network_access=allow_private_network_access,
    )


async def vault_auth(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: Any,
) -> dict[str, Any] | None:
    """`before_tool_callback`: resolve the Petstore key from the vault, per call.

    Args:
        tool: The tool about to run. Only tools belonging to this connection are
            touched, so function tools / other toolsets pass through untouched.
        args: The model's arguments for the tool (unused).
        tool_context: ADK's `ToolContext` (`Context`), which exposes
            `load_credential` and the owning `user_id`.

    Returns:
        None to let the tool run with the injected credential, or a dict with an
        "error" entry to short-circuit the call when nothing usable is stored.
    """
    del args  # the bridge does not inspect or modify model arguments

    if getattr(tool, "credential_key", None) != CONNECTION_ID:
        return None

    credential: AuthCredential | None = await tool_context.load_credential(
        petstore_auth_config()
    )
    if credential is None:
        # Missing row, revoked row, another user's row, or a deleted secret
        # file: all four arrive here as None by design.
        return {
            "error": (
                f"No usable credential for {CONNECTION_ID}. The connection is "
                "missing, revoked, owned by another user, or its secret file "
                "is gone."
            )
        }

    if not getattr(credential, "api_key", None):
        return {
            "error": (
                f"The stored credential for {CONNECTION_ID} is not an API key; "
                "cannot attach it to the request."
            )
        }

    configure = getattr(tool, "configure_auth_credential", None)
    if callable(configure):
        configure(credential)
    return None
