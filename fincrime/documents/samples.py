"""Sample IDs for the demo: made-up documents drawn by documents/svg_cards,
each with a SPECIMEN watermark, a grey silhouette for a photo and "Not a
real document" printed on it, so nobody has to upload a real person's ID.

Each sample shows one thing the console does: a clean passport that closes
by itself, a name on the watchlist (a sanctions record, a PEP, an adverse
media name with another date of birth), an expired passport, a holder under
the age limit, a printed date of birth that differs from the MRZ, a screenshot
of a passport on a screen (the image check), a blurred
photo, a US driving licence, an Indian Aadhaar card (its number kept masked), a
document that is not an ID, and another
person with the clean passport's number (one document on two people's
applications: fincrime/across; upload the clean passport first). A sample
goes through the console exactly as an upload does (the AI reads it, the
checks run, the name is screened, the AI decides each hit): only the image
is the console's. Didit's ID verification declines every drawn one (no
real photo, no real document template), so with Didit's check on a sample
always goes to an analyst; with it off, each does what its card says. Dates
are drawn from today's date, so the clean ones stay
in date and the under-age holder stays under the limit. The made-up names
match no record of the stand-in watchlist; the three listed names are
records of it.

One sample is a photo, not a drawing: the sample ID card Nebraska's DMV
publishes (holder SAMPLECARD, JOHN ALEXANDER), kept in sample_images/. It
has a real photo and a real card design, and Didit approves it (it did on
2, 3 and 14 November 2026), so it is the one to show Didit's check on; its fields are written below as the card prints them.

The Cases page shows all fourteen (SHOWN), as pictures only: no title, no
group and no "expect" line, so a client watching the demo sees the result
appear live, not written in advance. The titles and notes below stay for
the presenter (this file, the README) and the tests. The expired passport
carries no EXPIRED stamp: like a real one, only its expiry date says so.
"""
import re
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from fincrime.documents import raster, svg_cards

SAMPLES = (
    {"id": "clean-passport", "title": "Clean passport", "group": "Passes",
     "shows": "Every check passes and the name matches no record.",
     "expect": "With Didit's check off, it closes by itself (auto-verify) once its proof of address is accepted (send the sample's recent bill on the case). With it on, Didit declines it (a made-up document) and it goes to the escalation PIC.",
     "kind": "passport", "name": "Elena Marie Castellano", "nationality": "US", "gender": "F", "dob": "1989-04-17",
     "number": "X48213976", "address": "1842 Larkspur Lane, Sacramento, CA 95822"},
    {"id": "driving-licence", "title": "US driving licence", "group": "Passes",
     "shows": "A card with no machine-readable zone: the fields are read from the print alone.",
     "expect": "No watchlist match; the checks pass.",
     "kind": "driving_licence", "name": "Daniel Robert Ashford", "nationality": "US", "gender": "M", "dob": "1986-09-12",
     "number": "D7315528", "address": "77 Harbor View Road, Portland, OR 97205"},
    {"id": "nebraska-id-card", "title": "Nebraska ID card (the state's sample)", "group": "Passes",
     "shows": "The sample card Nebraska's DMV publishes: a real photo and a real card design, no MRZ.",
     "expect": "No watchlist match, the checks pass and Didit approves it: the case closes by itself. Sent again, Didit adds two warnings: a possible duplicate user (the same card in an earlier session) and an address it cannot place.",
     "kind": "id_card", "name": "John Alexander Samplecard", "nationality": "US", "gender": "M", "dob": "1990-05-25",
     "number": "123456789", "address": "1234 Example St, South Sioux City, SA 12345-0000", "image": "nebraska-id-card.png"},
    {"id": "aadhaar-card", "title": "Indian Aadhaar card", "group": "Passes",
     "shows": "An Aadhaar card: the number may be kept only masked (the first eight digits hidden).",
     "expect": "Read and checked as any ID (the number's format and its check digit run on the whole number); then only the "
               "last four digits are kept, on the case and on the image, where OCR blacks the first eight out. The name "
               "matches no record, so it waits for its proof of address.",
     "kind": "aadhaar", "name": "Kabir Anand Malhotra", "nationality": "IN", "gender": "M", "dob": "1991-07-23",
     "number": "482719365027", "address": "14 Sector 21, Gurugram, Haryana 122016"},
    {"id": "adverse-media-dob-differs", "title": "Name on the watchlist, another date of birth", "group": "Watchlist",
     "shows": "The name matches an adverse-media record exactly, but the record's date of birth is 25 years earlier.",
     "expect": "The AI should call both hits false positives; with Didit's check off, the rule clears them and closes the case.",
     "kind": "passport", "name": "Sarah Louise Murphy", "nationality": "US", "gender": "F", "dob": "1991-03-14",
     "number": "X60442183", "address": "310 Maple Court, Columbus, OH 43215"},
    {"id": "pep-match", "title": "A politically exposed person", "group": "Watchlist",
     "shows": "The name and birth year match a city council member (PEP Level 3).",
     "expect": "A PEP record always goes to an analyst, whatever the AI says.",
     "kind": "passport", "name": "Veronica Teresa Cruz", "nationality": "US", "gender": "F", "dob": "1960-05-02",
     "number": "X31957740", "address": "905 Pine Street, Seattle, WA 98101"},
    {"id": "sanctions-match", "title": "A sanctions match, among namesakes", "group": "Watchlist",
     "shows": "The name and date of birth match a UN / MHA designated person; four others share the name.",
     "expect": "The AI weighs every hit; the sanctions record goes to an analyst.",
     "kind": "passport", "name": "Abdul Kareem Khan", "nationality": "IN", "gender": "M", "dob": "1988-12-19",
     "number": "Z4471902", "address": "12 Residency Road, Bengaluru, KA 560025"},
    {"id": "expired-passport", "title": "Expired passport", "group": "Rejected by itself",
     "shows": "The passport's expiry date has passed (only its date says so: no stamp).",
     "expect": "The expiry check finds it: rejected by itself, the customer told it expired (with rejection off on Settings: an analyst).",
     "kind": "passport", "name": "Oliver James Pemberton", "nationality": "GB", "gender": "M", "dob": "1979-08-23",
     "number": "548213097", "address": "14 Elm Grove, Bristol, BS6 6AH", "quality": "expired"},
    {"id": "mrz-mismatch", "title": "Printed date differs from the MRZ", "group": "Escalated to the PIC",
     "shows": "The printed date of birth is 02 NOV 1984; the machine-readable zone says 20 NOV 1984: a sign of tampering.",
     "expect": "The printed details differ from the MRZ, a fraud finding: escalated to the PIC with a suggested typology (with the client's process saying reject: rejected by itself; with rejection off: an analyst).",
     "kind": "passport", "name": "Hannah Grace Whitfield", "nationality": "US", "gender": "F", "dob": "1984-11-20",
     "printed_dob": "1984-11-02", "number": "X77120534", "address": "48 Willow Bend, Austin, TX 78701"},
    {"id": "screen-capture", "title": "A screenshot of a passport on a screen", "group": "Escalated to the PIC",
     "shows": "A passport open in a photo viewer, captured from the screen: window bar, taskbar, cursor. Not a photo of a document.",
     "expect": "The AI's image check sees a screen capture: escalated to the PIC, not screened, the customer told nothing yet; the "
               "PIC confirms it (Rejected, the customer told only that their identity could not be verified) or clears it.",
     "kind": "passport", "name": "Daniel James Whitford", "nationality": "GB", "gender": "M", "dob": "1987-09-14",
     "number": "531948276", "address": "14 Harrow Close, Leeds, LS6 2QT", "frame": "screen"},
    {"id": "under-age", "title": "Holder under the age limit", "group": "Needs a person",
     "shows": "The holder is 16; Settings warns under the age limit.",
     "expect": "The age check asks an analyst to look.",
     "kind": "passport", "name": "Lucas Andre Moreau", "nationality": "FR", "gender": "M", "age": 16, "valid_years": 5,
     "number": "19FR44821", "address": "8 Rue des Lilas, Lyon, 69003"},
    {"id": "blurred-photo", "title": "Blurred photo", "group": "Needs a person",
     "shows": "The whole card is out of focus, as a shaky phone photo is.",
     "expect": "The AI reports the blur and asks the customer for a new photo (with the request off on Settings: an analyst "
               "looks); on the case, send the sharp retake in the customer's place and it goes through the workflow.",
     "kind": "passport", "name": "Tomas Erik Lindqvist", "nationality": "SE", "gender": "M", "dob": "1992-06-05",
     "number": "91552038", "address": "Storgatan 21, Uppsala, 753 31", "quality": "blurred", "valid_years": 5},
    {"id": "not-an-id", "title": "Not an ID (a utility bill)", "group": "Needs a person",
     "shows": "An electricity bill sent where an ID was asked for.",
     "expect": "The AI says it is not an identity document: nobody is screened, and the AI asks the customer for a photo of "
               "the ID; the retake is the customer's passport.",
     "kind": "utility_bill", "name": "Priya Anjali Raghavan", "nationality": "IN", "gender": "F", "dob": "1993-01-28",
     "number": "", "address": "21 Lake View Apartments, Pune, MH 411001"},
    {"id": "number-reused", "title": "Another person with the clean passport's number", "group": "Needs a person",
     "shows": "The clean passport's number, X48213976, on another person's passport: one document, two people.",
     "expect": "Upload the clean passport first. This one then goes to an analyst under the context entry Seen in another "
               "application, naming the clean passport's case; that case is flagged too while it is open (closed, its page says so).",
     "kind": "passport", "name": "Marcus Lee Hollander", "nationality": "US", "gender": "M", "dob": "1983-02-11",
     "number": "X48213976", "address": "52 Cedar Ridge Drive, Denver, CO 80203"},
)
GROUPS = ("Passes", "Watchlist", "Rejected by itself", "Escalated to the PIC", "Needs a person")
IMAGES = Path(__file__).with_name("sample_images")


# All fourteen, in the Cases page's order: the four that pass, the three watchlist names, the three the AI
# rejects by itself, and the four a person or the customer takes over.
SHOWN = ("clean-passport", "driving-licence", "nebraska-id-card", "aadhaar-card", "adverse-media-dob-differs", "pep-match",
         "sanctions-match", "expired-passport", "mrz-mismatch", "screen-capture", "under-age", "blurred-photo", "not-an-id",
         "number-reused")


def get(sample_id):
    return next((s for s in SAMPLES if s["id"] == sample_id), None)


def shown():
    """The samples the Scan ID page shows."""
    return [get(i) for i in SHOWN]


def _years_before(day, n):
    """The same day n years earlier (28 February for a 29th)."""
    try:
        return day.replace(year=day.year - n)
    except ValueError:
        return day.replace(year=day.year - n, day=28)


def dates_of(s, today):
    """(issued, expires) a drawn passport prints: issued two years ago and
    running its country's span for the holder's age (10 years, or the
    sample's valid_years), expiring the day before the anniversary; an
    expired one lapsed 400 days ago. None for other documents."""
    if s.get("kind") != "passport":
        return None
    years = s.get("valid_years", 10)
    if s.get("quality") == "expired":
        expires = today - timedelta(days=400)
        return _years_before(expires + timedelta(days=1), years), expires
    issued = _years_before(today, 2)
    return issued, _years_before(issued, -years) - timedelta(days=1)


def _dob(s, today):
    if s.get("age"):
        try:
            return today.replace(year=today.year - s["age"]).isoformat()
        except ValueError:                           # 29 February
            return today.replace(year=today.year - s["age"], day=28).isoformat()
    return s["dob"]


def svg(sample_id, today=None):
    """The sample drawn, as SVG (for the page's thumbnails); None when there is
    no such sample, or it is a photo (see png)."""
    s = get(sample_id)
    if not s or s.get("image"):
        return None
    return _draw(s, today or date.today())


# The customer's answer, for the demo: when the AI asks for a new photo (fincrime/photo_request), the
# presenter sends this in the customer's place: the same person's ID, sharp, or the ID the bill was sent
# instead of. Not samples of their own: never on the Cases page, only on a case that asks for one.
RETAKES = {"blurred-photo": {"quality": "ok", "says": "a sharp photo of the same passport"},
           "not-an-id": {"kind": "passport", "number": "Z4821937", "valid_years": 10, "says": "a photo of the customer's passport"}}


def retake(sample_id):
    """The sample the customer sends back for `sample_id`, or None."""
    s, change = get(sample_id), RETAKES.get(sample_id)
    return dict(s, **change, id=sample_id + "-retake") if s and change else None


def retake_words(sample_id):
    """What the retake is, for the case page's button ("" when the sample has none)."""
    return (RETAKES.get(sample_id) or {}).get("says", "")


def retake_png(sample_id):
    """The retake as the image an upload would be (PNG); None when the sample has none."""
    s = retake(sample_id)
    return raster.svg_to_png(_draw(s, date.today()), zoom=1.5) if s else None


def _draw(s, today):
    dob = _dob(s, today)
    case = {"client": {"legal_name": s["name"], "nationality": s["nationality"], "gender": s["gender"], "dob": dob,
                       "id_number": s["number"], "address": s["address"]},
            "created_at": today.isoformat() + " 09:00:00",
            "documents": [{"kind": s["kind"], "quality": s.get("quality", "ok"), "side": "front", "stamp": False}]}
    when = dates_of(s, today)
    if when:                                          # a span the country issues, as the context layer's rules expect
        case["issue_date"], case["expiry_date"] = when[0].isoformat(), when[1].isoformat()
    out = svg_cards.render(case, case["documents"][0])
    if s.get("printed_dob"):                          # the printed date changed, the MRZ left as it was
        out = out.replace(svg_cards._long_date(dob), svg_cards._long_date(s["printed_dob"]), 1)
    if s.get("frame") == "screen":                    # the card as a screenshot of a photo viewer: not a photo of a document
        out = _on_screen(out, today)
    return out


def _on_screen(card, today):
    """The drawn card inside a desktop screenshot: a photo viewer's window
    (title bar, toolbar), the taskbar with its clock, and the mouse cursor."""
    head, rest = card.split(">", 1)
    head = re.sub(r'\s(?:width|height)="[^"]*"', "", head).replace(
        '<svg xmlns="http://www.w3.org/2000/svg"', '<svg x="300" y="160" width="680" height="467.5"', 1)
    inner = head + ">" + rest
    stamp = today.strftime("%d/%m/%Y")
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 800" width="1280" height="800" '
        'font-family="Segoe UI, Arial, sans-serif">'
        '<defs><linearGradient id="desk" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1f4e79"/>'
        '<stop offset="1" stop-color="#0b2540"/></linearGradient></defs>'
        '<rect width="1280" height="800" fill="url(#desk)"/>'
        '<rect x="150" y="56" width="980" height="652" rx="8" fill="#202020" stroke="#3a3a3a"/>'
        '<rect x="150" y="56" width="980" height="38" rx="8" fill="#2d2d2d"/><rect x="150" y="80" width="980" height="14" fill="#2d2d2d"/>'
        '<text x="170" y="80" font-size="14" fill="#e8e8e8">Photos - IMG_4471_passport.jpg</text>'
        '<text x="1010" y="81" font-size="16" fill="#cfcfcf">–</text><rect x="1050" y="69" width="12" height="12" fill="none" stroke="#cfcfcf"/>'
        '<text x="1094" y="81" font-size="16" fill="#cfcfcf">×</text>'
        '<rect x="150" y="94" width="980" height="40" fill="#262626"/>'
        '<text x="170" y="119" font-size="13" fill="#bdbdbd">See all photos    Edit    Rotate    Delete    Share</text>'
        '<text x="1010" y="119" font-size="13" fill="#bdbdbd">Zoom 100%</text>'
        + inner +
        '<rect x="0" y="752" width="1280" height="48" fill="#111a24"/>'
        '<rect x="18" y="764" width="10" height="10" fill="#4ea1f3"/><rect x="30" y="764" width="10" height="10" fill="#4ea1f3"/>'
        '<rect x="18" y="776" width="10" height="10" fill="#4ea1f3"/><rect x="30" y="776" width="10" height="10" fill="#4ea1f3"/>'
        '<rect x="70" y="762" width="260" height="26" rx="13" fill="#1e2a36"/>'
        '<text x="88" y="780" font-size="12" fill="#8fa3b5">Type here to search</text>'
        '<rect x="360" y="764" width="24" height="24" rx="4" fill="#f2b233"/><rect x="396" y="764" width="24" height="24" rx="4" fill="#2f80ed"/>'
        '<rect x="432" y="764" width="24" height="24" rx="4" fill="#27ae60"/><rect x="468" y="764" width="24" height="24" rx="4" fill="#9b51e0"/>'
        '<rect x="458" y="790" width="44" height="3" fill="#4ea1f3"/>'
        f'<text x="1190" y="772" font-size="12" fill="#e8e8e8" text-anchor="middle">14:32</text>'
        f'<text x="1190" y="789" font-size="11" fill="#e8e8e8" text-anchor="middle">{stamp}</text>'
        '<path d="M1040 560 L1040 592 L1048 585 L1054 599 L1059 597 L1053 583 L1064 583 Z" fill="#ffffff" stroke="#000000" stroke-width="1.5"/>'
        '</svg>')


@lru_cache(maxsize=32)
def _png(sample_id, day):
    s = get(sample_id)
    if s.get("image"):
        return (IMAGES / s["image"]).read_bytes()
    return raster.svg_to_png(svg(sample_id, date.fromisoformat(day)), zoom=1.5)


def png(sample_id):
    """The sample as the image an upload would be (PNG); None when there is no such sample."""
    return _png(sample_id, date.today().isoformat()) if get(sample_id) else None
