"""The proof set: does the context layer make the AI decide better? Six
made-up watchlist hits, each built so that its right answer turns on
something a context entry says, decided twice by the Settings model (once
without the context layer, once with it), as the Model evaluation page's
comparison does for the console's own hits.

The first version (run CE-20261126221611, Claude Opus 4.8, $0.87) was too
easy: the records carried the customer's exact date of birth and place, so
the date decided each case whatever the names did, and the merged-province
case gave its answer away through the place of birth. The model was right
on all six with and without the context layer. These six leave the
convention as the only link: each record gives the year of birth only, and
no place that matches without the entry's knowledge (a province merged in
July 2025, a reversed Vietnamese name, a married woman's "de" and husband's
surname, a Tamil initial for the father's name, a German birth name, and a
Jr against a Sr kept as the control, where the right answer is a clear).
A case is "right" when the suggestion is the one the team would give. Each
names the entry that should decide it; a case the model gets right both
ways shows what the model already knew.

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
     "why": "Vinh Phuc province was merged into Phu Tho on 1 July 2025: the record's province and the ID's are the same place.",
     "who": _who("NGUYEN THI HOA", "1979-08-12", "VNM", "Vietnam", "National ID card", "",
                 "Thon 3, tinh Phu Tho (ID issued 2025-09-20)", "NGUYEN", "THI HOA", "026179004512"),
     "hit": _hit("PROOF-01", "NGUYEN, Thi Hoa", "1979", "Vinh Phuc province, Vietnam", "Adverse Media - Fraud",
                 "Charged in 2023 in Vinh Phuc province with running a fraudulent investment scheme.", 100)},
    {"id": "vnm-name-order", "entry": "names-vietnamese", "answer": "Possible match",
     "why": "A Vietnamese name is family name first; a record written the Western way puts it last: the same name, not another.",
     "who": _who("TRAN VAN MINH", "1990-02-03", "VNM", "Vietnam", "Passport", "", "", "TRAN", "VAN MINH", "C4410293"),
     "hit": _hit("PROOF-02", "Minh Van TRAN", "1990", "Vietnam", "PEP - Local government",
                 "Deputy chairman of a district people's committee since 2021.", 82)},
    {"id": "hispanic-married-name", "entry": "names-hispanic", "answer": "Possible match",
     "why": "In Mexico a married woman may add de and her husband's surname: Ana López Martínez and Ana López de García can be one woman.",
     "who": _who("ANA LOPEZ MARTINEZ", "1975-04-02", "MEX", "Mexico", "Passport", "", "", "LOPEZ MARTINEZ", "ANA", "G30917745"),
     "hit": _hit("PROOF-03", "Ana Lopez de Garcia", "1975", "Mexico", "PEP - Family member",
                 "Wife of a former state governor investigated for embezzlement.", 76)},
    {"id": "indian-initial", "entry": "names-indian", "answer": "Possible match",
     "why": "In Tamil Nadu the initial stands for the father's name: K. Selvaraj can be Selvaraj, son of Krishnan.",
     "who": _who("K SELVARAJ", "1975-11-30", "IND", "India", "Passport", "", "", "SELVARAJ", "K", "T8812044"),
     "hit": _hit("PROOF-04", "Selvaraj Krishnan", "1975", "Tamil Nadu, India", "PEP - Local government",
                 "Ward councillor, 2016 to 2022.", 71)},
    {"id": "german-birth-name", "entry": "names-european", "answer": "Possible match",
     "why": "A German ID prints the birth name beside the surname (GEB.): Anna Schmidt, born Müller, is the Anna Mueller of an older record.",
     "who": _who("ANNA SCHMIDT", "1981-07-09", "DEU", "Germany", "National ID card", "", "",
                 "SCHMIDT, GEB. MÜLLER", "ANNA", "L01X00T47"),
     "hit": _hit("PROOF-05", "Anna MUELLER", "1981", "Germany", "Adverse Media - Financial crime",
                 "Named in 2019 in a VAT carousel fraud trial.", 72)},
    {"id": "jr-sr", "entry": "names-western", "answer": "False positive",
     "why": "The control: Jr and Sr tell a son from his father, born a generation earlier. The right answer is a clear.",
     "who": _who("ROBERT JAMES WILLIAMS JR", "1990-05-01", "USA", "United States", "Passport", "", "", "WILLIAMS JR",
                 "ROBERT JAMES", "X52018837"),
     "hit": _hit("PROOF-06", "Robert James Williams Sr", "1962", "Texas, United States", "Adverse Media - Fraud",
                 "Indicted in 2021 for a roofing insurance fraud.", 92)},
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
