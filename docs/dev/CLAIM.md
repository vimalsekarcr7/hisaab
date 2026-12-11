# Claim: after the claim PDF

Where to file, My case, hand-over between helpdesks, report without my name, private help.
Backend `backend/app/claim.py`, `claim_text.py`, `routes/claim.py`, migration `170_claim.sql`.
Frontend `js/features/claim.js`, `claim-strings.js`, `css/features/claim.css`, `js/casework/directory.js`.
Tests `backend/tests/test_claim.py`.

## Shared-file edits (all marked `claim:`)
`routes/__init__.py` (router), `casework.py` (status-change hook in `set_status`, demo hearing in `seed_demo`),
`whatsapp.py` (flush queued updates on inbound message), `demo_reset.py` (clear claim tables),
`features/index.js`, `sw.js` (PRECACHE add only, VERSION untouched), `casework.html` (one script line).

## Behaviour
- **Directory** `authorities`: only rows with `verified=1` were read from the page in `source_url` on 2026-12-11.
  A verified row needs a source URL; `last_checked` is set when verified. Everything else shows "check before going".
  Admin caseworkers add/edit/hide (Directory page in the dashboard). Nearest lookup: district, then state, then national.
- **Worker updates**: status changes are shared automatically (private status notes are not). Hearing dates and notes
  marked "share with worker" go through `POST /api/casework/cases/{id}/worker-update`. WhatsApp: sent inside the 24 h
  window (`wa_links.last_inbound_at`), otherwise queued in `claim_wa_queue` and sent on the next inbound message.
- **Voice**: `get_case_status` is re-registered (this module loads last) to answer status plus next date.
  Phrases: "मेरे केस का क्या हुआ?", "Mera case kahan tak pahuncha?", "What happened to my case?", "When is my next hearing?".
  fix5: a keyword route (`fix5.case_match`, run before the LLM, so it works with `SARVAM_API_KEY` empty) answers
  these in all 12 languages ("मेरे केस का क्या हुआ?", "अगली तारीख कब है?", "আমার পরের শুনানি কবে?", "என் வழக்கு என்ன ஆனது?",
  "నా కేసు ఏమైంది?", "ನನ್ನ ಕೇಸ್ ಏನಾಯಿತು?", "എന്റെ കേസ് എന്തായി?", "माझ्या केसचे काय झाले?", "મારા કેસનું શું થયું?",
  "ਮੇਰੇ ਕੇਸ ਦਾ ਕੀ ਹੋਇਆ?" ...) with the same `get_case_status` tool. It does not take "शिकायत बनाओ", balance questions or
  "आज की तारीख क्या है".
- **Handover**: caseworker requests (share or transfer) -> worker agrees in My case -> caseworker completes. No consent,
  no move (409 `worker_consent_required`). The receiving org gets a worker link and, for share, a new case (source
  `handover`); transfer moves `cases.org_id`. Every step goes to `claim_audit`.
- **Anonymous report**: no name, phone, Hisaab ID, exact dates (month and year only) or amounts. Names of the worker and
  team members and long digit strings are scrubbed from free text. One affected worker gives a warning; co-workers
  (active `gang_members`) give the group-claim (s.45(5)) nudge.
- **Private help**: `safety_notes` is read only with `require_worker_self` (a linked caseworker token is refused) and no
  caseworker, packet, complaint or export code reads it. Sharing is per note to one linked org; the caseworker sees it
  only at `/casework/workers/{id}/shared-safety-notes`. Voice notes are transcribed with a null worker id and only the
  text is kept. Quick exit clears the screen state and locks discreet mode. The More item is hidden in discreet mode.

## fix5: hearing reminders

For a hearing date shared with the worker (the latest `case_updates` row of kind `hearing` of an open case; a
caseworker-only `next_action_date` is never used; rescheduling replaces the date) the worker gets a reminder **the day
before** and **the morning of** the hearing:

- WhatsApp: `fix5.run_hearing_reminders`, called at the start of `whatsapp.run_reminders` (the daily cron), before the
  wage and welfare-registration passes because it is the time-critical one. Same rules as the welfare pass: free text
  inside the 24 h window; outside it the text is queued in `claim_wa_queue` and goes out on the worker's next message
  (the text carries the date, so it is never wrong when late); never between 20:00 and 08:00 IST; at most one WhatsApp
  reminder per worker per day, shared through `wa_reminders` with the wage and welfare passes; each reminder once
  (`hearing_reminders`, migration `200_fix5.sql`); only active links (STOP unlinks). Text: date, helpdesk name and what to
  bring (ID, printed application, evidence). No status, amount, case title or place (the place is not stored).
- In-app: Home banner `claim-hearing` (`claim.js` `homeTop` slot, `GET /api/workers/{id}/fix5/hearing-banner`) today or
  tomorrow, tap opens My case.
- hi / en reviewed, the other ten languages (`fix5_text.py` `hear_d1`, `hear_d0`; `claim-strings.js`) need native review.
- The reminder `day` key is the IST date; the wage pass uses the server date, which is IST in our containers (`TZ`).

## Sources (fetched 2026-12-11)
| Entry | Source | Result |
|---|---|---|
| NALSA helpline 15100, Centre for Citizen Services address | https://nalsa.gov.in/ | verified |
| NCW helpline 14490 (24x7) | https://ncw.gov.in/ | verified |
| Chief Labour Commissioner (Central), samadhan portal link | https://clc.gov.in/ | listed, no phone |
| Telangana Dept of Labour address (Taks Bhavan, Chikkadpally) | https://labour.telangana.gov.in/ | address verified, no office phone |
| Karnataka Labour Dept | https://labour.karnataka.gov.in/ | certificate error, unverified |
| Tamil Nadu Labour Dept | https://labour.tn.gov.in/ | opens, no address or phone, unverified |
| Kerala Labour Commissioner | https://lc.kerala.gov.in/ | certificate rejected, unverified |
| Karnataka BOCW Welfare Board | https://kbocwwb.karnataka.gov.in/ | opens, no contact on page, unverified |
| NCW older domain, labour.gov.in, wcd.gov.in, eshram.gov.in | | refused / no helpline text; nothing taken from them |

Not included because unverified: Women Helpline 181, Labourline, state inter-state migrant cells, state BOCW boards
for Telangana, Tamil Nadu and Kerala, any district office phone.

## Verify with a lawyer
- s.45(6) Code on Wages 3-year limit and the "oldest overdue day" start used for it; state rules may differ and the
  Code's state notification status varies.
- POSH Act 2013: Local Committee sits at the district (DM-constituted) for workplaces with no Internal Committee.
- Handover consent text and what "same as your helpdesk sees" covers (scope `profile,ledger,evidence,cases`).
- Anonymous report to an inspector: whether an inspector may act on an unnamed complaint differs by state.
- Hindi and English strings are reference; bn, od, ta, te, kn, ml strings in `claim-strings.js` and `claim_text.py`
  need native-speaker review.

## Known gaps
The hearing place and time are not stored (the reminder tells the worker to ask the helpdesk); the dashboard add-on is DOM-injected and English only; worker consent is in-app only (no voice consent).
