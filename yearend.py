"""The year-end (årsbokslut), step by step: what is done, what is left, in the order it has to be done, with each
entry ready to book. Reads only; every entry is booked with manage_journal_entry, every month closed as usual.

The order matters: whatever changes the result (documents, expenses, accruals, the öre of the VAT settlement) comes
before the tax, the tax before the result is moved to equity, and that before December is closed.
"""
import reports
import vat_se
from ledger import Refused, add_months, cents, kr, month_end

TAX_PER_MILLE = 206  # bolagsskatt, fiscal years from 2021
TAXED = ("AB", "EK")
CONFIRM = ("documents", "balances_agree", "accruals")                   # what only the person can answer for
RESULT = {"AB": "2099", "EK": "2099", "IF": "2069", "EF": "2019"}      # where the year's result goes
EARLIER = {"2099": "2098", "2069": "2068", "2019": "2010"}             # and where it goes on the next year's first day
NOT_DEDUCTIBLE = ("5099", "5199", "6072", "6342", "6982", "6992", "7622", "7623", "7632", "8423")
TAX_FREE = ("8254", "8314")
FIXED = ("10", "11", "12")                                              # assets that lose value


def _side(acc, n):
    """A line with n on the account, debit positive."""
    return {"account_code": acc, **({"debit_cents": n} if n > 0 else {"credit_cents": -n})}


def pick_year(book, fiscal_year):
    years = book.fiscal_years()
    y = next((y for y in years if y["fiscal_year"] == int(fiscal_year)), None)
    if not y:
        raise Refused("NO_FISCAL_YEAR", f"The book has no year {fiscal_year}: it has {', '.join(str(y['fiscal_year']) for y in years)}.")
    return y


def year_to_close(book):
    """The latest year that has ended, until everything about it is done, its filings too; then the current one."""
    today = book.today()
    ended = [y["fiscal_year"] for y in book.fiscal_years() if y["date_to"] < today and y["entries"]]
    if ended:
        c = checklist(book, ended[-1])
        if not c["done"] or c["ask_person"]:
            return ended[-1]
    return book.fy_of(today)


def vat_periods(book, frm, to):
    vp = book.setting("vat_period")
    if vp == "none":
        return []
    step = {"monthly": 1, "quarterly": 3, "yearly": 0}[vp]
    if not step:
        return [(frm, to)]
    out, m = [], frm[:7]
    while m <= to[:7]:
        out.append((f"{m}-01", month_end(add_months(m, step - 1))))
        m = add_months(m, step)
    return out


def tax_estimate(book, fy, inc, loss=0, adjustments=0, extra=()):
    """The company tax on the year, with what it was computed from. An estimate: the tax return decides."""
    amounts = {a["account_code"]: a["amount_cents"] for s in inc["sections"] for a in s["accounts"]}
    names = {a["account_code"]: a["account_name"] for s in inc["sections"] for a in s["accounts"]}
    base = [{"what": "result before tax", "amount_cents": inc["result_before_tax_cents"]}]
    for acc in NOT_DEDUCTIBLE:
        if amounts.get(acc):
            base.append({"what": f"not deductible: {acc} {names[acc]}", "account_code": acc, "amount_cents": -amounts[acc]})
    for acc in TAX_FREE:
        if amounts.get(acc):
            base.append({"what": f"tax free: {acc} {names[acc]}", "account_code": acc, "amount_cents": -amounts[acc]})
    if adjustments:
        base.append({"what": "other tax adjustments, as given", "amount_cents": adjustments})
    base += extra
    if loss:
        base.append({"what": "loss from earlier years, as given", "amount_cents": -loss})
    taxable = max(0, sum(b["amount_cents"] for b in base)) // 1000 * 1000  # whole tens of kronor
    return {"base": base, "taxable_cents": taxable, "rate_percent": TAX_PER_MILLE / 10,
            "tax_cents": taxable * TAX_PER_MILLE // 1000 // 100 * 100}


def checklist(book, fiscal_year=None, loss_cents=None, adjustments_cents=None, confirmed=None):
    y = pick_year(book, fiscal_year or year_to_close(book))
    fy, frm, to, today, form = y["fiscal_year"], y["date_from"], y["date_to"], book.today(), book.setting("legal_form")
    loss = cents(loss_cents, "tax_loss_carryforward_cents") if loss_cents not in (None, "") else None
    adj = cents(adjustments_cents, "tax_adjustments_cents") if adjustments_cents not in (None, "") else 0
    if (loss or 0) < 0:
        raise Refused("BAD_AMOUNT", "tax_loss_carryforward_cents is the loss left from earlier tax returns, as a positive amount.")
    import ink2
    answers, extra = ink2.given(book, fy), []
    if form in TAXED:
        loss = answers.get("loss_cents") if loss is None else loss
        extra = ink2.base_items(book, fy)
    confirmed = [confirmed] if isinstance(confirmed, str) else list(confirmed or [])
    if set(confirmed) - set(CONFIRM):
        raise Refused("BAD_CONFIRMED", f"confirmed is a list of {', '.join(CONFIRM)}: what the person has answered for.")
    inc = reports.income_statement(book, fiscal_year=fy)
    # what 8999 has not carried to equity yet; a year whose result is in equity is past the questions
    left = inc["net_result_cents"] + (inc.get("closing_entry") or {}).get("amount_cents", 0)
    past = "closing_entry" in inc and not left
    steps, blocking = [], []

    def ask(key, text, done="", **kw):
        if past or key in confirmed:
            return step(key, "done", done + ("The person has answered for this." if key in confirmed else "The year's result is already in equity."), **kw)
        step(key, "ask", text, **kw)
        blocking.append(key)

    def paper(what, label):
        """The entry's document: the calculation it comes from. The same one is not booked twice."""
        return [{"label": label[:120], "ref": f"year_end:{fy}:{what}"}]

    def step(key, status, text, entry=None, fix=None, **data):
        """status: done, todo (yours to do), ask (only a person knows), wait (an earlier step, or the date, comes first)
        or none (does not apply)."""
        if status == "todo" and (entry or key == "months_closed") and blocking:
            status = "wait"
        if status == "wait" and blocking:
            data["waits_for"] = list(blocking)
        s = {"step": key, "status": status, "text": text, **data}
        if entry:
            for ln in entry["lines"]:
                ln["account_name"] = (book.account(ln["account_code"]) or {"name": ""})["name"]
            s["entry"] = entry
            if status == "todo":
                fix = {"tool": "manage_journal_entry", "args": {"action": "create", **entry}}
        if fix and status in ("todo", "ask"):
            s["fix"] = fix
        steps.append(s)
        if status in ("todo", "wait"):
            blocking.append(key)

    ended = to < today
    if ended:
        step("year_ended", "done", f"{y['label']} ended {to}.")
    else:
        step("year_ended", "wait", f"{y['label']} ends {to}: the closing entries are booked after that. The amounts below are as of today.")

    # --- everything that belongs to the year is in the books
    drafts = book.q1("SELECT COUNT(*) FROM entries WHERE status='draft' AND entry_date BETWEEN ? AND ?", (frm, to))[0]
    step("no_drafts", "todo" if drafts else "done", f"{drafts} draft(s) are dated in the year: post or delete them." if drafts else "No drafts.",
         fix={"tool": "manage_journal_entry", "args": {"action": "list", "status": "draft", "date_from": frm, "date_to": to}}, count=drafts)
    loose = book.q1("SELECT COUNT(*) FROM expenses WHERE report_id IS NULL AND spent_on BETWEEN ? AND ?", (frm, to))[0]
    waiting = book.q1("SELECT COUNT(*) FROM expense_reports r WHERE r.status='submitted' AND EXISTS (SELECT 1 FROM expenses x "
                      "WHERE x.report_id=r.id AND x.spent_on BETWEEN ? AND ?)", (frm, to))[0]
    step("expenses_booked", "todo" if loose or waiting else "done",
         f"{loose} expense(s) of the year are in no report and {waiting} report(s) wait for approval." if loose or waiting
         else "Every expense of the year is booked.",
         fix={"tool": "generate_monthly_expense_report", "args": {"person": "<name>", "year": int(to[:4])}} if loose else
             {"tool": "list_expense_reports", "args": {"status": "submitted"}}, unreported=loose, to_approve=waiting)
    unissued = book.q1("SELECT COUNT(*) FROM invoices WHERE status='draft' AND invoice_date BETWEEN ? AND ?", (frm, to))[0]
    step("invoices_issued", "todo" if unissued else "done", f"{unissued} invoice draft(s) are dated in the year: issue or delete them."
         if unissued else "No invoice drafts from the year.", fix={"tool": "manage_invoice", "args": {"action": "list", "status": "draft"}}, count=unissued)
    import bank
    n_bank, bank_sum, sid = bank.left_unbooked(book, frm, to)
    if n_bank or book.q1("SELECT 1 FROM bank_rows WHERE row_date BETWEEN ? AND ? LIMIT 1", (frm, to)):
        step("bank_rows_booked", "todo" if n_bank else "done", f"{n_bank} row(s) of the bank statement are not booked ({kr(bank_sum)})." if n_bank else
             "Every row of the bank statement is booked.",
             fix={"tool": "manage_bank_statement", "args": {"action": "get", "statement_id": sid, "show": "unbooked"}}, count=n_bank)
    import monthend
    import plans
    upto = min(to[:7], plans.last_ended(book))
    parts = plans.due_in(book, upto)
    if parts or book.q1("SELECT 1 FROM plans WHERE status<>'proposed' LIMIT 1"):
        n_parts = sum(len(x) for _, x in parts)
        step("plans_booked", "todo" if parts else "done", f"{n_parts} part(s) of accruals and depreciation up to {upto} are not booked." if parts else
             f"Every accrual and depreciation up to {upto} is booked.", fix={"tool": "manage_accrual_plan", "args": {"action": "book", "month": upto}}, count=n_parts)
    bare = book.q1(f"SELECT COUNT(*) FROM entries e WHERE {reports.ledger.NEEDS_DOCUMENT} AND e.origin<>'sie' AND e.entry_date BETWEEN ? AND ?",
                   (frm, to))[0]
    import expenses
    noreceipt = expenses.rows(book, date_from=frm, date_to=to, without_receipt=True, limit=1)["total"]
    if bare or noreceipt:
        lack = " and ".join(([f"{bare} verification(s) booked here lack their document"] if bare else [])
                            + ([f"{noreceipt} expense(s) lack their receipt"] if noreceipt else []))
        ask("documents", lack + ": find them, or ask the person whether they exist.", done=f"{lack}. ",
            fix={"tool": "manage_journal_entry", "args": {"action": "list", "without_documents": True, "date_from": frm, "date_to": to}} if bare
            else {"tool": "manage_expenses", "args": {"action": "list", "without_receipt": True, "date_from": frm, "date_to": to}},
            count=bare, receipts_missing=noreceipt)
    else:
        step("documents", "done", "Every verification booked here has its document.")

    tb = {a["account_code"]: a for a in reports.trial_balance(book, fiscal_year=fy)["accounts"]}
    bal = {c: a["closing_cents"] for c, a in tb.items()}
    accounts = [{"account_code": c, "account_name": tb[c]["account_name"], "amount_cents": n} for c, n in sorted(bal.items())
                if n and c[:2] in ("16", "19", "28")]
    last = [s for s in bank.listing(book) if s["date_from"] <= to <= s["date_to"] or s["date_to"] == to]
    known = [f"{s['account_code']}: " + ("agrees with the statement" if s["agrees"] else f"{kr(s['difference_cents'])} off the statement") for s in last]
    ask("balances_agree", "Do the balances agree with the bank's statement and the tax account (skattekontot) on the last day? "
         "Only the person can see the statements." + (f" In the book already, {'; '.join(known)}: ask about the others." if known else
                                                      " A statement to the last day, taken in with manage_bank_statement, answers it for that account."),
         accounts=accounts)
    # what looks like it reaches into the next year; a cost of January's year is over by December
    beyond = monthend.reach_beyond(book, frm, to)
    assets = sum(n for c, n in bal.items() if c[:2] in FIXED)
    written = any(a["debit_cents"] != a["credit_cents"] for c, a in tb.items() if c[:2] == "78")
    ask("accruals", "Is anything missing that belongs to the year: supplier invoices not yet booked, costs or income paid in "
         "advance, stock, interest" + (", this year's depreciation (there are fixed assets and no depreciation is booked)"
                                       if assets and not written else "") + "?"
        + (" These look like they cover more than their own month; does any reach past the year's end? " + ", ".join(f"{x['voucher']} {x['what']} {kr(x['amount_cents'])}" for x in beyond[:8])
           + "." if beyond else "") + " What does is spread with manage_accrual_plan.", depreciation_missing=bool(assets and not written), maybe=beyond[:20])

    # --- VAT
    periods = vat_periods(book, frm, to)
    if not periods:
        step("vat_settled", "none", "The company is not registered for VAT.")
    else:
        todo, bad = [], []
        for a, b in periods:
            r = vat_se.vat_return(book, a, b)
            # what waits to be booked has its own steps above
            if r["coverage"]["unmapped_vat_accounts"] or any(w["code"] != "NOT_BOOKED_YET" for w in r["coverage"]["warnings"]):
                bad.append(f"{a} – {b}")
            if r.get("settlement"):
                todo.append(r["settlement"] | {"documents": paper(f"vat:{b}", f"Momsdeklaration {a} – {b}: {kr(r['filed_net_cents'])} att redovisa")})
        if bad:
            step("vat_settled", "todo", f"The VAT return is not complete for {', '.join(bad)}: read its warnings and correct the bookings.",
                 fix={"tool": "prepare_vat_return", "args": {"from": bad[0][:10], "to": bad[0][-10:]}}, incomplete=bad)
        elif todo:
            step("vat_settled", "todo", f"Move the VAT of {len(todo)} period(s) to 2650, whole kronor.", entry=todo[0],
                 periods_left=len(todo))
        else:
            step("vat_settled", "done", "The year's VAT is on 2650 (or there was none).")

    # --- tax and result
    if form not in TAXED:
        step("tax", "none", "An ideell förening is often exempt from tax: ask the person; none is computed here." if form == "IF" else
             "The owner is taxed for the result, not the business: no company tax is booked." if form else
             "legal_form is not set: set it with manage_book_settings to know whether the company pays tax.")
    else:
        est = tax_estimate(book, fy, inc, loss or 0, adj, extra)
        kept = any(x["fiscal_year"] == fy - 1 and x["entries"] for x in book.fiscal_years())
        prev, told = 0, ""
        if kept:
            prev = reports.income_statement(book, fiscal_year=fy - 1)["net_result_cents"]
            told = f"{fy - 1} made a loss of {kr(-prev)} in these books"
        else:  # last year was kept elsewhere: a debit on equity in the opening balances is a loss brought along
            lost = {c: n for c, n in book.opening(fy)[0].items() if c in ("2091", "2098", "2099") and n > 0}
            if lost:
                prev = -sum(lost.values())
                told = f"The year opened with a loss in equity ({', '.join(f'{c} {kr(n)}' for c, n in sorted(lost.items()))})"
        hint = (f" {told}: ask what loss is left in the last tax return (INK2) and pass it as tax_loss_carryforward_cents; it lowers the tax."
                if prev < 0 and loss is None else "")
        booked = -inc["tax_cents"]
        if booked:
            step("tax", "done", f"Tax of {kr(booked)} is booked. The estimate from the books is {kr(est['tax_cents'])}." + hint,
                 estimate=est, booked_cents=booked, previous_loss_cents=max(0, -prev))
        elif not est["tax_cents"]:
            step("tax", "done", "No tax: there is no taxable profit in the books." + hint, estimate=est, previous_loss_cents=max(0, -prev))
        elif hint and not past:
            step("tax", "ask", f"The result gives {kr(est['tax_cents'])} in tax, but not yet:" + hint + " Pass 0 if there is none.",
                 estimate=est, previous_loss_cents=-prev)
            blocking.append("tax")
        else:
            step("tax", "todo", f"Book the tax on the result: {kr(est['tax_cents'])}, {est['rate_percent']} % of {kr(est['taxable_cents'])}. "
                 "An estimate from the books: the tax return decides. Before it, a company may set aside part of the profit "
                 "(periodiseringsfond, 8811 against 2110): ask the person." + ("" if answers else " income_tax_return action=get asks what else the tax "
                 "return needs (fund units held on 1 January, losses on shares): settle that first, it changes the tax."), estimate=est, previous_loss_cents=max(0, -prev),
                 entry={"entry_date": to, "description": f"Skatt på årets resultat {y['label']}",
                        "lines": [_side("8910", est["tax_cents"]), _side("2512", -est["tax_cents"])],
                        "documents": paper("tax", f"Skatteberäkning: 20,6 % av {kr(est['taxable_cents'])} ({kr(inc['result_before_tax_cents'])} före skatt"
                                           + (f", underskott {kr(loss)}" if loss else "") + (f", justeringar {kr(adj)}" if adj else "") + ")")})
    acc, net = RESULT.get(form), inc["net_result_cents"]
    if not left:
        step("result_to_equity", "done", f"The result, {kr(net)}, is in equity." if net else "The year has no result to move.", result_cents=net)
    elif not acc:
        step("result_to_equity", "ask", f"The result, {kr(net)}, is not in equity. In a partnership it is shared between the partners' own "
             "accounts (2019, 2029 ...): ask how." if form else "legal_form is not set, so the equity account for the result is not known.",
             result_cents=net)
    else:
        step("result_to_equity", "todo", f"Move the result, {kr(net)}, to {acc}: the last entry of the year"
             + (f". An entry moved another amount before; {kr(left)} is left." if left != net else "."), result_cents=net,
             entry={"entry_date": to, "description": f"Årets resultat {y['label']}", "lines": [_side("8999", left), _side(acc, -left)],
                    "documents": paper("result" if left == net else f"result:{left}", f"Resultaträkning {y['label']}: {kr(net)}")})

    # --- close, and open the next
    closed = {r[0] for r in book.q("SELECT month FROM periods")}
    open_months = [m for m in book.months(frm, to) if m not in closed]
    step("months_closed", "done" if not open_months else "wait" if blocking else "todo",
         f"{len(open_months)} month(s) are open: close them in order, from {open_months[0]}." if open_months else "Every month is closed.",
         fix={"tool": "close_accounting_period", "args": {"month": open_months[0]}} if open_months else None, open_months=open_months)
    if acc and net:
        first = add_months(to[:7], 1) + "-01"
        ob, _ = book.opening(book.fy_of(first))
        # moved when the account holds only what later years put there: read what is booked on it since
        since = book.q1("SELECT COALESCE(SUM(l.debit_cents - l.credit_cents), 0) FROM lines l JOIN entries e ON e.id=l.entry_id "
                        "WHERE e.status='posted' AND e.entry_date>=? AND e.fiscal_year=? AND l.account_code=?",
                        (first, book.fy_of(first), acc))[0]
        carried = ob.get(acc, 0) + since
        if left or first > today:
            step("next_year_opened", "wait", f"On {first} the result leaves {acc} for {EARLIER[acc]}, so the account is free for the new year.")
        elif carried:
            step("next_year_opened", "todo", f"Let last year's result leave {acc} for {EARLIER[acc]}, so the account is free for the new year.",
                 entry={"entry_date": first, "description": f"Föregående års resultat {y['label']}",
                        "lines": [_side(acc, -carried), _side(EARLIER[acc], carried)],
                        "documents": paper("opened", f"Ingående balans {first}: {acc}")})
        else:
            step("next_year_opened", "done", f"Last year's result has left {acc}.")
    due = [d for d in vat_se.deadlines(book, frm=to, days=400)["deadlines"] if d["period_to"] == to and d["status"] != "filed"]
    step("filings", "ask" if due else "done", "To file: " + ", ".join(f"{d['label']} by {d['due_date']}" for d in due) + "." if due else
         "Nothing left to file for the year.", deadlines=[{k: d[k] for k in ("kind", "label", "due_date", "status")} for d in due])

    order = [s for s in steps if s["status"] == "todo"]
    asks = [s["step"] for s in steps if s["status"] == "ask"]
    ready = ended and not [s for s in steps if s["status"] in ("todo", "wait")]
    return {"fiscal_year": fy, "label": y["label"], "date_from": frm, "date_to": to, "legal_form": form or None, "result_cents": net,
            "done": ready, "steps": steps, "ask_person": asks,
            "next": ({"step": order[0]["step"], "fix": order[0].get("fix")} if order and ended else None),
            "how": "Take the steps in order: do next, then call this again, since every booking changes the amounts after it. A step with "
                   "status ask needs the person: ask about them all at once, book what they add, and pass the answered ones in confirmed (the tax "
                   "one with tax_loss_carryforward_cents). Never answer for the person. wait means something comes first."}
