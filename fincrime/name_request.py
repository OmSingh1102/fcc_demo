"""Ask the customer for their full name: the hit-decision rules' answer to a
customer whose name is shorter than a listed name.

When every word of the customer's name is in a listed name that has words
more (Daniel Moreno against Daniel Ivan Moreno), the name settles nothing:
the ID may leave a middle name out. Unless another reason settles the hit,
the client's rules ask the customer for their middle name, or for an ID
that shows more of their name (fincrime/hit_rules: ask_full_name). The AI
suggests it on the hit; an analyst sends the request; the case then waits
on the customer. The answer (from the client's system by the intake API,
or typed by the analyst from the customer's reply) must hold the name on
the ID; the hits it was asked for go to the AI again with it, and the rules
compare the full name with the listed one.

The words are the context layer's messages entry (fincrime/customer_words:
"Your full name"), so asking costs nothing. Every request is kept on the
case (requests), for the Resubmit requests tracker. Nothing here calls a
model or touches the store.
"""
from fincrime import context as ctx, customer_words, hit_rules

WAITING, ANSWERED, WITHDRAWN = "waiting", "answered", "withdrawn"


def askable(case):
    """The hits whose AI answer asks for the customer's full name, not yet
    given an outcome."""
    if case.get("status") == "closed":
        return []
    return [h for h in (case.get("screening") or {}).get("hits") or []
            if not h.get("resolution") and (((h.get("ai") or {}).get("rule_check") or {}).get("ask_full_name"))]


def waiting(case):
    return case.get("status") != "closed" and (case.get("name_request") or {}).get("status") == WAITING


def message(case):
    texts, _, _ = customer_words.words(case.get("read"))
    return customer_words.fill(texts["full_name"])


def ask(case, uids, actor, at):
    """The request, on the case: it waits on the customer's full name."""
    if waiting(case):
        raise ValueError("The customer has been asked already: wait for the answer, or withdraw the request.")
    hits = [h for h in askable(case) if not uids or h["uid"] in uids]
    if not hits:
        raise ValueError("No hit on this case asks for the customer's full name.")
    words = customer_words.entry_for(case.get("read"))
    case["name_request"] = {"status": WAITING, "at": at, "by": actor, "uids": [h["uid"] for h in hits],
                            "listed": [h["name"] for h in hits], "message": message(case),
                            "words": ctx.cite(words) if words else None}
    case.setdefault("requests", []).append({"kind": "full_name", "at": at, "by": actor, "uids": case["name_request"]["uids"]})
    return case["name_request"]


def _id_name(case):
    return ((case.get("screening") or {}).get("person") or {}).get("name") or ""


def answer(case, full_name, actor, at):
    """The customer's full name: kept on the case and on the screened person
    (hit_rules.customer_name uses it). It must hold every word of the name on
    the ID. Returns the uids to decide again."""
    if not waiting(case):
        raise ValueError("The case does not wait on the customer's full name.")
    full_name = " ".join((full_name or "").split())[:200]
    mine, given = hit_rules.words(_id_name(case)), hit_rules.words(full_name)
    if not given:
        raise ValueError("Write the full name the customer gave.")
    if len(hit_rules._held(mine, given)) < len(mine):
        raise ValueError(f"The name given, {full_name}, does not hold the name on the ID ({_id_name(case)}): check it with the "
                         "customer, or ask for an ID that shows it.")
    req = case["name_request"]
    req.update(status=ANSWERED, answered_at=at, answered_by=actor, answer=full_name)
    case.setdefault("screening", {}).setdefault("person", {})["full_name_given"] = full_name
    for r in reversed(case.get("requests") or []):
        if r.get("kind") == "full_name" and not r.get("answered_at"):
            r.update(answered_at=at, answer=full_name)
            break
    return list(req["uids"])


def withdraw(case, actor, at):
    """An analyst decides the hits without the customer's answer."""
    if not waiting(case):
        raise ValueError("The case does not wait on the customer's full name.")
    case["name_request"].update(status=WITHDRAWN, withdrawn_at=at, withdrawn_by=actor)
    for r in reversed(case.get("requests") or []):
        if r.get("kind") == "full_name" and not r.get("answered_at"):
            r.update(withdrawn_at=at)
            break
