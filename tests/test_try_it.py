"""Try it: the knowledge on one ID, without a workflow. With the workflow off
(the ID screening demo by default) the menu is the knowledge and Try it; the
workflow screens open Try it (a case's page: that case's result); an ID tried
shows what the knowledge decided, what the customer is told and the entries
it used. CONSOLE_WORKFLOW=on brings the screens back. The reader and the AI
are stood in for: no network.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_try_it
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-try-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, id_screening  # noqa: E402
from fincrime.documents import id_scan  # noqa: E402
from tests.test_context_led import with_context  # noqa: E402
from tests.test_photo_request import a_read  # noqa: E402


class TryItTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        fcc.app.testing = True
        fcc.app.secret_key = "test"
        cls.before = (fcc.CASE_BOOK, fcc.WORKFLOW_SHOWN)
        fcc.CASE_BOOK = "screening"
        StateStore.clear()
        fcc._load_seed()

    @classmethod
    def tearDownClass(cls):
        fcc.CASE_BOOK, fcc.WORKFLOW_SHOWN = cls.before
        StateStore.clear()
        fcc._load_seed()

    def setUp(self):
        fcc.WORKFLOW_SHOWN = False
        ctx.load()
        for rec in StateStore.records("scan"):
            StateStore.delete("scan", [rec["id"]])
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=False)

    def client(self):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": "amara.iyer", "password": "1234"})
        return c

    def try_expired(self, c):
        read = with_context(a_read(fields={"date_of_expiry": "2024-01-31"}))
        result = {"read": read, "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.04, "seconds": 1.0},
                  "checks": id_scan.checks(read), "error": ""}
        with mock.patch.object(id_scan, "scan", lambda *a, **k: dict(result)), \
                mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "x"}):
            r = c.post("/try", data={"sample": "expired-passport", "model": "gemini-2.5-flash", "via": "ai"})
        self.assertIn("/try/SCAN-", r.headers["Location"])
        return r.headers["Location"].rsplit("/", 1)[-1]

    def test_the_menu_is_the_knowledge_and_try_it(self):
        page = self.client().get("/try").data.decode("utf-8")
        menu = page.split('class="app-nav"')[1].split("</nav>")[0]
        for word in ("What the AI knows", "Screening SOP", "Context API", "Try it", "Settings"):
            self.assertIn(word, menu)
        for word in ("See it at work", ">Cases<", ">Businesses<", "Trackers &amp; QC", "AI QA"):
            self.assertNotIn(word, menu)
        self.assertIn('id="try-none"', page)

    def test_an_id_tried_shows_what_the_knowledge_decided(self):
        c = self.client()
        sid = self.try_expired(c)
        page = c.get(f"/try/{sid}").data.decode("utf-8")
        for needle in ('id="try-verdict"', ">Rejected<", 'id="try-told"', 'id="try-knew"', 'id="try-knew-passport-swe"',
                       "rejecting the ID: the document has expired", 'id="try-results"', 'id="try-captured"'):
            self.assertIn(needle, page)
        for workflow in ('id="ap-open-case"', "Reopen", "escalation PIC confirms", 'name="assign'):
            self.assertNotIn(workflow, page)
        listed = c.get("/try").data.decode("utf-8")
        self.assertIn(f'id="tried-{sid}"', listed)
        self.assertIn(">Rejected<", listed)

    def test_the_workflow_screens_open_try_it(self):
        c = self.client()
        sid = self.try_expired(c)
        for url, to in (("/scan", "/try"), (f"/scan/{sid}", f"/try/{sid}"), (f"/application/{sid}", f"/try/{sid}"),
                        (f"/scan/{sid}/screening", f"/try/{sid}"), ("/kyb", "/try"), ("/screening/trackers", "/try"), ("/qa", "/try")):
            r = c.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertTrue(r.headers["Location"].endswith(to), (url, r.headers["Location"]))
        self.assertEqual(c.get("/context").status_code, 200)

    def test_didit_s_answer_is_on_the_result_and_its_button_comes_back(self):
        c = self.client()
        sid = self.try_expired(c)
        fcc._screen_update(sid, lambda r: r.update(status="open", idv={
            "provider": "Didit", "status": "Declined", "at": "2026-12-01 10:00:00", "cost": 0.2, "document_type": "Passport",
            "full_name": "SOMEONE ELSE", "date_of_birth": "2001-02-14", "document_number": "XB0442IB1",
            "warnings": [{"text": "MRZ is not valid", "declines": True, "risk": "high"}], "quality": {"overall_score": 82.5}}))
        didit_before = dict(fcc.SCREEN_SETTINGS["didit"])
        fcc.SCREEN_SETTINGS["didit"] = dict(didit_before, api_key="k")           # a key: Didit counts as on (no call is made)
        try:
            page = c.get(f"/try/{sid}").data.decode("utf-8")
            for needle in ('id="try-vendor"', 'id="id-vendor"', ">Declined<", "MRZ is not valid", "82.5/100", "$0.20",
                           "Date of birth differs", 'name="back" value="try"'):
                self.assertIn(needle, page)
            with mock.patch.object(fcc, "_idv_start", lambda *a, **k: None):
                r = c.post(f"/scan/{sid}/idv", data={"back": "try"})
            self.assertTrue(r.headers["Location"].endswith(f"/try/{sid}"))
            self.assertEqual(fcc._scan(sid)["idv"]["status"], "pending")
            self.assertIn("this page refreshes when it answers", c.get(f"/try/{sid}").data.decode("utf-8"))
        finally:
            fcc.SCREEN_SETTINGS["didit"] = didit_before

    def test_the_workflow_comes_back_when_switched_on(self):
        fcc.WORKFLOW_SHOWN = True
        c = self.client()
        self.assertEqual(c.get("/scan").status_code, 200)
        menu = c.get("/try").data.decode("utf-8").split('class="app-nav"')[1].split("</nav>")[0]
        self.assertIn("See it at work", menu)
        self.assertIn("Try it", menu)


if __name__ == "__main__":
    unittest.main()
