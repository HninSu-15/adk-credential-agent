"""A stdlib stand-in for petstore3.swagger.io, which 403s this network.

Used by the Streamlit UI so the chat can show a real tool call (and a real
`api_key` header on the wire) without a reachable Petstore. No third-party
dependency: `http.server` only, so it can run inside the Streamlit process.

`simple_openapi_demo.py` deliberately keeps its own copy: that file is meant to
be readable top-to-bottom as a single example.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "data" / "petstore_trimmed.yaml"

INVENTORY = {"available": 7, "pending": 2, "sold": 3}
ORDER = {"id": 3, "petId": 1, "quantity": 2, "status": "approved"}


class _PetstoreHandler(BaseHTTPRequestHandler):
    """Answers the trimmed spec's operations and records every request."""

    requests: list[tuple[str, str]] = []

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        type(self).requests.append(
            (self.path, self.headers.get("api_key", "<absent>"))
        )
        if self.path.rstrip("/").endswith("/store/inventory"):
            payload = INVENTORY
        elif "/store/order/" in self.path:
            payload = ORDER
        else:
            payload = {"message": f"stub has no route for {self.path}"}
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # keep console output readable
        pass


@dataclass
class StubServer:
    """A running stub; `port` is fixed so it survives UI script reruns."""

    server: ThreadingHTTPServer
    port: int
    handler: type

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def requests(self) -> list[tuple[str, str]]:
        return self.handler.requests

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def start_stub(port: int = 0) -> StubServer:
    """Starts the stub in a daemon thread; port 0 picks a free port."""
    handler = type("StubPetstore", (_PetstoreHandler,), {"requests": []})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return StubServer(server=server, port=server.server_address[1], handler=handler)


def spec_with_base_url(base_url: str, spec_path: Path | str = SPEC_PATH) -> str:
    """The trimmed spec, repointed at `base_url`, as a YAML string."""
    spec = yaml.safe_load(Path(spec_path).read_text(encoding="utf-8"))
    spec["servers"] = [{"url": base_url}]
    return yaml.safe_dump(spec, sort_keys=False, allow_unicode=True)
