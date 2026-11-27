"""The last of the client's knowledge out of code and into context entries
(or, for the client's process, the QC lead's words): what customers are told
(fincrime/customer_words), which findings count as fraud, the words that make
a watchlist record a sanctions, PEP or adverse-media one, the shortest number
compared across applications, the company statuses that cannot be onboarded;
and the company reader's instructions on Settings and the Today column of
Today vs our tool. Day one says what the code said; each entry, changed,
changes the decision and is cited. No network, no model.

Run:  .venv\\Scripts\\python.exe -m unittest -v tests.test_knowledge_entries
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_DB = os.path.join(tempfile.mkdtemp(prefix="fcc-knowledge-"), "state.db")
os.environ.setdefault("FCC_STATE_DB", _DB)          # never the real databases
os.environ.setdefault("CONSOLE_CASES", "demo")
from fincrime.data.state_store import StateStore  # noqa: E402
if StateStore.path != os.environ["FCC_STATE_DB"]:
    StateStore.path = os.environ["FCC_STATE_DB"]
import app as fcc  # noqa: E402
from fincrime import (across, auto_reject, context as ctx, context_api, customer_words, decision_rules as dr,  # noqa: E402
                      id_screening, kyb, photo_request, today_vs_tool)
from fincrime.documents import id_scan  # noqa: E402


def a_read(country="India", **fields):
    f = {k: "" for k, _ in id_scan.FIELDS}
    f.update(full_name="ASHISH UPADHYAY", date_of_birth="1962-06-29", document_number="S3321051", date_of_expiry="2020-01-09")
    f.update(fields)
    return {"document_type": "Passport", "issuing_country": country, "readable": True, "problems": ["blurred", "glare"],
            "fields": f, "mrz": [], "uncertain": ["date_of_birth"], "note": ""}


def save(entry, text, n=2):
    return {"entry": entry, "text": text, "n": n, "seq": n, "by": "leah.fernandez", "at": "2026-11-27 12:00:00", "note": "test"}


VNM_WORDS = "\n".join(("---", "title: What Vietnamese customers are told", "kind: messages", "countries: VNM", "used_by: customers",
                       "---", "The wording for customers whose ID is Vietnamese (in the client's own words).", "",
                       "## A photo we could not use", "Xin chao. Your {document} photo is {problems}. Please: {tips}.", ""))


class MessageTests(unittest.TestCase):

    def tearDown(self):
        ctx.load()

    def test_day_one_says_what_the_code_said(self):
        case = {"id": "SCAN-1", "read": a_read()}
        tip = ctx.get("passport-ind")["photo_tips"].rstrip(".")
        found = {"kind": "photo", "problems": ["blurred", "glare"], "readable": True, "fields": ["date of birth"]}
        self.assertEqual(photo_request.message(case, found),
                         "Thank you for sending your passport. We could not use the photo: it is blurred and has glare on it, so we "
                         "could not read the date of birth for certain. Please send a new photo of the same passport: hold the phone "
                         "still and let it focus before you take the photo; turn the flash off and tilt the ID away from the light, "
                         f"so no shine covers the print. Photograph {tip}.")
        self.assertEqual(photo_request.message(case, dict(found, problems=[], readable=False, fields=[])),
                         "Thank you for sending your passport. We could not use the photo: we could not read it, as it is too poor "
                         "to read. Please send a new photo of the same passport: take it in good light, hold the phone still, and "
                         f"fit the whole ID in the photo. Photograph {tip}.")
        self.assertTrue(photo_request.message(case, {"kind": "not_id"}).startswith("Thank you for your upload. The file you sent is "
                                                                                    "not an identity document"))
        expired = [{"rule": "expired", "label": "", "detail": ""}]
        self.assertEqual(auto_reject.message(case, expired),
                         "Thank you for your application. We cannot accept the passport you sent: it expired on 2020-01-09. Please "
                         "apply again with an identity document that is in date and in your name.")
        self.assertEqual(auto_reject.message(case, [{"rule": "image_signs", "label": "", "detail": ""}]),
                         "Thank you for your application. We could not verify your identity with the passport you sent, so we cannot "
                         "go on with this application. If you think this is a mistake, please contact us.")
        req = photo_request.ask(case, found, "2026-11-27 12:00:00")
        self.assertEqual(req["words"]["entry"], "customer-messages")                            # which entry wrote it, cited

    def test_a_country_can_speak_its_own_words_and_a_missing_heading_keeps_the_default(self):
        ctx.load([save("customer-messages-vnm", VNM_WORDS, 1)])
        vn = {"id": "SCAN-2", "read": a_read("Vietnam")}
        found = {"kind": "photo", "problems": ["glare"], "readable": True, "fields": []}
        self.assertEqual(photo_request.message(vn, found), "Xin chao. Your passport photo is has glare on it. Please: turn the flash "
                                                           "off and tilt the ID away from the light, so no shine covers the print.")
        self.assertTrue(auto_reject.message(vn, [{"rule": "altered", "label": "", "detail": ""}]).startswith(
            "Thank you for your application. We could not verify"))                             # no heading of its own: the default
        self.assertTrue(photo_request.message({"read": a_read("India")}, found).startswith("Thank you for sending"))

    def test_wording_that_will_not_fill_in_says_why(self):
        good = ctx.get("customer-messages")["text"]
        for text, words in ((good.replace("Thank you for sending your {document}.", "Dear {customer_name},", 1), r"\{customer_name\} is not"),
                            (good.replace("- glare: has glare on it", "- smudge: smudged"), "smudge is not one of"),
                            (good.replace("it expired on {date_of_expiry}", "it expired at {min_age}"), r"expired cannot fill in \{min_age\}"),
                            (good.replace("used_by: customers", "used_by: listeners"), "used_by: one or more of")):
            with self.assertRaisesRegex(ValueError, words):
                ctx.parse(text, "x")
        self.assertIn("## A photo we could not use", ctx.template("messages"))
        ctx.parse(ctx.template("messages").replace("title: ", "title: New", 1).replace("countries: ", "countries: *", 1), "y")


class RuleTests(unittest.TestCase):

    def tearDown(self):
        ctx.load()

    def test_what_counts_as_fraud_is_the_fraud_entrys(self):
        case = {"id": "SCAN-3", "read": a_read()}
        keys, entry = auto_reject.fraud_rule(case)
        self.assertEqual((set(keys), entry["id"]), (set(auto_reject.FRAUD), "fraud-signs"))   # day one: the code's list
        text = ctx.get("fraud-signs")["text"].replace(
            "fraud_findings: mrz_digits, mrz_differs, context, ai_review, altered, image_signs, didit", "fraud_findings: mrz_differs")
        ctx.load([save("fraud-signs", text)])
        self.assertFalse(auto_reject.is_fraud(case, [{"rule": "image_signs"}]))              # now the customer is told why
        rejection = auto_reject.reject(dict(case, checks=[]), [{"rule": "mrz_differs", "label": "MRZ", "detail": ""}],
                                       {"auto_reject": True}, "2026-11-27 12:00:00")
        self.assertTrue(rejection["fraud"])
        self.assertEqual((rejection["fraud_entry"]["entry"], rejection["fraud_entry"]["n"], rejection["words"]["entry"]),
                         ("fraud-signs", 2, "customer-messages"))
        with self.assertRaisesRegex(ValueError, "astrology is not a finding"):
            ctx.parse(text.replace("fraud_findings: mrz_differs", "fraud_findings: astrology"), "x")

    def test_the_risk_entry_says_how_a_record_is_recognised(self):
        sip = {"id": "SCAN-4", "status": "open", "verdict": "Pass", "read": a_read("United Kingdom"),
               "screening": {"hits": [{"uid": "1", "category": "SIP - Special interest person", "resolution": None}]}}
        self.assertEqual(dr.risk(sip)["level"], "Medium")                                     # an open hit only
        text = ctx.get("risk-methodology")["text"].replace("sanctions_words: sanction", "sanctions_words: sanction, sip")
        ctx.load([save("risk-methodology", text)])
        r = dr.risk(sip)
        self.assertEqual((r["level"], r["because"][0][0], r["entry"]["n"]), ("High", "sanctions", 2))
        with self.assertRaisesRegex(ValueError, "pep_words is for a rules entry"):
            ctx.parse(ctx.get("names-indian")["text"].replace("used_by:", "pep_words: pep\nused_by:"), "x")

    def test_the_shortest_number_compared_is_the_entrys(self):
        read = a_read(document_number="AB12345")
        self.assertEqual(across.number_key(read)[2], "AB12345")
        text = ctx.get("across-applications")["text"].replace("min_number: 5", "min_number: 8")
        ctx.load([save("across-applications", text)])
        self.assertIsNone(across.number_key(read))
        with self.assertRaisesRegex(ValueError, "min_number is for a fraud entry"):
            ctx.parse(ctx.get("names-indian")["text"].replace("used_by:", "min_number: 6\nused_by:"), "x")
        with self.assertRaisesRegex(ValueError, "1 to 20 characters"):
            ctx.parse(text.replace("min_number: 8", "min_number: 40"), "x")
        stopped = text.replace("compares: number\n", "")                                    # stop comparing: the number line may stay
        ctx.load([save("across-applications", stopped, 3)])
        self.assertEqual(across.rule(), (None, []))

    def test_the_company_statuses_that_cannot_be_onboarded_are_the_entrys(self):
        def status_row(status, country="United Kingdom"):
            read = {"document_type": "Company register extract", "company_name": "Harbourline Ltd", "company_number": "09876543",
                    "country": country, "company_status": status, "incorporated": "2015-03-02", "readable": True, "problems": []}
            return next(c for c in kyb.checks(read, kyb.entry_for(read)) if c["label"] == "Company status")
        row = status_row("Dissolved on 14 June 2024")
        self.assertEqual(row["state"], "fail")
        self.assertIn("(Any country's company register extract (context", row["detail"])     # the every-country entry's words
        self.assertEqual(status_row("Dormant")["state"], "warn")
        irl = "\n".join(("---", "title: Irish company printout", "kind: company", "countries: IRL", "used_by: checks",
                         "bad_status: dormant, strike off listed", "---", "The CRO's printout: the statuses it prints that cannot be onboarded.", ""))
        ctx.load([save("company-irl", irl, 1)])
        self.assertEqual(status_row("Dormant", "Ireland")["state"], "fail")
        self.assertEqual(status_row("Dormant")["state"], "warn")                              # the UK keeps the general words
        r = context_api.resolve({"kind": "company", "company_name": "X Ltd", "company_number": "123456", "country": "Ireland"}, {})
        self.assertEqual((r["bad_status"]["words"], r["bad_status"]["entry"]["entry"]), (["dormant", "strike off listed"], "company-irl"))

    def test_the_api_and_the_ontology_show_them(self):
        r = context_api.resolve({"document_type": "Passport", "issuing_country": "India"}, id_screening.default_settings())
        self.assertEqual((r["customer_messages"]["entry"]["entry"], r["customer_messages"]["fraud_entry"]["entry"]),
                         ("customer-messages", "fraud-signs"))
        self.assertEqual(r["compared_across_applications"]["min_number"], 5)
        self.assertIn("photo", context_api.entry("customer-messages")["rules"]["messages"]["texts"])
        kinds = {k["kind"]: k["feeds"] for k in ctx.ontology()["kinds"]}
        self.assertEqual(kinds["messages"], ["reject", "photo"])
        self.assertIn("reject", kinds["fraud"])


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

    def client(self, who):
        c = fcc.app.test_client()
        c.post("/login", data={"analyst": who, "password": "1234"})
        return c

    def test_the_company_reader_is_told_the_settings_instructions(self):
        seen = {}

        def call(model, content, system, schema):
            seen["system"] = system
            return {"document_type": kyb.NOT_COMPANY, "officers": [], "owners": []}, 1, 1
        model = {"id": "m", "label": "M", "price": (0, 0)}
        with mock.patch.object(kyb.benchmark, "call", call):
            kyb.read(b"jpeg", model)
            self.assertTrue(seen["system"].startswith(kyb.SYSTEM))
            kyb.read(b"jpeg", model, "Read the company document and transcribe what it prints, field by field. " * 2)
            self.assertTrue(seen["system"].startswith("Read the company document"))
        page = self.client("leah.fernandez").get("/screening/settings").data.decode("utf-8")
        self.assertIn('id="settings-kyb-reader"', page)

    def test_the_qc_lead_corrects_the_today_column(self):
        fcc.SCREEN_SETTINGS.update(today={}, today_by=None)
        self.addCleanup(fcc.SCREEN_SETTINGS.update, today={}, today_by=None)
        analyst = self.client("amara.iyer")
        page = analyst.get("/today-vs-tool").data.decode("utf-8")
        self.assertNotIn('id="tv-edit"', page)
        analyst.post("/today-vs-tool", data={"today_receive": "Hacked."})
        self.assertEqual(fcc.SCREEN_SETTINGS["today"], {})                                  # only the QC lead
        qc = self.client("leah.fernandez")
        self.assertIn('id="tv-edit"', qc.get("/today-vs-tool").data.decode("utf-8"))
        form = {f"today_{k}": v for k, v in today_vs_tool.TODAY.items()}
        form["today_read"] = "  Our vendor's OCR reads the text;   a person keys in what it misses. "
        r = qc.post("/today-vs-tool", data=form, follow_redirects=True)
        page = r.data.decode("utf-8")
        self.assertIn("The Today column saved: 1 step changed.", page)
        self.assertEqual(fcc.SCREEN_SETTINGS["today"], {"read": "Our vendor's OCR reads the text; a person keys in what it misses."})
        self.assertIn('class="tag tv-edited"', page)
        self.assertIn("as the QC lead corrected it", page)
        qc.post("/today-vs-tool", data=dict(form, today_read=""))                          # emptied: back to the meeting's words
        self.assertEqual((fcc.SCREEN_SETTINGS["today"], fcc.SCREEN_SETTINGS["today_by"]), ({}, None))


if __name__ == "__main__":
    unittest.main()
