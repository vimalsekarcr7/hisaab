# Hisaab Architecture

## 1. Components

| Component | File(s) | Responsibility |
|---|---|---|
| Web UI | `frontend/` | Mobile-first vanilla JS app: setup, home, recording, confirm, ledger, complaint. Uses MediaRecorder, `speechSynthesis` fallback, geolocation (optional). |
| API | `backend/app/main.py` | FastAPI app. Routes under `/api`; serves the static frontend at `/`. |
| Config | `config.py` | Reads optional env vars. Nothing is required. |
| Storage | `db.py` | SQLite via stdlib `sqlite3`; schema creation and helpers. |
| Ledger | `ledger.py` | Hash chain, verification, totals, weekly breakdown. |
| Wages | `wages.py` | Minimum wage table, overtime and shortfall logic. |
| Extraction | `extractor.py` | Sarvam LLM strict-JSON extraction; rule-based fallback parser. |
| Provider client | `sarvam.py` | STT, translate, TTS, chat. Raises `KeyNotSet` or `SarvamError`. |
| Audio | `audio.py` | ffmpeg: webm/ogg/m4a to 16 kHz mono wav. |
| Text | `i18n.py` | Confirmation sentences, spoken summaries, complaint labels in all languages. |
| Complaint | `complaint.py` | Printable trilingual A4 HTML. |
| Demo | `samples.py`, `seed.py` | Sample transcripts; demo worker and two weeks of entries. |

## 2. Request flow: record, transcribe, extract, confirm, save

```mermaid
sequenceDiagram
    participant U as Worker (browser)
    participant A as FastAPI
    participant S as Sarvam
    participant D as SQLite
    U->>A: POST /api/transcribe (audio, language)
    A->>A: ffmpeg to 16kHz mono wav
    A->>S: speech-to-text
    S-->>A: transcript
    A-->>U: transcript
    U->>A: POST /api/extract (worker_id, transcript, language)
    A->>S: LLM strict JSON (if key set)
    S-->>A: fields (or error: rules fallback)
    A->>A: wage check, build confirmation_text
    A-->>U: draft, missing_fields, confirmation_text, wage_check
    U->>A: POST /api/tts (confirmation_text)
    A-->>U: audio_base64 or fallback "browser"
    Note over U: Worker hears the read-back, edits or says again
    U->>A: POST /api/entries (confirmed draft)
    A->>D: read last hash, compute hash, insert
    A-->>U: saved entry (hash, shortfall)
    U->>A: GET /api/workers/{id}/summary
    A-->>U: balance, weeks, spoken_summary, chain_valid
```

Key points:
- Nothing is saved until the worker confirms. The draft lives only in the browser.
- Extraction never guesses; unknown fields are `null` and listed in `missing_fields`.
- `work_date` defaults to today when not stated.
- The confirmation text is generated from templates in the worker's language, so the read-back reflects the extracted data, not the model's free text.

## 3. Hash chain design

```
entry_n.hash = sha256( entry_n.prev_hash + canonical_json(entry_n fields excluding id, hash) )
entry_n.prev_hash = entry_(n-1).hash       (first: "GENESIS-<worker_id>")
```

- Canonical JSON: sorted keys, no extra whitespace, so the hash is reproducible.
- Chain is per worker. Append-only: no update or delete endpoints.
- Corrections are new entries with notes "correction"; the history stays visible.
- `GET /api/workers/{id}/verify` recomputes every hash in order and returns `valid`, entry count, `broken_at` (first bad entry id) and `head_hash`.
- The complaint prints `head_hash` and validity.
- Threat model: detects edits, deletions and reordering made after the fact by anyone who does not rewrite the whole chain. It does not stop a database administrator from rebuilding the chain. Mitigation for later: periodically anchor the head hash with a third party (union or NGO e-mail receipt, public timestamp service).
- Concurrency: inserts read the last hash and write in one transaction.

## 4. Demo mode and fallbacks

| Situation | Behaviour |
|---|---|
| No `SARVAM_API_KEY` | `/api/transcribe` returns 503 `key_not_set`; UI shows a friendly message and the sample chips. Samples go through extraction. |
| No key, extraction | Rule-based parser (numbers, times, "diye / baaki / advance" keywords in supported languages). |
| LLM call fails or returns invalid JSON | Falls back to rule-based parser; `source` is `"rules"`. |
| No key, TTS | `/api/tts` returns 200 with `fallback: "browser"`; UI uses `speechSynthesis` with the language tag. |
| No key, complaint | Static three-language labels; worker statement in worker language plus an English template. With a key, the statement is also translated to the official language. |
| Sarvam HTTP error | 502 `provider_error` with a message; UI shows retry or sample options. |
| Empty database | `seed.py` creates the demo worker and two weeks of hash-chained entries (when `DEMO_SEED=true`). |

## 5. Data model (SQLite)

**workers**: `id` PK, `name`, `language`, `city`, `phone` (nullable), `created_at` (ISO).

**entries**: `id` PK, `worker_id` FK, `work_date` (YYYY-MM-DD), `site`, `contractor`, `start_time`, `end_time`, `hours`, `amount_paid` (default 0), `amount_pending` (default 0), `advance` (default 0), `notes`, `transcript`, `language`, `latitude`, `longitude`, `expected_wage`, `shortfall` (default 0), `created_at`, `prev_hash`, `hash`.

Wage logic: `day_wage = amount_paid + amount_pending`; `expected = min_daily + max(0, hours-8) * (min_daily/8) * 2`; `shortfall = max(0, expected - day_wage)` when hours are known and `day_wage > 0`. Advances are tracked separately. `net_owed = pending - advance` and may be negative.

## 6. Deployment

Single container (python:3.11-slim + ffmpeg). Uvicorn serves both API and static frontend on `PORT` (default 8000). SQLite lives on the `hisaab-data` volume at `/app/data`. Healthcheck calls `/api/health`.
