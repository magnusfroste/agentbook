"""Bank statements: rows that add up, each booked once, and what is left. From the whole-year test of 2026-12-24."""
import base64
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
import reports  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}
CSV = """Bokföringsdag;Text;Belopp;Saldo
2026-01-16;SKATTEVERKET;-800,00;9200,00
2026-01-30;BANKTJÄNSTER;-95,50;9104,50
2026-01-30;KORTKÖP TEKNIKBUTIKEN 1234;-250,00;8854,50
2026-02-02;BG 123-4567 KUND AB;1 250,00;10104,50
2026-02-27;BANKTJÄNSTER;-95,50;10009,00
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("bank", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.b.set_settings({"company_name": "Test AB", "org_number": "556677-8899", "legal_form": "AB"}, "person")
        self.b.today = lambda: "2026-12-10"
        self.b.set_opening(2026, [{"account_code": "1930", "amount_cents": 1000000}, {"account_code": "2081", "amount_cents": -1000000}], "person")

    def do(self, name, **a):
        return T[name](self.b, a, "claude")

    def bank(self, action, **a):
        return self.do("manage_bank_statement", action=action, **a)

    def add(self, **a):
        return self.bank("add", **({"csv": CSV, "document": {"ref": "scan:9"}} | a))

    def refused(self, code, fn, *a, **kw):
        with self.assertRaises(Refused) as e:
            fn(*a, **kw)
        self.assertEqual(e.exception.code, code, e.exception.message)
        return e.exception.message

    def entry(self, d, cents_, account="6540", text="Server", **kw):
        return self.do("manage_journal_entry", action="create", description=text, entry_date=d, lines=[
            {"account_code": account, "debit_cents": cents_}, {"account_code": "1930", "credit_cents": cents_}], **kw)


class TakingIn(Base):
    def test_a_statement_is_taken_in_with_its_balances(self):
        s = self.add()
        self.assertEqual((s["rows"], s["unbooked"], s["opening_cents"], s["closing_cents"]), (5, 5, 1000000, 1000900))
        self.assertEqual((s["date_from"], s["date_to"], s["agrees"]), ("2026-01-16", "2026-02-27", False))
        self.assertEqual(s["statement_rows"][3] | {}, {"row": 4, "date": "2026-02-02", "text": "BG 123-4567 KUND AB", "amount_cents": 125000})
        self.assertIn("already", self.add()["note"])  # the same again is the same
        self.assertEqual(len(self.bank("list")["statements"]), 1)

    def test_a_misread_row_is_found_and_named(self):
        m = self.refused("STATEMENT_DOES_NOT_ADD_UP", self.add, csv=CSV.replace("-250,00", "-205,00"))
        self.assertIn("KORTKÖP TEKNIKBUTIKEN", m)
        rows = [{"date": "2026-01-16", "text": "A", "amount_cents": -80000}, {"date": "2026-01-30", "text": "B", "amount_cents": -9550}]
        ok = {"opening_cents": 1000000, "closing_cents": 910450}
        self.assertIn("sign", self.refused("STATEMENT_DOES_NOT_ADD_UP", self.bank, "add", rows=[rows[0], rows[1] | {"amount_cents": 9550}], **ok))
        self.assertIn("read twice", self.refused("STATEMENT_DOES_NOT_ADD_UP", self.bank, "add", rows=rows + rows[1:], **ok))
        self.refused("MISSING", self.bank, "add", rows=rows)
        self.assertEqual(self.bank("list")["statements"], [])
        self.assertEqual(self.bank("add", rows=rows, **ok)["rows"], 2)

    def test_the_newest_first_is_turned_and_one_day_too(self):
        head, *rows = CSV.strip().splitlines()
        s = self.add(csv="\n".join(["Konto 5555;;;", head, *rows[::-1]]))
        self.assertEqual([r["date"] for r in s["statement_rows"]][0], "2026-01-16")
        one = [{"date": "2026-03-02", "text": t, "amount_cents": n, "balance_cents": b} for t, n, b in (("B", -200, 1000600), ("A", -100, 1000800))]
        s = self.bank("add", rows=one)
        self.assertEqual(([r["text"] for r in s["statement_rows"]], s["opening_cents"]), (["A", "B"], 1000900))

    def test_the_next_goes_on_where_the_last_ended(self):
        self.add()
        nxt = [{"date": "2026-02-27", "text": "SENT", "amount_cents": -100, "balance_cents": 1000800}]
        self.bank("add", rows=nxt)
        self.assertIn("1000800", self.refused("STATEMENT_OVERLAPS", self.bank, "add", rows=[
            {"date": "2026-02-27", "text": "X", "amount_cents": -7, "balance_cents": 5}]))
        self.bank("add", rows=[{"date": "2026-05-01", "text": "X", "amount_cents": -7, "balance_cents": 5}])
        self.assertIn("BANK_STATEMENT_GAP", {f["code"] for f in reports.check_books(self.b)["findings"]})

    def test_banks_name_their_columns_differently(self):
        for text in ('Bokföringsdatum,Valutadatum,Text,Insättning/uttag\n', "Datum\tText\tKommentar\n"):
            self.refused("NOT_CSV", bank.read_csv, text)
        r, _ = bank.read_csv("Transaktionsdag;Beskrivning;Meddelande;Insättningar;Uttag;Saldo\n2026-03-01;Swish;Kaffe;\"1 000,50\";;2 000,50\n2026-03-02;Hyra;;;500;1500,50".encode("cp1252"))
        self.assertEqual([(x["text"], x["amount_cents"], x["balance_cents"]) for x in r], [("Swish Kaffe", 100050, 200050), ("Hyra", -50000, 150050)])
        self.assertEqual([bank.money_text(x) for x in ("−1.234,56 kr", "1,234.56", "12", "50,00-")], [-123456, 123456, 1200, -5000])
        self.refused("NOT_CSV", bank.read_csv, b"PK\x03\x04...")

    def test_the_tax_accounts_file_has_no_heading(self):
        """Skatteverket's export: the company first, no heading, the balances on lines of their own."""
        text = ('\ufeff"TEST AB";"556677-8899";"";""\r\n"";"";"";""\r\n"";"Ingående saldo 2026-01-01";"";"506"\r\n"2026-01-03";"Intäktsränta";"1";"507"\r\n'
                '"2026-01-17";"Inbetalning bokförd 260116";"1 000";"1 507"\r\n"2026-01-19";"Debiterad preliminärskatt";"-1 000";"507"\r\n'
                '"";"Utgående saldo 2026-01-31";"";"507"\r\n')
        s = self.bank("add", content_base64=base64.b64encode(text.encode()).decode())
        self.assertEqual((s["account_code"], s["date_from"], s["date_to"], s["opening_cents"], s["closing_cents"], s["rows"]),
                         ("1630", "2026-01-01", "2026-01-31", 50600, 50700, 3))
        self.assertEqual([(r["date"], r["text"], r["amount_cents"]) for r in s["statement_rows"]][1], ("2026-01-17", "Inbetalning bokförd 260116", 100000))
        self.assertEqual(bank.read_csv(text)[0], bank.read_csv(text.encode("cp1252", "ignore"))[0])
        # one row is enough when the file says what it opened with; what the caller says goes before the file
        one = "".join(ln + "\r\n" for ln in text.split("\r\n") if "Inbet" not in ln and "Debit" not in ln)
        self.assertEqual(bank.read_csv(one)[0][0]["amount_cents"], 100)
        self.bank("remove", statement_id=s["id"], reason="om")
        self.assertEqual(self.bank("add", csv=text, account_code="1640")["account_code"], "1640")

    def test_without_a_heading_the_columns_are_proved_or_refused(self):
        rows, frame = bank.read_csv("2026-02-02;Kund;1250,00;10104,50\n2026-01-30;Avgift;-95,50;8854,50\n2026-01-16;Skatt;-800,00;8950,00")  # newest first
        self.assertEqual(([r["amount_cents"] for r in rows], frame), ([125000, -9550, -80000], {}))
        self.assertEqual(bank.read_csv("2026-01-16;8950,00;-800,00;Skatt\n2026-01-30;8854,50;-95,50;Avgift")[0][1]["balance_cents"], 885450)
        for text in ("2026-01-16;Skatt;-800,00;8950,00\n2026-01-30;Avgift;-95,50;8854,00",  # does not run
                     "2026-01-16;Skatt;-800,00;8950,00",                                     # one row proves nothing
                     "2026-01-16;Skatt;-800,00\n2026-01-30;Avgift;-95,50"):                 # no balance
            self.refused("NOT_CSV", bank.read_csv, text)


class Booking(Base):
    def test_rows_are_booked_in_one_call_each_with_its_row_as_document(self):
        s = self.add()["id"]
        r = self.bank("book", statement_id=s, bookings=[
            {"rows": [2, 5], "account_code": "6570", "description": "Bankavgift"}, {"row": 1, "account_code": "1630"},
            {"row": 3, "account_code": "5410", "vat_rate": 25}, {"row": 4, "account_code": "3001", "vat_rate": 25}])
        self.assertEqual((len(r["booked"]), r["unbooked"], r["agrees"], r.get("refused")), (5, 0, True, None))
        self.assertEqual(r["receipts_missing"]["vouchers"], ["A4"])  # what the shop sold is not on the statement
        got = {d["row"]: self.do("manage_journal_entry", action="get", entry_id=d["entry_id"]) for d in r["booked"]}
        lines = lambda n: [(x["account_code"], x["debit_cents"] - x["credit_cents"]) for x in got[n]["lines"]]
        self.assertEqual(lines(3), [("1930", -25000), ("5410", 20000), ("2641", 5000)])
        self.assertEqual(lines(4), [("1930", 125000), ("3001", -100000), ("2611", -25000)])
        self.assertEqual([d["ref"] for d in got[5]["documents"]], [f"bank:{s}#5"])
        self.assertEqual(got[5]["date"], "2026-02-27")
        codes = {f["code"] for f in reports.check_books(self.b)["findings"]}
        self.assertIn("RECEIPT_MISSING", codes)
        self.assertFalse(codes & {"NO_DOCUMENT", "POSSIBLE_DUPLICATE", "BANK_ROWS_UNBOOKED", "BANK_DIFFERS"})
        self.do("manage_journal_entry_document", action="attach", entry_id=got[3]["id"], label="Kvitto", ref="scan:77")
        self.assertNotIn("RECEIPT_MISSING", {f["code"] for f in reports.check_books(self.b)["findings"]})

    def test_a_refused_row_does_not_stop_the_others_and_none_is_booked_twice(self):
        s = self.add()["id"]
        r = self.bank("book", statement_id=s, bookings=[{"row": 1, "account_code": "9999"}, {"row": 2, "account_code": "6570"}, {"row": 2, "account_code": "6570"},
                                                        {"row": 9, "account_code": "6570"}, {"row": 3, "lines": [{"account_code": "5410", "debit_cents": 200}]},
                                                        {"row": 4, "account_code": "1510", "vat_rate": 25}, {"row": 5, "account_code": "6570", "entry_date": "2026-02-01"}])
        self.assertEqual([d["row"] for d in r["booked"]], [2])
        self.assertEqual([x["error"].split(":")[0] for x in r["refused"]], ["NO_SUCH_ACCOUNT", "ALREADY_BOOKED", "NO_SUCH_ROW", "UNBALANCED", "BAD_VAT", "BAD_DATE"])
        self.assertEqual(self.b.counts()["entries"], 1)

    def test_lines_and_a_template_get_the_banks_side_from_the_row(self):
        s = self.add()["id"]
        t = self.b.q1("SELECT id FROM templates WHERE name='Förbrukningsinventarier (kort/bank)'")[0]
        r = self.bank("book", statement_id=s, bookings=[{"row": 3, "template_id": t}, {"row": 4, "template_id": t},
                                                        {"row": 2, "lines": [{"account_code": "6570", "debit_cents": 9500}, {"account_code": "3740", "debit_cents": 50}]}])
        self.assertEqual([d["row"] for d in r["booked"]], [3, 2])
        self.assertIn("TEMPLATE_DOES_NOT_FIT", r["refused"][0]["error"])
        self.assertEqual(self.b.q1("SELECT usage_count FROM templates WHERE id=?", (t,))[0], 1)
        for total in range(1, 400, 7):  # whatever the öre, the bank's side is the row's
            for amount in (total, -total):
                try:
                    lines, _ = bank._other_side(self.b, "1930", amount, {"template_id": t})
                except Refused as e:
                    self.assertEqual((e.code, amount > 0), ("TEMPLATE_DOES_NOT_FIT", True))
                    continue
                self.assertEqual(sum(ln.get("debit_cents", 0) - ln.get("credit_cents", 0) for ln in lines), 0, total)

    def test_the_whole_statement_is_not_a_document(self):
        s = self.add()["id"]
        m = self.refused("WHOLE_STATEMENT", self.do, "manage_journal_entry", action="create", description="Årsstämma", entry_date="2026-06-10", documents=[
            {"label": "Kontoutdrag", "ref": "scan:9"}], lines=[{"account_code": "2091", "debit_cents": 100}, {"account_code": "2099", "credit_cents": 100}])
        self.assertIn("minutes", m)
        e = self.entry("2026-03-01", 500)
        self.refused("WHOLE_STATEMENT", self.do, "manage_journal_entry_document", action="attach", entry_id=e["id"], label="K", ref="scan:9")
        self.refused("BAD_DOCUMENT", self.do, "manage_journal_entry_document", action="attach", entry_id=e["id"], label="K", ref=f"bank:{s}#1")

    def test_a_receipt_still_counts_once(self):
        s = self.add()["id"]
        doc = [{"label": "Kvitto", "ref": "scan:12"}]
        self.bank("book", statement_id=s, bookings=[{"row": 3, "account_code": "5410", "documents": doc}])
        r = self.bank("book", statement_id=s, bookings=[{"row": 2, "account_code": "6570", "documents": doc}])
        self.assertIn("DUPLICATE", r["refused"][0]["error"])
        self.assertIn("manage_bank_statement", self.refused("DUPLICATE", self.entry, "2026-04-01", 700, documents=doc))

    def test_drafts_wait_and_a_deleted_one_frees_its_row(self):
        self.b.set_settings({"agent_posting": "draft"}, "person")
        s = self.add()["id"]
        r = self.bank("book", statement_id=s, bookings=[{"rows": [1, 2, 3, 4, 5], "account_code": "1630"}])
        self.assertIn("waiting_for", r)
        self.assertEqual((r["unbooked"], r["agrees"]), (0, False))
        self.assertNotIn("BANK_DIFFERS", {f["code"] for f in reports.check_books(self.b)["findings"]})
        self.b.delete_draft(r["booked"][0]["entry_id"], "person")
        for d in r["booked"][1:]:
            self.b.post_entry(d["entry_id"], "person")
        got = self.bank("get", statement_id=s, show="unbooked")
        self.assertEqual(([x["row"] for x in got["statement_rows"]], got["difference_cents"]), ([1], -80000))

    def test_a_closed_month_takes_the_row_in_an_open_one(self):
        s = self.add()["id"]
        self.b.close_month("2026-01", "person")
        r = self.bank("book", statement_id=s, bookings=[{"row": 1, "account_code": "1630"}, {"row": 2, "account_code": "6570", "entry_date": "2026-02-01"}])
        self.assertIn("PERIOD_CLOSED", r["refused"][0]["error"])
        self.assertEqual(r["booked"][0]["date"], "2026-02-01")


class Ticking(Base):
    def test_what_is_booked_already_is_ticked_off(self):
        e = self.entry("2026-01-16", 80000, "1630", "Skatt")
        self.entry("2026-01-28", 25000, "5410", "Kablar")
        s = self.add()
        self.assertIn("1 row(s)", s["ticked_off"])
        rows = {r["row"]: r for r in s["statement_rows"]}
        self.assertEqual(rows[1]["booked"], ["A1"])
        self.assertEqual(rows[3]["maybe"][0]["voucher"], "A2")
        self.assertEqual([d["ref"] for d in self.b.entry_out(e["id"])["documents"]], [f"bank:{s['id']}#1"])
        r = self.bank("book", statement_id=s["id"], bookings=[{"row": 3, "account_code": "5410"}])
        self.assertIn("A2", r["refused"][0]["error"])
        self.refused("NOT_THE_SAME", self.bank, "match", statement_id=s["id"], row=2, voucher="A2")
        self.assertEqual(self.bank("match", statement_id=s["id"], row=3, voucher="A2")["unbooked"], 3)
        self.refused("ALREADY_MATCHED", self.bank, "match", statement_id=s["id"], row=2, entry_id=e["id"])
        self.assertEqual(self.bank("unmatch", statement_id=s["id"], row=1)["freed"], [1])
        self.assertEqual(self.b.entry_out(e["id"])["documents"], [])

    def test_one_booked_by_hand_or_paid_as_an_invoice_ticks_its_row(self):
        s = self.add()["id"]
        self.entry("2026-01-30", 9550, "6570", "Avgift")
        self.assertEqual(self.bank("get", statement_id=s)["unbooked"], 4)

    def test_two_equal_rows_and_one_verification_is_not_guessed(self):
        self.entry("2026-03-01", 500)
        rows = [{"date": "2026-03-01", "text": t, "amount_cents": -500} for t in "AB"]
        s = self.bank("add", rows=rows, opening_cents=1000000, closing_cents=999000)
        self.assertEqual(s["unbooked"], 2)
        self.entry("2026-03-01", 500, text="Server 2")
        self.assertEqual(self.bank("get", statement_id=s["id"])["unbooked"], 0)

    def test_a_voided_verification_gives_the_row_back(self):
        s = self.add()["id"]
        e = self.bank("book", statement_id=s, bookings=[{"row": 2, "account_code": "6540"}])["booked"][0]
        self.refused("BOOKED_FROM_ROW", self.bank, "unmatch", statement_id=s, row=2)
        self.refused("HAS_BOOKED_ROWS", self.bank, "remove", statement_id=s)
        self.do("manage_journal_entry", action="void", entry_id=e["entry_id"])
        self.assertEqual(self.bank("get", statement_id=s)["unbooked"], 5)
        r = self.bank("book", statement_id=s, bookings=[{"row": 2, "account_code": "6570"}])
        self.assertEqual(r["unbooked"], 4)
        self.do("manage_journal_entry", action="void", entry_id=r["booked"][0]["entry_id"])
        self.assertEqual(self.bank("remove", statement_id=s)["removed"], s)

    def test_several_rows_for_one_verification(self):
        s = self.add()["id"]
        e = self.entry("2026-02-28", 19100, "6570", "Avgifter jan och feb")
        self.bank("match", statement_id=s, rows=[2, 5], voucher=e["voucher"])
        self.assertEqual(self.bank("get", statement_id=s)["unbooked"], 3)

    def test_the_next_month_knows_how_the_last_was_booked(self):
        s = self.add()["id"]
        self.bank("book", statement_id=s, bookings=[{"row": 2, "account_code": "6570"}, {"row": 3, "account_code": "5410"}])
        rows = {r["row"]: r for r in self.bank("get", statement_id=s)["statement_rows"]}
        self.assertEqual(rows[5]["before"], {"voucher": "A1", "accounts": ["6570"]})
        self.assertNotIn("before", rows[4])
        self.assertEqual(bank.norm("HYRA OKTOBER 2026"), bank.norm("Hyra november"))

    def test_why_the_balances_differ(self):
        s = self.add()["id"]
        self.bank("book", statement_id=s, bookings=[{"rows": [1, 2, 3, 4, 5], "account_code": "1630"}])
        self.entry("2026-02-10", 777, text="Inte på utdraget")
        got = self.bank("get", statement_id=s)
        self.assertEqual((got["difference_cents"], got["not_on_statement"][0]["amount_cents"]), (777, -777))
        self.assertIn("BANK_DIFFERS", {f["code"] for f in reports.check_books(self.b)["findings"]})

    def test_creative_changes_and_starting_over(self):
        before = ledger.CREATIVE_BOOKS
        ledger.CREATIVE_BOOKS = frozenset({"bank"})
        self.addCleanup(setattr, ledger, "CREATIVE_BOOKS", before)
        s = self.add()["id"]
        done = self.bank("book", statement_id=s, bookings=[{"rows": [1, 2, 3], "account_code": "1630"}])["booked"]
        self.b.edit_posted(done[0]["entry_id"], "claude", lines=[{"account_code": "2510", "debit_cents": 80000}, {"account_code": "1930", "credit_cents": 80000}])
        self.assertEqual(self.bank("get", statement_id=s)["unbooked"], 2)  # another account, the same money
        self.b.edit_posted(done[1]["entry_id"], "claude", lines=[{"account_code": "6570", "debit_cents": 1}, {"account_code": "1930", "credit_cents": 1}])
        self.assertEqual(self.bank("get", statement_id=s)["unbooked"], 3)
        self.b.delete_posted(done[2]["entry_id"], "claude")
        self.assertEqual(self.bank("get", statement_id=s)["unbooked"], 4)
        self.b.start_over("claude")
        self.assertEqual(self.bank("get", statement_id=s)["unbooked"], 5)


class Around(Base):
    def test_the_month_and_the_year_name_rows_left(self):
        s = self.add()["id"]
        check = lambda m: next(c for c in reports.month_close_checklist(self.b, m)["checks"] if c["check"] == "bank_rows_booked")
        self.assertFalse(check("2026-01")["ok"])
        self.assertNotIn("bank_rows_booked", [c["check"] for c in reports.month_close_checklist(self.b, "2026-03")["checks"]])
        steps = {x["step"]: x for x in self.do("year_end_checklist", fiscal_year=2026)["steps"]}
        self.assertEqual(steps["bank_rows_booked"]["count"], 5)
        self.bank("book", statement_id=s, bookings=[{"rows": [1, 2, 3, 4, 5], "account_code": "1630"}])
        self.assertTrue(check("2026-01")["ok"])
        self.assertEqual(self.do("agent_context")["bank"], {"statements": 1, "unbooked_rows": 0, "until": {"1930": "2026-02-27"}})

    def test_a_loss_only_in_the_opening_balances_is_asked_about(self):
        b = self.b
        b.set_opening(2026, [{"account_code": "1930", "amount_cents": 1000000}, {"account_code": "2081", "amount_cents": -2250000},
                             {"account_code": "2099", "amount_cents": 1250000}], "person")
        self.do("manage_journal_entry", action="create", description="Sålt", entry_date="2026-05-01", lines=[
            {"account_code": "1930", "debit_cents": 5000000}, {"account_code": "3004", "credit_cents": 5000000}])
        tax = lambda **a: next(x for x in self.do("year_end_checklist", fiscal_year=2026, **a)["steps"] if x["step"] == "tax")
        self.assertEqual((tax()["status"], tax()["previous_loss_cents"]), ("ask", 1250000))
        self.assertIn("2099", tax()["text"])
        self.assertNotIn("INK2", tax(tax_loss_carryforward_cents=1250000)["text"])

    def test_words_the_whole_year_test_missed(self):
        first = lambda w: self.b.accounts(w)[1][0]["code"]
        for w, code in {"öresavrundning": "3740", "kapitalvinst": "8221", "fondandelar": "1880", "kortfordran": "1686", "skatteåterbäring": "1630",
                        "årsstämma": "2091", "banktjänster": "6570", "stripeavgift": "6570"}.items():
            self.assertEqual(first(w), code, w)


if __name__ == "__main__":
    unittest.main()
