"""The context layer (fincrime/context.py and its pages): every entry file
parses, an entry's header is checked in words a QC lead can act on, a read
matches its document's entry and its country's names and addresses, the
checks hold a document to its entry's rules (number format, Verhoeff check
digit, validity), the AI reading an ID and the AI deciding a hit are given
it, the drawn sample IDs obey it, and the QC lead saves a new version or a
new entry that the next read uses. No network: the model call is stood in
for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_context
"""
import os
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-context-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, id_screening  # noqa: E402
from fincrime.documents import id_scan, samples  # noqa: E402

GOOD = ("---\ntitle: Singapore passport\nkind: document\ncountries: SGP\ndocument: Passport\nused_by: reader, decision, checks\n"
        "reader_note: number of a letter, 7 digits and a letter; runs 10 years.\nnumber_format: [A-Z][0-9]{7}[A-Z]\n"
        "number_note: a letter, 7 digits and a letter\nvalid_years: 5, 10\n---\n## Rules\n- Adults: 10 years; under 16: 5 years.\n")


def a_read(doc="Passport", country="India", **fields):
    f = {k: "" for k, _ in id_scan.FIELDS}
    f.update(full_name="ASHISH UPADHYAY", date_of_birth="1962-06-29", nationality="IND", document_number="S3321051")
    f.update(fields)
    return {"document_type": doc, "issuing_country": country, "readable": True, "problems": [], "fields": f,
            "mrz": [], "uncertain": [], "note": ""}


def rule_row(read, **kw):
    return next(c for c in id_scan.checks(read, **kw) if c["label"] == id_scan.CONTEXT_CHECK)


class EntryTests(unittest.TestCase):

    def setUp(self):
        ctx.load()

    def test_every_file_parses_and_says_what_it_covers(self):
        files = sorted(p.stem for p in ctx.DIR.glob("*.md"))
        self.assertEqual(sorted(ctx.STATE["entries"]), files)
        self.assertGreaterEqual(len(files), 20)
        self.assertEqual(ctx.version(), "C1")
        for e in ctx.entries():
            self.assertTrue(e["title"] and e["kind"] in dict(ctx.KINDS) and e["used_by"], e["id"])
        cov = ctx.coverage()
        self.assertEqual([r["code"] for r in cov["documents"]], ["IND", "USA", "FRA", "DEU", "GBR", "VNM", "AUS", "CAN", "SWE"])
        india = cov["documents"][0]
        self.assertEqual(([d for d, _ in india["documents"]], india["names"]["id"], india["addresses"]["id"]),
                         (["Aadhaar card", "Passport", "PAN card"], "names-indian", "addresses-ind"))
        self.assertGreater(cov["names_countries"], 40)

    def test_every_country_a_customer_can_come_from_is_covered(self):
        cov = ctx.coverage()
        inhabited = [c for c in ctx.COUNTRIES if c not in ctx.UNINHABITED]
        self.assertGreaterEqual(len(ctx.COUNTRIES), 249)                     # all of ISO 3166-1, and Kosovo
        self.assertEqual((cov["covered"], cov["missing"]), (len(inhabited), []))
        for kind in ("names", "addresses"):                                   # one entry of each per country, never two
            for code in inhabited:
                self.assertEqual(len([e for e in ctx.entries(kind) if code in e["countries"]]), 1, (kind, code))
        for doc in ("Passport", "National ID card", "Driving licence", "Residence permit"):
            found = ctx.document_entries(doc, "Kenya")
            self.assertEqual([e["countries"] for e in found], [["*"]], doc)
        self.assertEqual({e["id"] for e in cov["general"]},
                         {"passport-icao", "national-id-any", "drivers-licence-any", "residence-permit-any"})
        self.assertEqual([ctx.get(eid)["rejects_on"] for eid in ("national-id-any", "drivers-licence-any", "residence-permit-any")],
                         [["expired", "mrz_differs", "image_signs"], ["expired", "image_signs"],
                          ["expired", "mrz_differs", "image_signs"]])                 # what Settings rejected them on before
        self.assertEqual(ctx.decision_entry(a_read("National ID card", country="France", nationality="FRA"))["id"],
                         "national-id-fra")                                   # a country's own entry comes first
        poland = ctx.matched({"document_type": "National ID card", "issuing_country": "Poland", "fields": {"nationality": "Polish"}})
        self.assertEqual([e["id"] for e in poland], ["national-id-any", "names-central-european", "addresses-europe-more",
                                                     "lessons-screening"])

    def test_a_header_that_will_not_do_says_why(self):
        self.assertEqual(ctx.parse(GOOD, "passport-sgp")["valid_years"], [(5.0, 5.0), (10.0, 10.0)])
        for text, words in (("no header at all, just some words about passports", "three dashes"),
                            (GOOD.replace("kind: document", "kind: rumour"), "kind is one of"),
                            (GOOD.replace("countries: SGP", "countries: XYZ"), "XYZ is not a three-letter"),
                            (GOOD.replace("document: Passport", "document: Library card"), "not a type the reader returns"),
                            (GOOD.replace("[A-Z][0-9]{7}[A-Z]", "[A-Z"), "not a valid pattern"),
                            (GOOD.replace("valid_years: 5, 10", "valid_years: ten"), "valid_years"),
                            (GOOD.replace("used_by: reader, decision, checks", "used_by: reader"), "add checks to used_by"),
                            (GOOD.replace("colour: red", "").replace("title:", "colour: red\ntitle:"), "each line is one of"),
                            (GOOD.split("## Rules")[0] + "short", "a few lines at least")):
            with self.assertRaises(ValueError) as err:
                ctx.parse(text, "x")
            self.assertIn(words, str(err.exception))

    def test_a_country_as_a_document_prints_it(self):
        for text, code in (("United States (Nebraska)", "USA"), ("INDIAN", "IND"), ("British Citizen", "GBR"), ("GBR", "GBR"),
                           ("Viet Nam", "VNM"), ("D", "DEU"), ("Narnia", ""), ("", ""), ("Kenya", "KEN"), ("Türkiye", "TUR"),
                           ("Turkey", "TUR"), ("Cote d'Ivoire", "CIV"), ("Georgia", "GEO"), ("United States (Georgia)", "USA"),
                           ("Dominican", "DOM"), ("Congo", "COG"), ("DR Congo", "COD"), ("RKS", "XKX"),
                           # the formal names ISO gives, as an ID or a record prints them
                           ("REPUBLIC OF KENYA", "KEN"), ("Federal Republic of Germany", "DEU"), ("Korea, Republic of", "KOR"),
                           ("Korea, Democratic People's Republic of", "PRK"), ("Republic of China (Taiwan)", "TWN"),
                           ("People's Republic of China", "CHN"), ("Republic of the Congo", "COG"),
                           ("Congo, The Democratic Republic of the", "COD"),
                           ("United Kingdom of Great Britain and Northern Ireland", "GBR")):
            self.assertEqual(ctx.country(text), code, text)
        self.assertEqual(len(ctx.FORMAL), 158)                 # the formal names of 158 countries

    def test_a_read_matches_its_document_then_its_names_and_addresses(self):
        us = a_read(country="United States of America", nationality="USA")
        self.assertEqual([e["id"] for e in ctx.matched(us)], ["passport-usa", "passport-icao", "names-western", "addresses-usa",
                                                          "lessons-screening"])
        self.assertEqual([e["id"] for e in ctx.matched(a_read("Aadhaar card"))], ["aadhaar-ind", "names-indian", "addresses-ind",
                                                                                    "lessons-screening"])
        self.assertEqual([e["id"] for e in ctx.matched(a_read(country="Japan", nationality="JPN"))],
                         ["passport-icao", "names-east-asian", "addresses-east-asia", "lessons-screening"])
        self.assertEqual(ctx.matched(a_read("Not an identity document")), [])
        self.assertEqual(ctx.rules_entry(us)["id"], "passport-usa")
        self.assertIsNone(ctx.rules_entry(a_read(country="Japan", nationality="JPN")))    # the every-country entry gives no rules


class CheckTests(unittest.TestCase):

    def setUp(self):
        ctx.load()

    def test_the_verhoeff_digit_is_the_published_one(self):
        for number, ok in (("2363", True), ("2364", False), ("1428570", True), ("1428571", False), ("234567890124", True)):
            self.assertEqual(ctx.verhoeff_ok(number), ok, number)

    def test_a_document_is_held_to_its_entrys_rules(self):
        row = rule_row(a_read(date_of_issue="2020-01-01", date_of_expiry="2029-12-31"))
        self.assertEqual(row["state"], "ok")
        self.assertIn("Fits an Indian passport: number format, validity period (context C1)", row["detail"])
        bad = rule_row(a_read(document_number="123456789"))
        self.assertEqual(bad["state"], "warn")                                           # Check by default: a person looks
        self.assertIn("not in an Indian passport's format: a letter and 7 digits", bad["detail"])
        span = rule_row(a_read(date_of_issue="2020-01-01", date_of_expiry="2027-01-01"))
        self.assertIn("(7.0 years): an Indian passport runs 0 to 5 or 10 years", span["detail"])
        self.assertEqual(rule_row(a_read("Aadhaar card", document_number="2345 6789 0124"))["state"], "ok")
        self.assertIn("fails its check digit", rule_row(a_read("Aadhaar card", document_number="2345 6789 0125"))["detail"])
        self.assertEqual(rule_row(a_read("Aadhaar card", document_number="XXXX XXXX 0125"))["state"], "ok")       # masked
        self.assertEqual(rule_row(a_read("PAN card", document_number="ABCPU1234F"))["state"], "ok")
        self.assertEqual(rule_row(a_read("PAN card", document_number="ABCCU1234F"))["state"], "warn")           # a company's
        uk = a_read(country="United Kingdom", document_number="548213097", date_of_issue="2017-03-01", date_of_expiry="2027-11-30")
        self.assertEqual(rule_row(uk)["state"], "ok")                                     # 10 years 9 months, before Sept 2018
        none = rule_row(a_read(country="Japan", nationality="JPN"))
        self.assertEqual(none["state"], "na")
        self.assertIn("no rules yet for this passport (Japan)", none["detail"])
        for country, number in (("France", "19FR44821"), ("Sweden", "91552038"), ("Germany", "C01X00T47"), ("Canada", "AB123456"),
                                ("Australia", "PA1234567")):
            self.assertEqual(rule_row(a_read(country=country, document_number=number))["state"], "ok", country)
        self.assertEqual(rule_row(a_read(country="Germany", document_number="CA1X00T47"))["state"], "warn")   # a vowel
        self.assertEqual(id_scan.verdict({"read": a_read(), "checks": id_scan.checks(a_read(document_number="123"))}), "Check")
        # a rule like the others on Settings: fail, a note only, or off
        self.assertEqual(rule_row(a_read(document_number="123"), rules={"context": "fail"})["state"], "fail")
        self.assertEqual(rule_row(a_read(document_number="123"), rules={"context": "off"})["state"], "na")
        self.assertFalse([c for c in id_scan.checks(a_read("Not an identity document")) if c["label"] == id_scan.CONTEXT_CHECK])

    def test_the_new_documents_are_held_to_their_entries(self):
        # a UK driver number carries the holder's date of birth: 753116 is 11 March 1976 (a woman: the month plus 50)
        uk = dict(country="United Kingdom", date_of_birth="1976-03-11", date_of_issue="2020-01-10", date_of_expiry="2030-01-09")
        row = rule_row(a_read("Driving licence", document_number="MORGA 753116 SM9IJ", **uk))
        self.assertEqual(row["state"], "ok")
        self.assertIn("Fits a UK driving licence: number format, date of birth in the number, validity period", row["detail"])
        self.assertTrue(ctx.dvla_ok("MORGA703116SM9IJ", date(1976, 3, 11)))                    # a man's: the month as it is
        bad = rule_row(a_read("Driving licence", document_number="MORGA753116SM9IJ", **dict(uk, date_of_birth="1976-03-12")))
        self.assertEqual(bad["state"], "warn")
        self.assertIn("does not carry the date of birth 1976-03-12", bad["detail"])
        self.assertIsNone(ctx.dvla_ok("MORGA", date(1976, 3, 11)))
        # a German ID card: 9 characters, no vowels; 6 or 10 years
        de = dict(country="Germany", date_of_issue="2021-05-03", date_of_expiry="2031-05-02")
        self.assertEqual(rule_row(a_read("National ID card", document_number="L01X00T47", **de))["state"], "ok")
        self.assertEqual(rule_row(a_read("National ID card", document_number="LA1X00T47", **de))["state"], "warn")
        # a French ID card: the 2021 card's 9 characters or the old card's 12 digits; an old adult card runs 15 years
        fr = dict(country="France", date_of_issue="2012-04-02", date_of_expiry="2027-04-01")
        self.assertEqual(rule_row(a_read("National ID card", document_number="120475301234", **fr))["state"], "ok")
        self.assertEqual(ctx.decision_entry(a_read("National ID card", country="France"))["rejects_on"], ["image_signs"])

    def test_the_checklist_shows_the_rule(self):
        case = {"read": a_read(), "checks": id_scan.checks(a_read()), "model": {"label": "Claude Opus 4.8"}}
        row = next(r for st in id_screening.checklist(case, fcc.SCREEN_SETTINGS)["steps"] for r in st["rows"]
                   if r["rule"] == "Fits its type's rules in the context layer")
        self.assertEqual((row["state"], row["by"]), ("ok", "Code, on the context layer"))
        old = {"read": a_read(), "checks": [], "model": {"label": "Claude Opus 4.8"}}
        row = next(r for st in id_screening.checklist(old, fcc.SCREEN_SETTINGS)["steps"] for r in st["rows"]
                   if r["rule"] == "Fits its type's rules in the context layer")
        self.assertEqual(row["state"], "na")

    def test_every_drawn_sample_obeys_the_context_layer(self):
        today = date.today()
        for s in samples.SAMPLES:
            when = samples.dates_of(s, today)
            if not when:
                continue
            code = {"US": "USA", "GB": "GBR", "IN": "IND", "FR": "FRA", "SE": "SWE"}[s["nationality"]]
            read = a_read(country=code, nationality=code, document_number=s["number"], date_of_issue=when[0].isoformat(),
                          date_of_expiry=when[1].isoformat())
            entry, found, _ = ctx.document_findings(read, id_scan._iso)
            self.assertEqual(found, [], s["id"])
            self.assertLess(when[0], today, s["id"])


class AiTests(unittest.TestCase):

    def setUp(self):
        ctx.load()

    def test_the_reader_is_given_the_notes_and_the_read_keeps_the_version(self):
        seen = {}

        def call(model, content, system, schema):
            seen["system"] = system
            return dict(a_read(), review={"consistent": True, "findings": []}), 100, 20
        with mock.patch.object(id_scan.benchmark, "call", call), mock.patch.object(id_scan, "model_ready", lambda: True):
            result = id_scan.scan(b"jpeg", id_scan.models()[0]["id"])
        self.assertIn("## What the team knows (context layer C1)", seen["system"])
        self.assertIn("- Indian passport: number of a letter and 7 digits", seen["system"])
        self.assertIn("- Fraud patterns log:", seen["system"])                          # no reader note: the log itself
        self.assertTrue(seen["system"].startswith(id_scan.SYSTEM))
        self.assertEqual(result["read"]["context"], {"version": "C1", "entries": ["passport-ind", "passport-icao", "names-indian",
                                                                                   "addresses-ind", "lessons-screening"]})
        with mock.patch.object(id_scan.benchmark, "call", call), mock.patch.object(id_scan, "model_ready", lambda: True):
            id_scan.scan(b"jpeg", id_scan.models()[0]["id"], instructions="Read it carefully.")
        self.assertTrue(seen["system"].startswith("Read it carefully.\n\n## What the team knows"))   # Settings' own, then the notes

    def test_the_hit_decision_is_given_the_customers_entries(self):
        seen = {}
        who = id_screening.person(a_read())
        hit = {"uid": "WC-1", "name": "ASHISH UPADHYAY", "aka": [], "dob_text": "1962", "places": "India", "category": "PEP",
               "strength": "Strong", "score": 98, "narrative": "A state legislator.", "source": "stand-in"}

        def call(model, content, system, schema):
            seen["system"] = system
            return {"name_variance": "None – consistent across documents", "address_variance": "None – consistent across documents",
                    "dob_finding": "A bare year.", "outcome": "request_documents", "confidence": 70, "reasons": ["Year only"],
                    "request": "Aadhaar"}, 100, 20
        settings = dict(id_screening.default_settings(), examples=0)
        with mock.patch.object(id_screening.benchmark, "call", call), mock.patch.object(id_screening.llm, "KEY", "k"):
            ai = id_screening.decide("SCAN-1", who, hit, {"version": "v3", "text": "## SOP\nDecide it."}, settings)
        self.assertEqual(ai["status"], "done")
        self.assertIn("## Context for this customer (context layer C1)", seen["system"])
        for title in ("### Indian passport\n#### How to recognise it", "### Indian names", "### Indian addresses"):
            self.assertIn(title, seen["system"])
        for title in ("### Vietnamese names", "### Signs of a fake or altered ID"):       # another country's; the reader's alone
            self.assertFalse(title in seen["system"], title)
        self.assertEqual(ai["context"]["version"], "C1")
        self.assertIn("names-indian", ai["context"]["entries"])
        # every entry names its source for the people who review it; the AI is not given it
        self.assertEqual([e["id"] for e in ctx.entries() if "Source:" not in e["body"]], [])
        self.assertIn("Source: India's Ministry of External Affairs", ctx.get("passport-ind")["body"])
        self.assertNotIn("Source:", seen["system"])
        self.assertNotIn("Source:", ctx.reader_block())
        self.assertEqual(ctx.for_ai("Source: x.\n\n## Rules\n- a\n\nSource: y.\n- b\n"), "## Rules\n- a\n\n- b\n")


class PageTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        fcc.app.testing = True
        fcc.app.secret_key = "test"
        cls.book_before = fcc.CASE_BOOK
        fcc.CASE_BOOK = "screening"
        StateStore.clear()
        fcc._load_seed()

    @classmethod
    def tearDownClass(cls):
        fcc.CASE_BOOK = cls.book_before
        StateStore.clear()
        fcc._load_seed()
        ctx.load()

    def setUp(self):
        StateStore.delete(ctx.KIND, [r["id"] for r in StateStore.records(ctx.KIND)])
        fcc._context_load()

    def client(self, who="amara.iyer"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def test_the_page_shows_what_it_covers_and_the_menu_has_it(self):
        page = self.client().get("/context").data.decode("utf-8")
        for needle in ('id="ctx-version"', "C1 in force", 'id="ctx-cov-IND"', 'id="ctx-cov-other"', 'id="ctx-cov-names-names-arabic"',
                       'id="ctx-cov-names-names-african"', "Places where no one lives", 'id="ctx-kpi-countries"',
                       'id="ctx-row-aadhaar-ind"', "number format · check digit", 'href="/context.md"',
                       ">What the AI knows<", 'id="ctx-impact"', "This is the product."):
            self.assertIn(needle, page)
        self.assertNotIn('id="ctx-add"', page)                                           # an analyst reads; the QC lead edits
        self.assertIn('id="ctx-no-changes"', self.client().get("/context/learning").data.decode("utf-8"))   # the versions: How it learns
        entry = self.client().get("/context/aadhaar-ind").data.decode("utf-8")
        for needle in ("<h4>Rules</h4>", "Verhoeff", 'id="ctx-versions"', "Only the QC lead changes the context layer"):
            self.assertIn(needle, entry)
        self.assertNotIn('id="ctx-form"', entry)
        self.assertEqual(self.client().get("/context/nope").status_code, 404)
        md = self.client().get("/context.md")
        self.assertEqual(md.mimetype, "text/markdown")
        self.assertIn("# Context layer C1", md.data.decode("utf-8"))
        self.assertIn("title: Vietnamese chip ID card", md.data.decode("utf-8"))

    def test_the_qc_lead_saves_a_version_the_next_read_uses(self):
        analyst = self.client()
        text = ctx.get("passport-ind")["text"].replace("valid_years: 0-5, 10", "valid_years: 0-5, 10, 7")
        r = analyst.post("/context/passport-ind", data={"text": text, "note": "Try"}, follow_redirects=True)
        self.assertIn("Only the QC lead changes the context layer", r.data.decode("utf-8"))
        self.assertEqual(ctx.version(), "C1")
        qc = self.client("leah.fernandez")
        page = qc.post("/context/passport-ind", data={"text": text, "note": ""}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Say what you changed and why", page)
        self.assertIn("valid_years: 0-5, 10, 7", page)                                    # what was typed stays in the box
        broken = qc.post("/context/passport-ind", data={"text": text.replace("kind: document", "kind: x"), "note": "n"},
                         follow_redirects=True).data.decode("utf-8")
        self.assertIn("kind is one of", broken)
        page = qc.post("/context/passport-ind", data={"text": text, "note": "Seven-year books seen in a pilot"},
                       follow_redirects=True).data.decode("utf-8")
        self.assertIn("The context layer is now C2", page)
        self.assertEqual((ctx.version(), ctx.get("passport-ind")["n"]), ("C2", 2))
        self.assertEqual([v["n"] for v in ctx.history("passport-ind")], [2, 1])
        self.assertIn("Seven-year books seen in a pilot", qc.get("/context/learning").data.decode("utf-8"))
        row = rule_row(a_read(date_of_issue="2020-01-01", date_of_expiry="2027-01-01"))
        self.assertEqual(row["state"], "ok")                                              # the next check holds it to v2
        again = qc.post("/context/passport-ind", data={"text": text, "note": "same"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Nothing changed", again)
        fcc._context_load()                                                               # a restart keeps it
        self.assertEqual((ctx.version(), ctx.get("passport-ind")["n"]), ("C2", 2))

    def test_the_qc_lead_adds_a_country(self):
        qc = self.client("leah.fernandez")
        form = qc.get("/context/new").data.decode("utf-8")
        self.assertIn('id="ctx-form"', form)
        self.assertIn("kind: document", form)
        dup = qc.post("/context/new", data={"entry_id": "passport-ind", "text": GOOD, "note": "n"}, follow_redirects=True)
        self.assertIn("There is already an entry passport-ind", dup.data.decode("utf-8"))
        r = qc.post("/context/new", data={"entry_id": "passport-sgp", "text": GOOD, "note": "Singapore customers from the pilot"},
                    follow_redirects=True)
        self.assertIn("Added: Singapore passport, version 1", r.data.decode("utf-8"))
        self.assertIn('id="ctx-cov-SGP"', qc.get("/context").data.decode("utf-8"))
        read = a_read(country="Singapore", nationality="SGP", document_number="K1234567A", date_of_issue="2020-01-01",
                      date_of_expiry="2029-12-31")
        self.assertEqual(rule_row(read)["state"], "ok")
        self.assertIn("Singapore passport", ctx.reader_block())

    def test_a_case_names_the_context_it_was_read_under(self):
        import io
        from PIL import Image
        png = io.BytesIO()
        Image.new("RGB", (900, 600), "white").save(png, "PNG")
        read = dict(a_read(), context={"version": "C1", "entries": ["passport-ind", "names-indian"]})
        result = {"read": read, "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.0, "seconds": 1.0},
                  "checks": id_scan.checks(read), "error": ""}
        c = self.client()
        with mock.patch.object(id_scan, "scan", lambda jpeg, *a, **k: dict(result)), \
                mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "not in this test"}):
            r = c.post("/scan", data={"image": (io.BytesIO(png.getvalue()), "id.png")}, content_type="multipart/form-data")
        scan_id = r.headers["Location"].rsplit("/", 1)[-1]
        try:
            page = c.get(f"/scan/{scan_id}").data.decode("utf-8")
            self.assertIn('id="scan-context"', page)
            self.assertIn('href="/context/names-indian">Indian names</a>', page)
            self.assertIn('id="ap-context"', c.get(f"/application/{scan_id}").data.decode("utf-8"))
            self.assertEqual(fcc._context_used("names-indian"), 1)
        finally:
            StateStore.delete("scan", [scan_id])


if __name__ == "__main__":
    unittest.main()
