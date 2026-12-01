"""Numbers kept masked (fincrime/masking: the Aadhaar card) and the documents
accepted (the rules entry accepted_documents). No network: the reader is
stood in for; OCR runs when this machine has Tesseract.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_masking
"""
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DIR = tempfile.mkdtemp(prefix="fcc-masking-")
os.environ.setdefault("FCC_STATE_DB", os.path.join(_DIR, "state.db"))          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import across, context as ctx, decision_rules, id_screening, masking  # noqa: E402
from fincrime.documents import id_scan, ocr, samples  # noqa: E402
from tests.test_photo_request import a_read  # noqa: E402

NUMBER = "482719365027"


def aadhaar_read(number=NUMBER):
    return a_read(document_type="Aadhaar card", issuing_country="India", date_order=[],
                  fields={"full_name": "KABIR ANAND MALHOTRA", "surname": "", "given_names": "KABIR ANAND MALHOTRA",
                          "date_of_birth": "1991-07-23", "sex": "M", "nationality": "IND",
                          "document_number": " ".join(number[i:i + 4] for i in range(0, 12, 4)), "date_of_expiry": ""})


class MaskTests(unittest.TestCase):
    def test_the_number_is_masked_everywhere_the_case_keeps_it(self):
        read = aadhaar_read()
        case = {"id": "SCAN-M1", "read": read, "checks": [{"label": "Number", "state": "ok", "detail": f"{NUMBER} passes the check digit"}],
                "screening": {"person": id_screening.person(read)}, "idv": {"document_number": NUMBER},
                "extracted": {"ai_json": {"document_number": "4827-1936-5027"}}, "info": {"sha256": "ab" * 32}}
        self.assertTrue(masking.apply(case, "2026-12-01 10:00:00"))
        text = json.dumps(case)
        for shown in (NUMBER, "4827 1936 5027", "4827-1936-5027"):
            self.assertNotIn(shown, text)
        self.assertEqual(case["read"]["fields"]["document_number"], "XXXX XXXX 5027")
        self.assertTrue(case["read"]["fields"]["document_number_key"].startswith("K"))
        self.assertEqual(case["masked"]["entry"]["entry"], "aadhaar-ind")
        again = json.loads(text)
        masking.apply(again)                         # idempotent
        self.assertEqual(again["read"]["fields"], case["read"]["fields"])

    def test_another_document_is_left_as_it_is(self):
        read = a_read()
        case = {"read": read}
        self.assertFalse(masking.apply(case))
        self.assertEqual(case["read"]["fields"]["document_number"], "91552038")

    def test_the_other_applications_are_still_compared(self):
        first = {"id": "SCAN-A", "read": aadhaar_read()}
        masking.apply(first)
        second = aadhaar_read()                     # a new read: the whole number, before it is masked
        self.assertEqual(across.number_key(first["read"]), across.number_key(second))
        self.assertNotEqual(across.number_key(first["read"]), across.number_key(aadhaar_read("482719365035")))
        self.assertIsNone(across.number_key(a_read(document_type="Aadhaar card", issuing_country="India",
                                                   fields={"document_number": "XXXX XXXX 5027"})))   # a masked copy: nothing to compare

    @unittest.skipUnless(ocr.available(), "Tesseract is not on this machine")
    def test_ocr_blacks_the_number_out_on_the_image(self):
        from PIL import Image
        png = samples.png("aadhaar-card")
        buf = io.BytesIO()
        Image.open(io.BytesIO(png)).convert("RGB").save(buf, "JPEG", quality=92)
        new, n = masking.mask_image(buf.getvalue(), NUMBER)
        self.assertGreaterEqual(n, 1)
        self.assertNotIn(NUMBER[:8], ocr.text(new).replace(" ", ""))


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
        ctx.load()

    def setUp(self):
        for rec in StateStore.records("scan"):
            StateStore.delete("scan", [rec["id"]])
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=True, auto_needs_idv=False)
        ctx.load()

    def client(self):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": "amara.iyer", "password": "1234"})
        return c

    def upload(self, c, read):
        scan = lambda *a, **k: {"read": read, "model": {"model": "m", "label": "Model", "cost": 0.04, "seconds": 1.0},  # noqa: E731
                                "checks": id_scan.checks(read), "error": ""}
        with mock.patch.object(id_scan, "scan", scan), mock.patch.object(id_screening, "decide",
                                                                         lambda *a, **k: {"status": "failed", "error": "x"}):
            r = c.post("/scan", data={"sample": "aadhaar-card", "model": "gemini-2.5-flash", "via": "ai"})
        return r.headers["Location"].rsplit("/", 1)[-1]

    def test_an_aadhaar_upload_keeps_only_the_last_four(self):
        c = self.client()
        sid = self.upload(c, aadhaar_read())
        rec = fcc._scan(sid)
        number_check = next(x for x in rec["checks"] if x["label"] == id_scan.CONTEXT_CHECK)
        self.assertEqual(number_check["state"], "ok")        # the check digit ran on the whole number
        self.assertEqual(rec["read"]["fields"]["document_number"], "XXXX XXXX 5027")
        self.assertNotIn(NUMBER, json.dumps(rec))
        exported = c.get(f"/scan/{sid}/data.json")
        self.assertEqual(exported.status_code, 200)
        self.assertIn("XXXX XXXX 5027", exported.data.decode("utf-8"))
        self.assertNotIn(NUMBER, exported.data.decode("utf-8"))
        if ocr.available():
            self.assertTrue(rec["masked"]["image"]["done"])
        page = c.get(f"/scan/{sid}").data.decode("utf-8")
        self.assertIn("The number kept masked", page)
        self.assertNotIn("4827 1936", page)

    def test_an_image_that_could_not_be_masked_is_removed_by_a_person(self):
        c = self.client()
        with mock.patch.object(masking, "mask_image", lambda *a: (None, 0)):
            sid = self.upload(c, aadhaar_read())
        rec = fcc._scan(sid)
        self.assertFalse(rec["masked"]["image"]["done"])
        self.assertEqual(id_screening.auto_verify(rec, fcc.SCREEN_SETTINGS), "")
        page = c.get(f"/scan/{sid}").data.decode("utf-8")
        self.assertIn('id="image-remove-btn"', page)
        c.post(f"/scan/{sid}/image/remove")
        rec = fcc._scan(sid)
        self.assertEqual((rec["image"], rec["masked"]["image"]["removed"]), ("", True))
        self.assertEqual(c.get(f"/scan/{sid}/image").status_code, 200)       # the page shows that it was removed

    def test_a_document_not_accepted_goes_to_a_person(self):
        text = ctx.get("accepted-documents")["text"].replace(
            "accepted_documents: Passport, National ID card, Driving licence, Residence permit, Aadhaar card, PAN card, Voter ID, "
            "Other identity document", "accepted_documents: Passport, National ID card")
        ctx.load([{"entry": "accepted-documents", "text": text, "n": 2, "seq": 1, "by": "qc", "at": "2026-12-01", "note": "t"}])
        case = {"id": "SCAN-V", "status": "open", "verdict": "Pass", "read": a_read(document_type="Voter ID", issuing_country="India"),
                "screening": {"hits": [], "at": "x"}}
        got = decision_rules.accepted(case)
        self.assertEqual((got["ok"], got["type"]), (False, "Voter ID"))
        self.assertEqual(id_screening.auto_verify(case, fcc.SCREEN_SETTINGS), "")
        summary = id_screening.case_summary(case, fcc.SCREEN_SETTINGS)
        self.assertTrue(any("Not an accepted document" in r for r in summary["reasons"]))
        self.assertTrue(decision_rules.accepted({"read": a_read()})["ok"])                  # a passport is
        with self.assertRaises(ValueError):
            ctx.parse(text.replace("Passport, National ID card", "Passport, Library card"), "x")


if __name__ == "__main__":
    unittest.main()
