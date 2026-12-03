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
from fincrime import context as ctx, context_eval, context_proof, hit_rules, id_screening, watchlist  # noqa: E402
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
        self.assertEqual(len(context_proof.CLIENT_CASES), 6)
        uids = {p["uid"] for p in watchlist.profiles()}
        every = [c for cases in context_proof.SETS.values() for c in cases]
        self.assertEqual(len({c["id"] for c in every}), len(every))                 # one id for one case, across the sets
        self.assertEqual(len({c["hit"]["uid"] for c in every}), len(every))
        for c in every:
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

    def test_the_client_set_runs_from_the_page(self):
        qc = fcc.app.test_client()
        qc.post("/login", data={"analyst": "leah.fernandez", "password": "1234"})
        self.assertIn('id="eval-proof-client-option"', qc.get("/model-evaluation").data.decode("utf-8"))
        answers = {c["hit"]["uid"]: c["answer"] for c in context_proof.CLIENT_CASES}

        def decide(case_id, who, hit, sop, settings, use_context=True):     # without the layer, the model clears every hit
            suggested = answers[hit["uid"]] if use_context else "False positive"
            return {"status": "done", "suggested": suggested, "label": suggested, "confidence": 80, "reasons": ["stand-in"],
                    "cost": 0.01, "context": {"entries": ["x"]} if use_context else None}
        with mock.patch.object(id_scan, "model_ready", lambda: True), mock.patch.object(id_screening, "decide", decide):
            page = qc.post("/model-evaluation/context", data={"scope": "proof_client"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Proof set started: 6 made-up hits", page)
        [run] = [r for r in StateStore.records(context_eval.KIND) if r.get("scope") == "proof_client"]
        v = context_proof.verdict(run)
        self.assertEqual((v["right_without"], v["right_with"], v["broke"]), (4, 6, []))   # two of the six are not a clear
        self.assertEqual(sorted(v["fixed"]), ["client-one-weak-reason", "client-year-gap"])
        self.assertIn("the client's rules", page)

    def test_the_client_rules_in_code_give_each_case_its_answer(self):
        """The answers are the client's rules as the code holds them: an AI
        answer that follows them settles on the case's answer, and the
        tempting wrong clear is escalated. Free: no model."""
        cases = {c["id"]: c for c in context_proof.CLIENT_CASES}

        def settled(case_id, verdict, factors, outcome="clear", hit=None):
            c = cases[case_id]
            found = ctx.for_person(c["who"])
            self.assertIn(c["entry"], [e["id"] for e in found if "decision" in e["used_by"]], case_id)
            rules = hit_rules.rules_of(hit_rules.entry_in(found))
            chk = hit_rules.check(c["who"], hit or c["hit"], {"name_verdict": verdict, "factors": factors}, rules)
            return id_screening.suggestion(hit_rules.settle(outcome, "", chk, rules)[0]), chk

        # a sanctions record about a country on neither list is risk irrelevant; about Russia (prohibited) it is not
        venezuela = [{"factor": "country_not_listed", "listed": "Venezuela", "customer": "", "source": "the record"}]
        self.assertEqual(settled("client-country-not-listed", "can't conclude", venezuela)[0], "False positive")
        russia = dict(cases["client-country-not-listed"]["hit"], places="Russia")
        self.assertEqual(settled("client-country-not-listed", "can't conclude",
                                 [dict(venezuela[0], listed="Russia")], hit=russia)[0], "Possible match")
        # 1987 against a listed 1989: too close to count, so a clear on it is escalated
        out, chk = settled("client-year-gap", "can't conclude", [{"factor": "date_of_birth", "customer": "1987-03-22", "listed": "1989"}])
        self.assertEqual((out, chk["dob"]), ("Possible match", "too close"))
        # an extra name on the customer's ID is a different name: a strong reason
        out, chk = settled("client-extra-name", "different", [])
        self.assertEqual((out, chk["forced"], len(chk["strong"])), ("False positive", "", 1))
        # one weak reason never clears, a location clashing in time or not
        loc = {"factor": "location", "customer": "Canada", "listed": "Sydney, Australia"}
        self.assertEqual(settled("client-one-weak-reason", "can't conclude", [loc])[0], "Possible match")
        self.assertEqual(settled("client-one-weak-reason", "can't conclude", [dict(loc, conflicts=True)])[0], "Possible match")
        # a partial name and another place of birth: two weak reasons clear it
        out, chk = settled("client-two-weak-reasons", "partial",
                           [{"factor": "place_of_birth", "customer": "BELGRADE", "listed": "Skopje"}])
        self.assertEqual((out, len(chk["weak"])), ("False positive", 2))
        # the control: a full date of birth that differs clears it by itself
        out, chk = settled("client-control-dob", "can't conclude", [])
        self.assertEqual((out, chk["dob"]), ("False positive", "differs"))
        for c in context_proof.CLIENT_CASES:                                         # the escalated ones are what the case says
            self.assertIn(c["answer"], ("Possible match", "False positive"), c["id"])


if __name__ == "__main__":
    unittest.main()
