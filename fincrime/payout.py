"""Who is paid: a payout's name held to the customer's verified ID.

The client screens its payouts as well as its customers. Before a payout's
watchlist alert is worked, the analyst checks that the person paid is the
verified customer: the payout's name must be contained in the name on the
verified ID (Maria Lopez in Maria Elena Lopez Garcia), the father's name
counted as part of it where the names entry says so (Khalid Rahman in Khalid
Bin, son of Faisal Rahman). Contained: the same person, and the alert is
worked as usual. Not contained (Ana Ruiz for Maria Lopez; a surname the ID
does not have): L1 escalates it, and the level the Escalation entry names
(payout_by, L2 by default) rejects the payout, since the person paid is not
the verified user (or allows it, with the reason).

Words, not a model: the words are compared as the hit-decision rules
compare names (fincrime/hit_rules: legal forms and particles aside; joined
or split). Every check is kept on the case (payouts). Nothing here calls a
model or touches the store.
"""
from fincrime import hit_rules
from fincrime.utils import dates

MATCHED, ESCALATED, REJECTED, ALLOWED = "matched", "escalated", "rejected", "allowed"


def decides(case=None):
    """The levels that decide an escalated payout: the Escalation entry's payout_by."""
    from fincrime import escalation                # escalation imports the context layer too
    return tuple(escalation.rules(case)["payout_by"])


def _decides_words(case):
    return " or ".join(decides(case))


def verified_name(case):
    """The customer's verified name, the father's name counted where the
    names entry says so."""
    from fincrime import id_screening              # id_screening imports the rules this module uses
    who = dict((case.get("screening") or {}).get("person") or id_screening.person(case.get("read")))
    return hit_rules.customer_name(who)


def check(case, paid_name, actor, at=None):
    """The check, kept on the case: {n, name, verified, match, missing, status, why, at, by}."""
    if not (case.get("read") or {}).get("fields"):
        raise ValueError("The case has no verified ID to check a payout against.")
    paid_name = " ".join((paid_name or "").split())[:200]
    verified = verified_name(case)
    drop = hit_rules._drop(hit_rules.for_case(case))
    paid, mine = hit_rules.words(paid_name, drop), hit_rules.words(verified, drop)
    if not paid:
        raise ValueError("Write the name the payout goes to.")
    held = hit_rules._held(paid, mine)
    missing = [paid[i] for i in range(len(paid)) if i not in held]
    match = not missing
    rec = {"n": len(case.get("payouts") or []) + 1, "name": paid_name, "verified": verified, "match": match,
           "missing": missing, "status": MATCHED if match else ESCALATED, "at": at or dates.now_str(), "by": actor,
           "why": (f"{paid_name} is contained in the verified name, {verified}: the same person; work the payout's alert as usual."
                   if match else
                   f"{', '.join(w.title() for w in missing)} {'is' if len(missing) == 1 else 'are'} not in the verified name, "
                   f"{verified}: the person paid is not the verified customer. Escalated to {_decides_words(case)}, "
                   "who rejects the payout.")}
    case.setdefault("payouts", []).append(rec)
    return rec


def decide(case, n, decision, note, actor, levels, at=None):
    """The answer of the level that decides (payout_by) on an escalated
    payout: reject it (the person paid is not the verified user), or allow
    it with the reason."""
    rec = next((p for p in case.get("payouts") or [] if p.get("n") == n), None)
    if not rec or rec["status"] != ESCALATED:
        raise ValueError("No escalated payout check by that number.")
    if not set(levels) & set(decides(case)):
        raise ValueError(f"Only {_decides_words(case)} decides an escalated payout.")
    if decision not in ("reject", "allow"):
        raise ValueError("Reject the payout, or allow it.")
    note = (note or "").strip()
    if decision == "allow" and not note:
        raise ValueError("Say why the payout may go to someone other than the verified customer.")
    rec.update(status=REJECTED if decision == "reject" else ALLOWED,
               decided={"by": actor, "at": at or dates.now_str(), "note": note[:1000]})
    return rec


def escalated(case):
    return [p for p in case.get("payouts") or [] if p.get("status") == ESCALATED]
