"""Before and after: the client's process as it runs today, stage by stage,
beside what this console adds to it, with where to see each one at work and,
where the console's own cases show it, how often it happened so far.

The "before" column is the client's process in our own words (no text of
theirs, no names of their internal tools). Where an addition can be switched
off on Settings, the row says when it is off, so the page says what the
console does now.
"""
from fincrime import escalation

KINDS = {"auto": ("Done for the person", "emerald"), "faster": ("Faster for the person", "blue"),
         "new": ("New", "violet"), "same": ("Kept as it was", "slate")}

# (key, area, before, after, kind, (endpoint, link words), stat key or None, Settings switch or None)
STAGES = [
    ("Intake", [
        ("receive", "A case arrives",
         "The ID comes through an OCR vendor; a bot allocates the case, the analyst assigns it to themselves in the case system "
         "and logs it in a productivity spreadsheet.",
         "The ID arrives by upload or by the intake API and the case opens by itself with its clock running; nobody assigns or "
         "logs it, and the trackers fill themselves from the cases.",
         "auto", ("scan_id", "Cases"), "ids", None),
        ("read", "Reading the ID",
         "OCR extracts the text; the analyst confirms the name, the date of birth and the nationality one by one, and a misread "
         "is fixed by hand each time it happens.",
         "The AI reads every field, the MRZ and what spoils the photo; code checks its values. The analyst confirms them in one "
         "Data Confirm window, and every correction goes to the QC lead as a lesson so the AI does not repeat it.",
         "faster", ("scan_id", "Cases · Data Confirm"), "corrections", None),
    ]),
    ("The document", [
        ("photo", "A poor photo",
         "The analyst picks a reason from a list and sends the case back for resubmission.",
         "The AI writes to the customer what is wrong (blurred, glare over the date of birth …) and how to take a better photo, "
         "in the knowledge's words, and reads the new one. The analyst can still resubmit from Data Confirm.",
         "auto", ("try_page", "Try it on the blurred sample"), "photos", "photo_request"),
        ("fake", "A fake or edited ID",
         "The analyst compares the document with a specimen library by eye, escalates it to the PIC and fills a fraud tracker.",
         "Code catches data that does not add up (check digits, number formats, dates); the AI flags signs of editing and screen "
         "captures; the ID vendor checks it is genuine. A suspected fake is rejected or goes to the PIC, as the client's process entry says, with a suggested fraud typology, and the "
         "fraud tracker fills itself.",
         "auto", ("screening_trackers", "Trackers & QC"), "escalated", None),
        ("across", "One document, two people",
         "Each ID is checked on its own: a document number already used by another customer is caught only if someone remembers it.",
         "Every new ID is compared with the other applications; the same number in another person's name sends both to a person, "
         "and the customer is not tipped off.",
         "new", ("context_page", "What the AI knows"), None, None),
        ("reject", "An ID that cannot be accepted",
         "The analyst spots an expired or invalid ID and rejects it by hand.",
         "Rejected by itself on what its document's entry in the knowledge says (expired, details that differ from the MRZ, a "
         "screen capture), citing the entry; the customer is told why, and an analyst can reopen it.",
         "auto", ("screening_sop", "Screening SOP · Part A"), "rejected", "auto_reject"),
        ("poa", "Proof of address",
         "The analyst checks by eye that the bill is under six months old, readable, in the right name and not from a restricted country.",
         "The AI reads the proof of address that comes with the application and code holds it to those rules; the restricted "
         "list is an entry the QC lead keeps.",
         "auto", ("screening_sop", "Screening SOP · Part B"), None, None),
        ("mask", "National ID numbers",
         "National ID numbers, Aadhaar among them, show in full on the images analysts open.",
         "The number is masked on the image as it arrives, as the knowledge asks, and kept only as a hash.",
         "new", ("context_page", "What the AI knows"), None, None),
    ]),
    ("Screening", [
        ("screen", "Screening the name",
         "The name is screened on World-Check or the in-house list; every hit goes to an analyst.",
         "The same screening (or the ID vendor's AML list); the search only finds candidates and never decides.",
         "same", ("screening_settings", "Settings"), None, None),
        ("decide", "Deciding each hit",
         "The analyst reads every hit, picks a rationale, writes the comment and sets the risk by hand.",
         "The AI suggests an outcome on every hit under the screening SOP and the knowledge, with its confidence and reasons, and "
         "writes the disposition in the client's set sentences; the analyst confirms it on the World-Check screen.",
         "faster", ("scan_id", "Cases · Review"), "hits_ai", None),
        ("rules", "The disposition rules",
         "One strong reason or two weak ones, the name tables by nationality and the year-of-birth rules live in a guidance "
         "document the analyst applies from memory.",
         "They are entries in the knowledge. Code holds the ones that must not slip (dates of birth, gender, a name that is all "
         "in the listed one), and a customer whose name is shorter than the listed one is asked for their full name.",
         "new", ("screening_sop", "Screening SOP · Part C"), None, None),
        ("inconclusive", "Reject: Inconclusive",
         "The analyst counts the hits from the listed countries and checks the customer has no US ID before closing it so.",
         "The rule is in the knowledge and is offered by itself when it holds, with the set sentence, to the levels it names.",
         "auto", ("screening_sop", "Screening SOP · Part C"), None, None),
    ]),
    ("After screening", [
        ("edd", "SKOPENOW and EDD",
         "The analyst requests the report, compares it by hand, makes a shared-drive folder, fills the EDD tracker, sets the "
         "pending reason and assigns the PIC.",
         "The case routes itself (a US person to SKOPENOW, anyone else to EDD); the comparison is a checklist on the case, the "
         "EDD tracker fills itself, and the case keeps everything: no folders.",
         "auto", ("screening_trackers", "Trackers & QC"), None, None),
        ("close", "Closing a clean case",
         "An analyst closes every case, the clear ones too.",
         "A clean case closes by itself (every check passed, no hit or every hit cleared, the proof of address accepted); a share "
         "still goes to the QC sample.",
         "auto", ("scan_id", "Cases"), "closed_alone", "auto_verify"),
        ("sla", "Deadlines",
         "48 hours and 14 days, watched in spreadsheets.",
         "Each case shows its own clock, and a breached one shows in red on the case and in the list.",
         "auto", ("scan_id", "Cases"), None, None),
        ("qc", "Quality control",
         "The team lead samples closed cases by hand from the spreadsheets.",
         "The QC sample of closed cases is drawn by itself and reviewed with error categories on Trackers & QC.",
         "auto", ("screening_trackers", "Trackers & QC"), "qc", None),
        ("kyb", "A business",
         "The analyst searches the state register by hand and attaches a screenshot.",
         "The AI reads the company document, its owners are screened, and the register search is on the case, its screenshot kept.",
         "faster", ("kyb_list", "Businesses"), None, None),
        ("payout", "Who is paid",
         "The analyst compares the payout name with the ID.",
         "The payout check takes the name from the client's system by API and holds it to the verified ID.",
         "auto", ("context_api_page", "Context API"), None, None),
    ]),
    ("The knowledge", [
        ("knowledge", "The rules",
         "SOPs and guidance in documents; each analyst applies them as they remember them.",
         "One knowledge layer: every rule an entry with versions, edited by the QC lead, cited on every decision, and asked by "
         "the client's own systems through the Context API.",
         "new", ("context_page", "What the AI knows"), None, None),
        ("learn", "Learning",
         "What an analyst learns stays with them.",
         "A correction, a different outcome or a reported fake becomes a lesson; once the QC lead approves it, the AI reads it on "
         "the next case.",
         "new", ("context_learning", "How it learns"), "lessons", None),
        ("audit", "The record",
         "The decision is spread over the case system, the spreadsheets and the shared drive.",
         "One record per case: who did what, when and why, and the knowledge version behind each decision, exportable as JSON.",
         "new", ("scan_id", "Cases"), None, None),
    ]),
]


def stats(scans, lessons):
    """{stat key: (number, words)}: how often each addition worked on the console's cases so far."""
    closed = [s for s in scans if s.get("status") == "closed"]
    hits = [h for s in scans for h in (s.get("screening") or {}).get("hits") or []]
    asked = sum(1 for s in scans if s.get("photo_request")) + sum(len(s.get("photos") or []) for s in scans)
    fixes = sum(len(dc.get("changes") or []) for s in scans for dc in s.get("data_confirms") or [])
    n = lambda k, one, many: (k, one if k == 1 else many)  # noqa: E731
    return {
        "ids": n(len(scans), "ID taken in", "IDs taken in"),
        "corrections": n(fixes, "field corrected at Data Confirm, a lesson", "fields corrected at Data Confirm, each a lesson"),
        "photos": n(asked, "new photo asked for", "new photos asked for"),
        "escalated": n(sum(1 for s in scans if s.get("escalation")), "case sent to the PIC", "cases sent to the PIC"),
        "rejected": n(sum(1 for s in closed if (s.get("closed") or {}).get("rejected")), "rejected by the knowledge", "rejected by the knowledge"),
        "hits_ai": n(sum(1 for h in hits if (h.get("ai") or {}).get("suggested")), "hit with the AI's suggestion", "hits with the AI's suggestion"),
        "closed_alone": n(sum(1 for s in closed if (s.get("closed") or {}).get("auto")), "closed with no person", "closed with no person"),
        "qc": n(len(escalation.qc_sample(scans)) + sum(1 for s in scans if s.get("qc_sample")), "drawn for QC", "drawn for QC"),
        "lessons": n(len(lessons), "lesson sent to the QC lead", "lessons sent to the QC lead"),
    }


def _reject_after(after):
    """The reject row as the client's process entry has it: who may reopen a
    rejected fake, and what its customer is told."""
    if escalation.rejects_first(None):
        return after.replace("; the customer is told why, and an analyst can reopen it.",
                             ". An expired or invalid ID: the customer is told why, and an analyst can reopen it. A fake: the customer "
                             "is told only that their identity could not be verified, and the escalation PIC reviews the rejection, "
                             "the only one who can reopen it.")
    if escalation.escalates_fraud(None):
        return after.replace(", details that differ from the MRZ, a screen capture)", ")") + " A fake goes to the escalation PIC instead."
    return after


def page(settings, scans, lessons, auto_reject_on):
    """[{stage, rows}] with each row's kind words, its count so far and whether Settings has it off."""
    numbers = stats(scans, lessons)
    switched = {"photo_request": bool(settings.get("photo_request", True)), "auto_verify": bool(settings.get("auto_verify")),
                "auto_reject": bool(auto_reject_on)}
    out = []
    for stage, rows in STAGES:
        out.append({"stage": stage, "rows": [
            {"key": key, "area": area, "before": before, "after": _reject_after(after) if key == "reject" else after,
             "kind": KINDS[kind][0], "tone": KINDS[kind][1],
             "see": see, "stat": numbers.get(stat) if stat else None, "off": bool(switch) and not switched[switch]}
            for key, area, before, after, kind, see, stat, switch in rows]})
    return out


def summary(sections):
    """{kind words: how many rows}, in KINDS' order: the page's headline."""
    counts = {}
    for sec in sections:
        for r in sec["rows"]:
            counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    return [(words, tone, counts[words]) for words, tone in KINDS.values() if counts.get(words)]
