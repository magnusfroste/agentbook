"""A book made with BAS 2024 when AgentBook goes over to BAS 2026: nothing booked moves or changes meaning."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))

import k2  # noqa: E402
import ledger  # noqa: E402
import plans  # noqa: E402
import sie  # noqa: E402
import tools  # noqa: E402
import vat_se  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}
OLD = ledger._load("bas2024_accounts.json")
NAMES = {r[0]: r[1] for r in OLD}


def new_book(slug="b"):
    return ledger.Book(slug, path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))


def book_of_2024():
    """As 0.26 made it: the chart, the four templates that have moved since, and no word of a chart version."""
    b = new_book()
    with b.tx() as db:
        db.execute("DELETE FROM tax_boxes")
        db.execute("DELETE FROM accounts")
        db.executemany("INSERT INTO accounts(code, name, type, category, normal_balance, active, origin) VALUES (?,?,?,?,?,?, 'bas')", OLD)
        db.executemany("INSERT INTO tax_boxes(box, account_code) VALUES (?,?)", [(x["code"], a) for x in vat_se.BOXES for a in x.get("accounts", ()) if a in NAMES])
        for f in ledger._load("template_fixes_v7.json"):
            rid, raw = db.execute("SELECT id, lines FROM templates WHERE name=?", (f["old_name"],)).fetchone()
            lines = [ln | {"account_code": c, "account_name": NAMES[c]} for ln, c in zip(json.loads(raw), f["old_accounts"])]
            db.execute("UPDATE templates SET lines=? WHERE id=?", (json.dumps(lines, ensure_ascii=False), rid))
        db.execute("DELETE FROM templates WHERE name LIKE '%handelsvaror%'")
        db.execute("DELETE FROM settings WHERE key='chart'")
        db.execute("UPDATE settings SET value='6' WHERE key='templates_version'")
        db.execute("UPDATE settings SET value='4' WHERE key='box_map'")
    return b


def buy(b, account, amount=100000, day="2026-03-10"):
    b.create_entry("a", "Köp på " + account, day, [{"account_code": account, "debit_cents": amount}, {"account_code": "1930", "credit_cents": amount}])


def codes(b, template):
    return [ln["account_code"] for ln in json.loads(b.q1("SELECT lines FROM templates WHERE name=?", (template,))[0])]


def first(b, text):
    return T["manage_chart_of_accounts"](b, {"action": "list", "search": text}, "a")["accounts"][0]


class Migration(unittest.TestCase):
    def test_a_book_that_uses_none_of_the_old_becomes_as_a_new_one(self):
        b = book_of_2024()
        buy(b, "5410")
        b.migrate()
        chart = lambda x: [tuple(r) for r in x.q("SELECT code, name, type, category, origin FROM accounts ORDER BY code")]
        self.assertEqual(chart(b), chart(new_book("n")))
        shape = lambda x: {r[0]: json.loads(r[1]) for r in x.q("SELECT name, lines FROM templates")}
        self.assertEqual(shape(b), shape(new_book("n")))
        self.assertEqual(vat_se.box_map(b), vat_se.box_map(new_book("n")))
        self.assertEqual((b.pack()["accounts_added"], b.pack()["accounts_kept"]), (0, 0))
        n = b.q1("SELECT COUNT(*) FROM history")[0]
        b.migrate()  # once only
        self.assertEqual(b.q1("SELECT COUNT(*) FROM history")[0], n)

    def test_what_is_in_use_keeps_its_name_and_its_row(self):
        b = book_of_2024()
        for acc in ("4010", "1240", "1250", "1580", "3041", "5410"):
            buy(b, acc)
        before = k2.year(b, 2026)["income_accounts"], b.q("SELECT account_code, debit_cents, credit_cents FROM lines ORDER BY id")
        b.migrate()
        self.assertLessEqual({"4010", "1240", "1249", "7834", "1250", "1259", "7835", "1580", "3041"}, b.kept())  # a vehicle with its depreciation
        self.assertFalse({"4000", "1230", "1239", "3010", "5410"} & b.kept())
        for acc in b.kept():
            self.assertEqual(b.account(acc)["name"], NAMES[acc])
        rows = k2.year(b, 2026)
        self.assertEqual((rows["income_accounts"], b.q("SELECT account_code, debit_cents, credit_cents FROM lines ORDER BY id")), before)
        self.assertEqual((rows["assets"]["equipment"], rows["assets"].get("machines"), rows["income"]["materials"], rows["income"].get("goods_cost")), (2000, None, -1000, None))
        self.assertEqual((b.account("4310")["name"], b.account("1224")["name"]), ("Inköp av råvaror och material i Sverige", "Datorer (ej för produktion)"))
        self.assertEqual(b.account("1230")["name"][:12], ledger.FREE_ACCOUNT)
        # the templates and the words stay on what the book uses
        self.assertEqual((codes(b, "Avskrivning fordon"), codes(b, "Kortbetalning försäljning 25% moms")[0], codes(b, "Underkonsult")[0]), (["7834", "1249"], "1580", "4610"))
        self.assertEqual(codes(b, "Leverantörsfaktura med 25% moms")[0], "4000")  # not 4010: that is material here
        self.assertEqual([first(b, w)["code"] for w in ("virke", "handelsvaror", "firmabil", "kortfordran")], ["4010", "4000", "1240", "1580"])
        self.assertIn("1250 (computers)", first(b, "laptop")["note"])

    def test_the_words_and_templates_of_a_new_book(self):
        b = new_book()
        self.assertEqual([first(b, w)["code"] for w in ("virke", "handelsvaror", "firmabil", "kortfordran")], ["4310", "4010", "1226", "1686"])
        self.assertIn("1224 (computers)", first(b, "laptop")["note"])
        self.assertEqual(codes(b, "Leverantörsfaktura med 25% moms")[0], "4010")

    def test_a_name_or_a_template_of_ones_own_keeps_the_account(self):
        b = book_of_2024()
        b.update_account("1242", "person", name="Lastbilen ABC123")
        with b.tx() as db:
            db.execute("INSERT INTO templates(name, description, category, keywords, lines, origin, created_at) VALUES ('Egen', '', 'general', '[]', ?, 'custom', '')",
                       (json.dumps([{"account_code": "4500", "account_name": "x", "debit_pct": 100, "credit_pct": 0}, {"account_code": "3041", "account_name": "", "debit_pct": 0, "credit_pct": 100}]),))
        b.add_account("4065", "Frakt in", "expense", "", None, "a")  # taken before BAS had it
        b.migrate()
        self.assertEqual(b.account("1242")["name"], "Lastbilen ABC123")
        self.assertLessEqual({"1240", "1242", "1249", "4500", "3041"}, b.kept())
        self.assertEqual((b.account("4065")["name"], b.account("4065")["origin"]), ("Frakt in", "custom"))
        self.assertNotIn("4065", vat_se.box_map(b)["23"])
        self.assertIn("4066", vat_se.box_map(b)["23"])

    def test_every_column_that_points_at_an_account_is_looked_at(self):
        b = new_book()
        for (table,) in b.q("SELECT name FROM sqlite_master WHERE type='table'"):
            for r in b.q(f"PRAGMA table_info({table})"):
                if r[1].endswith("account") or r[1] == "account_code":
                    self.assertIn((table, r[1]), ledger.ACCOUNT_COLUMNS)


class Depreciation(unittest.TestCase):
    def plan(self, b, asset):
        buy(b, asset, 6000000, "2026-01-10")
        p = T["manage_accrual_plan"](b, {"action": "create", "kind": "depreciation", "asset_account": asset, "name": "Avskrivning " + asset, "total_cents": 6000000, "months": 60,
                                         "start_month": "2026-01"}, "a")
        return p["result_account"], p["balance_account"]

    def test_the_asset_wears_out_on_the_accounts_of_its_chart(self):
        b = new_book()
        self.assertEqual([self.plan(b, a) for a in ("1226", "1224", "1216")], [("7832", "1229"), ("7832", "1229"), ("7831", "1219")])
        self.assertEqual(self.plan(b, "1240"), ("7831", "1219"))  # a free number among the machines
        b = book_of_2024()
        buy(b, "1240", 100)
        b.migrate()
        self.assertEqual([self.plan(b, a) for a in ("1240", "1226")], [("7834", "1249"), ("7832", "1229")])


class Sie(unittest.TestCase):
    def test_a_file_on_bas_2024_keeps_its_meaning(self):
        b = new_book()
        konto = "".join(f'#KONTO {c} "{n}"\r\n' for c, n in NAMES.items())  # the whole chart, as FlowWink writes it
        raw = ('#FLAGGA 0\r\n#FORMAT PC8\r\n#SIETYP 4\r\n#FNAMN "Test AB"\r\n#RAR 0 20260101 20261231\r\n' + konto
               + '#VER A 1 20260105 "Bil"\r\n{\r\n#TRANS 1240 {} 100000.00\r\n#TRANS 1930 {} -100000.00\r\n}\r\n'
               + '#VER A 2 20260131 "Avskrivning"\r\n{\r\n#TRANS 7834 {} 1000.00\r\n#TRANS 1249 {} -1000.00\r\n}\r\n'
               + '#VER A 3 20260201 "Virke"\r\n{\r\n#TRANS 4010 {} 500.00\r\n#TRANS 1930 {} -500.00\r\n}\r\n').encode("cp437", "replace")
        plan = sie.import_file(b, raw, None, "a", dry_run=False)
        self.assertEqual(plan["imported"]["accounts"], 2)  # 7834 and 1249, not the hundred others BAS has dropped
        self.assertEqual(set(plan["accounts"]["kept_from_bas_2024"]), {"1240", "4010"})
        self.assertEqual(b.kept(), {"1240", "1249", "7834", "4010"})
        rows = k2.year(b, 2026)
        self.assertEqual((rows["assets"]["equipment"], rows["income"]["materials"]), (99000, -500))
        self.assertEqual(plans.wear(b, "124"), "1249")
        self.assertEqual(first(b, "virke")["code"], "4010")


class Rows(unittest.TestCase):
    def test_goods_and_materials_are_told_apart_by_the_chart(self):
        b = new_book()
        for acc, n in (("4010", 100), ("4075", 200), ("4090", 400), ("4310", 800), ("4515", 1600), ("4610", 3200)):
            buy(b, acc, n * 100)
        i = k2.year(b, 2026)["income"]
        self.assertEqual((i["goods_cost"], i["materials"]), (-700, -5600))
        self.assertEqual(k2.year(b, 2026, "handelsvaror")["income"]["goods_cost"], -6300)

    def test_goods_from_the_eu_for_resale_reach_their_box_once(self):
        b = new_book()
        T["manage_expense_person"](b, {"action": "create", "name": "Anna"}, "a")
        x = T["manage_expenses"](b, {"action": "create", "person": "Anna", "purpose": "Leksaker", "merchant": "Spiel GmbH", "spent_on": "2026-03-05", "total_cents": 100000,
                                     "reverse_charge": "eu_goods", "account_code": "4075"}, "a")
        self.assertEqual(x["account_code"], "4075")
        with self.assertRaises(ledger.Refused):
            T["manage_expenses"](b, {"action": "create", "person": "Anna", "purpose": "Leksaker 2", "total_cents": 100, "reverse_charge": "eu_goods", "vat_rate": 12, "account_code": "4075"}, "a")
        import expenses
        self.assertIsNone(expenses.rc_box_account(x | {"reverse_charge": "eu_goods", "vat_rate": 25}))
        b.create_entry("a", "Varor", "2026-03-10", [{"account_code": "4076", "debit_cents": 10000}, {"account_code": "2645", "debit_cents": 1200},
                                                    {"account_code": "2624", "credit_cents": 1200}, {"account_code": "2440", "credit_cents": 10000}])
        r = vat_se.vat_return(b, "2026-03-01", "2026-03-31")
        self.assertEqual({x["code"]: x["amount_cents"] for x in r["boxes"]}["20"], 10000)
        self.assertNotIn("REVERSE_CHARGE_BASE_MISMATCH", [w["code"] for w in r["coverage"]["warnings"]])


if __name__ == "__main__":
    unittest.main()
