"""Expenses (utlägg): what a person paid for the company out of their own pocket.

An agent records each expense from its receipt (often a document in AgentScan): who paid, when, where, what
for, the amount with its VAT, and the cost account. Mileage in one's own car is an expense without a receipt:
kilometres times the book's rate (Skatteverket's tax-free 25 kr/mil by default), booked on 7331. A service from
another country (hosting, a cloud subscription) is marked reverse_charge: AgentBook picks the account and
computes the VAT the company itself accounts for.

Expenses are gathered per person and period into a report. Approving the report books it in one U-series
verification: each cost account and the input VAT (2641) against what the company owes the person (2820;
for the owner of an enskild firma, 2018: their own money put in, nothing to pay back). The receipts come
along as the verification's documents. Paying it back books 2820 against the bank, or is marked paid with
the salary, which the payroll books. An approved report is final, kept so by the database.
"""
import calendar
import json
from datetime import date

import files
from ledger import GUARDS, Refused, cents, day, kr, now_utc, voucher

SERIES = "U"
INPUT_VAT = "2641"
OWED = "2820"            # Kortfristiga skulder till anställda
OWN_MONEY = "2018"       # Övriga egna insättningar: the owner of an enskild firma
MILEAGE_ACCOUNT = "7331"  # Skattefria bilersättningar
BANK = "1930"
REPRESENTATION = ("6071", "6072")
# Bought from abroad: the buyer accounts for the VAT (reverse charge). The price goes on the account whose box
# the VAT return reads, by rate, and the VAT is booked both ways: 2645 to deduct against 2614/2624/2634 to pay.
REVERSE_CHARGE = {"eu_services": {25: "4535", 12: "4536", 6: "4537"}, "non_eu_services": {25: "4531", 12: "4532", 6: "4533"},
                  "eu_goods": {25: "4515", 12: "4516", 6: "4517"}}
RESALE = {25: "4075", 12: "4076", 6: "4077"}  # goods from the EU that are sold on: the box reads these too
RC_ACCOUNTS = {acc: kind for kind, per in REVERSE_CHARGE.items() for acc in per.values()} | {acc: "eu_goods" for acc in RESALE.values()}
RC_OUTPUT = {25: "2614", 12: "2624", 6: "2634"}
RC_INPUT = "2645"
# A purchase with a cost account of its own (an advertisement: 5910) stays there. The base still has to reach its box,
# so it is booked on the box's account too, and taken back here: the two are nothing together.
RC_ADJUST, RC_ADJUST_NAME = "4599", "Justering, omvänd moms"
REPORT_GUARDS = ("expense_final_update", "expense_report_final_update", "expense_report_paid_final", "expense_report_final_delete")
FOREIGN_VAT = "6991"  # VAT a foreign supplier charged although the buyer accounts for it: a cost, never deducted
FIELDS = ("spent_on", "merchant", "purpose", "account_code", "total_cents", "vat_cents", "vat_rate", "attendees",
          "distance_km", "rate_key", "document")


# In a report that waits, what says more about an expense can still be added; what it costs and where it goes cannot.
TEXTS = ("reference", "purpose", "attendees", "doc_label", "doc_url", "doc_ref")
COLS = ("person_id", "kind", "spent_on", "merchant", "purpose", "account_code", "total_cents", "vat_cents", "vat_rate",
        "distance_km_tenths", "rate_key", "rate_cents", "attendees", "doc_label", "doc_url", "doc_ref",
        "reverse_charge", "foreign_vat_cents", "reference")


def _text(v, n):
    v = str(v or "").strip()
    return v[:n] or None


# --- people who are paid back --------------------------------------------------------------------------

def person(book, pid):
    r = book.q1("SELECT * FROM expense_people WHERE id=?", (int(pid),))
    if not r:
        raise Refused("NOT_FOUND", f"No person {pid}. List them with manage_expense_person.")
    return dict(r)


def find_person(book, a):
    """A person by person_id, or by name (case ignored)."""
    if a.get("person_id") not in (None, ""):
        return person(book, a["person_id"])
    name = str(a.get("person") or "").strip()
    if not name:
        raise Refused("MISSING", "person_id or person (the name) is required: who paid?")
    r = book.q1("SELECT * FROM expense_people WHERE lower(name)=lower(?)", (name,))
    if not r:  # "Anna", when there is one Anna
        near = [x for x in book.q("SELECT * FROM expense_people WHERE active=1") if name.lower() in x["name"].lower().split()]
        if len(near) == 1:
            return dict(near[0])
        if near:
            raise Refused("WHICH_PERSON", f"{name!r} may be {', '.join(x['name'] for x in near)}: give the whole name.")
        raise Refused("NOT_FOUND", f"No person called {name!r}. Add them with manage_expense_person action=create.")
    return dict(r)


def people(book, include_inactive=False):
    rows = book.q("SELECT * FROM expense_people" + ("" if include_inactive else " WHERE active=1") + " ORDER BY name")
    owed = owed_by_person(book)
    unreported = {r[0]: (r[1], r[2]) for r in book.q(
        "SELECT person_id, COUNT(*), SUM(total_cents) FROM expenses WHERE report_id IS NULL GROUP BY person_id")}
    return [dict(r) | {"owed_cents": owed.get(r["id"], 0), "unreported": (unreported.get(r["id"]) or (0, 0))[0],
                       "unreported_cents": (unreported.get(r["id"]) or (0, 0))[1] or 0} for r in rows]


def save_person(book, by, pid=None, **f):
    clean = {}
    if "name" in f or pid is None:
        clean["name"] = _text(f.get("name"), 80)
        if not clean["name"]:
            raise Refused("MISSING", "name is required: the person who paid.")
    if "email" in f:
        clean["email"] = _text(f.get("email"), 200)
    if "kind" in f or pid is None:
        clean["kind"] = f.get("kind") or "employee"
        if clean["kind"] not in ("employee", "owner"):
            raise Refused("BAD_KIND", "kind is employee or owner.")
    with book.tx() as db:
        if pid is None:
            if db.execute("SELECT 1 FROM expense_people WHERE lower(name)=lower(?)", (clean["name"],)).fetchone():
                raise Refused("NAME_TAKEN", f"{clean['name']} is already here.")
            pid = db.execute("INSERT INTO expense_people(name, email, kind, created_by, created_at) VALUES (?,?,?,?,?)",
                             (clean["name"], clean.get("email"), clean["kind"], by, now_utc())).lastrowid
            book.note(db, by, "expense_person_created", person_id=pid, name=clean["name"])
        else:
            person(book, pid)
            if clean:
                db.execute(f"UPDATE expense_people SET {', '.join(k + '=?' for k in clean)} WHERE id=?", (*clean.values(), int(pid)))
                book.note(db, by, "expense_person_updated", person_id=int(pid), name=person(book, pid)["name"], fields=sorted(clean))
    return person(book, pid)


def set_person_active(book, by, pid, active):
    person(book, pid)
    with book.tx() as db:
        db.execute("UPDATE expense_people SET active=? WHERE id=?", (1 if active else 0, int(pid)))
        book.note(db, by, "expense_person_" + ("activated" if active else "deactivated"), person_id=int(pid), name=person(book, pid)["name"])
    return person(book, pid)


# --- mileage rates ---------------------------------------------------------------------------------------

def rates(book):
    try:
        r = json.loads(book.setting("mileage_rates") or "{}")
        return {str(k): int(v) for k, v in r.items() if int(v) > 0}
    except (ValueError, TypeError, AttributeError):
        return {"own_car": 2500}


def set_rate(book, by, key, cents_per_mil):
    key = str(key or "").strip().lower()
    if not key or not all(c.isalnum() or c == "_" for c in key) or len(key) > 30:
        raise Refused("BAD_RATE", "key is a short name like own_car or company_car_electric.")
    r = rates(book)
    if cents_per_mil in (None, "", 0, "0"):
        r.pop(key, None)
    else:
        r[key] = int(cents_per_mil)
        if not 0 < r[key] <= 100000:
            raise Refused("BAD_RATE", "cents_per_mil is öre per mil (10 km), e.g. 2500 for 25 kr/mil.")
    book.set_settings({"mileage_rates": json.dumps(r, separators=(",", ":"))}, by)
    return rates(book)


# --- expenses ----------------------------------------------------------------------------------------------

def expense(book, eid):
    r = book.q1("SELECT * FROM expenses WHERE id=?", (int(eid),))
    if not r:
        raise Refused("NOT_FOUND", f"No expense {eid}.")
    return _with_receipt(book, dict(r))


def _with_receipt(book, e):
    """A booked expense does not change: a receipt that came later is on its verification, and is shown here as the expense's."""
    if e["report_id"]:
        t = book.q1("SELECT label, url, ref FROM attachments WHERE expense_id=? AND removed_at IS NULL ORDER BY id DESC LIMIT 1", (e["id"],))
        if t:
            e |= {"doc_label": t["label"], "doc_url": t["url"], "doc_ref": t["ref"]}
    return e


def receipt_later(book, by, e, rep, a):
    """The receipt of an expense that is booked already: attached to the report's verification, as this expense's."""
    v = _voucher(book, rep["entry_id"])
    d = a.get("document")
    if set(k for k, x in a.items() if x not in (None, "")) - {"action", "expense_id", "person", "person_id", "document", "allow_duplicate"} or not d:
        raise Refused("EXPENSE_IS_FINAL", f"Expense {e['id']} is booked with report {rep['id']} ({v['voucher']}). Its receipt can still be added: "
                      "action=update with expense_id and document, nothing else. Anything else is a correction.")
    d = d if isinstance(d, dict) else {}
    label = _text(d.get("label"), 120) or " ".join(filter(None, ("Kvitto", e["merchant"], e["reference"], e["spent_on"])))[:120]
    doc = book.clean_docs([{"label": label, "url": d.get("url"), "ref": d.get("ref")}])[0]
    book.check_bank_docs([doc])
    same = ("removed_at IS NULL AND ((ref IS NOT NULL AND ref=?) OR (url IS NOT NULL AND url=?))", (doc["ref"], doc["url"]))
    if a.get("allow_duplicate") not in (True, "true", 1):
        twin = book.q1("SELECT id, spent_on, merchant FROM expenses WHERE id<>? AND ((doc_ref IS NOT NULL AND doc_ref=?) OR (doc_url IS NOT NULL AND doc_url=?) "
                       f"OR id IN (SELECT expense_id FROM attachments WHERE {same[0]}))", (e["id"], doc["ref"], doc["url"], *same[1]))
        if twin:
            raise Refused("DUPLICATE", f"{doc['ref'] or doc['url']} is already the receipt of expense {twin[0]} ({twin[1]}, {twin[2]}). "
                          "If one receipt really covers both, pass allow_duplicate=true.")
    with book.tx() as db:
        there = db.execute(f"SELECT id, expense_id FROM attachments WHERE entry_id=? AND {same[0]} ORDER BY COALESCE(expense_id, 0)<>?, expense_id IS NOT NULL",
                           (v["id"], *same[1], e["id"])).fetchone()
        if there and there[1] == e["id"]:
            pass
        elif there and there[1] is None:  # attached to the verification before, without saying which expense it was for
            db.execute("UPDATE attachments SET expense_id=? WHERE id=?", (e["id"], there[0]))
        else:
            db.execute("INSERT INTO attachments(entry_id, label, url, ref, expense_id, added_by, added_at) VALUES (?,?,?,?,?,?,?)",
                       (v["id"], doc["label"], doc["url"], doc["ref"], e["id"], by, now_utc()))
        if not (there and there[1] == e["id"]):
            book.note(db, by, "documents_attached", v["id"], count=1, expense=e["id"])
    return out(book, e["id"]) | {"verification": v}


def lacking(book):
    """The ids of the expenses without a receipt, booked ones too. The receipts of a booked report are what its verification
    has now: those attached without saying for which expense count when there are enough of them for all that lack one."""
    on = {}
    for t in book.q("SELECT t.entry_id, t.ref, t.url, t.expense_id FROM attachments t JOIN expense_reports r ON r.entry_id=t.entry_id "
                    "WHERE t.removed_at IS NULL AND COALESCE(t.ref, '') NOT LIKE 'expense_report:%'"):
        on.setdefault(t["entry_id"], []).append(t)
    per, bare = {}, []
    for e in book.q("SELECT e.id, e.doc_ref, e.doc_url, r.entry_id FROM expenses e LEFT JOIN expense_reports r ON r.id=e.report_id WHERE e.kind='receipt'"):
        if e["entry_id"]:
            per.setdefault(e["entry_id"], []).append(e)
        elif not (e["doc_ref"] or e["doc_url"]):
            bare.append(e["id"])
    for entry, es in per.items():
        docs = on.get(entry, [])
        ours, refs, urls = {t["expense_id"] for t in docs}, {t["ref"] for t in docs if t["ref"]}, {t["url"] for t in docs if t["url"]}
        without = [e["id"] for e in es if not (e["id"] in ours or e["doc_ref"] in refs or e["doc_url"] in urls)]
        own = {x for e in es for x in (e["doc_ref"], e["doc_url"]) if x}
        loose = sum(1 for t in docs if not t["expense_id"] and t["ref"] not in own and t["url"] not in own)
        if len(without) > loose:
            bare += without
    return bare


def rc_vat(f):
    """The VAT the company accounts for itself on a reverse-charge purchase: on the price without the supplier's VAT."""
    if not f.get("reverse_charge"):
        return 0
    return ((f["total_cents"] - (f.get("foreign_vat_cents") or 0)) * f["vat_rate"] + 50) // 100


def _reverse_charge(book, a, f, old):
    """reverse_charge and what follows from it: the account, no VAT to deduct from the receipt, the supplier's VAT."""
    if "reverse_charge" in a:
        rc = str(a.get("reverse_charge") or "none").strip()
        if rc != "none" and rc not in REVERSE_CHARGE:
            raise Refused("BAD_REVERSE_CHARGE", f"reverse_charge is {', '.join(REVERSE_CHARGE)} or none.")
        rc = None if rc == "none" else rc
        if f.get("reverse_charge") and not rc and not a.get("account_code") and f.get("account_code") in RC_ACCOUNTS:
            raise Refused("MISSING", "Without reverse_charge the expense needs its own account_code.")
        f["reverse_charge"] = rc
    rc = f.get("reverse_charge")
    if not rc:
        if a.get("foreign_vat_cents"):
            raise Refused("BAD_VAT", "foreign_vat_cents goes with reverse_charge: VAT a foreign supplier charged. A Swedish "
                          "receipt's VAT is vat_cents.")
        f["foreign_vat_cents"] = 0
        return a
    if a.get("vat_cents"):
        raise Refused("BAD_VAT", "With reverse_charge there is no VAT on the receipt to deduct, so leave vat_cents out. If the "
                      "supplier charged VAT anyway, give it as foreign_vat_cents: it is a cost.")
    rate = a.get("vat_rate") if a.get("vat_rate") not in (None, "") else (f.get("vat_rate") or 25)
    if str(rate) not in ("25", "12", "6"):
        raise Refused("BAD_VAT", "vat_rate with reverse_charge is the Swedish rate of what was bought: 25 (most services), 12 or 6.")
    box = REVERSE_CHARGE[rc][int(rate)]
    acc = str(a.get("account_code") or "").strip()
    if (acc in RC_ACCOUNTS and acc != box and not (rc == "eu_goods" and acc == RESALE[int(rate)])) or acc == RC_ADJUST:
        raise Refused("BAD_ACCOUNT", f"With reverse_charge={rc} at {rate} % the VAT return reads the purchase from {box}, not {acc}. "
                      "Give the cost account of what was bought (5910 for an advertisement, 6540 for hosting), or leave account_code out.")
    if not acc:  # what it has stays, unless that is the account of another box
        acc = f.get("account_code") if old and f.get("account_code") not in (None, *RC_ACCOUNTS) else box
    if "foreign_vat_cents" in a or not old:
        f["foreign_vat_cents"] = cents(a.get("foreign_vat_cents") or 0, "foreign_vat_cents")
    return {k: v for k, v in a.items() if k != "vat_cents"} | {"vat_cents": 0, "vat_rate": int(rate), "account_code": acc}


def rc_box_account(f):
    """The account the VAT return reads a reverse-charge purchase from, when the purchase itself is on another; else None."""
    box = REVERSE_CHARGE[f["reverse_charge"]][f["vat_rate"]] if f.get("reverse_charge") else None
    return box if f["account_code"] not in RC_ACCOUNTS else None


def _clean(book, a, old=None):
    """The fields of an expense, checked. old: the expense being changed."""
    f = dict(old or {})
    kind = a.get("kind") or f.get("kind") or ("mileage" if a.get("distance_km") not in (None, "") else "receipt")
    if kind not in ("receipt", "mileage"):
        raise Refused("BAD_KIND", "kind is receipt (paid with one's own money, with a receipt) or mileage (one's own car).")
    f["kind"] = kind
    if "spent_on" in a or not old:
        f["spent_on"] = day(a.get("spent_on"), "spent_on") if a.get("spent_on") else book.today()
    for k, n in (("merchant", 120), ("purpose", 300), ("attendees", 500), ("reference", 120)):
        if k in a:
            f[k] = _text(a.get(k), n)
    if not f.get("purpose"):
        raise Refused("MISSING", "purpose is required: what it was for, as a reader of the books needs it (and the tax office asks).")
    if kind == "mileage":
        if a.get("reverse_charge") not in (None, "", "none"):
            raise Refused("BAD_REVERSE_CHARGE", "Mileage has no VAT: reverse_charge is for a purchase from abroad.")
        f.update(reverse_charge=None, foreign_vat_cents=0)
        try:
            km = float(str(a.get("distance_km", (f.get("distance_km_tenths") or 0) / 10)).replace(",", "."))
        except ValueError:
            raise Refused("BAD_DISTANCE", "distance_km is a number of kilometres.") from None
        if not 0 < km <= 20000:
            raise Refused("BAD_DISTANCE", "distance_km is the kilometres driven, more than 0.")
        key = a.get("rate_key") or f.get("rate_key") or "own_car"
        r = rates(book)
        if key not in r:
            raise Refused("NO_RATE", f"No mileage rate {key!r}. The rates are {', '.join(r) or 'none'}; the person sets them.")
        f.update(distance_km_tenths=round(km * 10), rate_key=key, rate_cents=r[key], vat_cents=0, vat_rate=None,
                 account_code=MILEAGE_ACCOUNT, total_cents=round(km * 10 * r[key] / 100))
        if not f.get("merchant"):
            f["merchant"] = None
    else:
        a = _reverse_charge(book, a, f, old)
        if "total_cents" in a or not old:
            f["total_cents"] = cents(a.get("total_cents"), "total_cents")
        if "vat_cents" in a or not old:
            f["vat_cents"] = cents(a.get("vat_cents") or 0, "vat_cents")
        if "vat_rate" in a:
            f["vat_rate"] = int(a["vat_rate"]) if a.get("vat_rate") not in (None, "") else None
            if f["vat_rate"] not in (None, 0, 6, 12, 25):
                raise Refused("BAD_VAT", "vat_rate is 25, 12, 6 or 0.")
        if f["total_cents"] <= 0:
            raise Refused("BAD_AMOUNT", "total_cents is what was paid, VAT included, more than 0.")
        if not 0 <= f["vat_cents"] < f["total_cents"]:
            raise Refused("BAD_VAT", "vat_cents is the VAT on the receipt: 0 or more, less than the total.")
        if not 0 <= (f.get("foreign_vat_cents") or 0) < f["total_cents"]:
            raise Refused("BAD_VAT", "foreign_vat_cents is the VAT the supplier charged: 0 or more, less than the total.")
        if f.get("vat_rate") and f["vat_cents"] > f["total_cents"] * f["vat_rate"] / (100 + f["vat_rate"]) + 1:
            raise Refused("BAD_VAT", f"{kr(f['vat_cents'])} is more VAT than {f['vat_rate']} % of {kr(f['total_cents'])} can hold.")
        if "account_code" in a or not old:
            code = str(a.get("account_code") or "").strip()
            if not code:
                near = book.suggest_accounts(f"{f['purpose']} {f.get('merchant') or ''}")
                raise Refused("MISSING", "account_code is required: the cost account. " + (f"For this it is probably one of {near}. "
                              if near else "") + "manage_chart_of_accounts action=list search='<what was bought>' finds it.")
            acc = book.need_account(code)
            if not code[0] in "4567":
                raise Refused("BAD_ACCOUNT", f"{code} {acc['name']} is not a cost account (4xxx-7xxx).")
            if code in RC_ACCOUNTS and not f.get("reverse_charge"):
                raise Refused("USE_REVERSE_CHARGE", f"{code} {acc['name']} is for purchases where the company accounts for the "
                              f"VAT itself: pass reverse_charge={RC_ACCOUNTS[code]} (without account_code), and AgentBook books "
                              "the VAT both ways. On the account alone the VAT return would lack it.")
            f["account_code"] = code
        for k in ("distance_km_tenths", "rate_key", "rate_cents"):
            f[k] = None
    if "document" in a:
        d = a.get("document") or {}
        if not isinstance(d, dict):
            raise Refused("BAD_DOCUMENT", "document is {label, url, ref}: the receipt, e.g. {ref: 'file:12'}.")
        if str(d.get("ref") or "").strip().startswith("file:"):
            d = files.named(book, [d])[0] | {"label": d.get("label")}  # unnamed, it is called by what was bought when it is booked
        f["doc_label"], f["doc_url"], f["doc_ref"] = _text(d.get("label"), 120), _text(d.get("url"), 500), _text(d.get("ref"), 120)
        if f["doc_url"] and not f["doc_url"].startswith(("https://", "http://")):
            raise Refused("BAD_DOCUMENT", "document url is http(s).")
    return f


def warnings(f):
    out = []
    if f["kind"] == "receipt" and not (f.get("doc_ref") or f.get("doc_url")):
        out.append("No receipt attached: send it in (create_upload_link purpose=document) and give document={ref: 'file:<id>'}, or a url"
                   + (" (a label or a number is kept, but is not the receipt)" if f.get("doc_label") or f.get("reference") else "")
                   + ". Without it the cost and its VAT are not deductible.")
    if f.get("account_code") in REPRESENTATION:
        if not f.get("attendees"):
            out.append("Representation needs who took part and why (attendees, purpose): the tax office asks.")
        if f.get("vat_cents"):
            out.append("Representation: input VAT is deductible only on what falls within Skatteverket's limit per person "
                       "and occasion; check the VAT before the report is approved.")
    if f.get("foreign_vat_cents"):
        out.append(f"The supplier charged VAT although the company accounts for it itself: it is booked as a cost on {FOREIGN_VAT}, "
                   "not deducted. Give the supplier the company's VAT number so the next invoice comes without VAT.")
    return out


def duplicate(book, pid, f, eid=None):
    """An expense already entered that this one repeats: the same receipt, or the same person, day, amount and merchant.
    Two receipts with a number each are two purchases, however alike they are (a top-up bought twice the same day)."""
    other = f" AND id<>{int(eid)}" if eid else ""
    for col in ("doc_ref", "doc_url"):
        if f.get(col):
            r = book.q1(f"SELECT * FROM expenses WHERE {col}=?{other}", (f[col],))
            if r:
                return dict(r), f"the same receipt ({f[col]})"
            if col == "doc_ref":
                r = book.q1("SELECT e.id, e.series, e.number FROM attachments t JOIN entries e ON e.id=t.entry_id WHERE t.ref=? "
                            "AND t.removed_at IS NULL AND e.reversed_by_id IS NULL AND e.reverses_id IS NULL", (f[col],))
                if r:
                    return {"id": f"verification {r['series']}{r['number'] or ''}", "spent_on": "", "total_cents": 0}, \
                        f"the same receipt ({f[col]}), booked as a verification"
    if f["kind"] == "receipt" and f.get("reference") and f.get("merchant"):
        r = book.q1("SELECT * FROM expenses WHERE lower(COALESCE(reference, ''))=lower(?) AND lower(COALESCE(merchant, ''))=lower(?)"
                    f"{other}", (f["reference"], f["merchant"]))
        if r:
            return dict(r), f"the same merchant and number ({f['reference']})"
    if f["kind"] == "receipt":
        r = book.q1(f"SELECT * FROM expenses WHERE person_id=? AND spent_on=? AND total_cents=? AND kind='receipt' "
                    f"AND lower(COALESCE(merchant, ''))=lower(?) AND (?='' OR COALESCE(reference, '')=''){other}",
                    (pid, f["spent_on"], f["total_cents"], f.get("merchant") or "", f.get("reference") or ""))
        if r:
            return dict(r), "the same person, day, amount and merchant"
    return None


def like_it(book, pid, f, eid):
    """Another receipt of the same day, amount and merchant, with its own number: both are kept, and it is said."""
    r = book.q1("SELECT * FROM expenses WHERE person_id=? AND spent_on=? AND total_cents=? AND kind='receipt' AND id<>? "
                "AND lower(COALESCE(merchant, ''))=lower(?)", (pid, f["spent_on"], f["total_cents"], int(eid), f.get("merchant") or "")) \
        if f["kind"] == "receipt" else None
    return [f"Expense {r['id']} is the same day, amount and merchant with another number ({r['reference']}): two purchases, or "
            "an invoice and its receipt? Keep both only if both were paid."] if r and r["reference"] and f.get("reference") else []


def insert(db, by, pid, f, key=None):
    return db.execute(f"INSERT INTO expenses({', '.join(COLS)}, created_by, created_at, idempotency_key) "
                      f"VALUES ({', '.join('?' * len(COLS))},?,?,?)", (pid, *(f.get(c) for c in COLS[1:]), by, now_utc(), key)).lastrowid


def save(book, by, a, eid=None):
    with book.lock:  # the duplicate check and the saving are one step
        return _save(book, by, a, eid)


def _save(book, by, a, eid=None):
    old = expense(book, eid) if eid else None
    waits = False
    if old and old["report_id"]:
        rep = report(book, old["report_id"])
        if rep["status"] != "submitted":
            return receipt_later(book, by, old, rep, a)
        waits = True
    p = find_person(book, a) if (a.get("person_id") or a.get("person") or not old) else person(book, old["person_id"])
    if not p["active"]:
        raise Refused("INACTIVE", f"{p['name']} is marked inactive.")
    f = _clean(book, a, old)
    if waits:
        fixed = ("spent_on", "kind", "merchant", "account_code", "total_cents", "vat_cents", "vat_rate", "distance_km_tenths",
                 "rate_key", "reverse_charge", "foreign_vat_cents")
        given = set(a) - {"action", "expense_id", "person", "person_id", "reference", "purpose", "attendees", "document"}
        if p["id"] != old["person_id"] or (given and any(f.get(k) != old[k] for k in fixed)):
            raise Refused("IN_REPORT", f"Expense {eid} is in report {old['report_id']}, which waits for approval: document, reference, "
                          "purpose and attendees can still change, the rest cannot. To change it, reject the report "
                          "(approve_expense_report decision=reject) and report again.")
        f = old | {k: f.get(k) for k in TEXTS}
    key = str(a.get("idempotency_key")).strip()[:200] if a.get("idempotency_key") not in (None, "") and not old else None
    if key:
        r = book.q1("SELECT id FROM expenses WHERE idempotency_key=?", (key,))
        if r:
            return out(book, r[0]) | {"idempotent_replay": True}
    if f["spent_on"] > book.today() and a.get("allow_future") not in (True, "true", 1):
        raise Refused("FUTURE_DATE", f"spent_on {f['spent_on']} is after today ({book.today()}): an expense is something "
                      "already paid.")
    if a.get("allow_duplicate") not in (True, "true", 1):
        twin = duplicate(book, p["id"], f, eid)
        if twin:
            raise Refused("DUPLICATE", f"This looks entered already: expense {twin[0]['id']} ({twin[0]['spent_on']}, "
                          f"{kr(twin[0]['total_cents'])}) has {twin[1]}. If it was really paid twice, pass allow_duplicate=true.")
    with book.tx() as db:
        if old:
            db.execute(f"UPDATE expenses SET {', '.join(c + '=?' for c in COLS)} WHERE id=?",
                       (p["id"], *(f.get(c) for c in COLS[1:]), int(eid)))
            book.note(db, by, "expense_updated", expense=int(eid), person=p["name"])
        else:
            eid = insert(db, by, p["id"], f, key)
            book.note(db, by, "expense_created", expense=eid, person=p["name"], total_cents=f["total_cents"])
    hint = book.better_account(f["purpose"], f["account_code"]) if f["kind"] == "receipt" and f["account_code"] not in RC_ACCOUNTS else None
    warn = warnings(f) + ([] if old else like_it(book, p["id"], f, eid))
    return out(book, eid) | ({"warnings": warn} if warn else {}) | (
        {"account_hint": f"'{f['purpose']}' is usually booked on {hint}, not {f['account_code']}. If that is what was bought, change it: "
                         f"manage_expenses action=update expense_id={eid} account_code={hint[:4]}."} if hint else {})


def delete(book, by, eid):
    """One expense, or several (a list of ids): all of them or none."""
    many = isinstance(eid, list)
    with book.lock:
        es = [expense(book, i) for i in (dict.fromkeys(eid) if many else [eid])]
        for e in es:
            if e["report_id"]:
                raise Refused("IN_REPORT", f"Expense {e['id']} is in report {e['report_id']}: reject the report first.")
        with book.tx() as db:
            for e in es:
                db.execute("DELETE FROM expenses WHERE id=?", (e["id"],))
                book.note(db, by, "expense_deleted", expense=e["id"], total_cents=e["total_cents"])
    return {"deleted": len(es), "total_cents": sum(e["total_cents"] for e in es)} if many else {"deleted": int(eid)}


def out(book, eid, e=None):
    e = _with_receipt(book, e) if e else expense(book, eid)
    p = person(book, e["person_id"])
    acc = book.account(e["account_code"])
    rep = book.q1("SELECT status FROM expense_reports WHERE id=?", (e["report_id"],)) if e["report_id"] else None
    o = {"id": e["id"], "person_id": p["id"], "person": p["name"], "kind": e["kind"], "spent_on": e["spent_on"],
         "merchant": e["merchant"], "purpose": e["purpose"], "account_code": e["account_code"], "account_name": acc["name"] if acc else None,
         "total_cents": e["total_cents"], "vat_cents": e["vat_cents"], "net_cents": e["total_cents"] - e["vat_cents"],
         "vat_rate": e["vat_rate"], "attendees": e["attendees"], "report_id": e["report_id"],
         "status": rep[0] if rep else "unreported", "reference": e["reference"],
         "document": {"label": e["doc_label"], "url": e["doc_url"], "ref": e["doc_ref"]}
         if (e["doc_ref"] or e["doc_url"] or e["doc_label"]) else None}
    if e["reverse_charge"]:
        o |= {"reverse_charge": e["reverse_charge"], "foreign_vat_cents": e["foreign_vat_cents"],
              "base_cents": e["total_cents"] - e["foreign_vat_cents"], "reverse_charge_vat_cents": rc_vat(e)}
    if e["kind"] == "mileage":
        o |= {"distance_km": e["distance_km_tenths"] / 10, "rate_key": e["rate_key"], "rate_cents_per_mil": e["rate_cents"]}
    return o


NOT_BOOKED = "(e.report_id IS NULL OR r.status='submitted')"


def unbooked(book, frm, to):
    """The expenses that wait to be booked and would be booked in this period: on the report's day (the expense's own
    when it is in no report), or today when that month is closed."""
    reps, got = {}, []
    for x in book.q(f"SELECT e.* FROM expenses e LEFT JOIN expense_reports r ON r.id=e.report_id WHERE {NOT_BOOKED}"):
        rid = x["report_id"]
        if rid and rid not in reps:
            reps[rid] = _entry_date(book, report(book, rid))
        if frm <= (reps[rid] if rid else _entry_date(book, {"period_to": x["spent_on"]})) <= to:
            got.append(dict(x))
    return got


def rows(book, person_id=None, status=None, date_from=None, date_to=None, search=None, limit=100, offset=0,
         without_receipt=False, unbooked=False):
    where, args = [], []
    if person_id not in (None, ""):
        where.append("e.person_id=?"); args.append(int(person_id))
    if status == "unreported":
        where.append("e.report_id IS NULL")
    elif status in ("submitted", "approved", "paid"):
        where.append("r.status=?"); args.append(status)
    if date_from:
        where.append("e.spent_on>=?"); args.append(day(date_from, "date_from"))
    if date_to:
        where.append("e.spent_on<=?"); args.append(day(date_to, "date_to"))
    if without_receipt:
        where.append("e.id IN (SELECT value FROM json_each(?))"); args.append(json.dumps(lacking(book)))
    if unbooked:
        where.append(NOT_BOOKED)
    if search:
        cols = ("merchant", "purpose", "reference", "doc_label", "doc_ref", "doc_url")
        where.append("(" + " OR ".join(f"e.{c} LIKE ?" for c in cols) + ")"); args += [f"%{search}%"] * len(cols)
    sql = (" FROM expenses e LEFT JOIN expense_reports r ON r.id=e.report_id" + (" WHERE " + " AND ".join(where) if where else ""))
    total, amount = book.q1("SELECT COUNT(*), COALESCE(SUM(e.total_cents), 0)" + sql, args)
    got = book.q("SELECT e.*" + sql + " ORDER BY e.spent_on DESC, e.id DESC LIMIT ? OFFSET ?",
                  (*args, max(1, min(int(limit or 100), 500)), max(0, int(offset or 0))))
    return {"total": total, "total_cents": amount, "expenses": [out(book, r["id"], dict(r)) for r in got]}


# --- reports ----------------------------------------------------------------------------------------------

MONTHS_SV = ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober", "november", "december"]


def liability_of(book, p):
    return OWN_MONEY if p["kind"] == "owner" and book.setting("legal_form") == "EF" else OWED


def generate(book, by, a):
    """Gather a person's unreported expenses of a month (or a span) into a report that waits for approval."""
    p = find_person(book, a)
    if a.get("month"):
        m = str(a["month"]).strip()
        try:
            y, mo = int(m[:4]), int(m[5:7])
            frm = date(y, mo, 1)
        except ValueError:
            raise Refused("BAD_MONTH", "month is 'YYYY-MM'.") from None
        to = date(y, mo, calendar.monthrange(y, mo)[1])
        frm, to, title = frm.isoformat(), to.isoformat(), f"Utlägg {p['name']} {MONTHS_SV[mo - 1]} {y}"
    elif a.get("year"):
        y = int(a["year"])
        frm, to, title = f"{y}-01-01", f"{y}-12-31", f"Utlägg {p['name']} {y}"
    else:
        frm = day(a.get("date_from"), "date_from") if a.get("date_from") else None
        to = day(a.get("date_to"), "date_to") if a.get("date_to") else book.today()
        if not frm:
            raise Refused("MISSING", "Give month='YYYY-MM', year, or date_from (and date_to).")
        title = f"Utlägg {p['name']} {frm} – {to}"
    title = _text(a.get("title"), 120) or title
    with book.tx() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM expenses WHERE person_id=? AND report_id IS NULL AND spent_on BETWEEN ? AND ?",
                                        (p["id"], frm, to))]
        if not ids:
            raise Refused("NOTHING_TO_REPORT", f"{p['name']} has no unreported expenses {frm} – {to}.")
        total = db.execute(f"SELECT SUM(total_cents) FROM expenses WHERE id IN ({','.join('?' * len(ids))})", ids).fetchone()[0]
        rid = db.execute("INSERT INTO expense_reports(person_id, title, period_from, period_to, total_cents, liability_account, "
                         "created_by, created_at) VALUES (?,?,?,?,?,?,?,?)",
                         (p["id"], title, frm, to, total, liability_of(book, p), by, now_utc())).lastrowid
        db.execute(f"UPDATE expenses SET report_id=? WHERE id IN ({','.join('?' * len(ids))})", (rid, *ids))
        book.note(db, by, "expense_report_submitted", report=rid, person=p["name"], total_cents=total, expenses=len(ids))
    return report_out(book, rid)


def report(book, rid):
    r = book.q1("SELECT * FROM expense_reports WHERE id=?", (int(rid),))
    if not r:
        raise Refused("NOT_FOUND", f"No expense report {rid}. list_expense_reports shows them.")
    return dict(r)


def _voucher(book, eid):
    if not eid:
        return None
    e = book.q1("SELECT series, number FROM entries WHERE id=?", (eid,))
    return {"id": eid, "voucher": f"{e[0]}{e[1]}" if e and e[1] else None}


def report_out(book, rid, with_lines=True):
    r = report(book, rid)
    p = person(book, r["person_id"])
    lines = [out(book, x["id"], dict(x)) for x in book.q("SELECT * FROM expenses WHERE report_id=? ORDER BY spent_on, id", (rid,))]
    o = {"id": r["id"], "title": r["title"], "person_id": p["id"], "person": p["name"], "period_from": r["period_from"],
         "period_to": r["period_to"], "status": r["status"], "total_cents": r["total_cents"],
         "vat_cents": sum(x["vat_cents"] for x in lines), "expenses": len(lines),
         "liability_account": r["liability_account"], "verification": _voucher(book, r["entry_id"]),
         "approved_by": r["approved_by"], "approved_at": r["approved_at"],
         "paid_on": r["paid_on"], "paid_via": r["paid_via"], "payment": _voucher(book, r["paid_entry_id"]),
         "created_by": r["created_by"], "created_at": r["created_at"],
         "to_pay_cents": r["total_cents"] if r["status"] == "approved" else 0}
    warn = sorted({w for x in lines for w in warnings(expense(book, x["id"]))})
    if warn:
        o["warnings"] = warn
    if r["approved_by"]:
        import approvals
        said = approvals.given(book, 1, f"expense_report:{r['id']}")
        if said and said[0]["answer"] == "yes":
            o["approval"] = said[0]
    if with_lines:
        o["lines"] = lines
    return o


def reports(book, person_id=None, status=None, limit=100):
    where, args = [], []
    if person_id not in (None, ""):
        where.append("person_id=?"); args.append(int(person_id))
    if status:
        if status not in ("submitted", "approved", "paid", "to_pay"):
            raise Refused("BAD_STATUS", "status is submitted, approved, paid or to_pay.")
        where.append("status=?"); args.append("approved" if status == "to_pay" else status)
    got = book.q("SELECT id FROM expense_reports" + (" WHERE " + " AND ".join(where) if where else "") +
                 " ORDER BY CASE status WHEN 'submitted' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, period_to DESC, id DESC LIMIT ?",
                 (*args, max(1, min(int(limit or 100), 500))))
    return [report_out(book, x[0], with_lines=False) for x in got]


def _entry_date(book, r):
    """A report is booked on its last day, or today if that is still ahead; in the first open month if that is closed."""
    d = min(r["period_to"], book.today())
    try:
        book.check_open(d)
        return d
    except Refused:
        return book.today()


def approve(book, by, rid):
    with book.lock:  # a receipt attached meanwhile is either on the verification or refused
        return _approve(book, by, rid)


def _approve(book, by, rid):
    r = report(book, rid)
    if r["status"] != "submitted":
        raise Refused("ALREADY_APPROVED", f"Report {rid} is already {r['status']}.")
    p = person(book, r["person_id"])
    lines = [dict(x) for x in book.q("SELECT * FROM expenses WHERE report_id=? ORDER BY spent_on, id", (rid,))]
    per_acc, vat, own, boxed = {}, 0, {}, {}
    for x in lines:
        foreign = x["foreign_vat_cents"] or 0
        per_acc[x["account_code"]] = per_acc.get(x["account_code"], 0) + x["total_cents"] - x["vat_cents"] - foreign
        if foreign:
            per_acc[FOREIGN_VAT] = per_acc.get(FOREIGN_VAT, 0) + foreign
        vat += x["vat_cents"]
        if rc_box_account(x):
            boxed[rc_box_account(x)] = boxed.get(rc_box_account(x), 0) + x["total_cents"] - foreign
        if x["reverse_charge"]:
            own[RC_OUTPUT[x["vat_rate"]]] = own.get(RC_OUTPUT[x["vat_rate"]], 0) + rc_vat(x)
    total = sum(x["total_cents"] for x in lines)
    vlines = [{"account_code": acc, "debit_cents": n, "credit_cents": 0} for acc, n in sorted(per_acc.items()) if n]
    if boxed:
        vlines += [{"account_code": acc, "debit_cents": n, "credit_cents": 0} for acc, n in sorted(boxed.items())]
        vlines.append({"account_code": RC_ADJUST, "debit_cents": 0, "credit_cents": sum(boxed.values())})
        adjust = book.account(RC_ADJUST)
        if not adjust:
            book.add_account(RC_ADJUST, RC_ADJUST_NAME, "expense", "Varuinköp", "debit", by)
        elif not adjust["active"]:
            book.update_account(RC_ADJUST, by, active=True)
    if vat:
        vlines.append({"account_code": INPUT_VAT, "debit_cents": vat, "credit_cents": 0})
    if sum(own.values()):
        vlines.append({"account_code": RC_INPUT, "debit_cents": sum(own.values()), "credit_cents": 0})
        vlines += [{"account_code": acc, "debit_cents": 0, "credit_cents": n} for acc, n in sorted(own.items()) if n]
    vlines.append({"account_code": r["liability_account"], "debit_cents": 0, "credit_cents": total})
    clean = book.clean_lines(vlines)
    d = _entry_date(book, r)
    docs = [{"label": f"Utläggsredovisning {r['title']}", "url": None, "ref": f"expense_report:{rid}", "sha256": None}]
    seen = set()
    for x in lines:
        if (x["doc_ref"] or x["doc_url"]) and (x["doc_ref"], x["doc_url"]) not in seen:
            seen.add((x["doc_ref"], x["doc_url"]))
            docs.append({"label": _text(x["doc_label"] or " ".join(filter(None, ("Kvitto", x["merchant"], x["reference"], x["spent_on"]))), 120),
                         "url": x["doc_url"], "ref": x["doc_ref"], "sha256": None})
    docs = book.clean_docs(docs)
    paid_now = r["liability_account"] == OWN_MONEY  # the owner's own money in an enskild firma: nothing to pay back
    with book.tx() as db:
        eid = book._insert_entry(db, by, r["title"], d, book.fy_of(d), clean, SERIES, f"utlägg {rid}", docs, True,
                                 "person" if by == "person" else "agent")
        db.execute("UPDATE expense_reports SET status='approved', entry_id=?, total_cents=?, approved_by=?, approved_at=? "
                   "WHERE id=? AND status='submitted'", (eid, total, by, now_utc(), int(rid)))
        if paid_now:
            db.execute("UPDATE expense_reports SET status='paid', paid_on=?, paid_via='own_money', paid_by=? WHERE id=?",
                       (d, by, int(rid)))
        book.note(db, by, "expense_report_approved", eid, report=int(rid), person=p["name"], total_cents=total)
    return report_out(book, rid)


def reject(book, by, rid, reason=None):
    r = report(book, rid)
    if r["status"] != "submitted":
        if book.creative:
            return _undo(book, by, r, reason)
        raise Refused("ALREADY_APPROVED", f"Report {rid} is {r['status']}: it is booked and cannot be rejected. Book a correction.")
    with book.tx() as db:
        db.execute("UPDATE expenses SET report_id=NULL WHERE report_id=?", (int(rid),))
        db.execute("DELETE FROM expense_reports WHERE id=?", (int(rid),))
        book.note(db, by, "expense_report_rejected", report=int(rid), person=person(book, r["person_id"])["name"],
                  **({"reason": _text(reason, 300)} if reason else {}))
    return {"rejected": int(rid), "note": "Its expenses are unreported again: correct them and report anew."}


def _undo(book, by, r, reason=None):
    """Creative mode: a booked report is taken back, with its verification and the one that paid it, and its expenses are unreported again."""
    with book.lock:
        entries = [dict(book.entry(i)) for i in (r["paid_entry_id"], r["entry_id"]) if i]
        for e in entries:
            book._removable(e)
        with book.tx() as db, book._unguarded(db, GUARDS + REPORT_GUARDS):
            for t in db.execute("SELECT expense_id, label, url, ref FROM attachments WHERE entry_id=? AND expense_id IS NOT NULL AND removed_at IS NULL "
                                "ORDER BY id", (r["entry_id"],)).fetchall():  # a receipt that came later goes with its expense
                db.execute("UPDATE expenses SET doc_label=?, doc_url=?, doc_ref=? WHERE id=?", (t[1], t[2], t[3], t[0]))
            db.execute("UPDATE expenses SET report_id=NULL WHERE report_id=?", (r["id"],))
            db.execute("DELETE FROM expense_reports WHERE id=?", (r["id"],))
            also = [x[0] for x in db.execute("SELECT id FROM expense_reports WHERE paid_entry_id=? ORDER BY id", (r["paid_entry_id"],))]
            if also:  # one transfer paid them all: without its verification they are owed again
                db.execute("UPDATE expense_reports SET status='approved', paid_on=NULL, paid_via=NULL, paid_entry_id=NULL, paid_by=NULL "
                           "WHERE paid_entry_id=?", (r["paid_entry_id"],))
            for e in entries:
                book._remove_posted(db, e, by, reason)
            book.note(db, by, "expense_report_rejected", report=r["id"], person=person(book, r["person_id"])["name"], was=r["status"],
                      **({"reason": _text(reason, 300)} if reason else {}))
    return {"rejected": r["id"], "removed": [voucher(e) for e in entries], "creative_mode": True, **({"to_pay_again": also} if also else {}),
            "note": "Creative mode: the report's bookings are gone and its expenses are unreported again: correct them and report anew."}


def to_pay(book, rids):
    """The reports one payment covers, each approved and not paid, all of one person's."""
    rs = [report(book, i) for i in dict.fromkeys(int(x) for x in rids)]
    if not rs:
        raise Refused("MISSING", "report_id or report_ids is required.")
    for r in rs:
        if r["status"] == "paid":
            raise Refused("ALREADY_PAID", f"Report {r['id']} is already paid ({r['paid_on']}).")
        if r["status"] != "approved":
            raise Refused("NOT_APPROVED", f"Report {r['id']} waits for approval; it is paid back once approved and booked.")
    if len({r["person_id"] for r in rs}) > 1:
        raise Refused("SEVERAL_PEOPLE", "These reports are not one person's: a transfer goes to one person. Mark each person's by itself.")
    return rs


def mark_paid(book, by, rids, paid_on=None, via="bank", account_code=None):
    """One report, or several paid back with one transfer: one verification, as the bank has one row."""
    many = isinstance(rids, (list, tuple))
    rs = to_pay(book, rids if many else [rids])
    if via not in ("bank", "salary"):
        raise Refused("BAD_VIA", "via is bank (booked: 2820 against the bank) or salary (paid with the salary; the payroll books it).")
    d = day(paid_on, "paid_on") if paid_on else book.today()
    p, total = person(book, rs[0]["person_id"]), sum(r["total_cents"] for r in rs)
    owed = {}
    for r in rs:
        owed[r["liability_account"]] = owed.get(r["liability_account"], 0) + r["total_cents"]
    ids = ", ".join(str(r["id"]) for r in rs)
    title = rs[0]["title"] if len(rs) == 1 else f"{len(rs)} utläggsrapporter {p['name']}"
    with book.tx() as db:
        eid = None
        if via == "bank":
            bank = str(account_code or BANK)
            book.need_account(bank)
            book.check_open(d)
            clean = book.clean_lines([{"account_code": acc, "debit_cents": n, "credit_cents": 0} for acc, n in sorted(owed.items())]
                                     + [{"account_code": bank, "debit_cents": 0, "credit_cents": total}])
            eid = book._insert_entry(db, by, f"Utbetalning {title}", d, book.fy_of(d), clean, SERIES, f"utlägg {ids}"[:120],
                                     book._clean_docs([{"label": f"Utläggsredovisning {r['title']}"[:120], "ref": f"expense_report:{r['id']}"} for r in rs]),
                                     True, "person" if by == "person" else "agent")
        for r in rs:
            db.execute("UPDATE expense_reports SET status='paid', paid_on=?, paid_via=?, paid_entry_id=?, paid_by=? WHERE id=?",
                       (d, via, eid, by, r["id"]))
            book.note(db, by, "expense_report_paid", eid, report=r["id"], person=p["name"], total_cents=r["total_cents"], via=via)
    if not many:
        return report_out(book, rs[0]["id"])
    return {"paid": [r["id"] for r in rs], "person": p["name"], "total_cents": total, "paid_on": d, "paid_via": via, "payment": _voucher(book, eid)}


def owed_by_person(book):
    return {r[0]: r[1] for r in book.q("SELECT person_id, SUM(total_cents) FROM expense_reports WHERE status='approved' GROUP BY person_id")}


def summary(book):
    to_approve = book.q1("SELECT COUNT(*), COALESCE(SUM(total_cents), 0) FROM expense_reports WHERE status='submitted'")
    to_pay = book.q1("SELECT COUNT(*), COALESCE(SUM(total_cents), 0) FROM expense_reports WHERE status='approved'")
    unrep = book.q1("SELECT COUNT(*), COALESCE(SUM(total_cents), 0) FROM expenses WHERE report_id IS NULL")
    led = book.q1("SELECT COALESCE(SUM(l.credit_cents - l.debit_cents), 0) FROM lines l JOIN entries e ON e.id=l.entry_id "
                  "WHERE e.status='posted' AND l.account_code=?", (OWED,))[0]
    return {"to_approve": to_approve[0], "to_approve_cents": to_approve[1], "to_pay": to_pay[0], "to_pay_cents": to_pay[1],
            "unreported": unrep[0], "unreported_cents": unrep[1], "ledger_2820_cents": led}
