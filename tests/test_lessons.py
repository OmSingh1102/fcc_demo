"""The learning loop (fincrime/lessons.py and its pages): an analyst's outcome
that differs from the AI's, a case closed although a context rule flagged its
ID, and a fake ID reported each become a lesson for the QC lead; approved, it
is the entry's next version and the AI is given it; dismissed, it is not.
No network: nothing here calls a model.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_lessons
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-lessons-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from tests import process_off  # noqa: E402
setUpModule, tearDownModule = process_off.module()     # the console's own mechanics, without the client's process
from fincrime import context as ctx, id_screening, lessons  # noqa: E402
from fincrime.documents import id_scan  # noqa: E402


def a_read(**fields):
    f = {k: "" for k, _ in id_scan.FIELDS}
    f.update(full_name="ASHISH UPADHYAY", date_of_birth="1962-06-29", nationality="IND", document_number="S3321051")
    f.update(fields)
    return {"document_type": "Passport", "issuing_country": "India", "readable": True, "problems": [], "fields": f,
            "mrz": [], "uncertain": [], "note": ""}


def a_case(case_id, hits=True, **fields):
    read = a_read(**fields)
    hit = {"uid": "WC-77", "name": "ASHISH UPADHYAY", "aka": [], "dob_text": "1950", "places": "India", "category": "PEP",
           "strength": "Strong", "score": 97, "narrative": "A state legislator.", "source": "stand-in",
           "ai": {"status": "done", "suggested": "False positive", "label": "Clear", "confidence": 60, "outcome": "clear",
                  "reasons": ["The record's date of birth is 12 years earlier"], "model": "m", "model_label": "Model",
                  "sop": "v3", "at": "2026-11-25 10:00:00"}}
    return {"id": case_id, "at": "2026-11-25 10:00:00", "by": "amara.iyer@example.com", "file": "id.png", "status": "open",
            "info": {"width": 900, "height": 600, "format": "PNG", "sha256": "0" * 64}, "image": "scans/none.jpg",
            "read": read, "checks": id_scan.checks(read), "verdict": "Pass", "error": "",
            "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.0, "seconds": 1.0},
            "screening": {"person": id_screening.person(read), "source": "stand-in", "source_label": "Stand-in", "error": "",
                          "at": "2026-11-25 10:00:01", "hits": [hit] if hits else [], "searched": {}}}


class SectionTests(unittest.TestCase):

    def test_a_lesson_goes_at_the_end_of_its_section(self):
        text = "---\ntitle: T\n---\nIntro.\n\n## Learned from cases\n- None yet.\n\n## Later\n- other\n"
        out = lessons.with_lesson(text, "- First lesson (case X, 2026-11-25)")
        self.assertIn("## Learned from cases\n- First lesson (case X, 2026-11-25)\n\n## Later\n- other", out)
        self.assertNotIn("None yet", out)
        again = lessons.with_lesson(out, "- Second")
        self.assertIn("- First lesson (case X, 2026-11-25)\n- Second\n\n## Later", again)
        made = lessons.with_lesson("---\ntitle: T\n---\nBody text.", "- New")
        self.assertTrue(made.endswith("Body text.\n\n## Learned from cases\n- New\n"))
        fraud = lessons.with_lesson(ctx.get("fraud-patterns")["text"], "- Pasted photo", lessons.FRAUD_SECTION)
        self.assertIn("## Seen by the team\n- Pasted photo\n\n## Public reports", fraud)
        self.assertNotIn("None logged yet", fraud)


class LessonTests(unittest.TestCase):

    def setUp(self):
        ctx.load()

    def test_only_a_disagreement_is_a_lesson(self):
        case = a_case("SCAN-T1")
        hit = case["screening"]["hits"][0]
        id_screening.resolve(case, "WC-77", "False positive", "Same as the AI", "amara")
        self.assertIsNone(lessons.from_hit(case, hit, "amara", "2026-11-25 11:00:00", 1))
        case = a_case("SCAN-T2")
        hit = case["screening"]["hits"][0]
        id_screening.resolve(case, "WC-77", "True match", "Same DOB on the second page", "amara", reason="Name and DOB match")
        lesson = lessons.from_hit(case, hit, "amara", "2026-11-25 11:00:00", 4, taught="A PEP's book DOB beats a bare year.")
        self.assertEqual((lesson["id"], lesson["source"], lesson["entry"]), ("L4", "hit", "lessons-screening"))
        self.assertIn("False positive (Clear, 60% sure): The record's date of birth", lesson["ai"])
        self.assertEqual(lesson["analyst"], "True match (Name and DOB match)")
        self.assertEqual(lesson["words"], "A PEP's book DOB beats a bare year.")       # taught, else the comment
        self.assertEqual(lessons.from_hit(case, hit, "a", "t", 5)["words"], "Same DOB on the second page")

    def test_a_case_closed_over_a_context_rule_is_a_lesson_for_the_document(self):
        clean = a_case("SCAN-T3", hits=False)
        self.assertIsNone(lessons.from_rule(clean, "amara", "t", 1, "fine"))
        flagged = a_case("SCAN-T4", hits=False, document_number="123456789")
        self.assertIn("not in an Indian passport's format", lessons.context_flag(flagged))
        lesson = lessons.from_rule(flagged, "amara", "t", 2, "Old booklets carry 9 digits")
        self.assertEqual((lesson["source"], lesson["entry"], lesson["draft"]), ("rule", "passport-ind", "Old booklets carry 9 digits"))
        self.assertEqual(lessons.from_rule(flagged, "amara", "t", 3, "")["draft"], "")             # the QC lead writes it
        with self.assertRaises(ValueError):
            lessons.from_fake(clean, "amara", "t", 4, "fake")                                # too short to learn from
        fake = lessons.from_fake(clean, "amara", "t", 4, "The photo is pasted over the guilloche")
        self.assertEqual((fake["entry"], fake["draft"]), ("fraud-patterns", "Passport · India: The photo is pasted over the guilloche"))


class PageTests(unittest.TestCase):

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
        for kind in (ctx.KIND, lessons.KIND, "scan"):
            StateStore.delete(kind, [r["id"] for r in StateStore.records(kind)])
        fcc._context_load()

    def client(self, who="amara.iyer"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def test_an_analysts_correction_reaches_the_ai_once_approved(self):
        StateStore.save("scan", a_case("SCAN-P1"))
        analyst = self.client()
        r = analyst.post("/scan/SCAN-P1/hits/outcome", data={"alert_id": "WC-77", "outcome": "True Positive", "comment": "Seen in the news",
                                                             "teach": "A PEP record with the same name and a birth year only needs the customer's DOB proof."})
        self.assertEqual(r.status_code, 302)
        saved = StateStore.records(lessons.KIND)
        self.assertEqual([(x["id"], x["source"], x["case"]) for x in saved], [("L1", "hit", "SCAN-P1")])
        page = analyst.get("/context/learning").data.decode("utf-8")
        for needle in ('id="ctx-lesson-L1"', "1 waiting", "Outcome differs from the AI&#39;s", "A PEP record with the same name"):
            self.assertIn(needle, page)
        self.assertNotIn('action="/context/lessons/L1"', page)                              # the analyst cannot approve
        refused = analyst.post("/context/lessons/L1", data={"action": "approve", "entry": "lessons-screening", "text": "x" * 20},
                               follow_redirects=True).data.decode("utf-8")
        self.assertIn("Only the QC lead approves", refused)
        qc = self.client("leah.fernandez")
        self.assertIn('action="/context/lessons/L1"', qc.get("/context/learning").data.decode("utf-8"))
        rule = "A PEP record matching the name and birth year: ask for proof of the date of birth before clearing it."
        page = qc.post("/context/lessons/L1", data={"action": "approve", "entry": "lessons-screening", "text": rule},
                       follow_redirects=True).data.decode("utf-8")
        self.assertIn("Lesson L1 approved: added to Lessons from analysts: watchlist hits, version 2", page)
        self.assertIn("The context layer is now C2", page)
        self.assertEqual(ctx.version(), "C2")
        entry = ctx.get("lessons-screening")
        self.assertIn(f"## Learned from cases\n- {rule} (case SCAN-P1, ", entry["text"])
        self.assertNotIn("None yet", entry["text"])
        who = id_screening.person(a_read())
        self.assertIn(rule, ctx.decision_block(ctx.for_person(who)))                       # the next hit decision gets it
        done = StateStore.records(lessons.KIND)[0]
        self.assertEqual((done["status"], done["review"]["entry"], done["review"]["n"], done["review"]["version"]),
                         ("approved", "lessons-screening", 2, "C2"))
        again = qc.post("/context/lessons/L1", data={"action": "approve", "entry": "lessons-screening", "text": rule},
                        follow_redirects=True).data.decode("utf-8")
        self.assertIn("approved already", again)
        self.assertIn('id="ctx-lessons-decided"', qc.get("/context/learning").data.decode("utf-8"))

    def test_a_closed_flagged_case_and_a_fake_go_to_their_entries(self):
        StateStore.save("scan", a_case("SCAN-P2", hits=False, document_number="123456789"))
        analyst = self.client()
        analyst.post("/scan/SCAN-P2/close", data={"note": "An old booklet: 9 digits, seen in the issuing office's letter"})
        StateStore.save("scan", a_case("SCAN-P3", hits=False))
        short = analyst.post("/scan/SCAN-P3/fake", data={"what": "fake"}, follow_redirects=False)
        self.assertEqual(short.status_code, 302)
        self.assertEqual(len(StateStore.records(lessons.KIND)), 1)                        # too short: not sent
        analyst.post("/scan/SCAN-P3/fake", data={"what": "The date of birth is in another font than the other fields"})
        by_id = {x["id"]: x for x in StateStore.records(lessons.KIND)}
        self.assertEqual((by_id["L1"]["source"], by_id["L1"]["entry"]), ("rule", "passport-ind"))
        self.assertEqual((by_id["L2"]["source"], by_id["L2"]["entry"]), ("fake", "fraud-patterns"))
        case = next(r for r in StateStore.records("scan") if r["id"] == "SCAN-P3")
        self.assertEqual((case["fake_report"]["lesson"], case["status"]), ("L2", "open"))
        twice = analyst.post("/scan/SCAN-P3/fake", data={"what": "Another reason entirely, at length"}, follow_redirects=True)
        self.assertEqual(len(StateStore.records(lessons.KIND)), 2)
        qc = self.client("leah.fernandez")
        nope = qc.post("/context/lessons/L1", data={"action": "dismiss", "note": ""}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Say why it is dismissed", nope)
        qc.post("/context/lessons/L1", data={"action": "dismiss", "note": "One booklet; the rule stands"})
        self.assertEqual(next(x for x in StateStore.records(lessons.KIND) if x["id"] == "L1")["status"], "dismissed")
        self.assertEqual(ctx.version(), "C1")                                             # dismissed: nothing changed
        qc.post("/context/lessons/L2", data={"action": "approve", "entry": "fraud-patterns",
                                             "text": "Passport: a date of birth in another font than the other fields."})
        self.assertIn("a date of birth in another font", ctx.reader_block())                # the reader is told it
        self.assertEqual(ctx.version(), "C2")
        self.assertIn("reported as a fake ID already", twice.data.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
