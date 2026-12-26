"""CREATIVE_MODE: posted verifications can be changed and deleted, months reopened, an SIE imported again; off, none of it."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

import ledger  # noqa: E402
import reports  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

JE = {t[0]: t[1] for t in tools.TOOLS}["manage_journal_entry"]
LINES = [{"account_code": "6540", "debit_cents": 10000}, {"account_code": "1930", "credit_cents": 10000}]


class TestMode(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("tm", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.addCleanup(setattr, ledger, "CREATIVE", False)

    def test_off_a_posted_verification_stays(self):
        ledger.CREATIVE = False
        e = self.b.create_entry("hermes", "Licens", "2026-11-03", LINES)
        with self.assertRaises(Refused) as r:
            JE(self.b, {"action": "delete", "entry_id": e["id"]}, "hermes")
        self.assertEqual(r.exception.code, "POSTED_IS_FINAL")
        self.assertNotIn("creative_mode", tools.t_context(self.b, {}, "hermes"))
        self.assertNotIn("CREATIVE_MODE", {f["code"] for f in reports.check_books(self.b)["findings"]})

    def test_on_it_is_deleted_logged_and_the_guards_come_back(self):
        ledger.CREATIVE = True
        e = self.b.create_entry("hermes", "Licens", "2026-11-03", LINES, documents=[{"label": "Kvitto", "ref": "scan:9"}])
        out = JE(self.b, {"action": "delete", "entry_id": e["id"], "reason": "test"}, "hermes")
        self.assertEqual((out["deleted"], out["voucher"]), (e["id"], e["voucher"]))
        self.assertIsNone(self.b.q1("SELECT 1 FROM entries WHERE id=?", (e["id"],)))
        self.assertIsNone(self.b.q1("SELECT 1 FROM lines WHERE entry_id=?", (e["id"],)))
        h = self.b.q1("SELECT action, by FROM history WHERE action='posted_deleted'")
        self.assertEqual(tuple(h), ("posted_deleted", "hermes"))
        names = {r[0] for r in self.b.q("SELECT name FROM sqlite_master WHERE type='trigger'")}
        self.assertTrue({"posted_is_final_delete", "posted_lines_delete"} <= names)
        self.assertIn("creative_mode", tools.t_context(self.b, {}, "hermes"))
        self.assertIn("CREATIVE_MODE", {f["code"] for f in reports.check_books(self.b)["findings"]})
        # the database itself still refuses a delete that does not go through delete_posted
        e2 = self.b.create_entry("hermes", "Licens", "2026-11-04", LINES)
        with self.assertRaises(Refused):
            with self.b.tx() as db:
                db.execute("DELETE FROM entries WHERE id=?", (e2["id"],))

    def test_on_what_still_holds(self):
        ledger.CREATIVE = True
        e = self.b.create_entry("hermes", "Licens", "2026-11-03", LINES)
        v = self.b.void_entry(e["id"], "hermes", "2026-11-05")
        with self.assertRaises(Refused) as r:
            self.b.delete_posted(e["id"], "hermes")
        self.assertEqual(r.exception.code, "LINKED")
        self.b.delete_posted(v["id"], "hermes")  # the reversal first, then the original
        self.assertIsNone(self.b.entry(e["id"])["reversed_by_id"])
        self.b.delete_posted(e["id"], "hermes")
        e3 = self.b.create_entry("hermes", "Licens", "2026-10-03", LINES)
        self.b.close_month("2026-10", "person")
        with self.assertRaises(Refused) as r:
            self.b.delete_posted(e3["id"], "hermes")
        self.assertEqual(r.exception.code, "PERIOD_CLOSED")


if __name__ == "__main__":
    unittest.main()


class Creative(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("cr", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.addCleanup(setattr, ledger, "CREATIVE", False)

    def test_a_posted_verification_is_changed_in_place_and_logged(self):
        ledger.CREATIVE = False
        e = self.b.create_entry("hermes", "Licens", "2026-11-03", LINES)
        with self.assertRaises(Refused):
            JE(self.b, {"action": "update", "entry_id": e["id"], "description": "x"}, "hermes")
        ledger.CREATIVE = True
        out = JE(self.b, {"action": "update", "entry_id": e["id"], "description": "Licens Adobe", "entry_date": "2026-10-15",
                          "lines": [{"account_code": "5420", "debit_cents": 8000}, {"account_code": "2641", "debit_cents": 2000},
                                    {"account_code": "1930", "credit_cents": 10000}], "reason": "kvitto hittat i mejlen"}, "hermes")
        self.assertEqual((out["status"], out["voucher"], out["date"]), ("posted", e["voucher"], "2026-10-15"))
        self.assertEqual(sorted(out["changed"]), ["description", "entry_date", "lines"])
        h = self.b.q1("SELECT detail FROM history WHERE action='posted_edited'")[0]
        self.assertIn("6540", h)  # what it was is kept
        names = {r[0] for r in self.b.q("SELECT name FROM sqlite_master WHERE type='trigger'")}
        self.assertTrue(set(ledger.GUARDS) <= names)
        with self.assertRaises(Refused):  # still balanced
            JE(self.b, {"action": "update", "entry_id": e["id"], "lines": [{"account_code": "5420", "debit_cents": 1},
                                                                           {"account_code": "1930", "credit_cents": 2}]}, "hermes")
        # moved into another fiscal year it takes that year's next number
        moved = JE(self.b, {"action": "update", "entry_id": e["id"], "entry_date": "2025-12-30"}, "hermes")
        self.assertEqual((moved["fiscal_year"] if "fiscal_year" in moved else 2025, moved["voucher"]), (2025, "A1"))

    def test_an_agent_reopens_a_month_in_creative_mode(self):
        ledger.CREATIVE = True
        self.b.create_entry("hermes", "Licens", "2026-10-03", LINES)
        self.b.close_month("2026-10", "person")
        T = {t[0]: t[1] for t in tools.PERSON_TOOLS}
        T["reopen_accounting_period"](self.b, {"month": "2026-10", "reason": "hittade kvitton"}, "hermes")
        self.assertIsNone(self.b.q1("SELECT 1 FROM periods WHERE month='2026-10'"))

    def test_sie_replace_starts_over(self):
        import base64
        sie_text = ("#FLAGGA 0\r\n#SIETYP 4\r\n#FNAMN \"Test AB\"\r\n#RAR 0 20260101 20261231\r\n"
                    "#IB 0 1930 1000.00\r\n#IB 0 2081 -1000.00\r\n"
                    "#VER \"A\" \"1\" 20260205 \"Hyra\"\r\n{\r\n#TRANS 5010 {} 500.00\r\n#TRANS 1930 {} -500.00\r\n}\r\n")
        c = base64.b64encode(sie_text.encode("cp437")).decode()
        IMP = {t[0]: t[1] for t in tools.TOOLS}["import_sie_file"]
        ledger.CREATIVE = False
        IMP(self.b, {"content_base64": c, "dry_run": False}, "hermes")
        with self.assertRaises(Refused):
            IMP(self.b, {"content_base64": c, "dry_run": False, "replace": True}, "hermes")
        ledger.CREATIVE = True
        self.b.create_entry("hermes", "Extra", "2026-03-01", LINES)
        self.b.close_month("2026-01", "person")
        self.b.close_month("2026-02", "person")
        dry = IMP(self.b, {"content_base64": c, "replace": True}, "hermes")
        self.assertEqual(dry["replace"]["verifications_removed_first"], 2)
        out = IMP(self.b, {"content_base64": c, "dry_run": False, "replace": True}, "hermes")
        self.assertEqual((out["replaced"]["verifications_removed"], out["imported"]["verifications"]), (2, 1))
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM entries")[0], 1)
        self.assertIn("book_started_over", [r[0] for r in self.b.q("SELECT action FROM history")])


class CreativeAgentDoesItAll(unittest.TestCase):
    """Nothing waits for a person in creative mode, whatever the book's own choices say; off, they apply again."""

    def setUp(self):
        self.addCleanup(setattr, ledger, "CREATIVE", False)
        self.addCleanup(setattr, tools, "UNLOCK", tools.UNLOCK)
        tools.UNLOCK = set()  # creative mode alone is enough
        ledger.CREATIVE = True
        self.b = ledger.Book("all", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.b.today = lambda: "2026-12-26"
        self.do("manage_expense_person", action="create", name="Anna Ek")

    def do(self, tool, **a):
        return tools.RUN[tool](self.b, a, "hermes")

    def report(self, total=50000):
        self.do("manage_expenses", action="create", person="Anna Ek", spent_on="2026-12-03", merchant="Butiken", purpose="Tangentbord",
                account_code="5410", total_cents=total, vat_cents=total // 5, vat_rate=25)
        out = self.do("generate_monthly_expense_report", person="Anna Ek", month="2026-12")
        return out.get("id") or out["report"]["id"]

    def test_the_agent_approves_whatever_the_settings_say(self):
        for how, total in (("chat", 50000), ("person", 60000)):
            self.b.set_settings({"approvals": how, "expense_approval": how, "agent_posting": "draft"}, "person")
            rid = self.report(total)
            out = self.do("approve_expense_report", report_ids=[rid])
            self.assertEqual((out["done"], out["reports"][0]["status"]), (1, "approved"))
            self.assertEqual(self.b.q1("SELECT status FROM entries ORDER BY id DESC")[0], "posted")
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM approvals")[0], 0)
        self.assertEqual(self.do("manage_journal_entry", action="create", description="Licens", entry_date="2026-12-04", lines=LINES)["status"], "posted")
        c = self.do("agent_context")
        self.assertTrue(c["approvals"]["expense reports"].startswith("agent"))
        self.assertTrue(c["agent_posting"].startswith("direct"))
        self.assertIn("without a question", c["creative_mode"])

    def test_a_question_from_before_does_not_stand_in_the_way(self):
        import approvals
        ledger.CREATIVE = False
        self.b.set_settings({"approvals": "chat"}, "person")
        rid = self.report()
        with self.assertRaises(approvals.Waiting):
            self.do("approve_expense_report", report_id=rid)
        ledger.CREATIVE = True
        self.assertEqual(self.do("approve_expense_report", report_id=rid)["status"], "approved")
        self.assertEqual(self.do("person_approval", action="list")["waiting"], [])

    def test_a_booked_report_is_taken_back(self):
        rid = self.report()
        before = self.b.q1("SELECT COUNT(*) FROM entries")[0]
        self.do("approve_expense_report", report_id=rid)
        self.do("mark_expense_report_paid", report_id=rid, paid_on="2026-12-20")
        out = self.do("approve_expense_report", report_id=rid, decision="reject", reason="fel konto")
        self.assertEqual(len(out["removed"]), 2)
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM entries")[0], before)
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM expense_reports")[0], 0)
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM expenses WHERE report_id IS NULL")[0], 1)
        import expenses
        names = {r[0] for r in self.b.q("SELECT name FROM sqlite_master WHERE type='trigger'")}
        self.assertTrue(set(ledger.GUARDS + expenses.REPORT_GUARDS) <= names)
        ledger.CREATIVE = False  # off: booked is booked
        self.b.set_settings({"approvals": "agent"}, "person")
        rid = self.do("generate_monthly_expense_report", person="Anna Ek", month="2026-12")
        rid = rid.get("id") or rid["report"]["id"]
        self.do("approve_expense_report", report_id=rid)
        with self.assertRaises(Refused) as e:
            self.do("approve_expense_report", report_id=rid, decision="reject")
        self.assertEqual(e.exception.code, "ALREADY_APPROVED")

    def test_a_report_in_a_closed_month_is_not_taken_back(self):
        rid = self.report()
        self.do("approve_expense_report", report_id=rid)
        self.b.today = lambda: "2027-01-05"
        self.b.close_month("2026-12", "person")
        with self.assertRaises(Refused) as e:
            self.do("approve_expense_report", report_id=rid, decision="reject")
        self.assertEqual(e.exception.code, "PERIOD_CLOSED")
        self.assertEqual(self.do("list_expense_reports", report_id=rid)["status"], "approved")

    def test_the_agent_empties_the_book(self):
        import sqlite3
        rid = self.report()
        self.do("approve_expense_report", report_id=rid)
        self.do("mark_expense_report_paid", report_id=rid, paid_on="2026-12-20")
        self.report(70000)
        self.b.set_settings({"company_name": "Test AB", "org_number": "556677-8899", "legal_form": "AB", "address": "Gatan 1", "postal_code": "111 22",
                             "city": "Stockholm", "vat_number": "SE556677889901", "registered_office": "Stockholm", "bankgiro": "5050-1055"}, "person")
        c = self.do("manage_customer", action="create", name="Kund AB", address="Vägen 2", postal_code="222 33", city="Lund")
        inv = self.do("manage_invoice", action="create", customer_id=c["id"], lines=[{"description": "Arbete", "quantity": 1, "unit_price_cents": 100000, "vat_rate": 25}], issue=True)
        self.do("record_invoice_payment", invoice_id=inv["id"], paid_on="2026-12-22")
        self.b.close_month("2026-11", "person")
        os.makedirs(os.path.join(self.b.dir, "uploads"), exist_ok=True)
        open(os.path.join(self.b.dir, "uploads", "u1"), "w").close()
        said = self.b.q1("SELECT COUNT(*) FROM history")[0]
        last = self.b.q1("SELECT MAX(id) FROM entries")[0]
        with self.assertRaises(Refused):
            self.b.start_over("hermes")
        dry = self.do("empty_book")
        self.assertEqual((dry["would_remove"]["entries"], dry["would_remove"]["invoices"], dry["would_remove"]["expense_reports"]), (4, 1, 2))
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM entries")[0], 4)  # a dry run takes nothing
        out = self.do("empty_book", dry_run=False, reason="börja om")
        self.assertEqual(out["removed"], dry["would_remove"])
        self.assertEqual(self.b.holdings(), {})
        self.assertEqual(os.listdir(os.path.join(self.b.dir, "uploads")), [])
        self.assertEqual(self.b.setting("company_name"), "Test AB")
        self.assertGreater(self.b.q1("SELECT COUNT(*) FROM accounts")[0], 1000)
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM history")[0], said + 1)
        e = self.b.create_entry("hermes", "Licens", "2026-11-03", LINES)  # numbers begin again, ids do not
        self.assertEqual((e["voucher"], e["id"] > last), ("A1", True))
        with self.assertRaises(sqlite3.IntegrityError):  # and the guards are back
            self.b.db.execute("DELETE FROM entries")
        ledger.CREATIVE = False
        for dry_run in (True, False):
            with self.assertRaises(Refused) as r:
                self.do("empty_book", dry_run=dry_run)
            self.assertEqual(r.exception.code, "CREATIVE_ONLY")

    def test_emptying_knows_every_table(self):
        names = {r[0] for r in self.b.q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        self.assertEqual(names, set(ledger.EMPTIED) | set(ledger.STAYS))


class CreativePerBook(unittest.TestCase):
    def test_the_env_names_the_books(self):
        cases = {"true": (True, set()), "all": (True, set()), "false": (False, set()), "": (False, set()),
                 "main": (False, {"main"}), " main, demo ": (False, {"main", "demo"})}
        for raw, want in cases.items():
            with mock.patch.dict(os.environ, {"CREATIVE_MODE": raw, "ALLOW_DELETE_POSTED": ""}):
                got = ledger._creative_env()
            self.assertEqual((got[0], set(got[1])), want, raw)

    def test_only_the_named_book_is_creative(self):
        self.addCleanup(setattr, ledger, "CREATIVE_BOOKS", frozenset())
        ledger.CREATIVE, ledger.CREATIVE_BOOKS = False, frozenset({"main"})
        d = tempfile.mkdtemp()
        main = ledger.Book("main", path=os.path.join(d, "m", "book.sqlite"))
        real = ledger.Book("liteit", path=os.path.join(d, "l", "book.sqlite"))
        self.assertTrue(main.creative)
        self.assertFalse(real.creative)
        for b in (main, real):
            b.create_entry("hermes", "Licens", "2026-11-03", LINES)
        JE(main, {"action": "delete", "entry_id": 1}, "hermes")
        with self.assertRaises(Refused):
            JE(real, {"action": "delete", "entry_id": 1}, "hermes")
        with self.assertRaises(Refused):
            JE(real, {"action": "update", "entry_id": 1, "description": "x"}, "hermes")
        CTX = {t[0]: t[1] for t in tools.TOOLS}["agent_context"]
        self.assertIn("creative_mode", CTX(main, {}, "hermes"))
        self.assertNotIn("creative_mode", CTX(real, {}, "hermes"))


class NextDeadlines(unittest.TestCase):
    def test_a_yearly_vat_return_is_reported_however_far_ahead(self):
        b = ledger.Book("nd", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        b.set_settings({"vat_period": "yearly", "legal_form": "AB", "company_name": "X AB"}, "person")
        b.create_entry("hermes", "Licens", b.today(), LINES)
        nd = tools.t_context(b, {}, "hermes")["next_deadlines"]
        kinds = {d["kind"] for d in nd}
        self.assertIn("vat_return", kinds)
        self.assertTrue(any(d["label"].startswith("Momsdeklaration helår") for d in nd))
        self.assertIn("income_tax_return", kinds)
