"""The year-end checklist: an agent that only follows it closes the year right, and stops where a person must answer."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import ledger  # noqa: E402
import reports  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}
ALL = ["documents", "balances_agree", "accruals"]


class YearEnd(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("ye", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.b.today = lambda: "2027-01-15"
        self.set(legal_form="AB", vat_period="yearly", company_name="Test AB")

    def set(self, **kw):
        self.b.set_settings(kw, "person")

    def post(self, d, *lines, **kw):
        T["manage_journal_entry"](self.b, {"action": "create", "entry_date": d, "description": f"Post {d} {lines}", "documents": [{"label": "x", "url": f"https://example.com/{d}/{lines[0]}"}],
                                           "lines": [{"account_code": c, **({"debit_cents": n} if n > 0 else {"credit_cents": -n})} for c, n in lines]} | kw, "a")

    def sale(self, year, net, cost=0):
        self.post(f"{year}-03-01", ("1930", net + net // 4), ("3001", -net), ("2611", -(net // 4)))
        if cost:
            self.post(f"{year}-04-01", ("6540", cost), ("1930", -cost))

    def look(self, **kw):
        c = T["year_end_checklist"](self.b, kw, "a")
        return c, {s["step"]: s for s in c["steps"]}

    def follow(self, **kw):
        """Do next until there is none, as an agent would."""
        for _ in range(40):
            c, s = self.look(**kw)
            if not c["next"]:
                return c, s
            T[c["next"]["fix"]["tool"]](self.b, c["next"]["fix"]["args"], "a")
        self.fail("never done: " + c["next"]["step"])

    def test_following_it_closes_the_year(self):
        self.sale(2026, 10000040, cost=2000000)
        c, s = self.follow()
        self.assertEqual((c["done"], set(c["ask_person"])), (False, {"balances_agree", "accruals", "filings"}))
        self.assertEqual(s["tax"]["status"], "wait")  # nothing is booked before the person has answered
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM entries")[0], 2)
        c, s = self.follow(confirmed=ALL)
        self.assertTrue(c["done"], [x for x in c["steps"] if x["status"] not in ("done", "ask")])
        # VAT 25 000,10 → 25 000 filed, 0,10 to 3740; taxable 80 000,50 → 80 000; 20,6 % = 16 480
        self.assertEqual(s["tax"]["booked_cents"], 1648000)
        tb = {a["account_code"]: a["closing_cents"] for a in reports.trial_balance(self.b, fiscal_year=2027)["accounts"] if a["closing_cents"]}
        self.assertEqual(tb, {"1930": 10500050, "2098": -6352050, "2512": -1648000, "2650": -2500000})
        self.assertTrue(reports.balance_sheet(self.b, "2026-12-31", 2026)["balanced"])
        self.assertFalse({"YEAR_NOT_CLOSED", "NO_DOCUMENT", "MONTHS_OPEN"} & {f["code"] for f in reports.check_books(self.b)["findings"]})

    def test_a_loss_the_year_before_is_asked_about_and_lowers_the_tax(self):
        self.sale(2025, 1000000, cost=3000000)
        self.b.today = lambda: "2026-01-20"
        c, s = self.follow(fiscal_year=2025, confirmed=ALL)
        self.assertTrue(c["done"])
        self.assertEqual((s["tax"]["status"], s["result_to_equity"]["result_cents"]), ("done", -2000000))
        self.b.today = lambda: "2027-01-15"
        self.sale(2026, 10000000)
        c, s = self.look(confirmed=ALL)
        self.assertEqual((c["fiscal_year"], s["tax"]["status"], s["tax"]["previous_loss_cents"]), (2026, "ask", 2000000))
        self.follow(confirmed=ALL)
        self.assertEqual(self.look(confirmed=ALL)[1]["result_to_equity"]["status"], "wait")
        c, s = self.follow(confirmed=ALL, tax_loss_carryforward_cents=2000000)
        self.assertEqual((c["done"], s["tax"]["booked_cents"]), (True, 8000000 * 206 // 1000))

    def test_not_deductible_costs_and_adjustments_are_in_the_base(self):
        self.sale(2026, 10000000)
        self.post("2026-05-01", ("6072", 100000), ("1930", -100000))
        _, s = self.look(confirmed=ALL, tax_adjustments_cents=-50000)
        self.assertEqual(s["tax"]["estimate"]["taxable_cents"], 10000000 - 50000)

    def test_a_sole_trader_pays_no_company_tax(self):
        self.set(legal_form="EF")
        self.sale(2026, 10000000)
        c, s = self.follow(confirmed=ALL)
        self.assertTrue(c["done"])
        self.assertEqual(s["tax"]["status"], "none")
        self.assertEqual(self.b.opening(2027)[0]["2019"], -10000000)
        self.assertNotIn("2019", [a["account_code"] for a in reports.trial_balance(self.b, fiscal_year=2027)["accounts"] if a["closing_cents"]])

    def test_an_entry_after_the_result_was_moved_is_carried_too(self):
        self.sale(2026, 10000000)
        for _ in range(3):  # VAT, tax, result
            T["manage_journal_entry"](self.b, self.look(confirmed=ALL)[0]["next"]["fix"]["args"], "a")
        self.post("2026-12-30", ("6570", 5000), ("1930", -5000))
        _, s = self.look(confirmed=ALL)
        self.assertEqual((s["result_to_equity"]["status"], s["result_to_equity"]["entry"]["lines"][0]["credit_cents"]), ("todo", 5000))
        self.assertTrue(self.follow(confirmed=ALL)[0]["done"])

    def test_quarters_are_settled_one_by_one(self):
        self.set(vat_period="quarterly")
        for d in ("2026-02-01", "2026-08-01"):
            self.post(d, ("1930", 12500), ("3001", -10000), ("2611", -2500))
        c, s = self.look(confirmed=ALL)
        self.assertEqual((s["vat_settled"]["periods_left"], s["vat_settled"]["entry"]["entry_date"]), (2, "2026-03-31"))
        self.assertTrue(self.follow(confirmed=ALL)[0]["done"])

    def test_a_year_that_has_not_ended_books_nothing(self):
        self.b.today = lambda: "2026-12-23"
        self.sale(2026, 10000000)
        c, s = self.look(confirmed=ALL)
        self.assertEqual((c["next"], s["year_ended"]["status"], s["tax"]["status"], s["months_closed"]["status"]), (None, "wait", "wait", "wait"))

    def test_what_is_not_known_is_refused(self):
        for kw, code in (({"fiscal_year": 2019}, "NO_FISCAL_YEAR"), ({"confirmed": ["tax"]}, "BAD_CONFIRMED"), ({"tax_loss_carryforward_cents": -5}, "BAD_AMOUNT")):
            with self.assertRaises(Refused) as e:
                self.look(**kw)
            self.assertEqual(e.exception.code, code)


if __name__ == "__main__":
    unittest.main()
