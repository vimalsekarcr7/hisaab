# Hardening: Sarvam credit protection and public legal pages

Added the day before the finale. Nothing here calls Sarvam in tests (`httpx.post` inside `app.sarvam` is faked).

## Sarvam protection (`backend/app/usage.py`, `sarvam.py`, migration `120_hardening.sql`)

Every Sarvam request goes through `sarvam._post(path, kind=...)`, the single choke point:

1. `usage.preflight(kind, worker)` returns a reason or `None`. Reasons: `degraded`, `over_budget`, `quota_stt|tts|chat`. A reason raises `sarvam.SarvamUnavailable` (a `SarvamError` subclass), so every existing fallback path runs: rule parser for extraction, browser speech for read-back, text-only WhatsApp replies, typed/sample/keypad entry.
2. The call is metered in `sarvam_usage` (day in IST, kind, worker, calls, units: seconds of audio for stt, characters for tts/translate, tokens for chat when Sarvam reports them). `worker_id` 0 = no worker known.
3. On failure `usage.note_failure(status)`: HTTP 402 sets the degraded flag for 15 minutes (`no_credits`); 3 failures (5xx, 429, timeouts) inside 60 s set it for 2 minutes (`outage`). The flag lives in `sarvam_state`, so every instance sees it. After expiry the next call goes to Sarvam again.

The worker is known through a contextvar set by `auth.require_worker_access` (and by the WhatsApp handler).

| Env var | Default | Meaning |
|---|---|---|
| `VOICE_TURNS_PER_WORKER_DAY` | 80 | STT calls per worker per IST day |
| `TTS_CHARS_PER_WORKER_DAY` | 20000 | TTS characters per worker per day |
| `CHAT_CALLS_PER_WORKER_DAY` | 120 | LLM calls per worker per day |
| `SARVAM_DAILY_CALL_BUDGET` | 3000 | all Sarvam calls per day; above it the whole app uses fallbacks until midnight IST |
| `RATE_LIMIT_<NAME>_IP` / `_WORKER` | see `usage.RATE_DEFAULTS` | per-minute limits, NAME = TRANSCRIBE, TTS, AGENT, EXTRACT, WITNESS, REGISTER |
| `RATE_LIMIT_SALT` | `hisaab` | salt for the stored IP hash |

Rate limits are fixed-window counters in `rate_limits` (UPSERT, SQLite and Postgres, multi-instance safe). Over the limit: `429 {"error":"rate_limited","retry_after":s,"message":<localized>}`. Over a voice quota or while degraded: `429 {"error":"voice_limited","reason":...,"message":<localized>}` (voice agent replies in-band with `error: "voice_limited"`). All of it fails open on database errors.

`GET /api/health` and `GET /api/platform/info` include `voice: "ok"|"degraded"|"over_budget"`. `GET /api/platform/usage` (admin caseworker) feeds the dashboard card "Voice usage today" and the red "Sarvam credits exhausted" banner. Demo reset clears the demo worker's counters for today.

## Public pages (`frontend/privacy.html`, `terms.html`, `data-deletion.html`, `css/legal.css`, `js/legal.js`)

Served at the site root by `routes/platform.py` through `backend/app/legal.py`, which fills the grievance contact from `PRIVACY_CONTACT_EMAIL` / `PRIVACY_CONTACT_NAME` (nothing hardcoded; with neither set the pages say "Contact the operator through the helpdesk" and the server logs a warning). English and Hindi are full texts; bn, od, ta, te, kn, ml have short summaries. `/data-deletion.html` is the Meta "data deletion instructions URL".

**These pages are plain-language drafts written from what the code does on 11 Dec 2026. They are not legal advice and must be reviewed by a lawyer before a public launch** (DPDP Act 2023 and Rules 2025; SPDI Rules 2011 until 13 May 2027). Keep them in step with reality: processors (Sarvam, Vercel, Neon Singapore, Meta), retention (30-day deletion escrow, audit log kept), and security measures.
