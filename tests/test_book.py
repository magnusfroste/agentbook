"""python3 -m unittest discover -s tests  (from the repository root)"""
import base64
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))

import ledger  # noqa: E402
import reports  # noqa: E402
import sie  # noqa: E402
import tools  # noqa: E402
import vat_se  # noqa: E402
from ledger import Refused  # noqa: E402


class Base(unittest.TestCase):
    n = 0

    def setUp(self):
        Base.n += 1
        self.b = ledger.Book(f"t{Base.n}", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.b.set_opening(2025, [{"account_code": "1930", "amount_cents": 10_000_00},
                                  {"account_code": "2081", "amount_cents": 5_000_00, "balance_type": "credit"},
                                  {"account_code": "2099", "amount_cents": 5_000_00, "balance_type": "credit"}], "t")

    def tearDown(self):
        self.b.db.close()

    def sale(self, d="2025-03-10", net=100_000):
        tid = self.b.templates(search="försäljning tjänster 25")[0]["id"]
        return self.b.create_entry("agent", "Faktura", d, template_id=tid, amount_cents=net)


class Ledger(Base):
    def test_template_booking_balances_and_numbers(self):
        e = self.sale()
        self.assertEqual(e["voucher"], "A1")
        self.assertEqual({(l["account_code"], l["debit_cents"], l["credit_cents"]) for l in e["lines"]},
                         {("1510", 125000, 0), ("3001", 0, 100000), ("2610", 0, 25000)})
        self.assertEqual(self.sale()["voucher"], "A2")

    def test_template_rounding(self):
        e = self.sale(net=3333)  # 25 % of 33,33 kr
        self.assertEqual(sum(l["debit_cents"] for l in e["lines"]), sum(l["credit_cents"] for l in e["lines"]))

    def test_unbalanced_refused(self):
        with self.assertRaises(Refused) as c:
            self.b.create_entry("a", "x", "2025-01-02", [{"account_code": "1930", "debit_cents": 100},
                                                         {"account_code": "3010", "credit_cents": 99}])
        self.assertEqual(c.exception.code, "UNBALANCED")

    def test_unknown_account_refused_with_neighbours(self):
        with self.assertRaises(Refused) as c:
            self.b.create_entry("a", "x", "2025-01-02", [{"account_code": "1939", "debit_cents": 1},
                                                         {"account_code": "3010", "credit_cents": 1}])
        self.assertIn("1930", str(c.exception))

    def test_posted_is_final_in_the_database(self):
        e = self.sale()
        for sql in ("UPDATE lines SET debit_cents=1 WHERE entry_id=?", "DELETE FROM lines WHERE entry_id=?",
                    "UPDATE entries SET description='x' WHERE id=?", "DELETE FROM entries WHERE id=?"):
            with self.assertRaises(Exception):
                self.b.db.execute(sql, (e["id"],))

    def test_void_mirrors_and_only_once(self):
        e = self.sale()
        v = self.b.void_entry(e["id"], "agent", "2025-03-11")
        self.assertEqual(v["reverses"]["id"], e["id"])
        self.assertEqual(self.b.entry_out(e["id"])["reversed_by"]["id"], v["id"])
        inc = reports.income_statement(self.b, fiscal_year=2025)
        self.assertEqual(inc["net_result_cents"], 0)
        for target in (e["id"], v["id"]):
            with self.assertRaises(Refused):
                self.b.void_entry(target, "agent")

    def test_draft_post_and_delete(self):
        d = self.b.create_entry("a", "draft", "2025-02-01", [{"account_code": "1930", "debit_cents": 5},
                                                             {"account_code": "3010", "credit_cents": 5}], post=False)
        self.assertIsNone(d["voucher"])
        self.assertEqual(self.b.post_entry(d["id"], "p")["voucher"], "A1")
        d2 = self.b.create_entry("a", "draft2", "2025-02-01", [{"account_code": "1930", "debit_cents": 5},
                                                               {"account_code": "3010", "credit_cents": 5}], post=False)
        self.b.delete_draft(d2["id"], "p")
        with self.assertRaises(Refused):
            self.b.delete_draft(d["id"], "p")

    def test_months_close_in_order_and_lock(self):
        self.sale("2025-01-10")
        self.sale("2025-02-10")
        with self.assertRaises(Refused) as c:
            self.b.close_month("2025-02", "p")
        self.assertEqual(c.exception.code, "PREVIOUS_OPEN")
        self.b.close_month("2025-01", "p")
        with self.assertRaises(Refused) as c:
            self.sale("2025-01-20")
        self.assertEqual(c.exception.code, "PERIOD_CLOSED")
        self.b.close_month("2025-02", "p")
        with self.assertRaises(Refused):
            self.b.reopen_month("2025-01", "p", "fel")  # the later month first
        self.b.reopen_month("2025-02", "p", "sen faktura")
        self.sale("2025-02-20")

    def test_opening_balance_is_derived_after_the_bridge(self):
        self.sale("2025-06-01")
        with self.assertRaises(Refused) as c:
            self.b.set_opening(2026, [{"account_code": "1930", "amount_cents": 1}], "t")
        self.assertEqual(c.exception.code, "IB_IS_DERIVED")
        ob, unclosed = self.b.opening(2026)
        self.assertEqual(ob["1510"], 125000)
        self.assertEqual(unclosed, 100000)
        bs = reports.balance_sheet(self.b, fiscal_year=2026)
        self.assertTrue(bs["balanced"])

    def test_broken_fiscal_year(self):
        b = ledger.Book("broken", path=os.path.join(tempfile.mkdtemp(), "b.sqlite"))
        b.set_settings({"fiscal_start_month": "7"}, "t")
        self.assertEqual(b.fy_of("2025-07-01"), 2026)
        self.assertEqual(b.fy_of("2025-06-30"), 2025)
        self.assertEqual(b.fy_range(2026), ("2025-07-01", "2026-06-30"))
        b.set_fiscal_year("2024-09-01", "2025-06-30", "Startår", None, "t")
        self.assertEqual(b.fy_of("2024-10-01"), 2025)


class Vat(Base):
    def test_boxes_and_settlement_excluded(self):
        self.sale("2025-02-10", 200_000)
        self.b.create_entry("a", "Inköp", "2025-03-01", [{"account_code": "6540", "debit_cents": 8000},
                                                         {"account_code": "2641", "debit_cents": 2000},
                                                         {"account_code": "1930", "credit_cents": 10000}])
        r = vat_se.vat_return(self.b, "2025-01-01", "2025-03-31")
        box = {x["code"]: x["amount_cents"] for x in r["boxes"]}
        self.assertEqual((box["05"], box["10"], box["48"], box["49"]), (200000, 50000, 2000, 48000))
        self.b.create_entry("a", "Momsredovisning", "2025-03-31", [{"account_code": "2610", "debit_cents": 50000},
                                                                   {"account_code": "2641", "credit_cents": 2000},
                                                                   {"account_code": "2650", "credit_cents": 48000}])
        r2 = vat_se.vat_return(self.b, "2025-01-01", "2025-03-31")
        self.assertEqual(r2["net_to_pay_cents"], 48000)
        self.assertEqual(r2["settlements_excluded"], ["A3"])

    def test_unmapped_vat_account_is_reported(self):
        with self.b.tx() as db:
            db.execute("DELETE FROM tax_boxes WHERE account_code='2610'")
        self.sale()
        r = vat_se.vat_return(self.b, "2025-01-01", "2025-03-31")
        self.assertEqual([a["account_code"] for a in r["coverage"]["unmapped_vat_accounts"]], ["2610"])

    def test_due_dates(self):
        self.assertEqual(vat_se.vat_due("2025-03-31"), "2025-05-12")
        self.assertEqual(vat_se.vat_due("2025-06-30"), "2025-08-18")  # the 17th is a Sunday
        self.assertEqual(vat_se.vat_due("2025-11-30"), "2026-01-19")  # January: the 17th, a Saturday


    def test_an_empty_book_owes_nothing_from_before_it(self):
        empty = ledger.Book("empty", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        try:
            codes = [f["code"] for f in reports.check_books(empty, as_of="2026-12-20")["findings"]]
            self.assertNotIn("FILING_OVERDUE", codes)
            self.assertIn("EMPTY_BOOK", codes)
            cal = vat_se.deadlines(empty, frm="2025-12-20", days=420, today="2026-12-20")["deadlines"]
            self.assertEqual([d["label"] for d in cal if d["kind"] == "vat_return"], ["Momsdeklaration 2026 kv4"])
            self.assertEqual({d["status"] for d in cal}, {"upcoming"})
        finally:
            empty.db.close()

    def test_a_book_owes_from_its_first_month(self):
        # The opening balance starts the books in 2025: its quarters count, earlier ones do not.
        cal = vat_se.deadlines(self.b, frm="2024-06-01", days=400, today="2025-06-01")["deadlines"]
        vat = [d["label"] for d in cal if d["kind"] == "vat_return"]
        self.assertEqual(vat[0], "Momsdeklaration 2025 kv1")
        self.assertNotIn("Momsdeklaration 2024 kv4", vat)

class Sie(Base):
    def test_cp437_and_cp1252_and_utf8(self):
        body = '#FLAGGA 0\r\n#FORMAT PC8\r\n#FNAMN "Bjö rk & Söner"\r\n#KONTO 1930 "Företagskonto"\r\n'
        for enc in ("cp437", "cp1252", "utf-8"):
            f = sie.parse(body.encode(enc))
            self.assertEqual(f["company"]["name"], "Bjö rk & Söner", enc)

    def test_roundtrip_into_a_new_book(self):
        self.sale("2025-03-10")
        self.b.create_entry("a", "Lokalhyra – mars", "2025-03-01", [{"account_code": "5010", "debit_cents": 1200000},
                                                                   {"account_code": "1930", "credit_cents": 1200000}])
        raw, n = sie.export(self.b, 2025)
        self.assertEqual(n, 2)
        raw.decode("cp437")
        other = ledger.Book("copy", path=os.path.join(tempfile.mkdtemp(), "c.sqlite"))
        plan = sie.import_file(other, raw, None, "t", dry_run=True)
        self.assertEqual(plan["verifications"]["to_import"], 2)
        self.assertFalse(other.counts()["entries"])
        sie.import_file(other, raw, None, "t", dry_run=False)
        a, b = reports.balance_sheet(self.b, fiscal_year=2025), reports.balance_sheet(other, fiscal_year=2025)
        self.assertEqual(a["total_assets_cents"], b["total_assets_cents"])
        self.assertTrue(b["balanced"])
        again = sie.import_file(other, raw, None, "t", dry_run=False)
        self.assertEqual(again["imported"]["verifications"], 0)

    def test_observe_reports_damage(self):
        raw = '#FNAMN "Bj\ufffdrk"\n#VER A 1 20250101 "x"\n{\n#TRANS 1930 {} 10.00\n#TRANS 3010 {} -9.00\n}\n'.encode()
        o = sie.observe(raw)
        self.assertEqual(o["integrity"]["replacement_chars"], 1)
        self.assertEqual(o["contains"]["unbalanced_verifications"], 1)
        with self.assertRaises(Refused):
            sie.import_file(self.b, raw, None, "t", dry_run=False)


class Tools(Base):
    def test_draft_policy_holds_agents(self):
        self.b.set_settings({"agent_posting": "draft"}, "person")
        e = tools.t_entry(self.b, {"action": "create", "description": "x", "entry_date": "2025-04-01",
                                   "lines": [{"account_code": "1930", "debit_cents": 1}, {"account_code": "3010", "credit_cents": 1}]}, "hermes")
        self.assertEqual(e["status"], "draft")
        with self.assertRaises(Refused):
            tools.t_post(self.b, {"entry_id": e["id"]}, "hermes")
        self.assertEqual(tools.t_post(self.b, {"entry_id": e["id"]}, tools.PERSON)["status"], "posted")
        with self.assertRaises(Refused):
            tools.t_settings(self.b, {"action": "set", "agent_posting": "direct"}, "hermes")

    def test_every_tool_answers_json(self):
        self.sale()
        for name, fn, ro, _, _ in tools.TOOLS:
            if ro and name not in ("read_sie_file",):
                args = {"type": "trial_balance"} if name == "accounting_reports" else {"month": "2025-03"} if name == "month_close_checklist" else {}
                if name == "prepare_vat_return":
                    args = {"year": 2025, "quarter": 1}
                json.dumps(fn(self.b, args, "hermes"))

    def test_check_books_names_fixes(self):
        self.sale()
        out = reports.check_books(self.b, as_of="2025-06-01")
        self.assertTrue(all("fix" in f for f in out["findings"] if f["code"] != "EMPTY_BOOK"))
        self.assertIn("NO_DOCUMENT", [f["code"] for f in out["findings"]])

    def test_read_sie_via_base64(self):
        raw, _ = sie.export(self.b, 2025)
        o = tools.t_read_sie(self.b, {"content_base64": base64.b64encode(raw).decode()}, "hermes")
        self.assertEqual(o["encoding"]["detected"], "cp437")  # what the export writes, as SIE 4 says
        self.assertEqual(o["integrity"]["replacement_chars"], 0)


if __name__ == "__main__":
    unittest.main()
