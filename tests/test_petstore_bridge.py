"""Step 5 tests: the toolset holds no key, and the bridge supplies it per call.

Pinned guarantees:
  * the trimmed spec still yields the five expected tools
  * the toolset is built with a connection id only -- every tool's
    `auth_credential` is None, so no key lives in code
  * `vault_auth` hands the stored key to the tool before the request is built
  * with nothing usable in the store the tool is short-circuited with an
    "error" dict -- never called bare, and never ADK's `{"pending": True}`
  * tools that are not ours pass through untouched
"""

from __future__ import annotations

import pytest

from credentials.service import LocalVaultCredentialService
from credentials.store import FileCredentialStore
from google.adk.auth.auth_credential import AuthCredential, AuthCredentialTypes
from tools.petstore import (
    CONNECTION_ID,
    EXPECTED_TOOLS,
    build_petstore_toolset,
    petstore_auth_config,
    vault_auth,
)

DEMO_USER = "demo-user"
DEMO_KEY = "special-key"


class FakeTool:
    """Stands in for a RestApiTool: only the attributes the bridge touches."""

    def __init__(self, credential_key: str | None = CONNECTION_ID) -> None:
        self.credential_key = credential_key
        self.auth_credential: AuthCredential | None = None
        self.configured: list[AuthCredential] = []

    def configure_auth_credential(self, credential: AuthCredential) -> None:
        self.auth_credential = credential
        self.configured.append(credential)


class FakeToolContext:
    """Stands in for ADK's ToolContext: `load_credential` + `user_id` only."""

    def __init__(
        self,
        credential: AuthCredential | None = None,
        service: LocalVaultCredentialService | None = None,
        user_id: str = DEMO_USER,
    ) -> None:
        self._credential = credential
        self._service = service
        self.user_id = user_id
        self.calls = 0
        self.seen_auth_config = None

    async def load_credential(self, auth_config):
        self.calls += 1
        self.seen_auth_config = auth_config
        if self._service is not None:
            return await self._service.load_credential(auth_config, self)
        return self._credential


def api_key_credential(value: str = DEMO_KEY) -> AuthCredential:
    return AuthCredential(auth_type=AuthCredentialTypes.API_KEY, api_key=value)


@pytest.fixture()
def seeded_service(tmp_path) -> LocalVaultCredentialService:
    """The real store + the real service, seeded exactly like credentials/seed.py."""
    store = FileCredentialStore(tmp_path / "store")
    secret_ref = store.write_secret(CONNECTION_ID, DEMO_KEY)
    store.upsert_connection(
        CONNECTION_ID, user_id=DEMO_USER, provider="petstore", secret_ref=secret_ref
    )
    return LocalVaultCredentialService(store)


# --------------------------------------------------------------------- toolset


async def test_toolset_builds_the_five_expected_tools():
    tools = await build_petstore_toolset().get_tools()
    assert {tool.name for tool in tools} == set(EXPECTED_TOOLS)


async def test_toolset_carries_the_connection_id():
    tools = await build_petstore_toolset().get_tools()
    assert all(tool.credential_key == CONNECTION_ID for tool in tools)


async def test_toolset_hardcodes_no_credential():
    """The whole point: no key in code, so every tool starts without one."""
    tools = await build_petstore_toolset().get_tools()
    assert all(tool.auth_credential is None for tool in tools)


def test_auth_config_names_the_connection_only():
    auth_config = petstore_auth_config()
    assert auth_config.credential_key == CONNECTION_ID
    assert auth_config.raw_auth_credential is None


# ---------------------------------------------------------------------- bridge


async def test_bridge_injects_the_stored_credential():
    tool = FakeTool()
    context = FakeToolContext(api_key_credential())

    assert await vault_auth(tool, {}, context) is None
    assert tool.auth_credential is not None
    assert tool.auth_credential.api_key == DEMO_KEY
    assert context.calls == 1
    assert context.seen_auth_config.credential_key == CONNECTION_ID


async def test_bridge_short_circuits_when_nothing_is_stored():
    tool = FakeTool()

    result = await vault_auth(tool, {}, FakeToolContext(None))

    assert isinstance(result, dict) and "error" in result
    assert "pending" not in result
    assert tool.auth_credential is None
    assert tool.configured == []


async def test_bridge_ignores_tools_of_other_connections():
    tool = FakeTool(credential_key=None)
    context = FakeToolContext(api_key_credential())

    assert await vault_auth(tool, {}, context) is None
    assert context.calls == 0
    assert tool.auth_credential is None


async def test_bridge_refuses_a_credential_that_is_not_an_api_key():
    tool = FakeTool()
    http_credential = AuthCredential(
        auth_type=AuthCredentialTypes.HTTP,
        http={"scheme": "bearer", "credentials": {"token": "abc"}},
    )

    result = await vault_auth(tool, {}, FakeToolContext(http_credential))

    assert isinstance(result, dict) and "error" in result
    assert tool.auth_credential is None


# ------------------------------------------- end-to-end minus the HTTP request


async def test_bridge_reads_through_the_real_service(seeded_service):
    tool = FakeTool()

    assert await vault_auth(tool, {}, FakeToolContext(service=seeded_service)) is None
    assert tool.auth_credential is not None
    assert tool.auth_credential.api_key == DEMO_KEY


async def test_bridge_refuses_another_users_stored_key(seeded_service):
    tool = FakeTool()
    context = FakeToolContext(service=seeded_service, user_id="someone-else")

    result = await vault_auth(tool, {}, context)

    assert isinstance(result, dict) and "error" in result
    assert tool.auth_credential is None
