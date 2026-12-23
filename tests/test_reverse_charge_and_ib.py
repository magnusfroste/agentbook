"""Services bought from abroad with one's own card, and the opening balances of years added afterwards."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import expenses  # noqa: E402
import ledger  # noqa: E402
import reports  # noqa: E402
import sie  # noqa: E402
import tools  # noqa: E402
import vat_se  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}


def new_book():
    b = ledger.Book("rc", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
    b.set_settings({"company_name": "Test AB", "legal_form": "AB", "vat_period": "yearly"}, "person")
    return b


class ReverseCharge(unittest.TestCase):
    def setUp(self):
        self.b = new_book()
        T["manage_expense_person"](self.b, {"action": "create", "name": "Anna"}, "a")

    def x(self, **kw):
        return T["manage_expenses"](self.b, {"action": "create", "person": "Anna", "spent_on": "2026-11-05", "merchant": "Serverhotell GmbH",
                                             "purpose": "Server", "total_cents": 10000, "reverse_charge": "eu_services",
                                             "document": {"ref": f"scan:{kw.get('total_cents', 1)}"}} | kw, "a")

    def booked(self):
        r = T["generate_monthly_expense_report"](self.b, {"person": "Anna", "year": 2026}, "a")
        expenses.approve(self.b, "person", r["id"])
        return {a: d - c for a, d, c in self.b.q("SELECT account_code, SUM(debit_cents), SUM(credit_cents) FROM lines GROUP BY 1")}

    def boxes(self):
        r = vat_se.vat_return(self.b, "2026-01-01", "2026-12-31")
        return {x["code"]: x["amount_cents"] for x in r["boxes"] if x["amount_cents"]}, r["coverage"]

    def test_the_vat_is_booked_both_ways_and_the_return_is_complete(self):
        self.assertEqual(self.x()["reverse_charge_vat_cents"], 2500)
        self.assertEqual(self.booked(), {"4535": 10000, "2645": 2500, "2614": -2500, "2820": -10000})
        b, cov = self.boxes()
        self.assertEqual(b, {"21": 10000, "30": 2500, "48": 2500})
        self.assertTrue(cov["complete"], cov)

    def test_vat_the_supplier_charged_is_a_cost_outside_the_base(self):
        x = self.x(total_cents=11900, foreign_vat_cents=1900)
        self.assertTrue(any("VAT number" in w for w in x["warnings"]))
        self.assertEqual(self.booked(), {"4535": 10000, "6991": 1900, "2645": 2500, "2614": -2500, "2820": -11900})
        self.assertEqual(self.boxes()[0]["21"], 10000)

    def test_several_kinds_and_rates_in_one_report(self):
        self.x()
        self.x(total_cents=20000, reverse_charge="non_eu_services", merchant="Cloud Inc")
        self.x(total_cents=5000, vat_rate=6, merchant="Bok GmbH", reverse_charge="eu_goods")
        self.x(total_cents=12500, reverse_charge="none", vat_cents=2500, vat_rate=25, account_code="5410", merchant="Butik")
        got = self.booked()
        self.assertEqual(sum(got.values()), 0)
        b, cov = self.boxes()
        self.assertEqual((b["20"], b["21"], b["22"], b["30"], b["32"], b["48"]), (5000, 10000, 20000, 7500, 300, 10300))
        self.assertTrue(cov["complete"], cov)

    def test_what_would_go_wrong_is_refused(self):
        for kw, code in (({"vat_cents": 2000}, "BAD_VAT"), ({"account_code": "6540"}, "BAD_ACCOUNT"), ({"vat_rate": 0}, "BAD_VAT"),
                         ({"reverse_charge": "eu"}, "BAD_REVERSE_CHARGE"), ({"foreign_vat_cents": 10000}, "BAD_VAT"),
                         ({"reverse_charge": "none", "account_code": "4535"}, "USE_REVERSE_CHARGE"),
                         ({"reverse_charge": "none", "account_code": "6540", "foreign_vat_cents": 5}, "BAD_VAT")):
            with self.assertRaises(Refused, msg=kw) as e:
                self.x(**kw)
            self.assertEqual(e.exception.code, code, kw)

    def test_an_expense_can_change_to_and_from_reverse_charge(self):
        e = self.x(reverse_charge="none", account_code="6540", vat_cents=2000, vat_rate=25)
        up = lambda **kw: T["manage_expenses"](self.b, {"action": "update", "expense_id": e["id"]} | kw, "a")
        r = up(reverse_charge="eu_services")
        self.assertEqual((r["account_code"], r["vat_cents"], r["reverse_charge_vat_cents"]), ("4535", 0, 2500))
        with self.assertRaises(Refused):
            up(reverse_charge="none")
        r = up(reverse_charge="none", account_code="6540")
        self.assertEqual(r["account_code"], "6540")
        self.assertNotIn("reverse_charge", r)

    def test_a_base_without_its_vat_is_not_a_complete_return(self):
        self.b.create_entry("a", "Server", "2026-11-05", [{"account_code": "4535", "debit_cents": 10000}, {"account_code": "1930", "credit_cents": 10000}])
        _, cov = self.boxes()
        self.assertEqual([w["code"] for w in cov["warnings"]], ["BASE_WITHOUT_REVERSE_CHARGE"])
        self.assertFalse(cov["complete"])

    def test_a_purchase_from_the_eu_moves_the_yearly_date_whatever_the_setting(self):
        self.b.set_settings({"eu_trade": "no"}, "person")
        self.b.create_entry("a", "Hyra", "2026-11-04", [{"account_code": "5010", "debit_cents": 100}, {"account_code": "1930", "credit_cents": 100}])
        due = lambda: [d["due_date"] for d in vat_se.deadlines(self.b, "2027-01-01", 300, today="2027-01-01")["deadlines"] if d["kind"] == "vat_return"][0]
        self.assertEqual(due(), "2027-08-17")
        self.x()
        self.booked()
        self.assertEqual(due(), "2027-02-26")


def sie_file(y, ib, vers):
    t = f'#FLAGGA 0\r\n#SIETYP 4\r\n#FNAMN "Test AB"\r\n#RAR 0 {y}0101 {y}1231\r\n' + "".join(f"#IB 0 {c} {v}\r\n" for c, v in ib)
    for n, (d, ls) in enumerate(vers, 1):
        t += f'#VER "A" "{n}" {d} "v"\r\n{{\r\n' + "".join(f"#TRANS {c} {{}} {v}\r\n" for c, v in ls) + "}\r\n"
    return t.encode("cp437")


CLOSE = lambda y, n: (f"{y}1231", [(8999, n), (2099, -n)])
Y24 = sie_file(2024, [], [("20240110", [(1930, 1000), (2081, -1000)])])
Y25 = sie_file(2025, [(1930, 1000), (2081, -1000)], [("20250301", [(1930, 500), (3001, -500)]), CLOSE(2025, 500)])
Y26 = sie_file(2026, [(1930, 1500), (2081, -1000), (2099, -500)], [("20260301", [(1930, 200), (3001, -200)])])


class OpeningBalances(unittest.TestCase):
    def setUp(self):
        self.b = new_book()

    def imp(self, raw, **kw):
        return sie.import_file(self.b, raw, None, "me", **({"dry_run": False} | kw))

    def years(self):
        return {y["fiscal_year"]: y for y in self.b.openings()}

    def test_earlier_years_join_one_at_a_time(self):
        self.imp(Y26)
        before = self.b.opening(2026)
        plan = self.imp(Y25, dry_run=True)
        self.assertTrue(plan["opening_balances"]["meets"]["agrees"])
        self.assertEqual(self.b.bridge_year(), 2026)  # a dry run writes nothing
        self.imp(Y25)
        self.imp(Y24)  # the company's first year: no #IB rows at all
        self.assertEqual(self.b.bridge_year(), 2024)
        self.assertEqual(self.b.opening(2026), before)
        self.assertEqual(self.b.opening(2025), ({"1930": 100000, "2081": -100000}, 0))
        y = self.years()
        self.assertEqual([y[k]["kind"] for k in (2024, 2025, 2026)], ["stored", "derived", "derived"])
        self.assertTrue(y[2025]["compared_with"]["agrees"] and y[2026]["compared_with"]["agrees"])
        self.assertTrue(all(v["balanced"] for v in y.values()))

    def test_earlier_years_are_closed_and_bring_no_deadlines(self):
        self.imp(Y26)
        codes = lambda: sorted(f["code"] for f in reports.check_books(self.b, "2026-12-23")["findings"] if f["code"] != "IMPORTED_WITHOUT_DOCUMENT")
        was = codes()
        self.imp(Y25)
        self.assertEqual(codes(), was)
        with self.assertRaises(Refused) as e:
            self.b.create_entry("a", "sent", "2025-05-01", [{"account_code": "6570", "debit_cents": 1}, {"account_code": "1930", "credit_cents": 1}])
        self.assertEqual(e.exception.code, "PERIOD_CLOSED")
        self.b.close_month("2026-01", "person")  # the first month kept here closes without anything before it

    def test_a_year_that_does_not_meet_is_refused_whole(self):
        self.imp(Y26)
        wrong = sie_file(2025, [(1930, 900), (2081, -900)], [("20250301", [(1930, 500), (3001, -500)]), CLOSE(2025, 500)])
        self.assertEqual(self.imp(wrong, dry_run=True)["blocked"]["code"], "YEARS_DO_NOT_MEET")
        for raw, word in ((wrong, "1930"), (Y24, "import 2025 first"),
                          (sie_file(2025, [(1930, 1000), (2081, -1000)], [("20250301", [(1930, 500), (3001, -500)])]), "8999")):
            with self.assertRaises(Refused) as e:
                self.imp(raw)
            self.assertEqual(e.exception.code, "YEARS_DO_NOT_MEET")
            self.assertIn(word, e.exception.message)
        self.assertEqual((self.b.bridge_year(), self.b.q1("SELECT COUNT(*) FROM entries")[0]), (2026, 1))

    def test_verifications_of_an_earlier_year_need_its_opening_balances(self):
        self.imp(Y26)
        with self.assertRaises(Refused) as e:
            sie.import_file(self.b, Y25, ["verifications"], "me", dry_run=False)
        self.assertEqual(e.exception.code, "EARLIER_YEAR_NEEDS_IB")

    def test_a_difference_from_the_file_is_a_finding(self):
        self.imp(Y25)
        off = self.imp(sie_file(2026, [(1930, 1600), (2081, -1000), (2099, -600)], []), file_name="fel.se")
        self.assertFalse(off["opening_balances"]["agrees"])
        f = [x for x in reports.check_books(self.b)["findings"] if x["code"] == "IB_DIFFERS"]
        self.assertIn("fel.se", f[0]["finding"])
        r = T["manage_opening_balances"](self.b, {"action": "list", "fiscal_year": 2026}, "a")
        self.assertEqual([d["account_code"] for d in r["compared_with"]["differences"]], ["1930", "2099"])
        self.assertEqual([y["fiscal_year"] for y in T["manage_opening_balances"](self.b, {"action": "list"}, "a")["years"]], [2025, 2026])

    def test_a_new_company_without_opening_balances_is_no_finding(self):
        self.b.create_entry("a", "Aktiekapital", "2026-01-10", [{"account_code": "1930", "debit_cents": 100}, {"account_code": "2081", "credit_cents": 100}])
        self.assertEqual(self.years()[2026]["kind"], "none")
        self.assertFalse({"IB_MISSING", "IB_DIFFERS"} & {f["code"] for f in reports.check_books(self.b)["findings"]})


if __name__ == "__main__":
    unittest.main()
