import httpx
import pytest

from disha import openai_client as oc


class R:
    def __init__(self, code, body=None, headers=None):
        self.status_code, self._b, self.headers, self.text = code, body, headers or {}, str(body)

    def json(self):
        return self._b


OK = {"choices": [{"message": {"role": "assistant", "content": "hi"}}]}
BUSY = {"error": {"message": "The model is overloaded. Please try again later."}}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setenv("LLM_MIN_INTERVAL", "0")
    monkeypatch.setattr(oc.time, "sleep", lambda s: None)
    oc._cooldown.clear()


def script(monkeypatch, steps):
    seen = []

    def post(url, **kw):
        seen.append(kw["json"]["model"])
        return steps.pop(0)
    monkeypatch.setattr(oc.httpx, "post", post)
    return seen


def test_default_model_is_3_8_flash(monkeypatch):
    seen = script(monkeypatch, [R(200, OK)])
    assert oc.chat([{"role": "user", "content": "x"}])["content"] == "hi"
    assert seen == ["gemini-3.8-flash"]


def test_retries_503_then_succeeds_on_same_model(monkeypatch):
    seen = script(monkeypatch, [R(503, BUSY), R(503, BUSY), R(200, OK)])
    assert oc.chat([])["content"] == "hi"
    assert seen == ["gemini-3.8-flash"] * 3


def test_falls_back_to_next_model(monkeypatch):
    seen = script(monkeypatch, [R(503, BUSY)] * 3 + [R(200, OK)])
    assert oc.chat([])["content"] == "hi"
    assert seen[-1] == "gemini-3.6-flash"


def test_all_busy_gives_clear_message(monkeypatch):
    script(monkeypatch, [R(503, BUSY)] * 20)
    with pytest.raises(oc.AdvisorUnavailable) as e:
        oc.chat([])
    assert "busy" in str(e.value) and "gemini-3.8-flash" in str(e.value)


def test_bad_key_is_not_retried(monkeypatch):
    seen = script(monkeypatch, [R(403, {"error": {"message": "API key not valid"}})])
    with pytest.raises(oc.AdvisorUnavailable) as e:
        oc.chat([])
    assert "rejected" in str(e.value) and len(seen) == 1


def test_unknown_model_moves_on(monkeypatch):
    seen = script(monkeypatch, [R(404, {"error": {"message": "model not found"}}), R(200, OK)])
    assert oc.chat([])["content"] == "hi"
    assert seen == ["gemini-3.8-flash", "gemini-3.6-flash"]


def test_network_error_retried(monkeypatch):
    calls = {"n": 0}

    def post(url, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectTimeout("t")
        return R(200, OK)
    monkeypatch.setattr(oc.httpx, "post", post)
    assert oc.chat([])["content"] == "hi"
