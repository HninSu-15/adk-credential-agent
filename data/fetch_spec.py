"""Download the Swagger Petstore (OpenAPI 3) spec into data/.

Source order:
  1. the swagger-api/swagger-petstore repo (stable, always available)
  2. the live petstore3.swagger.io endpoint (can rate-limit / 403)

Run:
    .\.venv\Scripts\python.exe data\fetch_spec.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from env_setup import apply as apply_env_fixes  # noqa: E402

apply_env_fixes(verbose=True)

import httpx  # noqa: E402

SOURCES = (
    "https://raw.githubusercontent.com/swagger-api/swagger-petstore/master/"
    "src/main/resources/openapi.yaml",
    "https://petstore3.swagger.io/api/v3/openapi.yaml",
)

DEST = Path(__file__).with_name("petstore_openapi.yaml")


def main() -> int:
    for url in SOURCES:
        try:
            response = httpx.get(url, timeout=30.0, follow_redirects=True)
            response.raise_for_status()
            DEST.write_text(response.text, encoding="utf-8")
            print(f"OK   {url}")
            print(f"     saved {len(response.text):,} chars -> {DEST}")
            return 0
        except Exception as exc:  # noqa: BLE001 - try the next source
            print(f"FAIL {url} -> {type(exc).__name__}: {exc}")
    print("ERROR: could not download the spec from any source.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
