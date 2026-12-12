# Depth: "How Hisaab is built" and the simulate-outage switch

Why: mentors score the logic, data and fallbacks built beyond the AI APIs, but fallbacks only run when the provider fails. This makes them visible.

## Simulate AI outage (admin caseworker only)
- `POST /api/platform/simulate-outage {minutes: 1-15, default 5}` sets the existing circuit-breaker flag (`usage.set_degraded("simulated", s)`, table `sarvam_state`). No parallel mechanism: every Sarvam call path (`sarvam._post` preflight) behaves as in a real outage. Voice turns and `/api/extract` use the rule parser, TTS falls back to browser speech, WhatsApp replies are text-only, `/api/health` and `/api/platform/info` report `voice: "degraded"`.
- `DELETE` ends it now (only a "simulated" flag; a real no_credits/outage flag is never cleared). `GET` returns `{active, seconds_left, until, by, real}`.
- A POST while a real flag is active returns 409 and changes nothing. A second POST while simulated restarts the timer.
- 401 without a caseworker token (workers included), 403 for non-admin caseworkers. Max 15 minutes, expires by itself (uses `usage._now`, injectable in tests).
- Audit: `casework_access_log` actions `outage_on` / `outage_off` (plus identity audit log).
- **It affects all users while on.** The dashboard says so.
- Dashboard (`frontend/js/casework/outage.js`, one script line in casework.html): card "Show the AI-outage fallback" on Overview, big button, live countdown, End now; calm amber banner "Simulated outage - fallbacks active". The red "credits exhausted" banner is only for a real `no_credits` flag. Worker app: `hardening.js` shows "Voice is resting" when health voice != ok (unchanged).

## /how.html
Public page (legal.css + how.css), filled by `js/how.js` from `GET /api/platform/depth` (public, read-only, `backend/app/depth.py`). Sections: architecture diagram, rule parser, wage-law engine, evidence engine (live check of HS-1001's chain plus an in-memory tamper test), proof meter, voice agent, fallbacks (+ "Try the fallback"), languages, tests, accuracy. Linked from the dashboard footer, eval.html and More -> Settings (`features/depth.js`, id `how`).

Numbers: keyword entries = distinct strings in the UPPER_CASE tables of extractor, lang_keywords and voice_agent (a vocabulary size, not a precision claim). Offline tools = tools named by keyword routes (`*_voice.py`, `voice_agent_routes.py`) plus the 4 rule intents. Test count = `def test_` counted at request time in `backend/tests` (shipped in the Docker image; shows n/a if the folder is absent, e.g. a slimmer image). No migration needed.

## Files
New: `backend/app/depth.py`, `routes/depth.py`, `tests/test_depth.py`, `frontend/how.html`, `css/how.css`, `js/how.js`, `js/features/depth.js`, `js/casework/outage.js`. Shared (tiny, marked `depth:`): `routes/__init__.py`, `features/index.js`, `casework.html`, `eval.html`, `sw.js` (v19 + PRECACHE).

## Known gaps
Worker-app strings for the More row exist in English and Hindi only. The page is English only. Rate table values are still unverified placeholders (the page says so).
