"""The client's own SOP documents on the Screening SOP page, Part D
(fincrime/client_docs.py): read from a folder git never commits, each section
shown as written with our note on where it lives in the console; without the
folder the page says so. Part B names who does each step from the entry. The
documents here are made up. No network.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_client_docs
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-client-docs-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import client_docs, escalation, sop_parts  # noqa: E402

DOC = """# A made-up procedure
meta: written for the test

| Field | Value |
|---|---|
| Version | 1 |

## 1. Checking the ID
> Built: the AI reads the ID.
> Waiting on the client: the list of accepted documents.

Check the ID **carefully**.

- one
- two

## 2. Filing
> A note with no status.

Keep the file.
"""


class ParseTests(unittest.TestCase):
    def test_a_document_is_split_into_sections_with_our_notes_apart(self):
        d = client_docs.parse(DOC, "x")
        self.assertEqual(d["title"], "A made-up procedure")
        self.assertEqual(d["meta"], ["written for the test"])
        self.assertEqual([s["heading"] for s in d["sections"]], ["", "1. Checking the ID", "2. Filing"])
        self.assertIn("<table", d["sections"][0]["html"])
        first = d["sections"][1]
        self.assertEqual([(n["status"], n["text"]) for n in first["notes"]],
                         [("Built", "the AI reads the ID."), ("Waiting on the client", "the list of accepted documents.")])
        self.assertIn("<b>carefully</b>", first["html"])
        self.assertIn("<li>two</li>", first["html"])
        self.assertNotIn("reads the ID", first["html"])          # our note is not shown as the client's text
        self.assertEqual(d["sections"][2]["notes"][0]["status"], "")
        self.assertEqual(d["counts"], [("Built", 1, "emerald"), ("Waiting on the client", 1, "blue")])

    def test_without_the_folder_there_is_nothing(self):
        with mock.patch.dict(os.environ, {"CLIENT_DOCS_DIR": os.path.join(tempfile.mkdtemp(), "missing")}):
            self.assertEqual(client_docs.load(), {"present": False, "docs": []})

    def test_the_folder_is_never_committed(self):
        with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as f:
            self.assertIn("client_docs/", f.read().split())


class PageTests(unittest.TestCase):
    def page(self, folder):
        with mock.patch.dict(os.environ, {"CLIENT_DOCS_DIR": folder}):
            c = fcc.app.test_client()
            c.post("/login", data={"analyst": "leah.fernandez", "password": "1234"})
            r = c.get("/screening/sop")
        self.assertEqual(r.status_code, 200)
        return r.data.decode("utf-8")

    def test_part_d_shows_the_documents_as_written(self):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "1-proc.md"), "w", encoding="utf-8") as f:
            f.write(DOC)
        with open(os.path.join(folder, "notes.txt"), "w", encoding="utf-8") as f:
            f.write("not a document")
        html = self.page(folder)
        self.assertIn('id="client-1-proc"', html)
        self.assertIn("A made-up procedure", html)
        self.assertIn("In the console · Built:", html)
        self.assertIn("1 · Built", html)
        self.assertNotIn("not a document", html)
        self.assertIn('href="#sop-client"', html)

    def test_part_d_says_when_the_documents_are_not_here(self):
        html = self.page(os.path.join(tempfile.mkdtemp(), "missing"))
        self.assertIn('id="client-docs-none"', html)
        self.assertIn("Not on this machine.", html)


class PartBTests(unittest.TestCase):
    def test_who_does_each_step_follows_the_entry(self):
        rules = dict(escalation.rules(), _entry={"title": "Escalation", "version": "C9"}, fraud_action="escalate",
                     edd_on=["true_match"], us_person_check=True, escalation_pic=["EDD"], edd_pic=["L2"],
                     skopenow_by=["L2"], qc_by=["QC"], skopenow_compare=["Name", "Public records"], qc_closed_pct=10)
        settings = fcc.id_screening.default_settings()
        with mock.patch.object(escalation, "rules", return_value=rules):
            steps = {s["step"]: s for s in sop_parts.process(settings, "The reader", "The AI", "the list", "v4", False)}
        flow = steps["SKOPENOW and EDD"]
        self.assertIn("which L2 compares on name, public records", flow["does"])
        self.assertIn("The EDD PIC (L2)", flow["does"])
        self.assertEqual(flow["who"], "L1; SKOPENOW: L2; EDD: L2")
        self.assertIn("QC review 10%", steps["Service levels and QC"]["does"])


if __name__ == "__main__":
    unittest.main()
