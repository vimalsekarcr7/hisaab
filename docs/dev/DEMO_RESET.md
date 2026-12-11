# Demo reset (rehearsals)

`POST /api/casework/admin/reset-demo` (admin caseworker token, `DEMO_SEED` on) calls
`demo_reset.demo_reset(conn)`: in one transaction (Postgres advisory xact lock 727275, same as the boot seed)
it deletes the demo worker's (Hisaab ID HS-1001 only) entries, entry_members, gang members, engagements,
evidence + custody, witnesses, injuries, work types, agent sessions/turns, cases + notes + events,
casework access log rows, worker flags, WhatsApp reminders/link codes/set-PIN links (wa_sessions only lose
their agent session pointer), then re-creates the boot diary (`seed.seed_diary`) and the two demo cases
(`casework.seed_demo`). Kept: the worker row (language/city restored to hi-IN / Bengaluru), Hisaab ID, PIN,
consents, audit log, worker_org_links (re-linked if revoked), WhatsApp number links, anchors.
Result: 12 entries, 2 engagements, balance owed 650, 2 cases, valid hash chain. Audit action `demo_reset`.
Returns 404 if the demo worker does not exist, 403 for non-admins, 401 without a caseworker token, 409 when
`DEMO_SEED` is off. UI: caseworker dashboard, sidebar, "Reset demo data" (admin only, in-page confirm modal).
Tests: `backend/tests/test_demo_reset.py`.
