"""The Context API (fincrime/context_api.py): the knowledge as a service any
workflow or AI agent asks, with the entry and version behind each answer;
the menu that puts the knowledge first and the workflow in a sandbox; and
How it learns. No network, no model.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_context_api
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-capi-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, context_api, id_screening, lessons  # noqa: E402

EXPIRED_UK = {"document_type": "Passport", "issuing_country": "United Kingdom",
              "fields": {"full_name": "OLIVER JAMES PEMBERTON", "date_of_birth": "1979-08-23", "document_number": "548213097",
                         "date_of_issue": "2014-02-01", "date_of_expiry": "2024-01-31"}}


class ResolveTests(unittest.TestCase):

    def test_an_id_gets_what_the_knowledge_says_with_its_citations(self):
        s = id_screening.default_settings()
        r = context_api.resolve(EXPIRED_UK, s)
        self.assertEqual(r["document"]["entry"]["entry"], "passport-gbr")
        self.assertEqual([x["rule"] for x in r["rejection"]["would_reject"]], ["expired"])
        self.assertEqual(r["rejection"]["decided_by"]["entry"]["entry"], "passport-gbr")
        self.assertIn("photo page", r["document"]["photo_tip"])
        self.assertIn("names-western", [x["entry"] for x in r["hit_decisions_get"]])
        self.assertEqual(r["compared_across_applications"]["on"], ["number"])
        # the rules find what the code finds: an Aadhaar number whose check digit fails
        aadhaar = context_api.resolve({"document_type": "Aadhaar card", "issuing_country": "India",
                                       "document_number": "2345 6789 0125"}, s)
        self.assertIn("fails its check digit", aadhaar["rules"]["findings"][0])
        self.assertEqual(aadhaar["rejection"]["would_reject"], [])                  # an Aadhaar entry rejects on the image only
        # a type with no entry of its own says so, and Settings' general rule decides
        permit = context_api.resolve({"document_type": "Other identity document", "issuing_country": "Japan"}, s)
        self.assertIsNone(permit["rules"]["entry"])
        self.assertEqual(permit["rejection"]["decided_by"], {"settings": True})
        for bad, words in (({"document_type": "Library card", "issuing_country": "India"}, "document_type"),
                           ({"document_type": "Passport"}, "issuing_country"), ({"kind": "company"}, "company_name")):
            with self.assertRaisesRegex(ValueError, words):
                context_api.resolve(bad, s)

    def test_a_company_gets_who_must_be_identified(self):
        r = context_api.resolve({"kind": "company", "company_name": "NORTHWIND TRADING LTD", "company_number": "1523456X",
                                 "country": "United Kingdom", "company_status": "Active",
                                 "owners": [{"name": "Ms Elena Marie Castellano", "share": "more than 50% but less than 75%", "kind": "person"},
                                            {"name": "Mr Tom Small", "share": "10%", "kind": "person"}]}, {})
        self.assertEqual((r["entry"]["entry"], r["owner_threshold"]), ("company-gbr", 25))
        self.assertEqual([(p["name"], p["must_be_identified"]) for p in r["people"]],
                         [("Elena Marie Castellano", True), ("Tom Small", False)])
        self.assertEqual(next(c for c in r["checks"] if c["label"] == "Company number")["state"], "warn")

    def test_the_layer_and_an_entry(self):
        layer = context_api.layer()
        self.assertEqual(len(layer["entries"]), len(ctx.entries()))
        swe = context_api.entry("passport-swe")
        self.assertEqual((swe["kind"], swe["versions"][0]["version"]), ("document", 1))
        self.assertIn("rejects_on", swe["rules"])
        self.assertIsNone(context_api.entry("nope"))


class ApiTests(unittest.TestCase):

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
        for kind in (lessons.KIND, ctx.KIND):
            for rec in StateStore.records(kind):
                StateStore.delete(kind, [rec["id"]])
        fcc._context_load()
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings())

    def client(self, who="amara.iyer"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def key(self):
        qc = self.client("leah.fernandez")
        qc.post("/screening/settings/intake-keys", data={"name": "Onboarding portal"})
        with qc.session_transaction() as sess:
            return sess["new_intake_key"]["key"]

    def test_any_system_asks_with_a_key_and_sends_corrections_back(self):
        api = fcc.app.test_client()
        self.assertEqual(api.post("/api/v1/context/resolve", json=EXPIRED_UK).status_code, 401)
        h = {"X-API-Key": self.key()}
        r = api.post("/api/v1/context/resolve", json=EXPIRED_UK, headers=h)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["rejection"]["would_reject"][0]["rule"], "expired")
        self.assertEqual(api.post("/api/v1/context/resolve", json={"document_type": "Passport"}, headers=h).status_code, 400)
        self.assertEqual(len(api.get("/api/v1/context", headers=h).get_json()["entries"]), len(ctx.entries()))
        self.assertEqual(api.get("/api/v1/context/entries/company-gbr", headers=h).get_json()["rules"]["owner_threshold"], 25)
        self.assertEqual(api.get("/api/v1/context/entries/nope", headers=h).status_code, 404)
        # a correction from the client's own workflow waits for the QC lead
        sent = api.post("/api/v1/context/lessons", headers=h, json={
            "reference": "CUST-1042", "document_type": "Passport", "issuing_country": "Sweden",
            "what": "Our agents see Swedish passports photographed in a plastic sleeve: the glare hides the date of birth."})
        self.assertEqual(sent.status_code, 201)
        self.assertEqual((sent.get_json()["lesson"], sent.get_json()["entry"]), ("L1", "passport-swe"))
        self.assertEqual(api.post("/api/v1/context/lessons", headers=h, json={"what": "short"}).status_code, 400)
        page = self.client("leah.fernandez").get("/context/learning").data.decode("utf-8")
        for needle in ('id="ctx-lesson-L1"', "Sent by the client&#39;s system", "CUST-1042", "plastic sleeve"):
            self.assertIn(needle, page)
        self.assertNotIn('href="/scan/CUST-1042"', page)                              # the client's reference is not a case here

    def test_the_page_answers_and_the_menu_puts_the_knowledge_first(self):
        c = self.client()
        page = c.get("/context/api").data.decode("utf-8")
        for needle in ('id="capi-calls"', 'id="capi-try"', "The knowledge, not a workflow.", "OLIVER JAMES PEMBERTON"):
            self.assertIn(needle, page)
        import json
        page = c.post("/context/api", data={"body": json.dumps(EXPIRED_UK)}).data.decode("utf-8")
        self.assertIn('id="capi-answer"', page)
        self.assertIn("would be rejected", page)
        self.assertIn("United Kingdom passport", page)
        self.assertIn("Not JSON", c.post("/context/api", data={"body": "{nope"}).data.decode("utf-8"))
        menu = c.get("/context").data.decode("utf-8")
        for needle in (">The knowledge<", ">See it at work<", ">How it learns<", ">Context API<", ">Does it help?<"):
            self.assertIn(needle, menu)
        self.assertLess(menu.index(">The knowledge<"), menu.index(">See it at work<"))
        self.assertLess(menu.index(">Context API<"), menu.index(">Cases<"))
        self.assertIn(">How it learns<", c.get("/context/learning").data.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
