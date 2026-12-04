"""Browser chat for the vault-backed Petstore agent.

    streamlit run streamlit_chat.py

Why this app exists instead of `python -m google.adk.cli web`: that UI builds its
own Runner with `InMemoryCredentialService` (cli/fast_api.py), so `vault_auth`
would find no credential and every tool call would report "connection
unavailable". This app constructs the Runner itself (app/runtime.py), so
`LocalVaultCredentialService` is what answers.

The sidebar is the demo: revoke the key and the next tool call fails; restore it
and the same call succeeds -- no code change, no restart.
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# httpx reads SSL_CERT_FILE whenever it builds a client, so this must run before
# the first tool call (see env_setup.py).
from env_setup import apply as apply_env_fixes  # noqa: E402

apply_env_fixes()

from app.runtime import (  # noqa: E402
    DEFAULT_USER_ID,
    build_runtime,
    read_vault_row,
)
from app.stub import spec_with_base_url, start_stub  # noqa: E402
from credentials.seed import (  # noqa: E402
    DEMO_API_KEY,
    DEMO_CONNECTION_ID,
    DEMO_USER_ID,
)
from credentials.store import FileCredentialStore  # noqa: E402

STUB_PORT = 8123  # fixed: the stub has to outlive every script rerun

st.set_page_config(
    page_title="Petstore chat (vault-backed)",
    page_icon="🐾",
    layout="centered",
)


@st.cache_resource(show_spinner=False)
def stub():
    """The Petstore stand-in, started once per server process.

    It enforces the demo key, so the flow is the real one: vault -> header ->
    server validates -> data or 401.
    """
    try:
        return start_stub(STUB_PORT, expected_api_key=DEMO_API_KEY)
    except OSError:
        return start_stub(0, expected_api_key=DEMO_API_KEY)  # port taken


@st.cache_resource(show_spinner="Building the agent…")
def runtime_for(local: bool):
    """One Runner per stub/mode; Streamlit reruns the script per interaction."""
    if local:
        return build_runtime(
            spec_str=spec_with_base_url(stub().base_url),
            allow_private_network_access=True,
        )
    return build_runtime()


def revoke_key() -> None:
    """Delete the secret file and mark the row revoked, like a user action would."""
    store = FileCredentialStore()
    row = store.get_connection(DEMO_CONNECTION_ID) or {}
    store.delete_secret(row.get("secret_ref"))
    store.mark(DEMO_CONNECTION_ID, "revoked")


def restore_key() -> None:
    """Re-seed the demo connection so the next call succeeds again."""
    store = FileCredentialStore()
    secret_ref = store.write_secret(DEMO_CONNECTION_ID, DEMO_API_KEY)
    store.upsert_connection(
        DEMO_CONNECTION_ID,
        user_id=DEMO_USER_ID,
        provider="petstore",
        kind="api_key",
        status="active",
        secret_ref=secret_ref,
    )
    store.mark(DEMO_CONNECTION_ID, "active", error=None)


def store_wrong_key() -> None:
    """Vault a key the server will reject, to show a real 401 round trip.

    The credential service does its job (it hands over a stored key); the
    *server* is what refuses it. That is the difference between "no credential"
    (bridge short-circuit) and "rejected credential" (401).
    """
    store = FileCredentialStore()
    secret_ref = store.write_secret(DEMO_CONNECTION_ID, "definitely-not-the-key")
    store.upsert_connection(
        DEMO_CONNECTION_ID,
        user_id=DEMO_USER_ID,
        provider="petstore",
        kind="api_key",
        status="active",
        secret_ref=secret_ref,
    )
    store.mark(DEMO_CONNECTION_ID, "active", error=None)


# ---------------------------------------------------------------- sidebar
local_stub = st.sidebar.toggle(
    "Local Petstore stub",
    value=True,
    help=(
        "petstore3.swagger.io answers 403 to this network. The stub serves the "
        "same operations on loopback so a tool call can succeed."
    ),
)

runtime = runtime_for(local_stub)

st.session_state.setdefault("messages", [])
st.session_state.setdefault("session_id", uuid.uuid4().hex[:8])

st.sidebar.header("Credential vault")
vault = read_vault_row()
st.sidebar.markdown(
    f"connection `{vault['connection_id']}` · owner `{vault['user_id']}`"
)
st.sidebar.markdown(
    f"status **{vault['status']}** · secret file "
    + ("**present**" if vault["secret_present"] else "**missing**")
)
st.sidebar.caption(f"last used: {vault['last_used_at'] or 'never'}")
if vault.get("last_error"):
    st.sidebar.warning(vault["last_error"])

left, right = st.sidebar.columns(2)
if left.button("Revoke key", disabled=not vault["secret_present"]):
    revoke_key()
    st.rerun()
if right.button(
    "Restore key",
    disabled=bool(vault["secret_present"]) and vault["status"] == "active",
):
    restore_key()
    st.rerun()
if st.sidebar.button("Store a wrong key (401 demo)"):
    store_wrong_key()
    st.rerun()

st.sidebar.divider()
st.sidebar.caption(f"sessions: {runtime.session_label}")
st.sidebar.caption(f"user: {DEFAULT_USER_ID}")
if local_stub:
    server = stub()
    st.sidebar.caption(
        f"stub: {server.base_url} · "
        + (
            "enforcing api_key (wrong key → 401)"
            if server.enforces_api_key
            else "accepts any key"
        )
    )
    if server.requests:
        last_path, presented = server.requests[-1]
        st.sidebar.caption(f"last: {last_path} · api_key={presented}")
if st.sidebar.button("Clear conversation"):
    st.session_state.messages = []
    st.session_state.session_id = uuid.uuid4().hex[:8]
    st.rerun()

# --------------------------------------------------------------------- chat
st.title("🐾 Petstore chat")
st.caption(
    "Each tool call resolves `conn_petstore` through "
    "LocalVaultCredentialService → vault_auth → the tool. "
    "No API key appears in this process's code."
)

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"] or "_(no answer)_")
        for line in message.get("tools", []):
            st.caption(line)

if prompt := st.chat_input("Ask about the store — e.g. “show me the inventory”"):
    st.session_state.messages.append({"role": "user", "content": prompt, "tools": []})
    try:
        turn = asyncio.run(runtime.ask(prompt, session_id=st.session_state.session_id))
        tools = [f"↳ `{response[:180]}`" for response in turn.tool_responses]
        answer = turn.final_text or "_(no answer)_"
    except Exception as exc:  # noqa: BLE001 - surface it in the transcript
        tools = []
        answer = f"⚠️ {type(exc).__name__}: {exc}"
    st.session_state.messages.append(
        {"role": "assistant", "content": answer, "tools": tools}
    )
    st.rerun()

