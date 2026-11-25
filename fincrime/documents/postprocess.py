"""Post-processing: the AI's JSON, cleaned and checked by code, so that no
value is the AI's alone.

The reader (documents/id_scan) answers with JSON: the standard fields, every
other field the document prints (extra_fields: the context layer's list of
what each document prints is a guide, never the whole list), and the values
it worked out (derived). Then code:

  clean    before the checks run: a date the AI gave in the document's own
           format (14/03/1991, 14 MAR 1991, March 14, 1991) becomes
           YYYY-MM-DD, by the issuing country's convention (month first in
           the United States); the read keeps what the AI answered (as_read);
  derive   works out what it can itself: the holder's age, the days to
           expiry, the years from issue to expiry, the countries' ISO codes,
           the number without spaces, and from the MRZ its own number, dates,
           sex and nationality;
  compare  where the AI gave a derived value the code also works out, keeps
           the code's and the AI's beside it, marked agrees or differs;
  expect   holds the fields the context layer says the document prints to
           what was read, and lists those not read (a note: a page the photo
           does not show, or a field the AI missed).

The checks (id_scan.checks) then run on the cleaned read; process() is what
the case page and the export show: every value with where it came from. Code
only, no model call.
"""
import re
from datetime import date

from fincrime import context as ctx

DATE_FIELDS = ("date_of_birth", "date_of_issue", "date_of_expiry")
MONTHS = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1)}
SOURCE = {"printed": "Printed", "extra": "Printed, beyond the standard list", "mrz": "MRZ, read by code",
          "code": "Worked out by code", "ai": "Worked out by the AI"}

# What the code works out, and the names the AI may give the same value.
DERIVED = (("age", "Age (years)"), ("expires_in_days", "Days to expiry"), ("years_valid", "Years from issue to expiry"),
           ("issuing_country_code", "Issuing country (ISO code)"), ("nationality_code", "Nationality (ISO code)"),
           ("document_number_clean", "Document number, spaces removed"), ("mrz_document_number", "MRZ: document number"),
           ("mrz_date_of_birth", "MRZ: date of birth"), ("mrz_date_of_expiry", "MRZ: date of expiry"), ("mrz_sex", "MRZ: sex"),
           ("mrz_nationality", "MRZ: nationality"))
DERIVED_LABEL = dict(DERIVED)
_AI_NAMES = {"holder_age": "age", "age_years": "age", "current_age": "age", "validity_years": "years_valid",
             "validity_period_years": "years_valid", "years_of_validity": "years_valid", "validity_period": "years_valid",
             "issuing_country_iso3": "issuing_country_code", "issuing_country_iso": "issuing_country_code",
             "country_code": "issuing_country_code", "nationality_iso3": "nationality_code", "nationality_iso": "nationality_code",
             "days_to_expiry": "expires_in_days", "days_until_expiry": "expires_in_days"}
# A field the context layer lists, and the labels a read may give it.
_SAME_FIELD = {"documentnumber": ("passportno", "passportnumber", "licencenumber", "licensenumber", "dlnumber", "cardnumber",
                                  "idnumber", "number", "aadhaarnumber", "pan", "permanentaccountnumber"),
               "dateofexpiry": ("expirydate", "dateofexpiration", "expirationdate", "expires", "validuntil", "exp"),
               "dateofissue": ("issuedate", "dateofissuance", "issued", "iss"), "sex": ("gender",),
               "issuingauthority": ("authority", "issuedby"), "placeofissue": ("issuingauthority", "issuedat"),
               "fullname": ("name",), "givennames": ("givenname", "firstname", "firstandmiddlename"),
               "surname": ("lastname", "familyname"), "address": ("residence", "placeofresidence", "permanentaddress"),
               "fathersspousesname": ("fathersname", "nameoffather", "husbandsname", "spousesname", "nameofspouse")}


def _norm(text):
    return re.sub(r"[^a-z]", "", (text or "").lower())


def _ymd(y, m, d):
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def parse_date(text, month_first=False):
    """A date as a document prints it, or None: 1991-03-14, 14/03/1991 (03/14/1991
    when `month_first`, as in the US), 14.03.1991, 1991/03/14, 14 MAR 1991,
    14 MAR/MARS 1991, March 14, 1991. A day over 12 settles the order."""
    t = " ".join((text or "").upper().split())
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t) or re.fullmatch(r"(\d{4})[./](\d{1,2})[./](\d{1,2})", t)
    if m:
        return _ymd(*m.groups())
    m = re.fullmatch(r"(\d{1,2})[./ -](\d{1,2})[./ -](\d{4})", t)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), m.group(3)
        if a > 12 or (b <= 12 and not month_first):
            return _ymd(y, b, a)
        return _ymd(y, a, b)
    m = re.fullmatch(r"(\d{1,2})[ -]?([A-Z]{3})[A-Z]*\.?(?:/[A-Z]+\.?)?[ -]?(\d{4})", t)
    if m and m.group(2) in MONTHS:
        return _ymd(m.group(3), MONTHS[m.group(2)], m.group(1))
    m = re.fullmatch(r"([A-Z]{3})[A-Z]*\.? (\d{1,2}),? (\d{4})", t)
    if m and m.group(1) in MONTHS:
        return _ymd(m.group(3), MONTHS[m.group(1)], m.group(2))
    return None


def _month_first(read):
    return ctx.country((read or {}).get("issuing_country")) == "USA"


def clean(read):
    """The read's dates turned into YYYY-MM-DD where the AI gave them in the
    document's own format; what the AI answered is kept in read["as_read"].
    Returns [{key, from, to}]. A date that cannot be read is left as it was
    (the expiry check says it is not a date it can read)."""
    if not read:
        return []
    f, changed = read.get("fields") or {}, []
    for key in DATE_FIELDS:
        value = (f.get(key) or "").strip()
        if not value or re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            continue
        d = parse_date(value, _month_first(read))
        if d:
            f[key] = d.isoformat()
            read.setdefault("as_read", {})[key] = value
            changed.append({"key": key, "from": value, "to": f[key]})
    return changed


def _iso(text):
    try:
        return date.fromisoformat((text or "").strip()[:10])
    except ValueError:
        return None


def _code_values(read, today):
    """{name: (value, how)}: what code works out from the read."""
    from fincrime.documents import id_scan, ocr          # id_scan imports this module
    f = read.get("fields") or {}
    out = {}
    dob, issued, expires = _iso(f.get("date_of_birth")), _iso(f.get("date_of_issue")), _iso(f.get("date_of_expiry"))
    if dob:
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        out["age"] = (str(age), f"from the date of birth, on {today.isoformat()}")
    if expires:
        days = (expires - today).days
        out["expires_in_days"] = (str(days), "expired" if days < 0 else f"until {expires.isoformat()}")
    if issued and expires:
        out["years_valid"] = (f"{(expires - issued).days / 365.25:.1f}", "from the dates of issue and expiry")
    for name, raw in (("issuing_country_code", read.get("issuing_country")), ("nationality_code", f.get("nationality"))):
        code = ctx.country(raw)
        if code:
            out[name] = (code, f"from \"{raw}\"")
    number = f.get("document_number") or ""
    plain = re.sub(r"[\s-]", "", number).upper()
    if plain and plain != number:
        out["document_number_clean"] = (plain, "spaces and dashes removed")
    mrz = read.get("mrz") or []
    if len(mrz) == 2:
        parsed = ocr.parse(*id_scan._td3(mrz))
        if parsed:
            how = "from the MRZ: its check digits " + ("add up" if parsed["valid"] else "do not add up")
            m = parsed["fields"]
            for name, key in (("mrz_document_number", "number"), ("mrz_date_of_birth", "dob"), ("mrz_date_of_expiry", "expiry"),
                              ("mrz_sex", "sex"), ("mrz_nationality", "nationality")):
                if m.get(key):
                    out[name] = (m[key], how)
    return out


def _ai_name(name):
    key = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")
    return _AI_NAMES.get(key, key)


def _agrees(name, code, ai):
    if name in ("age", "expires_in_days"):
        digits = re.search(r"-?\d+", ai or "")
        return bool(digits) and abs(int(digits.group()) - int(code)) <= (1 if name == "expires_in_days" else 0)
    if name == "years_valid":
        number = re.search(r"\d+(?:\.\d+)?", ai or "")
        return bool(number) and abs(float(number.group()) - float(code)) <= 0.15
    if name.startswith("mrz_date"):
        return (_iso(ai) or parse_date(ai)) == _iso(code)
    return _norm(ai) == _norm(code) or ctx.country(ai) == code


def _expected(read, have):
    """The context layer's list of what the document prints, held to the
    labels read: {entry, title, listed, missing}, or None without a list."""
    entry = next((e for e in ctx.document_entries(read.get("document_type"), read.get("issuing_country")) if e.get("fields")), None)
    if not entry:
        return None
    missing = []
    for name in entry["fields"]:
        n = _norm(name)
        alike = {n, *_SAME_FIELD.get(n, ())}
        if not any(a == h or (len(a) > 4 and len(h) > 4 and (a in h or h in a)) for a in alike for h in have):
            missing.append(name)
    return {"entry": entry["id"], "title": entry["title"], "listed": len(entry["fields"]), "missing": missing}


def process(read, today=None):
    """The read, post-processed: {fields, extra, derived, ai_only, cleaned,
    expected, counts, ai_json, json}. None without a read."""
    if not read:
        return None
    from fincrime.documents import id_scan
    today = today or date.today()
    f, as_read = read.get("fields") or {}, read.get("as_read") or {}
    fields = [{"key": k, "label": label, "value": f[k], "source": "printed", "as_read": as_read.get(k, "")}
              for k, label in id_scan.FIELDS if f.get(k)]
    extra = [{"label": x["label"], "value": x["value"], "source": "extra"} for x in read.get("extra_fields") or []]
    code = _code_values(read, today)
    ai = {}
    for x in read.get("derived") or []:
        ai.setdefault(_ai_name(x.get("name")), x)
    derived = []
    for name, label in DERIVED:
        if name not in code:
            continue
        value, how = code[name]
        theirs = ai.get(name)
        derived.append({"name": name, "label": label, "value": value, "how": how,
                        "source": "mrz" if name.startswith("mrz_") else "code",
                        "ai": theirs["value"] if theirs else "", "agrees": _agrees(name, value, theirs["value"]) if theirs else None})
    ai_only = [{"name": x.get("name", ""), "value": x.get("value", ""), "from": x.get("from", ""), "source": "ai"}
               for key, x in ai.items() if key not in code]
    have = {_norm(r["label"]) for r in fields} | {_norm(r["label"]) for r in extra}
    have |= {_norm(r["key"]) for r in fields}
    expected = _expected(read, have) if read.get("document_type") not in (None, "", "Not an identity document") else None
    cleaned = [{"key": k, "label": id_scan.FIELD_LABEL.get(k, k), "from": v, "to": f.get(k, "")} for k, v in as_read.items()]
    counts = {"fields": len(fields), "extra": len(extra), "code": len(derived), "ai_only": len(ai_only),
              "agree": sum(1 for d in derived if d["agrees"] is True), "differ": sum(1 for d in derived if d["agrees"] is False),
              "cleaned": len(cleaned), "missing": len((expected or {}).get("missing") or [])}
    ai_json = {"document_type": read.get("document_type", ""), "issuing_country": read.get("issuing_country", ""),
               "fields": {k: as_read.get(k, f.get(k, "")) for k, _ in id_scan.FIELDS if f.get(k)},
               "extra_fields": read.get("extra_fields") or [], "derived": read.get("derived") or [], "mrz": read.get("mrz") or [],
               "uncertain": read.get("uncertain") or []}
    out_json = {"document_type": read.get("document_type", ""), "issuing_country": read.get("issuing_country", ""),
                "fields": {r["key"]: {"value": r["value"], "source": "printed", **({"as_read": r["as_read"]} if r["as_read"] else {})}
                           for r in fields},
                "extra_fields": [{"label": r["label"], "value": r["value"], "source": "printed"} for r in extra],
                "derived": {d["name"]: {"value": d["value"], "by": "code", "how": d["how"],
                                        **({"ai_value": d["ai"], "ai_agrees": d["agrees"]} if d["ai"] else {})} for d in derived},
                "derived_by_ai": {x["name"]: {"value": x["value"], "from": x["from"], "checked_by_code": False} for x in ai_only},
                "not_read": (expected or {}).get("missing") or []}
    return {"at": today.isoformat(), "fields": fields, "extra": extra, "derived": derived, "ai_only": ai_only, "cleaned": cleaned,
            "expected": expected, "counts": counts, "ai_json": ai_json, "json": out_json}


def row(processed):
    """The checklist's line for the post-processing: (state, detail)."""
    if not processed:
        return "na", "Not run: nothing was read."
    c = processed["counts"]
    parts = [f"{c['fields']} standard field{'s' if c['fields'] != 1 else ''}"
             + (f" and {c['extra']} more printed" if c["extra"] else "") + " read"]
    if c["cleaned"]:
        parts.append(f"{c['cleaned']} date{'s' if c['cleaned'] != 1 else ''} turned into YYYY-MM-DD")
    parts.append(f"{c['code']} value{'s' if c['code'] != 1 else ''} worked out by code"
                 + (f" ({c['agree']} of the AI's agree" + (f", {c['differ']} differ{'s' if c['differ'] == 1 else ''}" if c["differ"] else "") + ")"
                    if c["agree"] or c["differ"] else ""))
    if c["missing"]:
        parts.append(f"not read, though the context layer lists it: {', '.join(processed['expected']['missing'])}")
    return ("info" if c["differ"] or c["missing"] else "ok"), "; ".join(parts) + "."
