"""The client's own SOP documents, as written: Part D of the Screening SOP page.

They are the client's text, so they never go into the project: they live in a
folder git ignores (client_docs/ beside app.py, or CLIENT_DOCS_DIR) on the
machine that runs the console. Without that folder the page says so, and
nothing else changes: no rule is read from these files. The console's rules
are the knowledge entries and Settings; these documents are shown beside them.

Each document is one markdown file, shown in file-name order:

    # Title
    meta: where this copy came from                  (any number, before the first ##)
    ## A section of the client's document
    > Built: where this lives in the console         (our note; not the client's text)
    the client's text: paragraphs, - lists, | tables, ### subheadings

A note is a line that starts with "> ", optionally led by a status (STATUSES)
and a colon. The notes are ours and are shown beside the section; everything
else in the file is the client's, shown as written.
"""
import os
import re

from fincrime import context

STATUSES = ("Built", "Partly built", "Not built", "Waiting on the client", "Not needed")
STATUS_BADGE = {"Built": "emerald", "Partly built": "amber", "Not built": "rose", "Waiting on the client": "blue", "Not needed": "slate"}


def folder():
    """Where the client's documents are kept: CLIENT_DOCS_DIR, else client_docs/ beside app.py."""
    return os.environ.get("CLIENT_DOCS_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "client_docs")


def _note(line):
    text = line[1:].strip()
    for status in STATUSES:
        if text.lower().startswith(status.lower() + ":"):
            return {"status": status, "text": text[len(status) + 1:].strip(), "badge": STATUS_BADGE[status]}
    return {"status": "", "text": text, "badge": "slate"}


def parse(text, doc_id):
    """One document: {id, title, meta, sections [{id, heading, html, notes}], counts [(status, n, badge)]}."""
    title, meta, sections, cur = "", [], [], None
    for line in (text or "").splitlines():
        if not title and not sections and line.startswith("# "):
            title = line[2:].strip()
            continue
        if line.startswith("## "):
            cur = {"heading": line[3:].strip(), "lines": [], "notes": []}
            sections.append(cur)
            continue
        if cur is None:
            if re.match(r"\s*meta:", line, re.I):
                meta.append(line.split(":", 1)[1].strip())
                continue
            if not line.strip():
                continue
            cur = {"heading": "", "lines": [], "notes": []}
            sections.append(cur)
        if line.startswith("> "):
            cur["notes"].append(_note(line))
        else:
            cur["lines"].append(line)
    for k, s in enumerate(sections, 1):
        s["id"] = f"{doc_id}-{k}"
        s["html"] = context.to_html("\n".join(s.pop("lines")))
    counts = {}
    for s in sections:
        for n in s["notes"]:
            if n["status"]:
                counts[n["status"]] = counts.get(n["status"], 0) + 1
    return {"id": doc_id, "title": title or doc_id, "meta": meta, "sections": sections,
            "counts": [(st, counts[st], STATUS_BADGE[st]) for st in STATUSES if st in counts]}


def load():
    """{"present": the folder exists, "docs": each .md file in it, parsed, in file-name order}."""
    where = folder()
    if not os.path.isdir(where):
        return {"present": False, "docs": []}
    docs = []
    for name in sorted(os.listdir(where)):
        if name.lower().endswith(".md"):
            with open(os.path.join(where, name), encoding="utf-8") as f:
                docs.append(parse(f.read(), re.sub(r"[^a-z0-9]+", "-", name[:-3].lower()).strip("-")))
    return {"present": True, "docs": docs}
