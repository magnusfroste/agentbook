"""The documents themselves: receipts, invoices, agreements, kept in the book whatever way they came.

A file lies in documents/ next to the database under its SHA-256, as it came, and the table says what it is called and who
brought it. It is referred to as file:12, wherever a document can be given: on a verification, an expense, a bank statement,
an accrual. The same bytes are one file, however many times they are sent. A file that something booked rests on cannot be
taken out.
"""
import hashlib
import os
import re
import shutil
import time
import urllib.parse

from ledger import GUARDS, Refused, now_utc, voucher

MAX = 20 * 1024 * 1024
KEEP_FREE = 512 * 1024 * 1024  # what is left on the disk for the database itself
REF = re.compile(r"file:(\d{1,12})")
LINK = {"view": None}  # set by the server: (book slug, file id) -> URL
SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
  id INTEGER PRIMARY KEY AUTOINCREMENT, sha256 TEXT NOT NULL UNIQUE, name TEXT NOT NULL, mime TEXT NOT NULL, ext TEXT NOT NULL,
  bytes INTEGER NOT NULL, added_by TEXT NOT NULL, added_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS attachments_ref ON attachments(ref) WHERE ref IS NOT NULL;
CREATE INDEX IF NOT EXISTS expenses_doc ON expenses(doc_ref) WHERE doc_ref IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS files_kept_delete BEFORE DELETE ON files
WHEN EXISTS (SELECT 1 FROM attachments t JOIN entries e ON e.id=t.entry_id WHERE t.ref='file:' || OLD.id AND e.status='posted')
BEGIN SELECT RAISE(ABORT, 'FILE_IN_USE: a posted verification rests on this file'); END;
CREATE TRIGGER IF NOT EXISTS files_kept_update BEFORE UPDATE ON files
BEGIN SELECT RAISE(ABORT, 'FILE_IS_FINAL: a file is kept as it came'); END;
"""
# where a file can be referred to: (what it is called there, SQL giving id and label)
USES = (
    ("verification", "SELECT e.id, e.series, e.number, t.removed_at FROM attachments t JOIN entries e ON e.id=t.entry_id WHERE t.ref=?"),
    ("expense", "SELECT id, spent_on, merchant, NULL FROM expenses WHERE doc_ref=?"),
    ("bank_statement", "SELECT id, date_from, date_to, NULL FROM bank_statements WHERE doc_ref=?"),
    ("plan", "SELECT id, name, NULL, NULL FROM plans WHERE doc_ref=?"),
)
UNUSED = ("NOT EXISTS (SELECT 1 FROM attachments t WHERE t.ref='file:' || f.id AND t.removed_at IS NULL) "
          "AND NOT EXISTS (SELECT 1 FROM expenses x WHERE x.doc_ref='file:' || f.id) "
          "AND NOT EXISTS (SELECT 1 FROM bank_statements s WHERE s.doc_ref='file:' || f.id) "
          "AND NOT EXISTS (SELECT 1 FROM plans p WHERE p.doc_ref='file:' || f.id)")
# by what the bytes say; the name only decides among texts and office files
MAGIC = ((b"%PDF-", "application/pdf", "pdf"), (b"\xff\xd8\xff", "image/jpeg", "jpg"), (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
         (b"GIF8", "image/gif", "gif"), (b"II*\x00", "image/tiff", "tif"), (b"MM\x00*", "image/tiff", "tif"))
OFFICE = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "zip": "application/zip",
          "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "ods": "application/vnd.oasis.opendocument.spreadsheet",
          "odt": "application/vnd.oasis.opendocument.text"}
TEXT = {"txt": "text/plain", "csv": "text/csv", "xml": "application/xml", "eml": "message/rfc822", "html": "text/html", "htm": "text/html", "json": "application/json"}
SHOWN = ("application/pdf", "image/jpeg", "image/png", "image/gif", "image/webp")  # a browser shows these; the rest are downloaded


def kind_of(raw, name):
    """(mime, extension) of what may be kept, or a refusal."""
    for start, mime, ext in MAGIC:
        if raw.startswith(start):
            return mime, ext
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp", "webp"
    if raw[4:8] == b"ftyp" and raw[8:12] in (b"heic", b"heix", b"hevc", b"mif1", b"msf1", b"heim", b"heis"):
        return "image/heic", "heic"
    if b"%PDF-" in raw[:1024]:
        return "application/pdf", "pdf"
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if raw.startswith(b"PK\x03\x04") and ext in OFFICE:
        return OFFICE[ext], ext
    if ext in TEXT and b"\x00" not in raw[:4096]:
        return TEXT[ext], ext
    raise Refused("BAD_FILE", "Not a file that can be a document here: send a PDF, a photo (JPG, PNG, HEIC, WebP, TIFF), an office file or a text file "
                  "(csv, txt, xml, eml, html), as it is, with its name.")


def clean_name(name, ext="", fallback="underlag"):
    s = re.sub(r"[\x00-\x1f\x7f<>:\"|?*]", "", str(name or "").replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")
    s = s or fallback
    if ext and not s.lower().endswith("." + ext) and not (ext == "jpg" and s.lower().endswith(".jpeg")):
        s += "." + ext
    return s if len(s) <= 150 else s[:140 - len(ext)].rstrip() + "." + (ext or "bin")


def folder(book):
    return os.path.join(book.dir, "documents")


def path_of(book, f):
    return os.path.join(folder(book), f"{f['sha256']}.{f['ext']}")


def put(book, by, raw, name):
    """Keep a file. Returns (its row, True when it is new)."""
    if not raw:
        raise Refused("EMPTY_FILE", "The file is empty.")
    if len(raw) > MAX:
        raise Refused("TOO_LARGE", f"A document may be at most {MAX // (1024 * 1024)} MB.")
    sha = hashlib.sha256(raw).hexdigest()
    mime, ext = kind_of(raw, str(name or ""))
    with book.lock:
        had = book.q1("SELECT * FROM files WHERE sha256=?", (sha,))
        p = path_of(book, had or {"sha256": sha, "ext": ext})
        if not had or not whole(book, had):  # new, or the copy on the disk is gone or changed: put it back
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if shutil.disk_usage(os.path.dirname(p)).free - len(raw) < KEEP_FREE:
                raise Refused("DISK_FULL", "The disk is nearly full: tell the operator. Nothing was kept.")
            tmp = p + ".part"
            with open(tmp, "wb") as fh:
                fh.write(raw)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, p)
            _seen.pop(p, None)
        if had:
            return dict(had), False
        with book.tx() as db:  # the file is there before anything points at it
            fid = db.execute("INSERT INTO files(sha256, name, mime, ext, bytes, added_by, added_at) VALUES (?,?,?,?,?,?,?)",
                             (sha, clean_name(name, ext), mime, ext, len(raw), by, now_utc())).lastrowid
            book.note(db, by, "file_added", None, file=fid, bytes=len(raw))
        return get(book, fid), True


def get(book, fid):
    r = book.q1("SELECT * FROM files WHERE id=?", (int(fid),))
    if not r:
        raise Refused("NO_FILE", f"There is no file:{fid} in this book. Send the file first (create_upload_link purpose=document) and use the ref it "
                      "returns; never make one up.")
    return dict(r)


def read(book, f):
    try:
        with open(path_of(book, f), "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        raise Refused("FILE_MISSING", f"file:{f['id']} ({f['name']}) is not on the disk. Send it again: the same file goes back in its place.") from None


def named(book, documents):
    """Documents that are files of the book: each must exist, and says its name and SHA-256 by itself."""
    if not isinstance(documents, (list, tuple)):
        return documents
    out = []
    for d in documents:
        ref = str(d.get("ref") or "").strip() if isinstance(d, dict) else ""
        if ref.startswith("file:"):
            m = REF.fullmatch(ref)
            if not m:
                raise Refused("NO_FILE", f"{ref!r} is not a file here: a ref is file: and the number the upload returned, like file:12.")
            f = get(book, m[1])
            ref = f"file:{f['id']}"
            d = {**d, "ref": ref, "label": str(d.get("label") or "").strip() or f["name"], "sha256": f["sha256"]}
        out.append(d)
    return out


def uses(book, fid):
    out = []
    for what, sql in USES:
        for r in book.q(sql, (f"file:{fid}",)):
            if what == "verification":
                out.append({"what": what, "entry_id": r[0], "voucher": voucher({"series": r[1], "number": r[2]}) or "draft", **({"removed": True} if r[3] else {})})
            elif what == "expense":
                out.append({"what": what, "expense_id": r[0], "spent_on": r[1], "merchant": r[2]})
            else:
                out.append({"what": what, "id": r[0], "text": " – ".join(str(x) for x in r[1:3] if x)})
    return out


def out(book, f, link=False):
    o = {"file_id": f["id"], "ref": f"file:{f['id']}", "name": f["name"], "type": f["mime"], "bytes": f["bytes"], "sha256": f["sha256"],
         "added_by": f["added_by"], "added_at": f["added_at"], "used_by": uses(book, f["id"])}
    if link and LINK["view"]:
        o["link"] = LINK["view"](book.slug, f["id"])
    return o


def received(book, f, new):
    """What the upload answers: the ref to use, and whether the file was here already."""
    o = out(book, f)
    live = [u for u in o["used_by"] if not u.get("removed")]
    if new:
        o["next"] = (f"Use document {{ref: 'file:{f['id']}'}} (or documents: [...]) where you book it: manage_expenses, manage_journal_entry, "
                     "manage_bank_statement bookings, or manage_journal_entry_document for one booked already.")
    else:
        o["already_here"] = ("The same file was in the book already" + (", and something rests on it: see used_by. Is this booked already?" if live else
                                                                       ", not used by anything yet."))
    return o


def listing(book, unattached=False, search=None, limit=100, offset=0):
    where, args = [], []
    if unattached:
        where.append(UNUSED)
    if search:
        where.append("f.name LIKE ?")
        args.append(f"%{search}%")
    sql = " FROM files f" + (" WHERE " + " AND ".join(where) if where else "")
    n, size = book.q1("SELECT COUNT(*), COALESCE(SUM(bytes), 0)" + sql, args)
    rows = book.q("SELECT f.*" + sql + " ORDER BY f.id DESC LIMIT ? OFFSET ?", (*args, max(1, min(int(limit or 100), 500)), max(0, int(offset or 0))))
    return {"total": n, "bytes": size, "files": [out(book, dict(r)) for r in rows]}


def delete(book, by, fid, reason=None):
    """Take a file out. Nothing booked may rest on it; in creative mode it comes off what it was on."""
    with book.lock:
        f = get(book, fid)
        ref, on = f"file:{f['id']}", uses(book, fid)
        if on and not book.creative:
            where = ", ".join(u.get("voucher") or f"{u['what']} {u.get('expense_id') or u.get('id')}" for u in on[:6])
            raise Refused("FILE_IN_USE", f"{ref} ({f['name']}) is the document of {where}: it stays. A wrong one is taken off the verification with "
                          "manage_journal_entry_document action=remove, and is kept in the record.")

        def go(db):
            db.execute("DELETE FROM files WHERE id=?", (f["id"],))
            book.note(db, by, "file_deleted", None, file=f["id"], name=f["name"], sha256=f["sha256"], **({"was_on": len(on)} if on else {}),
                      **({"reason": str(reason)[:300]} if reason else {}))
        with book.tx() as db:
            if on:
                with book._unguarded(db, GUARDS + ("files_kept_delete", "expense_final_update")):
                    db.execute("DELETE FROM attachments WHERE ref=?", (ref,))
                    for t in ("expenses", "bank_statements", "plans"):
                        db.execute(f"UPDATE {t} SET doc_label=NULL, doc_ref=NULL WHERE doc_ref=?", (ref,))
                    go(db)
            else:
                go(db)
        p = path_of(book, f)
        if os.path.exists(p):
            os.remove(p)
    return {"deleted": ref, "name": f["name"], **({"taken_off": on} if on else {})}


def clear(book):
    """Every file, when the whole book is emptied."""
    shutil.rmtree(folder(book), ignore_errors=True)


_seen = {}  # path -> (mtime, size, as it came?): a file is read through once, and again only when it has changed


def whole(book, f):
    p = path_of(book, f)
    try:
        st = os.stat(p)
    except FileNotFoundError:
        return False
    if st.st_size != f["bytes"]:
        return False
    known = _seen.get(p)
    if not known or known[:2] != (st.st_mtime_ns, st.st_size):
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for part in iter(lambda: fh.read(1 << 20), b""):
                h.update(part)
        known = _seen[p] = (st.st_mtime_ns, st.st_size, h.hexdigest() == f["sha256"])
    return known[2]


def damaged(book, seconds=3.0):
    """The files that are gone or no longer what came. Reading them through stops after a while and goes on the next time."""
    until, bad = time.monotonic() + seconds, []
    for f in book.q("SELECT * FROM files ORDER BY id"):
        if time.monotonic() > until:
            break
        if not whole(book, f):
            bad.append(dict(f))
    return bad


def disposition(f):
    """How a browser takes it: shown when it is safe to show, otherwise saved."""
    how = "inline" if f["mime"] in SHOWN else "attachment"
    ascii_name = re.sub(r"[^\w.\- ]", "_", f["name"].encode("ascii", "replace").decode())
    return f"{how}; filename=\"{ascii_name}\"; filename*=UTF-8''{urllib.parse.quote(f['name'])}"
