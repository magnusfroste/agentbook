"""python3 -m unittest discover -s tests  (from the repository root)"""
import hashlib
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))

import invoicing  # noqa: E402
import ledger  # noqa: E402
import mailer  # noqa: E402
import reports  # noqa: E402
import tools  # noqa: E402
import vat_se  # noqa: E402
from ledger import Refused  # noqa: E402

SELLER = {"company_name": "Exempelkonsult AB", "org_number": "559999-9999", "legal_form": "AB", "address": "Storgatan 1",
          "postal_code": "111 22", "city": "Stockholm", "vat_number": "SE559999999901", "registered_office": "Stockholm",
          "bankgiro": "123-4567", "invoice_email": "faktura@exempel.example"}
LINES = [{"description": "Konsulttimmar", "quantity": 12.5, "unit": "tim", "unit_price_cents": 125000, "vat_rate": 25},
         {"description": "Bok", "quantity": 2, "unit": "st", "unit_price_cents": 34900, "vat_rate": 6}]


class Base(unittest.TestCase):
    n = 0

    def setUp(self):
        Base.n += 1
        self.b = ledger.Book(f"i{Base.n}", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.b.today = lambda: "2026-03-05"  # the tests' today
        self.b.set_settings(SELLER, tools.PERSON)
        self.c = invoicing.save_customer(self.b, "hermes", None, name="Nordbygg AB", address="Hamngatan 5", postal_code="411 01",
                                         city="Göteborg", email="ekonomi@nordbygg.example", cc="lisa@nordbygg.example")

    def tearDown(self):
        self.b.db.close()

    def draft(self, **more):
        return tools.t_invoice(self.b, {"action": "create", "customer_id": self.c["id"], "invoice_date": "2026-03-02",
                                        "lines": LINES, **more}, "hermes")

    def issued(self, **more):
        return tools.t_invoice(self.b, {"action": "issue", "invoice_id": self.draft(**more)["id"]}, "hermes")


class Issue(Base):
    def test_totals_vat_per_rate_and_the_booking(self):
        d = self.draft()
        self.assertEqual((d["net_cents"], d["vat_cents"], d["total_cents"]), (1632300, 394813, 2027113))
        self.assertEqual(d["due_date"], "2026-04-01")  # 30 days
        i = tools.t_invoice(self.b, {"action": "issue", "invoice_id": d["id"]}, "hermes")
        self.assertEqual((i["number"], i["state"], i["verification"]["voucher"]), (1001, "unpaid", "B1"))
        self.assertEqual(i["ocr"], "10017")
        self.assertEqual(invoicing.luhn("1001"), "7")
        e = self.b.entry_out(i["verification"]["id"])
        got = {ln["account_code"]: (ln["debit_cents"], ln["credit_cents"]) for ln in e["lines"]}
        self.assertEqual(got, {"1510": (2027113, 0), "3001": (0, 1562500), "3003": (0, 69800), "2611": (0, 390625), "2631": (0, 4188)})
        self.assertEqual(e["documents"][0]["ref"], "invoice:1001")
        self.assertEqual(self.issued()["number"], 1002)  # one unbroken series

    def test_an_issued_invoice_is_final_in_the_database(self):
        i = self.issued()
        for sql in ("UPDATE invoices SET total_cents=1 WHERE id=?", "DELETE FROM invoices WHERE id=?",
                    "DELETE FROM invoice_lines WHERE invoice_id=?"):
            with self.assertRaises(Exception) as cm:
                self.b.db.execute(sql, (i["id"],))
            self.assertIn("ISSUED_IS_FINAL", str(cm.exception))
        with self.assertRaises(Refused):
            tools.t_invoice(self.b, {"action": "update", "invoice_id": i["id"], "note": "x"}, "hermes")
        self.assertEqual(self.b.q1("SELECT pdf_sha256 FROM invoices WHERE id=?", (i["id"],))[0],
                         hashlib.sha256(invoicing.pdf_of(self.b, i["id"])[0]).hexdigest())

    def test_what_an_invoice_must_carry(self):
        self.b.set_settings({"bankgiro": "", "registered_office": ""}, tools.PERSON)
        bare = invoicing.save_customer(self.b, "hermes", None, name="Utan Adress AB")
        d = tools.t_invoice(self.b, {"action": "create", "customer_id": bare["id"], "lines": LINES}, "hermes")
        with self.assertRaises(Refused) as cm:
            tools.t_invoice(self.b, {"action": "issue", "invoice_id": d["id"]}, "hermes")
        text = str(cm.exception)
        for word in ("MISSING_DETAILS", "bankgiro", "registered_office", "address"):
            self.assertIn(word, text)
        self.assertIsNone(invoicing.invoice(self.b, d["id"])["number"])  # nothing numbered, nothing booked

    def test_closed_month_refuses_the_invoice_date(self):
        d = self.draft(invoice_date="2026-01-15")
        self.b.close_month("2026-01", tools.PERSON)
        with self.assertRaises(Refused) as cm:
            tools.t_invoice(self.b, {"action": "issue", "invoice_id": d["id"]}, "hermes")
        self.assertIn("PERIOD_CLOSED", str(cm.exception))

    def test_eu_services_reverse_charge(self):
        eu = invoicing.save_customer(self.b, "hermes", None, name="Berlin GmbH", address="Hauptstr. 1", postal_code="10115",
                                     city="Berlin", country="DE", language="en")
        with self.assertRaises(Refused):  # no Swedish VAT on these lines
            tools.t_invoice(self.b, {"action": "create", "customer_id": eu["id"], "vat_treatment": "eu_services",
                                     "lines": [{"description": "Consulting", "unit_price_cents": 100000, "vat_rate": 25}]}, "hermes")
        d = tools.t_invoice(self.b, {"action": "create", "customer_id": eu["id"], "vat_treatment": "eu_services", "invoice_date": "2026-03-02",
                                     "lines": [{"description": "Consulting", "unit_price_cents": 100000}]}, "hermes")
        with self.assertRaises(Refused) as cm:
            tools.t_invoice(self.b, {"action": "issue", "invoice_id": d["id"]}, "hermes")
        self.assertIn("vat_number", str(cm.exception))
        tools.t_customer(self.b, {"action": "update", "customer_id": eu["id"], "vat_number": "DE123456789"}, "hermes")
        i = tools.t_invoice(self.b, {"action": "issue", "invoice_id": d["id"]}, "hermes")
        self.assertEqual(i["vat_cents"], 0)
        boxes = {b["code"]: b["amount_cents"] for b in vat_se.vat_return(self.b, "2026-01-01", "2026-03-31")["boxes"]}
        self.assertEqual(boxes["39"], 100000)
        blob = invoicing.pdf_of(self.b, i["id"])[0]
        self.assertTrue(blob.startswith(b"%PDF-1.4"))


class Credit(Base):
    def test_full_credit_reverses_and_cannot_repeat(self):
        i = self.issued()
        c = tools.t_credit(self.b, {"number": i["number"], "reason": "Fel kund"}, "hermes")
        self.assertEqual((c["kind"], c["number"], c["credits"]["number"]), ("credit", 1002, 1001))
        e = self.b.entry_out(c["verification"]["id"])
        self.assertEqual({ln["account_code"]: ln["credit_cents"] for ln in e["lines"]}["1510"], 2027113)
        orig = invoicing.out(self.b, i["id"])
        self.assertEqual((orig["state"], orig["outstanding_cents"]), ("credited", 0))
        with self.assertRaises(Refused) as cm:
            tools.t_credit(self.b, {"number": i["number"]}, "hermes")
        self.assertIn("FULLY_CREDITED", str(cm.exception))

    def test_partial_credit_and_over_credit(self):
        i = self.issued()
        c = tools.t_credit(self.b, {"number": i["number"], "lines": [{"description": "Rabatt", "unit_price_cents": 50000, "vat_rate": 25}]}, "hermes")
        self.assertEqual(c["total_cents"], 62500)
        self.assertEqual(invoicing.out(self.b, i["id"])["outstanding_cents"], 2027113 - 62500)
        with self.assertRaises(Refused):  # more than is left to credit
            tools.t_credit(self.b, {"number": i["number"], "lines": [{"description": "x", "unit_price_cents": 5000000, "vat_rate": 25}]}, "hermes")


class Payments(Base):
    def test_partial_full_and_too_much(self):
        i = self.issued()
        p = tools.t_payment(self.b, {"number": i["number"], "amount_cents": 27113, "paid_on": "2026-03-10"}, "hermes")
        self.assertEqual((p["state"], p["outstanding_cents"], p["payments"][0]["voucher"]), ("partly_paid", 2000000, "C1"))
        with self.assertRaises(Refused) as cm:
            tools.t_payment(self.b, {"number": i["number"], "amount_cents": 2000001}, "hermes")
        self.assertIn("OVERPAYMENT", str(cm.exception))
        with self.assertRaises(Refused):
            tools.t_payment(self.b, {"number": i["number"], "amount_cents": -30000}, "hermes")
        done = tools.t_payment(self.b, {"number": i["number"], "paid_on": "2026-03-20"}, "hermes")  # the rest
        self.assertEqual((done["state"], done["outstanding_cents"]), ("paid", 0))
        with self.assertRaises(Exception):
            self.b.db.execute("DELETE FROM invoice_payments")
        ag = invoicing.aging(self.b, "2026-03-31")
        self.assertEqual((ag["totals"]["total"], ag["ledger_1510_cents"]), (0, 0))

    def test_overdue_aging_and_reminders(self):
        i = self.issued()
        self.assertEqual(invoicing.overdue(self.b, "2026-04-01")["count"], 0)
        od = invoicing.overdue(self.b, "2026-04-10")
        self.assertEqual((od["count"], od["invoices"][0]["overdue_days"]), (1, 9))
        ag = invoicing.aging(self.b, "2026-05-15")
        self.assertEqual(ag["totals"]["31_60"], i["total_cents"])
        self.assertEqual(ag["ledger_1510_cents"], i["total_cents"])
        _, due = invoicing.reminders_due(self.b, "2026-04-10")
        self.assertEqual([r["reminder"] for r in due], [1])
        codes = [f["code"] for f in reports.check_books(self.b, "2026-04-10")["findings"]]
        self.assertIn("INVOICES_OVERDUE", codes)
        self.assertIn("REMINDERS_DUE", codes)


class FakeSMTP:
    sent = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host = host

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        self.user = user

    def send_message(self, msg, from_addr=None, to_addrs=None):
        FakeSMTP.sent.append((msg, from_addr, list(to_addrs)))


class Sending(Base):
    def test_no_mail_set_up(self):
        i = self.issued()
        with mock.patch.dict(os.environ, {"SMTP_URL": "", "SMTP_FROM": ""}):
            with self.assertRaises(Refused) as cm:
                tools.t_invoice(self.b, {"action": "send", "invoice_id": i["id"]}, tools.PERSON)
        self.assertIn("NO_MAIL", str(cm.exception))

    def test_agent_prepares_person_sends(self):
        i = self.issued()
        r = tools.t_invoice(self.b, {"action": "send", "invoice_id": i["id"], "message": "Hej Lisa!"}, "hermes")
        self.assertIn("waiting_for", r)
        self.assertEqual(r["send_request"]["to"], ["ekonomi@nordbygg.example"])
        self.assertEqual(tools.t_context(self.b, {}, "hermes")["invoicing"]["waiting_to_send"], 1)
        with self.assertRaises(Refused):  # the person's switch
            tools.t_settings(self.b, {"action": "set", "invoice_sending": "agent"}, "hermes")
        FakeSMTP.sent = []
        env = {"SMTP_URL": "smtp://bot%40exempel.example:pa%3Ass@mail.example:587", "SMTP_FROM": "faktura@exempel.example"}
        with mock.patch.dict(os.environ, env), mock.patch.object(mailer.smtplib, "SMTP", FakeSMTP):
            self.assertEqual(mailer.config(self.b.slug)[3:5], ("bot@exempel.example", "pa:ss"))
            done = tools.t_invoice(self.b, {"action": "send", "invoice_id": i["id"]}, tools.PERSON)
        msg, sender, rcpt = FakeSMTP.sent[0]
        self.assertEqual(sender, "faktura@exempel.example")
        self.assertEqual(rcpt, ["ekonomi@nordbygg.example", "lisa@nordbygg.example", "faktura@exempel.example"])  # bcc: the company's copy
        self.assertEqual(msg["Subject"], "Faktura 1001 från Exempelkonsult AB")
        self.assertIn("Hej Lisa!", msg.get_body(("plain",)).get_content())
        self.assertIn("OCR-nummer: 10017", msg.get_body(("plain",)).get_content())
        att = [p for p in msg.iter_attachments()]
        self.assertEqual((att[0].get_filename(), att[0].get_content()[:5]), ("faktura-1001.pdf", b"%PDF-"))
        self.assertFalse(done["waiting_to_send"])
        self.assertEqual((done["sends"][0]["prepared_by"], done["sends"][0]["sent_by"]), ("hermes", tools.PERSON))

    def test_agent_sends_when_allowed(self):
        self.b.set_settings({"invoice_sending": "agent"}, tools.PERSON)
        i = self.issued()
        FakeSMTP.sent = []
        with mock.patch.dict(os.environ, {"SMTP_URL": "smtps://u:p@mail.example", "SMTP_FROM": "f@exempel.example"}), \
                mock.patch.object(mailer.smtplib, "SMTP_SSL", FakeSMTP):
            r = tools.t_invoice(self.b, {"action": "send", "invoice_id": i["id"]}, "hermes")
        self.assertEqual(r["sent"]["recipients"], 2)
        self.assertEqual(len(FakeSMTP.sent), 1)


class Policy(Base):
    def test_held_books_hold_issuing_and_payments(self):
        self.b.set_settings({"agent_posting": "draft", "approvals": "person"}, tools.PERSON)
        d = self.draft()
        with self.assertRaises(Refused) as cm:
            tools.t_invoice(self.b, {"action": "issue", "invoice_id": d["id"]}, "hermes")
        self.assertIn("HELD_FOR_PERSON", str(cm.exception))
        i = tools.t_invoice(self.b, {"action": "issue", "invoice_id": d["id"]}, tools.PERSON)
        with self.assertRaises(Refused):
            tools.t_payment(self.b, {"number": i["number"]}, "hermes")

    def test_start_number_is_fixed_once_issued(self):
        self.b.set_settings({"invoice_start_number": "5001"}, tools.PERSON)
        self.assertEqual(self.issued()["number"], 5001)
        with self.assertRaises(Refused):
            self.b.set_settings({"invoice_start_number": "1"}, tools.PERSON)


class Pdf(Base):
    def test_english_customer_and_draft_mark(self):
        en = invoicing.save_customer(self.b, "hermes", None, name="Oslo AS", address="Karl Johans gate 1", postal_code="0154",
                                     city="Oslo", country="NO", language="en")
        d = tools.t_invoice(self.b, {"action": "create", "customer_id": en["id"], "vat_treatment": "export_services",
                                     "lines": [{"description": "Workshop – två dagar (Göteborg)", "unit_price_cents": 2500000}]}, "hermes")
        import zlib
        blob = invoicing.pdf_of(self.b, d["id"])[0]
        text = b"".join(zlib.decompress(part.split(b"stream\n", 1)[1].rsplit(b"\nendstream", 1)[0])
                        for part in blob.split(b" obj\n") if b"/FlateDecode" in part)
        for needle in (b"(INVOICE)", b"(DRAFT)", b"Total due", b"Supply outside the scope of Swedish VAT.", b"G\\366teborg"):
            self.assertIn(needle, text)


class Migration(unittest.TestCase):
    def test_export_boxes_move_in_an_old_book(self):
        path = os.path.join(tempfile.mkdtemp(), "book.sqlite")
        b = ledger.Book("old", path=path)
        b.db.execute("DELETE FROM tax_boxes WHERE box IN ('36','40','41','42')")
        b.db.executemany("INSERT INTO tax_boxes(box, account_code) VALUES (?,?)", [("35", "3105"), ("41", "3305")])
        b.db.execute("DELETE FROM settings WHERE key='box_map'")
        b.db.close()
        b = ledger.Book("old", path=path)
        m = vat_se.box_map(b)
        self.assertEqual((m["35"], m["36"], m["40"], m["41"], m["42"]), ({"3106", "3108"}, {"3105"}, {"3305"}, {"3231"}, {"3004", "3911", "3912"}))
        self.assertEqual(b.history(5)[0]["action"], "tax_box_map_updated")
        b.db.close()


if __name__ == "__main__":
    unittest.main()
