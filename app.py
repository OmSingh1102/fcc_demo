"""FinCrime KYC/KYB Operations Hub — demo.

One Flask module, thin routes, all logic in the fincrime/ package. Built the
way the ChargeShield demo is built: no factory, no blueprints, demo data
loaded at import so the reloader's two processes agree, a SQLite state store
that survives a restart, one stylesheet, no JS framework.

Sections, in order: Modular imports · App Setup · Sign-in, analysts and roles
· Tenant · Nav tables · State · Context processor · Auth routes · KYC case
management · Documents · Name screening · World-Check (simulated) · Queues ·
Operations hub (My Work, Pipeline, Trackers, Investigation file, Audit log,
QC, Routing) · Analytics · Demo affordances · Main.
"""
import base64
import binascii
import copy
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import threading
import time
from functools import wraps
from urllib.parse import urlsplit

from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template, request,
                   session, url_for)
from markupsafe import Markup, escape
from werkzeug.security import check_password_hash, generate_password_hash

try:  # A deployed copy reads .env (see .env.example); a dev checkout has none.
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass

# ─── Modular imports ───────────────────────────────────────────────────────────
from fincrime.adapters import azure_docintel, didit, idv_vendor, world_check
from fincrime.analytics.audit_log import AuditLogConsole
from fincrime.analytics.case_list import PAGE_SIZES, PER_PAGE, CaseListConsole, read_query as read_case_query
from fincrime.analytics.ai_console import AiScreeningConsole
from fincrime.analytics.dashboard import AnalyticsConsole
from fincrime.analytics.pipeline import PipelineConsole
from fincrime.analytics.queues import QueueConsole
from fincrime.analytics.routing_console import RoutingConsole
from fincrime.analytics.trackers import TrackerConsole, to_csv
from fincrime.analytics.work import WorkConsole
from fincrime import (across, ai_qa, auto_reject, before_after, benchmark, client_docs, context as context_layer, context_api, context_proof, data_confirm, decision_rules, kyb,
                      outbound, context_eval, decision_model, escalation, hit_rules, id_screening, lessons, masking, name_request, payout,
                      photo_request, places, poa, sop_parts, upload_eval, watchlist)
from fincrime.data import vocab
from fincrime.data import recon_book
from fincrime.data.loader import SEED_VERSION, book_from, index_by_id, load_seed, relabel
from fincrime.data.seed import analyst as seed_analyst
from fincrime.data.state_store import StateStore
from fincrime.documents import company_samples, id_scan, ocr, postprocess, samples, svg_cards, uploads
from fincrime.engines import (ai_agent, ai_review, ai_screening, case_documents, investigation, qc, recommendation, routing, screening,
                              segregation, sla, sop, worldcheck, workflow)
from fincrime.engines.errors import WorkflowError
from fincrime.engines.wc_report_pdf import render_wc_export
from fincrime.utils import dates
from fincrime.utils.text import display_name, initials, translit

# ─── App Setup ─────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "fincrime-dev-key")
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024       # a CSV with a ZIP of its cases' ID images

# The state store must never raise — its restore runs at import, so an
# unwritable or locked database would take the app down rather than merely
# losing a decision. It reports here instead.
StateStore.on_error = app.logger.warning

DEBUG = os.environ.get("DEBUG", "1") == "1"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8010"))


def _who(value):
    """An email as a display name; anything else (system, FCC Router) as is."""
    return display_name(value) if "@" in (value or "") else (value or "-")


# Jinja *globals*, not context-processor values: a macro imported with
# {% from "_badges.html" import ... %} does not see the render context, but it
# does see globals, and the badge macros need the status colour map.
app.jinja_env.globals.update(status_tone=vocab.STATUS_TONE, vocab=vocab,
                             icon=app.jinja_env.get_template("_icon.html").module.icon,
                             ai_summary=ai_screening.summary, shown_workflow=ai_screening.shown_workflow, sop=sop)
app.jinja_env.filters.update(wc_date=dates.wc_date, wc_dt=dates.wc_datetime, who=_who, translit=translit)
app.jinja_env.filters["list_name"] = lambda sc: id_screening.list_name(sc)

# ─── Sign-in, analysts and roles ───────────────────────────────────────────────
# Demo gate only: one shared password, a profile picker, the session cookie
# signed with the dev secret above. It decides which analyst the app records
# as the actor — it is not a security control.
DEMO_PASSWORD = os.environ.get("STRAIVE_DEMO_PASSWORD", "1234")
DEMO_MODE = os.environ.get("DEMO_MODE", "1") == "1"
# The console's case book: "screening" (the default) starts with no case and
# makes one of every ID uploaded on Scan ID, screened against World-Check
# (the World-Check records of the reconciliation log until a World-Check One
# key is entered on Settings); "file" is the 1,000 cases of the
# reconciliation log the client sent; "demo" is the nineteen scripted
# scenarios and their filler, which the test suite and the original
# walkthrough use. Read once; /reset reloads the same book.
CASE_BOOK = book_from(os.environ.get("CONSOLE_CASES"))
# The screens a person works a case on (the case list and pages, the World-Check screen, businesses, trackers, QC)
# are on, beside "Try it". CONSOLE_WORKFLOW=off takes them off the ID screening demo's menu and opens Try it
# instead; their code stays either way, and the other books always keep them.
WORKFLOW_SHOWN = CASE_BOOK != "screening" or os.environ.get("CONSOLE_WORKFLOW", "on").strip().lower() not in ("0", "off", "no", "false")
CASE_BOOK_LABEL = {"screening": "ID screening (no case until an ID is uploaded)",
                   "file": "reconciliation log (1,000 cases)", "demo": "scripted demo (19 scenarios + filler)"}
# The screening book keeps its own database, so its empty start never
# touches the work stored on the 1,000 cases (switching books clears the
# console's records of the database it opens).
SCREENING_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fincrime_screening.db")
if CASE_BOOK == "screening" and not os.environ.get("FCC_STATE_DB"):
    StateStore.path = SCREENING_DB


def _home_endpoint():
    return "scan_id" if CASE_BOOK == "screening" else "kyc_list"


def _landing_url():
    """Where signing in (and the site's root) opens: in the ID screening
    demo, what the AI knows (the context layer: the product, where the
    workflow is plumbing); the console's home in the other books."""
    return url_for("context_page" if CASE_BOOK == "screening" else _home_endpoint())
# The records the console owns in the state store; a new seed stamp clears
# only these.
CONSOLE_KINDS = ("kyc", "alert", "wc", "analyst", "settings", "upload")
# Only advertise the password on the card while it is the built-in one.
_SHOW_DEMO_HINT = "STRAIVE_DEMO_PASSWORD" not in os.environ

ROLE_LABEL = {"L1": "L1 Analyst", "L2": "L2 Analyst", "EDD": "EDD Analyst", "QC": "QC Lead"}
PUBLIC_ENDPOINTS = {"portal", "login", "logout", "static", "api_cases", "api_case", "api_case_photo",
                    "api_webhook_test", "api_context", "api_context_entry", "api_context_resolve", "api_context_lessons"}     # the API checks its own key

ANALYSTS = []            # filled by _load_seed
ANALYST_BY_KEY = {}
ANALYST_BY_EMAIL = {}


def _analyst():
    return ANALYST_BY_KEY.get(session.get("user"))


def _actor() -> str:
    return session.get("email", "")


def _levels() -> set:
    return set(session.get("roles") or [])


def _analysts_with(levels, tenant) -> str:
    """'Amara Iyer, Jon Miranda or Mario Kim': who holds one of `levels` on
    `tenant`, for the hints that say who can act."""
    names = [a["name"] for a in ANALYSTS if set(levels) & set(a["roles"]) and tenant in a["tenants"]]
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " or " + names[-1]


def _password_hash() -> str:
    """The password set on Settings (a hash), on the screening book; "" for the demo password."""
    return SCREEN_SETTINGS.get("password_hash", "") if CASE_BOOK == "screening" else ""


def _check_password(password: str) -> bool:
    if _password_hash():
        return check_password_hash(_password_hash(), password or "")
    return hmac.compare_digest((password or "").encode("utf-8"), DEMO_PASSWORD.encode("utf-8"))


def _safe_next(target: str, fallback=None) -> str:
    """Only follow same-site paths. Rejects absolute and protocol-relative URLs."""
    if target and target.startswith("/") and target[1:2] not in ("/", "\\"):
        return target
    return fallback or url_for(_home_endpoint())


def _back(fallback=None) -> str:
    """The page the request came from, when it is one of ours; else home. A
    refused action leaves the analyst where they were, with the reason shown
    as a notification (see _flashes.html)."""
    ref = urlsplit(request.referrer or "")
    if ref.scheme in ("http", "https") and ref.netloc == request.host and ref.path.startswith("/"):
        return ref.path + (f"?{ref.query}" if ref.query else "")
    return fallback or url_for("kyc_list")


def role_required(*levels):
    """Restrict a view to analysts holding one of the given levels. A
    signed-in analyst without the level is sent back to the page they came
    from (home when unknown) with the reason as a notification — the nav
    never offered them the link, but a shared button such as Reserve can
    still be pressed."""
    allowed = set(levels)

    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not session.get("user"):
                return redirect(url_for("login", next=request.path))
            if allowed and not (_levels() & allowed):
                flash(f"That action needs {' or '.join(sorted(allowed))} access.", "error")
                return redirect(_back())
            return view(*args, **kwargs)
        return wrapper
    return decorator


@app.before_request
def _require_sign_in():
    """Everything outside PUBLIC_ENDPOINTS needs a session. One hook rather
    than a decorator on each route: easier to audit, impossible to forget."""
    if request.endpoint is None or request.endpoint in PUBLIC_ENDPOINTS:
        return None
    if not session.get("user") or session.get("user") not in ANALYST_BY_KEY:
        for key in ("user", "email", "name", "role", "roles", "tenant"):
            session.pop(key, None)
        return redirect(url_for("portal"))
    # A deep link may name the tenant, the way the real tool's URLs do.
    wanted = request.args.get("tenant")
    if wanted in vocab.TENANTS and wanted in (_analyst() or {}).get("tenants", []):
        session["tenant"] = wanted
    return None


# ─── Tenant ────────────────────────────────────────────────────────────────────
def _tenant() -> str:
    a = _analyst() or {}
    allowed = a.get("tenants") or ["ttlive"]
    t = session.get("tenant")
    return t if t in allowed else allowed[0]


# ─── Nav tables ────────────────────────────────────────────────────────────────
TOP_TABS = [
    {"label": "Case Management", "endpoint": "kyc_list"},
]

# Which side-nav entry a page belongs to, by endpoint prefix. Order matters:
# `kyc_` catches kyc_file / kyc_qc_review before the hub prefixes.
_NAV_OWNER = (("kyc_", "kyc_list"), ("document", "kyc_list"), ("ns_", "ns_queue"), ("wc_", "ns_queue"),
              ("queue_", "queue_l2"), ("analytics", "analytics"),
              ("work", "work"), ("pipeline", "pipeline"), ("trackers", "trackers"), ("audit_log", "audit_log"),
              ("ai_", "ai_screening"), ("qc_", "qc_sampling"), ("routing_", "routing_console"), ("sop_", "sop_page"), ("architecture", "architecture"), ("model_evaluation", "model_evaluation"), ("scan", "scan_id"),
              ("screening_sop", "screening_sop"), ("screening_settings", "screening_settings"), ("screening_trackers", "screening_trackers"), ("overview", "overview"), ("quality", "quality"), ("application", "scan_id"),
              ("context_learning", "context_learning"), ("context_lesson", "context_learning"), ("context_api", "context_api_page"),
              ("context", "context_page"), ("kyb", "kyb_list"), ("try_", "try_page"), ("before_after", "before_after_page"))


def _nav_owner(endpoint: str) -> str:
    for prefix, owner in _NAV_OWNER:
        if (endpoint or "").startswith(prefix):
            return owner
    return ""


def _qc_pending_count():
    """Memoised per request: the nav and the QC page both ask."""
    if not hasattr(g, "qc_pending"):
        g.qc_pending = len(qc.pending(KYC_CASES, _tenant()))
    return g.qc_pending


def _side_nav():
    """The left menu in sections: the cases an analyst works, the screening,
    the hub SOP 5.2 asks for on top of the as-is screens, the reports."""
    owner = _nav_owner(request.endpoint)
    setup = [
        {"label": "Screening SOP", "title": "The SOP the AI decides World-Check hits by", "icon": "book",
         "endpoint": "screening_sop", "active": owner == "screening_sop"},
        {"label": "Settings", "title": "World-Check connection, models, search", "icon": "sliders",
         "endpoint": "screening_settings", "active": owner == "screening_settings"},
    ]
    insights = [
        {"label": "Architecture", "icon": "layers", "endpoint": "architecture", "active": owner == "architecture"},
        {"label": "Model evaluation", "icon": "activity", "endpoint": "model_evaluation", "active": owner == "model_evaluation"}]
    if CASE_BOOK == "screening":                    # the product is the knowledge; the workflow is a sandbox to see it at work
        waiting = sum(1 for r in _lessons() if r.get("status") == "open")
        try_it = {"label": "Try it", "title": "Upload an ID: what the AI reads, checks and decides, and the knowledge it used",
                  "icon": "zoom-in", "endpoint": "try_page", "active": owner == "try_page"}
        before = {"label": "Before and after", "title": "The client's process today, stage by stage, beside what this console adds",
                  "icon": "columns", "endpoint": "before_after_page", "active": owner == "before_after_page"}
        knowledge = [
            {"label": "What the AI knows", "title": "The context layer: documents, names, addresses, fraud signs and companies, by "
             "country, how they connect, and what that knowledge decided", "icon": "database", "endpoint": "context_page",
             "active": owner == "context_page"},
            {"label": "How it learns", "title": "Lessons from analysts and the client's systems, approved into new versions",
             "icon": "refresh-cw", "endpoint": "context_learning", "active": owner == "context_learning", "count": waiting or None},
            {"label": "Screening SOP", "title": "The SOP the AI decides watchlist hits by", "icon": "book", "endpoint": "screening_sop",
             "active": owner == "screening_sop"},
            {"label": "Context API", "title": "Any workflow or AI agent asks the knowledge: what applies to this ID, and why",
             "icon": "link", "endpoint": "context_api_page", "active": owner == "context_api_page"},
            {"label": "Does it help?", "title": "The same decisions with and without the knowledge, and the models measured",
             "icon": "activity", "endpoint": "model_evaluation", "active": owner == "model_evaluation"}]
        if not WORKFLOW_SHOWN:                      # no workflow: the knowledge, and one page to try it on an ID
            return [{"title": "The knowledge", "items": knowledge}, {"title": "See it", "items": [before, try_it]},
                    {"title": "Setup", "items": [setup[1]]}]
        return [
            {"title": "The knowledge", "items": knowledge},
            {"title": "See it at work", "items": [
                before, try_it,
                {"label": "Cases", "title": "A sandbox: upload an ID and watch the knowledge decide", "icon": "user-check",
                 "endpoint": "scan_id", "active": owner == "scan_id",
                 "count": sum(1 for s in _scans() if s.get("status") == "open" and not photo_request.waiting(s))},
                {"label": "Businesses", "title": "A sandbox: a company onboarded on its register extract, its owners identified",
                 "icon": "briefcase", "endpoint": "kyb_list", "active": owner == "kyb_list",
                 "count": sum(1 for b in _businesses() if b.get("status") == "open")},
                {"label": "Trackers & QC", "title": "The SOP's trackers (FinCrime, Fraud, EDD) and the QC sample of closed cases, "
                 "filled from the cases", "icon": "list", "endpoint": "screening_trackers", "active": owner == "screening_trackers",
                 "count": sum(1 for x in _scans() if escalation.holding(x) or escalation.open_review(x)) or None}]},
            # How it works, AI QA and Architecture are off the menu (2026-12-01); their pages still open. Today vs our tool
            # was replaced by Before and after.
            {"title": "Setup", "items": [setup[1]]},
        ]
    levels = _levels()
    tenant = _tenant()
    actor = _actor()
    open_l1 =sum(1 for c in KYC_CASES if c["tenant"] == tenant and c["status"] in ("DataConfirming", "DataScreening"))
    open_l2 = sum(1 for c in KYC_CASES if c["tenant"] == tenant and c["status"] == "DataEscalatingL2"
                  and not segregation.hidden_from(c, actor, "L2"))
    cases = [
        {"label": "Due Diligence", "title": "Due Diligence (KYC/KYB)", "icon": "user-check", "endpoint": "kyc_list",
         "active": owner == "kyc_list", "count": open_l1},
        {"label": "My Work", "icon": "clipboard", "endpoint": "work", "active": owner == "work",
         "count": routing.load(actor, KYC_CASES) if actor else 0},
        {"label": "Scan ID", "title": "Scan an ID document (OCR)", "icon": "zoom-in", "endpoint": "scan_id",
         "active": owner == "scan_id"},
    ]
    if levels & {"L2", "EDD", "QC"}:
        cases.append({"label": "L2 / EDD Queue", "icon": "layers", "endpoint": "queue_l2", "active": owner == "queue_l2", "count": open_l2})
    screening = [
        {"label": "Name Screening", "icon": "search", "endpoint": "ns_queue", "active": owner == "ns_queue"},
        {"label": "AI Screening", "icon": "check-circle", "endpoint": "ai_screening_page", "active": owner == "ai_screening"},
        {"label": "SOP rules", "icon": "sliders", "endpoint": "sop_page", "active": owner == "sop_page"},
    ] + setup
    hub = [
        {"label": "Pipeline", "icon": "trending-up", "endpoint": "pipeline", "active": owner == "pipeline"},
        {"label": "Trackers", "icon": "list", "endpoint": "trackers", "active": owner == "trackers"},
        {"label": "Audit Log", "icon": "book", "endpoint": "audit_log", "active": owner == "audit_log"},
    ]
    if "QC" in levels:
        hub.append({"label": "QC Sampling", "icon": "shield-check", "endpoint": "qc_sampling", "active": owner == "qc_sampling",
                    "count": _qc_pending_count()})
    if levels & {"L2", "QC"}:
        hub.append({"label": "Routing", "icon": "sliders", "endpoint": "routing_console", "active": owner == "routing_console",
                    "count": len(routing.unassigned(tenant, KYC_CASES))})
    return [
        {"title": "Cases", "items": cases},
        {"title": "Screening", "items": screening},
        {"title": "Operations Hub", "items": hub},
        {"title": "Insights", "items": [
            {"label": "Analytics", "icon": "bar-chart", "endpoint": "analytics", "active": owner == "analytics"}] + insights},
    ]


# ─── State ─────────────────────────────────────────────────────────────────────
# Bumped on every write; polled by _live_refresh.html so a second screen
# notices a change made on the first.
STATE_VERSION = 0

KYC_CASES, ALERT_CASES, WC_CASES = [], [], []
KYC_BY_ID, ALERT_BY_ID, WC_BY_ID = {}, {}, {}
AI_SETTINGS = {}         # the AI screening rules' switches; one stored record, kind "settings"
SOP_SETTINGS = {}        # the SOP's parameters (engines/sop); one stored record, kind "settings", id "sop"
SCREEN_SETTINGS = {}     # ID screening: models, search, World-Check account (id_screening); kind "settings", id "screening"
photo_request.SETTINGS = SCREEN_SETTINGS   # how alike two spellings of a name must be (same_name_min), read where names are compared


def _bump_state():
    global STATE_VERSION
    STATE_VERSION += 1


def _rebuild_indexes():
    KYC_BY_ID.clear(); KYC_BY_ID.update(index_by_id(KYC_CASES))
    ALERT_BY_ID.clear(); ALERT_BY_ID.update(index_by_id(ALERT_CASES))
    WC_BY_ID.clear(); WC_BY_ID.update(index_by_id(WC_CASES))
    ANALYST_BY_KEY.clear(); ANALYST_BY_KEY.update({a["key"]: a for a in ANALYSTS})
    ANALYST_BY_EMAIL.clear(); ANALYST_BY_EMAIL.update({a["email"]: a for a in ANALYSTS})


def _apply_settings():
    """What Settings rules outside its record: the model calls' retries and,
    on the screening book, the team who sign in."""
    benchmark.RETRY.update(tries=int(SCREEN_SETTINGS.get("llm_retries", 3)), wait=int(SCREEN_SETTINGS.get("llm_retry_wait", 10)))
    if CASE_BOOK == "screening" and SCREEN_SETTINGS.get("team"):
        ANALYSTS[:] = [dict(seed_analyst(p["email"].split("@")[0], p["name"], p["roles"], list(vocab.TENANTS),
                                         scripts=("latin", "cyrillic", "arabic"), kyb=True), email=p["email"])
                       for p in SCREEN_SETTINGS["team"]]
        _rebuild_indexes()


def _model_labels():
    """Every model's name by its ID: the benchmark's, then Settings' catalogue."""
    out = {m["id"]: m["label"] for m in benchmark.MODELS}
    out.update({m["id"]: m["label"] for m in SCREEN_SETTINGS.get("models") or []})
    return out


def _load_seed():
    """Rebuild the case lists from the seed, then lay stored actions back on
    top. Rebinds the lists in place so every reference stays valid — including
    the router's, which is bound to the list objects.

    A stored seed version that differs from the code's means the record shape
    may have moved; the store is cleared and the log says so. Done only in
    the reloader's child (or outside debug) so the parent process never
    wipes the database on its own boot."""
    started = time.perf_counter()
    analysts, kyc, alerts, wc = load_seed(CASE_BOOK)
    app.logger.info("Console case book: %s; %d cases built in %.2f s.", CASE_BOOK_LABEL[CASE_BOOK], len(kyc),
                    time.perf_counter() - started)
    ANALYSTS[:] = analysts
    KYC_CASES[:] = kyc
    ALERT_CASES[:] = alerts
    WC_CASES[:] = wc
    _rebuild_indexes()
    routing.configure(ANALYSTS, KYC_CASES)
    AI_SETTINGS.clear()
    AI_SETTINGS.update(ai_screening.default_settings())
    ai_screening.configure(AI_SETTINGS)
    SOP_SETTINGS.clear()
    SOP_SETTINGS.update(sop.default_settings())
    sop.configure(SOP_SETTINGS)

    in_serving_process = (not DEBUG) or os.environ.get("WERKZEUG_RUN_MAIN") == "true"
    stamp = f"{SEED_VERSION}/{CASE_BOOK}"
    stored = StateStore.seed_version()
    if stored and stored != stamp and in_serving_process:
        app.logger.warning("Seed version or case book changed (%s -> %s); clearing the console's stored state.", stored, stamp)
        StateStore.clear(kinds=CONSOLE_KINDS)
        stored = ""
    if not stored and in_serving_process:
        StateStore.set_seed_version(stamp)

    # cases uploaded in the console: rebuilt from their stored rows, oldest
    # batch first, so the actions stored on them below have a case to land on
    if CASE_BOOK == "file":
        for batch in sorted(StateStore.records("upload"), key=lambda b: b.get("at", "")):
            if batch.get("removed_at"):
                continue                # removed on the Upload page: kept as history, no cases
            _add_uploaded([r for r in batch.get("rows", []) if r.get("kyc_case_id") not in KYC_BY_ID])

    redrawn = _redrawn_cases()
    if redrawn:
        app.logger.info("%d stored record(s) were read from an older drawing of their documents, without the proof of "
                        "address's name, or before the agent read every document; they start again.", len(redrawn))
    redecided = _redecided_cases(redrawn)
    skip = set(redrawn)
    for case_id in redecided:
        skip.add(case_id)
        skip.update(r["id"] for r in _linked(KYC_BY_ID[case_id]) if r)
    restored = (StateStore.restore("kyc", KYC_BY_ID, skip=skip) + StateStore.restore("alert", ALERT_BY_ID, skip=skip)
                + StateStore.restore("wc", WC_BY_ID, skip=skip) + StateStore.restore("analyst", ANALYST_BY_KEY)
                + StateStore.restore("settings", {AI_SETTINGS["id"]: AI_SETTINGS, SOP_SETTINGS["id"]: SOP_SETTINGS}))
    SCREEN_SETTINGS.clear()
    SCREEN_SETTINGS.update(id_screening.settings_from(
        next((r for r in StateStore.records("settings") if r.get("id") == id_screening.SETTINGS_ID), None)))
    _apply_settings()
    _context_load()                     # the context layer: the files, with the versions saved in the console on top
    if restored:
        app.logger.info("Restored %d stored record(s) onto the seed.", restored)
        relabelled = relabel(KYC_CASES, ALERT_CASES, WC_CASES, ANALYSTS)
        if relabelled:
            app.logger.info("Relabelled %d stored value(s) to the console's current names.", relabelled)
        resexed = _sync_sex()
        if resexed:
            app.logger.info("%d stored case(s) take their sex from the file's names now.", resexed)
        replaced = _sync_wc_places()
        if replaced:
            app.logger.info("%d stored watchlist record(s) list every place the file gives now.", replaced)
    if redecided:
        app.logger.info("%d case(s) confirmed on a name or an address the checks now refuse, or asked about a name the "
                        "rules now settle, were decided again on their stored read.", _redecide(redecided))


def _sync_sex():
    """A file case's sex comes from what the file says about its holder
    (filebook documents.holder_sex); records stored before that rule carry a coin toss.
    Bring the case, its screening alert and its watchlist case in line with
    the drawn passport. No one can edit the sex, so nothing a person set is
    overwritten. Returns how many cases changed."""
    alerts = {a.get("kyc_case_id"): a for a in ALERT_CASES}
    changed = 0
    for case in KYC_CASES:
        v = recon_book.VIEWS.get((case.get("recon") or {}).get("id", ""))
        if not v or case.get("agency") or case["client"].get("gender") == v["synth"]["sex"]:
            continue
        case["client"]["gender"] = v["synth"]["sex"]
        label = {"M": "Male", "F": "Female"}[v["synth"]["sex"]]
        alert = alerts.get(case["id"])
        if alert:
            alert.setdefault("screening_info", {})["gender"] = label
            if alert["id"] in WC_BY_ID:
                WC_BY_ID[alert["id"]]["gender"] = label
        changed += 1
    return changed


def _sync_wc_places():
    """A file case's watchlist match lists every place the record gives
    (recon_book.wc_places); matches stored before kept only the first. Bring
    them in line: no one edits a match's places, so nothing a person set is
    overwritten. Returns how many matches gained a place."""
    changed = 0
    for case in KYC_CASES:
        v = recon_book.VIEWS.get((case.get("recon") or {}).get("id", ""))
        wc = _linked(case)[1] if v else None
        if not wc:
            continue
        country, locations = recon_book.wc_places(v)
        for m in wc.get("matches", []):
            if m.get("wc_id") == v["wc"]["uid"]:
                changed += m.get("country") != country
                m["country"] = country
                m["key_data"].update(location=locations[0], locations=locations)
    return changed


def _redrawn_cases():
    """Ids (KYC, screening and watchlist) of stored cases whose ID or proof-
    of-address image has been redrawn since they were stored: what was read or decided on them
    was about another picture, so they keep their seeded state and the AI
    Agent reads them again. So do the cases whose stored read lacks the
    proof of address's name (ai_agent.needs_reread), and those decided
    before the agent read every document (ai_agent.read_before_all_documents)."""
    out = set()
    for stored in StateStore.records("kyc"):
        case = KYC_BY_ID.get(stored.get("id", ""))
        if case is None or "recon" not in case or case_documents.has_uploads(stored):
            continue                    # real images uploaded: nothing was drawn, and the seed would drop them
        if ((stored.get("recon") or {}).get("drawn", "") != case["recon"].get("drawn", "") or ai_agent.needs_reread(stored)
                or ai_agent.read_before_all_documents(stored)):
            out.add(case["id"])
            alert, wc = _linked(case)
            out.update(r["id"] for r in (alert, wc) if r)
    return out


def _redecided_cases(redrawn):
    """{KYC id: the agent's stored record} of the cases it confirmed on a name
    the checks now refuse (ai_agent.confirmed_on_older_names), asked the
    customer about a name the rules now settle (ai_agent.asked_on_older_names)
    or confirmed with an address it would not write now
    (ai_agent.address_written_otherwise): they keep their seeded state, and
    the agent decides them again on the stored read, with no new look at the
    images. A case read again (`redrawn`) is not decided again."""
    out = {}
    for stored in StateStore.records("kyc"):
        case = KYC_BY_ID.get(stored.get("id", ""))
        if case is None or "recon" not in case or case["id"] in redrawn or case_documents.has_uploads(stored):
            continue
        if (ai_agent.confirmed_on_older_names(stored, case) or ai_agent.asked_on_older_names(stored, case)
                or ai_agent.address_written_otherwise(stored, case)):
            out[case["id"]] = stored["ai_agent"]
    return out


def _redecide(stored):
    """Decide again the cases _redecided_cases chose, each on its seed and its
    stored read, as the worker would have (a case a person holds on the seed
    stays theirs, as it would for a read again); save them. Returns how many."""
    done = 0
    for case_id, record in stored.items():
        case = KYC_BY_ID[case_id]
        if not ai_agent.eligible(case):
            continue
        reviewer = case.get("current_reviewer", "")
        alert, wc = _linked(case)
        ai_agent.redecide(case, alert, wc, record)
        if reviewer and case["status"] == "Verified":
            workflow.worklog.close_entry(case, "Verified by the AI Agent", email=reviewer)
        _save("kyc", case)
        if alert:
            _save("alert", alert)
            _save("wc", wc)
        done += 1
    return done


def _add_uploaded(rows):
    """Uploaded rows → cases on the live lists, screened at intake. Returns
    (built cases, [(line, reason)] for rows that could not be built)."""
    built, failed = recon_book.add_rows(rows, len(KYC_CASES) + 1)
    for kyc, alert, wc in built:
        KYC_CASES.append(kyc)
        ALERT_CASES.append(alert)
        WC_CASES.append(wc)
    _rebuild_indexes()
    return [k for k, _, _ in built], failed


def _remove_uploaded(ids):
    """Take uploaded cases off the live lists and out of the store, with the
    screening and watchlist records paired with them. The lists are trimmed
    in place, so the router's binding stays valid. Returns how many went."""
    ids = set(ids)
    paired = {a["id"] for a in ALERT_CASES if a.get("kyc_case_id") in ids}   # a watchlist case shares its alert's id
    gone = sum(1 for c in KYC_CASES if c["id"] in ids)
    KYC_CASES[:] = [c for c in KYC_CASES if c["id"] not in ids]
    ALERT_CASES[:] = [a for a in ALERT_CASES if a["id"] not in paired]
    WC_CASES[:] = [w for w in WC_CASES if w["id"] not in paired]
    _rebuild_indexes()
    StateStore.delete("kyc", ids)
    StateStore.delete("alert", paired)
    StateStore.delete("wc", paired)
    for cid in ids:
        recon_book.VIEWS.pop(cid, None)
        uploads.remove_case(cid)
    _bump_state()
    return gone


def _save(kind: str, record: dict):
    """Persist one touched record and tell the live-refresh poll about it. A
    case or business just decided is sent to the client's systems
    (fincrime/outbound) when Settings has an address."""
    _bump_state()
    if kind == "scan":                              # a number its entry keeps masked (fincrime/masking): masked on every save
        masking.apply(record, dates.now_str())
    cfg = SCREEN_SETTINGS.get("webhook") or {}
    send = kind in _OUTBOUND_KINDS and outbound.due(record, cfg)
    if send:
        outbound.mark(record, cfg, dates.now_str())
    StateStore.save(kind, record)
    if send:
        _outbound_start(kind, record["id"])


def _kyc(case_id: str) -> dict:
    return KYC_BY_ID.get(case_id) or abort(404)


def _alert(alert_case_id: str) -> dict:
    return ALERT_BY_ID.get(alert_case_id) or abort(404)


def _wc(wc_case_id: str) -> dict:
    return WC_BY_ID.get(wc_case_id) or abort(404)


def _run_action(fn, *args, **kwargs):
    """Call an engine action; a WorkflowError becomes an error flash and the
    caller redirects. Returns (ok, result)."""
    try:
        return True, fn(*args, **kwargs)
    except WorkflowError as exc:
        flash(str(exc), "error")
        return False, None


def _csv_response(filename, columns, rows):
    return Response(to_csv(columns, rows), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def _routing_note(case):
    """One clause for a flash: where the router sent the case."""
    r = case.get("routing") or {}
    if r.get("status") == "routed" and case.get("current_reviewer"):
        return f"Routed to {display_name(case['current_reviewer'])} at once."
    if r.get("status") == "queued":
        return "No analyst has free capacity right now; the case waits in the pipeline."
    return ""


# ─── Context processor ─────────────────────────────────────────────────────────
@app.context_processor
def _inject_nav():
    a = _analyst() or {}
    signed_in = bool(a)
    return {
        "tenants": vocab.TENANTS,
        "tenant": _tenant() if signed_in else "ttlive",
        "analyst_tenants": a.get("tenants") or ["ttlive"],
        # The ID screening demo leads with the knowledge: no "Case Management" tab, the logo opens
        # what the AI knows, and the reset sits on Settings for the QC lead, not on every page.
        "top_tabs": [] if CASE_BOOK == "screening" else [dict(t, endpoint=_home_endpoint(), active=True) for t in TOP_TABS],
        "side_nav": _side_nav() if signed_in else [],
        "role_label": " / ".join(a.get("roles", [])),
        "user_initials": initials(a.get("name", "")),
        "home_url": _landing_url() if signed_in else url_for("portal"),
        "demo_mode": DEMO_MODE and CASE_BOOK != "screening",
        "switch_users": ANALYSTS if (DEMO_MODE and signed_in) else [],
        "all_analysts": ANALYSTS,
        "status_tone": vocab.STATUS_TONE,
        # what an analyst picks from for a hit's outcome: Settings' lists on the screening book
        "alert_reasons": (CASE_BOOK == "screening" and SCREEN_SETTINGS.get("alert_reasons")) or vocab.WC_REASONS,
        "risk_levels": (CASE_BOOK == "screening" and SCREEN_SETTINGS.get("risk_levels")) or vocab.WC_RISKS,
        "state_version": STATE_VERSION,
        # The line-icon macro, delivered to every template including the
        # standalone auth pages. Fetched per render so editing _icon.html
        # shows up without a restart, like any other template.
        "icon": app.jinja_env.get_template("_icon.html").module.icon,
    }


# ─── Auth routes ───────────────────────────────────────────────────────────────
@app.route("/state/version")
def state_version():
    """Cheap staleness probe polled by every open console."""
    return jsonify({"v": STATE_VERSION})


@app.route("/")
def portal():
    """The console's front door: the landing page when signed in, else sign-in."""
    return redirect(_landing_url() if session.get("user") in ANALYST_BY_KEY else url_for("login"))


def _login_page(error="", selected="", next_url="", status=200):
    return render_template("login.html", error=error, selected=selected or ANALYSTS[0]["key"], next=next_url,
                           analysts=ANALYSTS, demo_password=DEMO_PASSWORD if _SHOW_DEMO_HINT and not _password_hash() else ""), status


def _sign_in(analyst: dict):
    session.clear()
    session["user"] = analyst["key"]
    session["email"] = analyst["email"]
    session["name"] = analyst["name"]
    session["role"] = analyst["role"]
    session["roles"] = list(analyst["roles"])
    session["tenant"] = analyst["tenants"][0]


@app.route("/login", methods=["GET", "POST"])
def login():
    next_url = request.values.get("next", "")
    if request.method == "POST":
        key = request.form.get("analyst", "")
        analyst = ANALYST_BY_KEY.get(key)
        if not analyst:
            return _login_page(error="Choose an analyst profile to sign in as.", next_url=next_url, status=400)
        if not _check_password(request.form.get("password", "")):
            return _login_page(error="Incorrect password.", selected=key, next_url=next_url, status=401)
        _sign_in(analyst)
        return redirect(_safe_next(next_url, _landing_url()))
    if session.get("user") in ANALYST_BY_KEY:
        return redirect(_safe_next(next_url, _landing_url()))
    return _login_page(next_url=next_url)


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("portal"))


@app.route("/tenant", methods=["POST"])
def set_tenant():
    wanted = request.form.get("tenant", "")
    if wanted in (_analyst() or {}).get("tenants", []):
        session["tenant"] = wanted
    return redirect(_safe_next(request.form.get("next", "")))


@app.route("/switch-user", methods=["POST"])
def switch_user():
    """Demo shortcut: jump between analyst profiles without the login page,
    so the presenter can go from L1 to L2 in one click. Off unless DEMO_MODE."""
    if not DEMO_MODE:
        abort(404)
    analyst = ANALYST_BY_KEY.get(request.form.get("analyst", ""))
    if analyst:
        keep_tenant = session.get("tenant")
        _sign_in(analyst)
        if keep_tenant in analyst["tenants"]:
            session["tenant"] = keep_tenant
        flash(f"Now working as {analyst['name']} ({' / '.join(analyst['roles'])}).", "success")
    return redirect(_safe_next(request.form.get("next", "")))


# ─── KYC case management ───────────────────────────────────────────────────────
def _pager(page, pages):
    """Links for templates/_pager.html: first, last and two either side of
    the current page, each keeping the request's query string."""
    args = request.args.to_dict(flat=False)

    def link(n):
        return url_for(request.endpoint, **dict(request.view_args or {}, **dict(args, page=[str(n)])))

    shown = sorted({1, pages, *range(max(1, page - 2), min(pages, page + 2) + 1)})
    items, last = [], 0
    for n in shown:
        if n - last > 1:
            items.append({"gap": True})
        items.append({"n": n, "url": link(n), "on": n == page})
        last = n
    return {"page": page, "pages": pages, "links": items,
            "prev": link(page - 1) if page > 1 else "", "next": link(page + 1) if page < pages else ""}


def _case_page_size():
    """Rows a page on the case list: ?per_page= (one of PAGE_SIZES) chooses
    it, and the choice holds for the rest of the session, through Search,
    Clear and the menu link."""
    asked = request.args.get("per_page", "")
    if asked.isdigit() and int(asked) in PAGE_SIZES:
        session["case_per_page"] = int(asked)
    size = session.get("case_per_page", PER_PAGE)
    return size if size in PAGE_SIZES else PER_PAGE


@app.route("/kyc/list")
def kyc_list():
    vm = CaseListConsole.compute(KYC_CASES, _tenant(), _actor(), query=read_case_query(request.args),
                                 per_page=_case_page_size())
    return render_template("kyc_list.html", rows=vm["rows"], total=vm["total"], shown=vm["shown"], filters=vm["filters"],
                           query=vm["query"], per_page=vm["per_page"], page_sizes=PAGE_SIZES, first=vm["first"], last=vm["last"],
                           pages=_pager(vm["page"], vm["pages"]), open_only=vm["open_only"], can_upload=CASE_BOOK == "file",
                           can_assign=bool(_levels() & {"L2", "QC"}))      # kyc_bulk_assign's roles


def _linked(case):
    """(screening case, watchlist case) for a KYC case with a hit, else (None, None)."""
    alert = ALERT_BY_ID.get(case["screening"]["alert_case_id"]) if case["screening"]["hit"] else None
    wc = WC_BY_ID.get(alert["id"]) if alert else None
    return alert, wc


_POA_RESUBMIT = {          # a failed proof-of-address check (workflow.poa_checks key) -> the Resubmit POA reason
    "poa_age": sop.poa_old_reason,
    "poa_type": lambda: "The document type is not an accepted proof of address",
    "poa_country": lambda: "The proof of address is from a prohibited country",
}


@app.route("/kyc/detail/<case_id>")
def kyc_detail(case_id):
    case = _kyc(case_id)
    alert, wc = _linked(case)
    levels, actor = _levels(), _actor()
    l2_level = "EDD" if case["pending_reason"] == "Pending EDD" else "L2"
    stage, needed = workflow.review_needs(case)
    hit = case["screening"]["hit"]
    checks = workflow.poa_checks(case)
    failed = [c for c in checks if not c["ok"]]
    return render_template(
        "kyc_detail.html", case=case, alert=alert, wc=wc, levels=levels, actor=actor,
        points=workflow.verification_points(case), review=workflow.review_action(case, levels, actor),
        is_mine=case["current_reviewer"] == actor, closed=case["status"] in vocab.CLOSED_STATUSES,
        review_needs=(stage, needed), level_names=_analysts_with(needed, case["tenant"]),
        sla=sla.chip(case), vendor=idv_vendor.details(case), confirm_fields=workflow.confirm_fields(case),
        pending_alerts=sum(1 for a in (alert or {}).get("alerts", []) if a["outcome"] == "Pending"),
        exports=(wc or {}).get("exports", []), l2_level=l2_level,
        segregated=segregation.hidden_from(case, actor, l2_level) if case["status"] == "DataEscalatingL2" else False,
        edd_decisions=(list(vocab.EDD_DECISIONS) if hit else ["No match - Approve"] + list(vocab.EDD_DECISIONS)),
        analysts=ANALYSTS,
        poa_checks=checks, poa_failed=bool(failed),
        poa_sanction_fail=any(c["label"].startswith("Sanctioned-country") for c in failed),
        poa_resubmit_reason=next((_POA_RESUBMIT[c["key"]]() for c in failed if c.get("key") in _POA_RESUBMIT), ""),
        id_resubmit_reason=(case.get("ai_agent") or {}).get("resubmit", "") if case["status"] == "DataConfirming" else "",
        file_items=investigation.items(case, alert, wc) if case.get("investigation_file") else [],
        agent=_agent_view(case, actor, levels), upload_slots=uploads.SLOTS,
        can_upload_docs=(case["status"] not in vocab.CLOSED_STATUSES and not case.get("agency")
                         and bool(levels & {"L1", "L2", "EDD", "QC"})))


@app.route("/kyc/detail/<case_id>/audit")
def kyc_audit(case_id):
    return render_template("kyc_audit.html", case=_kyc(case_id), view=request.args.get("view", "audit"))


def _case_action(case_id, fn, *args, success="", open_modal="", extra=(), **kwargs):
    """Run one workflow action on a case as the signed-in analyst; persist on
    success (plus any `extra` (kind, record) pairs the action touched); go
    back to the case, reopening the modal on a validation flash. `success`
    may be a callable taking the case, for messages that depend on the
    outcome (where the router sent it)."""
    case = _kyc(case_id)
    ok, result = _run_action(fn, case, _actor(), *args, **kwargs)
    if ok:
        _save("kyc", case)
        for kind, record in extra:
            if record is not None:
                _save(kind, record)
        text = success(case) if callable(success) else success
        if text:
            flash(text, "success")
    target = url_for("kyc_detail", case_id=case_id)
    if not ok and open_modal:
        target += f"?open={open_modal}"
    return redirect(target)


@app.route("/kyc/<case_id>/reserve", methods=["POST"])
@role_required("L1", "L2", "EDD")
def kyc_reserve(case_id):
    return _case_action(case_id, workflow.reserve, success="Case reserved. You are the current reviewer.")


@app.route("/kyc/<case_id>/release", methods=["POST"])
@role_required("L1", "L2", "EDD")
def kyc_release(case_id):
    return _case_action(case_id, workflow.release, success="Case released to the queue.")


@app.route("/kyc/<case_id>/assign", methods=["POST"])
@role_required("L1", "L2", "EDD", "QC")
def kyc_assign(case_id):
    return _case_action(case_id, workflow.assign, request.form.get("assignee", ""), success="Case assigned.")


@app.route("/kyc/<case_id>/tag", methods=["POST"])
def kyc_tag(case_id):
    return _case_action(case_id, workflow.add_tag, request.form.get("tag", ""))


@app.route("/kyc/<case_id>/modify", methods=["POST"])
@role_required("L1", "L2", "EDD", "QC")
def kyc_modify(case_id):
    return _case_action(case_id, workflow.modify_user_info, request.form, success="User info updated; see the Change Log.",
                        open_modal="modify-modal")


@app.route("/kyc/<case_id>/status", methods=["POST"])
@role_required("L2", "QC")
def kyc_status(case_id):
    return _case_action(case_id, workflow.change_status, request.form.get("status", ""), request.form.get("comment", ""),
                        success="Status changed.", open_modal="status-modal")


def _confirmed_message(case):
    """What Data Confirm led to, now that the AI screening rules run on it."""
    screening = case["screening"]
    if case["status"] == "Verified":
        return "Data confirmed — the AI screening rules left nothing for an analyst, so the case is auto-verified."
    if screening.get("workflow") == "auto-verified" and screening["hit"]:
        return ("Data confirmed — the AI screening rules cleared every alert and the screening case closed itself; "
                "recalculate the risk rating and run the EDD Review to approve the business.")
    if screening.get("workflow") == "auto-verified":
        return "Data confirmed — no screening hit; recalculate the risk rating and run the EDD Review to approve the business."
    left = (screening.get("ai") or {}).get("for_review", 0)
    return f"Data confirmed — the case moved to Data Screening and was re-screened; {left} alert(s) are left for you to review."


@app.route("/kyc/<case_id>/data_confirm", methods=["POST"])
@role_required("L1")
def kyc_data_confirm(case_id):
    alert, wc = _linked(_kyc(case_id))
    return _case_action(case_id, workflow.data_confirm, request.form, alert_case=alert, wc=wc,
                        extra=(("alert", alert), ("wc", wc)), success=_confirmed_message, open_modal="dc-modal")


@app.route("/kyc/<case_id>/resubmit", methods=["POST"])
@role_required("L1")
def kyc_resubmit(case_id):
    return _case_action(case_id, workflow.resubmit, request.form.getlist("decision"), request.form.get("id_reason", ""),
                        request.form.get("poa_reason", ""), request.form.get("note", ""),
                        success="Resubmission requested. The case leaves your queue until the user uploads again.",
                        open_modal="dc-modal")


@app.route("/kyc/<case_id>/escalate", methods=["POST"])
@role_required("L1")
def kyc_escalate(case_id):
    case = _kyc(case_id)
    alert, _wc = _linked(case)
    back = "dc-modal" if case["status"] == "DataConfirming" else "edd-modal"
    return _case_action(case_id, workflow.escalate, request.form.get("reason", ""), request.form.get("comment", ""),
                        request.form.get("fraud_typology", ""), alert_case=alert, extra=(("alert", alert),),
                        success=lambda c: f"Escalated to L2. {_routing_note(c)} The 14-day EDD clock has started.".replace("  ", " "),
                        open_modal=back)


@app.route("/kyc/<case_id>/rfi", methods=["POST"])
@role_required("L1", "L2", "EDD")
def kyc_rfi(case_id):
    return _case_action(case_id, workflow.rfi, request.form.get("message", ""), success="RFI sent to the user.",
                        open_modal="rfi-modal")


@app.route("/kyc/<case_id>/edd_review", methods=["POST"])
@role_required("L1", "L2", "EDD")
def kyc_edd_review(case_id):
    case = _kyc(case_id)
    alert, _wc = _linked(case)
    attachment = request.form.get("attachment", "") or request.form.get("attachment_name", "")
    level = "L1" if "L1" in _levels() else "L2"

    def done(c):
        if c.get("pending_reason") == "Pending Checker 2":
            return f"Checker 1 approval recorded — the business now waits for Checker 2. {_routing_note(c)}".strip()
        if c["status"] == "DataEscalatingL2":
            return f"Escalated to L2. {_routing_note(c)} The 14-day EDD clock has started.".replace("  ", " ")
        return "Review recorded."
    return _case_action(case_id, workflow.edd_review, request.form.get("decision", ""), request.form.get("summary", ""),
                        attachment, alert_case=alert, level=level, extra=(("alert", alert),),
                        success=done, open_modal="edd-modal")


@app.route("/kyc/<case_id>/l2_decision", methods=["POST"])
@role_required("L2", "EDD")
def kyc_l2_decision(case_id):
    case = _kyc(case_id)
    level = "EDD" if case["pending_reason"] == "Pending EDD" else "L2"
    return _case_action(case_id, workflow.l2_decision, level, request.form.get("decision", ""), request.form.get("comment", ""),
                        levels=_levels(),
                        success=lambda c: (f"Escalated to EDD. {_routing_note(c)}".strip() if c.get("pending_reason") == "Pending EDD"
                                           else f"{level} decision recorded."),
                        open_modal="l2-modal")


@app.route("/kyc/<case_id>/checker2", methods=["POST"])
@role_required("L1", "L2")
def kyc_checker2(case_id):
    return _case_action(case_id, workflow.checker2_signoff, request.form.get("decision", ""), request.form.get("comment", ""),
                        success=lambda c: ("Checker 2 sign-off recorded — the business is verified." if c["status"] == "Verified"
                                           else f"Checker 2 decision recorded. {_routing_note(c)}".strip()),
                        open_modal="checker2-modal")


@app.route("/kyc/<case_id>/skopenow", methods=["GET", "POST"])
@role_required("L1", "L2", "EDD", "QC")
def kyc_skopenow(case_id):
    case = _kyc(case_id)
    if request.method == "POST":
        ok, _ = _run_action(workflow.skopenow_clear, case, _actor(), request.form.get("outcome", ""), request.form.get("notes", ""))
        if ok:
            _save("kyc", case)
            flash("Skopenow outcome recorded.", "success")
            return redirect(url_for("kyc_detail", case_id=case_id))
        return redirect(url_for("kyc_skopenow", case_id=case_id))
    return render_template("skopenow.html", case=case, is_mine=case["current_reviewer"] == _actor())


@app.route("/kyc/<case_id>/recalculate_risk", methods=["POST"])
@role_required("L1", "L2", "EDD")
def kyc_recalculate_risk(case_id):
    case = _kyc(case_id)
    ok, rating = _run_action(workflow.recalculate_risk, case, _actor())
    if ok:
        _save("kyc", case)
        flash(f"Risk rating recalculated: {rating}.", "success")
    return redirect(url_for("kyc_detail", case_id=case_id))


@app.route("/kyc/bulk_assign", methods=["POST"])
@role_required("L2", "QC")
def kyc_bulk_assign():
    assignee = request.form.get("assignee", "")
    done = 0
    for case_id in request.form.getlist("case_id"):
        case = KYC_BY_ID.get(case_id)
        if not case:
            continue
        ok, _ = _run_action(workflow.assign, case, _actor(), assignee)
        if ok:
            _save("kyc", case)
            done += 1
    flash(f"Assigned {done} case(s) to {assignee}.", "success" if done else "error")
    return redirect(url_for("kyc_list"))


# ─── Documents ─────────────────────────────────────────────────────────────────
@app.route("/documents/<case_id>/<doc_id>.svg")
def document_svg(case_id, doc_id):
    """A document's image: the photo or scan uploaded for it (a real
    person's ID: only to analysts of the case's tenant, never cached), else
    the synthetic document drawn from the case data (see documents/svg_cards)."""
    case = _kyc(case_id)
    doc = next((d for d in case["documents"] if d["id"] == doc_id), None) or abort(404)
    up = doc.get("upload")
    if up:
        if case["tenant"] not in ((_analyst() or {}).get("tenants") or ["ttlive"]):
            abort(404)
        try:
            data = uploads.load(up["path"])
        except (OSError, WorkflowError):
            abort(404)
        return Response(data, mimetype=up["media_type"],
                        headers={"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff",
                                 "Content-Disposition": f'inline; filename="{case_id}-{doc_id}.jpg"'})
    return Response(_render_document(case, doc), mimetype="image/svg+xml",
                    headers={"Cache-Control": "no-store"})


@app.route("/kyc/<case_id>/documents", methods=["POST"])
@role_required("L1", "L2", "EDD", "QC")
def kyc_documents_upload(case_id):
    """The customer's real document images onto a case: each one checked and
    cleaned (documents/uploads), then in its slot in place of the drawing
    (case_documents.attach). The AI Agent reads them when the case is its to
    take."""
    case = _kyc(case_id)
    back = url_for("kyc_detail", case_id=case_id) + "#documents"
    if case["tenant"] not in ((_analyst() or {}).get("tenants") or ["ttlive"]):
        abort(404)
    holder = case.get("current_reviewer", "")
    if holder and holder != _actor():
        flash(f"{display_name(holder)} holds this case; documents go on it once it is released or with them.", "error")
        return redirect(back)
    images = {}
    for slot, label in uploads.SLOTS:
        f = request.files.get(slot)
        if f and f.filename:
            ok, res = _run_action(uploads.prepare, f.read(), label)
            if not ok:
                return redirect(back)
            images[slot] = (res[0], res[1], f.filename)
    poa = None
    if "poa" in images:
        ok, poa = _run_action(case_documents.poa_details, request.form, case)
        if not ok:
            return redirect(back)
    with AI_AGENT_LOCK:
        if case_id in AI_AGENT["busy"]:
            flash("The AI Agent is reading this case right now. Upload the images again in a minute.", "error")
            return redirect(back)
        ok, filled = _run_action(case_documents.attach, case, images, _actor(), poa)
        if not ok:
            return redirect(back)
        _save("kyc", case)
    reads = ai_agent.eligible(case) and not case.get("ai_agent")
    if reads and ai_review.configured():
        _agent_start("documents")
        then = " The AI Agent is reading them now."
    elif reads:
        then = " The AI Agent reads them once LLM_FOUNDRY_KEY is set."
    elif case["status"] != "DataConfirming":
        then = " The case is past Data Confirming, so the AI Agent does not read them; the analyst on it reviews them."
    else:
        then = " The AI Agent does not take this case (a person holds or has worked it); the analyst reviews them."
    flash(f"Uploaded: {', '.join(filled)}." + then, "success")
    return redirect(back)


@app.errorhandler(413)
def _too_large(_exc):
    flash(f"The upload is larger than {app.config['MAX_CONTENT_LENGTH'] // (1024 * 1024)} MB in all; send fewer or smaller files.",
          "error")
    return redirect(_back())


def _render_document(case, doc):
    """A reconciliation-log case's passport, secondary ID and proof of
    address are the file book's images (the file's printed names, MRZ and
    addresses); everything else is drawn by svg_cards from the case. A slot
    still waiting for its uploaded image says so."""
    if doc.get("awaiting") and not doc.get("upload"):
        return svg_cards.awaiting_svg(case_documents.slot_title(doc))
    if doc.get("hub_file"):
        svg = recon_book.render(case, doc)
        if svg:
            return svg
    return svg_cards.render(case, doc)


# ─── Name screening ────────────────────────────────────────────────────────────
NS_PER_PAGE = 100


def _tenant_alerts():
    t = _tenant()
    return [a for a in ALERT_CASES if (KYC_BY_ID.get(a["kyc_case_id"]) or {}).get("tenant") == t]


@app.route("/name_screening/queue")
def ns_queue():
    level = request.args.get("level", "L1")
    mine = request.args.get("mine") == "1"
    # Row copies, not the records: "pending" is a view field and must not be
    # persisted into the store the next time the record is saved.
    alerts = [dict(a, pending=sum(1 for x in a["alerts"] if x["outcome"] == "Pending"),
                   auto=bool(a["case_outcome"] and a["case_outcome"].get("by") == vocab.SYSTEM_USER)) for a in _tenant_alerts()]
    queues = []
    for lv in ("L1", "L2"):
        rows = [a for a in alerts if a["case_level"] == lv]
        auto_closed = sum(1 for a in rows if a["auto"])
        queues.append({"level": lv, "name": f"{vocab.TENANTS[_tenant()]['cms_queue']}_{lv}", "total": len(rows),
                       "pending": sum(1 for a in rows if a["status"] != "Closed"),
                       "completed": sum(1 for a in rows if a["status"] == "Closed"),
                       "auto_closed": auto_closed, "human": len(rows) - auto_closed})
    rows = [a for a in alerts if a["case_level"] == level and (not mine or a["assigned_to"] == _actor())]
    rows.sort(key=lambda a: (a["status"] == "Closed", a["created_at"]), reverse=False)
    # Paged: a file-backed book puts a thousand screening cases in one queue.
    try:
        page = max(1, int(request.args.get("page") or 1))
    except ValueError:
        page = 1
    pages = max(1, -(-len(rows) // NS_PER_PAGE))
    page = min(page, pages)
    shown = rows[(page - 1) * NS_PER_PAGE: page * NS_PER_PAGE]
    return render_template("ns_queue.html", level=level, mine_only=mine, queues=queues, rows=shown, total=len(rows),
                           first=(page - 1) * NS_PER_PAGE + 1 if rows else 0, last=(page - 1) * NS_PER_PAGE + len(shown),
                           pages=_pager(page, pages))


@app.route("/name_screening/search")
def ns_search():
    q = (request.args.get("q") or "").strip().lower()
    if q:
        # Ids compare without case: the reconciliation log's are KYC-2026-3011 and WC-554473.
        for a in ALERT_CASES:
            k = KYC_BY_ID.get(a["kyc_case_id"]) or {}
            if q in (a["id"].lower(), a["merchant_uid"].lower(), a["kyc_case_id"].lower())                     or q in k.get("client", {}).get("legal_name", "").lower():
                return redirect(url_for("ns_case", alert_case_id=a["id"]))
        for wc in WC_CASES:
            mid = next((m["id"] for m in wc["matches"] if str(m["wc_id"]).lower() == q), None)
            if mid:
                return redirect(url_for("wc_match", wc_case_id=wc["id"], match_id=mid))
    flash(f"No screening case or record matches '{q}'." if q else "Enter a case ID, merchant UID, KYC case ID or name.", "error")
    return redirect(request.referrer or url_for("ns_queue"))


@app.route("/name_screening/case/<alert_case_id>")
def ns_case(alert_case_id):
    alert = _alert(alert_case_id)
    wc = WC_BY_ID.get(alert["id"])
    types = sorted({a["type"] for a in alert["alerts"] if a["type"]})
    kyc = KYC_BY_ID.get(alert.get("kyc_case_id", ""))
    return render_template("ns_case.html", alert=alert, wc=wc, actor=_actor(), types=types,
                           kyc=kyc, watch_labels=ai_agent.WATCH_LABELS, details=_alert_details(alert, wc, kyc),
                           counts=screening.tab_counts(alert["alerts"]), strategies=[r["label"] for r in ai_screening.RULES],
                           recommendation=recommendation.recommend_case_outcome(alert, wc),
                           ai_ready=ai_review.ready(), ai_why=ai_review.why_not(), ai_model=ai_review.MODEL,
                           ai_tone=ai_review.VERDICT_TONE)


def _alert_details(alert, wc, kyc):
    """{alert id: what its row opens to}: the World-Check record behind the
    alert (Overview, Others), and Smart Review Results: the rules' verdicts
    on it, submitted against matched data, the AI Agent's finding from the
    documents."""
    client = (kyc or {}).get("client") or {}
    findings = {f["wc_id"]: f for f in ((((kyc or {}).get("ai_agent") or {}).get("watchlist") or {}).get("matches") or [])}
    out = {}
    for a in alert["alerts"]:
        m = worldcheck.find_match(wc, a["match_id"]) if wc else None
        out[a["id"]] = {"m": m, "rules": ai_screening.review_results(m, client) if m else [],
                        "compare": worldcheck.comparison_rows(wc, m, client) if m else [],
                        "finding": findings.get((m or {}).get("wc_id", ""))}
    return out


def _alert_action(alert_case_id, fn, *args, success="", open_modal="", **kwargs):
    alert = _alert(alert_case_id)
    ok, _ = _run_action(fn, alert, _actor(), *args, **kwargs)
    if ok:
        _save("alert", alert)
        if success:
            flash(success, "success")
    target = url_for("ns_case", alert_case_id=alert_case_id)
    return redirect(target + (f"?open={open_modal}" if not ok and open_modal else ""))


@app.route("/name_screening/<alert_case_id>/handle", methods=["POST"])
@role_required("L1", "L2")
def ns_handle(alert_case_id):
    return _alert_action(alert_case_id, screening.handle, success="You are handling this screening case.")


@app.route("/name_screening/<alert_case_id>/alert_outcome", methods=["POST"])
@role_required("L1", "L2")
def ns_alert_outcome(alert_case_id):
    n = len([i for i in request.form.getlist("alert_id") if i])
    return _alert_action(alert_case_id, screening.alert_outcome, request.form,
                         success="Alert outcome recorded." if n < 2 else f"Alert outcome recorded for {n} alerts.",
                         open_modal="alert-outcome")


@app.route("/name_screening/<alert_case_id>/ai_assess", methods=["POST"])
@role_required("L1", "L2")
def ns_ai_assess(alert_case_id):
    """Ask the model about the ticked alerts (every pending one when none
    are ticked). Advisory: nothing is resolved. What was assessed is saved
    even when a later call fails."""
    alert = _alert(alert_case_id)
    kyc, wc = KYC_BY_ID.get(alert["kyc_case_id"]), WC_BY_ID.get(alert["id"])
    ids = [i for i in request.form.getlist("alert_id") if i]
    ok, res = _run_action(ai_review.assess_alerts, kyc, alert, wc, _actor(), ids)
    if ok:
        done, error = res
        if done:
            _save("alert", alert)
            for kind, record in (("wc", wc), ("kyc", kyc)):
                if record is not None:
                    _save(kind, record)
            flash(f"AI assessment recorded for {len(done)} alert(s) ({ai_review.MODEL}).", "success")
        if error:
            flash(f"Assessment stopped after {len(done)} alert(s): {error}", "error")
    return redirect(url_for("ns_case", alert_case_id=alert_case_id))


@app.route("/name_screening/<alert_case_id>/case_outcome", methods=["POST"])
@role_required("L1", "L2")
def ns_case_outcome(alert_case_id):
    alert = _alert(alert_case_id)
    kyc = KYC_BY_ID.get(alert["kyc_case_id"])
    ok, _ = _run_action(screening.case_outcome, alert, _actor(), request.form, kyc=kyc)
    if ok:
        _save("alert", alert)
        if kyc:
            _save("kyc", kyc)
        flash(f"Case outcome recorded: {alert['case_outcome']['value']}. Back on the KYC case, run the EDD Review.", "success")
        return redirect(url_for("ns_case", alert_case_id=alert_case_id))
    return redirect(url_for("ns_case", alert_case_id=alert_case_id) + "?open=case-outcome")


# ─── World-Check (simulated) ───────────────────────────────────────────────────
def _wc_context(wc):
    alert = ALERT_BY_ID.get(wc["alert_case_id"])
    return {"wc": wc, "alert": alert, "back_url": url_for("ns_case", alert_case_id=wc["alert_case_id"]),
            "can_resolve": bool(alert) and alert["status"] == "Handling" and alert["assigned_to"] == _actor()}


def _wc_page(wc_case_id):
    """(wc, context, screening case or None). A screening case (SCAN-…) is
    shown in the console from its hits (id_screening.wc_view); resolving a
    match there confirms the hit, the console's three verdicts only."""
    if not wc_case_id.startswith("SCAN-"):
        wc = _wc(wc_case_id)
        return wc, _wc_context(wc), None
    rec = _scan(wc_case_id)
    wc = id_screening.wc_view(rec)
    is_open = rec.get("status") != "closed"
    return wc, {"wc": wc, "alert": None, "back_url": url_for("scan_alerts", scan_id=rec["id"]), "wl": id_screening.list_name(rec.get("screening")),
                "can_resolve": is_open and bool(_levels() & {"L1", "L2"}), "case_open": is_open, "wc_statuses": list(id_screening.FROM_WC_STATUS),
                "resolve_hint": "The case is closed" if not is_open else "An L1 or L2 analyst resolves matches"}, rec


@app.route("/wc/<wc_case_id>")
def wc_case(wc_case_id):
    wc, ctx, _ = _wc_page(wc_case_id)
    status, mtype = request.args.get("status", ""), request.args.get("type", "")
    filtered = worldcheck.filter_matches(wc["matches"], status, mtype)
    page = worldcheck.paginate(filtered, int(request.args.get("page", "1") or 1))
    return render_template("wc_case.html", tab=request.args.get("tab", "worldcheck"), status=status, mtype=mtype,
                           facets=worldcheck.facets(wc["matches"]), page=page, **ctx)


@app.route("/wc/<wc_case_id>/match/<match_id>")
def wc_match(wc_case_id, match_id):
    wc, ctx, rec = _wc_page(wc_case_id)
    m = worldcheck.find_match(wc, match_id) or abort(404)
    status, mtype = request.args.get("status", ""), request.args.get("type", "")
    if rec:
        who = rec["screening"]["person"]
        client = {"country": who.get("issuing_country", ""), "nationality": who.get("nationality", "")}
    else:
        client = (KYC_BY_ID.get(wc["kyc_case_id"]) or {}).get("client")
    return render_template("wc_match.html", m=m, status=status, mtype=mtype,
                           nav=worldcheck.match_nav(wc, match_id, status, mtype),
                           comparison=worldcheck.comparison_rows(wc, m, client),
                           unresolved=worldcheck.facets(wc["matches"])["status"]["Unresolved"], **ctx)


@app.route("/wc/<wc_case_id>/match/<match_id>/resolve", methods=["POST"])
@role_required("L1", "L2")
def wc_resolve(wc_case_id, match_id):
    wc, ctx, rec = _wc_page(wc_case_id)
    f = request.form
    back = redirect(url_for("wc_match", wc_case_id=wc_case_id, match_id=match_id, status=f.get("status_filter", ""),
                            type=f.get("type_filter", "")))
    if rec:
        status, risk, reason, comment = f.get("status", ""), f.get("risk", ""), f.get("reason", ""), f.get("comment", "").strip()
        problem = ("The case is closed." if not ctx["can_resolve"] else "Pick a status." if status not in id_screening.FROM_WC_STATUS
                   else "Pick a risk level." if risk not in SCREEN_SETTINGS["risk_levels"]
                   else "Select a reason." if reason not in SCREEN_SETTINGS["alert_reasons"]
                   else "A review comment is required." if not comment else "")
        err = [problem] if problem else []

        def apply(r):
            try:
                id_screening.resolve(r, match_id, id_screening.FROM_WC_STATUS[status], comment, _actor(), risk, reason)
            except ValueError as exc:
                err.append(str(exc))
        if not err:
            rec = _screen_update(wc_case_id, apply)
        if err:
            flash(err[0], "error")
            return back
        learned = _learn(rec, [match_id], "", comment)
        if rec.get("status") == "closed":
            flash(f"Match resolved. Every match is resolved: the case is closed as {rec['closed']['outcome']}.{learned}", "success")
        else:
            flash(f"Match resolved; the screening case shows it.{learned}", "success")
        return back
    if not ctx["can_resolve"]:
        flash("Handle the screening case first — only its handler can resolve matches.", "error")
    else:
        ok, _ = _run_action(worldcheck.resolve_match, wc, _actor(), match_id, f.get("status", ""), f.get("risk", ""),
                            f.get("reason", ""), f.get("comment", ""))
        if ok:
            _save("wc", wc)
            flash("Match resolved. Record the matching alert outcome on the screening case.", "success")
    return back


@app.route("/wc/<wc_case_id>/export", methods=["POST"])
def wc_export(wc_case_id):
    wc, _, rec = _wc_page(wc_case_id)
    if rec:
        export = {}
        _screen_update(wc_case_id, lambda r: export.update(id_screening.wc_export(r, _actor())))
        flash(f"Exported {export['filename']}.", "success")
    else:
        export = worldcheck.record_export(wc, _actor())
        _save("wc", wc)
        flash(f"Exported {export['filename']} — it is now available to attach in the EDD Review.", "success")
    return redirect(url_for("wc_case", wc_case_id=wc_case_id, tab="summary"))


@app.route("/wc/<wc_case_id>/export.pdf")
def wc_export_pdf(wc_case_id):
    wc, _, rec = _wc_page(wc_case_id)
    alert = None if rec else ALERT_BY_ID.get(wc["alert_case_id"])
    pdf = render_wc_export(wc, alert, None if rec else KYC_BY_ID.get(wc["kyc_case_id"]), _actor())
    name = (wc["exports"][-1]["filename"] if wc["exports"] else f"WorldCheck_{wc['id'][:8]}.pdf")
    return Response(pdf, mimetype="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


# ─── Queues ────────────────────────────────────────────────────────────────────
@app.route("/queue/l2")
@role_required("L2", "EDD", "QC")
def queue_l2():
    vm = QueueConsole.compute(KYC_CASES, _tenant(), _actor(), _levels())
    return render_template("queue_l2.html", vm=vm)


# ─── Operations hub: My Work and case on-demand (SOP 5.2.2) ────────────────────
@app.route("/work")
def work():
    return render_template("work.html", vm=WorkConsole.compute(KYC_CASES, ALERT_CASES, _analyst()))


@app.route("/work/next", methods=["POST"])
@role_required("L1", "L2", "EDD")
def work_next():
    ok, routed = _run_action(routing.request_cases, _analyst(), 1, tenant=_tenant(), trigger="next")
    if not ok:
        return redirect(url_for("work"))
    case = routed[0]
    _save("kyc", case)
    flash(f"Routed to you: {case['client']['legal_name']} — {case['routing']['reason']}.", "success")
    return redirect(url_for("kyc_detail", case_id=case["id"]))


@app.route("/work/request", methods=["POST"])
@role_required("L1", "L2", "EDD")
def work_request():
    ok, routed = _run_action(routing.request_cases, _analyst(), request.form.get("n", "1"), tenant=_tenant())
    if ok:
        for c in routed:
            _save("kyc", c)
        flash(f"Routed {len(routed)} case(s) to you: " + ", ".join(c["client"]["legal_name"] for c in routed) + ".", "success")
    return redirect(url_for("work"))


@app.route("/kyc/<case_id>/qc_ack", methods=["POST"])
def kyc_qc_ack(case_id):
    case = _kyc(case_id)
    ok, _ = _run_action(workflow.qc_ack, case, _actor())
    if ok:
        _save("kyc", case)
        flash("QC feedback acknowledged.", "success")
    return redirect(url_for("work"))


# ─── Operations hub: pipeline, trackers, investigation file, audit log (SOP 5.2.3–5.2.4)
@app.route("/pipeline")
def pipeline():
    return render_template("pipeline.html", vm=PipelineConsole.compute(KYC_CASES, _tenant()))


@app.route("/trackers")
def trackers():
    vm = TrackerConsole.compute(KYC_CASES, ALERT_CASES, WC_CASES, _tenant(), request.args.get("view", "productivity"))
    if request.args.get("format") == "csv":
        return _csv_response(f"tracker_{vm['view']}_{_tenant()}.csv", vm["columns"], vm["rows"])
    return render_template("trackers.html", vm=vm)


@app.route("/kyc/detail/<case_id>/file")
def kyc_file(case_id):
    case = _kyc(case_id)
    alert, wc = _linked(case)
    return render_template("investigation_file.html", case=case, alert=alert, wc=wc,
                           items=investigation.items(case, alert, wc))


@app.route("/kyc/<case_id>/investigation_file.zip")
def kyc_file_zip(case_id):
    case = _kyc(case_id)
    alert, wc = _linked(case)
    actor = _actor()
    name, data = investigation.zip_bytes(case, alert, wc,
                                        render_pdf=lambda w, a, k: render_wc_export(w, a, k, actor),
                                        render_doc=_render_document)
    return Response(data, mimetype="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.route("/audit")
def audit_log():
    vm = AuditLogConsole.compute(KYC_CASES, ALERT_CASES, WC_CASES, _tenant())
    if request.args.get("format") == "csv":
        rows = [[r["at"], r["actor"], r["kind_label"], r["record_id"], r["label"], r["action"], r["detail"]] for r in vm["rows"]]
        return _csv_response(f"audit_log_{_tenant()}.csv", ["At", "Actor", "Record", "Record ID", "Name", "Action", "Detail"], rows)
    return render_template("audit_log.html", vm=vm)


# ─── Operations hub: QC sampling (SOP 2.1) ─────────────────────────────────────
@app.route("/qc")
@role_required("QC")
def qc_sampling():
    tenant = _tenant()
    sample = qc.sample(KYC_CASES, tenant)
    return render_template("qc.html", sample=[{"case": c, "sla": sla.chip(c)} for c in sample],
                           scorecard=qc.scorecard(KYC_CASES, tenant),
                           pending=sum(1 for c in sample if not c.get("qc_result")), day=dates.now_str()[:10])


@app.route("/kyc/<case_id>/qc_review", methods=["POST"])
@role_required("QC")
def kyc_qc_review(case_id):
    case = _kyc(case_id)
    ok, _ = _run_action(workflow.qc_review, case, _actor(), request.form.get("result", ""),
                        request.form.get("reason", ""), request.form.get("comment", ""))
    if ok:
        _save("kyc", case)
        flash(f"QC review recorded: {case['qc_result']} — {case['client']['legal_name']}.", "success")
    return redirect(url_for("qc_sampling"))


# ─── Operations hub: routing console (SOP 5.2.1) ───────────────────────────────
@app.route("/routing")
@role_required("L2", "QC")
def routing_console():
    return render_template("routing.html", vm=RoutingConsole.compute(KYC_CASES, ANALYSTS, _tenant()),
                           can_edit="QC" in _levels())


@app.route("/routing/run", methods=["POST"])
@role_required("L2", "QC")
def routing_run():
    ids = request.form.getlist("case_id")
    wanted = len(ids) if ids else len(routing.unassigned(_tenant(), KYC_CASES))
    results = routing.route_backlog(_tenant(), only_ids=ids if ids else None)
    for c, _a, _r in results:                    # only the cases the run touched
        _save("kyc", c)
    routed = [(c, a) for c, a, _ in results if a]
    waiting = wanted - len(routed)
    if not wanted:
        flash("Nothing to route.", "error")
    else:
        detail = ", ".join(f"{c['client']['legal_name']} → {display_name(a['email'])}" for c, a in routed[:6])
        flash(f"Routed {len(routed)} case(s){' — ' + detail if detail else ''}."
              + (f" {waiting} still waiting for capacity." if waiting else ""), "success" if routed else "error")
    return redirect(url_for("routing_console"))


# ─── AI Screening (the preset automation and its switches) ──────────────────
@app.route("/ai-screening")
def ai_screening_page():
    vm = AiScreeningConsole.compute(KYC_CASES, ALERT_CASES, WC_CASES, _tenant(), AI_SETTINGS,
                                    agent=dict(AI_AGENT, workers=AI_AGENT_WORKERS))
    return render_template("ai_screening.html", vm=vm, can_edit="QC" in _levels(), agent_ready=ai_review.configured(),
                           agent_labels=AGENT_LABELS)


# ─── SOP rules (the parameters the checks take from the SOP) ────────────────
@app.route("/sop")
def sop_page():
    return render_template("sop.html", rules=sop.rows(), history=list(reversed(SOP_SETTINGS.get("history", [])))[:30],
                           can_edit="QC" in _levels())


@app.route("/sop/change", methods=["POST"])
@role_required("QC")
def sop_change():
    """One SOP parameter changed by the team lead: saved, then the open cases
    the AI Agent decided and nobody has touched since checked again on their
    stored read under it (_sop_recheck)."""
    ok, res = _run_action(sop.set_value, request.form.get("key", ""), request.form, _actor())
    if not ok:
        return redirect(url_for("sop_page"))
    param, before, after = res
    _save("settings", SOP_SETTINGS)
    counts = _sop_recheck()
    done = sum(counts.values())
    flash(f"{param['label']}: {before} → {after}. It applies at once"
          + (f"; {done} open case(s) the AI Agent decided were checked again: {counts['verified']} verified, "
             f"{counts['screening']} to Data Screening, {counts['resubmit'] + counts['rfi']} waiting on the customer, "
             f"{counts['human']} with a person." if done else "; no open case of the AI Agent's needed checking again."),
          "success")
    return redirect(url_for("sop_page"))


def _sop_recheck():
    """The open cases the agent decided under other SOP values, that nobody
    has touched since (ai_agent.needs_sop_recheck), decided again on their
    stored read (ai_agent.sop_recheck; no model call). Returns a Counter of
    the decisions they end on."""
    from collections import Counter
    counts = Counter()
    with AI_AGENT_LOCK:
        for case in KYC_CASES:
            if case["id"] in AI_AGENT["busy"] or not ai_agent.needs_sop_recheck(case):
                continue
            reviewer = case.get("current_reviewer", "")
            alert, wc = _linked(case)
            record = ai_agent.sop_recheck(case, alert, wc)
            if reviewer and case["status"] == "Verified":
                workflow.worklog.close_entry(case, "Verified by the AI Agent", email=reviewer)
            _save("kyc", case)
            if alert:
                _save("alert", alert)
                _save("wc", wc)
            counts[record["decision"]] += 1
    return counts


@app.route("/ai-screening/rules", methods=["POST"])
@role_required("QC")
def ai_screening_rules():
    key = request.form.get("key", "")
    ok, res = _run_action(ai_screening.set_rule, AI_SETTINGS, _actor(), key, request.form.get("enabled", ""))
    if ok:
        _save("settings", AI_SETTINGS)
        rule = (ai_screening.RULE_BY_KEY.get(key) or ai_screening.GUARD_BY_KEY.get(key)
                or ai_screening.SWITCH_BY_KEY.get(key) or {})
        when = "Applies at once." if key in ai_screening.SWITCH_BY_KEY else "Applies to the next screening run."
        flash(f"{rule.get('label', key)}: {'on' if res[0] else 'off'} → {'on' if res[1] else 'off'}. {when}", "success")
    return redirect(url_for("ai_screening_page"))


# ─── AI Agent (engines/ai_agent): Claude reads the documents, checks decide ─
# It starts by itself on the first request the serving process handles and
# reads every document of an individual's case in Data Confirming: one the
# AI screening rules cleared (auto-verified) verifies itself when every check
# passes; one with an alert left that no person holds is confirmed and goes
# to Data Screening with the agent's watchlist finding, for an analyst to
# clear the alert; anything that fails goes to an analyst with the reasons.
# A team lead can pause it on the AI
# Screening page. Workers read outside the lock (the slow model call) and
# decide under it, re-checking the case is still theirs to take. A read is
# stored on the case, so a restart does not read a case twice.
AI_AGENT_WORKERS = 2          # the gateway refuses more concurrent connections
AI_AGENT_LOCK = threading.Lock()
AI_AGENT = {"running": False, "busy": set(), "tried": set(), "threads": [], "done": 0, "errors": 0, "verdicts": 0, "rechecked": 0, "started_by": "",
            "started_at": "", "stopped": "", "autostarted": False}
AGENT_LABELS = {"verified": "Handled by AI", "screening": "Confirmed by AI · alert left for an analyst",
                "human": "Sent to a person", "resubmit": "Asked the customer · new proof of address",
                "rfi": "Asked the customer · information"}


def _agent_view(case, actor, levels):
    """What the case page shows: the agent's read and checks, once it has
    worked the case, and Claude's own verdict beside them."""
    return {"show": bool(case.get("ai_agent")), "labels": AGENT_LABELS, "verdict_labels": ai_agent.VERDICT_LABELS,
            "watch_labels": ai_agent.WATCH_LABELS, "verdict_watch": ai_agent.VERDICT_WATCHLIST,
            "slot_labels": uploads.SLOT_LABELS}


def _agent_finish(case, perceived):
    """Under the lock: decide on a read and save what changed."""
    reviewer = case.get("current_reviewer", "")
    alert, wc = _linked(case)
    record = ai_agent.decide(case, alert, wc, perceived)
    if reviewer and case["status"] == "Verified":
        # an analyst had it reserved; their turn ends with the agent's close
        workflow.worklog.close_entry(case, "Verified by the AI Agent", email=reviewer)
    AI_AGENT["done"] += 1
    AI_AGENT["errors"] += 1 if record.get("error") else 0
    _save("kyc", case)
    if alert:
        _save("alert", alert)
        _save("wc", wc)
    return record


def _agent_recheck(case):
    """Under the lock: the agent's current checks on a stored read (no model
    call); save what changed."""
    alert, wc = _linked(case)
    ai_agent.recheck(case, alert, wc)
    AI_AGENT["rechecked"] += 1
    _save("kyc", case)
    if alert:
        _save("alert", alert)
        _save("wc", wc)


def _agent_address(case):
    """Under the lock: a confirmed case's record address corrected to its
    proof of address's (no model call); save it."""
    ai_agent.update_address(case)
    AI_AGENT["addresses"] = AI_AGENT.get("addresses", 0) + 1
    _save("kyc", case)


def _agent_verdict(case):
    """A case read before verdicts existed: Claude's verdict from the stored
    read (one text call, no images), stored beside the decision."""
    verdict = ai_agent.opinion(case, case["ai_agent"]["read"], wc=_linked(case)[1])
    with AI_AGENT_LOCK:
        if ai_agent.needs_verdict(case):
            ai_agent.attach_verdict(case["ai_agent"], verdict)
            AI_AGENT["verdicts"] = AI_AGENT.get("verdicts", 0) + 1
            _save("kyc", case)


def _agent_worker():
    while AI_AGENT["running"]:
        backfill = False
        with AI_AGENT_LOCK:
            case = next((c for c in KYC_CASES if ai_agent.eligible(c) and not c.get("ai_agent")
                         and c["id"] not in AI_AGENT["busy"]), None)
            if case is None:            # new cases first; then cases changed checks may now pass (no model call)
                case = next((c for c in KYC_CASES if ai_agent.needs_recheck(c) and c["id"] not in AI_AGENT["busy"]), None)
                if case is not None:
                    _agent_recheck(case)
                    continue
                case = next((c for c in KYC_CASES if ai_agent.needs_address_update(c) and c["id"] not in AI_AGENT["busy"]), None)
                if case is not None:        # then addresses confirmed before the agent wrote them back
                    _agent_address(case)
                    continue
            if case is None:            # then verdicts for earlier reads, one try per case per run
                case = next((c for c in KYC_CASES if ai_agent.needs_verdict(c) and c["id"] not in AI_AGENT["busy"]
                             and c["id"] not in AI_AGENT["tried"]), None)
                backfill = case is not None
                if backfill:
                    AI_AGENT["tried"].add(case["id"])
            if case is None:
                break
            AI_AGENT["busy"].add(case["id"])
        if backfill:
            try:
                _agent_verdict(case)
            except Exception:        # one bad case must not stop the queue
                app.logger.exception("AI Agent verdict failed on %s", case["id"])
                case["ai_agent"]["verdict"] = {"error": "internal error", "at": dates.now_str(), "model": ai_agent.MODEL}
            finally:
                AI_AGENT["busy"].discard(case["id"])
            continue
        try:
            perceived = ai_agent.perceive(case, _render_document, wc=_linked(case)[1])
            with AI_AGENT_LOCK:
                if ai_agent.eligible(case) and not case.get("ai_agent"):
                    _agent_finish(case, perceived)
        except Exception:            # one bad case must not stop the queue
            app.logger.exception("AI Agent failed on %s", case["id"])
            case["ai_agent"] = {"decision": "human", "error": "internal error", "reasons": ["AI Agent failed on this case"],
                                "checks": [], "read": {}, "at": dates.now_str(), "model": ai_agent.MODEL, "seconds": 0}
        finally:
            AI_AGENT["busy"].discard(case["id"])
    with AI_AGENT_LOCK:
        AI_AGENT["threads"] = [t for t in AI_AGENT["threads"] if t is not threading.current_thread() and t.is_alive()]
        if not AI_AGENT["threads"] and AI_AGENT["running"]:
            AI_AGENT["running"] = False
            AI_AGENT["stopped"] = "Queue finished"
            AI_AGENT["tried"] = set()       # the next run tries a failed verdict once more
            _bump_state()


def _agent_start(by):
    with AI_AGENT_LOCK:
        if AI_AGENT["running"]:
            return
        AI_AGENT.update(running=True, started_by=by, started_at=dates.now_str(), stopped="", tried=set())
        AI_AGENT["threads"] = [threading.Thread(target=_agent_worker, name=f"ai-agent-{i}", daemon=True)
                               for i in range(AI_AGENT_WORKERS)]
        for t in AI_AGENT["threads"]:
            t.start()


@app.before_request
def _agent_autostart():
    """The agent starts by itself once per serving process, when the model
    is configured (never under the test client)."""
    if AI_AGENT["autostarted"] or app.testing:
        return
    AI_AGENT["autostarted"] = True
    _screen_resume()
    if ai_review.configured() and CASE_BOOK != "screening":
        _agent_start("System")


@app.route("/ai-agent/start", methods=["POST"])
@role_required("QC")
def ai_agent_start():
    if not ai_review.configured():
        flash("The AI Agent needs LLM_FOUNDRY_KEY (see .env.example).", "error")
        return redirect(url_for("ai_screening_page"))
    _agent_start(_actor())
    flash(f"AI Agent running: {AI_AGENT_WORKERS} cases at a time.", "success")
    return redirect(url_for("ai_screening_page"))


@app.route("/ai-agent/pause", methods=["POST"])
@role_required("QC")
def ai_agent_pause():
    AI_AGENT.update(running=False, stopped=f"Paused by {display_name(_actor())}")
    flash("AI Agent pausing: the cases it is reading now finish, then it stops.", "success")
    return redirect(url_for("ai_screening_page"))


# ─── Upload cases: new onboarding rows in the reconciliation log's layout ────
@app.route("/kyc/upload", methods=["GET", "POST"])
@role_required("L1", "L2", "EDD", "QC")
def kyc_upload():
    if CASE_BOOK != "file":
        flash("Uploading cases works on the reconciliation-log book (CONSOLE_CASES=file).", "error")
        return redirect(url_for("kyc_list"))
    if request.method == "GET":
        batches = sorted(StateStore.records("upload"), key=lambda b: b.get("at", ""), reverse=True)
        return render_template("kyc_upload.html", columns=recon_book.UPLOAD_COLUMNS, optional=recon_book.HISTORY_COLUMNS,
                               document_columns=recon_book.DOCUMENT_COLUMNS + recon_book.TYPE_COLUMNS,
                               max_rows=recon_book.UPLOAD_MAX_ROWS, batches=batches, agent_ready=ai_review.configured(),
                               ocr_ready=ocr.available())
    f = request.files.get("file")
    if not f or not f.filename:
        flash("Choose a CSV file to upload.", "error")
        return redirect(url_for("kyc_upload"))
    try:
        text = f.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        flash("The file is not UTF-8 text; save it as CSV UTF-8 and try again.", "error")
        return redirect(url_for("kyc_upload"))
    ok, rows = _run_action(recon_book.read_upload, text)
    if not ok:
        return redirect(url_for("kyc_upload"))
    zipped, zip_skipped = {}, []
    z = request.files.get("images")
    if z and z.filename:
        ok, res = _run_action(case_documents.read_zip, z.read())
        if not ok:
            return redirect(url_for("kyc_upload"))
        zipped, zip_skipped = res
    seen, fresh, skipped = set(KYC_BY_ID), [], []
    for i, r in enumerate(rows, start=2):
        cid = r["kyc_case_id"]
        if not cid:
            skipped.append(f"line {i}: no case id")
        elif cid in seen:
            skipped.append(f"line {i}: {cid} already exists")
        else:
            seen.add(cid)
            fresh.append(r)
    cases, failed = _add_uploaded(fresh) if fresh else ([], [])
    bad = {line for line, _ in failed}
    skipped += [f"line {line}: {why}" for line, why in failed]
    kept = [r for i, r in enumerate(fresh, start=2) if i not in bad] if failed else fresh
    if cases:
        now = dates.now_str()
        _save("upload", {"id": f"upload-{now}-{len(StateStore.records('upload')) + 1}", "file": f.filename, "by": _actor(),
                         "at": now, "rows": kept, "cases": [c["id"] for c in cases]})
        attached = _attach_zipped(cases, zipped, zip_skipped)
        auto = sum(1 for c in cases if c["screening"].get("workflow") == "auto-verified")
        reading = any(ai_agent.eligible(c) for c in cases) and ai_review.configured()
        if reading:
            _agent_start("upload")
        waiting = sum(1 for c in cases if c.get("awaiting_documents"))
        flash(f"{len(cases)} case(s) added from {f.filename}: {auto} auto-verified"
              + (" — the AI Agent is reading them now" if reading else "")
              + f", {len(cases) - auto} for analysts."
              + (f" {attached} image(s) from {z.filename} put on their cases." if z and z.filename else "")
              + (f" {waiting} case(s) wait for their images (Upload images on the case)." if waiting else "")
              + (f" Skipped {len(skipped)}: {'; '.join(skipped[:5])}" if skipped else "")
              + (f" Images skipped {len(zip_skipped)}: {'; '.join(zip_skipped[:5])}" if zip_skipped else ""),
              "success")
        return redirect(url_for("kyc_list", tags="Uploaded"))
    flash("No case was added. " + "; ".join(skipped[:8]), "error")
    return redirect(url_for("kyc_upload"))


def _attach_zipped(cases, zipped, skipped):
    """The ZIP's images onto the cases this upload made, each checked and
    cleaned as one uploaded on the case (case_documents.attach); a proof of
    address takes the type its row names (else "other", for an analyst to
    set). Images for any other case id are reported, not attached. Returns
    how many images went on."""
    attached = 0
    for case in cases:
        files = zipped.pop(case["id"].upper(), {})
        images = {}
        for slot, (blob, name) in files.items():
            try:
                jpeg, info = uploads.prepare(blob, name)
            except WorkflowError as exc:
                skipped.append(str(exc))
                continue
            images[slot] = (jpeg, info, name)
        if not images:
            continue
        poa = case_documents.poa_details({}, case, strict=False) if "poa" in images else None
        try:
            case_documents.attach(case, images, _actor(), poa)
        except WorkflowError as exc:
            skipped.append(f"{case['id']}: {exc}")
            continue
        _save("kyc", case)
        attached += len(images)
    skipped += [f"{cid}: no case of that id in this upload" for cid in zipped]
    return attached


@app.route("/kyc/upload/<batch_id>/remove", methods=["POST"])
@role_required("L1", "L2", "EDD", "QC")
def kyc_upload_remove(batch_id):
    """Remove one upload: its cases go, with everything done on them; the
    batch stays on the Upload page marked removed, by whom and when."""
    batch = next((b for b in StateStore.records("upload") if b.get("id") == batch_id and not b.get("removed_at")), None)
    if batch is None:
        flash("That upload is not there any more; it may have been removed already.", "error")
        return redirect(url_for("kyc_upload"))
    with AI_AGENT_LOCK:
        reading = next((cid for cid in batch["cases"] if cid in AI_AGENT["busy"]), None)
        if reading:
            flash(f"The AI Agent is reading {reading} right now. Remove the upload again in a minute.", "error")
            return redirect(url_for("kyc_upload"))
        gone = _remove_uploaded(batch["cases"])
    batch.update(removed_at=dates.now_str(), removed_by=_actor())
    _save("upload", batch)
    app.logger.info("Upload %s (%s) removed by %s: %d case(s).", batch_id, batch.get("file"), _actor(), gone)
    flash(f"Removed the upload {batch.get('file', '')}: {gone} case(s) and their screening records.", "success")
    return redirect(url_for("kyc_upload"))


def _sample_rows():
    nums = [int(m.group(1)) for c in KYC_CASES for m in [re.search(r"(\d+)$", c["id"])] if m]
    return recon_book.sample_rows(max(nums, default=4010) + 1, taken=set(KYC_BY_ID))


@app.route("/kyc/upload/sample.csv")
def kyc_upload_sample():
    """Five new cases in the log's layout. ?images=1: without the columns the
    documents are drawn from, for an upload whose images come in the ZIP
    (/kyc/upload/sample-images.zip, the same five cases)."""
    rows = _sample_rows()
    if request.args.get("images") == "1":
        columns = list(recon_book.UPLOAD_COLUMNS + recon_book.TYPE_COLUMNS + recon_book.HISTORY_COLUMNS)
        return _csv_response("new_cases_for_images_sample.csv", columns, [[r[c] for c in columns] for r in rows])
    columns = list(recon_book.UPLOAD_COLUMNS + recon_book.DOCUMENT_COLUMNS + recon_book.TYPE_COLUMNS + recon_book.HISTORY_COLUMNS)
    return _csv_response("new_cases_sample.csv", columns, [[r[c] for c in columns] for r in rows])


@app.route("/kyc/upload/sample-images.zip")
def kyc_upload_sample_images():
    """JPEG photos of the five sample cases' documents (drawn, so fictional),
    named for the ZIP upload: what a real batch of ID images looks like."""
    return Response(recon_book.sample_images(_sample_rows()), mimetype="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="new_cases_images_sample.zip"'})


@app.route("/routing/capacity", methods=["POST"])
@role_required("QC")
def routing_capacity():
    a = ANALYST_BY_KEY.get(request.form.get("key", ""))
    if not a:
        flash("Unknown analyst.", "error")
        return redirect(url_for("routing_console"))
    ok, res = _run_action(routing.set_capacity, a, request.form.get("capacity", ""))
    if ok:
        _save("analyst", a)
        flash(f"{a['name']}: capacity {res[0]} → {res[1]}.", "success")
    return redirect(url_for("routing_console"))


# ─── How it works: the landing page, before the tool ─────────────────────────
def _rules_view():
    """Settings as the pages show them: the client's closing rules (the
    every-country context entry) laid over Settings' values."""
    return decision_rules.effective(None, SCREEN_SETTINGS)


@app.route("/overview")
def overview():
    """The demo's workflow on one page, before the tool: the three steps (read
    the ID, the SOP checks, the screening), the AI's two calls, when a person
    decides, how the AI is checked, and what plugs in; on top, a live strip from
    the AI QA page (fincrime/ai_qa). Every name and number is the console's
    own, from Settings and the cases."""
    s = _rules_view()
    labels = _model_labels()
    labels.update({AZURE_READER["id"]: AZURE_READER["label"], OCR_READER["id"]: OCR_READER["label"]})
    catalogue = {m["id"]: m for m in s.get("models") or []}
    rule = dict(id_scan.CHECK_RULES, **{k: v for k, v in (s.get("check_rules") or {}).items() if k in id_scan.CHECK_RULES})
    src, dd = id_screening.source(s), s["didit"]
    dd_ready, idv_on = didit.configured(dd), _idv_wanted()

    def state(in_use, ready, idle="Ready for a key"):
        return "In use" if in_use else "Connected" if ready else idle

    def model_rows(models, chosen):
        """The model in use, then the others by provider (Claude, GPT, Gemini …)."""
        rows, others = [], {}
        for m in models:
            provider = MODEL_PROVIDERS.get((catalogue.get(m["id"]) or m).get("provider", ""), "Other")
            if m["id"] == chosen:
                rows.append((m["label"], "In use", provider + " · through LLM Foundry"))
            else:
                others.setdefault(provider, []).append(m["label"])
        return rows + [(provider, "Connected", ", ".join(names) + " · through LLM Foundry") for provider, names in others.items()]

    plugins = [
        ("Read the ID", model_rows(id_scan.models(s.get("models")), s["reader_model"])
         + [("Tesseract OCR", state(s["reader_model"] == OCR_READER["id"], ocr.available(), "Not installed"),
             "free, on this machine: a passport's machine-readable zone"),
            ("Azure AI Document Intelligence", state(s["reader_model"] == AZURE_READER["id"], azure_docintel.configured(s["azure"])),
             "an OCR service by API"),
            ("Another OCR service", "Can be added", "Google Document AI, AWS Textract …: one adapter, as Azure's")]),
        ("Check the document is genuine", [
            ("Didit ID verification", state(idv_on, dd_ready),
             f"screen captures, printed copies, a replaced portrait · ${float(dd.get('price_per_call') or 0):.2f} a check")]),
        ("Screen the name", [
            ("Stand-in World-Check (demo data)", state(src == "stand-in", True, ""), f"the {len(watchlist.profiles()):,} World-Check records of the demo's case file"),
            ("Didit AML screening", state(src == "didit_aml", dd_ready),
             f"sanctions, PEP, warnings and the news · ${float(dd.get('aml_price') or 0):.2f} a screening"),
            ("World-Check One (LSEG)", state(src == "world_check", world_check.configured(s["world_check"]), "Ready for a licence key"),
             "written to LSEG's API; runs once a licence key is entered"),
            ("LexisNexis, Dow Jones and others", "Can be added", "one adapter each, as World-Check's and Didit's")]),
        ("Decide each hit", model_rows(id_screening.decision_models(s), s["decision_model"])),
    ]
    scans = _scans()
    t = upload_eval.totals(scans)
    return render_template(
        "overview.html", s=s, qa=ai_qa.page(scans, s), reader_label=labels.get(s["reader_model"], s["reader_model"]),
        decider_label=labels.get(s["decision_model"], s["decision_model"]), source_key=src,
        source_label=id_screening.source_label(s), idv_on=idv_on, dd_ready=dd_ready,
        fails=[label for key, label, _ in id_scan.RULES if rule.get(key) == "fail"],
        rejects=[auto_reject.RULE_LABEL[k] for k in auto_reject.everywhere(s) if rule.get(k) != id_scan.OFF],
        looks=[label for key, label, _ in id_scan.RULES if rule.get(key) == "warn"], n_checks=len(id_scan.RULES) - len(id_scan.AI_RULES),
        review_rule=dict(id_scan.SEVERITIES).get(rule.get("ai_review"), ""),
        offs=[label for key, label, _ in id_scan.RULES if rule.get(key) == id_scan.OFF],
        person_lists=[x.strip() for x in str(s.get("auto_person_lists", "")).split(",") if x.strip()],
        sop=id_screening.sop_current(_sop_stored()), plugins=plugins, totals=t,
        agree_pct=round(100 * t["agreed"] / t["confirmed"]) if t["confirmed"] else None, n_samples=len(samples.SHOWN), context_version=context_layer.version(), n_drawn=sum(1 for x in samples.shown() if not x.get("image")),
        watchlist_size=len(watchlist.profiles()), llm_ready=ai_review.configured(),
        most=photo_request.most(s), nth=photo_request.nth, seen=across.rule()[0], closing=decision_rules.closing_entry(),
        risk_entry=decision_rules.risk_entry(),
        wh_live=outbound.configured(s.get("webhook")), wh_host=outbound.host((s.get("webhook") or {}).get("url")))


def _workflow_words():
    """What the SOP's process steps and the comparison name: the reader, the
    decider, the list screened on, the SOP in force, Didit's check on or off."""
    s = SCREEN_SETTINGS
    labels = _model_labels()
    labels.update({AZURE_READER["id"]: AZURE_READER["label"], OCR_READER["id"]: OCR_READER["label"]})
    return {"reader": labels.get(s["reader_model"], s["reader_model"]), "decider": labels.get(s["decision_model"], s["decision_model"]),
            "source": id_screening.source_label(s), "sop_version": id_screening.sop_current(_sop_stored())["version"],
            "didit_on": _idv_wanted()}


# ─── Before and after: the client's process today, and what this console adds ───
@app.route("/before-after")
def before_after_page():
    """Stage by stage, what the client's process does today and what this
    console adds, where to see each at work, and how often it happened on the
    console's own cases (fincrime/before_after)."""
    sections = before_after.page(SCREEN_SETTINGS, _scans(), _lessons(), auto_reject.everywhere(SCREEN_SETTINGS))
    return render_template("before_after.html", sections=sections, summary=before_after.summary(sections))


# Today vs our tool was replaced by Before and after: its old address opens it.
@app.route("/today-vs-tool")
def today_vs_tool_page():
    return redirect(url_for("before_after_page"))


# ─── Architecture: what the console is built of, and the models evaluated ───
@app.route("/architecture")
def architecture():
    labels = _model_labels()
    reader, decider = SCREEN_SETTINGS["reader_model"], SCREEN_SETTINGS["decision_model"]
    t = upload_eval.totals(_scans())
    headline = (f"{t['read']} uploaded ID{'s' if t['read'] != 1 else ''} read, {t['decided']} hit{'s' if t['decided'] != 1 else ''} "
                f"decided" + (f", the analysts agreeing with the AI on {t['agreed']} of the {t['confirmed']} they gave an outcome"
                              if t["confirmed"] else "") if t["uploads"] else "")
    labels[AZURE_READER["id"]] = AZURE_READER["label"]
    return render_template("architecture.html", reader_label=labels.get(reader, reader), decider_label=labels.get(decider, decider),
                           llm_ready=ai_review.configured(), wc_live=id_screening.live(SCREEN_SETTINGS), headline=headline,
                           screen_source=id_screening.source(SCREEN_SETTINGS),
                           az_live=azure_docintel.configured(SCREEN_SETTINGS["azure"]), dd_live=didit.configured(SCREEN_SETTINGS["didit"]),
                           intake_n=len(SCREEN_SETTINGS.get("intake_keys") or []),
                           wh_live=outbound.configured(SCREEN_SETTINGS.get("webhook")),
                           wh_host=outbound.host((SCREEN_SETTINGS.get("webhook") or {}).get("url")))


# ─── Scan ID: an uploaded ID read, screened on World-Check, decided by the AI ──
# Each upload is a case (StateStore kind "scan"): the read (documents/id_scan),
# the World-Check hits (id_screening.search: World-Check One once a key is on
# Settings, else the stand-in watchlist), the model's decision on each hit
# under the current SOP, and the analyst's confirmation. The model calls run
# on worker threads so the upload returns at once; a record is only changed
# under _SCREEN_LOCK, read fresh from the store, so a decision landing while an
# analyst confirms another hit loses neither.
_SCREEN_LOCK = threading.Lock()
_SCREEN_JOBS = queue.Queue()
_SCREEN_WORKERS = []          # their number is Settings' (screen_workers); lowered, it takes a restart


def _scans():
    return sorted(StateStore.records("scan"), key=lambda r: r.get("at", ""), reverse=True)


def _scan_or_none(scan_id):
    return next((r for r in StateStore.records("scan") if r.get("id") == scan_id), None)


def _scan(scan_id):
    return _scan_or_none(scan_id) or abort(404)


def _sop_stored():
    return StateStore.records(id_screening.SOP_KIND)


def _screen_update(scan_id, change):
    """Apply `change` to the stored record and save it; the record, or None."""
    with _SCREEN_LOCK:
        rec = _scan_or_none(scan_id)
        if rec is not None:
            change(rec)
            _save("scan", rec)
    _outbound_flush()
    return rec


# ─── Decisions sent out (fincrime/outbound): in the background, each try kept on the record ───
_OUTBOUND_KINDS = {"scan", "business"}
_OUTBOUND_PENDING = []


def _record_update(kind, rid, change):
    return _screen_update(rid, change) if kind == "scan" else _business_update(rid, change)


def _outbound_job(kind, rid):
    cfg = dict(SCREEN_SETTINGS.get("webhook") or {})
    rec = next((r for r in StateStore.records(kind) if r.get("id") == rid), None)
    d = outbound.last(rec or {})
    if not rec or not d or d.get("status") != "queued" or not outbound.configured(cfg):
        return
    knew = context_layer.case_use(rec) if kind == "scan" else kyb.knew(rec)
    body = outbound.body_of(outbound.message(rec, d["event"], d["queued"], knew))
    for i in range(outbound.TRIES):
        if i and not app.testing:
            time.sleep(outbound.WAITS[i])
        status, error = outbound.send(cfg["url"], body, cfg["secret"])
        at = dates.now_str()
        done = _record_update(kind, rid, lambda r: outbound.record_try(r, d["event"], at, status, error))
        if outbound.ok(status) or done is None:
            return


def _outbound_start(kind, rid):
    if not app.testing:
        threading.Thread(target=_outbound_job, args=(kind, rid), name="webhook", daemon=True).start()
    elif _SCREEN_LOCK.locked():                     # the suite runs it as soon as the record's lock is let go
        _OUTBOUND_PENDING.append((kind, rid))
    else:
        _outbound_job(kind, rid)


def _outbound_flush():
    while app.testing and _OUTBOUND_PENDING and not _SCREEN_LOCK.locked():
        _outbound_job(*_OUTBOUND_PENDING.pop(0))


def _inbox():
    return sorted(StateStore.records("inbox"), key=lambda r: r.get("at", ""), reverse=True)


def _recent_deliveries(n=8):
    out = []
    for kind in _OUTBOUND_KINDS:
        for r in StateStore.records(kind):
            for d in r.get("deliveries") or []:
                out.append(dict(d, record=r["id"], kind=kind, outcome=(r.get("closed") or r.get("decision") or {}).get("outcome", "")))
    return sorted(out, key=lambda d: d.get("queued", ""), reverse=True)[:n]


def _hit(rec, uid):
    return next((h for h in (rec.get("screening") or {}).get("hits") or [] if h["uid"] == uid), None)


def _screen_job(job):
    """One hit decided by the model; dropped if the hit was queued again
    (a newer SOP) or confirmed meanwhile."""
    scan_id, uid, token = job
    rec = _scan_or_none(scan_id)
    hit = rec and _hit(rec, uid)
    if not hit or (hit.get("ai") or {}).get("job") != token or hit.get("resolution"):
        return
    ai = id_screening.decide(scan_id, rec["screening"]["person"], hit, id_screening.sop_current(_sop_stored()),
                             dict(SCREEN_SETTINGS))

    def land(r):
        h = _hit(r, uid)
        if h and (h.get("ai") or {}).get("job") == token and not h.get("resolution"):
            h["ai"] = dict(ai, job=token)
            id_screening.auto_verify(r, SCREEN_SETTINGS)
    _screen_update(scan_id, land)


def _screen_worker():
    while True:
        job = _SCREEN_JOBS.get()
        try:
            _screen_job(job)
        except Exception:                   # one failed job never stops the worker
            app.logger.exception("Screening decision %s failed", job)
        finally:
            _SCREEN_JOBS.task_done()


def _screen_queue(scan_id, uids=None, why=""):
    """Send the unconfirmed hits (or those of `uids`) of an open case to the
    model. Returns how many were sent."""
    jobs = []

    def mark(rec):
        for h in id_screening.open_hits(rec):
            if uids is None or h["uid"] in uids:
                h["ai"] = {"status": "pending", "job": secrets.token_hex(6), "queued_at": dates.now_str(), "why": why}
                jobs.append((scan_id, h["uid"], h["ai"]["job"]))
    _screen_update(scan_id, mark)
    if app.testing:                         # the suite wants the answer before the next line
        for j in jobs:
            _screen_job(j)
        return len(jobs)
    while len(_SCREEN_WORKERS) < int(SCREEN_SETTINGS.get("screen_workers") or 1):
        t = threading.Thread(target=_screen_worker, name=f"screening-{len(_SCREEN_WORKERS) + 1}", daemon=True)
        _SCREEN_WORKERS.append(t)
        t.start()
    for j in jobs:
        _SCREEN_JOBS.put(j)
    return len(jobs)


def _screen_resume():
    """After a restart: hits that were waiting on the model are sent again."""
    for rec in _scans():
        waiting = [h["uid"] for h in id_screening.open_hits(rec) if (h.get("ai") or {}).get("status") == "pending"]
        if waiting:
            _screen_queue(rec["id"], waiting, why="restart")
        if (rec.get("idv") or {}).get("status") == "pending":
            _idv_start(rec["id"])


def _screen_search(rec, settings=None):
    """The World-Check search for the person the ID names (hits confirmed
    before keep their confirmation); `settings`: Settings, or a copy that
    screens elsewhere (_free_settings)."""
    settings = settings or SCREEN_SETTINGS
    who = id_screening.person(rec.get("read"))
    given = ((rec.get("screening") or {}).get("person") or {}).get("full_name_given")
    if given:                                       # the full name the customer gave when asked (fincrime/name_request)
        who["full_name_given"] = given
    hits, source, error, csid, aml = id_screening.search(who, settings, rec.get("id", ""))
    before = {h["uid"]: h for h in (rec.get("screening") or {}).get("hits") or []}
    for h in hits:
        if before.get(h["uid"], {}).get("resolution"):
            h.update(ai=before[h["uid"]].get("ai"), resolution=before[h["uid"]]["resolution"])
    rec["screening"] = {"person": who, "source": source, "source_label": id_screening.source_label(settings),
                        "at": dates.now_str(), "hits": hits, "error": error, "case_system_id": csid, "aml": aml,
                        "searched": {k: who[k] for k in ("name", "dob", "sex", "nationality")},
                        "candidates": id_screening.candidates(who, settings, hits, source)}


@app.route("/scan", methods=["GET", "POST"])
def scan_id():
    """The cases, and the upload: a vision model reads the ID
    (documents/id_scan), the person is searched on World-Check, and the
    model decides each hit under the SOP (id_screening)."""
    if request.method == "GET":
        scans = _scans()
        status = request.args.get("status", "")
        kind = lambda s: ("customer" if photo_request.waiting(s) else "open" if s.get("status", "open") == "open"   # noqa: E731
                          else "rejected" if (s.get("closed") or {}).get("rejected")
                          else "auto" if (s.get("closed") or {}).get("auto") else "closed")
        shown = [s for s in scans if not status or kind(s) == status]
        return render_template("scan.html", models=[m for m in _readers() if m["id"] != OCR_READER["id"]],
                               default_model=SCREEN_SETTINGS["reader_model"], ocr_ready=ocr.available(),
                               model_ready=id_scan.model_ready(), scans=shown, status=status,
                               counts={k: sum(1 for s in scans if kind(s) == k) for k in ("open", "customer", "auto", "rejected", "closed")} | {"all": len(scans)},
                               auto_on=SCREEN_SETTINGS.get("auto_verify"), watched=sum(1 for s in scans if _watched(s)),
                               source=id_screening.source_label(SCREEN_SETTINGS), outcome=id_screening.outcome,
                               samples=samples.shown(), sample_cost=_sample_cost(), poa_required=poa.rules()["poa_required"])
    to_app = request.form.get("next") == "application"     # the import on Cases: the case opens as an application
    record = _upload_case()
    if not record:
        return redirect(url_for("scan_id"))
    return redirect(url_for("application_case" if to_app else "scan_result", scan_id=record["id"]))


def _upload_case():
    """The ID posted (a file or a sample), read, checked and screened as a
    new case, with the proof of address that came with it: the case, or
    None (flashed why). Cases and Try it both start here."""
    sample = samples.get(request.form.get("sample", ""))
    if sample:                                      # a sample ID: the console's own image, read as an upload is
        data, name = samples.png(sample["id"]), f"sample-{sample['id']}.png"
    else:
        f = request.files.get("image")
        if not f or not f.filename:
            flash("Choose a photo or scan of the ID document, or pick a sample ID.", "error")
            return None
        data, name = f.read(), f.filename
    # the proof of address sent with the application, as the client's system sends it: a file, or for a sample
    # ID its drawn recent bill (fincrime/poa)
    proof = request.files.get("poa")
    if sample and request.form.get("poa_sample") in poa.SAMPLE_KINDS:
        proof_data, proof_name = poa.sample_png(sample, request.form["poa_sample"]), f"sample-poa-{request.form['poa_sample']}.png"
    elif proof and proof.filename:
        proof_data, proof_name = proof.read(), proof.filename
    else:
        proof_data, proof_name = None, ""
    reader = OCR_READER["id"] if request.form.get("via") == "ocr" else (request.form.get("model") or None)
    ok, record = _run_action(_new_scan, data, name, reader, _actor(), sample=sample)
    if not ok:
        return None
    for message in (record.get("fallback"), record["error"], (record.get("screening") or {}).get("error")):
        if message:
            flash(message, "error")
    if proof_data:
        said = _application_poa(record["id"], proof_data, proof_name, _actor())
        if said:
            flash(*said)
    return record


# ─── Try it: the knowledge on one ID, without a workflow ─────────────────────────
# Upload an ID (or a sample) and see what the AI read, what the checks found, which knowledge entries it used and what
# that knowledge decides. Nothing is queued, assigned or tracked on this page; the case is kept, so the knowledge's
# own pages (what it decided, the lessons) can point to it.
_WORKFLOW_PAGES = {"scan_id", "scan_result", "application", "application_case", "scan_alerts", "kyb_list", "kyb_case",
                   "overview", "quality", "screening_trackers"}


@app.before_request
def _no_workflow():
    """Without the workflow, its screens open Try it (a case's page: that case's result)."""
    if WORKFLOW_SHOWN or request.method != "GET" or request.endpoint not in _WORKFLOW_PAGES or not session.get("user"):
        return None
    sid = (request.view_args or {}).get("scan_id")
    return redirect(url_for("try_result", scan_id=sid) if sid else url_for("try_page"))


def _try_verdict(rec, a):
    """What the knowledge decides on the case, in a few words: {label, tone, lines, told} ("told": what the
    customer is told, when they are)."""
    closed, ask, rj = rec.get("closed") or {}, rec.get("photo_request") or {}, rec.get("rejection") or {}
    text = lambda xs: [x if isinstance(x, str) else (x.get("label") or x.get("text") or x.get("reason") or str(x))  # noqa: E731
                    for x in xs or [] if x]
    if closed.get("rejected") or (rj and not rj.get("reopened")):
        review = rec.get("escalation") or {}
        pic = ([f"The escalation PIC ({escalation._levels_words(review.get('levels'))}) reviews the rejection: confirms the fraud, "
                "or finds it is not fraud and reopens the case"] if escalation.open_review(rec) else
               [f"Fraud confirmed by the escalation PIC ({review.get('typology', '')})"] if review.get("after") and review.get("status") == "confirmed"
               else [])
        return {"label": "Rejected", "tone": "rose", "lines": (text(rj.get("reasons")) or text([closed.get("note")])) + pic,
                "told": rj.get("message", "")}
    if ask.get("status") == "waiting":
        return {"label": "Ask the customer for a new photo", "tone": "amber", "lines": text(ask.get("problems")), "told": ask.get("message", "")}
    if closed.get("auto"):
        return {"label": "Verified", "tone": "emerald", "lines": text([closed.get("note")]), "told": ""}
    if rec.get("status") == "closed":
        return {"label": closed.get("outcome") or "Closed", "tone": a["status"]["tone"], "lines": text([closed.get("note")]), "told": ""}
    esc = escalation.open_escalation(rec)
    if esc:
        who = escalation._levels_words(esc.get("levels"))
        what = "A suspected fake" if esc.get("kind") == "fraud" else "A restricted country"
        return {"label": f"{what}: the escalation PIC ({who}) decides", "tone": "rose", "lines": text(esc.get("reasons")), "told": ""}
    if rec.get("qc_sample"):
        return {"label": "Verified, and drawn for the QC sample", "tone": "emerald",
                "lines": ["Every rule passed and every hit was cleared; a person checks a share of these as a sample."], "told": ""}
    label = a["status"]["label"]
    return {"label": {"Needs a person": "A person decides", "Waiting on the customer": "Waiting on the customer"}.get(label, label),
            "tone": a["status"]["tone"], "lines": a["reasons"], "told": ""}


@app.route("/try", methods=["GET", "POST"])
def try_page():
    """Try the knowledge on an ID: the upload (or a sample), and the IDs tried."""
    if request.method == "POST":
        record = _upload_case()
        return redirect(url_for("try_result", scan_id=record["id"]) if record else url_for("try_page"))
    return render_template("try.html", models=[m for m in _readers() if m["id"] != OCR_READER["id"]],
                           default_model=SCREEN_SETTINGS["reader_model"], model_ready=id_scan.model_ready(),
                           samples=samples.shown(), sample_cost=_sample_cost(), poa_required=poa.rules()["poa_required"],
                           source=id_screening.source_label(SCREEN_SETTINGS),
                           tried=[(s, _try_verdict(s, _application(s))) for s in _scans()[:12]])


@app.route("/try/<scan_id>")
def try_result(scan_id):
    """One ID tried: what the AI read, the checks, the knowledge it used, and what that knowledge decides."""
    rec = _scan(scan_id)
    a = _application(rec)
    return render_template("try_result.html", s=rec, a=a, verdict=_try_verdict(rec, a), knew=context_layer.case_use(rec),
                           sop=id_screening.sop_current(_sop_stored()),
                           didit_ready=didit.configured(SCREEN_SETTINGS["didit"]), idv_sandbox=didit.is_sandbox(rec.get("idv") or {}),
                           idv_diffs=id_screening.idv_differences(rec, SCREEN_SETTINGS), idv_counts=SCREEN_SETTINGS.get("auto_needs_idv", True))


def _application_poa(scan_id, data, name, actor):
    """The proof of address that came with the application, read once the ID
    is: (words, category) to flash, or None when the case needs none."""
    rec = _scan_or_none(scan_id)
    if not rec or not poa.waiting(rec):
        return None                                 # closed (rejected) already, not an ID, or the rules ask for none
    if not _takes_poa(rec):
        return ("The proof of address was not read yet: the case waits on a new photo of the ID first. "
                "Send it on the case page once the ID is in.", "error")
    try:
        words, accepted = _receive_poa(scan_id, data, name, actor)
    except WorkflowError as exc:
        return (str(exc), "error")
    return (words, "success" if accepted else "error")


# ─── KYB (fincrime/kyb): a business onboarded on its register extract, its owners identified ───
def _businesses():
    return sorted(StateStore.records(kyb.KIND), key=lambda r: r.get("at", ""), reverse=True)


def _business_or_none(kyb_id):
    return next((r for r in StateStore.records(kyb.KIND) if r.get("id") == kyb_id), None)


def _business_update(kyb_id, change):
    with _SCREEN_LOCK:
        rec = _business_or_none(kyb_id)
        if rec is not None:
            change(rec)
            _save(kyb.KIND, rec)
    _outbound_flush()
    return rec


def _kyb_model():
    offered = id_scan.models(SCREEN_SETTINGS.get("models"))
    return next((m for m in offered if m["id"] == SCREEN_SETTINGS["reader_model"]), offered[0] if offered else None)


def _new_business(data, filename, actor, sample=None):
    """A business from its company document: read by the AI under the context
    layer's company entries, checked, its owners and officers screened from
    the register. WorkflowError when the image is unusable."""
    jpeg, info = uploads.prepare(data, "The company document")
    at = dates.now_str()
    bid = "KYB-" + "".join(ch for ch in at if ch.isdigit()) + "-" + info["sha256"][:6].upper()
    while _business_or_none(bid):
        bid += "-" + secrets.token_hex(2).upper()
    rec = {"id": bid, "kind": kyb.KIND, "at": at, "by": actor, "file": (filename or "company")[:120], "info": info, "status": "open",
           "image": uploads.store(bid, "document", jpeg), "read": None, "model": None, "error": "", "checks": [], "owners": []}
    if sample:
        rec["sample"] = {"id": sample["id"], "title": sample["title"]}
    model = _kyb_model()
    if not id_scan.model_ready() or not model:
        rec["error"] = "No model is configured (LLM_FOUNDRY_KEY): the document was not read."
    else:
        try:
            rec["read"], rec["model"] = kyb.read(jpeg, model, SCREEN_SETTINGS.get("kyb_reader_instructions") or "")
        except Exception as exc:                    # the page shows the reason
            rec["error"] = f"{model['label']} could not read the document: {type(exc).__name__}: {str(exc)[:200]}"
    if rec["read"]:
        entry = kyb.entry_for(rec["read"])
        rec["checks"] = kyb.checks(rec["read"], entry)
        s = SCREEN_SETTINGS
        rec["owners"] = kyb.screen(kyb.owners_from(rec["read"], entry),
                                   lambda who: watchlist.search(who, int(s["name_threshold"]), int(s["max_hits"]), s.get("strength_bands")))
    _save(kyb.KIND, rec)
    return rec


@app.route("/kyb", methods=["GET", "POST"])
def kyb_list():
    """The businesses, and the upload of a company document (or a sample)."""
    if request.method == "GET":
        found = _businesses()
        by_id = {s["id"]: s for s in _scans()}
        return render_template("kyb.html", businesses=[(b, kyb.view(b, by_id)) for b in found], samples=company_samples.SAMPLES,
                               model_ready=id_scan.model_ready(), entries=kyb.entries())
    sample = company_samples.get(request.form.get("sample", ""))
    if sample:
        data, name = company_samples.png(sample["id"]), f"sample-{sample['id']}.png"
    else:
        f = request.files.get("image")
        if not f or not f.filename:
            flash("Choose a photo or scan of the company document, or pick a sample.", "error")
            return redirect(url_for("kyb_list"))
        data, name = f.read(), f.filename
    ok, rec = _run_action(_new_business, data, name, _actor(), sample=sample)
    if not ok:
        return redirect(url_for("kyb_list"))
    if rec["error"]:
        flash(rec["error"], "error")
    return redirect(url_for("kyb_case", kyb_id=rec["id"]))


@app.route("/kyb/samples/<sample_id>.svg")
def kyb_sample_image(sample_id):
    body = company_samples.svg(sample_id)
    return Response(body, mimetype="image/svg+xml") if body else abort(404)


@app.route("/kyb/<kyb_id>")
def kyb_case(kyb_id):
    rec = _business_or_none(kyb_id) or abort(404)
    by_id = {s["id"]: s for s in _scans()}
    v = kyb.view(rec, by_id)
    return render_template("kyb_case.html", b=rec, v=v, knew=kyb.knew(rec), entry=kyb.entry_for(rec.get("read")),
                           sample_for={p["n"]: kyb.find_sample(p["name"], samples.SAMPLES) for p in v["people"]},
                           can_decide=bool(_actor()))


@app.route("/kyb/<kyb_id>/image")
def kyb_image(kyb_id):
    rec = _business_or_none(kyb_id) or abort(404)
    try:
        return Response(uploads.load(rec["image"]), mimetype="image/jpeg")
    except (OSError, KeyError):
        abort(404)


@app.route("/kyb/<kyb_id>/owners/<int:n>/id", methods=["POST"])
def kyb_owner_id(kyb_id, n):
    """An owner's ID: a case of its own (the ID flow, as any customer's),
    linked to the business. In the demo, the owner's sample ID."""
    rec = _business_or_none(kyb_id) or abort(404)
    person = next((p for p in rec.get("owners") or [] if p["n"] == n), None) or abort(404)
    back = redirect(url_for("kyb_case", kyb_id=kyb_id) + f"#kyb-person-{n}")
    if rec.get("status") == "closed":
        flash("This business is decided already.", "error")
        return back
    sample = samples.get(request.form.get("sample", ""))
    if sample:
        data, name = samples.png(sample["id"]), f"sample-{sample['id']}.png"
    else:
        f = request.files.get("image")
        if not f or not f.filename:
            flash("Choose a photo or scan of their ID.", "error")
            return back
        data, name = f.read(), f.filename
    ok, case = _run_action(_new_scan, data, name, None, _actor(), reference=kyb_id, sample=sample,
                           business={"id": kyb_id, "owner": n, "company": (rec.get("read") or {}).get("company_name", "")})
    if not ok:
        return back
    _business_update(kyb_id, lambda r: kyb.link(r, n, case["id"]))
    for message in (case.get("fallback"), case.get("error"), (case.get("screening") or {}).get("error")):
        if message:
            flash(message, "error")
    flash(f"{person['name']}'s ID is case {case['id']}: read, checked and screened as any customer's.", "success")
    return back


@app.route("/kyb/<kyb_id>/register", methods=["POST"])
def kyb_register(kyb_id):
    """A company register search on the business (fincrime/kyb): what the
    state's register shows, and its screenshot when the company entry asks."""
    rec = _business_or_none(kyb_id) or abort(404)
    back = redirect(url_for("kyb_case", kyb_id=kyb_id) + "#register")
    f = request.files.get("screenshot")
    has_file = bool(f and f.filename)
    try:                                            # the form first, so a screenshot is kept only with a search that will do
        kyb.register_search(json.loads(json.dumps(rec)), request.form, "pending" if has_file else "", _actor(), dates.now_str())
    except ValueError as exc:
        flash(str(exc), "error")
        return back
    shot = ""
    if has_file:
        try:
            jpeg, _ = uploads.prepare(f.read(), "The screenshot")
        except WorkflowError as exc:
            flash(str(exc), "error")
            return back
        shot = uploads.store(kyb_id, f"register-{len(rec.get('register_searches') or []) + 1}", jpeg)
    err = []

    def apply(r):
        try:
            kyb.register_search(r, request.form, shot, _actor(), dates.now_str())
        except ValueError as exc:
            err.append(str(exc))
    _business_update(kyb_id, apply)
    flash(err[0] if err else "Register search kept on the business" + (" with its screenshot." if shot else "."), "error" if err else "success")
    return back


@app.route("/kyb/<kyb_id>/register/<int:n>/screenshot")
def kyb_register_screenshot(kyb_id, n):
    rec = _business_or_none(kyb_id) or abort(404)
    found = next((x for x in rec.get("register_searches") or [] if x.get("n") == n and x.get("screenshot")), None) or abort(404)
    try:
        return Response(uploads.load(found["screenshot"]), mimetype="image/jpeg")
    except (OSError, KeyError):
        abort(404)


@app.route("/kyb/<kyb_id>/decide", methods=["POST"])
def kyb_decide(kyb_id):
    back = redirect(url_for("kyb_case", kyb_id=kyb_id))
    _business_or_none(kyb_id) or abort(404)
    by_id = {s["id"]: s for s in _scans()}
    outcome = {"approve": "Approved", "reject": "Rejected"}.get(request.form.get("outcome", ""), "")
    errors = []

    def apply(r):
        try:
            kyb.decide(r, outcome, _actor(), dates.now_str(), request.form.get("note", ""), by_id)
        except ValueError as exc:
            errors.append(str(exc))
    _business_update(kyb_id, apply)
    if errors:
        flash(errors[0], "error")
    else:
        flash(f"{outcome}: the decision is kept on the business" + (" and sent to the client's systems."
                                                                     if outbound.configured(SCREEN_SETTINGS.get("webhook")) else "."),
              "success")
    return back


@app.route("/scan/samples/<sample_id>.svg")
def scan_sample_image(sample_id):
    """A sample ID as the page shows it (the reader gets the same card as an image)."""
    body = samples.svg(sample_id)
    return Response(body, mimetype="image/svg+xml") if body else abort(404)


@app.route("/scan/samples/<sample_id>.png")
def scan_sample_photo(sample_id):
    """A sample that is a photo (the Nebraska card), as the page shows it and the reader gets it."""
    s = samples.get(sample_id)
    return Response(samples.png(sample_id), mimetype="image/png") if s and s.get("image") else abort(404)


def _sample_cost():
    """What reading a sample costs now, as the upload page says it: the AI
    read, and Didit's ID check and AML screening when Settings has them on."""
    dd = SCREEN_SETTINGS["didit"]
    didit_parts = []
    if _idv_wanted():
        didit_parts.append(("Didit's ID check", float(dd.get("price_per_call") or 0)))
    if id_screening.source(SCREEN_SETTINGS) == "didit_aml":
        didit_parts.append(("Didit's AML screening", float(dd.get("aml_price") or 0)))
    return {"didit": didit_parts, "didit_total": round(sum(p for _, p in didit_parts), 2), "idv": _idv_wanted()}


AZURE_READER = {"id": azure_docintel.MODEL["model"], "label": azure_docintel.MODEL["label"], "price": None}
OCR_READER = {"id": ocr.MODEL["model"], "label": ocr.MODEL["label"], "price": None, "free": True}


def _readers():
    """What can read an uploaded ID: the AI models, Azure AI Document
    Intelligence once its endpoint and key are on Settings, and OCR
    (Tesseract) when this machine has it."""
    out = list(id_scan.models(SCREEN_SETTINGS.get("models")))
    if azure_docintel.configured(SCREEN_SETTINGS["azure"]):
        out.append(dict(AZURE_READER, per_page=SCREEN_SETTINGS["azure"].get("price_per_page")))
    if ocr.available():
        out.append(OCR_READER)
    return out


def _read_id(jpeg, reader):
    """Scan ID's result for one image, read by `reader`. Azure's read gets
    the same checks; when Azure cannot read it, the AI model does, and the
    case says so (result["fallback"]). OCR's read is OCR's alone: when it
    cannot run, the case says why and nothing else reads it."""
    if reader == OCR_READER["id"]:
        if not ocr.available():
            return {"read": None, "model": None, "checks": [], "error": "OCR (Tesseract) is not installed on this machine: the image was not read."}
        try:
            read, used = ocr.id_read(jpeg, [k for k, _ in id_scan.FIELDS])
        except ocr.OcrError as exc:
            return {"read": None, "model": None, "checks": [], "error": str(exc)[:300]}
        return {"read": read, "model": used, "checks": id_scan.checks(read, min_age=SCREEN_SETTINGS["min_age"], rules=SCREEN_SETTINGS.get("check_rules")), "error": ""}
    if reader != AZURE_READER["id"]:
        return id_scan.scan(jpeg, reader, SCREEN_SETTINGS["min_age"], SCREEN_SETTINGS.get("models"),
                            SCREEN_SETTINGS.get("reader_instructions"), SCREEN_SETTINGS.get("check_rules"))
    cfg = SCREEN_SETTINGS["azure"]
    why = "its endpoint and key are not on Settings"
    if azure_docintel.configured(cfg):
        try:
            read, used = azure_docintel.read(cfg, jpeg, [k for k, _ in id_scan.FIELDS])
            return {"read": read, "model": used, "checks": id_scan.checks(read, min_age=SCREEN_SETTINGS["min_age"], rules=SCREEN_SETTINGS.get("check_rules")), "error": ""}
        except azure_docintel.AzureError as exc:
            why = str(exc)
    result = id_scan.scan(jpeg, None, SCREEN_SETTINGS["min_age"], SCREEN_SETTINGS.get("models"),
                          SCREEN_SETTINGS.get("reader_instructions"), SCREEN_SETTINGS.get("check_rules"))
    result["fallback"] = f"Azure AI Document Intelligence did not read the ID ({why}): the AI model read it instead."
    return result


def _new_scan(data, filename, reader, actor, reference="", sample=None, business=None):
    """A new screening case from an ID image, for the upload page and the
    intake API: prepared, read, searched on World-Check, and the rule run on
    a case with no hit; its hits go to the AI and the ID to the verification
    service in the background. `sample`: one of the console's sample IDs
    (documents/samples), named on the case. WorkflowError when the image is
    unusable."""
    jpeg, info = uploads.prepare(data, "The ID image")
    result = _read_id(jpeg, reader or SCREEN_SETTINGS["reader_model"])
    at = dates.now_str()
    sid = "SCAN-" + "".join(ch for ch in at if ch.isdigit()) + "-" + info["sha256"][:6].upper()
    while _scan_or_none(sid):                       # the same image twice in a second (a client's retry)
        sid += "-" + secrets.token_hex(2).upper()
    record = dict(result, id=sid, at=at, by=actor, file=(filename or "id")[:120], info=info, status="open",
                  image=uploads.store("scans", sid, jpeg), verdict=id_scan.verdict(result))
    if reference:
        record["reference"] = str(reference)[:120]
    if sample:
        record["sample"] = {"id": sample["id"], "title": sample["title"]}
    if business:                                    # an owner's ID for a business (fincrime/kyb)
        record["business"] = dict(business)
    if result["read"]:                              # the JSON post-processed: kept as the case had it on the day
        record["extracted"] = postprocess.process(result["read"])
    _after_read(record, at)
    _save("scan", record)
    _mark_earlier(record)
    _screen_queue(sid, why="upload")
    if (record.get("idv") or {}).get("status") == "pending":
        _idv_start(sid)
    return record


def _after_read(record, at):
    """What follows a read (a new case's, or the customer's new photo's): a
    bad photo is answered by the AI asking the customer for a new one
    (fincrime/photo_request), and the case waits; otherwise the person is
    searched, the ID goes to the verification service, and the rule runs on
    a case with no hit (hits wait for the AI). A finding Settings rejects on
    (fincrime/auto_reject) closes the case as Rejected instead: one on the
    image itself before any new photo is asked for, the others only on a
    photo good enough to trust. Before any of it, the ID is compared with the
    other applications as the context layer asks (fincrime/across): one
    document on another person's application goes to a person, neither
    rejected by itself nor sent back to the customer."""
    s = SCREEN_SETTINGS
    _mask_image(record, at)                         # before anything else sees or keeps the image (fincrime/masking)
    if across.compare(record, _scans(), at):
        record["verdict"] = id_scan.verdict(record)
        if escalation.escalates_fraud(record):      # the client's process: another person's document is a suspected fake
            row = next((c for c in record.get("checks") or [] if c.get("label") == across.CHECK), {})
            escalation.escalate_fraud(record, [{"rule": "across", "label": "The document is on another person's application",
                                                "detail": row.get("detail", "")}], at)
            return
        _screen_now(record, at)
        return
    reasons = auto_reject.found(record, s, auto_reject.IMAGE)
    if reasons:
        _refuse(record, reasons, at)
        return
    plan = photo_request.plan(record, s)
    if plan["action"] == "ask":
        photo_request.ask(record, plan["problem"], at)
        return
    if plan["action"] == "person":
        record["photo_handoff"] = {"at": at, "why": plan["why"]}
    reasons = auto_reject.found(record, s) if plan["problem"] is None else []
    if reasons:
        _refuse(record, reasons, at)
        return
    _screen_now(record, at)


def _mask_image(record, at):
    """An ID whose entry keeps its number masked: the number's first eight
    digits blacked out on the stored image (OCR finds them); when they cannot
    be, the case says so and a person removes the image."""
    read = record.get("read") or {}
    if not masking.entry_for(read) or not record.get("image"):
        return
    number = (read.get("fields") or {}).get("document_number") or ""
    if masking.is_masked(number):
        record["masked"] = dict(record.get("masked") or {}, image={"done": True, "why": "the customer sent a masked copy"})
        return
    try:
        new, n = masking.mask_image(uploads.load(record["image"]), number)
    except (OSError, WorkflowError):
        new, n = None, 0
    if new:
        record["image"] = uploads.store("scans", record["id"], new, previous=record["image"])
        record["masked"] = dict(record.get("masked") or {}, image={"done": True, "places": n, "at": at})
    else:
        why = ("OCR (Tesseract) is not on this machine" if not ocr.available() else
               "the number was not read whole" if len(re.sub(r"\D", "", number)) != 12 else "OCR did not find the number on the image")
        record["masked"] = dict(record.get("masked") or {}, image={"done": False, "why": why, "at": at})


@app.route("/scan/<scan_id>/image/remove", methods=["POST"])
def scan_image_remove(scan_id):
    """Remove the ID image of a case whose number must be kept masked and
    could not be masked on the image: the read and the checks stay."""
    rec = _scan(scan_id)
    if not masking.entry_for(rec.get("read")) or ((rec.get("masked") or {}).get("image") or {}).get("done"):
        flash("Only an image whose number must be masked, and could not be, is removed here.", "error")
        return redirect(url_for("scan_result", scan_id=scan_id))
    old = rec.get("image") or ""

    def apply(r):
        r["image"] = ""
        r["image_removed"] = {"by": _actor(), "at": dates.now_str(), "why": "the full number could not be masked on the image"}
        r["masked"] = dict(r.get("masked") or {}, image={"done": True, "removed": True, "at": r["image_removed"]["at"]})
    _screen_update(scan_id, apply)
    try:
        os.remove(os.path.join(uploads.base(), old)) if old else None
    except OSError:
        pass
    flash("Image removed: the read and the checks stay; the full number is kept nowhere.", "success")
    return redirect(url_for("scan_result", scan_id=scan_id))


def _refuse(record, reasons, at):
    """A finding that rejects: a fraud one goes to the escalation PIC when the
    client's process says so (fincrime/escalation), before the rejection
    (escalate) or after it (reject then review: rejected at once, the PIC
    reviews it); the rest (expired, under age) are rejected by the console,
    the customer told why."""
    if auto_reject.is_fraud(record, reasons) and escalation.escalates_fraud(record):
        esc = escalation.open_escalation(record)
        if esc:                                     # already with the PIC: what Didit found joins the reasons
            esc["reasons"] += [r for r in reasons if r not in esc["reasons"]]
        elif escalation.rejects_first(record):
            auto_reject.reject(record, reasons, SCREEN_SETTINGS, at)
            escalation.review_after(record, reasons, at)
        else:
            escalation.escalate_fraud(record, reasons, at)
        return
    auto_reject.reject(record, reasons, SCREEN_SETTINGS, at)


def _mark_earlier(record):
    """The earlier cases a new ID matched (fincrime/across) keep which later
    application used their document; an open one that now shares it with
    another person gets the flag too."""
    for m in (record.get("across") or {}).get("matches") or []:
        def mark(r):
            if across.mark_earlier(r, record, record.get("photo_at") or record.get("at", "")) and r.get("status") != "closed":
                r["verdict"] = id_scan.verdict(r)
        _screen_update(m["case"], mark)


def _screen_now(record, at):
    """The person on a read ID searched, the ID sent to the verification
    service, and the rule run on a case with no hit."""
    if id_screening.is_id(record.get("read")):
        _screen_search(record)
        if _idv_wanted():
            record["idv"] = {"provider": "Didit", "status": "pending", "at": at}
        id_screening.auto_verify(record, SCREEN_SETTINGS)


def _new_photo(scan_id, data, filename, actor):
    """The customer's new photo, for a case that waits on one (the case page
    stands in for the customer in the demo; the client's system sends it by
    the intake API): read by the reader that read the first, the photo before
    kept on the case with its read and checks, the new one held to it (the
    same person?), then the workflow as for a new case. WorkflowError when
    the image is unusable or the case waits on no photo."""
    rec = _scan_or_none(scan_id)
    if not rec or not photo_request.waiting(rec):
        raise WorkflowError("This case does not wait on a new photo.")
    jpeg, info = uploads.prepare(data, "The new photo")
    reader = (rec.get("model") or {}).get("model")
    result = _read_id(jpeg, reader if reader in {m["id"] for m in _readers()} else SCREEN_SETTINGS["reader_model"])
    at = dates.now_str()
    kept = {rec.get("image")} | {p.get("image") for p in rec.get("photos") or []}
    image = uploads.store("scans", scan_id, jpeg)   # a new file: the photo before keeps its own
    changed = []

    def apply(r):
        if not photo_request.waiting(r):            # answered meanwhile (a second click, the API)
            return
        before = photo_request.archive(r, at)
        r.update({k: result[k] for k in ("read", "model", "checks", "error")})
        if result.get("fallback"):
            r["fallback"] = result["fallback"]
        same = photo_request.same_person(before.get("read"), result["read"])
        if same:
            r["checks"] = list(r["checks"]) + [same]
        r.update(image=image, file=(filename or "photo")[:120], info=info, photo_at=at, verdict=id_scan.verdict(r))
        if r["read"]:
            r["extracted"] = postprocess.process(r["read"])
        _after_read(r, at)
        changed.append(r)
    rec = _screen_update(scan_id, apply)
    if not changed:
        if image not in kept:                       # the same image as a photo before is that photo's file
            try:
                os.remove(os.path.join(uploads.base(), image))
            except OSError:
                pass
        raise WorkflowError("The case was answered meanwhile: it no longer waits on a new photo.")
    _mark_earlier(rec)
    _screen_queue(scan_id, why="new photo")
    if (rec.get("idv") or {}).get("status") == "pending":
        _idv_start(scan_id)
    return rec


# ─── ID verification by Didit (adapters/didit), in the background ───────────────
def _idv_wanted():
    cfg = SCREEN_SETTINGS["didit"]
    return didit.configured(cfg) and bool(cfg.get("auto", True))


def _idv_job(scan_id):
    rec = _scan_or_none(scan_id)
    if not rec:
        return
    try:
        res = didit.verify(SCREEN_SETTINGS["didit"], uploads.load(rec["image"]), rec.get("reference") or scan_id)
    except (didit.DiditError, OSError, ValueError) as exc:
        res = {"provider": "Didit", "status": "error", "error": str(exc)[:300]}
    res["at"] = dates.now_str()

    def land(r):
        r["idv"] = res
        reasons = auto_reject.didit_found(r, SCREEN_SETTINGS)      # Didit declined it, and Settings rejects on that
        if reasons:
            _refuse(r, reasons, res["at"])
        else:
            id_screening.auto_verify(r, SCREEN_SETTINGS)
    _screen_update(scan_id, land)


def _idv_start(scan_id):
    if app.testing:                         # the suite wants the answer before the next line
        _idv_job(scan_id)
    else:
        threading.Thread(target=_idv_job, args=(scan_id,), name="didit", daemon=True).start()


@app.route("/scan/<scan_id>/idv", methods=["POST"])
def scan_idv(scan_id):
    """Verify the ID with Didit now (when it is not run on upload, or again)."""
    rec = _scan(scan_id)
    if not didit.configured(SCREEN_SETTINGS["didit"]):
        flash("Enter the Didit API key on Settings first.", "error")
    elif rec.get("status") == "closed":
        flash("The case is closed.", "error")
    elif photo_request.waiting(rec):                # a paid check on the photo the customer is replacing
        flash("The case waits on the customer's new photo: Didit checks that one.", "error")
    else:
        _screen_update(scan_id, lambda r: r.update(idv={"provider": "Didit", "status": "pending", "at": dates.now_str()}))
        _idv_start(scan_id)
        flash("Sent to Didit.", "success")
    return redirect(url_for("try_result" if request.form.get("back") == "try" else "scan_result", scan_id=scan_id))


# ─── Didit: ongoing AML monitoring, and the Aadhaar check with UIDAI ──────────
def _watched(rec):
    """Is Didit watching the person on this case (and still asked to)?"""
    aml = (rec.get("screening") or {}).get("aml") or {}
    return bool(aml.get("monitoring") and aml.get("request_id") and not (aml.get("monitoring_stopped") or {}).get("done"))


def _aml_history_land(scan_id, runs):
    """Keep Didit's re-screens with the case; the ones that changed something."""
    changes = [r for r in runs if r["outcome"] == "CHANGED"]

    def land(rec):
        rec["screening"]["aml"]["history"] = {"checked_at": dates.now_str(), "runs": len(runs), "changes": changes[:10],
                                              "latest": runs[0] if runs else None}
    _screen_update(scan_id, land)
    return changes


@app.route("/scan/<scan_id>/aml-history", methods=["POST"])
def scan_aml_history(scan_id):
    """What Didit's re-screens of this watched person found (a read, not billed)."""
    rec = _scan(scan_id)
    back = redirect(url_for("scan_result", scan_id=scan_id) + "#screening")
    if not (didit.configured(SCREEN_SETTINGS["didit"]) and _watched(rec)):
        flash("Didit is not watching the person on this case.", "error")
        return back
    try:
        runs = didit.aml_history(SCREEN_SETTINGS["didit"], rec["screening"]["aml"]["request_id"])
    except didit.DiditError as exc:
        flash(f"Didit's re-screens could not be read: {exc}", "error")
        return back
    changes = _aml_history_land(scan_id, runs)
    flash(f"Didit has screened this person again {len(runs)} time(s): "
          + (f"{len(changes)} with a change." if changes else "nothing changed."), "error" if changes else "success")
    return back


@app.route("/scans/watched/check", methods=["POST"])
def scan_watched_check():
    """Every watched person's re-screens, from Didit (reads, not billed)."""
    if not didit.configured(SCREEN_SETTINGS["didit"]):
        flash("Enter the Didit API key on Settings first.", "error")
        return redirect(url_for("scan_id"))
    done, changed, failed = 0, [], []
    for rec in _scans():
        if not _watched(rec):
            continue
        try:
            runs = didit.aml_history(SCREEN_SETTINGS["didit"], rec["screening"]["aml"]["request_id"])
        except didit.DiditError as exc:
            failed.append(f"{rec['id']}: {exc}")
            continue
        done += 1
        if _aml_history_land(rec["id"], runs):
            changed.append(rec["id"])
    flash(f"Checked {done} watched {'person' if done == 1 else 'people'} on Didit: "
          + (f"a list change for {', '.join(changed)}." if changed else "no list change.")
          + (f" Not read: {'; '.join(failed)[:300]}" if failed else ""), "error" if changed or failed else "success")
    return redirect(url_for("scan_id"))


@app.route("/scan/<scan_id>/aml-unwatch", methods=["POST"])
def scan_aml_unwatch(scan_id):
    """Ask Didit to stop watching the person on this case."""
    rec = _scan(scan_id)
    back = redirect(url_for("scan_result", scan_id=scan_id) + "#screening")
    if not (didit.configured(SCREEN_SETTINGS["didit"]) and _watched(rec)):
        flash("Didit is not watching the person on this case.", "error")
        return back
    try:
        done, word = didit.aml_monitoring_off(SCREEN_SETTINGS["didit"], scan_id)
    except didit.DiditError as exc:
        flash(f"Didit could not be asked: {exc}", "error")
        return back
    _screen_update(scan_id, lambda r: r["screening"]["aml"].update(
        monitoring_stopped={"done": done, "answer": word, "at": dates.now_str(), "by": _actor()}))
    flash("Didit stopped watching this person." if done else
          f"Didit answered \"{word}\": if it still watches the person, stop it in Didit's Business Console.", "success" if done else "error")
    return back


@app.route("/scan/<scan_id>/aadhaar", methods=["POST"])
def scan_aadhaar(scan_id):
    """An Aadhaar card's details checked with UIDAI through Didit, with the customer's consent."""
    rec = _scan(scan_id)
    back = redirect(url_for("scan_result", scan_id=scan_id) + "#aadhaar-check")
    f = request.form
    if not didit.configured(SCREEN_SETTINGS["didit"]):
        flash("Enter the Didit API key on Settings first.", "error")
    elif rec.get("status") == "closed":
        flash("The case is closed.", "error")
    elif not f.get("consent"):
        flash("The Aadhaar check needs the customer's consent: tick the box. Nothing was sent.", "error")
    else:
        try:
            res = didit.aadhaar_check(SCREEN_SETTINGS["didit"], f.get("full_name", ""), f.get("date_of_birth", ""),
                                      f.get("aadhaar", ""), f.get("pan", ""), scan_id)
        except ValueError as exc:
            flash(str(exc), "error")
            return back
        except didit.DiditError as exc:
            res = {"provider": "Didit", "status": "error", "error": str(exc)[:400]}
        res.update(at=dates.now_str(), by=_actor(), consent=True)
        _screen_update(scan_id, lambda r: r.update(aadhaar=res))
        flash(f"Not checked: {res['error']}" if res["status"] == "error" else f"UIDAI's answer through Didit: {res['status']}.",
              "success" if res["status"] == "Approved" else "error")
    return back


# ─── The intake API: the client's onboarding system sends IDs ─────────────────
def _intake_key():
    """The intake key the request carries (X-API-Key, or Authorization:
    Bearer), or None. Keys are kept as their SHA-256 only."""
    given = (request.headers.get("X-API-Key") or "").strip()
    auth = request.headers.get("Authorization") or ""
    if not given and auth.lower().startswith("bearer "):
        given = auth[7:].strip()
    if not given:
        return None
    digest = hashlib.sha256(given.encode("utf-8")).hexdigest()
    return next((k for k in SCREEN_SETTINGS.get("intake_keys") or [] if hmac.compare_digest(k["hash"], digest)), None)


def _api_error(status, message):
    return jsonify({"error": message}), status


@app.route("/api/v1/cases", methods=["GET", "POST"])
def api_cases():
    """POST an ID image (multipart `image`, or JSON `image_base64`), with an
    optional `reference` (the client's own ID for the customer), `model`, and
    the proof of address sent with the application (multipart `poa`, or JSON
    `poa_base64`): the case as /api/v1/cases/<id> returns it, 201. GET: the
    cases, or those of one `reference`."""
    key = _intake_key()
    if not key:
        return _api_error(401, "A valid intake API key is required: the X-API-Key header, or Authorization: Bearer.")
    if request.method == "GET":
        ref = request.args.get("reference", "")
        return jsonify({"cases": [_scan_export(r) for r in _scans() if not ref or r.get("reference") == ref][:100]})
    proof, proof_name = None, ""
    if request.files.get("image"):
        f = request.files["image"]
        data, name = f.read(), f.filename or "id"
        reference, reader = request.form.get("reference", ""), request.form.get("model", "")
        if request.files.get("poa"):
            proof, proof_name = request.files["poa"].read(), request.files["poa"].filename or "proof of address"
    else:
        body = request.get_json(silent=True) or {}
        try:
            data = base64.b64decode(body.get("image_base64") or "", validate=True)
            proof = base64.b64decode(body.get("poa_base64") or "", validate=True) or None
        except (binascii.Error, ValueError):
            return _api_error(400, "image_base64 or poa_base64 is not base64.")
        name, reference, reader = str(body.get("filename") or "id.jpg"), str(body.get("reference") or ""), str(body.get("model") or "")
        proof_name = str(body.get("poa_filename") or "proof-of-address.jpg")
    if not data:
        return _api_error(400, "Send the ID image: a multipart field `image`, or `image_base64` in a JSON body.")
    if reader and reader not in {m["id"] for m in _readers()}:
        return _api_error(400, f"Unknown model {reader!r}: one of {', '.join(m['id'] for m in _readers())}.")
    try:
        rec = _new_scan(data, name, reader or None, f"Intake API ({key['name']})", reference)
    except WorkflowError as exc:
        return _api_error(400, str(exc))
    if proof:                                       # read once the ID is; the case says how it went (its poa)
        _application_poa(rec["id"], proof, proof_name, f"Intake API ({key['name']})")
    key["last_used"] = dates.now_str()
    _save("settings", SCREEN_SETTINGS)
    return jsonify(_scan_export(_scan(rec["id"]))), 201, {"Location": url_for("api_case", scan_id=rec["id"])}


@app.route("/api/v1/cases/<scan_id>")
def api_case(scan_id):
    """One case: its status, the read, the World-Check hits with the AI's
    suggestion and the outcome, the ID verification."""
    if not _intake_key():
        return _api_error(401, "A valid intake API key is required: the X-API-Key header, or Authorization: Bearer.")
    rec = _scan_or_none(scan_id)
    return jsonify(_scan_export(rec)) if rec else _api_error(404, f"No case {scan_id}.")


@app.route("/api/v1/cases/<scan_id>/photo", methods=["POST"])
def api_case_photo(scan_id):
    """The customer's new photo, from the client's system, for a case whose
    photo_request is waiting (its message is what to show the customer):
    multipart `image`, or JSON `image_base64`. The case as /api/v1/cases/<id>
    returns it, read and on its way, 200; 409 when it waits on no photo."""
    key = _intake_key()
    if not key:
        return _api_error(401, "A valid intake API key is required: the X-API-Key header, or Authorization: Bearer.")
    rec = _scan_or_none(scan_id)
    if not rec:
        return _api_error(404, f"No case {scan_id}.")
    if not photo_request.waiting(rec):
        return _api_error(409, "This case does not wait on a new photo.")
    if request.files.get("image"):
        data, name = request.files["image"].read(), request.files["image"].filename or "photo"
    else:
        body = request.get_json(silent=True) or {}
        try:
            data = base64.b64decode(body.get("image_base64") or "", validate=True)
        except (binascii.Error, ValueError):
            return _api_error(400, "image_base64 is not base64.")
        name = str(body.get("filename") or "photo.jpg")
    if not data:
        return _api_error(400, "Send the new photo: a multipart field `image`, or `image_base64` in a JSON body.")
    try:
        rec = _new_photo(scan_id, data, name, f"Intake API ({key['name']})")
    except WorkflowError as exc:
        return _api_error(400, str(exc))
    return jsonify(_scan_export(_scan(rec["id"]))), 200


@app.route("/scan/<scan_id>")
def scan_result(scan_id):
    rec = _scan(scan_id)
    return render_template("scan_result.html", s=rec, fields=id_scan.FIELDS, points=id_screening.progress(rec),
                           didit_ready=didit.configured(SCREEN_SETTINGS["didit"]), idv_sandbox=didit.is_sandbox(rec.get("idv") or {}),
                           idv_diffs=id_screening.idv_differences(rec, SCREEN_SETTINGS),
                           idv_counts=SCREEN_SETTINGS.get("auto_needs_idv", True),
                           outcomes=id_screening.ALERT_OUTCOME, sop=id_screening.sop_current(_sop_stored()),
                           aadhaar_pre=_aadhaar_prefill(rec), aadhaar_price=SCREEN_SETTINGS["didit"].get("aadhaar_price", 0),
                           aml_monitor_price=SCREEN_SETTINGS["didit"].get("aml_monitoring_price", 0),
                           summary=id_screening.case_summary(rec, SCREEN_SETTINGS),
                           checklist=id_screening.checklist(rec, SCREEN_SETTINGS), knew=context_layer.case_use(rec))


def _aadhaar_prefill(rec):
    """The Aadhaar form's date of birth and number, from the read, when it gives them whole."""
    f = (rec.get("read") or {}).get("fields") or {}
    digits = re.sub(r"\D", "", f.get("document_number") or "")
    dob = (f.get("date_of_birth") or "").strip()
    return {"dob": dob if re.fullmatch(r"\d{4}-\d{2}-\d{2}", dob) else "", "number": digits if len(digits) == 12 else ""}


# ─── New application: the demo's start, one application on one page ─────────
_STATE_WORDS = {"ok": "Passed", "fail": "Failed", "warn": "To look at", "wait": "Waiting", "info": "Note", "na": "Not run"}


def _module_state(rows):
    """A module's mark: its worst rule (failed, then to look at, then waiting); not run when none ran."""
    states = {r["state"] for r in rows}
    for state in ("fail", "warn", "wait"):
        if state in states:
            return state
    return "na" if states <= {"na"} else "ok"


def _application(rec):
    """What the application page shows of a case: its status, the data the
    reader captured, the screening, the SOP checklist's steps as modules,
    the flags and the comments. All of it is the case's own record."""
    read, sc, closed = rec.get("read") or {}, rec.get("screening") or {}, rec.get("closed") or {}
    f, unsure = read.get("fields") or {}, set(read.get("uncertain") or [])
    skip = ("surname", "given_names") if f.get("full_name") else ()
    captured = [{"label": label, "value": f[key], "unsure": key in unsure or label in unsure}
                for key, label in id_scan.FIELDS if f.get(key) and key not in skip]
    captured += [{"label": x["label"], "value": x["value"], "unsure": False, "extra": True} for x in read.get("extra_fields") or []]
    ck = id_screening.checklist(rec, SCREEN_SETTINGS)
    summary = id_screening.case_summary(rec, SCREEN_SETTINGS) or {}
    if rec.get("status") == "closed":
        out = closed.get("outcome") or id_screening.outcome(rec)
        status = {"label": "Rejected by the AI" if closed.get("rejected") else "Auto-verified" if closed.get("auto") else f"Closed: {out}",
                  "tone": "emerald" if out in ("No match", "Cleared") else "rose", "by": closed.get("by", ""), "at": closed.get("at", "")}
    elif rec.get("qc_sample"):
        status = {"label": "QC sample: with a person", "tone": "amber", "by": "", "at": ""}
    else:
        status = {"label": summary.get("label") or "Needs a person", "tone": summary.get("tone") or "amber", "by": "", "at": ""}
    modules = [{"n": i + 1, "name": st["step"].split("·", 1)[-1].strip(), "rows": st["rows"], "state": _module_state(st["rows"])}
               for i, st in enumerate(ck["steps"])]
    flags, hit_rows = [], []
    for m in modules:
        if m["name"] == "Outcome":
            continue
        for r in m["rows"]:
            if r["state"] in ("fail", "warn"):
                (hit_rows if r["rule"].startswith("Hit: ") else flags).append(r)
    if len(hit_rows) == 1:
        flags.append(hit_rows[0])
    elif hit_rows:                                  # the hits in one line: each is on the Screen the name module
        flags.append({"state": "warn", "rule": f"{len(hit_rows)} watchlist hits for an analyst",
                      "detail": "; ".join(r["rule"][len("Hit: "):].split(" (")[0] for r in hit_rows)})
    comments = ([{"by": closed.get("by", ""), "at": closed.get("at", ""), "text": closed["note"]}] if closed.get("note") else []) + [
        {"by": h["resolution"].get("by", ""), "at": h["resolution"].get("at", ""), "text": f"{h.get('name', '')}: {h['resolution']['note']}"}
        for h in sc.get("hits") or [] if (h.get("resolution") or {}).get("note")]
    return {"captured": captured, "doc": " · ".join(x for x in (read.get("document_type"), read.get("issuing_country")) if x),
            "status": status, "reasons": summary.get("reasons") or [], "modules": modules, "totals": ck["totals"],
            "focus": next((m["n"] for m in modules if m["state"] in ("fail", "warn")), 1), "flags": flags, "comments": comments,
            "hits": sc.get("hits") or [], "source": id_screening.SOURCES.get(sc.get("source"), sc.get("source") or ""),
            "screen_error": sc.get("error", ""), "reader": (rec.get("model") or {}).get("label", ""), "words": _STATE_WORDS}


@app.route("/application")
def application():
    """A new application is imported on Cases, above the list."""
    return redirect(url_for("scan_id") + "#scan-form")


@app.route("/application/<scan_id>")
def application_case(scan_id):
    """One application as one page: the ID and the data captured, the
    verification results by module, the status, the flags and the comments."""
    rec = _scan(scan_id)
    return render_template("application.html", s=rec, a=_application(rec), sop=id_screening.sop_current(_sop_stored()),
                           knew=context_layer.case_use(rec))


@app.route("/scan/<scan_id>/screening")
def scan_alerts(scan_id):
    """The screening case as the console's name-screening page shows one:
    basic and screening information, a row per World-Check hit (the AI's
    assessment, the analyst's outcome, the record it opens to)."""
    rec = _scan(scan_id)
    wc = id_screening.wc_view(rec)
    who = (rec.get("screening") or {}).get("person") or id_screening.person(rec.get("read"))
    client = {"country": who.get("issuing_country", ""), "nationality": who.get("nationality", "")}
    details = {m["id"]: {"m": m, "compare": worldcheck.comparison_rows(wc, m, client)} for m in wc["matches"]}
    hits = (rec.get("screening") or {}).get("hits") or []
    counts = {"All": len(hits), "Pending": 0, **{o: 0 for o in reversed(id_screening.FROM_ALERT_OUTCOME)}}
    for h in hits:
        counts[id_screening.ALERT_OUTCOME[h["resolution"]["status"]] if h.get("resolution") else "Pending"] += 1
    return render_template("scan_alerts.html", s=rec, wc=wc, who=who, details=details, counts=counts,
                           outcomes=id_screening.ALERT_OUTCOME, sop=id_screening.sop_current(_sop_stored()),
                           wc_group=SCREEN_SETTINGS["world_check"].get("group_id", "") if id_screening.live(SCREEN_SETTINGS) else "")


@app.route("/scan/<scan_id>/hits/outcome", methods=["POST"])
def scan_hits_outcome(scan_id):
    """Change Alert Outcome: one outcome, risk, reason and comment written to
    every ticked hit (the case closes when the last is confirmed)."""
    _scan(scan_id)
    uids = request.form.getlist("alert_id")
    status = id_screening.FROM_ALERT_OUTCOME.get(request.form.get("outcome", ""), "")
    err = []
    if not uids:
        err.append("Tick at least one alert first.")
    elif not request.form.get("comment", "").strip():
        err.append("Write a comment.")

    def apply(rec):
        for uid in uids:
            try:
                id_screening.resolve(rec, uid, status, request.form.get("comment", ""), _actor(),
                                     risk=request.form.get("risk", ""), reason=request.form.get("reason", ""))
            except ValueError as exc:
                err.append(str(exc))
                return
    rec = _scan(scan_id) if err else _screen_update(scan_id, apply)
    if err:
        flash(err[0], "error")
        return redirect(url_for("scan_alerts", scan_id=scan_id))
    learned = _learn(rec, uids, request.form.get("teach", ""), request.form.get("comment", ""))
    if rec.get("status") == "closed":
        flash(f"Alert outcome saved. Every hit is confirmed: case closed as {rec['closed']['outcome']}.{learned}", "success")
    elif not id_screening.open_hits(rec) and (escalation.holding(rec) or poa.waiting(rec)):
        flash("Alert outcome saved. Every hit is confirmed: " + (escalation.holding(rec) or
              "the case closes once the customer's proof of address is accepted.") + learned, "success")
    else:
        flash(f"Alert outcome saved on {len(uids)} alert{'s' if len(uids) > 1 else ''}.{learned}", "success")
    return redirect(url_for("scan_alerts", scan_id=scan_id))


@app.route("/scan/<scan_id>/ai", methods=["POST"])
def scan_ai(scan_id):
    """AI assessment: the ticked hits (or every unconfirmed one) to the AI again."""
    _scan(scan_id)
    n = _screen_queue(scan_id, request.form.getlist("alert_id") or None, why="asked again")
    flash(f"Sent to the AI again: {n} alert{'s' if n != 1 else ''}." if n else "Nothing to send: every hit is confirmed, or the case is closed.",
          "success" if n else "error")
    return redirect(url_for("scan_alerts", scan_id=scan_id))


@app.route("/scan/<scan_id>/screen", methods=["POST"])
def scan_screen(scan_id):
    """Search World-Check again (after a failed call, or a change on Settings)."""
    rec = _scan(scan_id)
    if rec.get("status") == "closed" or not id_screening.is_id(rec.get("read")):
        flash("Only an open case with a read ID can be searched again.", "error")
        return redirect(url_for("scan_result", scan_id=scan_id) + "#screening")
    rec = _screen_update(scan_id, lambda r: (_screen_search(r), id_screening.auto_verify(r, SCREEN_SETTINGS)))
    n = _screen_queue(scan_id, why="searched again")
    flash(rec["screening"]["error"] or f"Searched again on {rec['screening']['source_label']}: "
          f"{len(rec['screening']['hits'])} hit(s); {n} sent to the AI.", "error" if rec["screening"]["error"] else "success")
    return redirect(url_for("scan_result", scan_id=scan_id) + "#screening")


@app.route("/scan/<scan_id>/hits/<uid>/ai", methods=["POST"])
def scan_hit_ai(scan_id, uid):
    _scan(scan_id)
    n = _screen_queue(scan_id, [uid], why="asked again")
    flash("Sent to the AI again." if n else "That hit is confirmed already, or the case is closed.", "success" if n else "error")
    if request.form.get("back") == "wc":
        return redirect(url_for("wc_match", wc_case_id=scan_id, match_id=uid))
    return redirect(url_for("scan_alerts", scan_id=scan_id))


@app.route("/scan/<scan_id>/close", methods=["POST"])
def scan_close(scan_id):
    """Close a case with no hit (the analyst confirms there is none)."""
    _scan(scan_id)
    err = []

    def apply(rec):
        try:
            id_screening.close(rec, _actor(), request.form.get("note", ""))
        except ValueError as exc:
            err.append(str(exc))
    rec = _screen_update(scan_id, apply)
    learned = "" if err else _learn(rec, [], "", request.form.get("note", ""))
    flash(err[0] if err else f"Case closed as {rec['closed']['outcome']}.{learned}", "error" if err else "success")
    return redirect(url_for("scan_result", scan_id=scan_id) + "#screening")


def _photo_back(scan_id):
    return url_for("application_case" if request.form.get("back") == "application" else "scan_result", scan_id=scan_id)


def _photo_outcome(rec):
    """The flash after a new photo: what the console did with it."""
    if auto_reject.is_rejected(rec):
        return ("The new photo was read, and the AI rejected the ID: "
                + "; ".join(r["label"] for r in rec["rejection"]["reasons"]) + "."), "error"
    if photo_request.waiting(rec):
        return f"The new photo could not be used either: the AI asked the customer again (photo {rec['photo_request']['n']}).", "error"
    if rec.get("photo_handoff"):
        return rec["photo_handoff"]["why"] + ".", "error"
    sc = rec.get("screening") or {}
    if not sc:
        return "The new photo was read, but it is not an identity document with a name: nobody was screened.", "error"
    hits = len(sc.get("hits") or [])
    closed = " The case closed by itself (auto-verified)." if (rec.get("closed") or {}).get("auto") else ""
    return (f"The new photo was read ({rec.get('verdict', '')}) and the case went on: screened on {sc.get('source_label', '')}, "
            f"{hits} hit{'s' if hits != 1 else ''}.{closed}"), "success"


@app.route("/scan/<scan_id>/photo", methods=["POST"])
def scan_photo(scan_id):
    """The customer's new photo for a case that waits on one. In the demo the
    case page stands in for the customer: a file, or a sample's retake."""
    rec = _scan(scan_id)
    back = _photo_back(scan_id)
    if request.form.get("retake"):
        sample_id = (rec.get("sample") or {}).get("id", "")
        data, name = samples.retake_png(sample_id), f"sample-{sample_id}-retake.png"
        if not data:
            flash("This case has no sample retake: upload the customer's photo.", "error")
            return redirect(back)
    else:
        f = request.files.get("image")
        if not f or not f.filename:
            flash("Choose the customer's new photo.", "error")
            return redirect(back)
        data, name = f.read(), f.filename
    ok, rec = _run_action(_new_photo, scan_id, data, name, _actor())
    if ok:
        flash(*_photo_outcome(rec))
        for message in (rec.get("fallback"), rec.get("error"), (rec.get("screening") or {}).get("error")):
            if message:
                flash(message, "error")
    return redirect(back)


@app.route("/scan/<scan_id>/reopen", methods=["POST"])
def scan_reopen(scan_id):
    """An analyst reopens a case the AI rejected: it goes on through the
    workflow (screened, its hits to the AI) and stays with a person."""
    _scan(scan_id)
    err, at = [], dates.now_str()

    def apply(r):
        if escalation.pic_owns_rejection(r):     # a rejected fake: the escalation PIC's to review (reject then review)
            err.append("This rejection is a suspected fake: the escalation PIC reviews it, and only the PIC's "
                       "\"Not fraud\" reopens it.")
            return
        try:
            auto_reject.reopen(r, _actor(), at)
        except ValueError as exc:
            err.append(str(exc))
            return
        _screen_now(r, at)
    rec = _screen_update(scan_id, apply)
    if not err:
        _screen_queue(scan_id, why="reopened")
        if (rec.get("idv") or {}).get("status") == "pending":
            _idv_start(scan_id)
    flash(err[0] if err else "Reopened: the case is with a person now"
          + (", and the person was screened." if rec.get("screening") else "; nobody could be screened on this ID."),
          "error" if err else "success")
    return redirect(_photo_back(scan_id))


# ─── The hit-decision rules on a case: the customer's full name, rejected as inconclusive, who is paid ───
def _back_to(scan_id):
    """The case page, or its alerts page when the form came from there."""
    return url_for("scan_alerts", scan_id=scan_id) if request.form.get("back") == "alerts" else _case_back(scan_id)


@app.route("/scan/<scan_id>/name-request", methods=["POST"])
def scan_name_request(scan_id):
    """Ask the customer for their full name (the hits whose AI answer asks for
    it; fincrime/name_request), give the customer's answer, or withdraw it."""
    _scan(scan_id)
    action, err, again, at = request.form.get("action", "ask"), [], [], dates.now_str()

    def apply(r):
        try:
            if action == "answer":
                again.extend(name_request.answer(r, request.form.get("full_name", ""), _actor(), at))
            elif action == "withdraw":
                name_request.withdraw(r, _actor(), at)
            else:
                name_request.ask(r, request.form.getlist("uid"), _actor(), at)
        except ValueError as exc:
            err.append(str(exc))
    _screen_update(scan_id, apply)
    if not err and again:
        _screen_queue(scan_id, again, why="the customer's full name")
    flash(err[0] if err else {"answer": "The customer's full name is on the case: the hits it was asked for are with the AI again.",
                              "withdraw": "Request withdrawn: the hits are the analyst's to decide."}.get(
        action, "The customer is asked for their full name: the case waits on the answer."), "error" if err else "success")
    return redirect(_back_to(scan_id))


@app.route("/scan/<scan_id>/inconclusive", methods=["POST"])
def scan_inconclusive(scan_id):
    """Reject the application as inconclusive (the hit-decision rules'
    inconclusive_*): every hit without an outcome a potential match."""
    _scan(scan_id)
    err = []

    def apply(r):
        try:
            hit_rules.reject_inconclusive(r, request.form.get("note", ""), _actor(), _levels(), dates.now_str())
            r["closed"]["message"] = escalation.fraud_message(r)
        except ValueError as exc:
            err.append(str(exc))
    _screen_update(scan_id, apply)
    flash(err[0] if err else "Rejected as inconclusive: every hit without an outcome is closed as a potential match, and the "
          "customer gets the message without the reason.", "error" if err else "success")
    return redirect(_back_to(scan_id))


@app.route("/scan/<scan_id>/payouts", methods=["POST"])
def scan_payout(scan_id):
    """Who is paid (fincrime/payout): a payout's name held to the verified ID;
    L2 rejects or allows an escalated one."""
    _scan(scan_id)
    err, got = [], []

    def apply(r):
        try:
            if request.form.get("n"):
                got.append(payout.decide(r, int(request.form["n"]), request.form.get("decision", ""), request.form.get("note", ""),
                                         _actor(), _levels(), dates.now_str()))
            else:
                got.append(payout.check(r, request.form.get("name", ""), _actor(), dates.now_str()))
        except (ValueError, TypeError) as exc:
            err.append(str(exc))
    _screen_update(scan_id, apply)
    if err:
        flash(err[0], "error")
    elif got[0].get("decided"):
        flash(f"Payout {got[0]['n']} {got[0]['status']}.", "success")
    else:
        flash(got[0]["why"], "success" if got[0]["match"] else "error")
    return redirect(_case_back(scan_id) + "#payouts")


@app.route("/api/v1/cases/<scan_id>/full-name", methods=["POST"])
def api_case_full_name(scan_id):
    """The customer's full name, from the client's system, for a case whose
    name_request is waiting (its message is what to show the customer): JSON
    `full_name`. The case as /api/v1/cases/<id> returns it, 200; 409 when it
    waits on no name."""
    if not _intake_key():
        return _api_error(401, "A valid intake API key is required: the X-API-Key header, or Authorization: Bearer.")
    rec = _scan_or_none(scan_id)
    if not rec:
        return _api_error(404, f"No case {scan_id}.")
    if not name_request.waiting(rec):
        return _api_error(409, "This case does not wait on the customer's full name.")
    body, err, again = request.get_json(silent=True) or {}, [], []

    def apply(r):
        try:
            again.extend(name_request.answer(r, str(body.get("full_name") or ""), "Intake API", dates.now_str()))
        except ValueError as exc:
            err.append(str(exc))
    _screen_update(scan_id, apply)
    if err:
        return _api_error(400, err[0])
    _screen_queue(scan_id, again, why="the customer's full name")
    return jsonify(_scan_export(_scan(scan_id)))


@app.route("/api/v1/cases/<scan_id>/payouts", methods=["POST"])
def api_case_payout(scan_id):
    """Who is paid: JSON `name`, the payout's beneficiary, held to the case's
    verified ID. 201 with the check; an escalated one waits for L2."""
    if not _intake_key():
        return _api_error(401, "A valid intake API key is required: the X-API-Key header, or Authorization: Bearer.")
    if not _scan_or_none(scan_id):
        return _api_error(404, f"No case {scan_id}.")
    body, err, got = request.get_json(silent=True) or {}, [], []

    def apply(r):
        try:
            got.append(payout.check(r, str(body.get("name") or ""), "Intake API", dates.now_str()))
        except ValueError as exc:
            err.append(str(exc))
    _screen_update(scan_id, apply)
    return _api_error(400, err[0]) if err else (jsonify(got[0]), 201)


def _case_back(scan_id):
    return url_for("application_case" if request.form.get("back") == "application" else "scan_result", scan_id=scan_id)


def _after_clear(scan_id, rec):
    """A case the PIC cleared goes on: its hits to the AI, the ID to Didit."""
    _screen_queue(scan_id, why="cleared by the PIC")
    if (rec.get("idv") or {}).get("status") == "pending":
        _idv_start(scan_id)


@app.route("/scan/<scan_id>/escalation", methods=["POST"])
def scan_escalation(scan_id):
    """The escalation PIC's decision (fincrime/escalation): confirm (the case
    closes as Rejected) or clear (it goes on; a proof of address it held is
    accepted)."""
    _scan(scan_id)
    err, did, after, at = [], [], [], dates.now_str()
    decision = request.form.get("decision", "")

    def apply(r):
        esc = escalation.waiting_on_pic(r) or {}
        from_poa = any(x.get("rule") in ("poa", "restricted") for x in esc.get("reasons") or [])
        after.append(bool(esc.get("after")))
        try:
            did.append(escalation.decide_escalation(r, decision, request.form.get("typology", ""), request.form.get("note", ""),
                                                    _actor(), _levels(), at))
        except ValueError as exc:
            err.append(str(exc))
            return
        if did[0] == "cleared" and after[0]:       # not fraud: the AI's rejection reopened, the case screened, with a person
            _screen_now(r, at)
        elif did[0] == "cleared":
            if from_poa and r.get("poa"):
                r["poa"].update(outcome="accepted", accepted_by=_actor(), accepted_at=at)
            if not r.get("screening"):
                _screen_now(r, at)
            id_screening.finish(r, SCREEN_SETTINGS)
    rec = _screen_update(scan_id, apply)
    if not err and did[0] == "cleared":
        _after_clear(scan_id, rec)
    if not err and after[0]:
        flash("Fraud confirmed: the AI's rejection stands, and the Fraud Tracker has the typology." if did[0] == "confirmed" else
              "Not fraud: the AI's rejection is reopened, and the case goes on with a person"
              + (", screened." if rec.get("screening") else "; nobody could be screened on this ID."), "success")
        return redirect(_case_back(scan_id))
    flash(err[0] if err else "Fraud confirmed: the case is closed as Rejected, and the Fraud Tracker has it." if did[0] == "confirmed"
          and (rec.get("escalation") or {}).get("kind") == "fraud" else "Rejected by the PIC: the case is closed."
          if did[0] == "confirmed" else "Cleared by the PIC: the case goes on, with a person.", "error" if err else "success")
    return redirect(_case_back(scan_id))


@app.route("/scan/<scan_id>/skopenow", methods=["POST"])
def scan_skopenow(scan_id):
    """L1's reading of the SKOPENOW report for a US person (fincrime/escalation)."""
    _scan(scan_id)
    err, did = [], []

    def apply(r):
        if request.form.get("outcome") == "Cleared" and poa.waiting(r):
            err.append("Accept the customer's proof of address first: the case closes as Approved only with one.")
            return
        try:
            did.append(escalation.record_skopenow(r, request.form.get("outcome", ""), request.form.getlist("compared"),
                                                  request.form.get("reference", ""), request.form.get("note", ""), _actor(), _levels(),
                                                  dates.now_str()))
        except ValueError as exc:
            err.append(str(exc))
    _screen_update(scan_id, apply)
    flash(err[0] if err else "SKOPENOW cleared the match: the case is closed as Approved." if did[0] == "closed"
          else "SKOPENOW was inconclusive: the case is with EDD now.", "error" if err else "success")
    return redirect(_case_back(scan_id))


@app.route("/scan/<scan_id>/edd", methods=["POST"])
def scan_edd(scan_id):
    """The EDD PIC's decision (fincrime/escalation); a PEP's approval is L2's."""
    _scan(scan_id)
    err, did = [], []

    def apply(r):
        if request.form.get("decision") == "approve" and poa.waiting(r):
            err.append("Accept the customer's proof of address first: the case closes as Approved only with one.")
            return
        try:
            did.append(escalation.decide_edd(r, request.form.get("decision", ""), request.form.get("note", ""), _actor(), _levels(),
                                             dates.now_str(), sar=bool(request.form.get("sar"))))
        except ValueError as exc:
            err.append(str(exc))
    rec = _screen_update(scan_id, apply)
    flash(err[0] if err else "Approval recommended: L2 approves a PEP." if did[0] == "recommended"
          else f"EDD decided: the case is closed as {rec['closed']['outcome']}.", "error" if err else "success")
    return redirect(_case_back(scan_id))


def _takes_poa(rec):
    """Does the case take a proof of address now? Not when it is closed, with
    the PIC, waiting on a new photo of the ID, not an ID, or has one accepted."""
    return not (rec.get("status") == "closed" or escalation.open_escalation(rec) or photo_request.waiting(rec)
                or not id_screening.is_id(rec.get("read")) or poa.accepted(rec))


def _receive_poa(scan_id, data, name, actor):
    """The customer's proof of address on a case, sent with the application
    (as the client's system sends it) or later on the case page: read by the
    AI, held by code to the context layer's Proof of address, then accepted,
    asked again, or escalated (fincrime/poa). Returns the flash words and
    whether it was accepted. WorkflowError when the image is unusable."""
    rec = _scan(scan_id)
    jpeg, _info = uploads.prepare(data, "The proof of address")
    reader = (rec.get("model") or {}).get("model")
    got, used, error = poa.read(jpeg, reader if reader in {m["id"] for m in id_scan.models(SCREEN_SETTINGS.get("models"))}
                                else SCREEN_SETTINGS["reader_model"], SCREEN_SETTINGS.get("models"), rec,
                                SCREEN_SETTINGS.get("poa_reader_instructions") or "")
    image = uploads.store("scans", scan_id + "-poa", jpeg)
    at, outcome = dates.now_str(), []

    def apply(r):
        entry = poa.record(r, got, used, error, image, name, actor, at)
        outcome.append(entry["outcome"])
        if entry["outcome"] == "accepted":
            id_screening.finish(r, SCREEN_SETTINGS)
        elif entry["outcome"] in ("fraud", "escalate"):
            escalation.escalate(r, "fraud" if entry["outcome"] == "fraud" else "restricted", poa.reasons(entry), at,
                                cite=entry.get("rules") if entry["outcome"] == "escalate" else None)
    rec = _screen_update(scan_id, apply)
    said = {"accepted": "Proof of address accepted." + (f" The case closed as {rec['closed']['outcome']}." if rec.get("status") == "closed" else ""),
            "resubmit": "Proof of address not accepted: the customer is asked for another (" + "; ".join((rec.get("poa") or {}).get("problems") or []) + ").",
            "escalate": "The ID and the proof of address are both from a restricted country: escalated to the PIC.",
            "fraud": "The proof of address shows signs of editing: escalated to the PIC as a suspected fake.",
            "error": error or "The proof of address was not read."}
    done = outcome[0] if outcome else "error"
    return said.get(done, said["error"]), done == "accepted"


@app.route("/scan/<scan_id>/poa", methods=["POST"])
def scan_poa(scan_id):
    """The customer's proof of address, sent later (the case page stands in
    for the customer; the client's system sends it with the application)."""
    rec = _scan(scan_id)
    back = _case_back(scan_id)
    if not _takes_poa(rec):
        flash("This case takes no proof of address now: it is closed, with the PIC, waiting on a new photo of the ID, "
              "or has one accepted.", "error")
        return redirect(back)
    kind = request.form.get("sample", "")
    if kind:
        data = poa.sample_png(samples.get((rec.get("sample") or {}).get("id", "")), kind)
        name = f"sample-poa-{kind}.png"
        if not data:
            flash("This case has no sample proof of address: upload the customer's.", "error")
            return redirect(back)
    else:
        f = request.files.get("image")
        if not f or not f.filename:
            flash("Choose the customer's proof of address.", "error")
            return redirect(back)
        data, name = f.read(), f.filename
    ok, got = _run_action(_receive_poa, scan_id, data, name, _actor())
    if ok:
        flash(got[0], "success" if got[1] else "error")
    return redirect(back)


@app.route("/scan/<scan_id>/poa/image")
def scan_poa_image(scan_id):
    rec = _scan(scan_id)
    image = (rec.get("poa") or {}).get("image")
    if request.args.get("n"):                       # one sent before (history, newest first)
        try:
            image = ((rec.get("poa") or {}).get("history") or [])[int(request.args["n"])].get("image")
        except (ValueError, IndexError):
            abort(404)
    if not image:
        abort(404)
    try:
        return Response(uploads.load(image), mimetype="image/jpeg")
    except (OSError, ValueError):
        abort(404)


@app.route("/scan/<scan_id>/qc", methods=["POST"])
def scan_qc(scan_id):
    """The QC lead's review of a closed case in the QC sample (fincrime/escalation)."""
    _scan(scan_id)
    err = []

    def apply(r):
        try:
            escalation.qc_review(r, request.form.get("result", ""), request.form.get("category", ""), request.form.get("note", ""),
                                 _actor(), _levels(), dates.now_str())
        except ValueError as exc:
            err.append(str(exc))
    _screen_update(scan_id, apply)
    flash(err[0] if err else "QC review saved.", "error" if err else "success")
    return redirect(request.form.get("next") == "trackers" and url_for("screening_trackers", tab="qc") or _case_back(scan_id))


@app.route("/screening/trackers")
def screening_trackers():
    """The SOP's trackers (FinCrime, Fraud, EDD) and the QC sample, built from
    the cases: nobody types them. ?download=<tracker> gives the CSV."""
    scans = _scans()
    rows = escalation.tracker_rows(scans)
    which = request.args.get("download", "")
    if which in escalation.TRACKER_COLUMNS:
        cols = escalation.TRACKER_COLUMNS[which]
        return _csv_response(f"{which}-tracker.csv", [label for _, label in cols],
                             [[r.get(k, "") for k, _ in cols] for r in rows[which]])
    tab = request.args.get("tab", "fincrime")
    return render_template("screening_trackers.html", rows=rows, columns=escalation.TRACKER_COLUMNS, titles=escalation.TRACKER_TITLES,
                           tab=tab if tab in ("fincrime", "fraud", "edd", "resubmit", "qc") else "fincrime",
                           qc=escalation.qc_sample(scans), qc_errors=escalation.rules()["qc_errors"],
                           qc_by=escalation.rules()["qc_by"], levels=_levels(),
                           rules=escalation.rules(), poa_rules=poa.rules())


def _process_stage(rec):
    """Where the client's process holds an open case, for the lists:
    {label, tone, title} or None."""
    if escalation.open_review(rec):
        return {"label": "Rejected: the PIC reviews", "tone": "rose", "title": "The AI rejected a suspected fake; the escalation PIC reviews it"}
    if rec.get("status") == "closed":
        return None
    esc = escalation.open_escalation(rec)
    if esc:
        return {"label": "Escalated to the PIC", "tone": "rose", "title": escalation.KIND_WORDS.get(esc["kind"], "")}
    if escalation.waiting_skopenow(rec):
        return {"label": "SKOPENOW report", "tone": "amber", "title": "A US person with a possible or true match"}
    edd = escalation.open_edd_step(rec)
    if edd:
        return {"label": "Waiting on L2 approval" if edd["status"] == "approval" else "With EDD", "tone": "amber", "title": edd.get("why", "")}
    if name_request.waiting(rec):
        return {"label": "Waiting on the full name", "tone": "blue",
                "title": "The customer was asked for their full name: shorter than a listed name"}
    if poa.waiting(rec) and not photo_request.waiting(rec):
        if (id_screening.case_summary(rec, SCREEN_SETTINGS) or {}).get("label") == "Needs a person":
            return None                             # a person has work first: the list says so, the proof of address under it
        asked = (rec.get("poa") or {}).get("outcome") == "resubmit"
        return {"label": "Proof of address asked again" if asked else "Waiting on proof of address", "tone": "blue",
                "title": "; ".join((rec.get("poa") or {}).get("problems") or []) if asked else "no case closes without one"}
    return None


app.jinja_env.globals.update(process_stage=_process_stage, sla_of=escalation.sla, poa_samples=poa.SAMPLE_KINDS,
                             poa_waiting=poa.waiting, takes_poa=_takes_poa,
                             fraud_to_pic=lambda: escalation.escalates_fraud(None),
                             fraud_review_after=lambda: escalation.rejects_first(None),
                             # who does each step and the choices on its form: the escalation entry's (fincrime/escalation)
                             process_rules=escalation.rules, skopenow_compare=escalation.skopenow_compare,
                             qc_picked=escalation.qc_picked, my_levels=_levels,
                             can=lambda *levels: bool(_levels() & {x for x in levels if x}),
                             holders=lambda levels: ", ".join(a["name"] for a in ANALYSTS if set(levels) & set(a["roles"])),
                             # the hit-decision rules on a case: the full name to ask for, rejecting as inconclusive, who is paid
                             askable_names=name_request.askable, inconclusive_of=lambda case: hit_rules.inconclusive(case, _levels()),
                             country_name=context_layer.country_name, payout_decides=payout.decides, verified_name_of=payout.verified_name,
                             register_fields=kyb.REGISTER_FIELDS, register_link=kyb.search_link, register_needs=kyb.needs_screenshot)


@app.route("/scan/<scan_id>/photo/takeover", methods=["POST"])
def scan_photo_takeover(scan_id):
    """An analyst takes the case from the request for a new photo: it is
    screened with the photo it has, and stays with a person."""
    _scan(scan_id)
    err, at = [], dates.now_str()

    def apply(r):
        try:
            photo_request.take_over(r, _actor(), at)
        except ValueError as exc:
            err.append(str(exc))
            return
        _screen_now(r, at)
    rec = _screen_update(scan_id, apply)
    if not err:
        _screen_queue(scan_id, why="taken over")
        if (rec.get("idv") or {}).get("status") == "pending":
            _idv_start(scan_id)
    flash(err[0] if err else "You took the case over: the customer's new photo is no longer waited for"
          + (", and the person was screened with this photo." if rec.get("screening") else "; nobody could be screened on this photo."),
          "error" if err else "success")
    return redirect(_photo_back(scan_id))


@app.route("/scan/<scan_id>/fake", methods=["POST"])
def scan_fake(scan_id):
    """An analyst reports the ID as a fake, saying what gave it away: kept on
    the case, and sent to the QC lead as a lesson for the fraud patterns log."""
    rec = _scan(scan_id)
    back = redirect(request.form.get("back") == "application" and url_for("application_case", scan_id=scan_id)
                    or url_for("scan_result", scan_id=scan_id))
    if rec.get("fake_report"):
        flash("This ID is reported as a fake ID already.", "error")
        return back
    with _LESSON_LOCK:
        known = _lessons()
        try:
            lesson = lessons.from_fake(rec, _actor(), dates.now_str(), lessons.next_seq(known), request.form.get("what", ""))
        except ValueError as exc:
            flash(str(exc), "error")
            return back
        _save(lessons.KIND, lesson)
    _screen_update(scan_id, lambda r: r.update(fake_report={"by": _actor(), "at": lesson["at"], "what": lesson["words"],
                                                            "lesson": lesson["id"]}))
    flash(f"Reported as a fake ID. What gave it away went to the QC lead as lesson {lesson['id']} for the fraud patterns log: "
          "once approved, the AI reading every ID is told it.", "success")
    return back


@app.route("/scan/<scan_id>/misread", methods=["POST"])
def scan_misread(scan_id):
    """An analyst reports a field the AI read wrong, with what the document
    prints: kept on the case (its read is not changed), and sent to the QC
    lead as a lesson for the document's entry, which the AI reading that
    document is given once approved."""
    rec = _scan(scan_id)
    back = redirect(url_for("scan_result", scan_id=scan_id))
    f = request.form
    with _LESSON_LOCK:
        known = _lessons()
        try:
            lesson = lessons.from_read(rec, _actor(), dates.now_str(), lessons.next_seq(known), f.get("field", ""), f.get("should", ""),
                                       f.get("why", ""))
        except ValueError as exc:
            flash(str(exc), "error")
            return back
        _save(lessons.KIND, lesson)
    report = {k: lesson[k] for k in ("field", "field_label", "as_read", "should", "at", "by")} | {"lesson": lesson["id"]}
    _screen_update(scan_id, lambda r: r.update(misreads=(r.get("misreads") or []) + [report]))
    flash(f"Sent to the QC lead as lesson {lesson['id']}: once approved into the document's entry, the AI reading that "
          "document is told it.", "success")
    return back


def _free_settings():
    """Settings for a search that costs nothing: a correction never screens on Didit AML (the stand-in instead)."""
    return dict(SCREEN_SETTINGS, screening_source="stand-in") if id_screening.source(SCREEN_SETTINGS) == "didit_aml" else SCREEN_SETTINGS


def _recheck(rec):
    """The checks run again on a corrected read; the rows other steps added (across applications, the proof of
    address) kept."""
    new = id_scan.checks(rec["read"], min_age=SCREEN_SETTINGS["min_age"], rules=SCREEN_SETTINGS.get("check_rules"))
    labels = {c["label"] for c in new}
    rec["checks"] = new + [c for c in rec.get("checks") or [] if c.get("label") not in labels]
    rec["verdict"] = id_scan.verdict(rec)


@app.route("/scan/<scan_id>/data-confirm", methods=["POST"])
def scan_data_confirm(scan_id):
    """Data Confirm (fincrime/data_confirm): the analyst confirms the name, the
    birthday and the nationality the AI read, correcting what it read wrong
    (the checks run again, the person is screened again on the free list,
    never Didit, and each correction goes to the QC lead as a lesson); or
    sends the case back for a new photo, escalates it, or asks the customer
    for information, and records the answer."""
    _scan(scan_id)
    f, actor, at = request.form, _actor(), dates.now_str()
    action = f.get("action", "confirm")
    back = redirect(url_for("scan_result", scan_id=scan_id))
    done = {}

    def change(rec):
        if action == "confirm":
            before = copy.deepcopy(rec)
            values = {k: f.get(k, "") for k, _ in data_confirm.FIELDS}
            confirmed = {k for k, _ in data_confirm.FIELDS if f.get("confirmed_" + k)}
            found = data_confirm.confirm(rec, values, confirmed, f.get("summary", ""), actor, at)
            done.update(found=found, before=before)
            if found:
                _recheck(rec)
                if data_confirm.rescreen(found) and id_screening.is_id(rec.get("read")):
                    _screen_search(rec, _free_settings())
                    done["screened"] = rec["screening"].get("source_label", "")
        elif action == "resubmit":
            data_confirm.resubmit(rec, f.getlist("problems"), f.get("note", ""), actor, at)
        elif action == "escalate":
            done["escalation"] = data_confirm.escalate(rec, f.get("note", ""), actor, at)
        elif action == "rfi":
            data_confirm.rfi(rec, f.get("question", ""), actor, at)
        elif action == "rfi_answer":
            data_confirm.rfi_answer(rec, f.get("answer", ""), actor, at)
        elif action == "rfi_withdraw":
            data_confirm.rfi_withdraw(rec, actor, at)
        else:
            raise ValueError("Unknown action.")

    try:
        _screen_update(scan_id, change)
    except ValueError as exc:
        flash(str(exc), "error")
        return back
    if action == "confirm":
        found, sent = done["found"], []
        with _LESSON_LOCK:                          # each correction is a lesson for the QC lead, as a misread report is
            for c in found:
                lesson = lessons.from_read(done["before"], actor, at, lessons.next_seq(_lessons()), c["field"], c["now"],
                                           f.get("summary", ""))
                _save(lessons.KIND, lesson)
                sent.append(lesson["id"])
        if not found:
            flash("Data confirmed as the AI read it.", "success")
        else:
            words = "; ".join(f"{c['label']}: “{c['ai'] or 'nothing'}” → “{c['now']}”" for c in found)
            flash(f"Data confirmed with {len(found)} correction{'s' if len(found) != 1 else ''} ({words}). The checks ran again"
                  + (f"; the person was screened again on the {done['screened'].split(':')[0].split(' (')[0]} (a correction never "
                     "uses Didit)" if done.get("screened") else "")
                  + f". Sent to the QC lead as lesson{'s' if len(sent) != 1 else ''} {', '.join(sent)}.", "success")
            if done.get("screened"):
                _screen_queue(scan_id, why="data confirm")
    else:
        flash({"resubmit": "Sent back to the customer for a new photo, in the knowledge's words.",
               "escalate": f"Escalated to the escalation PIC ({escalation._levels_words((done.get('escalation') or {}).get('levels'))}).",
               "rfi": "The customer is asked for information: the case waits on the answer.",
               "rfi_answer": "The customer's answer is on the case: it is back with a person.",
               "rfi_withdraw": "The request for information is withdrawn: the case goes on without the answer."}[action], "success")
    return back


# ─── The learning loop: analysts' corrections, to the QC lead (fincrime/lessons) ───
_LESSON_LOCK = threading.Lock()


def _lessons():
    return StateStore.records(lessons.KIND)


def _learn(rec, uids, taught, note):
    """The lessons an analyst's action leaves: each hit of `uids` given another
    outcome than the AI's, and the case closed although the context layer's
    rules flagged its ID. Saved for the QC lead; the flash's words ("" for
    none)."""
    if not rec:
        return ""
    made = []
    with _LESSON_LOCK:
        known = _lessons()
        for uid in uids:
            hit = _hit(rec, uid)
            if hit and not lessons.exists(known, rec["id"], "hit", uid):
                lesson = lessons.from_hit(rec, hit, _actor(), dates.now_str(), lessons.next_seq(known), taught)
                if lesson:
                    _save(lessons.KIND, lesson)
                    known.append(lesson)
                    made.append(lesson)
        closed_by_hand = rec.get("status") == "closed" and not (rec.get("closed") or {}).get("auto")
        if closed_by_hand and not lessons.exists(known, rec["id"], "rule"):
            lesson = lessons.from_rule(rec, _actor(), dates.now_str(), lessons.next_seq(known), note)
            if lesson:
                _save(lessons.KIND, lesson)
                made.append(lesson)
    if not made:
        return ""
    ids = ", ".join(m["id"] for m in made)
    return (f" Your decision differs from what the AI or the context layer said: it went to the QC lead as "
            f"lesson{'s' if len(made) > 1 else ''} {ids} for the context layer.")


@app.route("/scan/<scan_id>/image")
def scan_image(scan_id):
    """The scanned image (a real person's ID: never cached); ?photo=N, a
    photo before it that the customer was asked to replace."""
    rec = _scan(scan_id)
    rel = rec.get("image")
    n = request.args.get("photo", type=int)
    if n:
        rel = next((p.get("image") for p in rec.get("photos") or [] if p.get("n") == n), None)
    if not rel and rec.get("image_removed") and not n:      # removed: its number could not be masked (fincrime/masking)
        return Response(masking.removed_png("Image removed: its full number could not be masked"), mimetype="image/jpeg",
                        headers={"Cache-Control": "no-store, private"})
    try:
        data = uploads.load(rel or "")
    except (OSError, WorkflowError, ValueError):
        abort(404)
    return Response(data, mimetype="image/jpeg", headers={"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff",
                                                          "Content-Disposition": f'inline; filename="{scan_id}.jpg"'})


@app.route("/scan/<scan_id>/data.json")
def scan_json(scan_id):
    """The case for another system: the document, its fields, the checks,
    the World-Check hits with the AI's decision and the analyst's."""
    body = _scan_export(_scan(scan_id))
    return Response(json.dumps(body, indent=2, ensure_ascii=False), mimetype="application/json",
                    headers={"Cache-Control": "no-store, private", "Content-Disposition": f'attachment; filename="{scan_id}.json"'})


def _scan_export(rec):
    """The case as another system reads it (Download JSON, the intake API)."""
    read = rec.get("read") or {}
    sc = rec.get("screening") or {}
    body = {"scan_id": rec["id"], "scanned_at": rec["at"], "verdict": rec["verdict"], "status": rec.get("status", "open"),
            "outcome": id_screening.outcome(rec) if rec.get("status") == "closed" else None,
            "document_type": read.get("document_type", ""), "issuing_country": read.get("issuing_country", ""),
            "fields": read.get("fields", {}), "uncertain": read.get("uncertain", []), "mrz": read.get("mrz", []),
            "checks": rec.get("checks", []), "model": rec.get("model"),
            "screening": sc and {"source": sc.get("source"), "searched": sc.get("searched"), "at": sc.get("at"), "error": sc.get("error"),
                                 "didit_aml": sc.get("aml"),
                                 "hits": [{k: h.get(k) for k in ("uid", "name", "aka", "dob_text", "places", "category", "score",
                                                                  "strength", "dob_result", "country_result", "ai", "resolution")}
                                          for h in sc.get("hits") or []]},
            "closed": rec.get("closed"), "reference": rec.get("reference", ""), "uploaded_by": rec.get("by", ""),
            "auto_verified": bool((rec.get("closed") or {}).get("auto")) and not (rec.get("closed") or {}).get("rejected"),
            "auto_rejected": auto_reject.is_rejected(rec), "rejection": rec.get("rejection"), "qc_sample": bool(rec.get("qc_sample")),
            "seen_in_another_application": across.flagged(rec), "across": rec.get("across"), "across_later": rec.get("across_later"),
            "deliveries": rec.get("deliveries") or [],
            "id_verification": rec.get("idv") and dict(rec["idv"], sandbox=didit.is_sandbox(rec["idv"]),
                                                       approved=id_screening.idv_approved(rec, SCREEN_SETTINGS)[0],
                                                       differs=[{"field": w, "verification": a, "id": b}
                                                                for w, a, b in id_screening.idv_differences(rec, SCREEN_SETTINGS)]),
            "reader_fallback": rec.get("fallback", ""), "aadhaar_check": rec.get("aadhaar"),
            "extracted": (lambda x: x and {"ai": x["ai_json"], "processed": x["json"]})(_extracted(rec)),
            "fake_report": rec.get("fake_report"),
            # a bad photo: the AI's request to the customer (its message is what to show them), the photos before
            "waiting_on_customer": photo_request.waiting(rec), "photo_request": rec.get("photo_request"),
            "photos_before": [{"n": p.get("n"), "at": p.get("at"), "file": p.get("file"), "verdict": p.get("verdict"),
                               "request": p.get("request")} for p in rec.get("photos") or []],
            "photo_handoff": rec.get("photo_handoff"),
            # the customer's full name asked for (its message is what to show them), and the payouts checked
            "waiting_on_full_name": name_request.waiting(rec), "name_request": rec.get("name_request"),
            "payouts": rec.get("payouts") or [], "places": places.case_places(rec),
            # the proof of address (fincrime/poa): what came of it, and the message for the customer when another is asked for
            "waiting_on_proof_of_address": poa.waiting(rec),
            "proof_of_address": rec.get("poa") and {k: rec["poa"].get(k) for k in ("outcome", "problems", "message", "at", "error")},
            "sample": (rec.get("sample") or {}).get("id", "")}
    return body


@app.route("/scan/<scan_id>/delete", methods=["POST"])
def scan_delete(scan_id):
    rec = _scan(scan_id)
    unwatched = ""
    if _watched(rec) and didit.configured(SCREEN_SETTINGS["didit"]):      # a deleted case is not paid for a year
        try:
            unwatched = " Didit was asked to stop watching the person: " + didit.aml_monitoring_off(SCREEN_SETTINGS["didit"], scan_id)[1] + "."
        except didit.DiditError as exc:
            unwatched = f" Didit could not be asked to stop watching the person ({exc}): stop it in Didit's Business Console."
    for rel in {rec.get("image")} | {p.get("image") for p in rec.get("photos") or []}:   # the photos before it too
        try:
            os.remove(os.path.join(uploads.base(), rel))
        except (OSError, TypeError):
            pass
    with _SCREEN_LOCK:
        StateStore.delete("scan", [scan_id])
    _bump_state()
    flash(f"Case {scan_id} and its image deleted.{unwatched}", "success")
    return redirect(url_for("scan_id"))


# ─── The screening SOP and settings ─────────────────────────────────────────────
@app.route("/screening/sop", methods=["GET", "POST"])
def screening_sop():
    """The SOP the AI decides hits by: read it, or (the QC lead) save a new
    version, which sends every open case's unconfirmed hits to the AI again."""
    stored = _sop_stored()
    if request.method == "POST":
        if "QC" not in _levels():
            flash("Only the QC lead saves a new SOP version.", "error")
            return redirect(url_for("screening_sop"))
        try:
            rec = id_screening.sop_new(stored, request.form.get("text", ""), request.form.get("note", ""), _actor())
        except ValueError as exc:
            flash(str(exc), "error")
            return redirect(url_for("screening_sop"))
        _save(id_screening.SOP_KIND, rec)
        sent = sum(_screen_queue(s["id"], why=f"SOP {rec['version']}") for s in _scans() if id_screening.open_hits(s))
        flash(f"SOP {rec['version']} saved and in force. "
              + (f"{sent} unconfirmed hit(s) on open cases sent to the AI again under it." if sent else "No open case has an unconfirmed hit."),
              "success")
        return redirect(url_for("screening_sop"))
    versions = id_screening.sop_versions(stored)
    words = _workflow_words()
    return render_template("screening_sop.html", current=versions[-1], versions=list(reversed(versions)),
                           can_edit="QC" in _levels(), rules=sop_parts.data_rules(SCREEN_SETTINGS, words["didit_on"]),
                           steps=sop_parts.process(SCREEN_SETTINGS, **words), severity_label=dict(id_scan.SEVERITIES),
                           client=client_docs.load())


# ─── The context layer ───────────────────────────────────────────────────────────
def _context_load():
    return context_layer.load(StateStore.records(context_layer.KIND))


app.jinja_env.globals["context_titles"] = context_layer.titles       # a case's matched entries, by title
app.jinja_env.filters["merge_same"] = context_layer.merge_same      # "What the AI knew": entries that did the same thing, one card
app.jinja_env.globals["workflow_shown"] = lambda: WORKFLOW_SHOWN     # off: the workflow screens open Try it
app.jinja_env.globals.update(dc_why=data_confirm.can_confirm, dc_fields=data_confirm.FIELDS,   # Data Confirm on the case page
                             dc_problems=data_confirm.RESUBMIT_PROBLEMS, dc_rfi_waiting=data_confirm.rfi_waiting)


def _extracted(rec):
    """The case's post-processed JSON: as kept on the day it was read, or
    (a case read before post-processing was added) worked out now."""
    return rec.get("extracted") or postprocess.process(rec.get("read"))


app.jinja_env.globals["extracted_of"] = _extracted
# the demo's stand-in for the customer: what a sample case's retake is ("" for an upload)
app.jinja_env.globals["retake_words"] = lambda rec: samples.retake_words((rec.get("sample") or {}).get("id", ""))
app.jinja_env.filters["pretty_json"] = lambda v: json.dumps(v, indent=2, ensure_ascii=False)


def _case_links(text):
    """The text, escaped, with each case number in it a link to that case (a case that names another: fincrime/across)."""
    return Markup(re.sub(r"\bSCAN-[0-9]{14}-[0-9A-F]{6}(?:-[0-9A-F]{4})?\b",
                         lambda m: f'<a href="{url_for("scan_result", scan_id=m.group(0))}">{m.group(0)}</a>', str(escape(text or ""))))


app.jinja_env.filters["case_links"] = _case_links


def _context_used(entry_id=None):
    """How many cases were read or decided under the context layer; with
    `entry_id`, how many matched that entry."""
    n = 0
    for s in _scans():
        stamps = [(s.get("read") or {}).get("context") or {}]
        stamps += [(h.get("ai") or {}).get("context") or {} for h in (s.get("screening") or {}).get("hits") or []]
        if any(st.get("version") and (entry_id is None or entry_id in st.get("entries", [])) for st in stamps):
            n += 1
    return n


def _context_save(entry_id, is_new):
    """A new version of an entry (a new entry when `is_new`) from the form,
    by the QC lead; the record, or None with the reason flashed."""
    if "QC" not in _levels():
        flash("Only the QC lead changes the context layer: sign in as the QC lead to edit.", "error")
        return None
    try:
        rec = context_layer.new_version(entry_id, request.form.get("text", ""), request.form.get("note", ""), _actor(),
                                        dates.now_str(), is_new=is_new)
    except ValueError as exc:
        flash(str(exc), "error")
        return None
    _save(context_layer.KIND, rec)
    _context_load()
    flash(f"{'Added' if is_new else 'Saved'}: {context_layer.get(rec['entry'])['title']}, version {rec['n']}. The context layer is now "
          f"{context_layer.version()}: it applies from the next ID read and the next hit the AI decides; cases already read keep "
          "the version they were read under.", "success")
    return rec


def _context_page_args(**extra):
    return dict(version=context_layer.version(), kinds=context_layer.KINDS, kind_names=dict(context_layer.KINDS),
                uses=dict(context_layer.USES), can_edit="QC" in _levels(),
                doc_types=[d for d in id_scan.DOC_TYPES if d != "Not an identity document"], **extra)


@app.route("/context")
def context_page():
    """What the AI knows: the entries by kind, the countries and documents
    they cover, and the latest changes."""
    waiting, decided = lessons.ordered(_lessons())
    return render_template("context.html", **_context_page_args(
        entries=context_layer.entries(), coverage=context_layer.coverage(), saves=context_layer.saves()[:12],
        ontology=context_layer.ontology(),
        impact=context_layer.impact(_scans(), _businesses()), docs_rejecting=sum(1 for e in context_layer.entries("document") if e.get("rejects_on")),
        reader_words=len(context_layer.reader_block().split()), used=_context_used(),
        with_rules=sum(1 for e in context_layer.entries("document") if "checks" in e["used_by"]),
        waiting=waiting, decided=decided[:10], approved=sum(1 for r in decided if r["status"] == "approved"),
        lesson_sources=lessons.SOURCES, sections={e["id"]: lessons.section_for(e) for e in context_layer.entries()}))


@app.route("/context/learning")
def context_learning():
    """How it learns: the lessons waiting for the QC lead and those decided,
    and the latest versions of the context layer."""
    waiting, decided = lessons.ordered(_lessons())
    return render_template("context_learning.html", **_context_page_args(
        entries=context_layer.entries(), saves=context_layer.saves()[:12], waiting=waiting, decided=decided[:10],
        lesson_sources=lessons.SOURCES, sections={e["id"]: lessons.section_for(e) for e in context_layer.entries()}))


API_EXAMPLE = {"document_type": "Passport", "issuing_country": "United Kingdom",
               "fields": {"full_name": "OLIVER JAMES PEMBERTON", "date_of_birth": "1979-08-23", "document_number": "548213097",
                          "date_of_issue": "2014-02-01", "date_of_expiry": "2024-01-31"}}


@app.route("/context/api", methods=["GET", "POST"])
def context_api_page():
    """The Context API: how any workflow or AI agent asks the knowledge, and
    a box to ask it here."""
    asked, answer, error = json.dumps(API_EXAMPLE, indent=2), None, ""
    if request.method == "POST":
        asked = request.form.get("body", "")[:20000]
        try:
            answer = context_api.resolve(json.loads(asked), SCREEN_SETTINGS)
        except (ValueError, TypeError, AttributeError) as exc:
            error = str(exc) if not isinstance(exc, json.JSONDecodeError) else f"Not JSON: {exc}"
    return render_template("context_api.html", **_context_page_args(
        asked=asked, answer=answer, error=error, api_base=request.url_root.rstrip("/") + "/api/v1",
        has_key=bool(SCREEN_SETTINGS.get("intake_keys")), n_entries=len(context_layer.entries())))


def _api_context_key():
    return _intake_key() or None


@app.route("/api/v1/context")
def api_context():
    """The context layer in force: each entry and what it feeds."""
    if not _api_context_key():
        return _api_error(401, "A valid API key is required: the X-API-Key header, or Authorization: Bearer.")
    return jsonify(context_api.layer())


@app.route("/api/v1/context/entries/<entry_id>")
def api_context_entry(entry_id):
    if not _api_context_key():
        return _api_error(401, "A valid API key is required: the X-API-Key header, or Authorization: Bearer.")
    found = context_api.entry(entry_id)
    return jsonify(found) if found else _api_error(404, f"There is no entry {entry_id}.")


@app.route("/api/v1/context/resolve", methods=["POST"])
def api_context_resolve():
    """For an ID (or a company document) as the caller read it: what the
    knowledge says, with the entries and the version. No model is called."""
    if not _api_context_key():
        return _api_error(401, "A valid API key is required: the X-API-Key header, or Authorization: Bearer.")
    try:
        return jsonify(context_api.resolve(request.get_json(silent=True) or {}, SCREEN_SETTINGS))
    except ValueError as exc:
        return _api_error(400, str(exc))


@app.route("/api/v1/context/lessons", methods=["POST"])
def api_context_lessons():
    """A correction from the client's own workflow: a lesson for the QC lead."""
    key = _api_context_key()
    if not key:
        return _api_error(401, "A valid API key is required: the X-API-Key header, or Authorization: Bearer.")
    with _LESSON_LOCK:
        try:
            lesson = context_api.lesson_record(request.get_json(silent=True) or {}, f"api:{key.get('name', 'client')}", dates.now_str(),
                                               lessons.next_seq(_lessons()))
        except ValueError as exc:
            return _api_error(400, str(exc))
        _save(lessons.KIND, lesson)
    return jsonify({"lesson": lesson["id"], "status": "waiting for the QC lead", "entry": lesson["entry"]}), 201


@app.route("/context/lessons/<lesson_id>", methods=["POST"])
def context_lesson(lesson_id):
    """The QC lead approves a lesson into an entry (a new version), or dismisses it."""
    back = redirect(url_for("context_learning"))
    if "QC" not in _levels():
        flash("Only the QC lead approves or dismisses a lesson: sign in as the QC lead.", "error")
        return back
    with _LESSON_LOCK:
        lesson = next((r for r in _lessons() if r.get("id") == lesson_id), None) or abort(404)
        at = dates.now_str()
        try:
            if request.form.get("action") == "dismiss":
                done = lessons.dismiss(lesson, request.form.get("note", ""), _actor(), at)
                version = None
            else:
                version, done = lessons.approve(lesson, request.form.get("entry", ""), request.form.get("text", ""), _actor(), at)
        except ValueError as exc:
            flash(f"Lesson {lesson_id}: {exc}", "error")
            return back
        if version:
            _save(context_layer.KIND, version)
            _context_load()
            done["review"]["version"] = context_layer.version()
        _save(lessons.KIND, done)
    if version:
        flash(f"Lesson {lesson_id} approved: added to {context_layer.get(version['entry'])['title']}, version {version['n']}. "
              f"The context layer is now {context_layer.version()}: the AI gets the lesson from the next ID read and the next "
              "hit it decides.", "success")
    else:
        flash(f"Lesson {lesson_id} dismissed.", "success")
    return back


@app.route("/context/new", methods=["GET", "POST"])
def context_new():
    """A new entry (a country's document, a fraud pattern), by the QC lead."""
    kind = request.values.get("kind", "document")
    kind = kind if kind in dict(context_layer.KINDS) else "document"
    if request.method == "POST":
        rec = _context_save(request.form.get("entry_id", ""), True)
        if rec:
            return redirect(url_for("context_entry", entry_id=rec["entry"]))
    return render_template("context_entry.html", **_context_page_args(
        entry=None, kind=kind, entry_id=request.form.get("entry_id", ""), note=request.form.get("note", ""),
        text=request.form.get("text") or context_layer.template(kind)))


@app.route("/context/<entry_id>", methods=["GET", "POST"])
def context_entry(entry_id):
    """One entry: the knowledge as it reads, its rules, its versions, and
    (the QC lead) a new version."""
    entry = context_layer.get(entry_id)
    if not entry:
        abort(404)
    if request.method == "POST" and _context_save(entry_id, False):
        return redirect(url_for("context_entry", entry_id=entry_id))
    return render_template("context_entry.html", **_context_page_args(
        entry=entry, kind=entry["kind"], entry_id=entry_id, body=context_layer.to_html(entry["body"]),
        history=context_layer.history(entry_id), text=request.form.get("text") or entry["text"], note=request.form.get("note", ""),
        used=_context_used(entry_id), countries=[(c, context_layer.country_name(c)) for c in entry["countries"]]))


@app.route("/context.md")
def context_export():
    """The whole context layer as one markdown file."""
    return Response(context_layer.export(), mimetype="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'inline; filename="context-{context_layer.version()}.md"'})


def _masked(value):
    return ("•" * 8 + value[-4:]) if value and len(value) > 4 else ("•" * len(value or ""))


@app.route("/screening/settings", methods=["GET", "POST"])
def screening_settings():
    """The models, the search, the World-Check One account (QC lead edits)."""
    s = SCREEN_SETTINGS
    if request.method == "POST":
        if "QC" not in _levels():
            flash("Only the QC lead changes the settings.", "error")
            return redirect(url_for("screening_settings"))
        f = request.form
        if f.get("models_form"):                    # the models card was on the page: the catalogue first, the choices below from it
            err = _models_update(s, f)
            if err:
                flash(err, "error")
                return redirect(url_for("screening_settings"))
        reader_ids = {m["id"] for m in _readers()}
        decision_ids = {m["id"] for m in id_screening.decision_models(s)}
        try:
            examples = int(f.get("examples", s["examples"]))
            threshold = int(f.get("name_threshold", s["name_threshold"]))
            max_hits = int(f.get("max_hits", s["max_hits"]))
        except ValueError:
            flash("Examples, name score and hits are whole numbers.", "error")
            return redirect(url_for("screening_settings"))
        if not (0 <= examples <= 12 and 50 <= threshold <= 100 and 1 <= max_hits <= 20):
            flash("Examples 0-12, name score 50-100, hits 1-20.", "error")
            return redirect(url_for("screening_settings"))
        if f.get("checks_form") or f.get("team_form") or f.get("rules_form"):  # the checks and lists, team, rules cards
            err = ((f.get("checks_form") and _checks_update(s, f)) or (f.get("team_form") and _team_update(s, f))
                   or (f.get("rules_form") and _rules_update(s, f)))
            if err:
                flash(err, "error")
                return redirect(url_for("screening_settings"))
        if f.get("auto_form"):                      # the auto-verify card was on the page: unticked boxes are off
            try:
                confidence, qc_pct = int(f.get("auto_min_confidence") or s["auto_min_confidence"]), int(f.get("auto_qc_pct", 0))
            except ValueError:
                flash("The AI's confidence and the QC sample are whole numbers.", "error")
                return redirect(url_for("screening_settings"))
            if not (50 <= confidence <= 100 and 0 <= qc_pct <= 100):
                flash("Confidence 50-100, QC sample 0-100%.", "error")
                return redirect(url_for("screening_settings"))
            if decision_rules.closing_entry():          # the closing rules are the context entry's: the form does not hold them
                confidence = s["auto_min_confidence"]
                f = f.copy()
                for key in ("auto_no_hit", "auto_dob_differs"):
                    f[key] = "1" if s.get(key) else ""
                f["auto_person_lists"] = s.get("auto_person_lists", "")
            s.update(auto_needs_idv=bool(f.get("auto_needs_idv")),
                     idv_must_agree=[w for w, key in id_screening.IDV_FIELDS if f.get("idv_agree_" + key)])
            s.update(auto_verify=bool(f.get("auto_verify")), auto_no_hit=bool(f.get("auto_no_hit")),
                     auto_dob_differs=bool(f.get("auto_dob_differs")), auto_min_confidence=confidence, auto_qc_pct=qc_pct,
                     auto_person_lists=", ".join(x.strip() for x in f.get("auto_person_lists", "").split(",") if x.strip()))
        if f.get("photo_form"):                     # the new-photo card was on the page: an unticked box is off
            lo, hi = photo_request.MAX_RANGE
            try:
                most = int(f.get("photo_request_max", s.get("photo_request_max", lo)))
            except ValueError:
                most = -1
            if not lo <= most <= hi:
                flash(f"Bad photos before a person looks: {lo} to {hi}.", "error")
                return redirect(url_for("screening_settings"))
            s.update(photo_request=bool(f.get("photo_request")), photo_request_max=most)
        if f.get("reject_form"):                    # the reject card was on the page: unticked boxes are off
            s.update(auto_reject=bool(f.get("auto_reject")), auto_reject_didit=bool(f.get("auto_reject_didit")),
                     auto_reject_on=[k for k in auto_reject.REJECTABLE if f.get("reject_" + k)])
        s.update(reader_model=f.get("reader_model") if f.get("reader_model") in reader_ids else s["reader_model"],
                 decision_model=f.get("decision_model") if f.get("decision_model") in decision_ids else s["decision_model"],
                 examples=examples, name_threshold=threshold, max_hits=max_hits)
        if s["reader_model"] not in reader_ids:     # a model taken off the catalogue: its first reader instead
            s["reader_model"] = id_scan.models(s["models"])[0]["id"]
        if s["decision_model"] not in decision_ids:
            s["decision_model"] = id_screening.decision_models(s)[0]["id"]
        wc = s["world_check"]
        for key in ("api_key", "group_id", "host", "base_path", "screen_path", "groups_path", "profile_path"):
            if key in f:
                wc[key] = f.get(key, "").strip() or (world_check.DEFAULTS[key] if key not in ("api_key", "group_id") else "")
        if f.get("api_secret", "").strip():         # blank keeps the stored secret
            wc["api_secret"] = f["api_secret"].strip()
        if f.get("forget_secret"):
            wc["api_secret"] = ""
        if f.get("screening_source") in id_screening.SOURCES:
            s["screening_source"] = f["screening_source"]
        if f.get("services_form"):                  # the Azure and Didit cards were on the page
            err = _services_update(s, f)
            if err:
                flash(err, "error")
                return redirect(url_for("screening_settings"))
        _save("settings", s)
        _apply_settings()
        flash("Settings saved. World-Check: " + id_screening.source_label(s) + ".", "success")
        if not _analyst():                          # the QC lead took themselves off the team
            session.clear()
            return redirect(url_for("login"))
        return redirect(url_for("screening_settings"))
    return render_template("screening_settings.html", reset_counts=(len(_scans()), len(_businesses())) if DEMO_MODE and CASE_BOOK == "screening" else None,
                           s=s, wc=s["world_check"], secret_shown=_masked(s["world_check"]["api_secret"]),
                           wh=s["webhook"], wh_secret_shown=_masked(s["webhook"].get("secret", "")), wh_live=outbound.configured(s["webhook"]),
                           wh_test_url=url_for("api_webhook_test", _external=True), deliveries=_recent_deliveries(), inbox=_inbox()[:5],
                           wh_header=outbound.HEADER,
                           az=s["azure"], az_key_shown=_masked(s["azure"]["api_key"]), az_live=azure_docintel.configured(s["azure"]),
                           dd=s["didit"], dd_key_shown=_masked(s["didit"]["api_key"]), dd_live=didit.configured(s["didit"]),
                           intake_keys=s.get("intake_keys") or [], new_key=session.pop("new_intake_key", None),
                           api_base=request.url_root.rstrip("/") + "/api/v1",
                           readers=_readers(), deciders=id_screening.decision_models(s), live=world_check.configured(s["world_check"]),
                           sources=id_screening.SOURCES, screen_source=id_screening.source(s), aml_scenarios=didit.AML_SCENARIOS,
                           source_ready={"stand-in": True, "world_check": world_check.configured(s["world_check"]),
                                         "didit_aml": didit.configured(s["didit"])},
                           providers=MODEL_PROVIDERS, reader_instructions=s.get("reader_instructions") or id_scan.SYSTEM,
                           kyb_reader_instructions=s.get("kyb_reader_instructions") or kyb.SYSTEM,
                           poa_reader_instructions=s.get("poa_reader_instructions") or poa.SYSTEM,
                           team=s.get("team") or [{"name": a["name"], "email": a["email"], "roles": a["roles"]} for a in ANALYSTS],
                           team_roles=TEAM_ROLES,
                           check_rules=id_scan.RULES, severities=id_scan.SEVERITIES, severity_label=dict(id_scan.SEVERITIES), always_on=id_scan.ALWAYS_ON,
                           rejectable=auto_reject.REJECTABLE, reject_image=auto_reject.IMAGE, rule_label=auto_reject.RULE_LABEL,
                           reject_entries=auto_reject.by_entry(), closing=decision_rules.closing_entry(),
                           closing_words=decision_rules.closing_words(decision_rules.closing_entry()),
                           ai_answers=decision_model.OUTCOMES, default_suggestion=id_screening.SUGGESTION,
                           resolutions=id_screening.RESOLUTIONS, idv_fields=id_screening.IDV_FIELDS,
                           source=id_screening.source_label(s), can_edit="QC" in _levels(), model_ready=id_scan.model_ready(),
                           qc_names=_analysts_with(["QC"], _tenant()), watchlist_size=len(watchlist.profiles()))


@app.route("/screening/settings/webhook", methods=["POST"])
def screening_webhook():
    """Send decisions out: the address and secret (QC lead), this console's
    test receiver, or a test event now."""
    back = redirect(url_for("screening_settings") + "#settings-webhook")
    if "QC" not in _levels():
        flash("Only the QC lead changes the settings.", "error")
        return back
    s, f = SCREEN_SETTINGS, request.form
    wh = s["webhook"]
    action = f.get("action", "save")
    if action == "receiver":                        # the demo's round trip: this console receives its own decisions
        wh.update(url=url_for("api_webhook_test", _external=True), on=True, secret=wh.get("secret") or secrets.token_urlsafe(24))
        flash("Decisions now go to this console's test receiver, signed with a new secret kept on Settings.", "success")
    elif action == "test":
        if not (wh.get("url") and wh.get("secret")):
            flash("Save the address and the secret first.", "error")
            return back
        status, error = outbound.send(wh["url"], outbound.body_of(outbound.test_message(dates.now_str())), wh["secret"])
        flash(f"Test event delivered to {outbound.host(wh['url'])} ({status})." if outbound.ok(status)
              else f"Test event not delivered to {outbound.host(wh['url'])}: {error or status}.", "success" if outbound.ok(status) else "error")
        return back
    else:
        url = f.get("url", "").strip()
        if url and not url.lower().startswith(("https://", "http://")):
            flash("The address starts with https:// (or http:// for a test).", "error")
            return back
        wh.update(on=bool(f.get("on")) and bool(url), url=url)
        if f.get("secret", "").strip():             # blank keeps the stored secret
            wh["secret"] = f["secret"].strip()
        if f.get("forget_secret"):
            wh["secret"] = ""
        if wh["on"] and not wh.get("secret"):
            wh["on"] = False
            flash("Saved, but off: a decision is only sent signed, so give it a secret.", "error")
            _save("settings", s)
            return back
        flash("Saved: decisions " + (f"go to {outbound.host(url)}." if wh["on"] else "are not sent."), "success")
    _save("settings", s)
    _apply_settings()
    return back


@app.route("/api/v1/webhook-test", methods=["POST"])
def api_webhook_test():
    """This console's test receiver: what a client's system would do with a
    decision. It checks the signature with the secret on Settings and keeps
    the last 20 events (StateStore kind "inbox") for the Settings page."""
    body = request.get_data() or b""
    good = outbound.verify(body, (SCREEN_SETTINGS.get("webhook") or {}).get("secret", ""), request.headers.get(outbound.HEADER))
    if not good:
        return jsonify(error="The signature does not match: not from this console, or changed on the way."), 401
    try:
        event = json.loads(body)
    except ValueError:
        return jsonify(error="Not JSON."), 400
    subject = event.get("case") or event.get("business") or {}
    StateStore.save("inbox", {"id": event.get("id") or secrets.token_hex(6), "at": dates.now_str(), "event": event.get("event", ""),
                              "record": subject.get("id", ""), "outcome": subject.get("outcome", ""), "verified": True,
                              "decided_under": [x.get("title") for x in subject.get("decided_under") or []][:6]})
    old = _inbox()[20:]
    if old:
        StateStore.delete("inbox", [r["id"] for r in old])
    return jsonify(received=True, id=event.get("id"))


MODEL_PROVIDERS = {"anthropic": "Anthropic (Claude)", "openai": "OpenAI (GPT)", "gemini": "Google (Gemini)"}   # the gateway's routes


def _models_update(s, f):
    """The model catalogue, the retries, the workers and the reader's
    instructions from the form ("" when saved, else what is wrong)."""
    out = []
    for i in range(int(f.get("m_rows") or 0) + 1):          # the catalogue's rows, and the blank one for a new model
        mid = f.get(f"m_id_{i}", "").strip()[:80]
        if not mid or f.get(f"m_remove_{i}"):
            continue
        if any(m["id"] == mid for m in out):
            return f"{mid} is in the list twice."
        if f.get(f"m_provider_{i}") not in MODEL_PROVIDERS:
            return f"{mid}: choose its provider."
        try:
            price = [float(f.get(f"m_in_{i}") or 0), float(f.get(f"m_out_{i}") or 0)]
        except ValueError:
            return f"{mid}: the prices are numbers."
        if min(price) < 0:
            return f"{mid}: the prices are 0 or more."
        out.append({"id": mid, "label": f.get(f"m_label_{i}", "").strip()[:80] or mid, "provider": f[f"m_provider_{i}"],
                    "price": price, "reads": bool(f.get(f"m_reads_{i}")), "decides": bool(f.get(f"m_decides_{i}")),
                    "no_thinking": not f.get(f"m_thinking_{i}")})
    if not any(m["reads"] for m in out) or not any(m["decides"] for m in out):
        return "Keep at least one model that reads the ID and one that decides hits."
    try:
        retries, wait, workers = (int(f.get("llm_retries", s["llm_retries"])), int(f.get("llm_retry_wait", s["llm_retry_wait"])),
                                  int(f.get("screen_workers", s["screen_workers"])))
    except ValueError:
        return "The tries, the wait and the workers are whole numbers."
    if not (0 <= retries <= 6 and 1 <= wait <= 120 and 1 <= workers <= 8):
        return "Tries 0-6, the first wait 1-120 seconds, workers 1-8."
    text = f.get("reader_instructions", "").replace("\r\n", "\n").strip()
    if text and len(text) < 100:
        return "The reader's instructions are too short to read an ID from: keep the whole text (empty: the default)."
    kyb_text = f.get("kyb_reader_instructions", s.get("kyb_reader_instructions") or kyb.SYSTEM).replace("\r\n", "\n").strip()
    if kyb_text and len(kyb_text) < 100:
        return "The company reader's instructions are too short to read a register extract from: keep the whole text (empty: the default)."
    poa_text = f.get("poa_reader_instructions", s.get("poa_reader_instructions") or poa.SYSTEM).replace("\r\n", "\n").strip()
    if poa_text and len(poa_text) < 100:
        return "The proof-of-address reader's instructions are too short to read a bill from: keep the whole text (empty: the default)."
    s.update(models=out, llm_retries=retries, llm_retry_wait=wait, screen_workers=workers,
             reader_instructions="" if text == id_scan.SYSTEM.strip() else text,
             kyb_reader_instructions="" if kyb_text == kyb.SYSTEM.strip() else kyb_text,
             poa_reader_instructions="" if poa_text == poa.SYSTEM.strip() else poa_text)
    return ""


TEAM_ROLES = {"L1": "analyst", "L2": "senior analyst", "EDD": "enhanced due diligence", "QC": "QC lead: Settings and the SOP"}


def _team_update(s, f):
    """The team and the sign-in password from the form ("" when saved, else what is wrong)."""
    team = []
    for i in range(int(f.get("t_rows") or 0) + 1):          # the team's rows, and the blank one for a new person
        name, email = f.get(f"t_name_{i}", "").strip()[:80], f.get(f"t_email_{i}", "").strip().lower()[:120]
        if not (name or email) or f.get(f"t_remove_{i}"):
            continue
        if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return f"{name or email}: give a name and an email address."
        roles = [r for r in TEAM_ROLES if f.get(f"t_role_{r}_{i}")]
        if not roles:
            return f"{name}: tick at least one role."
        if any(p["email"].split("@")[0] == email.split("@")[0] for p in team):
            return f"Two people would sign in as {email.split('@')[0]}: give one of them another email address."
        team.append({"name": name, "email": email, "roles": roles})
    if not any("QC" in p["roles"] for p in team):
        return "Keep at least one QC lead: only a QC lead changes the settings."
    password = f.get("new_password", "")
    if password and len(password) < 4:
        return "The password is at least 4 characters."
    s["team"] = team
    if password:
        s.update(password_hash=generate_password_hash(password), password_changed_at=dates.now_str(), password_changed_by=_actor())
    elif f.get("demo_password"):
        s.update(password_hash="", password_changed_at="", password_changed_by="")
    return ""


def _rules_update(s, f):
    """What each ID check finding does and what each AI answer suggests, from the form ("" when saved, else what is wrong)."""
    rules = {k: f.get(f"rule_{k}", s["check_rules"].get(k, default)) for k, _, default in id_scan.RULES}
    if any(v not in dict(id_scan.SEVERITIES) for v in rules.values()):
        return "Each ID check finding fails the check, sends the case to an analyst, is a note only, or is switched off."
    if any(rules[k] == id_scan.OFF for k in id_scan.ALWAYS_ON):
        return ("The identity-document check and the name, date of birth and number check cannot be switched off: "
                "without them nobody can be screened.")
    suggest = {k: f.get(f"suggest_{k}", s["ai_suggestion"].get(k)) for k in id_screening.SUGGESTION}
    if any(v not in id_screening.RESOLUTIONS for v in suggest.values()):
        return "Each AI answer suggests a true match, a possible match or a false positive."
    s.update(check_rules=rules, ai_suggestion=suggest)
    return ""


def _lines(text):
    """The non-empty lines of a text box, each once, in order."""
    out = []
    for x in (text or "").splitlines():
        x = x.strip()[:80]
        if x and x not in out:
            out.append(x)
    return out


def _checks_update(s, f):
    """The age limit, the match strengths and the outcome lists from the form ("" when saved, else what is wrong)."""
    try:
        min_age = int(f.get("min_age", s["min_age"]))
        bands = {b: int(f.get(f"band_{b.lower()}", s["strength_bands"][b])) for b in watchlist.BANDS}
        same_name = int(f.get("same_name_min", s.get("same_name_min", photo_request.SAME_NAME_MIN)))
    except ValueError:
        return "The age, the match strengths and the name likeness are whole numbers."
    if not 0 <= min_age <= 100:
        return "The age limit is 0-100 (0: none)."
    if not 50 <= same_name <= 100:
        return "Two spellings of a name are the same person from 50 to 100%."
    if not 0 < bands["Medium"] < bands["Strong"] < bands["Exact"] <= 100:
        return "The match strengths rise: Medium under Strong under Exact, at most 100."
    reasons, risks = _lines(f.get("alert_reasons", "")), _lines(f.get("risk_levels", ""))
    if not reasons or not risks:
        return "Keep at least one reason and one risk level."
    s.update(min_age=min_age, strength_bands=bands, same_name_min=same_name, alert_reasons=reasons[:40], risk_levels=risks[:10])
    return ""


def _services_update(s, f):
    """Azure's and Didit's settings from the form ("" when saved, else what is wrong)."""
    az, dd = s["azure"], s["didit"]
    try:
        floor, page_price, call_price = (float(f.get("az_min_confidence", az["min_confidence"])),
                                         float(f.get("az_price_per_page", az["price_per_page"]) or 0),
                                         float(f.get("dd_price_per_call", dd["price_per_call"]) or 0))
        aml_price = float(f.get("dd_aml_price", dd["aml_price"]) or 0)
        watch_price = float(f.get("dd_aml_monitoring_price", dd["aml_monitoring_price"]) or 0)
        aadhaar_price = float(f.get("dd_aadhaar_price", dd["aadhaar_price"]) or 0)
    except ValueError:
        return "The confidence floor and the prices are numbers."
    if not (0 <= floor <= 1 and page_price >= 0 and call_price >= 0 and aml_price >= 0 and watch_price >= 0 and aadhaar_price >= 0):
        return "The confidence floor is 0-1; prices are 0 or more."
    scenario = f.get("dd_aml_sandbox_scenario", dd["aml_sandbox_scenario"])
    if scenario not in didit.AML_SCENARIOS:
        return "Choose one of Didit's sandbox scenarios, or none for a live key."
    dd.update(aml_path=f.get("dd_aml_path", "").strip() or didit.DEFAULTS["aml_path"], aml_price=aml_price,
              aml_adverse_media=bool(f.get("dd_aml_adverse_media")), aml_sandbox_scenario=scenario,
              aml_monitoring=bool(f.get("dd_aml_monitoring")), aml_monitoring_price=watch_price,
              dbv_path=f.get("dd_dbv_path", "").strip() or didit.DEFAULTS["dbv_path"], aadhaar_price=aadhaar_price)
    az.update(endpoint=f.get("az_endpoint", "").strip(), api_version=f.get("az_api_version", "").strip() or azure_docintel.DEFAULTS["api_version"],
              model_id=f.get("az_model_id", "").strip() or azure_docintel.DEFAULTS["model_id"], min_confidence=floor, price_per_page=page_price)
    dd.update(base_url=f.get("dd_base_url", "").strip() or didit.DEFAULTS["base_url"], path=f.get("dd_path", "").strip() or didit.DEFAULTS["path"],
              auto=bool(f.get("dd_auto")), document_liveness=bool(f.get("dd_liveness")), price_per_call=call_price)
    for cfg, field, forget in ((az, "az_api_key", "az_forget"), (dd, "dd_api_key", "dd_forget")):
        if f.get(field, "").strip():                # blank keeps the stored key
            cfg["api_key"] = f[field].strip()
        if f.get(forget):
            cfg["api_key"] = ""
    if s["reader_model"] == AZURE_READER["id"] and not azure_docintel.configured(az):
        s["reader_model"] = id_scan.models(s["models"])[0]["id"]
    return ""


@app.route("/screening/settings/didit-aml-test", methods=["POST"])
def screening_didit_aml_test():
    """Is Didit's AML screening ready with the saved key? (Free: nobody is screened.)"""
    cfg = SCREEN_SETTINGS["didit"]
    if not didit.configured(cfg):
        flash("Enter and save the Didit API key first.", "error")
        return redirect(url_for("screening_settings") + "#settings-didit")
    try:
        flash(didit.aml_test(cfg), "success")
    except didit.DiditError as exc:
        flash(f"Didit AML screening is not ready: {exc}", "error")
    return redirect(url_for("screening_settings") + "#settings-didit")


@app.route("/screening/settings/azure-test", methods=["POST"])
def screening_azure_test():
    """List the Azure resource's models with the saved endpoint and key."""
    cfg = SCREEN_SETTINGS["azure"]
    if not azure_docintel.configured(cfg):
        flash("Enter and save the Azure endpoint and key first.", "error")
        return redirect(url_for("screening_settings") + "#settings-azure")
    try:
        found = azure_docintel.models(cfg)
    except azure_docintel.AzureError as exc:
        flash(f"Connection failed: {exc}", "error")
        return redirect(url_for("screening_settings") + "#settings-azure")
    has = cfg["model_id"] in found
    flash(f"Connected to Azure AI Document Intelligence: {len(found)} models"
          + ("." if has else f"; {cfg['model_id']} is not among them: check the model on Settings."), "success" if has else "error")
    return redirect(url_for("screening_settings") + "#settings-azure")


@app.route("/screening/settings/intake-keys", methods=["POST"])
def intake_key_new():
    """A new intake API key, shown once (the QC lead)."""
    if "QC" not in _levels():
        flash("Only the QC lead creates API keys.", "error")
        return redirect(url_for("screening_settings") + "#settings-intake")
    name = (request.form.get("name") or "").strip()[:60] or "Client system"
    raw = "fcc_" + secrets.token_urlsafe(24)
    SCREEN_SETTINGS.setdefault("intake_keys", []).append(
        {"id": secrets.token_hex(4), "name": name, "hash": hashlib.sha256(raw.encode("utf-8")).hexdigest(), "prefix": raw[:8],
         "created_at": dates.now_str(), "created_by": _actor(), "last_used": ""})
    _save("settings", SCREEN_SETTINGS)
    session["new_intake_key"] = {"name": name, "key": raw}
    return redirect(url_for("screening_settings") + "#settings-intake")


@app.route("/screening/settings/intake-keys/<key_id>/revoke", methods=["POST"])
def intake_key_revoke(key_id):
    if "QC" not in _levels():
        flash("Only the QC lead revokes API keys.", "error")
        return redirect(url_for("screening_settings") + "#settings-intake")
    keys = SCREEN_SETTINGS.get("intake_keys") or []
    gone = [k for k in keys if k["id"] == key_id]
    SCREEN_SETTINGS["intake_keys"] = [k for k in keys if k["id"] != key_id]
    _save("settings", SCREEN_SETTINGS)
    flash(f"Revoked the key for {gone[0]['name']}: calls with it are refused from now." if gone else "No such key.",
          "success" if gone else "error")
    return redirect(url_for("screening_settings") + "#settings-intake")


@app.route("/screening/settings/test", methods=["POST"])
def screening_settings_test():
    """Call World-Check One's groups list with the saved key and secret."""
    wc = SCREEN_SETTINGS["world_check"]
    if not world_check.configured(wc):
        flash("Enter and save the World-Check One API key and secret first.", "error")
        return redirect(url_for("screening_settings"))
    try:
        found = world_check.groups(wc)
    except world_check.WorldCheckError as exc:
        flash(f"Connection failed: {exc}", "error")
        return redirect(url_for("screening_settings"))
    names = ", ".join(f"{n} ({i})" for i, n in found[:8]) or "no group"
    flash(f"Connected to World-Check One. Groups: {names}." + ("" if wc.get("group_id") else " Enter the group ID to screen in."),
          "success")
    return redirect(url_for("screening_settings"))


# ─── Model evaluation: the Screening cases flow's two models, on the console's own uploads ───
@app.route("/model-evaluation")
def model_evaluation():
    """The Screening cases flow's two models, measured on the IDs uploaded in
    the console as they are read and decided (fincrime/upload_eval)."""
    scans = _scans()
    labels = _model_labels()
    reader, decider = SCREEN_SETTINGS["reader_model"], SCREEN_SETTINGS["decision_model"]
    danger = lambda t, c: t != "False positive" and c == "False positive"      # noqa: E731
    deciding = [dict(m, view=decision_model.matrix_view(m["matrix"], None, danger)) for m in upload_eval.deciding(scans)]
    model = _ctx_eval_model()
    runs = [dict(r, summary=context_proof.verdict(r) if r.get("scope") in context_proof.SETS else context_eval.summary(r),
                 stale=r["status"] == "running" and r["id"] not in _CTX_EVAL_ACTIVE)
            for r in _ctx_eval_runs()[:5]]
    scopes = {k: context_eval.candidates(scans, k == "answered") for k in ("decided", "answered")}
    return render_template("model_evaluation.html", reading=upload_eval.reading(scans), deciding=deciding,
                           by_sop=upload_eval.by_sop(scans), totals=upload_eval.totals(scans), reader=reader, decider=decider,
                           reader_label=labels.get(reader, reader), decider_label=labels.get(decider, decider),
                           ctx_free=context_eval.free(scans), ctx_runs=runs, ctx_running=bool(_CTX_EVAL_ACTIVE),
                           ctx_scopes={k: {"n": len(v), "cost": context_eval.estimate(v, model)} for k, v in scopes.items()}
                           | {k: {"n": len(cases), "cost": context_proof.estimate(model, k)} for k, cases in context_proof.SETS.items()},
                           ctx_model=model, ctx_version=context_layer.version(), can_run="QC" in _levels(),
                           model_ready=id_scan.model_ready())


# ─── With and without the context layer: the same hits decided both ways (fincrime/context_eval) ───
_CTX_EVAL_ACTIVE = set()


def _ctx_eval_runs():
    return sorted(StateStore.records(context_eval.KIND), key=lambda r: r.get("at", ""), reverse=True)


def _ctx_eval_model():
    offered = id_screening.decision_models(SCREEN_SETTINGS)
    return next((m for m in offered if m["id"] == SCREEN_SETTINGS["decision_model"]), offered[0])


def _ctx_eval_job(run_id):
    """Each hit of the run decided twice, without the context layer and with
    it; the run saved after each hit, so the page follows it."""
    run = next(r for r in StateStore.records(context_eval.KIND) if r["id"] == run_id)
    sop, settings = id_screening.sop_current(_sop_stored()), dict(SCREEN_SETTINGS)
    try:
        for row in run["rows"]:
            proof = context_proof.get(row.get("proof", ""))
            if proof:                               # a made-up hit of the proof set: no case behind it
                for side, use in (("without", False), ("with", True)):
                    ai = id_screening.decide(row["case"], proof["who"], proof["hit"], sop, settings, use_context=use)
                    row[side] = context_eval.keep(ai)
                    run["cost"] = round(run["cost"] + (ai.get("cost") or 0), 4)
                _save(context_eval.KIND, run)
                continue
            rec = _scan_or_none(row["case"])
            hit = rec and _hit(rec, row["uid"])
            if not hit:
                row["without"] = row["with"] = {"status": "failed", "error": "The case or the hit was deleted."}
            else:
                for side, use in (("without", False), ("with", True)):
                    ai = id_screening.decide(row["case"], rec["screening"]["person"], hit, sop, settings, use_context=use)
                    row[side] = context_eval.keep(ai)
                    run["cost"] = round(run["cost"] + (ai.get("cost") or 0), 4)
            _save(context_eval.KIND, run)
        run.update(status="done", done_at=dates.now_str())
    except Exception as exc:                        # the page says so; what was decided stays
        run.update(status="stopped", error=f"{type(exc).__name__}: {str(exc)[:200]}")
    finally:
        _save(context_eval.KIND, run)
        _CTX_EVAL_ACTIVE.discard(run_id)


def _proof_start(scope, actor):
    """A proof run saved and started (in this thread under the test client):
    the run record."""
    model, at = _ctx_eval_model(), dates.now_str()
    run = context_proof.new_run("CE-" + "".join(ch for ch in at if ch.isdigit()), model, id_screening.sop_current(_sop_stored()),
                                context_layer.version(), actor, at, scope)
    _save(context_eval.KIND, run)
    _CTX_EVAL_ACTIVE.add(run["id"])
    if app.testing:
        _ctx_eval_job(run["id"])
    else:
        threading.Thread(target=_ctx_eval_job, args=(run["id"],), name="context-eval", daemon=True).start()
    return run


@app.route("/model-evaluation/context", methods=["POST"])
def context_eval_run():
    """The QC lead runs the comparison: paid, two model calls a hit."""
    back = redirect(url_for("model_evaluation") + "#eval-context")
    if "QC" not in _levels():
        flash("Only the QC lead runs the comparison: it calls the model twice for every hit.", "error")
        return back
    if _CTX_EVAL_ACTIVE:
        flash("A comparison is running already: this page shows it as it goes.", "error")
        return back
    if not id_scan.model_ready():
        flash("No model is configured (LLM_FOUNDRY_KEY): nothing can be decided.", "error")
        return back
    scope = request.form.get("scope")
    if scope in context_proof.SETS:     # a proof set: made-up hits that turn on the context layer (public customs, or the client's rules)
        run = _proof_start(scope, _actor())
        flash(f"Proof set started: {len(run['rows'])} made-up hits, each decided without and with the context layer by "
              f"{run['model_label']} (about ${context_proof.estimate(_ctx_eval_model(), scope):.2f}). The page fills as it goes.",
              "success")
        return back
    answered = request.form.get("scope") == "answered"
    pairs = context_eval.candidates(_scans(), answered)
    if not pairs:
        flash("No hit to compare: " + ("no analyst has given an outcome to a hit the AI decided yet." if answered
                                       else "the AI has not decided a hit yet."), "error")
        return back
    model, at = _ctx_eval_model(), dates.now_str()
    run = context_eval.new_run("CE-" + "".join(ch for ch in at if ch.isdigit()), pairs, model, id_screening.sop_current(_sop_stored()),
                               context_layer.version(), _actor(), at, "answered" if answered else "decided")
    _save(context_eval.KIND, run)
    _CTX_EVAL_ACTIVE.add(run["id"])
    if app.testing:
        _ctx_eval_job(run["id"])
    else:
        threading.Thread(target=_ctx_eval_job, args=(run["id"],), name="context-eval", daemon=True).start()
    flash(f"Comparison started: {len(pairs)} hit{'s' if len(pairs) != 1 else ''}, each decided without and with the context layer "
          f"by {model['label']} (about ${context_eval.estimate(pairs, model):.2f}). The page fills as it goes.", "success")
    return back


# ─── AI QA: where people checked the AI, and where it acted alone ───
@app.route("/qa")
def quality():
    """The AI QA page (fincrime/ai_qa): the analysts' outcomes against the
    AI's suggestions, the cases it closed alone, the QC sample, and where
    Didit and the console's own checks disagree."""
    s = _rules_view()
    return render_template("qa.html", qa=ai_qa.page(_scans(), s), s=s)


# ─── Analytics ─────────────────────────────────────────────────────────────────
@app.route("/analytics")
def analytics():
    vm = AnalyticsConsole.compute(KYC_CASES, ALERT_CASES, WC_CASES, _tenant(), analysts=ANALYSTS)
    return render_template("analytics.html", vm=vm)


# ─── Demo affordances ──────────────────────────────────────────────────────────
@app.route("/reset", methods=["POST"])
def reset_demo():
    """Back to the seeded case book: drop every stored action and reload."""
    if not DEMO_MODE:
        abort(404)
    if CASE_BOOK == "screening":            # its cases and their images; the SOP versions and settings stay
        if "QC" not in _levels():           # from Settings, the QC lead's: one click empties the sandbox
            flash("Only the QC lead resets the demo, from Settings.", "error")
            return redirect(url_for("screening_settings"))
        scans = _scans()
        for rec in scans:
            try:
                os.remove(os.path.join(uploads.base(), rec["image"]))
            except (OSError, KeyError):
                pass
        businesses = _businesses()
        for rec in businesses:
            uploads.remove_case(rec["id"])
        with _SCREEN_LOCK:
            StateStore.delete("scan", [r["id"] for r in scans])
            StateStore.delete(kyb.KIND, [r["id"] for r in businesses])
        _bump_state()
        flash(f"Demo reset: {len(scans)} case(s), {len(businesses)} business(es) and their images deleted. The SOP versions and the "
              "settings stay.", "success")
        return redirect(url_for("scan_id"))
    cleared = StateStore.clear()
    uploads.remove_all()                # every case is back on its seed, drawn documents and all
    _load_seed()
    _bump_state()
    flash("Demo reset — the seeded case book is back." if cleared else "Could not clear the stored state.",
          "success" if cleared else "error")
    return redirect(_safe_next(request.form.get("next", "")) if request.form.get("next") else url_for("kyc_list"))


# ─── Main ──────────────────────────────────────────────────────────────────────
_load_seed()

if __name__ == "__main__":
    print(f" * FinCrime Operations Hub on http://{HOST}:{PORT}  (demo password: {DEMO_PASSWORD})")
    print(f" * Console case book: {CASE_BOOK_LABEL[CASE_BOOK]}  (CONSOLE_CASES=screening|file|demo)")
    app.run(debug=DEBUG, host=HOST, port=PORT)
