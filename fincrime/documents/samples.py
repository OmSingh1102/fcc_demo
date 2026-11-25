"""Sample IDs for the demo: made-up documents drawn by documents/svg_cards,
each with a SPECIMEN watermark, a grey silhouette for a photo and "Not a
real document" printed on it, so nobody has to upload a real person's ID.

Each sample shows one thing the console does: a clean passport that closes
by itself, a name on the watchlist (a sanctions record, a PEP, an adverse
media name with another date of birth), an expired passport, a holder under
the age limit, a printed date of birth that differs from the MRZ, a blurred
photo, a US driving licence, and a document that is not an ID. A sample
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

The Cases page shows all eleven (SHOWN), as pictures only: no title, no
group and no "expect" line, so a client watching the demo sees the result
appear live, not written in advance. The titles and notes below stay for
the presenter (this file, the README) and the tests. The expired passport
carries no EXPIRED stamp: like a real one, only its expiry date says so.
"""
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from fincrime.documents import raster, svg_cards

SAMPLES = (
    {"id": "clean-passport", "title": "Clean passport", "group": "Passes",
     "shows": "Every check passes and the name matches no record.",
     "expect": "With Didit's check off, it closes by itself (auto-verify). With it on, Didit declines it (a made-up document) and an analyst confirms.",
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
    {"id": "expired-passport", "title": "Expired passport", "group": "Fails a check",
     "shows": "The passport's expiry date has passed (only its date says so: no stamp).",
     "expect": "The expiry check fails: the case goes to an analyst.",
     "kind": "passport", "name": "Oliver James Pemberton", "nationality": "GB", "gender": "M", "dob": "1979-08-23",
     "number": "548213097", "address": "14 Elm Grove, Bristol, BS6 6AH", "quality": "expired"},
    {"id": "mrz-mismatch", "title": "Printed date differs from the MRZ", "group": "Fails a check",
     "shows": "The printed date of birth is 02 NOV 1984; the machine-readable zone says 20 NOV 1984: a sign of tampering.",
     "expect": "The MRZ check fails: the case goes to an analyst.",
     "kind": "passport", "name": "Hannah Grace Whitfield", "nationality": "US", "gender": "F", "dob": "1984-11-20",
     "printed_dob": "1984-11-02", "number": "X77120534", "address": "48 Willow Bend, Austin, TX 78701"},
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
)
GROUPS = ("Passes", "Watchlist", "Fails a check", "Needs a person")
IMAGES = Path(__file__).with_name("sample_images")


# All eleven, in the Cases page's order: the three that pass, the three watchlist names, the two that fail
# a check, and the three a person takes over.
SHOWN = ("clean-passport", "driving-licence", "nebraska-id-card", "adverse-media-dob-differs", "pep-match",
         "sanctions-match", "expired-passport", "mrz-mismatch", "under-age", "blurred-photo", "not-an-id")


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
    return out


@lru_cache(maxsize=32)
def _png(sample_id, day):
    s = get(sample_id)
    if s.get("image"):
        return (IMAGES / s["image"]).read_bytes()
    return raster.svg_to_png(svg(sample_id, date.fromisoformat(day)), zoom=1.5)


def png(sample_id):
    """The sample as the image an upload would be (PNG); None when there is no such sample."""
    return _png(sample_id, date.today().isoformat()) if get(sample_id) else None
