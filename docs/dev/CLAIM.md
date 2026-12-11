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
  Without an LLM key the offline rule router has no case intent, so this needs the normal LLM path.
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
Offline (no LLM key) voice routing for the case question; WhatsApp "hearing reminder the day before" is not scheduled;
the dashboard add-on is DOM-injected and English only; worker consent is in-app only (no voice consent).
