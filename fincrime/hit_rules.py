"""How a watchlist hit is decided: one strong reason, or two weak ones.

The client's analysts decide each hit by the reasons the customer is not
the listed person. Some reasons clear a hit alone (strong: a different
name, gender or date of birth, the listed person's death, a photo of
someone else); others only together (weak: a partial name match, the place
of birth, a prison sentence, the location, the occupation; a company's year
of incorporation or industry). Each reason has a sentence the analyst
writes on the hit, and the hit ends approved (low risk) or escalated to L2
(high or medium risk).

That is the client's knowledge, so it is a rules entry (kind rules,
"Deciding a watchlist hit"), not code: which reasons are strong and which
weak, how many weak ones clear a hit, how far apart two years of birth must
be, which words are not a name (legal forms, particles), which reasons need
a source or a person, and the sentences. The AI deciding a hit is given the
entry and answers in its terms: a name verdict (different, partial, can't
conclude) and the reasons it found. Code then holds the answer to the
entry (check):

  - the name: a customer whose every name is in the listed name (any order,
    joined or apart, a particle or a legal form aside) is never a name
    mismatch, whatever the AI says;
  - the date of birth and the gender are compared by code, not taken from
    the AI;
  - a reason the entry does not list, one that needs a source and has none,
    a weak one whose two facts do not clash in time, and a photo (a
    person's to compare) do not count;
  - a hit the AI would clear without one strong reason or enough weak ones
    is escalated instead (settle).

It fills in the sentences (narrative) for the analyst. Nothing here calls a
model or touches the store.
"""
import re
import string
from datetime import date

from fincrime import context as ctx, decision_rules
from fincrime.filebook import similarity

ENTRY_KEYS = ("strong_reasons", "weak_reasons")
FACTORS = {
    "name": "Full name mismatch",
    "name_partial": "Partial name match",
    "gender": "Gender mismatch",
    "date_of_birth": "Date of birth mismatch",
    "deceased": "Listed person deceased",
    "photo": "Photo mismatch",
    "country_not_listed": "Country not sanctioned or prohibited",
    "place_of_birth": "Place of birth mismatch",
    "incarcerated": "Listed person in prison",
    "location": "Location mismatch",
    "occupation": "Occupation mismatch",
    "incorporation_year": "Year of incorporation mismatch",
    "industry": "Industry mismatch",
}
FROM_THE_NAME = ("name", "name_partial")            # from the name verdict, not from a listed reason
BY_CODE = ("date_of_birth", "gender")               # compared by code
TIMED = ("location", "occupation", "incarcerated")  # the two facts must clash in time
VERDICTS = ("different", "partial", "can't conclude")
VERDICT_WORDS = {"different": "Name mismatch: a strong reason", "partial": "Partial name match: a weak reason",
                 "can't conclude": "Unable to conclude a name mismatch: the name is no reason"}
DEFAULTS = {"strong_reasons": [], "weak_reasons": [], "weak_needed": 2, "year_gap_min": 1, "legal_forms": [],
            "name_particles": [], "needs_source": [], "person_only": [],
            # the risk is the entry's (hit_risk_*): without those lines a hit is not rated
            "hit_risk_cleared": "", "hit_risk_high": [], "hit_risk_other": ""}
# What may make an escalated hit high risk (hit_risk_high): the AI's outcome, or the kind of record (the risk
# methodology entry's category words say which records are sanctions, PEP or adverse media).
RISK_HIGH_ON = ("true_match", "escalate", "request_documents", "sanctions", "pep", "adverse_media")
# The sentences when the entry has none of its own (its "## Sentences" section, a line "- key: words" each).
SENTENCES = {
    "name": "Full name mismatch – the name on the customer's verified ID, {customer}, differs from the listed name, {listed}.",
    "name_partial": "Partial name match – the name on the customer's verified ID, {customer}, is not a full match to the listed "
                    "name, {listed}.",
    "gender": "Gender mismatch – the customer is {customer}; the listed person is {listed}.",
    "date_of_birth": "Date of birth mismatch – the customer was born {customer}; the listed date of birth is {listed}.",
    "deceased": "Deceased – according to {source}, the listed person died {listed}.",
    "photo": "Photo mismatch – the customer's ID photo is not the listed person's photo ({source}).",
    "country_not_listed": "Risk irrelevant – the hit concerns {listed}, which is not a sanctioned or prohibited place; with no "
                          "other suspicious activity on the account, it is risk irrelevant.",
    "place_of_birth": "Place of birth mismatch – the customer was born in {customer}; the listed person in {listed}.",
    "incarcerated": "In prison – according to {source}, the listed person {listed}.",
    "location": "Location mismatch – the customer is located in {customer}; the listed person in {listed}.",
    "occupation": "Occupation mismatch – according to {source}, the listed person {listed}; the customer {customer}.",
    "incorporation_year": "Year of incorporation mismatch – the customer's company was incorporated in {customer}; the "
                          "listed one in {listed}.",
    "industry": "Industry mismatch – the customer's company {customer}; the listed one {listed}.",
    "approved": "Under {rules}, this alert is low risk: approved.",
    "escalated": "Under {rules}, this alert is {risk} risk: escalated for L2 review.",
    "ask_full_name": "The customer's name, {customer}, is shorter than the listed name, {listed}: ask the customer for their "
                     "middle name, or for an ID that shows more of their name.",
    "requested": "Ask the customer for {request}.",
    "inconclusive": "With no further identifiers to decide this alert, it is closed as a potential match, and the application is "
                    "rejected as inconclusive ({rules}).",
}


# ── the entry ────────────────────────────────────────────────────────────────

def sentences(body):
    """{key: words} from the entry's "## Sentences" section."""
    out, inside = {}, False
    for line in (body or "").splitlines():
        t = line.strip()
        if re.match(r"##\s", t):
            inside = t[2:].strip().lower() == "sentences"
        elif inside:
            m = re.match(r"-\s*([a-z_]+)\s*:\s*(.+)", t)
            if m:
                out[m.group(1)] = m.group(2).strip()
    return out


def rules_of(entry):
    """The entry's rules with the defaults, its sentences, and its citation;
    None for no entry."""
    if not entry:
        return None
    out = {k: (entry.get(k) if entry.get(k) is not None else v) for k, v in DEFAULTS.items()}
    out.update({k: entry.get(k) for k in ("inconclusive_min_hits", "inconclusive_countries", "inconclusive_unless_id_from",
                                          "inconclusive_by")})
    out["sentences"] = dict(SENTENCES, **sentences(entry.get("body")))
    out["cite"] = ctx.cite(entry)
    out["title"] = entry["title"]
    return out


def entry_in(found):
    """The hit-decision entry among the entries a decision was given."""
    return next((e for e in found or [] if e.get("kind") == "rules" and e.get("strong_reasons")), None)


def for_case(case):
    """The rules for a case: its countries' own entry, else the every-country one."""
    return rules_of(decision_rules.rules_entry(case, ENTRY_KEYS))


def rules_words(rules):
    return f"{rules['title']} ({rules['cite']['version']})" if rules else "the hit-decision rules"


# ── the names ────────────────────────────────────────────────────────────────

def _drop(rules):
    """The words that are not a name: legal forms and particles, squashed."""
    out = set()
    for phrase in (rules or {}).get("legal_forms", []) + (rules or {}).get("name_particles", []):
        for w in phrase.split():
            out.add(similarity.squash(similarity.fold(w)))
    return out - {""}


def words(text, drop=()):
    out = []
    for t in similarity.tokens(text or ""):
        for part in t.split("-"):
            w = similarity.squash(part)
            if w and w not in drop:
                out.append(w)
    return out


def _held(mine, theirs):
    """The positions of `mine` whose word `theirs` holds: the same word, the
    same with Al/El joined (Alzahrani, Zahrani), or the same joined or split
    (Jianhua, Jian Hua)."""
    pool = set(theirs)
    for i in range(len(theirs)):
        for j in (2, 3):
            if i + j <= len(theirs):
                pool.add("".join(theirs[i:i + j]))
    held = set()
    for i, w in enumerate(mine):
        if w in pool or (w[:2] in ("AL", "EL") and len(w) > 4 and w[2:] in pool):
            held.add(i)
    for i in range(len(mine)):
        for j in (2, 3):
            if i + j <= len(mine) and "".join(mine[i:i + j]) in pool:
                held.update(range(i, i + j))
    return held


def father_counts(who):
    """Does this person's names entry make the father's name part of the name?"""
    return any(e["kind"] == "names" and e.get("father_in_name") for e in ctx.for_person(who))


def customer_name(who):
    """The customer's name as the hit is decided on: the full name the
    customer gave when asked, else the ID's; with the father's name when the
    person's names entry says it is part of the name."""
    who = who or {}
    name = who.get("full_name_given") or who.get("name") or ""
    father = (who.get("father_or_spouse_name") or "").strip()
    if father and father_counts(who) and father.lower() not in name.lower():
        name = f"{name} {father}"
    return name.strip()


def listed_names(hit):
    return [n for n in [hit.get("name", "")] + list(hit.get("aka") or []) if n]


def name_relation(who, hit, rules, company=False):
    """{customer, listed, contained, shorter}: is every word of the customer's
    name in the listed name (or one of its aliases), and does the listed one
    have words more?"""
    drop = _drop(rules)
    mine_text = customer_name(who)
    mine = words(mine_text, drop)
    for listed in listed_names(hit):
        theirs = words(listed, drop)
        if not mine or not theirs:
            continue
        if len(_held(mine, theirs)) == len(mine):
            return {"customer": mine_text, "listed": listed, "contained": True,
                    "shorter": len(_held(theirs, mine)) < len(theirs)}
    return {"customer": mine_text, "listed": hit.get("name", ""), "contained": False, "shorter": False}


# ── the dates of birth ───────────────────────────────────────────────────────

def _iso(text):
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text or "")
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def listed_dob(hit):
    """("full", date) | ("years", (from, to)) | ("none", None), from the hit's date text."""
    text = hit.get("dob_text") or ""
    full = _iso(text)
    if full:
        return "full", full
    years = [int(y) for y in re.findall(r"\b(1[89]\d\d|20\d\d)\b", text)]
    return ("years", (min(years), max(years))) if years else ("none", None)


def dob_relation(who, hit, gap):
    """(relation, why): "differs" (a reason), "same", "swapped", "too close",
    "unknown"."""
    kind, listed = listed_dob(hit)
    mine = _iso((who or {}).get("dob"))
    year = mine.year if mine else next((int(y) for y in re.findall(r"\b(1[89]\d\d|20\d\d)\b", (who or {}).get("dob") or "")), None)
    if kind == "none" or year is None:
        return "unknown", "no listed date of birth" if kind == "none" else "no date of birth on the ID"
    if kind == "full":
        if mine is None:
            lo = hi = listed.year
        elif mine == listed:
            return "same", f"the listed date is the customer's, {listed.isoformat()}"
        elif (mine.year, mine.month, mine.day) == (listed.year, listed.day, listed.month):
            return "swapped", f"{listed.isoformat()} is the customer's {mine.isoformat()} with the day and month exchanged"
        else:
            return "differs", f"listed {listed.isoformat()}, the customer's {mine.isoformat()}"
    else:
        lo, hi = listed
    apart = 0 if lo <= year <= hi else min(abs(year - lo), abs(year - hi))
    shown = str(lo) if lo == hi else f"{lo}–{hi}"
    if apart == 0:
        return "same", f"the customer's year {year} is the listed {shown}"
    if apart < gap:
        return "too close", (f"the customer's year {year} is {apart} year{'s' if apart != 1 else ''} from the listed {shown}: "
                             f"too close to count (at least {gap})")
    return "differs", f"the customer's year {year} is {apart} years from the listed {shown}"


def _sex(text):
    t = (text or "").strip().upper()[:1]
    return {"M": "Male", "F": "Female"}.get(t, "")


# ── the check ────────────────────────────────────────────────────────────────

def _item(key, customer="", listed="", source=""):
    return {"factor": key, "label": FACTORS[key], "customer": str(customer or "")[:200], "listed": str(listed or "")[:200],
            "source": str(source or "")[:300]}


def check(who, hit, answer, rules, company=False):
    """The AI's answer held to the rules: {verdict, verdict_words, forced,
    customer_name, listed_name, shorter, strong [items], weak [items],
    dropped [{factor, label, why}], met, ask_full_name, weak_needed, entry};
    None without rules or a name verdict (an answer from before the rules)."""
    verdict = (answer or {}).get("name_verdict")
    if not rules or verdict not in VERDICTS:
        return None
    strong_ok, weak_ok = set(rules["strong_reasons"]), set(rules["weak_reasons"])
    allowed = strong_ok | weak_ok
    found, dropped = {}, []

    def drop(key, why):
        dropped.append({"factor": key, "label": FACTORS.get(key, key), "why": why})

    rel = name_relation(who, hit, rules, company)
    forced = ""
    if verdict == "different" and rel["contained"]:
        verdict = "partial" if company and rel["shorter"] else "can't conclude"
        forced = (f"every word of the customer's name ({rel['customer']}) is in the listed name ({rel['listed']}), "
                  "so it is not a name mismatch")
    if verdict == "different" and "name" in allowed:
        found["name"] = _item("name", rel["customer"], rel["listed"])
    elif verdict == "partial" and "name_partial" in allowed:
        found["name_partial"] = _item("name_partial", rel["customer"], rel["listed"])

    gap = int(rules.get("year_gap_min") or 1)
    relation, dob_why = dob_relation(who, hit, gap)
    listed_sex, my_sex = _sex(hit.get("gender") or hit.get("sex")), _sex((who or {}).get("sex"))
    for f in (answer or {}).get("factors") or []:
        key = str((f or {}).get("factor", "")).strip().lower()
        source = str(f.get("source") or "").strip()
        if key not in FACTORS or key in FROM_THE_NAME or key in found:
            continue
        if key not in allowed:
            drop(key, "not a reason the rules list")
        elif key in rules["person_only"]:
            drop(key, "only a person may use it")
        elif key == "date_of_birth":
            if relation != "differs":
                drop(key, dob_why)
        elif key == "gender" and listed_sex:
            if listed_sex == my_sex or not my_sex:
                drop(key, f"the record says {listed_sex.lower()}" + (f", as the ID does" if listed_sex == my_sex else ""))
        elif key == "country_not_listed":
            from fincrime import places            # the sanctioned and prohibited places
            why = places.not_listed_why(hit, f.get("listed"))
            if why:
                drop(key, why)
            else:
                found[key] = _item(key, f.get("customer"), f.get("listed"), source)
        elif key in rules["needs_source"] and len(source) < 3:
            drop(key, "no source named")
        elif key == "gender" and len(source) < 3:
            drop(key, "the record gives no gender and no source was named")
        elif key in TIMED and not f.get("conflicts"):
            drop(key, "the two facts do not clash in time")
        elif not str(f.get("listed") or "").strip():
            drop(key, "the listed value is missing")
        else:
            found[key] = _item(key, f.get("customer"), f.get("listed"), source)
    if relation == "differs" and "date_of_birth" in allowed:
        found["date_of_birth"] = _item("date_of_birth", (who or {}).get("dob"), hit.get("dob_text"), "the record's date of birth")
    if listed_sex and my_sex and listed_sex != my_sex and "gender" in allowed and "gender" not in found:
        found["gender"] = _item("gender", my_sex.lower(), listed_sex.lower(), "the record's gender")
    strong = [v for k, v in found.items() if k in strong_ok]
    weak = [v for k, v in found.items() if k in weak_ok]
    met = bool(strong) or len(weak) >= int(rules["weak_needed"])
    return {"verdict": verdict, "verdict_words": VERDICT_WORDS[verdict], "forced": forced, "customer_name": rel["customer"],
            "listed_name": rel["listed"], "shorter": rel["shorter"], "strong": strong, "weak": weak, "dropped": dropped,
            "met": met, "ask_full_name": verdict == "can't conclude" and rel["shorter"] and not met,
            "weak_needed": int(rules["weak_needed"]), "dob": relation, "entry": rules["cite"]}


def settle(outcome, request, chk, rules):
    """(outcome, request, why it changed or ""): the AI's outcome held to the
    rules. A clear without one strong reason or enough weak ones is
    escalated; with the customer's name shorter than the listed one and
    nothing else to settle it, the customer is asked for their full name."""
    if not chk:
        return outcome, request, ""
    if outcome == "clear" and not chk["met"]:
        return ("escalate", request, f"The AI said clear, but found neither a strong reason nor {chk['weak_needed']} weak ones "
                f"under {rules_words(rules)}: escalated as a potential true match.")
    if chk["ask_full_name"] and outcome in ("escalate", "request_documents"):
        return "request_documents", "the customer's middle name, or an ID that shows more of their name", ""
    return outcome, request, ""


# ── the sentences ────────────────────────────────────────────────────────────

class _Blank(dict):
    def __missing__(self, key):
        return ""


def fill(template, **values):
    return string.Formatter().vformat(template, (), _Blank({k: v for k, v in values.items() if v is not None})).strip()


def hit_risk(hit, outcome, rules):
    """The risk a decided hit carries, as the entry sets it: hit_risk_cleared
    for a cleared hit; for any other, hit_risk_high when the outcome or the
    kind of record is one of its hit_risk_high, else hit_risk_other. "" when
    the entry does not say (the client's decision matrix will)."""
    if not rules:
        return ""
    if outcome == "clear":
        return rules.get("hit_risk_cleared") or ""
    high = rules.get("hit_risk_high") or []
    words = decision_rules.category_words(decision_rules.risk_entry())
    category = (hit.get("category") or "").lower()
    if outcome in high or any(k in high and any(w in category for w in words.get(k) or []) for k in words):
        return "High"
    return rules.get("hit_risk_other") or ""


def narrative(chk, hit, outcome, rules, request=""):
    """The sentences the analyst writes on the hit, filled in: one a reason,
    then how the hit ends."""
    if not chk or not rules:
        return []
    said = rules["sentences"]
    out = [fill(said.get(x["factor"], ""), customer=x["customer"], listed=x["listed"], source=x["source"])
           for x in chk["strong"] + chk["weak"]]
    where = rules_words(rules)
    if outcome == "clear":
        out.append(fill(said["approved"], rules=where))
    elif outcome == "request_documents":
        out.append(fill(said["ask_full_name"], customer=chk["customer_name"], listed=chk["listed_name"]) if chk["ask_full_name"]
                   else fill(said["requested"], request=request))
    else:
        out.append(fill(said["escalated"], rules=where, risk=hit_risk(hit, outcome, rules) or "unrated"))
    return [x for x in out if x]


# ── what the AI is told ──────────────────────────────────────────────────────

def answer_block(rules):
    """The answer the AI gives under the rules, after the SOP's own."""
    if not rules:
        return ""
    listed = [k for k in FACTORS if k not in FROM_THE_NAME and (k in rules["strong_reasons"] or k in rules["weak_reasons"])]
    return ("\n\n## Answer under the hit-decision rules (" + rules_words(rules) + ")\n"
            "name_verdict: \"different\" when the customer's name has a name the listed name and its aliases do not (a different "
            "or an extra name; a spelling, a transliteration, a name that sounds the same, a particle or a legal form is not "
            "one); \"can't conclude\" when every name of the customer's is in the listed name, in any order or spelling; "
            "\"partial\" when some names match and some only resemble each other. "
            "factors: every reason the facts show that the customer is not the listed person, of: " + ", ".join(listed)
            + "; each with the customer's value, the listed value, the source (where the record or an open source says it) and "
            "conflicts (true when the two cannot both be true at the same time). Never a reason the facts do not show"
            + (", and never " + " or ".join(rules["person_only"]) if rules["person_only"] else "") + ". "
            "outcome: clear only on one strong reason (" + ", ".join(k for k in FACTORS if k in rules["strong_reasons"])
            + ") or " + str(rules["weak_needed"]) + " weak ones (" + ", ".join(k for k in FACTORS if k in rules["weak_reasons"])
            + ").")


def schema(base):
    """The decision's answer schema with the name verdict and the reasons."""
    out = {**base, "required": list(base["required"]) + ["name_verdict", "factors"],
           "properties": dict(base["properties"])}
    out["properties"]["name_verdict"] = {"type": "string", "enum": list(VERDICTS)}
    out["properties"]["factors"] = {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["factor", "customer", "listed", "source", "conflicts"],
        "properties": {"factor": {"type": "string", "enum": [k for k in FACTORS if k not in FROM_THE_NAME]},
                       "customer": {"type": "string"}, "listed": {"type": "string"}, "source": {"type": "string"},
                       "conflicts": {"type": "boolean"}}}}
    return out


# ── rejected as inconclusive ─────────────────────────────────────────────────
# An alert with many hits from a country whose records give nothing more to tell people apart, on a customer with no
# ID from the country that would settle it, may be closed as a potential match and the application rejected as
# inconclusive, by the levels the entry names only (inconclusive_*).

def _hit_country(text, codes):
    for part in re.split(r"[,;/()]| and ", text or ""):
        code = ctx.country(part.strip())
        if code in codes:
            return code
    return ""


def inconclusive(case, levels=()):
    """{allowed, eligible, why, n, from, by, rules}: may this case be rejected
    as inconclusive, and may these levels do it? None when the entry does
    not allow it."""
    rules = for_case(case)
    if not rules or not rules.get("inconclusive_min_hits") or not rules.get("inconclusive_countries"):
        return None
    sc = case.get("screening") or {}
    codes = set(rules["inconclusive_countries"])
    candidates = sc.get("candidates") or [{"uid": h["uid"], "places": h.get("places", "")} for h in sc.get("hits") or []]
    n = sum(1 for c in candidates if _hit_country(c.get("places"), codes))
    read = case.get("read") or {}
    issued = ctx.country(read.get("issuing_country"))
    unless = set(rules.get("inconclusive_unless_id_from") or [])
    why = []
    if case.get("status") == "closed":
        why.append("the case is closed")
    if n < rules["inconclusive_min_hits"]:
        why.append(f"{n} hit{'s' if n != 1 else ''} from {', '.join(ctx.country_name(c) for c in sorted(codes))}, under the "
                   f"{rules['inconclusive_min_hits']} needed")
    if issued in unless:
        why.append(f"the customer's ID is from {ctx.country_name(issued)}")
    by = rules.get("inconclusive_by") or []
    return {"eligible": not why, "allowed": not why and bool(set(levels) & set(by)), "why": "; ".join(why), "n": n,
            "from": sorted(codes), "by": by, "rules": rules}


def reject_inconclusive(case, note, actor, levels, at):
    """Close the case: every hit without an outcome a possible match, in the
    entry's words, and the application rejected as inconclusive."""
    state = inconclusive(case, levels)
    if not state or not state["eligible"]:
        raise ValueError("This case cannot be rejected as inconclusive" + (f": {state['why']}." if state else "."))
    if not state["allowed"]:
        raise ValueError("Only " + " or ".join(state["by"]) + " may reject an application as inconclusive.")
    rules = state["rules"]
    said = fill(rules["sentences"]["inconclusive"], rules=rules_words(rules))
    for h in (case.get("screening") or {}).get("hits") or []:
        if not h.get("resolution"):
            h["resolution"] = {"status": "Possible match", "note": said, "by": actor, "at": at, "risk": hit_risk(h, "escalate", rules),
                               "reason": "Insufficient information", "ai_suggested": "", "agreed": False, "inconclusive": True}
    case["status"] = "closed"
    case["closed"] = {"outcome": "Rejected: inconclusive", "by": actor, "at": at, "note": ((note or "").strip() or said)[:2000],
                      "inconclusive": {"n": state["n"], "from": state["from"], "rules": rules["cite"], "words": said}}
    return case["closed"]

