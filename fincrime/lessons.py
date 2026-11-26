"""The learning loop: what analysts correct becomes the context layer's next
version, once the QC lead approves it.

Four moments of a case feed it:

  hit    an analyst gives a watchlist hit another outcome than the AI
         suggested (the alert outcome on the case, or the World-Check
         console): what the AI said and why, the analyst's outcome, and what
         the analyst wrote (the "Teach the AI" line, else the comment);
  rule   an analyst closes a case whose ID broke a rule of the context layer
         (its number format, check digit or validity): the rule may be wrong
         for that document;
  fake   an analyst reports an ID as a fake, with what gave it away;
  read   an analyst reports a field the AI read wrong, with what the
         document prints: the reading mistakes, the console's error log.

Each becomes a suggestion (StateStore kind "lesson") naming the entry it most
likely belongs in: the hit lessons entry (every customer's hit decision gets
it), the document's own entry (a misread goes there: the AI reading that
document is given the entry's lessons), or the fraud patterns log. On the Context
layer page the QC lead rewrites it as a rule for every case if it needs it,
picks the entry, and approves it: the lesson is added to that entry's
"Learned from cases" section (the fraud log's "Seen by the team") as a new
version, and the context layer's number goes up. Or the QC lead dismisses it
with a reason. Nothing reaches what the AI reads until it is approved.

Nothing here calls a model or touches the store: app.py saves the records.
"""
import re

from fincrime import context as ctx

KIND = "lesson"
SOURCES = {"hit": "Outcome differs from the AI's", "rule": "Case closed although a context rule flagged the ID",
           "fake": "Reported as a fake ID", "read": "The AI misread a field", "api": "Sent by the client's system"}
HIT_ENTRY = "lessons-screening"           # the entry every hit decision is given
FAKE_ENTRY = "fraud-patterns"
SECTION = "Learned from cases"
FRAUD_SECTION = "Seen by the team"
_PLACEHOLDER = re.compile(r"^\s*-\s*None( logged)? yet\.?\s*$", re.I)


def section_for(entry):
    return FRAUD_SECTION if (entry or {}).get("kind") == "fraud" else SECTION


def _record(source, case, actor, at, seq, **extra):
    read = case.get("read") or {}
    f = read.get("fields") or {}
    who = f.get("full_name") or " ".join(x for x in (f.get("given_names"), f.get("surname")) if x)
    rec = {"id": f"L{seq}", "seq": seq, "source": source, "case": case["id"], "by": actor, "at": at, "status": "open",
           "subject": who.strip(), "document": " · ".join(x for x in (read.get("document_type"), read.get("issuing_country")) if x),
           "hit": "", "ai": "", "analyst": "", "words": "", "entry": "", "draft": ""}
    if "draft" not in extra:
        extra["draft"] = extra.get("words", "")
    rec.update(extra)
    return rec


def _ai_said(ai):
    reasons = "; ".join(ai.get("reasons") or [])
    return f"{ai.get('suggested', '')} ({ai.get('label', '')}, {ai.get('confidence', '')}% sure)" + (f": {reasons}" if reasons else "")


def from_hit(case, hit, actor, at, seq, taught=""):
    """The lesson of an analyst's outcome that differs from the AI's
    suggestion on `hit`; None when they agree, the AI gave none, or the rule
    cleared it."""
    res, ai = hit.get("resolution") or {}, hit.get("ai") or {}
    if not res or res.get("auto") or res.get("agreed") or not res.get("ai_suggested") or ai.get("status") != "done":
        return None
    words = (taught or "").strip() or res.get("note", "")
    return _record("hit", case, actor, at, seq, hit=hit["uid"], hit_name=hit.get("name", ""), category=hit.get("category", ""),
                   ai=_ai_said(ai), analyst=res["status"] + (f" ({res['reason']})" if res.get("reason") else ""),
                   words=words[:1200], entry=HIT_ENTRY if ctx.get(HIT_ENTRY) else "")


def context_flag(case):
    """The context layer check's finding on the case, when it flagged the ID
    (warn or fail); else ""."""
    from fincrime.documents import id_scan
    row = next((c for c in case.get("checks") or [] if c["label"] == id_scan.CONTEXT_CHECK), None)
    return row["detail"] if row and row["state"] in ("warn", "fail") else ""


def from_rule(case, actor, at, seq, note=""):
    """The lesson of a case an analyst closed although the context layer's
    rules flagged its ID; None when they did not."""
    flag = context_flag(case)
    if not flag:
        return None
    entry = ctx.rules_entry(case.get("read")) or {}
    words = (note or "").strip() or "The analyst closed the case without a note."
    return _record("rule", case, actor, at, seq, ai=f"Context layer rules: {flag}", analyst="Closed the case: the ID accepted",
                   words=words[:1200], entry=entry.get("id", ""),
                   draft=(note or "").strip()[:1200])


def from_fake(case, actor, at, seq, what):
    """The lesson of an ID an analyst reports as a fake."""
    what = (what or "").strip()
    if len(what) < 10:
        raise ValueError("Say what gave the fake away (a few words at least): it is what the team and the AI learn from.")
    doc = " · ".join(x for x in ((case.get("read") or {}).get("document_type"), (case.get("read") or {}).get("issuing_country")) if x)
    return _record("fake", case, actor, at, seq, analyst="A fake ID", words=what[:1200],
                   entry=FAKE_ENTRY if ctx.get(FAKE_ENTRY) else "",
                   draft=(f"{doc}: " if doc else "") + what[:1200])


def from_read(case, actor, at, seq, field, should, why=""):
    """The lesson of a field the AI read wrong: what it read, what the
    document prints, and why the analyst thinks it went wrong (written as a
    rule for every case: that is the draft the QC lead edits)."""
    from fincrime.documents import id_scan
    read = case.get("read") or {}
    label = dict(id_scan.FIELDS).get(field)
    if not label:
        raise ValueError("Pick the field the AI read wrong.")
    as_read = ((read.get("fields") or {}).get(field) or "").strip()
    should = (should or "").strip()
    if not should:
        raise ValueError("Say what the document prints in that field.")
    if should == as_read:
        raise ValueError("That is what the AI read: nothing to correct.")
    entry = ctx.decision_entry(read) or {}
    doc = " · ".join(x for x in (read.get("document_type"), read.get("issuing_country")) if x)
    why = (why or "").strip()
    return _record("read", case, actor, at, seq, field=field, field_label=label, as_read=as_read, should=should[:300],
                   ai=f"Read {label} as \u201c{as_read or 'nothing'}\u201d", analyst=f"The document prints \u201c{should[:300]}\u201d",
                   words=why[:1200], entry=entry.get("id", ""),
                   draft=why[:1200] or f"{label}: read it exactly as printed{f' on {doc}' if doc else ''}; the AI misread it once.")


def next_seq(lessons):
    return 1 + max((int(r.get("seq") or 0) for r in lessons), default=0)


def exists(lessons, case_id, source, hit=""):
    return any(r.get("case") == case_id and r.get("source") == source and r.get("hit", "") == hit for r in lessons)


def line(text, lesson, at):
    """The line an approved lesson adds to its entry."""
    text = " ".join((text or "").split()).rstrip()
    return f"- {text} (case {lesson['case']}, {at[:10]})"


def with_lesson(entry_text, new_line, section=SECTION):
    """The entry's text with `new_line` added at the end of its `section`
    (made at the end when there is none); a "None yet" line there goes."""
    lines = (entry_text or "").replace("\r\n", "\n").rstrip("\n").split("\n")
    head = next((i for i, x in enumerate(lines) if re.fullmatch(rf"##\s+{re.escape(section)}\s*", x.strip())), None)
    if head is None:
        return "\n".join(lines) + f"\n\n## {section}\n{new_line}\n"
    end = next((i for i in range(head + 1, len(lines)) if re.match(r"##\s", lines[i])), len(lines))
    body = [x for x in lines[head + 1:end] if not _PLACEHOLDER.match(x)]
    while body and not body[-1].strip():
        body.pop()
    rest = lines[end:]
    return "\n".join(lines[:head + 1] + body + [new_line] + ([""] + rest if rest else [])) + "\n"


def approve(lesson, entry_id, text, actor, at):
    """(the context layer's new version record, the lesson as approved).
    ValueError when the entry or the text will not do."""
    entry = ctx.get(entry_id)
    if not entry:
        raise ValueError("Pick the entry the lesson goes in.")
    text = (text or "").strip()
    if len(text) < 10:
        raise ValueError("Write the lesson as the AI should read it: a sentence at least.")
    if lesson.get("status") != "open":
        raise ValueError(f"Lesson {lesson['id']} is {lesson.get('status')} already.")
    new_text = with_lesson(entry["text"], line(text, lesson, at), section_for(entry))
    version = ctx.new_version(entry_id, new_text, f"Lesson {lesson['id']} from case {lesson['case']}: {text[:200]}", actor, at)
    done = dict(lesson, status="approved", review={"by": actor, "at": at, "entry": entry_id, "n": version["n"], "text": text})
    return version, done


def dismiss(lesson, note, actor, at):
    note = (note or "").strip()
    if not note:
        raise ValueError("Say why it is dismissed: the analyst who sent it reads it.")
    if lesson.get("status") != "open":
        raise ValueError(f"Lesson {lesson['id']} is {lesson.get('status')} already.")
    return dict(lesson, status="dismissed", review={"by": actor, "at": at, "note": note[:400]})


def ordered(lessons):
    """Open lessons first (oldest first: the queue), then the decided ones, newest first."""
    open_ = sorted((r for r in lessons if r.get("status") == "open"), key=lambda r: r.get("seq", 0))
    done = sorted((r for r in lessons if r.get("status") != "open"), key=lambda r: -int(r.get("seq") or 0))
    return open_, done
