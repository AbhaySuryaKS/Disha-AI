from disha import openai_client
from disha.narrator import narrate
from tests.helpers import make_repo


def test_narrator_uses_model_caches_and_blocks_invented_numbers(monkeypatch):
    repo = make_repo()
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    replies = ["You overspent. Food was 9,999.", "You overspent. Food was 7,500 against 5,000."]
    calls = []

    def fake(messages, tools=None, temperature=0.3, json_mode=False, timeout=60):
        calls.append(1)
        return {"content": replies[len(calls) - 1]}
    monkeypatch.setattr(openai_client, "chat", fake)
    facts = {"food_actual": 7500, "food_limit": 5000}
    out = narrate(repo, "u1", "review", facts, "explain", "fallback")
    assert out == replies[1] and len(calls) == 2
    assert narrate(repo, "u1", "review", facts, "explain", "fallback") == replies[1] and len(calls) == 2


def test_narrator_falls_back_without_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert narrate(make_repo(), "u2", "nudge", {"a": 1}, "x", "plain facts") == "plain facts"
