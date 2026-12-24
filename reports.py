"""Reports read from the posted ledger: trial balance, balance sheet, income statement, general ledger,
and the two checklists (the books' health, a month's close). Nothing here writes."""
from datetime import date, timedelta

import ledger
import vat_se
from ledger import BALANCE_TYPES, Refused, add_months, day, kr, month_end

# BAS structure, by account number. Amounts in a section are credit minus debit on the income
# statement (income positive, costs negative) and the natural side on the balance sheet.
IS_SECTIONS = [
    ("net_sales", "Nettoomsättning", "3000", "3799"),
    ("other_operating_income", "Övriga rörelseintäkter", "3800", "3999"),
    ("goods", "Råvaror, material och varor", "4000", "4999"),
    ("external", "Övriga externa kostnader", "5000", "6999"),
    ("personnel", "Personalkostnader", "7000", "7699"),
    ("depreciation", "Av- och nedskrivningar", "7700", "7899"),
    ("other_operating_costs", "Övriga rörelsekostnader", "7900", "7999"),
    ("financial", "Finansiella poster", "8000", "8799"),
    ("appropriations", "Bokslutsdispositioner", "8800", "8899"),
    ("tax", "Skatt på årets resultat", "8900", "8989"),
]
# what AgentBook itself booked for an invoice, a payment, an expense report and its payout
OWN_ENTRIES = ("SELECT entry_id FROM invoices WHERE entry_id IS NOT NULL UNION SELECT entry_id FROM invoice_payments WHERE entry_id IS NOT NULL "
               "UNION SELECT entry_id FROM expense_reports WHERE entry_id IS NOT NULL UNION SELECT paid_entry_id FROM expense_reports "
               "WHERE paid_entry_id IS NOT NULL")
RESULT_CARRIER = ("8990", "8999")  # Årets resultat: the closing entry's P&L side, not a cost
BS_SECTIONS = [
    ("intangible", "Immateriella anläggningstillgångar", "1000", "1099", "assets"),
    ("tangible", "Materiella anläggningstillgångar", "1100", "1299", "assets"),
    ("financial_fixed", "Finansiella anläggningstillgångar", "1300", "1399", "assets"),
    ("inventory", "Varulager m.m.", "1400", "1499", "assets"),
    ("receivables", "Kortfristiga fordringar", "1500", "1799", "assets"),
    ("short_investments", "Kortfristiga placeringar", "1800", "1899", "assets"),
    ("cash", "Kassa och bank", "1900", "1999", "assets"),
    ("equity", "Eget kapital", "2000", "2099", "equity_liabilities"),
    ("untaxed_reserves", "Obeskattade reserver", "2100", "2199", "equity_liabilities"),
    ("provisions", "Avsättningar", "2200", "2299", "equity_liabilities"),
    ("long_term_liabilities", "Långfristiga skulder", "2300", "2399", "equity_liabilities"),
    ("current_liabilities", "Kortfristiga skulder", "2400", "2999", "equity_liabilities"),
]


def window(book, from_date=None, to_date=None, fiscal_year=None):
    """(fiscal year, from, to): a window inside one fiscal year, by default the whole current one."""
    if fiscal_year:
        fy = int(fiscal_year)
        frm, to = book.fy_range(fy)
        return fy, day(from_date, "from_date") if from_date else frm, day(to_date, "to_date") if to_date else to
    to = day(to_date, "to_date") if to_date else None
    frm = day(from_date, "from_date") if from_date else None
    fy = book.fy_of(to or frm or book.today())
    fy_from, fy_to = book.fy_range(fy)
    frm, to = frm or fy_from, to or fy_to
    if frm < fy_from or to > fy_to:
        raise Refused("ACROSS_YEARS", f"The window {frm} – {to} crosses a fiscal year boundary ({fy_from} – {fy_to}); "
                      "report one fiscal year at a time.")
    if to < frm:
        raise Refused("BAD_PERIOD", "to_date is before from_date.")
    return fy, frm, to


def movements(book, frm, to):
    return {r[0]: (r[1], r[2]) for r in book.q(
        "SELECT l.account_code, SUM(l.debit_cents), SUM(l.credit_cents) FROM lines l JOIN entries e ON e.id=l.entry_id "
        "WHERE e.status='posted' AND e.entry_date BETWEEN ? AND ? GROUP BY l.account_code", (frm, to))}


def chart(book):
    return {r[0]: (r[1], r[2]) for r in book.q("SELECT code, name, type FROM accounts")}


def opening_at(book, fy, frm):
    """Opening balances (debit positive) at frm: the year's opening plus the year so far."""
    ob, unclosed = book.opening(fy)
    fy_from, _ = book.fy_range(fy)
    pl_before = 0
    if frm > fy_from:
        prior = movements(book, fy_from, (date.fromisoformat(frm) - timedelta(days=1)).isoformat())
        types = chart(book)
        ob = dict(ob)
        for code, (d, c) in prior.items():
            if types.get(code, ("", "", "expense"))[1] in BALANCE_TYPES:
                ob[code] = ob.get(code, 0) + d - c
            else:
                pl_before += d - c
    return ob, unclosed, pl_before


def trial_balance(book, from_date=None, to_date=None, fiscal_year=None):
    fy, frm, to = window(book, from_date, to_date, fiscal_year)
    ob, unclosed, pl_before = opening_at(book, fy, frm)
    mv = movements(book, frm, to)
    names = chart(book)
    rows, tot = [], {"opening": 0, "debit": 0, "credit": 0, "closing": 0}
    for code in sorted(set(ob) | set(mv)):
        o = ob.get(code, 0)
        d, c = mv.get(code, (0, 0))
        rows.append({"account_code": code, "account_name": names.get(code, ("?",))[0], "opening_cents": o,
                     "debit_cents": d, "credit_cents": c, "closing_cents": o + d - c})
        for k, v in (("opening", o), ("debit", d), ("credit", c), ("closing", o + d - c)):
            tot[k] += v
    return {"fiscal_year": fy, "from_date": frm, "to_date": to, "sign": "debit positive", "accounts": rows,
            "totals_cents": tot, "balanced": tot["debit"] == tot["credit"],
            **({"earlier_result_not_closed_cents": unclosed} if unclosed else {}),
            **({"result_before_window_cents": -pl_before} if pl_before else {})}


def income_statement(book, from_date=None, to_date=None, fiscal_year=None):
    fy, frm, to = window(book, from_date, to_date, fiscal_year)
    mv = movements(book, frm, to)
    names = chart(book)
    sections, result, carrier = [], 0, 0
    for key, label, lo, hi in IS_SECTIONS:
        accs = [(code, c - d) for code, (d, c) in sorted(mv.items()) if lo <= code[:4] <= hi and (c - d)]
        amt = sum(a for _, a in accs)
        result += amt
        sections.append({"key": key, "label": label, "amount_cents": amt,
                         "accounts": [{"account_code": code, "account_name": names.get(code, ("?",))[0], "amount_cents": a} for code, a in accs]})
    carrier = sum(c - d for code, (d, c) in mv.items() if RESULT_CARRIER[0] <= code[:4] <= RESULT_CARRIER[1])
    odd = sum(c - d for code, (d, c) in mv.items() if code[:1] not in "12" and not ("3000" <= code[:4] <= "8999"))
    by = {s["key"]: s["amount_cents"] for s in sections}
    operating = sum(by[k] for k in ("net_sales", "other_operating_income", "goods", "external", "personnel",
                                    "depreciation", "other_operating_costs"))
    out = {"fiscal_year": fy, "from_date": frm, "to_date": to, "sign": "income positive, costs negative",
           "sections": sections,
           "operating_result_cents": operating,
           "result_after_financial_cents": operating + by["financial"],
           "result_before_tax_cents": operating + by["financial"] + by["appropriations"],
           "tax_cents": by["tax"],
           "net_result_cents": result}
    if carrier:
        out["closing_entry"] = {"account": "8999", "amount_cents": carrier,
                                "agrees_with_net_result": -carrier == result,
                                "note": "A closing entry moved the year's result to equity (8999 against 2099); the figures above "
                                        "are the year before that move."}
    if odd:
        out["outside_structure_cents"] = odd
    return out


def balance_sheet(book, to_date=None, fiscal_year=None):
    fy, frm, to = window(book, None, to_date, fiscal_year)
    fy_from, _ = book.fy_range(fy)
    ob, unclosed = book.opening(fy)
    mv = movements(book, fy_from, to)
    names = chart(book)
    balances, year_result = {}, 0
    for code in set(ob) | set(mv):
        d, c = mv.get(code, (0, 0))
        if names.get(code, ("", "expense"))[1] in BALANCE_TYPES:
            balances[code] = (ob.get(code, 0), d - c)
        else:
            year_result += c - d
    sections, totals = [], {"assets": 0, "equity_liabilities": 0}
    for key, label, lo, hi, side in BS_SECTIONS:
        sign = 1 if side == "assets" else -1
        accs = []
        for code in sorted(balances):
            if lo <= code[:4] <= hi:
                o, m = balances[code]
                if o or m:
                    accs.append({"account_code": code, "account_name": names[code][0], "opening_cents": sign * o,
                                 "movement_cents": sign * m, "balance_cents": sign * (o + m)})
        amt = sum(a["balance_cents"] for a in accs)
        if key == "equity":
            if unclosed:
                accs.append({"account_code": None, "account_name": "Tidigare års resultat, ej överfört (inget bokslut bokat)",
                             "balance_cents": unclosed})
                amt += unclosed
            accs.append({"account_code": None, "account_name": "Årets resultat (ej bokslutat)", "balance_cents": year_result})
            amt += year_result
        totals[side] += amt
        sections.append({"key": key, "label": label, "side": side, "amount_cents": amt, "accounts": accs})
    diff = totals["assets"] - totals["equity_liabilities"]
    return {"fiscal_year": fy, "as_of": to, "opening_date": fy_from, "sections": sections,
            "total_assets_cents": totals["assets"], "total_equity_liabilities_cents": totals["equity_liabilities"],
            "balanced": diff == 0, **({"difference_cents": diff, "difference_note":
                                        "Assets and equity + liabilities differ: the opening balances (the bridge) do not "
                                        "balance. Check manage_opening_balances action=list."} if diff else {}),
            "current_year_result_cents": year_result,
            **({"earlier_result_not_closed_cents": unclosed} if unclosed else {})}


def general_ledger(book, account_code=None, from_date=None, to_date=None, fiscal_year=None, limit=500):
    fy, frm, to = window(book, from_date, to_date, fiscal_year)
    names = chart(book)
    codes = [book.need_account(account_code)["code"]] if account_code else [
        r[0] for r in book.q("SELECT DISTINCT l.account_code FROM lines l JOIN entries e ON e.id=l.entry_id "
                             "WHERE e.status='posted' AND e.entry_date BETWEEN ? AND ? ORDER BY 1", (frm, to))]
    ob, _, _ = opening_at(book, fy, frm)
    out, shown, cap = [], 0, max(1, min(int(limit or 500), 5000))
    for code in codes:
        bal = ob.get(code, 0) if names.get(code, ("", "expense"))[1] in BALANCE_TYPES else 0
        opening = bal
        rows = book.q("SELECT e.id, e.series, e.number, e.entry_date, e.description, l.debit_cents, l.credit_cents, l.description "
                      "FROM lines l JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' AND l.account_code=? "
                      "AND e.entry_date BETWEEN ? AND ? ORDER BY e.entry_date, e.series, e.number, l.id", (code, frm, to))
        tx = []
        for r in rows:
            bal += r[5] - r[6]
            if shown < cap:
                tx.append({"entry_id": r[0], "voucher": f"{r[1]}{r[2]}", "date": r[3], "description": r[7] or r[4],
                           "debit_cents": r[5], "credit_cents": r[6], "balance_cents": bal})
                shown += 1
        out.append({"account_code": code, "account_name": names.get(code, ("?",))[0], "opening_cents": opening,
                    "debit_cents": sum(r[5] for r in rows), "credit_cents": sum(r[6] for r in rows),
                    "closing_cents": bal, "transactions": tx, **({"truncated": True} if len(tx) < len(rows) else {})})
    return {"fiscal_year": fy, "from_date": frm, "to_date": to, "sign": "debit positive", "accounts": out}


# --- checklists -------------------------------------------------------------------------------------

def check_books(book, as_of=None):
    """What needs attention, most urgent first; each finding names the tool that fixes it."""
    today = day(as_of, "as_of") if as_of else book.today()
    findings = []

    def add(sev, code, text, fix=None, **more):
        findings.append({"severity": sev, "code": code, "finding": text, **({"fix": fix} if fix else {}), **more})

    import ledger
    if book.creative:
        n = book.q1("SELECT COUNT(*) FROM history WHERE action IN ('posted_deleted', 'posted_edited')")[0]
        add("medium", "CREATIVE_MODE", "This book is in CREATIVE_MODE: posted verifications can be changed and deleted"
            + (f" ({n} so far, each in the history)" if n else "") + ". Right for putting a year together after the fact or "
            "testing; before the books are final (the annual accounts, the tax return), turn it off.", count=n)
    start = book.books_start()
    if start is None:
        add("low", "EMPTY_BOOK", "The book is empty. Set the company (manage_book_settings), then the opening balances of the "
            "first year (manage_opening_balances) or import last year's SIE file (import_sie_file).",
            {"tool": "manage_book_settings", "args": {"action": "get"}})
    s = book.settings()
    if not s["company_name"]:
        add("medium", "NO_COMPANY", "The company's name is not set.", {"tool": "manage_book_settings",
                                                                       "args": {"action": "set", "company_name": "<name>"}})
    rep = book.opening_report(None)
    if rep["bridge_year"] and not rep["bridge_balanced"]:
        add("high", "BRIDGE_UNBALANCED", f"The opening balances of {rep['bridge_year']} do not balance (off by "
            f"{rep['bridge_difference_cents']} öre): every balance sheet after it is off by as much.",
            {"tool": "manage_opening_balances", "args": {"action": "list", "fiscal_year": rep["bridge_year"]}})
    # filings
    cal = vat_se.deadlines(book, frm=(date.fromisoformat(today) - timedelta(days=365)).isoformat(), days=380, today=today)
    for d in cal["deadlines"]:
        if d["status"] == "overdue":
            add("high", "FILING_OVERDUE", f"{d['label']} was due {d['due_date']} and is not recorded as filed. It may have "
                "been filed and never recorded: ask before concluding it is late.",
                {"tool": "manage_statutory_filing", "args": {"action": "record", "kind": d["kind"], "period_from": d["period_from"],
                                                             "period_to": d["period_to"], "reference": "<agency reference>"}},
                due_date=d["due_date"], label=d["label"], kind=d["kind"], period_from=d["period_from"], period_to=d["period_to"])
        elif d["status"] == "due_soon":
            fix = ({"tool": "prepare_vat_return", "args": {"from": d["period_from"], "to": d["period_to"]}}
                   if d["kind"] == "vat_return" else None)
            add("medium", "FILING_DUE_SOON", f"{d['label']} is due {d['due_date']} ({d['days_left']} days).", fix,
                due_date=d["due_date"], label=d["label"], days_left=d["days_left"])
    # drafts
    old = (date.fromisoformat(today) - timedelta(days=7)).isoformat()
    n_drafts, n_old = book.q1("SELECT COUNT(*), SUM(substr(created_at,1,10) < ?) FROM entries WHERE status='draft'", (old,))
    if n_drafts:
        policy = s["agent_posting"] == "draft"
        add("medium" if n_old else "low", "DRAFTS", f"{n_drafts} draft(s) are not in the books" +
            (f", {n_old} older than a week" if n_old else "") +
            (". Agents' bookings wait for a person to post them on the book page." if policy else "."),
            {"tool": "manage_journal_entry", "args": {"action": "list", "status": "draft"}}, count=n_drafts)
    # a year that opens with something else than its source said
    for y in book.openings():
        c = y.get("compared_with")
        if c and not c["agrees"]:
            add("high", "IB_DIFFERS", f"{y['label']} opens with other balances than {c['source']} says: "
                + ", ".join(f"{d['account_code']} {d['book_cents'] / 100:.2f} against {d['file_cents'] / 100:.2f}" for d in c["differences"][:5])
                + ". Something was booked or changed in an earlier year, or is missing there.",
                {"tool": "manage_opening_balances", "args": {"action": "list", "fiscal_year": y["fiscal_year"]}}, fiscal_year=y["fiscal_year"])
        if y["kind"] == "missing" and y["entries"]:
            add("high", "IB_MISSING", f"{y['label']} has verifications but no opening balances: its balance sheet starts from zero. "
                "Import that year's SIE file again (its #IB is read), or set them.",
                {"tool": "manage_opening_balances", "args": {"action": "list", "fiscal_year": y["fiscal_year"]}}, fiscal_year=y["fiscal_year"])
    # months left open
    start = book.kept_from()
    if start:
        m, late = start, []
        limit_month = (date.fromisoformat(today) - timedelta(days=45)).isoformat()[:7]
        closed = {r[0] for r in book.q("SELECT month FROM periods")}
        while m < limit_month:
            if m not in closed:
                late.append(m)
            m = add_months(m, 1)
        if late:
            add("medium", "MONTHS_OPEN", f"{len(late)} month(s) ended more than 45 days ago and are still open, "
                f"the first {late[0]}.", {"tool": "month_close_checklist", "args": {"month": late[0]}}, months=late[:24])
    # underlag
    n_bare = book.q1(f"SELECT COUNT(*) FROM entries e WHERE {ledger.NEEDS_DOCUMENT} AND e.origin<>'sie'")[0]
    n_sie = book.q1(f"SELECT COUNT(*) FROM entries e WHERE {ledger.NEEDS_DOCUMENT} AND e.origin='sie'")[0]
    if n_sie:
        add("low", "IMPORTED_WITHOUT_DOCUMENT", f"{n_sie} verification(s) imported from SIE have no document here: their "
            "underlag is in the system they came from. Attach it if you have it.",
            {"tool": "manage_journal_entry", "args": {"action": "list", "without_documents": True, "origin": "sie"}}, count=n_sie)
    if n_bare:
        add("medium", "NO_DOCUMENT", f"{n_bare} posted verification(s) have no document attached. Bokföringslagen (5 kap. 7 §) "
            "wants the underlag on each: the receipt, invoice or statement it was booked from.",
            {"tool": "manage_journal_entry", "args": {"action": "list", "without_documents": True}}, count=n_bare)
    import bank
    statements = bank.listing(book)
    open_ = [s for s in statements if s["unbooked"]]
    if open_:
        n = sum(s["unbooked"] for s in open_)
        add("medium", "BANK_ROWS_UNBOOKED", f"{n} row(s) on bank statement {', '.join(str(s['id']) for s in open_)} are not booked "
            f"({kr(sum(s['unbooked_cents'] for s in open_))}).",
            {"tool": "manage_bank_statement", "args": {"action": "get", "statement_id": open_[0]["id"], "show": "unbooked"}}, count=n)
    off = [s for s in statements if not s["unbooked"] and not s.get("in_drafts") and not s["agrees"]]
    if off:
        s = off[-1]
        add("high", "BANK_DIFFERS", f"Every row of bank statement {s['id']} is booked, but on {s['date_to']} the book has {kr(s['book_balance_cents'])} on "
            f"{s['account_code']} and the statement {kr(s['closing_cents'])}: {kr(s['difference_cents'])} apart. get says why.",
            {"tool": "manage_bank_statement", "args": {"action": "get", "statement_id": s["id"]}}, count=len(off), statement=s["id"])
    gaps_ = [s for s in statements if s.get("gap_before")]
    if gaps_:
        s = gaps_[0]
        add("low", "BANK_STATEMENT_GAP", f"Statement {s['id']} ({s['account_code']}) opens on {s['date_from']} with {kr(s['opening_cents'])}, but the one before closed on "
            f"{s['gap_before']['after']} with {kr(s['gap_before']['closed_with_cents'])}: a statement is missing between them.",
            {"tool": "manage_bank_statement", "args": {"action": "list"}}, count=len(gaps_))
    n_receipt = book.q1(f"SELECT COUNT(*) FROM entries e WHERE {bank.NO_RECEIPT}")[0]
    if n_receipt:
        some = [ledger.voucher(r) for r in book.q(f"SELECT * FROM entries e WHERE {bank.NO_RECEIPT} ORDER BY e.entry_date LIMIT 10")]
        add("medium", "RECEIPT_MISSING", f"{n_receipt} purchase(s) rest on the bank statement alone ({', '.join(some)}): it shows the payment, not what was "
            "bought. Attach the receipt or invoice; without it the VAT is not deductible.",
            {"tool": "manage_journal_entry_document", "args": {"action": "attach", "voucher": some[0]}}, count=n_receipt)
    # the same thing booked twice
    dups = book.q("SELECT a.id, b.id, a.entry_date FROM entries a JOIN entries b ON b.id > a.id AND b.entry_date = a.entry_date "
                  "AND COALESCE(a.reference, '') <> '' AND lower(trim(a.reference)) = lower(trim(b.reference)) "
                  "AND (SELECT SUM(debit_cents) FROM lines WHERE entry_id=a.id) = (SELECT SUM(debit_cents) FROM lines WHERE entry_id=b.id) "
                  "WHERE a.status='posted' AND b.status='posted' AND a.reverses_id IS NULL AND b.reverses_id IS NULL "
                  "AND a.reversed_by_id IS NULL AND b.reversed_by_id IS NULL "
                  # an invoice and its payment, or a report and its payout, the same day: AgentBook booked both, one of each
                  f"AND NOT (a.id IN ({OWN_ENTRIES}) AND b.id IN ({OWN_ENTRIES})) "
                  "UNION SELECT a.id, b.id, '' FROM attachments x JOIN attachments y ON y.ref = x.ref AND y.entry_id > x.entry_id "
                  "JOIN entries a ON a.id = x.entry_id JOIN entries b ON b.id = y.entry_id WHERE COALESCE(x.ref, '') <> '' "
                  "AND x.ref NOT LIKE 'invoice:%' AND x.ref NOT LIKE 'expense_report:%' "
                  "AND x.removed_at IS NULL AND y.removed_at IS NULL AND a.status='posted' AND b.status='posted' "
                  "AND a.reversed_by_id IS NULL AND b.reversed_by_id IS NULL AND a.reverses_id IS NULL AND b.reverses_id IS NULL")
    if dups:
        pairs = [f"{ledger.voucher(book.entry(x))} & {ledger.voucher(book.entry(y))}" for x, y, _ in dups[:10]]
        add("high", "POSSIBLE_DUPLICATE", f"{len(dups)} pair(s) of posted verifications look like the same thing booked twice "
            f"(same day, amount and reference, or the same document): {', '.join(pairs)}. If one is a double, void it.",
            {"tool": "manage_journal_entry", "args": {"action": "get", "entry_id": dups[0][1]}}, count=len(dups))
    # VAT accounts outside the return
    fy = book.fy_of(today)
    fy_from, fy_to = book.fy_range(fy)
    cov = vat_se.vat_return(book, add_months(fy_from[:7], -12) + "-01", fy_to)["coverage"]["unmapped_vat_accounts"]
    if cov:
        add("high", "VAT_ACCOUNT_UNMAPPED", "VAT account(s) " + ", ".join(c["account_code"] for c in cov) +
            " carry amounts but belong to no box on the VAT return: those amounts are missing from it.",
            {"tool": "manage_account_tax_boxes", "args": {"action": "list"}}, accounts=[c["account_code"] for c in cov])
    # voucher series
    gaps = book.voucher_gaps()
    if gaps:
        add("low", "VOUCHER_GAPS", f"{len(gaps)} gap(s) in voucher series (from imported history: AgentBook does not make gaps).",
            {"tool": "list_voucher_gaps", "args": {}}, gaps=gaps[:10])
    # year-end entry
    prev_from, prev_to = book.fy_range(fy - 1)
    if start and prev_to[:7] >= start and prev_to < today:
        mv = movements(book, prev_from, prev_to)
        pl = sum(c - d for code, (d, c) in mv.items() if code[:1] in "345678")
        if pl:
            add("low", "YEAR_NOT_CLOSED", f"The result of {fy - 1} ({pl} öre) has not been moved to equity: no closing entry "
                "(8999 Årets resultat) is booked for that year. The year-end has its order: VAT, tax, result.",
                {"tool": "year_end_checklist", "args": {"fiscal_year": fy - 1}},
            fiscal_year=fy - 1, result_cents=pl)
    # invoices
    import invoicing
    od = invoicing.overdue(book, today)
    if od["count"]:
        add("medium", "INVOICES_OVERDUE", f"{od['count']} invoice(s) are past their due date and unpaid "
            f"({od['outstanding_cents']} öre). Check the bank for payments first (record_invoice_payment), then remind.",
            {"tool": "invoice_overdue_check", "args": {}}, count=od["count"], amount_cents=od["outstanding_cents"])
    import expenses
    ex = expenses.summary(book)
    if ex["to_approve"]:
        add("medium", "EXPENSES_TO_APPROVE", f"{ex['to_approve']} expense report(s) wait for approval ({ex['to_approve_cents']} öre)"
            + (": the person approves them on the book page." if book.setting("expense_approval") == "person" else "."),
            {"tool": "list_expense_reports", "args": {"status": "submitted"}}, count=ex["to_approve"], amount_cents=ex["to_approve_cents"])
    if ex["to_pay"]:
        add("low", "EXPENSES_TO_PAY", f"The company owes {ex['to_pay']} approved expense report(s) ({ex['to_pay_cents']} öre). "
            "When the money has gone out, mark_expense_report_paid.",
            {"tool": "list_expense_reports", "args": {"status": "to_pay"}}, count=ex["to_pay"], amount_cents=ex["to_pay_cents"])
    old = book.q1("SELECT COUNT(*), COALESCE(SUM(total_cents), 0) FROM expenses WHERE report_id IS NULL AND spent_on < ?",
                  ((date.fromisoformat(today) - timedelta(days=45)).isoformat(),))
    if old[0]:
        add("low", "EXPENSES_UNREPORTED", f"{old[0]} expense(s) older than 45 days are in no report ({old[1]} öre). "
            "generate_monthly_expense_report gathers them.",
            {"tool": "manage_expenses", "args": {"action": "list", "status": "unreported"}}, count=old[0], amount_cents=old[1])
    noreceipt = expenses.rows(book, without_receipt=True, limit=1)["total"]
    if noreceipt:
        add("medium", "EXPENSE_RECEIPT_MISSING", f"{noreceipt} expense(s) have no receipt attached: without one the cost and "
            "its VAT are not deductible. Attach it (manage_expenses action=update document=...), also while the report waits.",
            {"tool": "manage_expenses", "args": {"action": "list", "without_receipt": True}}, count=noreceipt)
    waiting = book.q1("SELECT COUNT(*) FROM invoices WHERE send_request IS NOT NULL")[0]
    if waiting:
        add("medium", "INVOICES_TO_SEND", f"{waiting} email(s) with an invoice or a reminder are prepared and wait for the "
            "person to send them on the book page.", {"tool": "manage_invoice", "args": {"action": "list", "status": "to_send"}},
            count=waiting)
    unsent = book.q1("SELECT COUNT(*) FROM invoices WHERE status='issued' AND kind='invoice' AND sent_at IS NULL "
                     "AND send_request IS NULL AND substr(issued_at,1,10) < ?", ((date.fromisoformat(today) - timedelta(days=2)).isoformat(),))[0]
    if unsent:
        add("low", "INVOICES_NOT_SENT", f"{unsent} issued invoice(s) have not been sent (or not recorded as sent) after two days.",
            {"tool": "manage_invoice", "args": {"action": "list", "status": "to_send"}}, count=unsent)
    _, due = invoicing.reminders_due(book, today)
    if due:
        add("low", "REMINDERS_DUE", f"{len(due)} payment reminder(s) are due by the book's plan (reminder_days).",
            {"tool": "send_dunning_reminders", "args": {"dry_run": True}}, count=len(due))
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: order[f["severity"]])
    return {"as_of": today, "ok": not findings, "findings": findings,
            "next_deadlines": [d for d in cal["deadlines"] if d["status"] in ("due_soon", "upcoming")][:5],
            "calendar_note": cal["note"]}


def left_unbooked(book, frm, to):
    """What happened in a period and is in no verification yet: expenses nobody has approved, invoices not issued."""
    import expenses
    ex = expenses.rows(book, date_from=frm, date_to=to, unbooked=True, limit=1)
    inv = book.q1("SELECT COUNT(*), COALESCE(SUM(total_cents), 0) FROM invoices WHERE status='draft' AND invoice_date BETWEEN ? AND ?", (frm, to))
    return {"expenses": ex["total"], "expenses_cents": ex["total_cents"], "invoice_drafts": inv[0], "invoice_drafts_cents": inv[1]}


def month_close_checklist(book, month):
    from ledger import month_of
    m = month_of(month)
    today = book.today()
    first, last = f"{m}-01", month_end(m)
    checks = []

    def check(key, ok, text, blocking=True, fix=None):
        checks.append({"check": key, "ok": bool(ok), "blocking": blocking, "detail": text, **({"fix": fix} if fix and not ok else {})})

    closed = bool(book.q1("SELECT 1 FROM periods WHERE month=?", (m,)))
    check("month_ended", last < today, f"{m} ends {last}." if last >= today else f"{m} has ended.")
    start = book.books_start()
    prev = add_months(m, -1)
    prev_ok = not start or prev < start or bool(book.q1("SELECT 1 FROM periods WHERE month=?", (prev,)))
    check("previous_month_closed", prev_ok, f"{prev} is {'closed' if prev_ok else 'open'}.",
          fix={"tool": "month_close_checklist", "args": {"month": prev}})
    drafts = book.q1("SELECT COUNT(*) FROM entries WHERE status='draft' AND entry_date BETWEEN ? AND ?", (first, last))[0]
    check("no_drafts", not drafts, f"{drafts} draft(s) dated in the month." if drafts else "No drafts.",
          fix={"tool": "manage_journal_entry", "args": {"action": "list", "status": "draft", "date_from": first, "date_to": last}})
    d, c = book.q1("SELECT COALESCE(SUM(l.debit_cents),0), COALESCE(SUM(l.credit_cents),0) FROM lines l JOIN entries e ON e.id=l.entry_id "
                   "WHERE e.status='posted' AND e.entry_date BETWEEN ? AND ?", (first, last))
    check("balanced", d == c, f"Debit {d} = credit {c} öre." if d == c else f"Debit {d} ≠ credit {c} öre.")
    gaps = [g for g in book.voucher_gaps(book.fy_of(last))]
    check("voucher_series_unbroken", not gaps, "Voucher series unbroken." if not gaps else f"{len(gaps)} gap(s).",
          blocking=False, fix={"tool": "list_voucher_gaps", "args": {"fiscal_year": book.fy_of(last)}})
    bare, sie_bare = book.q1(f"SELECT COALESCE(SUM(e.origin<>'sie'), 0), COALESCE(SUM(e.origin='sie'), 0) FROM entries e "
                             f"WHERE {ledger.NEEDS_DOCUMENT} AND e.entry_date BETWEEN ? AND ?", (first, last))
    imported = f" {sie_bare} imported from SIE have no document here (their underlag is in the system they came from)." if sie_bare else ""
    check("documents_attached", not bare, (f"{bare} verification(s) booked here without a document." if bare else
                                           "Every verification booked here has its document." if not sie_bare else
                                           "No verification booked here lacks a document.") + imported,
          blocking=False, fix={"tool": "manage_journal_entry", "args": {"action": "list", "without_documents": True,
                                                                         "date_from": first, "date_to": last}})
    import bank
    n_bank, bank_sum, sid = bank.left_unbooked(book, first, last)
    if n_bank or book.q1("SELECT 1 FROM bank_rows WHERE row_date BETWEEN ? AND ? LIMIT 1", (first, last)):
        check("bank_rows_booked", not n_bank, "Every row of the bank statement is booked." if not n_bank else
              f"{n_bank} row(s) of the bank statement in the month ({kr(bank_sum)}) are not booked. Closed now, they are booked in a later month.",
              blocking=False, fix={"tool": "manage_bank_statement", "args": {"action": "get", "statement_id": sid, "show": "unbooked"}})
    left = left_unbooked(book, first, last)
    check("expenses_booked", not left["expenses"], "Every expense of the month is booked." if not left["expenses"] else
          f"{left['expenses']} expense(s) of the month ({kr(left['expenses_cents'])}) are not booked: they are in no report, or the "
          "report waits for approval. Closed now, they are booked in a later month.",
          blocking=False, fix={"tool": "manage_expenses", "args": {"action": "list", "unbooked": True, "date_from": first, "date_to": last}})
    check("invoices_issued", not left["invoice_drafts"], "No invoice drafts dated in the month." if not left["invoice_drafts"] else
          f"{left['invoice_drafts']} invoice draft(s) dated in the month ({kr(left['invoice_drafts_cents'])}) are not issued: issue or "
          "delete them, or they need a later date.",
          blocking=False, fix={"tool": "manage_invoice", "args": {"action": "list", "status": "draft"}})
    vp = book.setting("vat_period")
    mo = int(m[5:])
    vat_ends = vp == "monthly" or (vp == "quarterly" and mo % 3 == 0) or (vp == "yearly" and last == book.fy_range(book.fy_of(last))[1])
    if vat_ends:
        pf = first if vp == "monthly" else f"{m[:4]}-{mo - 2:02d}-01" if vp == "quarterly" else book.fy_range(book.fy_of(last))[0]
        due = vat_se.vat_due(last, yearly=vp == "yearly", eu_trade=vat_se.eu_trade(book, pf, last), legal_form=book.setting("legal_form"))
        check("vat_period_ends", True, f"A VAT period ends with the month ({pf} – {last}); its return is due {due}.",
              blocking=False)
        checks[-1]["fix"] = {"tool": "prepare_vat_return", "args": {"from": pf, "to": last}}
    ready = all(x["ok"] for x in checks if x["blocking"]) and not closed
    return {"month": m, "status": "closed" if closed else "open", "ready": ready, "checks": checks,
            "blocking": [x["check"] for x in checks if x["blocking"] and not x["ok"]],
            "next": ({"tool": "close_accounting_period", "args": {"month": m}} if ready else
                     {"note": "Closed. A correction is a new entry in an open month; a person can reopen on the book page."} if closed else None)}
