from __future__ import annotations

import base64
import logging
import os
import random
import threading
import time

import httpx

log = logging.getLogger("disha.llm")


class AdvisorUnavailable(Exception):
    pass


GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_FALLBACKS = "gemini-3.6-flash,gemini-3.5-flash-lite,gemini-2.5-flash"
RETRY_STATUS = {429, 500, 502, 503, 504}

_lock = threading.Lock()
_last_call = 0.0
_cooldown: dict[str, float] = {}      # model -> time until which we skip it after repeated overload
_gate = threading.BoundedSemaphore(int(os.getenv("LLM_CONCURRENCY", "2")))
last_error: dict = {}                  # exposed by /health/llm


def _provider():
    g = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if g:
        primary = os.getenv("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
        fb = [m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", DEFAULT_FALLBACKS).split(",") if m.strip()]
        models = [primary] + [m for m in fb if m != primary]
        return "Gemini", g, os.getenv("GEMINI_BASE_URL", GEMINI_BASE), models
    k = os.getenv("OPENAI_API_KEY")
    if k:
        return "OpenAI", k, os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"), [os.getenv("OPENAI_MODEL", "gpt-4.1-mini")]
    return None


def available() -> bool:
    return _provider() is not None


def _throttle():
    """Space calls out a little so a page that fires several narrations does not trip the per-minute limit."""
    global _last_call
    gap = float(os.getenv("LLM_MIN_INTERVAL", "0.4"))
    with _lock:
        wait = _last_call + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()


def _err_text(r) -> str:
    try:
        j = r.json()
        if isinstance(j, list) and j:
            j = j[0]
        e = j.get("error", j) if isinstance(j, dict) else {}
        return str(e.get("message") or e)[:240]
    except Exception:
        return r.text[:240]


def _retry_after(r, attempt):
    try:
        ra = float(r.headers.get("retry-after", ""))
        return min(ra, 20.0)
    except ValueError:
        return min(2 ** attempt, 8) + random.random()


def _call_model(name, key, base, model, body, timeout, tries):
    """Returns (message, None) on success or (None, (kind, status, text)) after exhausting retries."""
    body = dict(body, model=model)
    last = ("network", 0, "")
    for attempt in range(tries):
        try:
            _throttle()
            r = httpx.post(f"{base.rstrip('/')}/chat/completions", timeout=timeout, headers={"Authorization": f"Bearer {key}"}, json=body)
        except httpx.HTTPError as e:
            last = ("network", 0, e.__class__.__name__)
            time.sleep(min(2 ** attempt, 6) + random.random())
            continue
        if r.status_code == 200:
            try:
                return r.json()["choices"][0]["message"], None
            except (KeyError, IndexError, ValueError):
                last = ("empty", 200, "The model returned an empty reply.")
                continue
        text = _err_text(r)
        if r.status_code in (401, 403):
            return None, ("auth", r.status_code, text)
        if r.status_code == 404:
            return None, ("missing", 404, text)
        if r.status_code in RETRY_STATUS:
            kind = "quota" if r.status_code == 429 else "overload"
            last = (kind, r.status_code, text)
            if attempt < tries - 1:
                time.sleep(_retry_after(r, attempt))
            continue
        return None, ("bad_request", r.status_code, text)
    return None, last


def chat(messages, tools=None, temperature=0.3, json_mode=False, timeout=60):
    p = _provider()
    if not p:
        raise AdvisorUnavailable("The advisor needs GEMINI_API_KEY (or OPENAI_API_KEY) in backend/.env.")
    name, key, base, models = p
    body = {"messages": messages, "temperature": temperature}
    if tools:
        body["tools"] = tools
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    now = time.time()
    order = [m for m in models if _cooldown.get(m, 0) <= now] or models
    problems = []
    with _gate:
        for i, model in enumerate(order):
            msg, err = _call_model(name, key, base, model, body, timeout, tries=3 if i == 0 else 2)
            if msg is not None:
                last_error.clear()
                if i > 0:
                    log.warning("answered by fallback model %s", model)
                return msg
            kind, status, text = err
            problems.append((model, kind, status, text))
            log.warning("%s %s failed: %s %s %s", name, model, kind, status, text)
            if kind == "auth":
                break
            if kind in ("overload", "quota", "network"):
                _cooldown[model] = time.time() + 30
    last_error.update({"at": time.time(), "problems": [{"model": m, "kind": k, "status": s, "message": t} for m, k, s, t in problems]})
    kinds = {k for _, k, _, _ in problems}
    first = problems[0]
    if "auth" in kinds:
        raise AdvisorUnavailable(f"The {name} API key was rejected ({first[3]}). Check GEMINI_API_KEY in backend/.env and that the Generative Language API is enabled for it.")
    if kinds == {"quota"}:
        raise AdvisorUnavailable(f"{name} says the key is over its rate or daily quota ({first[3]}). Wait a minute, or enable billing on the key's Google project.")
    if kinds <= {"overload", "quota", "network"}:
        tried = ", ".join(m for m, *_ in problems)
        raise AdvisorUnavailable(f"{name} is busy right now. DISHA retried and also tried {tried}. Try again in a moment.")
    raise AdvisorUnavailable(f"{name} rejected the request ({first[2]}): {first[3]}")


def probe() -> dict:
    """One tiny call, used by GET /health/llm so a person can see the real reason a call fails."""
    p = _provider()
    if not p:
        return {"ok": False, "reason": "No GEMINI_API_KEY or OPENAI_API_KEY is set."}
    name, _, _, models = p
    t = time.time()
    try:
        chat([{"role": "user", "content": "Reply with the single word: ok"}], timeout=20)
        return {"ok": True, "provider": name, "models": models, "seconds": round(time.time() - t, 2)}
    except AdvisorUnavailable as e:
        return {"ok": False, "provider": name, "models": models, "reason": str(e), "detail": last_error.get("problems")}


NATIVE_BASE = "https://generativelanguage.googleapis.com/v1beta"


def web_search(prompt: str, timeout: int = 60) -> dict:
    """Ask Gemini to answer from live Google Search. Returns {"text", "sources": [{"title","url"}], "queries"}.
    Uses the native API because the OpenAI-compatible endpoint has no search tool."""
    p = _provider()
    if not p or p[0] != "Gemini":
        raise AdvisorUnavailable("Searching the web needs GEMINI_API_KEY in backend/.env.")
    _, key, _, models = p
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.1}}
    problems = []
    with _gate:
        for i, model in enumerate(models):
            for attempt in range(3 if i == 0 else 2):
                try:
                    _throttle()
                    r = httpx.post(f"{NATIVE_BASE}/models/{model}:generateContent", timeout=timeout, headers={"x-goog-api-key": key}, json=body)
                except httpx.HTTPError as e:
                    problems.append((model, "network", e.__class__.__name__))
                    time.sleep(min(2 ** attempt, 6) + random.random())
                    continue
                if r.status_code == 200:
                    try:
                        c = r.json()["candidates"][0]
                        text = "".join(x.get("text", "") for x in c["content"]["parts"]).strip()
                    except (KeyError, IndexError, ValueError):
                        problems.append((model, "empty", ""))
                        break
                    gm = c.get("groundingMetadata", {})
                    seen, sources = set(), []
                    for ch in gm.get("groundingChunks", []):
                        w = ch.get("web", {})
                        if w.get("uri") and w["uri"] not in seen:
                            seen.add(w["uri"])
                            sources.append({"title": w.get("title", ""), "url": w["uri"]})
                    return {"text": text, "sources": sources[:8], "queries": gm.get("webSearchQueries", [])}
                text = _err_text(r)
                problems.append((model, str(r.status_code), text))
                if r.status_code in (401, 403):
                    raise AdvisorUnavailable(f"The Gemini API key was rejected ({text}).")
                if r.status_code in RETRY_STATUS and attempt < 2:
                    time.sleep(_retry_after(r, attempt))
                    continue
                break
    raise AdvisorUnavailable("Could not search the web right now (" + "; ".join(f"{m}: {k} {t[:80]}" for m, k, t in problems[-2:]) + ").")


TTS_MODELS = ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts")
TTS_VOICES = {"female": "Kore", "male": "Charon"}


def synthesize_speech(text: str, voice: str = "female", timeout: int = 35) -> bytes:
    """Generate natural English WAV audio via Gemini TTS (Female=Kore, Male=Charon)."""
    p = _provider()
    if not p or p[0] != "Gemini":
        raise AdvisorUnavailable("AI voice needs GEMINI_API_KEY in backend/.env.")
    _, key, _, _ = p
    clean = " ".join(str(text or "").split())[:2400]
    if not clean:
        raise AdvisorUnavailable("Nothing to read aloud.")
    voice_name = TTS_VOICES.get(voice, TTS_VOICES["female"])
    body_base = {
        "input": [{
            "type": "user_input",
            "content": [{
                "type": "text",
                "text": clean,
                "annotations": [{
                    "type": "speech_metadata",
                    "style": "clear, warm, steady personal finance advisor; pronounce Indian rupees and numbers naturally",
                }],
            }],
        }],
        "response_format": {"type": "audio", "mime_type": "audio/wav"},
        "generation_config": {"speech_config": [{"voice": voice_name}]},
    }
    problems = []
    with _gate:
        for model in TTS_MODELS:
            try:
                _throttle()
                r = httpx.post(
                    f"{NATIVE_BASE}/interactions",
                    timeout=timeout,
                    headers={"x-goog-api-key": key},
                    json=dict(body_base, model=model),
                )
            except httpx.HTTPError as e:
                problems.append((model, "network", e.__class__.__name__))
                continue
            if r.status_code == 200:
                payload = r.json()
                b64 = None
                for step in payload.get("steps", []):
                    if step.get("type") == "model_output":
                        for item in step.get("content", []):
                            if item.get("type") == "audio" and item.get("data"):
                                b64 = item["data"]
                if not b64:
                    for item in payload.get("outputs", []):
                        if item.get("type") == "audio" and item.get("data"):
                            b64 = item["data"]
                if b64:
                    return base64.b64decode(b64)
                problems.append((model, "empty", "no audio bytes"))
                continue
            msg = _err_text(r)
            problems.append((model, str(r.status_code), msg))
            if r.status_code in (401, 403):
                raise AdvisorUnavailable(f"The Gemini API key was rejected ({msg}).")
    raise AdvisorUnavailable("AI voice is unavailable right now (" + "; ".join(f"{m}: {k}" for m, k, _ in problems[-2:]) + ").")
