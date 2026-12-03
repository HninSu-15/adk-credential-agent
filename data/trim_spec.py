"""Trim the Petstore spec to operations that never require OAuth.

Reality of the Petstore spec (verified with data/inspect_spec.py):
  * getInventory             -> api_key only                  (the static-key case)
  * getPetById               -> api_key AND petstore_auth      (OAuth dependency!)
  * findPetsByStatus / addPet-> petstore_auth                  (OAuth)
  * placeOrder / loginUser   -> no security at all
  * petstore_auth            -> OAuth2 implicit, needs a consent flow

This demo configures only `api_key`, so any operation whose security mentions
`petstore_auth` must go -- otherwise ADK exposes a tool it can never authenticate.

Kept: operations whose security is a subset of {api_key}, and (by default) only
GET operations, so the demo cannot mutate data on the public petstore server.

Run:
    .\.venv\Scripts\python.exe data\trim_spec.py
"""

from __future__ import annotations

from pathlib import Path

import yaml

SRC = Path(__file__).with_name("petstore_openapi.yaml")
DEST = Path(__file__).with_name("petstore_trimmed.yaml")
KEEP_SCHEME = "api_key"
KEEP_METHODS = {"get"}  # read-only demo: never mutate the public petstore server
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def main() -> int:
    spec = yaml.safe_load(SRC.read_text(encoding="utf-8"))
    global_security = spec.get("security")

    kept_paths: dict[str, dict] = {}
    dropped: list[str] = []

    for path, item in (spec.get("paths") or {}).items():
        for method, operation in item.items():
            if method.lower() not in HTTP_METHODS:
                continue
            security = operation.get("security", global_security) or []
            names = {next(iter(req), None) for req in security} - {None}
            # Keep only when every scheme the operation needs is one we configured.
            if names <= {KEEP_SCHEME} and method.lower() in KEEP_METHODS:
                kept_paths.setdefault(path, {})[method] = operation
            else:
                dropped.append(
                    f"{method.upper():<6} {path:<28} {operation.get('operationId', '-')}"
                    f"  [{','.join(sorted(n for n in names if n)) or 'none'}]"
                )

    if not kept_paths:
        print("ERROR: nothing was kept -- check the source spec's security sections.")
        return 1

    trimmed = dict(spec)
    trimmed["paths"] = kept_paths
    trimmed.pop("security", None)  # rely on per-operation security only

    # Keep only the scheme we actually configure, so ADK cannot pick up petstore_auth.
    schemes = (trimmed.get("components") or {}).get("securitySchemes") or {}
    trimmed.setdefault("components", {})["securitySchemes"] = {
        KEEP_SCHEME: schemes[KEEP_SCHEME]
    }

    DEST.write_text(
        yaml.safe_dump(trimmed, sort_keys=False, allow_unicode=True, width=100),
        encoding="utf-8",
    )

    print("=== kept operations ===")
    for path, item in kept_paths.items():
        for method, operation in item.items():
            print(f"  {method.upper():<6} {path:<24} {operation.get('operationId', '-')}")

    print("\n=== dropped operations ===")
    for line in dropped:
        print(f"  {line}")

    text = DEST.read_text(encoding="utf-8")
    oauth_refs = text.count("petstore_auth")
    print(f"\nsaved -> {DEST}")
    print(f"bytes={len(text):,}  kept={sum(len(v) for v in kept_paths.values())}"
          f"  dropped={len(dropped)}  'petstore_auth' refs={oauth_refs}")

    if oauth_refs:
        print("ERROR: trimmed spec still references petstore_auth.")
        return 1
    print("TRIM_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
