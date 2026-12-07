# ADK Credential Demos

Hands-on demos of **every authentication type** an ADK (Agent Development Kit) tool can use —
API key, OAuth2 authorization code, and OAuth2 client credentials — each as a small agent you
can chat with. Built on **google-adk 2.15.1**, **DeepSeek** (via LiteLLM) and **OpenAPI toolsets**.

The point of the repo is to show, side by side: *who authenticates* (user vs app), *where the
credential lives* (vault vs code vs token), and *what breaks* when it is wrong.

---

## The four demos

| Folder | Auth type | Who authenticates | Runs with | What it shows |
|---|---|---|---|---|
| `app/` + `streamlit_chat.py` | **API key** via a custom credential service | the app | Streamlit UI / CLI | a file vault, per-user ownership, revoke/restore, audit — no secret in code or logs |
| `oauth_demo/` | **OAuth2 authorization code** | the **user** | `adk web` | real consent screen, code → token exchange, then GitHub data |
| `spotify_demo/` | **OAuth2 client credentials** | the **app** | `adk web` | app token, no consent; blocked by Spotify's Premium-owner rule (403) |
| `twitch_demo/` | **OAuth2 client credentials** | the **app** | `adk web` | app token **+ `Client-Id` header**, free access, real stream data |

Extra files: `smoke_llm.py` (model-only smoke test), `simple_openapi_demo.py` (the plain
docs-style API-key example), `check_install.py`, `data/` (spec download/trim scripts),
`tests/` (54 tests).

---

## Requirements

- **Python 3.11+** (this project was built on 3.11.5)
- A **DeepSeek API key** (the model is `LiteLlm("deepseek/deepseek-chat")`)
- Optional keys for the OAuth demos (GitHub / Spotify / Twitch) — see each folder's README

## Setup

```powershell
cd adk_credential_agent
py -3.12 -m venv .venv                      # if you don't have one
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Create `.env` (never committed)

Put your keys in a `.env` file in the repo root — it is git-ignored:

```
DEEPSEEK_API_KEY=sk-...
PYTHONUTF8=1

# optional, only for the demo you want to run
GITHUB_CLIENT_ID=
GITHUB_CLIENT_SECRET=
SPOTIFY_CLIENT_ID=
SPOTIFY_CLIENT_SECRET=
TWITCH_CLIENT_ID=
TWITCH_CLIENT_SECRET=
```

Verify nothing secret is tracked:

```powershell
git ls-files | Select-String -Pattern '\.env$|secrets/|connections\.json|sessions\.db|\.adk/'
```

---

## 1. Petstore agent — API key from a vault (Streamlit)

```powershell
# once: seed the demo connection (writes store/secrets/conn_petstore.txt)
.\.venv\Scripts\python.exe credentials\seed.py

# run the chat UI
.\.venv\Scripts\python.exe -m streamlit run streamlit_chat.py
```

Open <http://localhost:8501> and ask *"show me the store inventory"*.

In the sidebar you can **Revoke key**, **Restore key**, **Store a wrong key (401 demo)** and
toggle the **local Petstore stub** (ON by default, because `petstore3.swagger.io` may be blocked
on your network). Watch `last used` in the vault panel update after a successful call.

CLI alternative (scripted, prints `CLI_OK`):

```powershell
.\.venv\Scripts\python.exe run_cli.py --local
```

## 2–4. OAuth demos — ADK's own web UI

```powershell
.\.venv\Scripts\python.exe -m google.adk.cli web . --port 8000
```

Open <http://127.0.0.1:8000> and pick an agent from the dropdown:

- **`oauth_demo`** → *"who am I on GitHub?"* → click the **Authorize** link in the auth card →
  approve → you get your real GitHub login and repositories.
  Needs a GitHub OAuth App with redirect URI **`http://127.0.0.1:8000/dev-ui/`**.
- **`spotify_demo`** → *"find songs by Taylor Swift"* → app-only token, **no consent screen**.
  Needs a Spotify app; note Spotify now requires the **app owner to have Premium** (you'll see a
  403 otherwise).
- **`twitch_demo`** → *"who's live playing Minecraft?"* → app-only token, **no consent screen**,
  free. Needs a Twitch app (account must have **2FA** enabled; choose **Confidential** client type).

Each folder's `README.md` has the exact provider setup steps and troubleshooting.

---

## Run the tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

54 tests, all offline (no network, no real credentials): vault behaviour, the auth bridges,
the local stub's 401 path, and each OpenAPI spec producing the expected tools.

---

## Project layout

```
app/            agent wiring shared by CLI and UI (runtime.py), local Petstore stub
credentials/    FileCredentialStore + LocalVaultCredentialService + seed
tools/          Petstore toolset + vault auth bridge
oauth_demo/     GitHub OAuth2 authorization-code agent (adk web)
spotify_demo/   Spotify client-credentials agent (adk web)
twitch_demo/    Twitch client-credentials agent (adk web)
data/           Petstore spec + fetch/trim/inspect/verify scripts
tests/          54 offline tests
streamlit_chat.py · run_cli.py · simple_openapi_demo.py · smoke_llm.py
```

---

## Things worth knowing

- **ADK 2.15.1 is pinned.** `OpenAPIToolset` does not expose `get_auth_config()`, so ADK's own
  credential pipeline never runs for OpenAPI tools — each demo ships a small
  `before_tool_callback` bridge that supplies the credential. Upgrading ADK may change this.
- **`adk web` always uses `InMemoryCredentialService`**, which is why the vault-backed Petstore
  agent runs under Streamlit/CLI instead of `adk web`.
- **Authentication ≠ authorization:** Spotify answers `403 "premium subscription required for the
  app owner"` even though the token is perfectly valid.
- **`127.0.0.1` and `localhost` are different strings** to OAuth providers; redirect URIs must
  match exactly, including the port.
- **No secrets are committed.** `.env`, `store/secrets/`, `store/connections.json`,
  `store/sessions.db` and `**/.adk/` (OAuth tokens) are all git-ignored.

For real deployments, replace `FileCredentialStore` with a managed secret store
(HashiCorp Vault, AWS Secrets Manager, Azure Key Vault, GCP Secret Manager) — the service
interface stays the same.
