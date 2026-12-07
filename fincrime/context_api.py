"""The Context API: the context layer as a service. The product is the
knowledge, not a workflow: any workflow or AI agent the client already has
(its onboarding portal, its case manager, an agent of its own) asks the
layer what applies to an ID or a company and why, and gets the answer with
the entries and the version that give it. The console's own Cases and
Businesses are one such client, a sandbox to see it at work.

  layer()          the entries in force, each with what it feeds
  entry(id)        one entry: its header, its knowledge, its versions
  resolve(body)    for an ID (or a company document) as the caller read it:
                   the entries that match, the document's rules and what
                   they find, what would reject it, the tip for a new photo,
                   what the AI deciding a watchlist hit is given, and
                   whether applications are compared; every part citing its
                   entry and version
  lesson(body)     a correction from the caller's own workflow: it goes to
                   the QC lead like an analyst's, and once approved becomes
                   the layer's next version

No model is called: an answer costs nothing and is the same every time for
the same version. app.py serves it under /api/v1/context (the intake API's
keys) and on the Context API page.
"""
from fincrime import across, auto_reject, context as ctx, customer_words, decision_rules, escalation, kyb, poa
from fincrime.documents import id_scan, postprocess

FIELDS = [k for k, _ in id_scan.FIELDS]


def _cite(entry):
    return ctx.cite(entry) if entry else None


def summary(e):
    return {"id": e["id"], "title": e["title"], "kind": e["kind"], "countries": e["countries"], "documents": e.get("documents") or [],
            "used_by": e["used_by"], "feeds": ctx.feeds(e), "version": e.get("n", 1)}


def layer():
    return {"context_version": ctx.version(), "entries": [summary(e) for e in ctx.entries()],
            "steps": dict(ctx.STEPS)}


def entry(entry_id):
    e = ctx.get(entry_id)
    if not e:
        return None
    head = {k: e.get(k) for k in ("reader_note", "fields", "date_order", "number_format", "number_note", "number_check", "valid_years",
                                  "rejects_on", "photo_tips", "compares", "min_number", "owner_threshold", "new_company_months",
                                  "bad_status", "fraud_findings",
                                  "sanctions_words", "pep_words", "adverse_media_words") + ctx.PROCESS_KEYS if e.get(k) not in (None, "", [])}
    if e["kind"] == customer_words.KIND:
        head["messages"] = customer_words.parse_body(e["body"])
    return dict(summary(e), rules=head, knowledge=e["body"], context_version=ctx.version(),
                versions=[{"version": v.get("n", 1), "by": v.get("by", ""), "at": v.get("at", ""), "note": v.get("note", ""),
                           "source": v.get("source", "")} for v in ctx.history(entry_id)])


def read_from(body):
    """An ID as the caller read it: its document type and country, and its
    fields (at the top level or under "fields"), as the console's reader
    returns them."""
    body = body or {}
    given = dict(body.get("fields") or {})
    given.update({k: body[k] for k in FIELDS if k in body})
    f = {k: str(given.get(k) or "").strip() for k in FIELDS}
    return {"document_type": str(body.get("document_type") or "").strip(), "issuing_country": str(body.get("issuing_country") or "").strip(),
            "readable": True, "problems": [str(x) for x in body.get("problems") or []][:6], "fields": f,
            "mrz": [str(x) for x in body.get("mrz") or []][:3], "uncertain": [], "altered": body.get("altered") is True,
            "image_signs": [x for x in body.get("image_signs") or [] if x in id_scan.IMAGE_SIGNS], "note": ""}


def resolve(body, settings):
    """What the context layer says about one ID, or a company document when
    `kind` is "company". ValueError when the body will not do."""
    body = body or {}
    if body.get("kind") == "company" or body.get("company_number") or body.get("document_type") in kyb.DOC_TYPES:
        return resolve_company(body)
    read = read_from(body)
    if not read["document_type"] or read["document_type"] not in id_scan.DOC_TYPES:
        raise ValueError(f"document_type: one of {', '.join(id_scan.DOC_TYPES[:-1])} (or kind: company for a company document).")
    if not read["issuing_country"]:
        raise ValueError("issuing_country: the country that issued the document, as it prints it or as a code (GBR, India …).")
    found = ctx.matched(read)
    doc = ctx.decision_entry(read)
    rules_entry, findings, passed = ctx.document_findings(read, id_scan._iso)
    checks = id_scan.checks(read, min_age=settings.get("min_age", 18), rules=settings.get("check_rules"))
    case = {"id": "API", "status": "open", "read": read, "checks": checks}
    keys, source = auto_reject.rules_for(case, settings)
    reasons = auto_reject.found(case, settings)
    seen, compares = across.rule()
    closing = decision_rules.closing_entry(case)
    rated = decision_rules.risk(dict(case, verdict=id_scan.verdict(case)))
    return {
        "context_version": ctx.version(),
        "matched": [{"entry": e["id"], "title": e["title"], "kind": e["kind"], "feeds": ctx.feeds(e)} for e in found],
        "document": ({"entry": _cite(doc), "reader_note": doc.get("reader_note", ""), "prints": doc.get("fields") or [],
                      "photo_tip": doc.get("photo_tips", "")} if doc else None),
        "dates": (lambda order, e: {"order": order, "entry": _cite(e)} if order else
                  {"order": "", "entry": None, "note": "The context layer gives no date order for this document or country: a date "
                                                       "printed 03/04/1991 is marked unsure."})(*postprocess.known_order(read)),
        "rules": ({"entry": _cite(rules_entry), "passed": passed, "findings": findings} if rules_entry
                  else {"entry": None, "note": "The context layer has no rules yet for this document type and country."}),
        "rejection": {"decided_by": source if source.get("settings") else {"entry": source},
                      "rejects_on": [auto_reject.RULE_LABEL[k] for k in keys],
                      "would_reject": [{"rule": r["rule"], "label": r["label"], "detail": r["detail"]} for r in reasons]},
        "checks": [{"label": c["label"], "state": c["state"], "detail": c["detail"]} for c in checks],
        "hit_decisions_get": [{"entry": e["id"], "title": e["title"]} for e in found if "decision" in e["used_by"]],
        "compared_across_applications": {"entry": _cite(seen), "on": compares, "min_number": across.min_number()} if seen else None,
        "customer_messages": {"entry": _cite(customer_words.entry_for(read)),
                              "fraud_findings": list(auto_reject.fraud_rule(case)[0]), "fraud_entry": _cite(auto_reject.fraud_rule(case)[1])},
        "closing": {"entry": _cite(closing), "rules": decision_rules.closing_words(closing)} if closing else None,
        "risk_before_screening": ({"level": rated["level"], "because": [label for _, label in rated["because"]], "entry": rated["entry"]}
                                  if rated else None),
        "process": _process(case),
    }


def _process(case):
    """The client's process for this ID: where a fake goes, what a proof of
    address must be, what happens to a possible or true match, the clocks
    and the QC share; each citing its entry (None when no entry says)."""
    flow, where = escalation.rules(case), poa.rules(case)
    return {
        "fraud": {"action": flow["fraud_action"], "to": {"escalate": "the escalation PIC (L2)", escalation.REVIEW_AFTER: "rejected by itself, then reviewed by the escalation PIC (L2)"}
                  .get(flow["fraud_action"], "rejected by itself"),
                  "entry": flow["_entry"]},
        "proof_of_address": ({"required": where["poa_required"], "max_months": where["poa_max_months"],
                              "restricted_countries": where["restricted_countries"],
                              "id_from_a_restricted_country": bool(poa.id_countries(case) & set(where["restricted_countries"])),
                              "entry": where["_entry"]} if where["_entry"] else None),
        "match": ({"goes_to_edd": flow["edd_on"], "us_person": escalation.us_person(case),
                   "skopenow_first": bool(flow["us_person_check"] and escalation.us_person(case)), "pep_approver": flow["pep_approver"],
                   "entry": flow["_entry"]} if flow["edd_on"] else None),
        "service_levels": ({"confirm_and_screen_hours": flow["sla_hours"], "edd_days": flow["sla_edd_days"],
                            "qc_closed_pct": flow["qc_closed_pct"], "entry": flow["_entry"]} if flow["_entry"] else None),
    }


def resolve_company(body):
    """What the context layer says about a company document: its entry,
    the checks on the company, and who must be identified."""
    raw = dict(body)
    raw.setdefault("document_type", "Company register extract")
    read = kyb.normalise(raw)
    if not read["company_name"] and not read["company_number"]:
        raise ValueError("A company needs company_name or company_number, with its country.")
    e = kyb.entry_for(read)
    people = kyb.owners_from(read, e)
    return {"context_version": ctx.version(), "entry": _cite(e), "owner_threshold": kyb.threshold(e),
            "bad_status": (lambda words, said: {"words": words, "entry": _cite(said)})(*kyb.bad_status(e)),
            "checks": kyb.checks(read, e),
            "people": [{"name": p["name"], "roles": p["roles"], "share": p["share"], "must_be_identified": p["must"], "why": p["why"]}
                       for p in people]}


def lesson_record(body, actor, at, seq):
    """A lesson sent by the caller's own workflow (source "api"): what it
    saw go wrong, for the QC lead. ValueError when it will not do."""
    from fincrime import lessons
    body = body or {}
    what = str(body.get("what") or "").strip()
    if len(what) < 10:
        raise ValueError("what: the correction, in a sentence at least (what was wrong and what is right).")
    read = read_from(body) if body.get("document_type") else {}
    target = str(body.get("entry") or "").strip()
    if target and not ctx.get(target):
        raise ValueError(f"entry: there is no entry {target}.")
    if not target:
        target = ((ctx.decision_entry(read) or {}).get("id") if read else "") or lessons.HIT_ENTRY
    case = {"id": str(body.get("reference") or "").strip()[:120] or "external", "read": read}
    return lessons._record("api", case, actor, at, seq, analyst="The client's system", words=what[:1200], entry=target,
                           draft=what[:1200], external=True)
