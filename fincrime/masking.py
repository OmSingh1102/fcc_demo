"""Numbers kept masked: a document whose entry says mask_number (the
Aadhaar card) is kept with only its number's last four digits.

UIDAI's rules let a business keep an Aadhaar only masked: the first eight
digits hidden (XXXX XXXX 1234). The rule is the knowledge's (the document
entry's mask_number), applied by code as soon as the ID is read:

  - the checks that need the whole number run first, on the read (its
    format, the Verhoeff check digit, the comparison with the other
    applications);
  - the number is then masked everywhere the case keeps it: the read, the
    AI's JSON, the checks' words, the screened person, an ID vendor's
    answer, the exports (apply, on every save of the case);
  - the image is masked too: OCR (Tesseract) finds the number on it and
    the first eight digits are blacked out (mask_image). When OCR cannot
    find it, the case says so and a person removes the image or masks it;
  - the comparison with the other applications keeps working without the
    number: the case keeps a keyed fingerprint of it (an HMAC whose key is
    kept beside the uploaded images, never in the code or the database).

Nothing here calls a model.
"""
import hashlib
import hmac
import io
import os
import re
import secrets

from fincrime import context as ctx
from fincrime.documents import uploads

_NUMBER = re.compile(r"(?<![\dX])([2-9]\d{3})[ -]?(\d{4})[ -]?(\d{4})(?![ -]?\d)")
_SKIP = ("image", "info", "file")                   # the case's own keys that never hold the number


def entry_for(read):
    """The document entry that keeps this document's number masked, or None."""
    e = ctx.decision_entry(read)
    return e if e and e.get("mask_number") else None


_KEYS = {}


def _key():
    path = os.path.join(uploads.base(), ".number_key")
    if path in _KEYS:
        return _KEYS[path]
    try:
        with open(path, "rb") as fh:
            got = fh.read()
            if len(got) >= 32:
                _KEYS[path] = got
                return got
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    got = secrets.token_bytes(32)
    with open(path, "wb") as fh:
        fh.write(got)
    _KEYS[path] = got
    return got


def fingerprint(number):
    """A keyed fingerprint of a number (its digits), to find it again without keeping it."""
    digits = re.sub(r"\D", "", number or "")
    return "K" + hmac.new(_key(), digits.encode(), hashlib.sha256).hexdigest()[:32] if len(digits) >= 8 else ""


def masked(number):
    digits = re.sub(r"\D", "", number or "")
    return "XXXX XXXX " + digits[-4:]


def is_masked(number):
    return bool(re.match(r"^X{4}\s?X{4}\s?\d{4}$", (number or "").strip()))


def _scrub(value, prints):
    """`value` with every full number it holds masked: one whose fingerprint
    is the case's, or any 12 digits that pass Aadhaar's check digit."""
    if isinstance(value, str):
        def one(m):
            digits = "".join(m.groups())
            return masked(digits) if fingerprint(digits) in prints or ctx.verhoeff_ok(digits) else m.group(0)
        return _NUMBER.sub(one, value)
    if isinstance(value, list):
        return [_scrub(v, prints) for v in value]
    if isinstance(value, dict):
        return {k: (v if k in _SKIP else _scrub(v, prints)) for k, v in value.items()}
    return value


def apply(record, at=""):
    """Mask the number wherever the case keeps it, when its entry says so.
    Returns True when the case is one whose number is kept masked."""
    read = record.get("read") or {}
    entry = entry_for(read)
    if not entry:
        return False
    fields = read.get("fields") or {}
    number = fields.get("document_number") or ""
    if number and not is_masked(number) and len(re.sub(r"\D", "", number)) >= 8:
        fields["document_number_key"] = fingerprint(number)
    prints = {fields.get("document_number_key")} - {None, ""}
    for k in list(record):
        if k not in _SKIP:
            record[k] = _scrub(record[k], prints)
    kept = record.get("masked") or {}
    record["masked"] = dict(kept, entry=ctx.cite(entry), at=kept.get("at") or at)
    return True


# ── the image ────────────────────────────────────────────────────────────────

def _boxes(jpeg, digits):
    """The boxes (left, top, right, bottom) of the first eight digits of
    `digits` wherever OCR reads the number on the image."""
    from PIL import Image, ImageOps
    from fincrime.documents import ocr
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = ocr.command()
    with Image.open(io.BytesIO(jpeg)) as im:
        gray = ImageOps.grayscale(im)
    scale = 2 if gray.width < 1600 else 1
    big = gray.resize((gray.width * scale, gray.height * scale)) if scale > 1 else gray
    out = []
    for psm in ("11", "6"):
        data = pytesseract.image_to_data(big, lang="eng", config=f"--psm {psm}", output_type=pytesseract.Output.DICT,
                                         timeout=ocr.TIMEOUT)
        words = [(re.sub(r"\D", "", t or ""), (l, tp, l + w, tp + h)) for t, l, tp, w, h in
                 zip(data["text"], data["left"], data["top"], data["width"], data["height"])]
        words = [(d, b) for d, b in words if d]
        for i, (d, box) in enumerate(words):
            if d == digits:                         # the number as one word: its first two thirds
                l, tp, r, b = box
                out.append((l, tp, l + (r - l) * 2 // 3 + 4, b))
            elif d == digits[:4] and i + 1 < len(words) and words[i + 1][0] == digits[4:8]:
                nxt = words[i + 1][1]
                out.append((min(box[0], nxt[0]), min(box[1], nxt[1]), max(box[2], nxt[2]), max(box[3], nxt[3])))
        if out:
            break
    pad = 3 * scale
    return [((l - pad) // scale, (tp - pad) // scale, (r + pad) // scale + 1, (b + pad) // scale + 1) for l, tp, r, b in out]


def mask_image(jpeg, number):
    """(the image with the number's first eight digits blacked out, how many
    places) ; (None, 0) when OCR is not on this machine or does not find it."""
    from fincrime.documents import ocr
    digits = re.sub(r"\D", "", number or "")
    if len(digits) != 12 or not ocr.available():
        return None, 0
    try:
        boxes = _boxes(jpeg, digits)
    except Exception:                               # OCR failing never stops a case: it says the image is not masked
        return None, 0
    if not boxes:
        return None, 0
    from PIL import Image, ImageDraw
    with Image.open(io.BytesIO(jpeg)) as im:
        img = im.convert("RGB")
    draw = ImageDraw.Draw(img)
    for box in boxes:
        draw.rectangle(box, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue(), len(boxes)


def removed_png(note="Image removed"):
    """What the page shows in place of an image a person removed."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (640, 400), (241, 243, 246))
    ImageDraw.Draw(img).text((40, 180), note, fill=(80, 88, 100))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()
