"""Approving in the chat: the agent asks, the person answers, and exactly what was asked is done."""
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import approvals  # noqa: E402
import ledger  # noqa: E402
import mailer  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

T = tools.RUN


class Chat(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "book.sqlite")
        self.b = ledger.Book("chat", path=self.path)
        self.addCleanup(self.b.db.close)
        self.b.today = lambda: "2026-12-23"
        self.b.set_settings({"company_name": "Test AB", "org_number": "556677-8899", "legal_form": "AB", "address": "Gatan 1", "postal_code": "111 22", "city": "Stockholm",
                             "vat_number": "SE556677889901", "registered_office": "Stockholm", "bankgiro": "5050-1055"}, "person")
        self.now = 1000.0
        clock = mock.patch.object(approvals.time, "time", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        old = tools.UNLOCK
        tools.UNLOCK = set()
        self.addCleanup(lambda: setattr(tools, "UNLOCK", old))
        self.do("manage_expense_person", action="create", name="Anna")

    def do(self, tool, caller="hermes", **a):
        return T[tool](self.b, a, caller)

    def asked(self, tool, **a):
        with self.assertRaises(approvals.Waiting) as e:
            self.do(tool, **a)
        self.assertFalse(e.exception.result["done"])
        return e.exception.result

    def refused(self, code, tool, **a):
        with self.assertRaises(Refused) as e:
            self.do(tool, **a)
        self.assertEqual(e.exception.code, code, e.exception.message)
        return e.exception.message

    def yes(self, *ids, said="ja, godkänn", **kw):
        self.now += 60
        return self.do("person_approval", **({"action": "yes", "ids": list(ids), "person": "Magnus", "said": said} | kw))

    def report(self, month="2026-12", n=2):
        for i in range(n):
            self.do("manage_expenses", action="create", person="Anna", spent_on=f"{month}-0{i + 1}", merchant="Clas", purpose="Kabel", account_code="5410",
                    total_cents=12500 * (i + 1), vat_cents=2500 * (i + 1), reference=f"{month}{i}")
        return self.do("generate_monthly_expense_report", person="Anna", month=month)["id"]

    def test_a_new_book_asks_in_the_chat_and_books_on_the_yes(self):
        r = self.report()
        a = self.asked("approve_expense_report", report_id=r)["ask"][0]
        for part in ("Anna december 2026", "2 utlägg", "375,00 kr", "2 saknar kvitto"):
            self.assertIn(part, a["question"])
        self.assertEqual(self.do("list_expense_reports", report_id=r)["status"], "submitted")
        self.assertEqual(self.asked("approve_expense_report", report_id=r)["ask"][0]["id"], a["id"])  # the same question
        out = self.yes(a["id"])
        self.assertTrue(out["done"], out)
        rep = self.do("list_expense_reports", report_id=r)
        self.assertEqual((rep["status"], rep["approved_by"]), ("approved", "Magnus via hermes"))
        self.assertEqual({k: rep["approval"][k] for k in ("person", "said", "agent")}, {"person": "Magnus", "said": "ja, godkänn", "agent": "hermes"})
        self.assertIn("NOT_WAITING", self.yes(a["id"])["results"][0]["error"])

    def test_one_yes_for_several(self):
        ids = [self.report(m) for m in ("2026-10", "2026-11", "2026-12")]
        q = self.asked("approve_expense_report", report_ids=ids)["ask"]
        self.assertEqual(len(q), 3)
        self.assertEqual(self.yes(*[x["id"] for x in q])["answered"], 3)
        self.assertEqual(len(self.do("list_expense_reports", status="to_pay")["reports"]), 3)

    def test_the_yes_covers_only_what_was_shown(self):
        r = self.report()
        a = self.asked("approve_expense_report", report_id=r)["ask"][0]
        self.do("approve_expense_report", report_id=r, decision="reject", reason="fel konto")
        x = self.do("manage_expenses", action="list")["expenses"][0]["id"]
        self.do("manage_expenses", action="update", expense_id=x, total_cents=99900)
        r2 = self.do("generate_monthly_expense_report", person="Anna", month="2026-12")["id"]
        self.assertEqual(self.yes(a["id"])["results"][0]["error"].split(":")[0], "CHANGED")
        self.assertEqual(self.do("list_expense_reports", report_id=r2)["status"], "submitted")

    def test_a_receipt_added_meanwhile_does_not_undo_the_question(self):
        r = self.report(n=1)
        a = self.asked("approve_expense_report", report_id=r)["ask"][0]
        x = self.do("manage_expenses", action="list")["expenses"][0]["id"]
        self.do("manage_expenses", action="update", expense_id=x, document={"ref": "scan:9"})
        self.assertTrue(self.yes(a["id"])["done"])

    def test_an_agent_cannot_answer_itself_at_once(self):
        a = self.asked("approve_expense_report", report_id=self.report())["ask"][0]
        args = {"action": "yes", "ids": [a["id"]], "person": "Magnus", "said": "godkänn allt"}
        self.refused("TOO_SOON", "person_approval", **args)
        self.now += 60
        self.refused("MISSING", "person_approval", **(args | {"said": ""}))
        self.refused("MISSING", "person_approval", **(args | {"person": "hermes"}))
        self.now += approvals.KEPT
        self.assertIn("CHANGED", self.do("person_approval", **args)["results"][0]["error"])

    def test_a_no_is_kept_and_nothing_is_done(self):
        r = self.report()
        a = self.asked("approve_expense_report", report_id=r)["ask"][0]
        self.assertTrue(self.yes(a["id"], action="no", said="nej, vänta")["done"])
        self.assertEqual(self.do("list_expense_reports", report_id=r)["status"], "submitted")
        self.assertEqual(self.do("person_approval", action="list")["answered"][0]["said"], "nej, vänta")
        with self.assertRaises(sqlite3.IntegrityError):
            self.b.db.execute("UPDATE approvals SET said='ja'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.b.db.execute("DELETE FROM approvals")

    def test_settled_on_the_page_the_question_goes(self):
        r = self.report()
        self.asked("approve_expense_report", report_id=r)
        self.assertEqual(len(self.do("person_approval", action="list")["waiting"]), 1)
        self.do("approve_expense_report", caller="person", report_id=r)
        self.assertEqual(self.do("person_approval", action="list")["waiting"], [])

    def test_a_plan(self):
        e = self.do("manage_journal_entry", action="create", description="Försäkring", entry_date="2026-12-01", documents=[{"label": "u", "ref": "r1"}],
                    lines=[{"account_code": "6310", "debit_cents": 1200000}, {"account_code": "1930", "credit_cents": 1200000}])
        p = self.do("manage_accrual_plan", action="create", kind="prepaid_cost", source_voucher=e["voucher"], months=12, name="Försäkring")
        self.assertEqual(p["status"], "proposed")
        self.assertIn("12 månader från december 2026", p["ask"][0]["question"])
        self.assertTrue(self.yes(p["ask"][0]["id"])["done"])
        self.assertEqual(self.do("manage_accrual_plan", action="get", plan_id=p["id"])["status"], "active")

    def invoice(self, **kw):
        c = self.do("manage_customer", action="create", name="Kund AB", address="Gatan 2", postal_code="111 22", city="Stockholm", email="kund@example.com")
        return self.do("manage_invoice", action="create", customer_id=c["id"], invoice_date="2026-12-23",
                       lines=[{"description": "Arbete", "quantity": 1, "unit_price_cents": 100000, "vat_rate": 25}], **kw)

    def test_an_email_goes_when_the_person_says_so(self):
        i = self.invoice(issue=True)
        self.assertIn("not set up", self.do("manage_invoice", action="send", invoice_id=i["id"])["note"])
        with mock.patch.object(mailer, "status", lambda s: {"configured": True}), mock.patch.object(mailer, "send", return_value="<id>") as sent:
            q = self.do("manage_invoice", action="send", invoice_id=i["id"], message="Tack!")["ask"][0]
            self.assertIn("kund@example.com", q["question"])
            self.assertIn("Tack!", q["question"])
            sent.assert_not_called()
            self.do("manage_invoice", action="send", invoice_id=i["id"], message="Annat")
            self.assertIn("error", self.yes(q["id"])["results"][0])  # another text than the one shown
            q = self.do("manage_invoice", action="send", invoice_id=i["id"], message="Annat")["ask"][0]
            self.assertTrue(self.yes(q["id"])["done"])
            sent.assert_called_once()

    def test_where_agents_make_drafts(self):
        self.b.set_settings({"agent_posting": "draft"}, "person")
        lines = [{"account_code": "6570", "debit_cents": 5000}, {"account_code": "1930", "credit_cents": 5000}]
        e = self.do("manage_journal_entry", action="create", description="Bankavgift", entry_date="2026-12-01", lines=lines, documents=[{"label": "u", "ref": "r1"}])
        q = self.asked("post_journal_entry", entry_id=e["id"])["ask"][0]
        self.assertIn("6570 debet 50,00 kr", q["question"])
        self.assertTrue(self.yes(q["id"])["done"])
        self.assertEqual(self.b.entry(e["id"])["status"], "posted")
        with self.assertRaises(approvals.Waiting) as w:
            self.invoice(issue=True)
        self.assertIn("Kund AB: 1 250,00 kr", w.exception.result["ask"][0]["question"])
        self.assertTrue(self.yes(w.exception.result["ask"][0]["id"])["done"])
        q = self.asked("record_invoice_payment", invoice_id=w.exception.result["draft_invoice_id"], paid_on="2026-12-23")["ask"][0]
        self.assertTrue(self.yes(q["id"])["done"])
        self.assertEqual(self.do("manage_invoice", action="list")["invoices"][0]["state"], "paid")

    def test_a_closed_month(self):
        self.do("manage_journal_entry", action="create", description="x", entry_date="2026-01-05", documents=[{"label": "u", "ref": "r1"}],
                lines=[{"account_code": "6570", "debit_cents": 5000}, {"account_code": "1930", "credit_cents": 5000}])
        self.do("close_accounting_period", month="2026-01")
        q = self.asked("reopen_accounting_period", month="2026-01", reason="glömd faktura")["ask"][0]
        self.assertIn("januari 2026", q["question"])
        self.assertTrue(self.yes(q["id"])["done"])
        self.b.set_settings({"approvals": "person"}, "person")
        self.do("close_accounting_period", month="2026-01")
        self.refused("PERSON_ONLY", "reopen_accounting_period", month="2026-01", reason="x")

    def test_the_other_ways(self):
        r = self.report()
        self.refused("PERSON_ONLY", "manage_book_settings", action="set", approvals="agent")
        self.b.set_settings({"approvals": "person"}, "person")
        self.assertIn("under Inställningar", self.refused("HELD_FOR_PERSON", "approve_expense_report", report_id=r))
        self.refused("PERSON_ONLY", "manage_book_settings", action="set", approvals="chat")
        tools.UNLOCK = set(tools.LOCKS)
        self.assertIn("expense_approval: 'chat'", self.refused("HELD_FOR_PERSON", "approve_expense_report", report_id=r))
        self.do("manage_book_settings", action="set", expense_approval="agent")  # one kind may differ
        self.assertEqual(approvals.modes(self.b), {"expense_approval": "agent", "plan_approval": "person", "invoice_sending": "person"})
        self.assertEqual(self.do("approve_expense_report", report_id=r)["status"], "approved")

    def test_a_book_from_before_keeps_its_ways(self):
        db = sqlite3.connect(self.path)
        db.execute("DELETE FROM settings WHERE key='approvals'")
        db.execute("UPDATE settings SET value='person' WHERE key IN ('expense_approval', 'invoice_sending')")
        db.execute("UPDATE settings SET value='agent' WHERE key='plan_approval'")
        db.commit()
        db.close()
        b = ledger.Book("chat", path=self.path)
        self.addCleanup(b.db.close)
        self.assertEqual(approvals.modes(b), {"expense_approval": "person", "plan_approval": "agent", "invoice_sending": "person"})
        b.set_settings({"approvals": "chat"}, "person")
        self.assertEqual(approvals.modes(b)["expense_approval"], "chat")

    def test_over_mcp_a_question_is_no_error(self):
        import server
        r = self.report()
        res, bad = server.call(T["approve_expense_report"], "approve_expense_report", {"report_id": r}, "hermes", self.b)
        self.assertFalse(bad)
        self.assertEqual(json.loads(tools.dumps(res))["ask"][0]["id"], 1)


if __name__ == "__main__":
    unittest.main()
