# Demo script: the knowledge, not a workflow

About 15 minutes, plus questions. The one line to land:

> **The product is the knowledge layer.** It holds what the client's team knows about documents, names, addresses, fraud and its own decision rules. Every decision cites the entry and version it was made under. Any workflow, the client's own or ours, asks it through an API. The screens under "See it at work" are a sandbox to watch it decide, not the product.

## Before the meeting (allow 20 minutes)

1. **Start the app** as usual (`.venv\Scripts\python.exe app.py`) and open http://127.0.0.1:8010. Sign in as **Amara Iyer** (analyst) with the demo password the app prints when it starts. Keep a second browser window signed in as **Leah Fernandez** (QC lead) for the steps that need her.
2. **Settings, as Leah:**
   - **"Screen on": the stand-in** (it is now). The watchlist samples hit its records.
   - **Didit's "Verify every uploaded ID": off** (it is now). Didit declines every drawn sample ID.
   - **Auto-verify: untick "and Didit approved this very document"** (it is ticked now). Otherwise, with Didit off, the clean passport waits for a person instead of closing by itself. Tick it again after the demo if you want it back.
3. **Optional: start from an empty Cases list.** Settings → *Reset the demo* (bottom of the page, as Leah). It deletes every case and business and their images, the ones there now included, and cannot be undone. The knowledge, lessons and settings stay.
4. **Upload five samples in advance** (Cases → "Or a sample ID", click a tile). Each read takes 10 to 30 seconds and costs a few cents on LLM Foundry:
   - **Clean passport**: passes every check, matches no record, then waits for its proof of address (the client's SOP: no case closes without one). Leave it waiting; you send the bill live.
   - **A sanctions match, among namesakes**: a hit the AI suggests on; a person always decides sanctions.
   - **A politically exposed person**: a US person with a PEP hit, for the SKOPENOW and EDD path.
   - **A screenshot of a passport on a screen**: escalated to the PIC (a suspected fake), not rejected by the console.
   - **Expired passport**: rejected by itself, with the customer told why.

   Keep **Another person with the clean passport's number** to upload live. Each proof of address you send is one more AI read.
5. **Who signs in:** the analyst is Amara Iyer (L1). The escalation PIC and the PEP approver is **Nisha Rao (L2)**, the EDD investigator **Ryan Lee (EDD)**, the QC lead **Leah Fernandez**. Switch with the name menu in the top bar.
6. **Correct the Today column** on Today vs our tool (as Leah) if you know how the client's team works today. It currently holds my wording from the review meeting.
7. **Don't run** "Does it help?" or a proof-set run in the meeting. They are paid runs, and the results are already on the page.

## 1. What the AI knows (3 min)

**Click:** *What the AI knows* (the console opens here).

**Show:**
- The version badge at the top ("Context layer C1 in force").
- The coverage table: which countries and documents it knows.
- **How the knowledge connects**: each kind of knowledge, what ties it to a case (the document type and the country), and which decisions it feeds: reading, checks, rejecting, asking for a new photo, comparing applications, deciding hits, closing, risk. Point at the gaps it lists per country.

**Click:** the **Indian passport** entry.

**Say:** "The lines at the top are rules the code applies: the number's format, how long it runs, which date order it prints, what rejects it. The text below is the knowledge the AI reads. The QC lead changes it here, as a new version with a note. Nothing is overwritten, and every case says which version it was decided under."

**Also show** *What customers are told* and *Closing rules*: the client's own wording and decision rules are entries too, not settings.

## 2. Watch it decide (4 min)

**Click:** *Cases*, then open the cases you uploaded.

- **Screenshot sample:** escalated to the PIC, as the client's SOP says, not rejected by the console. Show the box: what the AI found, the suggested fraud typology, and the entry that says "escalate". Switch to **Nisha Rao (L2)**, choose the typology, write a line and **Confirm fraud**: the case closes as Rejected, the customer gets the message without the reason, and the **Fraud tracker** (Trackers & QC) has the row, typology included. Nobody typed it.
- **Expired sample:** rejected by itself, and the customer is told the reason (expiry is an SOP reason, not fraud).
- **Clean passport:** every check passed and no record matched, but it waits: **Waiting on proof of address**, with its 48-hour clock. On the case, send **A bill issued in Russia**: refused, and the customer is asked for another from elsewhere, in the client's words (the Russian-passport case from the review meeting). Then send **A recent bill at the ID's address**: accepted, and the case closes by itself. (One in 20 such cases is held back for an analyst as the QC sample on Settings. If this one was, say so: it's the spot check working.) Open the **SOP checklist**: every rule it was held to, the proof of address included, who checked it (code, the AI, a vendor), what it cost, and "Closed under the client's closing rules (C1)". Then **What the AI knew**: the entries it was given, with versions.
- **Sanctions sample:** the AI's suggestion on each hit with its reasons, held to the client's own hit rules (*Deciding a watchlist hit*): the name verdict (different, partial, can't conclude), the strong and weak reasons it found, the ones code did not count and why, and the disposition already written in the client's sentences. Open *Change Alert Outcome*: the comment and the risk are filled in from it. The case still waits for a person, because the closing rules say sanctions always go to a person.
- **PEP sample:** give the hit **Potential Match**. A US person, so the case asks for the **SKOPENOW report** (the four things the SOP compares); record it as inconclusive and it goes to **EDD** with a 14-day clock. As **Ryan Lee (EDD)** you can only recommend approving a PEP; as **Nisha Rao (L2)** approve it. The **EDD tracker** has every step.

**Say:** "It's your process, step for step: Data Confirming with the proof of address, the escalation PIC for fraud, SKOPENOW for US persons, EDD, L2 approving a PEP, 48 hours and 14 days, QC on 10% of closed cases, and the trackers. We didn't change a step. What we add is in each step: the AI reads, checks the vendor, suggests the decision with its reason, writes to the customer, and every rule is a versioned entry the case cites."

**Live:** upload **Another person with the clean passport's number**. The new case is flagged "Seen in another application", the earlier one is named, and both go to a person. **Say:** "A vendor that checks one ID at a time can't see this. The knowledge says to compare every application."

## 3. Any workflow can ask it (2 min)

**Click:** *Context API* → **Ask it here**. Send the example for an Indian passport, then change the country to Brazil.

**Say:**
- "This is the same knowledge, as an API. The client's onboarding portal, case manager or its own AI agent asks what applies to an ID and why. It gets the entries, the rules, what would reject it, the closing rules, the risk and what the customer is told, each citing its entry and version."
- "No model is called: it's free and gives the same answer every time."
- "Brazil shows the honest gap: no entry yet, so a date like 03/04/1991 is marked unsure rather than guessed."

## 4. It learns, and a person approves (2 min)

**Click:** *How it learns*.

**Show:** lesson **L1**, from a blurred Swedish passport whose number and date of birth the AI guessed wrong.

**Say:** "An analyst reported it. The QC lead approves it into the next version, and the AI reads it on the next case. A lesson can also come in from the client's own systems through the API. The approval is always a person's."

Approve it only if Leah means to; it becomes a permanent version.

## 5. Does it help? Say it straight (1 min)

**Click:** *Does it help?*, the first card.

**Say:**
- "We ran six hard cases with and without the knowledge on Claude Opus 4.8. It got all six right both ways."
- "A strong model already knows public conventions: Vietnamese name order, Hispanic married names."
- "The value is the client's own knowledge, which no model knows: its rules, its customers' wording, its fraud cases and its lessons. Plus a citation on every decision, which is what compliance asks for."

## 6. If there's time (2 min)

- **Today vs our tool:** each step, today beside the console, who does it and what it costs; green where a person's work goes. The QC lead's corrected Today column is marked "the client's words".
- **Aadhaar:** upload the **Indian Aadhaar card** sample. The number's format and check digit run on the whole number; then only the last four digits are kept, in the case, its JSON and on the image, where OCR blacks the first eight out. UIDAI's rule, applied from the Aadhaar entry (mask_number). A second application with the same Aadhaar is still caught: the case keeps a keyed fingerprint of the number, not the number.
- **Businesses:** the **dissolved company** sample. The status check fails under the company entry's list of statuses that can't be onboarded. The owners of the other samples are screened by name, straight from the register.
- **Settings:** only operational switches remain (models, vendors, the QC sample, the auto-close switch). The rules and the wording are in the knowledge.

## Questions you'll get

| Question | Answer |
|---|---|
| Is this a workflow tool? | No. The knowledge and its API are the product. The case screens are one client of the API, a sandbox. |
| Does it change our process? | No. Your steps are rules entries (Escalation, EDD and service levels; Proof of address): fraud to the PIC, the proof of address, SKOPENOW, EDD, L2 for a PEP, 48 hours and 14 days, QC on 10% of closed cases. Your screening guidance is too: one strong reason or two weak ones, the three name verdicts, your country lists, Reject: Inconclusive for EDD, the full-name request, the payout name check and the register search with its screenshot. The Context API returns them to your own system. |
| Where is your decision matrix? | Not seen yet. Until it is, an escalated hit is High risk for a sanctions record or a likely true match, else Medium: one line in *Deciding a watchlist hit*, which the QC lead replaces. |
| Where are our trackers? | Trackers & QC builds the FinCrime, Fraud and EDD trackers from the cases, in your SOP's columns, as CSV. Nobody types a row. |
| Is anything hardcoded? | Standards stay in code: MRZ check digits, the Aadhaar and UK licence number checks, date arithmetic. The client's knowledge, rules and wording are entries. The operational switches are on Settings. |
| What does it cost? | A few cents to read an ID and a few cents per watchlist hit the AI decides. The checks, the rules and the API are free. Today vs our tool shows the average on these cases. |
| Real World-Check, a real ID vendor? | Adapters are written (World-Check One, Azure Document Intelligence, Didit) and need the client's accounts. The demo screens on a 1,000-record stand-in. |
| How accurate is it? | On uploads, the AI QA page shows where people checked it and where it acted alone. A full benchmark needs a person's right answers on a set of cases first. |
| Who checked the entries? | Nobody yet. They were written for the demo from public sources and say so. Compliance reviews them before any live use. |

## If something goes wrong

- **"The gateway is busy":** the console retries by itself (10, 20, 30 seconds). Wait, or open a case uploaded earlier.
- **A read fails:** the case says why. Open one of the pre-uploaded cases instead.
- **Didit declines a sample:** it's on. Switch it off on Settings.
