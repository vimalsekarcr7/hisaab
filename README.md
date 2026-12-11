# Hisaab: Your Work, Your Record

**A voice wage diary for migrant workers. Speak for 20 seconds each evening in your own language, and Hisaab keeps a tamper-evident record of work done, wages paid and wages owed, ready to turn into a complaint.**

Built for the Scaler x Wispr Flow "India Runs on Voice" hackathon (Round 2, theme: Livelihoods and small business).

🌐 **Live demo:** https://hisaab-indol-six.vercel.app · ▶️ **Demo video (2:50):** https://youtu.be/_VCMm1xhLVY · 📄 **Pitch deck:** [docs/Hisaab-pitch-deck.pdf](docs/Hisaab-pitch-deck.pdf)

_The hosted demo resets its data when idle (Vercel containers are stateless); run `docker compose up` for a persistent ledger._

[![Hisaab demo video](https://img.youtube.com/vi/_VCMm1xhLVY/hqdefault.jpg)](https://youtu.be/_VCMm1xhLVY)

---

## The problem

Inter-state migrant construction and factory workers are paid daily, in cash, on verbal promises. When wages are withheld or cut, they have no record, and without a record, a complaint cannot succeed. Reported figures:

| Reported figure | Source context |
|---|---|
| 98% of complaints at India Labourline's Kochi centre were about wages | Reported by India Labourline's Kochi centre |
| At one Ernakulam labour court session, 34 of 38 cases were returned for lack of evidence | Reported coverage of a labour court session |
| The helpline nationally recovered about ₹2.1 crore of ₹8 crore in disputes | Reported India Labourline figures |

These are figures as reported in news coverage; we have not independently verified them. The pattern is clear: the dispute is about money, and it fails for want of evidence. Hisaab creates the evidence as the work happens.

## What Hisaab does (core flow)

1. **Speak.** Hold the big mic button and say the day in your language, for example: *"Aaj Whitefield wali site pe subah 8 se shaam 7 tak kaam kiya, thekedar Suresh ne 400 diye, 200 baaki hai."*
2. **Transcribe and extract.** Speech becomes text, then a structured entry: date, site, contractor, hours, paid, pending, advance. Missing values stay empty; nothing is guessed.
3. **Read back and confirm.** The entry is read aloud in the worker's language. Tap the green tick to save, or the red mic to say it again.
4. **Ledger and balance.** The entry joins a hash-chained, append-only ledger. The running balance is shown and spoken. Days paid below the state minimum wage are flagged.
5. **Complaint.** One tap produces a printable trilingual complaint (official language, worker language, English) with the dated ledger attached, ready for India Labourline, the Labour Department or a union. Share a summary on WhatsApp.

## Why voice-first

- Many target users have limited literacy in any script, or are more comfortable speaking than typing in a second language.
- The worker's language (Hindi/Bhojpuri, Bengali, Odia) is rarely the language of the state they work in (Kannada, Telugu, Tamil, Malayalam), and almost never the language of the labour office. Workers also move between southern states: a Tamil worker in Bengaluru needs a Kannada complaint.
- **Eight worker languages:** Hindi/Bhojpuri, Bengali, Odia, Tamil, Telugu, Kannada, Malayalam and English, for the screens, the spoken read-back, the summaries and the complaint statement. **Four office languages** for the complaint: Kannada, Telugu, Tamil, Malayalam.
- 20 seconds of speech after a long day is realistic; filling a form is not.
- Spoken read-back catches transcription errors without requiring the worker to read.

## Quick start

```bash
git clone https://github.com/vimalsekarcr7/hisaab && cd hisaab && docker compose up
```

Open **http://localhost:8000**.

- It works with **no `.env` file and no API keys**, in **demo mode**: sample transcripts, rule-based extraction, browser speech for read-back, full ledger and complaint.
- For real speech recognition, translation, TTS and LLM extraction: `cp .env.example .env`, set `SARVAM_API_KEY` (get one at https://dashboard.sarvam.ai), then `docker compose up --build`.

Local run without Docker (needs Python 3.11 and ffmpeg):

```bash
cd backend && pip install -r requirements.txt
FRONTEND_DIR=../frontend uvicorn app.main:app --port 8000
```

## Demo walkthrough (2 minutes)

1. Open http://localhost:8000. Tap **Use demo worker** (Ramesh Kumar, Hindi, Bengaluru). Two weeks of seeded entries are already there.
2. On Home, see the balance card. Tap the speaker to hear the spoken summary.
3. Under **Try a demo sample**, tap an underpaid sample (or hold the mic if a Sarvam key is set).
4. On the **Confirm** screen, hear the read-back, check the card and the minimum-wage warning, then tap the green **Save**.
5. Open the **Ledger**: weeks grouped, underpaid days flagged, and the "Record locked" badge showing the hash chain is valid.
6. Open **Complaint**: choose Kannada (default for Bengaluru), hear the summary, open the printable complaint, and try **Share on WhatsApp**.

## Architecture

```mermaid
flowchart LR
    W[Worker phone browser<br/>vanilla JS, mic + speaker] -->|audio| API[FastAPI /api]
    API --> AUD[audio.py<br/>ffmpeg to 16kHz wav]
    AUD --> STT[Sarvam STT<br/>Saarika/Saaras]
    API --> EXT[extractor.py]
    EXT -->|key set| LLM[Sarvam LLM]
    EXT -->|no key / failure| RULES[Rule-based parser]
    API --> TTS[Sarvam Bulbul TTS<br/>or browser speech]
    API --> TR[Sarvam Translate]
    API --> LED[ledger.py<br/>hash chain]
    LED --> DB[(SQLite)]
    API --> WAGE[wages.py<br/>min wage check]
    API --> CMP[complaint.py<br/>printable HTML]
    CMP --> LED
    W -->|wa.me share| WA[WhatsApp]
```

More detail in [docs/architecture.md](docs/architecture.md).

## Tech stack

| Layer | Choice |
|---|---|
| Backend | Python 3.11, FastAPI, SQLite (stdlib `sqlite3`), pydantic, httpx |
| Frontend | Vanilla JS PWA-style UI, no build step, mobile-first, MediaRecorder |
| Speech to text | Sarvam AI Saaras / Saarika |
| Text to speech | Sarvam AI Bulbul (browser `speechSynthesis` fallback) |
| Translation | Sarvam Translate |
| Extraction | Sarvam LLM (strict JSON) with rule-based fallback |
| Audio | ffmpeg (webm/ogg/m4a to 16 kHz mono wav) |
| Packaging | Docker, docker compose |

## API reference

Base path `/api`. All JSON unless noted.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status, `sarvam_key_set`, version |
| GET | `/api/config` | Worker languages, cities with official language and minimum wage |
| GET | `/api/samples` | Demo sample transcripts |
| GET | `/api/workers` | List workers |
| POST | `/api/workers` | Create worker `{name, language, city, phone?}` |
| GET | `/api/workers/{id}` | Get worker |
| POST | `/api/transcribe` | Multipart audio + language, returns transcript (503 `key_not_set` without key) |
| POST | `/api/extract` | Transcript to draft entry, missing fields, confirmation text, wage check |
| POST | `/api/tts` | Text to speech; `fallback: "browser"` when no key |
| POST | `/api/entries` | Save a confirmed entry to the ledger |
| GET | `/api/workers/{id}/entries` | Entries, newest first |
| GET | `/api/workers/{id}/summary` | Totals, weekly breakdown, spoken summary, `chain_valid` |
| GET | `/api/workers/{id}/verify` | Re-verify the hash chain |
| GET | `/api/workers/{id}/complaint?official_language=kn-IN` | Printable trilingual complaint (HTML) |
| GET | `/api/workers/{id}/complaint/summary?official_language=..` | Spoken summary and WhatsApp text |

Errors: `503 {"error":"key_not_set"}` when a feature needs a key, `502 {"error":"provider_error"}` when Sarvam fails. There are no update or delete endpoints for entries.

Hardening: `429 {"error":"voice_limited"}` when voice is over a daily quota or resting (no credits, outage, daily budget; the app falls back to typing, samples, keypad and browser speech), `429 {"error":"rate_limited","retry_after":n}` on public and costly endpoints. `/api/health` and `/api/platform/info` report `voice: "ok" | "degraded" | "over_budget"`; admins see usage at `GET /api/platform/usage`. Details: [docs/dev/HARDENING.md](docs/dev/HARDENING.md).

## Privacy, terms and data deletion

Public pages (English and Hindi in full, short summaries in the other six worker languages):
[`/privacy.html`](frontend/privacy.html), [`/terms.html`](frontend/terms.html), [`/data-deletion.html`](frontend/data-deletion.html).
The data-deletion page is the "data deletion instructions URL" Meta asks for when publishing the WhatsApp app.
Set `PRIVACY_CONTACT_EMAIL` and `PRIVACY_CONTACT_NAME` so the grievance contact appears on all three pages.
These pages are a plain-language draft, not legal advice: have a lawyer review them before a public launch.

## Project structure

```
backend/
  app/   main.py config.py db.py models.py ledger.py wages.py extractor.py
         sarvam.py audio.py i18n.py complaint.py samples.py seed.py
  tests/ pytest suite
  requirements.txt
frontend/
  index.html  css/styles.css  js/{i18n,api,recorder,app}.js
docs/        architecture.md  pitch-deck.md  video-script.md
Dockerfile  docker-compose.yml  .env.example  LICENSE
```

## Tamper-evident ledger

Each entry stores `prev_hash` and `hash = sha256(prev_hash + canonical JSON of the entry's fields, sorted keys)`. The first entry of a worker uses `GENESIS-<worker_id>`. Editing any past entry changes its hash and breaks every hash after it, and `/verify` reports the first broken entry. The API has no update or delete; a correction is a new entry marked "correction". The complaint prints the head hash so a third party can check the exported ledger against it.

This is tamper-*evident*, not tamper-proof: someone with database access could rewrite the whole chain. A future phase can anchor head hashes with a trusted third party (union, NGO or timestamping service).

## Minimum wage note

Daily minimum wages in `wages.py` are **illustrative placeholders for unskilled construction work, not legal advice**: Karnataka 650, Telangana 600, Tamil Nadu 650, Kerala 800 (INR per 8-hour day). Update them from the latest state notifications before real use. Overtime is assumed at double the hourly rate: `expected = min_daily + max(0, hours-8) * (min_daily/8) * 2`.

## Languages

| Role | Languages |
|---|---|
| Worker (UI and speech) | Hindi/Bhojpuri (`hi-IN`), Bengali (`bn-IN`), Odia (`od-IN`), English (`en-IN`) |
| Complaint official language | Kannada (Bengaluru), Telugu (Hyderabad), Tamil (Chennai), Malayalam (Kochi) |

Complaint labels are static in three languages, so the document works with no key.

## Limitations and roadmap

Current limitations: Bhojpuri is handled through the Hindi model; dialect accuracy varies; the prototype is browser-only; minimum wages are placeholders; the ledger is tamper-evident but not independently anchored.

Roadmap:
- IVR / phone-call access for feature phones
- WhatsApp voice notes as an input channel
- Union and helpline dashboard (consented sharing of ledgers)
- More dialects (Bhojpuri, Maithili), with ASR fine-tuning
- Offline mode with sync

## Running tests

```bash
docker compose run --rm app pytest
# or locally
cd backend && pip install -r requirements.txt && pytest
```

## Built with Wispr Flow

Hackathon submissions for this entry are dictated with Wispr Flow, as the hackathon rules require. Hisaab applies the same idea to India's migrant workers: speaking instead of typing.

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Vimal Sekar.
