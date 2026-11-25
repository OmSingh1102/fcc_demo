"""With and without the context layer (fincrime/context_eval.py, the Model
evaluation page): a hit decided without the context layer is given none of
it, the free numbers come from what the cases hold, and the QC lead's
comparison decides each hit both ways, scores both on the analyst's outcome
and leaves the cases as they were. No network: the model call is stood in for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_context_eval
"""
import copy
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-ctx-eval-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, context_eval, id_screening  # noqa: E402
from tests.test_lessons import a_case, a_read  # noqa: E402


class DecideTests(unittest.TestCase):

    def test_without_the_context_layer_the_model_gets_none_of_it(self):
        ctx.load()
        seen = []

        def call(model, content, system, schema):
            seen.append(system)
            return {"name_variance": "None – consistent across documents", "address_variance": "None – consistent across documents",
                    "dob_finding": "", "outcome": "clear", "confidence": 80, "reasons": ["x"], "request": ""}, 100, 20
        hit = a_case("SCAN-D1")["screening"]["hits"][0]
        settings = dict(id_screening.default_settings(), examples=0)
        who = id_screening.person(a_read())
        with mock.patch.object(id_screening.benchmark, "call", call), mock.patch.object(id_screening.llm, "KEY", "k"):
            without = id_screening.decide("SCAN-D1", who, hit, {"version": "v3", "text": "## SOP"}, settings, use_context=False)
            with_ = id_screening.decide("SCAN-D1", who, hit, {"version": "v3", "text": "## SOP"}, settings)
        self.assertNotIn("Context for this customer", seen[0])
        self.assertIn("## Context for this customer (context layer C1)", seen[1])
        self.assertIsNone(without["context"])
        self.assertEqual(with_["context"]["version"], "C1")


class NumberTests(unittest.TestCase):

    def test_the_free_numbers_and_a_runs_summary(self):
        ctx.load()
        ok, flagged, gap = a_case("SCAN-N1"), a_case("SCAN-N2", document_number="123"), a_case("SCAN-N3")
        gap["read"]["issuing_country"] = "Sweden"
        gap["checks"] = fcc.id_scan.checks(gap["read"])
        old = a_case("SCAN-N4")
        old["checks"] = [c for c in old["checks"] if c["label"] != fcc.id_scan.CONTEXT_CHECK]
        f = context_eval.free([ok, flagged, gap, old])
        self.assertEqual(f["rules"], {"ok": 1, "flagged": 1, "na": 1, "before": 1})
        self.assertEqual(f["gaps"], [("Passport · Sweden", 1)])
        self.assertEqual((f["with_context"], f["without_context"]), (0, 4))
        run = {"rows": [{"answer": "True match", "without": {"status": "done", "suggested": "False positive"},
                         "with": {"status": "done", "suggested": "True match"}},
                        {"answer": "", "without": {"status": "done", "suggested": "False positive"},
                         "with": {"status": "done", "suggested": "False positive"}},
                        {"answer": "", "without": {"status": "failed"}, "with": None}]}
        self.assertEqual(context_eval.summary(run), {"rows": 3, "done": 2, "both": 2, "changed": 1, "scored": 1,
                                                     "right_without": 0, "right_with": 1, "failed": 1})
        model = {"price": (5.0, 25.0)}
        self.assertEqual(context_eval.estimate([(ok, ok["screening"]["hits"][0])], model), 0.14)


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

    def client(self, who="amara.iyer"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def test_the_qc_lead_compares_and_the_cases_stay_as_they_were(self):
        answered = a_case("SCAN-E1")
        id_screening.resolve(answered, "WC-77", "True match", "Same person", "amara")
        StateStore.save("scan", answered)
        StateStore.save("scan", a_case("SCAN-E2"))
        before = copy.deepcopy(sorted(StateStore.records("scan"), key=lambda r: r["id"]))
        analyst = self.client()
        page = analyst.get("/model-evaluation").data.decode("utf-8")
        for needle in ('id="eval-context"', "Does the context layer change what the AI decides?", 'id="eval-context-free"',
                       "The QC lead runs the comparison"):
            self.assertIn(needle, page)
        refused = analyst.post("/model-evaluation/context", data={"scope": "decided"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Only the QC lead runs the comparison", refused)

        def decide(case_id, who, hit, sop, settings, use_context=True):
            said = "True match" if use_context else "False positive"
            return {"status": "done", "suggested": said, "label": "x", "confidence": 70, "reasons": ["because"], "cost": 0.05,
                    "context": {"version": "C1", "entries": ["lessons-screening"]} if use_context else None}
        qc = self.client("leah.fernandez")
        with mock.patch.object(id_screening, "decide", decide), mock.patch.object(fcc.id_scan, "model_ready", lambda: True):
            self.assertIn("Run the comparison", qc.get("/model-evaluation").data.decode("utf-8"))
            page = qc.post("/model-evaluation/context", data={"scope": "decided"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Comparison started: 2 hits", page)
        run = StateStore.records(context_eval.KIND)[0]
        self.assertEqual((run["status"], run["cost"], len(run["rows"])), ("done", 0.2, 2))
        self.assertEqual(context_eval.summary(run)["changed"], 2)
        self.assertIn("changed the AI's suggestion on <b>2 of 2</b>", page)
        self.assertIn("the AI was right on <b>0</b> without it and <b>1</b> with it", page)
        after = sorted(StateStore.records("scan"), key=lambda r: r["id"])
        self.assertEqual(after, before)                                                # the cases' decisions untouched


if __name__ == "__main__":
    unittest.main()
