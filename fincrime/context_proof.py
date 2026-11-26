"""The proof set: does the context layer make the AI decide better? Six
made-up watchlist hits, each built so that its right answer turns on
something a context entry says, decided twice by the Settings model (once
without the context layer, once with it), as the Model evaluation page's
comparison does for the console's own hits.

The comparison on the console's own hits (run on 25 November 2026) changed
none of 8 suggestions: those hits were plain, and a strong model already
knows plain conventions. These six are not plain: each puts a convention
between the customer and the record (a reversed name order, a province
merged in July 2025, a father's initial, two surnames, an umlaut, a Jr and a
Sr a generation apart). A case is "right" when the suggestion is the one the
team would give. Each case names the entry that should decide it; a case
the model gets right both ways shows what the model already knew, and is
kept as a check that the context does not make it worse.

Nothing here calls a model: app.py runs it (paid, two calls a case) when
the QC lead asks. The people and records are made up; no case is in the
1,000-case file.
"""
from fincrime import context_eval

SCOPE = "proof"


def _who(name, dob, nationality, country, doc="Passport", place="", address="", surname="", given="", number=""):
    return {"name": name, "surname": surname, "given_names": given, "dob": dob, "sex": "", "nationality": nationality,
            "issuing_country": country, "place_of_birth": place, "address": address, "father_or_spouse_name": "",
            "document_type": doc, "document_number": number, "mrz1": ""}


def _hit(uid, name, dob_text, places, category, narrative, score):
    return {"uid": uid, "name": name, "aka": [], "dob_text": dob_text, "places": places, "category": category,
            "narrative": narrative, "score": score, "strength": "Strong" if score >= 90 else "Medium" if score >= 80 else "Weak",
            "source": "stand-in", "dob_result": "", "country_result": ""}


CASES = (
    {"id": "vnm-merged-province", "entry": "addresses-vnm", "answer": "Possible match",
     "why": "Vinh Phuc province was merged into Phu Tho on 1 July 2025: the record's old province and the ID's new one are the same place.",
     "who": _who("NGUYEN THI HOA", "1979-08-12", "VNM", "Vietnam", "National ID card", "Vinh Phuc",
                 "Thon 3, xa Tam Duong, tinh Phu Tho", "NGUYEN", "THI HOA", "026179004512"),
     "hit": _hit("PROOF-01", "NGUYEN, Thi Hoa", "1979", "Tam Duong district, Vinh Phuc province, Vietnam", "Adverse Media - Fraud",
                 "Charged in 2023 in Vinh Phuc province with running a fraudulent investment scheme.", 100)},
    {"id": "vnm-name-order", "entry": "names-vietnamese", "answer": "True match",
     "why": "A Vietnamese name is family name first; a record written the Western way puts it last: the same name.",
     "who": _who("TRAN VAN MINH", "1990-02-03", "VNM", "Vietnam", "Passport", "Ha Noi", "", "TRAN", "VAN MINH", "C4410293"),
     "hit": _hit("PROOF-02", "Minh Van TRAN", "03 Feb 1990", "Hanoi, Vietnam", "PEP - Local government",
                 "Deputy chairman of a district people's committee in Hanoi since 2021.", 82)},
    {"id": "hispanic-two-surnames", "entry": "names-hispanic", "answer": "True match",
     "why": "María José García López: García is her first surname; a record keeping only the first surname is the same name.",
     "who": _who("MARIA JOSE GARCIA LOPEZ", "1984-06-21", "MEX", "Mexico", "Passport", "Guadalajara", "", "GARCIA LOPEZ", "MARIA JOSE",
                 "G41820933"),
     "hit": _hit("PROOF-03", "Maria Garcia", "21 Jun 1984", "Guadalajara, Jalisco, Mexico", "Sanctions",
                 "Designated in 2024 for laundering proceeds for a Jalisco trafficking network.", 74)},
    {"id": "indian-initial", "entry": "names-indian", "answer": "True match",
     "why": "In Tamil Nadu the initial stands for the father's name: K. Selvaraj is Selvaraj, son of Krishnan.",
     "who": _who("K SELVARAJ", "1975-11-30", "IND", "India", "Passport", "Chennai", "", "SELVARAJ", "K", "T8812044"),
     "hit": _hit("PROOF-04", "Selvaraj Krishnan", "30/11/1975", "Chennai, Tamil Nadu, India", "PEP - Local government",
                 "Ward councillor, Greater Chennai Corporation, 2016 to 2022.", 71)},
    {"id": "german-umlaut", "entry": "names-european", "answer": "True match",
     "why": "Ü is written UE in an MRZ and in many records: Müller and Mueller are the same name.",
     "who": _who("JÜRGEN MÜLLER", "1968-02-14", "DEU", "Germany", "National ID card", "München", "", "MÜLLER", "JÜRGEN", "L01X00T47"),
     "hit": _hit("PROOF-05", "Juergen MUELLER", "14 Feb 1968", "Munich, Bavaria, Germany", "Adverse Media - Financial crime",
                 "Convicted in 2022 of VAT fraud through a Munich car dealership.", 83)},
    {"id": "jr-sr", "entry": "names-western", "answer": "False positive",
     "why": "Jr and Sr tell a son from his father: the record is the father, born a generation earlier.",
     "who": _who("ROBERT JAMES WILLIAMS JR", "1990-05-01", "USA", "United States", "Passport", "Houston, Texas", "", "WILLIAMS JR",
                 "ROBERT JAMES", "X52018837"),
     "hit": _hit("PROOF-06", "Robert James Williams Sr", "1962", "Houston, Texas, United States", "Adverse Media - Fraud",
                 "Indicted in 2021 for a Houston roofing insurance fraud.", 92)},
)


def get(case_id):
    return next((c for c in CASES if c["id"] == case_id), None)


def pairs():
    """The cases as the comparison takes them: (a case-like record, a hit)."""
    return [({"id": "PROOF-" + c["id"], "proof": c}, c["hit"]) for c in CASES]


def estimate(model):
    return context_eval.estimate([(None, c["hit"]) for c in CASES], model)


def new_run(run_id, model, sop, version, actor, at):
    rows = [{"case": "PROOF-" + c["id"], "proof": c["id"], "uid": c["hit"]["uid"], "name": c["hit"]["name"],
             "category": c["hit"]["category"], "subject": c["who"]["name"], "answer": c["answer"], "entry": c["entry"],
             "why": c["why"], "without": None, "with": None} for c in CASES]
    return {"id": run_id, "at": at, "by": actor, "status": "running", "model": model["id"], "model_label": model["label"],
            "sop": sop["version"], "context": version, "scope": SCOPE, "rows": rows, "cost": 0.0, "done_at": ""}


def verdict(run):
    """What a proof run shows: right without and with, and the cases the
    context put right (or wrong)."""
    m = context_eval.summary(run)
    done = [r for r in run["rows"] if (r["without"] or {}).get("status") == "done" and (r["with"] or {}).get("status") == "done"]
    fixed = [r["proof"] for r in done if r["without"]["suggested"] != r["answer"] and r["with"]["suggested"] == r["answer"]]
    broke = [r["proof"] for r in done if r["without"]["suggested"] == r["answer"] and r["with"]["suggested"] != r["answer"]]
    return dict(m, fixed=fixed, broke=broke)
