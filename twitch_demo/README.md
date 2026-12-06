# twitch_demo — OAuth 2.0 **client credentials** on Twitch Helix (app-only)

A standalone agent where the **app** authenticates (no user login, no consent
screen, no redirect URI) and reads public Twitch data.

| | `oauth_demo/` | `spotify_demo/` | `twitch_demo/` |
|---|---|---|---|
| Flow | authorization code | client credentials | client credentials |
| User consent | ✅ | ❌ | ❌ |
| Redirect URI | ✅ | ❌ | ❌ (form asks for one, unused) |
| Extra header | — | — | **`Client-Id`** |
| Token request | code exchange | HTTP **Basic** auth | **form** parameters |

## One-time setup

1. <https://dev.twitch.tv/console/apps> → **Register Your Application**
   - Name: `atenxion-twitch-demo`
   - OAuth Redirect URL: `http://localhost:8080/callback` (required by the form, **unused**)
   - Category: any
2. Copy **Client ID** → **New Secret** → copy
3. Put both in the repo `.env` (gitignored):

```
TWITCH_CLIENT_ID=...
TWITCH_CLIENT_SECRET=...
```

## Run

```powershell
cd D:\adk_credential_agent
.\.venv\Scripts\python.exe -m google.adk.cli web . --port 8000
```

Open <http://127.0.0.1:8000> → choose **twitch_demo** → ask:

- *"what's trending on Twitch?"* → `get_top_games`
- *"who's live playing Minecraft?"* → `get_streams`
- *"tell me about streamer shroud"* → `get_users`

Real stream titles, viewer counts and channel names — **no consent prompt**.

## Tools

| Tool | Endpoint | Notes |
|---|---|---|
| `get_top_games` | `GET /helix/games/top` | `first=5` |
| `get_streams` | `GET /helix/streams` | `game_id`, `user_login`, `first=5` |
| `get_users` | `GET /helix/users` | `login` (required) |

Not available with an app token: your follows/subscriptions, chat, channel points,
moderation — those need user authorization.

## How the token is handled

`token_exchange.get_access_token()`
1. reads `TWITCH_*` from the environment,
2. POSTs to `https://id.twitch.tv/oauth2/token` with **form parameters**
   (`client_id`, `client_secret`, `grant_type=client_credentials`),
3. caches `{token, expires_at}` and refreshes ~5 min early.

`agent.inject_bearer` attaches `Authorization: Bearer …`, and
`agent.client_id_header` (a `header_provider`) adds `Client-Id` — Helix rejects
requests missing either one.

## Troubleshooting

| Symptom | Cause |
|---|---|
| `401 Unauthorized` | token expired/invalid — restart (cache is in memory) |
| `400 Client-Id header missing` | `TWITCH_CLIENT_ID` not in `.env` when the server started |
| `Could not obtain a Twitch app token: … 400` | wrong client id/secret, or app deleted |
| Empty `data` arrays | valid request, nothing live for that game/login |

## Notes

- Read-only, three endpoints: this is an auth-flow demo
- Unlike Spotify, Twitch needs **no paid subscription** for app access
- No secrets are committed: `git check-ignore -v .env` proves it
