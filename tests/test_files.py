"""The documents themselves in the book: sent in once, kept as they came, shown where they belong, and out again with the year."""
import base64
import hashlib
import http.client
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))
os.environ.setdefault("MCP_KEYS", "hermes:" + "k" * 40)

import archive  # noqa: E402
import files  # noqa: E402
import ledger  # noqa: E402
import reports  # noqa: E402
import server  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in server.TOOLS}
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40


class Base(unittest.TestCase):
    def setUp(self):
        self.b = self.book()

    def book(self, name="docs"):
        b = ledger.Book(name, path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.addCleanup(b.db.close)
        b.today = lambda: "2026-12-23"
        b.set_settings({"company_name": "Test AB", "org_number": "556677-8899", "legal_form": "AB", "vat_period": "yearly"}, "person")
        return b

    def call(self, tool, book=None, **a):
        return T[tool](book or self.b, a, "claude")

    def refused(self, code, tool, book=None, **a):
        with self.assertRaises(Refused) as e:
            self.call(tool, book, **a)
        self.assertEqual(e.exception.code, code, e.exception.message)
        return e.exception.message

    def put(self, raw=PDF, name="kvitto.pdf", book=None):
        return self.call("manage_files", book, action="add", name=name, content_base64=base64.b64encode(raw).decode())

    def post(self, d="2026-03-01", n=10000, text="Papper", **kw):
        return self.call("manage_journal_entry", action="create", description=text, entry_date=d,
                         lines=[{"account_code": "6110", "debit_cents": n}, {"account_code": "1930", "credit_cents": n}], **kw)

    def codes(self):
        return {f["code"]: f for f in reports.check_books(self.b)["findings"]}

    def creative(self):
        ledger.CREATIVE = True
        self.addCleanup(setattr, ledger, "CREATIVE", False)


class Files(Base):
    def test_a_file_is_kept_as_it_came_and_once(self):
        f = self.put()
        self.assertEqual((f["ref"], f["type"], f["sha256"], f["used_by"]), ("file:1", "application/pdf", hashlib.sha256(PDF).hexdigest(), []))
        on_disk = os.path.join(self.b.dir, "documents", f["sha256"] + ".pdf")
        with open(on_disk, "rb") as fh:
            self.assertEqual(fh.read(), PDF)
        again = self.put(name="samma fil med annat namn.pdf")
        self.assertEqual((again["ref"], again["name"]), ("file:1", "kvitto.pdf"))
        self.assertIn("already", again["already_here"])
        self.assertEqual(self.codes()["FILES_UNATTACHED"]["count"], 1)
        e = self.post(documents=[{"ref": "file:1"}])
        self.assertEqual({k: e["documents"][0][k] for k in ("label", "sha256", "type")}, {"label": "kvitto.pdf", "sha256": f["sha256"], "type": "application/pdf"})
        self.assertNotIn("FILES_UNATTACHED", self.codes())
        self.assertEqual(self.put()["used_by"], [{"what": "verification", "entry_id": e["id"], "voucher": e["voucher"]}])
        self.refused("DUPLICATE", "manage_journal_entry", action="create", description="Annat", entry_date="2026-03-02", documents=[{"ref": "file:1"}],
                     lines=[{"account_code": "6110", "debit_cents": 500}, {"account_code": "1930", "credit_cents": 500}])

    def test_a_file_that_is_not_there_is_never_a_document(self):
        for ref in ("file:7", "file:kvitto", "file:"):
            self.refused("NO_FILE", "manage_journal_entry", action="create", description="x", entry_date="2026-03-01", documents=[{"label": "Kvitto", "ref": ref}],
                         lines=[{"account_code": "6110", "debit_cents": 500}, {"account_code": "1930", "credit_cents": 500}])
        self.call("manage_expense_person", action="create", name="Anna")
        x = dict(person="Anna", spent_on="2026-10-20", merchant="Pappershandeln", purpose="Pärmar", account_code="6110", total_cents=5000, vat_cents=1000, vat_rate=25)
        self.refused("NO_FILE", "manage_expenses", action="create", document={"ref": "file:7"}, **x)
        self.put()
        x = self.call("manage_expenses", action="create", document={"ref": "file:1"}, **x)
        self.assertEqual(x["document"], {"label": None, "url": None, "ref": "file:1"})
        self.assertEqual(self.call("manage_files", action="get", file_id="file:1")["used_by"][0]["expense_id"], x["id"])
        r = self.call("generate_monthly_expense_report", person="Anna", month="2026-10")
        import expenses
        v = expenses.approve(self.b, "person", r["id"])["verification"]["id"]
        self.assertEqual([d["ref"] for d in self.b.entry_out(v)["documents"]], [f"expense_report:{r['id']}", "file:1"])

    def test_only_documents_are_kept_and_names_are_only_names(self):
        for raw, name in ((b"MZ\x90\x00", "faktura.exe"), (b"#!/bin/sh\n", "x.sh"), (b"PK\x03\x04aaaa", "x.jar"), (b"\x00\x01", "x.txt"), (b"hej", "utan namn")):
            self.refused("BAD_FILE", "manage_files", action="add", name=name, content_base64=base64.b64encode(raw).decode())
        self.refused("EMPTY_FILE", "manage_files", action="add", name="x.pdf", content_base64="", upload_id=self.upload(b""))
        f = self.put(PNG, "../../etc/kvitto\x00 från <Kjell>.pdf")  # what the bytes are decides, and the path goes
        self.assertEqual((f["name"], f["type"]), ("kvitto från Kjell.pdf.png", "image/png"))
        self.assertEqual(sorted(os.listdir(os.path.join(self.b.dir, "documents"))), [f["sha256"] + ".png"])
        self.assertEqual(self.put(b"a;b\n1;2\n", "lista.csv")["type"], "text/csv")

    def upload(self, raw):
        uid = self.call("create_upload_link", purpose="sie")["upload_id"]
        os.makedirs(os.path.join(self.b.dir, "uploads"), exist_ok=True)
        with open(tools.upload_path(self.b, uid), "wb") as fh:
            fh.write(raw)
        return uid

    def test_what_is_booked_keeps_its_file(self):
        self.put()
        e = self.post(documents=[{"ref": "file:1"}])
        self.assertIn(e["voucher"], self.refused("FILE_IN_USE", "manage_files", action="delete", file_id=1))
        self.call("manage_journal_entry_document", action="remove", attachment_id=self.b.entry_out(e["id"])["documents"][0]["id"], reason="fel kvitto")
        self.refused("FILE_IN_USE", "manage_files", action="delete", file_id=1)  # kept in the record as removed, and so is the file
        with self.assertRaises(Exception) as x:
            with self.b.tx() as db:
                db.execute("DELETE FROM files")
        self.assertIn("FILE_IN_USE", str(x.exception))
        two = self.put(PDF + b"2", "tva.pdf")
        self.call("manage_files", action="delete", file_id=two["file_id"])  # sent by mistake, on nothing
        self.assertEqual(len(os.listdir(os.path.join(self.b.dir, "documents"))), 1)
        self.creative()
        gone = self.call("manage_files", action="delete", file_id=1, reason="prov")
        self.assertEqual(gone["taken_off"][0]["voucher"], e["voucher"])
        self.assertEqual(os.listdir(os.path.join(self.b.dir, "documents")), [])
        self.assertEqual(self.b.q1("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND name='files_kept_delete'")[0], 1)

    def test_a_file_changed_or_gone_is_found_and_put_back(self):
        f = self.put()
        self.post(documents=[{"ref": "file:1"}])
        p = files.path_of(self.b, f | {"ext": "pdf"})
        self.assertNotIn("FILE_DAMAGED", self.codes())
        with open(p, "wb") as fh:
            fh.write(PDF.replace(b"1.4", b"1.5"))  # as long as before
        os.utime(p, (1, 1))
        self.assertEqual(self.codes()["FILE_DAMAGED"]["files"], [1])
        self.assertFalse(self.put()["used_by"] == [])
        self.assertNotIn("FILE_DAMAGED", self.codes())
        os.remove(p)
        self.assertEqual(self.codes()["FILE_DAMAGED"]["count"], 1)
        self.put()
        self.assertNotIn("FILE_DAMAGED", self.codes())

    def test_an_emptied_book_has_no_files_left(self):
        self.creative()
        self.put()
        self.post(documents=[{"ref": "file:1"}])
        self.assertEqual(self.call("empty_book")["would_remove"]["files"], 1)
        self.call("empty_book", dry_run=False)
        self.assertFalse(os.path.exists(os.path.join(self.b.dir, "documents")))
        self.assertEqual(self.put()["ref"], "file:2")  # a number is not used again


class Archive(Base):
    def year(self):
        """A year with every kind of document in it."""
        self.put()
        self.put(PNG, "bild.png")
        a = self.post(documents=[{"label": "Kvitto Pappershandeln/Lund", "ref": "file:1"}])
        self.post("2026-04-01", 20000, "=SUMMA(A1)", documents=[{"ref": "file:1"}, {"label": "Avtal", "url": "https://example.com/avtal"}], allow_duplicate=True)
        bare = self.post("2026-05-01", 30000, "Utan underlag")
        self.call("manage_journal_entry", action="void", entry_id=bare["id"], entry_date="2026-05-02", reason="fel")
        self.call("manage_expense_person", action="create", name="Anna")
        self.call("manage_expenses", action="create", person="Anna", spent_on="2026-10-20", merchant="Pappershandeln", purpose="Pärmar", account_code="6110", total_cents=5000,
                  vat_cents=1000, vat_rate=25, document={"ref": "file:2"})
        import expenses
        expenses.approve(self.b, "person", self.call("generate_monthly_expense_report", person="Anna", month="2026-10")["id"])
        self.put(PDF + b"3", "ingenstans.pdf")
        return a

    def build(self, book=None):
        p = os.path.join(tempfile.mkdtemp(), "x.zip")
        return p, archive.build(book or self.b, 2026, p)

    def test_the_zip_says_which_file_belongs_to_what(self):
        self.year()
        said = self.call("export_accounting", fiscal_year=2026, format="archive")
        self.assertEqual((said["verifications"], said["files"], said["verifications_without_document"], said["files_on_nothing"]), (5, 2, 1, 1))
        p, made = self.build()
        self.assertEqual((made["files"], "problems" in made), (2, False))
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
            self.assertIn("underlag/A1_2026-03-01_Kvitto Pappershandeln-Lund.pdf", names)
            self.assertIn("underlag/U1_2026-10-31_Kvitto Pappershandeln 2026-10-20.png", names)
            self.assertEqual(len([n for n in names if n.startswith("underlag/")]), 2)  # the same file for two verifications lies there once
            self.assertTrue(any(n.endswith("-2026.se") for n in names))
            reg = z.read("register.csv").decode("utf-8-sig")
            self.assertIn("A1;2026-03-01;Papper;100,00;Kvitto Pappershandeln/Lund;underlag/A1_2026-03-01_Kvitto Pappershandeln-Lund.pdf;;", reg)
            self.assertIn("A2;2026-04-01;'=SUMMA(A1);", reg)  # a text is not a formula
            self.assertIn("https://example.com/avtal", reg)
            self.assertIn("A3;2026-05-01;Utan underlag;300,00;(inget underlag)", reg)
            self.assertIn("(rättelse)", reg)
            self.assertIn("Verifikationer utan underlag: 1", z.read("LÄS MIG.txt").decode())
            for line in z.read("SHA256SUMS").decode().splitlines():
                sha, name = line.split("  ", 1)
                self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(), sha, name)
            self.assertIn("Summa tillgångar", z.read("rapporter/balansrakning.csv").decode("utf-8-sig"))
            self.assertIn("Ingående saldo", z.read("rapporter/huvudbok.csv").decode("utf-8-sig"))
        self.refused("EMPTY_YEAR", "export_accounting", self.book("tom"), format="archive")

    def test_a_file_that_is_gone_is_named_in_it(self):
        self.year()
        os.remove(files.path_of(self.b, files.get(self.b, 1)))
        p, made = self.build()
        self.assertIn("file:1", made["problems"][0])
        with zipfile.ZipFile(p) as z:
            self.assertIn("file:1 kvitto.pdf", z.read("LÄS MIG.txt").decode())

    def load(self, book, path, **kw):
        uid = self.call("create_upload_link", book, purpose="archive")["upload_id"]
        os.makedirs(os.path.join(book.dir, "uploads"), exist_ok=True)
        with open(path, "rb") as src, open(tools.upload_path(book, uid), "wb") as dst:
            dst.write(src.read())
        return self.call("import_archive", book, upload_id=uid, **kw)

    def test_another_book_reads_it_with_every_receipt(self):
        self.year()
        p, _ = self.build()
        new = self.book("ny")
        dry = self.load(new, p)
        self.assertEqual((dry["dry_run"], dry["documents"]["files"], new.q1("SELECT COUNT(*) FROM entries")[0], new.q1("SELECT COUNT(*) FROM files")[0]), (True, 3, 0, 0))
        got = self.load(new, p, dry_run=False)
        self.assertEqual((got["sie"]["imported"]["verifications"], got["documents"]["files"], "damaged" in got["documents"]), (5, 3, False))
        for y in (self.b, new):
            y.rows = [(a["account_code"], a["closing_cents"]) for a in reports.trial_balance(y, fiscal_year=2026)["accounts"]]
        self.assertEqual(self.b.rows, new.rows)
        e = new.q1("SELECT id FROM entries WHERE series='A' AND number=1")[0]
        d = new.entry_out(e)["documents"][0]
        self.assertEqual((d["label"], files.read(new, files.get(new, d["ref"][5:]))), ("Kvitto Pappershandeln/Lund", PDF))
        u = [d["ref"] for d in new.entry_out(new.q1("SELECT id FROM entries WHERE series='U'")[0])["documents"]]
        self.assertTrue(u[0].startswith("arkiv 2026: expense_report:") and u[1].startswith("file:"), u)
        again = self.load(new, p, dry_run=False)  # nothing twice
        self.assertEqual((again["documents"]["files"], again["documents"]["links"], new.q1("SELECT COUNT(*) FROM attachments")[0]), (0, 0, 5))
        same = self.load(self.b, p, dry_run=False)  # and nothing new in the book it came from
        self.assertEqual((same["documents"]["files"], same["documents"]["links"]), (0, 0))
        # a year read back goes out again with all of it
        _, made = self.build(new)
        self.assertEqual(made["files"], 2)

    def test_a_zip_that_lies_is_refused_or_named(self):
        self.year()
        p, _ = self.build()
        other = os.path.join(tempfile.mkdtemp(), "y.zip")
        with zipfile.ZipFile(p) as a, zipfile.ZipFile(other, "w") as b:
            for n in a.namelist():
                b.writestr(n, b"%PDF- annat" if n.startswith("underlag/A1") else a.read(n))
        new = self.book("ny")
        got = self.load(new, other, dry_run=False)
        self.assertEqual((len(got["documents"]["damaged"]), new.q1("SELECT COUNT(*) FROM files")[0]), (2, 1))
        with zipfile.ZipFile(other, "w") as z:
            z.writestr("a.txt", "x")
        for raw in (other, __file__):
            with self.assertRaises(Refused) as e:
                self.load(new, raw)
            self.assertEqual(e.exception.code, "NOT_AN_ARCHIVE")


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.operator, server.OPERATOR = server.OPERATOR, "o" * 40
        cls.b = ledger.book("filweb")
        cls.b.set_settings({"company_name": "Test AB", "org_number": "556677-8899"}, "person")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        server.OPERATOR = cls.operator
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def go(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=20)
        self.addCleanup(c.close)
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        return r, r.read()

    def path(self, url):
        return re.sub(r"^https?://[^/]+", "", url)

    def test_a_receipt_goes_in_over_the_link_and_out_to_those_who_may(self):
        link = T["create_upload_link"](self.b, {"purpose": "document"}, "claude")
        up = self.path(link["upload_url"])
        r, raw = self.go("POST", up, PDF, **{"X-File-Name": "kvitto från Kjell.pdf".encode().decode("latin-1")})
        got = json.loads(raw)
        self.assertEqual((r.status, got["name"], got["added_by"]), (200, "kvitto från Kjell.pdf", "claude"))
        r, raw = self.go("POST", up, b"<script>alert(1)</script>", **{"X-File-Name": "x.html"})  # the same link takes the next
        web = json.loads(raw)
        self.assertEqual(r.status, 200)
        r, raw = self.go("POST", up, b"MZ", **{"X-File-Name": "x.exe"})
        self.assertEqual((r.status, json.loads(raw)["error"][:8]), (422, "BAD_FILE"))
        self.assertEqual(self.go("POST", up[:-3] + "abc", PDF)[0].status, 404)
        # the person's session sees it, nobody else does; a page is saved, never shown
        doc = f"/document/{got['file_id']}"
        self.assertEqual(self.go("GET", doc)[0].status, 401)
        cookie = server.Handler.session_cookie(None, self.b).split(";")[0]
        r, raw = self.go("GET", doc, Cookie=cookie)
        self.assertEqual((r.status, raw, r.getheader("Content-Type")), (200, PDF, "application/pdf"))
        self.assertTrue(r.getheader("Content-Disposition").startswith("inline"))
        r, raw = self.go("GET", f"/document/{web['file_id']}", Cookie=cookie)
        self.assertEqual((r.getheader("Content-Type"), r.getheader("Content-Disposition").split(";")[0]), ("application/octet-stream", "attachment"))
        self.assertIn("sandbox", r.getheader("Content-Security-Policy"))
        self.assertEqual(self.go("GET", "/document/999", Cookie=cookie)[0].status, 404)
        view = T["manage_files"](self.b, {"action": "get", "file_id": got["file_id"]}, "claude")["link"]
        self.assertEqual(self.go("GET", self.path(view))[1], PDF)

    def test_the_years_archive_over_http_and_back(self):
        f, _ = files.put(self.b, "claude", PDF + b"zip", "a.pdf")
        T["manage_journal_entry"](self.b, {"action": "create", "description": "Papper", "entry_date": "2026-03-01", "documents": [{"ref": f"file:{f['id']}"}],
                                           "lines": [{"account_code": "6110", "debit_cents": 700}, {"account_code": "1930", "credit_cents": 700}]}, "claude")
        self.assertEqual(self.go("GET", "/export/archive?fiscal_year=2026")[0].status, 401)
        link = T["export_accounting"](self.b, {"fiscal_year": 2026, "format": "archive"}, "claude")["link"]
        r, raw = self.go("GET", self.path(link))
        self.assertEqual((r.status, r.getheader("Content-Type"), int(r.getheader("Content-Length"))), (200, "application/zip", len(raw)))
        self.assertIn("arkiv.json", zipfile.ZipFile(io.BytesIO(raw)).namelist())
        left = lambda: [n for n in os.listdir(os.path.join(self.b.dir, "uploads")) if n.startswith("zip-")]
        for _ in range(50):  # the server takes it away after the answer has gone out
            if not left():
                break
            time.sleep(0.05)
        self.assertFalse(left())
        new = ledger.book("filweb2")
        up = T["create_upload_link"](new, {"purpose": "archive"}, "claude")
        r, got = self.go("POST", self.path(up["upload_url"]), raw)
        self.assertEqual((r.status, json.loads(got)["sha256"]), (200, hashlib.sha256(raw).hexdigest()))
        T["import_archive"](new, {"upload_id": up["upload_id"], "dry_run": False}, "claude")
        self.assertEqual(new.q1("SELECT COUNT(*) FROM attachments")[0], 1)


if __name__ == "__main__":
    unittest.main()
