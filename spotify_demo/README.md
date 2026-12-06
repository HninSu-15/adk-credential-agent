# spotify_demo — OAuth 2.0 **client credentials** (app-only, no user consent)

A standalone agent that authenticates as an **application**, not a user: it gets a
short-lived token from Spotify with `client_id`/`client_secret` and reads only the
**public catalog**. No login, no consent screen, no redirect URI.

| | `oauth_demo/` (authorization code) | `spotify_demo/` (this folder) |
|---|---|---|
| Who authenticates | the **user** | the **app** |
| Consent screen | ✅ | ❌ none |
| Redirect URI | ✅ required | ❌ none |
| Token | user token + refresh | app token, ~1 h, re-request |
| Data | the user's GitHub data | public music catalog |

## One-time setup

1. <https://developer.spotify.com/dashboard> → **Create app**
   - Name: `atenxion-spotify-demo`
   - Redirect URI: `http://localhost:8080/callback` — **required by the form, unused here**
   - APIs: Web API
2. Copy **Client ID** → **View client secret**
3. Put both in the repo `.env` (gitignored):

```
SPOTIFY_CLIENT_ID=...
SPOTIFY_CLIENT_SECRET=...
```

## Run

```powershell
cd D:\adk_credential_agent
.\.venv\Scripts\python.exe -m google.adk.cli web . --port 8002
```

Open <http://127.0.0.1:8002> → choose **spotify_demo** → ask:

- *"find songs by Taylor Swift"* → `search`
- *"what's new this week?"* → `new_releases`
- *"tell me about artist <id>"* → `get_artist`

You should get real track/album names with **no consent prompt**.

## Tools

| Tool | Endpoint | Notes |
|---|---|---|
| `search` | `GET /v1/search` | `type=track,artist,album`, `market=US`, `limit=5` |
| `new_releases` | `GET /v1/browse/new-releases` | `country=US`, `limit=5` |
| `get_artist` | `GET /v1/artists/{id}` | id taken from a search result |

Not available with an app token: your profile, playlists, saved tracks, playback.

## How the token is handled

`token_exchange.get_access_token()`
1. reads `SPOTIFY_*` from the environment,
2. POSTs `grant_type=client_credentials` to `https://accounts.spotify.com/api/token`
   with **HTTP Basic** auth,
3. caches `{token, expires_at}` and refreshes ~2 min early.

`agent.inject_bearer` (a `before_tool_callback`) attaches it as
`Authorization: Bearer …` before each Spotify call — needed because
`OpenAPIToolset` exposes no `get_auth_config()` in ADK 2.15.1, so ADK's own
exchanger is never reached and the tool would otherwise report *pending*.

## Troubleshooting

| Symptom | Cause |
|---|---|
| `Could not obtain a Spotify app token: … 400 invalid_client` | wrong client id/secret, or the app was deleted |
| `SPOTIFY_CLIENT_ID … missing` | `.env` not filled / server not restarted |
| `401` from the API | token expired and cached — restart, or the app lost access |
| Empty search results | Spotify limits CC search for some queries; try an artist name |

## Notes

- Read-only, three endpoints on purpose: this is an auth-flow demo
- Tokens live only in process memory — restart = new token, no user impact
- No secrets are committed: `git check-ignore -v .env` proves it
