"""KYB (fincrime/kyb.py): a business onboarded on its company register
extract, read under the context layer's company entry; the owners over the
entry's threshold must be identified, each by an ID case of their own; an
analyst approves once each is clear, or rejects. No network: the model's
answer is what the sample prints, and the ID reader is stood in for.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_kyb
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-kyb-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import context as ctx, id_screening, kyb, outbound  # noqa: E402
from fincrime.documents import company_samples, id_scan  # noqa: E402

MONTHS = {m: i for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August", "September",
                                      "October", "November", "December"), 1)}


def ym(text):
    month, year = text.split()
    return f"{year}-{MONTHS[month]:02d}"


def printed(sample_id, **change):
    """The model's answer for a sample: what the extract prints."""
    s = company_samples.get(sample_id)
    day, month, year = s["incorporated"].split()
    raw = {"document_type": "Company register extract", "company_name": s["name"], "company_number": s["number"],
           "country": "United Kingdom", "company_type": s["type"], "company_status": s["status"],
           "incorporated": f"{year}-{MONTHS[month]:02d}-{int(day):02d}", "registered_office": s["office"],
           "officers": [{"name": n, "role": r, "born": ym(b), "nationality": nat} for n, r, b, nat in s["officers"]],
           "owners": [{"name": n, "born": ym(b), "nationality": nat, "share": nature.split(" - ", 1)[1], "kind": "person"}
                      for n, b, nat, nature in s["pscs"]],
           "readable": True, "problems": [], "note": ""}
    raw.update(change)
    return raw


def id_read(name, dob, number, doc="Passport"):
    f = {k: "" for k, _ in id_scan.FIELDS}
    f.update(full_name=name, date_of_birth=dob, nationality="USA", document_number=number)
    return {"document_type": doc, "issuing_country": "United States", "readable": True, "problems": [], "altered": False,
            "image_signs": [], "fields": f, "mrz": [], "uncertain": [], "note": ""}


class UnitTests(unittest.TestCase):

    def test_who_must_be_identified_is_the_entrys_threshold(self):
        entry = ctx.get("company-gbr")
        self.assertEqual((entry["kind"], entry["owner_threshold"]), ("company", 25))
        people = kyb.owners_from(kyb.normalise(printed("kyb-northwind")), entry)
        self.assertEqual([(p["name"], p["roles"], p["must"]) for p in people],
                         [("Elena Marie Castellano", ["owner", "director"], True), ("Daniel Robert Ashford", ["owner", "director"], True)])
        self.assertEqual(people[0]["born"], "1989-04")
        for share, over in (("more than 25% but not more than 50%", True), ("75% or more", True), ("25%", False), ("10%", False),
                            ("25% or more", True), ("", None)):
            self.assertEqual(kyb.over(share, 25), over, share)
        # nobody over 25%: the senior managing official instead
        small = printed("kyb-northwind", owners=[{"name": "Ms Elena Marie Castellano", "born": "1989-04", "nationality": "American",
                                                  "share": "20%", "kind": "person"}])
        people = kyb.owners_from(kyb.normalise(small), entry)
        self.assertTrue(people[0]["must"])
        self.assertIn("the senior managing official", people[0]["why"])
        corp = kyb.owners_from(kyb.normalise(printed("kyb-northwind", owners=[
            {"name": "NORTHWIND HOLDINGS LTD", "born": "", "nationality": "", "share": "75% or more", "kind": "company"}])), entry)
        self.assertTrue(corp[0]["corporate"] and not corp[0]["must"])

    def test_the_company_is_held_to_its_entry(self):
        entry = ctx.get("company-gbr")
        rows = {c["label"]: c for c in kyb.checks(kyb.normalise(printed("kyb-northwind")), entry)}
        self.assertEqual((rows["Company number"]["state"], rows["Company status"]["state"]), ("ok", "ok"))
        self.assertIn("UK company register extract (Companies House)", rows["Company number"]["detail"])
        bad = {c["label"]: c for c in kyb.checks(kyb.normalise(printed("kyb-northwind", company_number="1523456X")), entry)}
        self.assertEqual(bad["Company number"]["state"], "warn")
        gone = {c["label"]: c for c in kyb.checks(kyb.normalise(printed("kyb-brightwater")), entry)}
        self.assertEqual(gone["Company status"]["state"], "fail")
        self.assertEqual(kyb.entry_for({"document_type": "Company register extract", "country": "Japan"})["id"], "company-any")
        not_one = kyb.checks(kyb.normalise(printed("kyb-northwind", document_type=kyb.NOT_COMPANY)), None)
        self.assertEqual([c["state"] for c in not_one], ["fail"])
        with self.assertRaisesRegex(ValueError, "owner_threshold is for a company entry"):
            ctx.parse(ctx.get("passport-gbr")["text"].replace("---\n## ", "owner_threshold: 25\n---\n## ", 1).replace(
                "photo_tips:", "owner_threshold: 25\nphoto_tips:", 1), "passport-gbr")
        self.assertNotIn("Companies House", ctx.reader_block())                     # the ID reader is not given company entries
        self.assertIn("Companies House", kyb.reader_block())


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

    def setUp(self):
        for kind in ("scan", "business", "inbox"):
            for rec in StateStore.records(kind):
                StateStore.delete(kind, [rec["id"]])
        fcc.SCREEN_SETTINGS.clear()
        fcc.SCREEN_SETTINGS.update(id_screening.default_settings(), auto_verify=True, auto_qc_pct=0)
        self.c = fcc.app.test_client()
        self.c.post("/login", data={"analyst": "amara.iyer", "password": "1234"})

    def business(self, sample_id, **change):
        with mock.patch.object(id_scan, "model_ready", lambda: True), \
                mock.patch.object(kyb.benchmark, "call", lambda *a, **k: (printed(sample_id, **change), 1200, 400)):
            r = self.c.post("/kyb", data={"sample": sample_id})
        self.assertEqual(r.status_code, 302)
        return r.headers["Location"].rsplit("/", 1)[-1]

    def owner_id(self, kyb_id, n, sample, read):
        result = {"read": read, "model": {"model": "m", "label": "Model", "tokens_in": 1, "tokens_out": 1, "cost": 0.04, "seconds": 1.0},
                  "checks": id_scan.checks(read), "error": ""}
        with mock.patch.object(id_scan, "scan", lambda *a, **k: dict(result)), \
                mock.patch.object(id_screening, "decide", lambda *a, **k: {"status": "failed", "error": "none"}):
            r = self.c.post(f"/kyb/{kyb_id}/owners/{n}/id", data={"sample": sample}, follow_redirects=True)
        self.assertEqual(r.status_code, 200)
        return r.data.decode("utf-8")

    def test_a_business_is_approved_once_each_owners_id_is_clear(self):
        bid = self.business("kyb-northwind")
        b = fcc._business_or_none(bid)
        self.assertEqual((b["read"]["company_name"], b["read"]["context"]["entries"], b["model"]["tokens_in"]),
                         ("NORTHWIND TRADING LTD", ["company-gbr"], 1200))
        page = self.c.get(f"/kyb/{bid}").data.decode("utf-8")
        for needle in ('id="kyb-knew"', "UK company register extract (Companies House)", 'id="kyb-checks"', 'id="kyb-people"',
                       "Waiting on owners&#39; IDs", 'id="kyb-send-sample-0"', 'id="kyb-company-screening"', "who must be identified"):
            self.assertIn(needle, page)
        refused = self.c.post(f"/kyb/{bid}/decide", data={"outcome": "approve"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Not yet: not every owner&#39;s ID is checked and clear", refused)
        page = self.owner_id(bid, 0, "clean-passport", id_read("ELENA MARIE CASTELLANO", "1989-04-17", "X48213976"))
        self.assertIn("Elena Marie Castellano&#39;s ID is case SCAN-", page)
        b = fcc._business_or_none(bid)
        case = fcc._scan(b["owners"][0]["case"])
        self.assertEqual((case["status"], case["reference"], case["business"]["id"]), ("closed", bid, bid))   # auto-verified
        self.assertIn('id="scan-business"', self.c.get(f"/scan/{case['id']}").data.decode("utf-8"))
        self.owner_id(bid, 1, "driving-licence", id_read("DANIEL ROBERT ASHFORD", "1986-09-12", "D7315528", "Driving licence"))
        v = kyb.view(fcc._business_or_none(bid), {s["id"]: s for s in fcc._scans()})
        self.assertEqual((v["status"], v["can_approve"]), ("Ready for a decision", True))
        # the decision goes to the client's systems, with the owners' outcomes and the entry that decided who they were
        qc = fcc.app.test_client()
        qc.post("/login", data={"analyst": "leah.fernandez", "password": "1234"})
        qc.post("/screening/settings/webhook", data={"action": "receiver"})
        sent = []

        def through(url, body, secret, timeout=10):
            sent.append(json.loads(body))
            r = fcc.app.test_client().post("/api/v1/webhook-test", data=body, headers={outbound.HEADER: outbound.sign(body, secret)})
            return r.status_code, ""
        with mock.patch.object(outbound, "send", through):
            page = self.c.post(f"/kyb/{bid}/decide", data={"outcome": "approve"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Approved: the decision is kept on the business and sent to the client&#39;s systems.", page)
        [msg] = sent
        self.assertEqual((msg["event"], msg["business"]["outcome"], msg["business"]["company"]["number"]),
                         ("business.decided", "Approved", "15234567"))
        self.assertEqual([o["id_outcome"] for o in msg["business"]["owners"]], ["No match", "No match"])
        self.assertEqual(msg["business"]["decided_under"][0]["entry"], "company-gbr")
        self.assertEqual(fcc._business_or_none(bid)["deliveries"][0]["status"], "sent")
        self.assertIn('id="kyb-delivery"', self.c.get(f"/kyb/{bid}").data.decode("utf-8"))

    def test_an_id_that_names_someone_else_is_not_the_owners(self):
        bid = self.business("kyb-northwind")
        self.owner_id(bid, 0, "clean-passport", id_read("ELENA MARIE CASTELLANO", "1990-04-17", "X48213976"))   # another year
        v = kyb.view(fcc._business_or_none(bid), {s["id"]: s for s in fcc._scans()})
        self.assertEqual(v["people"][0]["id_state"], "warn")
        self.assertIn("not the Elena Marie Castellano born 1989-04 the register lists", v["people"][0]["id_detail"])
        self.assertFalse(v["can_approve"])

    def test_an_owner_on_the_watchlist_is_found_from_the_register(self):
        bid = self.business("kyb-harbourline")
        b = fcc._business_or_none(bid)
        self.assertIn("WC-409909", [h["uid"] for h in b["owners"][0]["hits"]])        # the sanctions sample's record
        self.assertEqual(kyb.view(b, {})["status"], "Waiting on owners' IDs")
        self.assertIn("WC-409909", self.c.get(f"/kyb/{bid}").data.decode("utf-8"))

    def test_a_dissolved_company_is_rejected_with_a_reason(self):
        bid = self.business("kyb-brightwater")
        v = kyb.view(fcc._business_or_none(bid), {})
        self.assertEqual(v["status"], "Needs a person")
        self.assertIn("a check failed", v["why_not"])
        page = self.c.post(f"/kyb/{bid}/decide", data={"outcome": "reject"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("Say why it is rejected", page)
        self.c.post(f"/kyb/{bid}/decide", data={"outcome": "reject", "note": "Dissolved in June 2024"})
        b = fcc._business_or_none(bid)
        self.assertEqual((b["status"], b["decision"]["outcome"], b["decision"]["note"]), ("closed", "Rejected", "Dissolved in June 2024"))
        self.assertEqual(b.get("deliveries"), None)                                   # no address on Settings: nothing sent

    def test_the_pages_and_the_menu(self):
        self.business("kyb-northwind")
        page = self.c.get("/kyb").data.decode("utf-8")
        for needle in ('id="kyb-samples"', 'id="kyb-sample-kyb-harbourline"', "NORTHWIND TRADING LTD", "0 of 2", ">Businesses<"):
            self.assertIn(needle, page)
        self.assertTrue(self.c.get("/kyb/samples/kyb-northwind.svg").data.startswith(b"<svg"))
        context = self.c.get("/context").data.decode("utf-8")
        for needle in ('id="ctx-kind-company"', "Its companies' documents (KYB)", "Identifying a business&#39;s owners"):
            self.assertIn(needle, context)
        self.assertEqual(self.c.get("/kyb/KYB-NOPE").status_code, 404)
        # the business is counted where the knowledge's use is: read under the UK company entry
        row = next(r for r in ctx.impact(fcc._scans(), fcc._businesses())["rows"] if r["id"] == "company-gbr")
        self.assertEqual((row["read"], row["flagged"]), (1, 0))
        self.assertIn('id="ctx-impact-company-gbr"', context)
        # How it works and Today vs our tool tell the whole story: the decision going out, and businesses
        overview = self.c.get("/overview").data.decode("utf-8")
        for needle in ('id="lp-step-out"', 'id="lp-kyb"', "off: an address on", "a field the AI read wrong"):
            self.assertIn(needle, overview)
        from fincrime import today_vs_tool
        rows = {r["key"]: r for r in today_vs_tool.rows(fcc.SCREEN_SETTINGS, "R", "D", "S", "v3", False, "")}
        self.assertTrue(rows["kyb"]["new"] and not rows["tell"]["new"])            # no address on Settings: ready, off
        self.assertIn("Ready, off", rows["tell"]["tool"])
        fcc.SCREEN_SETTINGS["webhook"] = {"on": True, "url": "https://accounts.client.example/hook", "secret": "s"}
        rows = {r["key"]: r for r in today_vs_tool.rows(fcc.SCREEN_SETTINGS, "R", "D", "S", "v3", False, "")}
        self.assertTrue(rows["tell"]["new"])
        self.assertIn("accounts.client.example", rows["tell"]["tool"])
        self.assertIn('id="tv-kyb"', self.c.get("/today-vs-tool").data.decode("utf-8"))
        with mock.patch.object(id_scan, "model_ready", lambda: False):
            r = self.c.post("/kyb", data={"sample": "kyb-northwind"}, follow_redirects=True).data.decode("utf-8")
        self.assertIn("No model is configured", r)


if __name__ == "__main__":
    unittest.main()
