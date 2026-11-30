"""What customers are told, as a context entry (kind "messages"), not code:
the client's voice to its customers, written and versioned by the QC lead
like the rest of the knowledge.

The entry's body holds each message under its heading (## A photo we could
not use, ## Rejected, without the reason …) with the words the console fills
in between braces ({document}, {problems}, {tips}), and three lists: what
each photo problem is called to a customer, how to fix each, and the reasons
a rejection gives. A country may have its own entry (its customers' language);
an every-country entry is the general one. A heading the entry leaves out
keeps the wording below (the console's before the entry existed), so a
missing section never leaves a customer without a message.

Every request for a new photo and every rejection keeps which entry and
version wrote it. No model call: the words are the entry's, filled in by code.
"""
from string import Formatter

from fincrime import context as ctx

KIND = "messages"

# (key, heading in the entry, the words the console fills in, the default wording)
TEXTS = (
    ("photo", "A photo we could not use", ("document", "problems", "unsure", "tips", "document_tip"),
     "Thank you for sending your {document}. We could not use the photo: it is {problems}{unsure}. "
     "Please send a new photo of the same {document}: {tips}.{document_tip}"),
    ("unreadable", "A photo we could not read at all", ("document", "problems", "tips", "document_tip"),
     "Thank you for sending your {document}. We could not use the photo: we could not read it, as it is {problems}. "
     "Please send a new photo of the same {document}: {tips}.{document_tip}"),
    ("unsure", "The fields we could not read for certain", ("fields",), "so we could not read {fields} for certain"),
    ("document_tip", "The document's own tip", ("photo_tip",), "Photograph {photo_tip}."),
    ("not_id", "Not an identity document", (),
     "Thank you for your upload. The file you sent is not an identity document, so we cannot check it yet. Please send a clear "
     "photo of your passport, national ID card or driving licence: the page with your photo and details, with all four corners "
     "showing."),
    ("rejected", "Rejected, with the reason", ("document", "reasons"),
     "Thank you for your application. We cannot accept the {document} you sent: {reasons}. Please apply again with an identity "
     "document that is in date and in your name."),
    ("fraud", "Rejected, without the reason", ("document",),
     "Thank you for your application. We could not verify your identity with the {document} you sent, so we cannot go on with "
     "this application. If you think this is a mistake, please contact us."),
    ("full_name", "Your full name", (),
     "Thank you for your application. To finish checking it, we need your full name as it is written on your official "
     "documents, with any middle names. Please reply with your full name, or send a photo of an ID that shows all of it."),
    ("poa", "A proof of address we could not accept", ("problems", "months"),
     "Thank you for sending your proof of address. We could not accept it: {problems}. Please send another one: a utility "
     "bill, a bank statement or a tax letter in your name, showing your home address, issued in the last {months} months."),
)
# (key, heading, the items it may name, the words each item may fill in, the defaults)
LISTS = (
    ("problems", "What is wrong with the photo",
     {"blurred": "blurred", "glare": "has glare on it", "cut off": "cut off at the edge", "covered": "partly covered",
      "too dark": "too dark", "low resolution": "too small to read", "not the data page": "not of the page with your details",
      "any": "too poor to read"}),
    ("tips", "How to take a better photo",
     {"blurred": "hold the phone still and let it focus before you take the photo",
      "glare": "turn the flash off and tilt the ID away from the light, so no shine covers the print",
      "cut off": "fit the whole ID in the photo, with all four corners showing",
      "covered": "keep your fingers, and anything else, off the ID",
      "too dark": "take it in good light",
      "low resolution": "take it closer, so the ID fills the photo",
      "not the data page": "photograph the page with your photo and details",
      "any": "take it in good light, hold the phone still, and fit the whole ID in the photo"}),
    ("reasons", "The reasons given",
     {"expired": "it expired on {date_of_expiry}", "expired_undated": "it has expired",
      "under_age": "the holder is under {min_age}, the youngest age we can accept", "other": "it is not valid"}),
)
REASON_FILLS = {"expired": ("date_of_expiry",), "under_age": ("min_age",)}
DEFAULT_TEXTS = {k: text for k, _, _, text in TEXTS}
DEFAULT_LISTS = {k: dict(items) for k, _, items in LISTS}
_HEADINGS = {h.lower(): ("text", k) for k, h, _, _ in TEXTS} | {h.lower(): ("list", k) for k, h, _ in LISTS}


def _fills(text):
    return [name for _, name, _, _ in Formatter().parse(text) if name is not None]


def parse_body(body):
    """{"texts": {key: text}, "lists": {key: {item: words}}} of what the entry
    says; a heading the console does not know (## Why) is a note, skipped."""
    texts, lists, at, lines = {}, {}, None, []

    def close():
        if not at:
            return
        kind, key = at
        if kind == "text":
            words = " ".join(x.strip() for x in lines if x.strip())
            if words:
                texts[key] = words
        else:
            items = {}
            for x in lines:
                item, sep, words = x.strip()[2:].partition(":") if x.strip().startswith("- ") else ("", "", "")
                if sep and item.strip() and words.strip():
                    items[item.strip().lower()] = words.strip()
            if items:
                lists[key] = items
    for line in (body or "").splitlines():
        if line.startswith("## "):
            close()
            at, lines = _HEADINGS.get(line[3:].strip().lower()), []
        elif at:
            lines.append(line)
    close()
    return {"texts": texts, "lists": lists}


def validate(body):
    """ValueError, in words a QC lead can act on, when the entry's wording
    would not fill in: a word between braces the console does not know, an
    item the list cannot have."""
    said = parse_body(body)
    if not said["texts"] and not said["lists"]:
        raise ValueError("A messages entry writes at least one message under its heading: "
                         + "; ".join(f"## {h}" for _, h, _, _ in TEXTS) + ".")
    for key, heading, allowed, _ in TEXTS:
        text = said["texts"].get(key)
        if text is None:
            continue
        try:
            bad = [f for f in _fills(text) if f not in allowed]
        except ValueError:
            raise ValueError(f"## {heading}: a brace without its pair; write the words to fill in as {{document}}.") from None
        if bad:
            raise ValueError(f"## {heading}: {{{bad[0]}}} is not something the console fills in here"
                             + (f" (it fills {', '.join('{' + a + '}' for a in allowed)})." if allowed else " (it fills nothing)."))
    for key, heading, items in LISTS:
        got = said["lists"].get(key) or {}
        wrong = [i for i in got if i not in items]
        if wrong:
            raise ValueError(f"## {heading}: {wrong[0]} is not one of {', '.join(items)}.")
        if key == "reasons":
            for item, words in got.items():
                bad = [f for f in _fills(words) if f not in REASON_FILLS.get(item, ())]
                if bad:
                    raise ValueError(f"## {heading}: {item} cannot fill in {{{bad[0]}}}.")


def template():
    """A new messages entry's text: the console's wording, to change."""
    lines = ["---", "title: ", f"kind: {KIND}", "countries: ", "used_by: customers", "---",
             "What the client's customers are told, in its words. The console fills in the words in braces.", ""]
    for _, heading, _, text in TEXTS:
        lines += [f"## {heading}", text, ""]
    for _, heading, items in LISTS:
        lines += [f"## {heading}"] + [f"- {k}: {v}" for k, v in items.items()] + [""]
    return "\n".join(lines)


def entry_for(read):
    """The messages entry for this customer: their document's country's own
    (or their nationality's), else an every-country one; None when none."""
    read = read or {}
    codes = [ctx.country(read.get("issuing_country")), ctx.country((read.get("fields") or {}).get("nationality"))]
    found = [e for e in ctx.entries(KIND) if "*" in e["countries"] or any(c and c in e["countries"] for c in codes)]
    return sorted(found, key=lambda e: e["countries"] == ["*"])[0] if found else None


def words(read):
    """(texts, lists, entry): the wording for this customer, the entry's laid
    over the defaults."""
    entry = entry_for(read)
    said = parse_body(entry["body"]) if entry else {"texts": {}, "lists": {}}
    texts = dict(DEFAULT_TEXTS, **said["texts"])
    lists = {k: dict(v, **(said["lists"].get(k) or {})) for k, v in DEFAULT_LISTS.items()}
    return texts, lists, entry


def fill(text, **values):
    """The text with its braces filled in; a word left out stays empty."""
    return text.format_map({name: values.get(name, "") for name in _fills(text)})
