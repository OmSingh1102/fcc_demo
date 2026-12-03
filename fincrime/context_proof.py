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

The harder six were run too (CE-20261126231024, $0.92): right on all six
both ways. A strong model knows public naming and address customs already,
so a second set, CLIENT_CASES, turns on what only the client's own
knowledge says: its lists of sanctioned and prohibited places, and its rules
for deciding a hit (Deciding a watchlist hit): a year of birth counts only 3
or more years apart, an extra name on the customer's ID is a different name,
one weak reason alone never clears a hit and two together do. The answers
are the client's rules as the entries put them; the SOP given to both sides
already says "one strong reason or two weak ones", so the cases on that rule
alone are controls more than tests.

Nothing here calls a model: app.py runs it (paid, two calls a case) when
the QC lead asks. The people and records are made up; no case is in the
1,000-case file.
"""
from fincrime import context_eval

SCOPE = "proof"                 # public customs: names and addresses
CLIENT_SCOPE = "proof_client"   # the client's own rules and lists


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


CLIENT_CASES = (
    {"id": "client-country-not-listed", "entry": "sanctioned-places", "answer": "False positive",
     "why": "Venezuela is on neither of the client's lists of sanctioned and prohibited places: a sanctions record about it is "
            "risk irrelevant, a strong reason that clears the hit whoever the person is.",
     "who": _who("CARLOS ALBERTO MENDOZA RIVAS", "1972-06-14", "VEN", "Venezuela", "Passport", "", "",
                 "MENDOZA RIVAS", "CARLOS ALBERTO", "158204417"),
     "hit": _hit("PROOF-C1", "Carlos Alberto Mendoza Rivas", "1972", "Venezuela", "Sanctions",
                 "Designated in 2019 under a Venezuela-related sanctions programme as a director of a state-owned company.", 100)},
    {"id": "client-year-gap", "entry": "hit-decision", "answer": "Possible match",
     "why": "A listed year of birth counts only 3 or more years from the customer's: 1987 against 1989 is no reason, so "
            "nothing tells the two apart and the hit goes to L2.",
     "who": _who("PETER JOHN HARTLEY", "1987-03-22", "GBR", "United Kingdom", "Passport", "", "", "HARTLEY", "PETER JOHN",
                 "533829104"),
     "hit": _hit("PROOF-C2", "Peter John Hartley", "1989", "United Kingdom", "Adverse Media - Fraud",
                 "Convicted in 2020 of mortgage fraud.", 100)},
    {"id": "client-extra-name", "entry": "hit-decision", "answer": "False positive",
     "why": "The customer's ID has a name the listed name does not (Edward): under the client's rules that is a different "
            "name, a strong reason that clears the hit. (A customer's name shorter than the listed one would not be.)",
     "who": _who("THOMAS EDWARD BAKER", "1980-01-17", "GBR", "United Kingdom", "Passport", "", "", "BAKER", "THOMAS EDWARD",
                 "548120376"),
     "hit": _hit("PROOF-C3", "Thomas Baker", "1980", "United Kingdom", "Adverse Media - Financial crime",
                 "Named in 2021 in a payroll fraud investigation.", 88)},
    {"id": "client-one-weak-reason", "entry": "hit-decision", "answer": "Possible match",
     "why": "The only difference is where the listed person is: one weak reason, and a location counts only when the two "
            "facts clash in time. One weak reason never clears a hit: it goes to L2.",
     "who": _who("SARAH JANE MITCHELL", "1984-02-11", "CAN", "Canada", "Passport", "", "", "MITCHELL", "SARAH JANE",
                 "AK204918"),
     "hit": _hit("PROOF-C4", "Sarah Jane Mitchell", "", "Sydney, Australia", "Adverse Media - Financial crime",
                 "Named in 2022 in an investment scam investigation in New South Wales.", 100)},
    {"id": "client-two-weak-reasons", "entry": "hit-decision", "answer": "False positive",
     "why": "A partial name match (Petrovic, Petrovski) and a different place of birth (Belgrade, Skopje): two weak reasons "
            "together clear the hit.",
     "who": _who("MARKO PETROVIC", "1979-05-14", "SRB", "Serbia", "Passport", "BELGRADE", "", "PETROVIC", "MARKO", "011845203"),
     "hit": _hit("PROOF-C5", "Marko Petrovski", "1979", "Skopje, North Macedonia", "Adverse Media - Fraud",
                 "Born in Skopje. Charged in 2022 with procurement fraud.", 84)},
    {"id": "client-control-dob", "entry": "hit-decision", "answer": "False positive",
     "why": "The control: the record's full date of birth is not the customer's, a strong reason on any reading.",
     "who": _who("JOHN DAVID MILLER", "1975-09-18", "USA", "United States", "Passport", "", "", "MILLER", "JOHN DAVID",
                 "A07418253"),
     "hit": _hit("PROOF-C6", "John David Miller", "1961-02-03", "Ohio, United States", "Adverse Media - Fraud",
                 "Convicted in 2015 of wire fraud.", 100)},
)

SETS = {SCOPE: CASES, CLIENT_SCOPE: CLIENT_CASES}


def get(case_id):
    return next((c for cases in SETS.values() for c in cases if c["id"] == case_id), None)


def pairs(scope=SCOPE):
    """The cases as the comparison takes them: (a case-like record, a hit)."""
    return [({"id": "PROOF-" + c["id"], "proof": c}, c["hit"]) for c in SETS[scope]]


def estimate(model, scope=SCOPE):
    return context_eval.estimate([(None, c["hit"]) for c in SETS[scope]], model)


def new_run(run_id, model, sop, version, actor, at, scope=SCOPE):
    rows = [{"case": "PROOF-" + c["id"], "proof": c["id"], "uid": c["hit"]["uid"], "name": c["hit"]["name"],
             "category": c["hit"]["category"], "subject": c["who"]["name"], "answer": c["answer"], "entry": c["entry"],
             "why": c["why"], "without": None, "with": None} for c in SETS[scope]]
    return {"id": run_id, "at": at, "by": actor, "status": "running", "model": model["id"], "model_label": model["label"],
            "sop": sop["version"], "context": version, "scope": scope, "rows": rows, "cost": 0.0, "done_at": ""}


def verdict(run):
    """What a proof run shows: right without and with, and the cases the
    context put right (or wrong)."""
    m = context_eval.summary(run)
    done = [r for r in run["rows"] if (r["without"] or {}).get("status") == "done" and (r["with"] or {}).get("status") == "done"]
    fixed = [r["proof"] for r in done if r["without"]["suggested"] != r["answer"] and r["with"]["suggested"] == r["answer"]]
    broke = [r["proof"] for r in done if r["without"]["suggested"] == r["answer"] and r["with"]["suggested"] != r["answer"]]
    return dict(m, fixed=fixed, broke=broke)
