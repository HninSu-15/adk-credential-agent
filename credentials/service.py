"""ADK credential service backed by our own store.

`BaseCredentialService` has exactly two jobs:
  * load_credential  -> give ADK the credential for `auth_config.credential_key`
  * save_credential  -> store what the client just supplied (or delete it)

Everything ADK does around it (deciding when to call, building the request,
attaching the header) stays inside the framework. We only answer "where does
this secret live, and may this user use it?".
"""

from __future__ import annotations

import logging

from google.adk.agents.callback_context import CallbackContext
from google.adk.auth.auth_credential import AuthCredential, AuthCredentialTypes
from google.adk.auth.auth_tool import AuthConfig
from google.adk.auth.credential_service.base_credential_service import (
    BaseCredentialService,
)

from .store import FileCredentialStore

logger = logging.getLogger(__name__)


def _user_id_of(callback_context: CallbackContext) -> str | None:
    return getattr(callback_context, "user_id", None)


def _token_from(credential: AuthCredential) -> str | None:
    """Pull the raw token out of an ADK credential (API key or HTTP bearer)."""
    if credential.api_key:
        return credential.api_key
    http = credential.http
    if http and http.credentials and http.credentials.token:
        return http.credentials.token
    return None


class LocalVaultCredentialService(BaseCredentialService):
    """Per-user credential lookup backed by FileCredentialStore."""

    def __init__(self, store: FileCredentialStore) -> None:
        self._store = store

    async def load_credential(
        self,
        auth_config: AuthConfig,
        callback_context: CallbackContext,
    ) -> AuthCredential | None:
        key = auth_config.credential_key
        if not key:
            logger.debug("credential_key is empty; nothing to load")
            return None

        row = self._store.get_connection(key)
        if row is None:
            logger.info("no connection registered for %s", key)
            return None
        if row.get("status") != "active":
            logger.info("connection %s is %s; skipping", key, row.get("status"))
            return None

        # Ownership guard: without this line a user could use someone else's key.
        user_id = _user_id_of(callback_context)
        if row.get("user_id") != user_id:
            logger.warning(
                "connection %s belongs to another user; refusing (requested_by=%s)",
                key,
                user_id,
            )
            return None

        token = self._store.read_secret(row.get("secret_ref"))
        if not token:
            logger.warning("connection %s has no secret on disk", key)
            return None

        self._store.touch(key)
        logger.info("credential loaded: connection=%s secret_len=%d", key, len(token))
        return AuthCredential(auth_type=AuthCredentialTypes.API_KEY, api_key=token)

    async def save_credential(
        self,
        auth_config: AuthConfig,
        callback_context: CallbackContext,
    ) -> None:
        key = auth_config.credential_key
        if not key:
            raise ValueError("credential_key is empty; cannot save a credential")

        row = self._store.get_connection(key)
        user_id = _user_id_of(callback_context)
        if row is None:
            raise PermissionError(f"unknown connection {key}")
        if row.get("user_id") != user_id:
            raise PermissionError(
                f"connection {key} does not belong to user {user_id}"
            )

        credential = auth_config.exchanged_auth_credential
        if credential is None:  # ADK's "remove this credential" signal
            self._store.delete_secret(row.get("secret_ref"))
            self._store.mark(key, "revoked")
            logger.info("credential deleted: connection=%s", key)
            return

        token = _token_from(credential)
        if not token:
            raise ValueError(
                "no api_key/http token present in exchanged_auth_credential"
            )

        secret_ref = self._store.write_secret(key, token)
        self._store.mark(key, "active", error=None)
        row = self._store.get_connection(key) or {}
        if row.get("secret_ref") != secret_ref:
            self._store.upsert_connection(
                key,
                user_id=row.get("user_id", user_id),
                provider=row.get("provider", "unknown"),
                kind=row.get("kind", "api_key"),
                status="active",
                secret_ref=secret_ref,
            )
        logger.info(
            "credential saved: connection=%s secret_len=%d", key, len(token)
        )
