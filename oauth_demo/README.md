# oauth_demo — GitHub OAuth2 (authorization code) demo agent

A **standalone** agent that proves the interactive OAuth flow, hosted by ADK's own
web UI. It is deliberately separate from `app/`:

| | `app/` (vault agent) | `oauth_demo/` (this folder) |
|---|---|---|
| Credential source | `LocalVaultCredentialService` (custom) | ADK's `InMemoryCredentialService` (supplied by `adk web`) |
| Token storage | `store/secrets/` | session state (lost on restart) |
| Auth type | static API key | **OAuth2 authorization code** |
| UI | `streamlit_chat.py` / `run_cli.py` | `adk web` |

## One-time setup

1. GitHub → **Settings → Developer settings → OAuth Apps → New OAuth App**
   - Application name: `atenxion-oauth-demo`
   - Homepage URL: `http://localhost:8000`
   - **Redirect URI: `http://127.0.0.1:8000/dev-ui/`**  ← ADK's web UI uses this
   - Optionally add a second: `http://localhost:8080/oauth2callback`
   - Leave **“Allow wildcard matching”** and **“Enable Device Flow”** unticked
2. Copy the **Client ID**, generate a **Client secret**
3. Put both in the repo's `.env` (gitignored):

```
GITHUB_CLIENT_ID=...
GITHUB_CLIENT_SECRET=...
```

> The redirect URI must match **exactly**: `127.0.0.1` ≠ `localhost`, and the port
> is part of the string. Run the server on port 8000.

## Run

```powershell
cd D:\adk_credential_agent
.\.venv\Scripts\python.exe -m google.adk.cli web .
```

Open <http://localhost:8000> → choose **oauth_demo** → ask *"who am I on GitHub?"*

## What should happen

1. The agent calls `get_authenticated_user`
2. The UI shows an **auth card** with the GitHub *Authorize* link
3. Click → sign in → **Authorize**
4. Browser lands on `http://localhost:8080/oauth2callback?code=...` — the page
   errors (**expected**, nothing listens there). **Copy the full URL** and paste it
   into the auth response field
5. ADK exchanges the code at `https://github.com/login/oauth/access_token`
6. Tool retries with `Authorization: Bearer <token>` → your real login name
7. Ask *"list my 3 latest repos"* → **no new consent** (token is cached in session)

## Tools exposed

| Tool | Operation | Scope |
|---|---|---|
| `get_authenticated_user` | `GET /user` | `read:user` |
| `list_my_repos` | `GET /user/repos?per_page=&sort=` | `read:user` (public repos) |

Private repos would need the broad `repo` scope — GitHub has no read-only repo scope.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `redirect_uri_mismatch` | Callback URL must match **exactly** `http://localhost:8080/oauth2callback` |
| `invalid_client` | `client_id`/`client_secret` wrong or `.env` not reloaded — restart the server |
| Token exchange fails / can't parse response | GitHub's token endpoint defaults to `application/x-www-form-urlencoded`; it needs `Accept: application/json`. If this bites, use a local token proxy that adds the header, or repeat the demo with Google (which returns JSON) |
| RuntimeError about missing env vars | Fill `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` in `.env` |
| Port busy | `--port 8001` (and update the Homepage URL) |
| `app/` also listed in the UI | Ignore it — the vault agent needs a custom credential service, which `adk web` does not provide |

## Limits of this demo

- Tokens live in **session state** → restart the server or open a new session and you consent again
- Read-only, two endpoints on purpose: this is an auth-flow test, not a GitHub product
- No custom credential service, no vault, no audit trail — that is the *other* agent's job
