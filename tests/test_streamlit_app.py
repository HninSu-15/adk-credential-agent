"""Smoke test: the Streamlit script renders, no browser required.

`streamlit run` alone only proves the server starts -- the script executes when a
session connects. `AppTest` runs it in-process, which is what catches import or
wiring errors in streamlit_chat.py (and would catch a broken runtime_for()).

No LLM call is made: the script only builds the agent and renders.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def test_app_renders_without_exception():
    app = AppTest.from_file(str(ROOT / "streamlit_chat.py"), default_timeout=180)
    app.run()

    assert not app.exception, [e.value for e in app.exception]
    assert app.title[0].value == "🐾 Petstore chat"
    # The vault panel is the demo's control surface.
    assert any("Credential vault" in str(h.value) for h in app.sidebar.header)
    # Both vault actions exist and one of them is actionable.
    labels = [b.label for b in app.sidebar.button]
    assert "Revoke key" in labels
    assert "Restore key" in labels
    assert "Clear conversation" in labels
