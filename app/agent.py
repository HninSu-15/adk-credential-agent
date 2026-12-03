"""The demo agent: DeepSeek (via LiteLLM) + Petstore tools + our credential vault.

Thin on purpose -- the wiring lives in `app/runtime.py` so the CLI and the
Streamlit UI share one code path. This module exists so ADK's own tooling
(`adk web`, `adk run`, eval) can still discover `root_agent`.

No API key appears here: the toolset is built with a connection id only, and
`vault_auth` resolves it through `LocalVaultCredentialService` before each call.

Caveat: ADK's built-in UIs (`python -m google.adk.cli web` / `run`) hardcode
`InMemoryCredentialService`, so they bypass the vault. Use run_cli.py or
streamlit_chat.py to exercise the credential service.
"""

from __future__ import annotations

from app.runtime import (
    AGENT_NAME,
    APP_NAME,
    INSTRUCTION,
    MODEL_NAME,
    build_agent,
)

__all__ = [
    "AGENT_NAME",
    "APP_NAME",
    "INSTRUCTION",
    "MODEL_NAME",
    "build_root_agent",
    "root_agent",
]


def build_root_agent():
    """Builds the agent with the vault-backed Petstore toolset."""
    return build_agent()


# Module-level instance, matching the ADK convention (`adk web` / `adk run`).
root_agent = build_root_agent()
