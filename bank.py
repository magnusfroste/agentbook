"""Bank statements: the statement's rows in the book, ticked off as they are booked.

An agent reads the statement (a file, a picture, a page) and gives its rows. They are taken in only when they add up:
the opening balance plus the rows is the closing balance, so a row misread or left out shows before anything is
booked. Each row is then booked as its own verification with the row as its document (bank:3#14), or tied to one that
is in the book already. What is left is what nobody has booked, and the book's balance is compared with the bank's.

A row's amount is signed: + is money in. The same works for any balance account with a statement (skattekontot, 1630).
"""
import csv
import io
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from ledger import Refused, cents, day, kr, now_utc, voucher

BANK = "1930"
TAX_ACCOUNT = "1630"
TAX_ACCOUNT_ROW = re.compile(r"(Debiterad preliminärskatt|Tillgodoförd debiterad preliminärskatt|Inbetalning bokförd \d{6})\b")  # what only skattekontot says
INPUT_VAT = "2641"
OUTPUT_VAT = {25: "2611", 12: "2621", 6: "2631"}
NEAR = 5             # days between a row and a verification that may be the same thing
MAX_ROWS = 2000
MONTHS = set("januari februari mars april maj juni juli augusti september oktober november december "
             "jan feb mar apr jun jul aug sep sept okt nov dec january february march may june july august october".split())

SCHEMA = """
CREATE TABLE IF NOT EXISTS bank_statements(
  id INTEGER PRIMARY KEY AUTOINCREMENT, account_code TEXT NOT NULL REFERENCES accounts(code),
  date_from TEXT NOT NULL, date_to TEXT NOT NULL, opening_cents INTEGER NOT NULL, closing_cents INTEGER NOT NULL,
  doc_label TEXT, doc_url TEXT, doc_ref TEXT, created_by TEXT NOT NULL, created_at TEXT NOT NULL);
-- One tick: the statement's rows on one side, verifications on the other, for the same amount.
CREATE TABLE IF NOT EXISTS bank_matches(
  id INTEGER PRIMARY KEY AUTOINCREMENT, how TEXT NOT NULL CHECK (how IN ('booked','matched')),
  created_by TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bank_match_entries(
  match_id INTEGER NOT NULL REFERENCES bank_matches(id), entry_id INTEGER NOT NULL REFERENCES entries(id),
  account_code TEXT NOT NULL, UNIQUE (entry_id, account_code));
CREATE TABLE IF NOT EXISTS bank_rows(
  id INTEGER PRIMARY KEY AUTOINCREMENT, statement_id INTEGER NOT NULL REFERENCES bank_statements(id),
  position INTEGER NOT NULL, row_date TEXT NOT NULL, text TEXT NOT NULL,
  amount_cents INTEGER NOT NULL CHECK (amount_cents <> 0), balance_cents INTEGER, reference TEXT,
  match_id INTEGER REFERENCES bank_matches(id), UNIQUE (statement_id, position));
CREATE INDEX IF NOT EXISTS bank_rows_match ON bank_rows(match_id);
CREATE INDEX IF NOT EXISTS bank_rows_open ON bank_rows(row_date, amount_cents) WHERE match_id IS NULL;
"""
NET = "(SELECT COALESCE(SUM(l.debit_cents - l.credit_cents), 0) FROM lines l WHERE l.entry_id=e.id AND l.account_code=?)"
# a verification that stands: neither cancelled nor the cancelling one, and not tied to a row of this account yet
LOOSE = ("e.reversed_by_id IS NULL AND e.reverses_id IS NULL AND NOT EXISTS (SELECT 1 FROM bank_match_entries m "
         "WHERE m.entry_id=e.id AND m.account_code=?)")
# Posted here, a cost or deducted VAT in it, and nothing but the bank's row under it: the receipt is what is missing.
# The bank's own fees (657x) are on the statement itself.
NO_RECEIPT = ("e.status='posted' AND e.origin<>'sie' AND e.reversed_by_id IS NULL AND e.reverses_id IS NULL "
              "AND EXISTS (SELECT 1 FROM attachments t WHERE t.entry_id=e.id AND t.removed_at IS NULL AND t.ref LIKE 'bank:%') "
              "AND NOT EXISTS (SELECT 1 FROM attachments t WHERE t.entry_id=e.id AND t.removed_at IS NULL AND COALESCE(t.ref, '') NOT LIKE 'bank:%') "
              "AND EXISTS (SELECT 1 FROM lines l WHERE l.entry_id=e.id AND l.debit_cents>0 AND (l.account_code LIKE '264%' "
              "OR (l.account_code GLOB '[456]*' AND l.account_code NOT LIKE '657%')))")


# --- reading a bank's file --------------------------------------------------------------------------

HEADS = {
    "date": ("bokföringsdag", "bokföringsdatum", "bokförd", "bokfört", "datum", "transaktionsdag", "transaktionsdatum", "reskontradatum",
             "booking date", "date", "valutadag", "valutadatum"),
    "amount": ("belopp", "amount", "summa", "transaktionsbelopp"),
    "in": ("insättning", "insättningar", "insatt", "in", "credit", "kredit"),
    "out": ("uttag", "ut", "debit", "debet"),
    "balance": ("saldo", "bokfört saldo", "balance", "saldo efter"),
    "text": ("text", "text/mottagare", "beskrivning", "rubrik", "transaktion", "specifikation", "mottagare", "avsändare", "namn", "description",
             "meddelande", "transaktionstyp"),
    "reference": ("referens", "verifikationsnummer", "ocr", "reference"),
}


def money_text(text, what="amount"):
    """'-1 234,56', '1.234,56', '1,234.56 kr', '−95,50' as öre."""
    s = re.sub(r"(?i)\s|\u00a0|\u202f|'|kr|sek", "", str(text or "")).replace("−", "-").replace("–", "-")
    if s.endswith("-"):
        s = "-" + s[:-1]
    if "," in s and "." in s:
        s = s.replace("." if s.rfind(",") > s.rfind(".") else ",", "")
    s = s.replace(",", ".")
    try:
        n = Decimal(s) * 100
    except InvalidOperation:
        raise Refused("BAD_AMOUNT", f"{what}: {str(text)[:30]!r} is not an amount.") from None
    if n != n.to_integral_value() or abs(n) > 10 ** 13:
        raise Refused("BAD_AMOUNT", f"{what}: {str(text)[:30]!r} is not an amount in kronor and öre.")
    return int(n)


def day_text(text, what="date"):
    s = str(text or "").strip()[:10].replace("/", "-").replace(".", "-")
    if re.fullmatch(r"\d{8}", s):
        s = f"{s[:4]}-{s[4:6]}-{s[6:]}"
    if re.fullmatch(r"\d\d-\d\d-\d{4}", s):
        s = f"{s[6:]}-{s[3:5]}-{s[:2]}"
    return day(s, what)


def read_csv(raw):
    """The rows of a bank's CSV export, and what the file says around them: its balances and period, when it has no
    heading, and that it is the tax account's (skattekontot), when it is."""
    rows, frame = _read(raw)
    if any(TAX_ACCOUNT_ROW.match(r["text"]) for r in rows):
        frame["account_code"] = TAX_ACCOUNT
    return rows, frame


def _read(raw):
    """Whatever the columns are called; the lines above the heading are passed over."""
    if isinstance(raw, bytes):
        if raw[:4] == b"PK\x03\x04" or raw[:4] == b"%PDF":
            raise Refused("NOT_CSV", "This is an Excel or PDF file, not CSV: export the statement as CSV, or read it and give the rows.")
        try:
            raw = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raw = raw.decode("cp1252", "replace")
    lines = [ln for ln in str(raw).lstrip("\ufeff").splitlines() if ln.strip()]

    def columns(cells):
        cells, cols = [c.strip().strip('"').lower() for c in cells], {}
        for key, names in HEADS.items():
            found = [i for n in names for i, c in enumerate(cells) if c == n or (len(n) > 3 and c.startswith(n + " "))]
            if found:
                cols[key] = found[0]
        if "text" in cols:
            cols["texts"] = [i for i, c in enumerate(cells) if c in HEADS["text"]]
        return cols if "date" in cols and ("amount" in cols or ("in" in cols and "out" in cols)) else None

    for at, line in enumerate(lines[:40]):
        for sep in (";", "\t", ","):
            cols = columns(next(csv.reader([line], delimiter=sep), []))
            if cols:
                break
        else:
            continue
        out = []
        for n, cells in enumerate(csv.reader(io.StringIO("\n".join(lines[at + 1:])), delimiter=sep), 1):
            def cell(key):
                i = cols.get(key)
                return cells[i].strip() if i is not None and i < len(cells) else ""
            if not cell("date") or not (cell("amount") or cell("in") or cell("out")):
                continue  # a summing-up line
            amount = (money_text(cell("amount"), f"row {n}") if "amount" in cols else
                      abs(money_text(cell("in") or "0", f"row {n}")) - abs(money_text(cell("out") or "0", f"row {n}")))
            texts = [cells[i].strip() for i in cols.get("texts", ()) if i < len(cells) and cells[i].strip()]
            out.append({"date": day_text(cell("date"), f"row {n} date"), "text": " ".join(dict.fromkeys(texts)) or "(utan text)",
                        "amount_cents": amount, "balance_cents": money_text(cell("balance"), f"row {n} balance") if cell("balance") else None,
                        "reference": cell("reference") or None})
        return out, {}
    got = _headless(lines)
    if got:
        return got
    raise Refused("NOT_CSV", "No heading with a date and an amount was found (Bokföringsdag;Text;Belopp;Saldo or the like), and without one the "
                  "columns do not show by themselves which is the amount and which the balance. Read the file yourself and give rows: "
                  "[{date, text, amount_cents, balance_cents}].")


def _headless(lines):
    """A file without a heading, as Skatteverket's from skattekontot. Which column is the amount and which the balance
    is not guessed: the balance is the one that runs, on every row, by the other. None when no pair of columns does,
    or more than one."""
    def number(s):
        try:
            return money_text(s) if s.strip() else None
        except Refused:
            return None

    def is_day(s):
        try:
            return day_text(s) if re.match(r"\d{4}-?\d\d-?\d\d$", s.strip()) else None
        except Refused:
            return None

    for sep in (";", "\t", ","):
        table = [[c.strip() for c in cells] for cells in csv.reader(io.StringIO("\n".join(lines)), delimiter=sep)]
        data = [r for r in table if len(r) > 2 and is_day(r[0])]
        if not data or len({len(r) for r in data}) > 1:
            continue
        # 'Ingående saldo 2026-01-01' and 'Utgående saldo 2026-12-26', which carry no date of their own
        ends = {}
        for r in table:
            said = " ".join(r).lower()
            for key in ("ingående", "utgående"):
                if r not in data and f"{key} saldo" in said and len(r) == len(data[0]):
                    on = re.search(r"\d{4}-\d\d-\d\d", said)
                    ends[key] = (r, on and on.group())
        first = ends.get("ingående")
        cols = [i for i in range(1, len(data[0])) if all(number(r[i]) is not None for r in data)]

        def runs(rows, a, b):
            start = number(first[0][b]) if first else None
            if start is None and len(rows) < 2:
                return False
            return ((start is None or start + number(rows[0][a]) == number(rows[0][b]))
                    and all(number(x[b]) + number(y[a]) == number(y[b]) for x, y in zip(rows, rows[1:])))

        pairs = [(a, b) for a in cols for b in cols if a != b and (runs(data, a, b) or runs(data[::-1], a, b))]
        if len(pairs) != 1:
            continue
        a, b = pairs[0]
        rows = [{"date": day_text(r[0]), "text": " ".join(c for i, c in enumerate(r) if i and i not in (a, b) and c) or "(utan text)",
                 "amount_cents": number(r[a]), "balance_cents": number(r[b]), "reference": None} for r in data]
        frame = {}
        for key, cents_key, date_key in (("ingående", "opening_cents", "date_from"), ("utgående", "closing_cents", "date_to")):
            if key in ends and number(ends[key][0][b]) is not None:
                frame |= {cents_key: number(ends[key][0][b])} | ({date_key: ends[key][1]} if ends[key][1] else {})
        return rows, frame
    return None


# --- taking a statement in --------------------------------------------------------------------------

def _clean_rows(rows):
    if not isinstance(rows, list) or not rows:
        raise Refused("MISSING", "Give rows: [{date, text, amount_cents (+ in, - out), balance_cents?}], or the bank's CSV file "
                      "as csv or upload_id.")
    if len(rows) > MAX_ROWS:
        raise Refused("TOO_LONG", f"At most {MAX_ROWS} rows in one statement: split it by period.")
    out = []
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            raise Refused("BAD_ROW", f"row {i} is not an object with date, text and amount_cents.")
        n = cents(r.get("amount_cents"), f"row {i} amount_cents")
        if not n:
            continue
        bal = r.get("balance_cents")
        out.append({"date": day(r.get("date"), f"row {i} date"), "text": re.sub(r"\s+", " ", str(r.get("text") or "")).strip()[:300] or "(utan text)",
                    "amount": n, "balance": cents(bal, f"row {i} balance_cents") if bal not in (None, "") else None,
                    "reference": str(r.get("reference") or "").strip()[:200] or None})
    if not out:
        raise Refused("BAD_ROW", "No row has an amount.")
    return out


def _break(rows, opening):
    """The first row where the bank's own balance is not the one before plus the row: (index, what it should be)."""
    run = opening
    for i, r in enumerate(rows):
        run += r["amount"]
        if r["balance"] is not None and r["balance"] != run:
            return i, run
    return None


def _in_order(rows, opening):
    """Oldest first, as the balances run. Banks often list the newest first."""
    first = lambda rs: opening if opening is not None else rs[0]["balance"] - rs[0]["amount"] if rs[0]["balance"] is not None else None
    back = rows[::-1]
    if rows[0]["date"] < rows[-1]["date"]:
        return rows
    if rows[0]["date"] > rows[-1]["date"]:
        return back
    if first(back) is not None and not _break(back, first(back)) and (first(rows) is None or _break(rows, first(rows))):
        return back
    return rows


def _why_off(rows, off):
    """What a difference most often is, when a row gives it away."""
    one = next((r for r in rows if abs(r["amount"]) == abs(off)), None)
    half = next((r for r in rows if abs(r["amount"]) * 2 == abs(off)), None)
    if half:
        return f" {kr(off)} is twice {half['date']} {half['text'][:40]!r} {kr(half['amount'])}: its sign may be wrong."
    if one:
        return f" {kr(off)} is as much as {one['date']} {one['text'][:40]!r}: it may be read twice, or one like it left out."
    return ""


def add(book, by, rows, account_code=None, opening_cents=None, closing_cents=None, date_from=None, date_to=None, document=None):
    a = book.need_account(account_code or BANK)
    acc = a["code"]
    if not book.is_balance(acc):
        raise Refused("BAD_ACCOUNT", f"{acc} {a['name']} is not a balance account: a statement is of the bank account (1930) or the tax account (1630).")
    given_open = cents(opening_cents, "opening_cents") if opening_cents not in (None, "") else None
    given_close = cents(closing_cents, "closing_cents") if closing_cents not in (None, "") else None
    rows = _in_order(_clean_rows(rows), given_open)
    for x, y in zip(rows, rows[1:]):
        if y["date"] < x["date"]:
            raise Refused("BAD_ORDER", f"The rows are not in date order: {y['date']} {y['text'][:40]!r} comes after {x['date']}. Give them as the statement has them.")
    opening = given_open if given_open is not None else rows[0]["balance"] - rows[0]["amount"] if rows[0]["balance"] is not None else None
    closing = given_close if given_close is not None else rows[-1]["balance"]
    if opening is None or closing is None:
        raise Refused("MISSING", "Give opening_cents and closing_cents (ingående and utgående saldo on the statement), or balance_cents on every "
                      "row: without them nothing shows whether every row was read right.")
    broken = _break(rows, opening)
    if broken:
        i, run = broken
        r = rows[i]
        raise Refused("STATEMENT_DOES_NOT_ADD_UP", f"At {r['date']} {r['text'][:40]!r} {kr(r['amount'])} (row {i + 1}, oldest first) the balance "
                      f"should be {kr(run)}, but the statement says {kr(r['balance'])}: off by {kr(r['balance'] - run)}. Read that row and the one "
                      "before it again; a row may be missing. Nothing was taken in.")
    off = closing - opening - sum(r["amount"] for r in rows)
    if off:
        raise Refused("STATEMENT_DOES_NOT_ADD_UP", f"The opening balance {kr(opening)} and the {len(rows)} rows make {kr(closing - off)}, but the closing balance "
                      f"is {kr(closing)}: off by {kr(off)}.{_why_off(rows, off)} Read the statement again. Nothing was taken in.")
    frm = day(date_from, "date_from") if date_from else rows[0]["date"]
    to = day(date_to, "date_to") if date_to else rows[-1]["date"]
    if frm > rows[0]["date"] or to < rows[-1]["date"]:
        raise Refused("BAD_PERIOD", f"The rows run {rows[0]['date']} – {rows[-1]['date']}, outside {frm} – {to}.")
    if rows[-1]["date"] > book.today():
        raise Refused("FUTURE_DATE", f"{rows[-1]['date']} is after today ({book.today()}): a statement shows what has happened. Is the year right?")
    doc = {"label": None, "url": None, "ref": None}
    if document:
        doc = book._clean_docs([{"label": "Kontoutdrag"} | {k: v for k, v in document.items() if v}] if isinstance(document, dict) else [document])[0]
        if (doc["ref"] or "").startswith("bank:"):
            raise Refused("BAD_DOCUMENT", "bank: references are the book's own. document is where the statement itself is kept, e.g. {ref: 'scan:412'}.")
    with book.lock:
        for s in book.q("SELECT * FROM bank_statements WHERE account_code=? AND date_from<=? AND date_to>=? ORDER BY date_to DESC, id DESC", (acc, to, frm)):
            have = [(r["row_date"], r["amount_cents"], r["text"]) for r in _rows(book, s["id"])]
            if have == [(r["date"], r["amount"], r["text"]) for r in rows] and s["opening_cents"] == opening:
                return out(book, s["id"]) | {"note": f"This statement is in the book already, as {s['id']}: nothing new was taken in."}
            # one may begin the day another ends, if it goes on from its balance
            if (s["date_to"] == frm and s["closing_cents"] == opening) or (s["date_from"] == to and s["opening_cents"] == closing):
                continue
            raise Refused("STATEMENT_OVERLAPS", f"Statement {s['id']} already has {acc} for {s['date_from']} – {s['date_to']} (closing {kr(s['closing_cents'])}). "
                          f"Give only the rows after it, with opening_cents {s['closing_cents']}; or remove it first (action=remove) if it was read wrong.")
        with book.tx() as db:
            sid = db.execute("INSERT INTO bank_statements(account_code, date_from, date_to, opening_cents, closing_cents, doc_label, doc_url, doc_ref, "
                             "created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (acc, frm, to, opening, closing, doc["label"], doc["url"], doc["ref"], by, now_utc())).lastrowid
            db.executemany("INSERT INTO bank_rows(statement_id, position, row_date, text, amount_cents, balance_cents, reference) VALUES (?,?,?,?,?,?,?)",
                           [(sid, i, r["date"], r["text"], r["amount"], r["balance"], r["reference"]) for i, r in enumerate(rows, 1)])
            ticked = tick_all(book, db, by, acc)
            book.note(db, by, "bank_statement_added", None, statement=sid, code=acc, rows=len(rows), date_from=frm, date_to=to, ticked=ticked)
    return out(book, sid) | ({"ticked_off": f"{ticked} row(s) were in the book already (same day and amount) and are ticked off."} if ticked else {})


# --- ticking ----------------------------------------------------------------------------------------

def net(book, entry_id, acc):
    return book.q1("SELECT COALESCE(SUM(debit_cents - credit_cents), 0) FROM lines WHERE entry_id=? AND account_code=?", (entry_id, acc))[0]


def _label(s, r):
    return f"Kontoutdrag {s['account_code']}, rad {r['position']}: {r['row_date']} {r['text'][:90]} {kr(r['amount_cents'])}"


def tie(book, db, by, rows, entry_ids, how):
    """Tick the rows off against the verifications. A verification without a document gets the row as one."""
    s = db.execute("SELECT * FROM bank_statements WHERE id=?", (rows[0]["statement_id"],)).fetchone()
    mid = db.execute("INSERT INTO bank_matches(how, created_by, created_at) VALUES (?,?,?)", (how, by, now_utc())).lastrowid
    for eid in entry_ids:
        db.execute("INSERT INTO bank_match_entries(match_id, entry_id, account_code) VALUES (?,?,?)", (mid, eid, s["account_code"]))
        bare = not db.execute("SELECT 1 FROM attachments WHERE entry_id=? AND removed_at IS NULL", (eid,)).fetchone()
        sie = db.execute("SELECT origin='sie' FROM entries WHERE id=?", (eid,)).fetchone()[0]
        if how == "booked" or (bare and not sie):
            for r in rows:
                db.execute("INSERT INTO attachments(entry_id, label, ref, added_by, added_at) VALUES (?,?,?,?,?)",
                           (eid, _label(s, r)[:200], f"bank:{s['id']}#{r['position']}", by, now_utc()))
    db.executemany("UPDATE bank_rows SET match_id=? WHERE id=?", [(mid, r["id"]) for r in rows])
    return mid


def release(book, db, entry_id, by, why, only_changed=False):
    """The verification no longer stands for its rows (voided, deleted, changed): the rows are unbooked again."""
    for m in db.execute("SELECT match_id, account_code FROM bank_match_entries WHERE entry_id=?", (entry_id,)).fetchall():
        mid, acc = m
        if only_changed:
            want = db.execute("SELECT SUM(amount_cents) FROM bank_rows WHERE match_id=?", (mid,)).fetchone()[0]
            have = sum(net(book, r[0], acc) for r in db.execute("SELECT entry_id FROM bank_match_entries WHERE match_id=?", (mid,)).fetchall())
            if want == have:
                continue
        _untie(db, mid, by, why)


def _untie(db, mid, by, why):
    how = db.execute("SELECT how FROM bank_matches WHERE id=?", (mid,)).fetchone()[0]
    if how == "matched":  # the row was only lent to them as a document
        for r in db.execute("SELECT statement_id, position FROM bank_rows WHERE match_id=?", (mid,)).fetchall():
            db.execute("UPDATE attachments SET removed_by=?, removed_at=?, removed_reason=? WHERE ref=? AND removed_at IS NULL AND entry_id IN "
                       "(SELECT entry_id FROM bank_match_entries WHERE match_id=?)", (by, now_utc(), why, f"bank:{r[0]}#{r[1]}", mid))
    db.execute("UPDATE bank_rows SET match_id=NULL WHERE match_id=?", (mid,))
    db.execute("DELETE FROM bank_match_entries WHERE match_id=?", (mid,))
    db.execute("DELETE FROM bank_matches WHERE id=?", (mid,))


def tick(book, db, by, acc, d, amount):
    """Tick off the open rows of a day and amount when the book has just as many verifications for them: no guess."""
    rows = db.execute("SELECT r.* FROM bank_rows r JOIN bank_statements s ON s.id=r.statement_id WHERE r.match_id IS NULL AND s.account_code=? "
                      "AND r.row_date=? AND r.amount_cents=? ORDER BY r.id", (acc, d, amount)).fetchall()
    if not rows:
        return 0
    found = db.execute(f"SELECT e.id FROM entries e WHERE e.status='posted' AND e.entry_date=? AND {LOOSE} AND {NET}=? ORDER BY e.id",
                       (d, acc, acc, amount)).fetchall()
    if len(found) != len(rows):
        return 0
    for r, e in zip(rows, found):
        tie(book, db, by, [r], [e[0]], "matched")
    return len(rows)


def tick_all(book, db, by, acc=None):
    todo = db.execute("SELECT DISTINCT s.account_code, r.row_date, r.amount_cents FROM bank_rows r JOIN bank_statements s ON s.id=r.statement_id "
                      "WHERE r.match_id IS NULL" + (" AND s.account_code=?" if acc else ""), (acc,) if acc else ()).fetchall()
    return sum(tick(book, db, by, a, d, n) for a, d, n in todo)


def posted(book, db, entry_id, by):
    """A verification was just posted (an invoice payment, an expense paid back, one booked by hand): tick its row off."""
    if not db.execute("SELECT 1 FROM bank_rows WHERE match_id IS NULL LIMIT 1").fetchone():
        return
    e = db.execute("SELECT entry_date, reverses_id FROM entries WHERE id=?", (entry_id,)).fetchone()
    if e["reverses_id"]:
        return
    for acc, n in db.execute("SELECT account_code, SUM(debit_cents - credit_cents) FROM lines WHERE entry_id=? AND account_code IN "
                             "(SELECT account_code FROM bank_statements) GROUP BY account_code", (entry_id,)).fetchall():
        if n and not db.execute("SELECT 1 FROM bank_match_entries WHERE entry_id=? AND account_code=?", (entry_id, acc)).fetchone():
            tick(book, db, by, acc, e["entry_date"], n)


def near(book, acc, d, amount):
    """Verifications that may be the row: the same amount on the account, a few days off, tied to no row."""
    a, b = ((date.fromisoformat(d) + timedelta(days=n)).isoformat() for n in (-NEAR, NEAR))
    return book.q(f"SELECT e.* FROM entries e WHERE e.entry_date BETWEEN ? AND ? AND {LOOSE} AND {NET}=? ORDER BY ABS(julianday(e.entry_date)-julianday(?)) LIMIT 3",
                  (a, b, acc, acc, amount, d))


# --- reading ----------------------------------------------------------------------------------------

def statement(book, sid):
    try:
        s = book.q1("SELECT * FROM bank_statements WHERE id=?", (int(sid),))
    except (TypeError, ValueError):
        s = None
    if not s:
        have = [r[0] for r in book.q("SELECT id FROM bank_statements ORDER BY id")]
        raise Refused("NOT_FOUND", f"No bank statement {sid}. " + (f"The book has {', '.join(map(str, have[-20:]))}." if have else "The book has none: action=add."))
    return s


def _rows(book, sid):
    return book.q("SELECT * FROM bank_rows WHERE statement_id=? ORDER BY position", (sid,))


def row(book, s, position):
    try:
        r = book.q1("SELECT * FROM bank_rows WHERE statement_id=? AND position=?", (s["id"], int(position)))
    except (TypeError, ValueError):
        r = None
    if not r:
        n = book.q1("SELECT COUNT(*) FROM bank_rows WHERE statement_id=?", (s["id"],))[0]
        raise Refused("NO_SUCH_ROW", f"Statement {s['id']} has rows 1–{n}, not {position!r}.")
    return r


def ledger_balance(book, acc, d):
    """The account's balance in the book at the end of a day."""
    fy = book.fy_of(d)
    start, _ = book.fy_range(fy)
    return book.opening(fy)[0].get(acc, 0) + book.q1(
        "SELECT COALESCE(SUM(l.debit_cents - l.credit_cents), 0) FROM lines l JOIN entries e ON e.id=l.entry_id "
        "WHERE e.status='posted' AND l.account_code=? AND e.entry_date BETWEEN ? AND ?", (acc, start, d))[0]


def not_on_statement(book, s, limit=20):
    """Verifications on the account in the period that no row stands for. One and its reversal cancel out."""
    acc, frm, to = s["account_code"], s["date_from"], s["date_to"]
    rows = book.q(f"SELECT e.id, e.series, e.number, e.entry_date, e.description, {NET} AS net FROM entries e WHERE e.status='posted' "
                  "AND e.entry_date BETWEEN ? AND ? AND EXISTS (SELECT 1 FROM lines l WHERE l.entry_id=e.id AND l.account_code=?) "
                  "AND NOT EXISTS (SELECT 1 FROM bank_match_entries m WHERE m.entry_id=e.id AND m.account_code=?) "
                  "AND NOT EXISTS (SELECT 1 FROM entries o WHERE o.id IN (e.reverses_id, e.reversed_by_id) AND o.status='posted' AND o.entry_date BETWEEN ? AND ?) "
                  "ORDER BY e.entry_date, e.id", (acc, frm, to, acc, acc, frm, to))
    rows = [r for r in rows if r["net"]]
    return len(rows), sum(r["net"] for r in rows), [{"id": r["id"], "voucher": voucher(r), "date": r["entry_date"], "description": r["description"],
                                                     "amount_cents": r["net"]} for r in rows[:limit]]


def summary(book, s):
    n, left, left_sum = book.q1("SELECT COUNT(*), SUM(match_id IS NULL), COALESCE(SUM(CASE WHEN match_id IS NULL THEN amount_cents END), 0) "
                                "FROM bank_rows WHERE statement_id=?", (s["id"],))
    drafts = book.q1("SELECT COUNT(DISTINCT r.id) FROM bank_rows r JOIN bank_match_entries m ON m.match_id=r.match_id JOIN entries e ON e.id=m.entry_id "
                     "WHERE r.statement_id=? AND e.status='draft'", (s["id"],))[0]
    at = ledger_balance(book, s["account_code"], s["date_to"])
    return {"id": s["id"], "account_code": s["account_code"], "date_from": s["date_from"], "date_to": s["date_to"],
            "opening_cents": s["opening_cents"], "closing_cents": s["closing_cents"], "rows": n, "unbooked": left, "unbooked_cents": left_sum,
            **({"in_drafts": drafts} if drafts else {}), "book_balance_cents": at, "difference_cents": s["closing_cents"] - at,
            "agrees": not left and not drafts and s["closing_cents"] == at}


def out(book, sid, show="all", limit=300, offset=0, hints=True):
    s = statement(book, sid)
    head = summary(book, s)
    rows = _rows(book, s["id"])
    if show == "unbooked":
        rows = [r for r in rows if r["match_id"] is None]
    total, rows = len(rows), rows[max(0, int(offset or 0)):][:max(1, min(int(limit or 300), 1000))]
    tied = {}
    for r in book.q("SELECT m.match_id, e.id, e.series, e.number, e.status FROM bank_match_entries m JOIN entries e ON e.id=m.entry_id "
                    "JOIN bank_rows b ON b.match_id=m.match_id WHERE b.statement_id=? GROUP BY m.match_id, e.id ORDER BY e.id", (s["id"],)):
        tied.setdefault(r["match_id"], []).append(r)
    seen = Hints(book, s) if hints and head["unbooked"] else None
    lst = []
    for r in rows:
        d = {"row": r["position"], "date": r["row_date"], "text": r["text"], "amount_cents": r["amount_cents"]}
        if r["reference"]:
            d["reference"] = r["reference"]
        if r["match_id"] is not None:
            es = tied.get(r["match_id"], [])
            d["booked"] = [voucher(e) or f"draft {e['id']}" for e in es]
            d["entry_ids"] = [e["id"] for e in es]
        elif seen:
            d |= seen.of(r)
        lst.append(d)
    res = head | {"document": {k: s["doc_" + k] for k in ("label", "url", "ref") if s["doc_" + k]} or None, "added_by": s["created_by"], "added_at": s["created_at"],
                  "statement_rows": lst, **({"showing": f"{len(lst)} of {total}"} if len(lst) < total else {})}
    why = []
    before = ledger_balance(book, s["account_code"], (date.fromisoformat(s["date_from"]) - timedelta(days=1)).isoformat())
    if before != s["opening_cents"]:
        res["opening_difference_cents"] = s["opening_cents"] - before
        why.append(f"The book had {kr(before)} on {s['account_code']} before {s['date_from']}, the statement opens with {kr(s['opening_cents'])}: something earlier "
                   "is missing or booked wrong (or the opening balances are not set).")
    n, total_net, loose = not_on_statement(book, s)
    if n:
        why.append(f"{n} verification(s) on {s['account_code']} in the period, {kr(total_net)}, are on no row of the statement: look at each.")
        res["not_on_statement"] = loose
    if head["unbooked"]:
        why.append(f"{head['unbooked']} row(s) are not booked, {kr(head['unbooked_cents'])}.")
    if why:
        res["why"] = why
    return {k: v for k, v in res.items() if v is not None}


def norm(text):
    """What a row's text says without its numbers and month, so next month's is known again."""
    return " ".join(w for w in re.sub(r"[\W\d_]+", " ", text.lower()).split() if w not in MONTHS)


class Hints:
    """For a row not booked: how one like it was booked before, what in the book may be it, whose invoice it pays."""

    def __init__(self, book, s):
        import invoicing
        self.book, self.s = book, s
        self.before = {}
        for r in book.q("SELECT b.text, b.amount_cents, e.id, e.series, e.number FROM bank_rows b JOIN bank_statements t ON t.id=b.statement_id "
                        "JOIN bank_match_entries m ON m.match_id=b.match_id JOIN entries e ON e.id=m.entry_id "
                        "WHERE t.account_code=? AND e.status='posted' ORDER BY b.row_date, b.id", (s["account_code"],)):
            if norm(r["text"]):
                self.before[(norm(r["text"]), r["amount_cents"] > 0)] = r
        self.unpaid = invoicing.invoice_rows(book, status="unpaid", limit=500)[1]
        self.reports = book.q("SELECT id, title, total_cents FROM expense_reports WHERE status='approved'")

    def of(self, r):
        d, book, acc = {}, self.book, self.s["account_code"]
        maybe = near(book, acc, r["row_date"], r["amount_cents"])
        if maybe:
            d["maybe"] = [{"id": e["id"], "voucher": voucher(e) or f"draft {e['id']}", "date": e["entry_date"], "description": e["description"]} for e in maybe]
        b = self.before.get((norm(r["text"]), r["amount_cents"] > 0))
        if b:
            others = [x[0] for x in book.q("SELECT account_code FROM lines WHERE entry_id=? AND account_code<>? ORDER BY id", (b["id"], acc))]
            d["before"] = {"voucher": voucher(b), "accounts": others}
        if r["amount_cents"] > 0:
            words = set(re.findall(r"\d{3,}", f"{r['text']} {r['reference'] or ''}"))
            hit = [i for i in self.unpaid if {str(i["number"]), str(i.get("ocr") or "-")} & words] or \
                  [i for i in self.unpaid if i["outstanding_cents"] == r["amount_cents"]]
            if hit:
                d["invoices"] = [{"invoice_id": i["id"], "number": i["number"], "customer": i["customer"], "outstanding_cents": i["outstanding_cents"]} for i in hit[:3]]
        else:
            hit = [x for x in self.reports if x["total_cents"] == -r["amount_cents"]]
            if hit:
                d["expense_reports"] = [{"report_id": x["id"], "title": x["title"]} for x in hit[:3]]
        return d


def listing(book, account_code=None):
    rows = book.q("SELECT * FROM bank_statements" + (" WHERE account_code=?" if account_code else "") + " ORDER BY account_code, date_from, id",
                  (str(account_code),) if account_code else ())
    out_, last = [], {}
    for s in rows:
        d = summary(book, s)
        p = last.get(s["account_code"])
        if p and p["closing_cents"] != s["opening_cents"]:
            d["gap_before"] = {"after": p["date_to"], "closed_with_cents": p["closing_cents"]}
        last[s["account_code"]] = s
        out_.append(d)
    return out_


# --- booking ----------------------------------------------------------------------------------------

def _other_side(book, acc, amount, item):
    """The lines for a row: the bank's from the row itself, the rest from what the caller says it was."""
    total = abs(amount)
    bank_line = {"account_code": acc, "debit_cents" if amount > 0 else "credit_cents": total}
    here, there = ("debit_cents", "credit_cents") if amount > 0 else ("credit_cents", "debit_cents")
    ways = [k for k in ("account_code", "lines", "template_id") if item.get(k) not in (None, "", [])]
    if len(ways) != 1:
        raise Refused("BAD_BOOKING", "Say what the row was with one of account_code (and vat_rate), lines (the other side) or template_id.")
    if item.get("lines"):
        lines = [dict(ln) for ln in item["lines"] if isinstance(ln, dict)]
        if len(lines) != len(item["lines"]):
            raise Refused("BAD_LINES", "lines is a list of {account_code, debit_cents or credit_cents}.")
        value = lambda ln: cents(ln.get("debit_cents") or 0, "debit_cents") - cents(ln.get("credit_cents") or 0, "credit_cents")
        own = [ln for ln in lines if str(ln.get("account_code")) == acc]
        if own and sum(value(ln) for ln in own) != amount:
            raise Refused("NOT_THE_ROW", f"The lines put {kr(sum(value(ln) for ln in own))} on {acc}, but the row is {kr(amount)}. Leave {acc} out: it is taken from the row.")
        rest = sum(value(ln) for ln in lines if ln not in own)
        if rest != -amount:
            raise Refused("UNBALANCED", f"The row is {kr(amount)}, so the other side must be {total} öre in {there[:-6]}, net; the lines make {abs(rest)} in "
                          f"{'debit' if rest > 0 else 'credit'} (off by {kr(rest + amount)}).")
        return ([] if own else [bank_line]) + lines, None
    if item.get("template_id"):
        probe, lines = book.expand_template(item["template_id"], 10000)
        banks = [ln for ln in lines if ln["account_code"] == acc] or [ln for ln in lines if ln["account_code"][:2] == "19"]
        if len(banks) != 1 or not banks[0][here]:
            raise Refused("TEMPLATE_DOES_NOT_FIT", f"Template {item['template_id']} ({probe['name']}) does not {'put money in' if amount > 0 else 'pay out'} from a bank account. "
                          "Use account_code (and vat_rate), or lines.")
        t, lines = book.expand_template(item["template_id"], max(1, round(total * 10000 / banks[0][here])))
        code = banks[0]["account_code"]
        rest = [ln for ln in lines if ln["account_code"] != code]
        off = sum(ln["debit_cents"] - ln["credit_cents"] for ln in rest) + amount
        if off:  # an öre of rounding: on the largest line of the other side
            big = max((ln for ln in rest if ln[there]), key=lambda ln: ln[there])
            big[there] -= off if there == "debit_cents" else -off
        return [bank_line] + rest, t
    a = book.need_account(item["account_code"])
    if a["code"] == acc:
        raise Refused("BAD_BOOKING", f"{acc} is the statement's own account. account_code is what the money was for, or came from.")
    rate = item.get("vat_rate")
    if rate in (None, "", 0, "0") and item.get("vat_cents") in (None, "", 0):
        return [bank_line, {"account_code": a["code"], there: total}], None
    try:
        rate = int(rate) if rate not in (None, "") else None
    except (TypeError, ValueError):
        rate = -1
    if rate not in (None, 6, 12, 25):
        raise Refused("BAD_VAT", "vat_rate is 25, 12, 6 or 0.")
    if a["type"] in ("asset", "liability", "equity") and a["code"][:2] not in ("10", "11", "12"):
        raise Refused("BAD_VAT", f"{a['code']} {a['name']} is a balance account: a payment of an invoice or a debt has no VAT of its own.")
    vat = cents(item["vat_cents"], "vat_cents") if item.get("vat_cents") not in (None, "") else round(total * rate / (100 + rate))
    if not 0 <= vat < total:
        raise Refused("BAD_VAT", f"vat_cents is the VAT in the row's {kr(total)}, not {vat}.")
    if a["type"] == "revenue":
        if rate is None:
            raise Refused("BAD_VAT", "Give vat_rate on a sale: it decides the VAT account.")
        vacc = OUTPUT_VAT[rate]
    else:
        vacc = INPUT_VAT
    return [bank_line, {"account_code": a["code"], there: total - vat}, *([{"account_code": vacc, there: vat}] if vat else [])], None


def _open_row(book, s, position):
    r = row(book, s, position)
    if r["match_id"] is not None:
        es = book.q("SELECT e.* FROM entries e JOIN bank_match_entries m ON m.entry_id=e.id WHERE m.match_id=?", (r["match_id"],))
        raise Refused("ALREADY_BOOKED", f"Row {r['position']} is booked as {', '.join(voucher(e) or 'draft ' + str(e['id']) for e in es)}: nothing to do.")
    return r


def book_rows(book, by, sid, bookings, post=True, origin="agent"):
    """Several rows at once, each its own verification. One that is refused says why and does not stop the others."""
    s = statement(book, sid)
    if isinstance(bookings, dict):
        bookings = [bookings]
    if not isinstance(bookings, list) or not bookings:
        raise Refused("MISSING", "bookings is a list: [{row (or rows), account_code + vat_rate | lines | template_id, description?, documents?}].")
    done, refused = [], []
    for i, item in enumerate(bookings, 1):
        if not isinstance(item, dict):
            refused.append({"booking": i, "error": "BAD_BOOKING: not an object."})
            continue
        which = item.get("rows") if item.get("rows") not in (None, "", []) else item.get("row")
        which = which if isinstance(which, list) else [which]
        for pos in which:
            try:
                if pos in (None, ""):
                    raise Refused("MISSING", "row (or rows) is the row's number in the statement.")
                r = _open_row(book, s, pos)
                if item.get("entry_date") and item["entry_date"] != r["row_date"] and not book.q1("SELECT 1 FROM periods WHERE month=?", (r["row_date"][:7],)):
                    raise Refused("BAD_DATE", f"The row is dated {r['row_date']} and its month is open: it is booked that day. entry_date is for a row in a closed month.")
                lines, template = _other_side(book, s["account_code"], r["amount_cents"], item)
                e = book.create_entry(by, item.get("description") or r["text"], item.get("entry_date") or r["row_date"], lines,
                                      reference=item.get("reference") or r["reference"], documents=item.get("documents"), post=post, origin=origin,
                                      guard=True, allow_duplicate=item.get("allow_duplicate") in (True, "true", 1), bank_row=r, from_template=template)
                done.append({"row": r["position"], "voucher": e["voucher"] or f"draft {e['id']}", "entry_id": e["id"], "date": e["date"],
                             "text": e["description"], "amount_cents": r["amount_cents"]})
            except Refused as x:
                refused.append({"row": pos, "error": str(x)})
    head = summary(book, s)
    res = {"statement": s["id"], "booked": done, **({"refused": refused} if refused else {}), "unbooked": head["unbooked"], "unbooked_cents": head["unbooked_cents"],
           "book_balance_cents": head["book_balance_cents"], "closing_cents": s["closing_cents"], "agrees": head["agrees"]}
    ids = [d["entry_id"] for d in done]
    bare = [voucher(r) for r in book.q(f"SELECT * FROM entries e WHERE {NO_RECEIPT} AND e.id IN ({','.join('?' * len(ids))})", ids)] if ids else []
    if bare:
        res["receipts_missing"] = {"vouchers": bare, "what": "The statement shows the payment, not what was bought: attach the receipt or invoice "
                                   "(manage_journal_entry_document), or ask the person for it. Without it the VAT is not deductible."}
    return res


def twin(book, r):
    """The verification that already is this row, though nobody has tied them: booking it again would be twice."""
    s = statement(book, r["statement_id"])
    return next(iter(near(book, s["account_code"], r["row_date"], r["amount_cents"])), None)


def match(book, by, sid, positions, entries):
    """Tie rows to verifications already in the book: one to one, or several that make the same sum."""
    s = statement(book, sid)
    acc = s["account_code"]
    with book.lock:
        rows = [_open_row(book, s, p) for p in dict.fromkeys(positions)]
        ids = []
        for x in entries:
            e = book.entry(x if str(x).isdigit() else book.find_voucher(x, book.fy_of(rows[0]["row_date"])))
            v = voucher(e) or f"draft {e['id']}"
            if e["reversed_by_id"] or e["reverses_id"]:
                raise Refused("REVERSED", f"{v} is cancelled or a reversal: it stands for no money. Match the entry booked instead.")
            if book.q1("SELECT 1 FROM bank_match_entries WHERE entry_id=? AND account_code=?", (e["id"], acc)):
                raise Refused("ALREADY_MATCHED", f"{v} is tied to another row already.")
            ids.append(e["id"])
        ids = list(dict.fromkeys(ids))
        if not rows or not ids:
            raise Refused("MISSING", "Give row (or rows) and voucher (or vouchers, entry_ids).")
        want, have = sum(r["amount_cents"] for r in rows), sum(net(book, e, acc) for e in ids)
        if want != have:
            raise Refused("NOT_THE_SAME", f"The row(s) are {kr(want)} but the verification(s) put {kr(have)} on {acc}. Match what makes the same sum; "
                          "a verification with the wrong amount is voided and booked again from the row.")
        with book.tx() as db:
            tie(book, db, by, rows, ids, "matched")
            for e in ids:
                book.note(db, by, "bank_row_matched", e, statement=s["id"], rows=[r["position"] for r in rows], amount_cents=want)
    return {"statement": s["id"], "matched": {"rows": [r["position"] for r in rows], "vouchers": [voucher(book.entry(e)) or f"draft {e}" for e in ids]}} | {
        k: v for k, v in summary(book, s).items() if k in ("unbooked", "unbooked_cents", "book_balance_cents", "closing_cents", "agrees")}


def unmatch(book, by, sid, positions):
    s, freed = statement(book, sid), []
    with book.lock:
        rows = [row(book, s, p) for p in positions]
        for r in rows:
            if r["match_id"] is None:
                raise Refused("NOT_MATCHED", f"Row {r['position']} is tied to nothing.")
            if book.q1("SELECT how FROM bank_matches WHERE id=?", (r["match_id"],))[0] == "booked":
                raise Refused("BOOKED_FROM_ROW", f"Row {r['position']} was booked as a verification of its own: void that (manage_journal_entry action=void) "
                              "and the row is free again.")
        with book.tx() as db:
            for mid in {r["match_id"] for r in rows}:
                freed += [x[0] for x in db.execute("SELECT position FROM bank_rows WHERE match_id=?", (mid,))]
                _untie(db, mid, by, "raden hör inte till verifikationen")
            book.note(db, by, "bank_row_unmatched", None, statement=s["id"], rows=sorted(freed))
    return {"statement": s["id"], "freed": sorted(freed), "unbooked": summary(book, s)["unbooked"]}


def remove(book, by, sid, reason=None):
    s = statement(book, sid)
    with book.lock:
        n = book.q1("SELECT COUNT(*) FROM bank_rows r JOIN bank_matches m ON m.id=r.match_id WHERE r.statement_id=? AND m.how='booked'", (s["id"],))[0]
        if n:
            raise Refused("HAS_BOOKED_ROWS", f"{n} row(s) of statement {s['id']} are booked with the statement as their document: void those first, "
                          "or keep it and give what is missing as a new statement.")
        with book.tx() as db:
            for (mid,) in db.execute("SELECT DISTINCT match_id FROM bank_rows WHERE statement_id=? AND match_id IS NOT NULL", (s["id"],)).fetchall():
                _untie(db, mid, by, "kontoutdraget togs bort")
            db.execute("DELETE FROM bank_rows WHERE statement_id=?", (s["id"],))
            db.execute("DELETE FROM bank_statements WHERE id=?", (s["id"],))
            book.note(db, by, "bank_statement_removed", None, statement=s["id"], code=s["account_code"], date_from=s["date_from"], date_to=s["date_to"],
                      **({"reason": str(reason)[:300]} if reason else {}))
    return {"removed": s["id"]}


def of_document(book, docs):
    """The statement a document is, when somebody hangs the whole statement on a verification."""
    for d in docs:
        for col in ("ref", "url"):
            s = d.get(col) and book.q1(f"SELECT * FROM bank_statements WHERE doc_{col}=? ORDER BY id DESC", (d[col],))
            if s:
                return s, d[col]
    return None, None


def left_unbooked(book, frm, to):
    """(rows, their sum, the statement of the first) not booked in a period."""
    n, total = book.q1("SELECT COUNT(*), COALESCE(SUM(amount_cents), 0) FROM bank_rows WHERE match_id IS NULL AND row_date BETWEEN ? AND ?", (frm, to))
    r = book.q1("SELECT statement_id FROM bank_rows WHERE match_id IS NULL AND row_date BETWEEN ? AND ? ORDER BY row_date, id LIMIT 1", (frm, to)) if n else None
    return n, total, r and r[0]


def context(book):
    n, left = book.q1("SELECT COUNT(DISTINCT statement_id), COALESCE(SUM(match_id IS NULL), 0) FROM bank_rows")
    if not n:
        return {"statements": 0, "note": "Given a bank statement, take it in with manage_bank_statement and book from its rows."}
    last = book.q("SELECT account_code, MAX(date_to) FROM bank_statements GROUP BY account_code")
    return {"statements": n, "unbooked_rows": left, **({"until": {r[0]: r[1] for r in last}} if last else {})}
