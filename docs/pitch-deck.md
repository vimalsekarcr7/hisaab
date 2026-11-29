# Hisaab: Your Work, Your Record
### Pitch deck text (15 slides) | Scaler x Wispr Flow "India Runs on Voice", Round 2 | Theme: Livelihoods and small business

Figures marked (est.) are our own estimates or assumptions. Other figures are as reported by the cited source; we have not independently verified them.

---

## Slide 1: Hisaab, a voice wage diary for migrant workers

- Tagline: **Your Work, Your Record.**
- Speak for 20 seconds each evening, in your own language. Hisaab keeps a tamper-evident record of days worked, wages paid and wages owed.
- When wages are withheld, the record becomes a ready-to-file, trilingual complaint.
- Voice in, voice out: no typing, no reading, no forms.
- Working prototype: `docker compose up`, runs in demo mode with no keys.
- Builder: Vimal Sekar (solo).

---

## Slide 2: The problem, wage disputes fail for lack of evidence

- Migrant construction and factory workers are mostly paid daily, in cash, on verbal agreements. No payslip, no attendance record, no written contract.
- Reported India Labourline figures: **98% of complaints at the Kochi centre were about wages**.
- Reported from one Ernakulam labour court session: **34 of 38 cases were returned for lack of evidence**.
- Reported nationally: the helpline recovered about **₹2.1 crore of ₹8 crore** in disputes (roughly a quarter).
- The pattern: the dispute is about money, and it fails because the worker cannot prove days worked or amounts promised.
- Existing helplines cover limited languages and hours (about 4 languages, 8am to 6pm, as reported); workers are at the site during those hours.

---

## Slide 3: The solution, evidence created as the work happens

1. **Speak** the day: site, hours, who paid, how much, how much is pending.
2. **Transcribe and extract** into a structured entry. Unknown values stay empty; nothing is guessed.
3. **Read back aloud** in the worker's language; tap tick to confirm, or say it again.
4. **Save** to a hash-chained ledger; hear the running balance; see a warning if pay is below the minimum wage.
5. **Complain** in one tap: printable complaint in the local official language, the worker's language and English, with the dated ledger attached. Share a summary on WhatsApp.

Result: a dated, confirmable, tamper-evident record, built in 20 seconds a day.

---

## Slide 4: Target users

**Primary: inter-state migrant workers on daily wages**

- From Bihar, Jharkhand, Odisha, West Bengal; working in construction and factories in Bengaluru, Hyderabad, Chennai, Kochi.
- Languages: Hindi/Bhojpuri, Bengali, Odia, plus Tamil, Telugu, Kannada and Malayalam for workers who move between southern states (the working state language is often different: Kannada, Telugu, Tamil, Malayalam).
- Device: low-cost Android phone with Chrome; patchy data; shared phones are common (Hisaab supports switching worker).

**Secondary (channel and beneficiary partners)**

- Unions and worker collectives, migrant-worker NGOs, India Labourline counsellors, construction welfare boards, state labour departments.
- They gain structured, verifiable evidence and shorter case preparation time.

---

## Slide 5: Addressable market (honest sizing)

Sources are cited inline; our assumptions are labelled.

| Layer | Size | Basis |
|---|---|---|
| Context: unorganised workforce registered | ~31.9 crore registrations | e-Shram portal (registrations, not all migrants) |
| **TAM**: inter-state migrants | ~5.4 crore | Census 2011: about 11.8% of ~45.6 crore migrants, **includes non-workers and non-wage workers** |
| Flow cross-check | ~9 million (0.9 crore) inter-state labour migrants per year | Economic Survey 2016-17 estimate |
| **SAM**: migrant wage workers in the 4 pilot cities' states | Kerala alone: an estimated 25-35 lakh migrant workers (published estimates vary) | Kerala estimate; the other three states have no figure we can cite, so we do not count them as verified |
| SAM extrapolation (est.) | ~60 lakh to 1 crore across Kerala, Karnataka, Telangana, Tamil Nadu | Our assumption that the other three states are of similar order; unverified |
| **SOM** (est.) | 10,000 active workers in 12 months | Assumption: reachable via 5-10 partner organisations, about 1,000-2,000 workers each |

Honest caveats: Census 2011 is 15 years old and migration has grown; not every migrant is a daily-wage worker; not every worker has a smartphone. Even 0.1% of SAM is 6,000 to 10,000 workers.

---

## Slide 6: Why voice

- Writing and typing in a second script on a cheap phone is slow and error-prone; speaking is natural after a long day.
- Literacy and script barriers: the worker's language differs from the state's and the labour office's.
- 20 seconds of speech replaces a form with 7 fields.
- **Read-back confirmation by voice** lets a worker verify what was recorded without reading.
- Voice output turns the ledger into a spoken balance: "you are owed ₹X".
- Multilingual voice AI for Indian languages is now good and cheap enough (about ₹0.49 per minute of audio, see slide 11) to make a free-to-worker service viable.

---

## Slide 7: Product demo flow

| Step | Screen | What happens |
|---|---|---|
| 1 | Setup | Pick language (native script, tap to hear), city, or "Use demo worker" |
| 2 | Home | Balance card (owed, paid, pending, days) with speaker; giant mic button; demo sample chips |
| 3 | Recording | Hold to speak; timer and pulse; works with tap-to-start/stop too |
| 4 | Confirm | Transcript, extracted card, spoken read-back, underpaid warning; Save or Say again |
| 5 | Ledger | Weeks grouped; underpaid days flagged; "Record locked, cannot be edited" badge |
| 6 | Complaint | Choose official language; hear summary; printable PDF; share on WhatsApp |

Demo worker: Ramesh Kumar, Hindi, Bengaluru, 12 seeded days including underpaid days, an advance and an 11-hour day.

---

## Slide 8: How it works (technology)

- **Frontend:** vanilla JS, mobile-first, no build step; MediaRecorder for audio.
- **Backend:** FastAPI + SQLite; one container, `docker compose up`.
- **Speech to text:** Sarvam AI Saaras v4 (codemix mode). **Text to speech:** Sarvam Bulbul v3, with browser speech as fallback. **Translation:** Sarvam Translate. **Extraction:** Sarvam 105B LLM with a strict JSON schema, plus a rule-based fallback.
- **Audio:** ffmpeg converts browser audio to 16 kHz mono wav.
- **Ledger:** per-worker SHA-256 hash chain, append-only; a verify endpoint recomputes the chain; complaint prints the head hash.
- **Wage check:** state minimum wage table (illustrative placeholders) plus overtime at 2x.
- **Resilience:** works end to end with no API keys (demo mode); every provider failure degrades to a friendly message or fallback.

---

## Slide 9: Third-party dependencies, costs and availability risks

| Dependency | Use | Cost / terms (as published at time of writing; verify) | Availability risk |
|---|---|---|---|
| Sarvam AI STT | Transcription | About ₹30 per hour of audio (₹0.49/min); ₹100 free credits | Vendor outage, price change, rate limits |
| Sarvam AI TTS (Bulbul) | Spoken read-back | About ₹10 per 10,000 characters | Same |
| Sarvam LLM | Extraction | Per-token pricing | Same; rule-based fallback exists |
| Sarvam Translate | Complaint statement | Per-character pricing (verify) | Static labels work without it |
| Bhashini (government) | Free fallback ASR/TTS/translation | Free; requires onboarding and approval | Onboarding friction; SLA unclear |
| AI4Bharat IndicConformer | Self-hosted open ASR models | Open models; GPU hosting cost (est.) | Engineering and ops effort |
| WhatsApp Business API, IVR telephony | Later phases | Per-conversation / per-minute telephony charges (to be quoted) | Provider approval, template rules |
| ffmpeg | Audio conversion | Open source | Negligible |

---

## Slide 10: Risks and mitigations

| Risk | Detail | Mitigation |
|---|---|---|
| Dialect accuracy | On a 2026 telephone-speech benchmark, out-of-region dialect speakers can see **55-65% word error rates**; Bhojpuri about **21% WER at best** | Spoken read-back confirmation by the worker; editable fields; never guess missing values; store the original transcript; plan dialect fine-tuning with partner recordings |
| Vendor lock-in | Single speech provider | Provider abstraction layer (`sarvam.py` is one adapter); Bhashini and IndicConformer as alternates |
| Provider outage or no key | STT/TTS unavailable | Rule-based extraction; browser speech synthesis; demo mode; offline queue in roadmap |
| Wrong minimum wage data | Placeholders may be outdated | Clearly labelled; partners to supply notified rates; not legal advice |
| Misuse or retaliation | Contractor may retaliate if complaint is known | Worker controls sharing; no auto-reporting; data stays on server per consent |
| Trust in evidence | Courts may question self-recorded logs | Hash chain, timestamps, optional location; a record is more than none; partners can countersign |

---

## Slide 11: Unit economics (cost per worker per month)

**Assumption:** one 20-second entry per day, 30 days.

- Audio per month: 30 x 20 s = 600 s = **10 minutes**.
- STT: 10 min x ₹0.49/min = **₹4.9, about ₹5**.
- TTS read-back (est.): about 150 characters per entry x 30 = 4,500 characters; at ₹10 per 10,000 characters = about ₹4.5. Spoken summaries add a little. Using browser speech instead costs ₹0.
- LLM extraction (est.): roughly 500 tokens per entry x 30 = 15,000 tokens; negligible per-token cost, under ₹1 (estimate; verify current pricing).
- **Total: about ₹10-12 per worker per month (est.)**; about ₹5 if browser TTS is used.
- Infrastructure: a single small container serves thousands of workers (est.); storage is text only.
- At 10,000 workers: about ₹1.0-1.2 lakh per month in provider cost (est.), or about ₹120-145 per worker per year.
- Cost scales linearly with usage; there is no per-seat licence.
- The ₹100 free credits equal about 200 minutes of STT, roughly 20 worker-months of speech (est.), enough to start a small pilot.

---

## Slide 12: Go-to-market (free for workers)

**Principle: free for workers, paid for by those who benefit from fewer disputes and better evidence.**

- **Distribution:** unions and worker collectives; migrant-worker NGOs such as Aajeevika Bureau and CMID; India Labourline counsellors; construction welfare boards; site-level community leaders.
- **Funding:** CSR budgets of construction and real-estate firms (fair-wage compliance); philanthropic grants; state labour departments as B2G buyers (dashboards, aggregated insight); later, low-fee SaaS for NGOs.
- **Channel path:** web app now, then WhatsApp voice notes and IVR for feature phones.

**Pilot plan: 100 workers, 3 sites, 8 weeks**

- Weeks 1-2: onboard with a partner NGO or union; shared-phone setup; language checks.
- Weeks 3-6: daily logging; weekly read-back accuracy audit.
- Weeks 7-8: dispute support; evaluation with partners.

**Pilot metrics:** daily logging rate; read-back accuracy (entries confirmed without edit); underpayment flagged (days and amount); disputes resolved and amount recovered; cases returned for lack of evidence (target: down vs. baseline).

---

## Slide 13: Competition and alternatives

| Alternative | Gap |
|---|---|
| Contractor's notebook | Controlled by the party that may underpay; worker has no copy |
| e-Shram registration | Records identity and benefits eligibility, not work done or wages owed |
| Merchant ledger apps (OkCredit, Khatabook) | Built for shopkeepers (merchant side), text-based, not worker-side wage evidence |
| Helplines (e.g. India Labourline) | Limited languages (about 4) and hours (8am to 6pm); need evidence the worker does not have |
| Paper diaries / photos of attendance | Hard to verify; easy to lose; literacy barrier |

**Hisaab's edge:** worker-side, voice-first, multilingual, read-back confirmed, tamper-evident, with the complaint generated in the local official language.

---

## Slide 14: Impact metrics and roadmap

**Impact metrics (to be measured in the pilot)**

- Share of workers logging 5+ days a week.
- Read-back accuracy.
- Underpaid days flagged and total shortfall value flagged.
- Disputes resolved and amount recovered.
- Share of cases returned for lack of evidence, vs. baseline.
- Time for a counsellor to prepare a case.

**Roadmap**

- Now: working prototype (web, demo mode, 8 worker languages, 4 complaint languages).
- Next 3 months: pilot with 100 workers; WhatsApp voice notes; notified minimum wages verified with a legal partner.
- 3-9 months: IVR / phone-call access for feature phones; union and helpline dashboard; offline mode with sync.
- 9-18 months: more dialects (Bhojpuri, Maithili) with ASR fine-tuning on consented data; anchored ledger hashes; state department integrations.

---

## Slide 15: Team and the ask

**Team:** Vimal Sekar, Lead Data and AI Engineer. About 8.5 years in data engineering and about 3 years building AI/ML systems and enterprise agents. Solo builder of this prototype; hackathon submissions dictated with Wispr Flow.

**The ask**

- Pilot partners: 1-2 migrant-worker NGOs or unions, and a site contractor willing to host a 100-worker pilot in Bengaluru or Kochi.
- Speech credits and mentorship: higher Sarvam quotas, access to dialect data, and Bhashini onboarding help.
- Funding or CSR sponsor for an 8-week pilot (provider cost is small, about ₹1,200 per 100 workers per month (est.); the real spend is field staff).
- Legal advisor to validate minimum wage tables and complaint formats per state.

**Hisaab: Your Work, Your Record.**
