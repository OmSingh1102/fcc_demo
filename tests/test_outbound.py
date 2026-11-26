"""Decisions sent out (fincrime/outbound.py): a case decided is posted to the
client's receiver, signed, tried up to three times, each try kept on the
case; the console's own test receiver checks the signature. No network: a
delivery goes through the test client.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_outbound
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-outbound-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import id_screening, outbound  # noqa: E402
from fincrime.documents import id_scan  # noqa: E402
from tests.test_photo_request import a_read  # noqa: E402


def expired():
    return a_read(fields={"date_of_expiry": "2024-01-31", "date_of_issue": "2014-02-01"})


class UnitTests(unittest.TestCase):

    def test_a_signature_is_checked_with_the_secret(self):
        body = outbound.body_of({"event": "test", "id": "evt_1"})
        sig = outbound.sign(body, "s3cret")
        self.assertTrue(sig.startswith("sha256=") and outbound.verify(body, "s3cret", sig))
        self.assertFalse(outbound.verify(body + b" ", "s3cret", sig))                   # changed on the way
        self.assertFalse(outbound.verify(body, "other", sig))
        self.assertFalse(outbound.verify(body, "", outbound.sign(body, "")))           # no secret, no trust

    def test_a_decision_is_due_once_and_each_try_is_kept(self):
        cfg = {"on": True, "url": "https://client.example/hook", "secret": "x"}
        case = {"id": "SCAN-1", "status": "open"}
        self.assertFalse(outbound.due(case, cfg))                                       # not decided yet
        case.update(status="closed", closed={"outcome": "No match", "by": "AI screening rule", "at": "2026-11-26 10:00:00"})
        self.assertFalse(outbound.due(case, dict(cfg, on=False)))
        self.assertTrue(outbound.due(case, cfg))
        event = outbound.mark(case, cfg, "2026-11-26 10:00:01")
        self.assertFalse(outbound.due(case, cfg))                                       # queued: not again
        self.assertEqual(outbound.last(case)["host"], "client.example")
        self.assertEqual(outbound.record_try(case, event, "t1", 503, "busy")["status"], "retrying")
        self.assertEqual(outbound.record_try(case, event, "t2", 0, "timed out")["status"], "retrying")
        self.assertEqual(outbound.record_try(case, event, "t3", 500, "")["status"], "failed")
        case["closed"]["at"] = "2026-11-27 09:00:00"                                    # reopened and closed again
        self.assertTrue(outbound.due(case, cfg))

    def test_the_message_carries_the_decision_not_the_document(self):
        case = {"id": "SCAN-1", "status": "closed", "reference": "CUST-7", "read": expired(),
                "closed": {"outcome": "Rejected", "by": "AI", "at": "2026-11-26 10:00:00", "auto": True, "rejected": True},
                "rejection": {"reasons": [{"label": "The document has expired"}]}}
        msg = outbound.message(case, "evt_1", "now", {"rows": [{"id": "passport-swe", "title": "Swedish passport"}]})
        self.assertEqual((msg["event"], msg["case"]["outcome"], msg["case"]["reference"], msg["case"]["reasons"]),
                         ("case.decided", "Rejected", "CUST-7", ["The document has expired"]))
        self.assertEqual(msg["case"]["decided_under"], [{"entry": "passport-swe", "title": "Swedish passport"}])
        self.assertNotIn("91552038", json.dumps(msg))                                   # never the document number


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
        for kind in ("scan", "inbox"):
            for rec in StateStore.records(kind):
                StateStore.delete(kind, [rec["id"]])
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=False)
        self.c = self.client()
        self.sent = []

    def client(self, who="amara.iyer"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def through_the_test_client(self, url, body, secret, timeout=10):
        """outbound.send, delivered to the console's own receiver by the test client."""
        self.sent.append(json.loads(body))
        r = fcc.app.test_client().post("/api/v1/webhook-test", data=body, content_type="application/json",
                                       headers={outbound.HEADER: outbound.sign(body, secret)})
        return r.status_code, "" if r.status_code < 300 else (r.get_json() or {}).get("error", "")

    def scan(self, jpeg, *a, **k):
        read = self.reads.pop(0)
        return {"read": read, "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.04, "seconds": 1.0},
                "checks": id_scan.checks(read), "error": ""}

    def upload(self, sample, read, send=None):
        self.reads = [read]
        with mock.patch.object(id_scan, "scan", self.scan), \
                mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "none"}), \
                mock.patch.object(outbound, "send", send or self.through_the_test_client):
            r = self.c.post("/scan", data={"sample": sample, "model": "gemini-2.5-flash", "via": "ai"})
        self.assertEqual(r.status_code, 302)
        return r.headers["Location"].rsplit("/", 1)[-1]

    def receiver(self):
        qc = self.client("leah.fernandez")
        page = qc.post("/screening/settings/webhook", data={"action": "receiver"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Decisions now go to this console&#39;s test receiver", page)
        wh = fcc.SCREEN_SETTINGS["webhook"]
        self.assertTrue(wh["on"] and wh["url"].endswith("/api/v1/webhook-test") and len(wh["secret"]) > 20)
        return qc

    def test_nothing_is_sent_until_settings_has_an_address(self):
        sid = self.upload("expired-passport", expired())
        self.assertEqual(fcc._scan(sid)["status"], "closed")
        self.assertEqual((fcc._scan(sid).get("deliveries"), self.sent), (None, []))

    def test_a_rejected_id_reaches_the_client_signed_with_what_decided_it(self):
        qc = self.receiver()
        sid = self.upload("expired-passport", expired())
        rec = fcc._scan(sid)
        [d] = rec["deliveries"]
        self.assertEqual((d["status"], d["tries"][0]["status"], d["for"]), ("sent", 200, rec["closed"]["at"]))
        [msg] = self.sent
        self.assertEqual((msg["case"]["id"], msg["case"]["outcome"], msg["case"]["automatic"]), (sid, "Rejected", True))
        self.assertIn("passport-swe", [x["entry"] for x in msg["case"]["decided_under"]])
        [got] = StateStore.records("inbox")
        self.assertEqual((got["record"], got["outcome"], got["verified"]), (sid, "Rejected", True))
        page = self.c.get(f"/scan/{sid}").data.decode("utf-8")
        self.assertIn("Decision sent to the client&#39;s systems", page)
        self.assertIn(f"event {d['event']}", page)
        settings = qc.get("/screening/settings").data.decode("utf-8")
        for needle in ('id="settings-webhook"', 'id="webhook-deliveries"', "Delivered", "signature checked", 'id="webhook-state">On'):
            self.assertIn(needle, settings)
        self.assertNotIn(fcc.SCREEN_SETTINGS["webhook"]["secret"], settings)          # the secret is never shown
        self.assertEqual(self.c.get(f"/scan/{sid}/data.json").get_json()["deliveries"][0]["status"], "sent")

    def test_a_busy_receiver_is_tried_again_and_a_dead_one_is_said(self):
        self.receiver()
        answers = [(503, "the receiver answered 503"), (0, "timed out"), (200, "")]
        sid = self.upload("expired-passport", expired(), send=lambda *a, **k: answers.pop(0))
        d = fcc._scan(sid)["deliveries"][0]
        self.assertEqual((d["status"], [t["status"] for t in d["tries"]]), ("sent", [503, 0, 200]))
        sid = self.upload("expired-passport", a_read(fields={"date_of_expiry": "2023-01-31", "document_number": "91552039"}),
                          send=lambda *a, **k: (0, "connection refused"))
        d = fcc._scan(sid)["deliveries"][0]
        self.assertEqual((d["status"], len(d["tries"])), ("failed", 3))
        self.assertIn("Not delivered to", self.c.get(f"/scan/{sid}").data.decode("utf-8"))

    def test_the_receiver_refuses_what_it_cannot_trust(self):
        self.receiver()
        body = outbound.body_of({"event": "case.decided", "id": "evt_x", "case": {"id": "SCAN-X"}})
        r = fcc.app.test_client().post("/api/v1/webhook-test", data=body, headers={outbound.HEADER: outbound.sign(body, "wrong")})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(StateStore.records("inbox"), [])

    def test_only_the_qc_lead_sets_it_and_a_test_event_says_if_it_arrived(self):
        page = self.c.post("/screening/settings/webhook", data={"url": "https://x.example/h", "secret": "s", "on": "1"},
                           follow_redirects=True).data.decode("utf-8")
        self.assertIn("Only the QC lead changes the settings", page)
        self.assertFalse(fcc.SCREEN_SETTINGS["webhook"]["on"])
        qc = self.client("leah.fernandez")
        page = qc.post("/screening/settings/webhook", data={"url": "ftp://x.example/h", "on": "1"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("The address starts with https://", page)
        page = qc.post("/screening/settings/webhook", data={"url": "https://x.example/h", "on": "1"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("a decision is only sent signed", page)                          # no secret: saved, but off
        self.assertFalse(fcc.SCREEN_SETTINGS["webhook"]["on"])
        qc.post("/screening/settings/webhook", data={"url": "https://x.example/h", "secret": "s3cret", "on": "1"})
        self.assertTrue(outbound.configured(fcc.SCREEN_SETTINGS["webhook"]))
        with mock.patch.object(outbound, "send", lambda *a, **k: (204, "")):
            page = qc.post("/screening/settings/webhook", data={"action": "test"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Test event delivered to x.example (204)", page)
        self.assertIn('id="arch-fits"', self.c.get("/architecture").data.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
