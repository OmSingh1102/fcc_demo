"""The MCP server (mcp_server.py): an AI agent asks the knowledge through
the Context API, against the real app on a spare port and its own database.
No model is called and nothing leaves the machine.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_mcp_server
"""
import asyncio
import os
import socket
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-mcp-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, id_screening, lessons  # noqa: E402
try:
    from mcp import Client  # noqa: E402
except ImportError:                                  # pip install -r requirements-mcp.txt
    raise unittest.SkipTest("the MCP library is not installed")
from mcp.client.stdio import StdioServerParameters  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402
import mcp_server  # noqa: E402

EXPIRED_UK = {"document_type": "Passport", "issuing_country": "United Kingdom",
              "fields": {"full_name": "OLIVER JAMES PEMBERTON", "date_of_birth": "1979-08-23", "document_number": "548213097",
                         "date_of_issue": "2014-02-01", "date_of_expiry": "2024-01-31"}}


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _ask(target, tool, args):
    """(is_error, text) of one tool call, as an MCP client makes it."""
    async def go():
        async with Client(target, raise_exceptions=False) as c:
            r = await c.call_tool(tool, args)
            return r.is_error, "".join(getattr(b, "text", "") for b in r.content)
    return asyncio.run(go())


class McpTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        fcc.app.testing = True
        fcc.app.secret_key = "test"
        cls.book_before = fcc.CASE_BOOK
        fcc.CASE_BOOK = "screening"
        StateStore.clear()
        fcc._load_seed()
        fcc._context_load()
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings())
        qc = fcc.app.test_client()
        qc.post("/login", data={"analyst": "leah.fernandez", "password": "1234"})
        qc.post("/screening/settings/intake-keys", data={"name": "KYC assistant"})
        with qc.session_transaction() as sess:
            cls.key = sess["new_intake_key"]["key"]
        cls.port = _free_port()
        cls.http = make_server("127.0.0.1", cls.port, fcc.app, threaded=True)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()
        cls.env_before = {k: os.environ.get(k) for k in ("FCC_API_URL", "FCC_API_KEY")}
        cls.url = f"http://127.0.0.1:{cls.port}/api/v1"

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        for k, v in cls.env_before.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        fcc.CASE_BOOK = cls.book_before
        StateStore.clear()
        fcc._load_seed()

    def setUp(self):
        os.environ["FCC_API_URL"], os.environ["FCC_API_KEY"] = self.url, self.key
        for rec in StateStore.records(lessons.KIND):
            StateStore.delete(lessons.KIND, [rec["id"]])

    def test_an_agent_reads_the_knowledge_with_its_citations(self):
        async def names():
            async with Client(mcp_server.server) as c:
                return {t.name: t.annotations.read_only_hint for t in (await c.list_tools()).tools}
        self.assertEqual(asyncio.run(names()), {"list_knowledge": True, "read_entry": True, "what_applies_to_id": True,
                                                "what_applies_to_company": True, "send_lesson": False})
        err, text = _ask(mcp_server.server, "list_knowledge", {"search": "watchlist"})
        self.assertFalse(err)
        self.assertIn('"id": "hit-decision"', text)
        self.assertNotIn('"id": "passport-gbr"', text)
        err, text = _ask(mcp_server.server, "list_knowledge", {"kind": "rules"})
        self.assertIn('"id": "sanctioned-places"', text)
        self.assertNotIn('"kind": "names"', text)
        # the year-of-birth rule an agent is asked about: 1987 against a listed 1989 does not count
        err, text = _ask(mcp_server.server, "read_entry", {"entry_id": "hit-decision"})
        self.assertFalse(err)
        self.assertIn("year_gap_min (3) or more years", text)
        self.assertIn("1987 against a listed 1989 does not count", text)
        self.assertIn('"versions"', text)
        err, text = _ask(mcp_server.server, "what_applies_to_id", EXPIRED_UK)
        self.assertFalse(err)
        self.assertIn('"rule": "expired"', text)
        self.assertIn('"entry": "passport-gbr"', text)
        err, text = _ask(mcp_server.server, "what_applies_to_company", {
            "country": "United Kingdom", "company_name": "NORTHWIND TRADING LTD", "company_number": "1523456X",
            "owners": [{"name": "Ms Elena Marie Castellano", "share": "more than 50% but less than 75%", "kind": "person"}]})
        self.assertFalse(err)
        self.assertIn('"owner_threshold": 25', text)
        err, text = _ask(mcp_server.server, "read_entry", {"entry_id": "nope"})
        self.assertTrue(err)
        self.assertIn("There is no entry nope", text)
        self.assertIn("issuing_country", _ask(mcp_server.server, "what_applies_to_id",
                                              {"document_type": "Passport", "issuing_country": ""})[1])

    def test_a_lesson_from_an_agent_waits_for_the_qc_lead(self):
        version = ctx.get("passport-swe").get("n", 1)
        err, text = _ask(mcp_server.server, "send_lesson", {
            "what": "Swedish passports photographed in a plastic sleeve: the glare hides the date of birth.",
            "reference": "AGENT-7", "document_type": "Passport", "issuing_country": "Sweden"})
        self.assertFalse(err, text)
        self.assertIn('"entry": "passport-swe"', text)
        self.assertIn("waiting for the QC lead", text)
        [lesson] = StateStore.records(lessons.KIND)
        self.assertEqual((lesson["entry"], lesson["status"]), ("passport-swe", "open"))
        self.assertEqual(ctx.get("passport-swe").get("n", 1), version)                 # the knowledge is unchanged until approved
        self.assertTrue(_ask(mcp_server.server, "send_lesson", {"what": "short"})[0])

    def test_without_a_key_or_the_app_it_says_what_to_do(self):
        os.environ["FCC_API_KEY"] = ""
        self.assertIn("No API key", _ask(mcp_server.server, "read_entry", {"entry_id": "hit-decision"})[1])
        os.environ["FCC_API_KEY"] = "fcc_not-a-key"
        self.assertIn("refused the API key", _ask(mcp_server.server, "read_entry", {"entry_id": "hit-decision"})[1])
        os.environ["FCC_API_KEY"], os.environ["FCC_API_URL"] = self.key, f"http://127.0.0.1:{_free_port()}/api/v1"
        self.assertIn("does not answer", _ask(mcp_server.server, "list_knowledge", {})[1])

    def test_an_assistant_launches_it_over_stdio(self):
        launched = StdioServerParameters(command=sys.executable, args=[os.path.join(ROOT, "mcp_server.py")], cwd=ROOT,
                                         env={"FCC_API_URL": self.url, "FCC_API_KEY": self.key})
        err, text = _ask(launched, "read_entry", {"entry_id": "sanctioned-places"})
        self.assertFalse(err, text)
        self.assertIn('"id": "sanctioned-places"', text)


if __name__ == "__main__":
    unittest.main()
