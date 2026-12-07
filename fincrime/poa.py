"""The customer's proof of address, as the client's SOP has it checked in Data
Confirming: read by the AI, then held by code to the context layer's rules
entry "Proof of address" (poa_required, poa_max_months,
restricted_countries), which the case cites.

  accepted   readable, a proof of address, issued within poa_max_months, in
             the ID's name, not issued in a restricted country. An ID from a
             restricted country with such a proof of address goes on as
             usual (the SOP's note).
  resubmit   too old, unreadable or cut off, not a proof of address, in
             another name, or issued in a restricted country while the ID is
             not: the customer is asked for another one, in the words of the
             messages entry (A proof of address we could not accept).
  escalate   the ID and the proof of address both from a restricted country:
             to the escalation PIC (fincrime/escalation, kind restricted).
  fraud      signs that it was edited: escalated like a fake ID.

With poa_required, no case closes (by itself, or by a person approving it)
until a proof of address is accepted; screening does not wait for it. The AI
only reads: every decision above is code, on what it read. In the demo the
case page stands in for the customer (an upload, or a drawn sample bill for a
sample ID: recent, old, or issued in a restricted country).
"""
import base64
import time
from datetime import date

from fincrime import benchmark, context as ctx, customer_words, decision_rules
from fincrime.documents import id_scan, raster, svg_cards
from fincrime.engines import ai_agent
from fincrime.utils import dates

KEYS = ("poa_required", "poa_max_months", "restricted_countries")
DEFAULTS = {"poa_required": False, "poa_max_months": 6, "restricted_countries": []}
DOC_TYPES = ("Utility bill", "Bank or card statement", "Tax or government letter", "Tenancy agreement", "Other proof of address",
             "Not a proof of address")
PROBLEMS = ("blurred", "glare", "cut off", "covered", "too dark", "low resolution")

SYSTEM = """You read one photo or scan of a proof of address (a utility bill, a bank or card statement, a tax or government letter, a tenancy agreement) for a KYC onboarding team. Transcribe what is printed; never guess, and leave a field empty when it is not printed or cannot be read.
- holder_name: the account holder's or addressee's name exactly as printed.
- address: the residential or service address printed for the holder, as printed (not the issuer's own address).
- country: the country of that address, in English (from the address, the postcode format or the issuer), else empty.
- issued_on: the statement, bill or letter date as YYYY-MM-DD; issued_on_as_printed: the same date exactly as printed.
- issuer: the company or authority that issued it.
- altered: true only when something looks deliberately changed or hidden (text pasted over, a covered field, fonts that change within a field). A SPECIMEN watermark or a "not a real document" line is a note, not editing.
- readable: false when the name, the address or the date cannot be read; problems: what is wrong with the photo.
- note: one short sentence on anything a reviewer should know, else empty."""

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["document_type", "readable", "problems", "holder_name", "address", "country", "issued_on", "issued_on_as_printed",
                 "issuer", "altered", "note"],
    "properties": {
        "document_type": {"type": "string", "enum": list(DOC_TYPES)},
        "readable": {"type": "boolean"},
        "problems": {"type": "array", "items": {"type": "string", "enum": list(PROBLEMS)}},
        "holder_name": {"type": "string"}, "address": {"type": "string"}, "country": {"type": "string"},
        "issued_on": {"type": "string"}, "issued_on_as_printed": {"type": "string"}, "issuer": {"type": "string"},
        "altered": {"type": "boolean"}, "note": {"type": "string"},
    },
}


def rules(case=None):
    """The proof-of-address rules for the case. The restricted countries are
    the entry's own list, else the sanctioned and prohibited places
    (fincrime/places)."""
    entry = decision_rules.rules_entry(case, KEYS)
    out = dict(DEFAULTS)
    if entry:
        out.update({k: entry[k] for k in KEYS if entry.get(k) is not None})
    if not (entry and entry.get("restricted_countries") is not None):
        from fincrime import places                 # the client's list of places (places imports decision_rules too)
        out["restricted_countries"] = places.countries(case)
    out["_entry"] = ctx.cite(entry) if entry else None
    out["_body"] = ctx.for_ai(entry["body"]) if entry else ""         # what the AI reading a POA is given
    return out


def accepted(case):
    return (case.get("poa") or {}).get("outcome") == "accepted"


def waiting(case):
    """Does the case wait on a proof of address (required, none accepted yet)?
    Not an owner's ID on a business (fincrime/kyb): the business's own
    documents prove its address."""
    return (case.get("status") != "closed" and not case.get("business") and rules(case)["poa_required"] and not accepted(case)
            and id_scan_is_id(case.get("read")))


def id_scan_is_id(read):
    return bool(read) and read.get("document_type") not in (None, "", "Not an identity document")


def read(jpeg, model_id=None, catalogue=None, case=None, instructions=""):
    """(read, used, error): the AI's read of the image, as id_scan reads an
    ID. `instructions`: Settings' own for this reader (empty: SYSTEM)."""
    offered = id_scan.models(catalogue)
    model = next((m for m in offered if m["id"] == (model_id or id_scan.DEFAULT_MODEL)), offered[0])
    if not id_scan.model_ready():
        return None, None, "No model is configured (LLM_FOUNDRY_KEY): the proof of address was not read."
    body = rules(case)["_body"]
    system = ((instructions or "").strip() or SYSTEM) + ("\n\nThe client's rules for a proof of address (for context; you only read):\n" + body if body else "")
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.b64encode(jpeg).decode("ascii")}},
               {"type": "text", "text": f"Read this proof of address. Today is {date.today().isoformat()}."}]
    started = time.monotonic()
    try:
        got, t_in, t_out = benchmark.call(model, content, system, SCHEMA)
    except Exception as exc:                        # the case shows the reason
        return None, None, f"{model['label']} could not read the proof of address: {type(exc).__name__}: {str(exc)[:200]}"
    price_in, price_out = model["price"]
    out = {k: (got.get(k) if isinstance(got.get(k), bool) else str(got.get(k) or "").strip()) for k in SCHEMA["properties"]
           if k != "problems"}
    out["problems"] = [p for p in got.get("problems") or [] if p in PROBLEMS]
    out["readable"] = got.get("readable") is not False
    out["altered"] = got.get("altered") is True
    out["issued_on"] = _iso(out.get("issued_on"))
    return out, {"model": model["id"], "label": model["label"], "tokens_in": t_in, "tokens_out": t_out,
                 "cost": round((t_in * price_in + t_out * price_out) / 1e6, 4), "seconds": round(time.monotonic() - started, 1)}, ""


def _iso(text):
    d = dates.parse((text or "")[:10] + " 00:00:00") if text else None
    return d.strftime("%Y-%m-%d") if d else ""


def _months_between(earlier, later):
    return (later.year - earlier.year) * 12 + (later.month - earlier.month) - (1 if later.day < earlier.day else 0)


def _id_name(case):
    f = (case.get("read") or {}).get("fields") or {}
    return f.get("full_name") or " ".join(x for x in (f.get("given_names"), f.get("surname")) if x)


def id_countries(case):
    read = case.get("read") or {}
    return {c for c in (ctx.country(read.get("issuing_country")), ctx.country((read.get("fields") or {}).get("nationality"))) if c}


def assess(case, got, today=None):
    """What the rules make of a read: {outcome, rows [{label, state, detail}],
    problems (the customer's words), message, rules}."""
    r = rules(case)
    today = today or date.today()
    rows, problems = [], []
    months = r["poa_max_months"]
    if got is None:
        return {"outcome": "error", "rows": [], "problems": [], "message": "", "rules": r["_entry"]}
    is_poa = got.get("document_type") != "Not a proof of address"
    rows.append({"label": "A proof of address", "state": "ok" if is_poa else "fail",
                 "detail": got.get("document_type") or "-"})
    if not is_poa:
        problems.append("it is not a proof of address")
    readable = got.get("readable") and not got.get("problems")
    rows.append({"label": "Fully legible, not cropped", "state": "ok" if readable else "fail",
                 "detail": "Yes." if readable else ", ".join(got.get("problems") or []) or "Not readable."})
    if not readable:
        problems.append("we could not read all of it (" + (", ".join(got.get("problems") or []) or "unreadable") + ")")
    issued = dates.parse(got["issued_on"] + " 00:00:00") if got.get("issued_on") else None
    if not issued:
        rows.append({"label": f"Issued within {months} months", "state": "fail", "detail": "No date read."})
        problems.append("we could not find the date it was issued")
    else:
        age = _months_between(issued.date(), today)
        ok = 0 <= age < months or (age == months and issued.date().day >= today.day)
        rows.append({"label": f"Issued within {months} months", "state": "ok" if ok else "fail",
                     "detail": f"Issued {got['issued_on']}" + ("" if ok else f": older than {months} months.")})
        if not ok:
            problems.append(f"it was issued on {got['issued_on']}, more than {months} months ago")
    name = _id_name(case)
    same = ai_agent.poa_name_verdict(name, {"surname": got.get("holder_name", ""), "given_names": ""}) if name else None
    rows.append({"label": "In the ID's name", "state": "ok" if same else "fail" if same is False else "warn",
                 "detail": f"{got.get('holder_name') or 'No name read'} against the ID's {name or 'name (not read)'}."})
    if same is False:
        problems.append("it is in another name")
    poa_country = ctx.country(got.get("country"))
    restricted = set(r["restricted_countries"])
    poa_restricted = poa_country in restricted
    id_restricted = bool(id_countries(case) & restricted)
    rows.append({"label": "Not issued in a restricted country", "state": "fail" if poa_restricted else "ok" if poa_country else "warn",
                 "detail": (ctx.country_name(poa_country) if poa_country else "Country not read")
                 + (": on the restricted list." if poa_restricted else ".")
                 + (" The ID is from a restricted country too." if id_restricted and poa_restricted
                    else " The ID is from a restricted country: a proof of address from elsewhere lets it go on." if id_restricted else "")})
    rows.append({"label": "No sign of editing", "state": "fail" if got.get("altered") else "ok",
                 "detail": got.get("note") or ("Something looks changed or covered." if got.get("altered") else "None seen.")})
    if got.get("altered"):
        outcome = "fraud"
    elif poa_restricted and id_restricted:
        outcome = "escalate"
    else:
        if poa_restricted:
            problems.append("it was issued in a country we cannot accept a proof of address from")
        outcome = "resubmit" if problems else "accepted"
    message = ""
    if outcome == "resubmit":
        texts, _, _ = customer_words.words(case.get("read"))
        message = customer_words.fill(texts["poa"], problems="; ".join(problems), months=months)
    return {"outcome": outcome, "rows": rows, "problems": problems, "message": message, "rules": r["_entry"]}


def record(case, got, used, error, image, filename, actor, at, today=None):
    """The proof of address on the case: the one before kept in history."""
    before = case.get("poa")
    found = assess(case, got, today) if not error else {"outcome": "error", "rows": [], "problems": [], "message": "",
                                                       "rules": rules(case)["_entry"]}
    entry = {"at": at, "by": actor, "image": image, "file": (filename or "proof of address")[:120], "read": got, "model": used,
             "error": error, **found}
    entry["history"] = ([{k: v for k, v in before.items() if k != "history"}] + (before.get("history") or [])) if before else []
    case["poa"] = entry
    return entry


def reasons(entry):
    """The escalation reasons a proof of address gives (fraud or restricted)."""
    if entry["outcome"] == "fraud":
        return [{"rule": "poa", "label": "The proof of address shows signs of editing",
                 "detail": (entry.get("read") or {}).get("note", "")}]
    return [{"rule": "restricted", "label": "The ID and the proof of address are both from a restricted country",
             "detail": next((r["detail"] for r in entry["rows"] if r["label"] == "Not issued in a restricted country"), "")}]


# ── sample bills for the demo (a sample ID's case only) ──────────────────────
SAMPLE_KINDS = {"recent": "A recent bill at the ID's address", "old": "A bill 8 months old",
                "restricted": "A bill issued in Russia"}


def sample_png(sample, kind, today=None):
    """A drawn bill for a sample ID's holder (SPECIMEN, "not a real document"),
    as the PNG an upload would be; None for a kind it does not draw."""
    if kind not in SAMPLE_KINDS or not sample:
        return None
    today = today or date.today()
    issued = today.replace(day=1) if kind != "old" else _months_back(today, 8)
    address, country = sample.get("address", ""), (sample.get("nationality") or "US")
    if kind == "restricted":
        address, country = "ul. Tverskaya 12, kv. 45, Moscow, 125009", "RU"
    case = {"client": {"legal_name": sample["name"], "nationality": sample.get("nationality", ""), "gender": sample.get("gender", ""),
                       "dob": sample.get("dob", ""), "id_number": sample.get("number") or "00000000", "address": address},
            "created_at": today.isoformat() + " 09:00:00",
            "documents": [{"kind": "utility_bill", "quality": "ok", "side": "front", "issued_on": issued.isoformat(), "country": country}]}
    return raster.svg_to_png(svg_cards.render(case, case["documents"][0]), zoom=1.5)


def _months_back(day, n):
    y, m = divmod(day.year * 12 + day.month - 1 - n, 12)
    return date(y, m + 1, min(day.day, 28))
