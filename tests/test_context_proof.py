"""The proof set (fincrime/context_proof.py): made-up hits whose right answer
turns on a context entry, decided without and with the context layer. No
network: the model is never called here; the run's decisions are stood in
for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_context_proof
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-proof-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, context_eval, context_proof, id_screening, watchlist  # noqa: E402
from fincrime.documents import id_scan  # noqa: E402


class ProofTests(unittest.TestCase):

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

    def test_each_case_gives_the_model_the_entry_that_should_decide_it(self):
        self.assertEqual(len(context_proof.CASES), 6)
        uids = {p["uid"] for p in watchlist.profiles()}
        for c in context_proof.CASES:
            self.assertIn(c["answer"], ("True match", "Possible match", "False positive"), c["id"])
            self.assertTrue(ctx.get(c["entry"]), c["id"])
            given = [e["id"] for e in ctx.for_person(c["who"]) if "decision" in e["used_by"]]
            self.assertIn(c["entry"], given, c["id"])                               # with the context layer, the model has it
            self.assertIn(ctx.get(c["entry"])["title"], ctx.decision_block(ctx.for_person(c["who"])), c["id"])
            self.assertNotIn(c["hit"]["uid"], uids)                                 # made up: not the 1,000-case file
            text, _used = id_screening.prompt("PROOF-" + c["id"], c["who"], c["hit"], 3)   # the prompt builds, free
            self.assertIn(c["hit"]["name"], text)
        self.assertEqual(ctx.decision_block([]), "")                                # without it, nothing of the layer

    def test_a_run_says_which_cases_the_context_put_right(self):
        qc = fcc.app.test_client()
        qc.post("/login", data={"analyst": "leah.fernandez", "password": "1234"})
        page = qc.get("/model-evaluation").data.decode("utf-8")
        self.assertIn('id="eval-proof-option"', page)
        answers = {c["hit"]["uid"]: c["answer"] for c in context_proof.CASES}

        def decide(case_id, who, hit, sop, settings, use_context=True):     # without the layer, the model clears every hit
            suggested = answers[hit["uid"]] if use_context else "False positive"
            return {"status": "done", "suggested": suggested, "label": suggested, "confidence": 80, "reasons": ["stand-in"],
                    "cost": 0.01, "context": {"entries": ["x"]} if use_context else None}
        with mock.patch.object(id_scan, "model_ready", lambda: True), mock.patch.object(id_screening, "decide", decide):
            page = qc.post("/model-evaluation/context", data={"scope": "proof"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Proof set started: 6 made-up hits", page)
        [run] = [r for r in StateStore.records(context_eval.KIND) if r.get("scope") == "proof"]
        v = context_proof.verdict(run)
        self.assertEqual((v["right_without"], v["right_with"], v["broke"]), (1, 6, []))   # only the Jr/Sr case was a clear
        self.assertEqual(len(v["fixed"]), 5)
        self.assertIn('id="eval-proof-headline"', page)
        self.assertIn("The context put right: vnm-merged-province", page)
        self.assertIn("made up", page)
        analyst = fcc.app.test_client()
        analyst.post("/login", data={"analyst": "amara.iyer", "password": "1234"})
        refused = analyst.post("/model-evaluation/context", data={"scope": "proof"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Only the QC lead runs the comparison", refused)
        self.assertGreater(context_proof.estimate(fcc._ctx_eval_model()), 0)


if __name__ == "__main__":
    unittest.main()
