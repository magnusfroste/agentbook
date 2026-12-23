"""From the agent evaluation of 2026-12-23: what an agent should not be able to do by mistake."""
import base64
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import ledger  # noqa: E402
import reports  # noqa: E402
import tools  # noqa: E402
import vat_se  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}
LINES = [{"account_code": "6540", "debit_cents": 10000}, {"account_code": "1930", "credit_cents": 10000}]


def sie_file(org="556616-1658"):
    text = (f"#FLAGGA 0\r\n#SIETYP 4\r\n#FNAMN \"Test AB\"\r\n#ORGNR {org}\r\n#RAR 0 20260101 20261231\r\n"
            "#VER \"A\" \"1\" 20260205 \"Hyra\"\r\n{\r\n#TRANS 5010 {} 500.00\r\n#TRANS 1930 {} -500.00\r\n}\r\n")
    return text.encode("cp437")


class Base(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("safe", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.b.set_settings({"company_name": "Test AB", "org_number": "556616-1658", "legal_form": "AB"}, "person")

    def je(self, **kw):
        return T["manage_journal_entry"](self.b, {"action": "create", "description": "AutoVersio", "entry_date": "2026-12-01",
                                                  "lines": LINES} | kw, "claude")


class Duplicates(Base):
    def test_the_same_booking_twice_is_refused_unless_meant(self):
        first = self.je(reference="AV-2026-12")
        with self.assertRaises(Refused) as e:
            self.je(reference="AV-2026-12")
        self.assertEqual(e.exception.code, "DUPLICATE")
        self.assertIn(first["voucher"], e.exception.message)
        self.je(reference="AV-2026-12", allow_duplicate=True)  # really twice
        self.assertIn("POSSIBLE_DUPLICATE", {f["code"] for f in reports.check_books(self.b)["findings"]})

    def test_without_a_reference_the_same_text_counts_and_a_voided_one_does_not(self):
        e = self.je()
        with self.assertRaises(Refused):
            self.je()
        T["manage_journal_entry"](self.b, {"action": "void", "entry_id": e["id"]}, "claude")
        self.je()  # the first is cancelled: booking it again is right

    def test_the_same_document_twice_is_refused(self):
        self.je(description="Kvitto 1", documents=[{"label": "Kvitto", "ref": "scan:9"}])
        with self.assertRaises(Refused) as e:
            self.je(description="Kvitto 1 igen", entry_date="2026-12-02", documents=[{"label": "Kvitto", "ref": "scan:9"}])
        self.assertIn("scan:9", e.exception.message)

    def test_a_retry_with_the_same_key_books_once(self):
        a = self.je(idempotency_key="seb-2026-12-01-77")
        b = self.je(idempotency_key="seb-2026-12-01-77")
        self.assertEqual(a["id"], b["id"])
        self.assertTrue(b["idempotent_replay"])
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM entries")[0], 1)


class Dates(Base):
    def test_after_today_is_refused_unless_meant(self):
        with self.assertRaises(Refused) as e:
            self.je(entry_date="2099-03-01")
        self.assertEqual(e.exception.code, "FUTURE_DATE")
        self.je(entry_date="2099-03-01", allow_future=True, post=False)

    def test_before_the_first_year_is_refused_and_a_stray_draft_makes_no_year(self):
        self.je()
        with self.assertRaises(Refused) as e:
            self.je(entry_date="2025-06-15", description="fel år")
        self.assertEqual(e.exception.code, "BEFORE_BOOKS_START")
        self.je(entry_date="2025-06-15", description="fel år", allow_earlier_year=True, post=False)
        self.assertNotIn(2025, [y["fiscal_year"] for y in self.b.fiscal_years()])
        late = [d for d in vat_se.deadlines(self.b, "2026-01-01", 400, today="2026-12-23")["deadlines"] if d["period_to"] < "2026-01-01"]
        self.assertEqual(late, [])

    def test_a_negative_amount_is_refused_not_turned(self):
        with self.assertRaises(Refused) as e:
            self.je(lines=[{"account_code": "6540", "debit_cents": -100}, {"account_code": "1930", "debit_cents": 100}])
        self.assertEqual(e.exception.code, "NEGATIVE_AMOUNT")


class Documents(Base):
    def test_one_rule_for_the_list_check_books_and_the_month(self):
        import sie
        sie.import_file(self.b, sie_file(), None, "import", dry_run=False)
        self.je()  # no document
        e = self.je(description="Med kvitto", documents=[{"label": "Kvitto", "ref": "scan:1"}])
        T["manage_journal_entry"](self.b, {"action": "void", "entry_id": e["id"]}, "claude")  # its reversal needs none
        listed = T["manage_journal_entry"](self.b, {"action": "list", "without_documents": True}, "claude")["total"]
        f = {x["code"]: x for x in reports.check_books(self.b)["findings"]}
        self.assertEqual((f["NO_DOCUMENT"]["count"], f["IMPORTED_WITHOUT_DOCUMENT"]["count"]), (1, 1))
        self.assertEqual(listed, 2)
        feb = reports.month_close_checklist(self.b, "2026-02")
        doc = [c for c in feb["checks"] if c["check"] == "documents_attached"][0]
        self.assertIn("1 imported from SIE", doc["detail"])
        self.assertNotIn("Every verification", doc["detail"])


class Expenses(Base):
    def setUp(self):
        super().setUp()
        T["manage_expense_person"](self.b, {"action": "create", "name": "Kjell"}, "claude")

    def x(self, **kw):
        return T["manage_expenses"](self.b, {"action": "create", "person": "Kjell", "spent_on": "2026-12-10", "merchant": "Clas Ohlson",
                                             "purpose": "Kablar", "account_code": "5410", "total_cents": 49900, "vat_cents": 9980,
                                             "vat_rate": 25, "document": {"ref": "scan:77"}} | kw, "claude")

    def test_the_same_receipt_twice_and_a_future_date_are_refused(self):
        self.x()
        for kw, code in (({}, "DUPLICATE"), ({"document": {"ref": "scan:78"}}, "DUPLICATE"),
                         ({"spent_on": "2099-09-01", "document": {"ref": "scan:79"}}, "FUTURE_DATE")):
            with self.assertRaises(Refused) as e:
                self.x(**kw)
            self.assertEqual(e.exception.code, code)

    def test_many_at_once(self):
        items = [{"spent_on": f"2026-12-{d:02d}", "merchant": "Taxi", "purpose": "Kund", "account_code": "5810",
                  "total_cents": 10000 + d, "vat_cents": 0, "document": {"ref": f"scan:{100 + d}"}} for d in range(1, 6)]
        items.append(dict(items[0]))  # the same receipt again
        out = T["manage_expenses"](self.b, {"action": "create", "person": "Kjell", "items": items}, "claude")
        self.assertEqual(out["created"], 5)
        self.assertEqual([(r["index"], r["code"]) for r in out["refused"]], [(5, "DUPLICATE")])


class Settings(Base):
    def test_yearly_vat_date_follows_eu_trade(self):
        self.b.set_settings({"vat_period": "yearly"}, "person")
        self.je()
        due = lambda: [d for d in vat_se.deadlines(self.b, "2027-01-01", 300, today="2027-01-01")["deadlines"]
                       if d["kind"] == "vat_return"][0]["due_date"]
        self.assertEqual(due(), "2027-02-26")  # unknown: the earliest
        self.b.set_settings({"eu_trade": "no"}, "person")
        self.assertEqual(due(), "2027-08-17")
        self.b.set_settings({"eu_trade": "yes"}, "person")
        self.assertEqual(due(), "2027-02-26")

    def test_another_companys_sie_file_needs_confirmation(self):
        c = base64.b64encode(sie_file("999999-9999")).decode()
        plan = T["import_sie_file"](self.b, {"content_base64": c}, "claude")
        self.assertIn("other_company", plan)
        with self.assertRaises(Refused) as e:
            T["import_sie_file"](self.b, {"content_base64": c, "dry_run": False}, "claude")
        self.assertEqual(e.exception.code, "OTHER_COMPANY")
        T["import_sie_file"](self.b, {"content_base64": c, "dry_run": False, "confirm_other_company": True}, "claude")

    def test_a_template_search_gives_five(self):
        out = T["manage_accounting_template"](self.b, {"action": "list", "search": "moms"}, "claude")
        self.assertEqual(len(out["templates"]), 5)
        self.assertIn("more", out)


class Upload(unittest.TestCase):
    def test_a_file_is_sent_as_bytes_and_imported_by_its_id(self):
        import server
        b = ledger.book("upl")
        b.set_settings({"org_number": "556616-1658"}, "person")
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.shutdown)
        link = server.t_upload_link(b, {}, "claude")
        path = "/upload/" + link["upload_url"].rsplit("/upload/", 1)[1]
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        raw = sie_file()
        c.request("POST", path, body=raw, headers={"Content-Type": "application/octet-stream"})
        r = c.getresponse()
        got = json.loads(r.read())
        self.assertEqual((r.status, got["bytes"], got["upload_id"]), (200, len(raw), link["upload_id"]))
        c.request("POST", path, body=raw)
        self.assertEqual(c.getresponse().status, 409)  # once
        plan = T["import_sie_file"](b, {"upload_id": link["upload_id"]}, "claude")
        self.assertEqual(plan["verifications"]["to_import"], 1)
        with self.assertRaises(Refused):
            T["import_sie_file"](b, {"upload_id": "../../etc"}, "claude")


if __name__ == "__main__":
    unittest.main()
