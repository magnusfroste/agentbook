"""Expenses: recorded from receipts, gathered per person, approved and booked against 2820, paid back."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())

import ledger  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

AGENT = "hermes"


def call(book, name, args, caller=AGENT):
    fn = {t[0]: t[1] for t in tools.TOOLS}[name]
    return fn(book, args, caller)


def balance(book, code):
    return book.q1("SELECT COALESCE(SUM(l.debit_cents - l.credit_cents), 0) FROM lines l JOIN entries e ON e.id=l.entry_id "
                   "WHERE e.status='posted' AND l.account_code=?", (code,))[0]


class Expenses(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.book = ledger.Book("x", path=os.path.join(self.dir, "book.sqlite"))
        self.book.set_settings({"company_name": "Test AB", "legal_form": "AB", "approvals": "person"}, "person")
        self.anna = call(self.book, "manage_expense_person", {"action": "create", "name": "Anna Andersson"})

    def add(self, **kw):
        a = {"action": "create", "person": "anna andersson", "spent_on": "2026-11-03", "merchant": "SJ",
             "purpose": "Tåg till kund i Göteborg", "account_code": "5810", "total_cents": 106000, "vat_cents": 6000,
             "vat_rate": 6, "document": {"ref": "scan:41"}} | kw
        return call(self.book, "manage_expenses", a)

    def test_a_first_name_is_enough_when_there_is_one(self):
        self.assertEqual(self.add(person="Anna")["person"], "Anna Andersson")
        call(self.book, "manage_expense_person", {"action": "create", "name": "Anna Berg"})
        with self.assertRaises(Refused) as e:
            self.add(person="anna", spent_on="2026-11-04", document={})
        self.assertEqual(e.exception.code, "WHICH_PERSON")

    def test_a_month_is_reported_approved_booked_and_paid_back(self):
        self.add()
        lunch = self.add(merchant="Restaurang Kajen", purpose="Lunch med kund", account_code="6071", total_cents=56000,
                         vat_cents=6000, vat_rate=12, document={})
        self.assertTrue(any("receipt" in w for w in lunch["warnings"]))
        self.assertTrue(any("Representation" in w for w in lunch["warnings"]))
        call(self.book, "manage_expenses", {"action": "update", "expense_id": lunch["id"], "attendees": "Kim Kund, Kundbolaget",
                                           "document": {"ref": "scan:42"}})
        km = self.add(kind="mileage", distance_km=123.4, purpose="Bil till kund i Uppsala", account_code=None, merchant=None, document={})
        self.assertEqual((km["total_cents"], km["account_code"]), (30850, "7331"))  # 12.34 mil × 25 kr
        self.add(spent_on="2026-12-01", document={"ref": "scan:43"})  # another month: stays out
        findings = {f["code"] for f in tools.reports.check_books(self.book)["findings"]}
        self.assertNotIn("EXPENSE_RECEIPT_MISSING", findings)

        rep = call(self.book, "generate_monthly_expense_report", {"person": "Anna Andersson", "month": "2026-11"})
        self.assertEqual((rep["expenses"], rep["total_cents"], rep["status"]), (3, 106000 + 56000 + 30850, "submitted"))
        self.assertEqual(rep["title"], "Utlägg Anna Andersson november 2026")
        with self.assertRaises(Refused) as r:
            call(self.book, "approve_expense_report", {"report_id": rep["id"]})
        self.assertEqual(r.exception.code, "HELD_FOR_PERSON")  # this book approves on the page
        with self.assertRaises(Refused):
            call(self.book, "manage_expense_rate", {"action": "set", "key": "own_car", "cents_per_mil": 9999})

        done = call(self.book, "approve_expense_report", {"report_id": rep["id"]}, caller=tools.PERSON)
        self.assertEqual(done["status"], "approved")
        self.assertTrue(done["verification"]["voucher"].startswith("U"))
        self.assertEqual(balance(self.book, "2820"), -192850)
        self.assertEqual(balance(self.book, "2641"), 12000)
        self.assertEqual(balance(self.book, "5810"), 100000)
        self.assertEqual(balance(self.book, "6071"), 50000)
        self.assertEqual(balance(self.book, "7331"), 30850)
        docs = [r[0] for r in self.book.q("SELECT ref FROM attachments WHERE entry_id=?", (done["verification"]["id"],))]
        self.assertEqual(sorted(docs), ["expense_report:%d" % rep["id"], "scan:41", "scan:42"])
        self.assertEqual(call(self.book, "manage_expense_person", {"action": "list"})["people"][0]["owed_cents"], 192850)

        # final: the expenses and the report hold, in the code and in the database
        with self.assertRaises(Refused):
            call(self.book, "manage_expenses", {"action": "update", "expense_id": lunch["id"], "total_cents": 1})
        with self.assertRaises(Refused) as r:
            with self.book.tx() as db:
                db.execute("UPDATE expenses SET total_cents=1 WHERE id=?", (lunch["id"],))
        self.assertEqual(r.exception.code, "EXPENSE_IS_FINAL")
        with self.assertRaises(Refused):
            call(self.book, "approve_expense_report", {"report_id": rep["id"], "decision": "reject"})

        paid = call(self.book, "mark_expense_report_paid", {"report_id": rep["id"], "paid_on": "2026-12-05"})
        self.assertEqual((paid["status"], paid["paid_via"]), ("paid", "bank"))
        self.assertEqual(balance(self.book, "2820"), 0)
        self.assertEqual(balance(self.book, "1930"), -192850)
        with self.assertRaises(Refused):
            call(self.book, "mark_expense_report_paid", {"report_id": rep["id"]})
        hist = [r[0] for r in self.book.q("SELECT action FROM history")]
        for a in ("expense_created", "expense_report_submitted", "expense_report_approved", "expense_report_paid"):
            self.assertIn(a, hist)

    def test_reject_sends_expenses_back_and_agents_approve_when_allowed(self):
        self.add()
        rep = call(self.book, "generate_monthly_expense_report", {"person_id": self.anna["id"], "year": 2026})
        call(self.book, "approve_expense_report", {"report_id": rep["id"], "decision": "reject", "reason": "fel belopp"})
        self.assertEqual(call(self.book, "manage_expenses", {"action": "list", "status": "unreported"})["total"], 1)
        e = call(self.book, "manage_expenses", {"action": "list"})["expenses"][0]
        call(self.book, "manage_expenses", {"action": "update", "expense_id": e["id"], "total_cents": 84800, "vat_cents": 4800})
        rep = call(self.book, "generate_monthly_expense_report", {"person": "Anna Andersson", "month": "2026-11"})
        self.book.set_settings({"expense_approval": "agent"}, "person")
        self.assertEqual(call(self.book, "approve_expense_report", {"report_id": rep["id"]})["status"], "approved")
        paid = call(self.book, "mark_expense_report_paid", {"report_id": rep["id"], "via": "salary"})
        self.assertIsNone(paid["payment"])
        self.assertEqual(balance(self.book, "2820"), -84800)  # the payroll clears it

    def test_what_is_refused(self):
        with self.assertRaises(Refused):
            self.add(account_code="1930")  # not a cost
        with self.assertRaises(Refused):
            self.add(vat_cents=50000)  # more VAT than 6 % can hold
        with self.assertRaises(Refused):
            self.add(purpose="")
        with self.assertRaises(Refused):
            self.add(person="Okänd")
        with self.assertRaises(Refused):
            call(self.book, "generate_monthly_expense_report", {"person": "Anna Andersson", "month": "2026-11"})
        with self.assertRaises(Refused):
            call(self.book, "manage_expense_person", {"action": "create", "name": "ANNA ANDERSSON"})

    def test_the_owner_of_an_enskild_firma_puts_in_own_money(self):
        self.book.set_settings({"legal_form": "EF"}, "person")
        call(self.book, "manage_expense_person", {"action": "create", "name": "Ägaren", "kind": "owner"})
        self.add(person="Ägaren")
        rep = call(self.book, "generate_monthly_expense_report", {"person": "Ägaren", "month": "2026-11"})
        done = call(self.book, "approve_expense_report", {"report_id": rep["id"]}, caller=tools.PERSON)
        self.assertEqual((done["status"], done["paid_via"], done["liability_account"]), ("paid", "own_money", "2018"))
        self.assertEqual(balance(self.book, "2018"), -106000)


if __name__ == "__main__":
    unittest.main()
