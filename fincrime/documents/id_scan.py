"""Scan an ID: one uploaded identity document, read and checked.

The image is checked and cleaned first (uploads.prepare: a real image,
turned upright, resized, EXIF and GPS removed). Then a vision model reads
it through Straive's LLM Foundry gateway (the one picked on the page or the
Settings page: Claude, Gemini or GPT, the models the document benchmark
measured): every printed field, the MRZ lines, what spoils the photo. No
OCR engine of our own runs: reading documents is the model's job (or, later,
a specialist provider's by its API).

The model answers with JSON: the standard fields, every other field the
document prints (extra_fields; the context layer's list of what a document
prints is a guide, not the whole list) and the values it worked out
(derived). Post-processing (documents/postprocess) is code on that JSON: it
turns the dates into YYYY-MM-DD, works out again what code can (age,
validity, ISO codes, the MRZ's own values) and holds the AI's to it.

The checks are code on what was read, not the model's opinion: the check
digits of the MRZ the model transcribed, the printed fields held to that
zone, the expiry, the age, the fields an ID must carry.

A scan is kept (StateStore kind "scan", the image under uploads/scans/)
until someone deletes it: its record has the read, the checks, the model,
its tokens and cost, and the screening of the person (fincrime/id_screening).
"""
import base64
import re
import time
from datetime import date

from fincrime import benchmark
from fincrime import context as ctx
from fincrime.documents import ocr, postprocess
from fincrime.filebook import llm, similarity

# The models that read an ID when Settings' catalogue starts: the document
# benchmark's that read every field right, and Gemini 2.5 Flash, the cheapest
# (benchmark.MODELS has the prices). The catalogue on Settings rules after that.
MODEL_IDS = ("claude-opus-4-8", "claude-sonnet-5-5", "gemini-2.5-pro", "gemini-2.5-flash", "gpt-5", "gpt-5-mini")
DEFAULT_MODEL = llm.MODEL if llm.MODEL in MODEL_IDS else MODEL_IDS[0]

FIELDS = (("full_name", "Full name"), ("surname", "Surname"), ("given_names", "Given names"),
          ("date_of_birth", "Date of birth"), ("sex", "Sex"), ("nationality", "Nationality"),
          ("document_number", "Document number"), ("personal_number", "Personal / national number"),
          ("date_of_issue", "Date of issue"), ("date_of_expiry", "Date of expiry"), ("place_of_birth", "Place of birth"),
          ("address", "Address"), ("father_or_spouse_name", "Father's / spouse's name"),
          ("issuing_authority", "Issuing authority"))
FIELD_LABEL = dict(FIELDS)
DOC_TYPES = ("Passport", "National ID card", "Driving licence", "Residence permit", "Aadhaar card", "PAN card",
             "Voter ID", "Other identity document", "Not an identity document")
PROBLEMS = ("blurred", "glare", "cut off", "covered", "too dark", "low resolution", "not the data page")
# The image itself: is it a camera photo (or scan) of the real document? What a fraudster sends instead.
IMAGE_SIGNS = ("screen capture", "printed copy", "photo of a photo")
IMAGE_HELP = ("what shows the image is not a camera photo or scan of the real document, from the list: screen capture (the "
              "document shown on a screen: a screen's frame, a window or browser bar, a taskbar, a cursor, a pixel grid or moire), "
              "printed copy (a paper print of the document: paper edges, print dots, a flat sheet instead of a card), photo of a "
              "photo (a printed photo held in the picture, its border or its own glare). [] for a camera photo or a scan of the "
              "document itself. A clean, crisp image is not a sign on its own, nor is a sample or specimen document; say what you "
              "saw in note.")
# Deliberate, not accidental: what sends a bad photo to a person rather than back to the customer (fincrime/photo_request).
ALTERED_HELP = ("true when something on the document looks deliberately changed or hidden: a sticker, tape, paint or a digital "
                "blur over a field, a portrait pasted over the pattern, digits or letters in another font or out of line; say what in "
                "note. false for a good document and for accidents of the photo (a finger, glare, a crease, a shadow).")

# The AI document review: what the reader is asked to judge (in SYSTEM, and in SCHEMA for instructions set on Settings).
REVIEW_HELP = ("Your overall judgement of the document, as a KYC analyst would give it before accepting it. "
               "consistent: true only when you would accept it as it is: complete for its type and country (the fields that type prints "
               "are there, dates and numbers in the formats it uses), legible enough to trust what you read, not expired on today's date "
               "(given with the image), its printed details agreeing with its MRZ when it has one, and nothing that looks altered, pasted "
               "in or out of place; false otherwise. "
               "findings: when it is not, at most three short, specific reasons (the most serious first; a blurred photo that leaves "
               "dates unsure, an expiry date already passed, a printed date that differs from the MRZ), else []. "
               "A field the document type does not print (no expiry date on an Aadhaar card, no MRZ on a driving licence) is not a finding.")
# The rest of the JSON: what the document prints beyond the standard fields, and what the reader works out from it
# (post-processing then works out again what code can: documents/postprocess).
EXTRA_HELP = ("every other field the document prints that is not one of the fields above (an Indian passport's place of issue "
              "and file number, a licence's class, restrictions, height or eye colour): the label as printed (the English one when "
              "it prints two languages) and the value as printed. The list of what a document prints that you are given is a guide, "
              "not the whole list: add whatever else is printed. [] when there is nothing more; never the MRZ, never a field twice.")
DATES_HELP = ("each of the three dates exactly as the document prints it, before you turn it into YYYY-MM-DD (03/04/1991, "
              "14 MAR 1991, 14.03.1991); empty when the document prints none. Code holds your YYYY-MM-DD to it: a print "
              "whose day and month could be either way is put in order by the MRZ, another date or the context layer, or marked unsure.")
DERIVED_HELP = ("values you work out from what is printed rather than read off it, each with the field(s) it comes from: age "
                "(whole years on today's date), years_valid (issue to expiry), issuing_country_code and nationality_code (ISO 3166 "
                "alpha-3); when the document prints the name on one line, surname and given_names as you would split them; and any "
                "other you find useful (the name in its own order, the region in the address), named in snake_case. [] when none.")

SYSTEM = """You read one photo or scan of an identity document for a KYC onboarding team, the way an OCR / ID-document service would. Transcribe what is printed; never guess and never fill a field from what is usual for the document.

- document_type: the kind of document; issuing_country: the country (or state, for a US driving licence: "United States (California)") that issued it.
- fields: each value exactly as printed, in Latin script, keeping diacritics (NGUYỄN, not NGUYEN). Empty when the document does not print it or it is not legible. full_name: the holder's name in the order the document prints it. Dates as YYYY-MM-DD (a US document prints MM/DD/YYYY; elsewhere DD/MM/YYYY is usual: read the document's own format). sex: M, F or X as printed. nationality: as printed (a code such as IND or a word).
- dates_as_printed: """ + DATES_HELP + """
- mrz: the machine-readable lines exactly as printed, one string per line, with every < filler; [] when there is none.
- uncertain: the names of the fields you read but are not sure of (a character you could not make out, glare over a digit).
- readable: false when the photo is too poor to read the document's main fields. problems: what spoils the photo, from the list; [] for a good photo. A slight angle or a scan is fine.
- altered: """ + ALTERED_HELP + """
- image_signs: """ + IMAGE_HELP + """
- note: one short sentence on anything an analyst should know (a field crossed out, a handwritten change, a second document in the picture); else empty.
- extra_fields: """ + EXTRA_HELP + "\n- derived: " + DERIVED_HELP + "\n- review: " + REVIEW_HELP

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["document_type", "issuing_country", "readable", "problems", "altered", "image_signs", "fields", "mrz", "uncertain",
                 "note", "extra_fields", "derived", "review", "dates_as_printed"],
    "properties": {
        "document_type": {"type": "string", "enum": list(DOC_TYPES)},
        "issuing_country": {"type": "string"},
        "readable": {"type": "boolean"},
        "problems": {"type": "array", "items": {"type": "string", "enum": list(PROBLEMS)}},
        "altered": {"type": "boolean", "description": ALTERED_HELP},
        "image_signs": {"type": "array", "description": IMAGE_HELP, "items": {"type": "string", "enum": list(IMAGE_SIGNS)}},
        "fields": {"type": "object", "additionalProperties": False, "required": [k for k, _ in FIELDS],
                   "properties": {k: {"type": "string"} for k, _ in FIELDS}},
        "dates_as_printed": {"type": "object", "additionalProperties": False, "description": DATES_HELP,
                             "required": list(postprocess.DATE_FIELDS),
                             "properties": {k: {"type": "string"} for k in postprocess.DATE_FIELDS}},
        "mrz": {"type": "array", "items": {"type": "string"}},
        "uncertain": {"type": "array", "items": {"type": "string"}},
        "note": {"type": "string"},
        "extra_fields": {"type": "array", "description": EXTRA_HELP,
                         "items": {"type": "object", "additionalProperties": False, "required": ["label", "value"],
                                   "properties": {"label": {"type": "string"}, "value": {"type": "string"}}}},
        "derived": {"type": "array", "description": DERIVED_HELP,
                    "items": {"type": "object", "additionalProperties": False, "required": ["name", "value", "from"],
                              "properties": {"name": {"type": "string"}, "value": {"type": "string"}, "from": {"type": "string"}}}},
        # the AI document review: the model's own judgement, a check like the others (RULES "ai_review"; Note only by default)
        "review": {"type": "object", "additionalProperties": False, "required": ["consistent", "findings"],
                   "description": REVIEW_HELP,
                   "properties": {"consistent": {"type": "boolean"},
                                  "findings": {"type": "array", "items": {"type": "string"}}}},
    },
}


def models(catalogue=None):
    """The models that can read an ID, with their prices: those of the
    catalogue on Settings marked to read; without one, MODEL_IDS."""
    if catalogue is None:
        by_id = {m["id"]: m for m in benchmark.MODELS}
        return [by_id[i] for i in MODEL_IDS if i in by_id]
    return [m for m in catalogue if m.get("reads")]


def model_ready():
    return bool(llm.KEY)


def _model_read(jpeg, model, system=None):
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                            "data": base64.b64encode(jpeg).decode("ascii")}},
               {"type": "text", "text": f"Read this document. Today is {date.today().isoformat()}."}]
    started = time.monotonic()
    read, t_in, t_out = benchmark.call(model, content, system or SYSTEM, SCHEMA)
    fields = read.get("fields") or {}
    read["fields"] = {k: str(fields.get(k) or "").strip() for k, _ in FIELDS}
    read["mrz"] = [str(x).replace(" ", "").strip() for x in (read.get("mrz") or []) if str(x).strip()]
    standard = {postprocess._norm(label) for _, label in FIELDS} | {postprocess._norm(k) for k, _ in FIELDS}
    read["extra_fields"] = [{"label": str(x.get("label") or "").strip()[:80], "value": str(x.get("value") or "").strip()[:300]}
                            for x in (read.get("extra_fields") or []) if isinstance(x, dict)
                            and str(x.get("label") or "").strip() and str(x.get("value") or "").strip()
                            and postprocess._norm(x.get("label")) not in standard][:30]
    read["derived"] = [{"name": str(x.get("name") or "").strip()[:60], "value": str(x.get("value") or "").strip()[:300],
                        "from": str(x.get("from") or "").strip()[:200]}
                       for x in (read.get("derived") or []) if isinstance(x, dict)
                       and str(x.get("name") or "").strip() and str(x.get("value") or "").strip()][:20]
    printed = read.get("dates_as_printed")
    if isinstance(printed, dict):                   # how each date is printed: post-processing holds the AI's YYYY-MM-DD to it
        read["dates_as_printed"] = {k: str(printed.get(k) or "").strip()[:40] for k in postprocess.DATE_FIELDS}
    else:
        read.pop("dates_as_printed", None)
    postprocess.clean(read)                         # the AI's dates as YYYY-MM-DD (as_read keeps them), put in order or marked unsure
    read["altered"] = read.get("altered") is True
    read["image_signs"] = [x for x in dict.fromkeys(read.get("image_signs") or []) if x in IMAGE_SIGNS]
    review = read.get("review")
    if isinstance(review, dict) and isinstance(review.get("consistent"), bool):
        read["review"] = {"consistent": review["consistent"],
                          "findings": [str(x).strip() for x in review.get("findings") or [] if str(x).strip()][:3]}
    else:                                           # no review in the answer: the check says Not run, never "consistent"
        read.pop("review", None)
    price_in, price_out = model["price"]
    return read, {"model": model["id"], "label": model["label"], "tokens_in": t_in, "tokens_out": t_out,
                  "cost": round((t_in * price_in + t_out * price_out) / 1e6, 4),
                  "seconds": round(time.monotonic() - started, 1)}


def scan(jpeg, model_id=None, min_age=18, catalogue=None, instructions="", rules=None):
    """The model's read of one prepared image, and the checks. The model is
    one of the catalogue's readers (Settings), told `instructions` (Settings;
    empty: SYSTEM) and, after them, the context layer's reader notes; the
    read keeps the context version and the entries that match it. Returns
    {read, model, checks, error}: read is None when no model ran (no key) or
    its call failed (error says why)."""
    offered = models(catalogue)
    model = next((m for m in offered if m["id"] == (model_id or DEFAULT_MODEL)), offered[0])
    read, used, error = None, None, ""
    if not model_ready():
        error = "No model is configured (LLM_FOUNDRY_KEY): the image was not read."
    else:
        try:
            read, used = _model_read(jpeg, model, (instructions or SYSTEM) + ctx.reader_block())
            read["context"] = ctx.stamp(ctx.matched(read))
        except Exception as exc:            # the page shows the reason
            error = f"{model['label']} could not read the image: {type(exc).__name__}: {str(exc)[:200]}"
    return {"read": read, "model": used, "checks": checks(read, min_age=min_age, rules=rules), "error": error}


# ── the checks ───────────────────────────────────────────────────────────────
# The code measures (is the ID expired, do the MRZ digits add up); what each
# finding does to the ID check is a rule, and Settings may change any of them:
# "fail" fails the check, "warn" sends the case to an analyst (the check says
# Check), "info" only notes it (the check can still pass), "off" does not
# check it at all (the case's checklist says Not run: switched off).

RULES = (
    ("not_id", "Not an identity document", "fail"),
    ("photo_not_judged", "Photo not judged (a reader that returns text only)", "warn"),
    ("photo_unreadable", "Photo too poor to read the main fields", "fail"),
    ("photo_problem", "Photo readable, but blurred, glare, cut off or covered", "warn"),
    ("altered", "The reader sees signs of editing: a field covered on purpose, a pasted portrait, digits in another font", "warn"),
    ("image_signs", "The image is not a camera photo of the document: a screen capture, a printed copy, a photo of a photo", "warn"),
    ("fields_missing", "Name, date of birth or document number not read", "warn"),
    ("uncertain", "A field the reader is unsure of, or a printed date whose day and month could be either way", "warn"),
    ("expired", "The document has expired", "fail"),
    ("expiry_unreadable", "The expiry date is not a readable date", "warn"),
    ("under_age", "The holder is under the age limit", "warn"),
    ("mrz_digits", "The MRZ check digits do not add up", "warn"),
    ("mrz_differs", "The printed fields differ from the MRZ", "fail"),
    ("context", "The document breaks a rule the context layer gives for its type (number format, check digit, validity)", "warn"),
    ("ai_review", "The AI's document review finds it incomplete or inconsistent", "info"),
)
AI_RULES = ("ai_review", "altered", "image_signs")  # the model's own judgement; the others are the code's
CHECK_RULES = {k: state for k, _, state in RULES}
SEVERITIES = (("fail", "Fail"), ("warn", "Check: an analyst looks"), ("info", "Note only"), ("off", "Off: not checked"))
OFF = "off"
OFF_NOTE = "Not checked: switched off on Settings."
# Never off: without an identity document, or without the name, date of birth and number, nobody can be
# screened, and an empty search would let the case close as "No match".
ALWAYS_ON = ("not_id", "fields_missing")

def _iso(text):
    try:
        return date.fromisoformat((text or "").strip()[:10])
    except ValueError:
        return None


def _letters(text):
    return "".join(ch for ch in similarity.fold(text) if ch.isalnum())


def _same(field, printed, coded):
    """A printed value and the MRZ's, alike once the MRZ's limits are set
    aside: no diacritics, no punctuation, names cut at the zone's width."""
    if field in ("dob", "expiry"):
        return printed.strip()[:10] == coded.strip()[:10]
    p, c = _letters(printed), _letters(coded)
    if field in ("surname", "given"):
        return bool(c) and (p == c or p.startswith(c))       # a long name is truncated in the zone
    return p == c


def _mrz_vs(read, parsed, who):
    """The printed fields held to an MRZ's: (agreeing labels, differing).
    Nationality only when the document prints it as a code, as the zone does
    ("VIETNAMESE" against VNM is no disagreement)."""
    f, m = read["fields"], parsed["fields"]
    pairs = [("Surname", "surname", f["surname"], m["surname"]), ("Given names", "given", f["given_names"], m["given_names"]),
             ("Document number", "number", f["document_number"], m["number"]), ("Date of birth", "dob", f["date_of_birth"], m["dob"]),
             ("Date of expiry", "expiry", f["date_of_expiry"], m["expiry"])]
    if len(_letters(f["nationality"])) == 3:
        pairs.append(("Nationality", "nationality", f["nationality"], m["nationality"]))
    agree, differ = [], []
    for label, key, printed, coded in pairs:
        if not printed or not coded:
            continue
        if _same(key, printed, coded):
            agree.append(label)
        else:
            differ.append(f"{label}: printed {printed}, {who} {coded}")
    return agree, differ


def _fillers_to(line, width=44):
    """A line whose longest run of < fillers is lengthened or shortened so
    the line is `width` long: models miscount a run of <. Fillers carry no
    data, and the check digits then test the result."""
    runs = [(m.end() - m.start(), m.start()) for m in re.finditer(r"<+", line)]
    if not runs or abs(len(line) - width) > 6:
        return line
    size, start = max(runs)
    keep = size + width - len(line)
    if keep < 1:
        return line
    return line[:start] + "<" * keep + line[start + size:]


def _td3(lines):
    """A model's transcription of a passport zone, each line's fillers
    counted out to 44."""
    return tuple(_fillers_to(x) for x in lines)


def checks(read, today=None, min_age=18, rules=None):
    """[{label, state: ok | warn | fail | info, detail}] for a scan. Under
    `min_age` (Settings; 0 for none) the age is a finding; what each finding
    does is `rules` (Settings; CHECK_RULES for the ones not given)."""
    today = today or date.today()
    out = []
    rule = dict(CHECK_RULES, **{k: v for k, v in (rules or {}).items() if k in CHECK_RULES and v in dict(SEVERITIES)})
    rule.update({k: CHECK_RULES[k] for k in ALWAYS_ON if rule[k] == OFF})
    off = lambda *keys: all(rule[k] == OFF for k in keys)                                  # noqa: E731

    def add(label, state, detail):
        if state == OFF:                            # switched off on Settings: shown as not run, never counted
            state, detail = "na", OFF_NOTE
        out.append({"label": label, "state": state, "detail": detail})

    if read is not None:
        if read.get("document_type") == "Not an identity document":
            add("Identity document", rule["not_id"], "The model does not take this for an identity document.")
        if read.get("photo_judged") is False:     # a reader that returns text only (OCR, Azure)
            add("Photo", rule["photo_not_judged"], "Not judged: this reader returns the text only, not whether the photo is covered, "
                                 "blurred or cut off. Look at the image.")
        elif not read.get("readable", True):
            add("Photo", rule["photo_unreadable"], "Too poor to read the main fields" + (f": {', '.join(read['problems'])}." if read.get("problems") else "."))
        elif read.get("problems"):
            add("Photo", rule["photo_problem"], f"Readable, but {', '.join(read['problems'])}.")
        else:
            add("Photo", OFF if off("photo_not_judged", "photo_unreadable", "photo_problem") else "ok", "Clear: nothing spoils it.")
        if read.get("image_signs") and read.get("photo_judged") is not False and read.get("document_type") != "Not an identity document":
            signs = ", ".join(read["image_signs"])
            add(IMAGE_CHECK, rule["image_signs"], signs[0].upper() + signs[1:] + (f": {read['note'].rstrip('.')}." if read.get("note") else
                                                                                 ", not a camera photo of the document."))
        if read.get("altered") and read.get("document_type") != "Not an identity document":
            add(ALTERED_CHECK, rule["altered"], (read.get("note") or "The reader sees something changed or hidden on purpose.").rstrip(".")
                + ": a person looks; the customer is not simply asked for a new photo.")
        f = read["fields"]
        missing = [FIELD_LABEL[k] for k in ("full_name", "date_of_birth", "document_number") if not f.get(k)]
        add("Main fields", rule["fields_missing"] if missing else "ok",
            f"Not read: {', '.join(missing)}." if missing else "Name, date of birth and document number read.")
        if off("uncertain"):
            add("Fields the model is unsure of", OFF, "")
        elif read.get("uncertain"):
            names = [FIELD_LABEL.get(u, u) for u in read["uncertain"]]
            add("Fields the model is unsure of", rule["uncertain"], ", ".join(names) + ": check them against the image.")
        unsure_dates = [d for d in read.get("date_order") or [] if d.get("unsure")]
        if unsure_dates and not off("uncertain"):  # 03/04/1991 with nothing to say which comes first (documents/postprocess)
            add(DATES_CHECK, rule["uncertain"], " ".join(d["detail"] for d in unsure_dates))
        exp = _iso(f.get("date_of_expiry"))
        if off("expired", "expiry_unreadable"):
            add("Expiry", OFF, "")
        elif exp:
            add("Expiry", rule["expired"] if exp < today else "ok",
                f"Expired on {exp.isoformat()}." if exp < today else f"Valid until {exp.isoformat()}.")
        elif f.get("date_of_expiry"):
            add("Expiry", rule["expiry_unreadable"], f"Printed as {f['date_of_expiry']}: not a date the check can read.")
        dob = _iso(f.get("date_of_birth"))
        if off("under_age"):
            add("Age", OFF, "")
        elif dob:
            age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
            add("Age", rule["under_age"] if age < min_age else "ok", f"{age} years old" + (f": under {min_age}." if age < min_age else "."))
        printed = read.get("mrz") or []
        if len(printed) == 2:
            parsed = ocr.parse(*_td3(printed))
            if not parsed:
                add("MRZ", "info", "Transcribed below, but not as a passport zone's two 44-character lines: its check digits are not tested.")
            else:
                bad = [k for k, v in parsed["checks"].items() if not v]
                by = read.get("mrz_by") or "the model's transcription"
                add(f"MRZ check digits ({by})", OFF if off("mrz_digits") else "ok" if parsed["valid"] else rule["mrz_digits"],
                    "All five add up." if parsed["valid"] else f"Do not add up: {', '.join(bad)} (a misread character, or a forged zone).")
                agree, differ = _mrz_vs(read, parsed, "MRZ")
                if read.get("fields_from_mrz"):         # the fields are the zone's: nothing printed to hold to it
                    pass
                elif off("mrz_differs"):
                    add("Printed fields against the MRZ", OFF, "")
                elif differ:
                    add("Printed fields against the MRZ", rule["mrz_differs"], "; ".join(differ) + ".")
                elif agree:
                    add("Printed fields against the MRZ", "ok", f"{len(agree)} agree: {', '.join(agree)}.")
        elif len(printed) == 3:
            add("MRZ", "info", "An ID-card zone (three lines): transcribed below; its check digits are not tested here.")
        if read.get("document_type") != "Not an identity document":
            _context_check(read, rule, add, off("context"))
        review = read.get("review")
        if isinstance(review, dict) and read.get("document_type") != "Not an identity document":
            if off("ai_review"):
                add("AI document review", OFF, "")
            elif review.get("findings") or review.get("consistent") is False:
                found = [x.rstrip(".") for x in review.get("findings") or []] or ["The AI does not find it consistent for its type"]
                add("AI document review", rule["ai_review"], "; ".join(found) + ".")
            else:
                add("AI document review", "ok", "Complete and consistent for its type.")
    return out


CONTEXT_CHECK = "Context layer rules"
DATES_CHECK = "Printed dates"
ALTERED_CHECK = "Signs of editing"
IMAGE_CHECK = "Image checks"


def _context_check(read, rule, add, switched_off):
    """The document held to its entry's rules in the context layer (the
    number's format and check digit, the years from issue to expiry): one
    check row, "na" when the context layer has no rules for the type and
    country yet."""
    if switched_off:
        add(CONTEXT_CHECK, OFF, "")
        return
    entry, found, passed = ctx.document_findings(read, _iso)
    if entry is None:
        where = f" ({read['issuing_country']})" if read.get("issuing_country") else ""
        add(CONTEXT_CHECK, "na", f"Not run: the context layer has no rules yet for this {(read.get('document_type') or 'document').lower()}"
                                 f"{where}; the general checks still ran.")
    elif found:
        add(CONTEXT_CHECK, rule["context"], "; ".join(found) + f" (context {ctx.version()}).")
    elif passed:
        add(CONTEXT_CHECK, "ok", f"Fits {ctx.a(entry['title'])}: {', '.join(passed)} (context {ctx.version()}).")
    else:
        add(CONTEXT_CHECK, "na", f"Not run: nothing read to hold to the {entry['title']} rules.")


def verdict(result):
    """One word for the scan: "Fail" when a check failed, "Check" when one
    warns, "Pass" when every check is ok; "Not read" with no model read."""
    if result.get("read") is None:
        return "Not read"
    states = {c["state"] for c in result["checks"]}
    return "Fail" if "fail" in states else "Check" if "warn" in states else "Pass"
