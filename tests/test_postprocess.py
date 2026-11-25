"""Post-processing of the AI's JSON (fincrime/documents/postprocess.py): dates
the AI gave in the document's own format become YYYY-MM-DD before the checks
run, code works out again what it can and holds the AI's derived values to
it, the extra fields the document prints are kept, the context layer's list
of what a document prints is held to what was read, and the case keeps and
shows both JSONs. No network: the model call is stood in for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_postprocess
"""
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-postprocess-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, id_screening  # noqa: E402
from fincrime.documents import id_scan, postprocess  # noqa: E402

TODAY = date(2026, 11, 25)


def a_read(country="India", **fields):
    f = {k: "" for k, _ in id_scan.FIELDS}
    f.update(surname="UPADHYAY", given_names="ASHISH", full_name="ASHISH UPADHYAY", date_of_birth="1962-06-29",
             nationality="INDIAN", sex="M", document_number="S3321051", date_of_issue="2020-01-10",
             date_of_expiry="2030-01-09", place_of_birth="LUCKNOW")
    f.update(fields)
    return {"document_type": "Passport", "issuing_country": country, "readable": True, "problems": [], "fields": f,
            "mrz": [], "uncertain": [], "note": ""}


class DateTests(unittest.TestCase):

    def test_a_date_as_a_document_prints_it(self):
        for text, month_first, want in (("1991-03-14", False, "1991-03-14"), ("14/03/1991", False, "1991-03-14"),
                                         ("03/14/1991", True, "1991-03-14"), ("03/04/1991", True, "1991-03-04"),
                                         ("03/04/1991", False, "1991-04-03"), ("25/12/1991", True, "1991-12-25"),
                                         ("14.03.1991", False, "1991-03-14"), ("14 MAR 1991", False, "1991-03-14"),
                                         ("14 MAR/MARS 1991", False, "1991-03-14"), ("02 Nov 1984", False, "1984-11-02"),
                                         ("March 14, 1991", True, "1991-03-14"), ("1991/03/14", False, "1991-03-14")):
            self.assertEqual(postprocess.parse_date(text, month_first), date.fromisoformat(want), text)
        for text in ("1962", "14 SMARCH 1991", "31/02/1991", "", "unknown"):
            self.assertIsNone(postprocess.parse_date(text), text)

    def test_the_dates_are_cleaned_before_the_checks_and_kept_as_read(self):
        read = a_read("United Kingdom", date_of_birth="14 MAR 1991", date_of_expiry="09/01/2030", date_of_issue="1962")
        changed = postprocess.clean(read)
        self.assertEqual([c["key"] for c in changed], ["date_of_birth", "date_of_expiry"])
        self.assertEqual((read["fields"]["date_of_birth"], read["fields"]["date_of_expiry"]), ("1991-03-14", "2030-01-09"))
        self.assertEqual(read["as_read"], {"date_of_birth": "14 MAR 1991", "date_of_expiry": "09/01/2030"})
        self.assertEqual(read["fields"]["date_of_issue"], "1962")                      # not a date: left for the check to say so
        us = a_read("United States", date_of_expiry="09/01/2030")
        postprocess.clean(us)
        self.assertEqual(us["fields"]["date_of_expiry"], "2030-09-01")                 # month first in the US


class ProcessTests(unittest.TestCase):

    def setUp(self):
        ctx.load()

    def test_code_works_out_again_and_holds_the_ai_to_it(self):
        read = dict(a_read(), derived=[{"name": "age", "value": "64", "from": "date of birth"},
                                       {"name": "Validity years", "value": "10", "from": "issue and expiry"},
                                       {"name": "nationality_iso3", "value": "IND", "from": "nationality"},
                                       {"name": "name_order", "value": "given names first", "from": "full name"}],
                    extra_fields=[{"label": "Place of issue", "value": "LUCKNOW"}, {"label": "File number", "value": "LK1067"}])
        x = postprocess.process(read, TODAY)
        by = {d["name"]: d for d in x["derived"]}
        self.assertEqual((by["age"]["value"], by["age"]["agrees"]), ("64", True))
        self.assertEqual((by["years_valid"]["value"], by["years_valid"]["agrees"]), ("10.0", True))
        self.assertEqual((by["nationality_code"]["value"], by["nationality_code"]["agrees"]), ("IND", True))
        self.assertEqual(by["issuing_country_code"]["agrees"], None)                    # the AI gave none
        self.assertEqual([d["name"] for d in x["ai_only"]], ["name_order"])            # code cannot: shown, not used
        self.assertEqual([r["label"] for r in x["extra"]], ["Place of issue", "File number"])
        self.assertEqual(x["expected"]["missing"], [])                                 # the Indian passport's list, all read
        wrong = postprocess.process(dict(read, derived=[{"name": "holder_age", "value": "61 years", "from": "dob"}]), TODAY)
        self.assertEqual(next(d for d in wrong["derived"] if d["name"] == "age")["agrees"], False)
        self.assertEqual(postprocess.row(wrong)[0], "info")
        self.assertEqual(wrong["json"]["derived"]["age"], {"value": "64", "by": "code", "how": "from the date of birth, on 2026-11-25",
                                                           "ai_value": "61 years", "ai_agrees": False})
        self.assertIn("Place of issue", postprocess.process(a_read(), TODAY)["expected"]["missing"])
        self.assertIn("not read, though the context layer lists it: Place of issue", postprocess.row(postprocess.process(a_read(), TODAY))[1])

    def test_the_mrz_gives_its_own_values(self):
        l1 = "P<INDUPADHYAY<<ASHISH<<<<<<<<<<<<<<<<<<<<<<<"
        l2 = "S3321051<9IND6206294M3001093<<<<<<<<<<<<<<04"
        x = postprocess.process(dict(a_read(), mrz=[l1, l2]), TODAY)
        by = {d["name"]: d for d in x["derived"]}
        self.assertEqual(by["mrz_date_of_birth"]["value"], "1962-06-29")
        self.assertEqual(by["mrz_document_number"]["value"], "S3321051")
        self.assertTrue(by["mrz_sex"]["how"].startswith("from the MRZ"))

    def test_the_reader_asks_for_more_and_its_answer_is_cleaned(self):
        seen = {}

        def call(model, content, system, schema):
            seen.update(system=system, schema=schema)
            r = a_read(date_of_expiry="09/01/2030")
            return dict(r, review={"consistent": True, "findings": []},
                        extra_fields=[{"label": "Place of Issue", "value": "LUCKNOW"}, {"label": "Surname", "value": "UPADHYAY"},
                                      {"label": "", "value": "x"}],
                        derived=[{"name": "age", "value": "64", "from": "dob"}]), 100, 20
        with mock.patch.object(id_scan.benchmark, "call", call), mock.patch.object(id_scan, "model_ready", lambda: True):
            result = id_scan.scan(b"jpeg", id_scan.models()[0]["id"])
        self.assertIn("extra_fields", seen["schema"]["required"])
        self.assertIn("- extra_fields: every other field the document prints", seen["system"])
        self.assertIn("Prints: Surname, Given names, Document number", seen["system"])  # the context layer's list
        read = result["read"]
        self.assertEqual(read["extra_fields"], [{"label": "Place of Issue", "value": "LUCKNOW"}])   # no standard field twice
        self.assertEqual((read["fields"]["date_of_expiry"], read["as_read"]["date_of_expiry"]), ("2030-01-09", "09/01/2030"))
        self.assertEqual(next(c for c in result["checks"] if c["label"] == "Expiry")["state"], "ok")
        row = next(r for st in id_screening.checklist({"read": read, "checks": result["checks"]}, {})["steps"] for r in st["rows"]
                   if r["rule"] == "The AI's JSON post-processed by code")
        self.assertIn("1 date turned into YYYY-MM-DD", row["detail"])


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

    def test_the_case_keeps_and_shows_both_jsons(self):
        from PIL import Image
        png = io.BytesIO()
        Image.new("RGB", (900, 600), "white").save(png, "PNG")
        read = dict(a_read(), extra_fields=[{"label": "File number", "value": "LK1067"}],
                    derived=[{"name": "age", "value": "64", "from": "dob"}], as_read={"date_of_birth": "29/06/1962"})
        result = {"read": read, "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.0, "seconds": 1.0},
                  "checks": id_scan.checks(read), "error": ""}
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": "amara.iyer", "password": "1234"})
        with mock.patch.object(id_scan, "scan", lambda jpeg, *a, **k: dict(result)), \
                mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "not in this test"}):
            r = c.post("/scan", data={"image": (io.BytesIO(png.getvalue()), "id.png")}, content_type="multipart/form-data")
        scan_id = r.headers["Location"].rsplit("/", 1)[-1]
        try:
            rec = next(x for x in StateStore.records("scan") if x["id"] == scan_id)
            self.assertEqual(rec["extracted"]["counts"]["extra"], 1)
            page = c.get(f"/scan/{scan_id}").data.decode("utf-8")
            for needle in ('id="extracted"', "Printed · beyond the list", "File number", 'The AI gave "29/06/1962"',
                           "The AI&#39;s JSON post-processed by code"):
                self.assertIn(needle, page)
            app_page = c.get(f"/application/{scan_id}").data.decode("utf-8")
            self.assertIn('id="ap-extracted"', app_page)
            body = json.loads(c.get(f"/scan/{scan_id}/data.json").data)
            self.assertEqual(body["extracted"]["processed"]["derived"]["age"]["ai_agrees"], True)
            self.assertEqual(body["extracted"]["ai"]["fields"]["date_of_birth"], "29/06/1962")
        finally:
            StateStore.delete("scan", [scan_id])


if __name__ == "__main__":
    unittest.main()
