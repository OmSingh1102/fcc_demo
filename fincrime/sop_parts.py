"""The screening SOP in three parts, for the Screening SOP page:

  A. Data rules: what every ID is checked against, by code (and the
     reader's own judgements), with what each finding does (Settings' rules
     card) and what it costs; the rules each document type adds (the context
     layer); and the genuine-document check by the ID vendor.
  B. Process steps: the order a case goes through, who does each step, and
     what happens when a step does not pass.
  C. Deciding a hit: the SOP text the AI follows (id_screening's versions,
     edited on the page by the QC lead), unchanged here.

A and B are written from Settings and the context layer each time the page
is drawn, so they always say what the console does now; nothing in them is
a second copy to keep in step.
"""
from fincrime import auto_reject, context as ctx, escalation, photo_request, poa
from fincrime.documents import id_scan

# What code (or the reader) measures for each rule of id_scan.RULES, in words.
MEASURES = {
    "not_id": "The reader says what kind of document it is; a bill, a selfie or a letter is not an ID.",
    "photo_not_judged": "A reader that returns text only (OCR, Azure) cannot say whether the photo is covered or blurred.",
    "photo_unreadable": "The reader cannot read the main fields: the photo is blurred, dark, cut off or covered.",
    "photo_problem": "The fields are read, but the photo is blurred, has glare, or is cut off or covered.",
    "altered": "The reader sees something changed or hidden on purpose: a sticker over a field, a pasted portrait, digits in another font.",
    "image_signs": "The reader sees the image is not a camera photo of the document: a screen capture, a printed copy, a photo of a photo.",
    "fields_missing": "The name, date of birth and document number must all be read: nobody can be screened without them.",
    "uncertain": "A field the reader could not make out for certain (a character under glare).",
    "expired": "The expiry date is before today.",
    "expiry_unreadable": "An expiry date is printed, but not one code can read as a date.",
    "under_age": "The holder's age on today's date is under the age limit.",
    "mrz_digits": "The machine-readable zone's five check digits are worked out again (ICAO 9303): a misread character, or a forged zone.",
    "mrz_differs": "The printed name, number, dates and nationality are held to the machine-readable zone.",
    "context": "The document's number format, check digit and years of validity, from its entry in the context layer (below).",
    "ai_review": "The reader's own judgement: is the document complete and consistent for its type and country?",
}
PHOTO_RULES = ("not_id", "photo_unreadable", "photo_problem")


def _money(x):
    return f"${float(x or 0):.2f}"


def _severity(settings):
    rules = dict(id_scan.CHECK_RULES, **{k: v for k, v in (settings.get("check_rules") or {}).items() if k in id_scan.CHECK_RULES})
    rules.update({k: id_scan.CHECK_RULES[k] for k in id_scan.ALWAYS_ON if rules[k] == id_scan.OFF})
    return rules


def data_rules(settings, didit_on):
    """Part A: {"id": rows, "documents": rows, "vendor": rows}. Each row:
    {rule, measures, effect, severity, by, cost, then}."""
    rules, words = _severity(settings), dict(id_scan.SEVERITIES)
    asks = settings.get("photo_request", True)
    general = auto_reject.chosen(settings)
    entries = auto_reject.by_entry() if settings.get("auto_reject", True) else []
    rows = []
    for key, label, _default in id_scan.RULES:
        state = rules[key]
        then = ""
        n = sum(1 for _e, keys in entries if key in keys)
        if (n or key in general) and state != id_scan.OFF:
            then = ("Rejects by itself for " + (f"the {n} document type{'s' if n != 1 else ''} whose context entry says" if n else "")
                    + (" and " if n and key in general else "") + ("a type with no entry (Settings' general rule)" if key in general else "")
                    + (": judged on the image, before any new photo is asked for" if key in auto_reject.IMAGE else
                       ": on a photo good enough to trust"))
        elif key in PHOTO_RULES and asks and state in ("fail", "warn"):
            then = "The AI asks the customer for a new photo first (a person after the " + photo_request.nth(photo_request.most(settings)) + " bad one)"
        elif key in auto_reject.IMAGE and state in ("fail", "warn"):
            then = "A person, never another request for a photo"
        rows.append({"key": key, "rule": label, "measures": MEASURES.get(key, ""), "severity": state,
                     "effect": words.get(state, state) + (" (always on)" if key in id_scan.ALWAYS_ON else ""),
                     "by": "The AI, in its read" if key in id_scan.AI_RULES or key in ("not_id", "photo_unreadable", "photo_problem", "uncertain")
                     else "Code", "cost": "In the AI read" if key in id_scan.AI_RULES else "Free", "then": then})
    docs = []
    for e in ctx.entries("document"):
        if not (e["number_format"] or e["valid_years"] or e["number_check"] or e.get("rejects_on") is not None):
            continue
        docs.append({"id": e["id"], "title": e["title"], "countries": ", ".join(e["countries"]), "documents": ", ".join(e["documents"]),
                     "number": e["number_note"] or (f"pattern {e['number_format']}" if e["number_format"] else "-"),
                     "check": e["number_check"] or "-", "valid": ctx._years_text(e["valid_years"]) if e["valid_years"] else "-",
                     "rejects": ("Settings' general rule" if e.get("rejects_on") is None else
                                 ", ".join(auto_reject.RULE_LABEL[k].split(":")[0] for k in e["rejects_on"]) or "nothing"),
                     "tips": e.get("photo_tips", "")})
    dd = settings.get("didit") or {}
    vendor = [{"rule": "Genuine document (ID vendor: Didit)", "measures": "A screen capture, a printed copy, a replaced portrait, a template "
               "that is not the country's: what only a document-forensics service can tell.",
               "effect": ("On: the case closes by itself only when Didit approves this very document" if settings.get("auto_needs_idv", True)
                          else "On: shown on the case, but a case can close without it") if didit_on else "Off on Settings: not checked",
               "by": "Didit, by its API", "cost": f"Paid: {_money(dd.get('price_per_call'))} a check"},
              {"rule": "Didit read the same details as the ID", "measures": "Didit's own read of the document must agree with the AI's on "
               + (", ".join(settings.get("idv_must_agree") or []).lower() or "nothing (none ticked)") + ".",
               "effect": "Fail: Didit's approval does not count" if didit_on else "Off with Didit", "by": "Code, on both reads", "cost": "Free"}]
    return {"id": rows, "documents": docs, "vendor": vendor, "age": settings.get("min_age", 18)}


def process(settings, reader, decider, source, sop_version, didit_on):
    """Part B: the steps a case goes through, in order: {n, step, does, who,
    otherwise}."""
    s, most = settings, photo_request.most(settings)
    bar, qc = s.get("auto_min_confidence", 90), s.get("auto_qc_pct", 0)
    flow, where = escalation.rules(), poa.rules()          # the client's process and proof of address (context entries)
    who = lambda key: escalation._levels_words(flow[key])  # who does a step, as the entry says
    lists = [x.strip() for x in str(s.get("auto_person_lists", "")).split(",") if x.strip()]
    steps = [
        ("Receive the ID", "An upload on Cases, or the client's system by the intake API. The image is checked, turned upright, "
         "resized, and its EXIF and GPS data removed.", "The customer, or the client's system",
         "An image that cannot be opened is refused, with the reason."),
        ("Read the ID", f"{reader} reads every field as printed, the machine-readable zone, what spoils the photo and any sign of "
         "editing, and answers in JSON; code then post-processes the JSON (dates in one format, the values code can work out "
         "worked out again).", "The AI, then code", "No read (no model, the gateway down): a person, and the case says why."),
        ("Is the photo good enough?", (f"When the photo is blurred, has glare, is cut off, covered, too dark or too small, or the file is not an "
         "ID, the AI writes to the customer what is wrong and how to take a better photo. The case waits on the customer, unscreened; "
         "the new photo starts again at Read the ID.") if s.get("photo_request", True)
         else "Switched off on Settings: a bad photo goes to an analyst, as its rule in Part A says.",
         "The AI (the words are code's)" if s.get("photo_request", True) else "An analyst",
         f"Signs of editing, the {photo_request.nth(most)} bad photo, or an analyst taking the case over: a person."),
        ("Check the data rules", f"Every rule of Part A on what was read: the machine-readable zone, expiry, the age limit ({s.get('min_age', 18)}), "
         "the fields an ID must have, and the rules of the document's type in the context layer.", "Code (and the AI's own review)",
         "A rule set to Fail: the case never closes by itself. Check: a person looks. Note: shown, the case goes on."),
        ("Reject what cannot be accepted", ("Each document's context entry says what rejects it (Part A, by document type); a type "
         "with no entry follows Settings' general rule (" + ", ".join(auto_reject.RULE_LABEL[k].split(":")[0].lower() for k in auto_reject.chosen(s))
         + "). A finding it rejects on closes the case as Rejected, citing the entry and its version; the customer is told why, or "
         "for fraud only that their identity could not be verified. One on the image itself is judged before any new photo is "
         "asked for.") if auto_reject.everywhere(s)
         else "Switched off on Settings: no case is rejected by itself.", "The context layer, applied by the AI screening rule" if auto_reject.everywhere(s) else "-",
         "An analyst can reopen a rejected case for a person."
         + (f" A fake (a fraud finding, Didit's decline, another person's document) is not rejected: it goes to the escalation PIC "
            f"({who('escalation_pic')}), with a suggested fraud typology, under {flow['_entry']['title']} ({flow['_entry']['version']}); the PIC confirms it "
            "(Rejected) or clears it (the case goes on)." if flow["fraud_action"] == "escalate" and flow["_entry"] else
            f" A fake the ID checks find (a fraud finding, Didit's decline) is rejected at once, the customer told only that their "
            f"identity could not be verified, and the escalation PIC ({who('escalation_pic')}) reviews the rejection after, under "
            f"{flow['_entry']['title']} ({flow['_entry']['version']}): confirms the fraud and its typology, or finds it is not fraud and "
            "reopens the case for a person (an analyst cannot reopen a rejected fake). Another person's document still goes to "
            "the PIC first."
            if flow["fraud_action"] == escalation.REVIEW_AFTER and flow["_entry"] else "")),
        ("Is the document genuine?", "Didit checks the document is a real one of its type, not a copy, a capture or an edit."
         if didit_on else "Didit's check is off on Settings: not checked (the free rules of Part A still catch data that does not add up).",
         "Didit (paid)" if didit_on else "-", "Didit does not approve this very document: the case does not close by itself."
         if didit_on and s.get("auto_needs_idv", True) else "-"),
        ("Proof of address", (f"The customer's proof of address is read by the AI and held by code to {where['_entry']['title']} "
         f"({where['_entry']['version']}): issued within {where['poa_max_months']} months, legible, in the ID's name, not issued in a "
         f"restricted country ({', '.join(where['restricted_countries']) or 'none listed'}). No case closes without one.")
         if where["poa_required"] and where["_entry"] else "Not required by the knowledge: no proof of address is asked for.",
         "The AI reads it; code decides" if where["poa_required"] else "-",
         "Too old, unreadable, in another name or from a restricted country: the customer is asked for another. An ID and a proof "
         "of address both from a restricted country, or signs of editing: the escalation PIC." if where["poa_required"] else "-"),
        ("Screen the name", f"The name, date of birth, sex and nationality are searched on {source}. The search only finds candidates: "
         "it never decides.", "The watchlist search", "The search fails: a person searches again."),
        ("Decide each hit", f"{decider} reads each hit under Part C (SOP {sop_version}), with the context layer's knowledge of the customer's "
         f"documents, names and addresses and {s.get('examples', 6)} similar resolved cases, and suggests: clear, true match, ask the customer, "
         "or escalate, with a confidence and its reasons.", "The AI", "The AI cannot answer (the gateway busy): the hit waits for an analyst."),
        ("Close the case", (f"A case closes by itself when every rule passed and {'no record matched, or ' if s.get('auto_no_hit') else ''}"
         f"every hit was cleared: the AI said false positive at {bar}% or more"
         + (", the record's date of birth differs from the ID's" if s.get("auto_dob_differs") else "")
         + (f", and it is not a {' or '.join(lists)} record" if lists else "") + f". {qc}% of those still go to an analyst (QC sample)."
         + (" Never before the proof of address is accepted." if where["poa_required"] else ""))
         if s.get("auto_verify") else "Auto-verify is off on Settings: an analyst closes every case.",
         "The AI screening rule, or an analyst", "Everything else: an analyst gives each hit its outcome, with the AI's suggestion beside it."),
        ("SKOPENOW and EDD", (f"A possible or true match does not close at L1 ({flow['_entry']['title']}, {flow['_entry']['version']}): "
         + (f"a US person first gets a SKOPENOW report, which {who('skopenow_by')} compares on "
            f"{', '.join(flow['skopenow_compare']).lower() or 'what the entry lists'} (cleared: Approved; inconclusive: EDD); "
            "anyone else goes straight to EDD. " if flow["us_person_check"]
            else "it goes to EDD. ")
         + f"The EDD PIC ({who('edd_pic')}) approves or rejects within {flow['sla_edd_days'] or '-'} days; a PEP is approved only by "
         f"{flow['pep_approver'] or 'the EDD PIC'}.") if flow["edd_on"] and flow["_entry"]
         else "Not in the knowledge: a confirmed hit closes the case at L1.", (f"L1; SKOPENOW: {who('skopenow_by')}; EDD: {who('edd_pic')}" if flow["edd_on"] else "-"),
         "A SAR/STR recommendation goes to the MLRO."),
        ("Service levels and QC", (f"{flow['sla_hours'] or '-'} hours from intake to confirm and screen; {flow['sla_edd_days'] or '-'} days "
         f"for EDD; each case shows its clock. {who('qc_by')} review {flow['qc_closed_pct']}% of the closed cases (Trackers & QC), "
         "and the trackers are filled from the cases.") if flow["_entry"] else "No clocks and no QC sample of closed cases in the knowledge.",
         f"Code, on the knowledge; {who('qc_by')}", "A breached clock shows in red on the case and in the list."),
        ("Learn from the case", "Where an analyst decides otherwise than the AI, or reports a fake ID, what they wrote goes to the QC lead "
         "as a lesson; approved, it joins the context layer the AI reads on the next case.", "The analyst, then the QC lead",
         "Dismissed: kept with the reason, not taught."),
    ]
    return [{"n": n, "step": a, "does": b, "who": c, "otherwise": d} for n, (a, b, c, d) in enumerate(steps, 1)]
