# FinCrime KYC/KYB Operations Hub — demo

A Straive demo of a unified back-office case-management hub for individual and
business KYC/KYB, built to be shown to any client. It reproduces the client's as-is screens — the internal case
manager and a simulated World-Check console — driven by the SOP's L1 → L2 →
L3 workflow, and adds the "Unified Back-Office Case Management" layer the
SOP proposes (§5.2): automated skill-based routing, case on-demand with
capacity, a live tier pipeline with hand-off lag, tracker views that replace
the spreadsheets, an investigation file per escalation, a global audit log,
QC sampling with a scorecard, and a four-eyes Checker 2 on business approvals.

Screening runs in two workflows. **Auto-verified**: no match on any list, or
every watchlist record cleared by the *AI screening rules*, so the screening
case closes itself and a Individuals case completes with no analyst step.
**Human-in-the-loop**: at least one record the rules could not clear, so an
analyst handles only what is left. The console shows *Auto-verified* only on a
case that is closed with nothing more asked of the customer: one the rules
cleared that still waits on the customer's reply to an RFI or a resubmission
shows **Waiting on customer** (badge, list filter, analytics) until it closes.
The "AI" is a deterministic rule book, not
a model — date-of-birth mismatch, gender mismatch, an optional nationality
rule and a sanctions guard, each switchable by the team lead on the AI
Screening page — because a compliance team must be able to read and audit
why a record was cleared.

**The case book.** By default (`CONSOLE_CASES=screening`) the console starts
with no case at all: each ID uploaded on the Screening cases page becomes
one, screened against World-Check (below), and the reconciliation log's
1,000 rows are used only as the stand-in World-Check. That book keeps its own
database, `fincrime_screening.db`, so the work stored on the 1,000 cases is
untouched. `CONSOLE_CASES=file` opens the console on the client's
reconciliation log, a 1,000-row file
(`fincrime/filebook/data/kyc_wc_recon_log.csv`): every row is an open onboarding
case at L1 Data Confirming with its World-Check hit, carrying the file's own
case ids, passport numbers, names as the CRM captured them (swapped,
nicknamed or garbled: the confirming task) and World-Check records.
Individuals are Individuals cases (943); companies are companies on the Businesses tenant with
their UBO (57). The AI screening rules clear 592 hits at intake, every one
recorded in the file as a false positive, and leave 408 for analysts, among
them every exact or day/month-transposed date of birth and every company.
Each case page ends with what the file's analyst recorded, for comparison.
`CONSOLE_CASES=demo` brings back the nineteen scripted scenarios (the
walkthrough further down, and what the test suite runs on).

**The case list opens on the open cases.** Sign-in lands on the case list,
and with no filter set it lists only the cases still open (human-in-the-loop
and those waiting on the customer), never a Verified or Rejected one; sort,
page size and Priority Review keep that view. Any filter (a case id, a name,
Status = Verified, Workflow = Auto-verified) searches the whole book, and
Clear goes back to the open cases.

**The AI Agent** (`fincrime/engines/ai_agent.py`) does Data Confirming on
every individual's case. It starts on its own when the server takes its
first request. Claude (`claude-opus-4-8` through Straive's LLM Foundry,
`LLM_FOUNDRY_KEY`) reads every document on the case from its image, rendered
to PNG with resvg: the passport's data page and back page, the secondary ID
and the proof of address. Fixed checks, not the model, compare that read
with the case: readable, name (the file book's name rules: nicknames, word
order, initials, a garbled CRM encoding; not the English first name a
naturalised citizen goes by, which only the naturalisation certificate
settles), date of birth, nationality, ID
number, expiry, the vendor's result, an endorsement on the passport's back
page, the secondary ID (readable, the same person as the passport or the
record, the same date of birth; in a surname the passport does not print it
needs the marriage certificate, even when the record keeps both surnames;
its address is shown, not checked), and the
proof of address (readable, holder's name, address, age, type, country).
Every check passes: the agent confirms the data through the analysts' own
path, and corrects the record's postal code or old place names to the proof
of address's (never a code another document prints differently). A case whose World-Check alerts the AI screening rules cleared is then
Verified with nobody touching it; a case with an alert left goes to Data
Screening, where an analyst clears the alert, with the agent's **watchlist
finding** beside each open record (*likely true match*: the passport's name
is the listed name and its date of birth the listed one, or the same with
day and month swapped; *possible match*; *likely a different person*). The
finding shows on the case, the screening case and the case list's filter;
it decides nothing. Some failures the agent settles itself, when every
other check passed, no alert is left and nobody holds the case:

- *The record's own slip, where the documents agree with one another*: the
  agent corrects the record, writes the change to the change log and the
  audit, confirms, and the screening re-runs on the corrected record.
  Claude's verdict is asked again on it. This covers a record that kept the
  father's name and dropped the holder's own (PRAKASH MORE for the
  passport's MORE, MANASI PRAKASH), a surname no document prints beside the
  holder's given name (a married name written on the form), an English first
  name no document prints when the secondary ID is the naturalisation
  certificate (KEVIN NGUYEN for the passport's NGUYEN, KHOA QUOC: the record
  takes the legal name and keeps the typed one as the *preferred name*, as
  the file's analysts did), and a PO Box where the proof of address and the
  secondary ID give the same home.
- *What only the customer can give*: the agent asks for it through the
  analysts' own steps. Resubmit POA covers a proof of address older than
  six months. An RFI covers the marriage certificate that links the
  passport's name to the record's or the secondary ID's (or the
  naturalisation certificate, when the case does not already hold it), or
  which of two homes is the
  main one. A case waiting on the agent's RFI leaves the queue until
  someone takes it. The list's *AI Agent* filter shows these as *Asked the
  customer*, and a request approves nothing.

Anything blurred, cut off,
expired, missing or different, a declined ID, or a model call that fails:
the case stays with an analyst, labelled human-in-the-loop, and its page
shows the reasons and what the agent read. An unreadable or covered ID stays
with a person rather than being asked for again (what it hides may be the
point), and so does a spelling the documents themselves disagree on.
Companies, and cases a person already holds or has worked,
are the analysts'. Two cases at a time (the gateway refuses more concurrent
calls), about 940 cases and three to four hours for the file; each read is
stored, so a restart does not read a case twice (a case read before the
agent read every document, that nobody has touched, starts again and is read
again). A team lead can pause and resume it on the AI Screening page.
Auto-verification also refuses an expired or vendor-declined ID now,
whoever confirmed the data.

**Bad photos of the ID.** The planted capture defects copy what real
uploads that needed a person looked like: a phone lying on the passport,
a page shot at an angle with a phone over its corner, a cracked and worn
card, a page cut off by a shot taken too close, a dark blurred shot. They
are drawn as phone photos on a cloth (`fincrime/filebook/documents.py`), and
each hides at least a date or the number, so the fixed checks fail even if
the model names nothing. The ID vendor passes the first three, as it did on
the real uploads; only the AI Agent's look at the picture stops them. Claude
names the problem (covered, angled, damaged, cut off, blurred, too dark) and
says whether all four edges and the MRZ are in shot (a slight tilt alone
stops nothing: good photos have one); the case goes to a
person with a suggested Resubmit ID reason (for example *Please resubmit a
clear, good quality valid proof of identity and ensure all information on
the document is visible*), which the Resubmit dialog arrives filled in
with. The analyst still decides and clicks OK. A stored case whose ID image
was redrawn since it was read starts again from the file, so only those
are read a second time.

**Upload cases** (the button on the case list, `/kyc/upload`) adds new
onboarding cases from a CSV in the reconciliation log's layout; the columns
that record what an analyst decided may be left out. Each row goes through
intake like the file's: the rules screen it, an auto-verified one is read by
the AI Agent at once, the rest go to analysts. Existing case ids are
skipped, up to 500 rows a file. *Download a sample* gives five new cases
(two the agent should verify, a CRM surname spelt another way, an exact
date-of-birth hit, a company). Uploads are stored and rebuilt on restart
until Reset demo.

**Cases with their real images.** The same form takes an optional ZIP of
the customers' ID images beside the CSV, each named after its case
(`KYC-2026-5001_passport.jpg`, `_passport_back`, `_secondary`, `_poa`;
JPEG, PNG or WebP). Each image is checked and cleaned like one uploaded on
the case, and put in its place on the new case; the AI Agent then reads the
images themselves instead of drawings. The columns a document's image is
drawn from (the passport's printed and MRZ names, the secondary ID's name,
the three document addresses) become optional: a row that leaves them all
empty is a case whose images come as files, and it waits ("Awaiting
Documents", not the agent's yet) until its passport and proof of address
are in, from the ZIP or with Upload images on the case; an empty slot shows
"Awaiting upload". The document types stay optional columns that name the
slots (a proof of address of no named type is "other", for an analyst to
set). The ZIP's declared sizes are checked before anything is read; a file
that is wrongly named, for another case, a second image for the same
place or too big is listed in the notification, not attached. The Upload
page offers the five sample cases three ways: with the columns the images
are drawn from, without them, and their images as a ZIP of JPEGs (drawn,
so fictional), which together walk through the image-first upload.
Removing an upload deletes its images.

**Real document images** (`fincrime/documents/uploads.py`,
`fincrime/engines/case_documents.py`). The case page's Documents tab has
**Upload images**: the customer's own photos or scans of the passport's
data page and back page, the secondary ID and the proof of address (JPEG,
PNG or WebP, up to 10 MB each). Each one is opened with Pillow (a renamed
file or an iPhone HEIC is refused with the reason), turned upright from its
EXIF orientation, shrunk to 2,576 pixels on its long side and saved again
as JPEG without its EXIF block (camera, GPS), then takes the drawn image's
place in its slot. The proof of address takes the type and country chosen
in the dialog and an issue date, typed in or read off the document by the
AI Agent. The ID vendor never saw the new image, so its result reads "Not
run". A case waiting for a resubmission is back in Data Confirming, and a
case in Data Confirming sets the agent's earlier read aside: the agent
reads the real images (Claude gets the photo itself, not a drawing) when
the case is its to take. Uploading images is not working the case, so a
case with an open alert stays the agent's. The files live in `uploads/`
beside the state database (`FCC_UPLOAD_DIR` overrides), which `.gitignore`
keeps out of the repository; the image route serves them only to
analysts of the case's tenant, never cached. They survive a restart, and
Reset demo deletes them. **These are real people's identity documents**:
they stay on this machine, but the AI Agent sends them to Straive's LLM
Foundry to be read, so use this only with the client's approval. A
Render deploy's disk is wiped on every deploy and restart.

**OCR on uploaded images** (`fincrime/documents/ocr.py`). When the agent
reads a case with uploaded images, Tesseract, an OCR engine running on this
machine (no image leaves it for this step), reads them too: each image's
printed text, and the passport's machine-readable zone (MRZ). The MRZ is
parsed under ICAO 9303 (document number, nationality, date of birth, sex,
expiry, names) with every check digit tested, after the lower part of the
page is straightened (a photo is rarely level) and read a few ways, each
check-digit field taken from a reading its own check digit confirms. Once
the check digits add up, the check **Passport MRZ read by OCR** holds
Claude's read to it: a different number, date of birth, expiry or
nationality sends the case to a person (one of the two misread the page,
or the page disagrees with itself); a difference only in characters OCR
mistakes for one another (O and 0, S and 5) is shown, not failed; an MRZ OCR
cannot read is information only. The AI Agent tab shows the MRZ lines, each
field with its check digit, and the text OCR read. Drawn documents are not
OCR'd, and the decided cases are not read again. Install Tesseract with
`winget install UB-Mannheim.TesseractOCR` (or unpack that installer into
`%LOCALAPPDATA%\Programs\Tesseract-OCR`, which needs no admin rights; on
Linux `apt install tesseract-ocr`); `TESSERACT_CMD` points at it anywhere
else. Without it the check says OCR is not available and blocks nothing.
The ID vendor pop-up's extracted values are labelled "(vendor)": they are
the mock vendor's, not this OCR.

**SOP rules, changed at runtime** (`fincrime/engines/sop.py`, the **SOP
rules** page in the left menu, `/sop`). The parameters the verification
checks take from the SOP are settings, not code: the proof of address's
age limit (183 days, "6 months") and the cards it does not apply to
(Aadhaar), the accepted proof-of-address types, the sanctioned or
prohibited countries, the L1 SLA (48 hours from ingestion) and the EDD SLA
(14 days from escalation), and whether OCR must read an uploaded passport's
MRZ. Everyone can read them; the team lead (QC) changes one at a time, each
change checked (30–730 days, 1–240 hours, 1–60 days, known countries and
types, at least one accepted type) and kept in the page's history (who,
when, from what to what), through a restart, until Reset demo. Every check
reads them when it runs, so a change applies at once, with no restart: the
Data Confirm dialog's proof-of-address checks, the AI Agent's checks, the
Resubmit POA reasons, Claude's policy text and every open case's SLA
deadline. The open cases the agent decided under other values and nobody
has touched since are checked again on its stored read, with no new look at
the images: one waiting for the new proof of address it asked for comes
back and verifies when the one it holds now passes (a longer limit), and
one with a person is confirmed when it passes or has its reasons brought
up to date. Closed cases stay closed. At the shipped values every label and
text reads as before ("Issued within the last 6 months").

**Architecture** (`/architecture`, Insights in the left menu). One page for
the presentation, on the Screening cases flow as it runs: upload, image
preparation, the vision model's read of the ID, the checks code makes on
the read, the World-Check search (the stand-in, or World-Check One once its
account is on Settings), the AI's decision on each hit under the SOP, and
the analyst's alert outcome; which steps are a model's judgement, which are
code and which are people; the services each step stands in for and the
existing solution that takes it over by API (a specialist ID-document API,
an ID-verification provider, World-Check One, the client's onboarding
system); the models in use (from Settings) with what the Model evaluation
page has measured on the uploads so far.

**How it works** (`/overview`, first in the left menu; signing in, and the
site's root, open it in the screening book). The landing page, shown before
the tool. On top, a live strip from AI QA (`fincrime/ai_qa.py`): the IDs
uploaded, the cases closed by the AI alone, the cases sent to a person, how
often the analysts agree with the AI, and the "Where the cases are" bar (one
macro, `templates/_segbar.html`, draws it on both pages), with a link to the
full AI QA page. Then the workflow in five steps (read the ID, the SOP checks and
Didit's genuine-document check, the compliance and sanctions screening, the
AI's review of each hit, the outcome), each with an amber line saying when a
person takes over; the AI's two calls (what is sent, what comes back, which
model); the human-in-the-loop triggers and when a case closes by itself;
the AI QA loop (the AI suggests, the analyst confirms or changes, agreement
measured on Model evaluation, the SOP improved, the QC sample); and what
plugs in (the reader models by provider, Tesseract, Azure, another OCR
service; Didit; the stand-in demo data, Didit AML, World-Check One,
LexisNexis or Dow Jones by one more connector; the deciding models), each
marked in use, connected, ready for a key or can be added. Every name and
number on it is read from Settings and the cases, not written in.

**Cases and New application** (`/scan`, opened by *Start the demo* on How
it works; `templates/scan.html`, `templates/application.html`,
`templates/_ap.html`, `app._application`). One menu item. On top, a step bar
(import, data captured, verification, export as JSON) and the New
application import: an upload (with the reading model, or OCR) or one of the
sample pictures; below, every case. Once read, the case opens as its
application (`/application/<case>`; a case ID in the list opens it too): the
ID verification details (created on, workflow, case ID, the reader; the ID
image, the data captured, the watchlist result); the verification results,
the SOP checklist's four steps as modules, each opening its checks; and
beside them the status, why a person is needed, the flags found (the hits in
one line) and the comments, with links to the full case, the hits and the
export. Display only: nothing on it is stored apart from the case itself.

**Sample IDs** (`fincrime/documents/samples.py`; *Or pick a sample ID* on
`/scan`). Eleven sample IDs. Ten are made-up documents drawn by `svg_cards`,
each marked SPECIMEN with a silhouette for a photo; the eleventh is a photo,
the sample ID card Nebraska's DMV publishes (SAMPLECARD, JOHN ALEXANDER;
`fincrime/documents/sample_images/`), with a real photo and card design, which Didit approves: the
one to show Didit's check on. So a demo needs no customer's ID: a clean
passport, a US driving licence, an adverse-media name with another date of
birth, a PEP, a sanctions match among namesakes, an expired passport, a
printed date of birth that differs from the MRZ, a holder under the age
limit, a blurred photo, and a utility bill sent as an ID. A sample is read
and screened exactly as an upload is (it costs the same: the page says what
on Didit's account), and its case is marked as a sample.
The page shows all eleven (`samples.SHOWN`) as pictures only, each read
with AI on a click: no title, no group, no "expect" line, and the case page
says "Sample ID", not which one, so a client sees each result appear live.
The notes on what each shows stay in `samples.py` for the presenter. The
expired passport carries no EXPIRED stamp: like a real one, only its expiry
date says so.

**SOP checklist** (first on a case's Overview tab; `id_screening.checklist`).
Folded: the bar shows the counts (passed, failed, to look at, not run), and a
click opens the table. Every rule the case was checked against, in the workflow's order: 1 read
the ID (an identity document, the photo, the main fields, unsure fields),
2 check the document (expiry, age, the MRZ check digits, the printed details
against the MRZ, Didit's genuine-document check and whether it read the same
details), 3 screen the name (no match, or each hit with the AI's suggestion
and the analyst's outcome), 4 the outcome; each passed, failed, to look at,
waiting or not run, with what was found and who checked it (code, the
reader, Didit, the AI, an analyst). Built from what the case holds: nothing
is checked again. Above it, the case's rail says where it stands (Needs a
person / In progress, with the reasons: `id_screening.case_summary`).

**AI QA** (`/qa`, first under Insights; `fincrime/ai_qa.py`). How far the AI
can be trusted, measured on the console's own cases, for the L2 / QC
reviewer. It opens on the workflow, live: the five steps of How it works
with what each step saw and how many it sent to a person; then two
segmented bars (where the cases are; what became of the AI's suggestions,
colours checked for colour-blind readers, each with a table view), and
below them the analysts' agreement with the AI's suggestions; every hit with
what became of the AI's suggestion (agreed, overridden, cleared by the rule,
waiting, the AI could not answer), the override that matters most first
(the AI calling a hit a false positive the analyst did not clear); the
agreement under and over the confidence bar on Settings; the cases that
closed by themselves, to spot check; the QC sample and whether the person
did what the AI would have done; and the cases where Didit's answer and
our own checks disagree, with a bar chart of Didit's warnings. Built
from the cases each time: nothing stored.

**Screening cases** (`/scan`, the tool's home page in the default book; `fincrime/documents/id_scan.py`,
`fincrime/watchlist.py`, `fincrime/id_screening.py`, `fincrime/adapters/world_check.py`).
Start from an ID document, with no CSV: every uploaded ID becomes a case.
1. *Read.* The image is checked and cleaned (upright, resized, EXIF and GPS
   removed), then a vision model reads it (Claude Opus 4.8 by default; Sonnet
   5.5, Gemini 2.5 Pro and Flash, GPT-5 and GPT-5 mini, through the LLM
   Foundry gateway): every printed field, the MRZ lines, what spoils the
   photo. No OCR engine of our own runs. Checks computed by code follow:
   photo quality, the main fields, expiry, age, the MRZ check digits of the
   model's transcription (its runs of < counted out to 44), the printed
   fields against the zone, a document that is not an ID.
2. *Search.* The name, date of birth, sex and nationality go to World-Check.
   Without a licence that is the **stand-in World-Check**: the World-Check
   side of the reconciliation log's 1,000 rows (UID, listed name and aliases,
   listed date of birth without the analysts' note beside it, places, list,
   why listed), searched by name the way World-Check's name search works
   (word order, diacritics, hyphens, initials and a missing middle name set
   aside), with the date of birth and country reported beside each hit and
   never used to drop one. With a World-Check One API key, secret and group
   entered on **Settings**, the same step calls World-Check One instead
   (signed with HMAC-SHA256 as LSEG documents; written from the public
   description and not yet run against the service: the host and paths are
   settings, and *Test connection* calls the groups list). Or, chosen under
   *Screen on* (Settings), **Didit AML screening** with the Didit key
   (`didit.aml_screen`, `POST /v3/aml/`): the ID's name, date of birth,
   two-letter nationality (`fincrime/data/countries.py`) and document
   number against Didit's sanctions, PEP, warning and (if ticked) news
   lists. Each Didit hit becomes a console hit with Didit's match and risk
   scores and its own review status beside it (the date of birth and
   country results come from Didit's score breakdown), and the AI decides
   it under the SOP as it does a World-Check hit. About $0.20 a screening
   (a setting); *Test Didit AML* checks the key and the credits by sending
   an empty name, which Didit refuses unbilled. A sandbox scenario's fixed
   answer is free and never closes a case. Checked against the live
   account with that free test on 2026-11-13, then with a first real
   screening the same day. With *Keep watching each screened person*
   ticked, Didit re-screens the person whenever its lists change
   (ongoing monitoring, about $0.07 a person a year): *Check for changes*
   on the case, or on the Scan ID list for every watched person, reads
   Didit's re-screens back (`didit.aml_history`, not billed) and marks a
   case whose re-screen changed something; *Stop watching* asks Didit to
   stop, and deleting a case does too. Didit also pushes changes by
   webhook, which needs an address it can reach, so the app asks instead.
   On an Aadhaar card's case, *Check with UIDAI* sends the name, date of
   birth, the full 12-digit number and the PAN, with the customer's
   consent, to Didit's database validation (service `ind_aadhaar`,
   about $0.42); the case keeps each field matched or not, and the
   numbers masked. Didit keeps database validation off until the
   account's first top-up, and says so (403, unbilled).
3. *Decide.* For each hit, a model decides as the Model evaluation's decision
   model does: the **screening SOP** (the files' v1–v3, then any version
   saved on the Screening SOP page) as instructions, the client's variance
   reference as the playbook, and the resolved cases of the log most like
   this one with what the analysts decided (never the case behind the very
   record that was hit). It answers clear / true match / ask the customer /
   escalate, with its reasons, the date-of-birth finding and the name and
   address discrepancy, shown as a suggestion (false positive, possible match,
   true match). The calls run on worker threads; the page refreshes itself
   when they answer. No screening rule is in code.
4. *Confirm.* The case opens in the console's case layout: the sidebar
   (status, Human-in-the-loop while a hit waits, Review, the progress from
   Submitted through ID Verification, Data Screening and AI Review to
   Completed, each with its time) and the Overview, Documents, Screening and
   Decisions tabs. The Screening tab's screening result opens (*Details*) the
   name-screening page: Basic and Screening Information, and List Screening
   with an alert row per hit (the AI assessment, the alert outcome; a row
   opens to the AI's reasons, submitted against matched data, and the
   record). An analyst gives each alert its outcome with *Change Alert
   Outcome* (one or several ticked; true positive, potential match, false
   positive, with reason, risk and comment; the AI's suggestion prefilled,
   and whether they agreed kept); *AI assessment* asks the AI again. The case
   closes when every hit has an outcome, or with no hit when the analyst
   confirms there is none. Every value on these pages is the upload's, the
   model's read, the hits' or an analyst's: the old book's vendor, merchant
   and business-line fields are left out, not filled.
   **Open in World-Check** (the case, or *Open in WC* on a hit, in a new tab)
   shows the case in the simulated World-Check console the 1,000-case book
   uses: the matches list with its status and type filters, each record's
   comparison data, key data, biography, aliases and sources (a stand-in hit
   is the file's record, built as that book builds it), the audit and the
   export PDF. Resolving a match there (true positive, potential match, false
   positive, with risk, reason and comment) confirms the hit on the case, and
   a hit confirmed on the case shows as resolved there. The AI's suggestion
   is shown there too: an *AI suggestion* column in the matches list, and on
   each record its verdict, confidence, date-of-birth finding and reasons,
   with *Ask the AI again* while the match is unresolved.
**Services connected by API** (`fincrime/adapters/`; each one's account on
Settings, nothing of it in the code):
- *The intake API* (`POST /api/v1/cases`, `GET /api/v1/cases/<id>`,
  `GET /api/v1/cases?reference=`): the client's onboarding system sends an
  ID image (multipart `image`, or JSON `image_base64`, with its own
  `reference` for the customer) and reads the case back as JSON: the read,
  the World-Check hits with the AI's suggestion and each outcome,
  `auto_verified`, the ID verification, the outcome once closed. Each system
  has its own key (`X-API-Key`, or `Authorization: Bearer`), created by the
  QC lead on Settings, shown once, kept as its SHA-256 only, revocable. The
  case is made exactly as an upload is (`_new_scan`). Working.
- *OCR (Tesseract)* (`documents/ocr.id_read`): Tesseract on this machine,
  free, used when it is installed and an upload is sent with `via=ocr` (the
  Cases page shows only *Read with AI*; its *Read with OCR* button was
  removed on request on 17 Nov 2026). OCR's
  fields come from a passport's machine-readable zone only (a field whose
  check digit does not add up is marked unsure): on its own OCR cannot tell
  which printed line is the name or which date the birth date, so an ID
  without a zone gets no field and goes to an analyst. The page's text OCR
  read is shown on the case. OCR does not judge the photo, so its *Photo*
  check warns ("Not judged") and an OCR case is never auto-verified (Azure's
  read is marked the same way). Nothing else reads an OCR upload: when
  Tesseract fails the case says why. Model evaluation lists it as a reader.
- *Azure AI Document Intelligence* (`adapters/azure_docintel.py`): once its
  endpoint and key are on Settings, it can be chosen as the reader (on
  Settings, or per upload); its prebuilt ID-document read is mapped to Scan
  ID's, so the same checks run on it, and a field under the confidence
  floor is marked unsure. When Azure cannot read the ID the AI model does,
  and the case says so. *Test Azure* lists the resource's models. Written
  from Microsoft's REST reference (v4, 2024-11-30); not yet run against the
  service.
- *Didit ID verification* (`adapters/didit.py`): once its API key is on
  Settings, every uploaded ID (or the case's *Verify with Didit*) goes to
  Didit's ID Verification API in the background: Approved or Declined, the
  warnings (screen capture, printed copy, portrait changed, covered fields,
  MRZ, expiry), the photo quality, shown as the case's *ID vendor check*. A
  document Didit does not approve (or could not check) is never closed by
  auto-verify. Face match and liveness need a selfie and are not called.
  Written from Didit's API reference (`/v3/id-verification/`); not yet run
  against the service. A sandbox key answers with a fixed Approved sample
  ("Sandbox User", SANDBOX-0001) without looking at the image: the case says
  *Sandbox: not a real check*, shows it free, and nothing closes on it. Nor
  does an approval whose name, date of birth or document number differs from
  the ID's (`id_screening.idv_differences`; a middle name left out is the
  same name): the case lists the differences and stays with an analyst.
**Auto-verify** (`id_screening.auto_verify`; *Auto-verify* on Settings, on by
default). Once the AI has answered on every hit, the AI screening rule
closes the safe cases and leaves the rest for an analyst: a case with no
World-Check hit closes as *No match*; a hit is cleared as a false positive
when the AI said false positive at the confidence set (90% by default), the
record's date of birth differs from the ID's, and the record's category is
not one of the lists that always go to an analyst (Sanctions, PEP); the case
closes when every hit is cleared. Nothing is closed while an ID check warns
or fails, nor (unless Settings says otherwise) while Didit has not approved
this very document. A share of the cases the rule would close (5% by
default, fixed by the case ID) is left for an analyst as a QC sample. All of
it is on Settings.
**AI document review** (`id_scan.REVIEW_HELP`, the rule `ai_review`). The
reader answers, with each read, whether it would accept the document as it
is, as an analyst would: complete for its type and country, legible enough
to trust, not expired on today's date (given with the image), its printed
details agreeing with its MRZ, nothing that looks altered; and if not, why
(at most three findings, the most serious first). A field the type does
not print (no expiry on an Aadhaar card, no MRZ on a driving licence) is not
a finding. It
is a check of its own: in the case's SOP checklist and on its application
page under Check the document, checked by the reading model, and on
Settings with the same four choices as the others, a note only by default
(shown, never changing an outcome) until the QC lead decides otherwise.
It is part of the same call as the read, so it costs no second call. It is
not fraud detection: Didit stays the genuine-document check. Reads made
before it was added, and readers that return text only (OCR, Azure), have
none: the checklist says Not run.
**Context layer** (`/context`, `fincrime/context.py`, `fincrime/data/context/`).
What the team knows about identity documents, names, addresses and fraud,
country by country, written as markdown a compliance person reads and
changes, not as code: a workflow is easy to copy, this knowledge is not.
One entry per file: a short header between `---` lines (title, kind,
countries, document type, who uses it, and for a document the rules the
checks hold it to: `number_format`, `number_check: verhoeff`,
`valid_years`), then the knowledge. Twenty entries to start, and the
analysts' lessons (below): any passport
(ICAO 9303); the US, UK, Indian and Vietnamese passports (and since the
French, Swedish, German, Canadian and Australian ones); the Vietnamese
chip ID card; US driving licences and state ID cards; Aadhaar; PAN;
Vietnamese, Indian, Spanish/Portuguese, Arabic, Chinese and English-speaking
names; US, Indian and Vietnamese addresses; the signs of a fake; and a fraud
patterns log the team adds to. The AI reading an ID is given each
document's one-line note and the fraud entries after its instructions
(about 740 words, about half a cent a read on Opus 4.8); the AI deciding a
watchlist hit is given the entries that match the customer's document,
names and addresses; the check *Context layer rules* holds the document to
its entry (a US passport's number, an Aadhaar's Verhoeff digit, a UK
passport's ten years), Check by default and a rule on Settings like the
others; a document with no entry of its own says Not run, so the gaps show.
Each case keeps the version it was read and decided under (C1 is the files;
each saved change adds one) and the entries it matched, linked from the case
and the application. The QC lead saves a new version of an entry or adds
one (a new country, a new fraud pattern) on the page, with a note on why;
none is overwritten (StateStore kind `context`), and *Download as one
markdown file* (`/context.md`) gives the whole layer as one file. The drawn
sample passports print dates their country issues (ten years, five for the
French minor and the Swedish holder) so they obey it.
**The knowledge, not a workflow: the Context API**
(`fincrime/context_api.py`, `/context/api`, `/api/v1/context/...`). The L2's
direction: the product is the knowledge layer, not another case workflow.
The menu says so: *The knowledge* (What the AI knows, How it learns,
Screening SOP, Context API, Does it help?) comes first; Before and after,
Try it, Cases, Businesses and Trackers & QC sit under *See it at work* (How
it works, AI QA and Architecture are off the menu but open from a link). The top bar carries no "Case Management" tab, the logo opens What
the AI knows, and Reset demo is a card on Settings for the QC lead (the
other books keep it in the header). Any workflow or AI agent the client already has asks the layer with
an intake key: `POST /api/v1/context/resolve` with an ID as it read it
answers the entries that match, the document's rules and findings, what
would reject it and which entry says so, the photo tip, what a hit decision
is given, and whether applications are compared, each citing its entry and
version (with `kind: company`, a company's checks and who must be
identified); `GET /api/v1/context` and `/context/entries/<id>` read the
layer; `POST /api/v1/context/lessons` sends a correction from the caller's
own workflow to the QC lead. No model is called: free, and the same answer
for the same version. The lessons and the versions moved to *How it learns*
(`/context/learning`).

**For AI agents: the MCP server** (`mcp_server.py`, `requirements-mcp.txt`,
the card at the foot of `/context/api`). The same knowledge for an AI
assistant (Claude, Copilot, the client's own agent), which calls it by
itself while it works: `list_knowledge`, `read_entry`, `what_applies_to_id`,
`what_applies_to_company` (read only) and `send_lesson` (a lesson that waits
for the QC lead). It is a thin layer over the Context API with the same key,
imports nothing of the console, and tells the agent to look up the entry
before it decides anything about an ID, a name or a watchlist hit, to follow
the client's entry where it differs from general practice, and to cite the
entry and version. Run on the machine whose assistant uses it:
`pip install -r requirements-mcp.txt`, then add it to the assistant's MCP
settings (stdio: `.venv\Scripts\python.exe mcp_server.py`, with
`FCC_API_URL`, default `http://127.0.0.1:8010/api/v1`, and `FCC_API_KEY`, a
key the QC lead makes on Settings), or in Claude Code
`claude mcp add fcc-knowledge -e FCC_API_URL=... -e FCC_API_KEY=... -- .venv\Scripts\python.exe mcp_server.py`.
The demo it is made for: ask the assistant whether a hit on the same name,
born 1987 against a listed 1989, can be cleared. In general a different
year clears it; the client's `hit-decision` entry says a year counts only 3
or more years apart, so the hit stays open, citing the entry.
`tests/test_mcp_server.py` runs it against the real app on a spare port.

**The client's decision rules are knowledge, not settings**
(`fincrime/decision_rules.py`, the entries `closing-rules` and `risk-
methodology`, kind `rules`). When a case closes without a person, when the
AI screening rule may clear a hit (how sure the AI must be, whether the
record's date of birth must differ), which lists always go to a person, and
how risky a customer is (High, Medium or Low from the factors the entry
names, high-risk countries included) are entries the QC lead changes as
text, with a note, as new versions; a country may have rules of its own.
Every auto-closed case and cleared hit says "(under Closing rules, C1)",
every case's SOP checklist shows its risk and the factors behind it, and the
Context API returns both. Settings keeps only what is operational: the
switch that lets the console close cases at all, the QC sample, and whether
the ID vendor must approve first. The entries start with the values Settings
held, so nothing decides differently on the day they came in.

**Four more values out of the code** (each deciding as before until someone
changes it; `tests/test_moved_settings.py`). The proof-of-address reader's
instructions are on Settings beside the ID and company readers'
(`poa_reader_instructions`; empty is the default). Who decides an escalated
payout is the Escalation entry's `payout_by` (L2), with the other roles. How
alike two spellings of a name must be to name the same person (a new photo
against the one before, one document on two applications, a company's owner
against their ID) is Settings' `same_name_min` (70%, beside the match
strengths). How new a company is for a note is a company entry's
`new_company_months` (3 in the every-country entry; a country's entry may set
its own; 0 is no note).

**The client's own process, as its FinCrime SOP has it** (`fincrime/escalation.py`,
`fincrime/poa.py`, the rules entries `escalation-rules` and `proof-of-address`).
The steps are the client's, unchanged; the knowledge and the AI do the work
in each. A fake ID the checks find (a fraud finding, Didit's decline) is
rejected by the console at once, the customer told only that their identity
could not be verified, and the *escalation PIC* (L2) reviews the rejection
after, with a suggested fraud typology: confirms it (it stays Rejected, the
Fraud tracker keeps the typology) or finds it is not fraud (the case is
reopened, screened, with a person; an analyst's Reopen is refused on it).
This is `fraud_action: reject then review`, set on 4 Dec 2026 for our L2's
ask that fake or invalid IDs be rejected automatically; it turns round the
client's SOP, where the PIC decides before any rejection (`fraud_action:
escalate`, the customer told nothing until then). Another person's document
and an edited proof of address still go to the PIC first under either.
`fraud_action: reject` rejects a fake with no review. No case closes, by itself or by a person, until a *proof of
address* is accepted: the AI reads it, code holds it to the entry (issued
within 6 months, legible, in the ID's name, not issued in a restricted
country: a stand-in list, Russia from the client's review meeting, until the
client sends its own). Refused, the customer is asked for another in the
messages entry's words; an ID and a proof of address both from a restricted
country, or signs of editing, go to the PIC. A sample ID's case offers three
drawn bills (recent, 8 months old, issued in Russia). A possible or true
match does not close at L1: a US person first gets a *SKOPENOW* report,
which L1 records against the name, relatives and connections, location
history and public records (cleared: Approved; inconclusive: EDD); anyone
else goes straight to *EDD*, where the EDD PIC approves or rejects (and may
recommend a SAR/STR); a PEP is approved only by L2 (an EDD investigator
recommends). Each open case shows its *service level* (48 hours to confirm
and screen, 14 days for EDD, red once breached), in the list too. *Trackers
& QC* (`/screening/trackers`) builds the SOP's FinCrime, Fraud and EDD
trackers from the cases, each a CSV in the SOP's columns, and holds the QC
lead's sample of 10% of closed cases (each in or out for good), reviewed as
Correct or an Error with its category. The SOP checklist, the case summary,
the Screening SOP's Part B and the Context API (`process`) say all of it,
citing the entries.

**The context layer leads, not the workflow.** The demo opens on *What the
AI knows* (the context page, first in the menu), because the workflow is
plumbing anyone can copy and the knowledge is the product. Each document
entry says what rejects that document (`rejects_on`: a passport rejects
when expired, when its printed details differ from its MRZ, or when the
image is a screen capture or a copy; an Aadhaar card has no expiry to reject
on) and what to tell a customer whose photo of it could not be used
(`photo_tips`: an Indian passport's photo page, not its address page).
Settings' list is only the general rule for a document type with no entry.
Every decision keeps the entry and version it was made under
(`context.cite`): the rejection, the request for a new photo, the checks
and the hit decisions. The case page and the application open with *What
the AI knew* (`context.case_use`): each entry behind that case and what it
did. The context page leads with *What this knowledge decided*
(`context.impact`): per entry, the IDs read with it, flagged by its rules,
rejected under it, asked a new photo with its tips, and the watchlist hits
decided with it. A case read before the context layer says so rather than
claiming knowledge it was not given.

**How the knowledge connects** (the ontology, `context.ontology`, on the
context page under *What this knowledge decided*). Drawn from the entries'
headers, nothing stored: each kind of knowledge, what it holds, what ties it
to a case (the document type and the country the ID gives) and the
decisions it feeds (reading, the checks, rejecting, asking a new photo,
comparing applications, deciding hits); then one country at a time, its
entries and its gaps.

**Every country** (`context.COUNTRIES`, `context.coverage`). The console
knows all of ISO 3166-1 (and Kosovo) by name, nationality word and the
formal name ISO gives ("Republic of Kenya", "Korea, Republic of";
`context.FORMAL`, checked against the iso-codes data), so an ID from any
country is tied to its country; two-letter codes are left out
for the countries added after the first 75, as they clash with the
abbreviations a US address prints. Every inhabited country has one names
entry and one addresses entry (regional ones: Sub-Saharan African, Central
and Eastern European, Southeast Asian, Caribbean and Pacific, and so on), and
any country's ID card, driving licence and residence permit is read under a
general entry, as any passport is under ICAO 9303. The general entries reject
on what Settings rejected on before them (expired, printed details that
differ from the MRZ, an image that is not a photo of the real document; a
licence, mostly without an MRZ, on the first and last), so nothing changed
for those documents except that the case now cites the entry. A
country's own document entry (number format, validity) is still what makes
the checks hold its documents to rules: nine countries have them, and the
client's list of where its customers come from says which to add next.
Each entry opens with a Source line naming the standard or authority it
follows (ICAO Doc 9303, ISO/IEC 18013-1, the issuing office, USPS
Publication 28, the UPU's address formats; for naming customs, that no
standard covers them), for the people who review it: the AI is not given
it (`context.for_ai`). Written for the demo from public knowledge; on
3 December 2026 the facts in 57 entries were checked against those
sources, or the nearest public ones, and 26 corrections made:
`CONTEXT_CHECKS.md` lists what was checked, against what, what changed and
what could not be confirmed. None has yet been reviewed by compliance. The
other 13 entries hold the client's rules, the console's own rules or
analysts' lessons, which no public source can check.

**Seen in another application** (`fincrime/across.py`, the context entry
`across-applications`). A vendor checks one ID at a time; the console holds
every application, so every new ID is compared with the others on its
document type, country and number, because that entry's header says
`compares: number` (take the line out, a new version, and nothing is
compared). The same name and date of birth is the same person applying
again: noted on both cases. Another name or date of birth is one document
for two people: the new case goes to a person (a check row, so it never
closes by itself; under the client's process, the escalation PIC, as a
suspected fake), is neither rejected by itself nor sent back to the
customer, and names the other case as a link; the earlier case is flagged
too while open, and a closed one says so without being reopened. Pictures
are not compared: a picture fingerprint measured a re-saved copy of one
sample further apart than two different samples (one template), so it
cannot tell a copy from two genuine documents of a type; the same face
under two names needs a face-matching service. A thirteenth sample,
*Another person with the clean passport's number*, shows it: upload the
clean passport first.

**More of what the AI knows.** Entries for the UK driving licence (its
driver number must carry the printed date of birth: `number_check: dvla`),
the German ID card and the French ID card (an old adult card is valid 15
years though it prints 10, so its entry does not reject an expired card by
itself); French, German, Swedish and Dutch names; their addresses and the
UK's. Each says it is written from public sources and not yet reviewed by
compliance.

**Businesses (KYB)** (`fincrime/kyb.py`, `/kyb`, three made-up samples in
`documents/company_samples.py`). The AI reads a company register extract
under the context layer's company entries (kind `company`: what the extract
prints, the number's format, and `owner_threshold`, the share over which an
owner is identified: 25%; nobody over it, the senior managing official).
Code checks the number, the status (dissolved fails) and the incorporation
date; owners and officers are screened by name from the register; each
owner who must be identified sends an ID, a case of its own through the ID
flow, which must name the owner the register lists. An analyst approves
once each owner's ID case is closed clear, or rejects with a reason. Not in
the slice: corporate owners' owners, a registry API, the company name's own
screening (the stand-in holds people only; the page says so).

**Send decisions out** (`fincrime/outbound.py`, Settings' *Send decisions
out*). A decided case or business is posted to the client's receiver as
JSON signed with HMAC-SHA256 (`X-FCC-Signature`), tried up to 3 times, each
try kept on the case (its SOP checklist says whether it arrived). It carries
the outcome and the entries that decided it, never the image or the
document number. The console's own test receiver (`/api/v1/webhook-test`)
checks each signature, for a demo; Architecture shows where the console
fits in the client's process.

**The AI's reading mistakes** (*Report a misread field* on the case page).
A field the AI read wrong, with what the document prints, goes to the QC
lead as a lesson for the document's entry; once approved, the AI reading
that document is given the entry's lessons (`context.learned_lines`).

**The proof set** (`fincrime/context_proof.py`, Model evaluation). Six
made-up hits whose right answer turns on an entry (a province merged in
2025, a reversed Vietnamese name, a married woman's "de" surname, a Tamil
initial, a German birth name, and Jr against Sr as the control), decided
without and with the context layer when the QC lead runs it (paid, two calls
a case): the page says which the context put right. The first version ran
on 26 Nov (Claude Opus 4.8, $0.87): 6 of 6 right both ways, nothing
changed, because its records carried exact dates of birth and places; the
cases now give the year of birth only, so the convention is the only link.
That version ran on 26 Nov too ($0.92): again 6 of 6 right both ways; the
model knew even the July 2025 merger unaided. On public conventions a strong
model needs no context layer: its value is the client's own rules and
lessons, the rules it decides, and the citation on every decision.
A second set, *the client's rules* (`CLIENT_CASES`, scope `proof_client`),
turns on what only the client's entries say: a sanctions record about
Venezuela, on neither of its lists of places (a clear); 1987 against a listed
1989, under its 3-year gap (to L2); an extra name on the customer's ID (a
clear); one weak reason alone (to L2); a partial name with another place of
birth, two weak reasons (a clear); and a full date of birth that differs as
the control. A test holds each answer to the code's own reading of the rules
(`hit_rules`). Run on 4 Dec 2026 (Claude Opus 4.8, $0.99, started at the
developer's request): right on 4 of 6 without the context layer and 6 of 6
with it; the context put right the Venezuela record and the two weak
reasons, and put nothing wrong. Both sides are given SOP v4, which already
states the client's "one strong reason or two weak ones", so the year gap,
the extra name and the single weak reason came out right either way: what
the context added is the client's lists and which reasons are weak. One
run: a model does not always answer the same twice.
**Learning loop** (`fincrime/lessons.py`, *Lessons from analysts* on
`/context`). The context layer learns from the cases, through the QC lead.
Three things an analyst does become a lesson (StateStore kind `lesson`):
giving a hit another outcome than the AI suggested (the alert outcome asks
for an optional *Teach the AI* line once the outcome differs, else the
comment is used; the World-Check console's comment the same), closing a case
although the *Context layer rules* check flagged its ID, and *Report as a
fake ID* on the case or the application (what gave it away, required; kept
on the case). Each names the entry it most likely belongs in: the new
*Lessons from analysts: watchlist hits* entry (kind `lessons`, every
country, given to every hit decision), the document's own entry, or the
fraud patterns log. The QC lead rewrites it as a rule for every case, picks
the entry and approves it: it is added to that entry's *Learned from cases*
section (the fraud log's *Seen by the team*) as a new version, so the
context layer's number goes up and the next read or decision gets it. Or
the QC lead dismisses it with a reason. Nothing reaches the AI before it is
approved, and approving sends nothing to the AI again (no paid call).
**Extracted JSON and post-processing** (`fincrime/documents/postprocess.py`,
the *Extracted JSON* card on the case and the application). The reader
answers with JSON: the standard fields; `extra_fields`, every other field the
document prints (label and value as printed), since the list of what a
document prints, now a `fields` line in each document entry of the context
layer and given to the reader, is a start, not the whole list; and
`derived`, the values it works out (age, years valid, ISO codes, a one-line
name split). Then code, not the AI: dates the AI gave in the document's own
format become YYYY-MM-DD before the checks run (the answer is kept as
`as_read`); each date is held to how the AI says it was printed
(`dates_as_printed`), and a print that reads two ways (03/04/1991) is put in
order by the MRZ, else by another date on the document with a day over 12,
else by the `date_order` of the document's context entry (or of the
country's other documents: a US passport follows the US licence's month
first); when none says, the date is marked unsure (`date_order` on the
read, the check *Printed dates*, under the "unsure" rule on Settings) and a
person looks, never a silent guess; the code works out again what it can (age,
days to expiry, years valid, ISO codes, the number without spaces, the
MRZ's own number, dates, sex and nationality) and holds the AI's values to
it (agrees, or differs and the code's is kept); and the fields the context
layer lists that were not read are named (a note, never a failed check:
often a side the photo does not show). The case keeps both JSONs, the AI's
answer and the post-processed one (`extracted`, also in *Export JSON* and
the intake API), and the SOP checklist's read step says what
post-processing did. Cases read before it are worked out on the page.
**With and without the context layer** (`fincrime/context_eval.py`, the
first card of *Model evaluation*). Does the context change what the AI
decides? Free, from what the cases hold: how many uploaded IDs passed the
context layer's rules, how many they flagged (what the general checks do not
test), how many had no entry yet for their document (the gaps), and how many
hit decisions were made with it. Paid, run by the QC lead only (with the
cost estimated first and confirmed): each hit the AI has decided, or only
those an analyst gave an outcome, decided again by the Settings model under
the current SOP with the same similar cases, once without the context layer
(`id_screening.decide(..., use_context=False)`) and once with it. The page
says on how many hits the suggestion changed and, where an analyst gave the
outcome, how many each got right. A run is a StateStore record (kind
`context_eval`), saved hit by hit so the page follows it; the cases' own
decisions are never touched. It runs only on the console's own cases, never
on the 1,000-case file.

**A bad photo: the AI asks the customer** (`fincrime/photo_request.py`).
When the reader says the photo is blurred, has glare, is cut off, covered,
too dark or too small, or the file is not an ID, and the rules card would
send that finding to a person, the console writes to the customer instead:
what is wrong ("it is blurred and has glare on it, so we could not read the
date of birth for certain") and how to take a better photo. The words are
code's, from the reader's findings, so asking costs nothing. The case waits
on the customer: not screened, not sent to Didit, not on an analyst's list
(*Waiting on the customer* on Cases, AI QA and How it works). The new photo
comes from the case page (the demo stands in for the customer; the
blurred-photo and not-an-ID samples have a retake) or from the client's
system by `POST /api/v1/cases/<id>/photo`. The photo before is kept on the
case with its read and checks, and the new one is held to it (*Same person
as the photo before*). A person takes over, and the customer is not asked
again, when the reader sees signs of editing (a new reader field,
`altered`, and its own rule on the rules card), after the Nth bad photo
(Settings, 2 by default: the AI asks once), or when an analyst presses
*Take it over instead*. Settings has the switch.
**Reject by itself** (`fincrime/auto_reject.py`). An ID that cannot be
accepted is rejected without an analyst. Settings (*Reject by itself*)
chooses which findings reject; by default an expired document, printed
details that differ from the MRZ, and an image that is not a camera photo of
the document (a new reader field, `image_signs`: a screen capture, a printed
copy, a photo of a photo; its own rule, *Image checks*). Didit's decline
rejects too when ticked (off by default: Didit declines every drawn
sample). A finding on the image is judged before any new photo is asked
for, because asking a fraudster again only warns them. The others are
judged only on a photo good enough to trust: a blurred photo is asked for
again, never rejected. The case closes as *Rejected* (`closed.rejected`)
with its reasons and the customer's message: why, for an SOP reason ("it
expired on …"); for a fraud reason only that their identity could not be
verified. Nobody is screened. An analyst can *Reopen for a person*, and a
reopened case is not rejected again. Rejections are counted apart on AI QA,
How it works and Before and after. A twelfth sample, a screenshot of a
passport open in a photo viewer, shows the image check. Under the client's
process (above) a fraud finding is rejected here too and the escalation PIC
reviews it after (with `fraud_action: escalate`, the PIC decides first); an
expired document or a holder under age is rejected by itself, the customer
told why.
**Before and after** (`/before-after`, `fincrime/before_after.py`). Stage by
stage (intake, the document, screening, after screening, the knowledge), the
client's process today, in our own words, beside what the console adds, each
marked done for the person, faster for the person, new, or kept as it was,
with where to see it at work and how often it happened on the console's
cases; a step Settings has off says so. It replaced *Today vs our tool*,
whose old address now opens it.
**The last knowledge out of code** (`fincrime/customer_words.py`; the
entries `customer-messages`, `fraud-signs`, `risk-methodology`,
`across-applications`, `company-any`). What customers are told is a context
entry of its own kind (*Customer messages*): each message under its heading
with the words the console fills in between braces, and the lists of photo
problems, tips and rejection reasons; a country may have its own entry (its
customers' language), and a heading left out keeps the console's wording.
Which rejections tell the customer no reason is the fraud entry's
`fraud_findings`; the words that make a watchlist record a sanctions, PEP or
adverse-media one are the risk methodology's `sanctions_words`, `pep_words`
and `adverse_media_words` (a vendor names its lists its own way); the
shortest number compared across applications is that entry's `min_number`;
the company statuses that cannot be onboarded are a company entry's
`bad_status`. Day one they say what the code said. Every new-photo request
and rejection cites the entries that worded and decided it. The company
reader's instructions are on Settings beside the ID reader's. A demo script
is in `docs/DEMO_SCRIPT.md`.
**The SOP in three parts** (Screening SOP, `fincrime/sop_parts.py`). A ·
Data rules: every rule an ID is checked against, what each finding does
(the rules card), who checks it and what it costs; the context layer's
rules by document type; the ID vendor's. B · Process steps: the order a
case goes through, who does each step, and what happens when one does not
pass. A and B are written from Settings and the context layer each time the
page is drawn. C · Deciding a hit: the SOP text the AI follows, versioned
and edited by the QC lead as before. The case's SOP checklist has a Cost
column too: free (code), in the AI read, or paid (Didit).
**Rules, not code.** The code only measures (is the ID expired, do the MRZ
check digits add up, what the AI answered); what each finding does is a rule
on Settings (*Rules: what each finding does*): for each of the ID
check findings (`id_scan.RULES`, the context layer's among them) whether it fails the check, sends the case
to an analyst, is a note only, or is switched off (*Off: not checked*: the
check does not run, the case's checklist says Not run, How it works lists it;
the identity-document and the name, date of birth and number checks are
always on, since without them nobody can be screened); for each of the AI's four answers which
hit outcome it suggests (auto-verify clears only a suggested false
positive); and, on the auto-verify card, whether Didit must approve the
document and which fields its read must agree on (name, date of birth,
document number). Today's behaviour is the default; a change applies to IDs
read and hits decided from then on. The case list has *Needs an analyst*, *Auto-verified* and *Closed
by an analyst*; the case and the name-screening page say what the rule
cleared and why; Model evaluation counts the rule's clears apart and does
not score them (no analyst gave them an answer).
Saving a new SOP version (the QC lead) sends every open case's unconfirmed
hits to the model again under it. Settings (the QC lead) holds the models,
the examples per hit, the stand-in's name-score floor and the hits kept, the
age under which the ID check warns (0: none), the name scores of an Exact,
Strong and Medium stand-in hit, the reasons and risk levels an analyst picks
from for a hit's outcome, the AI models (the gateway ID, name, provider and
price of each, and whether it may read the ID and decide hits; a model is
added or removed there), how often and how long a call waits on a busy
gateway, how many hits the AI decides at once, the instructions the reading
model is given (empty: the default in `id_scan.SYSTEM`), the team who sign
in (name, email, roles L1 / L2 / EDD / QC; at least one QC lead), the
sign-in password (kept as a hash; until one is set, the demo password), and
the World-Check One account; the secret is never shown back. Download gives
a case as JSON; Delete removes it and its image (real IDs: `uploads/scans/`,
gitignored).

**Model evaluation** (`/model-evaluation`, Insights; `fincrime/upload_eval.py`).
The Screening cases flow's two models, measured on the IDs uploaded in the
console as they are read and decided: no sample data and no separate run;
the page is built from the cases each time. An upload has no answer key, so
the reading model is measured by what the code's checks find on its reads
(MRZ check digits adding up, printed fields agreeing with the zone, photos
it called spoiled, fields it was unsure of, seconds and cost a read), and
the deciding model against the analysts: each alert outcome given after the
AI's suggestion is the answer it is scored on (agreement, the hits it
suggested clearing that the analyst did not clear, a confusion matrix of
the analyst's outcome against its suggestion, seconds and cost a hit), and
the agreement under each SOP version. The models marked *in use* are
Settings'; choosing another reader on the upload form, or another decider
on Settings, adds its row. The client's 1,000 records are used only as the
stand-in World-Check. (`fincrime/decision_model.py` builds the decider's
instructions; its own evaluation of the old case facts, and
`fincrime/benchmark.py`'s of the old four-document read, still run from the
command line and are not shown.)

The console's names and colours are client-neutral: the two onboarding
lines are **Individuals** and **Businesses**, customer tiers are Tier 1–4,
the top tabs are Monitoring / Reports / Administration and the accent is a
petrol teal. Internally the tenants keep their old keys (`ttlive`, `ttshop`)
because behaviour hangs on them; `vocab.TENANTS` holds every label, and
records stored under the old names are relabelled on load
(`loader.relabel`, `vocab.RELABEL`).

Built the same way as the ChargeShield demo: one Flask `app.py`, Jinja
templates, a single stylesheet, a SQLite state store, no JS framework.

All people, companies, documents and screening records are fictional. The
identity documents are drawn as SVGs from the seed data and carry a
"SPECIMEN" watermark, except images an analyst uploads (above). Vendor
names appear as text labels only.

Links that open the World-Check console, from the in-house CMS case, its
Alert Outcome dialog and the Audit Log, open it in a new tab marked with a
small arrow-box icon, so the screening case stays where the analyst left it.
Every other link stays in the same tab.

## Run

```
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

Open http://127.0.0.1:8010 — sign in with any analyst profile and the demo
password shown on the card (`1234`). Always run through the project `.venv`:
the Anaconda Python on this machine has a broken `_sqlite3` and the plain
Python 3.13 has no Flask.

The startup line names the console's case book. Set `CONSOLE_CASES=file`
(in the environment or `.env`) for the reconciliation log's 1,000 cases, or
`CONSOLE_CASES=demo` for the scripted scenarios, instead of ID screening;
switching between those two clears the console's stored state (the screening
book has a database of its own).

## Deploy — a link anyone can open

**Permanent, free (Render).** Push the repo to GitHub, then in Render choose
*New → Blueprint*, connect the repo and create: `render.yaml` sets it up
(one gunicorn worker, debug off, a generated secret key). The free plan
sleeps after 15 minutes idle, so the first visit after a pause takes about
a minute, and its disk is wiped on every deploy or restart, which only
brings the seeded case book back. `Procfile` covers Railway and similar
hosts the same way. Keep the repository private: the demo copies the
client's internal screens.

**Right now, from this laptop.** Run a production copy (debug off, its own
state file) and open a Cloudflare quick tunnel to it. No account needed;
the link lives while both commands run, and changes on every restart.

```
set DEBUG=0 & set SECRET_KEY=<any long random string> & set FCC_STATE_DB=%TEMP%\fcc_public.db
.venv\Scripts\python.exe -m waitress --listen=127.0.0.1:8020 --threads=8 app:app
cloudflared tunnel --url http://127.0.0.1:8020
```

Either way the sign-in card shows the demo password. Set
`STRAIVE_DEMO_PASSWORD` (see `.env.example`) to hide it behind a password of
your own.

**Model assessment (a real model).** Set `LLM_FOUNDRY_KEY` (and, if
needed, `LLM_FOUNDRY_URL` and `LLM_MODEL`; see `.env.example`) and every
screening case gains an **AI assessment** button: Claude, reached through
Straive's LLM Foundry gateway, reads the client record and the watchlist
record side by side and writes a verdict, a confidence, its reasons and the
data it found missing on the ticked alerts (or every pending one), with an
audit row on each case. It is advisory: it resolves nothing, never runs at
intake, and the AI Screening page shows its status and a switch. On Render
the blueprint asks for the key; leave it blank to run without the feature.
The case data is fictional, so nothing sensitive leaves the demo, unless an
analyst uploads real document images (see **Real document images**).

## Tests

```
.venv\Scripts\python.exe -W error::ResourceWarning -m unittest -v
```

191 tests: `tests/test_upload.py` (the sample, an upload through intake, the
agent started, duplicates and a wrong file refused, uploads surviving a
restart), `tests/test_documents.py` (real document images on a case, all
made by Pillow in memory: the slot replaced, the photo turned upright and
its EXIF gone, served only to the case's tenant, read by the agent in
place of the drawing, a resubmission back in Data Confirming, bad files and
closed or held cases refused, kept through a restart, removed by the
reset; a CSV without the document columns waiting for its images, a CSV with a ZIP of them, the ZIP's checks), `tests/test_ocr.py` (the MRZ parser on the ICAO 9303 specimen, readings pooled, the agent's OCR check agreeing, differing, look-alike, unreadable or required, no Tesseract, and one real Tesseract read of a drawn passport, skipped without it; OCR as Scan ID's reader: the fields from the zone, an unsure field where a check digit fails, no field without a zone), `tests/test_sop.py` (the SOP rules: the shipped values read as before, only the team lead changes one, kept through a restart and undone by the reset, the checks and the SLA following a change at once, and a case waiting for a new proof of address verified by a longer limit), `tests/test_architecture.py` (the old document benchmark's scoring: the right read scores full marks, a misread and a missed spoiled photo cost marks, cost at list price), `tests/test_id_scan.py` (Scan ID: a good passport passes, an expired one, a misread number and a minor are caught, a miscounted MRZ filler run counted out, no OCR engine run beside the model, a document that is not an ID; the upload, result, image, JSON and delete pages with the model stood in for, a file that is not an image refused), `tests/test_screening.py` (screening an uploaded ID: the stand-in watchlist is the file's 1,000 records without the analysts' date notes, name scores across word order, diacritics, initials and middle names, the date of birth and country reported but never dropping a hit; the deciding model never shown the case behind the record hit, its answer kept to the four outcomes; SOP versions; confirming every hit closes the case; World-Check One's request signing and result mapping and a refusal said plainly; the screening book's empty start and menu, an upload to a closed case, no hit confirmed and closed, a new SOP version sending open hits to the model again, the settings keeping the secret out of the page and switching the search to World-Check One, the reset deleting the cases only, the Model evaluation and Architecture pages following the uploads and the analysts' outcomes, auto-verify and its rule, the intake API with its keys, Didit holding back a declined document, Azure reading with the AI model standing in, Read with AI or with OCR), `tests/test_services.py` (the Azure and Didit adapters: the requests they make, their answers read, their refusals said plainly), `tests/test_decision_model.py` (the decision model: the analysts' answers never shown to it, the fixed stratified split, examples from the training cases and never the case itself, the SOP's change note kept out of the prompt, the rules and the learned tree, the scoring and its confusion matrices), `tests/test_ai_agent.py` (the AI Agent with the model call stood
in for: the clean path to Verified, a held alert to Data Screening, every
reason a case goes to a person, an old proof of address asked for again and
what is never asked for, the record's slips corrected (the father's name, a
married surname on the form, an anglicised first name beside the
naturalisation certificate, a PO Box) and the RFIs (a second surname beside
the passport's among them), the bad ID photos and the suggested resubmit
reason, the filled-in Resubmit dialog, a redrawn case read again, a case
confirmed under older name or address rules, or asked for a certificate it
holds, decided again on its stored read, a postal code another document disputes, a gateway
error, a rate-limit or dropped-connection retry, the name rules, the worker
on an auto-verified case, Pause/Resume for the team lead),
`tests/test_console_book.py` (the console on the reconciliation
log: the book's shape, the rules at intake against what the file records,
the documents, Data Confirm on cleared, held, garbled-name, old-POA and
company cases, the paged lists, routing and search), `tests/test_filebook.py`
(the engine under the file book: the parsers, the name and address rules
on example rows from the log, the documents),
plus the console's 47 end-to-end tests on the Flask test client, run on the
scripted book: the golden path, resubmit,
escalate, segregation of duties, L2/EDD decisions, Skopenow, Businesses risk
recalculation, routing by skill and capacity, case on-demand, immediate
hand-offs, capacity overrides, trackers and CSV, the investigation-file ZIP,
the global audit log, QC sampling, Checker 2, role enforcement at EDD, POA
checks, fraud typology, World-Check links and the screening Details
button opening in a new tab, the document viewer's controls, the greyed Review button's reasons, refused
actions staying on the page with the error as a notification, the AI
screening rules (the rule book, what it did at intake, auto-verification on
Data Confirm, businesses keeping the human close, rule switches that persist),
the workflow labels across the screens, one outcome written to several
ticked alerts at once, the case list and screening queue filtered and paged
on the server, a routing run that passes over a full tier, a day/month-swapped
date of birth held for an analyst, and the model assessment (with the model
stood in for; the suite never calls the gateway).

## Analyst profiles

| Profile | Roles | Tenants | Skill book | Capacity |
|---|---|---|---|---|
| Amara Iyer | L1 | Individuals | latin, cyrillic | 6 |
| Jon Miranda | L1 | Individuals, Businesses | latin, arabic, KYB | 6 |
| Mario Kim | L1 + L2 | both | latin, KYB | 5 |
| Nisha Rao | L2 | both | latin, cyrillic, arabic, KYB | 4 |
| Ryan Lee | EDD (L3 / PIC) | both | all scripts, KYB | 3 |
| Leah Fernandez | QC / team lead | both | — (takes no cases) | 0 |

The header's analyst switcher jumps between profiles without signing out.
**Change Status** (moving a case by hand) is for L2 and QC; the moved case
still needs the stage's level to Review — Data Confirming is an L1 step —
and a greyed Review button says so in text beside it. Mario holds both L1
and L2.

## A demo script on the reconciliation log (the default book)

1. **Amara** → *Due Diligence*: 943 Individuals cases, 100 a page. The filters,
   the sort and the page run on the server and live in the URL; *Review
   workflow* = Human-in-the-loop leaves the 351 the rules could not clear.
2. *My Work* → **KYC-2026-3011** (Nguyen Ngoc Phuong). The header says
   *Auto-verified*: World-Check record WC-554473 lists a 1967 birth date
   against her 2001. Preview the passport, the CCCD and the CT07 residence
   confirmation: the file's printed names, MRZ line and addresses. The
   *Recorded Outcome* section at the foot shows what the file's analyst
   decided (False Positive - Cleared, M. Chen). Reserve → Review → OK → the
   case verifies itself, signed by System User.
3. **KYC-2026-3146**: the CRM captured the name garbled; the vendor read
   VŨ CÔNG KHÁNH off the MRZ. Correct the name in Data Confirm: the Change
   Log keeps the edit and the case verifies itself.
4. **KYC-2026-3012** (Upadhyay Ashish): an exact date of birth on an
   adverse-media record, so the rules hold it. Confirm → the screening case
   → World-Check record WC-675768 → resolve; the file recorded *True
   Positive - Application Rejected*.
5. **Jon**: **KYC-2026-3046**, a record listing the client's date with day
   and month swapped, is held (the file recorded 14 of its 22 such cases as
   true matches). **KYC-2026-3037**: the proof of address is 223 days old,
   so Data Confirm refuses it and Resubmit POA is the move. Tenant Businesses →
   **KYC-2026-3029** Ramasamy Agro Exports Pvt Ltd: the certificate of
   incorporation and the UBO's passport; a business goes through Checker 1
   and Checker 2.
6. **Mario**: **KYC-2026-3118** is a flat scan the vendor declined (Resubmit
   ID); **KYC-2026-3040**'s passport fails its MRZ check digit (escalate as a
   fraud ID); **KYC-2026-3043** lists a year of birth only and is held.
7. *AI Agent*: a few minutes after the server starts, **KYC-2026-3011** is
   Verified by itself; its page shows the AI Agent card with every check
   passed. A bad photo of the passport stays in Data Confirming with the
   reasons and a suggested Resubmit ID reason: **KYC-2026-3088** has a phone
   lying on it, **KYC-2026-3027** is cracked and worn, **KYC-2026-3832** is
   shot at an angle, **KYC-2026-3217** is cut off, **KYC-2026-3198** is
   blurred. *AI Screening* shows the agent's
   progress; *Due Diligence* → filter *AI Agent* shows what it handled.
8. *AI Screening* → *Against the reconciliation log*: 592 cleared by the
   rules, 592 recorded as false positives; the 351 left for analysts hold
   every true match.
9. **Nisha** → *Routing*: 935 unassigned, the 100 most urgent with the
   router's pick; **Route selected now** fills the free slots and stops.
10. **Reset demo** reloads the file book.

The document images are drawn from the file's data (it carries none); the
capture defects on about 9% of cases are planted, and the case page says
so. They are synthetic drawings of the kinds of failure real
uploads show; no real customer's document is in the repository.

## A demo script on the scripted book (`CONSOLE_CASES=demo`)

0. The case list's filter panel folds behind the arrow at its top right and
   stays folded through live refreshes; the buttons row keeps working and a
   folded panel says how many filters are active.
1. **Amara** → *Operations Hub › My Work* → **Get next case**: the router picks
   the most urgent case her skill book allows and opens it, reserved. The
   header shows the routing chip and the reason.
2. Open **Dmitri Volkov** (Russian passport, Russian proof of address) →
   *Review*: the Data Confirm modal shows the POA checks; two fail, OK stays
   off, **Escalate** preselects the sanctioned-country reason. Escalate with
   a fraud typology → the case is handed to L2 at once; the flash names who.
   The document panel here, and the **Preview** dialog on the case page,
   zoom with the mouse wheel, pan by drag, and have zoom, fit and rotate
   buttons.
3. Open **Michael James Taylor** for the auto-verified workflow: the header
   already says *Auto-verified* — the AI screening rules cleared his two
   namesakes at intake (a 23-year date-of-birth gap, a female record) and
   the screening case closed itself. Reserve → confirm the three fields →
   the case is Verified with no analyst step, signed by System User, the
   export attached. Then open **Daniel Mercer** for the human-in-the-loop
   golden path: six of seven records cleared by the rules, one record with
   no listed date of birth left for Amara → Reserve → confirm → screening
   case → World-Check resolve + export → alert and case outcome → EDD
   Review → Verified.
4. **Nisha** → *My Work* shows the hand-off; *Pipeline* shows the L2 column
   and the hand-off feed with lag 0 s against the bot-era history.
5. **Jon**, tenant Businesses → a business in Data Screening → Recalculate Risk
   Rating → EDD Review "No match - Approve" → the business waits for
   **Checker 2**; Jon cannot sign it off. **Nisha** → L2 / EDD Queue → the
   Checker 2 row → Review → Approve → Verified.
6. *Trackers*: the Productivity / Time, Fraud and EDD / Businesses Escalation
   trackers, filled by the system, with CSV. Open an escalated case's
   **Investigation File** and download the ZIP.
7. **Leah** → *QC Sampling* → fail one sampled case with a reason → the
   closing analyst's My Work shows the feedback to acknowledge. *Routing*:
   lower an L2's capacity to 1, escalate another case, watch it wait for
   capacity, raise it, **Route selected now**. *AI Screening*: switch the
   nationality rule on, then confirm Mercer's data as Amara — the seventh
   record clears and the case auto-verifies; the change sits in the history.
8. *Analytics*: tier pipeline, backlog ageing, shift progress, hand-off lag,
   quality scorecard, auto-verified vs human-in-the-loop, rules fired.
   *Audit Log*: one stream across every record; the rules sign their own.
9. **Reset demo** in the header brings the seeded case book back.

## Layout

| Path | What lives there |
|---|---|
| `app.py` | Flask app: sign-in, tenant switch, thin routes, state glue, the Operations Hub routes |
| `fincrime/data/` | vocabularies, seed builders, the 19 scenarios, the reconciliation-log book (`recon_book.py`), loader, SQLite state store |
| `fincrime/engines/` | KYC workflow state machine, AI screening rules, routing (skill book, capacity, hand-offs), work log, name-screening, World-Check logic, SLA, segregation, QC sampling, investigation file, PDF export |
| `fincrime/documents/` | synthetic ID / proof-of-address SVG cards |
| `fincrime/analytics/` | view-model builders: case list, queues, My Work, pipeline, trackers, audit log, routing console, AI screening, dashboard |
| `fincrime/adapters/` | mock IDV vendor, in-house CMS and Skopenow |
| `templates/` | flat Jinja templates; `_name.html` are partials/macros |
| `static/css/style.css` | the one stylesheet (light console + dark `body.wc-theme`) |
| `tests/` | end-to-end flow tests on the Flask test client |

## How the hub maps to the SOP

| SOP | Where |
|---|---|
| §2.1 QC sampling, scorecards, coaching | QC Sampling page, scorecard on Analytics, feedback on My Work |
| §3.1 SLAs 48 h / 14 d | SLA chips, breach KPIs, pipeline flags |
| §4.1.2 Data Confirming, POA checks, resubmit reasons | Data Confirm modal |
| §4.1.3 screening, WC export, Skopenow, escalation, fraud typology, EDD tracker, investigation folder | screening case, World-Check console, EDD Review, Escalate dialog, Trackers, Investigation File |
| §5.1 current automation: rule-based disposition of screening hits; the auto-verified and human-in-the-loop workflows | AI screening rules at intake and at the re-screen, auto-verification on Data Confirm, AI Screening page, workflow badge and filter |
| §4.2 Businesses Checker 1 / Checker 2, risk rating, Pending EDD | Agency panel, EDD Review, Checker 2 sign-off, L2 / EDD queue |
| §5.2.1 automated routing, no spreadsheets | routing engine on every hand-off, Routing console, Trackers |
| §5.2.2 dynamic capacity, case on-demand | My Work (Get next case / Request cases), capacity per analyst |
| §5.2.3 L1 → L2 → L3, real-time pipeline, no hand-off lag | Pipeline page, hand-off feed, lag metric |
| §5.2.4 live dashboards, audit logs | Analytics, Audit Log, live refresh on every page |

The state store keeps every action across restarts; a change to the seed's
shape bumps `SEED_VERSION` and clears it. Uploads are never stored — only
the file name is echoed into the audit trail.
