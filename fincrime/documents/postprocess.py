"""Post-processing: the AI's JSON, cleaned and checked by code, so that no
value is the AI's alone.

The reader (documents/id_scan) answers with JSON: the standard fields, every
other field the document prints (extra_fields: the context layer's list of
what each document prints is a guide, never the whole list), and the values
it worked out (derived). Then code:

  clean    before the checks run: a date the AI gave in the document's own
           format (14/03/1991, 14 MAR 1991, March 14, 1991) becomes
           YYYY-MM-DD; the read keeps what the AI answered (as_read). Each
           date is held to how the AI says it was printed (dates_as_printed):
           a print that reads two ways (03/04/1991: 3 April or 4 March) is
           put in order by the MRZ, else by another date on the document with
           a day over 12, else by the context layer's date_order for the
           document (or for the country's other documents); when none of
           them says, the date is marked unsure (read["date_order"]) and the
           check "Printed dates" sends the case to a person, never a guess;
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
DATE_LABEL = {"date_of_birth": "Date of birth", "date_of_issue": "Date of issue", "date_of_expiry": "Date of expiry"}
ORDERS = ("day first", "month first")             # a context entry's date_order
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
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


def _numbers(text):
    """(first, second, year) of a date printed in numbers, day and month in
    either order (03/04/1991, 03.04.1991, 03 04 1991); None otherwise."""
    m = re.fullmatch(r"(\d{1,2})([./ -])(\d{1,2})\2(\d{4})", " ".join((text or "").split()))
    return (int(m.group(1)), int(m.group(3)), int(m.group(4))) if m else None


def readings(text):
    """The dates a printed date can be: [] when code cannot read it, one for
    most, two (day first, then month first) when the day and the month are
    both 12 or less and differ (03/04/1991)."""
    n = _numbers(text)
    if not n:
        d = parse_date(text)
        return [d] if d else []
    a, b, y = n
    return list(dict.fromkeys(d for d in (_ymd(y, b, a), _ymd(y, a, b)) if d))


def known_order(read):
    """What the context layer says of the order of the document's dates:
    (order, entry), its own entry first, then the country's other document
    entries (the country's convention); ("", None) when none says."""
    read = read or {}
    code = ctx.country(read.get("issuing_country"))
    own = ctx.document_entries(read.get("document_type"), read.get("issuing_country")) if read.get("document_type") else []
    country_wide = [e for e in ctx.entries("document") if code and code in e["countries"]]
    for e in own + country_wide:
        if e.get("date_order"):
            return e["date_order"], e
    return "", None


def _mrz_dates(read):
    """{key: date} of the MRZ's dates whose check digit adds up."""
    from fincrime.documents import id_scan, ocr          # id_scan imports this module
    mrz = read.get("mrz") or []
    parsed = ocr.parse(*id_scan._td3(mrz)) if len(mrz) == 2 else None
    if not parsed:
        return {}
    out = {}
    for key, name in (("date_of_birth", "dob"), ("date_of_expiry", "expiry")):
        d = _iso(parsed["fields"].get(name))
        if d and parsed["checks"].get(name):
            out[key] = d
    return out


def _order_from_others(printed, key):
    """("day first" | "month first", the other date's key, its print) from
    another date on the document printed in numbers with a day over 12."""
    for other, text in printed.items():
        n = _numbers(text) if other != key else None
        if n and (n[0] > 12) != (n[1] > 12):
            return ("day first" if n[0] > 12 else "month first"), other, text
    return None


def say(d):
    """14 March 1991."""
    return f"{d.day} {d.strftime('%B')} {d.year}"


def clean(read):
    """The read's dates as YYYY-MM-DD, each held to how the AI says the
    document prints it. What the AI answered is kept in read["as_read"]
    when code changes it; a date whose day and month could be either way is
    put in order or marked unsure, in read["date_order"] ({key, label,
    printed, readings, value, order, by, unsure, detail}). Returns [{key,
    from, to}]. A date code cannot read is left as the AI gave it (the
    expiry check says when it is not a date)."""
    if not read:
        return []
    f, changed = read.get("fields") or {}, []
    given = read.get("dates_as_printed") or {}
    printed = {}
    for key in DATE_FIELDS:
        value, text = (f.get(key) or "").strip(), str(given.get(key) or "").strip()
        if not text and value and not _ISO.fullmatch(value):
            text = value                            # the AI gave the date as printed, not as YYYY-MM-DD
        if text:
            printed[key] = text
    order, entry = known_order(read)
    mrz, found = _mrz_dates(read), []

    def put(key, d, value, text):
        if d.isoformat() != value:
            f[key] = d.isoformat()
            read.setdefault("as_read", {})[key] = value or text
            changed.append({"key": key, "from": value or text, "to": f[key]})

    for key, text in printed.items():
        value = (f.get(key) or "").strip()
        ai = _iso(value) if _ISO.fullmatch(value) else None
        options = readings(text)
        if not options:
            continue                                # a print code cannot read (a month in another language): the AI's stands
        label = DATE_LABEL[key]
        rec = {"key": key, "label": label, "printed": text, "readings": [d.isoformat() for d in options], "value": "", "order": "",
               "by": "", "unsure": False, "detail": ""}
        if len(options) == 1:
            if ai and ai != options[0]:             # the AI's two answers disagree: neither is taken for it
                found.append(dict(rec, value=value, unsure=True,
                                  detail=f"{label}: the AI gave {value}, but read the print as {text}, which is {say(options[0])}: "
                                         "check it against the image."))
            else:
                put(key, options[0], value, text)
            continue
        day_first, month_first = options
        pick, by = None, ""
        if mrz.get(key) in options:
            pick, by = mrz[key], "the MRZ (its check digit adds up)"
        elif _order_from_others(printed, key):
            o, other, other_text = _order_from_others(printed, key)
            pick, by = (day_first if o == "day first" else month_first), f"the {DATE_LABEL[other].lower()} on the same document, printed {other_text}"
        elif order:
            pick = day_first if order == "day first" else month_first
            by = f"the context entry {entry['title']} (v{entry.get('n', 1)}): dates {order}"
            rec["entry"] = ctx.cite(entry)
        if pick:
            put(key, pick, value, text)
            found.append(dict(rec, value=pick.isoformat(), order="day first" if pick == day_first else "month first", by=by))
            continue
        guess = ai if ai else day_first             # kept so the other checks can run; marked unsure, so a person looks
        if not ai:
            put(key, guess, value, text)
        taken = (f"so the AI's {say(guess)} is a guess" if guess in options else f"and the AI's {value} is neither")
        found.append(dict(rec, value=guess.isoformat(), unsure=True,
                          detail=f"{label} printed {text}: {say(day_first)} if the day comes first, {say(month_first)} if the month "
                                 "does. Nothing settles it (no MRZ date, no other date on the document with a day over 12, no date "
                                 f"order in the context layer for this document or country), {taken}: check the image or ask the "
                                 "customer."))
    read["date_order"] = found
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
    orders = {d["key"]: d for d in read.get("date_order") or []}
    fields = [{"key": k, "label": label, "value": f[k], "source": "printed", "as_read": as_read.get(k, ""), "order": orders.get(k)}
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
    cleaned = [{"key": k, "label": id_scan.FIELD_LABEL.get(k, k), "from": v, "to": f.get(k, ""), "by": (orders.get(k) or {}).get("by", "")}
               for k, v in as_read.items()]
    counts = {"fields": len(fields), "extra": len(extra), "code": len(derived), "ai_only": len(ai_only),
              "agree": sum(1 for d in derived if d["agrees"] is True), "differ": sum(1 for d in derived if d["agrees"] is False),
              "cleaned": len(cleaned), "missing": len((expected or {}).get("missing") or []),
              "ordered": sum(1 for d in orders.values() if not d["unsure"]), "unsure_dates": sum(1 for d in orders.values() if d["unsure"])}
    ai_json = {"document_type": read.get("document_type", ""), "issuing_country": read.get("issuing_country", ""),
               "fields": {k: as_read.get(k, f.get(k, "")) for k, _ in id_scan.FIELDS if f.get(k)},
               **({"dates_as_printed": read["dates_as_printed"]} if read.get("dates_as_printed") else {}),
               "extra_fields": read.get("extra_fields") or [], "derived": read.get("derived") or [], "mrz": read.get("mrz") or [],
               "uncertain": read.get("uncertain") or []}

    def _order_json(d):
        if not d:
            return {}
        return {"printed": d["printed"], "reads_as": d["readings"],
                **({"unsure": True} if d["unsure"] else {"order": d["order"], "settled_by": d["by"]})}
    out_json = {"document_type": read.get("document_type", ""), "issuing_country": read.get("issuing_country", ""),
                "fields": {r["key"]: {"value": r["value"], "source": "printed", **({"as_read": r["as_read"]} if r["as_read"] else {}),
                                      **_order_json(r["order"])}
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
    if c.get("ordered"):
        parts.append(f"{c['ordered']} date{'s' if c['ordered'] != 1 else ''} that could be read two ways put in order by "
                     + "; ".join(sorted({d['order']['by'] for d in processed['fields'] if d.get('order') and not d['order']['unsure']})))
    if c.get("unsure_dates"):
        parts.append(f"{c['unsure_dates']} date{'s' if c['unsure_dates'] != 1 else ''} whose day and month could be either way: unsure")
    parts.append(f"{c['code']} value{'s' if c['code'] != 1 else ''} worked out by code"
                 + (f" ({c['agree']} of the AI's agree" + (f", {c['differ']} differ{'s' if c['differ'] == 1 else ''}" if c["differ"] else "") + ")"
                    if c["agree"] or c["differ"] else ""))
    if c["missing"]:
        parts.append(f"not read, though the context layer lists it: {', '.join(processed['expected']['missing'])}")
    return ("info" if c["differ"] or c["missing"] or c.get("unsure_dates") else "ok"), "; ".join(parts) + "."
