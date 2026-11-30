"""The client's decision rules as context entries (fincrime/decision_rules.py):
when a case closes without a person, when a hit may be cleared, which lists
always go to a person, and the risk methodology; each decision citing the
entry and version; Settings keeping only the operational switches. No
network, no model.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_decision_rules
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-rules-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from tests import process_off  # noqa: E402
setUpModule, tearDownModule = process_off.module()     # the console's own mechanics, without the client's process
from fincrime import context as ctx, context_api, decision_rules as dr, id_screening  # noqa: E402

INDIA_RULES = "\n".join(("---", "title: Closing rules for Indian customers", "kind: rules", "countries: IND", "used_by: checks",
                         "clear_confidence: 95", "---", "## Why", "- The client's Indian book has more namesakes: a higher bar.", ""))


def a_case(country="United Kingdom", hits=(), **extra):
    case = {"id": "SCAN-R1", "status": "open", "verdict": "Pass",
            "read": {"document_type": "Passport", "issuing_country": country, "fields": {"nationality": ""}},
            "screening": {"hits": list(hits)}}
    case.update(extra)
    return case


def hit(category, status=None, uid="WC-1"):
    return {"uid": uid, "category": category, "resolution": {"status": status} if status else None}


class RuleTests(unittest.TestCase):

    def tearDown(self):
        ctx.load()

    def test_the_closing_rules_are_an_entry_and_a_country_can_have_its_own(self):
        s = id_screening.default_settings()
        e = dr.effective(a_case(), dict(s, auto_min_confidence=60, auto_person_lists="PEP"))
        self.assertEqual((e["auto_min_confidence"], e["auto_person_lists"], e["_closing"]["entry"]), (90, "Sanctions, PEP", "closing-rules"))
        self.assertEqual(e["auto_qc_pct"], s["auto_qc_pct"])                         # the QC sample stays Settings'
        ctx.load([{"entry": "closing-rules-ind", "text": INDIA_RULES, "n": 1, "seq": 1, "by": "leah.fernandez", "at": "2026-11-27 09:00:00",
                   "note": "India"}])
        india = dr.effective(a_case("India"), s)
        self.assertEqual((india["auto_min_confidence"], india["_closing"]["entry"]), (95, "closing-rules-ind"))
        self.assertEqual(dr.effective(a_case(), s)["auto_min_confidence"], 90)       # everyone else: the general rules

    def test_a_header_that_will_not_do_says_why(self):
        good = ctx.get("risk-methodology")["text"]
        for text, words in ((good.replace("risk_medium: pep", "risk_medium: astrology"), "astrology is not a risk factor"),
                            (good.replace("PRK, IRN, MMR", "PRK, XYZ"), "XYZ is not a three-letter"),
                            (ctx.get("closing-rules")["text"].replace("clear_confidence: 90", "clear_confidence: 30"), "50 to 100"),
                            (ctx.get("closing-rules")["text"].replace("close_no_hit: yes", "close_no_hit: maybe"), "yes or no"),
                            (good.replace("kind: rules", "kind: fraud"), "is for a rules entry")):
            with self.assertRaisesRegex(ValueError, words):
                ctx.parse(text, "x")

    def test_the_risk_is_rated_by_the_methodology(self):
        self.assertEqual(dr.risk(a_case())["level"], "Low")
        self.assertEqual(dr.risk(a_case(hits=[hit("PEP - Local government")]))["level"], "Medium")      # a PEP not cleared
        self.assertEqual(dr.risk(a_case(hits=[hit("PEP", "False positive")]))["level"], "Low")          # cleared: no factor
        r = dr.risk(a_case(hits=[hit("Sanctions")]))
        self.assertEqual((r["level"], r["because"][0][0], r["entry"]["entry"]), ("High", "sanctions", "risk-methodology"))
        self.assertEqual(dr.risk(a_case("Iran"))["level"], "High")                                     # a high-risk country
        self.assertEqual(dr.risk(a_case(across={"flagged": True}))["level"], "High")                   # one ID, two people
        self.assertEqual(dr.risk(a_case(verdict="Fail"))["level"], "Medium")
        self.assertEqual([k for k, _ in ctx.STEPS][-2:], ["closing", "risk"])
        rules = {k["kind"]: k["feeds"] for k in ctx.ontology()["kinds"]}["rules"]
        self.assertEqual(rules, ["hits", "closing", "risk"])               # how a hit is decided feeds the hits

    def test_auto_verify_cites_the_rules_and_the_checklist_shows_them(self):
        s = dict(id_screening.default_settings(), auto_verify=True, auto_qc_pct=0, auto_needs_idv=False)
        case = a_case(screening={"hits": [], "source": "stand-in"})
        case["checks"] = []
        self.assertEqual(id_screening.auto_verify(case, s), "closed")
        self.assertEqual(case["closed"]["rules"]["entry"], "closing-rules")
        self.assertIn("(under Closing rules, C1)", case["closed"]["note"])
        rows = [r for st in id_screening.checklist(case, s)["steps"] for r in st["rows"]]
        names = [r["rule"] for r in rows]
        self.assertIn("Closed under the client's closing rules", names)
        self.assertIn("Risk: Low", names)
        risk_row = next(r for r in rows if r["rule"] == "Risk: Low")
        self.assertIn("under Risk methodology, C1", risk_row["detail"])
        r = context_api.resolve({"document_type": "Passport", "issuing_country": "Iran"}, s)
        self.assertEqual((r["closing"]["entry"]["entry"], r["risk_before_screening"]["level"]), ("closing-rules", "High"))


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

    def test_settings_points_to_the_entry_and_keeps_its_switches(self):
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings())
        qc = fcc.app.test_client()
        qc.post("/login", data={"analyst": "leah.fernandez", "password": "1234"})
        page = qc.get("/screening/settings").data.decode("utf-8")
        self.assertIn('id="settings-closing-entry"', page)
        self.assertNotIn('name="auto_min_confidence"', page)                          # not a setting any more
        self.assertIn('name="auto_qc_pct"', page)                                     # the QC sample is
        r = qc.post("/screening/settings", data={"auto_form": "1", "auto_verify": "1", "auto_qc_pct": "20"}, follow_redirects=True)
        self.assertIn("Settings saved", r.data.decode("utf-8"))
        self.assertEqual((fcc.SCREEN_SETTINGS["auto_qc_pct"], fcc.SCREEN_SETTINGS["auto_min_confidence"]), (20, 90))
        self.assertTrue(fcc.SCREEN_SETTINGS["auto_no_hit"])                           # kept, not switched off by the missing box
        self.assertIn('id="lp-rules-entry"', qc.get("/overview").data.decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
