# Hisaab: Your Work, Your Record — Build Spec (shared contract for all builders)

Hackathon: Scaler x Wispr Flow "India Runs on Voice", Round 2. Theme: **Livelihoods and small business**.
Deadline: Mon 30 Nov 2026. Goal: ONE core voice flow that works end to end. Not a full product.

## Hard submission rules (must not break)
1. `docker compose up` from a fresh clone must start the app and show the main screen **with NO .env file and NO API keys**.
2. Any feature needing a key shows a friendly "key not set" message instead of crashing. A full **demo mode** must work with zero keys (sample transcripts -> extraction -> confirm -> ledger -> complaint).
3. `.env.example` lists every env var with placeholder values. Never commit real keys.
4. Public GitHub repo.

## Product
Hisaab is a voice wage diary for inter-state migrant construction/factory workers (from Bihar, Jharkhand, Odisha, Bengal) working on daily wages in Bengaluru, Hyderabad, Chennai, Kochi. Each evening the worker holds a mic button and speaks ~20 seconds in their language, e.g.
"Aaj Whitefield wali site pe subah 8 se shaam 7 tak kaam kiya, thekedar Suresh ne 400 diye, 200 baaki hai."
Hisaab transcribes, extracts a structured entry, reads it back aloud for confirmation, saves it in a tamper-evident (hash-chained) ledger, shows/speaks the running balance, flags pay below minimum wage, and generates a bilingual complaint (worker language + local official language + English) with the dated ledger attached, ready for India Labourline / Labour Department / union.

Core demo flow: Speak -> Transcript -> Extracted card + spoken read-back -> Save -> Balance/Ledger -> Complaint.

## Repo layout (root = /home/claude/hisaab)
```
backend/
  app/
    __init__.py
    main.py          # FastAPI app; mounts API under /api; serves frontend static at /
    config.py        # env vars (all optional)
    db.py            # SQLite (stdlib sqlite3), schema + helpers; DB path from env DATABASE_PATH (default ./data/hisaab.db)
    models.py        # pydantic models
    ledger.py        # hash chain, summary, weekly breakdown
    wages.py         # minimum wage table + underpayment logic
    extractor.py     # LLM extraction (Sarvam chat) + rule-based fallback parser
    sarvam.py        # Sarvam API client: STT, translate, TTS, chat. Graceful when key missing.
    audio.py         # ffmpeg conversion of uploaded audio (webm/ogg/m4a) -> 16kHz mono wav
    i18n.py          # templates: confirmation sentence, spoken summary, complaint labels in all languages
    complaint.py     # renders printable bilingual complaint HTML
    samples.py       # demo sample transcripts
    seed.py          # seeds demo worker + 2 weeks of entries on first start (if DB empty)
  requirements.txt
  tests/             # pytest
frontend/
  index.html
  css/styles.css
  js/i18n.js  js/api.js  js/recorder.js  js/app.js
Dockerfile           # python:3.11-slim + ffmpeg; copies backend + frontend; uvicorn on 8000
docker-compose.yml   # one service "app", port 8000:8000, named volume for /app/data
.env.example  .gitignore  README.md  LICENSE (MIT)
docs/ pitch-deck.md  video-script.md  architecture.md
```
Each builder only edits their own folders.

## Environment variables (all optional)
| Var | Default | Purpose |
|---|---|---|
| SARVAM_API_KEY | "" | Enables real STT, translation, TTS and LLM extraction via Sarvam AI |
| SARVAM_STT_MODEL | saarika:v2.5 (verify latest in docs.sarvam.ai; allow override) | speech-to-text model |
| SARVAM_TTS_MODEL | bulbul:v2 (verify; allow override) | text-to-speech model |
| SARVAM_LLM_MODEL | sarvam-m (verify; allow override) | chat model for extraction |
| DATABASE_PATH | /app/data/hisaab.db in docker, ./data/hisaab.db locally | SQLite file |
| DEMO_SEED | true | seed demo worker on empty DB |
| PORT | 8000 | |

docker-compose must pass these as `VAR: ${VAR:-default}` (NOT a required env_file), so it works without .env.

Sarvam API (verify exact params at https://docs.sarvam.ai): header `api-subscription-key: <key>`.
- STT: POST https://api.sarvam.ai/speech-to-text (multipart: file, model, language_code e.g. "unknown"/"hi-IN")
- Translate: POST https://api.sarvam.ai/translate (json: input, source_language_code, target_language_code)
- TTS: POST https://api.sarvam.ai/text-to-speech (json: text / inputs, target_language_code, speaker, model) -> base64 wav in `audios`
- Chat: POST https://api.sarvam.ai/v1/chat/completions (OpenAI-compatible)
Use httpx with timeouts. Every Sarvam call: if key missing -> raise KeyNotSet; on HTTP error -> raise SarvamError with message; routes turn these into JSON errors `{ "error": "key_not_set", "message": "SARVAM_API_KEY not set — use a demo sample" }` (HTTP 503) or `{ "error": "provider_error", "message": ... }` (HTTP 502).

## Languages
Worker languages (UI + speech): 
- `hi-IN` Hindi / Bhojpuri (label "हिन्दी / भोजपुरी")
- `bn-IN` Bengali ("বাংলা")
- `od-IN` Odia ("ଓଡ଼ିଆ")
- `ta-IN` Tamil ("தமிழ்"), `te-IN` Telugu ("తెలుగు"), `kn-IN` Kannada ("ಕನ್ನಡ"), `ml-IN` Malayalam ("മലയാളം") (added after Round 2 spec)
- `en-IN` English
Official (complaint) language by city:
- Bengaluru -> Karnataka -> `kn-IN` Kannada
- Hyderabad -> Telangana -> `te-IN` Telugu
- Chennai -> Tamil Nadu -> `ta-IN` Tamil
- Kochi -> Kerala -> `ml-IN` Malayalam

## Minimum wage (backend/app/wages.py)
Illustrative placeholder daily minimum wages for unskilled construction work, clearly labelled "placeholder — update from latest state notification": Karnataka 650, Telangana 600, Tamil Nadu 650, Kerala 800 (INR/day for 8 hours).
- day_wage = amount_paid + amount_pending (what was agreed for that day; advance is separate).
- overtime_hours = max(0, hours - 8); expected = min_daily + overtime_hours * (min_daily/8) * 2
- shortfall = max(0, expected - day_wage) (only if hours known and day_wage > 0); underpaid = shortfall > 0.

## Data model (SQLite)
workers: id INTEGER PK, name TEXT, language TEXT, city TEXT, phone TEXT NULL, created_at TEXT(ISO)
entries: id INTEGER PK, worker_id FK, work_date TEXT (YYYY-MM-DD), site TEXT NULL, contractor TEXT NULL,
  start_time TEXT NULL (HH:MM), end_time TEXT NULL, hours REAL NULL, amount_paid REAL default 0,
  amount_pending REAL default 0, advance REAL default 0, notes TEXT NULL, transcript TEXT, language TEXT,
  latitude REAL NULL, longitude REAL NULL, expected_wage REAL NULL, shortfall REAL default 0,
  created_at TEXT, prev_hash TEXT, hash TEXT
Hash: sha256(prev_hash + canonical JSON of entry fields except id/hash, sorted keys). First entry prev_hash = "GENESIS-<worker_id>". Entries are append-only (no update/delete endpoints). Corrections = new entry with notes "correction".

## REST API (all JSON unless noted). Base: /api
- GET  /api/health -> {"status":"ok","sarvam_key_set":bool,"version":"0.1.0"}
- GET  /api/config -> {"worker_languages":[{code,label}], "cities":[{name,state,official_language,official_language_label,min_daily_wage}], "sarvam_key_set":bool}
- GET  /api/samples -> [{"id":"s1","language":"hi-IN","title":"...","transcript":"..."}]  (>=5 samples: Hindi romanized, Hindi Devanagari, Bhojpuri-ish, Bengali, Odia; include one underpaid, one with advance, one with overtime)
- GET  /api/workers -> [worker]
- POST /api/workers {name, language, city, phone?} -> worker
- GET  /api/workers/{id} -> worker
- POST /api/transcribe (multipart: audio file, language) -> {"transcript": str, "language_code": str, "source": "sarvam"} ; 503 key_not_set
- POST /api/extract {"worker_id": int, "transcript": str, "language": str} -> 
  {"draft": {work_date, site, contractor, start_time, end_time, hours, amount_paid, amount_pending, advance, notes},
   "missing_fields": [..], "confirmation_text": str (in worker language, native script), "source": "llm"|"rules",
   "wage_check": {"min_daily_wage":..,"expected":..,"shortfall":..,"underpaid":bool}}
  Uses LLM if key set (strict JSON), else (or on LLM failure) rule-based parser. Never guesses missing values (null). work_date defaults to today.
- POST /api/tts {"text": str, "language": str} -> {"audio_base64": str|null, "mime":"audio/wav", "fallback": null|"browser"}  (no key -> fallback "browser", HTTP 200)
- POST /api/entries {worker_id, transcript, language, latitude?, longitude?, ...draft fields} -> saved entry (with hash, shortfall)
- GET  /api/workers/{id}/entries -> [entry] newest first
- GET  /api/workers/{id}/summary -> {"days_worked","total_hours","total_paid","total_pending","total_advance","net_owed" (pending - advance, floor 0? no: can be negative -> show), "total_shortfall","underpaid_days","weeks":[{"week_start","week_end","days","paid","pending","advance","shortfall"}], "spoken_summary": str (worker language native script), "chain_valid": bool}
- GET  /api/workers/{id}/verify -> {"valid": bool, "entries": n, "broken_at": id|null, "head_hash": str}
- GET  /api/workers/{id}/complaint?official_language=kn-IN -> text/html printable complaint page (A4 print CSS, "Print / Save as PDF" button hidden when printing). Sections: To (Labour Officer / India Labourline helpline 1800-833-9020), subject, worker details, contractor(s) & sites, period, days worked, totals, minimum-wage shortfall, worker statement, full dated ledger table (date, site, hours, paid, pending, advance, shortfall, short hash), ledger integrity (head hash, chain valid), declaration + signature/thumb impression box. Each label shown in three languages: official language / worker language / English (static label dictionary in i18n.py so it works with no key). If key set, also translate a short worker statement to the official language via Sarvam; otherwise show the statement in worker language + English template.
- GET  /api/workers/{id}/complaint/summary?official_language=.. -> {"spoken_summary": str (worker language), "whatsapp_text": str}

Frontend is served by FastAPI at `/` (static files from env FRONTEND_DIR, default resolve `../../frontend` relative to app or `/app/frontend` in docker). index.html is a single-page app.

## Seed data
Demo worker: "Ramesh Kumar", hi-IN, Bengaluru. 12 work days across the last 2 weeks at "Whitefield site" and "Sarjapur site", contractor "Suresh (thekedar)". Week 1 mostly fine; week 2 has pay below the Karnataka minimum on several days, some pending wages, one advance of 1000, one 11-hour overtime day. Entries hash-chained properly.

## Frontend (vanilla HTML/CSS/JS, no build step, mobile-first, works on cheap Android Chrome)
Screens (hash routes or state machine):
1. Setup: pick language (big buttons labelled in native script; tapping plays name via TTS/browser speech), pick city, optional name. Or "Use demo worker" button. Stored in localStorage (worker_id). Support switching worker (shared phone).
2. Home: big balance card (net owed, paid, pending, days) with speaker button that reads `spoken_summary`; giant round mic button "Hold to speak / आज का हिसाब बोलो"; below: "Try a demo sample" chips (from /api/samples). Banner if sarvam_key_set=false: "Demo mode — speech key not set. Try a sample."
3. Recording: hold-to-talk (pointer events, also tap-to-start/tap-to-stop), timer, waveform/pulse; MediaRecorder -> POST /api/transcribe. If 503 key_not_set -> friendly message + show samples.
4. Confirm: show transcript (small), then card with icons: date, site, contractor, hours (start-end), paid, pending, advance, wage-check warning if underpaid. Auto-play confirmation_text (POST /api/tts; if fallback=browser use speechSynthesis with lang). Big green ✓ Save, big red 🎤 Say again; fields editable on tap (small edit link). Save -> POST /api/entries with geolocation if permitted.
5. Ledger: weeks grouped, each entry row, underpaid warning icons, "Hear this week" button, chain valid badge ("🔒 Record locked — cannot be edited").
6. Complaint: choose official language (default by city), "Hear complaint summary", "Open printable complaint (PDF)" -> opens /api/workers/{id}/complaint in new tab, "Share on WhatsApp" -> wa.me/?text=whatsapp_text.
Design: high contrast, very large tap targets (min 56px), icons everywhere, minimal text, warm earthy palette (terracotta #C2410C, deep green #166534, sand #FEF3C7 background, charcoal text), Noto Sans font stack (system fonts + Google Fonts link optional with fallback). All UI strings from i18n.js for hi-IN, bn-IN, od-IN, en-IN.
