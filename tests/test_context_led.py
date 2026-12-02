"""The context layer leads (fincrime/context.py: decision_entry, cite,
case_use, impact): each document entry says what rejects it and what to tell
a customer whose photo of it could not be used; every case says which
entries and versions decided it ("What the AI knew"); the context page,
where the demo opens, says what that knowledge decided across the cases.
No network.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_context_led
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-ctx-led-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import auto_reject, context as ctx, id_screening, photo_request  # noqa: E402
from fincrime.documents import id_scan  # noqa: E402
from tests.test_photo_request import a_read, blurred  # noqa: E402


def with_context(read):
    read = dict(read)
    read["context"] = ctx.stamp(ctx.matched(read))
    return read


def a_case(read, **extra):
    read = with_context(read)
    case = {"id": "SCAN-C1", "at": "2026-11-26 10:00:00", "status": "open", "read": read, "checks": id_scan.checks(read)}
    case.update(extra)
    return case


class EntryTests(unittest.TestCase):

    def setUp(self):
        ctx.load()

    def test_each_document_says_what_rejects_it_and_its_photo_tip(self):
        docs = {e["id"]: e for e in ctx.entries("document")}
        self.assertEqual(docs["passport-ind"]["rejects_on"], ["expired", "mrz_differs", "image_signs"])
        self.assertEqual(docs["aadhaar-ind"]["rejects_on"], ["image_signs"])
        self.assertIn("not the last page", docs["passport-ind"]["photo_tips"])
        self.assertTrue(all(e["rejects_on"] is not None and e["photo_tips"] for e in docs.values()))
        self.assertEqual(ctx.decision_entry({"document_type": "Passport", "issuing_country": "Japan"})["id"], "passport-icao")
        self.assertEqual(ctx.decision_entry({"document_type": "Residence permit", "issuing_country": "Japan"})["id"],
                         "residence-permit-any")
        self.assertIsNone(ctx.decision_entry({"document_type": "Other identity document", "issuing_country": "Japan"}))
        with self.assertRaises(ValueError):
            ctx.parse(docs["passport-gbr"]["text"].replace("rejects_on: expired", "rejects_on: whatever"), "passport-gbr")
        self.assertEqual(ctx.parse(docs["passport-gbr"]["text"].replace("rejects_on: expired, mrz_differs, image_signs",
                                                                         "rejects_on: none"), "passport-gbr")["rejects_on"], [])
        self.assertIn("rejects_on:", ctx.template())

    def test_the_photo_request_carries_the_entrys_tip(self):
        case = a_case(blurred(issuing_country="India", fields={"nationality": "IND", "document_number": "S3321051"}))
        found = photo_request.problem(case)
        text = photo_request.message(case, found)
        self.assertIn("Photograph the page with your photo (not the last page", text)
        req = photo_request.ask(case, found, "2026-11-26 10:01:00")
        self.assertEqual((req["context"]["entry"], req["context"]["version"]), ("passport-ind", "C1"))


class UseTests(unittest.TestCase):

    def setUp(self):
        ctx.load()

    def test_what_the_ai_knew_on_a_case(self):
        s = id_screening.default_settings()
        case = a_case(a_read(fields={"date_of_expiry": "2024-01-31", "date_of_issue": "2019-02-01"}))
        auto_reject.reject(case, auto_reject.found(case, s), s, "2026-11-26 10:01:00")
        used = ctx.case_use(case)
        rows = {r["id"]: r for r in used["rows"]}
        self.assertEqual(used["rows"][0]["id"], "passport-swe")                                    # the document's entry first
        self.assertIn("rejecting the ID: the document has expired", rows["passport-swe"]["uses"])
        self.assertTrue(any(u.startswith("reading the ID") for u in rows["passport-swe"]["uses"]))
        self.assertIn("reading the ID: the signs of a fake to look for", rows["fraud-signs"]["uses"])
        self.assertEqual(used["versions"], ["C1"])
        self.assertFalse(used["general_reject"])
        permit = a_case(a_read(document_type="Other identity document", fields={"date_of_expiry": "2024-01-31"}))
        auto_reject.reject(permit, auto_reject.found(permit, s), s, "2026-11-26 10:01:00")
        self.assertTrue(ctx.case_use(permit)["general_reject"])                                    # a gap: no entry says

    def test_what_the_knowledge_decided_across_the_cases(self):
        s = id_screening.default_settings()
        rejected = a_case(a_read(fields={"date_of_expiry": "2024-01-31"}))
        auto_reject.reject(rejected, auto_reject.found(rejected, s), s, "2026-11-26 10:01:00")
        decided = a_case(a_read(), screening={"hits": [{"uid": "WC-1", "ai": {"status": "done", "context": {
            "version": "C1", "entries": ["passport-swe", "lessons-screening"]}}}]})
        gap = a_case(a_read(document_type="Other identity document"))
        out = ctx.impact([rejected, decided, gap])
        self.assertEqual((out["reads"], out["covered"], out["rejected"], out["rejected_ctx"], out["hits"], out["hits_ctx"]),
                         (3, 2, 1, 1, 1, 1))
        old = {"read": a_read(), "checks": []}                                                    # read before the context layer
        self.assertEqual((ctx.impact([old])["reads"], ctx.impact([old])["before"]), (0, 1))
        swe = next(r for r in out["rows"] if r["id"] == "passport-swe")
        self.assertEqual((swe["read"], swe["rejected"], swe["hits"]), (2, 1, 1))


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

    def setUp(self):
        ctx.load()
        for rec in StateStore.records("scan"):
            StateStore.delete("scan", [rec["id"]])
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=False)

    def test_the_demo_opens_on_what_the_ai_knows(self):
        c = fcc.app.test_client()
        r = c.post("/login", data={"analyst": "amara.iyer", "password": "1234"})
        self.assertTrue(r.headers["Location"].endswith("/context"))
        page = c.get("/context").data.decode("utf-8")
        for needle in ("What the AI knows", "This is the product.", 'id="ctx-impact"', 'id="ctx-impact-none"'):
            self.assertIn(needle, page)
        menu = page.split('class="side-link')[1]
        self.assertIn("What the AI knows", menu)                                                   # first in the menu
        read = with_context(a_read(fields={"date_of_expiry": "2024-01-31"}))
        result = {"read": read, "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.04, "seconds": 1.0},
                  "checks": id_scan.checks(read), "error": ""}
        with mock.patch.object(id_scan, "scan", lambda *a, **k: dict(result)), \
                mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "x"}):
            sid = c.post("/scan", data={"sample": "expired-passport", "model": "gemini-2.5-flash", "via": "ai"}).headers["Location"].rsplit("/", 1)[-1]
        case = c.get(f"/scan/{sid}").data.decode("utf-8")
        for needle in ('id="ctx-knew"', "What the AI knew", 'id="ctx-knew-passport-swe"', "rejecting the ID: the document has expired",
                       'id="rejection-source"', "What rejects this document is the context layer's"):
            self.assertIn(needle, case)
        self.assertIn('id="ap-knew"', c.get(f"/application/{sid}").data.decode("utf-8"))
        page = c.get("/context").data.decode("utf-8")
        self.assertIn('id="ctx-impact-passport-swe"', page)
        self.assertIn("1 of 1", page)



class KnewMergeTests(unittest.TestCase):
    """Entries that did the same thing on a case share one card of "What the AI knew"."""
    ROWS = [{"id": "passport-swe", "title": "Swedish passport", "kind": "document", "uses": ["reading the ID", "the checks"]},
            {"id": "fraud-log", "title": "Fraud patterns log", "kind": "fraud", "uses": ["reading the ID: the signs of a fake"]},
            {"id": "risk", "title": "Risk methodology", "kind": "rules", "uses": ["rating the risk: Medium"]},
            {"id": "fake-signs", "title": "Signs of a fake", "kind": "fraud", "uses": ["reading the ID: the signs of a fake"]},
            {"id": "passport-any", "title": "Any passport", "kind": "document", "uses": ["reading the ID"]}]

    def test_the_same_uses_make_one_row(self):
        rows = ctx.merge_same(self.ROWS)
        self.assertEqual([[e["id"] for e in r["entries"]] for r in rows],
                         [["passport-swe"], ["fraud-log", "fake-signs"], ["risk"], ["passport-any"]])
        self.assertEqual(rows[1]["id"], "fraud-log")
        self.assertEqual(ctx.merge_same([]), [])

    def test_the_card_names_both_and_keeps_each_anchor(self):
        with fcc.app.test_request_context():
            card = str(fcc.app.jinja_env.get_template("_context_knew.html").module.knew_card(
                {"rows": self.ROWS, "versions": ["C1"], "general_reject": False, "before": False}))
        self.assertEqual(card.count('class="ctx-knew-row"'), 4)
        self.assertIn('id="ctx-knew-fraud-log"', card)
        self.assertIn('id="ctx-knew-fake-signs"', card)                 # the second entry keeps its anchor
        self.assertIn(">Fraud patterns log</a> and <a", card)
        self.assertEqual(card.count("the signs of a fake"), 1)


if __name__ == "__main__":
    unittest.main()
