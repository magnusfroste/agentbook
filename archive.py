"""A fiscal year as one zip: the books and every document, for a person to keep and for another book to read.

SIE 4 carries the figures and has no place for a document, so a year moved with a SIE file loses its receipts. Here the SIE
file lies beside them: underlag/ holds the files, named after the verification each belongs to, register.csv says which is
which, and arkiv.json says it to AgentBook, which reads the zip back with import_archive. The rest is for reading: the
reports, the ledger, the expenses, the issued invoices. Nothing in it needs AgentBook to be opened.
"""
import csv
import hashlib
import io
import json
import os
import re
import zipfile

import files
import invoicing
import reports
import sie
from ledger import Refused, day, now_utc, voucher

FORMAT, VERSION = "agentbook-archive", 1
MAX = 2 * 1024 ** 3       # an archive read back
JSON_MAX = 64 * 1024 * 1024
OWN = ("bank:", "expense_report:", "plan:", "invoice:", "year_end:", "file:")  # refs that mean something only in the book they were made in

README = """{company}{org}
Räkenskapsår {frm} – {to}
Gjord av AgentBook {when}

{sie}
  Hela bokföringen i SIE 4: kontoplan, ingående och utgående saldon och alla verifikationer. Läses av svenska
  bokföringsprogram.
underlag/
  Kvitton, fakturor och andra underlag, som de kom in. Namnet börjar med verifikationens nummer.
fakturor/
  Utfärdade fakturor.
kontoutdrag/
  Bankens och skattekontots utdrag, när filen finns i boken.
register.csv
  En rad per underlag: verifikation, datum, text, belopp, fil och kontrollsumma. Underlag som inte finns som fil i
  boken står med sin länk eller hänvisning.
rapporter/
  Resultaträkning, balansräkning, saldobalans, grundbok, huvudbok och utlägg.
arkiv.json
  Samma uppgifter för program. AgentBook läser in hela filen igen med import_archive.
SHA256SUMS
  Kontrollsummor för alla filer: sha256sum -c SHA256SUMS

CSV-filerna är i UTF-8 med semikolon och decimalkomma.

Verifikationer: {verifications}. Underlag som filer: {files}. Verifikationer utan underlag: {bare}.
{remarks}"""


def _kr(n):
    return f"{'-' if n < 0 else ''}{abs(n) // 100},{abs(n) % 100:02d}"


def _table(head, rows):
    """CSV as a spreadsheet opens it. A text that begins like a formula is not one."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(head)
    for r in rows:
        w.writerow(["" if x is None else "'" + x if isinstance(x, str) and x[:1] in "=+-@\t" and not re.fullmatch(r"-?\d+(,\d\d)?", x) else x for x in r])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _entries(book, fy):
    return [dict(e) for e in book.q("SELECT * FROM entries WHERE status='posted' AND fiscal_year=? ORDER BY series, number", (fy,))]


def facts(book, fy):
    """What the archive of a year will hold, without making it."""
    frm, to = book.fy_range(fy)
    n = book.q1("SELECT COUNT(*) FROM entries WHERE status='posted' AND fiscal_year=?", (fy,))[0]
    kept, size = book.q1("SELECT COUNT(*), COALESCE(SUM(bytes), 0) FROM files WHERE id IN (SELECT CAST(substr(t.ref, 6) AS INTEGER) FROM attachments t "
                         "JOIN entries e ON e.id=t.entry_id WHERE t.ref LIKE 'file:%' AND t.removed_at IS NULL AND e.status='posted' AND e.fiscal_year=?)", (fy,))
    import ledger
    bare = book.q1(f"SELECT COUNT(*) FROM entries e WHERE {ledger.NEEDS_DOCUMENT} AND e.fiscal_year=?", (fy,))[0]
    import expenses
    noreceipt = expenses.rows(book, date_from=frm, date_to=to, without_receipt=True, limit=1)["total"]
    return {"fiscal_year": fy, "date_from": frm, "date_to": to, "verifications": n, "files": kept, "bytes": size,
            "verifications_without_document": bare, "expenses_without_receipt": noreceipt,
            "files_on_nothing": files.listing(book, unattached=True, limit=1)["total"]}


def file_name(book, fy):
    name = re.sub(r"[^a-z0-9-]", "", (book.setting("company_name") or book.slug).lower().replace(" ", "-").translate(str.maketrans("åäö", "aao")))[:40]
    return f"{name or book.slug}-{fy}"


def build(book, fy, out):
    """Write the year's zip to the path out. Returns what is in it. The book is held still meanwhile."""
    with book.lock:
        return _build(book, int(fy), out)


def _build(book, fy, out):
    entries = _entries(book, fy)
    if not entries:
        raise Refused("EMPTY_YEAR", f"The book has no posted verification in {fy}.")
    frm, to = book.fy_range(fy)
    sums, taken, problems, at = [], set(), [], {}
    raw_sie, _ = sie.export(book, fy)
    names = {r[0]: r[1] for r in book.q("SELECT code, name FROM accounts")}

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        def write(path, raw, packed=True):
            z.writestr(path, raw, zipfile.ZIP_DEFLATED if packed else zipfile.ZIP_STORED)
            sums.append(f"{hashlib.sha256(raw).hexdigest()}  {path}")

        def free(path):
            """The path, or the same with a number when it is taken."""
            base, ext = os.path.splitext(path)
            n, p = 1, path
            while p.lower() in taken:
                n += 1
                p = f"{base} ({n}){ext}"
            taken.add(p.lower())
            return p

        def keep(ref, folder, start, label):
            """A file of the book into the zip, once; (path, row) or (None, row) when it is gone."""
            f = files.get(book, files.REF.fullmatch(ref)[1])
            if f["id"] in at:
                return at[f["id"]], f
            try:
                raw = files.read(book, f)
            except Refused:
                raw = b""
            if hashlib.sha256(raw).hexdigest() != f["sha256"]:
                problems.append(f"file:{f['id']} {f['name']}: " + ("har ändrats sedan den kom" if raw else "finns inte på disken"))
                return None, f
            path = free(f"{folder}/" + files.clean_name(f"{start}_{label.replace('/', '-')}", f["ext"]))
            write(path, raw, packed=f["ext"] in files.TEXT)
            at[f["id"]] = path
            return path, f

        sie_name = f"{file_name(book, fy)}.se"
        write(sie_name, raw_sie)
        invoices = {r["entry_id"]: r["id"] for r in book.q("SELECT id, entry_id FROM invoices WHERE status='issued' AND entry_id IS NOT NULL")}
        register, machine, journal = [], [], []
        for e in entries:
            v = voucher(e)
            total = book.q1("SELECT COALESCE(SUM(debit_cents), 0) FROM lines WHERE entry_id=?", (e["id"],))[0]
            head = [v, e["entry_date"], e["description"], _kr(total)]
            docs = []
            for t in book.q("SELECT * FROM attachments WHERE entry_id=? AND removed_at IS NULL ORDER BY id", (e["id"],)):
                d = {"label": t["label"], "url": t["url"], "ref": t["ref"], "sha256": t["sha256"]}
                if files.REF.fullmatch(t["ref"] or ""):
                    path, f = keep(t["ref"], "underlag", f"{v}_{e['entry_date']}", os.path.splitext(t["label"])[0])
                    d |= {"file": path, "name": f["name"], "sha256": f["sha256"]}
                docs.append(d)
            if e["id"] in invoices:
                blob, name = invoicing.pdf_of(book, invoices[e["id"]])
                path = free(f"fakturor/{v}_{files.clean_name(name, 'pdf')}")
                write(path, blob)
                docs.append({"label": os.path.splitext(name)[0].replace("-", " ").capitalize(), "url": None, "ref": None, "sha256": hashlib.sha256(blob).hexdigest(),
                             "file": path, "name": name})
            for d in docs:
                here = d.get("file") or ("rapporter/utlagg.csv" if (d["ref"] or "").startswith("expense_report:") else None)
                register.append(head + [d["label"], here, d["url"] or (None if here else d["ref"]), d["sha256"]])
            if not docs:
                register.append(head + ["(rättelse)" if e["reverses_id"] else "(inget underlag)", None, None, None])  # a correction rests on what it corrects
            if docs:
                machine.append({"series": e["series"], "number": e["number"], "date": e["entry_date"], "documents": docs})
            for ln in book.q("SELECT account_code, debit_cents, credit_cents, description FROM lines WHERE entry_id=? ORDER BY id", (e["id"],)):
                journal.append((e, v, ln))

        write("register.csv", _table(["Verifikation", "Datum", "Text", "Belopp", "Underlag", "Fil", "Finns på annat håll", "SHA-256"], register))
        for s in book.q("SELECT * FROM bank_statements WHERE date_from<=? AND date_to>=? ORDER BY account_code, date_from", (to, frm)):
            if files.REF.fullmatch(s["doc_ref"] or ""):
                keep(s["doc_ref"], "kontoutdrag", s["account_code"], f"{s['date_from']}_{s['date_to']}")

        # --- for reading
        inc = reports.income_statement(book, fiscal_year=fy)
        rows = [r for s in inc["sections"] if s["accounts"] for r in
                [[None, s["label"], None]] + [[a["account_code"], a["account_name"], _kr(a["amount_cents"])] for a in s["accounts"]] + [[None, f"Summa {s['label']}", _kr(s["amount_cents"])]]]
        write("rapporter/resultatrakning.csv", _table(["Konto", "Namn", "Belopp"], rows + [[None, "Årets resultat", _kr(inc["net_result_cents"])]]))
        bs = reports.balance_sheet(book, to_date=to)
        rows = [r for s in bs["sections"] if s["accounts"] for r in
                [[None, s["label"], None]] + [[a["account_code"], a["account_name"], _kr(a["balance_cents"])] for a in s["accounts"]] + [[None, f"Summa {s['label']}", _kr(s["amount_cents"])]]]
        write("rapporter/balansrakning.csv", _table(["Konto", "Namn", "Belopp"], rows + [[None, "Summa tillgångar", _kr(bs["total_assets_cents"])],
              [None, "Summa eget kapital och skulder", _kr(bs["total_equity_liabilities_cents"])]]))
        tb = reports.trial_balance(book, fiscal_year=fy)["accounts"]
        write("rapporter/saldobalans.csv", _table(["Konto", "Namn", "Ingående", "Debet", "Kredit", "Utgående"],
              [[a["account_code"], a["account_name"], *(_kr(a[k] or 0) for k in ("opening_cents", "debit_cents", "credit_cents", "closing_cents"))] for a in tb]))
        write("rapporter/grundbok.csv", _table(["Verifikation", "Datum", "Text", "Konto", "Namn", "Debet", "Kredit", "Radtext"],
              [[v, e["entry_date"], e["description"], ln[0], names.get(ln[0]), _kr(ln[1]), _kr(ln[2]), ln[3]] for e, v, ln in sorted(journal, key=lambda x: (x[0]["entry_date"], x[0]["id"]))]))
        run, rows, last = {a["account_code"]: a["opening_cents"] or 0 for a in tb}, [], None
        for e, v, ln in sorted(journal, key=lambda x: (x[2][0], x[0]["entry_date"], x[0]["id"])):
            if ln[0] != last:
                last = ln[0]
                rows.append([ln[0], names.get(ln[0]), frm, None, "Ingående saldo", None, None, _kr(run.get(ln[0], 0))])
            run[ln[0]] = run.get(ln[0], 0) + ln[1] - ln[2]
            rows.append([ln[0], names.get(ln[0]), e["entry_date"], v, e["description"], _kr(ln[1]), _kr(ln[2]), _kr(run[ln[0]])])
        write("rapporter/huvudbok.csv", _table(["Konto", "Namn", "Datum", "Verifikation", "Text", "Debet", "Kredit", "Saldo"], rows))
        ex = book.q("SELECT e.*, p.name person, r.entry_id FROM expenses e JOIN expense_people p ON p.id=e.person_id LEFT JOIN expense_reports r ON r.id=e.report_id "
                    "WHERE e.spent_on BETWEEN ? AND ? ORDER BY e.spent_on, e.id", (frm, to))
        if ex:
            import expenses
            on = {e["id"]: voucher(e) for e in entries}
            rows = []
            for x in ex:
                x = expenses._with_receipt(book, dict(x))
                m = files.REF.fullmatch(x["doc_ref"] or "")
                rows.append([on.get(x["entry_id"]) or "", x["spent_on"], x["person"], x["merchant"], x["purpose"], x["account_code"], _kr(x["total_cents"]), _kr(x["vat_cents"]),
                             x["reference"], (at.get(int(m[1])) if m else None) or x["doc_ref"] or x["doc_url"]])
            write("rapporter/utlagg.csv", _table(["Verifikation", "Datum", "Person", "Säljare", "Syfte", "Konto", "Belopp", "Moms", "Nummer", "Kvitto"], rows))

        s = book.settings()
        write("arkiv.json", json.dumps({"format": FORMAT, "version": VERSION, "company": s["company_name"], "org_number": s["org_number"], "fiscal_year": fy,
                                        "date_from": frm, "date_to": to, "made": now_utc(), "sie": sie_name, "verifications": machine}, ensure_ascii=False, indent=1).encode())
        f = facts(book, fy)
        remarks = [f"Utlägg utan kvitto: {f['expenses_without_receipt']}."] if f["expenses_without_receipt"] else []
        remarks += [f"Filer i boken som inte hör till något: {f['files_on_nothing']}. De är inte med."] if f["files_on_nothing"] else []
        remarks += ["Underlag som inte kunde tas med:"] + [f"  {p}" for p in problems] if problems else []
        write("LÄS MIG.txt", README.format(company=s["company_name"] or book.slug, org=f", {s['org_number']}" if s["org_number"] else "", frm=frm, to=to,
                                           when=now_utc()[:16].replace("T", " "), sie=sie_name, verifications=len(entries), files=len(at), bare=f["verifications_without_document"],
                                           remarks="\n".join(remarks) + ("\n" if remarks else "")).replace("\n", "\r\n").encode())
        z.writestr("SHA256SUMS", "\n".join(sums) + "\n")
    return f | {"files": len(at), **({"problems": problems} if problems else {})}


# --- reading one back ---------------------------------------------------------------------------------

def _open(path):
    try:
        z = zipfile.ZipFile(path)
        info = z.getinfo("arkiv.json")
        if info.file_size > JSON_MAX:
            raise Refused("NOT_AN_ARCHIVE", "arkiv.json is too large to be one of AgentBook's.")
        plan = json.loads(z.read(info))
        if plan.get("format") != FORMAT or not isinstance(plan.get("verifications"), list):
            raise ValueError
        if plan.get("version") != VERSION:
            raise Refused("NEWER_ARCHIVE", f"The archive is version {plan.get('version')}; this AgentBook reads version {VERSION}.")
        return z, plan
    except (zipfile.BadZipFile, KeyError, ValueError, AttributeError):
        raise Refused("NOT_AN_ARCHIVE", "This is not a yearly archive from AgentBook (a zip with arkiv.json in it). A SIE file alone goes in with import_sie_file.") from None


def _member(z, name, limit):
    """A file in the zip by its name, never larger than it may be, whatever the zip says of itself."""
    try:
        with z.open(name) as fh:
            raw = fh.read(limit + 1)
    except (KeyError, zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError):
        return None
    return raw if len(raw) <= limit else None


def load(book, by, path, dry_run=True, confirm_other_company=False):
    """The year's verifications with their documents. What is in the book already is left as it is, and gets only the documents it lacks."""
    z, plan = _open(path)
    with z, book.lock:
        raw = _member(z, str(plan.get("sie")), 64 * 1024 * 1024)
        if not raw:
            raise Refused("NOT_AN_ARCHIVE", f"The SIE file {plan.get('sie')} is not in the archive, or is damaged.")
        res = {"fiscal_year": plan.get("fiscal_year"), "sie": sie.import_file(book, raw, None, by, dry_run=dry_run, confirm_other_company=confirm_other_company,
                                                                          file_name=str(plan.get("sie"))[:100])}
        n = {"verifications_with_documents": 0, "files": 0, "links": 0, "already_there": 0}
        bad, differ = [], []
        for v in plan["verifications"]:
            try:
                series, number, d, docs = str(v["series"]), int(v["number"]), day(v["date"], "date"), list(v["documents"])
            except (KeyError, TypeError, ValueError, Refused):
                raise Refused("NOT_AN_ARCHIVE", "arkiv.json has a verification that cannot be read.") from None
            e = book.q1("SELECT * FROM entries WHERE status='posted' AND series=? AND number=? AND fiscal_year=?", (series, number, book.fy_of(d)))
            if e and e["entry_date"] != d:
                differ.append(f"{series}{number}")
                continue
            if not e and not dry_run:
                differ.append(f"{series}{number}")
                continue
            have = [dict(t) for t in book.q("SELECT label, url, ref, sha256 FROM attachments WHERE entry_id=? AND removed_at IS NULL", (e["id"],))] if e else []
            new = []
            for doc in docs if all(isinstance(x, dict) for x in docs) else []:
                label, sha = str(doc.get("label") or "Underlag")[:200], doc.get("sha256")
                if doc.get("file"):
                    if e and str(doc["file"]).startswith("fakturor/") and book.q1("SELECT 1 FROM invoices WHERE entry_id=?", (e["id"],)):
                        n["already_there"] += 1  # the invoice itself is in this book
                        continue
                    if sha and any(h["sha256"] == sha for h in have):
                        n["already_there"] += 1
                        continue
                    blob = _member(z, str(doc["file"]), files.MAX)
                    if not blob or hashlib.sha256(blob).hexdigest() != sha:
                        bad.append(str(doc["file"])[:120])
                        continue
                    n["files"] += 1
                    if not dry_run:
                        f, _ = files.put(book, by, blob, doc.get("name") or doc["file"])
                        new.append({"label": label, "ref": f"file:{f['id']}"})
                else:
                    ref, url = str(doc.get("ref") or "") or None, str(doc.get("url") or "") or None
                    if ref and ref.startswith(OWN):
                        ref = f"arkiv {plan.get('fiscal_year')}: {ref}"
                    if not (ref or url) or any((ref and h["ref"] == ref) or (url and h["url"] == url) for h in have) or any(h["label"] == label and doc.get("ref") == h["ref"] for h in have):
                        n["already_there"] += 1
                        continue
                    n["links"] += 1
                    new.append({"label": label, "ref": ref, **({"url": url} if url else {})})
            if new or (dry_run and docs):
                n["verifications_with_documents"] += 1
            if new and not dry_run:
                book.attach(e["id"], new, by)
        res["documents"] = n | ({"damaged": bad[:50]} if bad else {}) | ({"no_such_verification": differ[:50]} if differ else {})
        res["dry_run"] = dry_run
        res["note"] = ("The verifications and their documents come in; expenses, customers, invoices and bank rows are in the archive as files to read, and do not "
                       "become expenses and invoices again. To move a whole book as it is, the operator copies its folder.")
        if dry_run:
            res["next"] = "Call again with dry_run=false to import exactly this."
        return res
