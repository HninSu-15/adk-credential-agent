"""Print the Petstore security map: securitySchemes + security per operation.

Run:
    .\.venv\Scripts\python.exe data\inspect_spec.py
"""

from __future__ import annotations

from pathlib import Path

import yaml

SPEC = Path(__file__).with_name("petstore_openapi.yaml")
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def scheme_names(requirements: list | None) -> list[str]:
    if not requirements:
        return ["<none>"]
    return [next(iter(req), "?") for req in requirements]


def main() -> int:
    spec = yaml.safe_load(SPEC.read_text(encoding="utf-8"))

    print("=== securitySchemes ===")
    for name, scheme in (spec.get("components", {}).get("securitySchemes") or {}).items():
        details = {k: v for k, v in scheme.items() if k != "flows"}
        print(f"  {name}: {details}")
        if "flows" in scheme:
            print(f"      flows: {list(scheme['flows'])}")

    global_security = spec.get("security")
    print(f"\n=== global security ===\n  {global_security}\n")

    print("=== operations ===")
    rows: list[tuple[str, str, str, str]] = []
    for path, item in (spec.get("paths") or {}).items():
        for method, operation in item.items():
            if method.lower() not in HTTP_METHODS:
                continue
            security = operation.get("security", global_security)
            rows.append(
                (
                    path,
                    method.upper(),
                    operation.get("operationId") or "-",
                    ",".join(scheme_names(security)),
                )
            )

    width = max((len(r[0]) for r in rows), default=10)
    for path, method, operation_id, names in rows:
        print(f"  {path:<{width}}  {method:<6}  {operation_id:<26}  {names}")

    print(f"\n{len(rows)} operations total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
