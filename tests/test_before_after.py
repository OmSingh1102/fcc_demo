"""Before and after (fincrime/before_after): the client's process today
beside what the console adds, stage by stage, with where to see each and how
often it happened on the console's cases; a step Settings has off says so.
No client or internal tool names on the page. No network.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_before_after
"""
import hashlib
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-ba-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import before_after, id_screening  # noqa: E402

# sha256 (first 16 hex) of the client's name, its US entity and its internal tools' names, lower case: the page
# must name none of them, and the repo must not hold them in clear
CLIENT_NAMES = {'8750b1c70c66ee87', '5beeafeac2e27eae', '41a0da1358d498b2', '5388bc10736a0eff', '3b3ce70a11833a47', '2b4bfbb5e0a4604b'}


class BeforeAfterTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        fcc.app.testing = True
        fcc.app.secret_key = "test"
        cls.before = (fcc.CASE_BOOK, fcc.WORKFLOW_SHOWN)
        fcc.CASE_BOOK, fcc.WORKFLOW_SHOWN = "screening", True

    @classmethod
    def tearDownClass(cls):
        fcc.CASE_BOOK, fcc.WORKFLOW_SHOWN = cls.before

    def setUp(self):
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=True)

    def test_every_row_has_both_sides_and_a_place_to_see_it(self):
        sections = before_after.page(fcc.SCREEN_SETTINGS, [], [], True)
        rows = [r for sec in sections for r in sec["rows"]]
        self.assertEqual([sec["stage"] for sec in sections], ["Intake", "The document", "Screening", "After screening", "The knowledge"])
        self.assertTrue(all(r["before"] and r["after"] and r["see"][0] in fcc.app.view_functions for r in rows))
        self.assertEqual(len({r["key"] for r in rows}), len(rows))
        self.assertEqual(sum(n for _, _, n in before_after.summary(sections)), len(rows))

    def test_the_counts_come_from_the_cases(self):
        scans = [{"id": "S1", "status": "closed", "closed": {"auto": True}, "screening": {"hits": [{"ai": {"suggested": "Clear"}}]},
                  "data_confirms": [{"changes": [{"field": "full_name"}, {"field": "nationality"}]}]},
                 {"id": "S2", "status": "open", "photo_request": {"status": "waiting"}, "photos": [{}], "escalation": {"status": "open"}}]
        got = before_after.stats(scans, [{"id": "L1"}])
        self.assertEqual(got["ids"], (2, "IDs taken in"))
        self.assertEqual(got["corrections"][0], 2)
        self.assertEqual(got["photos"], (2, "new photos asked for"))
        self.assertEqual(got["escalated"], (1, "case sent to the PIC"))
        self.assertEqual((got["closed_alone"][0], got["hits_ai"][0], got["lessons"]), (1, 1, (1, "lesson sent to the QC lead")))

    def test_a_step_switched_off_says_so(self):
        off = before_after.page(dict(fcc.SCREEN_SETTINGS, photo_request=False, auto_verify=False), [], [], False)
        flagged = {r["key"] for sec in off for r in sec["rows"] if r["off"]}
        self.assertEqual(flagged, {"photo", "close", "reject"})

    def test_the_page_is_on_the_menu_and_names_no_client_tool(self):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": "amara.iyer", "password": "1234"})
        page = c.get("/before-after").data.decode("utf-8")
        for needle in ("Before and after", 'id="ba-summary"', 'id="ba-read"', 'id="ba-decide"', 'id="ba-learn"', "Data Confirm"):
            self.assertIn(needle, page)
        self.assertIn("Before and after", page.split('class="app-nav"')[1].split("</nav>")[0])
        text = re.sub(r"<[^>]+>", " ", page).lower()
        words = re.findall(r"[a-z]+", text)
        seen = {hashlib.sha256(w.encode()).hexdigest()[:16] for w in words + [" ".join(p) for p in zip(words, words[1:])]}
        self.assertFalse(seen & CLIENT_NAMES)                    # the client's and its tools' names, kept here only as hashes


if __name__ == "__main__":
    unittest.main()
