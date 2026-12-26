"""What a Hermes agent, given plain tasks in Swedish, showed the book got wrong or left unsaid."""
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
import tools  # noqa: E402
import vat_se  # noqa: E402
import yearend  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}


class Gaps(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("gaps", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.addCleanup(self.b.db.close)
        self.b.today = lambda: "2026-12-23"
        self.b.set_settings({"company_name": "Test AB", "org_number": "556677-8899", "legal_form": "AB", "vat_period": "yearly", "address": "Gatan 1",
                             "postal_code": "111 22", "city": "Stockholm", "vat_number": "SE556677889901", "registered_office": "Stockholm",
                             "bankgiro": "5050-1055"}, "person")
        self.call("manage_expense_person", action="create", name="Anna")

    def call(self, tool, **a):
        return T[tool](self.b, a, "a")

    def refused(self, code, tool, **a):
        with self.assertRaises(Refused) as e:
            self.call(tool, **a)
        self.assertEqual(e.exception.code, code, e.exception.message)
        return e.exception.message

    def x(self, **kw):
        return self.call("manage_expenses", **({"action": "create", "person": "Anna", "spent_on": "2026-10-14", "merchant": "Serverhotell GmbH", "purpose": "Server",
                                                "total_cents": 11900, "foreign_vat_cents": 1900, "reverse_charge": "eu_services"} | kw))

    def report(self):
        return self.call("generate_monthly_expense_report", person="Anna", date_from="2026-01-01", date_to="2026-12-01")["id"]

    def post(self, d, *lines, **kw):
        return self.call("manage_journal_entry", action="create", description="x " + d, entry_date=d, documents=[{"label": "u", "ref": "r" + d}],
                         lines=[{"account_code": a, ("debit_cents" if n > 0 else "credit_cents"): abs(n)} for a, n in lines], **kw)

    def invoice(self, issue=True):
        c = self.call("manage_customer", action="create", name="Kund AB", address="Gatan 2", postal_code="111 22", city="Stockholm")
        return self.call("manage_invoice", action="create", customer_id=c["id"], invoice_date="2026-12-23", issue=issue,
                         lines=[{"description": "Arbete", "quantity": 1, "unit_price_cents": 100000, "vat_rate": 25}])

    def codes(self):
        return {f["code"]: f for f in reports.check_books(self.b)["findings"]}

    # 1
    def test_an_invoice_paid_the_day_it_is_issued_is_no_duplicate(self):
        i = self.invoice()
        self.call("record_invoice_payment", invoice_id=i["id"], amount_cents=125000, paid_on="2026-12-23")
        self.assertNotIn("POSSIBLE_DUPLICATE", self.codes())

    def test_a_report_paid_back_the_day_it_is_approved_is_no_duplicate(self):
        self.x(spent_on="2026-12-23")
        r = self.call("generate_monthly_expense_report", person="Anna", month="2026-12")["id"]
        expenses.approve(self.b, "person", r)
        expenses.mark_paid(self.b, "person", r)
        self.assertNotIn("POSSIBLE_DUPLICATE", self.codes())

    def test_an_invoice_booked_by_hand_too_still_is(self):
        i = self.invoice()
        self.post("2026-12-23", ("1510", 125000), ("3001", -100000), ("2611", -25000), reference=str(i["number"]), allow_duplicate=True)
        self.assertIn("POSSIBLE_DUPLICATE", self.codes())

    # 2
    def test_the_vat_return_says_what_waits_to_be_booked(self):
        self.x()
        rid = self.report()
        self.invoice(issue=False)
        cov = vat_se.vat_return(self.b, "2026-01-01", "2026-12-31")["coverage"]
        self.assertFalse(cov["complete"])
        w = cov["warnings"][0]
        self.assertEqual((w["code"], w["expenses"], w["input_vat_cents"], w["reverse_charge_vat_cents"], w["invoice_drafts"], w["output_vat_cents"]),
                         ("NOT_BOOKED_YET", 1, 0, 2500, 1, 25000))
        expenses.approve(self.b, "person", rid)
        self.call("manage_invoice", action="delete", invoice_id=1)
        self.assertTrue(vat_se.vat_return(self.b, "2026-01-01", "2026-12-31")["coverage"]["complete"])

    def test_an_expense_without_vat_does_not_make_the_return_incomplete(self):
        self.call("manage_expenses", action="create", person="Anna", kind="mileage", distance_km=10, purpose="Kundbesök", spent_on="2026-12-01")
        self.assertTrue(vat_se.vat_return(self.b, "2026-01-01", "2026-12-31")["coverage"]["complete"])

    def test_it_waits_in_the_period_it_will_be_booked_in(self):
        self.post("2026-10-01", ("6570", 100), ("1930", -100))
        self.x()  # 14 October
        self.assertEqual(len(expenses.unbooked(self.b, "2026-10-01", "2026-10-31")), 1)
        self.call("close_accounting_period", through="2026-11")
        self.assertEqual(expenses.unbooked(self.b, "2026-10-01", "2026-10-31"), [])
        self.assertEqual(len(expenses.unbooked(self.b, "2026-12-01", "2026-12-31")), 1)

    def test_a_purchase_from_the_eu_that_waits_settles_the_date_of_the_yearly_return(self):
        self.post("2026-10-01", ("6570", 100), ("1930", -100))
        self.assertIn("set eu_trade yes or no", vat_se.deadlines(self.b, days=300)["note"])
        self.x()
        d = vat_se.deadlines(self.b, days=300)
        self.assertNotIn("set eu_trade yes or no", d["note"])
        self.assertEqual(d["deadlines"][0]["due_date"], "2027-02-26")

    # 3
    def test_the_month_names_what_happened_in_it_and_is_not_booked(self):
        self.post("2026-10-01", ("6570", 100), ("1930", -100))
        self.x()
        c = {x["check"]: x for x in reports.month_close_checklist(self.b, "2026-10")["checks"]}
        self.assertEqual((c["expenses_booked"]["ok"], c["expenses_booked"]["blocking"], c["invoices_issued"]["ok"]), (False, False, True))
        self.assertEqual(T[c["expenses_booked"]["fix"]["tool"]](self.b, c["expenses_booked"]["fix"]["args"], "a")["total"], 1)
        self.assertEqual(self.call("close_accounting_period", month="2026-10")["left_unbooked"]["expenses"], 1)

    # 4
    def test_the_number_on_the_invoice_is_kept_found_and_known_again(self):
        x = self.x(reference="084000123456")
        self.assertEqual(x["reference"], "084000123456")
        self.assertEqual(self.call("manage_expenses", action="list", search="000123456")["total"], 1)
        self.assertIn("same merchant and number", self.refused("DUPLICATE", "manage_expenses", action="create", person="Anna", merchant="serverhotell gmbh",
                      reference="084000123456", purpose="Server", spent_on="2026-10-20", total_cents=5000, account_code="5410"))
        self.x(reference="084000123456", merchant="Annan AB", spent_on="2026-10-15")

    def test_a_label_alone_is_kept_but_is_no_receipt(self):
        x = self.x(document={"label": "Faktura 77"})
        self.assertEqual(x["document"]["label"], "Faktura 77")
        self.assertIn("is not the receipt", x["warnings"][0])
        self.assertEqual(self.call("manage_expenses", action="list", search="Faktura 77", without_receipt=True)["total"], 1)

    # 5, 6
    def test_a_receipt_is_added_while_the_report_waits(self):
        x = self.x()
        rid = self.report()
        fix = self.codes()["EXPENSE_RECEIPT_MISSING"]["fix"]
        self.assertEqual([e["id"] for e in T[fix["tool"]](self.b, fix["args"], "a")["expenses"]], [x["id"]])
        u = self.call("manage_expenses", action="update", expense_id=x["id"], person="Anna", total_cents=11900, reference="F1", document={"url": "https://example.com/f1.pdf"})
        self.assertEqual((u["status"], u["reference"], u["report_id"]), ("submitted", "F1", rid))
        self.assertNotIn("EXPENSE_RECEIPT_MISSING", self.codes())
        for kw in ({"total_cents": 12000}, {"spent_on": "2026-10-15"}, {"merchant": "Annan AB"}, {"reverse_charge": "none", "account_code": "5410"}):
            self.refused("IN_REPORT", "manage_expenses", action="update", expense_id=x["id"], **kw)
        e = expenses.approve(self.b, "person", rid)["verification"]["id"]
        docs = self.b.entry_out(e)["documents"]
        self.assertEqual((docs[1]["url"], docs[1]["label"]), ("https://example.com/f1.pdf", "Kvitto Serverhotell GmbH F1 2026-10-14"))
        self.assertIn("expense_id and document", self.refused("EXPENSE_IS_FINAL", "manage_expenses", action="update", expense_id=x["id"], reference="F2"))

    def test_mileage_in_a_waiting_report_keeps_its_rate(self):
        x = self.call("manage_expenses", action="create", person="Anna", kind="mileage", distance_km=10, purpose="Kundbesök", spent_on="2026-11-01")
        self.report()
        expenses.set_rate(self.b, "person", "own_car", 3000)
        u = self.call("manage_expenses", action="update", expense_id=x["id"], purpose="Kundbesök i Uppsala")
        self.assertEqual((u["total_cents"], u["purpose"]), (2500, "Kundbesök i Uppsala"))

    def test_the_year_end_asks_for_receipts_missing_on_what_waits(self):
        self.x()
        s = {x["step"]: x for x in yearend.checklist(self.b, 2026)["steps"]}
        self.assertEqual((s["documents"]["status"], s["documents"]["receipts_missing"]), ("ask", 1))
        self.assertNotIn("not complete", s["vat_settled"]["text"])

    # 2026-12-26: 180 booked expenses without a receipt, and the year-end said every document was there
    def documents(self, **kw):
        return {x["step"]: x for x in yearend.checklist(self.b, 2026, **kw)["steps"]}["documents"]

    def test_a_booked_expense_without_a_receipt_is_still_missing_it(self):
        x = self.x()
        y = self.call("manage_expenses", action="create", person="Anna", spent_on="2026-10-20", merchant="Pappershandeln", purpose="Pärmar",
                      account_code="6110", total_cents=5000, vat_cents=1000, vat_rate=25)
        e = expenses.approve(self.b, "person", self.call("generate_monthly_expense_report", person="Anna", month="2026-10")["id"])["verification"]["id"]
        self.assertEqual((self.documents()["status"], self.documents()["receipts_missing"], self.documents()["count"]), ("ask", 2, 0))
        self.assertEqual(self.codes()["EXPENSE_RECEIPT_MISSING"]["count"], 2)
        month = {c["check"]: c for c in self.call("month_close_checklist", month="2026-10")["checks"]}["documents_attached"]
        self.assertEqual((month["ok"], month["blocking"], month["receipts_missing"], month["fix"]["tool"]), (False, False, 2, "manage_expenses"))
        self.assertIn("2 expense(s) lack their receipt", self.documents(confirmed=["documents"])["text"])
        # found later: the receipt goes on the verification, as that expense's; the month may be closed by then
        self.call("close_accounting_period", through="2026-10")
        u = self.call("manage_expenses", action="update", expense_id=x["id"], document={"ref": "scan:9"})
        self.assertEqual((u["document"]["ref"], u["verification"]["id"]), ("scan:9", e))
        self.call("manage_expenses", action="update", expense_id=x["id"], document={"ref": "scan:9"})  # again: nothing new
        self.assertEqual([(d["ref"], d.get("expense_id")) for d in self.b.entry_out(e)["documents"]][1:], [("scan:9", x["id"])])
        self.assertIn("scan:9", self.refused("DUPLICATE", "manage_expenses", action="update", expense_id=y["id"], document={"ref": "scan:9"}))
        self.assertEqual([r["id"] for r in self.call("manage_expenses", action="list", without_receipt=True)["expenses"]], [y["id"]])
        self.call("manage_expenses", action="update", expense_id=y["id"], document={"url": "https://example.com/p.pdf"})
        self.assertEqual(self.documents()["status"], "done")
        self.assertNotIn("EXPENSE_RECEIPT_MISSING", self.codes())
        self.assertFalse([w for w in self.call("list_expense_reports", report_id=u["report_id"])["warnings"] if w.startswith("No receipt")])
        # taken off the verification, it is missing again
        self.call("manage_journal_entry_document", action="remove", attachment_id=self.b.entry_out(e)["documents"][-1]["id"], reason="fel kvitto")
        self.assertEqual(self.documents()["receipts_missing"], 1)

    def test_receipts_put_on_the_verification_itself_count(self):
        x, _ = self.x(), self.call("manage_expenses", action="create", person="Anna", spent_on="2026-10-20", merchant="Pappershandeln", purpose="Pärmar",
                                   account_code="6110", total_cents=5000, vat_cents=1000, vat_rate=25)
        e = expenses.approve(self.b, "person", self.report())["verification"]["id"]
        self.call("manage_journal_entry_document", action="attach", entry_id=e, documents=[{"label": "Kvitto", "ref": "scan:1"}])
        self.assertEqual(self.documents()["receipts_missing"], 2)  # which of the two it is for is not said
        self.call("manage_expenses", action="update", expense_id=x["id"], document={"ref": "scan:1"})  # now it is
        self.assertEqual((self.documents()["receipts_missing"], len(self.b.entry_out(e)["documents"])), (1, 2))
        self.call("manage_journal_entry_document", action="attach", entry_id=e, documents=[{"label": "Kvitto", "ref": "scan:2"}])
        self.assertEqual(self.documents()["status"], "done")

    def test_a_receipt_that_came_later_stays_when_the_report_is_taken_back(self):
        x = self.x()
        rid = self.report()
        expenses.approve(self.b, "person", rid)
        self.call("manage_expenses", action="update", expense_id=x["id"], document={"ref": "scan:9"})
        ledger.CREATIVE = True
        self.addCleanup(setattr, ledger, "CREATIVE", False)
        self.call("approve_expense_report", report_id=rid, decision="reject", reason="om")
        got = self.call("manage_expenses", action="get", expense_id=x["id"])
        self.assertEqual((got["status"], got["document"]["ref"]), ("unreported", "scan:9"))

    # 7
    def test_many_months_close_in_one_call_or_none(self):
        self.post("2026-01-10", ("6570", 100), ("1930", -100))
        self.b.set_settings({"agent_posting": "draft"}, "person")
        d = self.post("2026-05-10", ("6570", 100), ("1930", -100))
        self.assertIn("2026-05 (1)", self.refused("DRAFTS_LEFT", "close_accounting_period", through="2026-11"))
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM periods")[0], 0)
        self.call("manage_journal_entry", action="delete", entry_id=d["id"])
        self.refused("NOT_ENDED", "close_accounting_period", through="2026-12")
        self.refused("BAD_ARGS", "close_accounting_period", through="2026-11", month="2026-01")
        r = self.call("close_accounting_period", through="2026-11")
        self.assertEqual((len(r["closed"]), r["closed"][0], r["closed"][-1]), (11, "2026-01", "2026-11"))
        self.refused("NOTHING_TO_CLOSE", "close_accounting_period", through="2026-11")
        self.refused("MISSING", "close_accounting_period")


if __name__ == "__main__":
    unittest.main()
