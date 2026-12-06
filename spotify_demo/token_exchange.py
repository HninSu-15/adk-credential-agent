"""Spotify app-only access token (OAuth 2.0 client-credentials grant).

No user, no consent screen, no redirect URI: the app proves who it is with
client_id/client_secret and receives a short-lived token (Spotify: ~1 hour).
There is no refresh token -- when it expires we simply ask again.

The secret never leaves the process: it is read from the environment and used
once per token request in an HTTP Basic header.
"""

from __future__ import annotations

import asyncio
import base64
import os
import time
from typing import Any

import httpx

TOKEN_URL = "https://accounts.spotify.com/api/token"
TIMEOUT_SECONDS = 20.0
# Refresh a little early so a token cannot expire mid-request.
EXPIRY_MARGIN_SECONDS = 120

_cache: dict[str, Any] = {"token": None, "expires_at": 0.0}
_lock = asyncio.Lock()


def credentials() -> tuple[str, str]:
    """Reads the app credentials, raising a message the model can relay."""
    client_id = os.environ.get("SPOTIFY_CLIENT_ID", "").strip()
    client_secret = os.environ.get("SPOTIFY_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        raise RuntimeError(
            "SPOTIFY_CLIENT_ID / SPOTIFY_CLIENT_SECRET are missing. Create an app "
            "at https://developer.spotify.com/dashboard and put both values in .env."
        )
    return client_id, client_secret


def basic_auth_header(client_id: str, client_secret: str) -> str:
    """Spotify's token endpoint expects HTTP Basic, not form-body credentials."""
    raw = f"{client_id}:{client_secret}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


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
        RuntimeError: The app credentials are missing or Spotify rejected them.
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
                headers={
                    "Authorization": basic_auth_header(client_id, client_secret),
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={"grant_type": "client_credentials"},
            )

        if response.status_code != 200:
            raise RuntimeError(
                "Spotify rejected the client credentials: "
                f"{response.status_code} {response.text[:200]}"
            )

        payload = response.json()
        token = payload.get("access_token")
        if not token:
            raise RuntimeError(f"Spotify returned no access_token: {payload}")

        _cache["token"] = token
        _cache["expires_at"] = now + float(payload.get("expires_in", 3600))
        return token
