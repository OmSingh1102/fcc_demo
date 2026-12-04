"""Seen in another application: each new ID compared with the other cases
the console holds, as the context layer says.

A vendor that checks one ID at a time cannot see that the same passport
number came in yesterday under another name; the console holds every
application, so it can. What is compared is not in code: a fraud entry of
the context layer asks for it with its header (compares: number), and the
check cites that entry and the version in force. Take the line out of the
entry (a new version) and nothing is compared.

  number   the same document type, issuing country and document number on
           another case. The same name and date of birth is the same person
           applying again: noted on both cases, nothing flagged. Another
           name or date of birth is one document for two people: the new
           case gets a check row that says so (state "warn", so it never
           closes by itself), and it is neither rejected by itself nor sent
           back to the customer for a new photo, since either application
           may be the genuine one. The earlier case gets the same row while
           it is open; a closed one is not reopened, its page says a later
           application used its document.

Pictures are not compared. A picture fingerprint cannot tell a re-saved copy
of one ID from two genuine documents of the same type (one template, one
layout): measured on the console's own samples, a copy of one came out
further apart than two different ones. Comparing faces would need a paid
face-matching service.

Nothing here calls a model or touches the store: app.py saves the records.
"""
import re

from fincrime import context as ctx

CHECK = "Seen in another application"
COMPARES = ("number",)
MIN_NUMBER = 5                                  # shorter is not a document number worth comparing (the entry's min_number rules)


def rule():
    """(entry, [what it compares]) for the fraud entry that asks for the
    comparison; (None, []) when no entry does."""
    for e in ctx.entries("fraud"):
        if e.get("compares"):
            return e, list(e["compares"])
    return None, []


def min_number():
    """The shortest document number worth comparing: the entry's min_number,
    else MIN_NUMBER."""
    entry, _ = rule()
    return (entry or {}).get("min_number") or MIN_NUMBER


def _is_id(read):
    return bool(read) and read.get("document_type") not in (None, "", "Not an identity document")


def number_key(read):
    """(document type, country, number) an ID is known by; None without a
    number worth comparing."""
    if not _is_id(read):
        return None
    f = read.get("fields") or {}
    number = re.sub(r"[\s-]", "", f.get("document_number") or "").upper()
    from fincrime import masking                    # a number kept masked is known by its fingerprint
    if f.get("document_number_key"):
        number = f["document_number_key"]
    elif masking.is_masked(f.get("document_number")):
        return None
    elif masking.entry_for(read) and len(number) >= 8:
        number = masking.fingerprint(number)
    if len(number) < min_number():
        return None
    where = ctx.country(read.get("issuing_country")) or (read.get("issuing_country") or "").strip().upper()
    return read.get("document_type"), where, number


def _name(f):
    """The name a read gives: its full name, or its given names and surname
    when the reader filled only those (a US passport prints no full name)."""
    return f.get("full_name") or " ".join(x for x in (f.get("given_names"), f.get("surname")) if x)


def same_person(a, b):
    """Do two reads name the same person: names alike (photo_request's
    tolerance for a reader's spelling) and the same date of birth when both
    have one?"""
    from fincrime import photo_request             # photo_request imports the context layer too
    fa, fb = (a or {}).get("fields") or {}, (b or {}).get("fields") or {}
    na, nb = _name(fa), _name(fb)
    if not na or not nb or not photo_request._names_alike(na, nb):
        return False
    da, db = (fa.get("date_of_birth") or "")[:10], (fb.get("date_of_birth") or "")[:10]
    return not (da and db and da != db)


def _who(read):
    f = (read or {}).get("fields") or {}
    return _name(f) or "a name not read", (f.get("date_of_birth") or "")[:10]


def _row(record_read, others):
    """The check row for matches naming someone else."""
    doc, where, number = number_key(record_read)
    place = ctx.country_name(where) if where in ctx.COUNTRIES else where
    parts = []
    for m in others[:3]:
        parts.append(f"{m['case']} ({m['name']}" + (f", born {m['dob']}" if m["dob"] else "") + f", {m['at'][:10]})")
    more = f" and {len(others) - 3} more" if len(others) > 3 else ""
    entry, _ = rule()
    return {"label": CHECK, "state": "warn",
            "detail": f"The same {doc.lower()} number {number}{f' ({place})' if place else ''} is on " + ", ".join(parts) + more
                      + ", in another person's name. One document cannot belong to two people: a person looks at both"
                      + (f" ({entry['title']}, context {ctx.version()})." if entry else ".")}


def compare(record, scans, at):
    """Hold `record`'s ID to the other cases (`scans`, any order; the record
    itself is skipped) as the context layer asks; record["across"] keeps
    what was compared and found. True when another person's application has
    the same document: the check row is added to the record's checks."""
    record.pop("across", None)
    entry, what = rule()
    key = number_key(record.get("read")) if "number" in what else None
    if not entry or not key:
        return False
    matches, compared = [], 0
    for s in scans:
        if s.get("id") == record.get("id") or not _is_id(s.get("read")):
            continue
        compared += 1
        if number_key(s["read"]) != key:
            continue
        name, dob = _who(s["read"])
        matches.append({"case": s["id"], "at": s.get("at", ""), "name": name, "dob": dob, "by": "number",
                        "same_person": same_person(record["read"], s["read"])})
    matches.sort(key=lambda m: m["at"])
    flagged = [m for m in matches if not m["same_person"]]
    record["across"] = {"at": at, "context": ctx.cite(entry), "compares": what, "compared": compared, "matches": matches,
                        "flagged": bool(flagged)}
    if flagged:
        record["checks"] = [c for c in record.get("checks") or [] if c.get("label") != CHECK] + [_row(record["read"], flagged)]
    return bool(flagged)


def mark_earlier(earlier, record, at):
    """The earlier case a new one matched: it keeps which later application
    used its document (record["across_later"]); while it is open and the
    later one names someone else, it gets the same check row, so it does not
    close by itself either. A closed case is not reopened."""
    m = next((m for m in (record.get("across") or {}).get("matches") or [] if m["case"] == earlier.get("id")), None)
    if not m:
        return False
    name, dob = _who(record.get("read"))
    later = [x for x in earlier.get("across_later") or [] if x.get("case") != record.get("id")]
    later.append({"case": record["id"], "at": at, "name": name, "dob": dob, "same_person": m["same_person"],
                  "context": (record.get("across") or {}).get("context")})
    earlier["across_later"] = later
    if not m["same_person"] and earlier.get("status") != "closed":
        mine = {"case": record["id"], "at": record.get("at", at), "name": name, "dob": dob}
        earlier["checks"] = [c for c in earlier.get("checks") or [] if c.get("label") != CHECK] + [_row(earlier.get("read"), [mine])]
    return True


def flagged(case):
    """Is this case's document on another person's application (either way)?"""
    return bool((case.get("across") or {}).get("flagged")) or any(not x.get("same_person") for x in case.get("across_later") or [])
