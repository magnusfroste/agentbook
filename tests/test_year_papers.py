"""Inkomstdeklaration 2 and the annual report after K2: the same kronor in both, what they ask, and what they refuse."""
import io
import os
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import annual  # noqa: E402
import ink2  # noqa: E402
import k2  # noqa: E402
import ledger  # noqa: E402
import tools  # noqa: E402
import yearend  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}
# The intervals of BAS's own table for INK2 (bas.se, INK2_P1_intervall): the balance sheet and the income statement. It lets 40xx-47xx be either 7511
# or 7512; since BAS 2026 the chart itself says which
BAS = {"7201": "1000-1087, 1089-1099", "7202": "1088", "7214": "1100-1119, 1130-1179, 1190-1199", "7215": "1200-1279, 1290-1299", "7216": "112x", "7217": "118x, 128x",
       "7230": "131x", "7231": "1330-1335, 1338-1339", "7233": "135x, 1336, 1337", "7232": "132x, 1340-1345, 1348-1349", "7234": "136x", "7235": "137x, 138x, 1346, 1347",
       "7241": "141x, 142x", "7242": "144x", "7243": "145x, 146x", "7244": "149x", "7245": "147x", "7246": "148x", "7251": "151x-155x, 158x",
       "7252": "156x, 1570-1572, 1574-1579, 166x, 1671-1672, 1674-1679", "7261": "161x, 163x-165x, 168x-169x, 1573, 1673", "7262": "162x", "7263": "17xx", "7270": "186x",
       "7271": "1800-1859, 1870-1899", "7281": "19xx", "7301": "208x", "7302": "209x", "7321": "211x-213x", "7322": "215x", "7323": "216x-219x", "7331": "221x", "7332": "223x",
       "7333": "2220-2229, 2240-2299", "7350": "231x-232x", "7351": "233x", "7352": "234x-235x", "7353": "2360-2372, 2374-2379", "7354": "238x-239x, 2373", "7360": "248x",
       "7361": "241x", "7362": "242x", "7363": "243x", "7364": "245x", "7365": "244x", "7366": "2492", "7367": "2460-2472, 2474-2479, 2874-2879",
       "7369": "2490-2491, 2493-2499, 2600-2859, 2880-2899", "7368": "25xx", "7370": "29xx", "7410": "30xx-37xx", "7412": "38xx", "7413": "39xx", "7511": "43xx-47xx, 4910-4920",
       "7512": "40xx-42xx, 496x, 498x", "7513": "50xx-69xx", "7514": "70xx-76xx", "7515": "7700-7739, 7750-7789, 7800-7899", "7516": "774x, 779x", "7517": "79xx", "7414": "8000-8069, 8090-8099",
       "7415": "8100-8112, 8114-8117, 8119-8122, 8124-8132, 8134-8169, 8190-8199", "7423": "8113, 8118, 8123, 8133", "7416": "8200-8269, 8290-8299", "7417": "8300-8369, 8390-8399",
       "7521": "807x, 808x, 817x, 818x, 827x, 828x, 837x, 838x", "7522": "84xx", "7524": "883x", "7419": "882x", "7421": "885x", "7422": "886x-889x", "7528": "8900-8979"}


class Clock(ledger.Book):
    now = "2027-02-10"

    def today(self):
        return self.now


def new_book(**settings):
    b = Clock("papers", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
    b.set_settings({"company_name": "Exempel & Söner AB", "legal_form": "AB", "vat_period": "yearly", "org_number": "556677-8899", "address": "Storgatan 1", "postal_code": "111 22",
                    "city": "Åmål", "registered_office": "Åmål"} | settings, "person")
    return b


def post(b, d, text, *lines):
    return b.create_entry("a", text, d, [{"account_code": a, **({"debit_cents": n} if n > 0 else {"credit_cents": -n})} for a, n in lines])


def two_years(b):
    """2025 with a small loss, closed; 2026 with sales, a fund sold, wages, equipment written off."""
    post(b, "2025-01-02", "Start", ("1930", 20000050), ("2081", -5000000), ("1351", 10000000), ("2893", -25000050))
    post(b, "2025-06-01", "Bank", ("6570", 123456), ("1930", -123456))
    post(b, "2025-12-31", "Årets resultat", ("2099", 123456), ("8999", -123456))
    post(b, "2026-01-01", "Till balanserat", ("2098", 123456), ("2099", -123456))
    post(b, "2026-02-01", "Dator", ("1220", 3000033), ("2641", 750008), ("1930", -3750041))
    post(b, "2026-03-01", "Försäljning", ("1930", 50000000), ("3001", -40000000), ("2611", -10000000))
    post(b, "2026-04-01", "Fond", ("1930", 9000040), ("1351", -6000000), ("8220", -3000040))
    post(b, "2026-05-01", "Ränta skattekontot", ("1630", 1100), ("8314", -1100))
    post(b, "2026-06-01", "Preliminärskatt", ("1640", 1000000), ("1930", -1000000))
    post(b, "2026-07-01", "Representation, ej avdragsgill", ("6072", 50050), ("1930", -50050))
    post(b, "2026-08-01", "Lön", ("7010", 5000000), ("1930", -5000000))
    post(b, "2026-12-31", "Avskrivning", ("7832", 600007), ("1229", -600007))


class Table(unittest.TestCase):
    def test_every_account_goes_where_bas_says(self):
        field = {}
        for key, _, f, acc in k2.ASSETS + k2.EQUITY + k2.LIABILITIES + k2.INCOME:
            for n in k2._r(acc) if acc else ():
                self.assertNotIn(n, field, key)
                field[n] = {f} if isinstance(f, str) else set(f)
        for f, acc in BAS.items():
            for n in k2._r(acc):
                self.assertIn(f, field[n], n)

    def test_every_account_of_the_chart_has_a_row(self):
        b = new_book()
        self.assertEqual([r[0] for r in b.q("SELECT code FROM accounts WHERE code NOT LIKE '899%' AND NOT code BETWEEN '2000' AND '2079'") if not k2.leaf(r[0])], [])

    def test_whole_kronor_always_add_up(self):
        for total in (2, 3, -3):
            got = k2.settle({"a": 133, "b": 133, "c": -66, "d": 0}, total)
            self.assertEqual(sum(got.values()), total)
        self.assertEqual(k2.settle({"a": 150, "b": 149, "r": 101}, 4, {"r"}), {"a": 2, "b": 1, "r": 1})


class TaxReturn(unittest.TestCase):
    def setUp(self):
        self.b = new_book()
        two_years(self.b)

    def box(self, r, *names):
        d = {x["box"]: x["kr"] for part in ("page_1", "schedule_INK2R", "adjustments_INK2S", "information_INK2S") for x in r[part]}
        return tuple(d.get(n) for n in names)

    def test_the_boxes_come_from_the_books(self):
        r = ink2.compute(self.b, 2026)
        self.assertEqual(self.box(r, "2.4", "2.9", "2.26", "2.27", "3.1", "3.7", "3.8", "3.9", "3.15", "3.16"), (24000, 40000, 690766, 50000, 400000, 500, 50000, 6000, 30000, 11))
        self.assertEqual(sum(x["kr"] for x in r["schedule_INK2R"] if x["box"].startswith("2.") and int(x["box"][2:]) <= 26),
                         sum(x["kr"] for x in r["schedule_INK2R"] if x["box"].startswith("2.") and int(x["box"][2:]) > 26))
        result, = self.box(r, "3.26")
        self.assertEqual(self.box(r, "4.1", "4.3c", "4.5c", "4.7a", "4.7e"), (result, 500, 11, 30000, 30000))
        self.assertEqual(r["taxable_kr"], result + 500 - 11)
        self.assertEqual((r["period"], self.box(r, "1.1")[0]), ("2026P4", r["taxable_kr"]))

    def test_it_asks_what_the_books_cannot_know_and_keeps_the_answers(self):
        self.assertEqual({q["key"] for q in ink2.compute(self.b, 2026)["ask_person"]}, {"loss_cents", "fund_value_cents", "share_loss_cents", "assisted", "audited"})
        before = ink2.compute(self.b, 2026)["taxable_kr"]
        r = T["income_tax_return"](self.b, {"action": "set", "fiscal_year": 2026, "loss_cents": 123400, "fund_value_cents": 12500000, "share_loss_cents": 500000, "assisted": False,
                                            "audited": False, "boxes": {"4.13+": 10000}}, "a")
        self.assertEqual(r["ask_person"], [])
        self.assertEqual(self.box(r, "4.14a", "4.6b", "4.7f", "4.13+"), (1234, 500, 5000, 100))
        self.assertEqual(r["taxable_kr"], before - 1234 + 500 - 5000 + 100)
        r = T["income_tax_return"](self.b, {"action": "set", "fiscal_year": 2026, "boxes": {"4.13+": None}}, "a")
        self.assertEqual((self.box(r, "4.13+"), self.box(r, "4.6b")), ((None,), (500,)))

    def test_the_year_end_books_the_tax_the_return_gives(self):
        ink2.save(self.b, "a", 2026, {"loss_cents": 123400, "fund_value_cents": 12500000, "share_loss_cents": 500000, "assisted": False, "audited": False})
        tax = next(s for s in yearend.checklist(self.b, 2026, confirmed=list(yearend.CONFIRM))["steps"] if s["step"] == "tax")
        self.assertEqual(tax["estimate"]["tax_cents"], ink2.compute(self.b, 2026)["tax_kr"] * 100)
        post(self.b, "2026-12-31", "Skatt", ("8910", tax["estimate"]["tax_cents"]), ("2512", -tax["estimate"]["tax_cents"]))
        r = ink2.compute(self.b, 2026)
        self.assertTrue(all(c["ok"] for c in r["checks"]), r["checks"])
        self.assertEqual(self.box(r, "4.3a", "3.25"), (tax["estimate"]["tax_cents"] // 100,) * 2)
        self.assertEqual(self.box(r, "2.49")[0], tax["estimate"]["tax_cents"] // 100 - 10000)  # less what was paid in advance

    def test_a_loss_on_shares_is_kept_for_a_later_gain(self):
        b = new_book()
        post(b, "2026-01-02", "Start", ("1930", 5000000), ("2081", -5000000))
        post(b, "2026-02-01", "Aktier", ("8221", 1250000), ("6570", 150000), ("1930", -1400000))
        r = ink2.compute(b, 2026)
        self.assertEqual(self.box(r, "4.2", "4.7b", "4.7f", "4.16", "1.2"), (14000, 12500, None, 1500, 1500))
        self.assertEqual((r["share_losses_to_keep_kr"], r["tax_kr"]), (12500, 0))

    def test_the_boxes_stand_as_the_form_wants_them_typed(self):
        r = ink2.compute(self.b, 2026)
        self.assertTrue(r["web_form"]["url"].startswith("https://www.skatteverket.se/"))
        order = [tuple(int(n) for n in x["box"].split(".")) for x in r["schedule_INK2R"]]
        self.assertEqual(order, sorted(order))
        self.assertTrue(all(x["kr"] >= 0 for part in ("page_1", "schedule_INK2R", "adjustments_INK2S", "information_INK2S") for x in r[part]))
        self.assertFalse(r["ready"])

    def test_what_is_wrong_is_refused(self):
        for a, code in (({"loss_cents": -1}, "BAD_AMOUNT"), ({"boxes": {"4.1": 100}}, "BAD_BOX"), ({"assisted": "nej"}, "BAD_ANSWER"), ({}, "MISSING")):
            with self.assertRaises(Refused) as e:
                ink2.save(self.b, "a", 2026, a)
            self.assertEqual(e.exception.code, code)
        with self.assertRaises(Refused) as e:
            ink2.compute(new_book(legal_form="EF"), 2026)
        self.assertEqual(e.exception.code, "NOT_A_COMPANY")

    def test_the_files_follow_the_format(self):
        ink2.save(self.b, "a", 2026, {"assisted": True, "audited": False})
        raw, name = ink2.sru(self.b, 2026, datetime(2027, 2, 10, 9, 5, 7))
        self.assertEqual(name, "INK2_5566778899_2026P4.zip")
        z = zipfile.ZipFile(io.BytesIO(raw))
        self.assertEqual(z.namelist(), ["INFO.SRU", "BLANKETTER.SRU"])
        info, forms = (z.read(n).decode("iso-8859-1").split("\r\n") for n in z.namelist())
        self.assertEqual([x.split(" ")[0] for x in info[:-1]], ["#DATABESKRIVNING_START", "#PRODUKT", "#SKAPAD", "#PROGRAM", "#FILNAMN", "#DATABESKRIVNING_SLUT", "#MEDIELEV_START",
                                                                "#ORGNR", "#NAMN", "#ADRESS", "#POSTNR", "#POSTORT", "#MEDIELEV_SLUT"])
        self.assertIn("#ORGNR 165566778899", info)
        self.assertIn("#POSTORT Åmål", info)
        self.assertEqual([x for x in forms if x.startswith("#BLANKETT ")], ["#BLANKETT INK2-2026P4", "#BLANKETT INK2R-2026P4", "#BLANKETT INK2S-2026P4"])
        self.assertIn("#IDENTITET 165566778899 20270210 090507", forms)
        self.assertEqual(forms[-2:], ["#FIL_SLUT", ""])
        self.assertTrue({"#UPPGIFT 7011 20260101", "#UPPGIFT 7012 20261231", "#UPPGIFT 7410 400000", "#UPPGIFT 8040 X", "#UPPGIFT 8045 X"} <= set(forms))
        for block in "\n".join(forms).split("#BLANKETTSLUT")[:-1]:
            codes = [x.split(" ")[1] for x in block.split("\n") if x.startswith("#UPPGIFT")]
            self.assertEqual(len(codes), len(set(codes)))


class AnnualReport(unittest.TestCase):
    def setUp(self):
        self.b = new_book()
        two_years(self.b)

    def set(self, **a):
        return T["annual_report"](self.b, {"action": "set", "fiscal_year": 2026} | a, "a")

    def full(self):
        return self.set(industry="konsult", employees=0.5, place="Åmål", signers=[{"name": "Anna Ek", "role": "Styrelseledamot"}],
                        years={"2024": {"none": True}, "2023": {"none": True}},
                        blocks={"business": "Bolaget säljer konsulttjänster.", "events": False, "after_year": False, "pledges": False, "contingent": False,
                                "turnover": "Verksamheten startade på nytt 2026.", "depreciation": "Inventarier skrivs av linjärt på 5 år."})

    def test_the_statements_show_what_the_tax_return_does(self):
        r, t = annual.build(self.b, 2026), ink2.compute(self.b, 2026)
        rows = {x[2]: x[4] for x in r["income_statement"] + r["balance_sheet"] if x[4] is not None}
        boxes = {x["box"]: x["kr"] for x in t["schedule_INK2R"]}
        self.assertEqual(rows["SUMMA TILLGÅNGAR"], rows["SUMMA EGET KAPITAL OCH SKULDER"])
        self.assertEqual((rows["Nettoomsättning"], -rows["Övriga externa kostnader"], rows["Kassa och bank"], rows["Årets resultat"], rows["Summa fritt eget kapital"]),
                         (boxes["3.1"], boxes["3.7"], boxes["2.26"], boxes["3.26"], boxes["2.28"]))
        self.assertEqual(rows["Summa rörelseintäkter"] + rows["Summa rörelsekostnader"], rows["Rörelseresultat"])

    def test_the_blocks_follow_the_figures_and_the_line_of_business(self):
        state = lambda r: {b["key"]: b["status"] for b in r["blocks"]}
        a = state(annual.view(self.b, 2026))
        self.assertEqual({k for k, v in a.items() if v == "required"}, {"business", "turnover", "depreciation", "employees"})
        self.assertEqual({k for k, v in a.items() if v == "ask"}, {"events", "after_year", "pledges", "contingent"})
        self.assertEqual(a["fixed_price"], "optional")
        r = self.set(industry="bygg")
        self.assertEqual(state(r)["fixed_price"], "suggested")
        self.assertIn("quick_ratio", r["suggested_figures"])
        self.assertTrue(all(b["why"] for b in r["blocks"] if b["status"] in ("required", "ask", "suggested")))
        for key, (_, keys, figs, _) in annual.INDUSTRIES.items():
            self.assertTrue(set(keys) <= set(annual.BLOCKS) and set(figs) <= set(annual.FIGURES), key)

    def test_it_is_a_draft_until_nothing_is_missing(self):
        r = self.full()
        self.assertEqual([m["what"] for m in r["missing"]], ["year_end"])
        self.assertTrue(r["draft"])
        for _ in range(12):  # the year-end, as its checklist says
            c = yearend.checklist(self.b, 2026, 0, confirmed=list(yearend.CONFIRM))
            if not c["next"]:
                break
            fix = c["next"]["fix"]
            T[fix["tool"]](self.b, fix["args"] | ({"through": "2026-12", "month": None} if fix["tool"] == "close_accounting_period" else {}), "a")
        ink2.save(self.b, "a", 2026, {"loss_cents": 0})
        r = annual.view(self.b, 2026)
        self.assertEqual(r["missing"], [])
        raw, name, _ = annual.render(self.b, 2026)
        self.assertEqual((raw[:5], name), (b"%PDF-", "Arsredovisning_Exempel_Soner_AB_2026.pdf"))
        with self.assertRaises(Refused):
            annual.render(self.b, 2026, True)
        self.set(sign_date="2027-02-01", agm_date="2027-02-09")
        self.assertTrue(annual.render(self.b, 2026, True)[1].endswith("_faststalld.pdf"))

    def test_brackets_left_in_a_text_are_something_missing(self):
        self.full()
        r = self.set(blocks={"one_customer": "Bolaget har i huvudsak en kund, som står för [andel] procent."})
        self.assertIn("block:one_customer", [m["what"] for m in r["missing"]])
        r = self.set(blocks={"one_customer": "Bolaget har i huvudsak en kund, som står för 90 procent."})
        self.assertNotIn("block:one_customer", [m["what"] for m in r["missing"]])

    def test_equity_from_one_year_to_the_next(self):
        post(self.b, "2026-05-02", "Utdelning", ("2098", 0 + 100000), ("1930", -100000))
        e = annual.build(self.b, 2026)["equity"]
        rows = dict(e["rows"])
        self.assertEqual(list(rows)[0::len(rows) - 1], ["Belopp vid årets ingång", "Belopp vid årets utgång"])
        self.assertEqual(rows["Utdelning"][-1], -1000)
        for n in range(len(e["columns"])):
            self.assertEqual(sum(v[n] for k, v in rows.items() if k != "Belopp vid årets utgång"), rows["Belopp vid årets utgång"][n])

    def test_the_notes_on_assets_tell_what_was_bought_sold_and_written_off(self):
        notes = {n["title"]: dict((a[1], a[2]) for a in n["table"]) for n in annual.build(self.b, 2026)["notes"] if n.get("table")}
        self.assertEqual(notes["Inventarier, verktyg och installationer"], {"Ingående anskaffningsvärden": 0, "Inköp": 30000, "Utgående anskaffningsvärden": 30000,
                         "Ingående avskrivningar": 0, "Årets avskrivningar": -6000, "Utgående avskrivningar": -6000, "Redovisat värde": 24000})
        self.assertEqual(notes["Andra långfristiga värdepappersinnehav"]["Försäljningar och utrangeringar"], -60000)
        post(self.b, "2026-09-01", "Fel", ("1351", 700000), ("1930", -700000))
        post(self.b, "2026-09-01", "Rättat", ("1351", -700000), ("1930", 700000))
        notes = {n["title"]: dict((a[1], a[2]) for a in n["table"]) for n in annual.build(self.b, 2026)["notes"] if n.get("table")}
        self.assertNotIn("Inköp", notes["Andra långfristiga värdepappersinnehav"])

    def test_a_year_kept_elsewhere_is_asked_for(self):
        b = new_book()
        # last year came in as balances only, its result on 2099
        post(b, "2025-12-31", "Från annat system", ("1930", 7000000), ("2081", -5000000), ("2099", -2000000))
        post(b, "2026-03-01", "Försäljning", ("1930", 1000000), ("3001", -1000000))
        r = annual.view(b, 2026)
        self.assertIn("previous", [m["what"] for m in r["missing"]])
        self.assertEqual([x["previous_kr"] for x in r["balance_sheet"] if x["label"] == "Årets resultat"], [20000])
        r = annual.save(b, "a", 2026, {"previous": {"net_sales": 2600000, "external": -100000, "tax": -500000}, "years": {"2024": {"none": True}, "2023": {"none": True}}})
        self.assertNotIn("previous", [m["what"] for m in r["missing"]])

    def test_what_k2_or_the_law_forbids_is_refused(self):
        for a, code in (({"dividend_cents": 10 ** 12}, "TOO_MUCH"), ({"custom": [{"part": "balance", "title": "x", "text": "y"}]}, "BAD_PART"), ({"blocks": {"nope": "x"}}, "NO_SUCH_BLOCK"),
                        ({"industry": "rymdfart"}, "BAD_INDUSTRY"), ({"years": {"2026": {}}}, "BAD_YEAR"), ({"signers": [{"role": "VD"}]}, "MISSING"), ({"figures": ["x"]}, "BAD_FIGURE")):
            with self.assertRaises(Refused, msg=a) as e:
                self.set(**a)
            self.assertEqual(e.exception.code, code)
        r = self.set(dividend_cents=1000000)
        self.assertEqual([b["status"] for b in r["blocks"] if b["key"] == "dividend"], ["required"])
        self.assertEqual(r["disposition"]["dividend"] + r["disposition"]["carried"], r["disposition"]["total"])


if __name__ == "__main__":
    unittest.main()
