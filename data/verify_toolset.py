"""Step 2 gate: prove the trimmed spec builds a working ADK OpenAPIToolset.

No network calls, no LLM, no API key: this only parses the spec and builds tools.

Run:
    .\.venv\Scripts\python.exe data\verify_toolset.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from env_setup import apply as apply_env_fixes  # noqa: E402

apply_env_fixes()

from google.adk.tools.openapi_tool.auth.auth_helpers import (  # noqa: E402
    token_to_scheme_credential,
)
from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import (  # noqa: E402
    OpenAPIToolset,
)

SPEC = Path(__file__).with_name("petstore_trimmed.yaml")


async def main() -> int:
    spec_text = SPEC.read_text(encoding="utf-8")

    auth_scheme, auth_credential = token_to_scheme_credential(
        "apikey", "header", "api_key", "special-key"
    )

    toolset = OpenAPIToolset(
        spec_str=spec_text,
        spec_str_type="yaml",
        auth_scheme=auth_scheme,
        auth_credential=auth_credential,
    )

    tools = await toolset.get_tools()
    names = sorted(tool.name for tool in tools)

    print(f"tools built: {len(names)}")
    for name in names:
        print(f"  - {name}")

    # ADK converts operationId -> snake_case tool names.
    expected = {
        "get_inventory",
        "get_order_by_id",
        "get_user_by_name",
        "login_user",
        "logout_user",
    }
    missing = expected - set(names)
    extra = set(names) - expected

    if missing:
        print(f"FAIL missing tools: {sorted(missing)}")
        return 1
    if extra:
        print(f"WARN unexpected tools: {sorted(extra)}")
    print("TOOLSET_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
