"""Plans: a cost or an income spread over the months it belongs to, and an asset written down month by month.

A yearly insurance paid in March is twelve months' cost; a computer wears out over five years. An agent proposes the plan
once, from the verification it concerns, the person approves it, and every month's part is then booked at the month's close,
dated its last day, with the plan as its document (plan:4#2026-03). A month with a part not booked does not close.

Five kinds. What was paid or invoiced in advance (prepaid_cost, prepaid_income) is first moved from the result to the balance
sheet, then comes back a part at a time. What belongs to the month but is not invoiced yet (accrued_cost, accrued_income) is
booked at the month's end and turned back when the invoice comes, by default on the first day of the month after.
depreciation writes an asset down against its own account for accumulated depreciation.

Nothing is computed twice: a part is booked when a verification for it stands. Void that, and the part falls due again. A part
whose month was closed before the plan was made is booked, with the others like it, in the first month that is open.
"""
from ledger import KEPT, OLD_ASSETS, Refused, add_months, cents, kr, month_end, month_of, now_utc, voucher

SCHEMA = """
CREATE TABLE IF NOT EXISTS plans(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('prepaid_cost','prepaid_income','accrued_cost','accrued_income','depreciation')),
  name TEXT NOT NULL, total_cents INTEGER NOT NULL CHECK (total_cents > 0),
  start_month TEXT NOT NULL, months INTEGER NOT NULL CHECK (months BETWEEN 1 AND 600),
  result_account TEXT NOT NULL REFERENCES accounts(code), balance_account TEXT NOT NULL REFERENCES accounts(code),
  move INTEGER NOT NULL DEFAULT 0, reverse_month TEXT,
  source_entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
  doc_label TEXT, doc_url TEXT, doc_ref TEXT, note TEXT,
  status TEXT NOT NULL CHECK (status IN ('proposed','active','stopped')),
  created_by TEXT NOT NULL, created_at TEXT NOT NULL, approved_by TEXT, approved_at TEXT,
  stopped_after TEXT, stopped_by TEXT, stopped_at TEXT, stop_reason TEXT);
CREATE TABLE IF NOT EXISTS plan_entries(
  id INTEGER PRIMARY KEY AUTOINCREMENT, plan_id INTEGER NOT NULL REFERENCES plans(id) ON DELETE CASCADE,
  part TEXT NOT NULL CHECK (part IN ('move','part','reverse')), month_from TEXT NOT NULL, month_to TEXT NOT NULL,
  amount_cents INTEGER NOT NULL, entry_id INTEGER NOT NULL UNIQUE REFERENCES entries(id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS plan_entries_plan ON plan_entries(plan_id);
"""
KINDS = {"prepaid_cost": "Förutbetald kostnad", "prepaid_income": "Förutbetald intäkt", "accrued_cost": "Upplupen kostnad",
         "accrued_income": "Upplupen intäkt", "depreciation": "Avskrivning"}
COST = ("prepaid_cost", "accrued_cost", "depreciation")   # the month's part is a cost: debit on the result account
PREPAID, ACCRUED = ("prepaid_cost", "prepaid_income"), ("accrued_cost", "accrued_income")
# the asset's account (first three digits) and where its depreciation is a cost; None: it does not wear out
DEPRECIATION = {"101": "7811", "102": "7812", "103": "7813", "104": "7814", "105": "7815", "106": "7816", "107": "7817", "108": None,
                "111": "7821", "112": "7840", "113": None, "114": None, "115": "7824", "118": None, "119": "7829", "120": "7832",
                "121": "7831", "122": "7832", "123": "7831", "124": "7831", "125": "7832", "126": "7832", "128": None, "129": "7839"}
FREE = {"123": "1219", "124": "1219", "125": "1229", "126": "1229"}  # BAS 2026 leaves these to the company, within the group they are in
# where the balance waits, by the start of the result account; the first that fits
WAITS = {"prepaid_cost": (("501", "1710"), ("521", "1720"), ("522", "1720"), ("5615", "1720"), ("631", "1730"), ("84", "1740"), ("", "1790")),
         "prepaid_income": (("", "2970"),),
         "accrued_cost": (("84", "2960"), ("", "2990")),
         "accrued_income": (("391", "1750"), ("83", "1760"), ("", "1790"))}
SV_MONTHS = ("januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober", "november", "december")
IN_PLAN = "EXISTS (SELECT 1 FROM plan_entries pe WHERE pe.entry_id=e.id)"


def month_text(a, b=None):
    name = lambda m: f"{SV_MONTHS[int(m[5:]) - 1]} {m[:4]}"
    if b in (None, a):
        return name(a)
    return f"{SV_MONTHS[int(a[5:]) - 1]}–{name(b)}" if a[:4] == b[:4] else f"{name(a)}–{name(b)}"


def limit(d):
    """Under this an item need not be spread, for a small company (K2, BFNAR 2016:10): 7 000 kr from 2026, 5 000 before."""
    return 700000 if d >= "2026-01-01" else 500000


# --- reading ----------------------------------------------------------------------------------------

def plan(book, pid):
    try:
        r = book.q1("SELECT * FROM plans WHERE id=?", (int(pid),))
    except (TypeError, ValueError):
        r = None
    if not r:
        raise Refused("NOT_FOUND", f"No plan {pid}. action=list shows them.")
    return r


def share(p, i):
    """Month i's part (0 is the first). The parts add up to the total to the öre."""
    return p["total_cents"] * (i + 1) // p["months"] - p["total_cents"] * i // p["months"]


def last_month(p):
    return add_months(p["start_month"], p["months"] - 1)


def standing(book, pid):
    """The plan's verifications that stand: neither reversed nor deleted."""
    return book.q("SELECT x.*, e.series, e.number, e.status, e.entry_date FROM plan_entries x JOIN entries e ON e.id=x.entry_id "
                  "WHERE x.plan_id=? AND e.reversed_by_id IS NULL ORDER BY e.entry_date, x.id", (pid,))


def source_gone(book, p):
    if not p["source_entry_id"]:
        return False
    return bool(book.q1("SELECT 1 FROM entries WHERE id=? AND reversed_by_id IS NOT NULL", (p["source_entry_id"],)))


def left_parts(p, rows):
    """[(month, amount)] of the plan that no verification stands for."""
    done = [(r["month_from"], r["month_to"]) for r in rows if r["part"] == "part"]
    out_ = []
    for i in range(p["months"]):
        m = add_months(p["start_month"], i)
        if p["stopped_after"] and m > p["stopped_after"]:
            break
        if not any(a <= m <= b for a, b in done):
            out_.append((m, share(p, i)))
    return out_


def due(book, p, month):
    """What should be booked when a month is closed: [(part, month, amount)]."""
    if p["status"] == "proposed" or source_gone(book, p):
        return []
    rows = standing(book, p["id"])
    out_ = []
    if p["move"] and not any(r["part"] == "move" for r in rows) and p["start_month"] <= month:
        out_.append(("move", p["start_month"], p["total_cents"]))
    out_ += [("part", m, n) for m, n in left_parts(p, rows) if m <= month]
    if p["reverse_month"] and p["reverse_month"] <= month and not any(r["part"] == "reverse" for r in rows):
        built = sum(r["amount_cents"] for r in rows if r["part"] == "part") + sum(n for w, _, n in out_ if w == "part")
        if built:
            out_.append(("reverse", p["reverse_month"], built))
    return out_


def live_plans(book):
    return book.q("SELECT * FROM plans WHERE status<>'proposed' ORDER BY id")


def due_in(book, month):
    """[(plan, its due parts)] for a month: what keeps it from closing."""
    out_ = []
    for p in live_plans(book):
        d = due(book, p, month)
        if d:
            out_.append((p, d))
    return out_


def last_ended(book):
    today = book.today()
    return today[:7] if month_end(today[:7]) == today else add_months(today[:7], -1)


def first_open(book, month):
    while book.q1("SELECT 1 FROM periods WHERE month=?", (month,)):
        month = add_months(month, 1)
    return month


def out(book, p, entries=True):
    p = plan(book, p) if isinstance(p, int) else p
    rows = standing(book, p["id"])
    names = {c: book.account(c)["name"] for c in (p["result_account"], p["balance_account"])}
    booked = sum(r["amount_cents"] for r in rows if r["part"] == "part")
    left = sum(n for _, n in left_parts(p, rows))
    d = {"id": p["id"], "kind": p["kind"], "name": p["name"], "status": p["status"] if left or p["status"] != "active" else "done",
         "total_cents": p["total_cents"], "months": p["months"], "month_cents": share(p, 0),
         "start_month": p["start_month"], "end_month": p["stopped_after"] or last_month(p),
         "result_account": p["result_account"], "result_account_name": names[p["result_account"]],
         "balance_account": p["balance_account"], "balance_account_name": names[p["balance_account"]],
         "booked_cents": booked, "left_cents": left}
    if p["reverse_month"]:
        d["turned_back_in"] = p["reverse_month"]
        if not any(r["part"] == "reverse" for r in rows) and booked and d["status"] == "done":
            d["status"] = "active"
    if p["source_entry_id"]:
        e = book.entry(p["source_entry_id"])
        d["source"] = {"entry_id": e["id"], "voucher": voucher(e), "date": e["entry_date"], "description": e["description"]}
        if source_gone(book, p):
            d["source_reversed"] = True
    if p["move"]:
        d["moved_first"] = (f"{kr(p['total_cents'])} is moved from {p['result_account']} to {p['balance_account']} when the plan is approved: the source "
                            "was booked whole on the result")
    if p["doc_label"]:
        d["document"] = {k: p["doc_" + k] for k in ("label", "url", "ref") if p["doc_" + k]}
    for k in ("note", "created_by", "approved_by", "stopped_after", "stop_reason"):
        if p[k]:
            d[k] = p[k]
    d["due"] = [{"part": w, "month": m, "amount_cents": n} for w, m, n in due(book, p, last_ended(book))]
    closed = [] if p["status"] == "stopped" else [
        (m, n) for m, n in left_parts(p, rows) if book.q1("SELECT 1 FROM periods WHERE month=?", (m,))]
    if closed:  # what the plan brings into the first open month, all at once
        d["catches_up"] = {"months": len(closed), "from": closed[0][0], "to": closed[-1][0], "amount_cents": sum(n for _, n in closed),
                           "booked_in": first_open(book, closed[0][0]),
                           "note": "These months are closed: their parts are booked together in the first open one."}
        this_year = book.fy_of(d["catches_up"]["booked_in"] + "-01")
        old = sum(n for m, n in closed if book.fy_of(m + "-01") < this_year)
        if old:
            d["catches_up"]["earlier_years_cents"] = old
    if entries:
        d["entries"] = [{"entry_id": r["entry_id"], "voucher": voucher(r), "date": r["entry_date"], "part": r["part"], "months": [r["month_from"], r["month_to"]],
                         "amount_cents": r["amount_cents"], **({"draft": True} if r["status"] == "draft" else {})} for r in rows]
    return d


def listing(book, status=None):
    rows = [out(book, p, entries=False) for p in book.q("SELECT * FROM plans ORDER BY status='proposed' DESC, id DESC")]
    if status:
        rows = [r for r in rows if r["status"] == status]
    return {"plans": rows, "summary": context(book)}


def context(book):
    ps = book.q("SELECT * FROM plans")
    month = last_ended(book)
    n_due = sum(len(due(book, p, month)) for p in ps)
    going = [p for p in ps if p["status"] == "active"]
    import approvals
    return {"approval": {"person": "the person approves each plan on the book page", "chat": "the person approves each plan in the chat",
                         "agent": "a plan an agent makes runs at once"}[approvals.mode(book, "plan_approval")],
            "to_approve": sum(p["status"] == "proposed" for p in ps),
            "running": sum(1 for p in going if left_parts(p, standing(book, p["id"]))),
            **({"parts_to_book": n_due, "up_to": month} if n_due else {})}


# --- making one -------------------------------------------------------------------------------------

def _net(book, entry_id):
    """{account: debit minus credit} of a verification."""
    return {r[0]: r[1] for r in book.q("SELECT account_code, SUM(debit_cents - credit_cents) FROM lines WHERE entry_id=? GROUP BY account_code", (entry_id,))}


def _source(book, a):
    if a.get("source_entry_id") not in (None, ""):
        e = book.entry(int(a["source_entry_id"]))
    elif a.get("source_voucher"):
        e = book.entry(book.find_voucher(a["source_voucher"], a.get("fiscal_year")))
    else:
        return None
    if e["status"] != "posted" or e["reversed_by_id"] or e["reverses_id"]:
        raise Refused("BAD_SOURCE", f"{voucher(e) or 'Draft ' + str(e['id'])} is not a standing posted verification: a plan rests on one that is.")
    return e


def _on_balance(book, acc, but=None):
    """What lies on a balance account now and no other plan is going to take from it, debit positive."""
    import bank
    n = bank.ledger_balance(book, acc, book.today())
    for p in book.q("SELECT * FROM plans WHERE balance_account=? AND status<>'stopped' AND kind IN ('prepaid_cost','prepaid_income')", (acc,)):
        rows = standing(book, p["id"])
        if p["move"] and not any(r["part"] == "move" for r in rows):
            continue  # it brings its own
        left = sum(x for _, x in left_parts(p, rows))
        n -= left if p["kind"] == "prepaid_cost" else -left
    return n


def create(book, by, a, active):
    """A plan, proposed or (active) approved at once and what is due of the move booked."""
    kind = a.get("kind")
    if kind not in KINDS:
        raise Refused("BAD_KIND", "kind is prepaid_cost (paid for months ahead), prepaid_income (invoiced for months ahead), accrued_cost (belongs to the "
                      "month, the invoice comes later), accrued_income (earned, not invoiced yet) or depreciation.")
    src = _source(book, a)
    net = _net(book, src["id"]) if src else {}
    sign = 1 if kind in COST else -1
    total = cents(a["total_cents"], "total_cents") if a.get("total_cents") not in (None, "") else None
    if total is not None and total <= 0:
        raise Refused("BAD_AMOUNT", "total_cents is the whole amount to spread, positive, without VAT.")
    result, balance, move = str(a.get("result_account") or "").strip(), str(a.get("balance_account") or "").strip(), 0
    if kind == "depreciation":
        result, balance, total = _asset(book, a, src, net, result, balance, total)
    else:
        if src and not result:
            fits = [c for c, n in net.items() if not book.is_balance(c) and n * sign > 0]
            if len(fits) > 1:
                raise Refused("MISSING", f"{voucher(src)} has several result accounts ({', '.join(sorted(fits))}): give result_account.")
            result = fits[0] if fits else ""
        if not result:
            raise Refused("MISSING", "result_account is required: the cost or income account the months' parts belong on.")
        if not balance:
            balance = next(to for start, to in WAITS[kind] if result.startswith(start))
            on = [c for c, n in net.items() if c != result and c[:2] == ("17" if kind == "prepaid_cost" else "29") and n * sign > 0]
            balance = on[0] if len(on) == 1 else balance
    result, balance = book.need_account(result)["code"], book.need_account(balance)["code"]
    if book.is_balance(result) or not book.is_balance(balance):
        raise Refused("BAD_ACCOUNT", f"result_account is a cost or income account (3-8), balance_account an asset or a liability (1-2); got {result} and {balance}.")
    if kind in PREPAID:
        total, move = _prepaid(book, kind, src, net, sign, result, balance, total)
    if total is None:
        raise Refused("MISSING", "total_cents is required: the whole amount to spread, in öre, without VAT.")
    try:
        months = int(a.get("months") or (1 if kind in ACCRUED else 0))
    except (TypeError, ValueError):
        months = 0
    if not 1 <= months <= 600:
        raise Refused("MISSING", "months is required: how many months the amount belongs to (a yearly insurance 12, a computer over five years 60)."
                      + (" Ask the person how long the asset will be used; never guess it." if kind == "depreciation" else ""))
    start = month_of(a["start_month"]) if a.get("start_month") else src["entry_date"][:7] if src else None
    if start and not a.get("start_month") and kind in PREPAID and not move and net.get(result, 0) * sign > 0:
        start = add_months(start, 1)  # its first month's part was booked with it
    if not start:
        raise Refused("MISSING", "start_month is required: the first month the amount belongs to, YYYY-MM.")
    books = book.books_start()
    if books and start < books:
        raise Refused("BEFORE_BOOKS_START", f"The book starts {books}. Give what is left to spread at that point as total_cents, the months left, and start_month={books}.")
    back = None
    if kind in ACCRUED:
        back = month_of(a["reverse_month"]) if a.get("reverse_month") else add_months(start, months)
        if back < add_months(start, months):
            raise Refused("BAD_MONTH", f"reverse_month is when the invoice is expected, after the last month built up ({add_months(start, months - 1)}).")
    elif a.get("reverse_month"):
        raise Refused("BAD_ARGS", "reverse_month is for accrued_cost and accrued_income: what was paid ahead or depreciated is not turned back.")
    name = str(a.get("name") or (src["description"] if src else "")).strip()
    if not name:
        raise Refused("MISSING", "name is required: what it is, as the person knows it (Företagsförsäkring 2026).")
    docs = book.clean_docs([{**a["document"], "label": a["document"].get("label") or name}] if a.get("document") else [])
    if not docs and not src and kind in ACCRUED and not a.get("note"):
        raise Refused("MISSING", "note is required for what has no invoice yet: how the amount was arrived at (last month's bill, the contract, hours worked).")
    twin = book.q1("SELECT id FROM plans WHERE kind=? AND lower(name)=lower(?) AND start_month=? AND total_cents=? AND status<>'stopped'", (kind, name, start, total))
    if twin:
        raise Refused("DUPLICATE", f"Plan {twin[0]} is this already: the same name, month and amount.")
    doc = docs[0] if docs else {}
    with book.tx() as db:
        pid = db.execute("INSERT INTO plans(kind, name, total_cents, start_month, months, result_account, balance_account, move, reverse_month, source_entry_id, "
                         "doc_label, doc_url, doc_ref, note, status, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'proposed', ?,?)",
                         (kind, name[:200], total, start, months, result, balance, move, back, src["id"] if src else None,
                          doc.get("label"), doc.get("url"), doc.get("ref"), str(a.get("note") or "").strip()[:500] or None, by, now_utc())).lastrowid
        book.note(db, by, "plan_proposed", src["id"] if src else None, plan=pid, name=name[:200], total_cents=total, months=months)
    if active:
        return approve(book, by, pid)
    return out(book, pid) | {"note": "Proposed: nothing is booked until the person approves it on the book page (Perioder). Tell them what it does."}


def wear(book, group):
    """The account an asset group's depreciation gathers on. A number BAS leaves to the company has its own when the
    company has made one, else that of the group it is counted in: vehicles and computers as BAS 2024 had them are equipment."""
    own = group + "9"
    if group not in FREE or book.account(own):
        return own
    return "1229" if any(c.startswith(group) for c in book.kept()) else FREE[group]


def _asset(book, a, src, net, result, balance, total):
    """(cost account, accumulated depreciation, amount) for a depreciation, from the asset's account."""
    asset = str(a.get("asset_account") or "").strip()
    if not asset and src:
        fits = [c for c, n in net.items() if c[:2] in ("10", "11", "12") and n > 0]
        if len(fits) > 1:
            raise Refused("MISSING", f"{voucher(src)} has several asset accounts ({', '.join(sorted(fits))}): give asset_account.")
        if not fits:
            raise Refused("NOT_AN_ASSET", f"{voucher(src)} puts nothing on an asset account (10xx-12xx): what was booked as a cost is not depreciated.")
        asset = fits[0]
    if not asset:
        raise Refused("MISSING", "Give source_voucher (the purchase) or asset_account (1220, 1224 ...).")
    asset = book.need_account(asset)["code"]
    group = asset[:3]
    if group not in DEPRECIATION or DEPRECIATION[group] is None or asset[3] in "89":
        raise Refused("NOT_DEPRECIATED", f"{asset} {book.account(asset)['name']} is not depreciated: land, work in progress and advances do not wear out.")
    own = wear(book, group)
    cost = OLD_ASSETS.get(group)  # as BAS 2024 had it, in a book that keeps those accounts
    if not (cost and own[:3] == group and (book.account(cost) or {"origin": ""})["origin"] == KEPT):
        cost = DEPRECIATION[own[:3]]
    result, balance = result or cost, balance or own
    pool = [g for g in DEPRECIATION if wear(book, g) == own]
    if src and net.get(asset, 0) > 0 and total is None:
        total = net[asset]
    import bank
    value = sum(bank.ledger_balance(book, r[0], book.today()) for g in pool for r in book.q("SELECT code FROM accounts WHERE code LIKE ?", (g + "%",)))
    for p in book.q("SELECT * FROM plans WHERE kind='depreciation' AND substr(balance_account, 1, 3)=? AND status<>'stopped'", (own[:3],)):
        value -= sum(n for _, n in left_parts(p, standing(book, p["id"])))
    if src and book.q1("SELECT 1 FROM plans WHERE source_entry_id=? AND kind='depreciation' AND status<>'stopped'", (src["id"],)) and total and total > value:
        raise Refused("DUPLICATE", f"{voucher(src)} has a depreciation plan already.")
    if total is None:
        raise Refused("MISSING", f"total_cents is required: what is to be written down. {'x, '.join(pool)}x has {kr(value)} left that no plan covers.")
    if total > value:
        raise Refused("MORE_THAN_THE_ASSET", f"{kr(total)} is more than the {kr(value)} left on {'x, '.join(pool)}x that no plan covers.")
    return result, balance, total


def _prepaid(book, kind, src, net, sign, result, balance, total):
    """(amount, whether it must be moved off the result first) for what was paid or invoiced ahead."""
    if src:
        taken = {0: 0, 1: 0}
        for r in book.q("SELECT move, SUM(total_cents) FROM plans WHERE source_entry_id=? AND status<>'stopped' GROUP BY move", (src["id"],)):
            taken[r[0]] = r[1]
        on_result, on_balance = net.get(result, 0) * sign - taken[1], net.get(balance, 0) * sign - taken[0]
        # what was set aside by hand comes first: the rest of such a verification is the month's own cost already
        for free, move in ((on_balance, 0), (on_result, 1)):
            if free > 0 and (total is None or total <= free):
                return total or free, move
        if sum(taken.values()):
            raise Refused("DUPLICATE", f"{voucher(src)} is spread by a plan already: {kr(max(0, on_result + on_balance))} of it is left.")
        raise Refused("SOURCE_DOES_NOT_FIT", f"{voucher(src)} has {kr(net.get(result, 0) * sign)} on {result} and {kr(net.get(balance, 0) * sign)} on {balance}"
                      + (f", not {kr(total)}" if total else "") + ". total_cents is without VAT; result_account the account it was booked on.")
    if total is None:
        return None, 0
    free = _on_balance(book, balance) * sign
    if free < total:
        raise Refused("NOT_ON_THE_BALANCE", f"{balance} has {kr(max(0, free))} that no plan covers, not {kr(total)}. Give source_voucher (the invoice's verification) if it was "
                      "booked whole as a cost or income: AgentBook moves it first.")
    return total, 0


# --- running it -------------------------------------------------------------------------------------

def approve(book, by, pid, post=True):
    p = plan(book, pid)
    if p["status"] != "proposed":
        raise Refused("NOT_PROPOSED", f"Plan {p['id']} is {p['status']} already.")
    if source_gone(book, p):
        raise Refused("BAD_SOURCE", "The verification the plan rests on has been reversed: decline the plan and make a new one.")
    with book.tx() as db:
        db.execute("UPDATE plans SET status='active', approved_by=?, approved_at=? WHERE id=?", (by, now_utc(), p["id"]))
        book.note(db, by, "plan_approved", None, plan=p["id"], name=p["name"], total_cents=p["total_cents"], months=p["months"])
    if p["move"]:
        _book(book, by, plan(book, p["id"]), "move", [(p["start_month"], p["total_cents"])], _move_date(book, p), post)
    return out(book, p["id"])


def _move_date(book, p):
    e = book.entry(p["source_entry_id"]) if p["source_entry_id"] else None
    d = e["entry_date"] if e else p["start_month"] + "-01"
    m = first_open(book, d[:7])
    return min(d if m == d[:7] else m + "-01", book.today())


def _book(book, by, p, part, items, d, post):
    total, a, b = sum(n for _, n in items), items[0][0], items[-1][0]
    into_result = part != "move" and part != "reverse"
    debit_result = (p["kind"] in COST) == into_result
    lines = [{"account_code": p["result_account"], "debit_cents" if debit_result else "credit_cents": total},
             {"account_code": p["balance_account"], "credit_cents" if debit_result else "debit_cents": total}]
    what = {"move": f"{KINDS[p['kind']]}: {p['name']}, periodiseras över {month_text(p['start_month'], last_month(p))}",
            "part": f"{'Avskrivning' if p['kind'] == 'depreciation' else 'Periodisering'} {month_text(a, b)}: {p['name']}",
            "reverse": f"Återföring av periodisering: {p['name']}"}[part]
    label = f"Plan {p['id']}: {kr(p['total_cents'])} över {p['months']} mån" + (f". {p['note']}" if p["note"] else "")
    # the plan carries its own document: on every part it would look like the same thing booked twelve times
    docs = [{"label": label[:200], "ref": f"plan:{p['id']}#{a}"}]
    # the same call after a crash finds the verification it made; after a void it is a new one
    n = book.q1("SELECT COUNT(*) FROM plan_entries WHERE plan_id=?", (p["id"],))[0]
    e = book.create_entry(by, what, d, lines, documents=docs, post=post, origin="person" if by == "person" else "agent",
                          idempotency_key=f"plan:{p['id']}:{part}:{a}:{n}")
    with book.tx() as db:
        db.execute("INSERT INTO plan_entries(plan_id, part, month_from, month_to, amount_cents, entry_id) VALUES (?,?,?,?,?,?)",
                   (p["id"], part, a, b, total, e["id"]))
    return {"plan": p["id"], "name": p["name"], "part": part, "months": [a, b], "amount_cents": total, "entry_id": e["id"],
            "voucher": e.get("voucher"), "date": d, **({} if post else {"draft": True})}


def book_due(book, by, month=None, plan_id=None, post=True):
    """Book every part due up to a month: each in its own month, those of closed months together in the first open one.
    An accrual whose turn back is on a day already here is turned back at once."""
    m = month_of(month) if month else last_ended(book)
    today = book.today()
    if month_end(m) > today:
        raise Refused("NOT_ENDED", f"{m} has not ended: its parts are booked on its last day, or after. Leave month out for all that is due.")
    done, waiting = [], []
    with book.lock:
        for p in [plan(book, plan_id)] if plan_id not in (None, "") else live_plans(book):
            if p["status"] == "proposed":
                raise Refused("NOT_APPROVED", f"Plan {p['id']} waits for the person's approval.")
            if source_gone(book, p):
                waiting.append({"plan": p["id"], "name": p["name"], "why": "the verification it rests on is reversed: stop the plan"})
                continue
            items = due(book, p, m)
            if p["reverse_month"] and p["reverse_month"] > m and p["reverse_month"] + "-01" <= today and last_month(p) <= m:
                items = due(book, p, p["reverse_month"])
            for w, mm, n in items:
                if w == "move":
                    done.append(_book(book, by, p, "move", [(mm, n)], _move_date(book, p), post))
            groups = {}
            for w, mm, n in items:
                if w == "part":
                    groups.setdefault(first_open(book, mm), []).append((mm, n))
            for target, parts in sorted(groups.items()):
                run = [parts[0]]
                for x in parts[1:] + [None]:  # one verification for months in a row
                    if x and x[0] == add_months(run[-1][0], 1):
                        run.append(x)
                        continue
                    done.append(_book(book, by, p, "part", run, min(month_end(target), today), post))
                    run = [x]
            for w, mm, n in items:
                if w == "reverse":
                    t = first_open(book, mm)
                    done.append(_book(book, by, p, "reverse", [(mm, n)], min(t + "-01", today), post))
    return {"month": m, "booked": done, "count": len(done), "total_cents": sum(x["amount_cents"] for x in done if x["part"] == "part"),
            **({"not_booked": waiting} if waiting else {}), **({} if done else {"note": f"Nothing was due up to {m}."})}


def stop(book, by, pid, reason, month=None, rest=None, post=True):
    """End a plan early: a contract cancelled, an asset sold. What is left stays on the balance account, or is taken now."""
    p = plan(book, pid)
    if p["status"] != "active":
        raise Refused("NOT_RUNNING", f"Plan {p['id']} is {p['status']}: " + ("delete it." if p["status"] == "proposed" else "nothing to stop."))
    if not str(reason or "").strip():
        raise Refused("REASON_REQUIRED", "Say why the plan ends (reason): it is kept in the history.")
    if rest not in (None, "", "leave", "now"):
        raise Refused("BAD_ARGS", "rest is leave (it stays on the balance account, to be booked with the sale or the refund) or now (taken to the result at once).")
    rows = standing(book, p["id"])
    done = [r["month_to"] for r in rows if r["part"] == "part"]
    after = month_of(month) if month else max(done) if done else add_months(p["start_month"], -1)
    if done and after < max(done):
        raise Refused("BAD_MONTH", f"Parts are booked up to {max(done)}: void those first, or stop after {max(done)}.")
    left = [(m, n) for m, n in left_parts(p, rows) if m > after]
    amount = sum(n for _, n in left)
    booked = None
    with book.lock:
        if rest == "now" and left:
            booked = _book(book, by, p, "part", left, min(month_end(first_open(book, book.today()[:7])), book.today()), post)
        with book.tx() as db:
            db.execute("UPDATE plans SET status='stopped', stopped_after=?, stopped_by=?, stopped_at=?, stop_reason=? WHERE id=?",
                       (after, by, now_utc(), str(reason).strip()[:300], p["id"]))
            book.note(db, by, "plan_stopped", None, plan=p["id"], name=p["name"], reason=str(reason).strip()[:300])
    res = out(book, p["id"])
    if booked:
        res["rest_booked"] = booked
    elif amount and p["kind"] not in ACCRUED:
        where = p["balance_account"] if p["kind"] != "depreciation" else p["balance_account"][:3] + "x"
        res["rest_left"] = {"amount_cents": amount, "account": where,
                            "note": f"{kr(amount)} is still on {where}: book what became of it (the sale, the refund, or the loss)."}
    return res


def delete(book, by, pid, reason=None):
    p = plan(book, pid)
    if standing(book, p["id"]):
        raise Refused("PLAN_IS_BOOKED", f"Plan {p['id']} has verifications in the book: stop it (action=stop), or void them first.")
    with book.tx() as db:
        db.execute("DELETE FROM plans WHERE id=?", (p["id"],))
        book.note(db, by, "plan_deleted", None, plan=p["id"], name=p["name"], **({"reason": str(reason)[:300]} if reason else {}))
    return {"deleted": p["id"]}


def of_entry(book, entry_id):
    return book.q1("SELECT p.id, p.name FROM plan_entries x JOIN plans p ON p.id=x.plan_id WHERE x.entry_id=?", (entry_id,))
