"""Environment fixes required to run this project on this machine.

Problem found during setup:
    SSL_CERT_FILE=D:\\anaconda\\Library\\ssl\\cacert.pem   (file does NOT exist)

httpx -- used by ADK and LiteLLM -- reads SSL_CERT_FILE when building its SSL
context, so every HTTPS request fails with:

    FileNotFoundError: [Errno 2] No such file or directory

Call ``apply()`` (or import this module) before any network or LLM call.

Usage from a script in a sub-folder:

    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from env_setup import apply as apply_env_fixes
    apply_env_fixes()
"""

from __future__ import annotations

import os
from pathlib import Path

_SSL_VARS = ("SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")
_CAFILE_VARS = ("SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")


def apply(verbose: bool = False) -> list[str]:
    """Repair SSL env vars that point at files that do not exist.

    Returns:
        Human-readable descriptions of what was changed (empty when all was fine).
    """
    fallback: str | None
    try:
        import certifi

        fallback = certifi.where()
    except Exception:  # noqa: BLE001 - certifi is optional
        fallback = None

    changes: list[str] = []
    for var in _SSL_VARS:
        value = os.environ.get(var)
        if not value or Path(value).exists():
            continue
        if var in _CAFILE_VARS and fallback:
            os.environ[var] = fallback
            changes.append(f"{var}={value} (missing) -> {fallback}")
        else:
            os.environ.pop(var, None)
            changes.append(f"{var}={value} (missing) -> unset")

    # LiteLLM on Windows needs UTF-8 for its file I/O.
    os.environ.setdefault("PYTHONUTF8", "1")

    if verbose:
        for change in changes:
            print(f"[env_setup] fixed {change}")
    return changes


if __name__ == "__main__":
    apply(verbose=True)
    print("env_setup: OK")
