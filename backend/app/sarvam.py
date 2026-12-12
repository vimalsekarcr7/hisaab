"""Thin httpx client for Sarvam AI (STT, translate, TTS, chat).

Verified against docs.sarvam.ai (Nov 2026):
  STT       POST /speech-to-text   multipart: file, model (saaras:v4 default), mode, language_code
  Translate POST /translate        json: input, source_language_code, target_language_code, model, mode
  TTS       POST /text-to-speech   json: text, language_code, model (bulbul:v3), speaker -> audios[] (base64 wav)
  Chat      POST /v1/chat/completions  (OpenAI style; sarvam-105b, sarvam-105b-conversations;
            `sarvam-m` is no longer accepted)
Auth header: `api-subscription-key` (chat also accepts Authorization: Bearer).

Every function raises KeyNotSet when no key is configured and SarvamError for
any HTTP/network/shape problem, so the API layer can answer gracefully.
"""
import contextlib
import contextvars
from typing import Optional

import httpx

from . import usage  # hardening: metering, quotas, circuit breaker
from .config import settings
from . import languages  # lang: registry (TTS support, speakers)

BASE_URL = "https://api.sarvam.ai"
TIMEOUT = httpx.Timeout(45.0, connect=10.0)

# Language codes Sarvam TTS accepts (all worker + official languages we use).
TTS_LANGS = set(languages.TTS_CODES)   # lang: from the registry (docs.sarvam.ai, 2026-12-11)


# Lets one caller (the voice agent) run other modules' chat calls on a faster model without
# touching their code: `with sarvam.chat_override(model="...", reasoning="off"): ...`
_chat_override: contextvars.ContextVar = contextvars.ContextVar("sarvam_chat_override", default=None)


@contextlib.contextmanager
def chat_override(model: Optional[str] = None, reasoning: Optional[str] = None):
    token = _chat_override.set({"model": model, "reasoning": reasoning})
    try:
        yield
    finally:
        _chat_override.reset(token)


class KeyNotSet(Exception):
    """SARVAM_API_KEY is missing."""


class SarvamError(Exception):
    """Sarvam returned an error or could not be reached."""

    def __init__(self, message: str = "", status: Optional[int] = None):
        super().__init__(message)
        self.status = status   # hardening: HTTP status (None = network / timeout)


class SarvamUnavailable(SarvamError):
    """hardening: we chose not to call Sarvam (degraded after 402/outage, over the daily budget, or
    the worker's daily quota). Subclass of SarvamError, so every existing fallback path applies."""

    def __init__(self, reason: str):
        super().__init__(f"Sarvam skipped: {reason}")
        self.reason = reason


def _headers(json_body: bool = False) -> dict:
    if not settings.sarvam_key_set:
        raise KeyNotSet("SARVAM_API_KEY not set — use a demo sample")
    h = {"api-subscription-key": settings.sarvam_api_key}
    if json_body:
        h["Content-Type"] = "application/json"
    return h


_ORIG_POST = httpx.post
_CLIENT: Optional[httpx.Client] = None


def _poster():
    """voice-speed: one pooled keep-alive client, so every STT / TTS / LLM call skips a new TLS handshake.
    Tests that replace httpx.post keep working (their stub is used instead)."""
    global _CLIENT
    if httpx.post is not _ORIG_POST:
        return httpx.post
    if _CLIENT is None:
        _CLIENT = httpx.Client(timeout=TIMEOUT, limits=httpx.Limits(max_keepalive_connections=8, keepalive_expiry=60))
    return _CLIENT.post


def _post(path: str, kind: str = "", units: int = 0, **kwargs) -> dict:
    """The ONE place every Sarvam request goes through (hardening: guard + meter + breaker)."""
    worker_id = usage.current_worker()
    if kind:
        reason = usage.preflight(kind, worker_id)
        if reason:
            raise SarvamUnavailable(reason)
        usage.record(kind, worker_id, 1, units)
    try:
        resp = _poster()(f"{BASE_URL}{path}", timeout=TIMEOUT, **kwargs)
    except httpx.HTTPError as exc:
        usage.note_failure(None)
        raise SarvamError(f"Could not reach Sarvam: {exc.__class__.__name__}") from exc
    if resp.status_code >= 400:
        usage.note_failure(resp.status_code)
        msg = resp.text[:300]
        try:
            err = resp.json().get("error", {})
            msg = err.get("message", msg) if isinstance(err, dict) else str(err)
        except ValueError:
            pass
        raise SarvamError(f"Sarvam {path} failed ({resp.status_code}): {msg}", resp.status_code)
    try:
        return resp.json()
    except ValueError as exc:
        raise SarvamError("Sarvam returned invalid JSON") from exc


def stt(audio: bytes, filename: str = "audio.wav", mime: str = "audio/wav",
        language: str = "unknown") -> dict:
    """Speech to text. Returns {"transcript", "language_code"}."""
    headers = _headers()
    model = settings.stt_model
    data = {"model": model, "language_code": language or "unknown"}
    if model.startswith("saaras"):
        data["mode"] = "transcribe"  # keep the original language/script
    body = _post("/speech-to-text", kind="stt", units=int(len(audio) / 32000), headers=headers, data=data,
                 files={"file": (filename, audio, mime)})
    return {"transcript": (body.get("transcript") or "").strip(),
            "language_code": body.get("language_code") or language,
            "language_probability": body.get("language_probability")}   # voice-accuracy: low-confidence hint


def translate(text: str, source: str, target: str) -> str:
    """Translate text between Indian languages (<= 2000 chars for sarvam-translate)."""
    headers = _headers(json_body=True)
    payload = {"input": text[:2000], "source_language_code": source,
               "target_language_code": target, "model": settings.translate_model,
               "mode": "formal"}
    body = _post("/translate", kind="translate", units=len(payload["input"]), headers=headers, json=payload)
    out = body.get("translated_text")
    if not out:
        raise SarvamError("Sarvam translate returned no text")
    return out


def tts(text: str, language: str) -> str:
    """Text to speech. Returns base64 WAV audio."""
    headers = _headers(json_body=True)
    if language in languages.BY_CODE and language not in TTS_LANGS:   # lang: no Bulbul voice (e.g. Assamese)
        raise SarvamError(f"Sarvam TTS has no voice for {language}")   # callers fall back to browser speech
    lang = language if language in TTS_LANGS else "hi-IN"
    payload = {"text": text[:2500], "language_code": lang, "model": settings.tts_model,
               "speaker": languages.SPEAKER.get(lang) or settings.tts_speaker}
    body = _post("/text-to-speech", kind="tts", units=len(payload["text"]), headers=headers, json=payload)
    audios = body.get("audios") or []
    if not audios:
        raise SarvamError("Sarvam TTS returned no audio")
    return audios[0]


def chat(messages: list, max_tokens: int = 700, temperature: Optional[float] = 0.1,
         model: Optional[str] = None, reasoning: Optional[str] = None) -> str:
    """OpenAI-compatible chat completion; returns the assistant message content."""
    headers = _headers(json_body=True)
    headers["Authorization"] = f"Bearer {settings.sarvam_api_key}"
    ov = _chat_override.get() or {}
    model = model or ov.get("model") or settings.llm_model
    if reasoning is None:
        reasoning = ov.get("reasoning")
    payload = {"model": model, "messages": messages, "max_tokens": max_tokens}
    if temperature is not None:
        payload["temperature"] = temperature
    reasoning = reasoning if reasoning is not None else settings.llm_reasoning
    if reasoning and reasoning.lower() != "off":
        payload["reasoning_effort"] = reasoning
    body = _post("/v1/chat/completions", kind="chat", headers=headers, json=payload)
    try:
        toks = (body.get("usage") or {}).get("total_tokens")   # hardening: tokens, when Sarvam reports them
        if toks:
            usage.record("chat", usage.current_worker(), 0, int(toks))
    except Exception:
        pass
    try:
        return body["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise SarvamError("Unexpected chat response shape") from exc
