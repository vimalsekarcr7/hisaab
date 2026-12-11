# UTR / UPI reference number

Workers can attach the UPI reference (UTR) to each payment they log. A bank, labour office or police station can check
that number with the bank. A screenshot can be faked; a UTR can be checked. Tag `utr`. No migration.

## RRN vs UTR (what the number is)

* **UPI reference / RRN** (Retrieval Reference Number): 12 digits. Shown by every UPI app under the payment as "UPI
  transaction ID", "UPI Ref No" or "UTR".
* **UTR** (Unique Transaction Reference) of NEFT / IMPS / RTGS: 16 to 22 letters and digits (for example a bank code prefix).
* Hisaab accepts both: 12 digits, or 16-22 letters+digits. Input is made uppercase and spaces, dashes and underscores are
  removed. Anything else is rejected with a clear message (never silently stored). Not the same as the "Google Pay / PhonePe
  transaction ID" (T2012...), which is an app-side id: the bank-side reference is the one to use.

**Legal caution.** The worker's own diary plus a UTR is a pointer a bank can verify, not proof by itself. The **bank's own
statement** (or a certified statement from the payer's bank) is the strongest proof of a payment; Hisaab never claims to
verify a UTR. Under Code on Wages s.59 the employer must prove payment, so a UTR the worker logged can help a helpdesk ask the
bank. Have a lawyer review before filing.

## How it is stored

Inside the payment entry's `meta` (`meta.utr`), which the ledger hash v2 covers: changing, adding or removing a UTR after the
fact breaks the chain at that entry (tested). Entries without a UTR are byte-for-byte as before.

* Applies to entries that record money received: `payment`, `settlement`, and `work` / `piece_work` with `amount_paid > 0`.
  On any other entry a UTR is dropped silently (an `advance` is money out, not a UPI receipt).
* `utr.py` `before_entry_save` hook: `data["utr"]` (draft / form field) or `meta.utr` is validated and normalised into `meta.utr`.
  An invalid typed value is HTTP 422 with the message below. Valid duplicates are saved (a warning, not a block).

## Capture

* **Rule parser (offline, no key)** `extractor.rule_extract` lifts the reference out of the text first (`utr.extract`), so its digits can
  never become an amount or hours, then parses the rest as before. A UTR is recognised only after a keyword:
  `UTR, RRN, ref, reference (no.), txn, transaction (id), sandarbh, lenden`, and in script: `यूटीआर रेफरेंस संदर्भ ट्रांजैक्शन
  लेनदेन`, Bengali `ইউটিআর রেফারেন্স`, Odia `ୟୁଟିଆର ରେଫରେନ୍ସ`, Tamil `யூடிஆர் பரிவர்த்தனை`, Telugu `యుటిఆర్ రిఫరెన్స్ లావాదేవీ`,
  Kannada `ಯುಟಿಆರ್ ರೆಫರೆನ್ಸ್ ವಹಿವಾಟು`, Malayalam `യുടിആർ റഫറൻസ് ഇടപാട്`, Marathi `यूटीआर संदर्भ`, Gujarati `યુટીઆર રેફરન્સ`, Punjabi
  `ਯੂਟੀਆਰ ਰੈਫਰੈਂਸ`, Assamese `ইউটিআৰ ৰেফাৰেন্স`. Digits typed (ASCII or native digits, groups of four, dashes) or spoken digit by digit
  in any language (`number_words.digit_runs` / `digit_token`, shared with `parse_phone`; "double five", "triple" work). Filler words
  ("number", "is", "नंबर", "है") between keyword and digits are skipped. The longest valid prefix is taken, so
  "UTR 412345678901 400 mile" keeps the amount 400. Digits without a keyword are never guessed. Fewer than 6 digits after a keyword
  are left alone (not an attempt); a longer invalid number is dropped but still removed from the amount parsing.
* **LLM path**: `utr` in the extraction schema and prompt (only if said, never invented; "not an amount, not hours"). The value is
  validated like everything else and dropped when invalid. When the rule parser finds a clear number in the transcript, the model is
  shown `[reference number]` instead of the digits (it cannot misread them as money) and the deterministic value wins.
* **Confirm screen** (`features/utr.js`, slot `confirmExtras`): on payment-like drafts an optional "UPI reference (UTR)" field
  (tap to add, numeric keyboard, live check, calm duplicate warning). Read-back (spoken and shown): "UTR ending 8 9 0 1" (last four,
  digit by digit, in the worker's language: `utr_text.py`, appended in `i18n.confirmation_text` and `ledger_text.read_back`).
* **Voice agent / WhatsApp text**: same extractor, so `log_work_entry` and `record_payment` get it for free; the draft carries `utr`
  to `ledger.save_entry`.

## Show it

* Ledger rows (slot `ledgerEntryExtras`): chip "UTR ••••8901"; tap = full number, copy, and "Your bank or helpdesk can check this
  number with the bank". A later entry with the same UTR shows "This UTR is already on 4 Dec's entry".
* `GET /api/workers/{id}/utr/check?utr=...` -> `{valid, utr, message, duplicate}`.
* Proof meter: see `PROOF.md` (UTR change). Complaint and caseworker packet "Proof attached": full numbers with date and amount.
  Full-record export: ledger table adds `UTR <number>` to the money column. All of this is the worker's own data. Demand letter
  (settle): not changed (optional item skipped to keep the change small).

## Strings and review

12 languages everywhere (`frontend/js/features/utr-strings.js`, `backend/app/utr_text.py`). Hindi and English written carefully;
bn, od, ta, te, kn, ml, mr, gu, pa, as are Claude drafts and **need a native speaker**: `utr_label`, `utr_hint`, `utr_ending`,
`utr_copy`, `utr_copied`, `utr_note`, `utr_dup`, `utr_bad`, and the spoken `ending` / `invalid` texts.
Not yet reviewed by ear: how Bulbul reads "UTR" and the spaced digits in each language.

## Known gaps

* Alphanumeric bank UTRs cannot be typed on a purely numeric keypad (the field uses `inputmode=numeric`; paste or the full keyboard
  switch works). Spoken alphanumeric UTRs are not parsed (only typed ones, as one token).
* Rule parser needs the keyword; a bare 12-digit number is never taken as a UTR.
* No bank lookup: Hisaab does not verify a UTR.
