"""The month-end: plans for accruals and depreciation, what the checklist sees, and the month's report."""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import bank  # noqa: E402
import ledger  # noqa: E402
import monthend  # noqa: E402
import plans  # noqa: E402
import reports  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS + tools.PERSON_TOOLS}
DOC = [{"label": "Faktura", "ref": "scan:1"}]


class Base(unittest.TestCase):
    TODAY = "2026-06-10"

    def setUp(self):
        self.b = ledger.Book("month", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.b.set_settings({"company_name": "Test AB", "org_number": "556616-1658", "legal_form": "AB"}, "person")
        self.now = self.TODAY
        self.b.today = lambda: self.now
        self.b.set_opening(2026, [{"account_code": "1930", "amount_cents": 50000000}, {"account_code": "2081", "amount_cents": -50000000}], "person")

    def do(self, tool, by_="claude", /, **a):
        return T[tool](self.b, a, by_)

    def plan(self, action, who="claude", /, **a):
        return self.do("manage_accrual_plan", who, action=action, **a)

    def running(self, **a):
        return self.plan("approve", "person", plan_id=self.plan("create", **a)["id"])

    def refused(self, code, fn, *a, **kw):
        with self.assertRaises(Refused) as e:
            fn(*a, **kw)
        self.assertEqual(e.exception.code, code, e.exception.message)
        return e.exception.message

    def pay(self, d, account, cents_, text="Köp", other="1930", **kw):
        kw.setdefault("documents", [{"label": text, "ref": f"scan:{text}{d}{account}{cents_}"}])
        return self.do("manage_journal_entry", action="create", description=text, entry_date=d, lines=[
            {"account_code": account, "debit_cents": cents_}, {"account_code": other, "credit_cents": cents_}], **kw)

    def close(self, through):
        return self.do("close_accounting_period", through=through)

    def bal(self, acc, d):
        return bank.ledger_balance(self.b, acc, d)

    def cost(self, acc, month):
        d, c = reports.movements(self.b, month + "-01", ledger.month_end(month)).get(acc, (0, 0))
        return d - c

    def check(self, month):
        c = monthend.checklist(self.b, month)
        return c, {x["check"]: x for x in c["checks"]}


class Prepaid(Base):
    def test_a_yearly_insurance_is_twelve_months_cost(self):
        e = self.pay("2026-03-12", "6310", 1200000, "Företagsförsäkring")
        p = self.plan("create", kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        self.assertEqual((p["status"], p["total_cents"], p["month_cents"], p["balance_account"], p["start_month"], p["end_month"]),
                         ("proposed", 1200000, 100000, "1730", "2026-03", "2027-02"))
        self.assertEqual(self.cost("6310", "2026-03"), 1200000)          # a proposal books nothing
        self.assertEqual(self.b.counts()["posted"], 1)
        p = self.plan("approve", "person", plan_id=p["id"])
        self.assertEqual((self.cost("6310", "2026-03"), self.bal("1730", "2026-03-31")), (0, 1200000))   # moved, dated as the invoice
        r = self.plan("book")
        self.assertEqual([(x["date"], x["amount_cents"]) for x in r["booked"]], [("2026-03-31", 100000), ("2026-04-30", 100000), ("2026-05-31", 100000)])
        self.assertEqual([self.cost("6310", f"2026-0{m}") for m in (3, 4, 5, 6)], [100000, 100000, 100000, 0])
        self.assertEqual(self.bal("1730", "2026-05-31"), 900000)
        self.assertEqual(self.plan("book")["count"], 0)                   # nothing twice
        e = self.b.entry_out(r["booked"][0]["entry_id"])
        self.assertEqual(e["documents"][0]["ref"], "plan:1#2026-03")

    def test_a_month_does_not_close_without_its_part(self):
        e = self.pay("2026-01-12", "6310", 1200000, "Försäkring")
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        c, x = self.check("2026-01")
        self.assertEqual((c["ready"], c["blocking"]), (False, ["plans_booked"]))
        self.assertEqual(x["plans_booked"]["fix"]["args"], {"action": "book", "month": "2026-01"})
        self.refused("PLANS_LEFT", self.do, "close_accounting_period", month="2026-01")
        self.refused("PLANS_LEFT", self.close, "2026-03")
        self.do(x["plans_booked"]["fix"]["tool"], **x["plans_booked"]["fix"]["args"])
        self.do("close_accounting_period", month="2026-01")
        self.plan("book", month="2026-03")
        self.assertEqual(self.close("2026-03")["closed"], ["2026-02", "2026-03"])

    def test_closed_months_are_caught_up_in_the_first_open_one(self):
        e = self.pay("2026-01-12", "6310", 1200000, "Försäkring")
        self.close("2026-04")
        p = self.plan("create", kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        self.assertEqual((p["catches_up"]["months"], p["catches_up"]["amount_cents"], p["catches_up"]["booked_in"]), (4, 400000, "2026-05"))
        self.plan("approve", "person", plan_id=p["id"])
        r = self.plan("book")["booked"]
        self.assertEqual([(x["date"], x["months"], x["amount_cents"]) for x in r], [("2026-05-31", ["2026-01", "2026-05"], 500000)])
        self.assertEqual(self.cost("6310", "2026-05"), 500000 - 1200000)
        self.assertEqual(self.bal("6310", "2026-05-31"), 500000)          # right for the year

    def test_already_on_the_balance_is_not_moved(self):
        e = self.pay("2026-02-01", "1710", 300000, "Hyra mars-maj")
        p = self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=3, start_month="2026-03", result_account="5010")
        self.assertNotIn("moved_first", p)
        self.plan("book")
        self.assertEqual((self.bal("1710", "2026-05-31"), self.cost("5010", "2026-04")), (0, 100000))
        self.assertEqual(self.plan("get", plan_id=p["id"])["status"], "done")

    def test_without_a_source_the_amount_must_lie_on_the_balance(self):
        self.refused("NOT_ON_THE_BALANCE", self.plan, "create", kind="prepaid_cost", name="X", result_account="6310", total_cents=100000, months=4, start_month="2026-06")
        self.pay("2026-02-01", "1730", 100000, "Försäkring")
        self.plan("create", kind="prepaid_cost", name="X", result_account="6310", total_cents=100000, months=4, start_month="2026-06")
        self.refused("NOT_ON_THE_BALANCE", self.plan, "create", kind="prepaid_cost", name="Y", result_account="6310", total_cents=100000, months=4, start_month="2026-06")

    def test_the_same_invoice_is_not_spread_twice(self):
        e = self.pay("2026-03-12", "6310", 1200000, "Försäkring")
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        self.refused("DUPLICATE", self.plan, "create", kind="prepaid_cost", source_voucher=e["voucher"], months=12, name="Igen")
        self.refused("SOURCE_DOES_NOT_FIT", self.plan, "create", kind="prepaid_cost", source_voucher=self.pay("2026-03-13", "6310", 50000)["voucher"], total_cents=60000, months=12)

    def test_income_invoiced_ahead(self):
        e = self.do("manage_journal_entry", action="create", description="Årsavtal support", entry_date="2026-04-01", documents=DOC, lines=[
            {"account_code": "1510", "debit_cents": 1500000}, {"account_code": "3001", "credit_cents": 1200000}, {"account_code": "2611", "credit_cents": 300000}])
        p = self.running(kind="prepaid_income", source_voucher=e["voucher"], months=12)
        self.assertEqual((p["result_account"], p["balance_account"], p["total_cents"]), ("3001", "2970", 1200000))
        self.plan("book")
        self.assertEqual([-self.cost("3001", m) for m in ("2026-04", "2026-05")], [100000, 100000])
        self.assertEqual((self.bal("2970", "2026-05-31"), self.bal("2611", "2026-05-31")), (-1000000, -300000))

    def test_the_parts_add_up_to_the_ore(self):
        e = self.pay("2026-01-12", "6310", 1000001, "Försäkring")
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=3)
        r = self.plan("book")["booked"]
        self.assertEqual(sum(x["amount_cents"] for x in r), 1000001)
        self.assertEqual(self.bal("1730", "2026-06-01"), 0)

    def test_a_voided_part_falls_due_again(self):
        e = self.pay("2026-04-12", "6310", 1200000, "Försäkring")
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        r = self.plan("book")["booked"]
        self.do("manage_journal_entry", action="void", entry_id=r[0]["entry_id"], reason="fel")
        self.assertEqual([(x["part"], x["month"]) for x in self.plan("get", plan_id=1)["due"]], [("part", "2026-04")])
        again = self.plan("book")["booked"]
        self.assertEqual(len(again), 1)
        self.assertNotEqual(again[0]["entry_id"], r[0]["entry_id"])
        self.assertEqual(self.bal("1730", "2026-06-30"), 1000000)

    def test_a_reversed_source_stops_the_booking_and_is_named(self):
        e = self.pay("2026-04-12", "6310", 1200000, "Försäkring")
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        self.do("manage_journal_entry", action="void", entry_id=e["id"], reason="fel")
        r = self.plan("book")
        self.assertEqual((r["count"], len(r["not_booked"])), (0, 1))
        self.assertIn("PLAN_SOURCE_REVERSED", [f["code"] for f in reports.check_books(self.b)["findings"]])

    def test_stopping_early(self):
        e = self.pay("2026-03-12", "6310", 1200000, "Försäkring")
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        self.plan("book")
        self.refused("REASON_REQUIRED", self.plan, "stop", plan_id=1)
        r = self.plan("stop", plan_id=1, reason="uppsagd", rest="now")
        self.assertEqual((r["status"], r["rest_booked"]["amount_cents"], self.bal("1730", "2026-06-30")), ("stopped", 900000, 0))
        self.assertEqual(self.check("2026-06")[1]["plans_booked"]["ok"], True)

    def test_stopping_and_leaving_the_rest(self):
        e = self.pay("2026-03-12", "6310", 1200000, "Försäkring")
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        self.plan("book", month="2026-03")
        r = self.plan("stop", plan_id=1, reason="uppsagd", month="2026-04")
        self.assertEqual(r["rest_left"], {"amount_cents": 1000000, "account": "1730", "note": r["rest_left"]["note"]})
        self.assertEqual([x["month"] for x in r["due"]], ["2026-04"])
        self.assertEqual(self.plan("book")["count"], 1)


class Accrued(Base):
    def test_a_cost_without_its_invoice_is_booked_and_turned_back(self):
        self.refused("MISSING", self.running, kind="accrued_cost", name="El maj", result_account="5020", total_cents=80000, start_month="2026-05")
        self.running(kind="accrued_cost", name="El maj", result_account="5020", total_cents=80000, start_month="2026-05", note="som april")
        r = self.plan("book")["booked"]
        self.assertEqual([(x["part"], x["date"]) for x in r], [("part", "2026-05-31"), ("reverse", "2026-06-01")])
        self.pay("2026-06-05", "5020", 83000, "El maj")
        self.assertEqual((self.cost("5020", "2026-05"), self.cost("5020", "2026-06"), self.bal("2990", "2026-06-05")), (80000, 3000, 0))

    def test_built_up_until_the_invoice_is_expected(self):
        self.running(kind="accrued_cost", name="Revision", result_account="6420", total_cents=600000, months=3, start_month="2026-02", reverse_month="2026-06", note="offert")
        self.plan("book")
        self.assertEqual([self.cost("6420", f"2026-0{m}") for m in (2, 3, 4, 5, 6)], [200000, 200000, 200000, 0, -600000])
        self.refused("BAD_MONTH", self.plan, "create", kind="accrued_cost", name="R", result_account="6420", total_cents=6, months=3, start_month="2026-02", reverse_month="2026-04", note="x")

    def test_the_turn_back_holds_the_next_month_until_booked(self):
        self.now = "2026-05-31"
        self.running(kind="accrued_income", name="Timmar maj", result_account="3001", total_cents=500000, start_month="2026-05", note="40 tim")
        self.assertEqual([x["part"] for x in self.plan("book")["booked"]], ["part"])
        self.now = "2026-07-02"
        self.assertEqual(self.check("2026-06")[0]["blocking"][-1], "plans_booked")
        self.plan("book")
        self.assertEqual((-self.cost("3001", "2026-05"), -self.cost("3001", "2026-06"), self.bal("1790", "2026-06-30")), (500000, -500000, 0))


class Depreciation(Base):
    def test_a_computer_over_five_years(self):
        e = self.pay("2026-02-10", "1250", 6000000, "Dator")
        self.assertIn("Ask the person", self.refused("MISSING", self.plan, "create", kind="depreciation", source_voucher=e["voucher"]))
        p = self.running(kind="depreciation", source_voucher=e["voucher"], months=60)
        self.assertEqual((p["result_account"], p["balance_account"], p["month_cents"]), ("7835", "1259", 100000))
        self.plan("book")
        self.assertEqual((self.bal("1259", "2026-05-31"), self.cost("7835", "2026-04")), (-400000, 100000))
        self.refused("DUPLICATE", self.plan, "create", kind="depreciation", source_voucher=e["voucher"], months=36, name="Igen")

    def test_an_asset_from_the_opening_balances_and_what_does_not_wear_out(self):
        self.b.set_opening(2026, [{"account_code": "1220", "amount_cents": 3000000}, {"account_code": "1229", "amount_cents": -1000000}, {"account_code": "1130", "amount_cents": 9000000},
                                  {"account_code": "2081", "amount_cents": -61000000}], "person")
        self.assertEqual([w["account_code"] for w in monthend.not_written_down(self.b, "2026-05-31")], ["1220"])
        self.refused("MORE_THAN_THE_ASSET", self.plan, "create", kind="depreciation", asset_account="1220", name="Maskin", total_cents=2500000, months=20, start_month="2026-01")
        self.refused("NOT_DEPRECIATED", self.plan, "create", kind="depreciation", asset_account="1130", name="Mark", total_cents=100, months=20, start_month="2026-01")
        self.running(kind="depreciation", asset_account="1220", name="Maskin", total_cents=2000000, months=20, start_month="2026-01")
        self.assertEqual(monthend.not_written_down(self.b, "2026-05-31"), [])

    def test_sold_before_it_was_written_down(self):
        e = self.pay("2026-01-10", "1250", 6000000, "Dator")
        self.running(kind="depreciation", source_voucher=e["voucher"], months=60)
        self.plan("book")
        r = self.plan("stop", plan_id=1, reason="såld")
        self.assertEqual((r["rest_left"]["amount_cents"], r["rest_left"]["account"]), (5500000, "125x"))


class WhoDecides(Base):
    def setUp(self):
        super().setUp()
        self.b.set_settings({"approvals": "person"}, "person")

    def test_an_agent_proposes_and_the_person_approves(self):
        e = self.pay("2026-03-12", "6310", 1200000, "Försäkring")
        p = self.plan("create", kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        self.refused("HELD_FOR_PERSON", self.plan, "approve", plan_id=p["id"])
        self.refused("NOT_APPROVED", self.plan, "book", plan_id=p["id"])
        self.assertEqual(self.plan("book")["count"], 0)
        self.refused("PERSON_ONLY", self.do, "manage_book_settings", action="set", plan_approval="agent")
        self.assertIn("PLANS_TO_APPROVE", [f["code"] for f in reports.check_books(self.b)["findings"]])
        self.assertEqual(self.do("agent_context")["accrual_plans"]["to_approve"], 1)
        self.plan("delete", plan_id=p["id"])
        self.b.set_settings({"plan_approval": "agent"}, "person")
        self.assertEqual(self.plan("create", kind="prepaid_cost", source_voucher=e["voucher"], months=12)["status"], "active")
        self.refused("PLAN_IS_BOOKED", self.plan, "delete", plan_id=2)

    def test_where_agents_make_drafts_the_parts_are_drafts(self):
        e = self.pay("2026-05-12", "6310", 1200000, "Försäkring")
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        self.b.set_settings({"agent_posting": "draft"}, "person")
        r = self.plan("book")["booked"]
        self.assertTrue(r[0]["draft"])
        self.assertEqual(self.plan("book")["count"], 0)                    # a waiting draft stands for its part
        self.do("manage_journal_entry", action="delete", entry_id=r[0]["entry_id"])
        self.assertEqual(self.plan("book")["count"], 1)

    def test_creative_mode(self):
        e = self.pay("2026-05-12", "6310", 1200000, "Försäkring")
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], months=12)
        r = self.plan("book")["booked"][0]
        old, ledger.CREATIVE = ledger.CREATIVE, True
        try:
            self.refused("LINKED", self.do, "manage_journal_entry", action="update", entry_id=r["entry_id"], entry_date="2026-05-30")
            self.do("manage_journal_entry", action="delete", entry_id=r["entry_id"])
            self.assertEqual(self.plan("book")["count"], 1)
            self.b.start_over("person")
            self.assertEqual(self.plan("list")["plans"], [])
        finally:
            ledger.CREATIVE = old


class Checklist(Base):
    CSV = "Bokföringsdag;Text;Belopp;Saldo\n2026-05-04;HYRA;-5000,00;495000,00\n2026-05-28;AVGIFT;-100,00;494900,00\n"

    def test_the_bank(self):
        self.pay("2026-05-04", "5010", 500000, "Hyra maj")
        c, x = self.check("2026-05")
        self.assertEqual(c["blocking"], ["previous_month_closed"])        # a look, not a stop
        self.assertIn("bank_agrees", c["look_at"])
        self.assertEqual(x["bank_agrees"]["accounts"][0]["covered"], False)
        s = self.do("manage_bank_statement", action="add", csv=self.CSV)
        x = self.check("2026-05")[1]["bank_agrees"]
        self.assertEqual((x["ok"], x["accounts"][0]["difference_cents"], x["accounts"][0]["unbooked_rows"]), (False, 10000, 1))
        self.do("manage_bank_statement", action="book", statement_id=s["id"], bookings=[{"row": 2, "account_code": "6570"}])
        self.assertTrue(self.check("2026-05")[1]["bank_agrees"]["ok"])      # the statement ends the 28th, and nothing moved after
        self.pay("2026-05-30", "6110", 1000, "Papper")
        self.assertFalse(self.check("2026-05")[1]["bank_agrees"]["ok"])

    def test_the_tax_account(self):
        self.pay("2026-05-12", "1630", 100000, "Insättning skattekonto")
        x = self.check("2026-05")[1]["tax_account_agrees"]
        self.assertEqual((x["ok"], x["fix"]["args"]["account_code"]), (False, "1630"))

    def test_suppliers(self):
        self.pay("2026-01-05", "6110", 12500, "Kontorsbolaget 1", other="2440", reference="F1")
        self.pay("2026-05-05", "6110", 22500, "Kontorsbolaget 2", other="2440", reference="F2")
        x = self.check("2026-05")[1]["payables_known"]
        self.assertEqual((x["ok"], [i["amount_cents"] for i in x["items"]], x["open_cents"]), (False, [12500], 35000))
        self.pay("2026-05-20", "2440", 12500, "Betalt F1")
        x = self.check("2026-05")[1]["payables_known"]
        self.assertEqual((x["ok"], [i["amount_cents"] for i in x["items"]]), (True, [22500]))
        self.pay("2026-05-21", "2440", 99900, "Betalt utan faktura")
        x = self.check("2026-05")[1]["payables_known"]
        self.assertEqual((x["ok"], x["open_cents"], sum(i["amount_cents"] for i in x["items"])), (False, 22500 - 99900, 22500 - 99900))

    def test_a_cost_that_comes_every_month(self):
        for m in (1, 2, 3, 4):
            self.pay(f"2026-0{m}-03", "5010", 800000, f"Hyra {plans.SV_MONTHS[m - 1]}")
            self.pay(f"2026-0{m}-20", "6212", 40000, f"Telia 0{m}")
            self.pay(f"2026-0{m}-21", "6212", 30000, f"Bredband 0{m}")
        self.pay("2026-05-21", "6212", 30000, "Bredband 05")
        x = self.check("2026-05")[1]["usual_costs"]
        self.assertEqual([(u["account_code"], u["what"], u["usual_cents"]) for u in x["missing"]], [("5010", "Hyra april", 800000), ("6212", "Telia 04", 40000)])
        self.assertEqual(x["fix"]["args"]["kind"], "accrued_cost")
        self.assertNotIn("usual_costs", self.check("2026-02")[1])           # too early to know what is usual
        self.pay("2026-05-22", "6212", 40000, "Telia 05")
        self.pay("2026-05-03", "5010", 800000, "Hyra maj")
        self.assertTrue(self.check("2026-05")[1]["usual_costs"]["ok"])

    def test_a_cost_every_third_month(self):
        self.now = "2026-11-10"
        for m in ("01", "04", "07"):
            self.pay(f"2026-{m}-03", "5010", 2400000, "Hyra kvartal")
        x = self.check("2026-10")[1]["usual_costs"]
        self.assertEqual([(u["account_code"], u["how_often"]) for u in x["missing"]], [("5010", "every third month")])
        self.assertTrue(self.check("2026-09")[1]["usual_costs"]["ok"])

    def test_what_reaches_beyond_the_month(self):
        self.pay("2026-05-05", "6310", 1200000, "Trygg-Hansa")
        self.pay("2026-05-06", "5420", 900000, "Bokföringsprogram, årsavgift")
        self.pay("2026-05-07", "6310", 300000, "Liten försäkring")            # under 7 000 kr
        self.pay("2026-05-08", "5410", 1500000, "Skrivbord 2026-05-08")
        x = self.check("2026-05")[1]["accruals"]
        self.assertEqual([i["amount_cents"] for i in x["spread"]], [1200000, 900000])
        self.running(kind="prepaid_cost", source_voucher=x["spread"][0]["voucher"], months=12)
        self.assertEqual(len(self.check("2026-05")[1]["accruals"]["spread"]), 1)

    def test_what_was_booked_later_and_belongs_here(self):
        self.pay("2026-06-05", "6550", 1000000, "Konsult maj")
        self.assertEqual([i["what"] for i in self.check("2026-05")[1]["accruals"]["belongs_here"]], ["Konsult maj"])

    def test_set_aside_by_hand_and_forgotten(self):
        e = self.do("manage_journal_entry", action="create", description="Årspremie", entry_date="2026-05-05", documents=DOC, lines=[
            {"account_code": "6310", "debit_cents": 100000}, {"account_code": "1730", "debit_cents": 1100000}, {"account_code": "1930", "credit_cents": 1200000}])
        x = self.check("2026-05")[1]["accruals"]
        self.assertEqual((x["ok"], [(i["account_code"], i["amount_cents"]) for i in x["set_aside"]]), (False, [("1730", 1100000)]))
        p = self.running(**{k: v for k, v in x["fix"]["args"].items() if k != "action"} | {"months": 11})
        self.assertEqual((p["total_cents"], p["start_month"], p.get("moved_first")), (1100000, "2026-06", None))
        self.assertTrue(self.check("2026-05")[1]["accruals"]["ok"])
        self.now = "2026-08-02"
        self.plan("book")
        self.assertEqual([self.cost("6310", f"2026-0{m}") for m in (5, 6, 7)], [100000] * 3)
        self.assertTrue(self.check("2026-07")[1]["accruals"]["ok"])
        self.assertEqual(self.plan("create", kind="prepaid_cost", name="Utan start", source_voucher=self.do("manage_journal_entry", action="create", description="Hyra juli-sept", entry_date="2026-07-01",
            documents=[{"label": "h", "ref": "scan:h"}], lines=[{"account_code": "5010", "debit_cents": 1000}, {"account_code": "1710", "debit_cents": 2000}, {"account_code": "1930", "credit_cents": 3000}])["voucher"],
            months=2)["start_month"], "2026-08")
        self.assertEqual(e["voucher"], "A1")

    def test_vat_deducted_before_the_invoice(self):
        self.do("manage_journal_entry", action="create", description="Upplupen el", entry_date="2026-05-31", documents=DOC, lines=[
            {"account_code": "5020", "debit_cents": 200000}, {"account_code": "2640", "debit_cents": 50000}, {"account_code": "2990", "credit_cents": 250000}])
        x = self.check("2026-05")[1]["accruals"]
        self.assertEqual(([i["amount_cents"] for i in x["vat_ahead"]], [i["amount_cents"] for i in x["set_aside"]]), ([50000], [250000]))
        self.plan("create", kind="accrued_cost", name="El", result_account="5020", total_cents=200000, start_month="2026-05", note="avtal")
        self.b.set_settings({"plan_approval": "agent"}, "person")
        self.plan("approve", plan_id=1)
        self.plan("book")
        self.assertEqual(len(self.check("2026-05")[1]["accruals"]["set_aside"]), 1)   # the plan's own is not named

    def test_the_close_says_what_was_not_settled(self):
        self.pay("2026-01-05", "6110", 100, "x")
        self.close("2026-04")
        r = self.do("close_accounting_period", month="2026-05")
        self.assertIn("bank_agrees", [x["check"] for x in r["closed_with"]])
        self.assertEqual(r["report"]["args"], {"type": "month_report", "month": "2026-05"})


class Report(Base):
    def test_the_month_beside_the_others(self):
        for m, sale, rent in ((1, 1000000, 500000), (2, 1100000, 500000), (3, 1200000, 500000), (4, 2000000, 700000)):
            self.do("manage_journal_entry", action="create", description=f"Försäljning {m}", entry_date=f"2026-0{m}-15", documents=[{"label": "f", "ref": f"scan:s{m}"}],
                    lines=[{"account_code": "1930", "debit_cents": sale}, {"account_code": "3001", "credit_cents": sale}])
            self.pay(f"2026-0{m}-03", "5010", rent, f"Hyra {m}")
        r = self.do("accounting_reports", type="month_report", month="2026-04")
        rows = {x["key"]: x["amounts_cents"] for x in r["rows"]}
        self.assertEqual(rows["net_sales"], {"month": 2000000, "previous_month": 1200000, "year_to_date": 5300000})
        self.assertEqual(rows["net_result"], {"month": 1300000, "previous_month": 700000, "year_to_date": 3100000})
        self.assertEqual([(c["account_code"], c["difference_cents"]) for c in r["changes"]], [("3001", 900000), ("5010", -200000)])
        self.assertEqual(r["changes"][1]["because"][0]["what"], "Hyra 4")
        self.assertEqual((r["preliminary"], r["operating_margin_percent"]["month"], r["position_cents"]["bank_and_cash"]), (True, 65.0, 53100000))
        self.assertTrue(r["open_questions"])
        self.assertEqual(next(x for x in r["rows"] if x["key"] == "net_result")["in_kr"]["month"], "13 000,00 kr")
        self.assertEqual((r["position_in_kr"]["bank_and_cash"], r["changes"][1]["in_kr"]["difference"]), ("531 000,00 kr", "−2 000,00 kr"))

    def test_last_year(self):
        b = self.b
        self.now = "2027-02-10"
        self.pay("2026-01-03", "5010", 500000, "Hyra")
        self.pay("2027-01-03", "5010", 600000, "Hyra")
        rows = {x["key"]: x["amounts_cents"] for x in monthend.report(b, "2027-01")["rows"]}
        self.assertEqual(rows["external"], {"month": -600000, "previous_month": 0, "same_month_last_year": -500000, "year_to_date": -600000, "last_year_to_date": -500000})

    def test_an_empty_book(self):
        b = ledger.Book("tom", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.assertEqual(monthend.report(b)["rows"][0]["amounts_cents"], {"month": 0, "year_to_date": 0})
        monthend.checklist(b, "2026-01")


class YearEnd(Base):
    def test_the_parts_come_before_the_tax(self):
        import yearend
        self.now = "2027-01-10"
        e = self.pay("2026-10-12", "6310", 1200000, "Försäkring")
        c = {s["step"]: s for s in yearend.checklist(self.b, 2026)["steps"]}
        self.assertNotIn("plans_booked", c)
        self.assertEqual([x["voucher"] for x in c["accruals"]["maybe"]], [e["voucher"]])
        self.running(kind="prepaid_cost", source_voucher=e["voucher"], fiscal_year=2026, months=12)
        c = yearend.checklist(self.b, 2026)
        s = {s["step"]: s for s in c["steps"]}
        self.assertEqual((s["plans_booked"]["status"], s["plans_booked"]["fix"]["args"]["month"]), ("todo", "2026-12"))
        self.do("manage_accrual_plan", **s["plans_booked"]["fix"]["args"])
        s = {s["step"]: s for s in yearend.checklist(self.b, 2026)["steps"]}
        self.assertEqual(s["plans_booked"]["status"], "done")
        self.assertEqual((self.bal("6310", "2026-12-31"), self.bal("1730", "2026-12-31")), (300000, 900000))


if __name__ == "__main__":
    unittest.main()
