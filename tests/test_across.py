"""Seen in another application (fincrime/across.py) and the ontology view
(context.ontology): every new ID is compared with the other applications
on its document number, as the context entry asks; one document on two
people's applications goes to a person, both cases flagged while open, and
nothing is rejected or sent back to the customer. The page draws how the
entries connect. No network: the reader and the AI are stood in for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_across
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-across-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from tests import process_off  # noqa: E402
setUpModule, tearDownModule = process_off.module()     # the console's own mechanics, without the client's process
from fincrime import across, auto_reject, context as ctx, id_screening, photo_request  # noqa: E402
from fincrime.documents import id_scan, samples  # noqa: E402


def us_read(name="ELENA MARIE CASTELLANO", dob="1989-04-17", number="X48213976", **change):
    f = {k: "" for k, _ in id_scan.FIELDS}
    f.update(full_name=name, date_of_birth=dob, nationality="USA", document_number=number, sex="F")
    f.update(change.pop("fields", {}))
    read = {"document_type": "Passport", "issuing_country": "United States", "readable": True, "problems": [], "altered": False,
            "image_signs": [], "fields": f, "mrz": [], "uncertain": [], "note": ""}
    read.update(change)
    return read


def a_case(cid, read, at="2026-11-26 10:00:00", **extra):
    case = {"id": cid, "at": at, "status": "open", "read": read, "checks": id_scan.checks(read)}
    case.update(extra)
    return case


class RuleTests(unittest.TestCase):

    def tearDown(self):
        ctx.load()                                  # the files again, whatever a test saved

    def test_the_context_entry_asks_for_the_comparison(self):
        entry, what = across.rule()
        self.assertEqual((entry["id"], what), ("across-applications", ["number"]))
        self.assertEqual(entry["kind"], "fraud")
        self.assertNotIn("reader", entry["used_by"])                               # code compares; the reader is not told
        self.assertNotIn("One identity document belongs to one person", ctx.reader_block())

    def test_one_document_on_another_person_is_flagged_and_the_same_person_is_not(self):
        first = a_case("SCAN-A1", us_read())
        other = a_case("SCAN-A2", us_read(name="MARCUS LEE HOLLANDER", dob="1983-02-11"), at="2026-11-26 11:00:00")
        self.assertTrue(across.compare(other, [first, other], "2026-11-26 11:00:00"))
        row = next(c for c in other["checks"] if c["label"] == across.CHECK)
        self.assertEqual(row["state"], "warn")
        for needle in ("passport number X48213976 (United States)", "SCAN-A1 (ELENA MARIE CASTELLANO, born 1989-04-17",
                       "in another person's name", "(Seen in another application, context C1)"):
            self.assertIn(needle, row["detail"])
        self.assertEqual(id_scan.verdict(other), "Check")                          # never closes by itself
        ac = other["across"]
        self.assertEqual((ac["compared"], ac["flagged"], ac["context"]["entry"], ac["compares"]), (1, True, "across-applications", ["number"]))
        # the same person again, with a reader's spelling and spacing: noted, not flagged
        again = a_case("SCAN-A3", us_read(name="ELENA MARIE CASTELANO", number="X 4821 3976"))
        self.assertFalse(across.compare(again, [first], "2026-11-26 12:00:00"))
        self.assertTrue(again["across"]["matches"][0]["same_person"])
        self.assertNotIn(across.CHECK, [c["label"] for c in again["checks"]])
        # a reader that filled only the surname and the given names (a US passport prints no full name): the same person
        parts = a_case("SCAN-A5", us_read(name="", fields={"surname": "CASTELLANO", "given_names": "ELENA MARIE"}))
        self.assertFalse(across.compare(parts, [first], "2026-11-26 12:00:00"))
        self.assertTrue(parts["across"]["matches"][0]["same_person"])
        self.assertEqual(across._who(parts["read"]), ("ELENA MARIE CASTELLANO", "1989-04-17"))
        # another date of birth is another person, the same name or not
        twin = a_case("SCAN-A4", us_read(dob="1990-04-17"))
        self.assertTrue(across.compare(twin, [first], "2026-11-26 12:00:00"))
        # another number, another country, another document type: no match
        for read in (us_read(name="MARCUS LEE HOLLANDER", number="X48213977"),
                     us_read(name="MARCUS LEE HOLLANDER", issuing_country="Canada"),
                     us_read(name="MARCUS LEE HOLLANDER", document_type="Driving licence")):
            case = a_case("SCAN-A5", read)
            self.assertFalse(across.compare(case, [first], "2026-11-26 12:00:00"))
            self.assertEqual(case["across"]["matches"], [])
        # no number worth comparing, or not an ID: nothing compared
        for read in (us_read(number="X12"), dict(us_read(), document_type="Not an identity document")):
            case = a_case("SCAN-A6", read)
            self.assertFalse(across.compare(case, [first], "2026-11-26 12:00:00"))
            self.assertNotIn("across", case)

    def test_without_the_entrys_line_nothing_is_compared(self):
        text = ctx.get("across-applications")["text"].replace("compares: number\n", "")
        ctx.load([{"entry": "across-applications", "text": text, "n": 2, "seq": 1, "by": "leah.fernandez", "at": "2026-11-26 09:00:00",
                   "note": "Stop comparing for now"}])
        self.assertEqual(across.rule(), (None, []))
        other = a_case("SCAN-B2", us_read(name="MARCUS LEE HOLLANDER"))
        self.assertFalse(across.compare(other, [a_case("SCAN-B1", us_read())], "2026-11-26 11:00:00"))
        self.assertNotIn("across", other)

    def test_a_header_that_will_not_do_says_why(self):
        good = ctx.get("across-applications")["text"]
        for text, words in ((good.replace("compares: number", "compares: number, face"), "face is not something compared"),
                            (good.replace("kind: fraud", "kind: names"), "compares is for a fraud entry"),
                            (good.replace("used_by: checks", "used_by: reader"), "add checks to used_by")):
            with self.assertRaisesRegex(ValueError, words):
                ctx.parse(text, "across-applications")

    def test_the_earlier_case_is_flagged_while_open_and_told_when_closed(self):
        new = a_case("SCAN-C2", us_read(name="MARCUS LEE HOLLANDER"), at="2026-11-26 11:00:00")
        open_one, closed_one = a_case("SCAN-C1", us_read()), a_case("SCAN-C0", us_read(), status="closed")
        across.compare(new, [open_one, closed_one], "2026-11-26 11:00:00")
        self.assertTrue(across.mark_earlier(open_one, new, "2026-11-26 11:00:00"))
        self.assertIn("SCAN-C2 (MARCUS LEE HOLLANDER", next(c for c in open_one["checks"] if c["label"] == across.CHECK)["detail"])
        self.assertEqual(id_scan.verdict(open_one), "Check")
        self.assertTrue(across.mark_earlier(closed_one, new, "2026-11-26 11:00:00"))
        self.assertNotIn(across.CHECK, [c["label"] for c in closed_one["checks"]])  # not reopened
        self.assertEqual(closed_one["across_later"][0]["case"], "SCAN-C2")
        self.assertTrue(across.flagged(closed_one) and across.flagged(new) and across.flagged(open_one))
        uses = {r["id"]: r["uses"] for r in ctx.case_use(closed_one)["rows"]}
        self.assertIn("a later application, SCAN-C2, has the same document number, in another name (MARCUS LEE HOLLANDER): flagged",
                      uses["across-applications"])
        self.assertFalse(across.mark_earlier(a_case("SCAN-X", us_read()), new, "2026-11-26 11:00:00"))     # not one it matched

    def test_the_ontology_ties_each_entry_to_the_decisions_it_feeds(self):
        o = ctx.ontology()
        kinds = {k["kind"]: k for k in o["kinds"]}
        self.assertEqual(kinds["document"]["feeds"], ["read", "checks", "reject", "photo", "hits"])
        self.assertEqual(kinds["fraud"]["feeds"], ["read", "reject", "across"])        # fraud_findings: what a rejection tells
        self.assertEqual(kinds["names"]["feeds"], ["hits"])
        countries = {c["code"]: c for c in o["countries"]}
        india = countries["IND"]
        self.assertEqual(sorted(n["id"] for n in india["documents"]), ["aadhaar-ind", "pan-ind", "passport-ind"])
        self.assertEqual(([n["id"] for n in india["names"]], [n["id"] for n in india["addresses"]], india["gaps"]),
                         (["names-indian"], ["addresses-ind"], []))
        aadhaar = next(n for n in india["documents"] if n["id"] == "aadhaar-ind")
        self.assertIn("rules: number format, check digit", aadhaar["facts"])
        self.assertIn("rejects on: a screen capture or a copy", aadhaar["facts"])
        self.assertEqual([c["code"] for c in o["countries"] if c["gaps"]], [])     # every covered country has names and addresses
        # a country's own document entry without a photo tip shows that gap (its names and addresses: the regional entries)
        jpn = "\n".join(("---", "title: Japanese passport", "kind: document", "countries: JPN", "document: Passport",
                         "used_by: reader, decision", "reader_note: a red or dark blue booklet; dates DD MMM YYYY.", "---",
                         "## Rules", "- Adults: 10 years; under 20: 5 years.", ""))
        ctx.load([{"entry": "passport-jpn", "text": jpn, "n": 1, "seq": 1, "by": "leah.fernandez", "at": "2026-11-27 09:00:00",
                   "note": "Japan"}])
        japan = next(c for c in ctx.ontology()["countries"] if c["code"] == "JPN")
        self.assertEqual(japan["gaps"], ["Japanese passport: no tip for a new photo"])
        self.assertEqual(([n["id"] for n in japan["names"]], [n["id"] for n in japan["addresses"]]),
                         (["names-east-asian"], ["addresses-east-asia"]))
        every = {n["id"]: n["feeds"] for n in o["every"]}
        self.assertEqual(every["across-applications"], ["across"])
        self.assertIn("reject", every["passport-icao"])


class FlowTests(unittest.TestCase):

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

    def setUp(self):
        for rec in StateStore.records("scan"):
            StateStore.delete("scan", [rec["id"]])
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=False)
        self.reads = []

    def client(self, who="amara.iyer"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def scan(self, jpeg, *a, **k):
        read = self.reads.pop(0)
        return {"read": read, "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.04, "seconds": 1.0},
                "checks": id_scan.checks(read), "error": ""}

    def decide(self, *a, **k):
        return {"status": "failed", "error": "no model in the tests"}

    def upload(self, c, sample, read):
        self.reads = [read]
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide):
            r = c.post("/scan", data={"sample": sample, "model": "gemini-2.5-flash", "via": "ai"})
        self.assertEqual(r.status_code, 302)
        return r.headers["Location"].rsplit("/", 1)[-1]

    def test_the_sample_shares_the_clean_passports_number(self):
        self.assertEqual(samples.get("number-reused")["number"], samples.get("clean-passport")["number"])
        self.assertIn("number-reused", samples.SHOWN)

    def test_a_second_person_with_the_same_passport_goes_to_a_person_with_both_cases(self):
        c = self.client()
        first = self.upload(c, "clean-passport", us_read())
        second = self.upload(c, "number-reused", us_read(name="MARCUS LEE HOLLANDER", dob="1983-02-11"))
        rec, before = fcc._scan(second), fcc._scan(first)
        self.assertTrue(rec["across"]["flagged"])
        self.assertEqual(rec["verdict"], "Check")
        self.assertIn("screening", rec)                                             # screened: the analyst sees the hits too
        self.assertFalse(auto_reject.is_rejected(rec))
        self.assertFalse(photo_request.waiting(rec))
        self.assertEqual(before["verdict"], "Check")                                # the earlier, open, is flagged too
        self.assertEqual(before["across_later"][0]["case"], second)
        page = c.get(f"/scan/{second}").data.decode("utf-8")
        for needle in ("Seen in another application", "Not on another person&#39;s application", first,
                       f'comparing it with 1 other application: its document number is on <a href="/scan/{first}">{first}</a>, '
                       "in another name: flagged"):                                 # the other case a click away
            self.assertIn(needle, page)
        self.assertIn(f'a later application, <a href="/scan/{second}">{second}</a>', c.get(f"/scan/{first}").data.decode("utf-8"))
        self.assertEqual(str(fcc._case_links("<b> SCAN-20261126194515-FA14DDX")), "&lt;b&gt; SCAN-20261126194515-FA14DDX")  # escaped; no half match
        self.assertTrue(c.get(f"/scan/{second}/data.json").get_json()["seen_in_another_application"])
        impact = ctx.impact(fcc._scans())
        self.assertEqual(next(r for r in impact["rows"] if r["id"] == "across-applications")["flagged"], 1)

    def test_the_same_person_again_is_noted_not_flagged(self):
        c = self.client()
        first = self.upload(c, "clean-passport", us_read())
        second = self.upload(c, "clean-passport", us_read())
        rec = fcc._scan(second)
        self.assertFalse(rec["across"]["flagged"])
        self.assertNotIn(across.CHECK, [x["label"] for x in rec["checks"]])
        self.assertTrue(fcc._scan(first)["across_later"][0]["same_person"])
        page = c.get(f"/scan/{second}").data.decode("utf-8")
        self.assertIn("no other person&#39;s has it; the same person applied before (" + first + ")", page)

    def test_a_flagged_id_is_not_rejected_by_itself_even_when_expired(self):
        c = self.client()
        self.upload(c, "clean-passport", us_read())
        expired = us_read(name="MARCUS LEE HOLLANDER", fields={"date_of_expiry": "2024-01-31"})
        sid = self.upload(c, "expired-passport", expired)
        rec = fcc._scan(sid)
        self.assertFalse(auto_reject.is_rejected(rec))                              # either may be the genuine one: a person
        self.assertEqual(rec["status"], "open")

    def test_the_pages_say_it(self):
        c = self.client()
        page = c.get("/context").data.decode("utf-8")
        for needle in ('id="ctx-ontology"', "How the knowledge connects", 'id="ctx-onto-IND"', 'id="ctx-onto-AUS"',
                       'id="ctx-onto-node-across-applications"', "Comparing applications", 'id="ctx-onto-kind-fraud"'):
            self.assertIn(needle, page)
        self.assertLess(page.index('id="ctx-impact"'), page.index('id="ctx-ontology"'))
        self.assertIn("another person's application has the same document number", c.get("/overview").data.decode("utf-8"))
        self.assertIn("One document, two people", c.get("/before-after").data.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
