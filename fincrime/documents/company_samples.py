"""Sample company documents for the KYB demo: made-up company register
extracts, drawn as SVG with a SPECIMEN watermark and "Not a real document",
laid out the way a registry's company overview is (the company, its
officers, its persons with significant control). The owners are the
holders of the console's sample IDs (documents/samples), so each owner's ID
can be sent from the business page in the demo.

  kyb-northwind    an active company, two owners over 25%: both IDs needed
  kyb-harbourline  one owner, 75% or more, whose name is on the watchlist
                   (the sanctions sample's holder)
  kyb-brightwater  a dissolved company: the status check fails

Nothing here is a real company; the numbers fit the UK format and belong to
no company the demo knows of.
"""
from functools import lru_cache
from xml.sax.saxutils import escape

from fincrime.documents import raster

SAMPLES = (
    {"id": "kyb-northwind", "title": "An active company with two owners",
     "shows": "Two owners over 25%: both must send an ID; the owners are the clean passport's and the US licence's holders.",
     "name": "NORTHWIND TRADING LTD", "number": "15234567", "status": "Active", "incorporated": "3 March 2023",
     "type": "Private limited Company", "office": "4 Canal Wharf, Leeds, England, LS11 5PS",
     "nature": "46900 - Non-specialised wholesale trade",
     "officers": [("CASTELLANO, Elena Marie", "Director", "April 1989", "American"),
                  ("ASHFORD, Daniel Robert", "Director", "September 1986", "American")],
     "pscs": [("Ms Elena Marie Castellano", "April 1989", "American", "Ownership of shares - more than 50% but less than 75%"),
              ("Mr Daniel Robert Ashford", "September 1986", "American", "Ownership of shares - more than 25% but not more than 50%")]},
    {"id": "kyb-harbourline", "title": "One owner, on the watchlist by name",
     "shows": "The owner's name is screened straight from the register and hits the stand-in's sanctions record.",
     "name": "HARBOURLINE LOGISTICS LTD", "number": "14876203", "status": "Active", "incorporated": "19 May 2022",
     "type": "Private limited Company", "office": "Unit 7, Dockside Park, Southampton, England, SO14 3TJ",
     "nature": "52290 - Other transportation support activities",
     "officers": [("KHAN, Abdul Kareem", "Director", "December 1988", "Indian")],
     "pscs": [("Mr Abdul Kareem Khan", "December 1988", "Indian", "Ownership of shares - 75% or more")]},
    {"id": "kyb-brightwater", "title": "A dissolved company",
     "shows": "The status says Dissolved: a company that no longer exists cannot be onboarded.",
     "name": "BRIGHTWATER SUPPLIES LTD", "number": "11873420", "status": "Dissolved on 14 June 2024", "incorporated": "8 March 2019",
     "type": "Private limited Company", "office": "22 Mill Street, Bristol, England, BS1 6HU",
     "nature": "47190 - Other retail sale in non-specialised stores",
     "officers": [("MURPHY, Sarah Louise", "Director", "March 1991", "American")],
     "pscs": [("Ms Sarah Louise Murphy", "March 1991", "American", "Ownership of shares - 75% or more")]},
)


def get(sample_id):
    return next((s for s in SAMPLES if s["id"] == sample_id), None)


def _t(x, y, text, size=15, weight="400", fill="#1f2933", anchor="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">'
            f'{escape(text)}</text>')


def svg(sample_id):
    """The extract drawn, as SVG; None when there is no such sample."""
    s = get(sample_id)
    if not s:
        return None
    w, out, y = 1000, [], 0
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} 1320" width="{w}" height="1320" '
               'font-family="Arial, Helvetica, sans-serif">')
    out.append(f'<rect width="{w}" height="1320" fill="#ffffff"/>')
    out.append(f'<rect width="{w}" height="96" fill="#1f3a4d"/>')
    out.append(_t(48, 58, "COMPANY REGISTER", 30, "700", "#ffffff"))
    out.append(_t(952, 58, "Registrar of Companies (specimen)", 16, "400", "#ffffff", "end"))
    out.append(_t(48, 150, s["name"], 30, "700"))
    out.append(_t(48, 184, f"Company number {s['number']}", 18, "700", "#505a5f"))
    y = 236
    out.append(f'<rect x="48" y="{y - 26}" width="904" height="3" fill="#2b5c8a"/>')
    for label, value in (("Registered office address", s["office"]), ("Company status", s["status"]),
                         ("Company type", s["type"]), ("Incorporated on", s["incorporated"]),
                         ("Nature of business (SIC)", s["nature"])):
        out.append(_t(48, y, label, 15, "700", "#505a5f"))
        out.append(_t(48, y + 24, value, 19, "400", "#b10e1e" if label == "Company status" and value != "Active" else "#0b0c0c"))
        y += 64
    y += 16
    out.append(_t(48, y, "Officers", 24, "700"))
    y += 12
    for name, role, born, nat in s["officers"]:
        out.append(f'<rect x="48" y="{y + 10}" width="904" height="1" fill="#b1b4b6"/>')
        out.append(_t(48, y + 42, name, 19, "700", "#2b5c8a"))
        out.append(_t(48, y + 70, f"Role  {role}", 15, "400", "#0b0c0c"))
        out.append(_t(330, y + 70, f"Date of birth  {born}", 15, "400", "#0b0c0c"))
        out.append(_t(640, y + 70, f"Nationality  {nat}", 15, "400", "#0b0c0c"))
        y += 84
    y += 44
    out.append(_t(48, y, "Persons with significant control", 24, "700"))
    y += 12
    for name, born, nat, nature in s["pscs"]:
        out.append(f'<rect x="48" y="{y + 10}" width="904" height="1" fill="#b1b4b6"/>')
        out.append(_t(48, y + 42, name, 19, "700", "#2b5c8a"))
        out.append(_t(48, y + 70, f"Date of birth  {born}", 15, "400", "#0b0c0c"))
        out.append(_t(330, y + 70, f"Nationality  {nat}", 15, "400", "#0b0c0c"))
        out.append(_t(48, y + 96, f"Nature of control  {nature}", 15, "400", "#0b0c0c"))
        y += 112
    out.append('<g transform="rotate(-30 500 700)" opacity="0.13">' + _t(500, 720, "SPECIMEN", 150, "700", "#b10e1e", "middle") + "</g>")
    out.append(f'<rect x="0" y="1262" width="{w}" height="58" fill="#f3f2f1"/>')
    out.append(_t(48, 1297, "Not a real document: a made-up company drawn for the demo.", 16, "700", "#b10e1e"))
    out.append("</svg>")
    return "".join(out)


@lru_cache(maxsize=8)
def png(sample_id):
    """The extract as the image an upload would be (PNG); None when there is no such sample."""
    drawn = svg(sample_id)
    return raster.svg_to_png(drawn, zoom=1.0) if drawn else None
