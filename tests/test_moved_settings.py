"""Four values that were fixed in the code, now the client's to change, each
deciding as before until someone does: the proof-of-address reader's
instructions (Settings), who decides an escalated payout (payout_by in the
Escalation entry), how alike two spellings of a name must be to name the
same person (Settings' same_name_min), and how new a company is for a note
(new_company_months in a company entry). No network, no model.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_moved_settings
"""
import os
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-moved-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import (across, benchmark, context as ctx, escalation, id_screening, kyb, payout, photo_request,  # noqa: E402
                      poa)
from fincrime.documents import id_scan  # noqa: E402
from tests.test_photo_request import a_read  # noqa: E402

POA_READ = {"readable": True, "document_type": "Utility bill", "name": "ELENA CASTELLANO", "address": "1 High St", "issued_on": "",
            "issuer": "Water Co", "problems": [], "altered": False, "note": ""}


def _entry_text(entry_id, old, new):
    with open(os.path.join(ROOT, "fincrime", "data", "context", entry_id + ".md"), encoding="utf-8") as fh:
        text = fh.read()
    assert old in text, (entry_id, old)
    return text.replace(old, new)


class MovedTests(unittest.TestCase):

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
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings())
        for rec in StateStore.records(ctx.KIND):
            StateStore.delete(ctx.KIND, [rec["id"]])
        ctx.load()

    def tearDown(self):
        for rec in StateStore.records(ctx.KIND):
            StateStore.delete(ctx.KIND, [rec["id"]])
        ctx.load()

    def client(self, who="leah.fernandez"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def save_entry(self, entry_id, old, new):
        """A new version of an entry, as the QC lead saves one on the page."""
        r = self.client().post(f"/context/{entry_id}", data={"text": _entry_text(entry_id, old, new), "note": "A test of the line."},
                               follow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn(new.strip(), ctx.get(entry_id)["text"], r.data.decode("utf-8")[:3000])

    def test_the_proof_of_address_reader_takes_its_instructions_from_settings(self):
        seen = []

        def call(model, content, system=None, schema=None):
            seen.append(system)
            return dict(POA_READ), 10, 10
        mine = "Read the bill in the picture: the name, the address and the date it was issued, exactly as printed. " * 2
        with mock.patch.object(id_scan, "model_ready", lambda: True), mock.patch.object(benchmark, "call", call):
            poa.read(b"jpeg", case=None)
            poa.read(b"jpeg", case=None, instructions=mine)
        self.assertTrue(seen[0].startswith(poa.SYSTEM))                          # the default, as before
        self.assertTrue(seen[1].startswith(mine.strip()))
        self.assertNotIn(poa.SYSTEM[:60], seen[1])
        # the QC lead edits them on Settings; the default text saved back is stored as "the default"
        qc = self.client()
        page = qc.get("/screening/settings").data.decode("utf-8")
        self.assertIn('id="settings-poa-reader"', page)
        self.assertIn(poa.SYSTEM.strip()[:80], page)
        s = fcc.SCREEN_SETTINGS
        form = {"models_form": "1", "llm_retries": "1", "llm_retry_wait": "5", "screen_workers": "2", "reader_instructions": "",
                "examples": "6", "name_threshold": "65", "max_hits": "5", "m_rows": str(len(s["models"]))}
        for i, m in enumerate(s["models"]):
            form.update({f"m_id_{i}": m["id"], f"m_label_{i}": m["label"], f"m_provider_{i}": m["provider"],
                         f"m_in_{i}": str(m["price"][0]), f"m_out_{i}": str(m["price"][1])})
            form.update({f"m_{k}_{i}": "1" for k, on in (("reads", m["reads"]), ("decides", m["decides"]),
                                                          ("thinking", not m["no_thinking"])) if on})
        qc.post("/screening/settings", data=dict(form, poa_reader_instructions=mine))
        self.assertEqual(s["poa_reader_instructions"], mine.strip())
        refused = qc.post("/screening/settings", data=dict(form, poa_reader_instructions="Too short."), follow_redirects=True)
        self.assertIn("too short to read a bill", refused.data.decode("utf-8"))
        self.assertEqual(s["poa_reader_instructions"], mine.strip())
        qc.post("/screening/settings", data=dict(form, poa_reader_instructions=poa.SYSTEM))
        self.assertEqual(s["poa_reader_instructions"], "")

    def test_who_decides_an_escalated_payout_is_the_escalation_entrys(self):
        self.assertEqual(escalation.rules()["payout_by"], ["L2"])                   # as the code had it
        self.assertEqual(payout.decides(), ("L2",))
        case = {"id": "SCAN-P1", "read": a_read(fields={"full_name": "MARIA ELENA LOPEZ GARCIA", "surname": "LOPEZ GARCIA",
                                                         "given_names": "MARIA ELENA"})}
        rec = payout.check(case, "Ana Ruiz", "amara")
        self.assertIn("Escalated to L2, who rejects the payout", rec["why"])
        with self.assertRaisesRegex(ValueError, "Only L2 decides"):
            payout.decide(case, 1, "reject", "", "amara", {"L1"})
        self.save_entry("escalation-rules", "payout_by: L2\n", "payout_by: EDD, QC\n")
        self.assertEqual(payout.decides(), ("EDD", "QC"))
        with self.assertRaisesRegex(ValueError, "Only EDD or QC decides"):
            payout.decide(case, 1, "reject", "", "nisha", {"L2"})
        self.assertEqual(payout.decide(case, 1, "reject", "", "leah", {"QC"})["status"], "rejected")
        self.assertIn("Escalated to EDD or QC", payout.check(case, "Ana Ruiz", "amara")["why"])
        with self.assertRaisesRegex(ValueError, "payout_by"):
            ctx.parse(_entry_text("escalation-rules", "payout_by: L2\n", "payout_by: Bob\n"), "escalation-rules")

    def test_how_alike_two_names_must_be_is_a_setting(self):
        self.assertEqual(photo_request.same_name_min(), 70)                         # as the code had it
        self.assertTrue(photo_request._names_alike("ELENA MARIE CASTELANO", "ELENA MARIE CASTELLANO"))
        first = {"fields": {"full_name": "ELENA MARIE CASTELLANO", "date_of_birth": "1989-04-17"}}
        again = {"fields": {"full_name": "ELENA MARIE CASTELANO", "date_of_birth": "1989-04-17"}}
        self.assertTrue(across.same_person(first, again))
        qc = self.client()
        self.assertIn('id="settings-same-name"', qc.get("/screening/settings").data.decode("utf-8"))
        form = {"checks_form": "1", "min_age": "18", "band_exact": "99", "band_strong": "90", "band_medium": "80",
                "alert_reasons": "Same person\nDifferent person", "risk_levels": "Low\nHigh", "examples": "6",
                "name_threshold": "65", "max_hits": "5"}
        qc.post("/screening/settings", data=dict(form, same_name_min="100"))
        self.assertEqual(fcc.SCREEN_SETTINGS["same_name_min"], 100)
        self.assertFalse(photo_request._names_alike("ELENA MARIE CASTELANO", "ELENA MARIE CASTELLANO"))   # no misspelling allowed
        self.assertFalse(across.same_person(first, again))
        self.assertTrue(photo_request._names_alike("ELENA MARIE CASTELLANO", "CASTELLANO ELENA MARIE"))  # the order never mattered
        refused = qc.post("/screening/settings", data=dict(form, same_name_min="20"), follow_redirects=True).data.decode("utf-8")
        self.assertIn("same person from 50 to 100%", refused)
        self.assertEqual(fcc.SCREEN_SETTINGS["same_name_min"], 100)

    def test_how_new_a_company_is_for_a_note_is_the_company_entrys(self):
        today = date(2026, 12, 7)
        read = {"document_type": "Company register extract", "company_name": "NEW CO LTD", "company_number": "", "country": "Germany",
                "company_status": "Active", "incorporated": "2026-10-01"}
        entry = kyb.entry_for(read)
        self.assertEqual(kyb.new_months(entry)[0], 3)                                  # as the code had it
        row = next(c for c in kyb.checks(read, entry, today) if c["label"] == "Incorporated")
        self.assertEqual(row["state"], "info")
        self.assertIn("under 3 months old, a note for the analyst (Any country's company register extract", row["detail"])
        older = dict(read, incorporated="2026-08-01")
        self.assertEqual(next(c for c in kyb.checks(older, entry, today) if c["label"] == "Incorporated")["state"], "ok")
        self.save_entry("company-any", "new_company_months: 3\n", "new_company_months: 6\n")
        entry = kyb.entry_for(read)
        self.assertEqual(next(c for c in kyb.checks(older, entry, today) if c["label"] == "Incorporated")["state"], "info")
        self.save_entry("company-any", "new_company_months: 3\n", "new_company_months: 0\n")      # from the file again
        entry = kyb.entry_for(read)
        self.assertEqual(next(c for c in kyb.checks(read, entry, today) if c["label"] == "Incorporated")["state"], "ok")
        # a country's own entry without the line falls back to the every-country one
        uk = kyb.entry_for(dict(read, country="United Kingdom"))
        self.assertEqual((uk["id"], kyb.new_months(uk)[1]["id"]), ("company-gbr", "company-any"))
        with self.assertRaisesRegex(ValueError, "new_company_months"):
            ctx.parse(_entry_text("passport-gbr", "used_by:", "new_company_months: 3\nused_by:"), "passport-gbr")


if __name__ == "__main__":
    unittest.main()
