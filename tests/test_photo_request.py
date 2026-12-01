"""A bad photo (fincrime/photo_request.py and its pages): the AI asks the
customer for a new photo instead of sending the case to an analyst; the case
waits unscreened; the new photo goes through the workflow; a person takes over
when the ID looks edited, after the Nth bad photo, or when an analyst takes
it; and the pages that say so (the SOP's parts A and B, Today vs our tool,
How it works, Settings). No network: the reader and the AI are stood in for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_photo_request
"""
import hashlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-photo-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import ai_qa, id_screening, photo_request, sop_parts, today_vs_tool  # noqa: E402
from fincrime.documents import id_scan, samples  # noqa: E402


def a_read(**change):
    f = {k: "" for k, _ in id_scan.FIELDS}
    f.update(full_name="TOMAS ERIK LINDQVIST", surname="LINDQVIST", given_names="TOMAS ERIK", date_of_birth="1992-06-05",
             nationality="SWE", document_number="91552038", sex="M")
    f.update(change.pop("fields", {}))
    read = {"document_type": "Passport", "issuing_country": "Sweden", "readable": True, "problems": [], "altered": False,
            "fields": f, "mrz": [], "uncertain": [], "note": ""}
    read.update(change)
    return read


def blurred(**change):
    return a_read(**dict({"problems": ["blurred", "glare"], "uncertain": ["date_of_birth"]}, **change))


def a_case(read, **extra):
    case = {"id": "SCAN-P1", "at": "2026-11-25 10:00:00", "status": "open", "read": read, "checks": id_scan.checks(read)}
    case.update(extra)
    return case


class RuleTests(unittest.TestCase):

    def test_a_bad_photo_is_asked_for_again(self):
        s = id_screening.default_settings()
        plan = photo_request.plan(a_case(blurred()), s)
        self.assertEqual(plan["action"], "ask")
        self.assertEqual(plan["problem"]["fields"], ["date of birth"])
        text = photo_request.message(a_case(blurred()), plan["problem"])
        for needle in ("your passport", "it is blurred and has glare on it", "so we could not read the date of birth for certain",
                       "hold the phone still", "turn the flash off"):
            self.assertIn(needle, text)
        unread = photo_request.problem(a_case(a_read(readable=False, problems=["too dark"])))
        self.assertIn("we could not read it, as it is too dark", photo_request.message(a_case(a_read()), unread))
        not_id = a_read(document_type="Not an identity document")
        found = photo_request.problem(a_case(not_id))
        self.assertEqual(found["kind"], "not_id")
        self.assertIn("is not an identity document", photo_request.message(a_case(not_id), found))

    def test_when_a_person_takes_over_instead(self):
        s = id_screening.default_settings()
        self.assertEqual(photo_request.plan(a_case(a_read()), s)["action"], "")                     # a good photo
        edited = photo_request.plan(a_case(blurred(altered=True, note="A sticker over the date of birth")), s)
        self.assertEqual(edited["action"], "person")
        self.assertIn("signs of editing", edited["why"])
        second = photo_request.plan(a_case(blurred(), photos=[{"n": 1}]), s)
        self.assertEqual((second["action"], second["why"][:33]), ("person", "2 photos could not be used (2 on "))
        third = photo_request.plan(a_case(blurred(), photos=[{"n": 1}]), dict(s, photo_request_max=3))
        self.assertEqual(third["action"], "ask")
        self.assertEqual(photo_request.plan(a_case(blurred()), dict(s, photo_request=False))["action"], "")
        # a photo finding Settings makes a Note needs no new photo
        rules = dict(id_scan.CHECK_RULES, photo_problem="info")
        noted = a_case(blurred(uncertain=[]), checks=id_scan.checks(blurred(uncertain=[]), rules=rules))
        self.assertIsNone(photo_request.problem(noted))
        # an OCR read does not judge the photo
        self.assertIsNone(photo_request.problem(a_case(a_read(photo_judged=False))))

    def test_signs_of_editing_are_a_check_of_their_own(self):
        rows = {c["label"]: c for c in id_scan.checks(blurred(altered=True, note="A sticker over the date of birth."))}
        self.assertEqual(rows[id_scan.ALTERED_CHECK]["state"], "warn")
        self.assertIn("A sticker over the date of birth", rows[id_scan.ALTERED_CHECK]["detail"])
        self.assertNotIn(id_scan.ALTERED_CHECK, {c["label"] for c in id_scan.checks(blurred())})
        self.assertIn("altered", id_scan.SCHEMA["required"])

    def test_the_new_photo_is_held_to_the_one_before(self):
        before = a_read()
        self.assertEqual(photo_request.same_person(before, a_read(fields={"full_name": "TOMAS ERIK LINDQVLST"}))["state"], "ok")
        other = photo_request.same_person(before, a_read(fields={"full_name": "JOHAN PETER NILSSON", "date_of_birth": "1980-01-01"}))
        self.assertEqual(other["state"], "warn")
        self.assertIn("names someone else", other["detail"])
        self.assertIsNone(photo_request.same_person(a_read(readable=False), a_read()))        # nothing read before to compare
        unsure = photo_request.same_person(a_read(uncertain=["full_name", "date_of_birth"]), a_read(fields={"full_name": "X Y"}))
        self.assertIsNone(unsure)                                                             # what it was unsure of is not compared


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

    def post(self, c, url, data, **kw):
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide):
            return c.post(url, data=data, **kw)

    def sample_case(self, c, *reads):
        self.reads = list(reads)
        r = self.post(c, "/scan", {"sample": "blurred-photo", "model": "gemini-2.5-flash", "via": "ai"})
        self.assertEqual(r.status_code, 302)
        return r.headers["Location"].rsplit("/", 1)[-1]

    def test_the_ai_asks_and_the_sharp_photo_goes_on(self):
        c = self.client()
        sid = self.sample_case(c, blurred())
        rec = fcc._scan(sid)
        self.assertTrue(photo_request.waiting(rec))
        self.assertNotIn("screening", rec)                                                   # nobody screened yet
        self.assertEqual(id_screening.case_summary(rec, fcc.SCREEN_SETTINGS)["label"], "Waiting on the customer")
        page = c.get(f"/scan/{sid}").data.decode("utf-8")
        for needle in ('id="photo-request"', "it is blurred and has glare on it", "the sample's retake: a sharp photo of the same passport",
                       'id="photo-takeover"', "Waiting on the customer", "New photo asked of the customer", "Free: the request is written by code"):
            self.assertIn(needle, page)
        self.assertIn("Waiting on the customer", c.get("/scan").data.decode("utf-8"))
        self.assertIn('id="photo-request"', c.get(f"/application/{sid}").data.decode("utf-8"))
        # the customer's answer: the sample's sharp retake
        self.reads = [a_read()]
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide):
            page = c.post(f"/scan/{sid}/photo", data={"retake": "1"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("The new photo was read (Pass) and the case went on", page)
        rec = fcc._scan(sid)
        self.assertFalse(photo_request.waiting(rec))
        self.assertIn("screening", rec)
        self.assertEqual(len(rec["photos"]), 1)
        self.assertEqual(rec["photos"][0]["request"]["status"], "answered")
        self.assertEqual(rec["photos"][0]["read"]["problems"], ["blurred", "glare"])
        same = next(x for x in rec["checks"] if x["label"] == photo_request.SAME_CHECK)
        self.assertEqual(same["state"], "ok")
        self.assertNotEqual(rec["image"], rec["photos"][0]["image"])
        page = c.get(f"/scan/{sid}").data.decode("utf-8")
        for needle in ('id="photo-before-1"', "Photo 1 · replaced", "Photo 1: the AI asked for a new one", "Photo 2"):
            self.assertIn(needle, page)
        self.assertEqual(c.get(f"/scan/{sid}/image?photo=1").status_code, 200)
        self.assertEqual(c.get(f"/scan/{sid}/image?photo=9").status_code, 404)
        self.assertIn("This case does not wait on a new photo", c.post(f"/scan/{sid}/photo", data={"retake": "1"},
                                                                       follow_redirects=True).data.decode("utf-8"))
        files = [os.path.join(fcc.uploads.base(), p) for p in (rec["image"], rec["photos"][0]["image"])]
        self.assertTrue(all(os.path.exists(p) for p in files))
        c.post(f"/scan/{sid}/delete")
        self.assertFalse(any(os.path.exists(p) for p in files))                              # both photos go with the case

    def test_the_second_bad_photo_goes_to_a_person(self):
        c = self.client()
        sid = self.sample_case(c, blurred())
        self.reads = [blurred()]
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide):
            page = c.post(f"/scan/{sid}/photo", data={"retake": "1"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("2 photos could not be used", page)
        rec = fcc._scan(sid)
        self.assertFalse(photo_request.waiting(rec))
        self.assertIn("screening", rec)                                                      # screened, for the person to work
        summary = id_screening.case_summary(rec, fcc.SCREEN_SETTINGS)
        self.assertEqual(summary["label"], "Needs a person")
        self.assertIn("2 photos could not be used", summary["reasons"][0])
        self.assertIn('id="photo-handoff"', c.get(f"/scan/{sid}").data.decode("utf-8"))

    def test_an_edited_id_and_a_taken_over_case_go_to_a_person(self):
        c = self.client()
        sid = self.sample_case(c, blurred(altered=True, note="Tape over the date of birth"))
        rec = fcc._scan(sid)
        self.assertFalse(photo_request.waiting(rec))
        self.assertIn("signs of editing", rec["photo_handoff"]["why"])
        self.assertIn("screening", rec)
        sid = self.sample_case(c, blurred())
        with mock.patch.object(id_screening, "decide", self.decide):
            page = c.post(f"/scan/{sid}/photo/takeover", follow_redirects=True).data.decode("utf-8")
        self.assertIn("You took the case over", page)
        rec = fcc._scan(sid)
        self.assertEqual(rec["photo_request"]["status"], "taken over")
        self.assertIn("screening", rec)
        self.assertIn("An analyst took the case over", id_screening.case_summary(rec, fcc.SCREEN_SETTINGS)["reasons"][0])

    def test_switched_off_a_bad_photo_goes_to_an_analyst_as_before(self):
        fcc.SCREEN_SETTINGS["photo_request"] = False
        sid = self.sample_case(self.client(), blurred())
        rec = fcc._scan(sid)
        self.assertNotIn("photo_request", rec)
        self.assertIn("screening", rec)

    def test_the_clients_system_answers_by_the_api(self):
        c = self.client()
        sid = self.sample_case(c, blurred())
        fcc.SCREEN_SETTINGS["intake_keys"] = [{"id": "K1", "name": "test", "hash": hashlib.sha256(b"secret-key").hexdigest()}]
        head = {"X-API-Key": "secret-key"}
        api = fcc.app.test_client()
        body = api.get(f"/api/v1/cases/{sid}", headers=head).get_json()
        self.assertTrue(body["waiting_on_customer"])
        self.assertIn("blurred", body["photo_request"]["message"])
        self.reads = [a_read()]
        with mock.patch.object(id_scan, "scan", self.scan), mock.patch.object(id_screening, "decide", self.decide):
            r = api.post(f"/api/v1/cases/{sid}/photo", headers=head,
                         data={"image": (io.BytesIO(samples.retake_png("blurred-photo")), "new.png")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertFalse(body["waiting_on_customer"])
        self.assertEqual(len(body["photos_before"]), 1)
        self.assertEqual(api.post(f"/api/v1/cases/{sid}/photo", headers=head, json={"image_base64": "aGk="}).status_code, 409)
        self.assertEqual(api.post(f"/api/v1/cases/{sid}/photo", json={}).status_code, 401)

    def test_ai_qa_counts_the_customer_apart(self):
        c = self.client()
        self.sample_case(c, blurred())
        qa = ai_qa.page(fcc._scans(), fcc.SCREEN_SETTINGS)
        self.assertEqual((qa["totals"]["customer"], qa["photos"]["asked"], qa["photos"]["waiting"]), (1, 1, 1))
        self.assertIn("customer", [p["key"] for p in qa["charts"]["cases"]["parts"]])
        page = c.get("/overview").data.decode("utf-8")
        for needle in ('id="lp-who"', 'id="lp-photo-row"', "1 waiting on the customer", "The AI asks the customer for a new photo",
                       "Why the AI does not take every case"):
            self.assertIn(needle, page)


class PageTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        fcc.app.testing = True
        fcc.app.secret_key = "test"
        cls.book_before = fcc.CASE_BOOK
        fcc.CASE_BOOK = "screening"

    @classmethod
    def tearDownClass(cls):
        fcc.CASE_BOOK = cls.book_before

    def setUp(self):
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings())

    def client(self, who="amara.iyer"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def test_the_sop_in_three_parts(self):
        page = self.client().get("/screening/sop").data.decode("utf-8")
        for needle in ('id="sop-data-rules"', 'id="sop-process"', 'id="sop-edit"', 'id="sop-rule-mrz_digits"', 'id="sop-rule-altered"',
                       'id="sop-rules-docs"', "Indian passport", 'id="sop-step-3"', "Is the photo good enough?",
                       "The AI asks the customer for a new photo first", "Deciding a hit", "Genuine document (ID vendor: Didit)"):
            self.assertIn(needle, page)
        rules = sop_parts.data_rules(dict(fcc.SCREEN_SETTINGS, check_rules={"expired": "warn"}), False)
        self.assertEqual(next(r for r in rules["id"] if r["key"] == "expired")["severity"], "warn")   # Settings', not the code's
        steps = sop_parts.process(dict(fcc.SCREEN_SETTINGS, photo_request=False), "R", "D", "S", "v3", False)
        self.assertIn("Switched off on Settings", steps[2]["does"])

    def test_today_vs_our_tool(self):
        c = self.client()
        page = c.get("/today-vs-tool").data.decode("utf-8")
        for needle in ("Today vs our tool", 'id="tv-live"', 'id="tv-steps"', 'id="tv-photo"', "manual-review queue",
                       "The AI writes to the customer what is wrong", "Less work for a person", 'id="tv-who"', 'id="tv-fraud"',
                       "SPECIMEN", "Didit declines every drawn one"):
            self.assertIn(needle, page)
        self.assertNotIn("Today vs our tool", c.get("/scan").data.decode("utf-8").split('class="app-nav"')[1].split("</nav>")[0])  # off the menu
        rows = today_vs_tool.rows(dict(fcc.SCREEN_SETTINGS, photo_request=False, auto_verify=False), "R", "D", "S", "v3", False, "")
        by = {r["key"]: r for r in rows}
        self.assertEqual((by["photo"]["new"], by["close"]["new"]), (False, False))
        self.assertIn("as today", by["photo"]["tool"])

    def test_the_qc_lead_sets_the_request_on_settings(self):
        page = self.client().get("/screening/settings").data.decode("utf-8")
        self.assertIn('id="settings-photo"', page)
        qc = self.client("leah.fernandez")
        form = {"photo_form": "1", "photo_request_max": "3", "examples": "6", "name_threshold": "65", "max_hits": "5"}
        with mock.patch.object(fcc, "_save"):
            qc.post("/screening/settings", data=form)
        self.assertEqual((fcc.SCREEN_SETTINGS["photo_request"], fcc.SCREEN_SETTINGS["photo_request_max"]), (False, 3))
        with mock.patch.object(fcc, "_save"):
            page = qc.post("/screening/settings", data=dict(form, photo_request_max="9"), follow_redirects=True).data.decode("utf-8")
        self.assertIn("Bad photos before a person looks: 2 to 5", page)


if __name__ == "__main__":
    unittest.main()
