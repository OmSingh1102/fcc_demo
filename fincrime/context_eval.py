"""Does the context layer change what the AI decides? The Model evaluation
page's answer, measured on the console's own cases, never on the 1,000-case
file.

  free   what the code already holds, no call: on every uploaded ID read
         since the context layer came in, whether its rules passed it,
         flagged it (something the general checks alone did not look for),
         or could not run (no entry yet for that document: a gap to fill);
         and how many hit decisions were made with it.
  paid   the comparison, run when the QC lead asks (it calls the model
         twice a hit): each hit the AI has decided is decided again by the
         Settings model, under the current SOP, with the same similar cases,
         once without the context layer and once with it. Nothing else
         differs, so a difference is the context's. Where an analyst gave
         the hit its outcome, both answers are scored on it. The hits' own
         decisions on the cases are not touched.

A model does not always answer the same twice: one change can be chance; a
change on many hits, or the analysts' agreement going up, is the signal.
A run is a StateStore record (kind "context_eval"); app.py runs it.
"""
from fincrime import id_screening
from fincrime.documents import id_scan

KIND = "context_eval"
OUT_TOKENS = 450              # a decision's answer, about (the estimate's)
IN_TOKENS = 10500             # a decision's prompt when the hit has no record of its own


def _hits(scans, answered_only=False):
    for s in scans:
        for h in (s.get("screening") or {}).get("hits") or []:
            if (h.get("ai") or {}).get("status") != "done":
                continue
            if answered_only and not answer(h):
                continue
            yield s, h


def answer(hit):
    """The analyst's outcome on the hit ("" when none, or the rule cleared it)."""
    res = hit.get("resolution") or {}
    return "" if not res or res.get("auto") else res.get("status", "")


def candidates(scans, answered_only=False):
    return list(_hits(scans, answered_only))


def estimate(pairs, model):
    """What a run of `pairs` costs, at the model's list price: two calls a hit."""
    price_in, price_out = model["price"]
    total = 0.0
    for _s, h in pairs:
        t_in = (h.get("ai") or {}).get("tokens_in") or IN_TOKENS
        total += 2 * (t_in * price_in + OUT_TOKENS * price_out) / 1e6
    return round(total * 1.1, 2)                       # the context adds its entries to one of the two


def new_run(run_id, pairs, model, sop, version, actor, at, scope):
    rows = [{"case": s["id"], "uid": h["uid"], "name": h.get("name", ""), "category": h.get("category", ""),
             "subject": id_screening.person(s.get("read")).get("name", ""), "answer": answer(h), "without": None, "with": None}
            for s, h in pairs]
    return {"id": run_id, "at": at, "by": actor, "status": "running", "model": model["id"], "model_label": model["label"],
            "sop": sop["version"], "context": version, "scope": scope, "rows": rows, "cost": 0.0, "done_at": ""}


def keep(ai):
    """What a run keeps of one decision."""
    if ai.get("status") != "done":
        return {"status": "failed", "error": ai.get("error", "")[:200]}
    return {"status": "done", "suggested": ai["suggested"], "label": ai["label"], "confidence": ai.get("confidence"),
            "reasons": ai.get("reasons") or [], "cost": ai.get("cost", 0), "entries": (ai.get("context") or {}).get("entries") or []}


def summary(run):
    """The run's headline numbers."""
    both = [r for r in run["rows"] if (r["without"] or {}).get("status") == "done" and (r["with"] or {}).get("status") == "done"]
    changed = [r for r in both if r["without"]["suggested"] != r["with"]["suggested"]]
    scored = [r for r in both if r["answer"]]
    return {"rows": len(run["rows"]), "done": sum(1 for r in run["rows"] if r["with"] is not None), "both": len(both),
            "changed": len(changed), "scored": len(scored),
            "right_without": sum(1 for r in scored if r["without"]["suggested"] == r["answer"]),
            "right_with": sum(1 for r in scored if r["with"]["suggested"] == r["answer"]),
            "failed": sum(1 for r in run["rows"] for side in ("without", "with") if (r[side] or {}).get("status") == "failed")}


def free(scans):
    """What the code already holds: the context layer's rules on the reads,
    and the hit decisions made with it."""
    rules = {"ok": 0, "flagged": 0, "na": 0, "before": 0}
    gaps = {}
    for s in scans:
        read = s.get("read") or {}
        if not read or read.get("document_type") == "Not an identity document":
            continue
        row = next((c for c in s.get("checks") or [] if c["label"] == id_scan.CONTEXT_CHECK), None)
        if not row:
            rules["before"] += 1
        elif row["state"] == "ok":
            rules["ok"] += 1
        elif row["state"] in ("warn", "fail", "info"):
            rules["flagged"] += 1
        else:
            rules["na"] += 1
            if "no rules yet" in row["detail"]:
                key = " · ".join(x for x in (read.get("document_type"), read.get("issuing_country")) if x)
                gaps[key] = gaps.get(key, 0) + 1
    decided = [h.get("ai") or {} for _s, h in _hits(scans)]
    return {"rules": rules, "gaps": sorted(gaps.items(), key=lambda t: -t[1]),
            "with_context": sum(1 for a in decided if (a.get("context") or {}).get("version")),
            "without_context": sum(1 for a in decided if not (a.get("context") or {}).get("version"))}
