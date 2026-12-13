# Hisaab: Your Work, Your Record

**A voice-first wage diary for India's inter-state migrant construction workers.** A worker speaks one day's work in his own language (or Hinglish); Hisaab reads it back, flags pay below the minimum wage, and keeps a tamper-evident record of days worked, wages paid and wages owed. The record turns into a weekly wage slip, a polite demand letter, and, if needed, a Code on Wages complaint in the labour office's language.

Built for the Scaler x Wispr Flow **"India Runs on Voice"** hackathon finale (13 Dec 2026).

🌐 **Live app:** https://hisaab-indol-six.vercel.app · 🖥️ **Laptop demo (phone + helpdesk side by side):** https://hisaab-indol-six.vercel.app/stage.html · 🧑‍💼 **Helpdesk dashboard:** https://hisaab-indol-six.vercel.app/casework.html (code `DEMO`, PIN `2468`) · 🧩 **How it is built (live numbers):** https://hisaab-indol-six.vercel.app/how.html

📄 **Pitch deck:** [PDF](docs/Hisaab-pitch-deck.pdf) · [PowerPoint](docs/Hisaab-pitch-deck.pptx) · 🎬 **Demo script:** [docs/FINALE_DEMO.md](docs/FINALE_DEMO.md)

> To try the worker app without touching anyone's data, tap **"Try it yourself"** on the first screen: a private 24-hour copy of the demo diary.

---

## 1 · Problem and market

**Our user:** an inter-state migrant construction worker (e.g. a mason from Bihar working in Bengaluru), paid daily in cash by a labour contractor, with no payslip, attendance card or contract. He speaks Hindi or Bhojpuri; the site, the forms and the labour office use Kannada or English. He has a basic, often shared Android phone and uses WhatsApp.

**The pain, and why cases fail** (field research and helpline data, sources in [`reports/`](reports/)):

| Fact | Source |
|---|---|
| Migrant construction workers lose about **one month's wages a year**; the contractor keeps the only record | Jayaram & Varma, 2020 |
| **70%** of casual construction workers were paid below the legal minimum wage in 2022 | IHD–ILO India Employment Report 2024 |
| 12 road workers recovered ₹4–5 lakh because they had **attendance-register photos and the contractor's number**; 25 Surat workers lost ₹6 lakh because they had neither | PARI, Aug 2024 |
| At one Ernakulam legal-aid adalat, **34 of 38 cases** were sent back for lack of evidence | The South First, Jan 2024 |
| India Labourline: of 39,872 cases (2022–25), **92% were wage disputes, 61% from construction** | India Labourline, 2026 |

**Market (estimates):** ~7.35 crore construction workers in India; ~₹1.3 lakh crore a year paid below the minimum wage (range ₹0.9–1.9 lakh crore); year 1: 10,000 active workers through 5–10 partner organisations.

## 2 · Competitive edge and adoption

- **Today:** the contractor's notebook, memory, or a helpline that has to reconstruct the case from nothing. Wage-diary and attendance apps are built for employers, in English, with typing.
- **Why voice:** speaking 20 seconds after a 10-hour day is realistic; filling a form in a second script is not. The worker's language is rarely the state's or the office's.
- **Hard to copy:** distribution through helplines, unions and welfare boards; a tamper-evident record the worker owns; trust (consent, PIN, discreet mode, no Aadhaar, no voiceprints).
- **Who pays:** free for workers; NGOs/helplines, CSR and labour departments pay (est. ₹10–15 per active worker per month in AI cost).

## 3 · Technical depth: what we built on top of the APIs

**From Sarvam AI:** speech-to-text (Saaras), text-to-speech (Bulbul), an LLM for open questions, translation.

**Built by us:**
- A **rule parser in 12 languages + Hinglish** (2,844 keyword/phrase entries, 917 number words) that turns speech into date, site, contractor, hours, paid, pending, advance, without an AI call. It is the fallback for the LLM and double-checks it.
- A **voice agent with 55 tools**: open any of 36 screens and press any visible button by voice, in 12 languages; read-back before every save; large amounts confirmed on a keypad; the PIN is never taken by voice.
- A **wage-law engine**: state minimum wages as data, overtime, deductions, piece rate, Code on Wages s.17 due dates, overdue money.
- A **SHA-256 hash-chained, append-only ledger**, an 11-check **proof meter** (who is the contractor, UPI payer name, principal employer + RERA, co-worker confirmation), a BSA 2023 s.63 certificate draft, **UPI reference (UTR)** capture.
- **Weekly / monthly wage slip** (printable, worker's language + English, signature lines), **demand letter** sent from the worker's own WhatsApp, **contractor confirmation link**, **Section 45 complaint** in the office's language + worker's language + English.
- **Helpdesk dashboard** (cases, call-backs, recovery in rupees), **WhatsApp bot** (same agent, voice notes in and out), **Android app** (Capacitor).
- **Fallbacks:** metering, per-worker quotas, daily budget and a circuit breaker on every Sarvam call; when voice is down the mic says "Voice is resting — type below" and the rule parser takes typed entries.
- **1,893 automated test cases**, passing on SQLite and Postgres.

**Main task, end to end by voice:** speak → speech-to-text → our parser + wage rules → spoken read-back (with a minimum-wage warning) → "yes" → locked record → balance, wage slip, letter or complaint.

## 4 · Risks and challenges

| Risk | Fallback |
|---|---|
| API cost | Quotas, daily budget, phrase cache; free for workers, institutions pay |
| Accuracy (dialects, noise) | Every amount read back; correct by voice ("No, 9 hours"); big amounts on a keypad |
| AI or voice outage / credits out | Circuit breaker; own rule parser; mic says "Voice is resting — type below" |
| No network | Speech-to-text needs the network; typed entries save on the phone and sync later |
| Consent and privacy | Itemised consent, PIN, discreet mode, duress PIN, 30-day protected deletion, "who viewed my record" |
| Retaliation | No public ratings; data shared only with a helpdesk the worker chooses |

**What we don't know yet:** we have not run our own user interviews (evidence so far is field research and helpline data); accuracy on real dialect speech (our tests use synthetic speech); whether NGOs/CSR will pay; contractor reaction; the legal weight of a self-kept record (lawyer review pending); offline voice (on-device speech is on the roadmap). **Next:** a 60-day pilot at one helpline centre with consented recordings and real cases.

---

## Quick start

```bash
git clone https://github.com/vimalsekarcr7/hisaab && cd hisaab && docker compose up
```

Open **http://localhost:8000**. It runs with **no API keys** in demo mode (rule parser, browser speech, full ledger and complaint). For real speech: `cp .env.example .env`, set `SARVAM_API_KEY`, then `docker compose up --build`.

Without Docker (Python 3.11 + ffmpeg):

```bash
cd backend && pip install -r requirements.txt
FRONTEND_DIR=../frontend uvicorn app.main:app --port 8000
```

## Running tests

```bash
docker compose run --rm app pytest            # SQLite
TEST_DATABASE_URL=postgresql://… pytest       # Postgres
```

## Project structure

```
backend/app/        FastAPI app: voice agent, rule parser, wage-law engine, ledger, proof, slip, complaint, WhatsApp, helpdesk
backend/app/migrations/   numbered SQL migrations (SQLite + Postgres)
backend/tests/      pytest suite
frontend/           vanilla JS PWA (worker app, helpdesk, stage.html, how.html), 12 languages
mobile/             Android app (Capacitor)
docs/               FINALE_DEMO.md (demo script), architecture.md, dev/ (one page per feature)
reports/            research: wage-theft facts, buyers, market
```

## Privacy, terms and data deletion

Public pages: [`/privacy.html`](frontend/privacy.html), [`/terms.html`](frontend/terms.html), [`/data-deletion.html`](frontend/data-deletion.html). Plain-language drafts, not legal advice; a lawyer review is needed before a public launch. Demo names, firms and RERA numbers are fictional.

## Built with Wispr Flow

Submissions for this entry were dictated with Wispr Flow, as the hackathon asks. Hisaab applies the same idea to India's migrant workers: speaking instead of typing.

## License

MIT, see [LICENSE](LICENSE). Copyright (c) 2026 Vimal Sekar.
