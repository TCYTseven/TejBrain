import json

import httpx
import pytest

from tejbrain import AsyncTejBrain, Settings, TejBrain, TejBrainError
from tejbrain.cli import build_parser, run

SETTINGS = Settings(url="https://example.test/functions/v1/tejbrain", api_key="tb_test")


def make_transport(seen: list, cls=httpx.MockTransport):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.headers["x-tejbrain-key"] == "tb_test"
        path = request.url.path.removeprefix("/functions/v1/tejbrain")
        body = json.loads(request.content) if request.content else {}
        if path == "/remember":
            return httpx.Response(201, json={"dataset": body["dataset"], "source_id": "s",
                                             "chunks": 1, "ids": ["m1"]})
        if path == "/recall":
            return httpx.Response(200, json={"query": body["query"], "results": [
                {"id": "m1", "dataset": "main", "content": "hi", "similarity": 0.9}]})
        if path == "/forget":
            return httpx.Response(200, json={"deleted": 2})
        if path == "/context":
            return httpx.Response(200, json={"prompt": "## Relevant memories\n- hi",
                                             "memories": [], "messages": []})
        if path == "/context/messages" and request.method == "GET":
            return httpx.Response(200, json={"messages": [{"role": "user", "content": "x"}]})
        return httpx.Response(401, json={"error": "invalid API key"})

    return cls(handler)


def test_remember_uses_default_dataset():
    seen = []
    brain = TejBrain(settings=SETTINGS, transport=make_transport(seen))
    out = brain.remember("hello", metadata={"tag": "t"})
    assert out["dataset"] == "main"
    sent = json.loads(seen[0].content)
    assert sent == {"content": "hello", "dataset": "main", "metadata": {"tag": "t"}}


def test_recall_and_context():
    seen = []
    brain = TejBrain(settings=SETTINGS, transport=make_transport(seen))
    assert brain.recall("hi")[0]["id"] == "m1"
    assert "min_similarity" not in json.loads(seen[0].content)
    assert brain.context("hi", session_id="s1")["prompt"].startswith("## Relevant")
    assert brain.messages("s1")[0]["content"] == "x"


def test_forget_requires_target():
    brain = TejBrain(settings=SETTINGS, transport=make_transport([]))
    with pytest.raises(ValueError):
        brain.forget()
    assert brain.forget(dataset="tmp") == 2


def test_errors_raise():
    brain = TejBrain(settings=SETTINGS, transport=make_transport([]))
    with pytest.raises(TejBrainError) as exc:
        brain.datasets()
    assert exc.value.status == 401


async def test_async_client():
    seen = []
    async with AsyncTejBrain(settings=SETTINGS, transport=make_transport(seen)) as brain:
        assert (await brain.remember("x", dataset="d"))["dataset"] == "d"
        assert len(await brain.recall("x")) == 1


def test_cli_dispatch():
    brain = TejBrain(settings=SETTINGS, transport=make_transport([]))
    args = build_parser().parse_args(["recall", "hi", "-k", "3"])
    assert run(args, brain)[0]["content"] == "hi"
    args = build_parser().parse_args(["forget", "--dataset", "tmp"])
    assert run(args, brain) == {"deleted": 2}


def test_settings_from_env(monkeypatch, tmp_path):
    monkeypatch.setattr("tejbrain.config.CONFIG_FILE", tmp_path / "missing")
    monkeypatch.setenv("TEJBRAIN_URL", "https://x.test/fn/")
    monkeypatch.setenv("TEJBRAIN_API_KEY", "k")
    s = Settings.load()
    assert s.url == "https://x.test/fn" and s.api_key == "k" and s.dataset == "main"
    monkeypatch.delenv("TEJBRAIN_API_KEY")
    with pytest.raises(ValueError):
        Settings.load()
