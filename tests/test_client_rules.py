"""The client's screening guidance on the cases and their pages: the customer
asked for their full name (fincrime/name_request), an application rejected
as inconclusive, who a payout goes to (fincrime/payout), the company register
search with its screenshot (fincrime/kyb), the Resubmit requests tracker,
the Pakistani father's name, and the sanctioned and prohibited places in the
proof of address and the risk rating. No network: the AI is stood in for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_client_rules
"""
import base64
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-client-rules-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, decision_rules, escalation, hit_rules, id_screening, kyb, payout, places, poa  # noqa: E402
from fincrime.documents import id_scan  # noqa: E402
from tests.test_photo_request import a_read  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def ask_hit(uid="WC-7", name="MORENO, Daniel Ivan", places_="Madrid, Spain"):
    rules = hit_rules.rules_of(ctx.get("hit-decision"))
    who = {"name": "Daniel Moreno", "dob": "", "sex": "M"}
    hit = {"uid": uid, "name": name, "aka": [], "dob_text": "Not listed", "places": places_, "category": "PEP", "score": 88,
           "strength": "Strong"}
    chk = hit_rules.check(who, hit, {"name_verdict": "can't conclude", "factors": []}, rules)
    return dict(hit, ai={"status": "done", "outcome": "request_documents", "suggested": "Possible match", "confidence": 80,
                         "reasons": ["shorter"], "rule_check": chk, "narrative": hit_rules.narrative(chk, hit, "request_documents", rules),
                         "sop": "v4", "model_label": "Model", "examples": []})


def a_scan(sid="SCAN-R1", read=None, hits=(), **extra):
    read = read or a_read(fields={"full_name": "DANIEL MORENO", "surname": "MORENO", "given_names": "DANIEL", "nationality": "ESP"},
                          issuing_country="Spain")
    rec = {"id": sid, "kind": "scan", "at": "2026-12-01 09:00:00", "by": "amara.iyer", "status": "open", "verdict": "Pass", "read": read,
           "checks": id_scan.checks(read), "file": "id.png", "image": "", "info": {"width": 1, "height": 1, "format": "PNG", "sha256": "0" * 64},
           "screening": {"person": id_screening.person(read), "source": "stand-in", "source_label": "Stand-in World-Check",
                         "at": "2026-12-01 09:00:01", "hits": list(hits), "error": "", "case_system_id": "", "aml": None,
                         "searched": {k: id_screening.person(read)[k] for k in ("name", "dob", "sex", "nationality")}}}
    rec.update(extra)
    return rec


class EntryTests(unittest.TestCase):
    def test_the_proof_of_address_uses_the_clients_list_of_places(self):
        p = poa.rules({"read": a_read()})
        self.assertEqual(p["restricted_countries"], places.countries())
        self.assertIn("SOM", p["restricted_countries"])
        self.assertIn("RUS", p["restricted_countries"])

    def test_a_listed_place_makes_the_customer_high_risk(self):
        case = a_scan(read=a_read(fields={"address": "Simferopol, Crimea", "nationality": "UKR"}, issuing_country="Ukraine"))
        r = decision_rules.risk(case)
        self.assertEqual(r["level"], "High")
        self.assertIn("listed_place", r["factors"])

    def test_the_pakistani_fathers_name_is_part_of_the_name(self):
        who = {"name": "Bilal", "father_or_spouse_name": "Ahmed Qureshi", "issuing_country": "Pakistan", "nationality": "Pakistani",
               "document_type": "National ID card"}
        self.assertEqual(hit_rules.customer_name(who), "Bilal Ahmed Qureshi")
        self.assertIn("names-pakistani", [e["id"] for e in ctx.for_person(who)])
        self.assertNotIn("names-arabic", [e["id"] for e in ctx.for_person(who)])
        swede = {"name": "Tomas", "father_or_spouse_name": "Erik", "issuing_country": "Sweden", "document_type": "Passport"}
        self.assertEqual(hit_rules.customer_name(swede), "Tomas")

    def test_the_new_message_is_the_clients_wording(self):
        texts = ctx.get("customer-messages")["body"]
        self.assertIn("## Your full name", texts)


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
        for kind in ("scan", kyb.KIND):
            for rec in StateStore.records(kind):
                StateStore.delete(kind, [rec["id"]])
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=True, auto_needs_idv=False)

    def client(self, who="amara.iyer"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def test_the_customer_is_asked_for_the_full_name_and_the_hit_decided_again(self):
        StateStore.save("scan", a_scan(hits=[ask_hit()]))
        c = self.client()
        page = c.get("/scan/SCAN-R1").data.decode("utf-8")
        self.assertIn('id="name-request-ask"', page)
        c.post("/scan/SCAN-R1/name-request", data={"uid": "WC-7"})
        rec = fcc._scan("SCAN-R1")
        self.assertEqual(rec["name_request"]["status"], "waiting")
        self.assertIn("full name", rec["name_request"]["message"])
        self.assertEqual(id_screening.case_summary(rec, fcc.SCREEN_SETTINGS)["label"], "Waiting on the customer")
        self.assertEqual(id_screening.auto_verify(rec, fcc.SCREEN_SETTINGS), "")
        bad = c.post("/scan/SCAN-R1/name-request", data={"action": "answer", "full_name": "Pablo Ruiz"}, follow_redirects=True)
        self.assertIn("does not hold the name on the ID", bad.data.decode("utf-8"))
        seen = []
        with mock.patch.object(id_screening, "decide", lambda sid, who, hit, *a, **k: seen.append(who) or {"status": "failed", "error": "x"}):
            c.post("/scan/SCAN-R1/name-request", data={"action": "answer", "full_name": "Daniel Alberto Moreno"})
        rec = fcc._scan("SCAN-R1")
        self.assertEqual(rec["name_request"]["status"], "answered")
        self.assertEqual(seen[0]["full_name_given"], "Daniel Alberto Moreno")   # decided again with the full name
        self.assertEqual(hit_rules.customer_name(rec["screening"]["person"]), "Daniel Alberto Moreno")
        rows = escalation.tracker_rows([rec])["resubmit"]
        self.assertEqual([(r["what"], r["status"]) for r in rows], [("The full name (middle name)", "Answered")])
        tracker = c.get("/screening/trackers?tab=resubmit").data.decode("utf-8")
        self.assertIn("Resubmit requests", tracker)
        self.assertIn("The full name (middle name)", tracker)

    def test_the_full_name_comes_by_the_api(self):
        StateStore.save("scan", a_scan(hits=[ask_hit()]))
        c = self.client()
        c.post("/scan/SCAN-R1/name-request", data={"uid": "WC-7"})
        key = "fcc_test_key"
        import hashlib
        fcc.SCREEN_SETTINGS["intake_keys"] = [{"name": "t", "hash": hashlib.sha256(key.encode()).hexdigest()}]
        with mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "x"}):
            r = c.post("/api/v1/cases/SCAN-R1/full-name", json={"full_name": "Daniel Alberto Moreno"}, headers={"X-API-Key": key})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["name_request"]["status"], "answered")
        again = c.post("/api/v1/cases/SCAN-R1/full-name", json={"full_name": "x"}, headers={"X-API-Key": key})
        self.assertEqual(again.status_code, 409)

    def test_a_payout_to_someone_else_is_escalated_and_l2_rejects_it(self):
        read = a_read(fields={"full_name": "MARIA ELENA LOPEZ GARCIA", "surname": "LOPEZ GARCIA", "given_names": "MARIA ELENA",
                              "nationality": "USA"}, issuing_country="United States")
        StateStore.save("scan", a_scan(read=read))
        c = self.client()
        c.post("/scan/SCAN-R1/payouts", data={"name": "Maria Lopez"})
        c.post("/scan/SCAN-R1/payouts", data={"name": "Ana Ruiz"})
        rec = fcc._scan("SCAN-R1")
        self.assertEqual([p["status"] for p in rec["payouts"]], ["matched", "escalated"])
        self.assertEqual(rec["payouts"][1]["missing"], ["ANA", "RUIZ"])
        refused = c.post("/scan/SCAN-R1/payouts", data={"n": "2", "decision": "reject"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Only L2", refused)
        l2 = self.client("nisha.rao")
        l2.post("/scan/SCAN-R1/payouts", data={"n": "2", "decision": "reject"})
        self.assertEqual(fcc._scan("SCAN-R1")["payouts"][1]["status"], "rejected")
        self.assertIn('id="payouts"', c.get("/scan/SCAN-R1").data.decode("utf-8"))

    def test_a_pakistani_payout_counts_the_fathers_name(self):
        read = a_read(document_type="National ID card", issuing_country="Pakistan",
                      fields={"full_name": "KHALID BIN", "surname": "", "given_names": "KHALID BIN", "nationality": "Pakistani",
                              "father_or_spouse_name": "FAISAL RAHMAN"})
        case = a_scan(read=read)
        self.assertTrue(payout.check(case, "Khalid Rahman", "amara")["match"])
        self.assertFalse(payout.check(case, "Khalid Saleem", "amara")["match"])

    def test_an_alert_of_many_hits_may_be_rejected_as_inconclusive_by_edd_only(self):
        read = a_read(fields={"full_name": "MUHAMMAD ALI", "surname": "ALI", "given_names": "MUHAMMAD", "nationality": "Pakistani"},
                      issuing_country="Pakistan", document_type="National ID card")
        hits = [{"uid": f"WC-{i}", "name": "ALI, Muhammad", "aka": [], "places": "Lahore, Pakistan", "category": "Crime", "score": 90,
                 "strength": "Strong", "dob_text": "Not listed"} for i in range(5)]
        rec = a_scan(read=read, hits=hits)
        rec["screening"]["candidates"] = [{"uid": f"WC-{i}", "places": "Karachi, Pakistan"} for i in range(12)]
        StateStore.save("scan", rec)
        state = hit_rules.inconclusive(rec, {"L1"})
        self.assertTrue(state["eligible"])
        self.assertFalse(state["allowed"])
        c = self.client()
        self.assertNotIn('id="inconclusive-btn"', c.get("/scan/SCAN-R1").data.decode("utf-8"))
        c.post("/scan/SCAN-R1/inconclusive", data={"note": "nothing more"})
        self.assertEqual(fcc._scan("SCAN-R1")["status"], "open")              # not L1's
        edd = self.client("ryan.lee")
        self.assertIn('id="inconclusive-btn"', edd.get("/scan/SCAN-R1").data.decode("utf-8"))
        edd.post("/scan/SCAN-R1/inconclusive", data={"note": "No date of birth or place on any of the 12 records."})
        rec = fcc._scan("SCAN-R1")
        self.assertEqual((rec["status"], rec["closed"]["outcome"]), ("closed", "Rejected: inconclusive"))
        self.assertEqual({h["resolution"]["status"] for h in rec["screening"]["hits"]}, {"Possible match"})
        self.assertEqual(id_screening.outcome(rec), "Rejected: inconclusive")
        self.assertTrue(rec["closed"]["message"])
        us = a_scan(sid="SCAN-R2", read=a_read(issuing_country="United States", fields={"nationality": "USA"}), hits=hits)
        us["screening"]["candidates"] = rec["screening"]["candidates"]
        self.assertFalse(hit_rules.inconclusive(us, {"EDD"})["eligible"])  # a US ID settles it

    def test_a_us_register_search_is_kept_only_with_its_screenshot(self):
        b = {"id": "KYB-T1", "kind": kyb.KIND, "at": "2026-12-01 09:00:00", "by": "amara.iyer", "status": "open", "file": "x.png",
             "image": "", "error": "", "checks": [], "owners": [],
             "read": {"document_type": "Certificate of incorporation", "company_name": "Birch Garden Supplies LLC", "country": "United States",
                      "company_number": "7712045", "registered_office": "200 W Main St, Springfield, IL 62701"}}
        StateStore.save(kyb.KIND, b)
        c = self.client()
        page = c.get("/kyb/KYB-T1").data.decode("utf-8")
        self.assertIn('id="register"', page)
        form = {"state": "Illinois", "entity_number": "7712045", "entity_status": "Active", "filed": "2021-05-14", "name_matches": "yes",
                "address_matches": "yes"}
        refused = c.post("/kyb/KYB-T1/register", data=form, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Attach a screenshot", refused)
        c.post("/kyb/KYB-T1/register", data=dict(form, screenshot=(io.BytesIO(PNG), "register.png")), content_type="multipart/form-data")
        kept = fcc._business_or_none("KYB-T1")["register_searches"]
        self.assertEqual((len(kept), kept[0]["matched"], kept[0]["rules"]["entry"]), (1, True, "company-usa"))
        self.assertTrue(kept[0]["screenshot"])
        self.assertEqual(c.get("/kyb/KYB-T1/register/1/screenshot").status_code, 200)

    def test_a_case_from_a_listed_place_never_closes_by_itself(self):
        read = a_read(fields={"nationality": "Iranian"}, issuing_country="Iran")
        StateStore.save("scan", a_scan(read=read))
        rec = fcc._scan("SCAN-R1")
        self.assertEqual(id_screening.auto_verify(rec, fcc.SCREEN_SETTINGS), "")
        page = self.client().get("/scan/SCAN-R1").data.decode("utf-8")
        self.assertIn("A sanctioned or prohibited place", page)


if __name__ == "__main__":
    unittest.main()
