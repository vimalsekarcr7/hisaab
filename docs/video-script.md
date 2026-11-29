# Hisaab: Demo Video Script (target 2:45, hard limit 3:00)

Format: screen recording of a phone-sized browser window at http://localhost:8000, with voiceover. Demo worker: Ramesh Kumar (Hindi, Bengaluru). Run with a Sarvam key for the live Hindi speech; fall back to a sample chip if the mic or network misbehaves.

| Time | On screen | Voiceover |
|---|---|---|
| 0:00-0:08 | Black, then text: "98% of complaints at one Kochi helpline centre: about wages." | "At India Labourline's Kochi centre, 98% of reported complaints were about wages." |
| 0:08-0:20 | Text: "34 of 38 cases returned for lack of evidence." Then a photo or icon of a worker with a phone. | "At one Ernakulam labour court session, 34 of 38 cases were returned for lack of evidence. Migrant workers are paid in cash, on a promise. When it goes wrong, they have nothing to show. Hisaab fixes that, with their voice." |
| 0:20-0:35 | Setup screen: Hindi tile, Bengaluru, tap "Use demo worker". Home screen with balance card. | "This is Ramesh, a construction worker from Bihar, working in Bengaluru. He opens Hisaab in Hindi. Big buttons, icons, no typing. He hears his balance read aloud." (tap speaker) |
| 0:35-1:00 | Hold mic; timer and pulse; Ramesh says the line (live). Transcript appears. | "Each evening he holds one button and speaks for twenty seconds." Speak: "Aaj Whitefield wali site pe subah 8 se shaam 7 tak kaam kiya, thekedar Suresh ne 400 diye, 200 baaki hai." |
| 1:00-1:20 | Confirm screen: card with date, site, contractor, hours 8 to 7 (11 h), paid 400, pending 200; red/orange underpaid warning appears; read-back audio plays. | "Hisaab turns it into a clean entry and reads it back, so Ramesh can check it without reading a word. Nothing is guessed. And it spots a problem: 11 hours of work, but paid below the minimum, with overtime." |
| 1:20-1:35 | Tap green Save. Home: balance updates; speaker reads "net owed". | "He taps the green tick. The entry is saved, and the balance is updated and spoken: what he is owed." |
| 1:35-1:50 | Ledger screen: weeks grouped, warning icons, "Record locked, cannot be edited" badge; briefly show /api verify JSON or the badge. | "Every entry is chained to the one before it with a cryptographic hash. Change one day, and the chain breaks. The record is locked, and anyone can check it." |
| 1:50-2:10 | Complaint screen: pick Kannada; tap "Hear summary"; open printable complaint with Kannada, Hindi and English labels and the ledger table; then tap Share on WhatsApp (wa.me opens with prefilled text). | "When the contractor does not pay, one tap makes a complaint in Kannada, Hindi and English, with the dated ledger attached, ready for the Labour Department or India Labourline. And a summary goes straight to WhatsApp." |
| 2:10-2:35 | Simple architecture diagram (mermaid from README): phone, FastAPI, Sarvam STT, LLM, TTS, SQLite hash chain. Then a terminal showing `docker compose up`. | "Under the hood: a small FastAPI app, Sarvam AI for speech to text, translation, voice and extraction, with a rule-based fallback, and ffmpeg for audio. A SQLite hash-chained ledger. It runs with one command, and in demo mode with no keys at all." |
| 2:35-2:50 | Title card: "Hisaab: Your Work, Your Record" with pilot line: "100 workers, 3 sites, 8 weeks". GitHub URL. | "About ₹10 a month per worker in speech costs, free for the worker. Next: a pilot with unions and NGOs, then WhatsApp and phone-call access. Hisaab: your work, your record." |

## Notes on the live demo
- Say the Hindi line naturally; keep it under 20 seconds. Pre-test it so extraction yields 11 hours, ₹400 paid, ₹200 pending.
- Ensure the underpaid warning appears (Karnataka placeholder minimum applies). If it does not, use the underpaid or overtime sample chip.
- Keep the Kannada complaint tab already prepared if translation is slow.

## Recording tips
- Use a phone-sized browser window (about 390 x 844, Chrome DevTools device toolbar) so judges see the real mobile layout.
- Record with OBS Studio (Windows/Linux/Mac) or QuickTime (Mac: File > New Screen Recording). Capture system audio so the read-back is heard, and use a good mic for voiceover.
- Record the voiceover and the live Hindi speech separately if the mic picks up the read-back; or use headphones.
- Do a dry run first; keep takes short and stitch them.
- Zoom in on the key moments (warning, lock badge, Kannada complaint). Large captions help in noisy settings.
- Export 1080p MP4, total length 2:50 or less (YouTube limit for this submission: 3 minutes).
- Upload to YouTube as **Unlisted**, check the link works while logged out, and paste it in the submission form.
