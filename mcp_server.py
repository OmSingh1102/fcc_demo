"""The knowledge as an MCP server: an AI agent (Claude, Copilot, the client's
own KYC assistant) asks the context layer while it works, the way the
client's systems ask it through the Context API. It is a thin layer over
that API: every answer is the API's, citing the entry and the version
behind it. Nothing is decided here, no model is called, and nothing of the
console is imported: the server needs only the app's address and a key.

  list_knowledge(search, kind)    the entries in force: id, title, kind, version
  read_entry(entry_id)            one entry: its rules, its knowledge, its versions
  what_applies_to_id(...)         for an ID as the agent read it: the entries that
                                  match, what would reject it, the client's process
  what_applies_to_company(...)    for a company document: the checks, who must be identified
  send_lesson(what, ...)          a correction, waiting for the QC lead's approval;
                                  it never changes the knowledge by itself

Run it the way an AI assistant launches it (stdio):
  FCC_API_URL  the app's API, default http://127.0.0.1:8010/api/v1
  FCC_API_KEY  an API key the QC lead makes on Settings (API keys)
  .venv\\Scripts\\python.exe mcp_server.py

Needs the MCP library (pip install -r requirements-mcp.txt) on the machine
that runs the assistant; the app itself does not.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

DEFAULT_URL = "http://127.0.0.1:8010/api/v1"
TIMEOUT = 90          # a free host wakes up on the first call

INSTRUCTIONS = (
    "The client's KYC and screening knowledge, kept by its QC lead: its own rules (how a watchlist hit is decided, "
    "which places are sanctioned or prohibited, which documents are accepted, what rejects an ID, where a fake goes, "
    "the deadlines) and the conventions of each country's IDs, names and addresses. Before you decide anything about "
    "an ID, a person's name or a watchlist hit, look up the entry that covers it (list_knowledge, then read_entry, or "
    "what_applies_to_id for an ID) and follow it: where it differs from general practice, the client's entry wins. "
    "Cite the entry's id and version with your answer. When you find an entry wrong or missing something, say so "
    "with send_lesson: the QC lead decides."
)

server = MCPServer("fcc-knowledge", title="KYC knowledge", instructions=INSTRUCTIONS, version="1")
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def _base():
    return (os.environ.get("FCC_API_URL") or DEFAULT_URL).rstrip("/")


def _call(path, body=None):
    """The API's JSON answer, or a ToolError that says what to do."""
    key = (os.environ.get("FCC_API_KEY") or "").strip()
    if not key:
        raise ToolError("No API key: set FCC_API_KEY to a key the QC lead makes on the app's Settings page (API keys).")
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(_base() + path, data=data, method="POST" if body is not None else "GET",
                                 headers={"X-API-Key": key, "Accept": "application/json", "User-Agent": "fcc-knowledge-mcp",
                                          **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            said = json.loads(exc.read().decode("utf-8")).get("error") or ""
        except (ValueError, AttributeError):
            said = ""
        if exc.code == 401:
            raise ToolError("The app refused the API key: ask the QC lead for a key from Settings (API keys).") from None
        raise ToolError(said or f"The app answered {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ToolError(f"The app does not answer at {_base()} ({reason}). Is it running, and is FCC_API_URL right?") from None


def _text(answer):
    return json.dumps(answer, ensure_ascii=False, indent=1)


def _countries(c):
    return c if len(c) <= 6 else f"{len(c)} countries"


@server.tool(annotations=READ)
def list_knowledge(search: str = "", kind: str = "") -> str:
    """The knowledge entries in force: each entry's id, title, kind, version,
    what it feeds and the countries and documents it covers. `search` keeps
    the entries whose id, title, country or document contains it (e.g.
    "watchlist", "Vietnam", "passport"); `kind` keeps one kind (rules,
    document, names, addresses, fraud, company, lessons, messages). Read an
    entry in full with read_entry."""
    layer = _call("/context")
    want, kind = search.strip().lower(), kind.strip().lower()
    rows = []
    for e in layer.get("entries") or []:
        words = " ".join([e["id"], e["title"], *(e.get("countries") or []), *(e.get("documents") or [])]).lower()
        if (want and want not in words) or (kind and e.get("kind", "").lower() != kind):
            continue
        rows.append({"id": e["id"], "title": e["title"], "kind": e["kind"], "version": e.get("version", 1),
                     "used_by": e.get("used_by") or [], "countries": _countries(e.get("countries") or []),
                     "documents": e.get("documents") or []})
    return _text({"context_version": layer.get("context_version"), "entries": rows,
                  "note": "read_entry gives an entry's rules and knowledge in full." if rows else
                          "No entry matches: try a shorter search, or none."})


@server.tool(annotations=READ)
def read_entry(entry_id: str) -> str:
    """One knowledge entry in full: its rules (the values code holds it to),
    its knowledge in words, and its versions (who changed it, when and
    why). Cite the entry's id and version when you use it."""
    entry_id = entry_id.strip()
    if not entry_id:
        raise ToolError("entry_id: an entry's id from list_knowledge, e.g. hit-decision.")
    return _text(_call("/context/entries/" + urllib.parse.quote(entry_id, safe="")))


@server.tool(annotations=READ)
def what_applies_to_id(document_type: str, issuing_country: str, fields: dict[str, str] | None = None,
                       mrz: list[str] | None = None, image_signs: list[str] | None = None, altered: bool = False,
                       problems: list[str] | None = None) -> str:
    """What the knowledge says about one ID, as you read it: the entries that
    match, its date order, the document's rules and what they find, whether
    it would be rejected and on which rule, the photo tip, which entries a
    watchlist decision for this person is given, and the client's process
    (where a fake goes, proof of address, deadlines). Every part cites its
    entry and version.

    document_type: Passport, National ID card, Driving licence, Residence
    permit, Aadhaar card, PAN card, Voter ID or Other identity document.
    issuing_country: as printed or as a code (GBR, India ...).
    fields: what you read, by name: full_name, surname, given_names,
    date_of_birth, sex, nationality, document_number, personal_number,
    date_of_issue, date_of_expiry, place_of_birth, address,
    father_or_spouse_name, issuing_authority. Dates as printed.
    mrz: the machine-readable lines, if any. image_signs: any of "screen
    capture", "printed copy", "photo of a photo". altered: true if the
    image shows signs of editing."""
    body = {"document_type": document_type, "issuing_country": issuing_country, "fields": fields or {},
            "mrz": mrz or [], "image_signs": image_signs or [], "altered": bool(altered), "problems": problems or []}
    return _text(_call("/context/resolve", body))


@server.tool(annotations=READ)
def what_applies_to_company(country: str, company_name: str = "", company_number: str = "",
                            document_type: str = "Company register extract", company_status: str = "",
                            owners: list[dict[str, str]] | None = None, officers: list[dict[str, str]] | None = None) -> str:
    """What the knowledge says about a company document: its entry, the
    checks on the company (its status among them) and which owners and
    officers must be identified, and why.

    document_type: Company register extract or Certificate of incorporation.
    owners: [{"name", "share" (e.g. "30%"), "kind" ("person" or "company"),
    "born", "nationality"}]; officers: [{"name", "role", "born",
    "nationality"}]."""
    if not company_name.strip() and not company_number.strip():
        raise ToolError("A company needs company_name or company_number, with its country.")
    body = {"kind": "company", "document_type": document_type, "country": country, "company_name": company_name,
            "company_number": company_number, "company_status": company_status, "owners": owners or [], "officers": officers or []}
    return _text(_call("/context/resolve", body))


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def send_lesson(what: str, entry: str = "", reference: str = "", document_type: str = "", issuing_country: str = "") -> str:
    """Report something the knowledge got wrong or is missing, as a lesson
    for the QC lead. It changes nothing by itself: once the QC lead approves
    it, it becomes the entry's next version.

    what: the correction in a sentence or two (what was wrong, what is
    right). entry: the entry's id, if you know it. reference: your case or
    application reference. document_type and issuing_country: the ID it
    came from, to find its entry when you give none."""
    body = {"what": what, "entry": entry, "reference": reference}
    if document_type:
        body.update(document_type=document_type, issuing_country=issuing_country)
    return _text(_call("/context/lessons", body))


if __name__ == "__main__":
    server.run()
