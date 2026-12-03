"""Step 1 gate: verify the ADK 2.15.1 environment is usable for this demo.

Run with the project venv:
    .\.venv\Scripts\python.exe check_install.py

Checks (no network, no LLM calls, no API key required):
  1. Python >= 3.11
  2. google-adk and litellm importable, with versions printed
  3. The exact ADK classes this demo relies on are importable
  4. token_to_scheme_credential() builds a working (scheme, credential) pair
  5. LiteLlm(...) constructs (model object only -- no request is sent)
"""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ""


RESULTS: list[Check] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append(Check(name=name, ok=ok, detail=detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" -> {detail}" if detail else ""))


def version_of(dist: str) -> str:
    from importlib import metadata

    try:
        return metadata.version(dist)
    except metadata.PackageNotFoundError:
        return "NOT INSTALLED"


def main() -> int:
    print("=" * 68)
    print("ADK + DeepSeek + Petstore demo :: environment check (Step 1)")
    print("=" * 68)

    # 1. Python version -----------------------------------------------------
    py_ok = sys.version_info >= (3, 11)
    record(
        "Python >= 3.11",
        py_ok,
        f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
    )

    # 2. Package versions ---------------------------------------------------
    adk_version = version_of("google-adk")
    litellm_version = version_of("litellm")
    record("google-adk installed", adk_version != "NOT INSTALLED", adk_version)
    record("litellm installed", litellm_version != "NOT INSTALLED", litellm_version)
    record("google-adk is 2.15.1", adk_version == "2.15.1", adk_version)

    # 3. Imports the demo depends on ---------------------------------------
    imports = [
        ("google.adk.agents", "LlmAgent"),
        ("google.adk.runners", "Runner"),
        ("google.adk.models.lite_llm", "LiteLlm"),
        (
            "google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset",
            "OpenAPIToolset",
        ),
        ("google.adk.tools.openapi_tool.auth.auth_helpers", "token_to_scheme_credential"),
        ("google.adk.auth.auth_credential", "AuthCredential"),
        ("google.adk.auth.auth_credential", "AuthCredentialTypes"),
        (
            "google.adk.auth.credential_service.base_credential_service",
            "BaseCredentialService",
        ),
        (
            "google.adk.auth.credential_service.in_memory_credential_service",
            "InMemoryCredentialService",
        ),
        (
            "google.adk.auth.credential_service.session_state_credential_service",
            "SessionStateCredentialService",
        ),
        ("google.adk.sessions", "InMemorySessionService"),
    ]

    for module_name, symbol in imports:
        try:
            module = __import__(module_name, fromlist=[symbol])
            getattr(module, symbol)
            record(f"import {module_name}.{symbol}", True)
        except Exception as exc:  # noqa: BLE001 - report anything that breaks
            record(f"import {module_name}.{symbol}", False, f"{type(exc).__name__}: {exc}")

    # 4. The API-key helper used by the Petstore toolset --------------------
    try:
        from fastapi.openapi.models import APIKey

        from google.adk.auth.auth_credential import AuthCredentialTypes
        from google.adk.tools.openapi_tool.auth.auth_helpers import (
            token_to_scheme_credential,
        )

        scheme, credential = token_to_scheme_credential(
            "apikey", "header", "api_key", "special-key"
        )
        scheme_name = getattr(scheme, "name", None) or getattr(scheme, "name_", None)
        location = getattr(scheme, "in_", None) or getattr(scheme, "in", None)
        ok = (
            isinstance(scheme, APIKey)
            and scheme_name == "api_key"
            and credential.auth_type == AuthCredentialTypes.API_KEY
        )
        record(
            "token_to_scheme_credential('apikey', 'header', 'api_key', ...)",
            bool(ok),
            f"scheme={type(scheme).__name__}, in={location}, name={scheme_name}, "
            f"auth_type={credential.auth_type}",
        )
    except Exception as exc:  # noqa: BLE001
        record("token_to_scheme_credential(...)", False, f"{type(exc).__name__}: {exc}")

    # 5. LiteLlm object construction (no API call, no key needed) -----------
    try:
        from google.adk.models.lite_llm import LiteLlm

        model = LiteLlm(model="deepseek/deepseek-chat")
        record(
            "LiteLlm(model='deepseek/deepseek-chat') constructs",
            model.model == "deepseek/deepseek-chat",
            f"model={model.model}",
        )
    except Exception as exc:  # noqa: BLE001
        record("LiteLlm(...) constructs", False, f"{type(exc).__name__}: {exc}")

    # Summary ---------------------------------------------------------------
    failed = [c for c in RESULTS if not c.ok]
    print("-" * 68)
    print(f"{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    if failed:
        print("FAILED:")
        for check in failed:
            print(f"  - {check.name}: {check.detail}")
        print("ENVIRONMENT_NOT_READY")
        return 1
    print("ENVIRONMENT_READY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
