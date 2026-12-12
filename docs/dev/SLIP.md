# Wage slip (हिसाब पर्ची)

A weekly or monthly slip the worker can read at a glance, download (print / save as PDF) and send on WhatsApp.

- **Three boxes:** work money (earned) · money received · balance still to get (or "you took more by").
- **One row per day:** date · what happened (icons + words) · work money · received · balance after that day.
- **Carried in:** the balance from before the period is the first row, so the last balance always equals Home's "you are owed".
- **Also shown:** days worked, advance / kharchi / cuts, a minimum-wage shortfall line, the hash-chain record check,
  signature lines for the worker and (optionally) the contractor.
- **Honest label:** "This is the worker's own record kept in Hisaab. It is not a receipt from the employer."

Money model is the ledger's (`balance.py`): earned = work + piece work + withheld; received = paid + advance + kharchi;
cuts = deductions; balance = earned − received − cuts.

| Where | What |
|---|---|
| `backend/app/slip.py` | period maths, rows, running balance, printable page, spoken + WhatsApp text |
| `backend/app/slip_text.py` | all words, 12 languages (hi/en reviewed; others need a native speaker) |
| `backend/app/routes/slip.py` | `GET /workers/{id}/slip`, `GET …/slip/page`, `POST …/slip/link`, `GET /slip/view/{token}` (signed, 10 min) |
| `frontend/js/features/slip.js` | screen `slip`, Home button, More › My money, voice period hint (`ui.slip_period`) |
| `backend/tests/test_slip.py` | 38 tests |

Voice: "इस हफ़्ते की पर्ची दिखाओ", "पिछले महीने की पर्ची दिखाओ", "open wage slip", "is mahine ki parchi dikhao",
or just "हिसाब पर्ची". Words for month / last are in `slip._MONTH` / `slip._LAST` (12 languages).
