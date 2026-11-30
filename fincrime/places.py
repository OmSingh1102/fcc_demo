"""The sanctioned and prohibited places: the client's own list, a rules
entry ("Sanctioned and prohibited places"), not code.

The client keeps two lists: the countries and regions under sanctions, and
those it prohibits for its own reasons. They decide three things:

  - a watchlist hit about a country on neither list is risk irrelevant (a
    strong reason in the hit-decision rules, fincrime/hit_rules), unless
    the record names a listed place;
  - a customer tied to a listed place (the ID's country, the nationality,
    the address or the place of birth) is never closed by the console: a
    person decides (case_places), and the risk rating counts it;
  - a proof of address issued in a listed country is not accepted
    (fincrime/poa), unless the proof-of-address entry keeps a list of its
    own.

Countries are matched by code, and by the names a document prints; regions
(Crimea, Donetsk …) by the words an address prints, since a region has no
country code of its own. Nothing here calls a model or touches the store.
"""
import re

from fincrime import context as ctx, decision_rules
from fincrime.filebook import similarity

KEYS = ("sanctioned_countries", "prohibited_countries", "sanctioned_regions", "prohibited_regions")
LISTS = (("sanctioned", "sanctioned"), ("prohibited", "prohibited"))


def lists(case=None):
    """{sanctioned, prohibited (codes), sanctioned_regions, prohibited_regions
    (words), cite, title}; None when no entry keeps the list."""
    entry = decision_rules.rules_entry(case, KEYS)
    if not entry:
        return None
    return {"sanctioned": entry.get("sanctioned_countries") or [], "prohibited": entry.get("prohibited_countries") or [],
            "sanctioned_regions": entry.get("sanctioned_regions") or [], "prohibited_regions": entry.get("prohibited_regions") or [],
            "cite": ctx.cite(entry), "title": entry["title"]}


def countries(case=None):
    """Every listed country code (both lists)."""
    got = lists(case)
    return (got["sanctioned"] + got["prohibited"]) if got else []


def _folded(text):
    return " " + similarity.fold(text or "").lower() + " "


def _has(folded, words):
    w = similarity.fold(words).lower()
    return bool(w) and re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", folded) is not None


def which(text, got):
    """(place, "sanctioned" | "prohibited") for the first listed region or
    country the text names; None."""
    if not got or not (text or "").strip():
        return None
    folded = _folded(text)
    for name in ("sanctioned", "prohibited"):
        for region in got[f"{name}_regions"]:
            if _has(folded, region):
                return region.title(), name
    code = ctx.country(text)
    for name in ("sanctioned", "prohibited"):
        if code and code in got[name]:
            return ctx.country_name(code), name
        for c in got[name]:
            if any(len(n) > 3 and _has(folded, n) for n in ctx.COUNTRIES.get(c, ())):
                return ctx.country_name(c), name
    return None


def not_listed_why(hit, said=""):
    """Why a hit may not be risk irrelevant ("" when it may): no list, not a
    sanctions record, or the record names a listed place."""
    got = lists()
    if not got:
        return "no list of sanctioned and prohibited places in the knowledge"
    words = decision_rules.category_words(decision_rules.risk_entry())["sanctions"]
    if not any(w in (hit.get("category") or "").lower() for w in words):
        return "not a sanctions record"
    for text in (hit.get("places"), hit.get("narrative"), said):
        found = which(text, got)
        if found:
            return f"the record names {found[0]}, a {found[1]} place under {got['title']} ({got['cite']['version']})"
    return ""


def case_places(case):
    """[{what, place, list}]: where the customer is tied to a listed place
    (the ID's country, the nationality, the address, the place of birth)."""
    got = lists(case)
    read = (case or {}).get("read") or {}
    f = read.get("fields") or {}
    if not got or not read:
        return []
    out, seen = [], set()
    for what, text in (("The ID's country", read.get("issuing_country")), ("The nationality", f.get("nationality")),
                       ("The address", f.get("address")), ("The place of birth", f.get("place_of_birth"))):
        found = which(text, got)
        if found and (what, found[0]) not in seen:
            seen.add((what, found[0]))
            out.append({"what": what, "place": found[0], "list": found[1]})
    return out


def case_words(case):
    """The case's listed places in a line, with the entry; "" for none."""
    found = case_places(case)
    if not found:
        return ""
    got = lists(case)
    return ("; ".join(f"{x['what'][0].lower() + x['what'][1:]} is {x['place']} ({x['list']})" for x in found)
            + f" (under {got['title']}, {got['cite']['version']})")
