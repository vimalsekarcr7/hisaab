# Hisaab — finale demo script (13 Dec)

Target: **5 minutes** demo + Q&A. A 3-minute cut is marked ✂️ (skip those beats).
Live app: https://hisaab-indol-six.vercel.app · **Mac demo page: /stage.html** · Caseworker: /casework.html · Accuracy: /eval.html

---

## ⏱️ Evaluation round 1 — the 4-minute slot (use THIS)

Rules: **4 minutes per team: 2–3 min live demo, then Q&A** with a mentor who did not guide you. "Complete your core task live, then show your strongest feature." Submit **13:30–14:30** (Google Form): GitHub link, PowerPoint, live app link.

**Submit in the form**
- GitHub: `https://github.com/vimalsekarcr7/hisaab` (main = latest)
- PowerPoint: `~/Downloads/Hisaab-Pitch-Deck-SUBMISSION.pptx` (PDF copy next to it)
- Live app: `https://hisaab-indol-six.vercel.app`

**Before the slot (1 minute):** Mac on stage.html (Phone + helpdesk), Ramesh open in Hindi, helpdesk signed in, mic allowed, one warm-up question ("मेरा कितना बाकी है?"). Voice status OK (if not: type in the voice box; the demo still works).

| Time | Do | Say |
|---|---|---|
| **0:00** | Home on screen | "This is Ramesh, a mason from Bihar in Bengaluru. He's paid cash by a contractor, with no payslip. Migrant construction workers lose about a month's wages a year, and cases fail for lack of a record. Hisaab gives him that record, by voice." |
| **0:20** | Hold 🎙️: **"आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी"** | (let it read back) "It understood site, contractor, hours, paid and pending, and flags ₹275 below the minimum wage. Nothing is saved until he says yes." |
| **0:50** | Say **"हाँ"** → tap **Ledger** | "Saved, and locked: every entry is hash-chained. That's the core task, done by voice." |
| **1:05** | Say **"इस हफ़्ते की पर्ची दिखाओ"** | "Every week he gets his own wage slip: work money, received, what's still owed, printable in his language with English underneath." |
| **1:25** | Say **"मेरा सबूत कितना पक्का है?"** | "A diary alone is weak, so Hisaab asks who the contractor really is: his UPI name, the company on the site board with its RERA number, a co-worker. Proof: strong." |
| **1:50** | Say **"सुरेश को पैसे माँगने का पत्र बनाओ"** | "Most money comes back by asking in writing. One line makes a polite letter with the exact numbers, sent from his own WhatsApp. If that fails, a Section 45 complaint in Kannada is one tap away." |
| **2:15** | Click **Helpdesk** on stage.html | "And the helpdesk sees the case. Free for workers; helplines, CSR and labour departments pay. That's Hisaab." |

**Strongest feature, if the mentor asks for one thing only:** the proof + letter path (evidence that gets the worker paid).

**Likely questions — one-breath answers**
- **What did you build yourselves?** "Sarvam does speech-to-text, text-to-speech and translation. We built the rule parser in 12 languages and Hinglish, a voice agent with 55 tools that drives every screen, the wage-law engine, the hash-chained ledger and proof meter, the wage slip, letter and complaint, the helpdesk, the WhatsApp bot and 1,890 tests." (Show `/how.html` if there is time.)
- **What if the voice or AI service fails?** "Every Sarvam call is metered with a circuit breaker. If the AI is down, our own rule parser understands typed entries, the read-back uses the phone's voice, and the mic says 'voice is resting, type below'. The record still gets made." (Type an entry in the voice box to show it.)
- **Who is your user?** "Inter-state migrant construction workers paid daily cash by a labour contractor: no payslip, Hindi or Bhojpuri speakers working where the office speaks Kannada or Tamil, on a basic shared phone."
- **Cost?** "About ₹10–15 per active worker per month in AI cost, capped by quotas and a daily budget; free for workers."
- **Accuracy?** "Every amount is read back and can be corrected by voice; big amounts go to a keypad. Our test set is synthetic; real dialect testing is our pilot."
- **Is a self-kept diary evidence?** "On its own, weak, and we say so. That's why the proof meter collects the payer's UPI name, the principal employer, a co-worker and the contractor's own confirmation. Under the Code on Wages the employer must prove payment."
- **Real users?** "Not yet our own interviews. Our evidence is field research and helpline case data. The next step is a 60-day pilot at one helpline centre."
- **Offline?** "Speech-to-text needs the network. With no signal the worker types or taps; entries save on the phone and sync."

> Each "हाँ" adds one real entry to the presenter diary (₹300 pending more each time). If you want the same numbers every round, say **"रद्द करो"** instead of "हाँ" after showing the read-back, or use a "Try it yourself" copy for the demo.

---

## Setup on the Mac (no phone needed)

1. Chrome → **https://hisaab-indol-six.vercel.app/stage.html** → **Control + Command + F** (full screen).
   Left: the worker's phone app (live, real size, scaled). Right: the helpdesk dashboard. Top buttons: **Phone / Phone + helpdesk / Helpdesk**.
2. In the phone (left): tap **Presenter demo** → Ramesh (`HS-1001` / PIN `1234`), language **हिन्दी**.
3. In the helpdesk (right): code **DEMO**, PIN **2468** → Sign in.
4. Click the 🎙️ orb once and **allow the microphone** when Chrome asks (Mac mic). Test: "मेरा कितना बाकी है?".
5. Optional, to say "this is the real Android app": Android Studio → Device Manager → **Hisaab_Demo** ▶ → Hisaab icon.
   (Emulator mic: ⋯ → Microphone → "Virtual microphone uses host audio input".)
6. HDMI to the projector: set the Mac display to **Mirror**; Chrome zoom 100%.

Measured on the live site (12 Dec, typed turns, real Sarvam): entry read-back ~4.5 s, correction ~4 s, "हाँ" ~1 s,
team split ~9 s, wage slip ~1.3 s, proof ~3.4 s, demand letter ~2.2 s, complaint ~1.2 s. Spoken turns add ~1–2 s for speech-to-text.

---

## Night before (checklist)

- [ ] Mac charged, Chrome updated, **stage.html** set up as above (phone optional: Hisaab APK `~/Downloads/Hisaab.apk`).
- [ ] Logged in as **Ramesh** (demo button, `HS-1001` / PIN `1234`), app language **हिन्दी**.
- [ ] Mentors who want to play: tell them to tap **"Try it yourself"** (a private 24-hour copy, see docs/dev/SANDBOX.md), not the "Presenter demo (shared)" button, so your Ramesh stays clean.
- [ ] Helpdesk signed in on the right of stage.html (code `DEMO`, PIN `2468`); accuracy page in a second tab.
- [ ] Sarvam credits topped up (each voice turn ≈ ₹0.5–1). Check: hold the orb, ask "मेरा कितना बाकी है?".
- [ ] Mobile data **and** a hotspot as backup. Volume up (the read-back is part of the demo).
- [ ] WhatsApp (if set up): your number linked by sending **DEMO** to the test number; a test voice note answered.
- [ ] **Reset demo data on the caseworker dashboard right before presenting** (sidebar, bottom: "Reset demo data", admin only, confirm in the pop-up). It restores Ramesh (HS-1001) to the 12-day diary, balance ₹650, 2 cases; real workers are never touched.
- [ ] Rehearse with **"रद्द"/cancel** at the end of practice entries so the demo ledger stays clean.
- [ ] Rehearse every spoken line below on the real phone at least twice.
- [ ] For the contractor ✔ beat: make sure WhatsApp on the demo phone has your own **"Message yourself"** chat, and rehearse send → tap link → ✔ once. **Reset demo data** afterwards (it clears letters, links and answers).
- [ ] **Warm-up, 1–2 minutes before going on stage:** open the app and ask the orb "मेरा कितना बाकी है?" once. The first request after the server has been idle can take 10–15 s (cold start); after that turns take ~2–5 s.

---

## The script

| Time | On screen | You do / say |
|---|---|---|
| **0:00** | Title slide | "Twelve road workers from Rajasthan got ₹4–5 lakh back because they had **photos of the attendance register and the contractor's number**. Twenty-five Surat workers lost ₹6 lakh because they had nothing (PARI, 2024). In one Ernakulam court session, **34 of 38 cases were returned for lack of evidence**. The record decides the case. Hisaab gives workers that record — with their voice." |
| **0:30** | Phone (mirrored): Home | "This is Ramesh, from Bihar, working in Bengaluru, in Hindi. Big buttons, no typing. It already tells him: **Suresh owes him ₹650**, and ₹200 is **overdue** under the Code on Wages." (point to the red alert) |
| **0:50** | Hold the 🎙️ orb | Say: **"आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी"** |
| **1:00** | Read-back plays | Let it speak. "It understood site, contractor, hours, paid, pending — and it **flags ₹275 below minimum wage**. Nothing is saved until he says yes." |
| **1:15** | Correction ✂️ | Say: **"नहीं, 9 घंटे"** → "He can fix just one thing — it re-reads." |
| **1:30** | Confirm | Say: **"हाँ"** → "Saved. Every entry is hash-chained — **the record is locked**, change one day and the chain breaks." (open Ledger, point to 🔒) |
| **1:45** | **Wage slip (new)** | Hold orb: **"इस हफ़्ते की पर्ची दिखाओ"** → the slip opens. "Every week or month he gets a **wage slip**: work money, money received, and **what is still owed**, one row per day, carried over from before, so the last line always matches Home. **📥 Download** gives a printable page in his language with English underneath and signature lines; **💬** sends it on WhatsApp; **🔊** reads it to him. It says honestly: *his own record, not the employer's receipt*." (Tap **📥** to show the page for 5 seconds, then close the tab.) |
| **2:00** | Team ✂️ | Hold orb: **"आज मैं और सुनीता ने सरजापुर साइट पर सुरेश के यहाँ 8 घंटे काम किया, 900 मिले"** → it reads back *"आप 450, सुनीता 450"*. "Couples are often paid as '1.5 workers'. Hisaab gives **each person their own balance** — women's work becomes visible." → **"हाँ"** |
| **2:15** | Proof | Hold orb: **"मेरा सबूत कितना पक्का है?"** → it answers *"आपका सबूत मज़बूत है। एक और चीज़ जोड़ सकते हैं…"* and opens **मेरा ठेकेदार कौन है?** "A diary alone is weak in front of the labour authority. So Hisaab answers **who is Suresh**: Suresh Yadav, his phone, the **name on his UPI payment receipt**, and the **company on the site board, Nirmaan Homes, with its RERA number**. That company is the principal employer, legally liable if the contractor doesn't pay. A co-worker, Sunita, has confirmed. **Proof: Strong**, and it tells him the one thing still missing." (Scroll once to show the meter. Names are sample data, marked demo.) |
| **2:40** | Demand letter | Hold orb: **"सुरेश को पैसे माँगने का पत्र बनाओ"** → it answers *"Suresh Yadav के लिए पत्र बन गया। बाकी … रुपये हैं…"* and shows the letter. "Most unpaid wages are recovered by **asking, in writing, with proof**, not in court. Hisaab writes a polite, firm letter with the **exact numbers from his ledger**, a pay-by date, and a copy to the company. He sends it **from his own WhatsApp**; Hisaab never messages the contractor. When he taps *I sent it*, the date is locked into his record." (Tap **💬 Send on WhatsApp** to show the message, then come back without sending.) |
| **3:00** | Contractor confirms ✂️ | Only if rehearsed: in WhatsApp send the letter to **"Message yourself"**, tap the link in it → Suresh's page → **✔ यह सही है** → back in Hisaab the ledger card shows *Confirmed by contractor*. "The letter carries a link. If Suresh taps ✔, that is the **strongest evidence there is**: the employer's own acknowledgement. **Proof: 100.** If he refuses or stays silent, that is recorded too." |
| **3:20** | Claim | Hold orb: **"शिकायत बनाओ"** → claim opens. "If he doesn't pay, one tap: a **Section 45 Code on Wages application** in **Kannada, Hindi and English**, naming the contractor *and* the principal employer, citing s.17, s.43, s.59." |
| **3:35** | stage.html: click **Phone + helpdesk** (or **Helpdesk**) | "When he asks for help, the **helpdesk caseworker** sees the case — ledger, evidence, recovery tracked in rupees. Recovery happens through people; Hisaab is their evidence layer." |
| **3:55** | WhatsApp (if live) | On the phone, send a Hindi **voice note** to the Hisaab number: "मेरा कितना बाकी है?" → voice reply. "**No app needed** — the same agent on WhatsApp." |
| **4:10** | Languages | 🌐 → **தமிழ்** (whole app switches) → "12 languages. A Tamil worker in Bengaluru gets the diary in Tamil and the complaint in Kannada." |
| **4:20** | Accuracy page ✂️ | "We measure ourselves: 212 test phrases, 8 languages, real speech pipeline. On our mini live run amounts were exact, zero invented — and we say clearly this is synthetic speech; real dialect speech is harder, so **every amount is read back and confirmed**." |
| **4:40** | Close | "≈ ₹10–15 per worker per month, free for workers, paid by NGOs/CSR. Next: a 100-worker pilot with a helpline, missed-call access for feature phones. **Hisaab — your work, your record.**" |

---

## If something goes wrong

| Problem | Do this |
|---|---|
| Mic/voice slow or failing (network, Sarvam) | Tap a **sample chip** on Home ("Hindi (Roman) – long day, underpaid") — same flow, no speech needed. Or type in the orb sheet's text box. |
| No internet | The app still opens (offline). Save an entry by hand → "saved on this phone, syncs later" — show that as a feature. |
| Read-back silent | Turn volume up; the text is on screen anyway. |
| Wrong understanding | Say **"नहीं"** and correct it — that *is* the safety story. |
| WhatsApp asked about | Don't demo it. "WhatsApp is built: messages reach our server and go through the same voice assistant. Meta requires business verification before a number can reply; that's our next step after registering Hisaab." (13 Dec: webhook + token + app subscription fixed; Meta account restricted pending business verification.) |
| Proof line not understood | More → **मेरा ठेकेदार कौन है?** (or Ledger → the **सबूत: मज़बूत** pill on Suresh's card). These also work now, no LLM needed: **"सुरेश कौन है?"**, "मेरा ठेकेदार कौन है?", "Suresh kaun hai", "who is Suresh?" → short spoken identity + the proof screen for Suresh. |
| Case status line not understood | **"मेरे केस का क्या हुआ?"**, "अगली तारीख कब है?", "mera case kahan tak pahuncha", "when is my next hearing?" work without the LLM too. |
| Phone number by voice | Say it digit by digit in any language ("नौ आठ चार पाँच शून्य शून्य शून्य शून्य शून्य शून्य", "98450 शून्य शून्य शून्य शून्य शून्य", "double five") — it is read back as 9 8 4 5 0, 0 0 0 0 0 and saved only after "हाँ". |
| Slip line not understood | Tap the yellow **📄 इस हफ़्ते की पर्ची** button under the money numbers on Home (or More → मेरा पैसा → हिसाब पर्ची). |
| Mac mic blocked in Chrome | Click the 🔒 in the address bar → Microphone → Allow → reload the phone pane (↻ Reload). Or type in the orb sheet. |
| Letter line not understood | On Ledger, tap **✉️ Ask Suresh to pay** on Suresh's card (or More → मेरा पैसा). |
| Contractor link won't open on stage | Skip the ✔ beat: "he gets a link; his ✔ or ✘ is locked into the record". Reset demo data afterwards in any case. |
| Keypad appears (amount ≥ ₹2,000) | Type the amount — "big amounts are double-checked by keypad". |
| A screen or button is hard to reach (voice control, works with no LLM) | Say **"परिवार की पहुँच खोलो"**, "मेरा केस खोलो", "open my ledger" (any screen by name), **"पैसे मिले दबाओ"** / "press got paid" (any button by its label; two matches → "कौन सा? 1. … 2. …", answer **"पहला / दूसरा"**), "वापस", "नीचे / ऊपर", "बंद करो", "नाम में रमेश लिखो". Deleting or sending asks "पक्का? हाँ बोलिए"; PINs are never taken by voice. Full list: More → मैं क्या बोल सकता हूँ? → "ऐप को बोलकर चलाएँ". |

---

## Q&A prep

- **How accurate?** Mini live run: STT WER ~4%, amounts exact on 48 synthetic clips. Published dialect WERs for out-of-region speakers are 55–65% — that is why every amount is read back, correctable by voice, and large amounts are confirmed on a keypad. Next: consented real recordings with partners.
- **Is a self-recorded diary evidence?** On its own it is weak, and we say so. The proof meter pushes the worker to collect what matters: the payer's UPI name, the site board naming the principal employer (liable under the Code on Wages if the contractor doesn't pay), co-worker confirmation, and original voice notes. The diary ties them together with tamper-evident dates.
  Also: Under Code on Wages **s.59 the employer must prove payment**; the worker needs to prove employment and days. Hash-chained, timestamped entries + original audio + co-worker confirmation are built for a **BSA 2023 s.63** certificate.
- **Privacy?** DPDP-style spoken consent, itemised toggles, GPS off by default, PIN, discreet mode, duress PIN, 30-day delete protection against coerced deletion, audit log "who viewed my record". No Aadhaar, no voiceprints.
- **Why not just a helpline?** Helplines (e.g. India Labourline) recover wages but cases fail on missing evidence; Hisaab feeds them structured, verifiable cases.
- **Business model?** Free for workers; NGOs/unions/CSR/state labour departments pay; ~₹10–15 per active worker per month in AI cost.
- **What if the contractor grabs the phone?** More → मेरी सुरक्षा → सुरक्षा → discreet mode; ✕ quick exit turns the app into a calculator, PIN to come back. A duress PIN opens an empty diary.
- **Retaliation risk?** No public contractor ratings; complaints go only to authorities; discreet mode; data shared only with a consented helpdesk.
- **What's built vs planned?** Built and live: everything shown. Planned: WhatsApp business verification, missed-call IVR (telecom KYC), Assamese/Santali, native-speaker review, legal verification of state wage tables.
