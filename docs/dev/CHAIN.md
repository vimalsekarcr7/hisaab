# Contractor chain, what was promised, mukadam lump sums, rights screen ("chain")

Pay flows builder > contractor > sub-contractor > mukadam > workers, often as one lump sum for a gang, and debt starts in the home village (advance + a promised wage). Disputes live in the gap between the promise and what was paid. This feature records both and compares them.

## Files
Backend: `chain.py` (logic), `chain_rules.py` (rule parsers), `chain_text.py` (8-language text), `routes/chain.py` (API + voice tools), `migrations/150_chain.sql`.
Frontend: `js/features/chain.js`, `chain-strings.js`, `css/features/chain.css`. Tests: `backend/tests/test_chain.py`.
Shared files touched (all tiny, marked `chain:`): `routes/__init__.py` (+2), `voice_agent.py` (+8: `EXTRA_RULES` hook), `seed.py` (+11), `demo_reset.py` (+2), `routes/casework.py` (+3, packet section), `features/index.js` (+3), `index.html` (+1), `sw.js` (PRECACHE entries only, VERSION not bumped).

## Data
- `chain_links`: ordered per engagement (`seq`), role (principal_employer, contractor, sub_contractor, mukadam, agent, other), name, optional phone (masked in the API), how paid (cash, upi, lump, other). Soft delete.
- `hiring_terms`: append-only versions (`active=1` is current): place hired (village/district/state), hired_on, recruiter, promised rate (+unit), advance and repayment (from_wages/cash), food/room/travel (provided/deducted/worker), food deduction per day, agreed deductions, pay period, expected days. A real capture also saves a **`note` ledger entry** through `ledger.save_entry` with `meta.hiring_terms`, so the terms are sealed in the v2 hash chain; `hiring_terms.entry_id/terms_hash` point at it. No new entry type was needed.
- `chain_signals`: bonded-labour signs the worker reported. They also write `casework.worker_flags`, so the existing helpdesk pathway sees them.
- Mukadam lump sums have no table: each day is a normal **team work entry** (`gang.py` path) with the facts in the hashed `meta.lump`.

## Lump sum
"मुकादम ने 5 लोगों के 3500 दिए": head count includes the worker. Equal split in whole rupees (odd rupees to the first people), editable per person (must not exceed the total). Everybody in the team is credited through `entry_members` exactly as for `log_team_work`; people not in the team are recorded in `meta.lump.unnamed` (their money is not invented into anyone's account). Several days become one entry per day. Shortfall versus the promised daily rate (terms, else the engagement rate) goes into `meta.lump.shortfall_each` and the alerts. The payer is added to the chain as a mukadam (how paid: lump) if new.

## Alerts (`GET /api/workers/{id}/chain/alerts`)
rate_below_promise (earned < promised, pro-rated up to 8 h), advance_over_recovered (deductions with reason advance/peshgi > advance amount), deduction_not_agreed (reason not in the agreed list), held_beyond_period (pending older than the agreed pay period), lump_short. Texts come in all 8 languages. They are deliberately **not** added to `ledger.summary`, so balance and the s.17 overdue alert are untouched.

## Rights screen (bonded-labour signs)
Triggered by the worker's own words (voice tool `report_bonded_signs`, the "Tell us what is happening" checklist, or a helpdesk flag) or by wages unpaid 45+ days. Never by an ordinary late payment. Calm wording, general legal information (Bonded Labour System (Abolition) Act, 1976) and a button to the existing helpdesk flow (`help` screen). In discreet mode: neutral title ("Information"), no signal list, no red/alert styling, nothing alarming spoken aloud. **Legal text is general information only and must be verified by a lawyer before launch.**

## Endpoints (all call `auth.require_worker_access`)
`GET /api/workers/{id}/chain`; `POST|PATCH|DELETE .../chain/links[/{lid}]`; `GET|PUT .../chain/terms`; `POST .../chain/terms/parse`; `GET .../chain/alerts`; `POST .../chain/lumpsum/{parse|preview}` and `POST .../chain/lumpsum`; `GET|POST .../chain/red-flags`, `POST .../chain/red-flags/parse`; `GET /api/chain/ping`.

## Voice (confirm=True tools read back first)
`log_mukadam_payment`, `record_hiring_terms`, `add_chain_link`, `report_bonded_signs`; read-only `show_chain`, `check_promised_vs_paid`. Rule parser (works with no LLM key; hooked in through `voice_agent.EXTRA_RULES`): hi-IN and en-IN (romanised Hindi too) and bn-IN fully; od/ta/te/kn/ml only recognise the role/people/day words for lump sums.
Phrases: "मुकादम ने 5 लोगों के 3500 दिए", "mukadam paid 3500 for 5 people for 1 day", "মুকাদ্দম ৫ জনের ৩৫০০ টাকা দিয়েছে"; "गाँव में 5000 एडवांस मिला, 700 रोज़ बोला था, खाना उनका"; "hired in Siwan, Bihar; promised 700 per day; advance 3000; food deducted 100 per day"; "ठेकेदार ने मेरा आधार कार्ड रख लिया", "एडवांस चुकाए बिना जाने नहीं देते".

## Complaint and packet
Additive section "Chain of contractors and what was promised" (complaint via `hooks.complaint_sections`, case packet via `routes/casework.py`): chain table with every name and role, promised terms, promised-vs-received list. Does not touch the proof agent's "who the employer is" section. Note the older single-line "Chain of contractors" row in the claim context is a different, existing field.

## Demo data
`chain.seed_demo` (called from `seed.seed_diary`, so boot seed and `demo_reset` restore it; `chain.ensure_demo` tops up an older demo DB; idempotent): chain Suresh > "Fictional sub-contractor (demo)" > "Rajesh (demo)", terms "hired in Siwan, Bihar; promised 700/day; advance 3000; food deducted 100/day". **It writes no ledger entry**, so entries stay 12, balance Rs 650, overdue Rs 200 and the demo voice lines behave as before (tests assert it). The demo shows one new alert: 4 days paid below Rs 700 (Rs 350). Demo terms are therefore not sealed by a note entry (`entry_id` null); only real captures are.

## For native review
All non-hi/en strings (`chain_text.py`, `chain-strings.js`: bn od ta te kn ml) are machine-assisted. The rights-screen wording and the Act's name in each language need a native speaker and a lawyer.

## Known gaps
Lump-sum entry by form needs team members added first; payments to people outside the team are noted, not credited. Terms captured by voice cannot name several recruiters. The rule parser's place extraction only knows 9 source states. Moving a chain link patches `seq` without renumbering neighbours.
