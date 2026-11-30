"""Today vs our tool: the team's process now, as the review meeting
described it, step by step beside what the console does, who does it, and
what it costs. The "today" column is that description, as a default: the
QC lead corrects it on the page where the client's process differs
(Settings' "today", {step: words}); the "with the tool" column, the person
and the cost come from Settings, so they say what the console does now.
"""
from fincrime import across, auto_reject, escalation, outbound, photo_request

TODAY = {
    "receive": "The customer uploads the ID in the client's app; a case opens in the case system.",
    "read": "OCR reads the text. On a poor photo it misses fields, and does not say why.",
    "photo": "A blurred or cut-off photo, or the wrong document, goes to a manual-review queue; an analyst looks at it and "
             "emails the customer for a new one.",
    "rules": "Rule-based checks in the current system: format, expiry, age.",
    "fraud": "A paid vendor check where there is one; otherwise an analyst's eye.",
    "across": "Each ID is checked on its own: a document number already used by another customer is caught only if someone "
              "remembers it.",
    "reject": "An analyst spots an invalid or fake ID and rejects it by hand.",
    "screen": "The name is screened on World-Check; every hit goes to an analyst.",
    "decide": "An analyst reads every hit and decides it alone, from the SOP and experience.",
    "close": "An analyst closes every case, the clear ones too.",
    "tell": "The decision is taken in the portal; how it reaches the other systems (the account, the case manager) was an open "
            "question in the review.",
    "kyb": "Not described in the review: a business's registry extract is read by hand, and each owner asked for an ID apart.",
    "learn": "What the analysts learn stays with them.",
}


def _money(x):
    return f"${float(x or 0):.2f}"


def today(settings):
    """{step: words}: the Today column, the QC lead's corrections over TODAY."""
    said = (settings or {}).get("today") or {}
    return {k: (said.get(k) or "").strip() or words for k, words in TODAY.items()}


def edit(settings, form, actor, at):
    """The QC lead's Today column from the form (today_<step>): a step left
    empty, or as the default, keeps the default. Returns the steps changed."""
    said = {}
    for k, words in TODAY.items():
        text = " ".join((form.get(f"today_{k}") or "").split())[:600]
        if text and text != words:
            said[k] = text
    changed = sorted(set(said.items()) ^ set(((settings.get("today") or {})).items()))
    settings["today"] = said
    settings["today_by"] = {"by": actor, "at": at} if said else None
    return sorted({k for k, _ in changed})


def rows(settings, reader, decider, source, sop_version, didit_on, read_cost):
    """[{key, step, today, tool, who, cost, new, edited}]: new is True where
    the tool takes a person's work off them; edited where the Today column is
    the QC lead's words."""
    s, most = settings, photo_request.most(settings)
    dd = s.get("didit") or {}
    bar, qc = s.get("auto_min_confidence", 90), s.get("auto_qc_pct", 0)
    read = f"about {read_cost} a read" if read_cost else "a few cents a read"
    seen, _what = across.rule()
    out = [
        ("receive", "Receive the ID", "The same upload, or the client's system sends it by the intake API.", "The customer / the client's system",
         "Free", False),
        ("read", "Read the ID", f"The AI ({reader}) reads every field, the MRZ and what spoils the photo, in JSON; code post-processes the "
         "JSON and holds the AI's values to its own.", "The AI, checked by code", read, True),
        ("photo", "A blurred or wrong photo", (f"The AI writes to the customer what is wrong (blurred, glare over the date of birth …) and how "
         f"to take a better photo, and reads the new one. A person only when the ID looks edited, or after the {photo_request.nth(most)} bad photo.")
         if s.get("photo_request", True) else "Switched off on Settings: an analyst looks, as today.",
         "The AI" if s.get("photo_request", True) else "An analyst", "Free to ask; one more read for the new photo", s.get("photo_request", True)),
        ("rules", "Data rules", f"The same kind of rules, in code: MRZ check digits, printed details against the MRZ, expiry, age under "
         f"{s.get('min_age', 18)}, number format and validity by document type (the context layer). The QC lead sets what each finding "
         "does on Settings.", "Code", "Free", False),
        ("fraud", "Is the document genuine?", "Free: code catches data that does not add up (a wrong check digit, a number in the wrong format, "
         "dates that do not fit), and the AI flags signs of editing. Proving the document genuine needs a paid vendor: "
         + (f"Didit, on ({_money(dd.get('price_per_call'))} a check)." if didit_on else "Didit, connected but off on Settings."),
         "Code and the AI (free); Didit (paid)", f"Free + {_money(dd.get('price_per_call'))} with Didit", False),
        ("across", "One document, two people", (f"Every new ID is compared with the other applications, as the context layer's "
         f"\u201c{seen['title']}\u201d entry asks: the same document number in another person's name sends both to an analyst, and the "
         "case names the other one. Not rejected by itself, and the customer is not tipped off"
         + ("; under the client's process it goes to the escalation PIC as a suspected fake." if escalation.escalates_fraud() else ".")) if seen
         else "No context entry asks for it: each ID is checked on its own, as today.",
         "Code, under the context layer" if seen else "Nobody", "Free", bool(seen)),
        ("reject", "Reject an ID that cannot be accepted", ("Rejected by itself on what its document's context entry says (a passport: "
         "expired, printed details that differ from the MRZ, a screen capture or a copy; an Aadhaar card has no expiry to reject on), "
         "citing the entry and its version; the customer is told why (for fraud, only that their identity could not be verified), "
         "and an analyst can reopen it."
         + (" A fake goes to the escalation PIC instead, as the client's process says (Escalation, EDD and service levels)."
            if escalation.escalates_fraud() else "")) if auto_reject.everywhere(s)
         else "Switched off on Settings: an analyst rejects it, as today.", "The context layer, applied by the AI screening rule"
         if auto_reject.everywhere(s) else "An analyst", "Free", bool(auto_reject.everywhere(s))),
        ("screen", "Screen the name", f"{source}. The search only finds candidates.", "The watchlist search (it does not decide)",
         f"{_money(dd.get('aml_price'))} a screening (Didit AML)" if "Didit" in source else "The screening licence (free in the demo)"
         if "stand-in" in source.lower() else "The screening licence", False),
        ("decide", "Decide each hit", f"The AI ({decider}) suggests an outcome on every hit under the SOP ({sop_version}) and the context "
         "layer, with a confidence and its reasons; the analyst decides with the suggestion beside the hit.", "The AI suggests, an analyst decides",
         "A few cents a hit", True),
        ("close", "Close the case", (f"A safe case closes by itself: every check passed, and no hit, or every hit cleared at {bar}% or more. "
         f"{qc}% of those still go to an analyst as a spot check.") if s.get("auto_verify") else "Auto-verify is off on Settings: an analyst, as today.",
         "The AI screening rule; an analyst for the rest" if s.get("auto_verify") else "An analyst", "Free", bool(s.get("auto_verify"))),
        ("tell", "Tell the other systems", ("Each decision is posted, signed, to the client's systems (now to "
         f"{outbound.host((s.get('webhook') or {}).get('url'))}): the account opens or is blocked without anyone keying it in, and the "
         "case keeps whether it arrived.") if outbound.configured(s.get("webhook")) else ("Ready, off: an address on Settings turns it "
         "on. Until then the client's system reads the case back by the intake API."), "Code (a signed webhook)", "Free",
         outbound.configured(s.get("webhook"))),
        ("kyb", "A business (KYB)", "The AI reads the company's register extract under the context layer's company entries; code checks "
         "the number and the status; each owner over 25% is screened by name and sends an ID, which goes through the same steps; an "
         "analyst approves.", "The AI and code; an analyst decides", read + " for the extract, and one per owner's ID", True),
        ("learn", "Learn", "When an analyst decides otherwise than the AI, reports a fake ID or a field the AI read wrong, the QC lead "
         "approves it as a lesson in the context layer, and the AI reads it on the next case.", "Analysts, approved by the QC lead", "Free", True),
    ]
    now, said = today(s), s.get("today") or {}
    return [{"key": k, "step": step, "today": now[k], "tool": tool, "who": who, "cost": cost, "new": new, "edited": bool(said.get(k)),
             "default": TODAY[k]} for k, step, tool, who, cost, new in out]
