# Build Hisaab as the worker's evidence layer

A production Hisaab should not try to be a better complaint generator. It should be **the worker's own copy of the hisaab**: a contemporaneous, tamper-evident record of who hired them, where, at what rate, what was paid, advanced and deducted. That record should feed straight into the human mediation that actually recovers wages. The evidence for this is clear. Wage disputes make up **92% of roughly 40,000 India Labourline cases (2022–25)**, and the main reasons cases fail are missing proof of employment, an unknown employer, and workers leaving town. Recovery happens through counsellors, field visits and legal notices, not through apps. The Code on Wages, in force since 21 November 2025, puts the burden of proving payment on the employer (s.45 claims, s.59). It allows group claims and makes the site proprietor liable when a contractor defaults. That shifts the worker's job to proving employment, days, rate and receipts, which a daily voice log can do well. The prototype already has the hardest-to-explain parts: an 8-language voice capture, spoken read-back, a hash-chained ledger, a minimum-wage check and a trilingual complaint. What it lacks is everything that makes it safe and useful with real people:
- persistent, encrypted, India-hosted storage;
- an identity model built for shared phones;
- DPDP-grade consent;
- a data model for advances, kharchi, deductions, piece rates and family (jodi) pay;
- principal-employer capture;
- preserved audio and photo evidence;
- a legally correct s.45 claim packet;
- a WhatsApp channel (and later IVR);
- a caseworker dashboard;
- a distribution partner.

The roadmap below puts legal and safety hardening first (about 6 weeks), because the DPDP Act's core duties bite on **13 May 2027**. Next comes a single-corridor pilot embedded in an NGO helpline. Reach features (IVR, gang mode, s.63 evidence bundles, entitlements) follow only once the pilot shows that recorded evidence changes case outcomes.

## Wage theft runs on one-sided records and is settled by humans

The problem Hisaab addresses is the default experience of migrant work, not an edge case. India Labourline (ILL) registered **39,872 cases covering 75,000+ workers between April 2022 and September 2025. 92.2% were wage disputes and 60.6% came from construction.** Inter-state migrants filed 48% of them, mostly on the UP/Bihar to Maharashtra and Delhi corridors ([ILL Key Highlights, 2026](https://workfairandfree.org/wp-content/uploads/2026/07/15-07-26-edits.pdf)). The way theft happens is consistent across studies:
- Contractors pay part of wages weekly and hold back the rest.
- They hand out advances before migration and small cash sums (kharchi) that are later "adjusted".
- They deduct for food, tools, transport or "unsatisfactory work".
- Above all, they alone keep the account. One field study says "official record keeping for work and payments is handled by contractors whose records are not available to workers and often do not match their estimates". It estimates migrant construction workers **lose about one month's wages a year** ([Jayaram & Varma, 2020](https://aajeevika.org/wp-content/uploads/2023/10/Examining-the-Labour-in-Labour-Migration.pdf)).
- At settlement, contractors offer "abstruse calculations" in "technical language" that workers cannot challenge.
- Employers deliberately avoid receipts, attendance registers and written deductions ([Jayaram & Jain, India Exclusion Report](https://aajeevika.org/wp-content/uploads/2023/10/India-Exclusion-Report_Protection-of-Wages.pdf)).

The same sources describe practices that the prototype's schema (site, contractor, start/end, hours, paid, pending, advance) cannot represent:
- piece rates (per 1,000 bricks, per metre of cloth);
- couples hired as "jodis" and counted as **1.5 labour units**, so the woman's labour disappears;
- brick-kiln wages withheld to season's end and netted against advances;
- dhaba wages held back 15 days to stop workers leaving.

The evidence points just as clearly to *why* cases fail. In Ahmedabad construction there can be **seven levels of intermediaries** between worker and principal employer. Contractors withhold their full names and "resort to fleeing" ([Jayaram & Varma, 2020](https://aajeevika.org/wp-content/uploads/2023/10/Examining-the-Labour-in-Labour-Migration.pdf)). At an Ernakulam legal-services adalat in December 2023, **no respondent turned up for 38 cases, and 34 were sent back to the Labour Department "for lack of evidence"**. Kerala's helpline staff say "lack of evidence is the main obstacle" ([The South First, 2024](https://thesouthfirst.com/kerala/helpline-unveils-%E2%82%B91-3-crore-wage-theft-from-migrant-labourers-in-kerala-over-14-months/)). ILL itself lists "gaps in information furnished by workers" as a cause of delay that forces physical site visits ([ILL, 2026](https://workfairandfree.org/wp-content/uploads/2026/07/15-07-26-edits.pdf)). Its counsellors report workers who "could identify the employer's house but not his number", and some who did not know which state they were in ([iSignal, 2022](https://www.isignal.in/governance/how-a-labour-helpline-is-helping-informal-workers-recover-wages-access-entitlements-828966)).

Where human mediation exists, it works often enough to matter:
- **36% of ILL cases were fully resolved**, mainly by mediation, and 26% closed within 15 days. But 29% closed without resolution, and 10% took over a year ([ILL, 2026](https://workfairandfree.org/wp-content/uploads/2026/07/15-07-26-edits.pdf)).
- Aajeevika's LEAD centres have recovered **₹107 crore**. They work by "reconstruct[ing] thin employment evidence" and use an informal evidence method that courts increasingly accept: worksite photos, payslips, digital receipts, workers' own records, co-worker verification and oral testimony ([Aajeevika](https://aajeevika.org/what-we-do-program/); [Jayaram & Jain](https://aajeevika.org/wp-content/uploads/2023/10/India-Exclusion-Report_Protection-of-Wages.pdf)).

That method is effectively Hisaab's feature specification. The product's highest-value output is therefore **a case packet a caseworker can register in one call**, with contractor phone, chain of command, site location, dates, rates, payments and witnesses. A printable complaint matters less. Typical claims are small, from a few hundred rupees to a few thousand per worker, though joint claims run higher (13 Water Metro workers claimed ₹1.4 lakh together). Speed and clarity at mediation matter more than courtroom form.

The user base sets hard design constraints:
- **Phone access.** In a 2020 Odisha survey of returning migrants, **58% owned a feature phone and 47% a smartphone** ([AIF, 2020](https://aif.org/migrant-woes-96-without-steady-income/)). Newer reporting describes smartphones as "nearly essential" for younger migrants, with contractors posting jobs in WhatsApp groups. It also notes the 2024 tariff hikes added ₹50–70 a month to data packs ([The Migration Story, 2024](https://themigrationstory.com/post/expensive-data-disconnects-migrants/)).
- **Women.** Only about **54% of women owned a phone they used** in NFHS-5 ([PRS](https://prsindia.org/policy/vital-stats/national-family-health-survey-5)), and when women have access "it is often somebody else's phone" ([Dvara Research, 2024](https://dvararesearch.com/wp-content/uploads/2024/01/What-Do-We-Know-About-Womens-Mobile-Phone-Access-Use-A-review-of-evidence.pdf)). Women are just 9% of ILL complainants.
- **Language.** The ILL helpline operates in Hindi, Marathi, Kannada, Tamil, Telugu and Malayalam. It does not cover Bengali, Odia or Assamese ([ILL, 2026](https://workfairandfree.org/wp-content/uploads/2026/07/15-07-26-edits.pdf)), yet West Bengal and Assam workers filed the most complaints in Kerala (528 of 1,093) ([The South First, 2024](https://thesouthfirst.com/kerala/helpline-unveils-%E2%82%B91-3-crore-wage-theft-from-migrant-labourers-in-kerala-over-14-months/)). Hisaab's Bengali and Odia support, which turns a worker's own-language record into a Malayalam/Hindi/English summary for a caseworker, fills a real gap. **Assamese is the most conspicuous missing language.**
- **Fear.** Workers fear losing work and false theft accusations. Mukul Ali's contractor accused him of stealing an LPG cylinder after he claimed ₹6,000 ([The South First, 2024](https://thesouthfirst.com/kerala/helpline-unveils-%E2%82%B91-3-crore-wage-theft-from-migrant-labourers-in-kerala-over-14-months/)). Kerala practitioners also describe state migrant registration drives as partly motivated by "surveillance" of outsiders ([Jayaram & Jain](https://aajeevika.org/wp-content/uploads/2023/10/India-Exclusion-Report_Protection-of-Wages.pdf)). A wage diary that a contractor can find, or that looks like it reports to the police, will not be used.

## The 2025 labour codes make a worker-held record legally potent

All four Labour Codes came into force on **21 November 2025**, repealing 29 laws including the Minimum Wages Act, the Payment of Wages Act, the Inter-State Migrant Workmen Act and the Contract Labour Act ([SCC Online](https://www.scconline.com/blog/post/2025/11/26/enforcement-dates-of-labour-codes-legal-news/)). The Code on Wages now holds the operative rules for Hisaab, read directly from the statute text ([Code on Wages, PRS](https://prsindia.org/files/bills_acts/bills_parliament/1970/Code%20on%20Wages,%202019%20as%20passed%20by%20LS.pdf)):

- **Section 17** sets hard payment deadlines:
  - end of shift for daily-rated workers;
  - before the weekly holiday for weekly wage periods;
  - by the 7th of the next month for monthly wage periods;
  - **within two working days of leaving or being removed**.
- **Section 45** creates a Claims Authority with civil-court evidence powers:
  - a **3-year limitation**;
  - **compensation up to ten times the claim**;
  - recovery as arrears of land revenue;
  - **a single application covering any number of employees** (s.45(5)).
- **Section 59** puts "the burden to prove that the said dues have been paid… on the employer."
- **Section 43** makes the proprietor of the establishment pay if the employer, which expressly includes a contractor under s.2(l), defaults.
- **Section 14** sets overtime at no less than twice the normal rate.
- **Section 60** voids any agreement by which a worker gives up wages due.

The OSH Code adds further hooks ([OSH Code, PRS](https://prsindia.org/files/bills_acts/bills_parliament/2020/Occupational%20Safety,%20Health%20And%20Working%20Conditions%20Code,%202020.pdf)):
- **s.55(3):** the principal employer must pay unpaid contract-labour wages and recover them from the contractor.
- **s.56:** the right to an experience certificate.
- **s.65:** a migrant's unsettled debts to the contractor or principal employer are **deemed extinguished on completion of employment**. That is a powerful message for workers told they still "owe" their advance.

These rules change what Hisaab's evidence needs to prove. Under s.59 the worker does not have to disprove payment. They have to show that they worked, when, for whom and at what rate, plus whatever they did receive. A regular, same-day voice log with server timestamps does exactly that. The s.17 deadlines let the app compute *when each rupee became overdue*, which is also when the limitation clock starts. Section 45(5) together with the 10x compensation cap turns co-workers' parallel logs for the same contractor into a stronger group claim.

**The current complaint template needs a legal rewrite:**
- It is addressed to "the Labour Officer / India Labourline".
- Section 45(4) lists only the employee, a registered trade union of which the employee is a member, or the Inspector-cum-Facilitator as people who can file. **An NGO is not on the list.**

The packet should therefore be the worker's own first-person application to "the Authority appointed under section 45 of the Code on Wages, 2019 / Inspector-cum-Facilitator" for the district. It should:
- name both the immediate contractor and the principal employer or site owner;
- invoke s.43, OSH s.55(3) and s.59;
- show the s.17 due dates;
- request production of the employer's s.50 register, muster roll and wage slips;
- seek s.45(2) compensation.

It should cite Code sections rather than state rule numbers, because state rules are in flux. Sources contradict each other on whether Karnataka's wage rules are notified or only re-published as drafts. Tamil Nadu has had drafts since 2022. Telangana is "mostly draft" in one tracker and "three of four notified" in another. Kerala had no drafts as of July 2026 in one tracker but open drafts in April 2026 in another ([Remunance](https://remunance.com/blog/labour-codes-state-tracker/); [KSMG](https://ksmg.co/explainers/labour-codes/labour-code-state-rules-tracker); [iPleaders](https://blog.ipleaders.in/labour-codes-2026-implementation-complete-guide-to-what-is-in-force-what-changed-and-what-to-do-now/); [Omnivoo](https://omnivoo.com/blog/india-labour-codes-implementation-2026)). The Wages (Central) Rules 2026, notified 8 May 2026, cover only the central sphere ([PRS Rules Review](https://prsindia.org/files/bills_acts/bills_parliament/2026/Wages_Rules_2026.pdf)).

**The minimum-wage engine must become a curated, versioned dataset.** It cannot stay a four-state placeholder. Old notifications remain valid under the Code's savings clause (s.69(2)) until replaced. Rates vary by state, scheduled employment, zone, skill category and effective date, with a basic rate plus a VDA usually revised in April and October. Two examples show how much the numbers differ:
- **Central sphere, from 1 October 2026:** unskilled construction in Area A is **₹840/day** (₹523 basic + ₹317 VDA) ([HRTailor](https://hrtailor.com/minimum-wage-revision-october-2026/)).
- **Karnataka:** a consolidated revision for **81 scheduled employments** was notified on 22 May 2026, with unskilled basic rates of ₹899/₹817/₹743 across three zones. One source puts Bengaluru unskilled construction at ₹938.73 including VDA. The official site reportedly still served the superseded 2023 schedule, and the revision is reportedly under challenge in the Karnataka High Court ([TeamLease RegTech](https://teamleaseregtech.com/updates/article/56206/karnataka-govt-issued-the-consolidated-revision-of-minimum-wages-for-8/); [Vishaal Consultancy](https://vishaalconsultancy.com/karnatakas-final-notification-on-minimum-wages-for-2026-2027-a-complete-guide/)).

No statutory national floor wage has been notified ([PRS Rules Review](https://prsindia.org/files/bills_acts/bills_parliament/2026/Wages_Rules_2026.pdf)), and no state publishes a machine-readable feed. Every wage row therefore needs a notification number, date and source URL, plus a "verify with the Labour Office" caveat. Because most disputes concern **agreed wages not paid** rather than sub-minimum rates, and piece-rate and jodi pay make comparisons hard, the minimum-wage check should be framed as supporting evidence ("you may be underpaid"), not as the headline.

On admissibility, the **Bharatiya Sakshya Adhiniyam (BSA) s.63** has required a certificate with hash values for electronic evidence since 1 July 2024. In **Pune Bar Association v. Union of India (22 May 2026)** the Supreme Court upheld the requirement and called the hash an "electronic fingerprint". It also held that the Part B expert need not be a notified IT Act s.79A examiner ([LiveLaw](https://www.livelaw.in/top-stories/supreme-court-rejects-challenge-to-s634-bsa-mandating-hash-value-disclosure-for-electronic-evidence-535950); [SCC Online](https://www.scconline.com/blog/?p=389747)). Practitioners note that common failures include "not recording the hash at the point of extraction" ([JSA Prism, June 2026](https://www.jsalaw.com/wp-content/uploads/2026/06/JSA-Prism-Dispute-Resolution-June-2026-Electronic-Evidence.Final_.pdf)).

Hisaab's per-worker SHA-256 chain is therefore aligned with the law. To be certificate-ready it also needs:
- hashing at capture;
- authoritative server-received timestamps;
- preserved originals;
- a custody log;
- an export bundle that pre-fills Part A.

One caveat is unverified. A quasi-judicial s.45 Authority is probably not strictly bound by BSA formalities, so the certificate matters most if a case reaches a criminal court (s.52) or an appeal. No Indian case law was found on worker-kept digital wage diaries. Honesty about limits also matters: a recording proves what the worker said and when, not that money is owed. Complaints should present the diary as *corroborating contemporaneous records*.

## WhatsApp first, IVR second, and an AI pipeline built for distrust

**Channel.** The production channel should be a **WhatsApp voice-note bot run on an NGO-owned WhatsApp Business Account**, with the PWA kept for caseworkers and confident smartphone users and a missed-call IVR callback for feature phones.

WhatsApp removes the install step, records Opus audio natively and queues messages offline. Messages from users are free. Free-form replies, including audio read-backs, are allowed within 24 hours of the user's last message. From **1 October 2026**, service replies cost money beyond 1,000 per number per month, but **eligible non-profits and governments keep free service messages through 31 December 2027** ([Meta pricing docs](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)). That is a strong reason to pilot in 2027 under a partner's account. Proactive reminders need approved utility templates, quoted at **₹0.115 or ₹0.145 per message depending on the source** ([TelecomTalk](https://telecomtalk.info/whatsappbusiness-price-reveal-telegram-arattai-may-benefit/1012403/); [AiSensy](https://m.aisensy.com/blog/whatsapp-per-message-pricing-update-effective-january-1-2026/)).

IVR is the only route to the **~12% of rural households with only a non-smartphone** ([CMS Telecom 2025 via PARI](https://ruralindiaonline.org/en/library/resource/comprehensive-modular-survey-telecom-2025)). Decades of Indian voice forums show low-literate users adopt it at scale:
- Mobile Vaani's labour section has 36,000 users and 50,000 worker recordings ([SAGE, 2024](https://journals.sagepub.com/doi/10.1177/09737030241254244)).
- Sangeet Swara drew 13,000 users in 8 months ([CACM](https://cacm.acm.org/research/the-internet-of-the-orals)).

IVR is expensive per user, though. The per-minute cost is unverified; I estimate ₹19–56 per IVR user per month, so it belongs in partner-sponsored cohorts. USSD is effectively closed to third parties and SMS is poor for input. A native Android app is worth building only once the pilot proves demand for offline-first recording. It would bring guaranteed background upload, hardware-backed signing and Play Integrity.

**Speech recognition.** This is the weakest link and must be designed around, not trusted. On the April 2026 Voice of India benchmark (unscripted telephone speech from 36,691 speakers), Sarvam leads 13 of 15 languages. Its word error rates for Hisaab's languages are:

| Language | Sarvam word error rate |
|---|---|
| Hindi | 5.0% |
| Bengali | 6.0% |
| Odia | 14.0% |
| Tamil | 14.2% |
| Telugu | 18.2% |
| Kannada | 16.3% |
| Malayalam | 18.9% |
| Bhojpuri | 20.9% |

Gemini 3 Pro does better on Bhojpuri (18.4%), and OpenAI's GPT-4o Transcribe is unusable at 34–97%. The finding that matters most for Hisaab: **a dialect speaker calling from another state, such as a Chhattisgarhi speaker in Tamil Nadu, sees 55–65% WER on most systems**. Accuracy also peaks on **2–5 second clips**, and male speakers see 19–21% higher relative error ([Voice of India](https://voiceofindiablogs.ai.joshtalks.com/)).

Hisaab's core user is a male migrant speaking his home dialect in another state. The benchmark covered Sarvam Audio and Saarika 2.5; the prototype's Saaras v4 should be re-tested. Three practical consequences follow:
- Prompt one short fact per turn ("Who paid?", "How much?", "For which day?"), with free-form talk as an option.
- Always read amounts back.
- Require a keypad second confirmation when an amount is large or when the parser and model disagree.

**Extraction latency.** The prototype's 5–20 second sarvam-105b step is the wrong tool for slot-filling. Cost is not the issue: about **₹0.01 per extraction**, under ₹1 per user per month (estimate, at ₹10/₹25 per million input/output tokens) ([Sarvam pricing](https://docs.sarvam.ai/api-reference-docs/getting-started/pricing)). The fix is a cascade:
1. The existing deterministic parser, extended for "dedh/dhai/saade", hazaar/lakh, Dravidian number words and loanwords such as peshgi, kharchi, hazri and mestri.
2. Sarvam 30B, an Apache-2.0 model with 2.4B active parameters built for real-time use ([Sarvam blog](https://www.sarvam.ai/blogs/sarvam-30b-105b)), called with a strict JSON schema and reasoning disabled.
3. 105B only when the schema fails or the parser and the small model disagree.

The whole thing runs asynchronously behind an immediate "saved, I'll confirm" reply. No independent latency figures exist for Sarvam 30B. The 1–3 second expectation is an estimate. The quality metric should be **amount exact-match and the hallucinated-amount rate** on a 300–500 clip gold set per language, not WER. Confirm/correct actions in production become free labels for drift monitoring.

**Cost.** Per monthly active user (estimate, assuming two 15-second entries a day on 25 days), costs are dominated by speech AI:
- STT is ₹4.8–6.1.
- Bulbul v3 read-back is ₹13–15, the largest line. Caching fixed phrases and number clips can cut it to ₹1–3.
- Infrastructure is ₹1–4.

The total comes to **about ₹10–15 per MAU when optimised**, or roughly ₹1–1.5 lakh a month at 10,000 users. Sarvam's top public tier caps STT at 4,000 requests a minute, and evening entries cluster after work, so a queue with per-provider rate limits is required from day one ([Sarvam pricing](https://docs.sarvam.ai/api-reference-docs/getting-started/pricing)).

**Architecture.** The current SQLite-on-stateless-Vercel deployment resets data and cannot hold a single real worker's record. The target is:
- a stateless FastAPI ingest service that writes audio to object storage and enqueues work in under 200 ms;
- a durable queue (transcribe → extract → confirm → anchor) with idempotent, UUID-keyed jobs and dead-lettering;
- managed Postgres in Mumbai or Hyderabad, with `org_id` row-level security so several NGOs share one deployment;
- encrypted S3-compatible audio storage with object-lock;
- OpenTelemetry traces and a per-provider cost meter.

On the client, entries get a client UUID and a device sequence number. They are stored encrypted in IndexedDB and uploaded idempotently as 16–24 kbps Opus, about 30 KB for 15 seconds. The model stays append-only: corrections and voids are new events, which the prototype's ledger already does for corrections.

**Identity.** The phone number is a channel, not a person. Each worker gets a Hisaab ID and a keyed PIN, several workers can sit behind one number, and enrolment and recovery use a WhatsApp or DLT-registered SMS OTP. A caseworker re-links a worker after a SIM change. **Aadhaar eKYC should be avoided.** Private-entity Aadhaar authentication needs ministry approval under the 2025 rules and must be voluntary ([UIDAI](https://uidai.gov.in/images/Press_Release-Aadhaar_Authentication_Good_Governace.pdf)), and it adds risk without helping a wage diary.

## Privacy, safety and evidence must be designed against the person holding the phone

The DPDP Rules were notified on 13 November 2025, and **the core duties take effect on 13 May 2027**: notice, consent, security safeguards, breach reporting, rights and the children's provisions. Penalties also start then, up to **₹250 crore for inadequate security** ([AuditDPDP](https://www.auditdpdp.com/blog/dpdp-rules-2025-timeline/)). A proposal to shorten the timeline had not been notified as of December 2026. Any real pilot will overlap that date, so Hisaab should be built to the full standard now. The requirements are:

- **Notice.** A standalone, itemised, plain-language notice that the worker can get in any Eighth Schedule language. A voice-read notice maps naturally onto this ([Taxmann](https://www.taxmann.com/post/blog/privacy-notice-dpdp-act-rule-3)).
- **Withdrawal** as easy as giving consent.
- **Logs** kept for at least one year.
- **Breach reporting** within 72 hours.
- **Contact person** published, with grievances resolved within 90 days.

Until May 2027 the IT Act SPDI Rules still treat **"voice patterns" as biometric sensitive data**, which needs explicit prior consent ([AZB & Partners](https://www.azbpartners.com/bank/biometric-data-regulation-in-india-legal-landscape-and-risks/)). CERT-In's 2022 directions already require **6-hour incident reporting and 180 days of logs** kept in India or accessible from it. Law firms read the log-location FAQ differently ([Nishith Desai](https://nishithdesai.com/research-and-articles/hotline/technology-law-analysis/cert-in-releases-faqs-explaining-the-direction-on-cybersecurity-6139)). Hosting primary data and logs in an Indian region resolves the ambiguity cheaply.

**Contractor data needs a defined legal basis.** Contractor names and phone numbers are the contractor's personal data, and the contractor cannot be asked for consent. The defensible basis is the s.17(1)(a) exemption for processing "necessary for enforcing any legal right or claim". It is read narrowly, and the accountability and security duties still apply ([dpdprules.org](https://dpdprules.org/blog/dpdp-section-17-exemptions)). Defamation law points the same way. BNS s.356 exceptions protect good-faith accusations made to a person with lawful authority over the subject, and imputations made to protect one's own interests ([Devgan BNS 356](https://devgan.in/bns/section/356/)). Courts decide good faith at trial, so an exception does not stop a suit being filed. Three rules follow:
- Complaints go only to competent authorities, the principal employer, or the assigned NGO.
- They are written in the first person and stick to facts. An LLM drafting step must be constrained to strip words like "cheat" or "fraud".
- **Hisaab never publishes contractor names, ratings or "walls of shame."**

**The threat model is the contractor or munshi who can grab or demand the phone, not a remote hacker.** HCI research on intimate-partner surveillance calls this the "UI-bound adversary": someone with physical access who coerces unlocking ([Freed et al., CHI 2018](https://www.classes.cs.uchicago.edu/archive/2020/winter/20370-1/readings/Stalkers.pdf)). eyeWitness to Atrocities offers the matching architecture: metadata and encryption at capture, upload to an independent custodian's "virtual evidence locker", and a chain-of-custody record ([IJNet](https://ijnet.org/en/story/how-eyewitness-atrocities-empowers-journalists-record-evidence-international-crimes); [eyeWitness](https://www.eyewitness.global/our-work)). WITNESS adds that a hash proves integrity only "if the hash is generated at the time the photo or video is captured", and that exporting to the gallery breaks custody ([WITNESS](https://blog.witness.org/2020/04/making-your-metadata-matter-part-2/)).

In practice this means:
- **Evidence leaves the phone fast.** Hash, encrypt, upload, then remove the plaintext copy once the server acknowledges it.
- **Separate app PIN** from the phone's unlock code.
- **Discreet behaviour:** neutral notifications with no amounts or names on the lock screen, a quick-exit gesture, and a later **duress PIN** that opens an empty-looking decoy diary.
- **No SMS** mentioning complaints or contractors.
- **A trusted NGO contact,** never someone recorded as a contractor.
- **Device "delete" hides the record but does not destroy it.** The server copy goes into a 30–90 day escrow that the worker or a caseworker can restore. Permanent erasure needs a calm-state second confirmation. This reconciles the DPDP right to erasure with coercion resistance, but it needs legal review.

**GPS is where the sources pull against each other.** Worker-needs research wants a site pin to identify the principal employer. Privacy research warns that location trails reveal a worker's home and routes. The prototype captures browser geolocation optionally on every save. The resolution is to **capture location once per engagement, for the site only, opt-in, at coarse precision for daily entries**, and to lean on site-signboard photos. RERA and plan-approval boards typically name the promoter, though that is unverified.

**Audio retention involves a similar tension, and it is the most consequential product decision on the list.** The prototype stores no audio. Evidence practice treats the worker's original voice, in their own language, as oral testimony, and BSA certification needs the original. Minimisation and voice-cloning risk argue the other way. A forged "I withdraw my complaint" call is a plausible attack (my inference), and since February 2026 the IT Rules treat algorithmically altered audio as regulated synthetic content ([LiveLaw](https://www.livelaw.in/top-stories/centre-notifies-it-rules-amendment-to-regulate-ai-generated-content-522623)). The recommendation is:
- Keep originals encrypted server-side with per-record keys and the capture hash.
- Make retention explicit and opt-in at consent time.
- Offer a text-only mode.
- Restrict bulk export.
- Never use worker audio to train models without separate opt-in.
- Never build speaker identification or voiceprints, which would make Hisaab a biometric system.

The retention period should cover the **3-year s.45 limitation** for engagements with unsettled balances. Audio from engagements the worker marks "settled" can be deleted after an appeal window.

Three more requirements come from the vulnerable user base:
- **Minors.** Child and adolescent labour is realistic on kilns and sites, and verifiable parental consent is often impossible because the parent may be the exploiter. An under-18 answer should route to a caseworker rather than onboard.
- **Women.** A sensitive-incident category for harassment should not auto-share and should not store audio by default.
- **Accessibility.** GIGW 3.0's WCAG 2.1 AA baseline is expected for any government-partnered deployment ([guidelines.india.gov.in](https://guidelines.india.gov.in/scope-and-objective/)).

## Distribution runs through caseworkers, and money through institutions

No Indian comparable shows self-serve app adoption among migrant workers. Everything with real reach relies on human intermediaries:
- ILL's counsellors and 13-city facilitation centres ([Aajeevika](https://aajeevika.org/what-we-do-program/));
- Jan Sahas's Jan Sathi field staff, whose app is staff-operated ([MRC](https://www.migrantresilience.org/technology/));
- Gram Vaani's volunteers and missed-call IVR ([SAGE, 2024](https://journals.sagepub.com/doi/10.1177/09737030241254244));
- Haqdarshak's paid local agents ([Rippleworks](https://www.rippleworks.org/interviews/conversation-with-aniket-doegar-of-haqdarshak/)).

The US day-labourer app Jornaler@ allowed registration only with a **worker-centre code issued after training** ([Cornell ILR](https://www.ilr.cornell.edu/worker-institute/news/new-smartphone-app-helps-day-laborers-report-abuse-fight-wage-theft)). That pattern doubles as anti-impersonation and anti-retaliation protection.

India's NREGA attendance app (NMMS) is the cautionary tale. It records attendance through employer-controlled geotagged photos. Workers lost paid days to glitches and **could not see whether their record was accepted** ([IndiaSpend](https://www.indiaspend.com/governance/flawed-mgnregs-attendance-app-impacts-workers-pay-in-worlds-largest-rural-jobsprogramme-861930)). Contractor-side tools such as Powerplay, which reported 250,000+ labourers managed a day in 2021, are built for labour-cost control; the worker sees nothing ([YourStory](https://yourstory.com/2022/03/saas-startup-powerplay-connects-stakeholders-construction-sector)). Hisaab's position is the opposite: **the worker's copy**, which exists whether or not the employer takes part.

The GTM implication is to embed Hisaab as the **intake and evidence tool of one helpline or NGO partner** (ILL/Working Peoples' Charter, Aajeevika, Jan Sahas/MRC or CMID) in one corridor. Workers are enrolled in person at nakas, facilitation centres and source-village camps using a partner code. Usage expectations should be calibrated to evidence. In a randomised trial of a phone-based worker-voice tool, **only 5% of treated workers ever used it, yet turnover fell 10%** ([Sotto Voce, Economic Journal](https://academic.oup.com/ej/advance-article-abstract/doi/10.1093/ej/ueaf063/8306876)). Engagement should therefore be measured per pay cycle, not as Khatabook-style daily active use.

The partner case is quantifiable. ILL costs more than ₹2 crore a year (2022 figure) ([iSignal](https://www.isignal.in/governance/how-a-labour-helpline-is-helping-informal-workers-recover-wages-access-entitlements-828966)). Its reported recoveries conflict across sources: **₹70 crore from 57,000 cases by June 2026** ([Aajeevika](https://aajeevika.org/what-we-do-program/)) versus **₹44.4 crore from about 40,000 cases by September 2025** ([ILL, 2026](https://workfairandfree.org/wp-content/uploads/2026/07/15-07-26-edits.pdf)). Hisaab's pitch to such a partner is fewer site visits per case, a higher share of cases with complete evidence, and faster closure. All three are measurable against ILL's own resolution-time distribution.

On sustainability, comparables point to one model: **free for workers, paid for by institutions.**
- Haqdarshak earns **₹36.8 crore a year, about 95% from corporate and institutional partners** ([Delta, 2026](https://thedelta.org.in/wp-content/uploads/2026/01/Mission-Meets-Market.pdf)).
- Worker-side ledger monetisation struggled: Khatabook and OkCredit shut their storefronts, and "lending is risky" ([The Ken](https://the-ken.com/story/why-khatabook-okcredits-kiranatech-failed-to-fly-off-the-shelves/)).
- Worker-voice tools that sold to brands survived by acquisition. Laborlink went to ELEVATE and Ulula to EcoVadis ([CSRWire](https://www.csrwire.com/press_releases/40236-elevate-acquires-laborlink); [Working Capital Fund](https://workingcapitalfund.com/ecovadis-acquires-ulula/)). Critics say such tools "were not designed to effectuate meaningful remedies" ([BHRRC](https://www.business-humanrights.org/en/blog/new-buzzword-same-problem-how-worker-voice-initiatives-are-perpetuating-the-shortcomings-of-traditional-social-auditing/)).
- LaborVoices died after **about nine months of unpaid invoices from one government contract** ([Kohl Gill](https://medium.com/@kohlgill/on-laborvoices-2010-2019-1d9ba2f2f504)).

The most fundable adjacent service is welfare registration. About **5 crore construction workers are registered with welfare boards, against an estimated 8 crore workforce, with roughly ₹50,000 crore of cess unspent** (₹1.18 lakh crore collected against ₹68,167 crore spent) ([The Policy Edge](https://www.policyedge.in/p/platform-work-is-testing-indias-welfare-board-model)). A diary that logs days worked can evidence board eligibility. The 90-day work requirement is widely cited but unverified under the Social Security Code.

The recommended mix of funding sources:
- grants and CSR framed as livelihood and wage recovery (Schedule VII), though whether legal aid qualifies is unconfirmed;
- low-cost SaaS licences to NGOs and unions for the case dashboard;
- partner-paid assisted registration;
- later, anonymised compliance analytics for large principal employers, under worker-data governance;
- never dependence on a single government payer, and only with milestone payments.

## The full feature set, prioritised

Effort is my own estimate for a solo full-stack builder: **S** is under 1 week, **M** is 2–4 weeks, **L** is 1–3 months, and **XL** is more than 3 months or needs a partner. "Have" means the prototype already does it; "Partial" means it needs rework.

### Ledger and data model

| Feature | Why it matters (evidence) | Priority | Effort | Prototype |
|---|---|---|---|---|
| Engagement ledger (contractor × site × season) with balances carried across sites and trips home | Site churn, festival returns, claims follow worker home ([Jayaram & Varma](https://aajeevika.org/wp-content/uploads/2023/10/Examining-the-Labour-in-Labour-Migration.pdf)) | Must | M | Missing (daily rows + weekly view) |
| Money-flow types: advance/peshgi, kharchi, partial payment, deduction-with-reason, withheld amount, relief-vs-advance tag | The mechanics of theft are holdbacks, adjustments and deductions ([Jayaram & Jain](https://aajeevika.org/wp-content/uploads/2023/10/India-Exclusion-Report_Protection-of-Wages.pdf)) | Must | M | Partial (advance only) |
| Plain-language running balance read-back ("owes you ₹4,350 for 9 days; ₹2,000 taken as kharchi") | Counters contractors' "abstruse calculations" | Must | S | Partial (weekly view) |
| s.17 overdue flags per wage period plus claim-arises date | Statutory deadlines; start of 3-year limitation ([Code on Wages](https://prsindia.org/files/bills_acts/bills_parliament/1970/Code%20on%20Wages,%202019%20as%20passed%20by%20LS.pdf)) | Must | S | Missing |
| "Before I leave this site" settlement flow (final hisaab, 2-working-day clock, evidence bundle, ask for s.56 experience certificate) | Leaving usually forfeits dues; s.17(2), OSH s.56 | Must | S–M | Missing |
| One-tap "work not provided" / "told to leave on [date]" entries | Rebuts "left without notice" and theft counter-accusations ([South First](https://thesouthfirst.com/kerala/helpline-unveils-%E2%82%B91-3-crore-wage-theft-from-migrant-labourers-in-kerala-over-14-months/)) | Must | S | Missing |
| Piece-rate units (per 1,000 bricks, metre, sq ft) | Kilns, powerlooms, tiling are piece-rated | Should | M | Missing |
| Jodi/gang mode: one recorder logs for several named workers, each with an individual balance | Women's labour hidden in "1.5 units"; group claims stronger | Should | L | Missing |
| Advance/debt view with OSH s.65 "debts extinguished on completion" message | Advance-debt is the lever of bondage ([OSH Code](https://prsindia.org/files/bills_acts/bills_parliament/2020/Occupational%20Safety,%20Health%20And%20Working%20Conditions%20Code,%202020.pdf)) | Should | S | Missing |

### Capture and AI

| Feature | Why | Priority | Effort | Prototype |
|---|---|---|---|---|
| Slot-by-slot short prompts (2–5 s) with optional free-form | ASR accuracy peaks at 2–5 s ([Voice of India](https://voiceofindiablogs.ai.joshtalks.com/)) | Must | S–M | Missing (one ~20 s note) |
| Extraction cascade (parser → 30B JSON schema → 105B), async confirm | 5–20 s latency is the UX bottleneck; cost is trivial | Must | M | Partial (105B + fallback) |
| Number and loanword lexicon (dedh/dhai/saade, hazaar/lakh, peshgi, kharchi, mestri, hazri) | Amounts are where errors hurt most | Must | S | Partial |
| Keypad second confirmation for large or disputed amounts | 55–65% WER for out-of-state dialect speakers | Must | S | Missing |
| Gold set (300–500 clips per language) and CI eval of amount exact-match and hallucination rate | WER does not measure the task | Must | M (+ ongoing) | Missing |
| AI audit trail: model/prompt version, raw ASR, confirmed values, who confirmed | "AI drafts, human confirms, original preserved" | Must | S | Missing |
| Cached TTS phrases and number clips | TTS is the largest per-user cost line | Should | M | Missing |
| Per-language engine routing (e.g., Gemini 3 Pro for Bhojpuri) | Rankings differ by language | Should | M | Missing |
| Assamese (then Santali) | Assam workers among top Kerala complainants; ILL lacks it | Should | S–M | Missing |

### Evidence and complaint

| Feature | Why | Priority | Effort | Prototype |
|---|---|---|---|---|
| Who's-who capture per engagement: contractor phone, chain above, principal employer/builder, site signboard photo, one site pin | Unknown employer is the top failure point; s.43 and OSH s.55(3) need the principal employer ([iSignal](https://www.isignal.in/governance/how-a-labour-helpline-is-helping-informal-workers-recover-wages-access-entitlements-828966)) | Must | M | Partial (site, contractor name) |
| Original audio preserved (encrypted, hashed at capture, object-lock) | Oral testimony; BSA s.63 needs originals | Must | M | Missing (no audio stored) |
| Photo evidence: worksite, UPI/SMS receipts, wage slip, job card, s.50 notice board | Aajeevika's accepted evidence methods | Must | M | Missing |
| Server-received timestamp per entry (device clock untrusted) | Back-dating must be detectable | Must | S | Partial (IST server) |
| Caseworker case packet (one-screen summary plus annexures, in caseworker's language) | ILL delays from "gaps in information furnished by workers" | Must | M | Missing |
| s.45 claim rewrite: worker's first-person application to s.45 Authority / Inspector-cum-Facilitator; names contractor and principal employer; cites s.43, OSH s.55(3), s.59, s.17 dues, s.45(2) compensation, s.50 production; fact-only language; thumbprint/signature | Correct forum and filer; defamation-safe framing | Must | M | Partial (trilingual, addressed to Labour Officer/ILL) |
| Referral directory by destination city (ILL centres, Aajeevika, CMID, DLSA, state helplines), maintained | Routing is an operational cost, not just a feature | Must | M (+ ops) | Partial (one ILL number) |
| Co-worker witness attestation (tap or voice confirm) | Co-worker verification is an accepted method; feeds group claims | Should | M | Missing |
| Group claim aggregation under s.45(5) | One application, many workers; stronger recovery | Should | M | Missing |
| Merkle-root anchoring (RFC 3161 TSA and/or OpenTimestamps) | Cheap "existed no later than" proof ([RFC 3161](https://www.rfc-editor.org/rfc/rfc3161)) | Should | S–M | Partial (per-worker chain + verify) |
| BSA s.63 certificate-ready bundle (originals, hashes, custody log, pre-filled Part A; Part B by partner expert) | Upheld in *Pune Bar Association* (2026) | Should | M | Missing |
| Bonded-labour indicators → separate DM/police pathway | Different legal route and rehabilitation entitlements ([myScheme](https://myscheme.gov.in/schemes/cssrbl)) | Should | S | Missing |
| Contractor acknowledgement / co-sign via WhatsApp link | Joint record; non-response is itself evidence | Later | M–L | Missing |

### Channels

| Feature | Why | Priority | Effort | Prototype |
|---|---|---|---|---|
| Production PWA: offline IndexedDB queue, Opus 16–24 kbps, idempotent upload, sync button | Intermittent, costly data | Must | M | Missing (online only) |
| WhatsApp voice-note bot on an NGO WABA (enrol, log, read-back, balance query, share packet) | Zero install; free NGO service messages through 2027 ([Meta](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)) | Must | L | Partial (share text only) |
| Payday/weekly summary via utility template | Habit tied to pay cycles, not days | Should | S | Missing |
| Missed-call IVR callback with DTMF confirm | Feature-phone and phone-sharing users | Should (Phase 2) | L | Missing |
| Lightweight native Android app (<15 MB) | Background upload, Keystore signing, Play Integrity | Later | L | Missing |

### Identity, privacy and safety

| Feature | Why | Priority | Effort | Prototype |
|---|---|---|---|---|
| Person ≠ phone: Hisaab ID and keyed PIN; many workers per number; OTP enrolment; caseworker-assisted recovery | Shared phones, SIM churn | Must | M | Missing (pick worker on device) |
| Voice-read DPDP notice in worker's language; itemised toggles (audio, GPS, NGO sharing, research); one-step withdrawal | DPDP Rule 3; SPDI explicit consent for voice now | Must | M | Missing |
| Envelope encryption with India-region KMS; field-level encryption of contractor data; encrypted on-device store | DPDP Rule 6; ₹250 crore exposure | Must | M | Missing |
| Append-only audit log of every view/export; ≥1 year retention; incident runbook (CERT-In 6 h, DPDP 72 h) | Two parallel regimes ([AuditDPDP](https://www.auditdpdp.com/blog/dpdp-rules-2025-timeline/)) | Must | M | Missing |
| Discreet mode: app PIN, neutral notifications, quick exit, nothing to gallery | Physically present adversary | Must | S–M | Missing |
| Server-side delete escrow (30–90 days) with calm-state permanent erasure | Coerced deletion must not destroy evidence | Must (legal review) | M | Missing |
| GPS off by default; opt-in site pin once per engagement | Location trails endanger workers | Must | S | Change (optional per save) |
| Under-18 gate routing to caseworker | Children's-data rules; exploiter-parent risk | Must | S | Missing |
| Duress PIN with decoy diary and optional silent NGO alert | Coercion resistance | Should | M | Missing |
| Sensitive-incident (harassment) category; woman-caseworker option | Women 9% of complainants; stronger defaults | Should | S–M | Missing |

### Partner tools, entitlements and operations

| Feature | Why | Priority | Effort | Prototype |
|---|---|---|---|---|
| Postgres (India region), object storage, queue, observability, cost meter | Data currently resets; rate limits require queueing | Must | M–L | Missing (SQLite, stateless) |
| Caseworker dashboard: multi-tenant RLS, RBAC, masked phones, case queue, low-confidence review, exports | Recovery happens through caseworkers | Must | L | Missing |
| Partner-code enrolment | Jornaler@ pattern; anti-impersonation | Must | S | Missing |
| Outcome tracking (case status, ₹ claimed vs recovered, worker-confirmed) | Credible impact data for funders | Must | M | Missing |
| Versioned minimum-wage dataset (state × employment × zone × skill × date × basic/VDA, with source) | Placeholders are wrong and stale | Must | M (+ ops twice a year) | Partial (4-state placeholder) |
| Days-worked export and e-Shram / welfare-board registration nudge | Registration gap; fundable outcome ([The Policy Edge](https://www.policyedge.in/p/platform-work-is-testing-indias-welfare-board-model)) | Should | M | Missing |
| Injury log (time, photo, who was told, medical costs, days lost) | Injured workers forfeit wages and go home | Should | S–M | Missing |
| PF/ESIC deduction tracker with UAN passbook check | 4.8% of ILL cases are PF | Later | S–M | Missing |
| Anonymised principal-employer compliance analytics | Revenue diversification, under governance | Later | L | Missing |
| State registry pre-fill (e.g., Kerala Athidhi) | Government pilot hook ([South First, Dec 2026](https://thesouthfirst.com/keralam/keralam-plans-unified-database-to-track-migrant-workers/)) | Later | M | Missing |

## A four-phase roadmap timed to DPDP and WhatsApp deadlines

Two external dates shape the sequence. The DPDP Act's substantive duties start on **13 May 2027**, so anything holding real worker data before then should already comply. WhatsApp's free non-profit service messages run **through 31 December 2027**, which makes 2027 the cheapest year to pilot a WhatsApp-first product under a partner's account.

| Phase | Timing (from Dec 2026) | Scope | Exit criterion |
|---|---|---|---|
| **0: Safe to hold real data** | Weeks 0–6 | India-region Postgres and object storage; queue; Hisaab ID + PIN; voice consent notice; encryption and audit log; GPS default off; audio preservation with retention policy; expanded money-flow schema and engagement ledger; who's-who capture; s.45 complaint rewrite; real wage rows for the pilot state; gold-set collection begins; DPIA and legal review of escrow/retention | A partner caseworker can enrol 20 test workers whose data persists, is encrypted, and has recorded consent |
| **1: One-corridor pilot** | Months 2–5 | WhatsApp bot (enrol/log/read-back/balance); extraction cascade with keypad confirmation; s.17 overdue flags; settlement flow; photo evidence; case packet; caseworker dashboard; referral directory for one city; outcome tracking; partner-code onboarding; cached TTS | 200–500 workers enrolled with one helpline/NGO (suggested: an ILL or CMID centre in Bengaluru or Kochi, where Bengali/Odia/Assamese gaps are sharpest); first case packets registered and tracked to outcome |
| **2: Reach and robustness** | Months 6–12 | Missed-call IVR; jodi/gang mode; group claims and witness attestation; s.63 bundle and Merkle anchoring; duress PIN; Assamese; per-language engine routing; injury log; days-worked and welfare-registration flow; second corridor | Measurable difference vs non-Hisaab cases on evidence completeness and time to resolution; IVR cohort live |
| **3: Scale and sustain** | Month 12+ | Native Android app; contractor co-sign; multi-state wage dataset operations; NGO SaaS licensing; anonymised principal-employer analytics; state-registry integration; cluster-randomised evaluation; post-2027 WhatsApp cost plan | Multi-partner, multi-state operation with diversified revenue and an independent evaluation underway |

The pilot cohort size and location are my suggestions, not findings. The partner's caseload and language mix should decide them.

## What not to build, and the risks to steer around

The most dangerous temptation is a **public contractor rating, blacklist or "wall of shame."** It sits outside the narrow DPDP legal-claims exemption and loses the good-faith-to-authority shelter of the BNS s.356 exceptions. It invites defamation suits that India has no anti-SLAPP statute to deter (unverified), and it raises retaliation risk for the very workers it names. Keep contractor data scoped to claims and shared only with authorities and the assigned NGO.

Next to avoid:
- **Aadhaar eKYC:** it needs ministry approval, carries privacy risk and adds no diary value.
- **Voiceprint or speaker verification:** it turns voice data into a biometric system and is unreliable across dialects and genders.
- **An employer-paid or employer-controlled record.** NMMS shows workers lose pay when they cannot see or contest the record, and brand-paid worker voice is criticised for not producing remedy.
- **A job board or lending product:** retaliation exposure and Khatabook-style monetisation traps.
- **Blockchain as the headline.** Courts care about the s.63 certificate and custody; an anchor is a cheap extra, not the claim.

Several engineering choices also fail the evidence:
- excluded ASR models such as GPT-4o Transcribe or Whisper;
- translating before extraction, which adds latency and cost;
- trusting a single unconfirmed transcript for any amount;
- auto-sending complaints to any authority without worker confirmation and caseworker review;
- letting an LLM characterise the contractor;
- making GPS mandatory or continuous;
- sending SMS that mention complaints;
- gamifying daily streaks when value arrives at payday and settlement;
- keeping any real data on the stateless Vercel demo.

On the business side, avoid depending on one government payer (LaborVoices) and avoid positioning Hisaab as a replacement for mediators. Every recovered rupee in the comparables came through a human.

## Open questions that need verification before build or launch

| Question | Why it matters | What the sources say |
|---|---|---|
| Is India Labourline's 1800-833-9020 still current, and in which languages and cities? | It is printed on every complaint | Number cited from 2022 sources; 2022 says 4 counsellor languages, 2026 fact sheet says 6 |
| What are ILL's true cumulative figures? | Baselines for the partner pitch and metrics | ₹70 crore / 57,000 cases (Jun 2026) vs ₹44.4 crore / ~40,000 cases (Sep 2025) |
| Which officer is the notified s.45 Claims Authority in each pilot state, and is there a prescribed form or online filing? | Complaint addressing and format | Not found for KA/TG/TN/KL; Central Rules cover the central sphere only |
| Are KA/TG/TN/KL rules under the Codes notified? | Hours, overtime and wage periods under state rules | Trackers directly contradict each other |
| Current minimum wages and VDA dates for Telangana, Tamil Nadu and Kerala; status of the Karnataka HC challenge | Underpayment flags | Only Karnataka and central rates found; Karnataka's official PDF reportedly stale |
| Does an 8-hour normal day with 2x overtime apply to daily-rated construction work under each state's rules? | Overtime computation | Central Rules say 8 h; state rules unconfirmed |
| Does a s.45 Authority need a BSA s.63 certificate, and can it be filed later? | How much evidence-bundle work to do in Phase 1 | Inference only; no labour-forum case law found |
| Can delete-escrow be reconciled with the DPDP erasure right? | Core safety design | Needs legal opinion; s.17(1)(a) likely covers active claims |
| Audio retention period vs minimisation | Evidence value vs cloning and breach risk | 3-year limitation vs minimisation guidance |
| Will the DPDP 18-month timeline be compressed? | Phase 0 deadline | Proposed, not notified as of Dec 2026 |
| Where must CERT-In logs live? | Hosting choice | Firms read FAQs 35/36 differently |
| Sarvam signup credits (₹100 vs ₹1,000); sarvam-30b price and latency | Budget and UX targets | Docs and marketing page conflict; no latency data |
| WhatsApp utility template price (₹0.115 vs ₹0.145) and Meta's non-profit eligibility test | Reminder budget; free-tier access | Secondary sources conflict; eligibility process unverified |
| IVR per-minute rates (Exotel/Ozonetel/Knowlarity) | IVR cohort budget | No primary rates found; ₹0.5–1.5/min is an estimate |
| Is BOCW eligibility still 90 days' work in 12 months under the SS Code, and does e-Shram allow assisted third-party registration by API? | Entitlements feature design | Unverified background; unspent cess cited as ₹48,000–50,000 crore |
| Does legal aid or wage recovery qualify under CSR Schedule VII? | Funding pitch | Not confirmed against MCA guidance |
| How many target workers have their own smartphone and use WhatsApp voice notes? | Channel mix | Best migrant-specific data is from 2020 (Odisha: 47% smartphone) |
| ASR accuracy for Assamese, Santali, Sadri and for Saaras v4 on real site audio | Language roadmap | No benchmark figures found; must be measured on own gold set |

## Success metrics that tie the ledger to recovered rupees

The comparables report self-reported totals that conflict across documents, and a funder-commissioned review found "a scarcity of data and concrete results" in worker-voice tech ([BII/CDC, 2021](https://assets.bii.co.uk/wp-content/uploads/2021/04/28181743/Enhancing-worker-engagement-with-technology_CDC-Group.pdf)). Hisaab can do better because every recovered rupee can be traced to dated, hashed entries and a case ID. The targets below are **proposed hypotheses for the pilot, not evidence-based benchmarks**.

| Layer | Metric | Proposed pilot target / comparison |
|---|---|---|
| Quality | Amount exact-match on gold set, per language and dialect | ≥95% after confirmation; publish per-language results |
| Quality | Hallucinated-amount rate | <1% |
| Quality | Confirm-without-correction rate in production | Track per language; investigate any drop |
| Quality | Time from voice note to confirmed read-back | <10 s p50 on WhatsApp |
| Reach | Workers enrolled by partner, corridor, gender, channel | Women's share above ILL's 9% complainant share |
| Engagement | Workers with ≥1 entry per pay cycle (not DAU) | ≥50% of enrolled at 8 weeks |
| Evidence | Share of engagements with contractor phone + principal employer + site location | ≥80% |
| Evidence | Share of case packets registered without a follow-up call or site visit | Baseline vs partner's non-Hisaab cases |
| Outcome | Recovery ratio (₹ recovered ÷ ₹ claimed), worker-confirmed and caseworker-verified | Compare with partner baseline |
| Outcome | Time to resolution distribution | Beat ILL's 26% within 15 days / 39% within 30 days |
| Outcome | Cases fully resolved vs closed unresolved | Beat ILL's 36% / 29% |
| Entitlements | e-Shram and welfare-board registrations completed using Hisaab day counts | Count and benefits received |
| Safety | Coercion/duress incidents reported, data incidents, contractor takedown demands | Zero breaches; every incident reviewed |
| Cost | AI and messaging cost per MAU | ₹10–15 optimised (estimate) |

ILL baseline figures are from [ILL Key Highlights (2026)](https://workfairandfree.org/wp-content/uploads/2026/07/15-07-26-edits.pdf). A matched comparison against the partner's non-Hisaab cases in Phase 2 will show whether the evidence layer changes outcomes. So would a cluster-randomised rollout across nakas or sites in Phase 3, following the Sotto Voce design. That matters more to funders than any user count.

## Conclusion

The research changes what "production-ready" means for Hisaab. The voice and AI pieces, which feel like the product, are mostly done and need hardening, not invention. The unbuilt parts that determine whether a real worker gets paid are institutional and adversarial:
- a caseworker who receives a complete packet;
- a principal employer named so s.43 and s.55(3) can bite;
- a record that survives a contractor grabbing the phone;
- consent and custody that a labour authority, and in time a court, will trust.

The Labour Codes and the *Pune Bar Association* ruling have made a contemporaneous, hashed, worker-held log more legally useful than at any point before. The burden of proof now favours the worker who can show work, dates and rate. Few workers, though, will find that log on their own.

That makes Hisaab's real unit of success not the app download but the **partner corridor**: one helpline, one destination city, a few hundred workers, and a measurable fall in cases lost "for lack of evidence". If the pilot shows that, the funding logic follows from numbers partners already report. If it does not, no amount of channel or model work will save it. That is why the roadmap spends its first months on legal correctness, safety and a single partnership rather than on reach.
