"""A list of expenses in a file (a spreadsheet of a year's receipts), taken in as it is.

AgentBook reads the rows itself. dry_run (the default) says what it read: the columns, the rows, the sums, what stops it.
Then the whole list goes in, or none of it. Nothing is passed over in silence: every row of the file is created, in the
book already, or named with why it is left out. A list read in again adds only what is new.
"""
import re
from collections import Counter, defaultdict

import expenses
import sheet
from ledger import Refused, kr

HEADS = {  # what the column is called, the surest name first
    "spent_on": ("datum", "inköpsdatum", "köpdatum", "kvittodatum", "betaldatum", "date", "spent_on", "purchase date"),
    "merchant": ("leverantör", "säljare", "butik", "handlare", "inköpsställe", "företag", "merchant", "supplier", "vendor"),
    "purpose": ("syfte", "ändamål", "avser", "beskrivning", "benämning", "vad", "text", "purpose", "description"),
    "total": ("sek inkl. moms", "belopp sek inkl. moms", "belopp inkl. moms sek", "belopp i sek", "belopp sek", "belopp (sek)", "summa sek",
              "totalt sek", "total sek", "amount sek", "sek", "belopp inkl. moms", "belopp inkl moms", "summa inkl. moms", "totalt inkl. moms",
              "belopp", "summa", "totalt", "total", "amount incl. vat", "amount"),
    "vat": ("avdragsgill moms sek", "avdragsgill moms", "moms sek", "moms i sek", "moms (sek)", "momsbelopp", "varav moms", "ingående moms",
            "moms kr", "moms", "vat sek", "vat amount", "vat"),
    "vat_rate": ("momssats", "moms %", "moms%", "vat rate", "vat %"),
    "account_code": ("konto", "kontonr", "kontonummer", "account", "account code"),
    "currency": ("valuta", "currency"),
    "reference": ("kvitto-/fakturanr", "kvittonr", "kvittonummer", "fakturanr", "fakturanummer", "kvitto nr", "referens", "receipt no",
                  "invoice no", "reference"),
    "document": ("länk", "kvittolänk", "underlag", "fil", "filnamn", "url", "file", "receipt"),
    "attendees": ("deltagare", "attendees"),
    "reverse_charge": ("omvänd moms", "omvänd skattskyldighet", "reverse charge", "reverse_charge"),
    "remark": ("flagga", "anmärkning", "kommentar", "notering", "obs", "note", "remark", "comment", "flag"),
}
SUMS = ("summa", "sum", "total", "totalt", "totalsumma", "summa totalt")


def _norm(v):
    return re.sub(r"\s+", " ", sheet.text(v)).strip().strip(":").lower()


def _columns(cells, given):
    """Which column holds what, or None when this row is no heading of an expense list."""
    heads, cols = [_norm(c) for c in cells], {}
    for key, names in HEADS.items():
        if key in given:
            if _norm(given[key]) not in heads:
                return None
            cols[key] = heads.index(_norm(given[key]))
            continue
        found = next((i for n in names for i, c in enumerate(heads) if c == n and i not in cols.values()), None)
        if found is not None:
            cols[key] = found
    return cols if "spent_on" in cols and "total" in cols and ("merchant" in cols or "purpose" in cols) else None


def _find(sheets, name, given):
    if name:
        sheets = [s for s in sheets if s["name"].lower() == str(name).strip().lower()]
        if not sheets:
            raise Refused("NO_SHEET", f"The file has no sheet called {name!r}.")
    hits = []
    for s in sheets:
        for at, (_, cells) in enumerate(s["rows"][:40]):
            cols = _columns(cells, given)
            if cols:
                hits.append((s, at, cols))
                break
    if len(hits) > 1:
        raise Refused("WHICH_SHEET", "Several sheets look like a list of expenses: " + ", ".join(repr(h[0]["name"]) for h in hits) + ". Give sheet.")
    if not hits:
        seen = [f"{s['name'] or 'the file'}: " + " | ".join(sheet.text(c) for c in cells if not sheet.blank(c))[:300]
                for s in sheets for _, cells in [r for r in s["rows"] if sum(not sheet.blank(c) for c in r[1]) > 2][:1]]
        raise Refused("NO_HEADING", "No row names a date, an amount and a merchant or purpose. Say which columns they are: "
                      "columns={spent_on: 'Datum', total: 'Belopp', merchant: 'Leverantör'}. Found: " + ("; ".join(seen) or "nothing") + ".")
    return hits[0]


def _rate(v, what):
    s = sheet.text(v).replace("%", "").replace(",", ".").strip()
    try:
        n = float(s)
    except ValueError:
        raise Refused("BAD_VAT", f"{what}: {s[:20]!r} is not a VAT rate.") from None
    n = n * 100 if 0 < n < 1 else n
    return int(round(n))


def _person(book, a):
    if a.get("person") or a.get("person_id"):
        return expenses.find_person(book, a)
    active = expenses.people(book)
    if len(active) != 1:
        raise Refused("MISSING", "person (the name) is required: who paid?")
    return active[0]


def _row(book, cell, a, by_merchant, epoch):
    """One row of the file as an expense, checked like any other."""
    x = {"kind": "receipt", "spent_on": sheet.day(cell("spent_on"), "date", epoch), "merchant": sheet.text(cell("merchant")),
         "purpose": sheet.text(cell("purpose")) or a.get("purpose"), "reference": sheet.text(cell("reference")),
         "attendees": sheet.text(cell("attendees"))}
    cur = _norm(cell("currency"))
    abroad = cur not in ("", "sek", "kr")
    in_sek = lambda key: re.search(r"\b(sek|kr)\b", cell.head(key)) or (key == "vat" and "avdragsgill" in cell.head(key))
    if abroad and not in_sek("total"):
        raise Refused("NOT_IN_SEK", f"The amount is in {cur.upper()} and no column says it in SEK: add the kronor that were paid, or say which "
                      "column has them (columns={total: '...'}).")
    x["total_cents"] = sheet.money(cell("total"), "amount")
    if x["total_cents"] <= 0:
        raise Refused("BAD_AMOUNT", "The amount is not more than 0: a refund is not an expense. Leave the row out (skip_rows) and settle it by itself.")
    vat = 0 if sheet.blank(cell("vat")) and not isinstance(cell("vat"), sheet.NoValue) else sheet.money(cell("vat"), "VAT")
    if vat and abroad and not in_sek("vat"):
        raise Refused("NOT_IN_SEK", f"The VAT is in {cur.upper()} and no column says it in SEK.")
    rate = cell("vat_rate") if not sheet.blank(cell("vat_rate")) else a.get("vat_rate")
    if rate not in (None, ""):
        x["vat_rate"] = _rate(rate, "VAT rate")
    rc = _norm(cell("reverse_charge")).replace(" ", "_")
    code = by_merchant.get(x["merchant"].lower()) or sheet.text(cell("account_code")) or a.get("account_code")
    if rc not in ("", "none", "nej", "no"):
        x |= {"reverse_charge": rc, **({"account_code": code} if code else {})}
    else:
        x |= {"account_code": code, "vat_cents": vat}
    doc = sheet.text(cell("document"))
    if doc:
        x["document"] = {"url": doc} if doc.startswith(("https://", "http://")) else {"label": doc}
    f = expenses._clean(book, x)
    if f["spent_on"] > book.today():
        raise Refused("FUTURE_DATE", f"The date is after today ({book.today()}): an expense is something already paid.")
    return f


def _groups(rows, key):
    g = defaultdict(lambda: [0, 0])
    for f in rows:
        k = key(f)
        g[k][0] += 1
        g[k][1] += f["total_cents"]
    return {k: {"expenses": n, "total_cents": t, "total": kr(t)} for k, (n, t) in sorted(g.items())}


def _brief(f):
    return {k: f[k] for k in ("id", "spent_on", "merchant", "total_cents", "reference") if f.get(k) is not None}


def take_in(book, by, raw, a):
    with book.lock:
        return _take_in(book, by, raw, a)


def _take_in(book, by, raw, a):
    dry = a.get("dry_run", True) not in (False, "false", 0, "0", "no")
    p = _person(book, a)
    if not p["active"]:
        raise Refused("INACTIVE", f"{p['name']} is marked inactive.")
    given = {("total" if k in ("total_cents", "amount") else "vat" if k == "vat_cents" else k): v for k, v in (a.get("columns") or {}).items()}
    if set(given) - set(HEADS):
        raise Refused("BAD_COLUMNS", f"columns takes {', '.join(HEADS)}, each with the heading in the file.")
    s, at, cols = _find(sheet.read(raw), a.get("sheet"), given)
    heads = s["rows"][at][1]
    body = s["rows"][at + 1:]
    if len(body) > sheet.MAX_ROWS:
        raise Refused("TOO_LONG", f"At most {sheet.MAX_ROWS} rows in one list: split it by year.")
    skip = {int(x) for x in a.get("skip_rows") or []}
    by_merchant = {str(k).strip().lower(): str(v).strip() for k, v in (a.get("accounts") or {}).items()}
    got, left, problems, remarks, sums = [], [], [], [], []
    for n, cells in body:
        if all(sheet.blank(c) and not isinstance(c, sheet.NoValue) for c in cells):
            continue

        def cell(key):
            i = cols.get(key)
            return cells[i] if i is not None and i < len(cells) else ""
        cell.head = lambda key: _norm(heads[cols[key]]) if key in cols else ""
        said = " | ".join(sheet.text(c) for c in cells if not sheet.blank(c))[:120]
        if n in skip:
            left.append({"row": n, "why": "skip_rows", "text": said})
            continue
        first = next((_norm(c) for c in cells if not sheet.blank(c)), "")
        if first in SUMS:
            if not sheet.blank(cell("total")):
                sums.append((n, sheet.money(cell("total"), f"row {n}")))
            left.append({"row": n, "why": "the file's own sum", "text": said})
            continue
        try:
            sheet.day(cell("spent_on"), "date", s["epoch"])
            dated = True
        except Refused:
            dated = False
        if not dated and sheet.blank(cell("total")) and not isinstance(cell("total"), sheet.NoValue):
            left.append({"row": n, "why": "no date and no amount", "text": said})
            continue
        try:
            got.append(_row(book, cell, a, by_merchant, s["epoch"]) | {"row": n})
        except Refused as e:
            problems.append((e.code, e.message, n))
            continue
        if not sheet.blank(cell("remark")):
            remarks.append({"row": n, "merchant": got[-1]["merchant"], "total_cents": got[-1]["total_cents"], "remark": sheet.text(cell("remark"))[:300]})
    if not got and not problems:
        raise Refused("EMPTY", "The list has a heading but no rows with a date and an amount.")
    total = sum(f["total_cents"] for f in got)
    for n, want in sums:
        if want != total and not problems:
            problems.append(("SUM_DIFFERS", f"The file's own sum is {kr(want)} and its rows make {kr(total)}. Find the difference, or leave the sum "
                             f"row out with skip_rows if it sums something else.", n))
    # one receipt on two rows for two accounts is fine; the same row twice is not
    line = lambda f: ((f["merchant"] or "").lower(), (f.get("reference") or "").lower(), f["spent_on"], f["total_cents"], f["account_code"])
    for k, c in Counter(line(f) for f in got if f.get("reference")).items():
        if c > 1:
            rows = [f for f in got if line(f) == k]
            problems += [("TWICE_IN_FILE", f"{rows[0]['merchant'] or ''} {rows[0]['reference']} is in the file more than once: leave the extra rows "
                          "out with skip_rows.", f["row"]) for f in rows]

    # what the book has already, each expense counted once
    book_has = [dict(x) for x in book.q("SELECT * FROM expenses WHERE person_id=? AND kind='receipt' ORDER BY id", (p["id"],))]
    by_ref, alike, used, new, already = defaultdict(list), defaultdict(list), set(), [], []
    same = lambda x: (x["spent_on"], x["total_cents"], (x["merchant"] or "").lower())
    for x in book_has:
        if x["reference"]:
            by_ref[(x["merchant"] or "").lower(), x["reference"].lower()].append(x)
        alike[same(x)].append(x)
    for numbered in (True, False):  # those with the same number first, so a look-alike never takes their place
        for f in got:
            if f.get("_done"):
                continue
            ref = (f.get("reference") or "").lower()
            hits = by_ref.get(((f["merchant"] or "").lower(), ref), []) if numbered and ref else \
                [] if numbered else [x for x in alike.get(same(f), []) if not (ref and x["reference"])]
            x = next((x for x in sorted(hits, key=lambda x: same(x) != same(f)) if x["id"] not in used), None)
            if x:
                used.add(x["id"])
                f["_done"] = True
                already.append((f, x))
    new = [f for f in got if not f.get("_done")]
    for f in new:
        if f.get("doc_url") and book.q1("SELECT 1 FROM expenses WHERE doc_url=?", (f["doc_url"],)):
            problems.append(("DUPLICATE", "The receipt's link is on another expense in the book already.", f["row"]))
    frm, to = min((f["spent_on"] for f in got), default=None), max((f["spent_on"] for f in got), default=None)
    extra = [x for x in book_has if x["id"] not in used and got and frm <= x["spent_on"] <= to]
    differs = [_brief(x) | {"row": f["row"], "in_file": {"spent_on": f["spent_on"], "total_cents": f["total_cents"]}}
               for f, x in already if same(f) != same(x) or f["account_code"] != x["account_code"] or f["vat_cents"] != x["vat_cents"]]
    pairs = [k for k, c in Counter(same(f) for f in got).items() if c > 1]

    o = {"dry_run": dry, "person": p["name"], "sheet": s["name"] or None,
         "columns": {k: sheet.text(heads[i]) for k, i in cols.items()},
         "columns_not_used": [sheet.text(c) for i, c in enumerate(heads) if i not in cols.values() and not sheet.blank(c)],
         "rows": len(got) + len({n for _, _, n in problems} - {f["row"] for f in got} - {n for n, _ in sums}),
         "total_cents": total, "total": kr(total), "vat_cents": sum(f["vat_cents"] for f in got), "date_from": frm, "date_to": to,
         "file_sum": {"cents": sums[0][1], "agrees": sums[0][1] == total} if sums else None,
         "months": _groups(got, lambda f: f["spent_on"][:7]), "accounts": _groups(got, lambda f: f["account_code"]),
         "new": len(new), "new_cents": sum(f["total_cents"] for f in new), "already_in_book": len(already), "left_out": left}
    if differs:
        o["in_book_but_different"] = differs[:50]
    if extra:
        o["in_book_not_in_file"] = {"expenses": len(extra), "total_cents": sum(x["total_cents"] for x in extra),
                                    "note": f"{p['name']}'s expenses in the book {frm} – {to} that the file does not have. If the file is the whole "
                                            "list, they need an explanation: tell the person.", "first": [_brief(x) for x in extra[:20]]}
    if pairs:
        o["same_day_and_amount"] = [{"rows": [f["row"] for f in got if same(f) == k], "spent_on": k[0], "merchant": k[2], "total_cents": k[1]} for k in pairs][:30]
    if remarks:
        o["remarks"] = remarks[:60]
    without = sum(1 for f in new if not (f.get("doc_ref") or f.get("doc_url")))
    if without:
        o["without_receipt"] = without
        o["warnings"] = [f"{without} have no receipt attached (a file name is kept, but is not the receipt): give document={{ref or url}} with "
                         "action=update. Without it the cost and its VAT are not deductible."]
    if problems:
        g = defaultdict(list)
        for code, message, n in problems:
            g[code, message].append(n)
        o["problems"] = [{"code": c, "message": m, "rows": sorted(set(ns))} for (c, m), ns in g.items()][:40]
        if not dry:
            first = o["problems"][0]
            raise Refused("LIST_HAS_PROBLEMS", f"Nothing was taken in: {len({n for _, _, n in problems})} rows cannot be. First, row "
                          f"{', '.join(map(str, first['rows'][:10]))}: {first['message']} dry_run=true lists them all.")
        o["next"] = "Nothing is taken in until the problems are solved: correct the file, or pass columns, accounts, account_code, purpose or skip_rows."
        return o
    if dry:
        o["next"] = (f"Check the columns and tell the person: {len(new)} expenses, {kr(o['new_cents'])}. Then the same call with dry_run=false."
                     if new else "Everything in the file is in the book already.")
        return o
    with book.tx() as db:
        ids = [expenses.insert(db, by, p["id"], f) for f in new]
        if ids:
            book.note(db, by, "expenses_imported", person=p["name"], n=len(ids), total_cents=o["new_cents"], first=ids[0], last=ids[-1])
    o |= {"created": len(ids), "expense_ids": [ids[0], ids[-1]] if ids else None,
          "next": "generate_monthly_expense_report gathers them for approval, a month at a time or the whole year (year=...)."}
    del o["dry_run"]
    return o
