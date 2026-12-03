"""Make the project root importable for pytest (so `credentials.*` resolves).

Also applies this machine's environment fixes (see env_setup.py): httpx reads
SSL_CERT_FILE whenever it builds a client -- including for plain HTTP, which is
easy to miss -- and on this machine that variable points at a cacert.pem that
does not exist. Without the fix, the first test that executes an OpenAPI tool
raises FileNotFoundError instead of exercising the code under test.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from env_setup import apply as _apply_env_fixes  # noqa: E402

_apply_env_fixes()

