"""How a watchlist hit is decided (fincrime/hit_rules): the AI's answer held
to the hit-decision rules entry, and the sanctioned and prohibited places
(fincrime/places)."""
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("FCC_STATE_DB", os.path.join(tempfile.mkdtemp(), "hit_rules_test.db"))

from fincrime import benchmark, context as ctx, hit_rules, id_screening, places  # noqa: E402
from fincrime.filebook import llm  # noqa: E402

ctx.load()
RULES = hit_rules.rules_of(ctx.get("hit-decision"))
WHO = {"name": "Omar Faruk Siddiqui", "dob": "1988-04-12", "sex": "M", "nationality": "United Kingdom",
       "issuing_country": "United Kingdom", "document_type": "Passport", "place_of_birth": "Leeds", "address": "",
       "father_or_spouse_name": "", "document_number": "", "surname": "", "given_names": "", "mrz1": ""}


def hit(name="SIDDIQUI, Omar", aka=(), dob="Not listed", category="Sanctions", places_="Pakistan", **kw):
    return dict({"uid": "WC-1", "name": name, "aka": list(aka), "dob_text": dob, "places": places_, "category": category,
                 "narrative": "", "score": 90, "strength": "Strong"}, **kw)


def answer(verdict, *factors, outcome="clear"):
    return {"name_verdict": verdict, "outcome": outcome, "request": "",
            "factors": [dict({"customer": "", "listed": "", "source": "", "conflicts": True}, **f) for f in factors]}


class EntryTests(unittest.TestCase):
    def test_the_entries_parse_and_are_given_to_the_decision(self):
        self.assertEqual(RULES["weak_needed"], 2)
        self.assertIn("name", RULES["strong_reasons"])
        self.assertIn("approved", RULES["sentences"])
        found = ctx.for_person(WHO)
        self.assertIn("hit-decision", [e["id"] for e in found])
        self.assertIn("sanctioned-places", [e["id"] for e in found])
        self.assertIn("Deciding a watchlist hit", ctx.decision_block(found))

    def test_a_reason_cannot_be_both_strong_and_weak(self):
        text = ctx.get("hit-decision")["text"].replace("weak_reasons: name_partial", "weak_reasons: name, name_partial")
        with self.assertRaises(ValueError):
            ctx.parse(text, "x")
        with self.assertRaises(ValueError):
            ctx.parse(text.replace("weak_reasons: name, name_partial", "weak_reasons: shoe_size"), "x")

    def test_the_father_key_is_for_a_names_entry(self):
        with self.assertRaises(ValueError):
            ctx.parse(ctx.get("closing-rules")["text"].replace("kind: rules", "kind: rules\nfather_in_name: yes"), "x")


class NameTests(unittest.TestCase):
    def test_an_extra_name_is_a_strong_reason(self):
        chk = hit_rules.check(WHO, hit(), answer("different"), RULES)
        self.assertEqual(chk["verdict"], "different")
        self.assertEqual([x["factor"] for x in chk["strong"]], ["name"])
        self.assertTrue(chk["met"])

    def test_every_word_in_the_listed_name_is_never_a_mismatch(self):
        for mine, listed in (("Salma Haddad", "HADDAD, Salma Bint"), ("Jamila Al Rashid", "RASHID, Jamila"),
                             ("Zhang Jianhua", "ZHANG, Jian Hua"), ("Mei Ling Li", "LI, Mei Ling"), ("Daniel Moreno", "MORENO, Daniel Ivan")):
            chk = hit_rules.check(dict(WHO, name=mine), hit(listed), answer("different"), RULES)
            self.assertEqual(chk["verdict"], "can't conclude", mine)
            self.assertTrue(chk["forced"], mine)
            self.assertFalse(chk["met"], mine)

    def test_a_shorter_name_asks_the_customer_for_the_full_name(self):
        chk = hit_rules.check(dict(WHO, name="Daniel Moreno"), hit("MORENO, Daniel Ivan"), answer("can't conclude"), RULES)
        self.assertTrue(chk["ask_full_name"])
        self.assertEqual(hit_rules.settle("escalate", "", chk, RULES)[0], "request_documents")
        same = hit_rules.check(dict(WHO, name="Ivan Moreno Daniel"), hit("MORENO, Daniel Ivan"), answer("can't conclude"), RULES)
        self.assertFalse(same["ask_full_name"])          # the same words: nothing to ask for

    def test_an_alias_holding_the_name_counts(self):
        chk = hit_rules.check(WHO, hit("KHAN, Imran", aka=["Omar Faruk Siddiqui"]), answer("different"), RULES)
        self.assertEqual(chk["verdict"], "can't conclude")

    def test_a_legal_form_is_not_a_name(self):
        who = dict(WHO, name="Birch Garden LLC")
        chk = hit_rules.check(who, hit("OOO Birch Garden"), answer("different"), RULES)
        self.assertEqual(chk["verdict"], "can't conclude")
        shorter = hit_rules.check(dict(WHO, name="Birch Ltd"), hit("Birch Garden Supplies LLC"), answer("different"), RULES, company=True)
        self.assertEqual(shorter["verdict"], "partial")
        self.assertEqual([x["factor"] for x in shorter["weak"]], ["name_partial"])

    def test_a_partial_name_needs_another_weak_reason(self):
        one = hit_rules.check(WHO, hit(), answer("partial"), RULES)
        self.assertFalse(one["met"])
        two = hit_rules.check(WHO, hit(), answer("partial", {"factor": "location", "customer": "Leeds, United Kingdom",
                                                              "listed": "Karachi, Pakistan"}), RULES)
        self.assertTrue(two["met"])
        self.assertEqual(len(two["weak"]), 2)

    def test_no_name_verdict_means_no_check(self):
        self.assertIsNone(hit_rules.check(WHO, hit(), {"outcome": "clear"}, RULES))
        self.assertIsNone(hit_rules.check(WHO, hit(), answer("different"), None))


class FactorTests(unittest.TestCase):
    def test_a_year_too_close_does_not_count(self):
        too_close = hit_rules.check(dict(WHO, dob="1987-03-01"), hit(dob="1989 (year only)"),
                                    answer("can't conclude", {"factor": "date_of_birth"}), RULES)
        self.assertFalse(too_close["met"])
        self.assertIn("too close", too_close["dropped"][0]["why"])
        far = hit_rules.check(dict(WHO, dob="1990-03-01"), hit(dob="1984–1986 (range)"), answer("can't conclude"), RULES)
        self.assertTrue(far["met"])                      # added by code: the AI need not say it
        self.assertEqual([x["factor"] for x in far["strong"]], ["date_of_birth"])
        same = hit_rules.check(dict(WHO, dob="1991-06-01"), hit(dob="1991 (year only)"), answer("can't conclude"), RULES)
        self.assertFalse(same["met"])

    def test_a_full_date_differs_unless_the_day_and_month_are_exchanged(self):
        self.assertEqual(hit_rules.dob_relation(WHO, hit(dob="1988-05-12"), 3)[0], "differs")
        self.assertEqual(hit_rules.dob_relation(WHO, hit(dob="1988-12-04"), 3)[0], "swapped")
        self.assertEqual(hit_rules.dob_relation(WHO, hit(dob="1988-04-12"), 3)[0], "same")

    def test_gender_is_compared_by_code_when_the_record_says(self):
        chk = hit_rules.check(WHO, hit(gender="Female"), answer("can't conclude"), RULES)
        self.assertEqual([x["factor"] for x in chk["strong"]], ["gender"])
        wrong = hit_rules.check(WHO, hit(gender="Male"), answer("can't conclude", {"factor": "gender", "listed": "female"}), RULES)
        self.assertFalse(wrong["met"])
        unsourced = hit_rules.check(WHO, hit(), answer("can't conclude", {"factor": "gender", "listed": "female"}), RULES)
        self.assertFalse(unsourced["met"])

    def test_a_death_needs_its_source_and_a_photo_is_a_persons(self):
        none = hit_rules.check(WHO, hit(), answer("can't conclude", {"factor": "deceased", "listed": "in 2019"}), RULES)
        self.assertFalse(none["met"])
        said = hit_rules.check(WHO, hit(), answer("can't conclude", {"factor": "deceased", "listed": "in 2019",
                                                                    "source": "the record's report of 2019"}), RULES)
        self.assertTrue(said["met"])
        photo = hit_rules.check(WHO, hit(), answer("can't conclude", {"factor": "photo", "listed": "x", "source": "a news photo"}), RULES)
        self.assertFalse(photo["met"])
        self.assertIn("only a person", photo["dropped"][0]["why"])

    def test_weak_reasons_must_clash_in_time(self):
        chk = hit_rules.check(WHO, hit(), answer("partial", {"factor": "occupation", "listed": "a surgeon (2016-2021)",
                                                             "customer": "a teacher (2001-2005)", "source": "the record",
                                                             "conflicts": False}), RULES)
        self.assertFalse(chk["met"])

    def test_risk_irrelevant_only_for_a_place_on_neither_list(self):
        ok = hit_rules.check(WHO, hit(places_="Minsk, Belarus"), answer("can't conclude", {"factor": "country_not_listed",
                                                                                         "listed": "Belarus"}), RULES)
        self.assertTrue(ok["met"])
        listed = hit_rules.check(WHO, hit(places_="Tehran, Iran"), answer("can't conclude", {"factor": "country_not_listed",
                                                                                           "listed": "Iran"}), RULES)
        self.assertFalse(listed["met"])
        pep = hit_rules.check(WHO, hit(category="PEP", places_="Minsk, Belarus"),
                              answer("can't conclude", {"factor": "country_not_listed", "listed": "Belarus"}), RULES)
        self.assertFalse(pep["met"])


class SettleTests(unittest.TestCase):
    def test_a_clear_without_the_reasons_is_escalated(self):
        chk = hit_rules.check(WHO, hit("SIDDIQUI, Omar Faruk"), answer("can't conclude"), RULES)
        outcome, _, why = hit_rules.settle("clear", "", chk, RULES)
        self.assertEqual(outcome, "escalate")
        self.assertIn("potential true match", why)

    def test_the_narrative_uses_the_entrys_sentences(self):
        chk = hit_rules.check(WHO, hit(), answer("different"), RULES)
        lines = hit_rules.narrative(chk, hit(), "clear", RULES)
        self.assertIn("Omar Faruk Siddiqui", lines[0])
        self.assertIn("low risk", lines[-1])
        up = hit_rules.narrative(hit_rules.check(WHO, hit("SIDDIQUI, Omar Faruk"), answer("can't conclude"), RULES),
                                 hit(), "escalate", RULES)
        self.assertIn("High risk", up[-1])           # a sanctions record

    def test_the_risk_is_the_entrys(self):
        self.assertEqual((RULES["hit_risk_cleared"], RULES["hit_risk_high"], RULES["hit_risk_other"]),
                         ("Low", ["true_match", "sanctions"], "Medium"))
        risk = hit_rules.hit_risk
        self.assertEqual(risk(hit(), "clear", RULES), "Low")
        self.assertEqual(risk(hit(), "escalate", RULES), "High")                          # a sanctions record
        self.assertEqual(risk(hit(category="PEP - Local government"), "escalate", RULES), "Medium")
        self.assertEqual(risk(hit(category="PEP - Local government"), "true_match", RULES), "High")
        text = ctx.get("hit-decision")["text"]
        pep_high = hit_rules.rules_of(ctx.parse(text.replace("hit_risk_high: true_match, sanctions",
                                                             "hit_risk_high: true_match, sanctions, pep"), "hit-decision"))
        self.assertEqual(risk(hit(category="PEP - Local government"), "escalate", pep_high), "High")
        unrated = hit_rules.rules_of(ctx.parse(text.replace("hit_risk_cleared: Low\n", "").replace("hit_risk_other: Medium\n", ""),
                                               "hit-decision"))
        self.assertEqual((risk(hit(), "clear", unrated), risk(hit(category="PEP"), "escalate", unrated)), ("", ""))
        for line, words in (("hit_risk_high: true_match, colour", "colour"), ("hit_risk_other: Severe", "hit_risk_other")):
            with self.assertRaises(ValueError) as e:
                ctx.parse(text.replace("hit_risk_high: true_match, sanctions" if "high" in line else "hit_risk_other: Medium", line),
                          "hit-decision")
            self.assertIn(words, str(e.exception))


class DecideTests(unittest.TestCase):
    def test_the_decision_is_held_to_the_rules(self):
        seen = {}

        def call(model, content, system, schema):
            seen.update(system=system, schema=schema)
            return ({"name_variance": "None – consistent across documents", "address_variance": "None – consistent across documents",
                     "dob_finding": "", "outcome": "clear", "confidence": 95, "reasons": ["x"], "request": "",
                     "name_verdict": "different", "factors": []}, 10, 10)
        settings = id_screening.default_settings()
        sop = {"version": "v4", "text": "## SOP\nDecide it."}
        with mock.patch.object(llm, "KEY", "x"), mock.patch.object(benchmark, "call", call):
            ai = id_screening.decide("SCAN-1", dict(WHO, name="Omar Siddiqui"), hit("SIDDIQUI, Omar Faruk"), sop, settings)
        self.assertIn("name_verdict", seen["schema"]["properties"])
        self.assertIn("Answer under the hit-decision rules", seen["system"])
        self.assertEqual(ai["outcome"], "escalate")       # the customer's name is inside the listed one
        self.assertEqual(ai["suggested"], "Possible match")
        self.assertTrue(ai["overruled"])
        self.assertEqual(ai["rule_check"]["verdict"], "can't conclude")
        self.assertTrue(ai["narrative"])


class PlaceTests(unittest.TestCase):
    def test_places_are_matched_by_code_name_and_region(self):
        got = places.lists()
        self.assertEqual(places.which("IRN", got), ("Iran", "sanctioned"))
        self.assertEqual(places.which("12 Lenina St, Donetsk, Ukraine", got)[1], "sanctioned")
        self.assertEqual(places.which("Zaporizhzhia", got)[1], "prohibited")
        self.assertIsNone(places.which("Kyiv, Ukraine", got))
        self.assertEqual(places.which("Russian Federation", got), ("Russia", "prohibited"))

    def test_a_customer_tied_to_a_listed_place_is_never_closed_by_the_console(self):
        case = {"id": "SCAN-P", "status": "open", "verdict": "Pass", "read": {"document_type": "Passport", "issuing_country": "Iran",
                "fields": {"full_name": "A B", "nationality": "Iranian"}}, "screening": {"hits": [], "at": "x"}}
        self.assertEqual([x["what"] for x in places.case_places(case)], ["The ID's country", "The nationality"])
        settings = dict(id_screening.default_settings(), auto_needs_idv=False)
        self.assertEqual(id_screening.auto_verify(case, settings), "")
        self.assertEqual(case["status"], "open")
        summary = id_screening.case_summary(case, settings)
        self.assertTrue(any("sanctioned or prohibited place" in r for r in summary["reasons"]))


if __name__ == "__main__":
    unittest.main()
