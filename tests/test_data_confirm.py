"""Data Confirm on the case page (fincrime/data_confirm): the analyst confirms
the name, the birthday and the nationality the AI read, each one, correcting
what it read wrong; a correction runs the checks again, screens the person
again on the free list (never on Didit, even when Settings screens on Didit
AML) and goes to the QC lead as a lesson. Resubmit asks the customer for a new
photo, Escalate sends the case to the escalation PIC, RFI asks the customer
for information and the case waits on the answer. The reader, the AI and
Didit are stood in for: no network.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_data_confirm
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-dc-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, data_confirm, id_screening, lessons  # noqa: E402
from fincrime.adapters import didit  # noqa: E402
from fincrime.documents import id_scan  # noqa: E402
from tests.test_context_led import with_context  # noqa: E402
from tests.test_photo_request import a_read  # noqa: E402


class DataConfirmTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        fcc.app.testing = True
        fcc.app.secret_key = "test"
        cls.before = (fcc.CASE_BOOK, fcc.WORKFLOW_SHOWN)
        fcc.CASE_BOOK, fcc.WORKFLOW_SHOWN = "screening", True
        StateStore.clear()
        fcc._load_seed()

    @classmethod
    def tearDownClass(cls):
        fcc.CASE_BOOK, fcc.WORKFLOW_SHOWN = cls.before
        StateStore.clear()
        fcc._load_seed()

    def setUp(self):
        ctx.load()
        for kind in ("scan", lessons.KIND):
            for rec in StateStore.records(kind):
                StateStore.delete(kind, [rec["id"]])
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=False)
        self.c = fcc.app.test_client()
        self.c.post("/login", data={"analyst": "amara.iyer", "password": "1234"})

    def new_case(self):
        read = with_context(a_read(fields={"date_of_expiry": "2033-01-01", "date_of_issue": "2023-01-02"}))
        result = {"read": read, "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.01, "seconds": 1.0},
                  "checks": id_scan.checks(read), "error": ""}
        with mock.patch.object(id_scan, "scan", lambda *a, **k: dict(result)), \
                mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "x"}):
            r = self.c.post("/scan", data={"sample": "expired-passport", "model": "gemini-2.5-flash", "via": "ai"})
        sid = r.headers["Location"].rsplit("/", 1)[-1]
        self.assertEqual(fcc._scan(sid)["status"], "open")
        return sid

    def post(self, sid, **form):
        with mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "x"}):
            return self.c.post(f"/scan/{sid}/data-confirm", data=form, follow_redirects=True).data.decode("utf-8")

    def confirm_all(self, sid, **values):
        f = fcc._scan(sid)["read"]["fields"]
        form = {"action": "confirm", "summary": values.pop("summary", "")}
        for key, _ in data_confirm.FIELDS:
            form[key] = values.get(key, f.get(key, ""))
            form["confirmed_" + key] = "1"
        return self.post(sid, **form)

    def test_the_button_and_the_window_are_on_an_open_case(self):
        sid = self.new_case()
        page = self.c.get(f"/scan/{sid}").data.decode("utf-8")
        for needle in ('id="dc-open"', 'id="dc-modal"', 'name="confirmed_full_name"', 'id="dc-resubmit"', 'id="dc-escalate"',
                       'id="dc-rfi"', 'id="dc-ok"', "never on Didit"):
            self.assertIn(needle, page)

    def test_each_field_must_be_confirmed_and_a_birthday_must_be_a_date(self):
        sid = self.new_case()
        page = self.post(sid, action="confirm", full_name="TOMAS ERIK LINDQVIST", date_of_birth="1992-06-05", nationality="SWE")
        self.assertIn("Confirm each field first", page)
        self.assertNotIn("data_confirm", fcc._scan(sid))
        page = self.confirm_all(sid, date_of_birth="05/06/1992")
        self.assertIn("must be a date", page)
        self.assertNotIn("data_confirm", fcc._scan(sid))

    def test_confirmed_as_read_changes_nothing(self):
        sid = self.new_case()
        before = fcc._scan(sid)["screening"]["at"]
        page = self.confirm_all(sid, summary="All matches the ID.")
        self.assertIn("Data confirmed as the AI read it", page)
        rec = fcc._scan(sid)
        self.assertEqual(rec["data_confirm"]["changes"], [])
        self.assertEqual(rec["screening"]["at"], before)
        self.assertEqual(StateStore.records(lessons.KIND), [])
        self.assertIn('id="dc-card"', self.c.get(f"/scan/{sid}").data.decode("utf-8"))

    def test_a_correction_rechecks_rescreens_on_the_free_list_and_teaches(self):
        sid = self.new_case()
        fcc.SCREEN_SETTINGS["didit"] = dict(fcc.SCREEN_SETTINGS["didit"], api_key="k")
        fcc.SCREEN_SETTINGS["screening_source"] = "didit_aml"          # Settings screens on Didit: a correction still does not
        self.assertEqual(id_screening.source(fcc.SCREEN_SETTINGS), "didit_aml")
        with mock.patch.object(didit, "aml_screen", side_effect=AssertionError("Didit must not be called")):
            page = self.confirm_all(sid, full_name="TOMAS ERIK LINDQUIST", summary="The AI swapped a letter.")
        self.assertIn("never uses Didit", page)
        rec = fcc._scan(sid)
        self.assertEqual(rec["read"]["fields"]["full_name"], "TOMAS ERIK LINDQUIST")
        self.assertEqual([(c["field"], c["ai"], c["now"]) for c in rec["data_confirm"]["changes"]],
                         [("full_name", "TOMAS ERIK LINDQVIST", "TOMAS ERIK LINDQUIST")])
        self.assertEqual(rec["screening"]["source"], "stand-in")
        self.assertEqual(rec["screening"]["person"]["name"], "TOMAS ERIK LINDQUIST")
        taught = StateStore.records(lessons.KIND)
        self.assertEqual(len(taught), 1)
        self.assertEqual((taught[0]["as_read"], taught[0]["should"]), ("TOMAS ERIK LINDQVIST", "TOMAS ERIK LINDQUIST"))
        card = self.c.get(f"/scan/{sid}").data.decode("utf-8")
        self.assertIn('id="dc-change-full_name"', card)
        self.assertIn("Confirm the data again", card)

    def test_resubmit_asks_the_customer_in_the_analyst_s_name(self):
        sid = self.new_case()
        self.assertIn("Pick what is wrong", self.post(sid, action="resubmit"))
        self.post(sid, action="resubmit", problems=["blurred", "glare"], note="Too blurred to read the number.")
        rec = fcc._scan(sid)
        self.assertEqual(rec["photo_request"]["status"], "waiting")
        self.assertEqual(rec["photo_request"]["problems"], ["blurred", "glare"])
        self.assertTrue(rec["photo_request"]["analyst"])
        summary = id_screening.case_summary(rec, fcc.SCREEN_SETTINGS)
        self.assertEqual(summary["label"], "Waiting on the customer")
        self.assertTrue(summary["reasons"][0].startswith("An analyst asked the customer for a new photo"))
        self.assertEqual(data_confirm.can_confirm(rec), "The case waits on the customer's new photo.")

    def test_escalate_sends_the_case_to_the_pic(self):
        sid = self.new_case()
        self.assertIn("Say why", self.post(sid, action="escalate"))
        self.post(sid, action="escalate", note="The photo looks pasted on.")
        esc = fcc._scan(sid)["escalation"]
        self.assertEqual((esc["status"], esc["kind"], esc["by"]), ("open", "fraud", fcc.ANALYST_BY_KEY["amara.iyer"]["email"]))
        self.assertEqual(esc["reasons"][0]["detail"], "The photo looks pasted on.")

    def test_an_rfi_holds_the_case_with_the_customer_until_answered(self):
        sid = self.new_case()
        self.post(sid, action="rfi", question="Please send the back of your ID card.")
        rec = fcc._scan(sid)
        self.assertTrue(data_confirm.rfi_waiting(rec))
        summary = id_screening.case_summary(rec, fcc.SCREEN_SETTINGS)
        self.assertEqual(summary["label"], "Waiting on the customer")
        self.assertIn("Please send the back of your ID card.", summary["reasons"][0])
        self.assertEqual(id_screening.auto_verify(rec, dict(fcc.SCREEN_SETTINGS, auto_verify=True)), "")
        self.assertIn('id="dc-rfi-answer"', self.c.get(f"/scan/{sid}").data.decode("utf-8"))
        self.post(sid, action="rfi_answer", answer="Sent the back of the card by email.")
        rec = fcc._scan(sid)
        self.assertEqual((rec["rfi"]["status"], rec["rfi"]["answer"]), ("answered", "Sent the back of the card by email."))
        self.assertNotEqual((id_screening.case_summary(rec, fcc.SCREEN_SETTINGS) or {}).get("label"), "Waiting on the customer")
        self.assertEqual(rec["requests"][-1]["answer"], "Sent the back of the card by email.")


if __name__ == "__main__":
    unittest.main()
