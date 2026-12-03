"""The demo agent: DeepSeek (via LiteLLM) + Petstore tools + our credential vault.

No API key appears here. The toolset is built with a connection id only, and
`vault_auth` (tools/petstore.py) resolves that id through
`LocalVaultCredentialService` before each tool call.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.models.lite_llm import LiteLlm

from tools.petstore import build_petstore_toolset, vault_auth

APP_NAME = "adk_credential_agent"
AGENT_NAME = "petstore_assistant"
MODEL_NAME = "deepseek/deepseek-chat"

INSTRUCTION = """You are the Petstore assistant for a credential-handling demo.
Answer only from tool results; never invent inventory, orders or users.

Tool choice:
- "what do you have", "inventory", "stock"  -> get_inventory
- "order <n>", "order details"              -> get_order_by_id (numeric id)
- "user <name>", "who is <name>"            -> get_user_by_name
- login_user / logout_user also exist; they need no API key

If a tool returns an error about credentials, say plainly that the Petstore
connection is unavailable and stop. Do not retry with made-up data and do not
ask the user for an API key.
"""


def build_root_agent() -> LlmAgent:
    """Builds the agent with the vault-backed Petstore toolset."""
    return LlmAgent(
        name=AGENT_NAME,
        model=LiteLlm(model=MODEL_NAME),
        instruction=INSTRUCTION,
        tools=[build_petstore_toolset()],
        before_tool_callback=vault_auth,
    )


# Module-level instance, matching the ADK convention (`adk web` / `adk run`).
root_agent = build_root_agent()
