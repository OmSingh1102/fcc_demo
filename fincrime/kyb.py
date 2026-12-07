"""KYB, a thin slice: a business onboarded on its company register extract.

The meeting asked for KYB beside KYC. The steps are the ID flow's, and the
knowledge is the context layer's, as for a person:

  read     the AI reads the extract (or a certificate of incorporation): the
           company's name, number, status, incorporation date, registered
           office, its officers and its owners (persons with significant
           control), each owner's share as printed. It is given the context
           layer's company entries (kind "company") beside its instructions.
  checks   code holds the read to the country's company entry: the number's
           format, the status (a dissolved company cannot be onboarded), the
           incorporation date. The entry's owner_threshold says who must be
           identified: every owner over it (25% in the UK and the EU); when
           nobody is over it, the senior managing official (the first
           director) instead.
  owners   each owner's and officer's name is screened on the watchlist
           straight from the register, before any ID arrives; then each
           owner who must be identified sends an ID, which goes through the
           ID flow as any customer's (a case of its own, linked here). The ID
           must name the owner the register lists (the name, and the month
           and year of birth the register prints).
  decide   an analyst approves the business once every owner's ID case is
           closed clear, or rejects it at any time; the decision is sent to
           the client's systems (fincrime/outbound) like a case's.

Not in this slice: a company that owns the company (its own owners are not
looked up), the registry's own API (the extract is read from the image),
and screening the company's name: the stand-in watchlist holds people only,
so the page says the company name was not screened rather than "no match".

Nothing here touches the store; the model is called only by read().
"""
import base64
import calendar
import re
import time
from datetime import date

from fincrime import benchmark, context as ctx

KIND = "business"
DOC_TYPES = ("Company register extract", "Certificate of incorporation")
NOT_COMPANY = "Not a company document"
# A status that cannot be onboarded: the company entry's bad_status (the country's own, else the every-country one); these when none says.
BAD_STATUS = ("dissolved", "liquidation", "struck off", "removed", "administration", "closed", "inactive")
TITLES = {"MR", "MRS", "MS", "MISS", "MX", "DR", "SIR", "DAME", "LORD", "LADY"}
DEFAULT_THRESHOLD = 25
NEW_MONTHS = 3            # with no company entry that says (new_company_months): under this, a note for the analyst

SYSTEM = """You read a company document for a bank's KYB check: a company register extract (a registry's overview of a
company, with its officers and its owners, called persons with significant control or beneficial owners) or a
certificate of incorporation. Transcribe what is printed; never guess or fill in.

- document_type: what it is; "Not a company document" when it is not one.
- company_name, company_number, country (the registry's country, in English), company_type, company_status (as
  printed, such as Active or Dissolved on 14 June 2024), incorporated (YYYY-MM-DD), registered_office (one line).
- officers: each director or secretary: name as printed, role, born (YYYY-MM when only the month and year are printed,
  YYYY-MM-DD for a full date, "" when none), nationality.
- owners: each person with significant control or beneficial owner: name as printed, born as above, nationality,
  share (the nature of control as printed, such as "more than 25% but not more than 50%" or "75% or more"), and kind:
  "company" when the owner is a company, else "person".
- readable: false when the main details cannot be read; problems: what spoils the image.
- note: anything an analyst should know (a stamp, a crossed-out line), in one sentence, or ""."""

_PERSON = {"type": "object", "additionalProperties": False, "required": ["name", "role", "born", "nationality"],
           "properties": {"name": {"type": "string"}, "role": {"type": "string"}, "born": {"type": "string"},
                          "nationality": {"type": "string"}}}
_OWNER = {"type": "object", "additionalProperties": False, "required": ["name", "born", "nationality", "share", "kind"],
          "properties": {"name": {"type": "string"}, "born": {"type": "string"}, "nationality": {"type": "string"},
                         "share": {"type": "string"}, "kind": {"type": "string", "enum": ["person", "company"]}}}
SCHEMA = {"type": "object", "additionalProperties": False,
          "required": ["document_type", "company_name", "company_number", "country", "company_type", "company_status",
                       "incorporated", "registered_office", "officers", "owners", "readable", "problems", "note"],
          "properties": {"document_type": {"type": "string", "enum": list(DOC_TYPES) + [NOT_COMPANY]},
                         "company_name": {"type": "string"}, "company_number": {"type": "string"}, "country": {"type": "string"},
                         "company_type": {"type": "string"}, "company_status": {"type": "string"},
                         "incorporated": {"type": "string"}, "registered_office": {"type": "string"},
                         "officers": {"type": "array", "items": _PERSON}, "owners": {"type": "array", "items": _OWNER},
                         "readable": {"type": "boolean"}, "problems": {"type": "array", "items": {"type": "string"}},
                         "note": {"type": "string"}}}


# ── the context layer's company entries ──────────────────────────────────────

def entries():
    return ctx.entries("company")


def reader_block():
    lines = [f"- {e['title']}: {e['reader_note']}" for e in entries() if "reader" in e["used_by"] and e.get("reader_note")]
    return (f"\n\n## What the team knows about company documents (context layer {ctx.version()})\n" + "\n".join(lines)) if lines else ""


def entry_for(read):
    """The company entry for this document: its country's own, else an
    every-country one; None when there is none."""
    if not read or read.get("document_type") == NOT_COMPANY:
        return None
    code = ctx.country(read.get("country"))
    found = [e for e in entries() if (not e["documents"] or read.get("document_type") in e["documents"])
             and ("*" in e["countries"] or code in e["countries"])]
    return sorted(found, key=lambda e: e["countries"] == ["*"])[0] if found else None


def bad_status(entry):
    """(the words of a status that cannot be onboarded, the entry that says
    or None): the document's own entry, else an every-country one."""
    for e in [entry] + [x for x in entries() if x["countries"] == ["*"]]:
        if e and e.get("bad_status"):
            return list(e["bad_status"]), e
    return list(BAD_STATUS), None


def new_months(entry):
    """(the months under which a company is new enough for a note, the entry
    that says or None): the document's own entry, else an every-country one;
    0 is no note."""
    for e in [entry] + [x for x in entries() if x["countries"] == ["*"]]:
        if e and e.get("new_company_months") is not None:
            return e["new_company_months"], e
    return NEW_MONTHS, None


def _months_before(day, months):
    y, m = divmod(day.month - 1 - months, 12)
    year, month = day.year + y, m + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


# ── the read ──────────────────────────────────────────────────────────────────

def clean_name(name):
    """A register's name as a person's: titles dropped, "SURNAME, Given" turned
    round (CASTELLANO, Elena Marie -> Elena Marie CASTELLANO)."""
    name = re.sub(r"\s+", " ", (name or "").strip())
    if "," in name:
        surname, _, given = name.partition(",")
        name = f"{given.strip()} {surname.strip()}"
    words = [w for w in name.split(" ") if w.strip(".").upper() not in TITLES]
    return " ".join(words).strip()


def _born(text):
    text = (text or "").strip()
    m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?$", text)
    return text[:7] if m else ""


def normalise(raw):
    """The model's JSON, held to the schema's shape."""
    r = dict(raw or {})
    for k in ("document_type", "company_name", "company_number", "country", "company_type", "company_status", "incorporated",
              "registered_office", "note"):
        r[k] = str(r.get(k) or "").strip()
    r["officers"] = [{"name": clean_name(o.get("name")), "role": str(o.get("role") or "").strip(), "born": _born(o.get("born")),
                      "nationality": str(o.get("nationality") or "").strip()}
                     for o in r.get("officers") or [] if isinstance(o, dict) and str(o.get("name") or "").strip()][:20]
    r["owners"] = [{"name": clean_name(o.get("name")) if o.get("kind") != "company" else str(o.get("name") or "").strip(),
                    "born": _born(o.get("born")), "nationality": str(o.get("nationality") or "").strip(),
                    "share": str(o.get("share") or "").strip(), "kind": "company" if o.get("kind") == "company" else "person"}
                   for o in r.get("owners") or [] if isinstance(o, dict) and str(o.get("name") or "").strip()][:20]
    r["readable"] = r.get("readable") is not False
    r["problems"] = [str(x).strip() for x in r.get("problems") or [] if str(x).strip()][:6]
    return r


def read(jpeg, model, instructions=""):
    """(read, used) for one prepared image of a company document, read by
    `model` (one of the catalogue's readers) told `instructions` (Settings;
    empty: SYSTEM) and the company entries; the read keeps the context
    version and the entry that matched it."""
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode("ascii")}},
               {"type": "text", "text": f"Read this company document. Today is {date.today().isoformat()}."}]
    started = time.monotonic()
    raw, t_in, t_out = benchmark.call(model, content, (instructions or SYSTEM) + reader_block(), SCHEMA)
    out = normalise(raw)
    entry = entry_for(out)
    out["context"] = {"version": ctx.version(), "entries": [entry["id"]] if entry else []}
    price_in, price_out = model["price"]
    return out, {"model": model["id"], "label": model["label"], "tokens_in": t_in, "tokens_out": t_out,
                 "cost": round((t_in * price_in + t_out * price_out) / 1e6, 4), "seconds": round(time.monotonic() - started, 1)}


# ── the checks on the company ────────────────────────────────────────────────

def _date(text):
    try:
        return date.fromisoformat((text or "")[:10])
    except ValueError:
        return None


def checks(read, entry, today=None):
    """[{label, state, detail}] for the company itself, under its entry."""
    today = today or date.today()
    out = []

    def add(label, state, detail):
        out.append({"label": label, "state": state, "detail": detail})
    if not read:
        return out
    if read.get("document_type") == NOT_COMPANY:
        add("Company document", "fail", "The model does not take this for a company document: nothing else was checked.")
        return out
    v = f" (context {ctx.version()})"
    missing = [w for k, w in (("company_name", "the name"), ("company_number", "the number")) if not read.get(k)]
    add("Main details", "warn" if missing or not read.get("readable", True) else "ok",
        ("Not read: " + ", ".join(missing) + "." if missing else f"{read['company_name']}, number {read['company_number']}.")
        + (f" The image: {', '.join(read['problems'])}." if read.get("problems") else ""))
    number = re.sub(r"[\s-]", "", read.get("company_number") or "").upper()
    if not entry:
        add("Company number", "na", f"Not run: the context layer has no entry yet for {read.get('country') or 'this country'}'s "
                                    "company documents.")
    elif entry.get("number_format") and number:
        good = re.fullmatch(entry["number_format"], number)
        add("Company number", "ok" if good else "warn",
            (f"Fits {entry['title']}'s format" if good else f"{read['company_number']} is not in {entry['title']}'s format: "
             + (entry.get("number_note") or entry["number_format"])) + v + ".")
    status = read.get("company_status") or ""
    words, said_by = bad_status(entry)
    if any(w in status.lower() for w in words):
        add("Company status", "fail", f"{status}: a company that no longer trades cannot be onboarded"
            + (f" ({said_by['title']}{v})." if said_by else "."))
    elif status.lower().startswith("active"):
        add("Company status", "ok", status + ".")
    else:
        add("Company status", "warn", (f"Printed as {status}" if status else "Not printed") + ": an analyst checks the company is active.")
    inc = _date(read.get("incorporated"))
    if inc and inc > today:
        add("Incorporated", "fail", f"{inc.isoformat()}: a date still to come.")
    elif inc:
        months, said = new_months(entry)
        if months and inc > _months_before(today, months):
            add("Incorporated", "info", f"{inc.isoformat()}: under {months} month{'s' if months != 1 else ''} old, a note for "
                "the analyst" + (f" ({said['title']}{v})." if said else "."))
        else:
            add("Incorporated", "ok", f"{inc.isoformat()}.")
    return out


# ── the owners ───────────────────────────────────────────────────────────────

def names_alike(a, b):
    from fincrime import photo_request             # photo_request imports the context layer too
    return bool(a and b) and photo_request._names_alike(clean_name(a), clean_name(b))


def over(share, threshold):
    """Is this share over the threshold? None when no share is printed."""
    text = (share or "").lower()
    numbers = re.findall(r"\d+(?:\.\d+)?", text)
    if not numbers:
        return None
    low = float(numbers[0])                         # the share is at least this ("more than 25% but not more than 50%": 25)
    strictly = bool(re.search(r"(more than|over|above)\s*" + re.escape(numbers[0]), text))
    return low > threshold or (low == threshold and (strictly or "or more" in text))


def threshold(entry):
    return int((entry or {}).get("owner_threshold") or DEFAULT_THRESHOLD)


def owners_from(read, entry):
    """The people the business is onboarded on: [{n, name, born, nationality,
    share, roles, corporate, must, why}], owners first, an officer who is also
    an owner listed once. `must`: their ID has to be checked."""
    limit = threshold(entry)
    people = []

    def find(name):
        return next((p for p in people if names_alike(p["name"], name)), None)
    for o in (read or {}).get("owners") or []:
        p = find(o["name"]) if o["kind"] == "person" else None
        if not p:
            p = {"n": len(people), "name": o["name"], "born": o["born"], "nationality": o["nationality"], "share": "",
                 "roles": [], "corporate": o["kind"] == "company", "must": False, "why": "", "case": "", "hits": []}
            people.append(p)
        p["share"] = o["share"]
        p["roles"].append("owner")
    for off in (read or {}).get("officers") or []:
        p = find(off["name"])
        if not p:
            p = {"n": len(people), "name": off["name"], "born": off["born"], "nationality": off["nationality"], "share": "",
                 "roles": [], "corporate": False, "must": False, "why": "", "case": "", "hits": []}
            people.append(p)
        p["born"] = p["born"] or off["born"]
        p["roles"].append((off.get("role") or "officer").lower())
    for p in people:
        if p["corporate"]:
            p["why"] = "a company, not a person: its own owners are not looked up in this demo"
            continue
        if "owner" in p["roles"]:
            o = over(p["share"], limit)
            p["must"] = o is not False
            p["why"] = (f"over {limit}%" if o else f"not over {limit}%: not required" if o is False
                        else "no share printed: identified to be safe")
    if not any(p["must"] for p in people):        # nobody over the threshold: the senior managing official instead
        boss = next((p for p in people if not p["corporate"] and any("director" in r for r in p["roles"])), None)
        if boss:
            boss["must"] = True
            boss["why"] = f"no one owns more than {limit}%: the senior managing official (a director) is identified instead"
    return people


def screen(people, search):
    """Each person's name searched on the watchlist (`search(person)` is
    watchlist.search with Settings' floor and limit), straight from the
    register: no date of birth, the register prints the month and year."""
    for p in people:
        if not p["corporate"]:
            p["hits"] = [{k: h[k] for k in ("uid", "name", "category", "score", "strength")}
                         for h in search({"name": p["name"].upper(), "dob": "", "nationality": p["nationality"]})]
    return people


def find_sample(name, id_samples):
    """The console's sample ID whose holder this owner is (for the demo), or None."""
    return next((s for s in id_samples if s.get("kind") != "utility_bill" and names_alike(s["name"], name)), None)


def link(business, n, scan_id):
    p = next((x for x in business.get("owners") or [] if x["n"] == n), None)
    if p is None:
        raise ValueError("There is no such person on this business.")
    p["case"] = scan_id
    return p


# ── where it stands ──────────────────────────────────────────────────────────

def _id_state(p, case):
    """(state, detail) of one person's ID, from their linked ID case."""
    if not case:
        return ("wait", "Waiting for their ID.") if p["must"] else ("na", "Not required: " + (p["why"] or "not an owner over the threshold") + ".")
    f = (case.get("read") or {}).get("fields") or {}
    named, born = f.get("full_name", ""), (f.get("date_of_birth") or "")[:7]
    if not names_alike(p["name"], named) or (p["born"] and born and born != p["born"]):
        return "warn", (f"The ID names {named or 'someone not read'}" + (f", born {born}" if born else "")
                        + f": not the {p['name']}" + (f" born {p['born']}" if p["born"] else "") + " the register lists.")
    closed = case.get("closed") or {}
    if case.get("status") != "closed":
        return "wait", f"Their ID case {case['id']} is with " + ("the customer" if (case.get("photo_request") or {}).get("status") == "waiting"
                                                                else "an analyst") + "."
    outcome = closed.get("outcome", "")
    state = {"Rejected": "fail", "True match": "fail", "Possible match": "warn"}.get(outcome, "ok")
    return state, f"ID case {case['id']}: closed, {outcome or 'no outcome'}" + (" (auto-verified)." if closed.get("auto") and state == "ok" else ".")


def view(business, scans_by_id):
    """What the page shows: {people: [p + id_state, id_detail, case_rec],
    status, can_approve, why_not}."""
    people = []
    for p in business.get("owners") or []:
        case = scans_by_id.get(p.get("case") or "")
        state, detail = _id_state(p, case)
        people.append(dict(p, id_state=state, id_detail=detail, case_rec=case))
    if business.get("status") == "closed":
        d = business.get("decision") or {}
        return {"people": people, "status": d.get("outcome", "Closed"), "can_approve": False, "why_not": "decided"}
    states = [c["state"] for c in business.get("checks") or []] + [p["id_state"] for p in people]
    watch = [p for p in people if p.get("hits")]
    if business.get("error") and not business.get("read"):
        status = "Not read"
    elif "fail" in states:
        status = "Needs a person"
    elif "wait" in states:
        status = "Waiting on owners' IDs"
    elif "warn" in states or watch:
        status = "Needs a person"
    else:
        status = "Ready for a decision"
    why = []
    if "fail" in states:
        why.append("a check failed")
    if [p for p in people if p["must"] and p["id_state"] != "ok"]:
        why.append("not every owner's ID is checked and clear")
    if not business.get("read"):
        why.append("the document was not read")
    return {"people": people, "status": status, "can_approve": not why, "why_not": "; ".join(why)}


def decide(business, outcome, actor, at, note, scans_by_id):
    """The analyst's decision: Approved (only when view() allows it) or
    Rejected. The owners' ID outcomes are kept as they were at that moment."""
    if business.get("status") == "closed":
        raise ValueError("This business is decided already.")
    v = view(business, scans_by_id)
    if outcome == "Approved" and not v["can_approve"]:
        raise ValueError("Not yet: " + v["why_not"] + ".")
    if outcome not in ("Approved", "Rejected"):
        raise ValueError("Approve or reject.")
    if outcome == "Rejected" and not (note or "").strip():
        raise ValueError("Say why it is rejected: the note goes to the client's systems with the decision.")
    for p in business.get("owners") or []:
        case = scans_by_id.get(p.get("case") or "")
        p["case_outcome"] = (case.get("closed") or {}).get("outcome", "open") if case else ""
    business["status"] = "closed"
    business["decision"] = {"outcome": outcome, "by": actor, "at": at, "note": (note or "").strip()[:1000]}


def knew(business):
    """What the context layer did on this business, in context.case_use's shape."""
    read = business.get("read") or {}
    rows = []
    entry = ctx.get(((read.get("context") or {}).get("entries") or [None])[0] or "")
    if entry:
        uses = ["reading the extract: what it prints and the formats it uses"]
        number = next((c for c in business.get("checks") or [] if c["label"] == "Company number"), None)
        if number and number["state"] != "na":
            uses.append("the checks: " + ("the company number fits its format" if number["state"] == "ok" else "flagged the company number"))
        must = [p["name"] for p in business.get("owners") or [] if p.get("must")]
        uses.append(f"who must be identified: owners over {threshold(entry)}%" + (f" ({', '.join(must)})" if must else ""))
        rows.append({"id": entry["id"], "title": entry["title"], "kind": entry["kind"], "uses": uses})
    return {"rows": rows, "versions": [(read.get("context") or {}).get("version")] if read.get("context") else [],
            "general_reject": False, "before": False}


# ── the company register search (a state's register, the client's US step) ──
# When more is needed to decide a hit on a US company, the analyst searches the register of the state it is in (its
# Secretary of State's business search): the entity's name and address must match, or its agent or signatory must be
# listed; the formation date, the trade and former names and the filings help decide the hit. A search cited on a
# decision is kept with a screenshot of the register's page when the country's company entry says so
# (register_screenshot). The console keeps the search; reading a register by API needs an account with a vendor.

REGISTER_FIELDS = (("state", "State"), ("entity_number", "Entity number"), ("entity_status", "Status"),
                   ("filed", "Formation or filing date"), ("agent", "Agent or signatory"), ("other_names", "Trade or former names"),
                   ("filings", "Filings seen"))
YES_NO = ("yes", "no", "")


def needs_screenshot(business):
    """Does the company entry for this business keep a register search only
    with its screenshot? (the entry, or None)"""
    entry = entry_for(business.get("read"))
    return bool(entry and entry.get("register_screenshot")), entry


def register_matched(rec):
    """The register's entity is the customer: the name and the address match,
    or the name matches and the agent or signatory is listed."""
    return rec.get("name_matches") == "yes" and (rec.get("address_matches") == "yes" or rec.get("signatory_listed") == "yes")


def register_search(business, form, screenshot, actor, at):
    """A register search on the business (form: REGISTER_FIELDS, name_matches,
    address_matches, signatory_listed, note; screenshot: the stored image's
    path or ""). ValueError when it will not do."""
    if business.get("status") == "closed":
        raise ValueError("This business is decided already.")
    rec = {k: " ".join(str(form.get(k) or "").split())[:200] for k, _ in REGISTER_FIELDS}
    if not rec["state"] or not rec["entity_number"]:
        raise ValueError("Write the state searched and the entity number the register gives.")
    for k in ("name_matches", "address_matches", "signatory_listed"):
        rec[k] = str(form.get(k) or "").strip().lower()
        if rec[k] not in YES_NO:
            raise ValueError(f"{k.replace('_', ' ')}: yes or no.")
    if not rec["name_matches"]:
        raise ValueError("Say whether the register's name matches the customer's.")
    must, entry = needs_screenshot(business)
    if must and not screenshot:
        raise ValueError(f"Attach a screenshot of the register's page: {entry['title']} keeps a register search only with one.")
    rec.update(n=len(business.get("register_searches") or []) + 1, screenshot=screenshot, by=actor, at=at,
               note=str(form.get("note") or "").strip()[:1000], matched=False,
               rules=ctx.cite(entry) if entry else None)
    rec["matched"] = register_matched(rec)
    business.setdefault("register_searches", []).append(rec)
    return rec


def search_link(state):
    """A web search for the state's register (its Secretary of State's business search)."""
    from urllib.parse import quote_plus
    return "https://www.google.com/search?q=" + quote_plus(f"{state or 'state'} secretary of state business search")
