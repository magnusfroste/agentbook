"""An account is found with the word people use for what they bought, not only with its name in the chart."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import ledger  # noqa: E402
import tools  # noqa: E402
import words  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}

FIRST = {
    "usb-hubb": "5410", "USB hub": "5410", "skärmar": "5410", "datorskärm": "5410", "kontorsstolar": "5410", "Ny laptop till teamet": "5410",
    "domän": "6540", "domännamnet": "6540", "webbdomän": "6540", "hosting": "6540", "programvara": "5420", "licenser": "5420",
    "papper": "6110", "Köpte in bläck till skrivaren": "6110", "frimärken": "6250", "kartonger för leveranserna": "5440", "arbetsskor": "5480",
    "parkering": "5619", "tågbiljett": "5810", "train ticket": "5810", "taxi": "5890", "hotell": "5831", "hyra bil": "5820", "bensin": "5611", "däck": "5613",
    "hyra": "5010", "hyra av maskiner": "5220", "städning": "5060", "lampor till hallen": "5410", "bredband": "6230", "mobilabonnemang": "6212",
    "lunch med kund": "6072", "kaffe till gästerna": "6071", "kaffe": "7690", "present till kund": "5960", "present till anställd": "7690", "julbord": "7632",
    "kurs": "7610", "facklitteratur": "6970", "visitkort": "5930", "annons": "5910", "bokföring": "6530", "revisor": "6420", "advokat": "6580",
    "bankavgift": "6570", "försäkring": "6310", "parkeringsböter": "6992", "virke": "4310", "varor till rea": "4010", "tillsynsavgifter": "6950",
}


class Words(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = ledger.Book("words", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        cls.addClassCleanup(cls.b.db.close)

    def find(self, q, **kw):
        return T["manage_chart_of_accounts"](self.b, {"action": "list", "search": q} | kw, "a")

    def test_the_right_account_comes_first(self):
        wrong = {q: (r["accounts"][0]["code"] if r["accounts"] else None, code) for q, code in FIRST.items()
                 if (r := self.find(q))["accounts"][:1] == [] or r["accounts"][0]["code"] != code}
        self.assertEqual(wrong, {})

    def test_short_words_do_not_match_inside_others(self):
        for q in ("ägg", "ris", "ost"):
            self.assertEqual([a["code"] for a in self.find(q)["accounts"]], ["4310"])

    def test_an_account_not_in_use_yet_is_found_and_says_what_decides(self):
        a = self.find("arbetskläder")["accounts"][0]
        self.assertEqual((a["code"], a["active"], a["matched"]), ("5480", 0, ["arbetskläder"]))
        self.assertIn("29 600", self.find("dator")["accounts"][0]["note"])
        self.assertIn("1224", [x["code"] for x in self.find("dator")["accounts"]])

    def test_names_numbers_and_types_work_as_before(self):
        self.assertEqual(self.find("Kundfordringar")["accounts"][0]["code"], "1510")
        self.assertEqual(self.find("Lokalhyra")["accounts"][0]["code"], "5010")
        self.assertTrue(all(a["code"].startswith("65") for a in self.find("65")["accounts"]))
        self.assertEqual(self.find("5310")["accounts"][0]["name"], "El för drift (ej råvaror och förnödenheter)")  # known, not in use
        self.assertTrue(all(a["type"] == "asset" for a in self.find("dator", account_type="asset")["accounts"]))
        self.assertTrue(self.find("fordr")["accounts"])
        r = self.find("qqqq")
        self.assertEqual(r["total"], 0)
        self.assertIn("another word", r["note"])
        self.assertLessEqual(len(self.find("avskrivningar")["accounts"]), 10)

    def test_an_account_the_company_named_itself_is_found(self):
        self.b.add_account("5418", "Drönare", "expense", None, None, "a")
        self.assertEqual(self.find("drönare")["accounts"][0]["code"], "5418")

    def test_an_expense_without_account_gets_suggestions(self):
        T["manage_expense_person"](self.b, {"action": "create", "name": "Anna"}, "a")
        with self.assertRaises(Refused) as e:
            T["manage_expenses"](self.b, {"action": "create", "person": "Anna", "purpose": "USB-hubb", "merchant": "Butiken", "total_cents": 29900}, "a")
        self.assertIn("5410 Förbrukningsinventarier", e.exception.message)

    def test_an_expense_on_an_account_that_does_not_fit_is_told_the_usual_one(self):
        b = ledger.Book("hint", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.addCleanup(b.db.close)
        T["manage_expense_person"](b, {"action": "create", "name": "Anna"}, "a")
        b.add_account("6199", "Vårt eget tryck", "expense", None, None, "a")

        def x(purpose, code, n=[1000], **kw):
            n[0] += 1
            return T["manage_expenses"](b, {"action": "create", "person": "Anna", "purpose": purpose, "account_code": code, "total_cents": n[0]} | kw, "a")
        r = x("Visitkort", "6100")
        self.assertIn("5930", r["account_hint"])
        self.assertNotIn("account_hint", T["manage_expenses"](b, {"action": "update", "expense_id": r["id"], "account_code": "5930"}, "a"))
        for purpose, code in (("Visitkort", "6199"), ("Kaffe", "6071"), ("Lunch med kund", "6071"), ("Något särskilt", "6100"), ("Skärm", "5411")):
            self.assertNotIn("account_hint", x(purpose, code), (purpose, code))
        many = T["manage_expenses"](b, {"action": "create", "person": "Anna", "items": [{"purpose": "Parkering", "account_code": "6990", "total_cents": 77}]}, "a")
        self.assertIn("5619", many["expenses"][0]["account_hint"])

    def test_a_heading_comes_after_the_accounts_under_it(self):
        a = self.find("trycksaker", limit=20)["accounts"]
        codes = [r["code"] for r in a]
        self.assertEqual(codes[0], "5930")
        self.assertNotIn("6100", codes[:2])

    def test_a_template_is_found_by_its_account_when_no_template_has_the_word(self):
        t = T["manage_accounting_template"](self.b, {"action": "list", "search": "usb-hubb"}, "a")["templates"]
        self.assertTrue(t and all("5410" in [ln["account_code"] for ln in x["lines"]] for x in t))
        self.assertEqual(T["manage_accounting_template"](self.b, {"action": "list", "search": "qqqq"}, "a")["templates"], [])

    def test_the_list_is_sound(self):
        chart = {r[0]: r for r in json.load(open(os.path.join(HERE, "data", "bas2026_accounts.json"), encoding="utf-8"))}
        for code, r in words.LIST.items():
            self.assertIn(code, chart)
            self.assertFalse(set(r["words"]) & set(r["also"]), code)
        first = [w for r in words.LIST.values() for w in r["words"]]
        self.assertEqual(sorted({w for w in first if first.count(w) > 1}), [], "a word has one account it means first")


if __name__ == "__main__":
    unittest.main()
