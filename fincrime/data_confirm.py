"""Data Confirm: the analyst holds what the AI read against the ID (the name,
the date of birth, the nationality), corrects what it read wrong and
confirms each, as the client's own tool asks before screening. Then the data
is confirmed (OK), or the case goes back to the customer for a new photo
(Resubmit), to the escalation PIC (Escalate), or the customer is asked for
information (RFI).

A correction changes the case's read, the AI's value kept beside it; the app
then runs the checks again and screens the person again on the free list,
never on Didit, and sends each correction to the QC lead as a lesson
(fincrime/lessons). Nothing here calls a model or a vendor.
"""
from datetime import date

from fincrime import escalation, photo_request
from fincrime.documents import id_scan

FIELDS = (("full_name", "Name"), ("date_of_birth", "Birthday"), ("nationality", "Nationality"))
SCREENED = {"full_name", "date_of_birth", "nationality"}      # a change to any of these screens the person again
WAITING, ANSWERED, WITHDRAWN = "waiting", "answered", "withdrawn"
RESUBMIT_PROBLEMS = id_scan.PROBLEMS                          # the reader's own words for a photo a new one would fix


def can_confirm(case):
    """Why Data Confirm cannot run on the case now ("" when it can)."""
    read = case.get("read") or {}
    if case.get("status") == "closed":
        return "The case is closed."
    if not read.get("fields") or read.get("document_type") == "Not an identity document":
        return "Nothing was read as an ID: ask the customer for a new photo instead."
    if photo_request.waiting(case):
        return "The case waits on the customer's new photo."
    if escalation.open_escalation(case):
        return "The case is with the escalation PIC."
    if rfi_waiting(case):
        return "The case waits on the customer's answer to the request for information."
    return ""


def _clean(key, value):
    value = " ".join((value or "").split())
    if key == "date_of_birth":
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError(f"The birthday must be a date (YYYY-MM-DD), not “{value}”.") from None
    if not value:
        raise ValueError(f"The {dict(FIELDS)[key].lower()} cannot be empty.")
    return value[:200 if key == "full_name" else 80]


def changes(case, values):
    """[{field, label, ai, now}]: where the analyst's values differ from the
    read. ValueError on a value that cannot stand."""
    f = (case.get("read") or {}).get("fields") or {}
    out = []
    for key, label in FIELDS:
        now = _clean(key, values.get(key))
        was = (f.get(key) or "").strip()
        if now != was and not (key != "date_of_birth" and now.casefold() == was.casefold()):
            out.append({"field": key, "label": label, "ai": was, "now": now})
    return out


def confirm(case, values, confirmed, summary, actor, at):
    """The analyst's confirmation: each field confirmed, the corrections
    written into the read (the AI's values kept on the record). Returns the
    corrections. ValueError when it cannot be confirmed."""
    why = can_confirm(case)
    if why:
        raise ValueError(why)
    missing = [label for key, label in FIELDS if key not in confirmed]
    if missing:
        raise ValueError("Confirm each field first: " + ", ".join(missing) + ".")
    found = changes(case, values)
    fields = case["read"].setdefault("fields", {})
    for c in found:
        fields[c["field"]] = c["now"]
    record = {"status": "confirmed", "at": at, "by": actor, "summary": (summary or "").strip()[:200], "changes": found,
              "values": {key: fields.get(key, "") for key, _ in FIELDS}}
    case["data_confirm"] = record
    case.setdefault("data_confirms", []).append(record)
    return found


def rescreen(found):
    """Does a set of corrections call for the person to be screened again?"""
    return any(c["field"] in SCREENED for c in found)


def resubmit(case, problems, note, actor, at):
    """The analyst sends the case back to the customer for a new photo, with
    what is wrong (the reader's words for a photo problem): the customer is
    written to in the knowledge's words, as when the AI asks."""
    why = can_confirm(case)
    if why:
        raise ValueError(why)
    chosen = [p for p in problems or [] if p in RESUBMIT_PROBLEMS]
    if not chosen:
        raise ValueError("Pick what is wrong with the photo.")
    req = photo_request.ask(case, {"kind": "photo", "problems": chosen, "readable": True, "fields": []}, at)
    req.update(by=actor, analyst=True, note=(note or "").strip()[:500])
    return req


def escalate(case, note, actor, at):
    """The analyst escalates the case to the escalation PIC (a suspected fake), with why."""
    why = can_confirm(case)
    if why:
        raise ValueError(why)
    note = (note or "").strip()
    if not note:
        raise ValueError("Say why the case is escalated.")
    return escalation.escalate(case, "fraud", [{"rule": "analyst", "label": "Escalated by the analyst at Data Confirm",
                                                "detail": note[:500]}], at, by=actor)


def rfi_waiting(case):
    return case.get("status") != "closed" and (case.get("rfi") or {}).get("status") == WAITING


def rfi(case, question, actor, at):
    """The analyst asks the customer for information: the case waits on the answer."""
    why = can_confirm(case)
    if why:
        raise ValueError(why)
    question = (question or "").strip()
    if not question:
        raise ValueError("Write what the customer is asked.")
    case["rfi"] = {"status": WAITING, "at": at, "by": actor, "question": question[:1000]}
    case.setdefault("requests", []).append({"kind": "rfi", "at": at, "by": actor, "question": question[:1000]})
    return case["rfi"]


def rfi_answer(case, answer, actor, at):
    """The customer's answer, as the analyst records it: the case is back with a person."""
    if not rfi_waiting(case):
        raise ValueError("The case does not wait on a request for information.")
    answer = (answer or "").strip()
    if not answer:
        raise ValueError("Write the customer's answer.")
    case["rfi"].update(status=ANSWERED, answered_at=at, answered_by=actor, answer=answer[:2000])
    _close_request(case, at, answer=answer[:2000])
    return case["rfi"]


def rfi_withdraw(case, actor, at):
    """The analyst goes on without the customer's answer."""
    if not rfi_waiting(case):
        raise ValueError("The case does not wait on a request for information.")
    case["rfi"].update(status=WITHDRAWN, withdrawn_at=at, withdrawn_by=actor)
    _close_request(case, at, withdrawn=True)
    return case["rfi"]


def _close_request(case, at, **what):
    for r in reversed(case.get("requests") or []):
        if r.get("kind") == "rfi" and not (r.get("answered_at") or r.get("withdrawn_at")):
            r.update({"answered_at" if "answer" in what else "withdrawn_at": at}, **({"answer": what["answer"]} if "answer" in what else {}))
            break
