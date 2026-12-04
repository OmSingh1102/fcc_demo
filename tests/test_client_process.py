"""The client's process after the checks (fincrime/escalation.py,
fincrime/poa.py and their pages), from the client's FinCrime SOP: a fake ID
is rejected at once and the escalation PIC reviews the rejection (the
entry's reject then review; the client's own order, the PIC first, is
escalate, tested too); a
possible or true match goes to SKOPENOW (a US person) and EDD, a PEP approved
by L2; no case closes without an accepted proof of address (6 months, the
ID's name, not from a restricted country; ID and proof of address both from
one: the PIC); the service levels; the QC sample of closed cases; the
trackers built from the cases. Every rule is a context entry's. No network:
the readers and the AI are stood in for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_client_process
"""
import io
import os
import sys
import tempfile
import unittest
from datetime import date
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-process-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, escalation, id_screening, poa  # noqa: E402
from fincrime.documents import id_scan  # noqa: E402
from tests.test_photo_request import a_read  # noqa: E402

US = {"fields": {"full_name": "ELENA MARIE CASTELLANO", "surname": "CASTELLANO", "given_names": "ELENA MARIE",
                 "date_of_birth": "1989-04-17", "nationality": "USA", "document_number": "X48213976", "sex": "F",
                 "date_of_expiry": "2033-01-01", "date_of_issue": "2023-01-02"},
      "issuing_country": "United States"}


def us_read(**change):
    return a_read(**dict(US, **change))


def a_case(read=None, **extra):
    read = read or us_read()
    case = {"id": "SCAN-T1", "at": "2026-11-30 09:00:00", "status": "open", "read": read, "checks": id_scan.checks(read)}
    case.update(extra)
    return case


def a_hit(status, category="PEP - Local government"):
    return {"uid": "WC-1", "name": "Someone", "category": category, "resolution": {"status": status, "by": "amara", "at": "2026-11-30 09:10:00"}}


def a_bill(**change):
    got = {"document_type": "Utility bill", "readable": True, "problems": [], "holder_name": "Elena Marie Castellano",
           "address": "1842 Larkspur Lane, Sacramento, CA 95822", "country": "United States", "issued_on": "2026-11-01",
           "issued_on_as_printed": "01 NOV 2026", "issuer": "Northgate Utilities", "altered": False, "note": ""}
    got.update(change)
    return got


class RuleTests(unittest.TestCase):

    def test_the_process_is_the_context_layers(self):
        r = escalation.rules(a_case())
        self.assertEqual((r["fraud_action"], r["edd_on"], r["us_person_check"], r["pep_approver"], r["sla_hours"], r["sla_edd_days"],
                          r["qc_closed_pct"]), ("reject then review", ["Possible match", "True match"], True, "L2", 48, 14, 10))
        self.assertTrue(escalation.escalates_fraud(a_case()) and escalation.rejects_first(a_case()))
        said = ctx.parse("---\ntitle: T\nkind: rules\ncountries: *\nused_by: checks\nfraud_action: Reject  then Review\n---\n"
                         "The client's process, in a few words at least here.", "t")
        self.assertEqual(said["fraud_action"], "reject then review")
        self.assertEqual(r["_entry"]["entry"], "escalation-rules")
        p = poa.rules(a_case())
        self.assertEqual((p["poa_required"], p["poa_max_months"]), (True, 6))
        self.assertEqual(p["restricted_countries"], ["PRK", "CUB", "IRN", "SYR", "SSD", "SDN", "YEM", "COD", "SOM", "RUS"])   # the places entry
        head = "---\ntitle: T\nkind: rules\ncountries: *\nused_by: checks\n{}\n---\n" + "The client's process, in a few words at least here."
        for line, words in (("fraud_action: maybe", "fraud_action"), ("edd_on: Possible match, Cleared", "edd_on"),
                            ("pep_approver: MLRO", "pep_approver"), ("sla_hours: 0", "sla_hours"), ("qc_closed_pct: 120", "qc_closed_pct"),
                            ("restricted_countries: RUS, XYZ", "XYZ"), ("poa_required: perhaps", "poa_required")):
            with self.assertRaises(ValueError) as e:
                ctx.parse(head.format(line), "t")
            self.assertIn(words, str(e.exception))
        with self.assertRaises(ValueError):                 # a process rule belongs in a rules entry
            ctx.parse("---\ntitle: T\nkind: fraud\ncountries: *\nused_by: checks\nfraud_action: escalate\n---\n"
                      "Words enough to be an entry body, at least forty characters.", "t")

    def test_who_does_each_step_and_the_choices_are_the_entrys(self):
        r = escalation.rules(a_case())
        self.assertEqual((r["escalation_pic"], r["edd_pic"], r["skopenow_by"], r["qc_by"]), (["L2"], ["EDD", "L2"], ["L1", "L2"], ["QC"]))
        self.assertIn("Synthetic identity", r["fraud_typologies"])
        self.assertEqual(r["typology_of"]["across"], "Another person's document")
        self.assertEqual(len(r["skopenow_compare"]), 4)
        self.assertIn("Missed hit", r["qc_errors"])
        text = ctx.get("escalation-rules")["text"]
        changed = (text.replace("escalation_pic: L2", "escalation_pic: EDD")
                   .replace("skopenow_compare: Name, Relatives and connections, Location history, Public records",
                            "skopenow_compare: Name, Public records")
                   .replace("qc_errors: Wrong outcome,", "qc_errors: Sanctions list missed, Wrong outcome,"))
        ctx.load([{"entry": "escalation-rules", "text": changed, "n": 2, "seq": 1, "by": "qc", "at": "2026-12-01", "note": "t"}])
        try:
            at = "2026-12-01 09:00:00"
            case = a_case()                                 # an EDD investigator decides escalations now, not L2
            escalation.escalate_fraud(case, [{"rule": "image_signs", "label": "Image checks", "detail": ""}], at)
            self.assertEqual((case["escalation"]["levels"], case["escalation"]["typology"]), (["EDD"], "Screen capture or copy"))
            with self.assertRaises(ValueError) as e:
                escalation.decide_escalation(case, "confirm", "", "Looks fake", "nisha", {"L2"}, at)
            self.assertIn("(EDD)", str(e.exception))
            escalation.decide_escalation(case, "confirm", "", "Looks fake", "ryan", {"EDD"}, at)
            self.assertEqual(case["closed"]["outcome"], "Rejected")
            sk = a_case(screening={"hits": [a_hit("Possible match")]})     # two things to compare, not four
            escalation.route(sk, "amara", at)
            self.assertEqual(sk["skopenow"]["compare"], ["Name", "Public records"])
            escalation.record_skopenow(sk, "Cleared", ["Name", "Public records"], "", "Another person", "amara", {"L1"}, at)
            self.assertEqual(sk["closed"]["outcome"], "Approved")
            qc = next(c for c in (dict(a_case(), id=f"SCAN-Q{i}", status="closed", closed={"outcome": "No match", "by": "amara"})
                                  for i in range(100)) if escalation.qc_picked(c))
            escalation.qc_review(qc, "Error", "Sanctions list missed", "The record was on the list", "leah", {"QC"}, at)
            self.assertEqual(qc["qc_review"]["category"], "Sanctions list missed")
        finally:
            ctx.load()
        head = "---\ntitle: T\nkind: rules\ncountries: *\nused_by: checks\n{}\n---\n" + "The client's process, in a few words at least here."
        for line, words in (("escalation_pic: MLRO", "escalation_pic"), ("qc_by:  ", "qc_by"),
                            ("typology_of: selfie = Forgery", "selfie"),
                            ("fraud_typologies: Forgery\ntypology_of: altered = Tampered document", "Tampered document")):
            with self.assertRaises(ValueError) as e:
                ctx.parse(head.format(line), "t")
            self.assertIn(words, str(e.exception))

    def test_without_the_entry_the_console_behaves_as_before(self):
        with mock.patch.object(escalation.decision_rules, "rules_entry", return_value=None):
            case = a_case(screening={"hits": [a_hit("Possible match")]})
            self.assertFalse(escalation.escalates_fraud(case))
            self.assertFalse(escalation.route(case, "amara"))
            self.assertIsNone(escalation.sla(case))
            self.assertFalse(escalation.qc_picked(dict(case, status="closed")))

    def test_a_fake_goes_to_the_pic_who_decides(self):
        case = a_case()
        escalation.escalate_fraud(case, [{"rule": "image_signs", "label": "Image checks", "detail": "Screen capture"}], "2026-11-30 09:01:00")
        self.assertEqual(case["escalation"]["typology"], "Screen capture or copy")
        self.assertEqual(case["status"], "open")
        self.assertIn("escalation PIC", escalation.holding(case))
        self.assertEqual(id_screening.case_summary(case, id_screening.default_settings())["label"], "Escalated to the PIC")
        with self.assertRaises(ValueError) as e:            # an L1 analyst cannot
            escalation.decide_escalation(case, "confirm", "", "Looks fake", "amara", {"L1"}, "2026-11-30 09:05:00")
        self.assertIn("L2", str(e.exception))
        with self.assertRaises(ValueError):                 # nor without saying what was found
            escalation.decide_escalation(case, "confirm", "", " ", "nisha", {"L2"}, "2026-11-30 09:05:00")
        escalation.decide_escalation(case, "confirm", "AI-generated", "Generated background", "nisha", {"L2"}, "2026-11-30 09:05:00")
        self.assertEqual((case["status"], case["closed"]["outcome"], case["closed"]["fraud"]), ("closed", "Rejected", True))
        self.assertEqual(case["escalation"]["typology"], "AI-generated")
        self.assertIn("We could not verify your identity", case["escalation"]["message"])
        self.assertNotIn("screen", case["escalation"]["message"].lower())
        cleared = a_case()
        escalation.escalate_fraud(cleared, [{"rule": "across", "label": "On another person's application", "detail": ""}], "2026-11-30 09:01:00")
        self.assertEqual(escalation.decide_escalation(cleared, "clear", "", "A twin's passport, both genuine", "nisha", {"L2"},
                                                      "2026-11-30 09:06:00"), "cleared")
        self.assertEqual(cleared["status"], "open")
        self.assertEqual(escalation.holding(cleared), "")

    def test_a_match_goes_to_skopenow_for_a_us_person_then_edd(self):
        case = a_case(screening={"hits": [a_hit("Possible match")]})
        self.assertTrue(escalation.route(case, "amara", "2026-11-30 09:10:00"))
        self.assertEqual(case["skopenow"]["status"], "requested")
        self.assertNotIn("edd", case)
        with self.assertRaises(ValueError):                 # cleared only after comparing all four
            escalation.record_skopenow(case, "Cleared", ["Name"], "", "Nothing", "amara", {"L1"}, "2026-11-30 09:20:00")
        escalation.record_skopenow(case, "Inconclusive", ["Name", "Location history"], "SK-1", "A gap in the history", "amara", {"L1"},
                                   "2026-11-30 09:20:00")
        edd = case["edd"]
        self.assertEqual((edd["status"], edd["pep"], edd["approver"], edd["due"]), ("open", True, "L2", "2026-12-14 09:20:00"))
        self.assertEqual(escalation.sla(case, None)["label"], "EDD")
        # an EDD investigator without L2 recommends a PEP's approval; L2 approves
        self.assertEqual(escalation.decide_edd(case, "approve", "Different person: other city", "ryan", {"EDD"}, "2026-11-30 10:00:00"),
                         "recommended")
        self.assertEqual(id_screening.case_summary(case, id_screening.default_settings())["label"], "Waiting on L2 approval")
        escalation.decide_edd(case, "approve", "Agreed", "nisha", {"L2"}, "2026-11-30 11:00:00")
        self.assertEqual((case["status"], case["closed"]["outcome"]), ("closed", "Approved"))
        self.assertIn("after EDD by L2 (a PEP)", case["closed"]["note"])
        # a non-US person goes straight to EDD; a false positive alone closes as before
        other = a_case(a_read(), screening={"hits": [a_hit("True match", "Sanctions")]})
        self.assertTrue(escalation.route(other, "amara"))
        self.assertNotIn("skopenow", other)
        self.assertFalse(other["edd"]["pep"])
        escalation.decide_edd(other, "reject", "The listed person", "ryan", {"EDD"}, "2026-11-30 10:00:00", sar=True)
        self.assertEqual(other["closed"]["outcome"], "Rejected")
        self.assertIn("SAR/STR is recommended", other["closed"]["note"])
        self.assertFalse(escalation.route(a_case(screening={"hits": [a_hit("False positive")]}), "amara"))

    def test_the_clock_and_the_qc_sample(self):
        case = a_case(at="2026-11-30 09:00:00")
        clock = escalation.sla(case, now=fcc.dates.parse("2026-12-01 10:00:00"))
        self.assertEqual((clock["label"], clock["due"], clock["text"]), ("L1: confirm and screen", "2026-12-02 09:00:00", "23h 00m left"))
        self.assertTrue(escalation.sla(case, now=fcc.dates.parse("2026-12-03 09:00:00"))["breached"])
        closed = [dict(a_case(), id=f"SCAN-Q{i}", status="closed", closed={"outcome": "No match", "by": "amara"}) for i in range(400)]
        picked = [c for c in closed if escalation.qc_picked(c)]
        self.assertTrue(25 <= len(picked) <= 55)            # about 10%
        self.assertEqual(picked, [c for c in closed if escalation.qc_picked(c)])   # the same every time
        c = picked[0]
        with self.assertRaises(ValueError):
            escalation.qc_review(c, "Correct", "", "", "amara", {"L1"}, "2026-11-30 12:00:00")
        with self.assertRaises(ValueError):                 # an error says what, and why
            escalation.qc_review(c, "Error", "", "", "leah", {"QC"}, "2026-11-30 12:00:00")
        escalation.qc_review(c, "Error", "Wrong outcome", "The record's date matched", "leah", {"QC"}, "2026-11-30 12:00:00")
        self.assertEqual((c["qc_review"]["result"], c["qc_review"]["closed_by"]), ("Error", "amara"))

    def test_a_proof_of_address_is_held_to_the_rules(self):
        today = date(2026, 11, 30)
        case = a_case()
        self.assertTrue(poa.waiting(case))
        self.assertEqual(poa.assess(case, a_bill(), today)["outcome"], "accepted")
        old = poa.assess(case, a_bill(issued_on="2026-04-02"), today)
        self.assertEqual(old["outcome"], "resubmit")
        self.assertIn("more than 6 months ago", old["message"])
        self.assertIn("issued in the last 6 months", old["message"])
        self.assertEqual(poa.assess(case, a_bill(holder_name="Marcus Lee Hollander"), today)["problems"], ["it is in another name"])
        self.assertEqual(poa.assess(case, a_bill(problems=["cut off"]), today)["outcome"], "resubmit")
        moscow = a_bill(address="ul. Tverskaya 12, Moscow", country="Russia")
        said = poa.assess(case, moscow, today)              # a US ID, a Russian proof of address: another one, from elsewhere
        self.assertEqual(said["outcome"], "resubmit")
        self.assertIn("a country we cannot accept a proof of address from", said["message"])
        russian = a_case(a_read(fields={"nationality": "RUS"}, issuing_country="Russia"))
        self.assertEqual(poa.assess(russian, moscow, today)["outcome"], "escalate")          # both restricted: the PIC
        self.assertEqual(poa.assess(russian, a_bill(holder_name="Tomas Erik Lindqvist"), today)["outcome"], "accepted")  # goes on
        self.assertEqual(poa.assess(case, a_bill(altered=True), today)["outcome"], "fraud")
        poa.record(case, a_bill(), {"label": "M", "cost": 0.02}, "", "scans/x.jpg", "bill.png", "amara", "2026-11-30 09:30:00", today)
        self.assertTrue(poa.accepted(case))
        self.assertFalse(poa.waiting(case))
        rows = id_screening.checklist(case, id_screening.default_settings())["steps"][1]["rows"]
        self.assertIn("Proof of address accepted", [r["rule"] for r in rows])

    def test_no_case_closes_without_one(self):
        case = a_case(screening={"hits": [], "at": "2026-11-30 09:00:00"}, verdict="Pass")
        with self.assertRaises(ValueError) as e:
            id_screening.close(case, "amara")
        self.assertIn("proof of address", str(e.exception))
        s = dict(id_screening.default_settings(), auto_verify=True, auto_needs_idv=False)
        self.assertEqual(id_screening.auto_verify(case, s), "")
        self.assertEqual(id_screening.case_summary(case, s)["label"], "Waiting on the customer")
        poa.record(case, a_bill(), None, "", "", "bill.png", "amara", "2026-11-30 09:30:00", date(2026, 11, 30))
        self.assertEqual(id_screening.finish(case, s), "closed")
        self.assertTrue(case["closed"]["auto"])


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
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=True, auto_needs_idv=False,
                                   auto_qc_pct=0)           # no QC sample: which case is one depends on its ID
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

    def send_poa(self, c, sid, got, kind="recent"):
        with mock.patch.object(poa, "read", return_value=(got, {"model": "m", "label": "Model", "cost": 0.02}, "")):
            return c.post(f"/scan/{sid}/poa", data={"sample": kind}, follow_redirects=True).data.decode("utf-8")

    def test_a_screen_capture_is_rejected_then_the_pic_reviews_it(self):
        c = self.client()
        sid = self.upload(c, "screen-capture", a_read(image_signs=["screen capture"], note="A window bar and a taskbar"))
        rec = fcc._scan(sid)
        self.assertEqual((rec["status"], rec["closed"]["outcome"], rec["escalation"]["status"]), ("closed", "Rejected", "review"))
        self.assertTrue(rec["rejection"]["fraud"] and rec["escalation"]["after"])
        self.assertNotIn("screen", rec["rejection"]["message"].lower())     # the customer is never told what gave it away
        self.assertNotIn("screening", rec)                  # nobody screened
        self.assertEqual(rec["escalation"]["typology"], "Screen capture or copy")
        page = c.get(f"/scan/{sid}").data.decode("utf-8")
        for needle in ('id="escalation-review"', "Rejected by the AI: the PIC reviews it", "Rejected first, reviewed after",
                       "Screen capture or copy", "The escalation PIC decides: Mario Kim, Nisha Rao", 'id="rejection-pic"', "PIC review"):
            self.assertIn(needle, page)
        self.assertNotIn('id="escalation-form"', page)      # not for L1
        self.assertNotIn('id="rejection-reopen"', page)     # only the PIC's "Not fraud" reopens a rejected fake
        refused = c.post(f"/scan/{sid}/reopen", follow_redirects=True).data.decode("utf-8")
        self.assertIn("only the PIC&#39;s", refused)
        self.assertEqual(fcc._scan(sid)["status"], "closed")
        refused = c.post(f"/scan/{sid}/escalation", data={"decision": "confirm", "note": "fake"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("The escalation PIC (L2) decides", refused)
        pic = self.client("nisha.rao")
        self.assertIn("Rejected: the PIC to review", pic.get("/screening/trackers?tab=fraud").data.decode("utf-8"))
        self.assertIn('id="escalation-form"', pic.get(f"/scan/{sid}").data.decode("utf-8"))
        done = pic.post(f"/scan/{sid}/escalation", data={"decision": "confirm", "typology": "Screen capture or copy",
                                                         "note": "A photo viewer window"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("the AI&#39;s rejection stands", done)
        rec = fcc._scan(sid)
        self.assertEqual((rec["status"], rec["closed"]["outcome"], rec["escalation"]["status"]), ("closed", "Rejected", "confirmed"))
        self.assertTrue(rec["closed"]["fraud"])
        self.assertEqual(rec["closed"]["reviewed"]["typology"], "Screen capture or copy")
        self.assertIn("Fraud confirmed after the AI's rejection", pic.get(f"/scan/{sid}").data.decode("utf-8"))
        self.assertIn("Fraud confirmed", pic.get("/screening/trackers?tab=fraud").data.decode("utf-8"))
        csv = pic.get("/screening/trackers?download=fraud").data.decode("utf-8-sig")
        self.assertIn("Rejected by the AI: ", csv)
        self.assertIn("Screen capture or copy", csv)
        again = pic.post(f"/scan/{sid}/escalation", data={"decision": "clear", "note": "x"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("no escalation waiting for the PIC", again)       # decided once: the confirmed fraud is not reopened
        self.assertEqual(fcc._scan(sid)["status"], "closed")

    def test_the_pic_finds_a_rejected_fake_is_not_fraud_and_it_is_reopened(self):
        c = self.client()
        sid = self.upload(c, "screen-capture", a_read(image_signs=["screen capture"], note="A window bar and a taskbar"))
        pic = self.client("nisha.rao")
        with mock.patch.object(id_screening, "decide", self.decide):
            done = pic.post(f"/scan/{sid}/escalation", data={"decision": "clear", "note": "A scan the customer's bank sent; the card is genuine"},
                            follow_redirects=True).data.decode("utf-8")
        self.assertIn("Not fraud: the AI&#39;s rejection is reopened", done)
        rec = fcc._scan(sid)
        self.assertEqual((rec["status"], rec["escalation"]["status"]), ("open", "cleared"))
        self.assertEqual(rec["rejection"]["reopened"]["by"], "nisha.rao@straive.com")
        self.assertIn("screening", rec)                     # it goes on: screened, with a person
        self.assertFalse(fcc.auto_reject.found(rec, fcc.SCREEN_SETTINGS))   # not rejected again
        page = pic.get(f"/scan/{sid}").data.decode("utf-8")
        self.assertIn("Not fraud: reopened after the AI's rejection", page)
        self.assertIn("as the escalation PIC: not fraud", page)
        self.assertIn("Not fraud: reopened", pic.get("/screening/trackers?tab=fraud").data.decode("utf-8"))

    def test_under_the_clients_order_a_screen_capture_goes_to_the_pic_first(self):
        real = escalation.rules
        with mock.patch.object(escalation, "rules", lambda case=None: dict(real(case), fraud_action="escalate")):
            self.check_pic_first()

    def check_pic_first(self):
        c = self.client()
        sid = self.upload(c, "screen-capture", a_read(image_signs=["screen capture"], note="A window bar and a taskbar"))
        rec = fcc._scan(sid)
        self.assertEqual((rec["status"], rec["escalation"]["status"]), ("open", "open"))
        self.assertNotIn("rejection", rec)
        self.assertNotIn("screening", rec)                  # nobody screened
        page = c.get(f"/scan/{sid}").data.decode("utf-8")
        for needle in ('id="escalation"', "Escalated to the PIC", "Screen capture or copy", "The escalation PIC decides: Mario Kim, Nisha Rao"):
            self.assertIn(needle, page)
        self.assertNotIn('id="escalation-form"', page)      # not for L1
        refused = c.post(f"/scan/{sid}/escalation", data={"decision": "confirm", "note": "fake"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("The escalation PIC (L2) decides", refused)
        pic = self.client("nisha.rao")
        self.assertIn('id="escalation-form"', pic.get(f"/scan/{sid}").data.decode("utf-8"))
        done = pic.post(f"/scan/{sid}/escalation", data={"decision": "confirm", "typology": "Screen capture or copy",
                                                         "note": "A photo viewer window"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Fraud confirmed", done)
        rec = fcc._scan(sid)
        self.assertEqual((rec["status"], rec["closed"]["outcome"]), ("closed", "Rejected"))
        page = pic.get("/screening/trackers?tab=fraud").data.decode("utf-8")
        self.assertIn(sid, page)
        self.assertIn("Fraud confirmed", page)
        csv = pic.get("/screening/trackers?download=fraud").data.decode("utf-8-sig")
        self.assertTrue(csv.startswith("Client ID (UID),Case ID,Client name,WC ID,L1 investigator"))
        self.assertIn("Screen capture or copy", csv)

    def test_the_clean_passport_waits_for_a_proof_of_address_then_closes(self):
        c = self.client()
        sid = self.upload(c, "clean-passport", us_read())
        rec = fcc._scan(sid)
        self.assertEqual(rec["status"], "open")             # every check passed, no hit: it waits on the proof of address
        page = c.get(f"/scan/{sid}").data.decode("utf-8")
        for needle in ('id="poa-card"', "Waiting on proof of address", 'id="poa-samples"', "A bill issued in Russia", 'id="sla-clock"'):
            self.assertIn(needle, page)
        said = self.send_poa(c, sid, a_bill(address="ul. Tverskaya 12, Moscow", country="Russia"), "restricted")
        self.assertIn("Proof of address not accepted", said)
        rec = fcc._scan(sid)
        self.assertEqual((rec["status"], rec["poa"]["outcome"]), ("open", "resubmit"))
        self.assertIn("Proof of address asked again", c.get("/scan").data.decode("utf-8"))
        said = self.send_poa(c, sid, a_bill())
        self.assertIn("Proof of address accepted. The case closed as No match", said)
        rec = fcc._scan(sid)
        self.assertTrue(rec["closed"]["auto"])
        self.assertEqual(len(rec["poa"]["history"]), 1)
        self.assertEqual(c.get(f"/scan/{sid}/poa/image").status_code, 200)

    def test_the_proof_of_address_comes_with_the_application(self):
        c = self.client()
        page = c.get("/scan").data.decode("utf-8")
        for needle in ('id="scan-poa"', 'id="sample-poa" checked', 'name="poa_sample" value="recent"'):
            self.assertIn(needle, page)
        self.reads = [us_read()]                            # a sample with its drawn recent bill: read, accepted, closed
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide), \
                mock.patch.object(poa, "read", return_value=(a_bill(), {"model": "m", "label": "Model", "cost": 0.02}, "")):
            r = c.post("/scan", data={"sample": "clean-passport", "model": "gemini-2.5-flash", "via": "ai", "poa_sample": "recent"},
                       follow_redirects=True)
        self.assertIn("Proof of address accepted. The case closed as No match", r.data.decode("utf-8"))
        rec = next(s for s in StateStore.records("scan"))
        self.assertEqual((rec["status"], rec["poa"]["outcome"], rec["poa"]["file"]), ("closed", "accepted", "sample-poa-recent.png"))
        self.assertTrue(rec["closed"]["auto"])
        StateStore.delete("scan", [rec["id"]])
        from fincrime.documents import samples
        self.reads = [us_read()]                            # an upload with the customer's file: the same
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide), \
                mock.patch.object(poa, "read", return_value=(a_bill(), {"model": "m", "label": "Model", "cost": 0.02}, "")):
            c.post("/scan", data={"image": (io.BytesIO(samples.png("clean-passport")), "id.png"), "model": "gemini-2.5-flash", "via": "ai",
                                  "poa": (io.BytesIO(samples.png("clean-passport")), "bill.png")}, content_type="multipart/form-data")
        rec = next(s for s in StateStore.records("scan"))
        self.assertEqual((rec["status"], rec["poa"]["file"]), ("closed", "bill.png"))

    def test_the_intake_api_takes_the_proof_of_address(self):
        import base64
        import hashlib
        from fincrime.documents import samples
        fcc.SCREEN_SETTINGS["intake_keys"] = [{"id": "K1", "name": "test", "hash": hashlib.sha256(b"secret-key").hexdigest()}]
        self.reads = [us_read()]
        png = base64.b64encode(samples.png("clean-passport")).decode()
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide), \
                mock.patch.object(poa, "read", return_value=(a_bill(issued_on="2025-01-01"), {"model": "m", "label": "M", "cost": 0.02}, "")):
            r = fcc.app.test_client().post("/api/v1/cases", json={"image_base64": png, "poa_base64": png},
                                           headers={"X-API-Key": "secret-key"})
        self.assertEqual(r.status_code, 201)
        body = r.get_json()
        self.assertEqual((body["status"], body["proof_of_address"]["outcome"], body["waiting_on_proof_of_address"]), ("open", "resubmit", True))
        self.assertTrue(body["proof_of_address"]["message"])            # what to show the customer
        bad = fcc.app.test_client().post("/api/v1/cases", json={"image_base64": png, "poa_base64": "%%"}, headers={"X-API-Key": "secret-key"})
        self.assertEqual(bad.status_code, 400)

    def test_the_list_says_needs_an_analyst_before_the_proof_of_address(self):
        c = self.client()
        read = us_read(fields={"full_name": "VERONICA TERESA CRUZ", "surname": "CRUZ", "given_names": "VERONICA TERESA",
                               "date_of_birth": "1960-05-02", "document_number": "X31957740", "sex": "F"})
        sid = self.upload(c, "pep-match", read)             # a hit for an analyst, and no proof of address yet
        self.assertTrue(fcc._scan(sid)["screening"]["hits"])
        self.assertIsNone(fcc._process_stage(fcc._scan(sid)))
        listed = c.get("/scan").data.decode("utf-8")
        self.assertIn("Needs an analyst", listed)
        self.assertIn("proof of address still to come", listed)
        self.assertNotIn("Waiting on proof of address", listed)
        self.assertIn('id="poa-samples"', c.get(f"/scan/{sid}").data.decode("utf-8"))   # it can still be sent on the case page

    def test_a_pep_match_goes_through_skopenow_and_edd(self):
        c = self.client()
        read = us_read(fields={"full_name": "VERONICA TERESA CRUZ", "surname": "CRUZ", "given_names": "VERONICA TERESA",
                               "date_of_birth": "1960-05-02", "document_number": "X31957740", "sex": "F"})
        sid = self.upload(c, "pep-match", read)
        rec = fcc._scan(sid)
        hits = rec["screening"]["hits"]
        self.assertTrue(hits)
        self.send_poa(c, sid, a_bill(holder_name="Veronica Teresa Cruz"))
        with mock.patch.object(id_screening, "decide", self.decide):
            c.post(f"/scan/{sid}/hits/outcome", data={"alert_id": [h["uid"] for h in hits], "outcome": "Potential Match",
                                                      "comment": "Name and year match; city differs"})
        rec = fcc._scan(sid)
        self.assertEqual((rec["status"], rec["skopenow"]["status"]), ("open", "requested"))
        self.assertIn('id="skopenow-form"', c.get(f"/scan/{sid}").data.decode("utf-8"))
        c.post(f"/scan/{sid}/skopenow", data={"outcome": "Inconclusive", "compared": ["Name"], "note": "Too thin to say"})
        rec = fcc._scan(sid)
        self.assertTrue(rec["edd"]["pep"])
        ryan = self.client("ryan.lee")
        self.assertIn("Recommend approval", ryan.get(f"/scan/{sid}").data.decode("utf-8"))
        ryan.post(f"/scan/{sid}/edd", data={"decision": "approve", "note": "Another Veronica Cruz: Seattle, not the council"})
        self.assertEqual(fcc._scan(sid)["edd"]["status"], "approval")
        page = self.client("nisha.rao").post(f"/scan/{sid}/edd", data={"decision": "approve", "note": "Agreed"},
                                             follow_redirects=True).data.decode("utf-8")
        self.assertIn("the case is closed as Approved", page)
        edd = self.client("leah.fernandez").get("/screening/trackers?tab=edd").data.decode("utf-8")
        self.assertIn(sid, edd)
        self.assertIn("Approved", edd)

    def test_the_trackers_page_and_the_qc_tab(self):
        c = self.client("leah.fernandez")
        page = c.get("/screening/trackers").data.decode("utf-8")
        for needle in ("Trackers &amp; QC", 'id="tab-fraud"', 'id="tab-edd"', 'id="tab-qc"', "Escalation, EDD and service levels"):
            self.assertIn(needle, page)
        self.assertIn("No closed case is in the sample yet", c.get("/screening/trackers?tab=qc").data.decode("utf-8"))
        self.assertIn("Trackers &amp; QC", c.get("/context").data.decode("utf-8"))      # in the menu


if __name__ == "__main__":
    unittest.main()
