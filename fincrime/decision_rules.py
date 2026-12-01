"""The client's decision rules, as context entries (kind "rules"), not
settings: when a case closes without a person, when a watchlist hit may be
cleared by the AI screening rule, which lists always go to a person, and how
risky a customer is.

A workflow tool keeps these as numbers on a settings page. Here they are the
client's knowledge: written, versioned, changed by the QC lead with a note,
and cited on every decision they make ("Cleared under Closing rules, C2").
A country may have rules of its own; an every-country entry is the general
rule. Settings keeps only what is operational: the switch that lets the
console close cases at all, the share kept back as a QC sample, and whether
the ID vendor must approve the document first.

  closing  close_no_hit (yes/no), clear_confidence (50-100),
           clear_needs_dob_differs (yes/no), always_person (record category
           words): laid over Settings' auto-verify values for the case.
  risk     risk_high, risk_medium (factors from FACTORS), high_risk_countries
           (ISO codes): the case's rating, High when a high factor is
           present, else Medium when a medium one is, else Low; with the
           factors that made it.

Nothing here touches the store or calls a model.
"""
from fincrime import context as ctx

CLOSING = {"close_no_hit": "auto_no_hit", "clear_confidence": "auto_min_confidence",
           "clear_needs_dob_differs": "auto_dob_differs", "always_person": "auto_person_lists"}
FACTORS = {"sanctions": "a sanctions record not cleared", "pep": "a PEP record not cleared",
           "adverse_media": "an adverse-media record not cleared", "true_match": "a hit confirmed as a true match",
           "possible_match": "a hit left as a possible match", "open_hit": "a watchlist hit not decided yet",
           "seen_elsewhere": "its document on another person's application", "fake_reported": "reported as a fake ID",
           "check_failed": "an ID check failed", "high_risk_country": "a high-risk country (issuing or nationality)",
           "listed_place": "a sanctioned or prohibited place (the ID's country, the nationality, the address, the place of birth)"}
LEVELS = ("High", "Medium", "Low")
# The words in a watchlist record's category that make it a sanctions, PEP or adverse-media record: the risk
# entry's (sanctions_words, pep_words, adverse_media_words); these when it does not say. A screening vendor
# names its lists its own way ("SIP", "Enforcement", "Politically exposed"): the client's entry says how.
CATEGORY_WORDS = {"sanctions": ["sanction"], "pep": ["pep"], "adverse_media": ["adverse"]}
CATEGORY_WORDS_KEYS = {"sanctions_words": "sanctions", "pep_words": "pep", "adverse_media_words": "adverse_media"}


def _codes(case):
    read = (case or {}).get("read") or {}
    return [c for c in (ctx.country(read.get("issuing_country")), ctx.country((read.get("fields") or {}).get("nationality"))) if c]


def _entry(case, keys):
    """The rules entry that speaks for this case on `keys`: its country's own
    first, else an every-country one; None when there is none."""
    codes = _codes(case)
    found = [e for e in ctx.entries("rules") if any(e.get(k) is not None for k in keys)
             and ("*" in e["countries"] or any(c in e["countries"] for c in codes))]
    return sorted(found, key=lambda e: e["countries"] == ["*"])[0] if found else None


def closing_entry(case=None):
    return _entry(case, CLOSING)


def rules_entry(case, keys):
    """The rules entry that speaks for this case on any of `keys` (its
    country's own first): fincrime/escalation's and fincrime/poa's lookups."""
    return _entry(case, keys)


def effective(case, settings):
    """`settings` with the closing rules for this case laid over them, and
    "_closing" citing the entry (None: Settings' own values decide)."""
    entry = closing_entry(case)
    out = dict(settings or {})
    out["_closing"] = ctx.cite(entry) if entry else None
    if entry:
        for key, setting in CLOSING.items():
            if entry.get(key) is not None:
                out[setting] = ", ".join(entry[key]) if key == "always_person" else entry[key]
    return out


def closing_words(entry):
    """The rules in a line, for the pages."""
    if not entry:
        return ""
    parts = []
    if entry.get("close_no_hit") is not None:
        parts.append("no record matched and every check passed: " + ("closes by itself" if entry["close_no_hit"] else "a person closes it"))
    if entry.get("clear_confidence") is not None:
        parts.append(f"a hit is cleared when the AI says false positive at {entry['clear_confidence']}% or more"
                     + (" and the record's date of birth differs" if entry.get("clear_needs_dob_differs") else ""))
    if entry.get("always_person"):
        parts.append("always a person for a " + " or ".join(entry["always_person"]) + " record")
    return "; ".join(parts)


# ── the documents accepted ───────────────────────────────────────────────────

def accepted(case):
    """{ok, type, accepted, entry}: is the case's ID a type the client
    accepts (the rules entry's accepted_documents, the country's own first)?
    None without an entry, or without an identity document."""
    read = (case or {}).get("read") or {}
    entry = _entry(case, ("accepted_documents",))
    kind = read.get("document_type")
    if not entry or kind in (None, "", "Not an identity document"):
        return None
    return {"ok": kind in entry["accepted_documents"], "type": kind, "accepted": list(entry["accepted_documents"]),
            "entry": ctx.cite(entry)}


# ── the risk rating ──────────────────────────────────────────────────────────

def risk_entry(case=None):
    return _entry(case, ("risk_high", "risk_medium"))


def category_words(entry=None):
    """{factor: [words]}: the words in a record's category that make it a
    sanctions, PEP or adverse-media record, the entry's over the defaults."""
    out = {k: list(v) for k, v in CATEGORY_WORDS.items()}
    for key, factor in CATEGORY_WORDS_KEYS.items():
        if entry and entry.get(key):
            out[factor] = list(entry[key])
    return out


def factors(case, entry=None):
    """The factors present on the case: [(key, label)]."""
    found = set()
    words = category_words(entry)
    for h in (case.get("screening") or {}).get("hits") or []:
        res = (h.get("resolution") or {}).get("status")
        if res == "False positive":
            continue
        cat = (h.get("category") or "").lower()
        for factor, said in words.items():
            if any(w in cat for w in said):
                found.add(factor)
        found.add({"True match": "true_match", "Possible match": "possible_match"}.get(res, "open_hit"))
    from fincrime import across                    # across imports the context layer too
    if across.flagged(case):
        found.add("seen_elsewhere")
    if case.get("fake_report"):
        found.add("fake_reported")
    if case.get("verdict") == "Fail":
        found.add("check_failed")
    if entry and set(_codes(case)) & set(entry.get("high_risk_countries") or []):
        found.add("high_risk_country")
    from fincrime import places                     # places imports this module
    if places.case_places(case):
        found.add("listed_place")
    return [(k, FACTORS[k]) for k in FACTORS if k in found]


def risk(case):
    """{level, factors [(key, label)], entry (cite)}: the case's rating under
    its risk entry; None when no entry rates risk."""
    entry = risk_entry(case)
    if not entry:
        return None
    present = factors(case, entry)
    keys = [k for k, _ in present]
    high = [x for x in present if x[0] in (entry.get("risk_high") or [])]
    medium = [x for x in present if x[0] in (entry.get("risk_medium") or [])]
    level = "High" if high else "Medium" if medium else "Low"
    return {"level": level, "because": high if high else medium, "factors": keys, "entry": ctx.cite(entry)}
