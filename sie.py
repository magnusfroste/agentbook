"""SIE 4: read what a file holds, import it into a book, and write a book out.

SIE 4 is specified as IBM CP437 ("#FORMAT PC8"). Many programs write it so; some write Windows-1252
or UTF-8 and still declare PC8. The bytes decide, not the declaration: a file is UTF-8 when it decodes
as UTF-8, otherwise whichever of CP437 and CP1252 turns its high bytes into Swedish letters.
"""
import base64
import binascii
import re
from datetime import date

import ledger
from ledger import Refused, kr, now_utc

SWEDISH = set("åäöÅÄÖéÉüÜ")


def decode(raw):
    """(text, encoding used, characters already lost before the file reached us)."""
    lost = raw.count(b"\xef\xbf\xbd")
    try:
        text = raw.decode("utf-8")
        return text.lstrip("\ufeff"), "utf-8", text.count("\ufffd")
    except UnicodeDecodeError:
        pass
    best = None
    for enc in ("cp437", "cp1252"):
        text = raw.decode(enc, errors="replace")
        score = sum(ch in SWEDISH for ch in text)  # 0x86/0x84/0x94 are å ä ö in CP437, † „ ” in CP1252
        if best is None or score > best[0]:
            best = (score, text, enc)
    return best[1], best[2], lost


def tokens(line):
    """The words of one SIE line: quoted strings unquoted, {…} kept as one token."""
    out, i, n = [], 0, len(line)
    while i < n:
        ch = line[i]
        if ch.isspace():
            i += 1
        elif ch == '"':
            j, buf = i + 1, []
            while j < n and line[j] != '"':
                if line[j] == "\\" and j + 1 < n:
                    j += 1
                buf.append(line[j])
                j += 1
            out.append("".join(buf))
            i = j + 1
        elif ch == "{":
            j = line.find("}", i)
            j = n if j < 0 else j
            out.append(line[i:j + 1])
            i = j + 1
        else:
            j = i
            while j < n and not line[j].isspace():
                j += 1
            out.append(line[i:j])
            i = j
    return out


def amount(text):
    t = str(text).replace(",", ".").strip()
    if not re.fullmatch(r"-?\d+(\.\d{1,2})?", t):
        raise ValueError(f"not an amount: {text!r}")
    neg = t.startswith("-")
    whole, _, frac = t.lstrip("-").partition(".")
    c = int(whole) * 100 + int((frac + "00")[:2])
    return -c if neg else c


def sie_date(text):
    t = str(text).strip()
    if not re.fullmatch(r"\d{8}", t):
        raise ValueError(f"not a date: {text!r}")
    return date(int(t[:4]), int(t[4:6]), int(t[6:])).isoformat()


def parse(raw):
    text, encoding, lost = decode(raw)
    f = {"encoding": {"detected": encoding, "declared": None}, "replacement_chars": lost, "company": {}, "years": {},
         "accounts": {}, "account_types": {}, "ib": {}, "ub": {}, "res": {}, "verifications": [], "problems": []}
    ver = None
    for no, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        if s == "{":
            continue
        if s == "}":
            if ver is not None:
                f["verifications"].append(ver)
            ver = None
            continue
        t = tokens(s)
        if not t or not t[0].startswith("#"):
            continue
        tag = t[0].upper()
        try:
            if tag == "#FORMAT" and len(t) > 1:
                f["encoding"]["declared"] = t[1]
            elif tag == "#FNAMN" and len(t) > 1:
                f["company"]["name"] = t[1]
            elif tag == "#ORGNR" and len(t) > 1:
                f["company"]["org_number"] = t[1]
            elif tag == "#VALUTA" and len(t) > 1:
                f["company"]["currency"] = t[1]
            elif tag == "#PROGRAM" and len(t) > 1:
                f["program"] = " ".join(t[1:3])
            elif tag == "#SIETYP" and len(t) > 1:
                f["sie_type"] = t[1]
            elif tag == "#RAR" and len(t) > 3:
                f["years"][int(t[1])] = (sie_date(t[2]), sie_date(t[3]))
            elif tag == "#KONTO" and len(t) > 2:
                f["accounts"][t[1]] = t[2]
            elif tag == "#KTYP" and len(t) > 2:
                f["account_types"][t[1]] = t[2].upper()
            elif tag in ("#IB", "#UB") and len(t) > 3:
                f["ib" if tag == "#IB" else "ub"].setdefault(int(t[1]), {})[t[2]] = amount(t[3])
            elif tag == "#RES" and len(t) > 3:
                f["res"].setdefault(int(t[1]), {})[t[2]] = amount(t[3])
            elif tag == "#VER":
                ver = {"series": (t[1] if len(t) > 1 else "A") or "A", "number": t[2] if len(t) > 2 else "",
                       "date": sie_date(t[3]), "text": t[4] if len(t) > 4 else "", "lines": [], "line_no": no}
            elif tag == "#TRANS" and ver is not None and len(t) > 3:
                ver["lines"].append({"account_code": t[1], "amount_cents": amount(t[3]),
                                     "description": t[5] if len(t) > 5 else None})
            # #RTRANS is always followed by the same row as #TRANS, and #BTRANS is a removed row: neither counts.
        except (ValueError, IndexError) as e:
            if len(f["problems"]) < 20:
                f["problems"].append(f"line {no}: {tag}: {e}")
    if ver is not None:
        f["problems"].append("the file ends inside a verification")
    return f


def from_b64(content_base64):
    s = re.sub(r"^data:[^,]*,", "", str(content_base64 or "").strip())
    try:
        raw = base64.b64decode(s, validate=False)
    except (binascii.Error, ValueError):
        raise Refused("BAD_FILE", "content_base64 is not base64. Read the file as BYTES and encode them.") from None
    if not raw:
        raise Refused("BAD_FILE", "The file is empty.")
    return raw


def observe(raw, file_name=None, include=()):
    f = parse(raw)
    vers = f["verifications"]
    unbalanced = [v for v in vers if sum(x["amount_cents"] for x in v["lines"]) != 0]

    def cut(xs, section):
        return xs if section in include else xs[:5]

    accounts = [{"account_code": k, "account_name": v} for k, v in sorted(f["accounts"].items())]
    balances = [{"account_code": k, "amount_cents": v} for k, v in sorted(f["ib"].get(0, {}).items())]
    out = {
        "file_name": file_name, "program": f.get("program"), "sie_type": f.get("sie_type"),
        "encoding": {**f["encoding"], "note": "The bytes decided the encoding; the declaration was only read."},
        "integrity": {"replacement_chars": f["replacement_chars"],
                      **({"warning": "Characters were destroyed before the file arrived (read as text somewhere): every "
                                     "å, ä, ö there is lost. Find the original export."} if f["replacement_chars"] else {})},
        "company": f["company"],
        "fiscal_years": {str(k): {"from": v[0], "to": v[1]} for k, v in sorted(f["years"].items(), reverse=True)},
        "contains": {"accounts": len(accounts), "opening_balances_year_0": len(balances),
                     "closing_balances_year_0": len(f["ub"].get(0, {})), "verifications": len(vers),
                     "transactions": sum(len(v["lines"]) for v in vers), "unbalanced_verifications": len(unbalanced)},
        "accounts": cut(accounts, "accounts"),
        "opening_balances": cut(balances, "balances"),
        "opening_balances_sum_cents": sum(b["amount_cents"] for b in balances),
        "verifications": cut([{"voucher": f"{v['series']}{v['number']}", "date": v["date"], "text": v["text"],
                               "lines": [[x["account_code"], x["amount_cents"]] for x in v["lines"]]} for v in vers], "verifications"),
        **({"problems": f["problems"]} if f["problems"] else {}),
        "next": "import_sie_file with the same content and the sections you want (dry_run first).",
    }
    if vers:
        out["verification_dates"] = {"first": min(v["date"] for v in vers), "last": max(v["date"] for v in vers)}
    return out


def ktyp(code, ktyp_):
    """AgentBook's account type for a code from a file: #KTYP when it says, else BAS by the number."""
    t = {"T": "asset", "S": "liability", "I": "revenue", "K": "expense"}.get(ktyp_ or "")
    first = code[:1]
    if first == "2" and code[:2] in ("20",):
        return "equity"
    if t:
        return t
    return {"1": "asset", "2": "liability", "3": "revenue"}.get(first, "expense")


def _meets(book, plan, stated, ob_year, moves, vers_in):
    """An earlier year than the book starts with: it joins only if it closes with exactly what the book opens with.
    Returns why not as (code, message), or None. Fills plan["opening_balances"] for a year that joins."""
    bridge = book.bridge_year()
    if not bridge:
        return None
    start, _ = book.fy_range(bridge)
    early = [x for x in vers_in if x[3]["date"] < start]
    if not moves:
        if early:
            return ("EARLIER_YEAR_NEEDS_IB", f"{len(early)} verification(s) are dated before {start}, where the book starts, and the "
                    "import brings no opening balances for that year, so it would open at zero. Import the year's own SIE file "
                    "with its opening balances (#RAR 0, #IB 0), all sections.")
        return None
    new_start, _ = book.fy_range(ob_year)
    closing, result = dict(stated), 0
    rows = [(r[0], r[1]) for r in book.q("SELECT l.account_code, SUM(l.debit_cents) - SUM(l.credit_cents) FROM lines l JOIN entries e "
                                         "ON e.id=l.entry_id WHERE e.status='posted' AND e.entry_date>=? AND e.entry_date<? "
                                         "GROUP BY l.account_code", (new_start, start))]
    rows += [(x["account_code"], x["amount_cents"]) for v in early if v[3]["date"] >= new_start for x in v[4]]
    for code, net in rows:
        if book.is_balance(code):
            closing[code] = closing.get(code, 0) + net
        else:
            result -= net
    closing = {k: v for k, v in closing.items() if v}
    opens = {r[0]: r[1] for r in book.q("SELECT account_code, amount_cents FROM opening_balances") if r[1]}
    diffs, only_result = book.compare_opening(opens, closing, result)
    ob = plan["opening_balances"]
    # here file_cents is what the book opens with, book_cents what the earlier year closes with
    ob["meets"] = {"year": bridge, "agrees": not diffs, "differences": [{"account_code": d["account_code"], "closes_with_cents": d["book_cents"],
                                                                         "book_opens_with_cents": d["file_cents"]} for d in diffs[:30]]}
    if not diffs:
        return None
    if only_result:
        why = (f"The year's result ({result / 100:.2f} kr) is not moved to equity in the file: the closing entry (8999 against 2099) "
               "is missing. Book it where the file comes from and export again.")
    elif ob_year < bridge - 1 and not any(v[3]["date"] >= book.fy_range(bridge - 1)[0] for v in early):
        why = f"The years between are missing: import {bridge - 1} first, then go back one year at a time."
    else:
        why = "They differ on " + ", ".join(f"{d['account_code']} ({d['book_cents'] / 100:.2f} against {d['file_cents'] / 100:.2f})"
                                             for d in diffs[:8]) + ". Something is missing in the file, or the book opened with other figures."
    return ("YEARS_DO_NOT_MEET", f"{ob_year} would not close with what {bridge} opens with in this book, so nothing was imported. {why}")


def _same(a, b):
    """The same name, but for signs a file in PC8 has no room for (–)."""
    return bool(a and b) and re.sub(r"\W", "", a).lower() == re.sub(r"\W", "", b).lower()


def import_file(book, raw, sections, by, dry_run=True, series_from_file=True, confirm_other_company=False, file_name=None):
    f = parse(raw)
    sections = set(sections or ("accounts", "opening_balances", "verifications"))
    bad = sections - {"accounts", "opening_balances", "verifications"}
    if bad:
        raise Refused("BAD_SECTIONS", f"sections are accounts, opening_balances and verifications, not {', '.join(sorted(bad))}.")
    if f["replacement_chars"] and not dry_run:
        raise Refused("DAMAGED_FILE", f"{f['replacement_chars']} character(s) were destroyed before the file arrived (read as "
                      "text, not bytes). Send the original bytes; importing would put the damage into the books.")
    plan = {"dry_run": dry_run, "company": f["company"], "encoding": f["encoding"]["detected"]}
    digits = lambda s: re.sub(r"\D", "", str(s or ""))
    theirs, ours = digits((f["company"] or {}).get("org_number")), digits(book.setting("org_number"))
    if theirs and ours and theirs != ours:
        plan["other_company"] = {"file_org_number": f["company"].get("org_number"), "book_org_number": book.setting("org_number"),
                                 "note": "The file is another company's. Import it only if that is meant, with confirm_other_company=true."}
        if not dry_run and not confirm_other_company:
            raise Refused("OTHER_COMPANY", f"The file is for {f['company'].get('name') or 'a company'} "
                          f"{f['company'].get('org_number')}, the book is {book.setting('company_name') or ''} "
                          f"{book.setting('org_number')}. If this is really meant, pass confirm_other_company=true.")
    existing = {r[0]: r[1] for r in book.q("SELECT code, name FROM accounts")}
    used = set(f["accounts"]) | {x["account_code"] for v in f["verifications"] for x in v["lines"]} | set(f["ib"].get(0, {}))
    moved = {x["account_code"] for v in f["verifications"] for x in v["lines"]} | {c for c, v in f["ib"].get(0, {}).items() if v}
    old = ledger.old_names()
    # a list of the whole BAS 2024 chart: what BAS has dropped since comes in only when the file uses it
    new_accounts = sorted(c for c in used if c not in existing and re.fullmatch(r"\d{4,6}", c) and (c in moved or not _same(f["accounts"].get(c), old.get(c))))
    # a number BAS uses otherwise now, that nothing in the book is on: the file says what it means
    booked = {r[0] for r in book.q("SELECT DISTINCT account_code FROM lines")} | {r[0] for r in book.q("SELECT account_code FROM opening_balances")}
    means = {c: f["accounts"][c] for c in sorted((moved & ledger.MEANS) - booked - book.kept()) if c in existing and f["accounts"].get(c)
             and (_same(f["accounts"][c], old[c]) or existing[c].startswith(ledger.FREE_ACCOUNT)) and not _same(f["accounts"][c], existing[c])}
    differ = [{"account_code": c, "in_book": existing[c], "in_file": f["accounts"][c]}
              for c in sorted(f["accounts"]) if c in existing and c not in means and plain(f["accounts"][c]).strip().lower() != plain(existing[c]).strip().lower()]
    if "accounts" in sections or new_accounts:
        plan["accounts"] = {"to_add": [{"account_code": c, "account_name": f["accounts"].get(c, f"Konto {c}")} for c in new_accounts][:50],
                            "to_add_count": len(new_accounts),
                            **({"kept_from_bas_2024": means} if means else {}),
                            "named_differently": differ[:30], "named_differently_count": len(differ),
                            **({"note": "Accounts the file uses that the chart lacks are added even when the accounts section is "
                                        "not chosen: a verification cannot point at an account that does not exist."}
                               if "accounts" not in sections and new_accounts else {}),
                            "names": "Existing names are kept; rename with manage_chart_of_accounts action=update if the file is right."}
    ob_rows, ob_year, stated, moves = [], None, {}, None
    if "opening_balances" in sections:
        # a company's very first year opens at zero, so its file has no #IB rows: fine for a year before the book's start
        first = 0 in f["years"] and not f["ib"].get(0) and (book.bridge_year() or 0) > int(f["years"][0][1][:4])
        if 0 not in f["years"] or not (f["ib"].get(0) or first):
            plan["opening_balances"] = {"skipped": "The file has no #RAR 0 with #IB 0 rows."}
        else:
            ob_year = int(f["years"][0][1][:4])
            fy_from, fy_to = book.fy_range(ob_year)
            if (fy_from, fy_to) != f["years"][0]:
                plan["opening_balances"] = {"skipped": f"The file's year 0 is {f['years'][0][0]} – {f['years'][0][1]}, the book's "
                                                       f"{ob_year} is {fy_from} – {fy_to}. Align the fiscal year first "
                                                       "(manage_book_settings fiscal_start_month, or manage_fiscal_year)."}
                ob_year = None
            else:
                ob_rows = [{"account_code": c, "amount_cents": v} for c, v in sorted(f["ib"].get(0, {}).items()) if v
                           and ktyp(c, f["account_types"].get(c)) in ("asset", "liability", "equity")]
                stated = {r["account_code"]: r["amount_cents"] for r in ob_rows}
                bridge = book.bridge_year()
                before = book.q1("SELECT 1 FROM entries WHERE status='posted' AND entry_date<? LIMIT 1", (fy_from,))
                if (bridge and ob_year > bridge) or (not bridge and before):
                    diffs, only_result = book.compare_opening(stated, *book.opening(ob_year))
                    plan["opening_balances"] = {"skipped": f"{ob_year}'s opening balances are derived from the year before (UB "
                                                           "becomes IB). The file's #IB rows were compared instead, and are kept "
                                                           "to compare with.",
                                                "differences": diffs[:30], "agrees": not diffs or only_result}
                    ob_rows = []
                elif bridge and ob_year < bridge:
                    moves = bridge
                    plan["opening_balances"] = {"fiscal_year": ob_year, "rows": len(ob_rows), "moves_start_from": bridge}
                else:
                    plan["opening_balances"] = {"fiscal_year": ob_year, "rows": len(ob_rows),
                                                "sum_cents": sum(stated.values()), "balanced": sum(stated.values()) == 0}
                    if bridge:
                        diffs, _ = book.compare_opening(stated, *book.opening(ob_year))
                        if diffs:
                            plan["opening_balances"]["replaces"] = diffs[:30]
    vers_in, skipped = [], {"already_in_book": 0, "unbalanced": [], "closed_month": [], "empty": 0}
    if "verifications" in sections:
        for v in f["verifications"]:
            lines = [x for x in v["lines"] if x["amount_cents"]]
            if not lines:
                skipped["empty"] += 1
                continue
            if sum(x["amount_cents"] for x in lines) != 0:
                skipped["unbalanced"].append(f"{v['series']}{v['number']}")
                continue
            series = re.sub(r"[^A-Z]", "", str(v["series"]).upper())[:4] or "A"
            num = int(v["number"]) if str(v["number"]).isdigit() else None
            fy = book.fy_of(v["date"])
            if num is not None and book.q1("SELECT 1 FROM entries WHERE series=? AND fiscal_year=? AND number=?", (series, fy, num)):
                skipped["already_in_book"] += 1
                continue
            if book.q1("SELECT 1 FROM periods WHERE month=?", (v["date"][:7],)):
                skipped["closed_month"].append(f"{v['series']}{v['number']}")
                continue
            vers_in.append((series, num, fy, v, lines))
        plan["verifications"] = {"to_import": len(vers_in),
                                 "skipped_already_in_book": skipped["already_in_book"],
                                 **({"skipped_unbalanced": skipped["unbalanced"][:20]} if skipped["unbalanced"] else {}),
                                 **({"skipped_closed_month": skipped["closed_month"][:20]} if skipped["closed_month"] else {}),
                                 **({"skipped_empty": skipped["empty"]} if skipped["empty"] else {})}
        if vers_in:
            plan["verifications"]["dates"] = {"first": min(x[3]["date"] for x in vers_in), "last": max(x[3]["date"] for x in vers_in)}
    refuse = _meets(book, plan, stated, ob_year, moves, vers_in)
    if refuse and not dry_run:
        raise Refused(*refuse)
    if refuse:
        plan["blocked"] = {"code": refuse[0], "message": refuse[1]}
        return plan
    if dry_run:
        plan["next"] = "Call again with dry_run=false to import exactly this."
        return plan
    # --- write
    with book.tx() as db:
        for c in new_accounts:
            typ = ktyp(c, f["account_types"].get(c))
            db.execute("INSERT INTO accounts(code, name, type, category, normal_balance, active, origin) VALUES (?,?,?,?,?,1,?)",
                       (c, f["accounts"].get(c, f"Konto {c}"), typ, "",
                        "debit" if typ in ("asset", "expense") else "credit", ledger.KEPT if _same(f["accounts"].get(c), old.get(c)) else "sie"))
        for c, name in means.items():
            db.execute("UPDATE accounts SET name=?, origin=? WHERE code=?", (name, ledger.KEPT, c))
        source = f"SIE-fil {file_name}" if file_name else "SIE-fil"
        if moves:  # the book's own start is kept to compare with; the years before it were kept elsewhere
            if not db.execute("SELECT 1 FROM stated_openings WHERE fiscal_year=?", (moves,)).fetchone():
                book.state_opening(db, moves, dict(db.execute("SELECT account_code, amount_cents FROM opening_balances").fetchall()),
                                   "bokens tidigare start")
            if not book.setting("kept_from"):
                db.execute("INSERT INTO settings(key, value) VALUES ('kept_from', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                           (book.fy_range(moves)[0][:7],))
        if stated and ob_year:
            book.state_opening(db, ob_year, stated, source)
        if ob_rows or moves:
            db.execute("DELETE FROM opening_balances")
            db.execute("INSERT INTO settings(key, value) VALUES ('bridge_year', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(ob_year),))
            for r in ob_rows:
                db.execute("INSERT INTO opening_balances(account_code, amount_cents) VALUES (?,?)", (r["account_code"], r["amount_cents"]))
                db.execute("UPDATE accounts SET active=1 WHERE code=?", (r["account_code"],))
        n = 0
        for series, num, fy, v, lines in sorted(vers_in, key=lambda x: (x[2], x[0], x[1] or 10 ** 9, x[3]["date"])):
            cur = db.execute("INSERT INTO entries(series, fiscal_year, entry_date, description, status, origin, created_by, created_at) "
                             "VALUES (?,?,?,?, 'draft', 'sie', ?, ?)", (series, fy, v["date"], (v["text"] or "(utan text)")[:500], by, now_utc()))
            eid = cur.lastrowid
            for x in lines:
                a = x["amount_cents"]
                db.execute("INSERT INTO lines(entry_id, account_code, debit_cents, credit_cents, description) VALUES (?,?,?,?,?)",
                           (eid, x["account_code"], max(a, 0), max(-a, 0), x["description"]))
                db.execute("UPDATE accounts SET active=1 WHERE code=? AND active=0", (x["account_code"],))
            if num is None:
                num = db.execute("SELECT COALESCE(MAX(number),0)+1 FROM entries WHERE series=? AND fiscal_year=?", (series, fy)).fetchone()[0]
            db.execute("UPDATE entries SET status='posted', number=?, posted_by=?, posted_at=? WHERE id=?", (num, by, now_utc(), eid))
            n += 1
        import bank
        bank.tick_all(book, db, by)
        if moves:  # an earlier year is finished: close its months, so nothing in it can move the later years
            for m in book.months(book.fy_range(ob_year)[0], book.fy_range(ob_year)[1]):
                tot = db.execute("SELECT COUNT(DISTINCT e.id), COALESCE(SUM(l.debit_cents),0) FROM entries e JOIN lines l ON l.entry_id=e.id "
                                 "WHERE e.status='posted' AND substr(e.entry_date,1,7)=?", (m,)).fetchone()
                db.execute("INSERT OR IGNORE INTO periods(month, fiscal_year, closed_by, closed_at, notes, debit_cents, entry_count) "
                           "VALUES (?,?,?,?,?,?,?)", (m, ob_year, by, now_utc(), "Tidigare år, importerat från SIE", tot[1], tot[0]))
        book.note(db, by, "sie_imported", accounts=len(new_accounts), opening_balances=len(ob_rows), verifications=n,
                  company=f["company"].get("name"))
        if f["company"].get("name") and not book.setting("company_name"):
            db.execute("INSERT INTO settings(key, value) VALUES ('company_name', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (f["company"]["name"],))
        if f["company"].get("org_number") and not book.setting("org_number"):
            db.execute("INSERT INTO settings(key, value) VALUES ('org_number', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (f["company"]["org_number"],))
    plan["imported"] = {"accounts": len(new_accounts), "opening_balances": len(ob_rows), "verifications": n}
    return plan


# --- export -----------------------------------------------------------------------------------------

# Characters CP437 lacks, written as their nearest ASCII instead of "?".
PLAIN = str.maketrans({"–": "-", "—": "-", "‑": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "„": '"', "…": "...",
                       "\u00a0": " ", "€": "EUR", "•": "*", "×": "x"})


def plain(text):
    return str(text or "").translate(PLAIN)


def q(s):
    return '"' + str(s or "").replace("\\", "\\\\").replace('"', '\\"') + '"'


def money(c):
    return f"{'-' if c < 0 else ''}{abs(c) // 100}.{abs(c) % 100:02d}"


def export(book, fiscal_year):
    """The fiscal year as SIE 4, in CP437 as the format says. Opening and closing balances are the
    book's (UB becomes IB); the previous year's figures go in as year -1 when the book has them."""
    import reports
    fy = int(fiscal_year)
    frm, to = book.fy_range(fy)
    s = book.settings()
    out = ["#FLAGGA 0", f"#PROGRAM {q('AgentBook')} {q('1')}", "#FORMAT PC8", f"#GEN {book.today().replace('-', '')}",
           "#SIETYP 4", f"#FNAMN {q(s['company_name'] or book.slug)}"]
    if s["org_number"]:
        out.append(f"#ORGNR {s['org_number']}")
    out.append(f"#VALUTA {s['currency']}")
    years = [(0, fy)]
    pf, pt = book.fy_range(fy - 1)
    start = book.books_start()
    if start and pt[:7] >= start:
        years.append((-1, fy - 1))
    for rel, k in years:
        a, b = book.fy_range(k)
        out.append(f"#RAR {rel} {a.replace('-', '')} {b.replace('-', '')}")
    used = {r[0] for r in book.q("SELECT DISTINCT account_code FROM lines")} | {r[0] for r in book.q("SELECT account_code FROM opening_balances")}
    for code, name, typ in book.q("SELECT code, name, type FROM accounts WHERE active=1 OR code IN (%s) ORDER BY code"
                                  % ",".join("?" * len(used)) if used else "SELECT code, name, type FROM accounts WHERE active=1 ORDER BY code",
                                  tuple(sorted(used))):
        out.append(f"#KONTO {code} {q(name)}")
        out.append(f"#KTYP {code} {dict(asset='T', liability='S', equity='S', revenue='I', expense='K')[typ]}")
    for rel, k in years:
        a, b = book.fy_range(k)
        tb = reports.trial_balance(book, fiscal_year=k)
        for row in tb["accounts"]:
            bal = book.is_balance(row["account_code"])
            if bal and row["opening_cents"]:
                out.append(f"#IB {rel} {row['account_code']} {money(row['opening_cents'])}")
            if bal and row["closing_cents"]:
                out.append(f"#UB {rel} {row['account_code']} {money(row['closing_cents'])}")
            if not bal and row["closing_cents"]:
                out.append(f"#RES {rel} {row['account_code']} {money(row['closing_cents'])}")
    n = 0
    for e in book.q("SELECT * FROM entries WHERE status='posted' AND fiscal_year=? ORDER BY series, number", (fy,)):
        out.append(f"#VER {e['series']} {e['number']} {e['entry_date'].replace('-', '')} {q(e['description'])} "
                   f"{e['posted_at'][:10].replace('-', '')}")
        out.append("{")
        for ln in book.q("SELECT account_code, debit_cents, credit_cents, description FROM lines WHERE entry_id=? ORDER BY id", (e["id"],)):
            amt = ln[1] - ln[2]
            out.append(f"   #TRANS {ln[0]} {{}} {money(amt)}" + (f" {e['entry_date'].replace('-', '')} {q(ln[3])}" if ln[3] else ""))
        out.append("}")
        n += 1
    text = "\r\n".join(out) + "\r\n"
    return plain(text).encode("cp437", errors="replace"), n


def check_export_roundtrip(book, fiscal_year):
    """Read our own export back: the verifications must balance and the counts agree."""
    raw, n = export(book, fiscal_year)
    f = parse(raw)
    return {"verifications": len(f["verifications"]), "expected": n,
            "all_balanced": all(sum(x["amount_cents"] for x in v["lines"]) == 0 for v in f["verifications"])}


__all__ = ["observe", "import_file", "export", "from_b64", "parse", "kr"]
