"""Screening an uploaded ID: the person the ID names, searched on World-Check,
and each hit decided by a language model that follows the SOP. No screening
rule is written in code.

  1. Read. A vision model reads the ID (documents/id_scan).
  2. Search. The name, with the date of birth, sex and nationality, goes to
     World-Check One by its API once a key and secret are entered on the
     Settings page (adapters/world_check); until then to the stand-in
     watchlist, the World-Check records of the reconciliation log's 1,000
     cases (fincrime/watchlist). Either way the search only finds candidates.
  3. Decide. For each hit a model gets the SOP (the current version of the
     SOP page: the files' v1 to v3, then any version saved in the console),
     the client's variance reference, and the resolved cases of the log most
     like this one with what the analysts decided, and answers as the
     decision model of the Model evaluation page does: clear, true match, ask
     the customer, escalate; with the name and address discrepancy and its
     reasons. The resolved case behind the very record that was hit is never
     one of the examples (it would hand the model the analysts' answer).
  4. An analyst confirms each hit (true match, possible match, false
     positive). The case closes when every hit is confirmed, or, with no hit,
     when the analyst confirms there is none.

Saving a new SOP version sends every open case's unconfirmed hits to the
model again under it (app.py). The models, the number of examples, the name
score below which a name is not a candidate, and the World-Check account are
settings (kind "settings", id "screening"), not code.
"""
import hashlib
import time

from fincrime import (across, auto_reject, benchmark, context as ctx, data_confirm, decision_model, decision_rules, escalation,
                      hit_rules, name_request, outbound, photo_request, places, poa, watchlist)
from fincrime.adapters import azure_docintel, didit, world_check
from fincrime.data import vocab
from fincrime.documents import id_scan, postprocess
from fincrime.filebook import llm, loader, similarity
from fincrime.utils import dates

SETTINGS_ID = "screening"
SOP_KIND = "screen_sop"
RESOLUTIONS = ("True match", "Possible match", "False positive")
SUGGESTION = {"clear": "False positive", "true_match": "True match", "request_documents": "Possible match",
              "escalate": "Possible match"}          # the defaults: Settings holds the rule (ai_suggestion)
IDV_FIELDS = (("Name", "full_name"), ("Date of birth", "date_of_birth"), ("Document number", "document_number"))
SOURCES = {"stand-in": "Stand-in World-Check", "world_check": "World-Check One", "didit_aml": "Didit AML screening"}


def list_name(sc):
    """The watchlist a case was screened on, as its pages name it."""
    src = (sc or {}).get("source")
    return src if src in ("World-Check One", "Didit AML") else "World-Check"
DECISION_MODELS = ("claude-opus-4-8", "claude-sonnet-5-5", "gpt-5", "gemini-2.5-pro", "gemini-2.5-flash", "claude-haiku-4-5",
                   "gpt-5-mini")


# ── settings ─────────────────────────────────────────────────────────────────

def default_settings():
    return {"id": SETTINGS_ID, "reader_model": id_scan.DEFAULT_MODEL, "decision_model": "claude-opus-4-8", "examples": 6,
            "name_threshold": 65, "max_hits": 5, "world_check": dict(world_check.DEFAULTS),
            # where the console screens (SOURCES; "": World-Check One once its key is entered, else the stand-in)
            "screening_source": "",
            # the age under which the ID check warns (0: none); the stand-in's match strengths by name score
            "min_age": 18, "strength_bands": dict(watchlist.BANDS), "same_name_min": 70,
            # what an analyst picks from when giving a hit its outcome
            "alert_reasons": list(vocab.WC_REASONS), "risk_levels": list(vocab.WC_RISKS),
            # auto-verify (auto_verify below): which cases the AI closes without an analyst
            "auto_verify": True, "auto_no_hit": True, "auto_min_confidence": 90, "auto_dob_differs": True,
            "auto_person_lists": "Sanctions, PEP", "auto_qc_pct": 5,
            # a bad photo (fincrime/photo_request): the AI asks the customer for a new one; a person after this many
            "photo_request": True, "photo_request_max": 2,
            # reject by itself (fincrime/auto_reject): the switch, the findings that reject, and Didit's decline
            "auto_reject": True, "auto_reject_on": list(auto_reject.DEFAULT_ON), "auto_reject_didit": False,
            # the rules: what each ID check finding does, what each AI answer suggests for a hit, whether
            # auto-verify needs the ID verification's approval and what its read must agree on with the ID's
            "check_rules": dict(id_scan.CHECK_RULES), "ai_suggestion": dict(SUGGESTION),
            "auto_needs_idv": True, "idv_must_agree": [w for w, _ in IDV_FIELDS],
            # the services connected by API (adapters/): reading the ID, verifying it; the client's system sending IDs
            "azure": dict(azure_docintel.DEFAULTS), "didit": dict(didit.DEFAULTS), "webhook": dict(outbound.DEFAULTS), "intake_keys": [],
            # the models the gateway serves, which read and which decide, their prices; the reader's instructions
            # (empty: id_scan.SYSTEM); tries after a busy answer and the first wait; the threads deciding hits
            "models": default_models(), "reader_instructions": "", "kyb_reader_instructions": "", "poa_reader_instructions": "", "llm_retries": 3, "llm_retry_wait": 10,
            "screen_workers": 3,
            # who signs in (empty: the seeded profiles) and the password (a hash; empty: the demo password)
            "team": [], "password_hash": "", "password_changed_at": "", "password_changed_by": ""}


def default_models():
    """The model catalogue Settings starts from: the benchmark's models, each
    marked whether it reads the ID (id_scan.MODEL_IDS) and decides hits
    (DECISION_MODELS)."""
    return [{"id": m["id"], "label": m["label"], "provider": m["provider"], "price": list(m["price"]),
             "reads": m["id"] in id_scan.MODEL_IDS, "decides": m["id"] in DECISION_MODELS,
             "no_thinking": bool(m.get("no_thinking"))} for m in benchmark.MODELS]


def settings_from(stored):
    """The defaults with the stored record laid on top."""
    s = default_settings()
    stored = stored or {}
    s.update({k: v for k, v in stored.items() if k not in ("world_check", "azure", "didit", "webhook")})
    for service in ("world_check", "azure", "didit", "webhook"):
        s[service].update(stored.get(service) or {})
    for rules in ("check_rules", "ai_suggestion"):  # a rule added since keeps its default
        s[rules] = dict(default_settings()[rules], **(stored.get(rules) or {}))
    return s


def suggestion(outcome, settings=None):
    """The hit outcome an AI answer suggests (the rule on Settings)."""
    chosen = ((settings or {}).get("ai_suggestion") or {}).get(outcome)
    return chosen if chosen in RESOLUTIONS else SUGGESTION[outcome]


def decision_models(settings=None):
    """The models that can decide a hit: the catalogue's on Settings marked
    to decide; without one, DECISION_MODELS."""
    if not (settings or {}).get("models"):
        by_id = {m["id"]: m for m in benchmark.MODELS}
        return [by_id[i] for i in DECISION_MODELS if i in by_id]
    return [m for m in settings["models"] if m.get("decides")]


def source(settings):
    """Where the console screens: the choice on Settings, when its key is
    entered; the stand-in otherwise."""
    wc_ready = world_check.configured(settings.get("world_check"))
    chosen = settings.get("screening_source") or ("world_check" if wc_ready else "stand-in")
    ready = {"stand-in": True, "world_check": wc_ready, "didit_aml": didit.configured(settings.get("didit"))}
    return chosen if ready.get(chosen) else "stand-in"


def live(settings):
    return source(settings) == "world_check"


def source_label(settings):
    src = source(settings)
    if src == "didit_aml":
        return ("Didit AML screening (live, by its API: sanctions, PEP, warnings"
                + (", adverse media" if (settings.get("didit") or {}).get("aml_adverse_media") else "") + ")")
    if src == "world_check":
        return "World-Check One (live, by its API)"
    wanted = settings.get("screening_source")
    return ("Stand-in World-Check: the World-Check records of the reconciliation log's 1,000 cases"
            + (f" ({SOURCES[wanted]} is chosen, but its key is not on Settings)" if wanted in ("world_check", "didit_aml") else ""))


# ── the person on the ID ─────────────────────────────────────────────────────

def person(read):
    f = (read or {}).get("fields") or {}
    name = f.get("full_name") or " ".join(x for x in (f.get("given_names"), f.get("surname")) if x)
    mrz = (read or {}).get("mrz") or []
    return {"name": name.strip(), "surname": f.get("surname", ""), "given_names": f.get("given_names", ""),
            "dob": f.get("date_of_birth", ""), "sex": f.get("sex", ""), "nationality": f.get("nationality", ""),
            "issuing_country": (read or {}).get("issuing_country", ""), "place_of_birth": f.get("place_of_birth", ""),
            "address": f.get("address", ""), "father_or_spouse_name": f.get("father_or_spouse_name", ""),
            "document_type": (read or {}).get("document_type", ""), "document_number": f.get("document_number", ""),
            "mrz1": mrz[0] if mrz else ""}


def search(who, settings, reference=""):
    """(hits, source, error, case_system_id, Didit's screening or None): the
    candidates for the person, from where Settings says to screen."""
    if source(settings) == "didit_aml":
        try:
            hits, aml = didit.aml_screen(settings["didit"], who, int(settings["max_hits"]), reference)
        except didit.DiditError as exc:
            return [], "Didit AML", str(exc), "", None
        for h in hits:
            h["strength"] = watchlist.strength(h["score"], settings.get("strength_bands"))
        return hits, "Didit AML", "", aml["request_id"], aml
    if live(settings):
        try:
            hits, csid = world_check.screen(settings["world_check"], who, int(settings["max_hits"]))
            return hits, "World-Check One", "", csid, None
        except world_check.WorldCheckError as exc:
            return [], "World-Check One", str(exc), "", None
    return (watchlist.search(who, int(settings["name_threshold"]), int(settings["max_hits"]), settings.get("strength_bands")),
            "stand-in", "", "", None)


def candidates(who, settings, hits, source_name):
    """[{uid, places}]: every record the search found for the person, not only
    the hits kept (the stand-in keeps the best max_hits); a live list's own
    answer is its hits. Rejecting an application as inconclusive counts them
    (fincrime/hit_rules)."""
    if source_name != "stand-in":
        return [{"uid": h["uid"], "places": h.get("places", "")} for h in hits]
    found = watchlist.search(who, int(settings["name_threshold"]), 500, settings.get("strength_bands"))
    return [{"uid": h["uid"], "places": h.get("places", "")} for h in found]


# ── the SOP ──────────────────────────────────────────────────────────────────

def sop_versions(stored):
    """Every SOP version, oldest first: the files', then those saved in the
    console (StateStore kind "screen_sop")."""
    out = [{"version": v, "text": decision_model.sop_text(v), "changes": decision_model.sop_changes(v), "by": "",
            "at": "", "source": "file"} for v in decision_model.sop_versions()]
    out += sorted((dict(r, source="console") for r in stored or []), key=lambda r: int(r["version"][1:]))
    return out


def sop_current(stored):
    return sop_versions(stored)[-1]


def sop_new(stored, text, note, actor):
    """A new version record, numbered after the last one."""
    text = (text or "").strip()
    if len(text) < 200:
        raise ValueError("The SOP is too short to decide a case from: keep the whole procedure.")
    current = sop_current(stored)
    if text == current["text"].strip():
        raise ValueError("Nothing changed: the text is the current version's.")
    number = max(int(v["version"][1:]) for v in sop_versions(stored)) + 1
    return {"id": f"v{number}", "version": f"v{number}", "text": text, "changes": [note.strip()] if note.strip() else [],
            "by": actor, "at": dates.now_str(), "from": current["version"]}


# ── what the model sees ──────────────────────────────────────────────────────

def facts(who, hit):
    """The case as the model starts it: the uploaded ID and the hit."""
    lines = [
        f"Customer, screened from an uploaded ID (no CRM record and no other document): {who['name']} (Individual)",
        f"  date of birth: {who['dob'] or 'not on the document'}",
        f"  sex: {who['sex'] or 'not printed'}; nationality: {who['nationality'] or 'not printed'}; "
        f"place of birth: {who['place_of_birth'] or 'not printed'}",
        f"  address on the ID: {who['address'] or 'none printed'}",
    ]
    if who.get("full_name_given"):
        lines.append(f"  full name the customer gave when asked for it: {who['full_name_given']}")
    if who.get("father_or_spouse_name"):
        lines.append(f"  father's / spouse's name: {who['father_or_spouse_name']}")
    lines += [
        f"{who['document_type'] or 'ID document'} ({who['issuing_country'] or 'country not read'}, no. {who['document_number'] or 'not read'})",
        f"  name as printed: surname {who['surname'] or '-'} | given names {who['given_names'] or '-'}",
        f"  MRZ line 1: {who['mrz1'] or 'none'}",
        "Secondary ID: not provided",
        "Proof of address: not provided",
        f"{'Didit AML' if hit.get('source') == 'Didit AML' else 'World-Check'} record {hit['uid']}: {hit['name']}"
        + (f" (AKA: {', '.join(hit['aka'])})" if hit.get("aka") else ""),
        f"  listed date of birth: {hit['dob_text']}",
        f"  listed places: {hit['places']}",
        f"  category: {hit['category']}; name match {hit['strength']} ({hit['score']}%)",
        f"  trigger: {hit['narrative']}",
    ]
    if hit.get("source") == "Didit AML":
        lines.append(f"  Didit's own scoring: match {hit['score']} of 100, risk {hit.get('risk_score')} of 100; Didit marked it "
                     f"{hit.get('didit_review') or 'Unreviewed'}" + ("; the same document number is on the record" if hit.get("document_match") == "MATCH" else ""))
    return "\n".join(lines)


_FILE_COUNTRY = {"INDIA": "India", "VIETNAM": "Vietnam", "UNITED STATES": "United States"}


def _pseudo_row(key, who, hit):
    """The scanned case in the log's columns, so the examples can be chosen
    the way the decision model chooses them (decision_model.signals)."""
    src = watchlist.row_of(hit["uid"]) if hit.get("source") == "stand-in" else None
    country = watchlist._country_key(who["issuing_country"]) or watchlist._country_key(who["nationality"])
    row = {k: "" for k in loader.read_rows()[0]}
    row.update({"kyc_case_id": key, "customer_name": who["name"], "customer_type": "Individual",
                "customer_provided_dob": who["dob"], "customer_registered_address": who["address"],
                "address_passport": who["address"], "passport_issuing_country": _FILE_COUNTRY.get(country, who["issuing_country"]),
                "match_score": f"{hit['score']}%"})
    if src:
        row.update({k: src[k] for k in src if k.startswith("world_check_") or k == "watchlist_category"})
    else:
        row.update({"world_check_uid": hit["uid"], "world_check_entity_subject_name": hit["name"],
                    "world_check_listed_dob": hit["dob_text"], "world_check_listed_address_jurisdiction": hit["places"],
                    "watchlist_category": hit["category"], "world_check_narrative_trigger_details": hit["narrative"]})
    return row


def examples(case_id, who, hit, k):
    """The k resolved cases of the log most like this one (same weighting as
    the decision model's, without its name rules), never the case whose
    World-Check record this hit is."""
    if k <= 0:
        return []
    me = decision_model.signals(_pseudo_row(f"{case_id}:{hit['uid']}", who, hit))
    scored = []
    for other in decision_model.rows().values():
        if other["world_check_uid"] == hit["uid"]:
            continue
        o = decision_model.signals(other)
        w = (3 * (o["date of birth"] == me["date of birth"]) + 3 * (o["country"] == me["country"])
             + (o["place"] == me["place"]) + (o["list"] == me["list"]) + (o["customer"] == me["customer"]))
        tie = hashlib.sha1((case_id + hit["uid"] + other["kyc_case_id"]).encode("utf-8")).hexdigest()
        scored.append((-w, tie, other))
    return [o for _, _, o in sorted(scored, key=lambda t: t[:2])[:k]]


def prompt(case_id, who, hit, k):
    rows = examples(case_id, who, hit, k)
    parts = []
    if rows:
        parts.append("Resolved cases like this one, with what the analysts decided:\n\n"
                     + "\n\n".join(f"### Example {i}\n{decision_model.example(o)}" for i, o in enumerate(rows, 1)))
    parts.append("### The case to decide\n" + facts(who, hit))
    return "\n\n".join(parts), [o["kyc_case_id"] for o in rows]


def decide(case_id, who, hit, sop, settings, use_context=True):
    """The model's answer on one hit under one SOP version (an "ai" record);
    status "failed" with the reason when there is no answer. Without
    `use_context` the model is not given the context layer (the Model
    evaluation page's comparison: the same hit decided both ways)."""
    offered = decision_models(settings)
    model = next((m for m in offered if m["id"] == settings["decision_model"]), offered[0])
    found = ctx.for_person(who) if use_context else []     # the context layer's entries for this person's document and country
    rules = hit_rules.rules_of(hit_rules.entry_in(found))   # how a hit is decided (a rules entry): the answer is held to it
    base = {"model": model["id"], "model_label": model["label"], "sop": sop["version"], "at": dates.now_str(),
            "context": ctx.stamp([e for e in found if "decision" in e["used_by"]]) if use_context else None}
    if not llm.KEY:
        return dict(base, status="failed", error="No model is configured (LLM_FOUNDRY_KEY): decide this hit yourself.")
    text, used = prompt(case_id, who, hit, int(settings["examples"]))
    started = time.monotonic()
    try:
        ans, t_in, t_out = benchmark.call(model, [{"type": "text", "text": text}],
                                          decision_model.instructions(sop["text"]) + ctx.decision_block(found)
                                          + hit_rules.answer_block(rules),
                                          hit_rules.schema(decision_model.schema()) if rules else decision_model.schema())
    except Exception as exc:                        # the page offers "Ask the AI again"
        return dict(base, status="failed", error=f"{type(exc).__name__}: {str(exc)[:200]}",
                    seconds=round(time.monotonic() - started, 1))
    ref = decision_model.reference()
    outcome = decision_model._closest(ans.get("outcome"), decision_model.OUTCOME_KEYS)
    if outcome not in decision_model.OUTCOME_KEYS:
        return dict(base, status="failed", error=f"The model answered {outcome!r}, not one of the four outcomes.")
    price_in, price_out = model["price"]
    chk = hit_rules.check(who, hit, ans, rules)     # the reasons held to the rules; None for an answer without a name verdict
    outcome, request, overruled = hit_rules.settle(outcome, str(ans.get("request", ""))[:300], chk, rules)
    return dict(base, status="done", outcome=outcome, label=decision_model.OUTCOME_LABEL[outcome], suggested=suggestion(outcome, settings),
                confidence=ans.get("confidence"), reasons=[str(x)[:300] for x in (ans.get("reasons") or [])][:4],
                dob_finding=str(ans.get("dob_finding", ""))[:300], request=request,
                name_verdict=str(ans.get("name_verdict") or ""), rule_check=chk, overruled=overruled,
                risk=hit_rules.hit_risk(hit, outcome, rules) if chk else "",
                narrative=hit_rules.narrative(chk, hit, outcome, rules, request),
                name_variance=decision_model._closest(ans.get("name_variance"), ref["name"]),
                address_variance=decision_model._closest(ans.get("address_variance"), ref["address"]),
                examples=used, tokens_in=t_in, tokens_out=t_out, cost=round((t_in * price_in + t_out * price_out) / 1e6, 4),
                seconds=round(time.monotonic() - started, 1))


# ── the case ─────────────────────────────────────────────────────────────────

def open_hits(case):
    """The hits of an open case that no analyst has confirmed yet."""
    if case.get("status") == "closed":
        return []
    return [h for h in ((case.get("screening") or {}).get("hits") or []) if not h.get("resolution")]


def outcome(case):
    """The case's outcome from its confirmed hits (an application rejected as
    inconclusive says so)."""
    if (case.get("closed") or {}).get("inconclusive"):
        return case["closed"]["outcome"]
    hits = (case.get("screening") or {}).get("hits") or []
    if not hits:
        return "No match"
    states = {(h.get("resolution") or {}).get("status") for h in hits}
    return "True match" if "True match" in states else "Possible match" if "Possible match" in states else "Cleared"


def resolve(case, uid, status, note, actor, risk="", reason=""):
    """An analyst's answer on one hit (from the case page, or the World-Check
    console with its risk and reason); closes the case when it was the last."""
    if case.get("status") == "closed":
        raise ValueError("The case is closed.")
    if status not in RESOLUTIONS:
        raise ValueError("Choose true match, possible match or false positive.")
    hit = next((h for h in (case.get("screening") or {}).get("hits") or [] if h["uid"] == uid), None)
    if hit is None:
        raise ValueError("No such hit on this case.")
    ai = hit.get("ai") or {}
    hit["resolution"] = {"status": status, "note": (note or "").strip()[:2000], "by": actor, "at": dates.now_str(),
                         "risk": risk, "reason": reason,
                         "ai_suggested": ai.get("suggested", "") if ai.get("status") == "done" else "",
                         "agreed": ai.get("status") == "done" and ai.get("suggested") == status}
    if not open_hits(case) and not escalation.route(case, actor) and not poa.waiting(case):
        close(case, actor)
    return hit


def close(case, actor, note=""):
    if case.get("status") == "closed":
        raise ValueError("The case is closed.")
    if open_hits(case):
        raise ValueError("Confirm every hit first.")
    held = escalation.holding(case)
    if held:
        raise ValueError(held)
    if poa.waiting(case):
        raise ValueError("Accept the customer's proof of address first: no case closes without one (the context layer's "
                         "Proof of address).")
    case["status"] = "closed"
    case["closed"] = {"outcome": outcome(case), "by": actor, "at": dates.now_str(), "note": (note or "").strip()[:2000]}


def is_id(read):
    return bool(read) and read.get("document_type") != "Not an identity document" and bool(person(read)["name"])


def progress(case):
    """The case's steps for the case page's stepper, each with the time the
    case reached it: uploaded, read, screened, the AI's review of every hit,
    completed (every hit confirmed, or no hit confirmed). done | current | todo."""
    sc = case.get("screening") or {}
    hits = sc.get("hits") or []
    ai = [h.get("ai") or {} for h in hits]
    reviewed = bool(sc) and not sc.get("error") and all(a.get("status") in ("done", "failed") for a in ai)
    closed = case.get("status") == "closed"
    asked = (case.get("photo_request") or {}).get("status") == "waiting" and not closed
    if closed and (case.get("closed") or {}).get("rejected"):     # rejected by itself: never screened (fincrime/auto_reject)
        out = [{"label": label, "at": at, "state": "done", "n": n} for n, (label, at) in enumerate(
            (("Submitted", case["at"]), ("ID Verification", case.get("photo_at") or case["at"]),
             ("Rejected by the AI", case["closed"].get("at", ""))), 1)]
        review = case.get("escalation") or {}
        if review.get("after"):                     # a fake, rejected first: the PIC reviews it (fincrime/escalation)
            out.append({"label": "PIC review", "at": (review.get("decided") or {}).get("at", ""), "n": 4,
                        "state": "current" if review.get("status") == "review" else "done"})
        return out
    steps = [("Submitted", case["at"], True),
             ("Waiting on a new photo" if asked else "ID Verification", case.get("photo_at") or case["at"] if case.get("read") and not asked else "",
              bool(case.get("read")) and not asked),
             ("Data Screening", sc.get("at", "") if sc and not sc.get("error") else "", bool(sc) and not sc.get("error")),
             ("AI Review", max([a.get("at", "") for a in ai] or [sc.get("at", "")]) if reviewed else "", reviewed or closed),
             ("Completed", (case.get("closed") or {}).get("at", ""), closed)]
    esc, sk, edd = case.get("escalation") or {}, case.get("skopenow") or {}, case.get("edd") or {}
    if esc and not sc:                              # escalated before anyone was screened
        steps[2:4] = [("Escalated to the PIC", (esc.get("decided") or {}).get("at", ""), esc.get("status") != "open")]
    elif esc:
        steps.insert(-1, ("PIC review" if esc.get("after") else "Escalated to the PIC", (esc.get("decided") or {}).get("at", ""),
                          esc.get("status") != "open"))
    if sk:
        steps.insert(-1, ("SKOPENOW report", sk.get("done_at", ""), sk.get("status") != "requested"))
    if edd:
        steps.insert(-1, ("EDD", (edd.get("decided") or {}).get("at", ""), edd.get("status") in ("approved", "rejected")))
    out, current = [], False
    for n, (label, at, done) in enumerate(steps, 1):
        state = "done" if done else "todo" if current else "current"
        current = current or state == "current"
        out.append({"label": label, "at": at, "state": state, "n": n})
    return out


# ── auto-verify: the AI closes the safe cases, an analyst gets the rest ──────
# What counts as safe is on the Settings page, not in code: whether a case
# with no World-Check hit closes by itself, the AI's confidence a "false
# positive" needs, whether the record's date of birth must differ, the lists
# (words of the record's category) that always go to a person, whether the ID
# verification must approve the document and what its read must agree on,
# and the share of the cases the rule would close that still go to an analyst
# as a QC sample. Nothing is closed while an ID check says Fail or Check; what
# makes a finding one or the other is the check rules, on Settings too.

AUTO_ACTOR = "AI screening rule"


def _person_lists(settings):
    return [x.strip() for x in str(settings.get("auto_person_lists", "")).split(",") if x.strip()]


def _name_words(text):
    return {similarity.squash(p) for t in similarity.tokens(text or "") for p in t.split("-")} - {""}


def idv_differences(case, settings=None):
    """[(what, the ID verification's, the ID's)]: where the ID verification read
    the document differently from the ID (a different document, or the
    sandbox's sample), on the fields Settings says must agree. A name with a
    word fewer (a middle name left out) is the same name; a value missing on
    either side is not compared."""
    idv, f = case.get("idv") or {}, (case.get("read") or {}).get("fields") or {}
    agree = (settings or {}).get("idv_must_agree", [w for w, _ in IDV_FIELDS])
    out = []
    theirs, ours = _name_words(idv.get("full_name")), _name_words(f.get("full_name"))
    if "Name" in agree and theirs and ours and not (theirs <= ours or ours <= theirs):
        out.append(("Name", idv["full_name"], f["full_name"]))
    for what, key in IDV_FIELDS[1:]:
        if what not in agree:
            continue
        a, b = (similarity.squash(str(x or "").upper()) for x in (idv.get(key), f.get(key)))
        if a and b and a != b:
            out.append((what, idv[key], f[key]))
    return out


def idv_approved(case, settings=None):
    """(approved, why not): did the ID verification approve this very document?
    None set up (no result kept) counts as approved."""
    idv = case.get("idv") or {}
    if not idv:
        return True, ""
    who = idv.get("provider", "The ID verification")
    if idv.get("status") != "Approved":
        return False, f"{who} did not approve the document"
    if didit.is_sandbox(idv):
        return False, f"{who}'s sandbox answered with its sample, not a check of the document"
    diff = idv_differences(case, settings)
    if diff:
        return False, f"{who} read a different " + ", ".join(d[0].lower() for d in diff) + " from the ID's"
    return True, ""


def hit_is_safe(case, hit, settings):
    """(safe, why): may the rule clear this hit as a false positive?"""
    ai = hit.get("ai") or {}
    bar, conf = int(settings["auto_min_confidence"]), ai.get("confidence")
    listed = next((x for x in _person_lists(settings) if x.lower() in (hit.get("category") or "").lower()), None)
    if case.get("verdict") != "Pass":
        return False, "an ID check did not pass"
    idv, needs_idv = case.get("idv") or {}, settings.get("auto_needs_idv", True)
    approved, why = idv_approved(case, settings)
    if needs_idv and not approved:
        return False, why
    if ai.get("status") != "done" or ai.get("suggested", SUGGESTION.get(ai.get("outcome"))) != "False positive":
        return False, "the AI did not say false positive"
    if not isinstance(conf, (int, float)) or conf < bar:
        return False, f"the AI was {conf}% sure, under the {bar}% bar"
    if settings.get("auto_dob_differs") and hit.get("dob_result") != "Not matched":
        return False, "the record's date of birth does not differ from the ID's"
    close = _year_too_close(case, hit)
    if settings.get("auto_dob_differs") and close:
        return False, close
    if listed:
        return False, f"a {listed} record always goes to an analyst"
    where = places.case_words(case)
    if where:
        return False, "a sanctioned or prohibited place: " + where
    return True, (f"the AI said false positive at {conf}% (bar {bar}%)"
                  + (f"; {idv['provider']} approved the document" if idv and needs_idv else "")
                  + ("; the record's date of birth differs from the ID's" if settings.get("auto_dob_differs") else "")
                  + (f"; not a {' or '.join(_person_lists(settings))} record" if _person_lists(settings) else "")
                  + "; every ID check passed")


def _year_too_close(case, hit):
    """Why a listed year of birth is too close to the customer's to count
    (the hit-decision rules' year_gap_min); "" when it is not."""
    rules = hit_rules.for_case(case)
    if not rules:
        return ""
    who = (case.get("screening") or {}).get("person") or person(case.get("read"))
    relation, why = hit_rules.dob_relation(who, hit, int(rules["year_gap_min"]))
    return f"the record's year of birth is too close to the ID's: {why}" if relation == "too close" else ""


def _hit_reason(hit, settings):
    """Why one hit waits for an analyst, from the hit alone (the case's own
    reasons, the checks and the ID verification, are said once beside it)."""
    ai = hit.get("ai") or {}
    bar = int(settings.get("auto_min_confidence", 90))
    listed = next((x for x in _person_lists(settings) if x.lower() in (hit.get("category") or "").lower()), None)
    if ai.get("status") == "pending":
        return "the AI is reviewing it"
    if ai.get("status") != "done":
        return "the AI could not answer: ask it again"
    if listed:
        return f"a {listed} record always goes to an analyst"
    suggested = ai.get("suggested") or SUGGESTION.get(ai.get("outcome"), "")
    if suggested != "False positive":
        return f"the AI suggests {suggested.lower() or 'an analyst looks'}"
    conf = ai.get("confidence")
    if not isinstance(conf, (int, float)) or conf < bar:
        return f"the AI was {conf}% sure, under the {bar}% bar"
    if settings.get("auto_dob_differs") and hit.get("dob_result") != "Not matched":
        return "the record's date of birth does not differ from the ID's"
    return "the AI would clear it, but the case needs an analyst for the reasons above"


def case_summary(case, settings):
    """Where an open case stands, for the top of its page: a label (In
    progress, Needs a person), a tone, and the reasons in plain words. It
    puts together what the page shows apart: the checks code made on the read
    (the "Document checks" badge is only those), the ID verification's answer,
    the search, and each hit. None for a closed case: its outcome says it."""
    settings = decision_rules.effective(case, settings)     # the client's closing rules (a context entry) over Settings'
    if case.get("status") == "closed":
        return None
    settings = settings or {}
    asked = case.get("photo_request") or {}
    if asked.get("status") == "waiting":            # not with a person: with the customer (fincrime/photo_request)
        what = ", ".join(asked.get("problems") or []) or ("not an identity document" if asked.get("kind") == "not_id" else "too poor to read")
        return {"label": "Waiting on the customer", "tone": "blue", "waiting_on_customer": True,
                "reasons": [f"{'An analyst' if asked.get('analyst') else 'The AI'} asked the customer for a new photo "
                            f"(photo {asked.get('n', 1)}: {what}) on {asked.get('at', '')[:16]}",
                            "Nobody is screened until it comes; an analyst can take the case over instead"]}
    named = case.get("name_request") or {}
    if named.get("status") == name_request.WAITING:  # the hit-decision rules asked for the customer's full name
        return {"label": "Waiting on the customer", "tone": "blue", "waiting_on_customer": True,
                "reasons": [f"The customer was asked for their full name on {named.get('at', '')[:16]}: their name is shorter than "
                            f"the listed {', '.join(named.get('listed') or [])}",
                            "The hits it was asked for go to the AI again with the answer; an analyst can withdraw the request"]}
    if data_confirm.rfi_waiting(case):              # the analyst asked the customer for information (fincrime/data_confirm)
        rfi = case["rfi"]
        return {"label": "Waiting on the customer", "tone": "blue", "waiting_on_customer": True,
                "reasons": [f"An analyst asked the customer for information on {rfi.get('at', '')[:16]}: "
                            f"{rfi.get('question', '')}", "An analyst records the answer on the case, or withdraws the request"]}
    held = _held_summary(case)                      # the client's process (fincrime/escalation): the PIC, SKOPENOW or EDD
    if held:
        return held
    reasons, waiting, severe = [], [], False
    reopened = (case.get("rejection") or {}).get("reopened")
    if reopened:
        by_pic = (case.get("escalation") or {}).get("after") and (case.get("escalation") or {}).get("status") == "cleared"
        reasons.append(("Reopened by the escalation PIC, not fraud," if by_pic else "Reopened by an analyst")
                       + " from the AI's rejection (" + "; ".join(r["label"] for r in case["rejection"].get("reasons") or [])
                       + "): a person decides")
    if case.get("photo_handoff"):
        reasons.append(case["photo_handoff"]["why"])
    read = case.get("read")
    if not read:
        reasons.append("The ID was not read: ask for a clearer photo, or upload it again")
        severe = True
    elif not is_id(read):
        reasons.append("Not an identity document: nobody was screened")
        severe = True
    checks = case.get("checks") or []
    failed = [c["label"] for c in checks if c.get("state") == "fail"]
    looks = [c["label"] for c in checks if c.get("state") == "warn"]
    if failed:
        reasons.append("A document check failed: " + "; ".join(failed))
        severe = True
    elif looks:
        reasons.append("A document check asks for a look: " + "; ".join(looks))
    idv = case.get("idv") or {}
    if idv:
        status, who = idv.get("status"), idv.get("provider", "The ID verification")
        if status == "pending":
            waiting.append(f"{who} is checking the document")
        elif status == "error":
            reasons.append(f"{who} could not check the document: {idv.get('error', '')}".rstrip(": "))
        elif didit.is_sandbox(idv):
            reasons.append(f"{who}'s sandbox answered with its sample: the document was not really checked")
        elif status != "Approved":
            why = [w.get("text") for w in idv.get("warnings") or [] if isinstance(w, dict) and w.get("declines") and w.get("text")]
            reasons.append(f"{who} {'declined' if status == 'Declined' else 'did not approve'} the document"
                           + (f" ({status})" if status not in ("Declined", None) else "") + (": " + "; ".join(why[:3]) if why else ""))
            severe = severe or status == "Declined"
        else:
            diff = idv_differences(case, settings)
            if diff:
                reasons.append(f"{who} approved, but read a different " + ", ".join(d[0].lower() for d in diff) + " from the ID's")
    sc = case.get("screening") or {}
    if sc.get("error"):
        reasons.append("The watchlist search failed: search again on the Screening tab")
    hits = open_hits(case)
    reviewing = [h for h in hits if (h.get("ai") or {}).get("status") == "pending"]
    if reviewing:
        waiting.append(f"The AI is reviewing {len(reviewing)} hit{'s' if len(reviewing) != 1 else ''}")
    decided = [h for h in hits if h not in reviewing]
    if decided:
        reasons.append(f"{len(decided)} hit{'s' if len(decided) != 1 else ''} wait{'s' if len(decided) == 1 else ''} for an analyst's outcome"
                       + ("" if settings.get("auto_verify") else " (auto-verify is off on Settings)") + ": "
                       + "; ".join(f"{h['name']}: {_hit_reason(h, settings)}" for h in decided[:3])
                       + ("; …" if len(decided) > 3 else ""))
    where = places.case_words(case)
    if where:
        reasons.append("A sanctioned or prohibited place: " + where + ". The console never closes it: a person decides")
        severe = True
    took = _not_accepted(case)
    if took:
        reasons.append(f"Not an accepted document: a {took['type'].lower()} is not on the list ({', '.join(took['accepted'])}, "
                       f"under {took['entry']['title']}, {took['entry']['version']}). A person decides, or asks for an accepted one")
    unmasked = _image_unmasked(case)
    if unmasked:
        reasons.append("The image still shows the full number, which may be kept only masked (" + unmasked
                       + "): remove the image on this page, or mask it, before the case closes")
    if case.get("qc_sample"):
        reasons.append("A QC sample: the AI screening rule would have closed it; an analyst checks the AI")
    on_poa = poa.waiting(case)
    if on_poa:
        last = case.get("poa") or {}
        if last.get("outcome") == "resubmit":
            waiting.append("The customer was asked for another proof of address (" + "; ".join(last.get("problems") or []) + ")")
        elif last.get("outcome") == "error":
            reasons.append("The proof of address could not be read: " + (last.get("error") or "no reason given"))
        else:
            waiting.append("Waiting on the customer's proof of address: no case closes without one")
    if read and is_id(read) and sc and not sc.get("error") and not sc.get("hits") and not reasons and not waiting:
        reasons.append("No record matched: an analyst confirms no match"
                       + ("" if settings.get("auto_verify") and settings.get("auto_no_hit") else " (auto-verify of a case with no hit is off on Settings)"))
    if not reasons and waiting:
        if on_poa and len(waiting) == 1:
            return {"label": "Waiting on the customer", "tone": "blue", "waiting_on_customer": True, "reasons": waiting}
        return {"label": "In progress", "tone": "blue", "reasons": waiting}
    if not reasons:
        return {"label": "Open", "tone": "blue", "reasons": ["An analyst confirms the case"]}
    return {"label": "Needs a person", "tone": "rose" if severe else "amber", "reasons": reasons + waiting}


def _not_accepted(case):
    got = decision_rules.accepted(case)
    return got if got and not got["ok"] else None


def _image_unmasked(case):
    """Why the stored image still shows a number its entry keeps masked; ""
    when it does not (fincrime/masking)."""
    image = (case.get("masked") or {}).get("image") or {}
    return image.get("why", "not masked yet") if case.get("masked") and not image.get("done") and case.get("image") else ""


def _under(cite):
    return f" (under {cite['title']}, {cite['version']})" if cite else ""


def _held_summary(case):
    """The top of the page while the client's process holds the case (the
    PIC, SKOPENOW or EDD), citing the rules entry; None otherwise."""
    esc = escalation.open_escalation(case)
    if esc:
        what = escalation.KIND_WORDS.get(esc["kind"], esc["kind"])
        return {"label": "Escalated to the PIC", "tone": "rose", "escalated": True,
                "reasons": [what[0].upper() + what[1:] + ": " + "; ".join(r["label"] for r in esc.get("reasons") or []),
                            "The escalation PIC (L2) confirms it, and the case closes as Rejected, or clears it, and the case goes on"
                            + (f"; suggested fraud typology: {esc['typology']}" if esc.get("typology") else "") + _under(esc.get("rules")),
                            "The customer is told nothing until the PIC decides"]}
    if escalation.waiting_skopenow(case):
        sk = case["skopenow"]
        return {"label": "SKOPENOW report", "tone": "amber",
                "reasons": ["A US person with a possible or true match: L1 requests the SKOPENOW report and compares the name, "
                            "relatives and connections, location history and public records" + _under(sk.get("rules")),
                            "Cleared: the case closes as Approved. Inconclusive: it goes to EDD"]}
    edd = escalation.open_edd_step(case)
    if edd:
        rec = edd.get("recommended") or {}
        return {"label": "Waiting on L2 approval" if edd["status"] == "approval" else "With EDD", "tone": "amber",
                "reasons": [edd.get("why", "") + _under(edd.get("rules")),
                            (f"{rec.get('by', '')} recommends approval; a PEP is approved only by {edd.get('approver')}" if rec
                             else "The EDD PIC approves or rejects" + (f"; a PEP's approval is {edd['approver']}'s" if edd.get("approver") else ""))
                            + (f"; due {edd['due'][:16]}" if edd.get("due") else "")]}
    return None


def _poa_rows(case):
    """The proof of address in the checklist: each rule it was held to."""
    pr, pe = poa.rules(case), case.get("poa") or {}
    rows = []
    if case.get("business") and not pe:            # an owner's ID: the business's documents prove its address
        return rows
    under = f" ({pr['_entry']['title']}, {pr['_entry']['version']})" if pr["_entry"] else ""
    if not pe:
        if pr["poa_required"]:
            rows.append(_row("Proof of address received", "wait" if case.get("status") != "closed" else "na",
                             ("Not received yet: no case closes without one" if case.get("status") != "closed"
                              else "None: the case closed before one was required") + under + ".",
                             "", "The customer sends one", cost="-"))
        return rows
    reader = (pe.get("model") or {}).get("label") or "the reader"
    cost = (pe.get("model") or {}).get("cost")
    got = pe.get("read") or {}
    rows.append(_row("Proof of address read", "fail" if pe.get("error") else "ok", pe.get("error") or
                     f"{got.get('document_type', '')} from {got.get('issuer') or 'an issuer not read'}, sent {pe.get('at', '')[:16]}"
                     + (f"; {len(pe.get('history') or [])} sent before it" if pe.get("history") else "") + ".",
                     reader, cost=f"AI read (${cost:.3f})" if isinstance(cost, (int, float)) else "AI read"))
    for r in pe.get("rows") or []:
        rows.append(_row(f"Proof of address: {r['label'][0].lower() + r['label'][1:]}", r["state"], r["detail"],
                         reader if r["label"] == "No sign of editing" else "Code, on the context layer",
                         cost="In the AI read" if r["label"] == "No sign of editing" else "Free"))
    said = {"accepted": ("ok", "Accepted" + under + "."), "resubmit": ("wait", "Asked again: " + pe.get("message", "")),
            "escalate": ("fail", "Escalated to the PIC: the ID and the proof of address are both from a restricted country."),
            "fraud": ("fail", "Escalated to the PIC as a suspected fake."), "error": ("fail", "Not read: send it again.")}
    state, detail = said.get(pe.get("outcome"), ("warn", ""))
    rows.append(_row("Proof of address accepted", state, detail, "Code, on the context layer", "" if state == "ok" else
                     "No case closes without one" if pr["poa_required"] else "", cost="Free"))
    return rows


def _process_rows(case):
    """The client's process in the Outcome step: the PIC, SKOPENOW, EDD, the
    service level and the QC sample (fincrime/escalation)."""
    rows = []
    esc, sk, edd = case.get("escalation") or {}, case.get("skopenow") or {}, case.get("edd") or {}
    if esc:
        d = esc.get("decided") or {}
        typ = f" ({esc['typology']})" if esc.get("typology") else ""
        detail = {"open": "With the escalation PIC (L2)" + (f"; suggested typology {esc['typology']}" if esc.get("typology") else "") + ".",
                  "confirmed": f"Confirmed by {d.get('by', '')}{typ}: {d.get('note', '')}",
                  "cleared": f"Cleared by {d.get('by', '')}: {d.get('note', '')}"}.get(esc.get("status"), "")
        rows.append(_row("Escalated to the PIC: " + escalation.KIND_WORDS.get(esc["kind"], esc["kind"]),
                         {"open": "wait", "confirmed": "fail", "cleared": "ok"}.get(esc.get("status"), "warn"), detail,
                         d.get("by", "") or "Code, on the context layer", "The PIC decides" if esc.get("status") == "open" else "", cost="-"))
    if sk:
        detail = ("Requested: L1 records what it shows." if sk.get("status") == "requested" else
                  f"{sk.get('outcome')}: compared {', '.join(sk.get('compared') or []).lower() or 'nothing'}"
                  + (f"; report {sk['reference']}" if sk.get("reference") else "") + f". {sk.get('note', '')}")
        rows.append(_row("SKOPENOW report (US person)", {"requested": "wait", "cleared": "ok", "inconclusive": "warn"}.get(sk.get("status"), "warn"),
                         detail, sk.get("done_by", ""), "L1 records the report" if sk.get("status") == "requested" else "",
                         cost="Paid: the SKOPENOW licence"))
    if edd:
        d, rec = edd.get("decided") or {}, edd.get("recommended") or {}
        detail = {"open": f"With the EDD PIC since {edd.get('at', '')[:16]}" + (f", due {edd['due'][:16]}" if edd.get("due") else "") + ".",
                  "approval": f"{rec.get('by', '')} recommends approval: {edd.get('approver')} approves a PEP.",
                  "approved": f"Approved by {d.get('by', '')}: {d.get('note', '')}",
                  "rejected": f"Rejected by {d.get('by', '')}: {d.get('note', '')}" + (" SAR/STR recommended." if d.get("sar") else "")
                  }.get(edd.get("status"), "")
        rows.append(_row("EDD" + (" (a PEP)" if edd.get("pep") else ""),
                         {"open": "wait", "approval": "wait", "approved": "ok", "rejected": "fail"}.get(edd.get("status"), "warn"),
                         detail, d.get("by", ""), "The EDD PIC decides" if edd.get("status") in ("open", "approval") else "", cost="-"))
    clock = escalation.sla(case)
    if clock:
        rows.append(_row(f"Service level: {clock['label']}", "fail" if clock["breached"] else "ok",
                         f"{clock['allowed']}, due {clock['due'][:16]}: {clock['text']}" + (_under(clock.get("rules")) or "") + ".",
                         "Code, on the context layer", "Breached" if clock["breached"] else "", cost="Free"))
    if escalation.qc_picked(case):
        qc = case.get("qc_review") or {}
        detail = (f"{qc['result']}" + (f" ({qc['category']})" if qc.get("category") else "") + f" by {qc.get('by', '')}: {qc.get('note') or 'no note'}"
                  if qc else f"Drawn for the QC lead ({escalation.rules(case)['qc_closed_pct']}% of closed cases); not reviewed yet.")
        rows.append(_row("QC sample of closed cases", {"Correct": "ok", "Error": "fail"}.get(qc.get("result"), "wait"), detail,
                         qc.get("by", ""), "" if qc else "The QC lead reviews it", cost="-"))
    return rows


# The document checks (documents/id_scan.checks) by the step they belong to, as the checklist names them.
_READ_CHECKS = {"Identity document": "It is an identity document", "Photo": "Photo good enough to read",
                "Main fields": "Name, date of birth and number read", "Fields the model is unsure of": "No field the reader is unsure of"}
_DOC_CHECKS = {"Expiry": "Not expired", "Printed fields against the MRZ": "Printed details match the MRZ",
               "MRZ": "Machine-readable zone (MRZ)"}
DATES_RULE = "Each date's day and month in the right order"
RULE_EFFECT = {"fail": "Fail: the case never closes by itself", "warn": "Check: a person looks", "info": "Note only"}


def _row(rule, state, detail="", by="", effect="", cost=""):
    return {"rule": rule, "state": state, "detail": detail, "by": by, "effect": effect or RULE_EFFECT.get(state, ""), "cost": cost}


def _money(x):
    return f"${float(x or 0):.2f}"


def _costs(steps, case, settings, reader):
    """What each check costs, for the checklist's Cost column: code's are free,
    the reader's are part of the one AI read, the ID vendor's and the
    screening vendor's are paid per call (their prices on Settings)."""
    dd, sc, model = settings.get("didit") or {}, case.get("screening") or {}, case.get("model") or {}
    read_cost = model.get("cost")
    paid_list = {"Didit AML": f"Paid: {_money(dd.get('aml_price'))} a screening (Didit)", "World-Check One": "Paid: the World-Check licence"}
    for st in steps:
        for r in st["rows"]:
            if r["cost"]:
                continue
            by = r["by"] or ""
            if by.startswith("Code"):
                r["cost"] = "Free"
            elif r["rule"] == "The ID was read":
                r["cost"] = "-"
            elif by == reader:
                r["cost"] = ("Free (on this machine)" if model.get("model") == "tesseract-ocr" else
                             f"In the AI read ({'$%.3f' % read_cost})" if isinstance(read_cost, (int, float)) else "In the AI read")
            elif by in ("Didit", (case.get("idv") or {}).get("provider")) and by:
                r["cost"] = ("Free (sandbox)" if didit.is_sandbox(case.get("idv") or {}) else
                             f"Paid: {_money(dd.get('price_per_call'))} a check (Didit)") if case.get("idv") else "Paid when on (Didit)"
            elif r["rule"].startswith(("Name screened", "No sanctions")):
                r["cost"] = paid_list.get(list_name(sc), "Free (demo data)" if sc.get("source") == "stand-in" else "-")


def checklist(case, settings):
    """The case's SOP checklist: every rule it was checked against, in the
    workflow's order (1 read the ID, 2 check the document, 3 screen the name,
    4 the outcome), each ok, fail, warn (a person looks), info, wait or na
    (not run), with what was found and who checked it. Built from what the
    case holds: nothing is checked again, nothing is called."""
    settings = decision_rules.effective(case, settings)     # the client's closing rules (a context entry) over Settings'
    read, checks = case.get("read"), case.get("checks") or []
    reader = (case.get("model") or {}).get("label") or "the reader"
    found = {c["label"]: c for c in checks}

    read_rows = []
    if not read:
        read_rows.append(_row("The ID was read", "fail", case.get("error") or "No reader read it.", reader))
    else:
        if "Identity document" in found:
            c = found["Identity document"]
            read_rows.append(_row(_READ_CHECKS["Identity document"], c["state"], c["detail"], reader))
        else:
            read_rows.append(_row(_READ_CHECKS["Identity document"], "ok",
                                  ", ".join(x for x in (read.get("document_type"), read.get("issuing_country")) if x), reader))
        for label in ("Photo", "Main fields"):
            if label in found:
                read_rows.append(_row(_READ_CHECKS[label], found[label]["state"], found[label]["detail"], "Code, on the read"))
        c = found.get("Fields the model is unsure of")
        read_rows.append(_row(_READ_CHECKS["Fields the model is unsure of"], c["state"], c["detail"], reader) if c
                         else _row(_READ_CHECKS["Fields the model is unsure of"], "ok", "None.", reader))
        state, detail = postprocess.row(case.get("extracted") or postprocess.process(read))
        read_rows.append(_row("The AI's JSON post-processed by code", state, detail, "Code, on the AI's JSON"))
        c, orders = found.get(id_scan.DATES_CHECK), read.get("date_order") or []
        if c:
            read_rows.append(_row(DATES_RULE, c["state"], c["detail"], "Code, on the AI's JSON"))
        elif any(d.get("unsure") for d in orders):   # the finding is switched off on Settings
            read_rows.append(_row(DATES_RULE, "na", id_scan.OFF_NOTE, "Code, on the AI's JSON"))
        elif "dates_as_printed" in read:            # read since the reader says how each date is printed
            read_rows.append(_row(DATES_RULE, "ok", " ".join(f"{d['label']} printed {d['printed']}: {d['order']}, by {d['by']}."
                                                             for d in orders) or "No printed date could be read two ways.",
                                  "Code, on the AI's JSON"))
    kept = case.get("masked")
    if kept:
        image = kept.get("image") or {}
        read_rows.append(_row("The number kept masked", "ok" if image.get("done") or not case.get("image") else "warn",
                              "Only the last four digits are kept, under " + f"{kept['entry']['title']} ({kept['entry']['version']}); "
                              + ("the image was removed." if image.get("removed") else
                                 f"blacked out on the image ({image.get('places', 1)} place{'s' if image.get('places', 1) != 1 else ''})."
                                 if image.get("places") else image.get("why", "") + "." if image.get("done") else
                                 f"the image still shows it: {image.get('why', 'not masked yet')}."),
                              "Code, with OCR on the image", "" if image.get("done") or not case.get("image") else
                              "Remove the image, or mask it", cost="Free"))
    for p in case.get("photos") or []:              # the photos before this one: each a request the customer answered
        req = p.get("request") or {}
        what = ", ".join(req.get("problems") or []) or ("not an identity document" if req.get("kind") == "not_id" else "too poor to read")
        read_rows.append(_row(f"Photo {p.get('n', '')}: the AI asked for a new one", "info",
                              f"{what}; asked {req.get('at', '')[:16]}, the new photo came {req.get('answered_at', '')[:16]}.",
                              (p.get("model") or {}).get("label") or reader, "", cost="Free: the request is written by code"))
    asked = case.get("photo_request") or {}
    if asked.get("status") == "waiting" and case.get("status") != "closed":
        read_rows.append(_row("New photo asked of the customer", "wait", asked.get("message", ""), reader,
                              "Nobody is screened until it comes", cost="Free: the request is written by code"))
    elif asked.get("status") == "taken over":
        read_rows.append(_row("New photo asked of the customer", "warn", f"Taken over on {asked.get('taken_at', '')[:16]}: "
                              "the case goes on with this photo.", asked.get("taken_by", ""), "A person decides", cost="-"))
    elif case.get("photo_handoff"):
        read_rows.append(_row("Sent to a person, not asked again", "warn", case["photo_handoff"]["why"] + ".", reader,
                              "A person decides", cost="-"))

    doc_rows = []
    if read and is_id(read):
        for label in ("Expiry", "Age"):
            c = found.get(label)
            name = f"Holder is {settings.get('min_age', 18)} or over" if label == "Age" else _DOC_CHECKS[label]
            doc_rows.append(_row(name, c["state"], c["detail"], "Code") if c
                            else _row(name, "na", "No date printed to check." if label == "Expiry" else "No date of birth read."))
        digits = next((c for c in checks if c["label"].startswith("MRZ check digits")), None)
        if digits:
            doc_rows.append(_row("MRZ check digits add up", digits["state"], digits["detail"], "Code (ICAO 9303)"))
        for label in ("Printed fields against the MRZ", "MRZ"):
            if label in found:
                doc_rows.append(_row(_DOC_CHECKS[label], found[label]["state"], found[label]["detail"], "Code"))
        if not digits and "MRZ" not in found:
            doc_rows.append(_row("MRZ check digits add up", "na", "No machine-readable zone on this document."))
        c = found.get(id_scan.CONTEXT_CHECK)
        doc_rows.append(_row("Fits its type's rules in the context layer", c["state"], c["detail"], "Code, on the context layer") if c
                        else _row("Fits its type's rules in the context layer", "na", "Not run: read before the context layer was added."))
        took = decision_rules.accepted(case)
        if took:
            doc_rows.append(_row("An accepted document", "ok" if took["ok"] else "warn",
                                 f"{took['type']}" + (": on the list" if took["ok"] else f": not on the list ({', '.join(took['accepted'])})")
                                 + f", under {took['entry']['title']} ({took['entry']['version']}).", "Code, on the context layer",
                                 "" if took["ok"] else "A person decides", cost="Free"))
        c = found.get("AI document review")
        doc_rows.append(_row("AI document review", c["state"], c["detail"], reader) if c
                        else _row("AI document review", "na", "Not run: this read has no AI review (read before it was added, "
                                                              "or by a reader that returns text only)."))
        c = found.get(id_scan.ALTERED_CHECK)
        if c:
            doc_rows.append(_row("No sign of editing", c["state"], c["detail"], reader))
        elif "altered" in read:                     # read since the reader was asked; none seen
            off = (settings.get("check_rules") or {}).get("altered") == id_scan.OFF
            doc_rows.append(_row("No sign of editing", "na" if off else "ok", id_scan.OFF_NOTE if off
                                 else "The reader saw nothing covered or changed on purpose.", reader))
        c = found.get(id_scan.IMAGE_CHECK)
        if c:
            doc_rows.append(_row("A camera photo of the document, not a screen or a copy", c["state"], c["detail"], reader))
        elif "image_signs" in read:                 # read since the reader was asked; none seen
            off = (settings.get("check_rules") or {}).get("image_signs") == id_scan.OFF
            doc_rows.append(_row("A camera photo of the document, not a screen or a copy", "na" if off else "ok", id_scan.OFF_NOTE if off
                                 else "No screen, print or photo of a photo seen.", reader))
        c = found.get(photo_request.SAME_CHECK)
        if c:
            doc_rows.append(_row(photo_request.SAME_CHECK, c["state"], c["detail"], "Code, on both reads"))
        c, ac = found.get(across.CHECK), case.get("across")
        later = [x for x in case.get("across_later") or [] if not x.get("same_person")]
        label, by = "Not on another person's application", "Code, on the context layer"
        if c:
            doc_rows.append(_row(label, c["state"], c["detail"], by, cost="Free"))
        elif later:                                 # flagged by a later application after this case closed
            doc_rows.append(_row(label, "info", "A later application has its document number in another name: "
                                 + ", ".join(f"{x['case']} ({x.get('name')})" for x in later)
                                 + ". This case was closed by then, so it was not reopened by itself: an analyst decides.", by, cost="Free"))
        elif ac:
            again = [m["case"] for m in ac.get("matches") or [] if m.get("same_person")]
            n = ac.get("compared", 0)
            doc_rows.append(_row(label, "ok", f"Compared with {n} other application{'s' if n != 1 else ''} on its document number: "
                                 "no other person's has it" + (f"; the same person applied before ({', '.join(again)})" if again else "")
                                 + f" ({(ac.get('context') or {}).get('title', 'the context layer')}).", by, cost="Free"))
    if read and is_id(read):
        doc_rows += _poa_rows(case)
    idv = case.get("idv") or {}
    who = idv.get("provider", "Didit")
    if not idv:
        dd = settings.get("didit") or {}
        doc_rows.append(_row("Genuine document (ID vendor)", "na", "Not checked: "
                             + ("Didit checks only when asked on this case." if didit.configured(dd) else "Didit's check is off on Settings."), "Didit"))
    elif idv.get("status") == "pending":
        doc_rows.append(_row("Genuine document (ID vendor)", "wait", f"{who} is checking it.", who))
    elif idv.get("status") == "error":
        doc_rows.append(_row("Genuine document (ID vendor)", "warn", f"Not checked: {idv.get('error', '')}", who))
    elif didit.is_sandbox(idv):
        doc_rows.append(_row("Genuine document (ID vendor)", "warn", f"{who}'s sandbox answered with its sample: not a real check.", who))
    else:
        why = [w.get("text") for w in idv.get("warnings") or [] if isinstance(w, dict) and w.get("text")]
        status = idv.get("status") or "Unknown"
        doc_rows.append(_row("Genuine document (ID vendor)", "ok" if status == "Approved" else "fail" if status == "Declined" else "warn",
                             status + (": " + "; ".join(why[:4]) if why and status != "Approved" else ""), who,
                             "" if status == "Approved" else "The case never closes by itself" if settings.get("auto_needs_idv", True) else ""))
        if status == "Approved":
            diff = idv_differences(case, settings)
            doc_rows.append(_row(f"{who} read the same details as the ID", "fail" if diff else "ok",
                                 "; ".join(f"{w}: {who} {a}, the ID {b}" for w, a, b in diff) if diff else "Name, date of birth and number agree.",
                                 who))

    sc = case.get("screening") or {}
    screen_rows = []
    if not sc:
        screen_rows.append(_row("Name screened on the watchlist", "wait" if photo_request.waiting(case) else "na",
                                "Not screened yet: it waits on the customer's new photo." if photo_request.waiting(case)
                                else "Not screened: the AI rejected the ID first." if case.get("rejection")
                                else "Not screened: the ID was not read as an identity document."))
    elif sc.get("error"):
        screen_rows.append(_row("Name screened on the watchlist", "fail", sc["error"], list_name(sc)))
    elif not sc.get("hits"):
        screen_rows.append(_row("No sanctions, PEP or adverse-media record matches", "ok",
                                f"Searched {sc.get('searched', {}).get('name', '')} on {sc.get('source_label') or list_name(sc)}.", list_name(sc)))
    else:
        for h in sc["hits"]:
            ai, res = h.get("ai") or {}, h.get("resolution") or {}
            said = (f"AI: {ai.get('suggested') or ai.get('label', '')} at {ai.get('confidence')}%" if ai.get("status") == "done"
                    else "AI: reviewing" if ai.get("status") == "pending" else "AI: no answer")
            detail = (f"{h.get('category', '')}; name match {h.get('score')}% ({h.get('strength', '')}); date of birth "
                      f"{(h.get('dob_result') or 'unknown').lower()}; country {(h.get('country_result') or 'unknown').lower()}. {said}.")
            cost = f"AI decision ({'$%.3f' % ai['cost']})" if isinstance(ai.get("cost"), (int, float)) else "-"
            if res:
                state = {"False positive": "ok", "True match": "fail", "Possible match": "warn"}.get(res.get("status"), "warn")
                screen_rows.append(_row(f"Hit: {h['name']} ({h['uid']})", state, detail + f" Outcome: {res['status']}.",
                                        res.get("by", ""), "Cleared by the AI screening rule" if res.get("auto") else "An analyst's outcome",
                                        cost=cost))
            else:
                screen_rows.append(_row(f"Hit: {h['name']} ({h['uid']})", "wait" if ai.get("status") == "pending" else "warn",
                                        detail + f" Waiting for an analyst: {_hit_reason(h, settings)}.", "AI", "A person gives the outcome",
                                        cost=cost))

    if case.get("status") == "closed":
        c = case.get("closed") or {}
        outcome_rows = [_row(f"Closed: {c.get('outcome', '')}",
                             {"True match": "fail", "Possible match": "warn", "Rejected": "fail"}.get(c.get("outcome"), "ok"),
                             c.get("note", ""), c.get("by", ""), "Rejected by the AI screening rule" if c.get("rejected")
                             else "Auto-verified by the AI screening rule" if c.get("auto") else "Closed by an analyst")]
        if c.get("auto") and (c.get("rules") or {}).get("entry"):
            outcome_rows.append(_row("Closed under the client's closing rules", "ok",
                                     f"{c['rules']['title']} ({c['rules']['version']}): "
                                     + (decision_rules.closing_words(ctx.get(c["rules"]["entry"])) or "its rules") + ".",
                                     "Code, on the context layer", "", cost="Free"))
        d = outbound.last(case)
        if d and d.get("for") == c.get("at"):          # the decision sent to the client's systems
            t = (d.get("tries") or [{}])[-1]
            outcome_rows.append(_row("Decision sent to the client's systems", {"sent": "ok", "failed": "fail"}.get(d["status"], "wait"),
                                     {"sent": f"Delivered to {d['host']} ({t.get('status')}) on {t.get('at', '')[:16]}, event {d['event']}.",
                                      "failed": f"Not delivered to {d['host']} after {len(d['tries'])} tries: {t.get('error') or t.get('status')}.",
                                      "retrying": f"Try {len(d['tries'])} to {d['host']} failed ({t.get('error') or t.get('status')}): trying again.",
                                      }.get(d["status"], f"Queued for {d['host']}."), "Code (webhook)", "", cost="Free"))
    else:
        summary = case_summary(case, settings) or {}
        reasons = summary.get("reasons") or []
        customer = summary.get("label") == "Waiting on the customer"
        outcome_rows = [_row(summary.get("label", "Open"), "wait" if summary.get("label") in ("In progress", "Waiting on the customer") else "warn",
                             "; ".join(reasons[:2]) + ("; …" if len(reasons) > 2 else ""), "",
                             ("The customer sends a proof of address" if poa.waiting(case) and not photo_request.waiting(case)
                              else "The customer sends a new photo") if customer else "A person decides", cost="-")]
    outcome_rows += _process_rows(case)
    rated = decision_rules.risk(case)
    if rated:                                       # the client's risk methodology (a context entry), rated on what the case holds now
        outcome_rows.append(_row(f"Risk: {rated['level']}", {"High": "fail", "Medium": "warn"}.get(rated["level"], "ok"),
                                 ("; ".join(label for _, label in rated["because"]) or "No risk factor found")
                                 + f" (under {rated['entry']['title']}, {rated['entry']['version']}).",
                                 "Code, on the context layer", "", cost="Free"))
    steps = [{"step": "1 · Read the ID", "rows": read_rows}, {"step": "2 · Check the document: SOP rules and fraud", "rows": doc_rows},
             {"step": "3 · Screen the name", "rows": screen_rows}, {"step": "4 · Outcome", "rows": outcome_rows}]
    _costs(steps, case, settings, reader)
    counted = [r["state"] for s in steps[:3] for r in s["rows"]]
    totals = {k: counted.count(k) for k in ("ok", "fail", "warn", "wait", "info", "na")}
    return {"steps": steps, "totals": totals, "rules": len(counted)}


def qc_sampled(case_id, settings):
    """Is the case one of the QC sample (a fixed share, by its ID)?"""
    pct = int(settings.get("auto_qc_pct") or 0)
    return pct > 0 and int(hashlib.sha1(("qc:" + case_id).encode("utf-8")).hexdigest(), 16) % 100 < pct


def auto_verify(case, settings):
    """Once every open hit has the AI's answer: clear the hits the rule calls
    safe, and close the case when that is all of them, or when there is no
    hit and every ID check passed; the rest stay for an analyst. A case the
    rule would close entirely may instead be a QC sample, left for an
    analyst. Returns what it did: "closed", "cleared", "qc sample" or "".
    What may close and what may clear are the client's closing rules (a
    context entry, fincrime/decision_rules), cited on what they decide."""
    settings = decision_rules.effective(case, settings)
    under = (f" (under {settings['_closing']['title']}, {settings['_closing']['version']})" if settings.get("_closing") else "")
    sc = case.get("screening") or {}
    if not settings.get("auto_verify") or case.get("status") == "closed" or not sc or sc.get("error"):
        return ""
    if escalation.holding(case):
        return ""                                   # the PIC, SKOPENOW or EDD decides it
    if places.case_places(case):
        return ""                                   # a sanctioned or prohibited place: a person decides (fincrime/places)
    if name_request.waiting(case):
        return ""                                   # the customer's full name is asked for (fincrime/name_request)
    if data_confirm.rfi_waiting(case):
        return ""                                   # the analyst asked the customer for information (fincrime/data_confirm)
    if _not_accepted(case) or _image_unmasked(case):
        return ""                                   # a document not accepted, or a number not yet masked on the image
    if (sc.get("aml") or {}).get("sandbox"):
        return ""                                   # a sandbox's fixed answer screened no one
    pending = open_hits(case)
    if any((h.get("ai") or {}).get("status") not in ("done", "failed") for h in pending):
        return ""                                   # the AI has not answered on every hit yet
    idv, needs_idv = case.get("idv") or {}, settings.get("auto_needs_idv", True)
    if needs_idv and idv.get("status") == "pending":
        return ""                                   # nor the ID verification
    hits = sc.get("hits") or []
    if not hits:
        if not settings.get("auto_no_hit") or case.get("verdict") != "Pass" or (needs_idv and not idv_approved(case, settings)[0]):
            return ""
        whole, safe = True, []
    else:
        judged = [(h, *hit_is_safe(case, h, settings)) for h in pending]
        safe = [(h, why) for h, ok, why in judged if ok]
        if not safe:
            return ""
        whole = len(safe) == len(pending)
    if whole and qc_sampled(case["id"], settings):
        if not case.get("qc_sample"):
            case["qc_sample"] = {"at": dates.now_str(), "pct": int(settings["auto_qc_pct"])}
        return "qc sample"
    now = dates.now_str()
    for h, why in safe:
        h["resolution"] = {"status": "False positive", "note": "Cleared by the AI screening rule: " + why + under + ".", "by": AUTO_ACTOR,
                           "at": now, "risk": "", "reason": "Date of Birth mismatch" if settings.get("auto_dob_differs") else "",
                           "ai_suggested": "False positive", "agreed": True, "auto": True}
    if open_hits(case):
        return "cleared"
    if poa.waiting(case):
        return "cleared" if safe else ""            # it closes once the proof of address is accepted (finish)
    close(case, AUTO_ACTOR, (f"No {list_name(sc)} record matched the name, and every ID check passed" if not hits
                             else f"Every hit cleared by the AI screening rule ({len(safe)})") + under + ".")
    case["closed"]["auto"] = True
    case["closed"]["rules"] = settings.get("_closing")
    return "closed"


def finish(case, settings):
    """Once a proof of address is accepted (or anything else that held the
    case is done): close the case its hits' outcomes already decide, as
    whoever gave them; otherwise let auto-verify try. Returns what it did."""
    sc = case.get("screening") or {}
    if case.get("status") == "closed" or escalation.holding(case) or poa.waiting(case) or not sc or sc.get("error"):
        return ""
    hits = sc.get("hits") or []
    if hits and not open_hits(case):
        if escalation.route(case, (hits[-1].get("resolution") or {}).get("by", AUTO_ACTOR)):
            return "routed"
        res = [h["resolution"] for h in hits]
        if all(r.get("auto") for r in res):
            rules = decision_rules.effective(case, settings).get("_closing")
            close(case, AUTO_ACTOR, f"Every hit cleared by the AI screening rule ({len(res)}), and the proof of address accepted"
                  + (f" (under {rules['title']}, {rules['version']})" if rules else "") + ".")
            case["closed"].update(auto=True, rules=rules)
        else:
            last = max(res, key=lambda r: r.get("at", ""))
            close(case, last.get("by", ""), "Closed once the proof of address was accepted: every hit had its outcome.")
        return "closed"
    return auto_verify(case, settings)


# The console's alert outcomes (the name-screening page's words) for a hit's confirmation.
ALERT_OUTCOME = {"True match": "True Positive", "Possible match": "Potential Match", "False positive": "False Positive"}
FROM_ALERT_OUTCOME = {v: k for k, v in ALERT_OUTCOME.items()}


# ── the World-Check console view ─────────────────────────────────────────────
# A screening case shown in the simulated World-Check console (wc_case.html,
# wc_match.html), as the 1,000-case book shows its watchlist cases: the case
# is the person on the ID, its matches are the hits. A stand-in hit is the
# file's record built the way that book builds it (recon_book._match: key
# data, places, biography, aliases, dates); a World-Check One hit from what
# the API returned. Built from the case each time, never stored: the hit's
# confirmation is the match's resolution, in the console's words.

WC_STATUS = {"True match": "True positive", "Possible match": "Potential match", "False positive": "False positive"}
FROM_WC_STATUS = {v: k for k, v in WC_STATUS.items()}


def _wc_resolution(hit):
    res = hit.get("resolution")
    if not res:
        return {"status": "Unresolved", "risk": "", "reason": "", "remark": "", "comment": "", "by": "", "at": ""}
    return {"status": WC_STATUS[res["status"]], "risk": res.get("risk", ""), "reason": res.get("reason", ""),
            "remark": res.get("reason", ""), "comment": res.get("note", ""), "by": res["by"], "at": res["at"]}


def _wc_match(hit, key, matched_at):
    from fincrime.data import recon_book, seed      # lazy: the data builders are heavy and import the engines
    row = watchlist.row_of(hit["uid"]) if hit.get("source") == "stand-in" else None
    if row:
        m = recon_book._match(loader.build_case(row, 0), key)
    else:
        listed = hit["dob_text"].split(" (")[0]
        m = seed.wc_match(key=key, wc_id=hit["uid"], name=hit["name"], types=("SIC",), gender="",
                          dobs=[listed] if listed and listed != "Not listed" else [],
                          citizenship=hit["places"].split(";")[0].split(" (")[0], country=hit["places"],
                          category=(hit["category"] or "").upper(), bio=hit["narrative"], aliases=hit.get("aka") or [])
    ai = hit.get("ai") or {}
    m.update(id=hit["uid"], strength=hit["score"] / 100, matched=matched_at, resolution=_wc_resolution(hit),
             ai=dict(ai, status=ai.get("status") or "none", suggested_wc=WC_STATUS.get(ai.get("suggested"), "")))
    return m


def wc_view(case):
    """The case as the World-Check console's case and match pages read it."""
    sc = case.get("screening") or {}
    who = sc.get("person") or person(case.get("read"))
    at = sc.get("at") or case["at"]
    hits = sc.get("hits") or []
    audit = [{"at": at, "actor": "screening", "action": "Case screened",
              "detail": f"{len(hits)} record(s) matched on {sc.get('source_label') or 'World-Check'}."}]
    for h in hits:
        res = h.get("resolution")
        if res:
            how = ", ".join(x for x in (f"{res['risk']} risk" if res.get("risk") else "", res.get("reason", "")) if x)
            audit.append({"at": res["at"], "actor": res["by"], "action": f"Match resolved: {WC_STATUS[res['status']]}",
                          "detail": f"{h['name']} (WC {h['uid']}){' — ' + how if how else ''}. {res.get('note', '')}".strip()})
    for e in case.get("wc_exports") or []:
        audit.append({"at": e["at"], "actor": e["by"], "action": "Case exported", "detail": e["filename"]})
    audit.sort(key=lambda e: e["at"])
    dob = who.get("dob", "") if len(who.get("dob", "")) == 10 and who["dob"][4] == "-" else ""
    return {"id": case["id"], "key": case["id"], "alert_case_id": "", "kyc_case_id": "",
            "primary_name": who.get("name", ""), "gender": {"M": "Male", "F": "Female"}.get((who.get("sex") or "").upper()[:1], ""),
            "dob": dob, "group": "ID screening", "assignee": "Case Unassigned", "rating": "Not Rated", "ongoing_screening": "Off",
            "last_updated": max([at] + [h["resolution"]["at"] for h in hits if h.get("resolution")]),
            "case_details": {"Source": sc.get("source") if sc.get("source") in ("World-Check One", "Didit AML") else "Stand-in (reconciliation log)",
                             "DocumentType": who.get("document_type", ""), "DocumentNo": who.get("document_number", ""),
                             "Nationality": who.get("nationality", ""), "IssuingCountry": who.get("issuing_country", ""),
                             "UploadedBy": case.get("by", ""), "CaseStatus": "Closed" if case.get("status") == "closed" else "Open"},
            "matches": [_wc_match(h, f"{case['id']}-{h['uid']}", at) for h in hits],
            "exports": case.get("wc_exports") or [], "audit": audit}


def wc_export(case, actor):
    """A World-Check export of the case, kept with it (the console's Export)."""
    now = dates.now_str()
    name = "".join(ch for ch in (person(case.get("read"))["name"] or case["id"]).title() if ch.isalnum())
    exports = case.setdefault("wc_exports", [])
    export = {"id": f"exp-{len(exports) + 1}", "filename": f"WorldCheck_{name}_{now.replace('-', '').replace(':', '').replace(' ', '_')}.pdf",
              "at": now, "by": actor}
    exports.append(export)
    return export
