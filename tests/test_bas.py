"""The chart and the templates against BAS 2024 (the official workbook, as FlowWink keeps it), and the VAT
return against what the templates book. The templates were once written against a chart whose names were
later corrected, so a template's purpose and its account drifted apart: this keeps them together."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))

import ledger  # noqa: E402
import vat_se  # noqa: E402

OFFICIAL = json.load(open(os.path.join(HERE, "data", "bas2024_official.json")))
BAS = OFFICIAL["accounts"]
TEMPLATES = json.load(open(os.path.join(HERE, "data", "bas2024_templates.json")))
CHART = {r[0]: r for r in json.load(open(os.path.join(HERE, "data", "bas2024_accounts.json")))}
BOXED = {a: b["code"] for b in vat_se.BOXES for a in b.get("accounts", ())}

# What a template's name promises, and the accounts that keep the promise (BAS group prefixes).
PURPOSE = [
    ("Avskrivning", lambda codes: any(c.startswith("78") for c in codes)),
    ("Arbetsgivaravgifter (avsättning)", lambda codes: any(c.startswith("75") for c in codes)),
    ("Löneutbetalning", lambda codes: any(c.startswith("75") for c in codes) and any(c.startswith("72") or c.startswith("70") for c in codes)),
    ("Styrelsearvode", lambda codes: "7240" in codes and any(c.startswith("75") for c in codes)),
    ("Semesterlöneskuld", lambda codes: "2920" in codes and "7290" in codes),
    ("Tjänstepension", lambda codes: any(c.startswith("74") for c in codes)),
    ("Utbildning", lambda codes: "7610" in codes),
    ("Personalfest", lambda codes: any(c.startswith("763") for c in codes)),
    ("Porto", lambda codes: "6250" in codes or "5710" in codes),
    ("banklån", lambda codes: "2350" in codes or "2840" in codes),
    ("Nyemission", lambda codes: "2081" in codes),
    ("Koncernbidrag", lambda codes: any(c.startswith("883") for c in codes)),
    ("Överavskrivningar", lambda codes: any(c.startswith("885") for c in codes)),
]
# Sales with no VAT line that are not sales a VAT box reads.
NO_VAT_EXEMPT = ("Hyresintäkt", "Dröjsmålsränta", "Erhållet bidrag", "Valutakurs", "Ränteintäkt", "Inbetalning", "Öresutjämning",
                 "Ägarinsättning", "Lån från ägare", "Egen insättning", "Nyemission", "Aktieägartillskott", "Nytt banklån", "Upplupna intäkter")


class Bas(unittest.TestCase):
    def test_the_official_chart_carries_its_provenance(self):
        self.assertIn("bas.se", OFFICIAL["_source"])
        self.assertRegex(OFFICIAL["_sha256"], r"^[0-9a-f]{64}$")

    def test_every_template_account_is_in_bas_and_named_as_bas_names_it(self):
        for t in TEMPLATES:
            for ln in t["lines"]:
                c = ln["account_code"]
                self.assertIn(c, BAS, f"{t['name']}: {c} is not a BAS 2024 account")
                self.assertEqual(ln["account_name"], CHART[c][1], f"{t['name']}: {c}")

    def test_every_template_balances(self):
        for t in TEMPLATES:
            d = sum(ln["debit_pct"] for ln in t["lines"])
            k = sum(ln["credit_pct"] for ln in t["lines"])
            self.assertAlmostEqual(d, k, 6, t["name"])

    def test_a_template_books_on_the_account_its_name_promises(self):
        for t in TEMPLATES:
            codes = [ln["account_code"] for ln in t["lines"]]
            for word, ok in PURPOSE:
                if (t["name"].startswith(word) if word == "Avskrivning" else word.lower() in t["name"].lower()):
                    self.assertTrue(ok(codes), f"{t['name']} books on {codes}")
            for ln in t["lines"]:
                cat = CHART[ln["account_code"]][3]
                if ln["account_code"].startswith("75"):
                    self.assertNotEqual(cat, "Avskrivningar", ln["account_code"])

    def test_vat_on_purchases_has_its_base_in_a_box(self):
        for t in TEMPLATES:
            codes = [ln["account_code"] for ln in t["lines"]]
            if {"2614", "2624", "2634"} & set(codes):
                self.assertTrue(any(BOXED.get(c) in ("20", "21", "22", "23", "24") for c in codes),
                                f"{t['name']}: reverse-charge VAT with no base in box 20–24 ({codes})")
            if {"2615", "2625", "2635"} & set(codes) and len(codes) > 2:
                self.assertTrue(any(BOXED.get(c) == "50" for c in codes), f"{t['name']}: import VAT with no base in box 50")

    def test_sales_without_vat_are_in_a_box(self):
        for t in TEMPLATES:
            codes = [ln["account_code"] for ln in t["lines"]]
            sales = [ln["account_code"] for ln in t["lines"] if ln["credit_pct"] and "3000" <= ln["account_code"] < "3800"]
            if sales and not any(c.startswith("26") for c in codes) and not t["name"].startswith(NO_VAT_EXEMPT):
                self.assertTrue(all(c in BOXED for c in sales), f"{t['name']}: sale without VAT on {sales}, in no box")


class VatReturn(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("vat", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))

    def tpl(self, name):
        return [t for t in self.b.templates(search=None, limit=500) if t["name"] == name][0]["id"]

    def book(self, name, net, d="2026-03-10"):
        return self.b.create_entry("hermes", name, d, template_id=self.tpl(name), amount_cents=net)

    def boxes(self):
        r = vat_se.vat_return(self.b, "2026-03-01", "2026-03-31")
        return {x["code"]: x["amount_cents"] for x in r["boxes"]}, r

    def test_the_templates_fill_the_boxes_skatteverket_asks_for(self):
        self.book("Molntjänst/SaaS från EU-land (omvänd moms)", 10000)
        self.book("Molntjänst/SaaS utanför EU (omvänd moms)", 20000)
        self.book("Försäljning tjänster till EU-företag (omvänd moms)", 30000)
        self.book("Import varor utanför EU (importmoms)", 40000)
        self.book("Inköp tjänster i Sverige (omvänd moms, bygg)", 50000)
        b, r = self.boxes()
        self.assertEqual((b["21"], b["22"], b["24"], b["30"]), (10000, 20000, 50000, 20000))
        self.assertEqual((b["39"], b["50"], b["60"]), (30000, 40000, 10000))
        self.assertEqual(b["48"], 30000)
        self.assertEqual(b["49"], 0)
        self.assertTrue(r["coverage"]["complete"], r["coverage"])

    def test_vat_without_its_base_is_a_warning_not_complete(self):
        self.b.create_entry("hermes", "SaaS på kostnadskonto", "2026-03-10", [
            {"account_code": "5420", "debit_cents": 10000}, {"account_code": "2645", "debit_cents": 2500},
            {"account_code": "2614", "credit_cents": 2500}, {"account_code": "2440", "credit_cents": 10000}])
        self.b.create_entry("hermes", "Tjänst till EU på fel konto", "2026-03-11", [
            {"account_code": "1510", "debit_cents": 20000}, {"account_code": "3310", "credit_cents": 20000}])
        _, r = self.boxes()
        codes = [w["code"] for w in r["coverage"]["warnings"]]
        self.assertEqual(codes, ["REVERSE_CHARGE_WITHOUT_BASE", "SALES_WITHOUT_VAT_UNBOXED"])
        self.assertFalse(r["coverage"]["complete"])
        self.assertNotIn("Every VAT account", r["coverage"]["note"])


class Migration(unittest.TestCase):
    def test_an_old_book_gets_the_corrected_templates_and_boxes_but_keeps_its_own_changes(self):
        b = ledger.Book("old", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        fixes = {f["old_name"]: f for f in ledger._load("template_fixes_v2.json")}
        with b.tx() as db:  # make it look like a book from before: two templates as they were, one changed by hand
            for old_name, new_name, codes in (("Avskrivning inventarier", "Avskrivning inventarier", ["7510", "1229"]),
                                              ("Styrelsearvode", "Styrelsearvode", ["7082", "7210", "2920", "2731"]),
                                              ("Porto & frakt", "Porto & frakt", ["6230", "2640", "1930"])):
                rid, lines = db.execute("SELECT id, lines FROM templates WHERE name=?", (new_name,)).fetchone()
                lines = [{"account_code": c, "account_name": "", "debit_pct": 100 if i == 0 else 0, "credit_pct": 0 if i == 0 else 100}
                         for i, c in enumerate(codes)]
                db.execute("UPDATE templates SET name=?, lines=? WHERE id=?", (old_name, json.dumps(lines), rid))
            db.execute("UPDATE templates SET lines=? WHERE name='Porto & frakt'",
                       (json.dumps([{"account_code": "5710", "account_name": "", "debit_pct": 100, "credit_pct": 0},
                                    {"account_code": "1930", "account_name": "", "debit_pct": 0, "credit_pct": 100}]),))
            db.execute("DELETE FROM templates WHERE name='Molntjänst/SaaS utanför EU (omvänd moms)'")
            db.execute("DELETE FROM tax_boxes WHERE account_code IN ('2615', '4425')")
            db.execute("INSERT INTO tax_boxes(box, account_code) VALUES ('30', '2615')")
            db.execute("UPDATE accounts SET category='Avskrivningar' WHERE code='7510'")
            db.execute("UPDATE settings SET value='1' WHERE key='templates_version'")
            db.execute("UPDATE settings SET value='2' WHERE key='box_map'")
        self.assertIn("Porto & frakt", fixes)
        b.migrate()
        lines = lambda n: [ln["account_code"] for ln in json.loads(b.q1("SELECT lines FROM templates WHERE name=?", (n,))[0])]
        self.assertEqual(lines("Avskrivning inventarier"), ["7832", "1229"])
        self.assertEqual(lines("Styrelsearvode"), ["7240", "2710", "1930", "7510", "2731"])
        self.assertEqual(lines("Porto & frakt"), ["5710", "1930"])  # changed by hand: kept
        self.assertEqual(lines("Molntjänst/SaaS utanför EU (omvänd moms)"), ["4531", "2645", "2614", "2440"])
        self.assertEqual(lines("Lån från ägare (aktiebolag)"), ["1930", "2893"])
        self.assertEqual(dict(b.q("SELECT account_code, box FROM tax_boxes WHERE account_code IN ('2615', '4425')")),
                         {"2615": "60", "4425": "24"})
        self.assertEqual(b.q1("SELECT category FROM accounts WHERE code='7510'")[0], "Sociala avgifter")
        h = json.loads(b.q1("SELECT detail FROM history WHERE action='templates_updated'")[0])
        self.assertEqual(h["kept_as_changed"], ["Porto & frakt"])
        b.migrate()  # once only
        self.assertEqual(b.q1("SELECT COUNT(*) FROM history WHERE action='templates_updated'")[0], 1)

    def test_a_version_2_book_gets_version_3(self):
        b = ledger.Book("v2", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        v2 = {"Ägarinsättning": ["1930", "2010"]}
        with b.tx() as db:
            for name, codes in v2.items():
                new = "Lån från ägare (aktiebolag)" if name == "Ägarinsättning" else name
                db.execute("UPDATE templates SET name=?, lines=? WHERE name=?", (name, json.dumps(
                    [{"account_code": c, "account_name": "", "debit_pct": 0, "credit_pct": 0} for c in codes]), new))
            db.execute("DELETE FROM tax_boxes WHERE account_code='3911'")
            db.execute("UPDATE settings SET value='2' WHERE key='templates_version'")
            db.execute("UPDATE settings SET value='3' WHERE key='box_map'")
        b.migrate()
        lines = lambda n: [ln["account_code"] for ln in json.loads(b.q1("SELECT lines FROM templates WHERE name=?", (n,))[0])]
        self.assertEqual(lines("Lån från ägare (aktiebolag)"), ["1930", "2893"])
        self.assertIsNone(b.q1("SELECT 1 FROM templates WHERE name='Ägarinsättning'"))
        self.assertEqual(b.q1("SELECT COUNT(*) FROM templates")[0], 107)
        self.assertEqual(b.q1("SELECT box FROM tax_boxes WHERE account_code='3911'")[0], "42")

    def test_a_version_4_book_gets_meals_that_are_not_deducted(self):
        b = ledger.Book("v4", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        lines = lambda n: [ln["account_code"] for ln in json.loads(b.q1("SELECT lines FROM templates WHERE name=?", (n,))[0])]
        right = {"Representation, måltid": ["6072", "2640", "1930"], "Personalfest, mat och dryck": ["7632", "1930"],
                 "Representation, enklare förtäring": ["6071", "2640", "1930"],
                 "Personalfest, lokal och underhållning": ["7631", "2640", "1930"]}
        self.assertEqual({n: lines(n) for n in right}, right)  # a new book has them from the start

        def as_version_4(rep, fest):
            with b.tx() as db:
                for old, new, codes in (("Representation", "Representation, måltid", rep),
                                        ("Personalfest", "Personalfest, mat och dryck", fest)):
                    db.execute("UPDATE templates SET name=?, lines=? WHERE name=?", (old, json.dumps(
                        [{"account_code": c, "account_name": "", "debit_pct": 0, "credit_pct": 0} for c in codes]), new))
                db.execute("DELETE FROM templates WHERE name IN ('Representation, enklare förtäring', "
                           "'Personalfest, lokal och underhållning')")
                db.execute("UPDATE settings SET value='4' WHERE key='templates_version'")
        as_version_4(["6071", "2640", "1930"], ["7631", "1930"])
        b.migrate()
        self.assertEqual({n: lines(n) for n in right}, right)
        self.assertEqual(b.q1("SELECT COUNT(*) FROM templates")[0], 107)
        self.assertIsNone(b.q1("SELECT 1 FROM templates WHERE name IN ('Representation', 'Personalfest')"))
        as_version_4(["6071", "2640", "1930"], ["7699", "1930"])  # one changed by hand: kept
        b.migrate()
        self.assertEqual(lines("Personalfest"), ["7699", "1930"])
        self.assertEqual(lines("Representation, måltid"), ["6072", "2640", "1930"])

    def test_a_version_5_book_gets_the_food_vat_of_2026(self):
        b = ledger.Book("v5", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        shape = lambda n: [[ln["account_code"], ln["debit_pct"], ln["credit_pct"]]
                           for ln in json.loads(b.q1("SELECT lines FROM templates WHERE name=?", (n,))[0])]
        fika, served, food = "Kontorsfika & frukt", "Försäljning 12% moms (restaurang, servering)", "Försäljning 6% moms (livsmedel)"
        right = {fika: [["7690", 100, 0], ["2640", 6, 0], ["1930", 0, 106]],
                 served: [["1510", 112, 0], ["3002", 0, 100], ["2620", 0, 12]],
                 food: [["1510", 106, 0], ["3003", 0, 100], ["2630", 0, 6]]}
        self.assertEqual({n: shape(n) for n in right}, right)  # a new book has them from the start

        def as_version_5(vat):
            with b.tx() as db:
                db.execute("UPDATE templates SET lines=? WHERE name=?", (json.dumps(
                    [{"account_code": c, "account_name": "", "debit_pct": d, "credit_pct": k}
                     for c, d, k in (("7690", 100, 0), ("2640", vat, 0), ("1930", 0, 100 + vat))]), fika))
                db.execute("UPDATE templates SET name='Försäljning 12% moms (livsmedel)' WHERE name=?", (served,))
                db.execute("DELETE FROM templates WHERE name=?", (food,))
                db.execute("UPDATE settings SET value='5' WHERE key='templates_version'")
        as_version_5(12)
        b.migrate()
        self.assertEqual({n: shape(n) for n in right}, right)
        self.assertIsNone(b.q1("SELECT 1 FROM templates WHERE name='Försäljning 12% moms (livsmedel)'"))
        self.assertEqual(b.q1("SELECT COUNT(*) FROM templates")[0], 107)
        as_version_5(25)  # its percent changed by hand: kept
        b.migrate()
        self.assertEqual(shape(fika)[1], ["2640", 25, 0])
        h = json.loads(b.q1("SELECT detail FROM history WHERE action='templates_updated' ORDER BY rowid DESC")[0])
        self.assertEqual(h["kept_as_changed"], [fika])

    def test_every_template_balances_on_known_accounts(self):
        b = ledger.Book("bal", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        for name, raw in b.q("SELECT name, lines FROM templates"):
            for ln in json.loads(raw):
                self.assertTrue(b.q1("SELECT 1 FROM accounts WHERE code=?", (ln["account_code"],)), (name, ln))
        for name in ("Representation, måltid", "Representation, enklare förtäring", "Personalfest, mat och dryck",
                     "Personalfest, lokal och underhållning", "Kontorsfika & frukt", "Försäljning 6% moms (livsmedel)"):
            ls = json.loads(b.q1("SELECT lines FROM templates WHERE name=?", (name,))[0])
            self.assertEqual(sum(x["debit_pct"] for x in ls), sum(x["credit_pct"] for x in ls), name)


if __name__ == "__main__":
    unittest.main()
