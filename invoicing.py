"""Customer invoices: the agent fills in the fields, AgentBook does the rest.

A draft holds a customer and lines. Issuing it gives the next number in one unbroken series, an OCR
reference, a PDF frozen with its SHA-256, and the verification (B series: 1510 against revenue and output
VAT) in one transaction. An issued invoice is final, kept so by the database: it is corrected by a credit
note, never edited. A payment is a C-series verification (1930 against 1510). Sending is email, through the
company's own SMTP: by the person on the page, or by an agent when the person has allowed it.

Amounts are integer öre. Quantities have up to three decimals (stored as thousandths).
"""
import hashlib
import json
import re
from datetime import date, timedelta

import mailer
import pdf
from ledger import Refused, cents, day, kr, now_utc

RATES = (25, 12, 6, 0)
OUTPUT_VAT = {25: "2611", 12: "2621", 6: "2631"}
RECEIVABLE = "1510"
INVOICE_SERIES, PAYMENT_SERIES = "B", "C"
EMAIL = re.compile(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+")

# How a sale is taxed decides its revenue account, its VAT and the sentence the invoice must carry.
TREATMENTS = {
    "domestic": {"accounts": {25: "3001", 12: "3002", 6: "3003", 0: "3004"},
                 "what": "Sale in Sweden with Swedish VAT (25, 12 or 6 %), or VAT-exempt (0 %, then vat_note says why)"},
    "eu_services": {"account": "3308", "buyer_vat": True,
                    "sv": "Omvänd betalningsskyldighet.", "en": "Reverse charge: the customer accounts for the VAT (Article 196, VAT Directive).",
                    "what": "Services to a business in another EU country (box 39)"},
    "eu_goods": {"account": "3108", "buyer_vat": True,
                 "sv": "Gemenskapsintern leverans, undantagen från skatteplikt.", "en": "Intra-Community supply, exempt from VAT (Article 138, VAT Directive).",
                 "what": "Goods to a business in another EU country (box 35)"},
    "export_goods": {"account": "3105",
                     "sv": "Export, undantagen från skatteplikt.", "en": "Export of goods, exempt from Swedish VAT.",
                     "what": "Goods to a country outside the EU (box 36)"},
    "export_services": {"account": "3305",
                        "sv": "Omsättningen är inte skattepliktig i Sverige.", "en": "Supply outside the scope of Swedish VAT.",
                        "what": "Services sold outside Sweden, other than to an EU business (box 40)"},
    "construction_reverse_charge": {"account": "3231", "buyer_vat": True,
                                    "sv": "Omvänd betalningsskyldighet för byggtjänster.", "en": "Reverse charge for construction services in Sweden.",
                                    "what": "Construction services to a Swedish business that accounts for the VAT (box 41)"},
}

CUSTOMER_FIELDS = ("name", "org_number", "vat_number", "email", "cc", "address", "postal_code", "city", "country",
                   "contact", "payment_terms_days", "language", "notes")

LINK = {"public": None, "preview": None}  # set by the server: (book slug, invoice id) -> URL


# --- small helpers -----------------------------------------------------------------------------------

def money(c, lang="sv"):
    s = f"{abs(c) / 100:,.2f}"
    s = s.replace(",", " ").replace(".", ",") if lang == "sv" else s
    return ("−" if c < 0 else "") + s


def qty_text(milli, lang="sv"):
    s = f"{milli / 1000:.3f}".rstrip("0").rstrip(".")
    return s.replace(".", ",") if lang == "sv" else s


def vat_of(net, rate):
    """Swedish practice: VAT per rate on the sum of that rate's lines, half away from zero."""
    v = (abs(net) * rate + 50) // 100
    return v if net >= 0 else -v


def luhn(digits):
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch) * (2 if i % 2 == 0 else 1)
        total += d - 9 if d > 9 else d
    return str((10 - total % 10) % 10)


def ocr_for(number):
    """The invoice number with a check digit (modulus 10), as banks check an OCR reference."""
    return f"{number}{luhn(str(number))}"


def emails(value, what):
    if value in (None, ""):
        return []
    items = value if isinstance(value, list) else re.split(r"[,;\s]+", str(value))
    out = [x.strip() for x in items if str(x).strip()]
    for x in out:
        if not EMAIL.fullmatch(x):
            raise Refused("BAD_EMAIL", f"{what}: {x[:60]!r} is not an email address.")
    return out[:10]


def _text(v, n):
    v = str(v if v is not None else "").strip()
    return v[:n] or None


# --- customers ---------------------------------------------------------------------------------------

def customer(book, cid):
    r = book.q1("SELECT * FROM customers WHERE id=?", (cid,))
    if not r:
        raise Refused("NOT_FOUND", f"No customer {cid}. List them with manage_customer action=list search=...")
    return dict(r)


def customers(book, search=None, include_inactive=False, limit=200):
    where, args = [], []
    if not include_inactive:
        where.append("c.active=1")
    if search:
        where.append("(c.name LIKE ? OR c.org_number LIKE ? OR c.email LIKE ?)")
        args += [f"%{search}%"] * 3
    rows = book.q("SELECT c.*, (SELECT COUNT(*) FROM invoices i WHERE i.customer_id=c.id) AS invoices FROM customers c"
                  + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY c.name LIMIT ?",
                  args + [max(1, min(int(limit or 200), 1000))])
    out = []
    for r in rows:
        d = dict(r)
        d["open_cents"] = sum(i["outstanding_cents"] for i in invoice_rows(book, customer_id=r["id"], status="unpaid", limit=1000)[1])
        out.append(d)
    return out


def save_customer(book, by, cid=None, **f):
    f = {k: v for k, v in f.items() if k in CUSTOMER_FIELDS and v is not None}
    cur = customer(book, cid) if cid else {}
    merged = {**cur, **f}
    if not _text(merged.get("name"), 200):
        raise Refused("MISSING", "name is required: the customer's name as it goes on the invoice.")
    clean = {
        "name": _text(merged.get("name"), 200),
        "org_number": _text(merged.get("org_number"), 30),
        "vat_number": (_text(merged.get("vat_number"), 20) or "").replace(" ", "").upper() or None,
        "email": ", ".join(emails(merged.get("email"), "email")) or None,
        "cc": ", ".join(emails(merged.get("cc"), "cc")) or None,
        "address": _text(merged.get("address"), 200), "postal_code": _text(merged.get("postal_code"), 12),
        "city": _text(merged.get("city"), 60), "country": (_text(merged.get("country"), 2) or "SE").upper(),
        "contact": _text(merged.get("contact"), 100), "notes": _text(merged.get("notes"), 500),
        "language": merged.get("language") or "sv",
        "payment_terms_days": None,
    }
    if clean["vat_number"] and not re.fullmatch(r"[A-Z]{2}[0-9A-Z+*.]{2,13}", clean["vat_number"]):
        raise Refused("BAD_CUSTOMER", "vat_number is the country code and the number, e.g. SE556677889901 or DE123456789.")
    if clean["language"] not in ("sv", "en"):
        raise Refused("BAD_CUSTOMER", "language is sv or en: the invoice and its email are written in it.")
    if not re.fullmatch(r"[A-Z]{2}", clean["country"]):
        raise Refused("BAD_CUSTOMER", "country is a two-letter code, e.g. SE, NO, DE.")
    t = merged.get("payment_terms_days")
    if t not in (None, ""):
        try:
            clean["payment_terms_days"] = int(t)
        except (TypeError, ValueError):
            raise Refused("BAD_CUSTOMER", "payment_terms_days is a number of days.") from None
        if not 0 <= clean["payment_terms_days"] <= 365:
            raise Refused("BAD_CUSTOMER", "payment_terms_days is 0-365.")
    cols = list(clean)
    with book.tx() as db:
        if cid:
            db.execute(f"UPDATE customers SET {', '.join(c + '=?' for c in cols)}, updated_at=? WHERE id=?",
                       [clean[c] for c in cols] + [now_utc(), cid])
            book.note(db, by, "customer_updated", customer=cid, fields=sorted(f))
        else:
            cid = db.execute(f"INSERT INTO customers({', '.join(cols)}, created_by, created_at) VALUES ({', '.join('?' * len(cols))}, ?, ?)",
                             [clean[c] for c in cols] + [by, now_utc()]).lastrowid
            book.note(db, by, "customer_created", customer=cid, name=clean["name"])
    return customer(book, cid)


def set_customer_active(book, by, cid, active):
    customer(book, cid)
    with book.tx() as db:
        db.execute("UPDATE customers SET active=?, updated_at=? WHERE id=?", (1 if active else 0, now_utc(), cid))
        book.note(db, by, "customer_" + ("activated" if active else "deactivated"), customer=cid)
    return customer(book, cid)


# --- drafts ------------------------------------------------------------------------------------------

def invoice(book, iid):
    r = book.q1("SELECT * FROM invoices WHERE id=?", (iid,))
    if not r:
        raise Refused("NOT_FOUND", f"No invoice with id {iid}. manage_invoice action=list shows them; an issued one "
                      "can also be found by number.")
    return r


def find(book, a):
    """The invoice an agent means: invoice_id, or number (the issued invoice's number)."""
    if a.get("invoice_id") not in (None, ""):
        return invoice(book, int(a["invoice_id"]))
    if a.get("number") not in (None, ""):
        r = book.q1("SELECT * FROM invoices WHERE number=?", (int(a["number"]),))
        if not r:
            raise Refused("NOT_FOUND", f"No issued invoice number {a['number']}.")
        return r
    raise Refused("MISSING", "invoice_id (or number, for an issued invoice) is required.")


def clean_lines(book, lines, treatment):
    if not isinstance(lines, list) or not lines:
        raise Refused("BAD_LINES", "lines is a list of {description, quantity, unit, unit_price_cents, vat_rate}.")
    t = TREATMENTS[treatment]
    out = []
    for i, ln in enumerate(lines, 1):
        if not isinstance(ln, dict):
            raise Refused("BAD_LINES", f"line {i} is not an object.")
        desc = _text(ln.get("description"), 300)
        if not desc:
            raise Refused("BAD_LINES", f"line {i}: description is required (what was sold, as the customer reads it).")
        q = ln.get("quantity", 1)
        try:
            qm = round(float(q) * 1000)
        except (TypeError, ValueError):
            raise Refused("BAD_LINES", f"line {i}: quantity is a number, e.g. 1 or 7.5.") from None
        if qm == 0 or abs(float(q) * 1000 - qm) > 1e-6:
            raise Refused("BAD_LINES", f"line {i}: quantity is not 0 and has at most three decimals.")
        price = cents(ln.get("unit_price_cents"), f"line {i} unit_price_cents (net, excl. VAT, in öre)")
        if "account" in t:
            rate = 0
            if ln.get("vat_rate") not in (None, "", 0, "0"):
                raise Refused("BAD_LINES", f"line {i}: vat_treatment {treatment} carries no Swedish VAT; leave vat_rate out or 0.")
        else:
            try:
                rate = int(ln.get("vat_rate", 25))
            except (TypeError, ValueError):
                rate = -1
            if rate not in RATES:
                raise Refused("BAD_LINES", f"line {i}: vat_rate is 25, 12, 6 or 0.")
        acc = str(ln.get("account_code") or "").strip() or (t["account"] if "account" in t else t["accounts"][rate])
        a = book.need_account(acc)
        if a["type"] != "revenue":
            raise Refused("BAD_LINES", f"line {i}: account {acc} ({a['name']}) is not a revenue account (3xxx).")
        out.append({"description": desc, "quantity_milli": qm, "unit": _text(ln.get("unit"), 12),
                    "unit_price_cents": price, "vat_rate": rate, "account_code": acc,
                    "net_cents": (qm * price + (500 if qm * price >= 0 else -500)) // 1000})
    return out


def totals(lines):
    by_rate = {}
    for ln in lines:
        by_rate[ln["vat_rate"]] = by_rate.get(ln["vat_rate"], 0) + ln["net_cents"]
    vat = {r: vat_of(n, r) for r, n in by_rate.items() if r}
    net = sum(by_rate.values())
    return {"net_cents": net, "vat_cents": sum(vat.values()), "total_cents": net + sum(vat.values()),
            "by_rate": [{"vat_rate": r, "net_cents": n, "vat_cents": vat.get(r, 0)} for r, n in sorted(by_rate.items(), reverse=True)]}


def terms_of(book, cust):
    t = cust.get("payment_terms_days")
    return int(t) if t is not None else int(book.setting("payment_terms_days") or 30)


def save_draft(book, by, a, iid=None, kind="invoice", credit_of=None):
    """Create (iid None) or change a draft from the fields in a."""
    cur = dict(invoice(book, iid)) if iid else {}
    if cur and cur["status"] != "draft":
        raise Refused("ISSUED_IS_FINAL", f"Invoice {cur['number']} is issued and stays as it is. Credit it "
                      "(create_credit_note) and issue a new one.")
    cid = a.get("customer_id", cur.get("customer_id"))
    if cid in (None, ""):
        raise Refused("MISSING", "customer_id is required: find the customer with manage_customer action=list "
                      "search=..., or create one (action=create).")
    cust = customer(book, int(cid))
    if not cust["active"]:
        raise Refused("BAD_CUSTOMER", f"Customer {cust['name']} is deactivated; activate it first.")
    treatment = a.get("vat_treatment") or cur.get("vat_treatment") or "domestic"
    if treatment not in TREATMENTS:
        raise Refused("BAD_TREATMENT", "vat_treatment is one of: " + "; ".join(f"{k} ({v['what']})" for k, v in TREATMENTS.items()) + ".")
    if "lines" in a or not cur:
        lines = clean_lines(book, a.get("lines"), treatment)
    else:
        lines = clean_lines(book, [dict(r) | {"quantity": r["quantity_milli"] / 1000}
                                   for r in book.q("SELECT * FROM invoice_lines WHERE invoice_id=? ORDER BY position", (iid,))], treatment)
    inv_date = day(a["invoice_date"], "invoice_date") if a.get("invoice_date") else (cur.get("invoice_date") or book.today())
    deliv = day(a["delivery_date"], "delivery_date") if a.get("delivery_date") else cur.get("delivery_date")
    if a.get("due_date"):
        due = day(a["due_date"], "due_date")
    elif cur.get("due_date") and not a.get("invoice_date"):
        due = cur["due_date"]
    else:
        due = (date.fromisoformat(inv_date) + timedelta(days=terms_of(book, cust))).isoformat()
    if kind == "credit":
        due = None
    elif due < inv_date:
        raise Refused("BAD_DATE", "due_date is before invoice_date.")
    tot = totals(lines)
    if tot["total_cents"] <= 0:
        raise Refused("BAD_LINES", "The invoice adds up to nothing or less. A credit is a credit note (create_credit_note).")
    row = {"customer_id": cust["id"], "invoice_date": inv_date, "delivery_date": deliv, "due_date": due,
           "vat_treatment": treatment, "net_cents": tot["net_cents"], "vat_cents": tot["vat_cents"],
           "total_cents": tot["total_cents"], "currency": book.setting("currency") or "SEK"}
    for k, n in (("your_reference", 100), ("our_reference", 100), ("note", 1000), ("vat_note", 300)):
        row[k] = _text(a[k], n) if k in a else cur.get(k)
    with book.tx() as db:
        if iid:
            db.execute(f"UPDATE invoices SET {', '.join(k + '=?' for k in row)} WHERE id=? AND status='draft'",
                       list(row.values()) + [iid])
            db.execute("DELETE FROM invoice_lines WHERE invoice_id=?", (iid,))
            book.note(db, by, "invoice_draft_updated", invoice=iid)
        else:
            row |= {"kind": kind, "credit_of": credit_of, "created_by": by, "created_at": now_utc()}
            iid = db.execute(f"INSERT INTO invoices({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values())).lastrowid
            book.note(db, by, "credit_note_drafted" if kind == "credit" else "invoice_drafted", invoice=iid,
                      customer=cust["name"], total_cents=tot["total_cents"])
        for pos, ln in enumerate(lines, 1):
            db.execute("INSERT INTO invoice_lines(invoice_id, position, description, quantity_milli, unit, unit_price_cents, "
                       "vat_rate, account_code, net_cents) VALUES (?,?,?,?,?,?,?,?,?)",
                       (iid, pos, ln["description"], ln["quantity_milli"], ln["unit"], ln["unit_price_cents"],
                        ln["vat_rate"], ln["account_code"], ln["net_cents"]))
    return out(book, iid)


def delete_draft(book, by, iid):
    inv = invoice(book, iid)
    if inv["status"] != "draft":
        raise Refused("ISSUED_IS_FINAL", f"Invoice {inv['number']} is issued and stays. Credit it instead.")
    with book.tx() as db:
        db.execute("DELETE FROM invoice_lines WHERE invoice_id=?", (iid,))
        db.execute("DELETE FROM invoices WHERE id=?", (iid,))
        book.note(db, by, "invoice_draft_deleted", invoice=iid)
    return {"deleted": iid}


# --- issuing -----------------------------------------------------------------------------------------

def seller_of(book):
    s = book.settings()
    keys = ("company_name", "org_number", "vat_number", "address", "postal_code", "city", "country", "f_skatt",
            "registered_office", "legal_form", "bankgiro", "plusgiro", "iban", "bic", "invoice_email", "phone",
            "website", "late_interest")
    return {k: s.get(k) or "" for k in keys}


def buyer_of(cust):
    return {k: cust.get(k) or "" for k in ("name", "org_number", "vat_number", "address", "postal_code", "city",
                                           "country", "contact", "language", "email")}


def missing_for_issue(book, inv, cust, lines):
    s, miss = seller_of(book), []
    for k, what in (("company_name", "the company's name"), ("org_number", "organisation number"),
                    ("address", "the company's street address"), ("postal_code", "postal code"), ("city", "city")):
        if not s[k]:
            miss.append(f"setting {k} ({what})")
    taxed = any(ln["vat_rate"] for ln in lines) or TREATMENTS[inv["vat_treatment"]].get("buyer_vat")
    if taxed and not s["vat_number"]:
        miss.append("setting vat_number (momsregistreringsnummer, SE…01)")
    if s["legal_form"] == "AB" and not s["registered_office"]:
        miss.append("setting registered_office (styrelsens säte: an AB prints it on its invoices)")
    if inv["kind"] == "invoice" and not (s["bankgiro"] or s["plusgiro"] or s["iban"]):
        miss.append("setting bankgiro, plusgiro or iban (where the customer pays)")
    if not (cust.get("address") and cust.get("postal_code") and cust.get("city")):
        miss.append(f"customer {cust['id']}'s address, postal_code and city")
    if TREATMENTS[inv["vat_treatment"]].get("buyer_vat") and not cust.get("vat_number"):
        miss.append(f"customer {cust['id']}'s vat_number ({inv['vat_treatment']} needs the buyer's VAT number)")
    if inv["vat_treatment"] == "domestic" and any(ln["vat_rate"] == 0 for ln in lines) and not inv["vat_note"]:
        miss.append("vat_note: why the 0 % lines carry no VAT (the exemption the invoice must name)")
    return miss


def issue(book, by, iid):
    inv = invoice(book, iid)
    if inv["status"] != "draft":
        raise Refused("ALREADY_ISSUED", f"Invoice {inv['number']} is already issued.")
    cust = customer(book, inv["customer_id"])
    lines = [dict(r) for r in book.q("SELECT * FROM invoice_lines WHERE invoice_id=? ORDER BY position", (iid,))]
    miss = missing_for_issue(book, inv, cust, lines)
    if miss:
        raise Refused("MISSING_DETAILS", "An invoice must carry these, and they are missing: " + "; ".join(miss) +
                      ". Ask the person for the facts; set them with manage_book_settings and manage_customer.")
    orig = None
    if inv["kind"] == "credit":
        orig = invoice(book, inv["credit_of"])
        left = orig["total_cents"] - credited(book, orig["id"])
        if inv["total_cents"] > left:
            raise Refused("OVER_CREDIT", f"Invoice {orig['number']} has {kr(left)} left to credit; this credit note is {kr(inv['total_cents'])}.")
    book.check_open(inv["invoice_date"])
    fy = book.fy_of(inv["invoice_date"])
    last = book.q1("SELECT MAX(number) FROM invoices")[0]
    number = (last + 1) if last else int(book.setting("invoice_start_number") or 1)
    ocr = ocr_for(number) if inv["kind"] == "invoice" else None
    seller, buyer = seller_of(book), buyer_of(cust)
    tot = totals(lines)
    issued_at = now_utc()
    frozen = dict(inv) | {"number": number, "ocr": ocr, "status": "issued", "issued_at": issued_at}
    blob = render(frozen, lines, tot, seller, buyer, orig and dict(orig))
    sha = hashlib.sha256(blob).hexdigest()
    sign = -1 if inv["kind"] == "credit" else 1
    vlines = [{"account_code": RECEIVABLE, "debit_cents": sign * inv["total_cents"], "credit_cents": 0}]
    per_acc = {}
    for ln in lines:
        per_acc[ln["account_code"]] = per_acc.get(ln["account_code"], 0) + ln["net_cents"]
    vlines += [{"account_code": acc, "debit_cents": 0, "credit_cents": sign * n} for acc, n in per_acc.items()]
    vlines += [{"account_code": OUTPUT_VAT[r["vat_rate"]], "debit_cents": 0, "credit_cents": sign * r["vat_cents"]}
               for r in tot["by_rate"] if r["vat_cents"]]
    clean = book.clean_lines(vlines)
    what = "Kreditfaktura" if inv["kind"] == "credit" else "Kundfaktura"
    text = f"{what} {number} {cust['name']}" + (f" (krediterar {orig['number']})" if orig else "")
    link = LINK["public"](book.slug, iid) if LINK["public"] else None
    docs = [{"label": f"{'Kreditfaktura' if orig else 'Faktura'} {number}", "url": link, "ref": f"invoice:{number}", "sha256": sha}]
    with book.tx() as db:
        eid = book._insert_entry(db, by, text, inv["invoice_date"], fy, clean, INVOICE_SERIES, str(number),
                                 docs, True, "person" if by == "person" else "agent")
        db.execute("UPDATE invoices SET status='issued', number=?, ocr=?, seller=?, buyer=?, entry_id=?, pdf=?, pdf_sha256=?, "
                   "issued_by=?, issued_at=? WHERE id=? AND status='draft'",
                   (number, ocr, json.dumps(seller, ensure_ascii=False), json.dumps(buyer, ensure_ascii=False), eid, blob,
                    sha, by, issued_at, iid))
        book.note(db, by, "invoice_issued", eid, invoice=iid, number=number, total_cents=inv["total_cents"], kind=inv["kind"])
    return out(book, iid)


def credited(book, iid):
    return book.q1("SELECT COALESCE(SUM(total_cents), 0) FROM invoices WHERE credit_of=? AND kind='credit' AND status='issued'", (iid,))[0]


def credit_note(book, by, iid, lines=None, reason=None):
    orig = invoice(book, iid)
    if orig["kind"] != "invoice" or orig["status"] != "issued":
        raise Refused("NOT_CREDITABLE", "Only an issued invoice is credited. A draft is changed or deleted instead.")
    waiting = book.q1("SELECT id FROM invoices WHERE credit_of=? AND status='draft'", (iid,))
    if waiting:
        raise Refused("CREDIT_WAITING", f"A draft credit note (id {waiting[0]}) for this invoice already waits: issue or delete it.")
    left = orig["total_cents"] - credited(book, iid)
    if left <= 0:
        raise Refused("FULLY_CREDITED", f"Invoice {orig['number']} is already credited in full.")
    if not lines:
        if left != orig["total_cents"]:
            raise Refused("PARTLY_CREDITED", f"Invoice {orig['number']} is partly credited ({kr(left)} left): give the lines to credit.")
        lines = [dict(r) | {"quantity": r["quantity_milli"] / 1000}
                 for r in book.q("SELECT description, quantity_milli, unit, unit_price_cents, vat_rate, account_code "
                                 "FROM invoice_lines WHERE invoice_id=? ORDER BY position", (iid,))]
    a = {"customer_id": orig["customer_id"], "lines": lines, "vat_treatment": orig["vat_treatment"],
         "your_reference": orig["your_reference"], "our_reference": orig["our_reference"], "vat_note": orig["vat_note"],
         "note": _text(reason, 1000), "invoice_date": book.today()}
    return save_draft(book, by, a, kind="credit", credit_of=iid)


# --- payments ----------------------------------------------------------------------------------------

def paid(book, iid):
    return book.q1("SELECT COALESCE(SUM(amount_cents), 0) FROM invoice_payments WHERE invoice_id=?", (iid,))[0]


def record_payment(book, by, iid, amount_cents=None, paid_on=None, account_code=None, reference=None):
    inv = invoice(book, iid)
    if inv["status"] != "issued" or inv["kind"] != "invoice":
        raise Refused("NOT_PAYABLE", "A payment is recorded against an issued invoice (not a draft, not a credit note).")
    p = paid(book, iid)
    left = inv["total_cents"] - p - credited(book, iid)
    amount = left if amount_cents in (None, "") else cents(amount_cents, "amount_cents")
    if amount == 0:
        raise Refused("NOTHING_TO_PAY", f"Invoice {inv['number']} has nothing left to pay.")
    if amount > 0 and amount > max(left, 0):
        raise Refused("OVERPAYMENT", f"Invoice {inv['number']} has {kr(max(left, 0))} left to pay; {kr(amount)} is more. "
                      "Record what belongs to this invoice, and book the rest by itself.")
    if amount < 0 and -amount > p:
        raise Refused("BAD_AMOUNT", f"A negative amount undoes a payment or pays back a credit; at most {kr(p)} was paid.")
    d = day(paid_on, "paid_on") if paid_on else book.today()
    acc = book.need_account(account_code or "1930")["code"]
    book.check_open(d)
    fy = book.fy_of(d)
    cust = customer(book, inv["customer_id"])
    clean = book.clean_lines([{"account_code": acc, "debit_cents": amount}, {"account_code": RECEIVABLE, "credit_cents": amount}])
    text = (f"Inbetalning faktura {inv['number']} {cust['name']}" if amount > 0 else f"Återbetalning faktura {inv['number']} {cust['name']}")
    with book.tx() as db:
        eid = book._insert_entry(db, by, text, d, fy, clean, PAYMENT_SERIES, _text(reference, 200) or str(inv["number"]),
                                 [{"label": f"Faktura {inv['number']}", "url": None, "ref": f"invoice:{inv['number']}", "sha256": None}],
                                 True, "person" if by == "person" else "agent")
        db.execute("INSERT INTO invoice_payments(invoice_id, paid_on, amount_cents, account_code, reference, entry_id, by, at) "
                   "VALUES (?,?,?,?,?,?,?,?)", (iid, d, amount, acc, _text(reference, 200), eid, by, now_utc()))
        book.note(db, by, "invoice_payment", eid, invoice=iid, number=inv["number"], amount_cents=amount)
    return out(book, iid)


# --- reading -----------------------------------------------------------------------------------------

def _row(book, r, today):
    d = {k: r[k] for k in ("id", "kind", "number", "status", "customer_id", "credit_of", "invoice_date", "due_date",
                           "net_cents", "vat_cents", "total_cents", "ocr", "sent_at", "reminders")}
    d["customer"] = r["customer_name"]
    if r["status"] == "issued" and r["kind"] == "invoice":
        d["paid_cents"], d["credited_cents"] = r["paid"], r["credited"]
        d["outstanding_cents"] = r["total_cents"] - r["paid"] - r["credited"]
        d["overdue_days"] = max(0, (date.fromisoformat(today) - date.fromisoformat(r["due_date"])).days) if d["outstanding_cents"] > 0 else 0
        d["state"] = ("credited" if r["credited"] >= r["total_cents"] else "paid" if d["outstanding_cents"] <= 0
                      else "overdue" if d["overdue_days"] else "partly_paid" if r["paid"] else "unpaid")
    else:
        d["outstanding_cents"] = 0
        d["state"] = "draft" if r["status"] == "draft" else "credit_note"
    d["waiting_to_send"] = bool(r["send_request"])
    return d


def invoice_rows(book, status=None, customer_id=None, search=None, date_from=None, date_to=None, limit=50, offset=0, today=None):
    today = today or book.today()
    sql = ("SELECT i.*, c.name AS customer_name, "
           "(SELECT COALESCE(SUM(amount_cents),0) FROM invoice_payments p WHERE p.invoice_id=i.id) AS paid, "
           "(SELECT COALESCE(SUM(total_cents),0) FROM invoices k WHERE k.credit_of=i.id AND k.kind='credit' AND k.status='issued') AS credited "
           "FROM invoices i JOIN customers c ON c.id=i.customer_id")
    where, args = [], []
    if customer_id:
        where.append("i.customer_id=?")
        args.append(int(customer_id))
    if search:
        where.append("(c.name LIKE ? OR CAST(i.number AS TEXT)=? OR i.your_reference LIKE ? OR i.ocr=?)")
        args += [f"%{search}%", str(search), f"%{search}%", str(search)]
    if date_from:
        where.append("i.invoice_date>=?")
        args.append(day(date_from, "date_from"))
    if date_to:
        where.append("i.invoice_date<=?")
        args.append(day(date_to, "date_to"))
    if status == "draft":
        where.append("i.status='draft'")
    elif status == "credit":
        where.append("i.kind='credit'")
    elif status in ("unpaid", "overdue", "paid", "to_send"):
        where.append("i.status='issued'")
    rows = [_row(book, r, today) for r in book.q(sql + (" WHERE " + " AND ".join(where) if where else "") +
                                                 " ORDER BY COALESCE(i.number, 1e12) DESC, i.id DESC", args)]
    if status == "unpaid":
        rows = [r for r in rows if r["outstanding_cents"] > 0]
    elif status == "overdue":
        rows = [r for r in rows if r.get("overdue_days")]
    elif status == "paid":
        rows = [r for r in rows if r["state"] in ("paid", "credited")]
    elif status == "to_send":
        rows = [r for r in rows if r["waiting_to_send"] or (not r["sent_at"] and r["state"] != "credited")]
    lim = max(1, min(int(limit or 50), 1000))
    return len(rows), rows[int(offset or 0):int(offset or 0) + lim]


def out(book, iid):
    inv = invoice(book, iid)
    today = book.today()
    r = book.q1("SELECT i.*, c.name AS customer_name, "
                "(SELECT COALESCE(SUM(amount_cents),0) FROM invoice_payments p WHERE p.invoice_id=i.id) AS paid, "
                "(SELECT COALESCE(SUM(total_cents),0) FROM invoices k WHERE k.credit_of=i.id AND k.kind='credit' AND k.status='issued') AS credited "
                "FROM invoices i JOIN customers c ON c.id=i.customer_id WHERE i.id=?", (iid,))
    d = _row(book, r, today)
    lines = [dict(x) for x in book.q("SELECT * FROM invoice_lines WHERE invoice_id=? ORDER BY position", (iid,))]
    d |= {k: inv[k] for k in ("delivery_date", "vat_treatment", "your_reference", "our_reference", "note", "vat_note",
                              "currency", "created_by", "created_at", "issued_by", "issued_at", "pdf_sha256")}
    d["lines"] = [{"description": x["description"], "quantity": x["quantity_milli"] / 1000, "unit": x["unit"],
                   "unit_price_cents": x["unit_price_cents"], "vat_rate": x["vat_rate"], "account_code": x["account_code"],
                   "net_cents": x["net_cents"]} for x in lines]
    d["vat_by_rate"] = totals(lines)["by_rate"] if lines else []
    d["customer"] = customer(book, inv["customer_id"])
    if inv["entry_id"]:
        e = book.entry(inv["entry_id"])
        d["verification"] = {"id": e["id"], "voucher": f"{e['series']}{e['number']}"}
    d["payments"] = [dict(p) | {"voucher": _voucher(book, p["entry_id"])} for p in
                     book.q("SELECT id, paid_on, amount_cents, account_code, reference, entry_id, by, at FROM invoice_payments "
                            "WHERE invoice_id=? ORDER BY id", (iid,))]
    d["sends"] = [dict(s) for s in book.q("SELECT kind, channel, recipients, subject, prepared_by, sent_by, at, note "
                                          "FROM invoice_sends WHERE invoice_id=? ORDER BY id", (iid,))]
    if inv["send_request"]:
        d["send_request"] = json.loads(inv["send_request"])
    d["credit_notes"] = [{"id": c[0], "number": c[1], "status": c[2], "total_cents": c[3]} for c in
                         book.q("SELECT id, number, status, total_cents FROM invoices WHERE credit_of=? ORDER BY id", (iid,))]
    if inv["credit_of"]:
        o = invoice(book, inv["credit_of"])
        d["credits"] = {"id": o["id"], "number": o["number"]}
    if inv["status"] == "issued" and LINK["public"]:
        d["pdf_link"] = LINK["public"](book.slug, iid)
    elif inv["status"] == "draft" and LINK["preview"]:
        d["preview_link"] = LINK["preview"](book.slug, iid)
    return d


def _voucher(book, eid):
    if not eid:
        return None
    e = book.entry(eid)
    return f"{e['series']}{e['number']}"


def pdf_of(book, iid):
    """(bytes, file name): the frozen PDF of an issued invoice, or a DRAFT rendering of a draft."""
    inv = invoice(book, iid)
    lines = [dict(r) for r in book.q("SELECT * FROM invoice_lines WHERE invoice_id=? ORDER BY position", (iid,))]
    if inv["status"] == "issued":
        name = ("kreditfaktura" if inv["kind"] == "credit" else "faktura") + f"-{inv['number']}.pdf"
        return inv["pdf"], name
    orig = dict(invoice(book, inv["credit_of"])) if inv["credit_of"] else None
    blob = render(dict(inv), lines, totals(lines), seller_of(book), buyer_of(customer(book, inv["customer_id"])), orig)
    return blob, f"utkast-{iid}.pdf"


def overdue(book, as_of=None):
    today = day(as_of, "as_of") if as_of else book.today()
    _, rows = invoice_rows(book, status="overdue", limit=1000, today=today)
    for r in rows:
        r["reminders_sent"] = r.pop("reminders")
    return {"as_of": today, "count": len(rows), "outstanding_cents": sum(r["outstanding_cents"] for r in rows),
            "invoices": sorted(rows, key=lambda r: -r["overdue_days"])}


def aging(book, as_of=None):
    today = day(as_of, "as_of") if as_of else book.today()
    _, rows = invoice_rows(book, status="unpaid", limit=1000, today=today)
    buckets = ("current", "1_30", "31_60", "61_90", "over_90")
    per = {}
    for r in rows:
        n = r.get("overdue_days") or 0
        b = buckets[0] if n == 0 else buckets[1] if n <= 30 else buckets[2] if n <= 60 else buckets[3] if n <= 90 else buckets[4]
        c = per.setdefault(r["customer_id"], {"customer_id": r["customer_id"], "customer": r["customer"],
                                              **{k: 0 for k in buckets}, "total": 0, "invoices": []})
        c[b] += r["outstanding_cents"]
        c["total"] += r["outstanding_cents"]
        c["invoices"].append(r["number"])
    rows = sorted(per.values(), key=lambda c: -c["total"])
    return {"as_of": today, "unit": "öre", "customers": rows,
            "totals": {k: sum(c[k] for c in rows) for k in (*buckets, "total")},
            "ledger_1510_cents": _ledger_receivable(book, today)}


def _ledger_receivable(book, today):
    """1510 in the ledger, to see that it agrees with the invoices (an opening balance or manual entries can differ)."""
    fy = book.fy_of(today)
    fy_from, _ = book.fy_range(fy)
    ob, _ = book.opening(fy)
    r = book.q1("SELECT COALESCE(SUM(l.debit_cents - l.credit_cents), 0) FROM lines l JOIN entries e ON e.id=l.entry_id "
                "WHERE e.status='posted' AND l.account_code=? AND e.entry_date BETWEEN ? AND ?", (RECEIVABLE, fy_from, today))[0]
    return ob.get(RECEIVABLE, 0) + r


# --- sending -----------------------------------------------------------------------------------------

def mail_text(book, inv, kind, message, lang, link):
    s, n = seller_of(book), inv["number"]
    due, total = inv["due_date"], inv["total_cents"] - paid(book, inv["id"]) - credited(book, inv["id"])
    company = s["company_name"]
    pay = [x for x in ((s["bankgiro"] and ("Bankgiro " + s["bankgiro"])), (s["plusgiro"] and ("Plusgiro " + s["plusgiro"])),
                       (s["iban"] and ("IBAN " + s["iban"] + (" · BIC " + s["bic"] if s["bic"] else "")))) if x]
    if lang == "en":
        what = "Credit note" if inv["kind"] == "credit" else "Invoice"
        subject = (f"Reminder: invoice {n} from {company}" if kind == "reminder" else f"{what} {n} from {company}")
        facts = ([f"{what} {n}"] + ([f"Amount due: {money(total, 'en')} {inv['currency']}", f"Due date: {due}",
                                     f"Payment reference (OCR): {inv['ocr']}"] + pay if inv["kind"] == "invoice" else
                                    [f"Credited: {money(inv['total_cents'], 'en')} {inv['currency']}"]))
        tail = ["", f"The {what.lower()} is attached as a PDF" + (f" and can also be opened here: {link}" if link else ".")]
        if kind == "reminder":
            facts.insert(0, f"We have not yet received payment for invoice {n}, due {due}. If you have already paid, please disregard this reminder.")
    else:
        what = "Kreditfaktura" if inv["kind"] == "credit" else "Faktura"
        subject = (f"Påminnelse: faktura {n} från {company}" if kind == "reminder" else f"{what} {n} från {company}")
        facts = ([f"{what} {n}"] + ([f"Att betala: {money(total)} {'kr' if inv['currency'] == 'SEK' else inv['currency']}",
                                     f"Förfallodatum: {due}", f"OCR-nummer: {inv['ocr']}"] + pay if inv["kind"] == "invoice" else
                                    [f"Krediteras: {money(inv['total_cents'])} kr"]))
        tail = ["", f"{what}n finns som PDF i bilagan" + (f" och kan också öppnas här: {link}" if link else ".")]
        if kind == "reminder":
            facts.insert(0, f"Vi har ännu inte fått betalt för faktura {n} som förföll {due}. Har du redan betalat kan du bortse från påminnelsen.")
    body = ((str(message).strip() + "\n\n") if message else "") + "\n".join(facts) + "\n".join(tail)
    sig = "\n\n" + "\n".join(x for x in (company, s["invoice_email"], s["phone"], s["website"]) if x)
    return subject, body + sig


def send(book, by, iid, to=None, cc=None, subject=None, message=None, kind="invoice", held=False):
    """Send now (by the person, or an agent allowed to), or, held, leave the prepared email for the person."""
    inv = invoice(book, iid)
    if inv["status"] != "issued":
        raise Refused("NOT_ISSUED", "Issue the invoice first (manage_invoice action=issue): only an issued invoice has a "
                      "number and a final PDF to send.")
    if kind not in ("invoice", "reminder"):
        raise Refused("BAD_KIND", "kind is invoice or reminder.")
    cust = customer(book, inv["customer_id"])
    req = json.loads(inv["send_request"]) if inv["send_request"] else {}
    to_list = emails(to, "to") or emails(req.get("to"), "to") or emails(cust.get("email"), "customer email")
    cc_list = emails(cc, "cc") if cc is not None else (emails(req.get("cc"), "cc") if req else emails(cust.get("cc"), "cc"))
    if not to_list:
        raise Refused("NO_RECIPIENT", f"Customer {cust['name']} has no email: give to, or set the customer's email (manage_customer).")
    message = message if message is not None else req.get("message")
    kind = req.get("kind", kind) if req and kind == "invoice" else kind
    lang = cust.get("language") or "sv"
    link = LINK["public"](book.slug, iid) if LINK["public"] else None
    subj, body = mail_text(book, inv, kind, message, lang, link)
    subj = _text(subject, 200) or _text(req.get("subject"), 200) or subj
    if held:
        request = {"to": to_list, "cc": cc_list, "subject": subj, "message": _text(message, 4000), "kind": kind,
                   "prepared_by": by, "at": now_utc()}
        with book.tx() as db:
            db.execute("UPDATE invoices SET send_request=? WHERE id=?", (json.dumps(request, ensure_ascii=False), iid))
            book.note(db, by, "invoice_send_prepared", invoice=iid, number=inv["number"], kind=kind)
        return out(book, iid) | {"waiting_for": "the person to send it on the book page (this book lets agents prepare "
                                                 "emails, and the person sends them)"}
    seller = seller_of(book)
    blob, name = pdf_of(book, iid)
    message_id = mailer.send(book.slug, from_name=seller["company_name"], reply_to=seller["invoice_email"] or None,
                             to=to_list, cc=cc_list, bcc=[seller["invoice_email"]] if seller["invoice_email"] else [],
                             subject=subj, text=body, attachment=(name, blob))
    with book.tx() as db:
        db.execute("INSERT INTO invoice_sends(invoice_id, kind, channel, recipients, subject, message_id, prepared_by, sent_by, at) "
                   "VALUES (?,?,?,?,?,?,?,?,?)", (iid, kind, "email", len(to_list) + len(cc_list), subj, message_id,
                                                  req.get("prepared_by"), by, now_utc()))
        db.execute("UPDATE invoices SET send_request=NULL, sent_at=COALESCE(sent_at, ?), reminders=reminders+? WHERE id=?",
                   (now_utc(), 1 if kind == "reminder" else 0, iid))
        book.note(db, by, "invoice_sent", invoice=iid, number=inv["number"], kind=kind, recipients=len(to_list) + len(cc_list))
    return out(book, iid) | {"sent": {"recipients": len(to_list) + len(cc_list), "kind": kind}}


def mark_sent(book, by, iid, note=None, kind="invoice"):
    inv = invoice(book, iid)
    if inv["status"] != "issued":
        raise Refused("NOT_ISSUED", "Only an issued invoice is sent.")
    with book.tx() as db:
        db.execute("INSERT INTO invoice_sends(invoice_id, kind, channel, recipients, sent_by, at, note) VALUES (?,?,?,?,?,?,?)",
                   (iid, kind, "other", 0, by, now_utc(), _text(note, 300)))
        db.execute("UPDATE invoices SET send_request=NULL, sent_at=COALESCE(sent_at, ?), reminders=reminders+? WHERE id=?",
                   (now_utc(), 1 if kind == "reminder" else 0, iid))
        book.note(db, by, "invoice_marked_sent", invoice=iid, number=inv["number"], kind=kind)
    return out(book, iid)


def cancel_request(book, by, iid):
    with book.tx() as db:
        db.execute("UPDATE invoices SET send_request=NULL WHERE id=?", (iid,))
        book.note(db, by, "invoice_send_cancelled", invoice=iid)
    return out(book, iid)


def reminders_due(book, today=None):
    today = today or book.today()
    steps = [int(x) for x in (book.setting("reminder_days") or "").split(",") if x.strip()]
    due = []
    for r in overdue(book, today)["invoices"]:
        n = r["reminders_sent"]
        if n < len(steps) and r["overdue_days"] >= steps[n]:
            due.append(r | {"reminder": n + 1})
    return steps, due


def dunning(book, by, dry_run=True, held=False):
    steps, due = reminders_due(book)
    if not steps:
        return {"reminder_days": [], "due": [], "note": "reminder_days is empty: this book sends no reminders."}
    result = {"reminder_days": steps, "due": [{"number": r["number"], "customer": r["customer"], "overdue_days": r["overdue_days"],
                                               "outstanding_cents": r["outstanding_cents"], "reminder": r["reminder"]} for r in due]}
    if dry_run or not due:
        return result | {"dry_run": True, "note": "Nothing sent. Run with dry_run=false to send (or prepare) these reminders."
                         if due else "No reminder is due."}
    done, failed = [], []
    for r in due:
        try:
            send(book, by, r["id"], kind="reminder", held=held)
            done.append(r["number"])
        except Refused as e:
            failed.append({"number": r["number"], "error": str(e)})
    return result | {"dry_run": False, ("prepared" if held else "sent"): done, **({"failed": failed} if failed else {})}


# --- the PDF -----------------------------------------------------------------------------------------

T = {
    "sv": {"invoice": "FAKTURA", "credit": "KREDITFAKTURA", "number": "Fakturanummer", "date": "Fakturadatum",
           "due": "Förfallodatum", "ocr": "OCR-nummer", "credits": "Krediterar faktura", "bill_to": "Kund",
           "your_ref": "Er referens", "our_ref": "Vår referens", "delivery": "Leveransdatum", "terms": "Betalningsvillkor",
           "days": "{} dagar netto", "desc": "Beskrivning", "qty": "Antal", "price": "À-pris", "vat": "Moms",
           "amount": "Belopp", "net": "Summa exkl. moms", "vat_rate": "Moms {} %", "to_pay": "Att betala",
           "credited": "Att kreditera", "pay_to": "Betala till", "pay_by": "senast", "use_ocr": "Ange OCR-nummer vid betalning",
           "org": "Org.nr", "vatno": "Momsreg.nr", "fskatt": "Godkänd för F-skatt", "seat": "Styrelsens säte",
           "page": "Sida {} av {}", "draft": "UTKAST", "buyer_vat": "Momsreg.nr", "cur": "kr", "contact": "Kontakt",
           "payment": "Betalning", "continued": "forts."},
    "en": {"invoice": "INVOICE", "credit": "CREDIT NOTE", "number": "Invoice number", "date": "Invoice date",
           "due": "Due date", "ocr": "Payment reference (OCR)", "credits": "Credits invoice", "bill_to": "Bill to",
           "your_ref": "Your reference", "our_ref": "Our reference", "delivery": "Delivery date", "terms": "Payment terms",
           "days": "{} days net", "desc": "Description", "qty": "Qty", "price": "Unit price", "vat": "VAT",
           "amount": "Amount", "net": "Subtotal excl. VAT", "vat_rate": "VAT {} %", "to_pay": "Total due",
           "credited": "Amount credited", "pay_to": "Pay to", "pay_by": "by", "use_ocr": "Quote the payment reference (OCR)",
           "org": "Reg. no", "vatno": "VAT no", "fskatt": "Approved for F-tax", "seat": "Registered office",
           "page": "Page {} of {}", "draft": "DRAFT", "buyer_vat": "VAT no", "cur": "SEK", "contact": "Contact",
           "payment": "Payment", "continued": "cont."},
}
ACCENT, INK, GREY, LIGHT, RULE = "#1f5f4a", (0.11, 0.13, 0.12), (0.42, 0.45, 0.44), "#eef4f1", (0.82, 0.85, 0.83)
LEFT, RIGHT, FOOT = 48, 547, 760


def render(inv, lines, tot, seller, buyer, orig=None):
    lang = buyer.get("language") if buyer.get("language") in T else "sv"
    t = T[lang]
    cur = t["cur"] if inv.get("currency", "SEK") == "SEK" else inv["currency"]
    credit = inv["kind"] == "credit"
    draft = inv.get("status") != "issued"
    doc = pdf.Pdf(title=f"{t['credit' if credit else 'invoice'].title()} {inv.get('number') or ''}".strip(),
                  author=seller.get("company_name") or "")

    def header(first):
        if draft:
            doc.watermark(t["draft"])
        doc.text(LEFT, 62, seller.get("company_name") or "", 17, True, ACCENT)
        y = 78
        for ln in (seller.get("address"), " ".join(x for x in (seller.get("postal_code"), seller.get("city")) if x)):
            if ln:
                doc.text(LEFT, y, ln, 8.5, color=GREY)
                y += 11
        doc.text(RIGHT, 62, t["credit" if credit else "invoice"], 18, True, INK, "right")
        meta = [(t["number"], str(inv.get("number") or "—")), (t["date"], inv["invoice_date"])]
        if not credit:
            meta += [(t["due"], inv.get("due_date") or ""), (t["ocr"], inv.get("ocr") or "—")]
        elif orig:
            meta.append((t["credits"], str(orig.get("number") or "")))
        y = 84
        for k, v in meta:
            doc.text(372, y, k, 8.5, color=GREY)
            doc.text(RIGHT, y, v, 9.5, k in (t["number"], t["ocr"]), INK, "right")
            y += 13
        return 150 if first else 120

    def footer(n, total):
        doc.line(LEFT, FOOT, RIGHT, FOOT, 0.6, RULE)
        cols = [
            [seller.get("company_name"), seller.get("address"), " ".join(x for x in (seller.get("postal_code"), seller.get("city")) if x)],
            [seller.get("phone"), seller.get("invoice_email"), seller.get("website")],
            [seller.get("org_number") and f"{t['org']} {seller['org_number']}", seller.get("vat_number") and f"{t['vatno']} {seller['vat_number']}",
             t["fskatt"] if seller.get("f_skatt") == "yes" else None,
             seller.get("legal_form") == "AB" and seller.get("registered_office") and f"{t['seat']} {seller['registered_office']}"],
            [seller.get("bankgiro") and f"Bankgiro {seller['bankgiro']}", seller.get("plusgiro") and f"Plusgiro {seller['plusgiro']}",
             seller.get("iban") and f"IBAN {seller['iban']}", seller.get("bic") and f"BIC {seller['bic']}"],
        ]
        for i, col in enumerate(cols):
            y = FOOT + 13
            for ln in col:
                if ln:
                    doc.text(LEFT + i * 128, y, ln, 7.2, color=GREY)
                    y += 9.5
        doc.text(RIGHT, 815, t["page"].format(n, total), 7.2, color=GREY, align="right")

    y = header(True)
    # who pays, and the terms
    doc.text(LEFT, y, t["bill_to"], 8, color=GREY)
    by = y + 15
    doc.text(LEFT, by, buyer.get("name") or "", 11, True, INK)
    by += 14
    for ln in (buyer.get("contact") and buyer["contact"], buyer.get("address"),
               " ".join(x for x in (buyer.get("postal_code"), buyer.get("city")) if x),
               buyer.get("country") not in (None, "", "SE") and buyer["country"],
               buyer.get("org_number") and f"{t['org']} {buyer['org_number']}",
               buyer.get("vat_number") and f"{t['buyer_vat']} {buyer['vat_number']}"):
        if ln:
            doc.text(LEFT, by, ln, 9.5, color=INK)
            by += 12.5
    ry = y
    terms = None
    if not credit and inv.get("due_date"):
        terms = t["days"].format((date.fromisoformat(inv["due_date"]) - date.fromisoformat(inv["invoice_date"])).days)
    for k, v in ((t["your_ref"], inv.get("your_reference")), (t["our_ref"], inv.get("our_reference")),
                 (t["delivery"], inv.get("delivery_date")), (t["terms"], terms)):
        if v:
            doc.text(372, ry, k, 8.5, color=GREY)
            doc.text(RIGHT, ry, v, 9.5, color=INK, align="right")
            ry += 13
    y = max(by, ry) + 22

    cols = {"qty": 352, "price": 432, "vat": 476, "amount": RIGHT}

    def table_head(y):
        doc.rect(LEFT, y, RIGHT - LEFT, 20, LIGHT)
        doc.text(LEFT + 8, y + 13.5, t["desc"], 8.5, True, ACCENT)
        for k in ("qty", "price", "vat", "amount"):
            doc.text(cols[k] - (8 if k == "amount" else 0), y + 13.5, t[k], 8.5, True, ACCENT, "right")
        return y + 35

    y = table_head(y)
    for ln in lines:
        desc = pdf.wrap(ln["description"], 262, 9.5)
        need = 13 * len(desc) + 8
        if y + need > FOOT - 20:
            doc.new_page()
            y = table_head(header(False))
        doc.text(LEFT + 8, y, desc[0], 9.5, color=INK)
        q = qty_text(ln["quantity_milli"], lang) + (f" {ln['unit']}" if ln.get("unit") else "")
        doc.text(cols["qty"], y, q, 9.5, color=INK, align="right")
        doc.text(cols["price"], y, money(ln["unit_price_cents"], lang), 9.5, color=INK, align="right")
        doc.text(cols["vat"], y, f"{ln['vat_rate']} %", 9.5, color=GREY, align="right")
        doc.text(cols["amount"] - 8, y, money(ln["net_cents"], lang), 9.5, color=INK, align="right")
        for extra in desc[1:]:
            y += 13
            doc.text(LEFT + 8, y, extra, 9.5, color=INK)
        y += 9
        doc.line(LEFT, y, RIGHT, y, 0.4, RULE)
        y += 13

    # totals
    rows = [(t["net"], tot["net_cents"])] + [(t["vat_rate"].format(r["vat_rate"]), r["vat_cents"]) for r in tot["by_rate"] if r["vat_rate"]]
    if y + 18 * len(rows) + 60 > FOOT - 20:
        doc.new_page()
        y = header(False)
    y += 4
    for k, v in rows:
        doc.text(432, y, k, 9.5, color=GREY, align="right")
        doc.text(RIGHT - 8, y, money(v, lang), 9.5, color=INK, align="right")
        y += 15
    doc.line(330, y - 6, RIGHT, y - 6, 0.8, ACCENT)
    y += 10
    doc.text(432, y, t["credited" if credit else "to_pay"], 11, True, INK, "right")
    doc.text(RIGHT - 8, y, f"{money(tot['total_cents'], lang)} {cur}", 13, True, ACCENT, "right")
    y += 30

    notes = [x for x in (inv.get("vat_note") or (TREATMENTS.get(inv.get("vat_treatment"), {}).get(lang)), inv.get("note"),
                         None if credit else seller.get("late_interest")) if x]
    if not credit and (seller.get("bankgiro") or seller.get("plusgiro") or seller.get("iban")):
        if y + 70 > FOOT - 20:
            doc.new_page()
            y = header(False)
        doc.rect(LEFT, y, RIGHT - LEFT, 56, LIGHT)
        doc.text(LEFT + 12, y + 17, t["payment"], 8.5, True, ACCENT)
        how = seller.get("bankgiro") and f"Bankgiro {seller['bankgiro']}" or seller.get("plusgiro") and f"Plusgiro {seller['plusgiro']}" \
            or f"IBAN {seller.get('iban')}" + (f" · BIC {seller['bic']}" if seller.get("bic") else "")
        doc.text(LEFT + 12, y + 33, f"{t['pay_to']} {how}", 10.5, True, INK)
        doc.text(LEFT + 12, y + 47, f"{t['use_ocr']}: {inv.get('ocr') or '—'}", 8.5, color=GREY)
        doc.text(RIGHT - 12, y + 33, f"{money(tot['total_cents'], lang)} {cur}", 10.5, True, INK, "right")
        doc.text(RIGHT - 12, y + 47, f"{t['pay_by']} {inv.get('due_date') or ''}", 8.5, color=GREY, align="right")
        y += 74
    for n in notes:
        for ln in pdf.wrap(n, RIGHT - LEFT, 8.5):
            if y > FOOT - 16:
                doc.new_page()
                y = header(False)
            doc.text(LEFT, y, ln, 8.5, color=GREY)
            y += 11.5
        y += 3

    total_pages = len(doc.pages)
    for i, ops in enumerate(doc.pages, 1):
        doc.ops = ops
        footer(i, total_pages)
    when = re.sub(r"\D", "", inv.get("issued_at") or "")[:14] or None
    return doc.render(when)
