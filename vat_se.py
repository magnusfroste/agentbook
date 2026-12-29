"""Sweden: the VAT return (momsdeklaration, SKV 4700) and the filing calendar.

The box map is the same as FlowWink's (supabase/functions/_shared/locale/se-vat-boxes.ts). A new book
gets it as data in its tax_boxes table, so a company whose chart books VAT to other accounts can point
them at their box. Verify the map with an accountant before filing.
"""
from datetime import date, timedelta

from ledger import Refused, add_months, day, last_day, month_end

BOXES = [
    {"code": "05", "label": "Momspliktig försäljning ex moms", "kind": "base_from_vat",
     "derive_from": [("10", 0.25), ("11", 0.12), ("12", 0.06)]},
    {"code": "20", "label": "Inköp av varor från annat EU-land", "kind": "base_debit", "accounts": ["4515", "4516", "4517", "4518", "4075", "4076", "4077", "4078"]},
    {"code": "21", "label": "Inköp av tjänster från annat EU-land enligt huvudregeln", "kind": "base_debit",
     "accounts": ["4535", "4536", "4537", "4538"]},
    {"code": "22", "label": "Inköp av tjänster från land utanför EU", "kind": "base_debit", "accounts": ["4531", "4532", "4533", "4534"]},
    {"code": "23", "label": "Inköp av varor i Sverige som köparen är skattskyldig för", "kind": "base_debit",
     "accounts": ["4415", "4416", "4417", "4065", "4066", "4067"]},
    {"code": "24", "label": "Övriga inköp av tjänster", "kind": "base_debit", "accounts": ["4425", "4426", "4427"]},
    {"code": "50", "label": "Beskattningsunderlag vid import", "kind": "base_debit", "accounts": ["4545", "4546", "4547", "4085", "4086", "4087"]},
    {"code": "35", "label": "Försäljning av varor till annat EU-land", "kind": "base_credit", "accounts": ["3106", "3108"]},
    {"code": "36", "label": "Försäljning av varor utanför EU", "kind": "base_credit", "accounts": ["3105"]},
    {"code": "39", "label": "Försäljning av tjänster till näringsidkare i annat EU-land enligt huvudregeln",
     "kind": "base_credit", "accounts": ["3308"]},
    {"code": "40", "label": "Övrig försäljning av tjänster omsatta utanför Sverige", "kind": "base_credit",
     "accounts": ["3305", "3306"]},
    {"code": "41", "label": "Försäljning när köparen är skattskyldig i Sverige", "kind": "base_credit", "accounts": ["3231"]},
    {"code": "42", "label": "Övrig försäljning m.m.", "kind": "base_credit", "accounts": ["3004", "3911", "3912"]},
    {"code": "10", "label": "Utgående moms 25%", "kind": "output_vat",
     "accounts": ["2610", "2611", "2612", "2613", "2616", "2617", "2618", "2619"]},
    {"code": "11", "label": "Utgående moms 12%", "kind": "output_vat",
     "accounts": ["2620", "2621", "2622", "2623", "2626", "2627", "2628", "2629"]},
    {"code": "12", "label": "Utgående moms 6%", "kind": "output_vat",
     "accounts": ["2630", "2631", "2632", "2633", "2636", "2637", "2638", "2639"]},
    {"code": "30", "label": "Utgående moms 25% på inköp i ruta 20–24", "kind": "output_vat", "accounts": ["2614"]},
    {"code": "31", "label": "Utgående moms 12% på inköp i ruta 20–24", "kind": "output_vat", "accounts": ["2624"]},
    {"code": "32", "label": "Utgående moms 6% på inköp i ruta 20–24", "kind": "output_vat", "accounts": ["2634"]},
    {"code": "60", "label": "Utgående moms 25% på import (ruta 50)", "kind": "output_vat", "accounts": ["2615"]},
    {"code": "61", "label": "Utgående moms 12% på import (ruta 50)", "kind": "output_vat", "accounts": ["2625"]},
    {"code": "62", "label": "Utgående moms 6% på import (ruta 50)", "kind": "output_vat", "accounts": ["2635"]},
    {"code": "48", "label": "Ingående moms att dra av", "kind": "input_vat",
     "accounts": ["2640", "2641", "2642", "2643", "2644", "2645", "2646", "2647", "2648", "2649"]},
    {"code": "49", "label": "Moms att betala (+) / få tillbaka (−)", "kind": "computed",
     "formula": {"10": 1, "11": 1, "12": 1, "30": 1, "31": 1, "32": 1, "60": 1, "61": 1, "62": 1, "48": -1}},
]
BOX_CODES = [b["code"] for b in BOXES]
MAPPABLE = [b["code"] for b in BOXES if "accounts" in b]
# Rows of earlier maps that put an account in the wrong box, moved in books made with them: export (v2), and
# import VAT, which has its own boxes 60–62 since 2015, not 30–32 with reverse charge (v3).
MAP_FIXES = [("35", "3105", "36"), ("41", "3305", "40"), ("41", "3306", "40"),
             ("30", "2615", "60"), ("31", "2625", "61"), ("32", "2635", "62")]
MAP_VERSION = "5"  # 4: momsfri hyra och arrende (3911, 3912) in box 42; 5: BAS 2026's handelsvaror (406x, 407x, 408x)
OUTPUT = ("10", "11", "12", "30", "31", "32", "60", "61", "62")
SETTLEMENT = "2650"  # Redovisningskonto för moms: where the return is settled, never a box


def period(args, book=None):
    """(from, to) from {from,to} | {year,quarter} | {year,month} | {year} | {period:'YYYY-MM'}."""
    a = {k: args.get(k, args.get("p_" + k)) for k in ("from", "to", "year", "month", "quarter", "period")}
    if a["from"] and a["to"]:
        frm, to = day(a["from"], "from"), day(a["to"], "to")
        if to < frm:
            raise Refused("BAD_PERIOD", "to is before from.")
        return frm, to
    if a["period"]:
        m = str(a["period"])
        return f"{m}-01", month_end(m)
    try:
        y = int(a["year"]) if a["year"] not in (None, "") else None
    except (TypeError, ValueError):
        y = None
    if not y:
        today = book.today() if book else date.today().isoformat()
        cy, cm = int(today[:4]), int(today[5:7])
        pm = add_months(today[:7], -1)
        pq_end = add_months(f"{cy}-{(cm - 1) // 3 * 3 + 1:02d}", -1)
        raise Refused("PERIOD_REQUIRED", "A VAT period is required: {from,to}, {year,month} or {year,quarter}. "
                      f"Last complete month = {{year:{pm[:4]}, month:{int(pm[5:])}}}; last complete quarter = "
                      f"{{year:{pq_end[:4]}, quarter:{(int(pq_end[5:]) + 2) // 3}}}. The book declares VAT "
                      f"{book.setting('vat_period') if book else 'quarterly'}.")
    if a["month"]:
        m = int(a["month"])
        return f"{y}-{m:02d}-01", f"{y}-{m:02d}-{last_day(y, m):02d}"
    if a["quarter"]:
        q = int(a["quarter"])
        if not 1 <= q <= 4:
            raise Refused("BAD_PERIOD", "quarter is 1-4.")
        return f"{y}-{(q - 1) * 3 + 1:02d}-01", month_end(f"{y}-{q * 3:02d}")
    return f"{y}-01-01", f"{y}-12-31"


def box_map(book):
    m = {}
    for box, acc in book.q("SELECT box, account_code FROM tax_boxes"):
        m.setdefault(box, set()).add(acc)
    return m


def vat_return(book, frm, to):
    mapping = box_map(book)
    # A verification with a line on 2650 settles VAT (or pays it): it is not part of any box. Booked on the
    # period's last day, as is common, it would otherwise zero the VAT accounts the return reads.
    settled = "NOT EXISTS (SELECT 1 FROM lines s WHERE s.entry_id=e.id AND s.account_code=?)"
    per = {r[0]: (r[1], r[2]) for r in book.q(
        "SELECT l.account_code, SUM(l.debit_cents), SUM(l.credit_cents) FROM lines l JOIN entries e ON e.id=l.entry_id "
        f"WHERE e.status='posted' AND e.entry_date BETWEEN ? AND ? AND {settled} GROUP BY l.account_code", (frm, to, SETTLEMENT))}
    settlements = [f"{r[0]}{r[1]}" for r in book.q(
        "SELECT DISTINCT e.series, e.number FROM entries e JOIN lines l ON l.entry_id=e.id WHERE e.status='posted' "
        "AND e.entry_date BETWEEN ? AND ? AND l.account_code=? ORDER BY e.series, e.number", (frm, to, SETTLEMENT))]
    amounts = {}
    for b in BOXES:
        if b["kind"] in ("output_vat", "base_credit", "input_vat", "base_debit"):
            s = 0
            for acc in mapping.get(b["code"], ()):
                d, c = per.get(acc, (0, 0))
                s += (c - d) if b["kind"] in ("output_vat", "base_credit") else (d - c)
            amounts[b["code"]] = s
    for b in BOXES:
        if b["kind"] == "base_from_vat":
            amounts[b["code"]] = sum(round(amounts.get(src, 0) / rate) for src, rate in b["derive_from"])
        elif b["kind"] == "computed":
            amounts[b["code"]] = sum(sign * amounts.get(src, 0) for src, sign in b["formula"].items())
    out_vat = sum(amounts[c] for c in OUTPUT)
    net = amounts["49"]
    mapped = set().union(*mapping.values()) if mapping else set()
    names = {r[0]: r[1] for r in book.q("SELECT code, name FROM accounts")}
    unmapped = [{"account_code": acc, "account_name": names.get(acc, ""), "debit_cents": d, "credit_cents": c}
                for acc, (d, c) in sorted(per.items())
                if acc.startswith("26") and acc != SETTLEMENT and acc not in mapped and (d or c)]
    drafts = book.q1("SELECT COUNT(*) FROM entries WHERE status='draft' AND entry_date BETWEEN ? AND ?", (frm, to))[0]
    warnings = checks(book, frm, to, amounts, mapped, names, settled, per, mapping) + not_booked(book, frm, to)
    return {
        "form": "SKV 4700", "version": "2026", "period": {"from": frm, "to": to},
        "boxes": [{"code": b["code"], "label": b["label"], "amount_cents": amounts.get(b["code"], 0)} for b in BOXES],
        "net_to_pay_cents": net,
        "direction": "pay_to_skatteverket" if net >= 0 else "refund_from_skatteverket",
        "verification": {"output_vat_cents": out_vat, "input_vat_cents": amounts["48"],
                         "matches_box_49": out_vat - amounts["48"] == net},
        "coverage": {"unmapped_vat_accounts": unmapped, "warnings": warnings,
                     "complete": not unmapped and not warnings,
                     "note": ("VAT accounts (26xx) that moved in the period but belong to no box: their amounts are NOT in "
                              "this return. Point each at its box with manage_account_tax_boxes. " if unmapped else "")
                             + ("Read the warnings before filing: the return is probably missing amounts." if warnings else "")
                             or "Every VAT account that moved is in a box, and every box with VAT has its base."},
        **({"settlements_excluded": settlements, "settlements_note": "Verifications against 2650 (the VAT settlement or "
            "its payment) are left out of the boxes."} if settlements else {}),
        **({"drafts_in_period": drafts, "drafts_note": "Drafts are not in the return until posted."} if drafts else {}),
        **settlement(per, mapping, to, settlements),
    }


def not_booked(book, frm, to):
    """What the return lacks because it is not booked yet: expenses with VAT that wait for approval, invoice drafts."""
    import expenses
    ex = [x for x in expenses.unbooked(book, frm, to) if x["vat_cents"] or x["reverse_charge"]]
    n, vat = book.q1("SELECT COUNT(*), COALESCE(SUM(vat_cents), 0) FROM invoices WHERE status='draft' AND invoice_date BETWEEN ? AND ?", (frm, to))
    if not ex and not n:
        return []
    deduct, both = sum(x["vat_cents"] for x in ex), sum(expenses.rc_vat(x) for x in ex)
    what = ([f"{len(ex)} expense(s) wait to be reported or approved ({deduct / 100:.2f} kr of VAT to deduct"
             + (f", {both / 100:.2f} kr to account for both ways" if both else "") + ")"] if ex else []) \
        + ([f"{n} invoice draft(s) are not issued ({vat / 100:.2f} kr of VAT)"] if n else [])
    return [{"code": "NOT_BOOKED_YET", "boxes": [], "expenses": len(ex), "input_vat_cents": deduct, "reverse_charge_vat_cents": both,
             "invoice_drafts": n, "output_vat_cents": vat,
             "text": "The return has only what is booked. In the period, " + " and ".join(what) + ": book them, or delete what "
                     "should not be there, before filing."}]


def settlement(per, mapping, to, settlements):
    """The entry that moves the period's VAT to 2650: each VAT account emptied, 2650 at what is filed (Skatteverket
    drops the öre of every box) and the öre on 3740."""
    if settlements:
        return {"settle_with": f"The period is settled already ({', '.join(settlements)})."}
    lines, filed, left = [], 0, 0
    for box in OUTPUT + ("48",):
        total = 0
        for acc in sorted(mapping.get(box, ())):
            d, c = per.get(acc, (0, 0))
            if d != c:
                lines.append({"account_code": acc, **({"debit_cents": c - d} if c > d else {"credit_cents": d - c})})
                total += c - d
        filed += int(total / 100) * 100
        left += total
    if not lines:
        return {"settle_with": "No VAT to settle: file the return as it is and record it with manage_statutory_filing."}
    for acc, n in ((SETTLEMENT, filed), ("3740", left - filed)):
        if n:
            lines.append({"account_code": acc, **({"credit_cents": n} if n > 0 else {"debit_cents": -n})})
    return {"filed_net_cents": filed,
            "settlement": {"entry_date": to, "description": f"Momsavräkning till och med {to}", "lines": lines},
            "settle_with": "When filed, book settlement with manage_journal_entry action=create (whole kronor on 2650, as "
                           "Skatteverket drops the öre, the rest on 3740), then record the filing with manage_statutory_filing. "
                           "The payment is 2650 against the bank or the tax account."}


PURCHASE_BOXES = ("20", "21", "22", "23", "24")
EXEMPT_PURCHASES = ("4078", "4518", "4534", "4538")  # bought without VAT also in Sweden: a base, no VAT to compute
RATES = {"6": 0.12, "7": 0.06}               # BAS: 40x6 and 45x6 are 12 %, 40x7 and 45x7 6 %, the rest 25 %
OUTSIDE_EU = {"4532": 0.12, "4533": 0.06}    # but services from outside the EU go 4531, 4532, 4533


def checks(book, frm, to, amounts, mapped, names, settled, per, mapping):
    """What makes a return look complete when it is not: VAT on a purchase whose base is in no box, a base without
    its VAT, and sales without VAT on an account no box reads."""
    out = []
    rc = sum(amounts.get(c, 0) for c in ("30", "31", "32"))
    taxed = {a: per[a][0] - per[a][1] for b in PURCHASE_BOXES for a in mapping.get(b, ()) if a in per and a not in EXEMPT_PURCHASES}
    base = sum(taxed.values())
    expected = round(sum(n * (OUTSIDE_EU.get(a) or RATES.get(a[-1], 0.25) if a[:2] in ("40", "44", "45") else 0.25) for a, n in taxed.items()))
    if rc and not base:
        out.append({"code": "REVERSE_CHARGE_WITHOUT_BASE", "boxes": ["30-32", "20-24"],
                    "text": f"Box 30–32 has {rc / 100:.2f} kr of VAT on purchases where the buyer pays it, but boxes 20–24 "
                            "are empty: the purchase itself is booked on an account no box reads (a cost account instead of "
                            "4515 or 4075 goods from the EU, 4535 services from the EU, 4531 services from outside the EU, 4415/4425 "
                            "reverse charge in Sweden). Keep the cost where it is and add the base to that verification or one of its own: debit 4535 "
                            "(or 4531, 4515), credit 4599 Justering, omvänd moms, with the price without VAT."})
    elif base and not rc:
        out.append({"code": "BASE_WITHOUT_REVERSE_CHARGE", "boxes": ["20-24", "30-32", "48"],
                    "text": f"Boxes 20–24 have {base / 100:.2f} kr of purchases where the buyer accounts for the VAT, but box 30–32 "
                            f"is empty: about {expected / 100:.2f} kr is missing in box 30–32, and as much in box 48. Book the VAT "
                            "both ways: debit 2645, credit 2614 (12 %: 2624, 6 %: 2634)."})
    elif rc and abs(rc - expected) > max(100, abs(expected) // 100):
        out.append({"code": "REVERSE_CHARGE_BASE_MISMATCH", "boxes": ["30-32", "20-24"],
                    "text": f"Box 30–32 has {rc / 100:.2f} kr, but the purchases in boxes 20–24 ({base / 100:.2f} kr) give "
                            f"{expected / 100:.2f} kr: part of a purchase or its VAT is on an account no box reads."})
    imp = sum(amounts.get(c, 0) for c in ("60", "61", "62"))
    if imp and not amounts.get("50"):
        out.append({"code": "IMPORT_VAT_WITHOUT_BASE", "boxes": ["60-62", "50"],
                    "text": f"Box 60–62 has {imp / 100:.2f} kr of import VAT but box 50 (the import base) is empty: book the "
                            "goods on 4545–4547 (4085–4087 when they are sold on)."})
    elif amounts.get("50") and not imp:
        out.append({"code": "IMPORT_BASE_WITHOUT_VAT", "boxes": ["50", "60-62", "48"],
                    "text": f"Box 50 has {amounts['50'] / 100:.2f} kr of imported goods but box 60–62 is empty: book the import VAT "
                            "both ways, debit 2645 and credit 2615 (12 %: 2625, 6 %: 2635)."})
    # Sales without VAT on an account no box reads: EU or export sales that would be missing from 35–42.
    rows = book.q(
        "SELECT l.account_code, SUM(l.credit_cents) - SUM(l.debit_cents) FROM lines l JOIN entries e ON e.id=l.entry_id "
        "WHERE e.status='posted' AND e.entry_date BETWEEN ? AND ? AND l.account_code >= '3000' AND l.account_code < '3800' "
        f"AND {settled} AND NOT EXISTS (SELECT 1 FROM lines v WHERE v.entry_id=e.id AND v.account_code LIKE '26%') "
        "GROUP BY l.account_code", (frm, to, SETTLEMENT))
    loose = [{"account_code": a, "account_name": names.get(a, ""), "amount_cents": s} for a, s in rows if s and a not in mapped]
    if loose:
        out.append({"code": "SALES_WITHOUT_VAT_UNBOXED", "boxes": ["35-42"], "accounts": loose,
                    "text": "Sales booked without VAT on accounts no box reads. If they are sales to another EU country or "
                            "outside the EU they belong in box 35–40 (3308 services to the EU, 3305 services outside the EU, "
                            "3106/3108 goods to the EU, 3105 export); point the account at its box or rebook."})
    return out


# --- the filing calendar ----------------------------------------------------------------------------

def weekday(d):
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def eu_trade(book, frm, to):
    """The eu_trade setting, unless the books say otherwise: a purchase or sale across an EU border in the period
    (booked, or an expense that waits to be) makes it yes, whatever the setting (skatteförfarandelagen 26 kap. 33 a and 33 b §§: one is enough)."""
    m = box_map(book)
    accs = sorted({a for b in ("20", "21", "35", "39") for a in m.get(b, ())})
    if accs and book.q1(f"SELECT 1 FROM lines l JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' AND e.entry_date "
                        f"BETWEEN ? AND ? AND e.reverses_id IS NULL AND e.reversed_by_id IS NULL AND l.account_code IN "
                        f"({','.join('?' * len(accs))}) LIMIT 1", (frm, to, *accs)):
        return "yes"
    import expenses
    if any(x["reverse_charge"] in ("eu_services", "eu_goods") for x in expenses.unbooked(book, frm, to)):
        return "yes"
    return book.setting("eu_trade")


def summaries(book, frm, to):
    """Periodisk sammanställning: sales without VAT to companies in other EU countries (boxes 35 and 39) are also
    listed per customer, by the 25th of the month after: per quarter for services, per month when goods are sold."""
    m, sold = box_map(book), {}
    for box in ("35", "39"):
        accs = sorted(m.get(box, ()))
        if accs:
            for (mo,) in book.q("SELECT DISTINCT substr(e.entry_date,1,7) FROM lines l JOIN entries e ON e.id=l.entry_id WHERE "
                                "e.status='posted' AND e.reverses_id IS NULL AND e.reversed_by_id IS NULL AND substr(e.entry_date,1,7) "
                                f"BETWEEN ? AND ? AND l.account_code IN ({','.join('?' * len(accs))})", (frm, to, *accs)):
                sold.setdefault(mo, set()).add(box)
    out, quarters = [], {}
    for mo, boxes in sold.items():
        quarters.setdefault((mo[:4], (int(mo[5:]) + 2) // 3), {})[mo] = boxes
    for (y, q), months in sorted(quarters.items()):
        monthly = any("35" in b for b in months.values())
        spans = [(f"{mo}", f"{mo}-01", month_end(mo)) for mo in sorted(months)] if monthly else \
            [(f"{y} kv{q}", f"{y}-{q * 3 - 2:02d}-01", month_end(f"{y}-{q * 3:02d}"))]
        for name, a, b in spans:
            due = weekday(date.fromisoformat(add_months(b[:7], 1) + "-25")).isoformat()
            out.append(("periodic_summary", f"Periodisk sammanställning {name}", a, b, due))
    return out


def vat_due(period_end, yearly=False, eu_trade="", legal_form="", paper=False):
    """Skatteverket: the 12th of the second month after the period, the 17th when that is January or
    August; a yearly filer with EU trade the 26th of the second month after the year. A company (not a sole
    trader) filing yearly without EU trade, its year ending 31 December: 12 July on paper, 17 August
    digitally. Other cases keep the EU date, the earliest, rather than guess a later one."""
    y, m = int(period_end[:4]), int(period_end[5:7])
    if yearly and eu_trade == "no" and legal_form not in ("", "EF") and period_end[5:] == "12-31":
        return date(y + 1, 7, 12).isoformat() if paper else weekday(date(y + 1, 8, 17)).isoformat()
    t = add_months(f"{y}-{m:02d}", 2)
    ty, tm = int(t[:4]), int(t[5:])
    return weekday(date(ty, tm, 26 if yearly else 17 if tm in (1, 8) else 12)).isoformat()


def ink2_due(year_end):
    """Aktiebolag, paper dates by the month the fiscal year ends in (e-filing usually gives a month more)."""
    y, m = int(year_end[:4]), int(year_end[5:7])
    d = date(y, 11, 1) if m <= 4 else date(y, 12, 15) if m <= 6 else date(y + 1, 3, 1) if m <= 8 else date(y + 1, 7, 1)
    return weekday(d).isoformat()


def deadlines(book, frm=None, days=90, today=None):
    today = day(today, "today") if today else book.today()
    frm = day(frm, "from") if frm else today
    end = (date.fromisoformat(frm) + timedelta(days=max(1, min(int(days or 90), 800)))).isoformat()
    # An empty book starts now: periods before it were kept somewhere else, if at all.
    start_m = book.kept_from() or today[:7]
    cand = []
    vp, form = book.setting("vat_period"), book.setting("legal_form")
    contradicted, unknown = [], []
    first = add_months(frm[:7], -16)
    m = first
    while m <= end[:7]:
        y, mo = int(m[:4]), int(m[5:])
        if vp == "monthly":
            cand.append(("vat_return", f"Momsdeklaration {m}", f"{m}-01", month_end(m), vat_due(month_end(m))))
        elif vp == "quarterly" and mo % 3 == 0:
            q = mo // 3
            cand.append(("vat_return", f"Momsdeklaration {y} kv{q}", f"{y}-{mo - 2:02d}-01", month_end(m), vat_due(month_end(m))))
        m = add_months(m, 1)
    for fy in range(int(first[:4]), int(end[:4]) + 2):
        try:
            fy_from, fy_to = book.fy_range(fy)
        except Refused:
            continue
        if vp == "yearly":
            eu = eu_trade(book, fy_from, fy_to)
            if eu == "yes" and book.setting("eu_trade") == "no":
                contradicted.append(fy)
            if not eu:
                unknown.append(fy_to)
            cand.append(("vat_return", f"Momsdeklaration helår {fy}", fy_from, fy_to,
                         vat_due(fy_to, yearly=True, eu_trade=eu, legal_form=form)))
        if form == "AB":
            cand.append(("income_tax_return", f"Inkomstdeklaration 2 (INK2) {fy}", fy_from, fy_to, ink2_due(fy_to)))
            t = add_months(fy_to[:7], 7)
            cand.append(("annual_report", f"Årsredovisning {fy} till Bolagsverket", fy_from, fy_to, month_end(t)))
        elif form == "EF":
            y2 = int(fy_to[:4]) + 1
            cand.append(("income_tax_return", f"Inkomstdeklaration 1 med NE-bilaga {fy}", fy_from, fy_to,
                         weekday(date(y2, 5, 2)).isoformat()))
    cand += summaries(book, first, end[:7])
    filed = {(f["kind"], f["period_to"]): f for f in book.filings()}
    out = []
    for kind, label, pf, pt, due in cand:
        if not (frm <= due <= end):
            continue
        if pt[:7] < start_m:
            continue  # before the books begin
        f = filed.get((kind, pt))
        left = (date.fromisoformat(due) - date.fromisoformat(today)).days
        status = "filed" if f else "overdue" if left < 0 else "due_soon" if left <= 14 else "upcoming"
        out.append({"kind": kind, "label": label, "period_from": pf, "period_to": pt, "due_date": due, "days_left": left,
                    "status": status, **({"filing": {"id": f["id"], "filed_at": f["filed_at"], "reference": f["reference"]}} if f else {})})
    out.sort(key=lambda x: x["due_date"])
    notes = []
    if vp == "none":
        notes.append("vat_period is 'none': no VAT returns are listed.")
    if any(x["kind"] == "vat_return" and x["period_to"] in unknown for x in out):
        notes.append("The yearly VAT date shown is the one with EU trade (26 February), the earliest. Without EU trade a "
                     "company's date is later (17 August digitally, 12 July on paper): set eu_trade yes or no with "
                     "manage_book_settings, after asking the person.")
    if contradicted:
        notes.append(f"eu_trade is no, but {', '.join(map(str, contradicted))} has purchases or sales across an EU border in the "
                     "books, so its VAT return is due 26 February.")
    elif vp == "yearly" and book.setting("eu_trade") == "no" and form not in ("", "EF"):
        notes.append("Yearly VAT without EU trade: due 17 August when filed digitally, 12 July on paper.")
    if not form:
        notes.append("legal_form is not set, so the income tax return and the annual report are left out: set it with "
                     "manage_book_settings (AB, EF, ...). Ask the person rather than guessing.")
    notes.append("Weekend dates move to the next weekday; public holidays are not modelled. Employer declarations (AGI) "
                 "are not in this calendar: payroll is outside AgentBook.")
    return {"from": frm, "to": end, "today": today, "deadlines": out, "note": " ".join(notes)}
