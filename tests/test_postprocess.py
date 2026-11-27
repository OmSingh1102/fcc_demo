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


def a_zone(dob, expiry="300109", number="S3321051<", nationality="CAN"):
    """A passport zone's second line whose check digits add up."""
    from fincrime.documents import ocr
    cd = lambda s: str(ocr.check_digit(s))                                       # noqa: E731
    optional = "<" * 14
    body = number + cd(number) + nationality + dob + cd(dob) + "M" + expiry + cd(expiry) + optional + cd(optional)
    return body + cd(number + cd(number) + dob + cd(dob) + expiry + cd(expiry) + optional + cd(optional))


class DateOrderTests(unittest.TestCase):
    """A printed date that reads two ways (03/04/1991) is put in order by
    the MRZ, another date on the document or the context layer, or marked
    unsure: never a silent guess."""

    def setUp(self):
        ctx.load()

    def printed(self, country="Canada", doc="Passport", dob="1991-04-03", **printed):
        read = a_read(country, date_of_birth=dob, date_of_issue="2020-01-10", date_of_expiry="2030-01-09")
        read["document_type"] = doc
        read["dates_as_printed"] = dict({"date_of_birth": "03/04/1991", "date_of_issue": "", "date_of_expiry": ""}, **printed)
        return read

    def test_nothing_says_which_comes_first_so_the_date_is_unsure(self):
        read = self.printed()                                                     # Canada: no date order in the context layer
        postprocess.clean(read)
        d = read["date_order"][0]
        self.assertEqual((d["unsure"], d["readings"], d["value"]), (True, ["1991-04-03", "1991-03-04"], "1991-04-03"))
        self.assertEqual(read["fields"]["date_of_birth"], "1991-04-03")          # the AI's kept, not changed by a guess of code's
        checks = id_scan.checks(read, today=TODAY)
        row = next(c for c in checks if c["label"] == id_scan.DATES_CHECK)
        self.assertEqual(row["state"], "warn")
        self.assertIn("3 April 1991 if the day comes first, 4 March 1991 if the month does", row["detail"])
        self.assertEqual(id_scan.verdict({"read": read, "checks": checks}), "Check")       # a person looks
        steps = id_screening.checklist({"read": read, "checks": checks}, {})["steps"]
        rule = next(r for st in steps for r in st["rows"] if r["rule"] == id_screening.DATES_RULE)
        self.assertEqual((rule["state"], rule["cost"]), ("warn", "Free"))
        x = postprocess.process(read, TODAY)
        self.assertEqual(x["counts"]["unsure_dates"], 1)
        self.assertEqual(x["json"]["fields"]["date_of_birth"]["unsure"], True)
        self.assertIn("1 date whose day and month could be either way: unsure", postprocess.row(x)[1])
        quiet = id_scan.checks(read, today=TODAY, rules={"uncertain": "off"})
        self.assertNotIn(id_scan.DATES_CHECK, [c["label"] for c in quiet])      # switched off on Settings
        steps = id_screening.checklist({"read": read, "checks": quiet}, {})["steps"]
        self.assertEqual(next(r for st in steps for r in st["rows"] if r["rule"] == id_screening.DATES_RULE)["state"], "na")

    def test_the_mrz_settles_it(self):
        read = self.printed(dob="1962-06-04", date_of_birth="04/06/1962")         # 4 June or 6 April
        read["mrz"] = ["P<CANUPADHYAY<<ASHISH<<<<<<<<<<<<<<<<<<<<<<<", a_zone("620406")]
        changed = postprocess.clean(read)
        d = read["date_order"][0]
        self.assertEqual((d["unsure"], d["order"], d["value"]), (False, "month first", "1962-04-06"))
        self.assertTrue(d["by"].startswith("the MRZ"))
        self.assertEqual((read["fields"]["date_of_birth"], read["as_read"]["date_of_birth"]), ("1962-04-06", "1962-06-04"))
        self.assertEqual(changed[0]["to"], "1962-04-06")                          # code corrected the AI's guess
        self.assertNotIn(id_scan.DATES_CHECK, [c["label"] for c in id_scan.checks(read, today=TODAY)])

    def test_another_date_on_the_document_settles_it(self):
        read = self.printed(date_of_issue="14/03/2020")                          # a day over 12: the document prints day first
        postprocess.clean(read)
        d = next(x for x in read["date_order"] if x["key"] == "date_of_birth")
        self.assertEqual((d["unsure"], d["order"], d["value"]), (False, "day first", "1991-04-03"))
        self.assertIn("the date of issue on the same document, printed 14/03/2020", d["by"])

    def test_the_context_entry_settles_it_and_a_country_follows_its_documents(self):
        licence = self.printed("United States (Nebraska)", "Driving licence")
        postprocess.clean(licence)
        d = licence["date_order"][0]
        self.assertEqual((d["unsure"], d["order"], d["value"], d["entry"]["entry"]), (False, "month first", "1991-03-04", "drivers-licence-usa"))
        self.assertEqual(licence["fields"]["date_of_birth"], "1991-03-04")       # the AI took it day first: corrected
        passport = self.printed("United States")                                  # no order of its own: the country's licence
        postprocess.clean(passport)
        self.assertEqual(passport["date_order"][0]["value"], "1991-03-04")
        india = self.printed("India", "Aadhaar card")
        postprocess.clean(india)
        self.assertEqual(india["date_order"][0]["by"], "the context entry Aadhaar card (v1): dates day first")
        steps = id_screening.checklist({"read": india, "checks": id_scan.checks(india, today=TODAY)}, {})["steps"]
        rule = next(r for st in steps for r in st["rows"] if r["rule"] == id_screening.DATES_RULE)
        self.assertEqual(rule["state"], "ok")
        self.assertIn("Date of birth printed 03/04/1991: day first, by the context entry", rule["detail"])

    def test_the_ais_two_answers_disagreeing_is_unsure_and_a_print_only_answer_is_still_marked(self):
        read = self.printed(dob="1991-03-15", date_of_birth="14/03/1991")
        postprocess.clean(read)
        d = read["date_order"][0]
        self.assertEqual((d["unsure"], d["value"]), (True, "1991-03-15"))
        self.assertIn("the AI gave 1991-03-15, but read the print as 14/03/1991, which is 14 March 1991", d["detail"])
        old = a_read("Canada", date_of_birth="03/04/1991")                       # no dates_as_printed: the AI gave the print
        postprocess.clean(old)
        self.assertEqual((old["fields"]["date_of_birth"], old["date_order"][0]["unsure"]), ("1991-04-03", True))
        plain = self.printed(date_of_birth="14/03/1991", dob="1991-03-14")
        postprocess.clean(plain)
        self.assertEqual(plain["date_order"], [])                                 # one reading, the AI's: nothing to say

    def test_an_entry_says_its_order_in_words_the_parser_knows(self):
        text = ctx.get("passport-ind")["text"]
        self.assertEqual(ctx.parse(text, "x")["date_order"], "day first")
        with self.assertRaisesRegex(ValueError, "day first .* or month first"):
            ctx.parse(text.replace("date_order: day first", "date_order: DD/MM/YYYY"), "x")
        with self.assertRaisesRegex(ValueError, "date_order is for a document entry"):
            ctx.parse(ctx.get("names-indian")["text"].replace("used_by:", "date_order: day first\nused_by:"), "x")
        self.assertIn("Dates in numbers: month first.", ctx.reader_block())
        india = next(c for c in ctx.ontology()["countries"] if c["code"] == "IND")
        self.assertIn("dates day first", next(n for n in india["documents"] if n["id"] == "pan-ind")["facts"])
        from fincrime import context_api
        r = context_api.resolve({"document_type": "Passport", "issuing_country": "Brazil"}, id_screening.default_settings())
        self.assertEqual((r["dates"]["order"], r["dates"]["entry"]), ("", None))
        r = context_api.resolve({"document_type": "Driving licence", "issuing_country": "USA"}, id_screening.default_settings())
        self.assertEqual((r["dates"]["order"], r["dates"]["entry"]["entry"]), ("month first", "drivers-licence-usa"))
        self.assertEqual(context_api.entry("pan-ind")["rules"]["date_order"], "day first")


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
                        dates_as_printed={"date_of_birth": "", "date_of_issue": "10/01/2020", "date_of_expiry": "09/01/2030"},
                        extra_fields=[{"label": "Place of Issue", "value": "LUCKNOW"}, {"label": "Surname", "value": "UPADHYAY"},
                                      {"label": "", "value": "x"}],
                        derived=[{"name": "age", "value": "64", "from": "dob"}]), 100, 20
        with mock.patch.object(id_scan.benchmark, "call", call), mock.patch.object(id_scan, "model_ready", lambda: True):
            result = id_scan.scan(b"jpeg", id_scan.models()[0]["id"])
        self.assertIn("extra_fields", seen["schema"]["required"])
        self.assertIn("dates_as_printed", seen["schema"]["required"])
        self.assertIn("- dates_as_printed: each of the three dates exactly as the document prints it", seen["system"])
        self.assertIn("- extra_fields: every other field the document prints", seen["system"])
        self.assertIn("Prints: Surname, Given names, Document number", seen["system"])  # the context layer's list
        read = result["read"]
        self.assertEqual(read["extra_fields"], [{"label": "Place of Issue", "value": "LUCKNOW"}])   # no standard field twice
        self.assertEqual((read["fields"]["date_of_expiry"], read["as_read"]["date_of_expiry"]), ("2030-01-09", "09/01/2030"))
        self.assertEqual(next(c for c in result["checks"] if c["label"] == "Expiry")["state"], "ok")
        row = next(r for st in id_screening.checklist({"read": read, "checks": result["checks"]}, {})["steps"] for r in st["rows"]
                   if r["rule"] == "The AI's JSON post-processed by code")
        self.assertIn("1 date turned into YYYY-MM-DD", row["detail"])
        # the Indian passport prints day first: 10/01/2020 and 09/01/2030 read two ways, the entry puts them in order
        self.assertEqual([(d["key"], d["order"], d["unsure"]) for d in read["date_order"]],
                         [("date_of_issue", "day first", False), ("date_of_expiry", "day first", False)])
        self.assertIn("2 dates that could be read two ways put in order by the context entry Indian passport", row["detail"])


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
