"""Reject by itself (fincrime/auto_reject.py and its pages): an expired ID, one
whose printed details differ from its MRZ, or an image that is a screen
capture is rejected without an analyst, with its reasons and the customer's
message (why, for an SOP reason; nothing that gives a fraud away). An image
finding rejects before a new photo is asked for; the others only on a photo
good enough to trust. Settings chooses what rejects; an analyst can reopen.
No network: the reader and the AI are stood in for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_auto_reject
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-reject-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from tests import process_off  # noqa: E402
setUpModule, tearDownModule = process_off.module()     # the console's own mechanics, without the client's process
from fincrime import ai_qa, auto_reject, before_after, id_screening, sop_parts  # noqa: E402
from fincrime.documents import id_scan, samples  # noqa: E402
from tests.test_photo_request import a_read, blurred  # noqa: E402


def expired(**change):
    return a_read(**dict({"fields": {"date_of_expiry": "2024-01-31", "date_of_issue": "2014-02-01"}}, **change))


def a_case(read, **extra):
    case = {"id": "SCAN-R1", "at": "2026-11-26 10:00:00", "status": "open", "read": read, "checks": id_scan.checks(read)}
    case.update(extra)
    return case


class RuleTests(unittest.TestCase):

    def test_what_rejects_is_the_context_layers(self):
        s = id_screening.default_settings()
        self.assertEqual(auto_reject.chosen(s), ["expired", "mrz_differs", "image_signs"])
        reasons = auto_reject.found(a_case(expired()), s)
        self.assertEqual([r["rule"] for r in reasons], ["expired"])
        self.assertIn("Expired on 2024-01-31", reasons[0]["detail"])
        self.assertEqual(auto_reject.found(a_case(a_read()), s), [])
        self.assertEqual(auto_reject.found(a_case(expired()), dict(s, auto_reject=False)), [])
        # the Swedish passport's entry says what rejects it, whatever Settings' general list says
        keys, source = auto_reject.rules_for(a_case(expired()), dict(s, auto_reject_on=["under_age"]))
        self.assertEqual((keys, source["entry"], source["title"]), (["expired", "mrz_differs", "image_signs"], "passport-swe",
                                                                     "Swedish passport"))
        self.assertEqual(len(auto_reject.found(a_case(expired()), dict(s, auto_reject_on=["under_age"]))), 1)
        # a type the context layer has no entry for follows Settings' general rule
        permit = expired(document_type="Other identity document")
        self.assertEqual(auto_reject.rules_for(a_case(permit), s)[1], {"settings": True})
        # any country's residence permit: the general entry says, as Settings did before it
        any_permit = auto_reject.rules_for(a_case(expired(document_type="Residence permit")), dict(s, auto_reject_on=["under_age"]))
        self.assertEqual((any_permit[0], any_permit[1]["entry"]), (["expired", "mrz_differs", "image_signs"], "residence-permit-any"))
        self.assertEqual(auto_reject.found(a_case(permit), dict(s, auto_reject_on=["under_age"])), [])
        # an Aadhaar card's entry rejects on the image only: it has no expiry to reject on
        aadhaar = a_case(a_read(document_type="Aadhaar card", issuing_country="India"))
        self.assertEqual(auto_reject.rules_for(aadhaar, s)[0], ["image_signs"])
        # a rule switched off is not checked, so it never rejects
        off = a_case(expired(), checks=id_scan.checks(expired(), rules={"expired": "off"}))
        self.assertEqual(auto_reject.found(off, s), [])
        # a screen capture is a finding of its own, on the image
        shot = a_case(a_read(image_signs=["screen capture"], note="A photo viewer window and a taskbar around the passport."))
        rows = {c["label"]: c for c in shot["checks"]}
        self.assertIn("Screen capture: A photo viewer window", rows[id_scan.IMAGE_CHECK]["detail"])
        self.assertEqual([r["rule"] for r in auto_reject.found(shot, s, auto_reject.IMAGE)], ["image_signs"])
        self.assertIn("image_signs", id_scan.SCHEMA["required"])

    def test_the_customer_is_told_why_unless_it_is_fraud(self):
        s = id_screening.default_settings()
        case = a_case(expired())
        auto_reject.reject(case, auto_reject.found(case, s), s, "2026-11-26 10:01:00")
        self.assertTrue(auto_reject.is_rejected(case))
        self.assertEqual(case["rejection"]["context"]["entry"], "passport-swe")              # which entry decided, and its version
        self.assertIn("under the context layer's Swedish passport entry (C1)", case["closed"]["note"])
        self.assertEqual((case["closed"]["outcome"], case["closed"]["auto"], case["rejection"]["fraud"]), ("Rejected", True, False))
        self.assertIn("We cannot accept the passport you sent: it expired on 2024-01-31", case["rejection"]["message"])
        shot = a_case(a_read(image_signs=["screen capture"]))
        auto_reject.reject(shot, auto_reject.found(shot, s), s, "2026-11-26 10:01:00")
        self.assertTrue(shot["rejection"]["fraud"])
        self.assertIn("We could not verify your identity", shot["rejection"]["message"])
        self.assertNotIn("screen", shot["rejection"]["message"])                       # never what gave it away
        auto_reject.reopen(shot, "amara", "2026-11-26 10:05:00")
        self.assertEqual(shot["status"], "open")
        self.assertEqual(auto_reject.found(shot, s), [])                               # reopened: not rejected again
        self.assertIn("Reopened by an analyst", id_screening.case_summary(shot, s)["reasons"][0])
        with self.assertRaises(ValueError):
            auto_reject.reopen(shot, "amara", "2026-11-26 10:06:00")

    def test_didits_decline_rejects_only_when_settings_say_so(self):
        s = id_screening.default_settings()
        case = a_case(a_read(), idv={"provider": "Didit", "status": "Declined", "warnings": [{"text": "Screen capture", "declines": True}]})
        self.assertEqual(auto_reject.didit_found(case, s), [])
        self.assertEqual(auto_reject.didit_found(case, dict(s, auto_reject_didit=True))[0]["detail"], "Screen capture")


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

    def upload(self, c, sample, *reads):
        self.reads = list(reads)
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide):
            r = c.post("/scan", data={"sample": sample, "model": "gemini-2.5-flash", "via": "ai"})
        self.assertEqual(r.status_code, 302)
        return r.headers["Location"].rsplit("/", 1)[-1]

    def test_an_expired_id_is_rejected_and_an_analyst_can_reopen_it(self):
        c = self.client()
        sid = self.upload(c, "expired-passport", expired())
        rec = fcc._scan(sid)
        self.assertTrue(auto_reject.is_rejected(rec))
        self.assertNotIn("screening", rec)                                              # nobody screened
        page = c.get(f"/scan/{sid}").data.decode("utf-8")
        for needle in ('id="rejection"', "Rejected by the AI", "The document has expired", "it expired on 2024-01-31",
                       'id="rejection-reopen"', "Closed: Rejected", "Not screened: the AI rejected the ID first"):
            self.assertIn(needle, page)
        self.assertIn('id="rejection"', c.get(f"/application/{sid}").data.decode("utf-8"))
        cases = c.get("/scan").data.decode("utf-8")
        self.assertIn('id="chip-rejected"', cases)
        self.assertIn("Not searched: rejected first", cases)
        self.assertTrue(c.get(f"/scan/{sid}/data.json").get_json()["auto_rejected"])
        qa = ai_qa.page(fcc._scans(), fcc.SCREEN_SETTINGS)
        self.assertEqual(qa["totals"]["rejected"], 1)
        self.assertIn("rejected", [p["key"] for p in qa["charts"]["cases"]["parts"]])
        with mock.patch.object(id_screening, "decide", self.decide):
            page = c.post(f"/scan/{sid}/reopen", follow_redirects=True).data.decode("utf-8")
        self.assertIn("Reopened: the case is with a person now", page)
        rec = fcc._scan(sid)
        self.assertEqual(rec["status"], "open")
        self.assertIn("screening", rec)
        self.assertIn('id="rejection-reopened"', c.get(f"/scan/{sid}").data.decode("utf-8"))

    def test_an_image_finding_rejects_before_a_new_photo_is_asked_for(self):
        c = self.client()
        shot = blurred(image_signs=["screen capture"], note="A window bar and a taskbar")
        sid = self.upload(c, "screen-capture", shot)
        rec = fcc._scan(sid)
        self.assertTrue(auto_reject.is_rejected(rec))
        self.assertNotIn("photo_request", rec)                                         # never asked for another photo
        # a blurred expired ID is asked for again, not rejected on a read nobody can trust
        sid = self.upload(c, "blurred-photo", blurred(fields={"date_of_expiry": "2024-01-31"}))
        rec = fcc._scan(sid)
        self.assertFalse(auto_reject.is_rejected(rec))
        self.assertEqual(rec["photo_request"]["status"], "waiting")
        # the new photo is sharp and still expired: rejected now
        self.reads = [expired()]
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide):
            page = c.post(f"/scan/{sid}/photo", data={"retake": "1"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("the AI rejected the ID: The document has expired", page)
        self.assertTrue(auto_reject.is_rejected(fcc._scan(sid)))

    def test_switched_off_the_case_goes_to_a_person(self):
        fcc.SCREEN_SETTINGS["auto_reject"] = False
        sid = self.upload(self.client(), "expired-passport", expired())
        rec = fcc._scan(sid)
        self.assertFalse(auto_reject.is_rejected(rec))
        self.assertIn("screening", rec)

    def test_the_pages_say_what_rejects(self):
        c = self.client()
        for url, needles in (("/overview", ('id="lp-reject-row"', 'id="who-ai-reject"', "Rejects an ID")),
                             ("/before-after", ('id="ba-reject"', "Rejected by itself on what its document&#39;s entry in the knowledge says")),
                             ("/screening/sop", ("Reject what cannot be accepted", "Rejects by itself for the", 'id="sop-doc-aadhaar-ind"',
                                                 "Photo tip: the front of the card")),
                             ("/screening/settings", ('id="settings-reject"', 'id="reject-image_signs"', 'id="reject-by-entry"'))):
            page = c.get(url).data.decode("utf-8")
            for needle in needles:
                self.assertIn(needle, page, url)
        qc = self.client("leah.fernandez")
        form = {"reject_form": "1", "auto_reject": "1", "reject_under_age": "1", "examples": "6", "name_threshold": "65", "max_hits": "5"}
        with mock.patch.object(fcc, "_save"):
            qc.post("/screening/settings", data=form)
        self.assertEqual((fcc.SCREEN_SETTINGS["auto_reject_on"], fcc.SCREEN_SETTINGS["auto_reject_didit"]), (["under_age"], False))
        rows = [r for sec in before_after.page(fcc.SCREEN_SETTINGS, [], [], False) for r in sec["rows"]]
        self.assertTrue(next(r for r in rows if r["key"] == "reject")["off"])                # off on Settings: says so
        steps = sop_parts.process(fcc.SCREEN_SETTINGS, "R", "D", "S", "v3", False)
        self.assertEqual([x["step"] for x in steps][3:5], ["Check the data rules", "Reject what cannot be accepted"])

    def test_the_screen_capture_sample_is_a_screenshot(self):
        drawn = samples.svg("screen-capture")
        for needle in ("Photos - IMG_4471_passport.jpg", "Type here to search", "SPECIMEN", "WHITFORD"):
            self.assertIn(needle, drawn)
        self.assertTrue(samples.png("screen-capture").startswith(bytes([0x89]) + b"PNG"))


if __name__ == "__main__":
    unittest.main()
