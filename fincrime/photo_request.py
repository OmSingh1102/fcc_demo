"""Ask the customer for a new photo: the AI's answer to a bad ID photo, in
place of an analyst's manual review.

When the reader says the photo is blurred, has glare, is cut off, covered,
too dark or too small, or the file is not an identity document at all, and
the check rules on Settings would send that to a person, the console writes
to the customer instead: what is wrong, in plain words, and how to take a
better photo. The case then waits on the customer. It is not screened, not
sent to Didit, and not on an analyst's list until the new photo comes. The
new photo goes through the whole workflow as the first one did.

A person takes over instead of the customer being asked again:
  - when the reader sees signs of editing (a field covered on purpose, a
    pasted portrait): asking for another photo would only warn a fraudster;
  - after the Nth bad photo (Settings: photo_request_max, 2 by default);
  - when an analyst takes the case over from the request.
A new photo that names someone else than the photo before is a check of
its own (SAME_CHECK): a person looks.

Words, not a model call: the message is written by code from what the
reader found (the problems, the fields it is unsure of) and from what the
context layer knows of the document (its entry's photo_tips: photograph an
Indian passport's photo page, not the address page), so asking costs
nothing; the request keeps which entry and version gave the tips. Reading the new photo is one more read. Settings has the switch
(photo_request) and the number of bad photos before a person
(photo_request_max).
"""
from fincrime import context as ctx
from fincrime.documents import id_scan
from fincrime.filebook import similarity

ACTOR = "AI"
WAITING, ANSWERED, TAKEN = "waiting", "answered", "taken over"
SAME_CHECK = "Same person as the photo before"
MAX_RANGE = (2, 5)

# What the reader's problems are, to the customer, and what fixes each.
WORDS = {"blurred": "blurred", "glare": "has glare on it", "cut off": "cut off at the edge", "covered": "partly covered",
         "too dark": "too dark", "low resolution": "too small to read", "not the data page": "not of the page with your details"}
TIPS = {"blurred": "hold the phone still and let it focus before you take the photo",
        "glare": "turn the flash off and tilt the ID away from the light, so no shine covers the print",
        "cut off": "fit the whole ID in the photo, with all four corners showing",
        "covered": "keep your fingers, and anything else, off the ID",
        "too dark": "take it in good light",
        "low resolution": "take it closer, so the ID fills the photo",
        "not the data page": "photograph the page with your photo and details"}
GENERAL_TIP = "take it in good light, hold the phone still, and fit the whole ID in the photo"
MAIN_FIELDS = ("full_name", "date_of_birth", "document_number")
# What an archived photo keeps (the case's own keys for its current photo).
KEPT = ("file", "image", "info", "read", "model", "checks", "verdict", "error", "fallback", "extracted")


def _join(items):
    items = [x for x in items if x]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def _doc_words(read):
    doc = (read or {}).get("document_type") or ""
    if not doc or doc in ("Other identity document", "Not an identity document"):
        return "ID"
    return doc if doc[:2].isupper() or doc.startswith("Aadhaar") else doc[0].lower() + doc[1:]


def problem(case):
    """What a new photo would fix, or None: {kind: photo | not_id, problems
    (the reader's words), readable, fields (the labels it could not read for
    certain)}. Only what the check rules send to a person: a finding Settings
    makes a Note, or switches off, needs no new photo."""
    read = case.get("read")
    if not read or read.get("photo_judged") is False:        # no read, or a reader that does not judge the photo
        return None
    rows = {c["label"]: c for c in case.get("checks") or []}
    if read.get("document_type") == "Not an identity document":
        if (rows.get("Identity document") or {}).get("state") in ("fail", "warn"):
            return {"kind": "not_id", "problems": [], "readable": True, "fields": []}
        return None
    if (rows.get("Photo") or {}).get("state") not in ("fail", "warn"):
        return None
    f = read.get("fields") or {}
    unsure = [id_scan.FIELD_LABEL.get(u, u) for u in read.get("uncertain") or []]
    missing = [id_scan.FIELD_LABEL[k] for k in MAIN_FIELDS if not f.get(k)]
    fields = list(dict.fromkeys(missing + unsure))
    return {"kind": "photo", "problems": [p for p in read.get("problems") or [] if p in WORDS],
            "readable": read.get("readable", True) is not False, "fields": [x.lower() for x in fields][:4]}


def bad_photos(case):
    """How many photos of the case could not be used, this one counted
    (every archived photo was one the customer was asked to replace)."""
    return len(case.get("photos") or []) + 1


def nth(n):
    return {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth"}.get(n, f"{n}th")


def most(settings):
    lo, hi = MAX_RANGE
    try:
        return min(hi, max(lo, int((settings or {}).get("photo_request_max") or lo)))
    except (TypeError, ValueError):
        return lo


def plan(case, settings):
    """What follows a read: {"action": "ask" | "person" | "", "why", "problem"}.
    "ask": write to the customer; "person": a bad photo the AI does not ask
    about again (why says so); "": nothing a new photo would fix, or the
    switch is off on Settings (the check rules route the case as before)."""
    found = problem(case)
    out = {"action": "", "why": "", "problem": found}
    if not found or case.get("status") == "closed" or not (settings or {}).get("photo_request", True):
        return out
    if (case.get("read") or {}).get("altered") or (case.get("read") or {}).get("image_signs"):
        what = "signs of editing on the document" if case["read"].get("altered") else "that the image is " + " or ".join(
            "a " + x for x in case["read"]["image_signs"]) + ", not a photo of the document"
        return dict(out, action="person", why=f"The reader sees {what}: a person looks, and the customer is not asked for another photo")
    n, limit = bad_photos(case), most(settings)
    if n >= limit:
        return dict(out, action="person", why=f"{n} photos could not be used ({limit} on Settings before a person looks): "
                                                "a person looks, and the customer is not asked again")
    return dict(out, action="ask")


def message(case, found):
    """What the customer reads: what is wrong, and how to take a better photo."""
    doc = _doc_words(case.get("read"))
    if found["kind"] == "not_id":
        return ("Thank you for your upload. The file you sent is not an identity document, so we cannot check it yet. "
                "Please send a clear photo of your passport, national ID card or driving licence: the page with your photo "
                "and details, with all four corners showing.")
    what = _join([WORDS[p] for p in found["problems"]]) or "too poor to read"
    said = f"we could not read it, as it is {what}" if not found["readable"] else f"it is {what}"
    fields = f", so we could not read {_join(['the ' + x for x in found['fields']])} for certain" if found["fields"] and found["readable"] else ""
    tips = "; ".join(TIPS[p] for p in found["problems"]) or GENERAL_TIP
    entry = ctx.decision_entry(case.get("read"))
    known = f" Photograph {entry['photo_tips'].rstrip('.')}." if entry and entry.get("photo_tips") else ""
    return (f"Thank you for sending your {doc}. We could not use the photo: {said}{fields}. "
            f"Please send a new photo of the same {doc}: {tips}.{known}")


def ask(case, found, at):
    """The request, on the case: it now waits on the customer."""
    entry = ctx.decision_entry(case.get("read"))
    case["photo_request"] = {"n": bad_photos(case), "at": at, "by": ACTOR, "status": WAITING, "kind": found["kind"],
                             "problems": found["problems"], "fields": found["fields"], "message": message(case, found),
                             "context": ctx.cite(entry) if entry and entry.get("photo_tips") else None}
    return case["photo_request"]


def waiting(case):
    """Does the case wait on the customer's new photo?"""
    return case.get("status") != "closed" and (case.get("photo_request") or {}).get("status") == WAITING


def archive(case, at):
    """The current photo, with its read and checks and the request it
    answered, moved to the case's photos: the new one takes its place."""
    req = dict(case.pop("photo_request"), status=ANSWERED, answered_at=at)
    entry = {k: case[k] for k in KEPT if k in case}
    entry.update(n=bad_photos(case), at=case.get("photo_at") or case.get("at", ""), request=req)
    case.setdefault("photos", []).append(entry)
    for k in ("fallback", "error", "extracted", "screening", "idv", "qc_sample", "photo_handoff"):
        case.pop(k, None)
    return entry


def take_over(case, actor, at):
    """An analyst takes the case from the request: the customer's photo
    is no longer waited for, and the case goes on with the photo it has."""
    if not waiting(case):
        raise ValueError("The case does not wait on a new photo.")
    case["photo_request"].update(status=TAKEN, taken_by=actor, taken_at=at)
    case["photo_handoff"] = {"at": at, "by": actor, "why": "An analyst took the case over from the request for a new photo"}


def _names_alike(a, b):
    ta, tb = (similarity.tokens(similarity.fold(x or "")) for x in (a, b))
    if not ta or not tb:
        return True
    short, other = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return all(max(similarity.token_score(t, o) for o in other) >= 0.7 for t in short)


def same_person(before, now):
    """A check row: does the new photo name the person the photo before did?
    Only the fields the reader read for certain on the photo before are
    compared; None when it read nothing to compare."""
    if not before or before.get("readable") is False or not now:
        return None
    fb, fn, unsure = before.get("fields") or {}, now.get("fields") or {}, set(before.get("uncertain") or [])
    differ = []
    if fb.get("full_name") and fn.get("full_name") and "full_name" not in unsure and not _names_alike(fb["full_name"], fn["full_name"]):
        differ.append(f"name {fb['full_name']} before, {fn['full_name']} now")
    if (fb.get("date_of_birth") and fn.get("date_of_birth") and "date_of_birth" not in unsure
            and fb["date_of_birth"][:10] != fn["date_of_birth"][:10]):
        differ.append(f"date of birth {fb['date_of_birth']} before, {fn['date_of_birth']} now")
    compared = [k for k in ("full_name", "date_of_birth") if fb.get(k) and fn.get(k) and k not in unsure]
    if not compared:
        return None
    if differ:
        return {"label": SAME_CHECK, "state": "warn", "detail": "The new photo names someone else: " + "; ".join(differ) + "."}
    return {"label": SAME_CHECK, "state": "ok",
            "detail": "The same " + " and ".join({"full_name": "name", "date_of_birth": "date of birth"}[k] for k in compared)
                      + " as the photo before."}
