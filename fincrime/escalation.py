"""The client's process after the checks, as its FinCrime SOP sets it: what
the console never decides alone, who decides it, and how long each step may
take. The rules are the context layer's (the rules entry "Escalation, EDD
and service levels"), cited on every step they start; without that entry the
console behaves as it did before (a fake rejected by itself, a confirmed hit
closing the case, no clocks, no QC of closed cases).

  fraud    A fake ID (the findings the fraud entry counts as fraud, Didit's
           decline when Settings rejects on it, or the document on another
           person's application) is escalated to the PIC, an L2 senior
           investigator, with a suggested fraud typology, instead of being
           rejected by the console (fraud_action: escalate). Nobody is
           screened and the customer is told nothing until the PIC decides:
           fraud confirmed closes the case as Rejected (the customer gets the
           message without the reason); not fraud lets the case go on.
           fraud_action: reject then review turns the order round for a
           fake the checks found on the ID (fincrime/auto_reject): the
           console rejects it at once, the customer told only that their
           identity could not be verified, and the PIC reviews the
           rejection after: fraud confirmed keeps it Rejected with the
           typology; not fraud reopens the case for a person. Another
           person's document and an edited proof of address still go to the
           PIC first: either application may be the genuine one.
  EDD      Once every hit has an outcome, a possible or true match (edd_on)
           does not close the case: a US person first gets a SKOPENOW report
           (us_person_check), recorded by L1 against the four things the SOP
           compares; cleared closes the case as Approved, inconclusive goes
           to EDD. Anyone else goes straight to EDD, where the EDD PIC (or
           L2) approves or rejects. A PEP is approved only by pep_approver
           (L2): an EDD investigator without it recommends, L2 approves.
  clocks   sla_hours from intake to confirm and screen (L1); sla_edd_days
           from the escalation to EDD's decision.
  QC       qc_closed_pct of the closed cases, each in or out for good (drawn
           from its case number), for the QC lead to review: correct, or an
           error with its category.
  trackers The SOP's four Google Sheets (FinCrime, Fraud, EDD, escalation)
           as rows built from the cases themselves: nobody types them.

Who does each step (escalation_pic, edd_pic, skopenow_by, qc_by, and payout_by
for fincrime/payout) and the
choices its form offers (fraud_typologies, typology_of, skopenow_compare,
qc_errors) are the same entry's: the levels and the examples below are the
client's as the entry gives them, not this module's.

Nothing here calls a model or the store: the app saves what these change.
"""
import hashlib

from fincrime import context as ctx, customer_words, decision_rules, photo_request
from fincrime.utils import dates

ACTOR = "AI screening rule"         # as id_screening.AUTO_ACTOR
# Who does each step and the choices its form offers are the entry's too: escalation_pic (who decides an escalation),
# edd_pic, skopenow_by, qc_by, payout_by (levels); fraud_typologies and typology_of (a finding's suggested typology),
# skopenow_compare (what a SKOPENOW report is compared on), qc_errors (what a QC error can be).
ROLE_KEYS = ("escalation_pic", "edd_pic", "skopenow_by", "qc_by", "payout_by")
LIST_KEYS = ("fraud_typologies", "typology_of", "skopenow_compare", "qc_errors")
KEYS = ("fraud_action", "edd_on", "us_person_check", "pep_approver", "sla_hours", "sla_edd_days", "qc_closed_pct") \
    + ROLE_KEYS + LIST_KEYS
# Without an entry nothing is escalated, sent to EDD or SKOPENOW, or drawn for QC: these only keep the forms whole.
DEFAULTS = {"fraud_action": "reject", "edd_on": [], "us_person_check": False, "pep_approver": "", "sla_hours": None,
            "sla_edd_days": None, "qc_closed_pct": 0, "escalation_pic": ["L2"], "edd_pic": ["L2"], "skopenow_by": ["L1"],
            "qc_by": ["QC"], "payout_by": ["L2"], "fraud_typologies": ["Other"], "typology_of": {}, "skopenow_compare": [], "qc_errors": ["Other"]}
# The findings a fake ID is escalated on (typology_of maps each to a typology): the checks' and the vendor's
# (fincrime/auto_reject), another person's document (fincrime/across), an edited proof of address (fincrime/poa).
FINDINGS = ("image_signs", "altered", "mrz_digits", "mrz_differs", "context", "ai_review", "didit", "across", "poa")


def rules(case=None):
    """The process rules for this case: the entry's over DEFAULTS, and "_entry"
    citing it (None: no entry, the console's old behaviour)."""
    entry = decision_rules.rules_entry(case, KEYS)
    out = dict(DEFAULTS)
    if entry:
        out.update({k: entry[k] for k in KEYS if entry.get(k) is not None})
    out["_entry"] = ctx.cite(entry) if entry else None
    return out


def _levels_words(levels):
    return " or ".join(levels or []) or "nobody"


def _cite_words(cite):
    return f"{cite['title']} ({cite['version']})" if cite else "the console's default"


# ── a fake ID: escalated to the PIC ──────────────────────────────────────────

REVIEW_AFTER = "reject then review"     # fraud_action: the console rejects a fake, the PIC reviews it after


def escalates_fraud(case=None):
    """Does the escalation PIC see a fake: first (escalate), or after the
    console rejected it (reject then review)? Another person's document and
    an edited proof of address go to the PIC first under either."""
    return rules(case)["fraud_action"] in ("escalate", REVIEW_AFTER)


def rejects_first(case=None):
    """A fake the ID checks found is rejected at once, the PIC reviewing the
    rejection after (fraud_action: reject then review)."""
    return rules(case)["fraud_action"] == REVIEW_AFTER


def review_after(case, reasons, at, by=ACTOR):
    """The rejection of a fake goes to the escalation PIC to review: the case
    stays Rejected meanwhile, the customer already told only that their
    identity could not be verified."""
    esc = escalate(case, "fraud", reasons, at, by)
    esc.update(status="review", after=True)
    return esc


def open_review(case):
    """The console's rejection of a fake the PIC has still to review, else None."""
    esc = case.get("escalation") or {}
    return esc if esc.get("status") == "review" and esc.get("after") and case.get("status") == "closed" else None


def pic_owns_rejection(case):
    """A rejected fake the PIC reviews or has confirmed: only the PIC's "Not
    fraud" reopens it, not an analyst's Reopen."""
    esc = case.get("escalation") or {}
    return bool(esc.get("after")) and esc.get("status") in ("review", "confirmed") and case.get("status") == "closed"


def waiting_on_pic(case):
    """An escalation the PIC has still to decide, before or after a rejection."""
    return open_escalation(case) or open_review(case)


def typology(reasons, case=None):
    """The suggested fraud typology: the first finding's, as the entry's
    typology_of maps it; else "Other" when the entry's list has it."""
    r = rules(case)
    for x in reasons or []:
        if x.get("rule") in r["typology_of"]:
            return r["typology_of"][x["rule"]]
    return "Other" if "Other" in r["fraud_typologies"] else ""


KIND_WORDS = {"fraud": "a suspected fake ID", "restricted": "an ID and a proof of address both from a restricted country"}


def escalate(case, kind, reasons, at, by=ACTOR, cite=None):
    """The case goes to the escalation PIC with what was found (kind: fraud, or
    restricted for an ID and a proof of address both from a restricted
    country): open, not screened further, the customer told nothing yet."""
    r = rules(case)
    case["escalation"] = {"kind": kind, "status": "open", "at": at, "by": by, "reasons": list(reasons),
                          "typology": typology(reasons, case) if kind == "fraud" else "", "levels": list(r["escalation_pic"]),
                          "rules": cite if cite is not None else r["_entry"]}
    return case["escalation"]


def escalate_fraud(case, reasons, at, by=ACTOR):
    return escalate(case, "fraud", reasons, at, by)


def open_escalation(case):
    """The case's escalation while the PIC has not decided, else None."""
    esc = case.get("escalation") or {}
    return esc if esc.get("status") == "open" and case.get("status") != "closed" else None


def fraud_message(case):
    texts, _, _ = customer_words.words(case.get("read"))
    return customer_words.fill(texts["fraud"], document=photo_request._doc_words(case.get("read")))


def decide_escalation(case, decision, chosen_typology, note, actor, levels, at):
    """The PIC's decision: "confirm" closes the case as Rejected (the customer
    gets the message without the reason), "clear" lets it go on (the app
    screens it then). On a rejection to review (reject then review),
    "confirm" keeps it Rejected with the typology, and "clear" reopens it for
    a person. ValueError says why not."""
    esc = waiting_on_pic(case)
    if not esc:
        raise ValueError("This case has no escalation waiting for the PIC.")
    pic = esc.get("levels") or rules(case)["escalation_pic"]
    if not set(levels) & set(pic):
        raise ValueError(f"The escalation PIC ({_levels_words(pic)}) decides an escalation.")
    note = (note or "").strip()
    if not note:
        raise ValueError("Write what you found: it goes on the case" + (" and the Fraud Tracker." if esc["kind"] == "fraud" else "."))
    if decision == "confirm":
        chosen = (chosen_typology or esc.get("typology") or "") if esc["kind"] == "fraud" else ""
        if esc["kind"] == "fraud" and chosen not in rules(case)["fraud_typologies"]:
            raise ValueError("Choose the fraud typology.")
        if esc.get("after"):                        # the console rejected it already: the rejection stands
            esc.update(status="confirmed", typology=chosen, decided={"by": actor, "at": at, "note": note[:2000]},
                       message=(case.get("rejection") or {}).get("message") or fraud_message(case))
            case["closed"].update(fraud=True, reviewed={"by": actor, "at": at, "typology": chosen})
            return "confirmed"
        esc.update(status="confirmed", typology=chosen, decided={"by": actor, "at": at, "note": note[:2000]},
                   message=fraud_message(case))
        what = f"Fraud confirmed by the escalation PIC ({chosen})" if esc["kind"] == "fraud" else "Rejected by the escalation PIC"
        case["status"] = "closed"
        case["closed"] = {"outcome": "Rejected", "by": actor, "at": at, "fraud": esc["kind"] == "fraud", "escalated": True,
                          "note": f"{what}: {note[:2000]}"}
        return "confirmed"
    if decision == "clear":
        esc.update(status="cleared", decided={"by": actor, "at": at, "note": note[:2000]})
        if esc.get("after"):                        # not fraud: the rejection reopened, the case with a person
            from fincrime import auto_reject
            auto_reject.reopen(case, actor, at)
        return "cleared"
    raise ValueError("Confirm the fraud, or clear it.")


# ── a possible or true match: SKOPENOW for a US person, then EDD ─────────────

def us_person(case):
    """A US document or US nationality on the read ID."""
    read = case.get("read") or {}
    return "USA" in (ctx.country(read.get("issuing_country")), ctx.country((read.get("fields") or {}).get("nationality")))


def _kept(case):
    """The hits confirmed as a possible or true match."""
    return [h for h in (case.get("screening") or {}).get("hits") or []
            if (h.get("resolution") or {}).get("status") in ("Possible match", "True match")]


def is_pep(case, hits=None):
    words = decision_rules.category_words(decision_rules.risk_entry(case))["pep"]
    return any(any(w in (h.get("category") or "").lower() for w in words) for h in (_kept(case) if hits is None else hits))


def route(case, actor, at=None):
    """Called once every hit has an outcome: True when the case goes on to
    SKOPENOW or EDD instead of closing (the rules' edd_on)."""
    r, at = rules(case), at or dates.now_str()
    states = {(h.get("resolution") or {}).get("status") for h in (case.get("screening") or {}).get("hits") or []}
    if not states & set(r["edd_on"]) or case.get("edd"):
        return bool(case.get("edd")) and case["edd"].get("status") in ("open", "approval")
    if r["us_person_check"] and us_person(case) and not case.get("skopenow"):
        case["skopenow"] = {"status": "requested", "at": at, "by": actor, "levels": list(r["skopenow_by"]),
                            "compare": list(r["skopenow_compare"]), "rules": r["_entry"]}
        return True
    open_edd(case, actor, at, "A possible or true match" + (" (the SKOPENOW report was inconclusive)" if case.get("skopenow") else ""))
    return True


def open_edd(case, actor, at, why):
    r = rules(case)
    pep = is_pep(case)
    case["edd"] = {"status": "open", "at": at, "by": actor, "why": why, "pep": pep, "levels": list(r["edd_pic"]),
                   "approver": (r["pep_approver"] or "") if pep else "", "rules": r["_entry"],
                   "due": dates.add_days(at, r["sla_edd_days"]) if r["sla_edd_days"] else ""}
    return case["edd"]


def waiting_skopenow(case):
    return case.get("status") != "closed" and (case.get("skopenow") or {}).get("status") == "requested"


def skopenow_compare(case):
    """What the case's SKOPENOW report is compared on: as the entry said when
    the report was asked for, else as it says now."""
    kept = (case.get("skopenow") or {}).get("compare")
    return list(kept) if kept is not None else list(rules(case)["skopenow_compare"])


def open_edd_step(case):
    edd = case.get("edd") or {}
    return edd if case.get("status") != "closed" and edd.get("status") in ("open", "approval") else None


def _close(case, outcome, actor, at, note, **extra):
    case["status"] = "closed"
    case["closed"] = dict({"outcome": outcome, "by": actor, "at": at, "note": note[:2000]}, **extra)


def record_skopenow(case, outcome, compared, reference, note, actor, levels, at):
    """L1's reading of the SKOPENOW report: Cleared closes the case as
    Approved; Inconclusive sends it to EDD."""
    if not waiting_skopenow(case):
        raise ValueError("This case waits on no SKOPENOW report.")
    by = case["skopenow"].get("levels") or rules(case)["skopenow_by"]
    if not set(levels) & set(by):
        raise ValueError(f"{_levels_words(by)} screens the SKOPENOW report.")
    note = (note or "").strip()
    if outcome not in ("Cleared", "Inconclusive"):
        raise ValueError("Say whether the report clears the match or is inconclusive.")
    if not note:
        raise ValueError("Write what the report showed.")
    wanted = skopenow_compare(case)
    compared = [c for c in wanted if c in (compared or [])]
    if outcome == "Cleared" and len(compared) < len(wanted):
        raise ValueError(f"Clear it only after comparing all {len(wanted)}: " + ", ".join(wanted).lower() + ".")
    case["skopenow"].update(status=outcome.lower(), outcome=outcome, compared=compared, reference=(reference or "").strip()[:300],
                            note=note[:2000], done_by=actor, done_at=at)
    if outcome == "Cleared":
        _close(case, "Approved", actor, at, f"The match was cleared on the SKOPENOW report: {note}", skopenow=True)
        return "closed"
    open_edd(case, actor, at, "The SKOPENOW report was inconclusive")
    return "edd"


def decide_edd(case, decision, note, actor, levels, at, sar=False):
    """The EDD PIC's decision: approve or reject; a PEP's approval by
    pep_approver only (anyone else's approval is a recommendation)."""
    edd = open_edd_step(case)
    if not edd:
        raise ValueError("This case is not with EDD.")
    pic = edd.get("levels") or rules(case)["edd_pic"]
    allowed = set(pic) | ({edd["approver"]} if edd.get("approver") else set())
    if not set(levels) & allowed:
        raise ValueError(f"The EDD PIC ({_levels_words(pic)}) decides an EDD case.")
    note = (note or "").strip()
    if decision not in ("approve", "reject"):
        raise ValueError("Approve or reject.")
    if not note:
        raise ValueError("Write the investigation summary: it goes on the case and the EDD tracker.")
    said = {"by": actor, "at": at, "note": note[:2000], "decision": decision, "sar": bool(sar) and decision == "reject"}
    if decision == "approve" and edd.get("approver") and edd["approver"] not in levels:
        edd.update(status="approval", recommended=said)
        return "recommended"
    edd.update(status="approved" if decision == "approve" else "rejected", decided=said)
    who = "L2" if edd.get("approver") and decision == "approve" else "the EDD PIC"
    _close(case, "Approved" if decision == "approve" else "Rejected", actor, at,
           f"{'Approved' if decision == 'approve' else 'Rejected'} after EDD by {who}"
           + (" (a PEP)" if edd.get("pep") else "") + f": {note}" + (" A SAR/STR is recommended to the MLRO." if said["sar"] else ""),
           edd=True)
    return "closed"


def holding(case):
    """What keeps an open case from closing by an analyst's close or the AI
    screening rule: the PIC, SKOPENOW or EDD; "" when nothing does."""
    esc = open_escalation(case)
    if esc:
        return f"The case is with the escalation PIC ({KIND_WORDS.get(esc['kind'], esc['kind'])}): the PIC decides it."
    if waiting_skopenow(case):
        return "The case waits on the SKOPENOW report: record it on the case."
    if open_edd_step(case):
        return "The case is with EDD: the EDD PIC decides it."
    return ""


# ── the service levels ───────────────────────────────────────────────────────

def _human(hours):
    h, m = divmod(int(round(abs(hours) * 60)), 60)
    return f"{h // 24}d {h % 24}h" if h >= 48 else f"{h}h {m:02d}m" if h else f"{m}m"


def sla(case, now=None):
    """The clock that runs now: {label, due, left (hours), text, breached,
    rules}; None for a closed case, or when the rules set no clock."""
    if case.get("status") == "closed":
        return None
    r = rules(case)
    edd = open_edd_step(case)
    if edd and r["sla_edd_days"]:
        label, due = "EDD", edd.get("due") or dates.add_days(edd["at"], r["sla_edd_days"])
        hours = f"{r['sla_edd_days']} days"
    elif r["sla_hours"]:
        label, due = "L1: confirm and screen", dates.add_hours(case.get("at", ""), r["sla_hours"])
        hours = f"{r['sla_hours']} hours"
    else:
        return None
    left = dates.hours_until(due, now)
    return {"label": label, "due": due, "left": left, "text": (_human(left) + " left") if left >= 0 else (_human(-left) + " over"),
            "breached": left < 0, "allowed": hours, "rules": r["_entry"]}


# ── QC of closed cases ───────────────────────────────────────────────────────

def qc_picked(case, pct=None):
    """Is this closed case in the QC sample? Fixed per case: its number's hash."""
    if case.get("status") != "closed":
        return False
    pct = rules(case)["qc_closed_pct"] if pct is None else pct
    return pct > 0 and int(hashlib.sha1(("qc-closed:" + case["id"]).encode("utf-8")).hexdigest(), 16) % 100 < pct


def qc_sample(cases):
    """The closed cases in the QC sample, the ones still to review first."""
    picked = [c for c in cases if qc_picked(c)]
    return sorted(picked, key=lambda c: (bool(c.get("qc_review")), (c.get("closed") or {}).get("at", "")), reverse=False)


def qc_review(case, result, category, note, actor, levels, at):
    r = rules(case)
    if not set(levels) & set(r["qc_by"]):
        raise ValueError(f"The QC lead ({_levels_words(r['qc_by'])}) reviews the QC sample.")
    if not qc_picked(case):
        raise ValueError("This case is not in the QC sample.")
    if result not in ("Correct", "Error"):
        raise ValueError("Say whether the decision was correct.")
    if result == "Error" and category not in r["qc_errors"]:
        raise ValueError("Choose what the error was.")
    note = (note or "").strip()
    if result == "Error" and not note:
        raise ValueError("Write what was wrong: the analyst is coached on it.")
    case["qc_review"] = {"result": result, "category": category if result == "Error" else "", "note": note[:2000], "by": actor,
                         "at": at, "closed_by": (case.get("closed") or {}).get("by", "")}
    return case["qc_review"]


# ── the trackers: the SOP's Google Sheets, from the cases ────────────────────

def _name(case):
    f = (case.get("read") or {}).get("fields") or {}
    return f.get("full_name") or " ".join(x for x in (f.get("given_names"), f.get("surname")) if x) or ""


def _wc_ids(case):
    return ", ".join(h.get("uid", "") for h in _kept(case)) or ", ".join(h.get("uid", "") for h in (case.get("screening") or {}).get("hits") or [])


def _l1_outcome(case):
    hits = (case.get("screening") or {}).get("hits") or []
    states = [(h.get("resolution") or {}).get("status") for h in hits]
    if not hits:
        return "No match" if case.get("screening") else "Not screened"
    return ", ".join(f"{states.count(s)} {s.lower()}" for s in ("True match", "Possible match", "False positive") if states.count(s)) \
        or "Not decided"


def _resubmit_rows(c):
    """Every request to the customer on a case (a new photo, another proof of
    address, the full name), oldest first: the Resubmit requests tracker."""
    rows, name, uid = [], _name(c), c.get("reference", "")

    def row(at, what, why, by, status, answered):
        rows.append({"case": c["id"], "uid": uid, "name": name, "requested": at, "what": what, "why": why, "by": by,
                     "status": status, "answered": answered})
    photo_words = {"waiting": "Waiting on the customer", "answered": "Answered", "taken over": "Taken over by an analyst"}
    for p in c.get("photos") or []:
        req = p.get("request") or {}
        if req:
            row(req.get("at", ""), "A new photo of the ID", ", ".join(req.get("problems") or []) or req.get("kind", ""),
                req.get("by", ""), "Answered", req.get("answered_at", ""))
    req = c.get("photo_request") or {}
    if req:
        row(req.get("at", ""), "A new photo of the ID", ", ".join(req.get("problems") or []) or req.get("kind", ""), req.get("by", ""),
            photo_words.get(req.get("status"), req.get("status", "")), req.get("answered_at") or req.get("taken_at", ""))
    poa_now = c.get("poa") or {}
    sent = [x for x in reversed([{k: v for k, v in poa_now.items() if k != "history"}] + (poa_now.get("history") or [])) if x]
    for i, e in enumerate(sent):
        if e.get("outcome") == "resubmit":
            later = sent[i + 1] if i + 1 < len(sent) else None
            row(e.get("at", ""), "Another proof of address", "; ".join(e.get("problems") or []), "AI",
                "Answered" if later else "Closed" if c.get("status") == "closed" else "Waiting on the customer",
                (later or {}).get("at", ""))
    for r in c.get("requests") or []:
        if r.get("kind") == "full_name":
            row(r.get("at", ""), "The full name (middle name)", "Shorter than the listed name", r.get("by", ""),
                "Answered" if r.get("answered_at") else "Withdrawn" if r.get("withdrawn_at") else
                "Closed" if c.get("status") == "closed" else "Waiting on the customer", r.get("answered_at", ""))
    return sorted(rows, key=lambda r: r["requested"])


def tracker_rows(cases):
    """{"fincrime": [...], "fraud": [...], "edd": [...], "resubmit": [...]}:
    one row a case (a request, for resubmit), the SOP's columns."""
    fincrime, fraud, edd, resubmit = [], [], [], []
    for c in sorted(cases, key=lambda c: c.get("at", ""), reverse=True):
        closed, esc, e, sk = c.get("closed") or {}, c.get("escalation") or {}, c.get("edd") or {}, c.get("skopenow") or {}
        clock = sla(c)
        stage = (("Escalated: fraud" if esc.get("kind") == "fraud" else "Escalated: restricted country") if open_escalation(c) else "SKOPENOW" if waiting_skopenow(c) else "EDD" if open_edd_step(c)
                 else "Closed" if c.get("status") == "closed" else "Waiting on the customer" if photo_request.waiting(c)
                 else "L1")
        fincrime.append({"case": c["id"], "uid": c.get("reference", ""), "intake": c.get("at", ""), "name": _name(c),
                         "analyst": c.get("by", ""), "stage": stage, "outcome": closed.get("outcome", ""),
                         "closed_by": closed.get("by", ""), "closed_at": closed.get("at", ""),
                         "sla": "" if not clock else clock["text"], "breached": bool(clock and clock["breached"])})
        if esc.get("kind") == "fraud":
            decided, after = esc.get("decided") or {}, bool(esc.get("after"))
            fraud.append({"case": c["id"], "uid": c.get("reference", ""), "name": _name(c), "wc": _wc_ids(c),
                          "l1": esc.get("by", ""), "submitted": c.get("at", ""), "l1_outcome": ("Rejected by the AI: " if after else "Escalated: ") +
                          "; ".join(r.get("label", "") for r in esc.get("reasons") or []), "typology": esc.get("typology", ""),
                          "status": {"open": "With the PIC", "review": "Rejected: the PIC to review", "confirmed": "Fraud confirmed",
                                     "cleared": "Not fraud: reopened" if after else "Not fraud"}.get(esc.get("status"), ""),
                          "pic": decided.get("by", ""), "decided_at": decided.get("at", "")})
        if e or sk:
            decided = e.get("decided") or {}
            edd.append({"case": c["id"], "uid": c.get("reference", ""), "name": _name(c), "wc": _wc_ids(c), "l1_outcome": _l1_outcome(c),
                        "us_person": "Yes" if us_person(c) else "No",
                        "skopenow": sk.get("outcome") or ("Requested" if sk else ""), "skopenow_ref": sk.get("reference", ""),
                        "pep": "Yes" if e.get("pep") else "", "escalated": e.get("at", ""), "due": e.get("due", ""),
                        "status": {"open": "With EDD", "approval": "Waiting on L2 approval", "approved": "Approved",
                                   "rejected": "Rejected"}.get(e.get("status"), "SKOPENOW" if sk else ""),
                        "pic": decided.get("by", ""), "sar": "Yes" if decided.get("sar") else ""})
        resubmit += _resubmit_rows(c)
    return {"fincrime": fincrime, "fraud": fraud, "edd": edd, "resubmit": sorted(resubmit, key=lambda r: r["requested"], reverse=True)}


TRACKER_COLUMNS = {
    "fincrime": (("case", "Case ID"), ("uid", "Client UID"), ("intake", "Intake"), ("name", "Client name"), ("analyst", "Uploaded by"),
                 ("stage", "Stage"), ("sla", "Service level"), ("outcome", "Outcome"), ("closed_by", "Closed by"), ("closed_at", "Closed")),
    "fraud": (("uid", "Client ID (UID)"), ("case", "Case ID"), ("name", "Client name"), ("wc", "WC ID"), ("l1", "L1 investigator"),
              ("submitted", "Submission date"), ("l1_outcome", "L1 outcome"), ("typology", "Fraud typology"), ("status", "Status"),
              ("pic", "PIC"), ("decided_at", "Decided")),
    "edd": (("uid", "UID"), ("case", "Case ID"), ("name", "Client name"), ("wc", "WC ID"), ("l1_outcome", "L1 outcome"),
            ("us_person", "US person"), ("skopenow", "SKOPENOW"), ("skopenow_ref", "SKOPENOW report"), ("pep", "PEP"),
            ("escalated", "Escalated"), ("due", "Due"), ("status", "Status"), ("pic", "PIC"), ("sar", "SAR/STR recommended")),
}
TRACKER_COLUMNS["resubmit"] = (("case", "Case ID"), ("uid", "Client UID"), ("name", "Client name"), ("requested", "Requested"),
                               ("what", "Asked for"), ("why", "Why"), ("by", "Asked by"), ("status", "Status"), ("answered", "Answered"))
TRACKER_TITLES = {"fincrime": "FinCrime tracker", "fraud": "Fraud tracker", "edd": "EDD tracker", "resubmit": "Resubmit requests"}
