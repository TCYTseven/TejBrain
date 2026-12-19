"""Round trip against the real deployed function. Runs only with TEJBRAIN_LIVE=1."""

import os
import uuid

import pytest

from tejbrain import TejBrain

pytestmark = pytest.mark.skipif(os.environ.get("TEJBRAIN_LIVE") != "1", reason="live test")


def test_round_trip():
    ds = f"_test_{uuid.uuid4().hex[:8]}"
    sid = f"_test_{uuid.uuid4().hex[:8]}"
    with TejBrain() as brain:
        assert brain.health()["ok"]
        brain.remember("Tej's favourite editor is Neovim with a lazy.nvim setup.", dataset=ds)
        brain.remember("The office plant is a fiddle-leaf fig named Gerald.", dataset=ds)
        try:
            hits = brain.recall("what text editor does Tej use?", dataset=ds)
            assert hits and "Neovim" in hits[0]["content"]
            brain.add_message(sid, "We are debugging the login page today.")
            ctx = brain.context("which editor?", session_id=sid, dataset=ds)
            assert "Neovim" in ctx["prompt"] and "login page" in ctx["prompt"]
        finally:
            assert brain.forget(dataset=ds) == 2
            brain.clear_session(sid)
