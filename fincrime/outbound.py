"""Decisions sent out: when a case is decided (closed by an analyst, by the
auto-verify rule or rejected by itself) or a business is decided, the
console posts it to the client's systems (the account system that opens or
blocks the account, the case manager, the data warehouse), so nobody keys it
in twice.

The address and the shared secret are on Settings (QC lead). Each message is
JSON, signed with HMAC-SHA256 over its body with the secret, in the header
X-FCC-Signature ("sha256=<hex>"), so the receiver knows it came from this
console and was not changed on the way. A delivery is tried up to three
times (a busy or failing receiver gets a second and third try); every try is
kept on the case, so the case says whether its decision reached the client.
A decision reopened and closed again is sent again, as a new event.

The message carries the decision and what decided it (the context layer's
entries and version), not the ID image and not the document number.

The console has a test receiver of its own (app.py, /api/v1/webhook-test):
point Settings at it to show the whole round trip in a demo.

Nothing here touches the store: app.py saves the records and runs the
deliveries in the background.
"""
import hashlib
import hmac
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request

HEADER = "X-FCC-Signature"
TRIES = 3
WAITS = (0, 5, 20)                              # seconds before each try
DEFAULTS = {"on": False, "url": "", "secret": ""}
KEEP = 10                                       # deliveries kept on a record


def configured(cfg):
    cfg = cfg or {}
    return bool(cfg.get("on") and cfg.get("url") and cfg.get("secret"))


def decided_at(record):
    """When the record was decided ("" while it is not)."""
    if record.get("kind") == "business":
        return (record.get("decision") or {}).get("at", "")
    return (record.get("closed") or {}).get("at", "") if record.get("status") == "closed" else ""


def due(record, cfg):
    """Is there a decision on this record not yet sent (or queued)?"""
    at = decided_at(record)
    if not at or not configured(cfg):
        return False
    last = (record.get("deliveries") or [{}])[-1]
    return last.get("for") != at


def mark(record, cfg, at):
    """A delivery queued for the record's decision: the event's id and where it goes."""
    event_id = "evt_" + secrets.token_hex(8)
    record["deliveries"] = (record.get("deliveries") or [])[-(KEEP - 1):] + [
        {"event": event_id, "for": decided_at(record), "queued": at, "host": host(cfg.get("url")), "status": "queued", "tries": []}]
    return event_id


def host(url):
    return urllib.parse.urlsplit(url or "").netloc or (url or "")[:60]


def sign(body, secret):
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify(body, secret, signature):
    return bool(secret) and hmac.compare_digest(sign(body, secret), signature or "")


def body_of(message):
    return json.dumps(message, ensure_ascii=False, sort_keys=True).encode()


def send(url, body, secret, timeout=10):
    """(HTTP status, error) for one try; status 0 when nothing answered."""
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", HEADER: sign(body, secret), "User-Agent": "fcc-console-webhook/1"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, ""
    except urllib.error.HTTPError as exc:
        return exc.code, f"the receiver answered {exc.code}"
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return 0, str(getattr(exc, "reason", exc))[:200]


def ok(status):
    return 200 <= status < 300


def record_try(record, event_id, at, status, error):
    """Keep one try on the record's delivery; returns that delivery."""
    d = next((x for x in record.get("deliveries") or [] if x.get("event") == event_id), None)
    if d is None:
        return None
    d["tries"].append({"at": at, "status": status, "error": error})
    d["status"] = "sent" if ok(status) else ("failed" if len(d["tries"]) >= TRIES else "retrying")
    return d


def message(record, event_id, at, knew=None):
    """The JSON a decision is sent as. `knew`: context.case_use(record), for
    the entries that decided it."""
    knew = knew or {}
    used = [{"entry": r["id"], "title": r["title"]} for r in knew.get("rows") or []]
    if record.get("kind") == "business":
        d = record.get("decision") or {}
        read = record.get("read") or {}
        return {"event": "business.decided", "id": event_id, "created": at,
                "business": {"id": record["id"], "reference": record.get("reference", ""), "outcome": d.get("outcome"),
                             "decided_by": d.get("by"), "decided_at": d.get("at"), "note": d.get("note", ""),
                             "company": {"name": read.get("company_name", ""), "number": read.get("company_number", ""),
                                         "country": read.get("country", "")},
                             "owners": [{"name": o.get("name"), "share": o.get("share", ""), "id_case": o.get("case", ""),
                                         "id_outcome": o.get("case_outcome", "")} for o in record.get("owners") or []],
                             "context_version": (record.get("context") or {}).get("version", ""), "decided_under": used}}
    closed = record.get("closed") or {}
    read = record.get("read") or {}
    f = read.get("fields") or {}
    return {"event": "case.decided", "id": event_id, "created": at,
            "case": {"id": record["id"], "reference": record.get("reference", ""), "outcome": closed.get("outcome"),
                     "decided_by": closed.get("by"), "decided_at": closed.get("at"), "automatic": bool(closed.get("auto")),
                     "rejected": bool(closed.get("rejected")), "note": closed.get("note", ""),
                     "reasons": [r.get("label") for r in (record.get("rejection") or {}).get("reasons") or []],
                     "person": {"name": f.get("full_name", ""), "document_type": read.get("document_type", ""),
                                "issuing_country": read.get("issuing_country", "")},
                     "seen_in_another_application": bool((record.get("across") or {}).get("flagged"))
                     or any(not x.get("same_person") for x in record.get("across_later") or []),
                     "business": (record.get("business") or {}).get("id", ""),
                     "context_version": (read.get("context") or {}).get("version", ""), "decided_under": used}}


def test_message(at):
    return {"event": "test", "id": "evt_" + secrets.token_hex(8), "created": at,
            "note": "A test event from the console's Settings: the address and the secret work."}


def last(record):
    return (record.get("deliveries") or [None])[-1]
