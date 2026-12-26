"""A list in a file, Excel (.xlsx) or CSV, read by AgentBook itself.

An agent that retypes a long list misreads rows, leaves some out and fills in others, and the sum can still look
right. So the file is sent as it is, and every row comes from the file. Standard library only.
"""
import csv
import io
import re
import zipfile
from datetime import date, timedelta
from xml.etree import ElementTree

import bank
from ledger import Refused

MAX_BYTES = 60 * 1024 * 1024  # unpacked: a small zip can hold a huge file
MAX_ROWS = 5000
MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


class NoValue(str):
    """A formula whose result the file does not carry."""


def _xml(z, name):
    try:
        info = z.getinfo(name)
    except KeyError:
        raise Refused("BAD_FILE", f"The Excel file has no {name}: save it again as .xlsx, or export it as CSV.") from None
    if info.file_size > MAX_BYTES:
        raise Refused("TOO_LONG", "The Excel file is too large unpacked.")
    raw = z.read(info)
    if b"<!DOCTYPE" in raw[:2000] or b"<!ENTITY" in raw[:2000]:
        raise Refused("BAD_FILE", "The Excel file holds something a spreadsheet never does.")
    try:
        return ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        raise Refused("BAD_FILE", f"{name} in the Excel file cannot be read: save it again as .xlsx.") from None


def _column(ref):
    n = 0
    for c in re.match(r"[A-Z]*", ref or "")[0]:
        n = n * 26 + ord(c) - 64
    return n - 1


def _cell(c, shared):
    kind, v = c.get("t"), c.find(MAIN + "v")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in c.iter(MAIN + "t")).strip()
    if v is None or v.text is None:
        return NoValue("") if c.find(MAIN + "f") is not None else ""
    if kind == "s":
        return shared[int(v.text)].strip()
    if kind in (None, "n"):
        try:
            return float(v.text)
        except ValueError:
            return v.text
    return NoValue(v.text) if kind == "e" else v.text.strip()


def _xlsx(raw):
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise Refused("BAD_FILE", "The Excel file is damaged: send it again, byte for byte.") from None
    if "xl/workbook.xml" not in z.namelist():
        raise Refused("BAD_FILE", "This is not an Excel file (.xlsx). Export the list as .xlsx or CSV.")
    shared = [re.sub(r"\s+", " ", "".join(t.text or "" for t in s.iter(MAIN + "t"))) for s in _xml(z, "xl/sharedStrings.xml").iter(MAIN + "si")] \
        if "xl/sharedStrings.xml" in z.namelist() else []
    wb = _xml(z, "xl/workbook.xml")
    pr = wb.find(MAIN + "workbookPr")
    epoch = date(1904, 1, 1) if pr is not None and pr.get("date1904") in ("1", "true") else date(1899, 12, 30)
    files = {r.get("Id"): r.get("Target") for r in _xml(z, "xl/_rels/workbook.xml.rels")}
    out = []
    for s in wb.iter(MAIN + "sheet"):
        target = (files.get(s.get(REL + "id")) or "").lstrip("/")
        name = target if target.startswith("xl/") else "xl/" + target
        if name not in z.namelist() or "worksheets/" not in name:
            continue
        rows = []
        for i, r in enumerate(_xml(z, name).iter(MAIN + "row"), 1):
            cells = {}
            for j, c in enumerate(r.iter(MAIN + "c")):
                cells[_column(c.get("r")) if c.get("r") else j] = _cell(c, shared)
            rows.append((int(r.get("r") or i), [cells.get(k, "") for k in range(min(max(cells, default=-1) + 1, 200))]))
        out.append({"name": s.get("name") or "", "rows": rows, "epoch": epoch})
    return out


def _csv(raw):
    if isinstance(raw, bytes):
        try:
            raw = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raw = raw.decode("cp1252", "replace")
    text = str(raw)
    head = "\n".join(text.splitlines()[:20])
    sep = max((";", "\t", ","), key=head.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=sep)
    rows = []
    for cells in reader:
        rows.append((reader.line_num, [c.strip() for c in cells]))
    return [{"name": "", "rows": rows, "epoch": None}]


def read(raw):
    """The file's sheets: [{name, rows: [(row number in the file, cells)], epoch}]."""
    if isinstance(raw, bytes):
        if raw[:4] == b"PK\x03\x04":
            return _xlsx(raw)
        if raw[:4] == b"%PDF" or raw[:4] == b"\xd0\xcf\x11\xe0":
            raise Refused("BAD_FILE", "This is a PDF or an old Excel file (.xls): save the list as .xlsx or CSV.")
    return _csv(raw)


# --- what a cell says -----------------------------------------------------------------------------------

def blank(v):
    return v is None or (isinstance(v, str) and not v.strip())


def text(v):
    """A cell as text: 5420.0 is '5420'."""
    if isinstance(v, float):
        return str(int(v)) if v == int(v) else repr(v)
    return re.sub(r"\s+", " ", str(v or "")).strip()


def money(v, what):
    """A cell as öre. Excel keeps 616.82 as 616.8200000000001; more than half an öre off is no amount in öre."""
    if isinstance(v, NoValue):
        raise Refused("NO_VALUE", f"{what} is a formula whose result the file does not carry: open and save it in Excel.")
    if isinstance(v, float):
        if not abs(v) < 1e11:
            raise Refused("BAD_AMOUNT", f"{what}: {v!r} is not an amount.")
        n = round(v * 100)
        if abs(v * 100 - n) > 0.01:
            raise Refused("BAD_AMOUNT", f"{what}: {v!r} has more than two decimals.")
        return n
    return bank.money_text(v, what)


def day(v, what, epoch=None):
    if isinstance(v, float) and epoch and 20000 < v < 80000:
        return (epoch + timedelta(days=int(v))).isoformat()
    return bank.day_text(text(v), what)
