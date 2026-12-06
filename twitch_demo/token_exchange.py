"""Twitch app access token (OAuth 2.0 client-credentials grant).

No user, no consent screen, no redirect URI: the app identifies itself and gets a
short-lived token (~60 days for Twitch, but we still refresh on expiry).

Twitch differs from Spotify in two ways:
  * the token request carries client_id/client_secret as FORM parameters
    (not HTTP Basic auth)
  * every Helix call needs `Client-Id` in addition to `Authorization: Bearer …`
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Any

import httpx

TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TIMEOUT_SECONDS = 20.0
# Refresh a little early so a token cannot expire mid-request.
EXPIRY_MARGIN_SECONDS = 300

_cache: dict[str, Any] = {"token": None, "expires_at": 0.0}
_lock = asyncio.Lock()


def credentials() -> tuple[str, str]:
    """Reads the app credentials, raising a message the model can relay."""
    client_id = os.environ.get("TWITCH_CLIENT_ID", "").strip()
    client_secret = os.environ.get("TWITCH_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise RuntimeError(
            "TWITCH_CLIENT_ID / TWITCH_CLIENT_SECRET are missing. Create an app at "
            "https://dev.twitch.tv/console/apps and put both values in .env."
        )
    return client_id, client_secret


def token_request_params(client_id: str, client_secret: str) -> dict[str, str]:
    """The client-credentials body Twitch expects (form params, not Basic auth)."""
    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "grant_type": "client_credentials",
    }


def client_id_for_header() -> str:
    """`Client-Id` value for Helix calls; empty string when not configured."""
    return os.environ.get("TWITCH_CLIENT_ID", "").strip()


def clear_cache() -> None:
    """Drops the cached token (used after a 401, or by tests)."""
    _cache["token"] = None
    _cache["expires_at"] = 0.0


async def get_access_token(force_refresh: bool = False) -> str:
    """Returns a valid app token, fetching one only when needed.

    Args:
        force_refresh: Ignore the cache (call this after the API returns 401).

    Returns:
        The bearer token string.

    Raises:
        RuntimeError: The app credentials are missing or Twitch rejected them.
    """
    client_id, client_secret = credentials()

    async with _lock:
        now = time.time()
        if (
            not force_refresh
            and _cache["token"]
            and _cache["expires_at"] - EXPIRY_MARGIN_SECONDS > now
        ):
            return _cache["token"]

        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.post(
                TOKEN_URL,
                params=token_request_params(client_id, client_secret),
            )

        if response.status_code != 200:
            raise RuntimeError(
                "Twitch rejected the client credentials: "
                f"{response.status_code} {response.text[:200]}"
            )

        payload = response.json()
        token = payload.get("access_token")
        if not token:
            raise RuntimeError(f"Twitch returned no access_token: {payload}")

        _cache["token"] = token
        _cache["expires_at"] = now + float(payload.get("expires_in", 3600))
        return token
