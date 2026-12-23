"""A whole year, the way a small company lives it: expenses, invoices, VAT, closing, the year-end, the next year."""
import os
import socket
import sys
import tempfile
import threading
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
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}


class Year(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("year", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.b.today = lambda: "2027-01-15"
        self.b.set_settings({"company_name": "Test AB", "org_number": "556000-0001", "legal_form": "AB", "vat_period": "yearly", "eu_trade": "yes",
                             "address": "Gatan 1", "postal_code": "111 22", "city": "Stockholm", "bankgiro": "5050-1055",
                             "vat_number": "SE556000000101", "invoice_email": "bok@example.com"}, "person")

    def do(self, tool, **a):
        return T[tool](self.b, a, "agent")

    def entry(self, d, *lines, **kw):
        return self.do("manage_journal_entry", action="create", entry_date=d, description=kw.get("description", "Post " + d),
                       lines=[{"account_code": c, **({"debit_cents": n} if n > 0 else {"credit_cents": -n})} for c, n in lines])

    def customer(self, **kw):
        return self.do("manage_customer", **({"action": "create", "name": "Kund AB", "address": "Vägen 1", "postal_code": "222 33", "city": "Lund"} | kw))

    def codes(self):
        return {f["code"] for f in reports.check_books(self.b)["findings"]}

    def test_from_the_first_sale_to_the_next_years_opening(self):
        self.b.set_settings({"registered_office": "Stockholm"}, "person")
        self.entry("2026-01-02", ("1930", 2500000), ("2081", -2500000))
        c, de = self.customer(), self.customer(name="Muster GmbH", country="DE", vat_number="DE123456789", city="Berlin")
        inv = self.do("manage_invoice", action="create", customer_id=c["id"], invoice_date="2026-05-10", issue=True,
                      lines=[{"description": "Konsult", "quantity": 3, "unit": "h", "unit_price_cents": 33333, "vat_rate": 25}])
        for amount in (50000, None):
            self.do("record_invoice_payment", invoice_id=inv["id"], paid_on="2026-06-01", **({"amount_cents": amount} if amount else {}))
        self.do("manage_invoice", action="create", customer_id=de["id"], invoice_date="2026-11-10", issue=True, vat_treatment="eu_services",
                lines=[{"description": "Consulting", "quantity": 1, "unit": "h", "unit_price_cents": 500000, "vat_rate": 0}])
        self.do("manage_expense_person", action="create", name="Anna")
        self.do("manage_expenses", action="create", person="Anna", spent_on="2026-07-01", merchant="Serverhotell GmbH", purpose="Server",
                reverse_charge="eu_services", total_cents=30000, document={"ref": "scan:1"})
        r = self.do("generate_monthly_expense_report", person="Anna", year=2026)
        self.b.today = lambda: "2026-12-20"
        expenses.approve(self.b, "person", r["id"])
        self.do("mark_expense_report_paid", report_id=r["id"], paid_on="2026-12-21")
        self.b.today = lambda: "2027-01-15"
        # an invoice paid in two parts, and an expense report paid back, are nothing twice; the payout has its report
        self.assertNotIn("POSSIBLE_DUPLICATE", self.codes())
        self.assertEqual(self.do("manage_journal_entry", action="list", without_documents=True)["total"], 1)  # only the share capital

        # the EC sales list of the quarter with the sale to Germany
        due = {d["label"]: d["due_date"] for d in vat_se.deadlines(self.b, "2027-01-01", 100)["deadlines"]}
        self.assertEqual(due["Periodisk sammanställning 2026 kv4"], "2027-01-25")

        # VAT: 249.9975 kr on the invoice is 250.00; the return drops öre, 2650 holds what is filed
        v = self.do("prepare_vat_return", year=2026)
        self.assertTrue(v["coverage"]["complete"])
        self.do("manage_journal_entry", action="create", **v["settlement"])
        tb = lambda y: {a["account_code"]: a["closing_cents"] for a in reports.trial_balance(self.b, fiscal_year=y)["accounts"] if a["closing_cents"]}
        self.assertEqual({k: x for k, x in tb(2026).items() if k.startswith("26")}, {"2650": -v["filed_net_cents"]})
        self.assertEqual(v["filed_net_cents"] % 100, 0)
        self.assertNotIn("settlement", self.do("prepare_vat_return", year=2026))  # not twice

        # the year-end by the templates
        book = lambda name, n, d: self.do("manage_journal_entry", action="create", entry_date=d, description=name, amount_cents=n,
                                          template_id=self.b.q1("SELECT id FROM templates WHERE name=?", (name,))[0])
        result = lambda: reports.income_statement(self.b, fiscal_year=2026)["net_result_cents"]
        book("Bolagsskatt (årets skatt)", 90000, "2026-12-31")
        net = result()
        book("Årets resultat (vinst)", net, "2026-12-31")
        bs = reports.balance_sheet(self.b, "2026-12-31", 2026)
        self.assertEqual((bs["balanced"], bs["current_year_result_cents"], result()), (True, 0, net))
        for m in range(1, 13):
            self.b.close_month(f"2026-{m:02d}", "person")
        self.assertEqual(self.b.opening(2027), ({k: x for k, x in tb(2026).items() if k[0] in "12"}, 0))
        book("Föregående års resultat, vinst (nytt år)", net, "2027-01-01")
        self.assertEqual((tb(2027)["2098"], tb(2027).get("2099")), (-net, None))

    def test_a_refused_invoice_says_that_its_draft_is_there(self):
        c = self.customer()
        with self.assertRaises(Refused) as e:  # no registered office
            self.do("manage_invoice", action="create", customer_id=c["id"], issue=True,
                    lines=[{"description": "x", "quantity": 1, "unit": "h", "unit_price_cents": 100, "vat_rate": 25}])
        self.assertEqual(e.exception.code, "MISSING_DETAILS")
        self.assertIn("invoice_id 1", e.exception.message)
        self.b.set_settings({"registered_office": "Stockholm"}, "person")
        self.assertEqual(self.do("manage_invoice", action="issue", invoice_id=1)["status"], "issued")

    def test_goods_to_the_eu_are_listed_per_month(self):
        self.entry("2026-10-05", ("1510", 100), ("3108", -100))
        self.entry("2026-12-05", ("1510", 200), ("3308", -200))
        got = [(d["label"], d["due_date"]) for d in vat_se.deadlines(self.b, "2026-11-01", 100, today="2026-11-01")["deadlines"] if d["kind"] == "periodic_summary"]
        self.assertEqual(got, [("Periodisk sammanställning 2026-10", "2026-11-25"), ("Periodisk sammanställning 2026-12", "2027-01-25")])

    def test_a_template_search_puts_the_name_first(self):
        first = lambda s: self.do("manage_accounting_template", action="list", search=s)["templates"][0]["name"]
        self.assertEqual(first("momsredovisning"), "Momsredovisning (betalning)")
        self.assertEqual(first("bolagsskatt"), "Bolagsskatt (årets skatt)")
        self.assertIn("Årets resultat", first("årets resultat"))


class ManyAgents(unittest.TestCase):
    def test_equal_calls_at_the_same_moment_book_once(self):
        b = ledger.Book("race", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        T["manage_expense_person"](b, {"action": "create", "name": "Anna"}, "a")
        for key in ({"idempotency_key": "k1"}, {}):
            gate, out = threading.Barrier(12), []

            def job():
                gate.wait()
                try:
                    out.append(T["manage_journal_entry"](b, {"action": "create", "entry_date": "2026-01-10", "description": "Avgift", "reference": "R" + str(len(key)),
                                                             "lines": [{"account_code": "6570", "debit_cents": 100}, {"account_code": "1930", "credit_cents": 100}]} | key, "a")["id"])
                except Refused as e:
                    out.append(e.code)
                try:
                    T["manage_expenses"](b, {"action": "create", "person": "Anna", "spent_on": "2026-01-10", "merchant": "SJ" + str(len(key)), "purpose": "Resa",
                                             "account_code": "5810", "total_cents": 100}, "a")
                except Refused:
                    pass
            ts = [threading.Thread(target=job) for _ in range(12)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            ids = {x for x in out if isinstance(x, int)}
            self.assertEqual(len(ids), 1, out)
            self.assertEqual({x for x in out if not isinstance(x, int)}, set() if key else {"DUPLICATE"})
        self.assertEqual((b.q1("SELECT COUNT(*) FROM entries")[0], b.q1("SELECT COUNT(*) FROM expenses")[0]), (2, 2))

    def test_a_crowd_of_connections_is_not_reset(self):
        import server
        httpd = server.Server(("127.0.0.1", 0), server.Handler)
        self.addCleanup(httpd.server_close)
        got = []  # nobody accepts yet: the queue alone must hold them

        def knock():
            s = socket.create_connection(httpd.server_address, timeout=3)
            got.append(s)
        ts = [threading.Thread(target=knock) for _ in range(60)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        [s.close() for s in got]
        self.assertEqual(len(got), 60)


if __name__ == "__main__":
    unittest.main()
