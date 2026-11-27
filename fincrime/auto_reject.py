"""Reject by itself: an ID the SOP says cannot be accepted, or one that shows
it is not a genuine photo of a real document, is rejected without an
analyst. The review meeting's ask: "automatic rejection of invalid or
fraudulent IDs, based on image checks and SOP logic".

Which findings reject a document is the context layer's: its entry says
(rejects_on: an Aadhaar card has no expiry to reject on; a passport rejects
when its printed details differ from its MRZ), and the case keeps which
entry and version decided (rejection.context). Settings' list
(auto_reject_on, chosen from REJECTABLE) is the general rule for a document
type the context layer has no entry for, or whose entry does not say; the
switch (auto_reject) is Settings' too. A finding rejects only when it was
found: its check row failed, asks for a look, or is noted. A rule switched
off on the rules card is not checked, so it never rejects.

Two kinds, judged at two moments (app._after_read):
  on the image (image_signs: a screen capture, a printed copy, a photo of a
     photo; altered: a field covered on purpose, a pasted portrait). These
     are judged before a bad photo is asked for again, because asking a
     fraudster for another photo only warns them.
  the rest (expired, under the age limit, the MRZ, the context layer's
     rules for the type, the AI's own review). These are judged only on a
     usable photo: a blurred read is not a reason to reject anyone.
Didit's decline rejects too when Settings says so (auto_reject_didit). It
lands after the upload, in the background.

The customer is told why for an SOP reason (expired, under age). For a
fraud reason they are told only that their identity could not be verified,
never what gave it away. Which findings count as fraud is the context
layer's fraud entry's (fraud_findings; FRAUD when none says), and the words
are its messages entry's (fincrime/customer_words); the rejection keeps
which entries and versions. The case closes as "Rejected" (closed.auto and
closed.rejected), with its reasons on the case (rejection). An analyst can
reopen it for a person (reopen), and a reopened case is not rejected again.
Nothing here calls a model: the reader's findings are already on the case.
"""
from fincrime import context as ctx, customer_words, photo_request
from fincrime.documents import id_scan

ACTOR = "AI screening rule"          # as id_screening.AUTO_ACTOR
REJECTABLE = ("expired", "under_age", "mrz_digits", "mrz_differs", "context", "ai_review", "altered", "image_signs")
DEFAULT_ON = ["expired", "mrz_differs", "image_signs"]
IMAGE = ("image_signs", "altered")                       # judged before a photo is asked for again
FRAUD = ("mrz_digits", "mrz_differs", "context", "ai_review", "altered", "image_signs", "didit")
FOUND = ("fail", "warn", "info")
RULE_LABEL = {k: label for k, label, _ in id_scan.RULES}
RULE_LABEL["didit"] = "Didit declined the document"
# The same findings in a few words, for lists ("what would reject it: expired, a screen capture or a copy").
SHORT = {"expired": "expired", "under_age": "under the age limit", "mrz_digits": "MRZ check digits that do not add up",
         "mrz_differs": "printed details that differ from the MRZ", "context": "breaks its type's rules",
         "ai_review": "fails the AI review", "altered": "signs of editing", "image_signs": "a screen capture or a copy"}


def _row(case, key):
    """The check row a rule wrote on this case, when the finding was found."""
    for c in case.get("checks") or []:
        label, detail = c.get("label", ""), c.get("detail", "")
        if c.get("state") not in FOUND:
            continue
        if ((key == "expired" and label == "Expiry" and detail.startswith("Expired on"))
                or (key == "under_age" and label == "Age")
                or (key == "mrz_digits" and label.startswith("MRZ check digits"))
                or (key == "mrz_differs" and label == "Printed fields against the MRZ")
                or (key == "context" and label == id_scan.CONTEXT_CHECK)
                or (key == "ai_review" and label == "AI document review")
                or (key == "altered" and label == id_scan.ALTERED_CHECK)
                or (key == "image_signs" and label == id_scan.IMAGE_CHECK)):
            return c
    return None


def chosen(settings):
    """The findings that reject on Settings (none when the switch is off)."""
    s = settings or {}
    if not s.get("auto_reject", True):
        return []
    on = s.get("auto_reject_on")
    return [k for k in REJECTABLE if k in (DEFAULT_ON if on is None else on)]


def rules_for(case, settings):
    """(the findings that reject this case's document, where that comes from):
    its context entry's rejects_on, cited ({entry, title, version, n}), or
    Settings' general rule ({"settings": True}) for a type with no entry that
    says. ([], None) when the switch is off."""
    if not (settings or {}).get("auto_reject", True):
        return [], None
    entry = ctx.decision_entry(case.get("read"))
    if entry and entry.get("rejects_on") is not None:
        return [k for k in REJECTABLE if k in entry["rejects_on"]], ctx.cite(entry)
    return chosen(settings), {"settings": True}


def everywhere(settings):
    """The findings that reject some document: any document entry's, and
    Settings' general rule; [] when the switch is off."""
    if not (settings or {}).get("auto_reject", True):
        return []
    keys = set(chosen(settings))
    for e in ctx.entries("document"):
        keys |= set(e.get("rejects_on") or [])
    return [k for k in REJECTABLE if k in keys]


def by_entry():
    """[(entry, its rejects_on)] for the document entries that say."""
    return [(e, e["rejects_on"]) for e in ctx.entries("document") if e.get("rejects_on") is not None]


def found(case, settings, keys=None):
    """[{rule, label, detail}]: the findings on this case that reject it
    (of `keys` only, when given); [] for a closed case, or one an analyst
    reopened from a rejection."""
    if case.get("status") == "closed" or (case.get("rejection") or {}).get("reopened"):
        return []
    out = []
    for key in rules_for(case, settings)[0]:
        if keys is not None and key not in keys:
            continue
        row = _row(case, key)
        if row:
            out.append({"rule": key, "label": RULE_LABEL[key], "detail": row.get("detail", "")})
    return out


def didit_found(case, settings):
    """Didit's decline as a reason, when Settings rejects on it."""
    idv = case.get("idv") or {}
    if (not (settings or {}).get("auto_reject", True) or not (settings or {}).get("auto_reject_didit")
            or idv.get("status") != "Declined" or case.get("status") == "closed" or (case.get("rejection") or {}).get("reopened")):
        return []
    why = [w.get("text") for w in idv.get("warnings") or [] if isinstance(w, dict) and w.get("declines") and w.get("text")]
    return [{"rule": "didit", "label": RULE_LABEL["didit"], "detail": "; ".join(why[:3]) or "Declined."}]


def fraud_rule(case=None):
    """(the findings that count as fraud, the fraud entry that says, or None
    when none does and FRAUD stands): the case's country's own entry first."""
    read = (case or {}).get("read") or {}
    codes = [ctx.country(read.get("issuing_country")), ctx.country((read.get("fields") or {}).get("nationality"))]
    found = [e for e in ctx.entries("fraud") if e.get("fraud_findings") is not None
             and ("*" in e["countries"] or any(c and c in e["countries"] for c in codes))]
    entry = sorted(found, key=lambda e: e["countries"] == ["*"])[0] if found else None
    return (tuple(entry["fraud_findings"]) if entry else FRAUD), entry


def is_fraud(case, reasons):
    keys, _ = fraud_rule(case)
    return any(r["rule"] in keys for r in reasons)


def message(case, reasons, settings=None):
    """What the customer reads, in the words of the context layer's messages
    entry: why, for an SOP reason; for a fraud reason, only that the identity
    could not be verified."""
    texts, lists, _ = customer_words.words(case.get("read"))
    doc = photo_request._doc_words(case.get("read"))
    if is_fraud(case, reasons):
        return customer_words.fill(texts["fraud"], document=doc)
    f = (case.get("read") or {}).get("fields") or {}
    said, parts = lists["reasons"], []
    for r in reasons:
        if r["rule"] == "expired":
            parts.append(customer_words.fill(said["expired"], date_of_expiry=f["date_of_expiry"]) if f.get("date_of_expiry")
                         else customer_words.fill(said["expired_undated"]))
        elif r["rule"] == "under_age":
            parts.append(customer_words.fill(said["under_age"], min_age=(settings or {}).get("min_age", 18)))
    return customer_words.fill(texts["rejected"], document=doc, reasons=photo_request._join(parts) or said["other"])


def reject(case, reasons, settings, at):
    """The case closed as Rejected by the rule, with its reasons and the
    customer's message."""
    source = {"settings": True} if reasons and reasons[0]["rule"] == "didit" else rules_for(case, settings)[1] or {"settings": True}
    under = (f"under the context layer's {source['title']} entry ({source['version']})" if source.get("entry")
             else "under Settings' general rule (no context entry says what rejects this document)")
    case["status"] = "closed"
    case["closed"] = {"outcome": "Rejected", "by": ACTOR, "at": at, "auto": True, "rejected": True,
                      "note": f"Rejected by the AI screening rule, {under}: " + "; ".join(r["label"] for r in reasons) + "."}
    _, fraud_entry = fraud_rule(case)
    words = customer_words.entry_for(case.get("read"))
    case["rejection"] = {"at": at, "reasons": reasons, "fraud": is_fraud(case, reasons),
                         "message": message(case, reasons, settings), "context": source,
                         "fraud_entry": ctx.cite(fraud_entry) if fraud_entry else None, "words": ctx.cite(words) if words else None}
    return case["rejection"]


def is_rejected(case):
    return case.get("status") == "closed" and bool((case.get("closed") or {}).get("rejected"))


def reopen(case, actor, at):
    """An analyst reopens a rejected case for a person: it is open again,
    the rejection kept with who reopened it, and it is not rejected again."""
    if not is_rejected(case):
        raise ValueError("Only a case the AI rejected can be reopened here.")
    case["rejection"].update(reopened={"by": actor, "at": at}, closed=case.pop("closed"))
    case["status"] = "open"
