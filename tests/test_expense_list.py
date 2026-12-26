"""A list of expenses in a file: read by AgentBook itself, all of it or none, and compared with the book row by row."""
import base64
import io
import os
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="agentbook-test-"))

import ledger  # noqa: E402
import sheet  # noqa: E402
import tools  # noqa: E402
from ledger import Refused  # noqa: E402

T = {t[0]: t[1] for t in tools.TOOLS}
NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
HEAD = ["Datum", "Leverantör", "Beskrivning", "Valuta", "Belopp inkl. moms", "SEK inkl. moms", "Avdragsgill moms SEK", "Konto", "Kvitto-/fakturanr", "Flagga"]
ROWS = [["2026-01-02", "Kodverktyg Inc", "Krediter", "USD", 12.5, 119.91, 0, 5420, "2594-7660", ""],
        ["2026-01-02", "Kodverktyg Inc", "Krediter", "USD", 12.5, 119.91, 0, 5420, "2594-7661", ""],
        ["2026-02-03", "Elbutiken", "Skärm", "SEK", 2500, 2500, 500, 5410, "E-17", "kontrollera kortet"],
        [46100, "Servrar GmbH", "Server", "EUR", 11, 616.8200000000001, "0", "6540", "S-1", ""]]


def xlsx(*sheets):
    """An .xlsx with strings inline; None is a formula without a saved value."""
    def cell(v, r, c):
        ref = f"{chr(65 + c)}{r}"
        if v is None:
            return f'<c r="{ref}"><f>SUM(A1:A2)</f></c>'
        return f'<c r="{ref}"><v>{v}</v></c>' if isinstance(v, (int, float)) else f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {NS} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + "".join(
            f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, (n, _) in enumerate(sheets, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", "<Relationships>" + "".join(
            f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1)) + "</Relationships>")
        for i, (_, rows) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", f"<worksheet {NS}><sheetData>" + "".join(
                f'<row r="{r}">' + "".join(cell(v, r, c) for c, v in enumerate(row) if v != "") + "</row>" for r, row in enumerate(rows, 1)) + "</sheetData></worksheet>")
    return b.getvalue()


class ExpenseList(unittest.TestCase):
    def setUp(self):
        self.b = ledger.Book("list", path=os.path.join(tempfile.mkdtemp(), "book.sqlite"))
        self.addCleanup(self.b.db.close)
        self.b.today = lambda: "2026-12-23"
        T["manage_expense_person"](self.b, {"action": "create", "name": "Anna"}, "a")

    def call(self, **a):
        return T["manage_expenses"](self.b, a, "a")

    def take(self, raw, dry=False, **a):
        a = {"action": "import", "dry_run": dry} | a
        return self.call(**a, **({"csv": raw} if isinstance(raw, str) else {"content_base64": base64.b64encode(raw).decode()}))

    def refused(self, code, fn, *args, **kw):
        with self.assertRaises(Refused) as e:
            fn(*args, **kw)
        self.assertEqual(e.exception.code, code, e.exception.message)
        return e.exception.message

    def test_a_workbook_goes_in_as_it_is(self):
        raw = xlsx(("Sammanställning", [["Konto", "Belopp SEK inkl. moms"], [5420, 1]]), ("Kvitton", [HEAD, *ROWS, ["SUMMA", "", "", "", "", None]]))
        d = self.take(raw, dry=True)
        self.assertEqual((d["sheet"], d["rows"], d["new"], d["total_cents"], d["vat_cents"]), ("Kvitton", 4, 4, 335664, 50000))
        self.assertEqual(d["columns"]["total"], "SEK inkl. moms")  # never the dollars
        self.assertIn("Belopp inkl. moms", d["columns_not_used"])
        self.assertEqual(d["same_day_and_amount"][0]["rows"], [2, 3])
        self.assertEqual(d["remarks"][0]["row"], 4)
        self.assertEqual(self.call(action="list")["total"], 0)
        r = self.take(raw)
        self.assertEqual((r["created"], r["new_cents"]), (4, 335664))
        got = {x["reference"]: x for x in self.call(action="list")["expenses"]}
        self.assertEqual((got["S-1"]["spent_on"], got["S-1"]["total_cents"], got["S-1"]["account_code"]), ("2026-03-19", 61682, "6540"))
        self.assertEqual((got["E-17"]["vat_cents"], got["E-17"]["merchant"]), (50000, "Elbutiken"))
        again = self.take(raw)
        self.assertEqual((again["created"], again["already_in_book"]), (0, 4))

    def test_the_file_shows_what_somebody_made_up(self):
        raw = xlsx(("K", [HEAD, *ROWS]))
        one = {"action": "create", "person": "Anna", "merchant": "Kodverktyg Inc", "purpose": "x", "account_code": "5420"}
        self.call(**one, spent_on="2026-01-02", total_cents=11991, reference="2594-7660")
        self.call(**one, spent_on="2026-02-01", total_cents=9603, reference="2607-9004")  # in no file
        self.call(action="create", person="Anna", merchant="Elbutiken", purpose="Skärm", account_code="5410", spent_on="2026-02-04", total_cents=250000, reference="E-17")
        d = self.take(raw, dry=True)
        self.assertEqual((d["new"], d["already_in_book"]), (2, 2))
        self.assertEqual((d["in_book_not_in_file"]["expenses"], d["in_book_not_in_file"]["first"][0]["reference"]), (1, "2607-9004"))
        self.assertEqual([x["reference"] for x in d["in_book_but_different"]], ["E-17"])

    def test_all_of_it_or_nothing(self):
        bad = [["2026-13-02", "A", "x", "SEK", 1, 1, 0, 5420, "1", ""], ["2026-05-02", "B", "x", "SEK", 1, None, 0, 5420, "2", ""],
               ["2026-05-02", "C", "x", "SEK", 1, 1, 0, "", "3", ""], ["2027-05-02", "D", "x", "SEK", 1, 1, 0, 5420, "4", ""], ["2026-05-02", "E", "x", "SEK", -1, -1, 0, 5420, "5", ""]]
        raw = xlsx(("K", [HEAD, *ROWS, *bad]))
        d = self.take(raw, dry=True)
        self.assertEqual(sorted((p["code"], p["rows"][0]) for p in d["problems"]),
                         [("BAD_AMOUNT", 10), ("BAD_DATE", 6), ("FUTURE_DATE", 9), ("MISSING", 8), ("NO_VALUE", 7)])
        self.assertEqual(d["rows"], 9)
        self.refused("LIST_HAS_PROBLEMS", self.take, raw)
        self.assertEqual(self.call(action="list")["total"], 0)
        r = self.take(raw, skip_rows=[6, 7, 9, 10], accounts={"c": "5410"})
        self.assertEqual((r["created"], [x["row"] for x in r["left_out"]]), (5, [6, 7, 9, 10]))

    def test_the_files_own_sum_is_checked(self):
        text = "Inköpsdatum;Butik;Syfte;Belopp;Moms;Konto\n2026-03-01;Clas;Kabel;1 250,00;250,00;5410\n2026-03-02;Clas;Lampa;100,00;20,00;5410\nSumma;;;%s;;\n;;Att betala ut till Anna;;;\n"
        d = self.take(text % "1.350,00", dry=True)
        self.assertEqual((d["file_sum"], d["new"], len(d["left_out"])), ({"cents": 135000, "agrees": True}, 2, 2))
        self.assertEqual(self.take(text % "1 400,00", dry=True)["problems"][0]["code"], "SUM_DIFFERS")
        self.assertEqual(self.take(text % "1 350,00")["created"], 2)
        self.assertEqual(self.take(text % "1 350,00")["already_in_book"], 2)  # without numbers too

    def test_what_cannot_be_told_is_asked(self):
        self.refused("NO_HEADING", self.take, "Dag;Vem;Kronor\n2026-03-01;Clas;10,00\n")
        r = self.take("Dag;Vem;Kronor\n2026-03-01;Clas;10,00\n", columns={"spent_on": "Dag", "merchant": "Vem", "total": "Kronor"}, account_code="5410", purpose="Kontorsmaterial")
        self.assertEqual(r["created"], 1)
        d = self.take("Datum;Leverantör;Syfte;Valuta;Belopp;Konto\n2026-03-01;X;y;USD;10,00;5420\n", dry=True)
        self.assertEqual(d["problems"][0]["code"], "NOT_IN_SEK")
        self.refused("WHICH_SHEET", self.take, xlsx(("Ett", [HEAD, *ROWS]), ("Två", [HEAD, *ROWS])))
        self.assertEqual(self.take(xlsx(("Ett", [HEAD, *ROWS]), ("Två", [HEAD, *ROWS])), sheet="två")["created"], 4)
        self.refused("BAD_FILE", self.take, b"%PDF-1.7")
        self.refused("BAD_FILE", self.take, b"PK\x03\x04 broken")
        twice = xlsx(("K", [HEAD, ROWS[2], ROWS[2]]))
        self.assertEqual(self.take(twice, dry=True)["problems"][0], {"code": "TWICE_IN_FILE", "rows": [2, 3],
                         "message": "Elbutiken E-17 is in the file more than once: leave the extra rows out with skip_rows."})

    def test_one_receipt_on_two_accounts(self):
        raw = "Datum;Leverantör;Syfte;Belopp;Konto;Kvittonr\n2026-03-01;Bygg;Skruv;100,00;4010;B1\n2026-03-01;Bygg;Handskar;50,00;5480;B1\n"
        self.assertEqual(self.take(raw)["created"], 2)
        d = self.take(raw, dry=True)
        self.assertEqual((d["new"], d["already_in_book"], "in_book_but_different" in d), (0, 2, False))

    def test_a_workbook_with_entities_is_not_read(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("xl/workbook.xml", '<!DOCTYPE x [<!ENTITY a "b">]><workbook/>')
        self.refused("BAD_FILE", sheet.read, b.getvalue())

    def test_two_receipts_with_their_own_numbers_are_two_purchases(self):
        one = {"action": "create", "person": "Anna", "merchant": "Kodverktyg Inc", "purpose": "x", "account_code": "5420", "spent_on": "2026-01-02", "total_cents": 11991}
        self.call(**one, reference="1")
        self.assertTrue(any("two purchases" in w for w in self.call(**one, reference="2")["warnings"]))
        self.refused("DUPLICATE", self.call, **one, reference="2")
        self.refused("DUPLICATE", self.call, **one)  # nothing tells it apart

    def test_several_are_deleted_together(self):
        self.take(xlsx(("K", [HEAD, *ROWS])))
        ids = [x["id"] for x in self.call(action="list")["expenses"]]
        rep = T["generate_monthly_expense_report"](self.b, {"person": "Anna", "month": "2026-02"}, "a")["id"]
        self.refused("IN_REPORT", self.call, action="delete", expense_ids=ids)
        self.assertEqual(self.call(action="list")["total"], 4)
        T["approve_expense_report"](self.b, {"report_id": rep, "decision": "reject", "reason": "x"}, "a")
        self.assertEqual(self.call(action="delete", expense_ids=ids), {"deleted": 4, "total_cents": 335664})


if __name__ == "__main__":
    unittest.main()
