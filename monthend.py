"""The month-end (månadsbokslut): what a month's close should know, and the month's report. Reads only.

The checklist has two sorts of checks. A blocking one stops the close: drafts, an earlier month open, a plan's part not booked.
The others say what a careful bookkeeper would look at before closing: does the bank agree, the tax account, are there customers or
suppliers nobody has settled, is a cost missing that comes every month, does something booked now belong to other months.
"""
import re
from datetime import date, timedelta

import bank
import expenses
import ledger
import plans
import reports
import vat_se
from ledger import add_months, kr, month_end, month_of, voucher

OLD = 45            # days after which an open customer or supplier item is worth a question
STANDS = "e.status='posted' AND e.reversed_by_id IS NULL AND e.reverses_id IS NULL"
LONG_ACCOUNTS = ("631", "5612", "698", "6910", "6950")   # insurance, vehicle tax, memberships, licences, supervision fees: often a year at a time
LONG_WORDS = re.compile(r"\b(\w*års\w*|\w*årlig\w*|helår\w*|halvår\w*|12 ?mån\w*|kvartal\w*|förskott\w*|\w*försäkring\w*|\w*licens\w*|prenumeration\w*|"
                        r"annual\w*|yearly|quarterly|subscription\w*|20\d\d ?[-/–] ?20\d\d|20\d\d/\d\d|\d+ ?år|q[1-4])\b", re.I)


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# --- does the book agree with the world -------------------------------------------------------------

def statement_state(book, acc, last):
    """An account's statement on a day: what it says, what the book says, or that there is none."""
    said = bank.ledger_balance(book, acc, last)
    d = {"account_code": acc, "account_name": book.account(acc)["name"], "book_cents": said}
    rows = book.q("SELECT * FROM bank_statements WHERE account_code=? AND date_from<=? ORDER BY date_from DESC, id DESC", (acc, last))
    if not rows:
        return d | {"covered": False}
    s = rows[0]
    to = s["date_to"]
    if to < last:  # a statement can end with its last row, days before the month does
        after = book.q1("SELECT * FROM bank_statements WHERE account_code=? AND date_from>? ORDER BY date_from, id LIMIT 1", (acc, last))
        quiet = _days(to, last) <= 7 and not book.q1(
            "SELECT 1 FROM lines l JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' AND l.account_code=? AND e.entry_date>? AND e.entry_date<=? LIMIT 1", (acc, to, last))
        if not (quiet or (after and after["opening_cents"] == s["closing_cents"])):
            return d | {"covered": False, "statement_until": to}
    got = s["opening_cents"] + book.q1("SELECT COALESCE(SUM(amount_cents), 0) FROM bank_rows WHERE statement_id=? AND row_date<=?", (s["id"], last))[0]
    unbooked = book.q1("SELECT COUNT(*) FROM bank_rows r JOIN bank_statements t ON t.id=r.statement_id WHERE t.account_code=? AND r.row_date<=? AND r.match_id IS NULL",
                       (acc, last))[0]
    return d | {"covered": True, "statement_id": s["id"], "statement_cents": got, "difference_cents": said - got, "unbooked_rows": unbooked}


def accounts_with_statements(book, first, last):
    """Bank accounts (192x-198x) and the tax account (1630) that had a balance or moved in the month."""
    fy = book.fy_of(last)
    ob, _ = book.opening(fy)
    moved = {r[0] for r in book.q("SELECT DISTINCT l.account_code FROM lines l JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' AND e.entry_date BETWEEN ? AND ? "
                                  "AND (l.account_code LIKE '19%' OR l.account_code LIKE '163%')", (first, last))}
    seen = moved | {c for c in ob if c[:2] == "19" or c[:3] == "163"} | {r[0] for r in book.q(
        "SELECT DISTINCT l.account_code FROM lines l JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' AND e.fiscal_year=? AND e.entry_date<=? "
        "AND (l.account_code LIKE '19%' OR l.account_code LIKE '163%')", (fy, last))}
    return sorted(c for c in seen if c[:3] != "191" and (c in moved or bank.ledger_balance(book, c, last)))


def open_items(book, acc, last, leave_out=None):
    """What has not been settled on a customer or supplier account: each invoice against its payment, by reference and amount,
    then by amount, the opening balance and at last the oldest first. The items add up to the account's balance."""
    sign = 1 if acc[0] == "1" else -1
    items, pays = [], []
    start = book.bridge_year()
    ob = book.opening(start)[0].get(acc, 0) * sign if start else 0
    if ob:
        first = book.fy_range(start)[0]
        (items if ob > 0 else pays).append({"date": first, "what": "ingående balans", "left": abs(ob), "opening": True})
    for r in book.q(f"SELECT e.id, e.series, e.number, e.entry_date, e.description, e.reference, l.debit_cents - l.credit_cents AS n FROM lines l JOIN entries e ON e.id=l.entry_id "
                    f"WHERE e.status='posted' AND l.account_code=? AND e.entry_date<=? "
                    + (f"AND e.id NOT IN ({leave_out}) " if leave_out else "") + "ORDER BY e.entry_date, e.id", (acc, last)):
        n = r["n"] * sign
        (items if n > 0 else pays).append({"entry_id": r["id"], "voucher": voucher(r), "date": r["entry_date"], "what": r["description"],
                                           "ref": (r["reference"] or "").strip().lower(), "left": abs(n)})
    def settle(fits):
        for p in pays:
            for it in items:
                if p["left"] and it["left"] and fits(p, it):
                    n = min(p["left"], it["left"])
                    if n < it["left"] or n < p["left"]:
                        it["partly"] = p["partly"] = True
                    p["left"] -= n
                    it["left"] -= n
    settle(lambda p, it: p.get("ref") and p["ref"] == it.get("ref") and p["left"] == it["left"])
    settle(lambda p, it: p["left"] == it["left"])
    settle(lambda p, it: it.get("opening"))
    settle(lambda p, it: True)
    left = [(it, 1) for it in items if it["left"]] + [(p, -1) for p in pays if p["left"]]
    return [{**{k: v for k, v in it.items() if k in ("entry_id", "voucher", "date", "what", "partly")}, "amount_cents": s * it["left"],
             "days": _days(it["date"], last)} for it, s in sorted(left, key=lambda x: x[0]["date"])]


def odd_items(items):
    """Those worth a question: old, or a payment that settles nothing."""
    return [i for i in items if i["days"] > OLD or i["amount_cents"] < 0]


# --- what is missing, what does not belong ----------------------------------------------------------

def usual_costs(book, month):
    """Costs booked in each of the three months before (or every third month) and not in this one: the rent, the phone bill."""
    back = [add_months(month, -i) for i in range(1, 10)]
    start = book.books_start()
    if not start or back[2] < start:
        return []
    rows = book.q(f"SELECT substr(e.entry_date, 1, 7) AS m, e.id, e.series, e.number, e.description, l.account_code AS acc, a.name, SUM(l.debit_cents - l.credit_cents) AS n "
                  f"FROM lines l JOIN entries e ON e.id=l.entry_id JOIN accounts a ON a.code=l.account_code WHERE {STANDS} AND NOT {plans.IN_PLAN} "
                  "AND a.type='expense' AND l.account_code < '7700' AND e.entry_date BETWEEN ? AND ? GROUP BY e.id, l.account_code HAVING n > 0 ORDER BY e.entry_date, e.id",
                  (back[-1] + "-01", month_end(month)))
    by_acc, by_text = {}, {}
    for r in rows:
        by_acc.setdefault(r["acc"], {}).setdefault(r["m"], []).append(r)
        by_text.setdefault((r["acc"], bank.norm(r["description"])), {}).setdefault(r["m"], []).append(r)
    out, said = [], set()

    def rhythm(per):
        if month in per:
            return None
        if all(m in per for m in back[:3]):
            return "every month"
        if back[8] >= start and all((m in per) == (i % 3 == 2) for i, m in enumerate(back)):
            return "every third month"
        return None

    for acc, per in sorted(by_acc.items()):
        how = rhythm(per)
        if how:
            said.add(acc)
            out.append(_usual(per, how))
    for (acc, text), per in sorted(by_text.items()):
        how = rhythm(per) if acc not in said and text else None
        if how:
            out.append(_usual(per, how))
    return out


def _usual(per, how):
    sums = sorted(sum(r["n"] for r in rs) for rs in per.values())
    last = per[max(per)][-1]
    return {"account_code": last["acc"], "account_name": last["name"], "what": last["description"], "how_often": how, "usual_cents": sums[len(sums) // 2],
            "last": {"month": last["m"], "voucher": voucher(last), "entry_id": last["id"]}}


def reach_beyond(book, first, last):
    """Costs of the period that look like they belong to more months than their own, big enough to matter, in no plan."""
    rows = book.q(f"SELECT e.id, e.series, e.number, e.entry_date, e.description, l.account_code AS acc, a.name, SUM(l.debit_cents - l.credit_cents) AS n "
                  f"FROM lines l JOIN entries e ON e.id=l.entry_id JOIN accounts a ON a.code=l.account_code WHERE {STANDS} AND NOT {plans.IN_PLAN} "
                  "AND NOT EXISTS (SELECT 1 FROM plans p WHERE p.source_entry_id=e.id AND p.status<>'stopped') "
                  "AND a.type='expense' AND (l.account_code LIKE '5%' OR l.account_code LIKE '6%') AND e.entry_date BETWEEN ? AND ? "
                  "GROUP BY e.id, l.account_code HAVING n >= ? ORDER BY e.entry_date, e.id", (first, last, plans.limit(first)))
    return [{"entry_id": r["id"], "voucher": voucher(r), "date": r["entry_date"], "what": r["description"], "account_code": r["acc"], "account_name": r["name"],
             "amount_cents": r["n"]} for r in rows if r["acc"].startswith(LONG_ACCOUNTS) or LONG_WORDS.search(r["description"])]


def booked_late(book, month):
    """Costs booked after the month whose text names it: the electricity of November, invoiced in December."""
    name, last = plans.SV_MONTHS[int(month[5:]) - 1], month_end(month)
    rows = book.q(f"SELECT e.id, e.series, e.number, e.entry_date, e.description, SUM(l.debit_cents - l.credit_cents) AS n FROM lines l JOIN entries e ON e.id=l.entry_id "
                  f"JOIN accounts a ON a.code=l.account_code WHERE {STANDS} AND NOT {plans.IN_PLAN} AND a.type='expense' AND l.account_code < '7700' "
                  "AND e.entry_date > ? AND e.entry_date <= ? GROUP BY e.id HAVING n >= ? ORDER BY e.entry_date, e.id",
                  (last, month_end(add_months(month, 2)), plans.limit(last)))
    return [{"entry_id": r["id"], "voucher": voucher(r), "date": r["entry_date"], "what": r["description"], "amount_cents": r["n"]} for r in rows
            if re.search(rf"\b{name}\b", r["description"].lower()) and not re.search(r"\b20\d\d\b", r["description"].replace(month[:4], ""))]


def waits_without_plan(book, last):
    """What lies on 17xx (paid ahead) and 296x-299x (accrued, received ahead), booked by hand, and no plan will bring back: a part of a
    yearly premium set aside and forgotten, an accrual nobody turns back when the invoice comes."""
    accs = [r[0] for r in book.q("SELECT code FROM accounts WHERE code LIKE '17%' OR code BETWEEN '2960' AND '2999' ORDER BY code")]
    out = []
    for acc in accs:
        # one that brings its own amount to the account (move) says nothing about what was there before
        ps = book.q("SELECT source_entry_id, total_cents FROM plans WHERE balance_account=? AND move=0 AND status<>'stopped' AND kind IN ('prepaid_cost','prepaid_income')", (acc,))
        sources, loose = {p[0] for p in ps if p[0]}, sum(p[1] for p in ps if not p[0])
        for i in open_items(book, acc, last, "SELECT entry_id FROM plan_entries"):
            if i.get("entry_id") in sources:
                continue
            if 0 < i["amount_cents"] <= loose:
                loose -= i["amount_cents"]
                continue
            if abs(i["amount_cents"]) >= 100000:
                out.append({"account_code": acc, "account_name": book.account(acc)["name"], **i})
    return out


def vat_before_the_invoice(book, first, last):
    """Accruals with input VAT in them: it is deducted when the invoice is there, never on a cost estimated ahead of it."""
    rows = book.q(f"SELECT e.id, e.series, e.number, e.entry_date, e.description, (SELECT SUM(l.debit_cents) FROM lines l WHERE l.entry_id=e.id AND l.account_code LIKE '264%') AS vat "
                  f"FROM entries e WHERE {STANDS} AND e.entry_date BETWEEN ? AND ? AND vat > 0 AND EXISTS (SELECT 1 FROM lines l WHERE l.entry_id=e.id AND l.credit_cents>0 "
                  "AND l.account_code BETWEEN '2960' AND '2999') ORDER BY e.entry_date, e.id", (first, last))
    return [{"entry_id": r["id"], "voucher": voucher(r), "date": r["entry_date"], "what": r["description"], "amount_cents": r["vat"]} for r in rows]


def not_written_down(book, last):
    """Assets that wear out, with a value left, and neither a plan nor depreciation booked in the last twelve months."""
    fy = book.fy_of(last)
    tb = reports.trial_balance(book, to_date=last, fiscal_year=fy)["accounts"]
    groups = {}
    for a in tb:
        g = a["account_code"][:3]
        if plans.DEPRECIATION.get(g):
            groups.setdefault(plans.wear(book, g)[:3], []).append(a)
    out = []
    for g, accs in sorted(groups.items()):
        value = sum(a["closing_cents"] for a in accs)
        if value <= 0 or book.q1("SELECT 1 FROM plans WHERE kind='depreciation' AND substr(balance_account, 1, 3)=? AND status<>'stopped'", (g,)):
            continue
        if book.q1("SELECT 1 FROM lines l JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' AND l.credit_cents>0 AND l.account_code=? AND e.entry_date BETWEEN ? AND ?",
                   (g + "9", add_months(last[:7], -11) + "-01", last)):
            continue
        top = max(accs, key=lambda a: a["closing_cents"])
        out.append({"account_code": top["account_code"], "account_name": top["account_name"], "value_cents": value})
    return out


# --- the checklist ----------------------------------------------------------------------------------

def checklist(book, month):
    m = month_of(month)
    today = book.today()
    first, last = f"{m}-01", month_end(m)
    checks = []

    def check(key, ok, text, blocking=True, fix=None, **data):
        checks.append({"check": key, "ok": bool(ok), "blocking": blocking, "detail": text, **({"fix": fix} if fix and not ok else {}),
                       **{k: v for k, v in data.items() if v}})

    names = lambda xs, n=5: ", ".join(xs[:n]) + (f" and {len(xs) - n} more" if len(xs) > n else "")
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
    gaps = list(book.voucher_gaps(book.fy_of(last)))
    check("voucher_series_unbroken", not gaps, "Voucher series unbroken." if not gaps else f"{len(gaps)} gap(s).",
          blocking=False, fix={"tool": "list_voucher_gaps", "args": {"fiscal_year": book.fy_of(last)}})
    bare, sie_bare = book.q1(f"SELECT COALESCE(SUM(e.origin<>'sie'), 0), COALESCE(SUM(e.origin='sie'), 0) FROM entries e "
                             f"WHERE {ledger.NEEDS_DOCUMENT} AND e.entry_date BETWEEN ? AND ?", (first, last))
    imported = f" {sie_bare} imported from SIE have no document here (their underlag is in the system they came from)." if sie_bare else ""
    noreceipt = expenses.rows(book, date_from=first, date_to=last, without_receipt=True, limit=1)["total"]
    lack = ([f"{bare} verification(s) booked here without a document."] if bare else []) + ([f"{noreceipt} expense(s) without a receipt."] if noreceipt else [])
    check("documents_attached", not lack, (" ".join(lack) or ("Every verification booked here has its document." if not sie_bare else
                                                              "No verification booked here lacks a document.")) + imported,
          blocking=False, fix={"tool": "manage_journal_entry", "args": {"action": "list", "without_documents": True, "date_from": first, "date_to": last}}
          if bare or not noreceipt else {"tool": "manage_expenses", "args": {"action": "list", "without_receipt": True, "date_from": first, "date_to": last}},
          **({"receipts_missing": noreceipt} if noreceipt else {}))

    # does the book agree with the bank, the tax account, the customers and the suppliers
    n_bank, bank_sum, sid = bank.left_unbooked(book, first, last)
    if n_bank or book.q1("SELECT 1 FROM bank_rows WHERE row_date BETWEEN ? AND ? LIMIT 1", (first, last)):
        check("bank_rows_booked", not n_bank, "Every row of the bank statement is booked." if not n_bank else
              f"{n_bank} row(s) of the bank statement in the month ({kr(bank_sum)}) are not booked. Closed now, they are booked in a later month.",
              blocking=False, fix={"tool": "manage_bank_statement", "args": {"action": "get", "statement_id": sid, "show": "unbooked"}})
    states = [statement_state(book, acc, last) for acc in accounts_with_statements(book, first, last)]
    for key, mine, what in (("bank_agrees", [s for s in states if s["account_code"][:2] == "19"], "bank"),
                            ("tax_account_agrees", [s for s in states if s["account_code"][:3] == "163"], "tax account (skattekontot)")):
        if not mine:
            continue
        none, off = [s for s in mine if not s["covered"]], [s for s in mine if s["covered"] and s["difference_cents"]]
        says = [f"{s['account_code']}: no statement to {last}" + (f" (the last ends {s['statement_until']})" if s.get("statement_until") else "")
                + f"; the book has {kr(s['book_cents'])}" for s in none]
        says += [f"{s['account_code']}: the book has {kr(s['book_cents'])}, the statement {kr(s['statement_cents'])}, {kr(s['difference_cents'])} apart"
                 + (f" ({s['unbooked_rows']} row(s) not booked)" if s["unbooked_rows"] else "") for s in off]
        check(key, not says, f"The book and the {what} agree on {last}." if not says else "; ".join(says) + ".", blocking=False,
              fix={"tool": "manage_bank_statement", "args": {"action": "get", "statement_id": off[0]["statement_id"]}} if off else
                  {"tool": "manage_bank_statement", "args": {"action": "add", **({"account_code": none[0]["account_code"]} if none and none[0]["account_code"] != bank.BANK else {})}},
              accounts=mine)
    for key, acc, who_, leave in (("receivables_known", "1510", "customer", reports.OWN_ENTRIES), ("payables_known", "2440", "supplier", None)):
        items = open_items(book, acc, last, leave)
        if not items and not book.q1("SELECT 1 FROM lines l JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' AND l.account_code=? AND e.entry_date BETWEEN ? AND ? LIMIT 1",
                                     (acc, first, last)):
            continue
        odd = odd_items(items)
        total = sum(i["amount_cents"] for i in items)
        check(key, not odd, (f"Nothing is open on {acc}" + (" outside AgentBook's own invoices." if leave else ".") if not items else
                             f"{len(items)} {who_} item(s) are open on {acc}, {kr(total)}, none older than {OLD} days." if not odd else
                             f"{len(odd)} item(s) on {acc} to look at: "
                             + names([f"{i.get('voucher') or 'opening balance'} {i['date']} {kr(i['amount_cents'])}" + (" (a payment that settles nothing)" if i["amount_cents"] < 0 else "")
                                      for i in odd]) + ". Paid and not booked, booked twice, or still owed? Ask the person."),
              blocking=False, fix={"tool": "accounting_reports", "args": {"type": "general_ledger", "account_code": acc, "to_date": last, "fiscal_year": book.fy_of(last)}},
              items=(odd or items)[:20], open_cents=total)

    # what the month should hold
    left = reports.left_unbooked(book, first, last)
    check("expenses_booked", not left["expenses"], "Every expense of the month is booked." if not left["expenses"] else
          f"{left['expenses']} expense(s) of the month ({kr(left['expenses_cents'])}) are not booked: they are in no report, or the "
          "report waits for approval. Closed now, they are booked in a later month.",
          blocking=False, fix={"tool": "manage_expenses", "args": {"action": "list", "unbooked": True, "date_from": first, "date_to": last}})
    check("invoices_issued", not left["invoice_drafts"], "No invoice drafts dated in the month." if not left["invoice_drafts"] else
          f"{left['invoice_drafts']} invoice draft(s) dated in the month ({kr(left['invoice_drafts_cents'])}) are not issued: issue or "
          "delete them, or they need a later date.",
          blocking=False, fix={"tool": "manage_invoice", "args": {"action": "list", "status": "draft"}})
    usual = usual_costs(book, m)
    if usual or (start and add_months(m, -3) >= start):
        check("usual_costs", not usual, "No cost that comes every month is missing." if not usual else
              "Usually booked and not this month: " + names([f"{u['what']} ({u['account_code']}, about {kr(u['usual_cents'])}, last {u['last']['month']})" for u in usual])
              + ". Is the invoice still to come? Then accrue it (manage_accrual_plan kind=accrued_cost); or has it ended? Ask the person.",
              blocking=False, fix={"tool": "manage_accrual_plan", "args": {"action": "create", "kind": "accrued_cost", "name": f"{usual[0]['what']}"[:80], "start_month": m,
                                   "result_account": usual[0]["account_code"], "total_cents": usual[0]["usual_cents"], "note": "<why this amount>"}} if usual else None, missing=usual)
    parts = plans.due_in(book, m)
    if parts or book.q1("SELECT 1 FROM plans WHERE status<>'proposed' LIMIT 1"):
        n = sum(len(x) for _, x in parts)
        check("plans_booked", not parts, "Every accrual and depreciation of the month is booked." if not parts else
              f"{n} part(s) of {len(parts)} plan(s) are due and not booked: " + names([p["name"] for p, _ in parts]) + ".",
              fix={"tool": "manage_accrual_plan", "args": {"action": "book", **({"month": m} if last <= today else {})}},
              parts=[{"plan": p["id"], "name": p["name"], "part": w, "month": mm, "amount_cents": n_} for p, x in parts for w, mm, n_ in x][:40])
    beyond, late = reach_beyond(book, first, last), booked_late(book, m)
    alone, vat_ahead = waits_without_plan(book, last), vat_before_the_invoice(book, first, last)
    waits = book.q1("SELECT COUNT(*) FROM plans WHERE status='proposed'")[0]
    says = ([f"may belong to more months than this one: {names([x['voucher'] + ' ' + x['what'] + ' ' + kr(x['amount_cents']) for x in beyond])}"] if beyond else []) + \
           ([f"booked later but may belong here: {names([x['voucher'] + ' ' + x['what'] + ' ' + kr(x['amount_cents']) for x in late])}"] if late else []) + \
           ([f"set aside with no plan that brings it back: {names([(x.get('voucher') or 'opening balance') + ' ' + kr(x['amount_cents']) + ' on ' + x['account_code'] for x in alone])} "
             "(17xx: make a plan from it, kind=prepaid_cost, source_voucher, months left, start_month; 29xx: turn it back when the invoice comes, or void it and make an accrued_cost plan, which does)"]
            if alone else []) + \
           ([f"input VAT deducted before there is an invoice: {names([x['voucher'] + ' ' + kr(x['amount_cents']) for x in vat_ahead])}; void it and accrue the cost without VAT"] if vat_ahead else []) + \
           ([f"{waits} plan(s) wait for the person's approval"] if waits else [])
    check("accruals", not says, "Nothing booked in the month looks like it belongs to other months." if not says else
          "To ask the person about: " + "; ".join(says) + ". What covers several months is spread with manage_accrual_plan (kind=prepaid_cost, source_voucher, months).",
          blocking=False, fix={"tool": "manage_accrual_plan", "args": {"action": "create", "kind": "prepaid_cost", "source_voucher": beyond[0]["voucher"], "fiscal_year": book.fy_of(beyond[0]["date"]),
                               "result_account": beyond[0]["account_code"], "months": "<how many>"}} if beyond else
          {"tool": "manage_accrual_plan", "args": {"action": "create", "kind": "prepaid_cost", "source_voucher": alone[0]["voucher"], "fiscal_year": book.fy_of(alone[0]["date"]),
                                                   "months": "<how many are left>", "start_month": add_months(m, 1)}} if alone and alone[0].get("voucher") and alone[0]["account_code"][:2] == "17" else {"tool": "manage_accrual_plan", "args": {"action": "list"}},
          spread=beyond[:20], belongs_here=late[:20], set_aside=alone[:20], vat_ahead=vat_ahead[:20], to_approve=waits)
    worn = not_written_down(book, last)
    if worn:
        check("depreciation", False, "Assets with no depreciation plan: " + names([f"{w['account_code']} {w['account_name']} {kr(w['value_cents'])}" for w in worn])
              + ". Ask the person how long they are used, then manage_accrual_plan kind=depreciation; at the latest at the year-end.", blocking=False,
              fix={"tool": "manage_accrual_plan", "args": {"action": "create", "kind": "depreciation", "asset_account": worn[0]["account_code"], "start_month": m, "months": "<how many>"}}, assets=worn)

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
    look = [x["check"] for x in checks if not x["ok"] and not x["blocking"]]
    return {"month": m, "status": "closed" if closed else "open", "ready": ready, "checks": checks,
            "blocking": [x["check"] for x in checks if x["blocking"] and not x["ok"]], "look_at": look,
            "next": ({"tool": "close_accounting_period", "args": {"month": m}} if ready else
                     {"note": "Closed. A correction is a new entry in an open month; a person can reopen on the book page."} if closed else None),
            **({"how": "ready means the close is allowed, not that the month is done. Fix what you can of look_at, ask the person about the rest, all in one message, "
                       "and close when they have answered; then show them accounting_reports type=month_report."} if look and not closed else {})}


# --- the month's report -----------------------------------------------------------------------------

ROWS = [("net_sales", None), ("other_operating_income", None), ("goods", None), ("external", None), ("personnel", None), ("depreciation", None),
        ("other_operating_costs", None), ("operating_result", "operating_result_cents"), ("financial", None),
        ("result_after_financial", "result_after_financial_cents"), ("appropriations", None), ("tax", None), ("net_result", "net_result_cents")]
LABELS = {k: label for k, label, _, _ in reports.IS_SECTIONS} | {"operating_result": "Rörelseresultat", "result_after_financial": "Resultat efter finansiella poster",
                                                                 "net_result": "Resultat"}


def report(book, month=None):
    """The month against the one before, the same month last year and the year so far; what moved, and what is owed and owned."""
    if month in (None, ""):
        done = book.q1("SELECT MAX(month) FROM periods")[0]
        month = done or plans.last_ended(book)
    m = month_of(month)
    first, last, start = f"{m}-01", month_end(m), book.books_start()
    fy_from = book.fy_range(book.fy_of(last))[0]
    ago, ago_fy = add_months(m, -12), add_months(fy_from[:7], -12) + "-01"
    spans = {"month": (first, last), "previous_month": (add_months(m, -1) + "-01", month_end(add_months(m, -1))),
             "same_month_last_year": (ago + "-01", month_end(ago)), "year_to_date": (fy_from, last), "last_year_to_date": (ago_fy, month_end(ago))}
    cols = {}
    for key, (a, b) in spans.items():
        if start and a[:7] >= start and book.fy_of(a) == book.fy_of(b):
            inc = reports.income_statement(book, a, b)
            cols[key] = inc | {s["key"]: s["amount_cents"] for s in inc["sections"]}
        elif key in ("month", "year_to_date"):  # the book started within the year, or is empty
            inc = reports.income_statement(book, a, b)
            cols[key] = inc | {s["key"]: s["amount_cents"] for s in inc["sections"]}
    rows = []
    for key, total in ROWS:
        cells = {c: inc[total or key] for c, inc in cols.items()}
        if total or any(cells.values()):
            rows.append({"key": key, "label": LABELS[key], **({"total": True} if total else {}), "amounts_cents": cells, "in_kr": {c: kr(n) for c, n in cells.items()}})
    tb = {a["account_code"]: a["closing_cents"] for a in reports.trial_balance(book, to_date=last, fiscal_year=book.fy_of(last))["accounts"]}
    of = lambda *starts: sum(n for c, n in tb.items() if c.startswith(starts))
    check = checklist(book, m)
    open_ = [x for x in check["checks"] if not x["ok"] and x["check"] not in ("month_ended", "previous_month_closed")]
    position = {"bank_and_cash": of("19"), "tax_account": of("163"), "customers_owe": of("15"), "suppliers_owed": -of("244"),
                "vat_to_pay": -of("26"), "paid_ahead": of("17"), "accrued_and_received_ahead": -of("29")}
    margin = lambda inc: round(100 * inc["operating_result_cents"] / inc["net_sales"], 1) if inc["net_sales"] > 0 else None
    return {"month": m, "company": book.setting("company_name") or None, "status": check["status"], "preliminary": check["status"] == "open",
            "columns": {k: {"from_date": spans[k][0], "to_date": spans[k][1]} for k in cols}, "sign": "income positive, costs negative", "rows": rows,
            "operating_margin_percent": {k: margin(inc) for k, inc in cols.items()},
            "changes": changes(book, m), "entries": book.q1("SELECT COUNT(*) FROM entries WHERE status='posted' AND entry_date BETWEEN ? AND ?", (first, last))[0],
            "position_cents": {"as_of": last, **position}, "position_in_kr": {k: kr(v) for k, v in position.items() if v},
            "open_questions": [{k: v for k, v in x.items() if k not in ("ok", "blocking", "fix")} for x in open_],
            "note": "Quote amounts from in_kr as they stand: they are in kronor, the _cents ones in öre. Give the person the result, what changed and why in your own words, then the open questions. An amount not in a column means the book does not reach that far back."}


def changes(book, month, most=6):
    """The accounts that differ most from what they usually are: the mean of up to three months before."""
    start = book.books_start()
    before = [x for x in (add_months(month, -i) for i in (1, 2, 3)) if start and x >= start]
    if not before:
        return []
    names = reports.chart(book)
    pl = lambda x: {c: cr - d for c, (d, cr) in reports.movements(book, x + "-01", month_end(x)).items() if "3" <= c[:1] <= "8" and c[:3] != "899"}
    now, was = pl(month), [pl(x) for x in before]
    out = []
    for acc in set(now).union(*was):
        usual = sum(w.get(acc, 0) for w in was) // len(was)
        diff = now.get(acc, 0) - usual
        if abs(diff) >= 50000:
            out.append({"account_code": acc, "account_name": names.get(acc, ("?",))[0], "amount_cents": now.get(acc, 0), "usual_cents": usual, "difference_cents": diff})
    out.sort(key=lambda x: -abs(x["difference_cents"]))
    for x in out[:most]:
        rows = book.q("SELECT e.id, e.series, e.number, e.description, l.credit_cents - l.debit_cents AS n FROM lines l JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' "
                      "AND l.account_code=? AND e.entry_date BETWEEN ? AND ? ORDER BY ABS(n) DESC, e.id LIMIT 3", (x["account_code"], month + "-01", month_end(month)))
        x["because"] = [{"entry_id": r["id"], "voucher": voucher(r), "what": r["description"], "amount_cents": r["n"]} for r in rows]
    return [{**x, "compared_with_months": len(before), "in_kr": {"now": kr(x["amount_cents"]), "usually": kr(x["usual_cents"]), "difference": kr(x["difference_cents"])}}
            for x in out[:most]]
