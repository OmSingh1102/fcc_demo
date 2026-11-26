"""The AI's reading mistakes in the learning loop (fincrime/lessons.from_read):
an analyst reports a field the AI read wrong; the QC lead approves it into
the document's entry; the AI reading that document is given it from then
on. No network: the reader is stood in for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_misread
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-misread-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, id_screening, lessons, today_vs_tool  # noqa: E402
from fincrime.documents import id_scan  # noqa: E402
from tests.test_photo_request import a_read  # noqa: E402


class MisreadTests(unittest.TestCase):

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
        for kind in ("scan", lessons.KIND, ctx.KIND):
            for rec in StateStore.records(kind):
                StateStore.delete(kind, [rec["id"]])
        fcc._context_load()
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=False)

    def client(self, who="amara.iyer"):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def upload(self, c, read):
        result = {"read": read, "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.0, "seconds": 1.0},
                  "checks": id_scan.checks(read), "error": ""}
        with mock.patch.object(id_scan, "scan", lambda *a, **k: dict(result)), \
                mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "none"}):
            r = c.post("/scan", data={"sample": "blurred-photo", "model": "gemini-2.5-flash", "via": "ai"})
        return r.headers["Location"].rsplit("/", 1)[-1]

    def test_a_misread_becomes_what_the_reader_is_told(self):
        c = self.client()
        sid = self.upload(c, a_read())
        self.assertIn('id="misread-report"', c.get(f"/scan/{sid}").data.decode("utf-8"))
        for form, words in (({"field": "nope", "should": "x"}, "Pick the field"), ({"field": "date_of_birth", "should": ""}, "Say what"),
                            ({"field": "date_of_birth", "should": "1992-06-05"}, "nothing to correct")):
            self.assertIn(words, c.post(f"/scan/{sid}/misread", data=form, follow_redirects=True).data.decode("utf-8"))
        why = "A Swedish passport prints the date of birth day first with the month in letters (05 JUN 1992): read the day first."
        page = c.post(f"/scan/{sid}/misread", data={"field": "date_of_birth", "should": "1992-05-06", "why": why},
                      follow_redirects=True).data.decode("utf-8")
        self.assertIn("Sent to the QC lead as lesson L1", page)
        self.assertIn("Date of birth read as &ldquo;1992-06-05&rdquo;; the document prints &ldquo;1992-05-06&rdquo;", page)
        [lesson] = StateStore.records(lessons.KIND)
        self.assertEqual((lesson["source"], lesson["entry"], lesson["draft"], lesson["as_read"]),
                         ("read", "passport-swe", why, "1992-06-05"))
        self.assertEqual(fcc._scan(sid)["read"]["fields"]["date_of_birth"], "1992-06-05")      # the case's read is not changed
        qc = self.client("leah.fernandez")
        self.assertIn("The AI misread a field", qc.get("/context/learning").data.decode("utf-8"))
        qc.post(f"/context/lessons/{lesson['id']}", data={"action": "approve", "entry": "passport-swe", "text": why})
        self.assertEqual(ctx.version(), "C2")
        block = ctx.reader_block()
        line = next(x for x in block.splitlines() if x.startswith("- Swedish passport:"))
        self.assertIn("Learned from cases: " + why, line)                              # the reader is told it from now on
        self.assertEqual(ctx.learned_lines("## Learned from cases\n- None yet.\n"), [])

    def test_today_vs_our_tool_says_misreads_teach_it(self):
        rows = {r["key"]: r for r in today_vs_tool.rows(id_screening.default_settings(), "R", "D", "S", "v3", False, "")}
        self.assertIn("a field the AI read wrong", rows["learn"]["tool"])


if __name__ == "__main__":
    unittest.main()
