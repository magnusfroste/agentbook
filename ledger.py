"""One company's books in one SQLite file.

The rules a bookkeeper relies on are kept by the database itself, not only by this code: a posted
verification is final (its lines, date and text cannot change and it cannot be deleted), a closed
month takes no new verifications, and a verification is only posted when debit equals credit.
A correction is a mirror entry, dated in an open month. Voucher numbers are given at posting, per
series and fiscal year, so a series has no holes of its own making.

Money is integer öre (cents) everywhere. A fiscal year is named by the calendar year it ends in
("2025/26" is 2026). A month is 'YYYY-MM'.
"""
import calendar
import contextlib
import json
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import words

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("DATA_DIR", "/data")
# Creative mode: for a book being put together after the fact (a year not booked as it went, receipts found
# in the mail later) or for testing: a posted verification can be changed or deleted, a closed month reopened
# by an agent, and an SIE file imported over again from scratch. The agent does everything itself: nothing waits
# for a person's approval, whatever the settings say. Everything is still in the history. A book
# run like this is not a book under Bokföringslagen (5 kap. 5 §: an entry is permanent); the page and the
# agent are told so. ALLOW_DELETE_POSTED, its first name, still turns it on for every book.
# CREATIVE_MODE=true (or all) is every book; a list of book names (main,demo) is only those; false is none.
_ON, _OFF = ("1", "true", "yes", "on", "all"), ("", "0", "false", "no", "off", "none")


def _creative_env():
    raw = os.environ.get("CREATIVE_MODE", "").strip().lower()
    if raw in _ON or os.environ.get("ALLOW_DELETE_POSTED", "").strip().lower() in _ON:
        return True, frozenset()
    if raw in _OFF:
        return False, frozenset()
    return False, frozenset(w for w in re.split(r"[\s,]+", raw) if w)


CREATIVE, CREATIVE_BOOKS = _creative_env()
# Emptying a book in creative mode: what goes, and what stays because it is how the book is set up or its memory.
EMPTIED = ("bank_match_entries", "bank_matches", "bank_rows", "bank_statements", "plan_entries", "plans", "invoice_sends", "invoice_payments",
           "invoice_lines", "invoices", "customers", "expenses", "expense_reports", "expense_people", "attachments", "files", "lines", "entries",
           "opening_balances", "stated_openings", "periods", "filings", "year_reports")
STAYS = ("accounts", "templates", "tax_boxes", "settings", "fiscal_years", "agent_keys", "agent_seen", "history", "approvals")
# What the book follows. One country so far; another would be a pack of its own, with its chart, returns and dates.
PACK = {"id": "se-bas2026", "country": "SE", "chart": "BAS 2026", "vat_return": "SKV 4700 (2026)", "tax_return": "INK2 (2025, 2026)", "annual_report": "K2 (BFNAR 2016:10)",
        "exchange": "SIE 4", "authority": "Skatteverket, Bolagsverket"}
GUARDS = ("posted_is_final_update", "posted_is_final_delete", "posted_lines_insert", "posted_lines_update",
          "posted_lines_delete", "closed_month_delete")
SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
DEFAULT = "main"
BOOKS = {}
_books_lock = threading.Lock()

TYPES = ("asset", "liability", "equity", "revenue", "expense")
BALANCE_TYPES = ("asset", "liability", "equity")
TEMPLATE_CATEGORIES = ("revenue", "expense", "payment", "tax", "payroll", "asset", "adjustment", "general")
SETTINGS = {
    # key: (default, check, what it is)
    "company_name": ("", None, "The company's name, as on the annual report"),
    "org_number": ("", r"(\d{6}-?\d{4})?", "Organisationsnummer, NNNNNN-NNNN"),
    "currency": ("SEK", r"[A-Z]{3}", "Reporting currency"),
    "language": ("", r"(sv|en)?", "The book page's language: sv, en, or empty for the browser's (English when that is neither)"),
    "fiscal_start_month": ("1", r"([1-9]|1[0-2])", "Month 1-12 the fiscal year starts in"),
    "vat_period": ("quarterly", r"monthly|quarterly|yearly|none", "How often VAT is declared (none: not VAT-registered)"),
    "eu_trade": ("", r"(yes|no)?", "Buys OR sells goods or services across a border to another EU country (yes/no); one "
                 "purchase with reverse charge, like hosting from Germany, is enough. Decides a yearly VAT filer's date; "
                 "unset, the earliest date is shown"),
    "legal_form": ("", r"(AB|EF|HB|KB|EK|IF)?", "AB aktiebolag, EF enskild firma, HB/KB bolag, EK förening, IF ideell förening"),
    "agent_posting": ("direct", r"direct|draft", "direct: agents post; draft: what an agent books waits for a person to post it"),
    "time_zone": ("Europe/Stockholm", None, "The business's time zone: decides what 'today' is"),
    # On every invoice (mervärdesskattelagen; an AB also its registered office)
    "address": ("", r".{0,120}", "Street address, as on the invoice"),
    "postal_code": ("", r"(\d{3} ?\d{2}|[A-Za-z0-9 -]{2,10})?", "Postnummer"),
    "city": ("", r".{0,60}", "Postort"),
    "country": ("SE", r"[A-Z]{2}", "Country code, SE"),
    "vat_number": ("", r"([A-Z]{2}[0-9A-Z]{8,12})?", "Momsregistreringsnummer, SE + org number without dash + 01"),
    "f_skatt": ("yes", r"yes|no", "Godkänd för F-skatt: yes or no, printed on the invoice"),
    "registered_office": ("", r".{0,60}", "Styrelsens säte (an AB prints it on its invoices), e.g. Stockholm"),
    "bankgiro": ("", r"(\d{3,4}-\d{4})?", "Bankgiro, NNN-NNNN or NNNN-NNNN"),
    "plusgiro": ("", r"(\d{1,7}-\d)?", "Plusgiro, NNNNNN-N"),
    "iban": ("", r"([A-Z]{2}\d{2}[A-Z0-9 ]{10,30})?", "IBAN, for payments from abroad"),
    "bic": ("", r"([A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?)?", "BIC/SWIFT"),
    "invoice_email": ("", r"([^@\s]+@[^@\s]+\.[^@\s]+)?", "The company's address on invoices: replies go here, and it gets a copy of each one sent"),
    "phone": ("", r"[0-9 +()-]{0,20}", "Phone on the invoice"),
    "website": ("", r"[^\s]{0,80}", "Website on the invoice"),
    "payment_terms_days": ("30", r"\d{1,3}", "Days to pay, unless the customer has its own terms"),
    "late_interest": ("Dröjsmålsränta enligt räntelagen.", r".{0,120}", "The line about late payment interest"),
    "invoice_start_number": ("1001", r"\d{1,9}", "The first invoice's number; fixed once an invoice is issued"),
    "approvals": ("person", r"person|chat|agent", "How the person approves what waits for them: chat = the agent asks in the chat and passes the person's yes on; "
                  "person = on the book page; agent = agents approve by themselves. expense_approval, plan_approval and invoice_sending may say otherwise for one kind"),
    "invoice_sending": ("", r"(person|chat|agent)?", "Invoice emails an agent prepares: person, chat or agent (empty: as approvals)"),
    "reminder_days": ("7,14", r"(\d{1,3}(,\d{1,3}){0,4})?", "Days after the due date a payment reminder goes out, e.g. 7,14 (empty: none)"),
    "expense_approval": ("", r"(person|chat|agent)?", "Expense reports: person, chat or agent (empty: as approvals)"),
    "plan_approval": ("", r"(person|chat|agent)?", "Plans for accruals and depreciation: person, chat or agent (empty: as approvals)"),
    "mileage_rates": ('{"own_car": 2500}', r"\{.*\}", "Mileage rates in öre per mil (10 km), as JSON: {\"own_car\": 2500} is Skatteverket's tax-free 25 kr/mil for one's own car"),
}
PERSON_SETTINGS = ("agent_posting", "approvals", "invoice_sending", "expense_approval", "plan_approval", "mileage_rates")


class Refused(ValueError):
    """A refusal an agent can act on: a code and a sentence that says what to do instead."""

    def __init__(self, code, message):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


# --- small helpers ----------------------------------------------------------------------------------

def day(value, what="date"):
    """A real day as 'YYYY-MM-DD', or Refused."""
    text = str(value or "").strip()
    try:
        return date.fromisoformat(text).isoformat() if re.fullmatch(r"\d{4}-\d\d-\d\d", text) else _bad(what, text)
    except ValueError:
        return _bad(what, text)


def _bad(what, text):
    raise Refused("BAD_DATE", f"{what} must be a real day as YYYY-MM-DD, got {text[:20]!r}.")


def month_of(value):
    """'YYYY-MM' from 'YYYY-MM' or a date."""
    text = str(value or "").strip()
    if re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", text):
        return text
    return day(text, "month")[:7]


def last_day(y, m):
    return calendar.monthrange(y, m)[1]


def month_end(month):
    y, m = int(month[:4]), int(month[5:7])
    return f"{month}-{last_day(y, m):02d}"


def add_months(month, n):
    y, m = int(month[:4]), int(month[5:7]) - 1 + n
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def cents(value, what="amount"):
    """An integer amount in öre. 12500 and 12500.0 are fine; 125.5 is not (that is kronor)."""
    if isinstance(value, bool) or value is None or value == "":
        raise Refused("BAD_AMOUNT", f"{what} is required, as an integer in öre/cents (125 kr = 12500).")
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise Refused("BAD_AMOUNT", f"{what} must be an integer in öre/cents, got {str(value)[:20]!r}.") from None
    if f != int(f) or abs(f) > 10 ** 13:
        raise Refused("BAD_AMOUNT", f"{what} must be an integer in öre/cents (125,50 kr = 12550), got {value}.")
    return int(f)


def kr(c):
    """A display string, for messages only."""
    s = f"{abs(c) / 100:,.2f}".replace(",", " ").replace(".", ",")
    return ("−" if c < 0 else "") + s + " kr"


def now_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def voucher(r):
    return f"{r['series']}{r['number']}" if r["number"] is not None else None


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS accounts(
  code TEXT PRIMARY KEY CHECK (code GLOB '[0-9][0-9][0-9][0-9]*'),
  name TEXT NOT NULL,
  type TEXT NOT NULL CHECK (type IN ('asset','liability','equity','revenue','expense')),
  category TEXT NOT NULL DEFAULT '',
  normal_balance TEXT NOT NULL CHECK (normal_balance IN ('debit','credit')),
  active INTEGER NOT NULL DEFAULT 1,
  origin TEXT NOT NULL DEFAULT 'bas');
CREATE TABLE IF NOT EXISTS tax_boxes(
  box TEXT NOT NULL, account_code TEXT NOT NULL REFERENCES accounts(code), PRIMARY KEY (box, account_code));
CREATE TABLE IF NOT EXISTS fiscal_years(
  key INTEGER PRIMARY KEY, date_from TEXT NOT NULL, date_to TEXT NOT NULL, label TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS entries(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  series TEXT NOT NULL DEFAULT 'A' CHECK (series GLOB '[A-Z]*' AND length(series) <= 4),
  number INTEGER,
  fiscal_year INTEGER NOT NULL,
  entry_date TEXT NOT NULL,
  description TEXT NOT NULL,
  reference TEXT,
  status TEXT NOT NULL CHECK (status IN ('draft','posted')),
  origin TEXT NOT NULL DEFAULT 'agent',
  template_id INTEGER,
  reverses_id INTEGER REFERENCES entries(id),
  reversed_by_id INTEGER REFERENCES entries(id),
  created_by TEXT NOT NULL, created_at TEXT NOT NULL,
  posted_by TEXT, posted_at TEXT,
  UNIQUE (series, fiscal_year, number));
CREATE INDEX IF NOT EXISTS entries_date ON entries(entry_date);
CREATE TABLE IF NOT EXISTS lines(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER NOT NULL REFERENCES entries(id),
  account_code TEXT NOT NULL REFERENCES accounts(code),
  debit_cents INTEGER NOT NULL DEFAULT 0 CHECK (debit_cents >= 0),
  credit_cents INTEGER NOT NULL DEFAULT 0 CHECK (credit_cents >= 0),
  description TEXT,
  CHECK ((debit_cents > 0 AND credit_cents = 0) OR (credit_cents > 0 AND debit_cents = 0)));
CREATE INDEX IF NOT EXISTS lines_entry ON lines(entry_id);
CREATE INDEX IF NOT EXISTS lines_account ON lines(account_code);
CREATE TABLE IF NOT EXISTS attachments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER NOT NULL REFERENCES entries(id),
  label TEXT NOT NULL, url TEXT, ref TEXT, sha256 TEXT,
  added_by TEXT NOT NULL, added_at TEXT NOT NULL,
  removed_by TEXT, removed_at TEXT, removed_reason TEXT,
  expense_id INTEGER);  -- the receipt of one expense in a booked report, added after it was booked
CREATE TABLE IF NOT EXISTS templates(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT 'general',
  keywords TEXT NOT NULL DEFAULT '[]', lines TEXT NOT NULL,
  usage_count INTEGER NOT NULL DEFAULT 0, origin TEXT NOT NULL DEFAULT 'bas', active INTEGER NOT NULL DEFAULT 1,
  created_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS opening_balances(
  account_code TEXT PRIMARY KEY REFERENCES accounts(code), amount_cents INTEGER NOT NULL);
-- What a file (or an earlier start of the books) says a year opened with: kept to compare with, never used in a balance.
CREATE TABLE IF NOT EXISTS stated_openings(
  fiscal_year INTEGER NOT NULL, account_code TEXT NOT NULL, amount_cents INTEGER NOT NULL,
  source TEXT NOT NULL, noted_at TEXT NOT NULL, PRIMARY KEY (fiscal_year, account_code));
CREATE TABLE IF NOT EXISTS periods(
  month TEXT PRIMARY KEY, fiscal_year INTEGER NOT NULL, closed_by TEXT NOT NULL, closed_at TEXT NOT NULL,
  notes TEXT, debit_cents INTEGER, entry_count INTEGER);
CREATE TABLE IF NOT EXISTS filings(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL, period_from TEXT, period_to TEXT NOT NULL, due_date TEXT, filed_at TEXT NOT NULL,
  reference TEXT, amount_cents INTEGER, notes TEXT, recorded_by TEXT NOT NULL, recorded_at TEXT NOT NULL,
  UNIQUE (kind, period_to));
CREATE TABLE IF NOT EXISTS agent_keys(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, hash TEXT NOT NULL UNIQUE, hint TEXT NOT NULL,
  created_at TEXT NOT NULL, created_by TEXT NOT NULL, revoked_at TEXT, revoked_by TEXT);
CREATE TABLE IF NOT EXISTS agent_seen(name TEXT PRIMARY KEY, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, by TEXT NOT NULL, action TEXT NOT NULL,
  entry_id INTEGER, detail TEXT);

-- A posted verification is final.
CREATE TRIGGER IF NOT EXISTS posted_is_final_update
BEFORE UPDATE OF series, number, fiscal_year, entry_date, description, reference, status, origin ON entries
WHEN OLD.status = 'posted'
BEGIN SELECT RAISE(ABORT, 'POSTED_IS_FINAL: a posted verification cannot change; book a correction'); END;
CREATE TRIGGER IF NOT EXISTS posted_is_final_delete BEFORE DELETE ON entries WHEN OLD.status = 'posted'
BEGIN SELECT RAISE(ABORT, 'POSTED_IS_FINAL: a posted verification cannot be deleted; book a correction'); END;
CREATE TRIGGER IF NOT EXISTS posted_lines_insert BEFORE INSERT ON lines
WHEN (SELECT status FROM entries WHERE id = NEW.entry_id) = 'posted'
BEGIN SELECT RAISE(ABORT, 'POSTED_IS_FINAL: lines of a posted verification cannot change'); END;
CREATE TRIGGER IF NOT EXISTS posted_lines_update BEFORE UPDATE ON lines
WHEN (SELECT status FROM entries WHERE id = OLD.entry_id) = 'posted'
BEGIN SELECT RAISE(ABORT, 'POSTED_IS_FINAL: lines of a posted verification cannot change'); END;
CREATE TRIGGER IF NOT EXISTS posted_lines_delete BEFORE DELETE ON lines
WHEN (SELECT status FROM entries WHERE id = OLD.entry_id) = 'posted'
BEGIN SELECT RAISE(ABORT, 'POSTED_IS_FINAL: lines of a posted verification cannot change'); END;

-- Debit equals credit, at least two lines, before anything is posted.
CREATE TRIGGER IF NOT EXISTS balanced_to_post BEFORE UPDATE OF status ON entries
WHEN NEW.status = 'posted' AND (
  (SELECT COALESCE(SUM(debit_cents), 0) - COALESCE(SUM(credit_cents), 0) FROM lines WHERE entry_id = NEW.id) <> 0
  OR (SELECT COUNT(*) FROM lines WHERE entry_id = NEW.id) < 2)
BEGIN SELECT RAISE(ABORT, 'UNBALANCED: debit must equal credit, over at least two lines'); END;

-- A closed month takes nothing new.
CREATE TRIGGER IF NOT EXISTS closed_month_insert BEFORE INSERT ON entries
WHEN EXISTS (SELECT 1 FROM periods WHERE month = substr(NEW.entry_date, 1, 7))
BEGIN SELECT RAISE(ABORT, 'PERIOD_CLOSED: the month is closed; date the verification in an open month'); END;
CREATE TRIGGER IF NOT EXISTS closed_month_post BEFORE UPDATE OF status ON entries
WHEN NEW.status = 'posted' AND EXISTS (SELECT 1 FROM periods WHERE month = substr(NEW.entry_date, 1, 7))
BEGIN SELECT RAISE(ABORT, 'PERIOD_CLOSED: the month is closed; date the verification in an open month'); END;
CREATE TRIGGER IF NOT EXISTS closed_month_delete BEFORE DELETE ON entries
WHEN EXISTS (SELECT 1 FROM periods WHERE month = substr(OLD.entry_date, 1, 7))
BEGIN SELECT RAISE(ABORT, 'PERIOD_CLOSED: the month is closed'); END;

-- Invoices. An issued invoice is final, like a posted verification: it is corrected by a credit note.
CREATE TABLE IF NOT EXISTS customers(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, org_number TEXT, vat_number TEXT, email TEXT, cc TEXT,
  address TEXT, postal_code TEXT, city TEXT, country TEXT NOT NULL DEFAULT 'SE',
  contact TEXT, payment_terms_days INTEGER, language TEXT NOT NULL DEFAULT 'sv' CHECK (language IN ('sv','en')),
  notes TEXT, active INTEGER NOT NULL DEFAULT 1,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT);
CREATE TABLE IF NOT EXISTS invoices(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL DEFAULT 'invoice' CHECK (kind IN ('invoice','credit')),
  number INTEGER UNIQUE,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','issued')),
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  credit_of INTEGER REFERENCES invoices(id),
  invoice_date TEXT NOT NULL, delivery_date TEXT, due_date TEXT,
  currency TEXT NOT NULL DEFAULT 'SEK',
  vat_treatment TEXT NOT NULL DEFAULT 'domestic',
  your_reference TEXT, our_reference TEXT, note TEXT, vat_note TEXT,
  net_cents INTEGER NOT NULL DEFAULT 0, vat_cents INTEGER NOT NULL DEFAULT 0, total_cents INTEGER NOT NULL DEFAULT 0,
  ocr TEXT, seller TEXT, buyer TEXT,
  entry_id INTEGER REFERENCES entries(id), pdf BLOB, pdf_sha256 TEXT,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL, issued_by TEXT, issued_at TEXT,
  sent_at TEXT, send_request TEXT, reminders INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS invoices_customer ON invoices(customer_id);
CREATE TABLE IF NOT EXISTS invoice_lines(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_id INTEGER NOT NULL REFERENCES invoices(id),
  position INTEGER NOT NULL, description TEXT NOT NULL,
  quantity_milli INTEGER NOT NULL, unit TEXT, unit_price_cents INTEGER NOT NULL,
  vat_rate INTEGER NOT NULL CHECK (vat_rate IN (0, 6, 12, 25)),
  account_code TEXT NOT NULL REFERENCES accounts(code), net_cents INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS invoice_lines_invoice ON invoice_lines(invoice_id);
CREATE TABLE IF NOT EXISTS invoice_payments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_id INTEGER NOT NULL REFERENCES invoices(id),
  paid_on TEXT NOT NULL, amount_cents INTEGER NOT NULL, account_code TEXT NOT NULL,
  reference TEXT, entry_id INTEGER REFERENCES entries(id), by TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS invoice_sends(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_id INTEGER NOT NULL REFERENCES invoices(id),
  kind TEXT NOT NULL CHECK (kind IN ('invoice','reminder')),
  channel TEXT NOT NULL CHECK (channel IN ('email','other')),
  recipients INTEGER NOT NULL DEFAULT 0, subject TEXT, message_id TEXT,
  prepared_by TEXT, sent_by TEXT NOT NULL, at TEXT NOT NULL, note TEXT);

CREATE TRIGGER IF NOT EXISTS issued_is_final_update
BEFORE UPDATE OF kind, number, status, customer_id, credit_of, invoice_date, delivery_date, due_date, currency,
  vat_treatment, your_reference, our_reference, note, vat_note, net_cents, vat_cents, total_cents, ocr, seller, buyer,
  entry_id, pdf, pdf_sha256 ON invoices
WHEN OLD.status = 'issued'
BEGIN SELECT RAISE(ABORT, 'ISSUED_IS_FINAL: an issued invoice cannot change; credit it and issue a new one'); END;
CREATE TRIGGER IF NOT EXISTS issued_is_final_delete BEFORE DELETE ON invoices WHEN OLD.status = 'issued'
BEGIN SELECT RAISE(ABORT, 'ISSUED_IS_FINAL: an issued invoice cannot be deleted; credit it'); END;
CREATE TRIGGER IF NOT EXISTS issued_lines_insert BEFORE INSERT ON invoice_lines
WHEN (SELECT status FROM invoices WHERE id = NEW.invoice_id) = 'issued'
BEGIN SELECT RAISE(ABORT, 'ISSUED_IS_FINAL: the lines of an issued invoice cannot change'); END;
CREATE TRIGGER IF NOT EXISTS issued_lines_update BEFORE UPDATE ON invoice_lines
WHEN (SELECT status FROM invoices WHERE id = OLD.invoice_id) = 'issued'
BEGIN SELECT RAISE(ABORT, 'ISSUED_IS_FINAL: the lines of an issued invoice cannot change'); END;
CREATE TRIGGER IF NOT EXISTS issued_lines_delete BEFORE DELETE ON invoice_lines
WHEN (SELECT status FROM invoices WHERE id = OLD.invoice_id) = 'issued'
BEGIN SELECT RAISE(ABORT, 'ISSUED_IS_FINAL: the lines of an issued invoice cannot change'); END;
CREATE TRIGGER IF NOT EXISTS payments_kept_update BEFORE UPDATE ON invoice_payments
BEGIN SELECT RAISE(ABORT, 'PAYMENT_IS_KEPT: record a correcting payment instead'); END;
CREATE TRIGGER IF NOT EXISTS payments_kept_delete BEFORE DELETE ON invoice_payments
BEGIN SELECT RAISE(ABORT, 'PAYMENT_IS_KEPT: record a correcting payment instead'); END;
CREATE TRIGGER IF NOT EXISTS sends_kept_update BEFORE UPDATE ON invoice_sends
BEGIN SELECT RAISE(ABORT, 'HISTORY_IS_KEPT'); END;
CREATE TRIGGER IF NOT EXISTS sends_kept_delete BEFORE DELETE ON invoice_sends
BEGIN SELECT RAISE(ABORT, 'HISTORY_IS_KEPT'); END;

-- Expenses (utlägg): what a person paid for the company, reported per person and period, approved,
-- booked against what the company owes them, and paid back.
CREATE TABLE IF NOT EXISTS expense_people(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT,
  kind TEXT NOT NULL DEFAULT 'employee' CHECK (kind IN ('employee','owner')),
  active INTEGER NOT NULL DEFAULT 1, created_by TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS expense_people_name ON expense_people(lower(name));
CREATE TABLE IF NOT EXISTS expense_reports(
  id INTEGER PRIMARY KEY AUTOINCREMENT, person_id INTEGER NOT NULL REFERENCES expense_people(id),
  title TEXT NOT NULL, period_from TEXT NOT NULL, period_to TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','approved','paid')),
  total_cents INTEGER NOT NULL DEFAULT 0, liability_account TEXT NOT NULL REFERENCES accounts(code),
  entry_id INTEGER REFERENCES entries(id), approved_by TEXT, approved_at TEXT,
  paid_on TEXT, paid_via TEXT, paid_entry_id INTEGER REFERENCES entries(id), paid_by TEXT,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS expenses(
  id INTEGER PRIMARY KEY AUTOINCREMENT, person_id INTEGER NOT NULL REFERENCES expense_people(id),
  report_id INTEGER REFERENCES expense_reports(id),
  kind TEXT NOT NULL DEFAULT 'receipt' CHECK (kind IN ('receipt','mileage')),
  spent_on TEXT NOT NULL, merchant TEXT, purpose TEXT NOT NULL,
  account_code TEXT NOT NULL REFERENCES accounts(code),
  total_cents INTEGER NOT NULL CHECK (total_cents > 0), vat_cents INTEGER NOT NULL DEFAULT 0 CHECK (vat_cents >= 0),
  vat_rate INTEGER, distance_km_tenths INTEGER, rate_key TEXT, rate_cents INTEGER,
  attendees TEXT, doc_label TEXT, doc_url TEXT, doc_ref TEXT,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS expenses_person ON expenses(person_id, report_id);

-- What the person and the agent say about a year that its verifications do not: for INK2 (kind ink2) and the annual report (annual).
CREATE TABLE IF NOT EXISTS year_reports(
  fiscal_year INTEGER NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('ink2','annual')), data TEXT NOT NULL,
  updated_by TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (fiscal_year, kind));

CREATE TRIGGER IF NOT EXISTS expense_final_update BEFORE UPDATE ON expenses
WHEN OLD.report_id IS NOT NULL AND (SELECT status FROM expense_reports WHERE id = OLD.report_id) <> 'submitted'
BEGIN SELECT RAISE(ABORT, 'EXPENSE_IS_FINAL: an expense in an approved report cannot change; book a correction'); END;
CREATE TRIGGER IF NOT EXISTS expense_final_delete BEFORE DELETE ON expenses
WHEN OLD.report_id IS NOT NULL AND (SELECT status FROM expense_reports WHERE id = OLD.report_id) <> 'submitted'
BEGIN SELECT RAISE(ABORT, 'EXPENSE_IS_FINAL: an expense in an approved report cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS expense_report_final_update
BEFORE UPDATE OF person_id, title, period_from, period_to, total_cents, liability_account, entry_id ON expense_reports
WHEN OLD.status <> 'submitted'
BEGIN SELECT RAISE(ABORT, 'REPORT_IS_FINAL: an approved expense report cannot change'); END;
CREATE TRIGGER IF NOT EXISTS expense_report_paid_final BEFORE UPDATE ON expense_reports
WHEN OLD.status = 'paid' OR (OLD.status = 'approved' AND NEW.status = 'submitted')
BEGIN SELECT RAISE(ABORT, 'REPORT_IS_FINAL: an approved or paid expense report does not go back'); END;
CREATE TRIGGER IF NOT EXISTS expense_report_final_delete BEFORE DELETE ON expense_reports WHEN OLD.status <> 'submitted'
BEGIN SELECT RAISE(ABORT, 'REPORT_IS_FINAL: an approved expense report cannot be deleted'); END;

-- History is written once.
CREATE TRIGGER IF NOT EXISTS history_kept_update BEFORE UPDATE ON history
BEGIN SELECT RAISE(ABORT, 'HISTORY_IS_KEPT'); END;
CREATE TRIGGER IF NOT EXISTS history_kept_delete BEFORE DELETE ON history
BEGIN SELECT RAISE(ABORT, 'HISTORY_IS_KEPT'); END;
"""


CHART_VERSION = "2026"
# A book made with BAS 2024 gets BAS 2026 (_migrate_chart) and keeps the old accounts it uses, as origin KEPT. MEANS are
# the numbers BAS has given to something else, or that say something narrower now: one in use keeps its old name too.
KEPT = "bas2024"
MEANS = {"1230", "1240", "1250", "1260", "2127", "2137", "4000", "4010", "4060", "4080", "4400", "4500", "5530", "5980"}
# An asset of the old kinds goes with its own depreciation: the whole group is kept, and the cost account
OLD_ASSETS = {"123": "7833", "124": "7834", "125": "7835", "126": "7836"}
FREE_ACCOUNT = "(Fritt konto"  # BAS leaves the number to the company: what it calls it is the name
# Every column with an account in it
ACCOUNT_COLUMNS = (("lines", "account_code"), ("opening_balances", "account_code"), ("stated_openings", "account_code"),
                   ("invoice_lines", "account_code"), ("invoice_payments", "account_code"), ("expense_reports", "liability_account"),
                   ("expenses", "account_code"), ("plans", "result_account"), ("plans", "balance_account"), ("bank_statements", "account_code"),
                   ("bank_match_entries", "account_code"), ("tax_boxes", "account_code"))
TEMPLATES_VERSION = "7"
# Each version's corrections, as (old name, the accounts it had, its place in the shipped file): v2 put 43
# templates on the BAS accounts their names promise, v3 makes "Ägarinsättning" (2010, a sole trader's equity)
# an owner's loan to a company (2893), v4 puts the year-end entries right: tax on 2512, the result on 2099,
# v5 puts meals with customers and staff on the accounts that are not deductible (6072, 7632),
# v6 follows the food VAT: 6 % from 2026-04-01 to 2027-12-31, v7 moves four to their accounts in BAS 2026. Where only the percent changes, old_pcts tells
# the shipped template from one changed by hand.
SEED_TEMPLATES = 98
TEMPLATE_FIXES = {"2": "template_fixes_v2.json", "3": "template_fixes_v3.json", "4": "template_fixes_v4.json",
                  "5": "template_fixes_v5.json", "6": "template_fixes_v6.json", "7": "template_fixes_v7.json"}
# A verification that should have its underlag here: posted, and not a reversal (its document is the original's).
# The same rule for the list, check_books and the month checklist; SIE imports are counted apart, since their
# underlag is in the system they came from.
NEEDS_DOCUMENT = ("e.status='posted' AND e.reverses_id IS NULL AND NOT EXISTS (SELECT 1 FROM attachments t "
                  "WHERE t.entry_id=e.id AND t.removed_at IS NULL)")


GROUP = "(gruppkonto)"  # BAS's headings: they can be booked on, but the accounts under them say more


def _load(name):
    with open(os.path.join(HERE, "data", name), encoding="utf-8") as f:
        return json.load(f)


@lru_cache(maxsize=None)
def old_names():
    """{code: name} of BAS 2024, as the books made with it have it."""
    return {r[0]: r[1] for r in _load("bas2024_accounts.json")}


@lru_cache(maxsize=None)
def chart():
    """{code: row} of the chart a book has now."""
    return {r[0]: r for r in _load("bas2026_accounts.json")}


def book(slug):
    """The book named slug, opened once per process."""
    with _books_lock:
        if slug not in BOOKS:
            BOOKS[slug] = Book(slug)
        return BOOKS[slug]


class Book:
    @property
    def creative(self):
        """CREATIVE_MODE covers this book: every book, or this one named in the list."""
        return CREATIVE or self.slug in CREATIVE_BOOKS

    @property
    def holds_drafts(self):
        """What an agent books waits as a draft for a person. Never in creative mode, where the agent does it all."""
        return self.setting("agent_posting") == "draft" and not self.creative

    def __init__(self, slug, path=None):
        if not SLUG.fullmatch(slug):
            raise ValueError("a book's name is a-z, 0-9 and -")
        self.slug = slug
        self.dir = os.path.dirname(path) if path else os.path.join(DATA, "books", slug)
        os.makedirs(self.dir, exist_ok=True)
        self.path = path or os.path.join(self.dir, "book.sqlite")
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA synchronous = FULL")
        self.db.executescript(SCHEMA)
        import bank
        self.db.executescript(bank.SCHEMA)
        import plans
        self.db.executescript(plans.SCHEMA)
        import approvals
        self.db.executescript(approvals.SCHEMA)
        import files
        self.db.executescript(files.SCHEMA)
        if not self.q1("SELECT 1 FROM accounts LIMIT 1"):
            self.seed()
        self.migrate()

    def migrate(self):
        """Bring a book made by an earlier version up to date."""
        if not self.q1("SELECT 1 FROM settings WHERE key='approvals'"):  # before 0.19.0: the page, for each kind not opened to agents
            with self.tx() as db:
                db.execute("INSERT INTO settings(key, value) VALUES ('approvals', 'person')")
                db.execute("UPDATE settings SET value='' WHERE value='person' AND key IN ('expense_approval', 'plan_approval', 'invoice_sending')")
        for table in ("entries", "expenses"):
            if "idempotency_key" not in {r[1] for r in self.q(f"PRAGMA table_info({table})")}:
                with self.tx() as db:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN idempotency_key TEXT")
            self.q(f"CREATE UNIQUE INDEX IF NOT EXISTS {table}_idempotency ON {table}(idempotency_key) WHERE idempotency_key IS NOT NULL")
        have = {r[1] for r in self.q("PRAGMA table_info(expenses)")}
        for col, typ in (("reverse_charge", "TEXT"), ("foreign_vat_cents", "INTEGER NOT NULL DEFAULT 0"), ("reference", "TEXT")):
            if col not in have:
                with self.tx() as db:
                    db.execute(f"ALTER TABLE expenses ADD COLUMN {col} {typ}")
        if "expense_id" not in {r[1] for r in self.q("PRAGMA table_info(attachments)")}:
            with self.tx() as db:
                db.execute("ALTER TABLE attachments ADD COLUMN expense_id INTEGER")
        self._migrate_templates()  # first: which accounts the chart may drop depends on it
        self._migrate_chart()
        self._migrate_boxes()

    def kept(self):
        """The accounts this book has from BAS 2024, that BAS 2026 lacks or means something else by."""
        return {r[0] for r in self.q("SELECT code FROM accounts WHERE origin=?", (KEPT,))}

    def _old_in_use(self, fixed=True):
        """Of the accounts BAS 2026 dropped or gave to something else, those this book needs as they were: something is
        booked on them or points at them, or someone gave them a name of their own. fixed: the shipped templates are corrected already, so what
        is left in them is there because the book uses it."""
        old, new = old_names(), set(chart())
        at_stake = {c for c in old if c not in new or c in MEANS}
        rows = {r[0]: r[1] for r in self.q("SELECT code, name FROM accounts WHERE origin='bas'") if r[0] in at_stake}
        used = {c for c, name in rows.items() if name != old[c]}
        for table, col in ACCOUNT_COLUMNS:
            used |= {r[0] for r in self.q(f"SELECT DISTINCT {col} FROM {table}")} & set(rows)
        for lines, origin in self.q("SELECT lines, origin FROM templates"):
            codes = {ln["account_code"] for ln in json.loads(lines)} & set(rows)
            used |= codes if origin != "bas" else codes - new if fixed else set()
        for group, cost in OLD_ASSETS.items():
            if any(c.startswith(group) for c in used):
                used |= {c for c in rows if c.startswith(group) or c == cost}
        return used

    def _migrate_chart(self):
        """BAS 2024 to BAS 2026: the new accounts and names come in, and what the book does not use of the old goes.
        Nothing booked moves: an account in use stays, with its name when the number means something else now."""
        if self.setting("chart") == CHART_VERSION:
            return
        old, new = old_names(), chart()
        used = self._old_in_use()
        renamed, dropped = 0, 0
        with self.tx() as db:
            have = {r[0]: (r[1], r[2]) for r in db.execute("SELECT code, name, origin FROM accounts")}
            for code, (name, origin) in have.items():
                if origin != "bas" or code not in old:
                    continue
                if code in used:
                    db.execute("UPDATE accounts SET origin=? WHERE code=?", (KEPT, code))
                elif code not in new:
                    db.execute("DELETE FROM accounts WHERE code=?", (code,))
                    dropped += 1
                elif name == old[code]:
                    r = new[code]
                    db.execute("UPDATE accounts SET name=?, category=?" + (", active=0" if r[1].startswith(FREE_ACCOUNT) else "")
                               + " WHERE code=?", (r[1], r[3], code))
                    renamed += r[1] != name
            added = [r for c, r in new.items() if c not in have]
            db.executemany("INSERT INTO accounts(code, name, type, category, normal_balance, active, origin) VALUES (?,?,?,?,?,?, 'bas')", added)
            names = dict(db.execute("SELECT code, name FROM accounts").fetchall())
            for tid, raw in db.execute("SELECT id, lines FROM templates").fetchall():
                lines = json.loads(raw)
                for ln in lines:
                    if ln["account_code"] in names and ln.get("account_name") in ("", None, old.get(ln["account_code"])):
                        ln["account_name"] = names[ln["account_code"]]
                db.execute("UPDATE templates SET lines=? WHERE id=?", (json.dumps(lines, ensure_ascii=False), tid))
            db.execute("INSERT INTO settings(key, value) VALUES ('chart', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (CHART_VERSION,))
            self.note(db, "agentbook", "chart_updated", chart=PACK["chart"], added=len(added), renamed=renamed, removed=dropped, kept=sorted(used))

    def _migrate_templates(self):
        """The templates' corrections since the book's version (TEMPLATE_FIXES), applied in order. A template a
        person or agent changed is left as it is."""
        have_version = self.setting("templates_version") or "1"
        if have_version == TEMPLATES_VERSION:
            return
        new = _load("bas_templates.json")
        in_use = self._old_in_use(fixed=False) if self.setting("chart") != CHART_VERSION else set()
        todo = [v for v in sorted(TEMPLATE_FIXES, key=int) if int(v) > int(have_version)]
        fixes = []
        for v in todo:  # a later version's old accounts are the earlier version's new ones
            fixes += _load(TEMPLATE_FIXES[v])
        fixed, kept = [], []
        with self.tx() as db:
            for f in fixes:
                row = db.execute("SELECT id, lines FROM templates WHERE origin='bas' AND name=?", (f["old_name"],)).fetchone()
                if not row:
                    continue
                t = new[f["index"]]
                have_codes = [ln["account_code"] for ln in json.loads(row[1])]
                pcts = [[ln["debit_pct"], ln["credit_pct"]] for ln in json.loads(row[1])]
                by_pct = "old_pcts" in f
                if (have_codes == [ln["account_code"] for ln in t["lines"]] and f["old_name"] == t["name"]
                        and (not by_pct or pcts == [[ln["debit_pct"], ln["credit_pct"]] for ln in t["lines"]])):
                    continue  # already right
                if in_use & ({*f["old_accounts"], *(ln["account_code"] for ln in t["lines"])}):
                    continue  # the book stays on its accounts from BAS 2024
                if have_codes != f["old_accounts"] or (by_pct and pcts != f["old_pcts"]):
                    if not any(g is not f and g["index"] == f["index"] and g["old_accounts"] == have_codes for g in fixes):
                        kept.append(f["old_name"])
                    continue
                db.execute("UPDATE templates SET name=?, description=?, category=?, keywords=?, lines=? WHERE id=?",
                           (t["name"], t.get("description") or "", t.get("category") or "general",
                            json.dumps(t.get("keywords") or [], ensure_ascii=False),
                            json.dumps([{k: ln[k] for k in ("account_code", "account_name", "debit_pct", "credit_pct")}
                                        for ln in t["lines"]], ensure_ascii=False), row[0]))
                fixed.append(t["name"])
            have = {r[0] for r in db.execute("SELECT name FROM templates")}
            added = []
            for t in new[SEED_TEMPLATES:]:  # the ones added after the 98 a book was first given
                if t["name"] in have or t["name"] in {x["old_name"] for x in fixes}:
                    continue
                db.execute("INSERT INTO templates(name, description, category, keywords, lines, origin, created_at) "
                           "VALUES (?,?,?,?,?, 'bas', ?)",
                           (t["name"], t.get("description") or "", t.get("category") or "general",
                            json.dumps(t.get("keywords") or [], ensure_ascii=False),
                            json.dumps([{k: ln[k] for k in ("account_code", "account_name", "debit_pct", "credit_pct")}
                                        for ln in t["lines"]], ensure_ascii=False), now_utc()))
                added.append(t["name"])
            db.execute("UPDATE accounts SET category='Sociala avgifter' WHERE code LIKE '75%' AND origin='bas' AND category='Avskrivningar'")
            db.execute("UPDATE accounts SET category='Nedskrivningar' WHERE code LIKE '77%' AND origin='bas' AND category='Av- och nedskrivningar'")
            db.execute("INSERT INTO settings(key, value) VALUES ('templates_version', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (TEMPLATES_VERSION,))
            if fixed or added or kept:
                self.note(db, "agentbook", "templates_updated", fixed=len(fixed), added=added,
                          **({"kept_as_changed": kept} if kept else {}))

    def _migrate_boxes(self):
        import vat_se
        if self.setting("box_map") == vat_se.MAP_VERSION:
            return
        with self.tx() as db:
            moved = []
            for old, acc, new in vat_se.MAP_FIXES:
                if db.execute("DELETE FROM tax_boxes WHERE box=? AND account_code=?", (old, acc)).rowcount:
                    db.execute("INSERT OR IGNORE INTO tax_boxes(box, account_code) VALUES (?,?)", (new, acc))
                    moved.append(f"{acc}: {old}→{new}")
            mapped = {r[0] for r in db.execute("SELECT account_code FROM tax_boxes")}
            known = {r[0] for r in db.execute("SELECT code, name, origin FROM accounts")  # a number the company uses for something else is in no box
                     if r[2] == "bas" or r[0] in chart() and r[1] == chart()[r[0]][1]}
            added = [(b["code"], a) for b in vat_se.BOXES for a in b.get("accounts", ()) if a in known and a not in mapped]
            db.executemany("INSERT OR IGNORE INTO tax_boxes(box, account_code) VALUES (?,?)", added)
            db.execute("INSERT INTO settings(key, value) VALUES ('box_map', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (vat_se.MAP_VERSION,))
            if moved or added:
                self.note(db, "agentbook", "tax_box_map_updated", moved=moved, added=[f"{a}: {b}" for b, a in added])

    # --- plumbing ---------------------------------------------------------------------------------
    def q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def q1(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchone()

    @contextmanager
    def tx(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
            except sqlite3.IntegrityError as e:
                self.db.execute("ROLLBACK")
                code, _, text = str(e).partition(": ")
                if code.isupper() and text:
                    raise Refused(code, text + ".") from None
                raise Refused("REFUSED", str(e)) from None
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            else:
                self.db.execute("COMMIT")

    def note(self, db, by, action, entry_id=None, **detail):
        db.execute("INSERT INTO history(at, by, action, entry_id, detail) VALUES (?,?,?,?,?)",
                   (now_utc(), by, action, entry_id, json.dumps(detail, ensure_ascii=False) if detail else None))

    def pack(self):
        """The accounting pack, and how much of its chart this book uses."""
        n = self.q1(f"SELECT COUNT(*), SUM(active), SUM(origin NOT IN ('bas', '{KEPT}')), SUM(origin='{KEPT}') FROM accounts")
        return PACK | {"accounts": n[0], "accounts_active": n[1] or 0, "accounts_added": n[2] or 0, "accounts_kept": n[3] or 0,
                       "templates": self.q1("SELECT COUNT(*) FROM templates WHERE active=1")[0]}

    def year_report(self, fy, kind):
        r = self.q1("SELECT data FROM year_reports WHERE fiscal_year=? AND kind=?", (int(fy), kind))
        return json.loads(r[0]) if r else {}

    def save_year_report(self, by, fy, kind, data, changed):
        with self.tx() as db:
            db.execute("INSERT INTO year_reports(fiscal_year, kind, data, updated_by, updated_at) VALUES (?,?,?,?,?) ON CONFLICT(fiscal_year, kind) "
                       "DO UPDATE SET data=excluded.data, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                       (int(fy), kind, json.dumps(data, ensure_ascii=False), by, now_utc()))
            self.note(db, by, f"{kind}_updated", fiscal_year=int(fy), fields=sorted(changed))

    def seed(self):
        """A new book: the whole BAS 2026 chart (the common accounts active), its posting templates,
        and the VAT return's account map."""
        import vat_se
        accounts = _load("bas2026_accounts.json")
        templates = _load("bas_templates.json")
        with self.tx() as db:
            db.executemany("INSERT OR IGNORE INTO accounts(code, name, type, category, normal_balance, active, origin) "
                           "VALUES (?,?,?,?,?,?, 'bas')", accounts)
            for t in templates:
                db.execute("INSERT INTO templates(name, description, category, keywords, lines, origin, created_at) "
                           "VALUES (?,?,?,?,?, 'bas', ?)",
                           (t["name"], t.get("description") or "", t.get("category") or "general",
                            json.dumps(t.get("keywords") or [], ensure_ascii=False),
                            json.dumps([{k: ln[k] for k in ("account_code", "account_name", "debit_pct", "credit_pct")}
                                        for ln in t["lines"]], ensure_ascii=False), now_utc()))
            known = {r[0] for r in db.execute("SELECT code FROM accounts")}
            db.executemany("INSERT OR IGNORE INTO tax_boxes(box, account_code) VALUES (?,?)",
                           [(b["code"], a) for b in vat_se.BOXES for a in b.get("accounts", ()) if a in known])
            for k, (v, _, _) in SETTINGS.items():
                db.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?,?)", (k, "chat" if k == "approvals" else v))
            db.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('templates_version', ?)", (TEMPLATES_VERSION,))
            db.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('box_map', ?)", (vat_se.MAP_VERSION,))
            db.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('chart', ?)", (CHART_VERSION,))
            self.note(db, "agentbook", "book_created", chart=PACK["chart"], accounts=len(accounts), templates=len(templates))

    # --- settings ---------------------------------------------------------------------------------
    def setting(self, key):
        r = self.q1("SELECT value FROM settings WHERE key=?", (key,))
        return r[0] if r else SETTINGS.get(key, ("",))[0]

    def settings(self):
        return {k: self.setting(k) for k in SETTINGS} | {"bridge_year": self.bridge_year()}

    def set_settings(self, changes, by):
        changed = {}
        for k, v in changes.items():
            if k not in SETTINGS:
                raise Refused("UNKNOWN_SETTING", f"{k!r} is not a setting. Settings: {', '.join(SETTINGS)}.")
            v = str(v if v is not None else "").strip()
            check = SETTINGS[k][1]
            if check and not re.fullmatch(check, v):
                raise Refused("BAD_SETTING", f"{k}: {SETTINGS[k][2]} (got {v[:40]!r}).")
            if k == "time_zone":
                try:
                    ZoneInfo(v)
                except Exception:
                    raise Refused("BAD_SETTING", f"time_zone: an IANA zone like Europe/Stockholm, got {v[:40]!r}.") from None
            if k == "fiscal_start_month" and v != self.setting(k) and self.q1("SELECT 1 FROM entries LIMIT 1"):
                raise Refused("HAS_ENTRIES", "The start month cannot change once the book has verifications: the "
                              "years already booked would move. Define the change-over year with manage_fiscal_year.")
            if k == "invoice_start_number" and v != self.setting(k) and self.q1("SELECT 1 FROM invoices WHERE number IS NOT NULL"):
                raise Refused("HAS_INVOICES", "The first invoice number is fixed once an invoice is issued: the series "
                              "has to stay unbroken.")
            if v != self.setting(k):
                changed[k] = v
        with self.tx() as db:
            for k, v in changed.items():
                db.execute("INSERT INTO settings(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, v))
            if changed:
                self.note(db, by, "settings", **changed)
        return changed

    def today(self):
        try:
            tz = ZoneInfo(self.setting("time_zone"))
        except Exception:
            tz = ZoneInfo("Europe/Stockholm")
        return datetime.now(tz).date().isoformat()

    # --- fiscal years -----------------------------------------------------------------------------
    def start_month(self):
        return int(self.setting("fiscal_start_month") or 1)

    def fy_range(self, key):
        r = self.q1("SELECT date_from, date_to FROM fiscal_years WHERE key=?", (key,))
        if r:
            return r[0], r[1]
        sm = self.start_month()
        if sm == 1:
            return f"{key}-01-01", f"{key}-12-31"
        return f"{key - 1}-{sm:02d}-01", f"{key}-{sm - 1:02d}-{last_day(key, sm - 1):02d}"

    def fy_of(self, d):
        r = self.q1("SELECT key FROM fiscal_years WHERE date_from<=? AND date_to>=?", (d, d))
        if r:
            return r[0]
        y, m = int(d[:4]), int(d[5:7])
        sm = self.start_month()
        key = y if sm == 1 or m < sm else y + 1
        if self.q1("SELECT 1 FROM fiscal_years WHERE key=?", (key,)):
            raise Refused("NO_FISCAL_YEAR", f"{d} falls in no fiscal year: the year {key} is defined with other dates. "
                          "Define the year it belongs to with manage_fiscal_year.")
        return key

    def fiscal_years(self):
        """The years the book has: from the bridge and the verifications, plus the current one."""
        keys = {self.fy_of(self.today())}
        if self.bridge_year():
            keys.add(self.bridge_year())
        # Posted verifications make a year; a draft with a stray date does not (it would bring deadlines and open
        # months of a year the book never kept).
        keys |= {r[0] for r in self.q("SELECT DISTINCT fiscal_year FROM entries WHERE status='posted'")}
        keys |= {r[0] for r in self.q("SELECT key FROM fiscal_years")}
        today, out = self.today(), []
        for k in sorted(keys):
            frm, to = self.fy_range(k)
            r = self.q1("SELECT COUNT(*), SUM(status='draft') FROM entries WHERE fiscal_year=?", (k,))
            months = self.months(frm, to)
            closed = self.q1("SELECT COUNT(*) FROM periods WHERE month BETWEEN ? AND ?", (months[0], months[-1]))[0]
            status = "upcoming" if frm > today and not r[0] else ("closed" if closed == len(months) else "open")
            explicit = self.q1("SELECT label, notes FROM fiscal_years WHERE key=?", (k,))
            label = (explicit and explicit[0]) or (str(k) if frm[:4] == to[:4] else f"{frm[:4]}/{to[2:4]}")
            out.append({"fiscal_year": k, "label": label, "date_from": frm, "date_to": to, "entries": r[0],
                        "drafts": r[1] or 0, "months": len(months), "months_closed": closed, "status": status,
                        "explicit": bool(explicit), "is_bridge_year": k == self.bridge_year()})
        return out

    @staticmethod
    def months(frm, to):
        out, m = [], frm[:7]
        while m <= to[:7]:
            out.append(m)
            m = add_months(m, 1)
        return out

    def set_fiscal_year(self, date_from, date_to, label, notes, by):
        frm, to = day(date_from, "date_from"), day(date_to, "date_to")
        if to <= frm or frm[8:] != "01" or to != month_end(to[:7]):
            raise Refused("BAD_YEAR", "A fiscal year starts on the first of a month and ends on the last day of a month, after it starts.")
        n = len(self.months(frm, to))
        if n > 18:
            raise Refused("BAD_YEAR", f"{n} months: a fiscal year is at most 18 months (BFL 3 kap).")
        key = int(to[:4])
        clash = self.q1("SELECT key FROM fiscal_years WHERE key<>? AND date_from<=? AND date_to>=?", (key, to, frm))
        if clash:
            raise Refused("OVERLAP", f"Overlaps the fiscal year {clash[0]}.")
        moved = self.q1("SELECT COUNT(*) FROM entries WHERE fiscal_year<>? AND entry_date BETWEEN ? AND ?", (key, frm, to))[0]
        if moved:
            raise Refused("HAS_ENTRIES", f"{moved} verification(s) in these dates already belong to another fiscal year.")
        with self.tx() as db:
            db.execute("INSERT INTO fiscal_years(key, date_from, date_to, label, notes) VALUES (?,?,?,?,?) "
                       "ON CONFLICT(key) DO UPDATE SET date_from=excluded.date_from, date_to=excluded.date_to, "
                       "label=excluded.label, notes=excluded.notes", (key, frm, to, label or None, notes or None))
            self.note(db, by, "fiscal_year_set", fiscal_year=key, date_from=frm, date_to=to)
        return {"fiscal_year": key, "date_from": frm, "date_to": to, "months": n}

    def delete_fiscal_year(self, key, by):
        frm, to = self.fy_range(key)
        if not self.q1("SELECT 1 FROM fiscal_years WHERE key=?", (key,)):
            raise Refused("NOT_FOUND", f"The year {key} follows the start month; there is nothing to delete.")
        if self.q1("SELECT 1 FROM entries WHERE fiscal_year=?", (key,)):
            raise Refused("HAS_ENTRIES", f"The year {key} holds verifications; its dates cannot move.")
        with self.tx() as db:
            db.execute("DELETE FROM fiscal_years WHERE key=?", (key,))
            self.note(db, by, "fiscal_year_deleted", fiscal_year=key)
        return {"deleted": key}

    # --- chart of accounts ------------------------------------------------------------------------
    def account(self, code):
        return self.q1("SELECT * FROM accounts WHERE code=?", (str(code or "").strip(),))

    def need_account(self, code):
        code = str(code or "").strip()
        a = self.account(code)
        if a:
            return a
        near = self.q("SELECT code, name FROM accounts WHERE active=1 AND code LIKE ? ORDER BY code LIMIT 6",
                      (code[:2] + "%",)) if len(code) >= 2 else []
        hint = "; nearby: " + ", ".join(f"{r[0]} {r[1]}" for r in near) if near else ""
        raise Refused("NO_SUCH_ACCOUNT", f"Account {code!r} is not in the chart{hint}. "
                      "Search with manage_chart_of_accounts action=list search=..., or add it with action=add.")

    def accounts(self, search=None, type_=None, include_inactive=False, limit=300, offset=0):
        where, args = [], []
        if not include_inactive:
            where.append("active=1")
        if type_:
            where.append("type=?")
            args.append(type_)
        if search and str(search).strip():
            s = str(search).strip()
            if not s.isdigit():
                return self._accounts_by_word(s, type_, include_inactive, limit, offset)
            where.append("code LIKE ?")
            args.append(s + "%")
            if not include_inactive and not self.q1("SELECT 1 FROM accounts WHERE active=1 AND code LIKE ?", (s + "%",)):
                where.remove("active=1")  # the number is known, only not in use yet
        sql = "FROM accounts" + (" WHERE " + " AND ".join(where) if where else "")
        total = self.q1("SELECT COUNT(*) " + sql, args)[0]
        rows = self.q("SELECT code, name, type, category, normal_balance, active, origin " + sql +
                      " ORDER BY code LIMIT ? OFFSET ?", args + [limit, offset])
        return total, [dict(r) for r in rows]

    def _accounts_by_word(self, text, type_, include_inactive, limit, offset):
        """Accounts for what a person calls a thing, best first: the everyday words, then the names. An account the
        words point at is listed also when it is not in use yet, and so are the names when nothing else fits."""
        kept = self.kept()
        by_word, notes = words.accounts_for(text, kept), words.notes(kept)
        known = any(s >= 0.5 for s, _ in by_word.values())
        used = {r[0] for r in self.q("SELECT DISTINCT account_code FROM lines")}
        hits, asleep = [], []
        for r in self.q("SELECT code, name, type, category, normal_balance, active, origin FROM accounts"
                        + (" WHERE type=?" if type_ else ""), (type_,) if type_ else ()):
            ws, found = by_word.get(r["code"], (0, []))
            ns = words.name_score(text, r["name"])
            if known and not ws:
                ns *= 0.6  # the thing is known: 'kund' in 'lunch med kund' is not what was bought
            score = max(ws, ns) or (0.1 if text.lower() in (r["category"] or "").lower() else 0)
            if not score:
                continue
            row = dict(r) | {"score": round(score + (0.05 if r["code"] in used else 0), 2)}
            if found and ws >= ns:
                row["matched"] = found[:3]
            if ws and notes.get(r["code"]):
                row["note"] = notes[r["code"]]
            if GROUP in r["name"] and not ws:
                row |= {"score": round(row["score"] * 0.6, 2), "note": "A group's heading: use one of its accounts if any fits."}
            (hits if r["active"] or include_inactive or ws >= 0.5 else asleep).append(row)
        hits = hits or asleep
        if not hits:  # a few letters of a name, as typed on the page
            hits = [dict(r) | {"score": 0.1} for r in self.q("SELECT code, name, type, category, normal_balance, active, origin FROM accounts "
                    "WHERE name LIKE ?" + (" AND type=?" if type_ else "") + ("" if include_inactive else " AND active=1"),
                    (f"%{text}%", type_) if type_ else (f"%{text}%",))]
        hits.sort(key=lambda x: (-x["score"], -x["active"], x["code"]))
        if known:  # the far-fetched ones only take room
            hits = [x for x in hits if x["score"] >= 0.3 * hits[0]["score"]]
        return len(hits), hits[offset:offset + limit]

    def better_account(self, text, code):
        """What the words plainly mean when the chosen account is another: 'visitkort' booked on 6100 is 5930. None when
        the account fits, or when the words do not settle it."""
        fits = words.accounts_for(text, self.kept())
        best = max(fits, key=lambda c: fits[c][0], default=None)
        if not best or fits[best][0] < 0.9 or fits.get(code, (0,))[0] >= 0.5:
            return None
        a = self.account(best)
        mine = self.account(code)
        if mine and words.name_score(text, mine["name"]) >= 0.5:
            return None
        if not a or a["type"] != "expense" or (mine and GROUP not in mine["name"] and (mine["origin"] != "bas" or code[:3] == best[:3])):
            return None  # the company's own account, or one next to it, is a choice
        return f"{best} {a['name']}"

    def suggest_accounts(self, text, limit=3):
        """'5410 Förbrukningsinventarier, 6540 ...' for a purchase described in words, or ''."""
        rows = [r for r in self._accounts_by_word(text, "expense", False, 50, 0)[1] if r["score"] >= 0.5]
        return ", ".join(f"{r['code']} {r['name']}" for r in rows[:limit])

    def add_account(self, code, name, type_, category, normal_balance, by):
        code, name = str(code or "").strip(), str(name or "").strip()
        if not re.fullmatch(r"\d{4,6}", code):
            raise Refused("BAD_ACCOUNT", "account_code is 4-6 digits (BAS uses 4).")
        if not name:
            raise Refused("BAD_ACCOUNT", "account_name is required.")
        if type_ not in TYPES:
            raise Refused("BAD_ACCOUNT", f"account_type is one of {', '.join(TYPES)}.")
        nb = normal_balance or ("debit" if type_ in ("asset", "expense") else "credit")
        if nb not in ("debit", "credit"):
            raise Refused("BAD_ACCOUNT", "normal_balance is debit or credit.")
        taken = self.account(code)
        if taken:
            raise Refused("CODE_TAKEN", f"{code} is already {taken['name']!r} ({'active' if taken['active'] else 'inactive'}). "
                          "Rename it with action=update, activate it with action=update active=true, or pick a free code.")
        with self.tx() as db:
            db.execute("INSERT INTO accounts(code, name, type, category, normal_balance, active, origin) VALUES (?,?,?,?,?,1,'custom')",
                       (code, name, type_, category or "", nb))
            self.note(db, by, "account_added", code=code, name=name)
        return dict(self.account(code))

    def update_account(self, code, by, name=None, active=None, category=None):
        a = self.need_account(code)
        changes = {}
        if name is not None and str(name).strip() and str(name).strip() != a["name"]:
            changes["name"] = str(name).strip()
        if category is not None and category != a["category"]:
            changes["category"] = str(category)
        if active is not None and int(bool(active)) != a["active"]:
            changes["active"] = int(bool(active))
        if changes:
            with self.tx() as db:
                db.execute("UPDATE accounts SET " + ", ".join(f"{k}=?" for k in changes) + " WHERE code=?",
                           [*changes.values(), a["code"]])
                self.note(db, by, "account_updated", code=a["code"], **changes)
        return dict(self.account(a["code"])) | {"changed": sorted(changes)}

    def is_balance(self, code):
        a = self.account(code)
        return (a["type"] if a else ("asset" if str(code)[:1] == "1" else "liability" if str(code)[:1] == "2" else "expense")) in BALANCE_TYPES

    # --- verifications ----------------------------------------------------------------------------
    def entry(self, entry_id):
        r = self.q1("SELECT * FROM entries WHERE id=?", (entry_id,))
        if not r:
            raise Refused("NOT_FOUND", f"No verification with id {entry_id}. List them with manage_journal_entry action=list.")
        return r

    def find_voucher(self, text, fiscal_year=None):
        m = re.fullmatch(r"\s*([A-Za-z]{1,4})\s*(\d+)\s*", str(text or ""))
        if not m:
            raise Refused("BAD_VOUCHER", "A voucher is a series and a number, like A12.")
        fy = fiscal_year or self.fy_of(self.today())
        r = self.q1("SELECT id FROM entries WHERE series=? AND number=? AND fiscal_year=?", (m[1].upper(), int(m[2]), fy))
        if not r:
            raise Refused("NOT_FOUND", f"No voucher {m[1].upper()}{m[2]} in the fiscal year {fy}.")
        return r[0]

    def entry_out(self, entry_id, with_history=False):
        e = self.entry(entry_id)
        lines = self.q("SELECT l.account_code, a.name, l.debit_cents, l.credit_cents, l.description FROM lines l "
                       "JOIN accounts a ON a.code=l.account_code WHERE l.entry_id=? ORDER BY l.id", (entry_id,))
        docs = self.q("SELECT id, label, url, ref, sha256, (SELECT f.mime FROM files f WHERE 'file:' || f.id = attachments.ref) type, expense_id, added_by, added_at, removed_by, removed_at, removed_reason "
                      "FROM attachments WHERE entry_id=? ORDER BY id", (entry_id,))
        out = {"id": e["id"], "voucher": voucher(e), "fiscal_year": e["fiscal_year"], "date": e["entry_date"],
               "description": e["description"], "reference": e["reference"], "status": e["status"], "origin": e["origin"],
               "created_by": e["created_by"], "created_at": e["created_at"], "posted_by": e["posted_by"], "posted_at": e["posted_at"],
               "lines": [{"account_code": r[0], "account_name": r[1], "debit_cents": r[2], "credit_cents": r[3],
                          **({"description": r[4]} if r[4] else {})} for r in lines],
               "total_cents": sum(r[2] for r in lines),
               "documents": [{k: d[k] for k in d.keys() if d[k] is not None} for d in docs if not d["removed_at"]]}
        removed = [{k: d[k] for k in d.keys() if d[k] is not None} for d in docs if d["removed_at"]]
        if removed:
            out["documents_removed"] = removed
        if e["template_id"]:
            out["template_id"] = e["template_id"]
        for k, col in (("reverses", "reverses_id"), ("reversed_by", "reversed_by_id")):
            if e[col]:
                o = self.entry(e[col])
                out[k] = {"id": o["id"], "voucher": voucher(o), "date": o["entry_date"], "status": o["status"]}
        if with_history:
            out["history"] = [dict(r) | {"detail": json.loads(r["detail"]) if r["detail"] else None}
                              for r in self.q("SELECT at, by, action, detail FROM history WHERE entry_id=? ORDER BY id", (entry_id,))]
        return out

    def expand_template(self, template_id, amount_cents):
        t = self.q1("SELECT * FROM templates WHERE id=?", (template_id,))
        if not t:
            raise Refused("NOT_FOUND", f"No template {template_id}. List them with manage_accounting_template action=list.")
        if not t["active"]:
            raise Refused("INACTIVE", f"Template {template_id} ({t['name']}) is deactivated.")
        base = cents(amount_cents, "amount_cents")
        if base <= 0:
            raise Refused("BAD_AMOUNT", "amount_cents is the NET amount, above zero. For a refund, book the template's "
                          "opposite or give the lines yourself.")
        out = []
        for ln in json.loads(t["lines"]):
            d = round(base * float(ln.get("debit_pct") or 0) / 100)
            c = round(base * float(ln.get("credit_pct") or 0) / 100)
            if d or c:
                out.append({"account_code": ln["account_code"], "debit_cents": d, "credit_cents": c})
        # Rounding: the largest line of the lighter side takes the öre that is off.
        diff = sum(x["debit_cents"] for x in out) - sum(x["credit_cents"] for x in out)
        if diff:
            side = "credit_cents" if diff > 0 else "debit_cents"
            big = max((x for x in out if x[side]), key=lambda x: x[side])
            big[side] += abs(diff)
        return t, out

    def clean_lines(self, lines, strict=False):
        """strict (an agent's own lines): a negative amount is refused, not quietly moved to the other side."""
        if not isinstance(lines, list) or len(lines) < 2:
            raise Refused("BAD_LINES", "lines is a list of at least two {account_code, debit_cents, credit_cents}.")
        out = []
        for i, ln in enumerate(lines, 1):
            if not isinstance(ln, dict):
                raise Refused("BAD_LINES", f"line {i} is not an object.")
            a = self.need_account(ln.get("account_code"))
            d = cents(ln.get("debit_cents") or 0, f"line {i} debit_cents")
            c = cents(ln.get("credit_cents") or 0, f"line {i} credit_cents")
            if (d < 0 or c < 0) and strict:
                side, other = ("debit", "credit") if d < 0 else ("credit", "debit")
                raise Refused("NEGATIVE_AMOUNT", f"line {i} ({a['code']}) has a negative {side}: give it as a positive {other} "
                              "instead, so the verification says what was meant.")
            if d < 0:  # the code's own lines (a credit note) may carry a sign
                d, c = 0, c - d
            if c < 0:
                d, c = d - c, 0
            if d and c:
                raise Refused("BAD_LINES", f"line {i} ({a['code']}) has both debit and credit; split it in two lines.")
            if not d and not c:
                continue
            out.append({"account_code": a["code"], "debit_cents": d, "credit_cents": c,
                        "description": str(ln.get("description") or "").strip()[:200] or None})
        debit, credit = sum(x["debit_cents"] for x in out), sum(x["credit_cents"] for x in out)
        if len(out) < 2 or debit != credit:
            raise Refused("UNBALANCED", f"debit {kr(debit)} and credit {kr(credit)} must be equal, over at least two "
                          f"lines with an amount (off by {kr(debit - credit)}).")
        return out

    def check_open(self, d):
        if self.q1("SELECT 1 FROM periods WHERE month=?", (d[:7],)):
            nxt = self.q1("SELECT month FROM periods ORDER BY month DESC LIMIT 1")[0]
            raise Refused("PERIOD_CLOSED", f"{d[:7]} is closed. Date the verification in an open month "
                          f"(after {nxt}); a closed month is corrected in the current one, never by reopening it.")

    def create_entry(self, *a, **kw):
        with self.lock:  # the duplicate check and the booking are one step: two equal calls at once book once
            return self._create_entry(*a, **kw)

    def _create_entry(self, by, description, entry_date=None, lines=None, template_id=None, amount_cents=None,
                     reference=None, series=None, documents=None, post=True, origin="agent", reverses_id=None,
                     guard=False, idempotency_key=None, allow_duplicate=False, allow_future=False, allow_earlier_year=False,
                     bank_row=None, from_template=None):
        """guard: the checks an agent's booking gets (date, duplicate); idempotency_key: a retry of the same call
        returns the verification it made the first time instead of booking it again; bank_row: the row of a bank
        statement it is booked from (bank.py), its document, with from_template when a template gave the lines."""
        key = str(idempotency_key).strip()[:200] if idempotency_key not in (None, "") else None
        if key:
            r = self.q1("SELECT id FROM entries WHERE idempotency_key=?", (key,))
            if r:
                return self.entry_out(r[0]) | {"idempotent_replay": True,
                                               "note": "This idempotency_key was booked before: nothing new was booked."}
        description = str(description or "").strip()
        if not description:
            raise Refused("BAD_ENTRY", "description is required: what happened, as a reader of the books needs it.")
        d = day(entry_date, "entry_date") if entry_date else self.today()
        series = str(series or "A").strip().upper()
        if not re.fullmatch(r"[A-Z]{1,4}", series):
            raise Refused("BAD_SERIES", "series is 1-4 letters, like A.")
        template = from_template
        if template_id not in (None, ""):
            if lines:
                raise Refused("BAD_ENTRY", "Give either template_id with amount_cents, or lines, not both.")
            template, lines = self.expand_template(template_id, amount_cents)
        clean = self.clean_lines(lines, strict=guard and template is None)
        self.check_open(d)
        docs = self.clean_docs(documents)
        self.check_bank_docs(docs)
        if guard:
            self.check_date(d, allow_future, allow_earlier_year)
            if not allow_duplicate and bank_row is not None:
                import bank
                twin, why = self.same_document(docs)
                if twin:
                    raise Refused("DUPLICATE", f"{voucher(twin) or 'draft ' + str(twin['id'])} {twin['entry_date']} \"{twin['description']}\" has {why}: "
                                  "if it is this payment, tie the row to it (manage_bank_statement action=match); if one receipt was really paid in "
                                  "parts, pass allow_duplicate=true.")
                twin = bank.twin(self, bank_row)
                if twin:
                    raise Refused("DUPLICATE", f"{voucher(twin) or 'draft ' + str(twin['id'])} {twin['entry_date']} \"{twin['description']}\" has the same "
                                  "amount on the account and no row: if it is this payment, tie them (action=match, row and voucher); if they are two, "
                                  "pass allow_duplicate=true in the booking.")
            elif not allow_duplicate:
                twin, why = self.find_duplicate(d, sum(x["debit_cents"] for x in clean), reference, description, docs)
                if twin and why.startswith("the same document"):
                    raise Refused("DUPLICATE", f"This looks booked already: {voucher(twin) or 'draft ' + str(twin['id'])} "
                                  f"{twin['entry_date']} \"{twin['description']}\" has {why}. Is the document a bank statement, with many "
                                  "payments on it? Add it with manage_bank_statement and book its rows: each gets its row as the document. "
                                  "If one receipt is really booked in two parts, pass allow_duplicate=true.")
                if twin:
                    raise Refused("DUPLICATE", f"This looks booked already: {voucher(twin) or 'draft ' + str(twin['id'])} "
                                  f"{twin['entry_date']} \"{twin['description']}\" has {why}. If it really happened twice "
                                  "(two equal payments the same day), pass allow_duplicate=true; to retry a call safely, "
                                  "pass the same idempotency_key.")
        fy = self.fy_of(d)
        with self.tx() as db:
            eid = self._insert_entry(db, by, description, d, fy, clean, series, reference, docs, post, origin,
                                     template, reverses_id, bank_row)
            if key:
                db.execute("UPDATE entries SET idempotency_key=? WHERE id=?", (key, eid))
        return self.entry_out(eid)

    def _insert_entry(self, db, by, description, d, fy, clean, series, reference, docs, post, origin,
                      template=None, reverses_id=None, bank_row=None):
        """Write a checked verification inside the caller's transaction; its id."""
        cur = db.execute("INSERT INTO entries(series, fiscal_year, entry_date, description, reference, status, origin, "
                         "template_id, reverses_id, created_by, created_at) VALUES (?,?,?,?,?, 'draft', ?,?,?,?,?)",
                         (series, fy, d, description[:500], (str(reference).strip()[:200] or None) if reference else None,
                          origin, template["id"] if template else None, reverses_id, by, now_utc()))
        eid = cur.lastrowid
        for ln in clean:
            db.execute("INSERT INTO lines(entry_id, account_code, debit_cents, credit_cents, description) VALUES (?,?,?,?,?)",
                       (eid, ln["account_code"], ln["debit_cents"], ln["credit_cents"], ln["description"]))
        activated = [r[0] for r in db.execute(
            "SELECT DISTINCT a.code FROM lines l JOIN accounts a ON a.code=l.account_code WHERE l.entry_id=? AND a.active=0", (eid,))]
        if activated:
            db.execute(f"UPDATE accounts SET active=1 WHERE code IN ({','.join('?' * len(activated))})", activated)
        for doc in docs:
            db.execute("INSERT INTO attachments(entry_id, label, url, ref, sha256, added_by, added_at) VALUES (?,?,?,?,?,?,?)",
                       (eid, doc["label"], doc["url"], doc["ref"], doc["sha256"], by, now_utc()))
        if template:
            db.execute("UPDATE templates SET usage_count=usage_count+1 WHERE id=?", (template["id"],))
        self.note(db, by, "created", eid, total_cents=sum(x["debit_cents"] for x in clean),
                  **({"template": template["name"]} if template else {}), **({"activated": activated} if activated else {}))
        if bank_row is not None:
            import bank
            bank.tie(self, db, by, [bank_row], [eid], "booked")
        if post:
            self._post(db, eid, by)
        return eid

    def _post(self, db, eid, by):
        e = db.execute("SELECT * FROM entries WHERE id=?", (eid,)).fetchone()
        n = db.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM entries WHERE series=? AND fiscal_year=?",
                       (e["series"], e["fiscal_year"])).fetchone()[0]
        db.execute("UPDATE entries SET status='posted', number=?, posted_by=?, posted_at=? WHERE id=? AND status='draft'",
                   (n, by, now_utc(), eid))
        if e["reverses_id"]:
            db.execute("UPDATE entries SET reversed_by_id=? WHERE id=?", (eid, e["reverses_id"]))
        self.note(db, by, "posted", eid, voucher=f"{e['series']}{n}")
        import bank
        if e["reverses_id"]:  # the rows of a bank statement it stood for are to be booked again
            bank.release(self, db, e["reverses_id"], by, "verifikationen är rättad")
        else:
            bank.posted(self, db, eid, by)
        return n

    def post_entry(self, entry_id, by):
        e = self.entry(entry_id)
        if e["status"] == "posted":
            raise Refused("ALREADY_POSTED", f"Verification {entry_id} is already posted as {voucher(e)}.")
        self.check_open(e["entry_date"])
        with self.tx() as db:
            self._post(db, entry_id, by)
        return self.entry_out(entry_id)

    def delete_draft(self, entry_id, by, reason=None):
        e = self.entry(entry_id)
        if e["status"] == "posted":
            raise Refused("POSTED_IS_FINAL", f"{voucher(e)} is posted and stays in the books. Correct it with action=void "
                          "(a mirror entry), then book it right.")
        import bank
        with self.tx() as db:
            bank.release(self, db, entry_id, by, "utkastet togs bort")
            db.execute("DELETE FROM attachments WHERE entry_id=?", (entry_id,))
            db.execute("DELETE FROM lines WHERE entry_id=?", (entry_id,))
            db.execute("DELETE FROM entries WHERE id=?", (entry_id,))
            self.note(db, by, "draft_deleted", entry_id, description=e["description"], **({"reason": reason} if reason else {}))
        return {"deleted": entry_id}

    def delete_posted(self, entry_id, by, reason=None):
        """Test mode only: take a posted verification out of the book, as if it had never been booked."""
        if not self.creative:
            raise Refused("POSTED_IS_FINAL", "A posted verification stays in the books. Correct it with action=void.")
        e = self.entry(entry_id)
        if e["status"] != "posted":
            return self.delete_draft(entry_id, by, reason)
        tied = self._tied(entry_id)
        if tied:
            raise Refused("LINKED", f"{voucher(e)} is the booking of {tied[0]}, which would point at nothing. "
                          + ("Credit the invoice instead." if "invoice" in tied[0] else
                             "Undo the report instead: approve_expense_report decision=reject."))
        self._removable(e)
        with self.tx() as db, self._unguarded(db):
            self._remove_posted(db, e, by, reason)
        return {"deleted": entry_id, "voucher": voucher(e), "creative_mode": True,
                "note": "Creative mode: the verification is gone and its number is a gap in the series."}

    def _removable(self, e):
        if e["reversed_by_id"] or self.q1("SELECT 1 FROM entries WHERE reverses_id=?", (e["id"],)):
            raise Refused("LINKED", f"{voucher(e)} has a reversal: delete the reversal first.")
        if self.q1("SELECT 1 FROM periods WHERE month=?", (e["entry_date"][:7],)):
            raise Refused("PERIOD_CLOSED", f"{e['entry_date'][:7]} is closed: reopen it first.")

    def _remove_posted(self, db, e, by, reason=None):
        """Inside the caller's transaction, unguarded: the verification goes, and the history says what it was."""
        import bank
        total = db.execute("SELECT COALESCE(SUM(debit_cents), 0) FROM lines WHERE entry_id=?", (e["id"],)).fetchone()[0]
        bank.release(self, db, e["id"], by, "verifikationen togs bort")
        if e["reverses_id"]:
            db.execute("UPDATE entries SET reversed_by_id=NULL WHERE id=?", (e["reverses_id"],))
        for sql in ("DELETE FROM attachments WHERE entry_id=?", "DELETE FROM lines WHERE entry_id=?", "DELETE FROM entries WHERE id=?"):
            db.execute(sql, (e["id"],))
        self.note(db, by, "posted_deleted", e["id"], voucher=voucher(e), description=e["description"],
                  total_cents=total, **({"reason": reason} if reason else {}))

    @contextlib.contextmanager
    def _unguarded(self, db, guards=GUARDS):
        """Inside the caller's transaction: lift the triggers that keep posted verifications final, and put them
        back before it commits. Only creative mode comes here."""
        assert self.creative
        kept = [(n, sql) for n, sql in db.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger' AND name IN (%s)"
                                                  % ",".join("?" * len(guards)), guards)]
        for n, _ in kept:
            db.execute(f"DROP TRIGGER {n}")
        yield
        for _, sql in kept:
            db.execute(sql)

    def _tied(self, entry_id):
        return [what for what, sql in (
            ("an invoice", "SELECT 1 FROM invoices WHERE entry_id=?"), ("an invoice payment", "SELECT 1 FROM invoice_payments WHERE entry_id=?"),
            ("an expense report", "SELECT 1 FROM expense_reports WHERE entry_id=? OR paid_entry_id=?"))
            if self.q1(sql, (entry_id,) * sql.count("?"))]

    def edit_posted(self, entry_id, by, description=None, entry_date=None, lines=None, reference=None, reason=None):
        """Creative mode: change a posted verification in place: its text, date, reference or lines."""
        if not self.creative:
            raise Refused("POSTED_IS_FINAL", "A posted verification stays in the books. Correct it with action=void "
                          "(a mirror entry); changing it in place needs this book in CREATIVE_MODE.")
        e = self.entry(entry_id)
        tied = self._tied(entry_id)
        if tied:
            raise Refused("LINKED", f"{voucher(e) or entry_id} is the booking of {tied[0]}: change that instead "
                          "(credit the invoice, send back the report).")
        old_lines = [dict(r) for r in self.q("SELECT account_code, debit_cents, credit_cents, description FROM lines WHERE entry_id=? ORDER BY id", (entry_id,))]
        d = day(entry_date, "entry_date") if entry_date else e["entry_date"]
        for m in {e["entry_date"][:7], d[:7]}:
            if self.q1("SELECT 1 FROM periods WHERE month=?", (m,)):
                raise Refused("PERIOD_CLOSED", f"{m} is closed: reopen it first (reopen_accounting_period).")
        clean = self.clean_lines(lines, strict=True) if lines else None
        import plans
        p = plans.of_entry(self, entry_id)
        if p and (clean or d != e["entry_date"]):
            raise Refused("LINKED", f"{voucher(e) or entry_id} is a part of plan {p['id']} ({p['name']}): delete it, and the part falls due again; "
                          "a plan that is wrong is stopped and made anew (manage_accrual_plan).")
        fy = self.fy_of(d)
        changed = {}
        with self.tx() as db, self._unguarded(db):
            sets = {}
            if description is not None and str(description).strip() != e["description"]:
                sets["description"] = str(description).strip()[:500]
            if reference is not None and (str(reference).strip() or None) != e["reference"]:
                sets["reference"] = str(reference).strip()[:200] or None
            if d != e["entry_date"]:
                sets["entry_date"] = d
                if fy != e["fiscal_year"]:
                    sets["fiscal_year"] = fy
                    if e["status"] == "posted":
                        sets["number"] = db.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM entries WHERE series=? AND fiscal_year=?",
                                                    (e["series"], fy)).fetchone()[0]
            if sets:
                db.execute(f"UPDATE entries SET {', '.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), entry_id))
                changed.update({k: {"from": e[k], "to": v} for k, v in sets.items()})
            if clean:
                db.execute("DELETE FROM lines WHERE entry_id=?", (entry_id,))
                for ln in clean:
                    db.execute("INSERT INTO lines(entry_id, account_code, debit_cents, credit_cents, description) VALUES (?,?,?,?,?)",
                               (entry_id, ln["account_code"], ln["debit_cents"], ln["credit_cents"], ln["description"]))
                db.execute("UPDATE accounts SET active=1 WHERE code IN (SELECT account_code FROM lines WHERE entry_id=?) AND active=0", (entry_id,))
                changed["lines"] = {"from": [[x["account_code"], x["debit_cents"], x["credit_cents"]] for x in old_lines],
                                    "to": [[x["account_code"], x["debit_cents"], x["credit_cents"]] for x in clean]}
                import bank
                bank.release(self, db, entry_id, by, "verifikationens belopp ändrades", only_changed=True)
            if not changed:
                raise Refused("NOTHING_TO_CHANGE", "Give description, entry_date, reference or lines that differ from what is there.")
            self.note(db, by, "posted_edited" if e["status"] == "posted" else "draft_edited", entry_id, voucher=voucher(e),
                      changed=changed, **({"reason": reason} if reason else {}))
        return self.entry_out(entry_id) | {"changed": sorted(changed), "creative_mode": True}

    def start_over(self, by, reason=None):
        """Creative mode: empty the book's bookkeeping (verifications, opening balances, closed months) to import
        again from scratch. The chart, templates, settings, customers and the history stay."""
        if not self.creative:
            raise Refused("POSTED_IS_FINAL", "Starting over needs this book in CREATIVE_MODE.")
        tied = [n for n, sql in (("issued invoices", "SELECT COUNT(*) FROM invoices WHERE status='issued'"),
                                 ("approved expense reports", "SELECT COUNT(*) FROM expense_reports WHERE status<>'submitted'"))
                if self.q1(sql)[0]]
        if tied:
            raise Refused("LINKED", f"The book has {' and '.join(tied)}, which are booked and would point at nothing: "
                          "starting over is for a book of verifications only. empty_book takes those too, and all else.")
        n = self.q1("SELECT COUNT(*) FROM entries")[0]
        with self.tx() as db, self._unguarded(db):
            db.execute("UPDATE bank_rows SET match_id=NULL")  # the statements stay, to be ticked off anew
            db.execute("DELETE FROM bank_match_entries")
            db.execute("DELETE FROM bank_matches")
            db.execute("DELETE FROM plans")  # each rests on a verification that goes
            db.execute("DELETE FROM periods")
            db.execute("DELETE FROM attachments")
            db.execute("DELETE FROM lines")
            db.execute("UPDATE entries SET reversed_by_id=NULL, reverses_id=NULL")
            db.execute("DELETE FROM entries")
            db.execute("DELETE FROM opening_balances")
            db.execute("DELETE FROM stated_openings")
            db.execute("DELETE FROM settings WHERE key IN ('bridge_year', 'kept_from')")
            self.note(db, by, "book_started_over", None, verifications=n, **({"reason": reason} if reason else {}))
        return {"started_over": True, "verifications_removed": n}

    def holdings(self):
        """How many rows of each kind emptying the book would take."""
        return {t: n for t in EMPTIED if (n := self.q1(f"SELECT COUNT(*) FROM {t}")[0])}

    def empty(self, by, reason=None):
        """Creative mode: everything that was put into the book goes, invoices and expenses too. The company, the settings, the
        chart, the templates, the agents' keys and the history stay. Ids are not used again, so the history points at nothing else."""
        if not self.creative:
            raise Refused("CREATIVE_ONLY", "Emptying a book needs it in CREATIVE_MODE: what is booked is final otherwise.")
        with self.lock:
            had = self.holdings()
            guards = tuple(r[0] for r in self.q("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name IN (%s)" % ",".join("?" * len(EMPTIED)), EMPTIED))
            with self.tx() as db, self._unguarded(db, guards):
                db.execute("PRAGMA defer_foreign_keys = ON")  # checked when all of it is gone
                for t in EMPTIED:
                    db.execute(f"DELETE FROM {t}")
                db.execute("DELETE FROM settings WHERE key IN ('bridge_year', 'kept_from')")
                self.note(db, by, "book_emptied", None, verifications=had.get("entries", 0), removed=had, **({"reason": str(reason)[:300]} if reason else {}))
        d = os.path.join(self.dir, "uploads")
        for name in os.listdir(d) if os.path.isdir(d) else ():
            os.remove(os.path.join(d, name))
        import files
        files.clear(self)
        return {"emptied": True, "removed": had}

    def void_entry(self, entry_id, by, entry_date=None, reason=None, post=True):
        e = self.entry(entry_id)
        if e["status"] != "posted":
            raise Refused("NOT_POSTED", "A draft is not in the books: delete it (action=delete) instead of voiding it.")
        if e["reversed_by_id"]:
            o = self.entry(e["reversed_by_id"])
            raise Refused("ALREADY_REVERSED", f"{voucher(e)} is already reversed by {voucher(o) or 'draft ' + str(o['id'])}. "
                          "A second reversal would put the books off the other way: book a new entry instead.")
        if e["reverses_id"]:
            raise Refused("IS_A_REVERSAL", f"{voucher(e)} is itself a reversal. Book the original again as a new entry instead.")
        if self.q1("SELECT 1 FROM entries WHERE reverses_id=?", (entry_id,)):
            raise Refused("REVERSAL_WAITING", "A draft reversal of this verification already exists: post or delete it.")
        lines = self.q("SELECT account_code, debit_cents, credit_cents, description FROM lines WHERE entry_id=? ORDER BY id", (entry_id,))
        mirror = [{"account_code": r[0], "debit_cents": r[2], "credit_cents": r[1], "description": r[3]} for r in lines]
        text = f"Rättelse av {voucher(e)}: {e['description']}" + (f" ({reason})" if reason else "")
        return self.create_entry(by, text[:500], entry_date or self.today(), mirror, reference=voucher(e),
                                 series=e["series"], post=post, origin=e["origin"] if e["origin"] != "sie" else "agent",
                                 reverses_id=entry_id)

    def entries(self, date_from=None, date_to=None, fiscal_year=None, status=None, account_code=None, search=None,
                origin=None, without_documents=False, limit=50, offset=0, newest_first=False):
        where, args = [], []
        if fiscal_year:
            where.append("e.fiscal_year=?")
            args.append(int(fiscal_year))
        if date_from:
            where.append("e.entry_date>=?")
            args.append(day(date_from, "date_from"))
        if date_to:
            where.append("e.entry_date<=?")
            args.append(day(date_to, "date_to"))
        if status:
            where.append("e.status=?")
            args.append(status)
        if origin:
            where.append("e.origin=?")
            args.append(origin)
        if account_code:
            where.append("EXISTS (SELECT 1 FROM lines x WHERE x.entry_id=e.id AND x.account_code=?)")
            args.append(str(account_code))
        if search:
            where.append("(e.description LIKE ? OR e.reference LIKE ?)")
            args += [f"%{search}%", f"%{search}%"]
        if without_documents:
            where.append(NEEDS_DOCUMENT)
        sql = " FROM entries e" + (" WHERE " + " AND ".join(where) if where else "")
        total = self.q1("SELECT COUNT(*)" + sql, args)[0]
        rows = self.q("SELECT e.*, (SELECT SUM(debit_cents) FROM lines WHERE entry_id=e.id) total, "
                      "(SELECT COUNT(*) FROM attachments t WHERE t.entry_id=e.id AND t.removed_at IS NULL) docs" + sql +
                      (" ORDER BY e.entry_date DESC, e.series DESC, COALESCE(e.number, 1e9) DESC, e.id DESC" if newest_first else
                       " ORDER BY e.entry_date, e.series, COALESCE(e.number, 1e9), e.id") + " LIMIT ? OFFSET ?",
                      args + [max(1, min(int(limit or 50), 500)), max(0, int(offset or 0))])
        out = []
        for r in rows:
            lines = self.q("SELECT account_code, debit_cents, credit_cents FROM lines WHERE entry_id=? ORDER BY id", (r["id"],))
            out.append({"id": r["id"], "voucher": voucher(r), "date": r["entry_date"], "description": r["description"],
                        "status": r["status"], "total_cents": r["total"] or 0, "documents": r["docs"], "origin": r["origin"],
                        "created_by": r["created_by"],
                        "lines": [[x[0], x[1], x[2]] for x in lines],
                        **({"reference": r["reference"]} if r["reference"] else {}),
                        **({"reversed_by": r["reversed_by_id"]} if r["reversed_by_id"] else {}),
                        **({"reverses": r["reverses_id"]} if r["reverses_id"] else {})})
        return total, out

    # --- documents --------------------------------------------------------------------------------
    def clean_docs(self, documents):
        """Documents as given, checked; one that is a file of the book (file:12) must be there."""
        import files
        return self._clean_docs(files.named(self, documents))

    @staticmethod
    def _clean_docs(documents):
        out = []
        for i, d in enumerate(documents or [], 1):
            if not isinstance(d, dict):
                raise Refused("BAD_DOCUMENT", f"document {i} is not an object.")
            label = str(d.get("label") or "").strip()
            url, ref = str(d.get("url") or "").strip() or None, str(d.get("ref") or "").strip() or None
            sha = str(d.get("sha256") or "").strip().lower() or None
            if not label or not (url or ref):
                raise Refused("BAD_DOCUMENT", f"document {i}: a label and a url or a ref (like file:12 or scan:412) are required. For a file with no address, its name is the ref.")
            if url and not re.match(r"https?://", url):
                raise Refused("BAD_DOCUMENT", f"document {i}: url must start with http(s)://. For a file with no such address, give its name as ref instead.")
            if sha and not re.fullmatch(r"[0-9a-f]{64}", sha):
                raise Refused("BAD_DOCUMENT", f"document {i}: sha256 is 64 hex characters.")
            out.append({"label": label[:200], "url": url and url[:1000], "ref": ref and ref[:200], "sha256": sha})
        return out

    def check_bank_docs(self, docs):
        """A bank statement is no document of its own for a verification: a row of it is, and only the row's own."""
        import bank
        if any((d["ref"] or "").startswith("bank:") for d in docs):
            raise Refused("BAD_DOCUMENT", "A bank: reference is a row of a bank statement. It follows when the row is booked or matched "
                          "(manage_bank_statement action=book or match): leave it out here.")
        s, given = bank.of_document(self, docs)
        if s:
            raise Refused("WHOLE_STATEMENT", f"{given} is bank statement {s['id']} in this book. What is on it is booked from its row "
                          f"(manage_bank_statement action=book, statement_id={s['id']}), which becomes the document. What is not on it needs its own: "
                          "the receipt, the invoice, the minutes of the meeting, the calculation. If there is none yet, book without one and ask for it.")

    def attach(self, entry_id, documents, by):
        self.entry(entry_id)
        docs = self.clean_docs(documents)
        self.check_bank_docs(docs)
        if not docs:
            raise Refused("BAD_DOCUMENT", "Give documents: [{label, url or ref, sha256?}].")
        with self.tx() as db:
            for doc in docs:
                db.execute("INSERT INTO attachments(entry_id, label, url, ref, sha256, added_by, added_at) VALUES (?,?,?,?,?,?,?)",
                           (entry_id, doc["label"], doc["url"], doc["ref"], doc["sha256"], by, now_utc()))
            self.note(db, by, "documents_attached", entry_id, count=len(docs))
        return self.entry_out(entry_id)

    def detach(self, attachment_id, reason, by):
        a = self.q1("SELECT * FROM attachments WHERE id=?", (attachment_id,))
        if not a or a["removed_at"]:
            raise Refused("NOT_FOUND", f"No attached document {attachment_id}.")
        e = self.entry(a["entry_id"])
        if e["status"] == "posted" and not str(reason or "").strip():
            raise Refused("REASON_REQUIRED", "The verification is posted: say why the document does not belong (reason). "
                          "It is kept in the record as removed, not erased.")
        with self.tx() as db:
            if e["status"] == "draft":
                db.execute("DELETE FROM attachments WHERE id=?", (attachment_id,))
            else:
                db.execute("UPDATE attachments SET removed_by=?, removed_at=?, removed_reason=? WHERE id=?",
                           (by, now_utc(), str(reason).strip()[:300], attachment_id))
            self.note(db, by, "document_removed", e["id"], attachment=attachment_id, reason=reason)
        return self.entry_out(e["id"])

    # --- templates --------------------------------------------------------------------------------
    @staticmethod
    def _words(text):
        return [w for w in re.split(r"[^\wåäöÅÄÖé%]+", str(text or "").lower()) if len(w) > 1]

    def templates(self, search=None, category=None, include_inactive=False, limit=50):
        rows = self.q("SELECT * FROM templates" + ("" if include_inactive else " WHERE active=1") + " ORDER BY usage_count DESC, id")
        said = self._words(search)
        near = {c: s for c, (s, _) in words.accounts_for(search, self.kept()).items() if s >= 0.5} if said else {}
        out, by_account = [], []
        for r in rows:
            if category and r["category"] != category:
                continue
            t = {"id": r["id"], "name": r["name"], "description": r["description"], "category": r["category"],
                 "keywords": json.loads(r["keywords"]), "lines": json.loads(r["lines"]), "usage_count": r["usage_count"],
                 "origin": r["origin"], **({} if r["active"] else {"active": False})}
            if said:
                name = set(self._words(t["name"]))
                vocab = name | set(self._words(" ".join(t["keywords"]) + " " + t["description"]))

                def hit(w, vs):
                    return 1 if any(v == w or (len(w) > 3 and v.startswith(w)) for v in vs) else \
                        0.5 if any(len(v) > 3 and w.startswith(v) for v in vs) else 0
                hits = sum(hit(w, vocab) for w in said)
                if not hits:
                    s = max((near.get(ln["account_code"], 0) for ln in t["lines"]), default=0)
                    if s:
                        by_account.append(t | {"score": round(min(s, 1) / 2, 2)})
                    continue
                t["score"] = round((hits + sum(hit(w, name) for w in said) / 4) / (1.25 * len(said)), 2)
            out.append(t)
        if said:
            out = out or by_account  # no template says the word: those on an account the word means
            out.sort(key=lambda t: (-t["score"], -t["usage_count"]))
        return out[:max(1, min(int(limit or 50), 200))]

    def _clean_template_lines(self, lines):
        if not isinstance(lines, list) or len(lines) < 2:
            raise Refused("BAD_TEMPLATE", "template_lines is a list of at least two {account_code, debit_pct, credit_pct}.")
        out = []
        for i, ln in enumerate(lines, 1):
            a = self.need_account((ln or {}).get("account_code"))
            try:
                d, c = float(ln.get("debit_pct") or 0), float(ln.get("credit_pct") or 0)
            except (TypeError, ValueError):
                raise Refused("BAD_TEMPLATE", f"line {i}: debit_pct and credit_pct are numbers.") from None
            if (d and c) or d < 0 or c < 0 or not (d or c):
                raise Refused("BAD_TEMPLATE", f"line {i} ({a['code']}): one of debit_pct or credit_pct above zero, the other 0.")
            out.append({"account_code": a["code"], "account_name": a["name"], "debit_pct": d, "credit_pct": c})
        sd, sc = sum(x["debit_pct"] for x in out), sum(x["credit_pct"] for x in out)
        if abs(sd - sc) > 1e-9:
            raise Refused("UNBALANCED", f"Σ debit_pct {sd:g} must equal Σ credit_pct {sc:g}.")
        return out

    def save_template(self, by, template_id=None, name=None, lines=None, description=None, category=None, keywords=None, active=None):
        if category is not None and category not in TEMPLATE_CATEGORIES:
            raise Refused("BAD_TEMPLATE", f"category is one of {', '.join(TEMPLATE_CATEGORIES)}.")
        if keywords is not None and not (isinstance(keywords, list) and all(isinstance(k, str) for k in keywords)):
            raise Refused("BAD_TEMPLATE", "keywords is a list of words.")
        clean = self._clean_template_lines(lines) if lines is not None else None
        with self.tx() as db:
            if template_id in (None, ""):
                if not str(name or "").strip() or clean is None:
                    raise Refused("BAD_TEMPLATE", "create needs template_name and template_lines.")
                cur = db.execute("INSERT INTO templates(name, description, category, keywords, lines, origin, created_by, created_at) "
                                 "VALUES (?,?,?,?,?,?,?,?)", (str(name).strip()[:200], description or "", category or "general",
                                                             json.dumps(keywords or [], ensure_ascii=False),
                                                             json.dumps(clean, ensure_ascii=False), "custom", by, now_utc()))
                tid = cur.lastrowid
                self.note(db, by, "template_created", template=tid, name=name)
            else:
                tid = int(template_id)
                if not db.execute("SELECT 1 FROM templates WHERE id=?", (tid,)).fetchone():
                    raise Refused("NOT_FOUND", f"No template {tid}.")
                sets = {k: v for k, v in (("name", name and str(name).strip()[:200]), ("description", description),
                                          ("category", category),
                                          ("keywords", keywords is not None and json.dumps(keywords, ensure_ascii=False) or None),
                                          ("lines", clean is not None and json.dumps(clean, ensure_ascii=False) or None),
                                          ("active", None if active is None else int(bool(active)))) if v is not None}
                if sets:
                    db.execute("UPDATE templates SET " + ", ".join(f"{k}=?" for k in sets) + " WHERE id=?", [*sets.values(), tid])
                    self.note(db, by, "template_updated", template=tid, fields=sorted(sets))
        return next(t for t in self.templates(include_inactive=True, limit=200) if t["id"] == tid) if tid else None

    def suggest_templates(self, min_occurrences=3, since=None):
        """Recurring account combinations in what was booked by hand, that no template covers yet."""
        rows = self.q("SELECT e.id, e.description, group_concat(l.account_code || (CASE WHEN l.debit_cents>0 THEN 'D' ELSE 'C' END), ' ') sig "
                      "FROM entries e JOIN lines l ON l.entry_id=e.id WHERE e.status='posted' AND e.template_id IS NULL "
                      "AND e.reverses_id IS NULL AND e.entry_date>=? GROUP BY e.id", (since or "0000",))
        groups = {}
        for r in rows:
            sig = " ".join(sorted(set(r["sig"].split())))
            groups.setdefault(sig, []).append(r)
        covered = set()
        for t in self.templates(limit=200):
            covered.add(" ".join(sorted({ln["account_code"] + ("D" if ln["debit_pct"] else "C") for ln in t["lines"]})))
        out = []
        for sig, rs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            if len(rs) < max(2, int(min_occurrences or 3)) or sig in covered:
                continue
            words = {}
            for r in rs:
                for w in set(self._words(r["description"])):
                    words[w] = words.get(w, 0) + 1
            first = self.entry_out(rs[-1]["id"])
            out.append({"occurrences": len(rs), "accounts": sig.split(), "example_entry_id": rs[-1]["id"],
                        "example_lines": first["lines"], "common_words": sorted(words, key=lambda w: -words[w])[:8],
                        "how": "Turn the example into percentages of the net amount and create it with "
                               "manage_accounting_template action=create."})
        return out[:20]

    # --- opening balances (the bridge) ------------------------------------------------------------
    def bridge_year(self):
        r = self.q1("SELECT value FROM settings WHERE key='bridge_year'")
        return int(r[0]) if r and r[0] else None

    def set_opening(self, fiscal_year, balances, by):
        key = int(fiscal_year)
        bridge = self.bridge_year()
        if bridge and bridge != key:
            raise Refused("IB_IS_DERIVED", f"The books start in {bridge}; every later year's opening balance is derived from "
                          "it plus what was posted since (UB becomes IB). Correct the year the difference comes from, or the "
                          f"bridge itself (fiscal_year {bridge}).")
        start, _ = self.fy_range(key)
        before = self.q1("SELECT COUNT(*) FROM entries WHERE status='posted' AND entry_date<?", (start,))[0]
        if before:
            raise Refused("IB_IS_DERIVED", f"{before} verification(s) are posted before {start}: this year's opening balance "
                          "is derived from them. Read it with action=list fiscal_year=" + str(key) + ".")
        rows = []
        for i, b in enumerate(balances, 1):
            a = self.need_account(b.get("account_code"))
            if a["type"] not in BALANCE_TYPES:
                raise Refused("NOT_A_BALANCE_ACCOUNT", f"{a['code']} {a['name']} is a result account: it opens every year at zero.")
            amt = cents(b.get("amount_cents"), f"balance {i} amount_cents")
            side = b.get("balance_type") or ("debit" if amt >= 0 else "credit")
            if side not in ("debit", "credit"):
                raise Refused("BAD_AMOUNT", "balance_type is debit or credit.")
            rows.append((a["code"], abs(amt) if side == "debit" else -abs(amt)))
        with self.tx() as db:
            db.execute("INSERT INTO settings(key, value) VALUES ('bridge_year', ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(key),))
            for code, amt in rows:
                db.execute("INSERT INTO opening_balances(account_code, amount_cents) VALUES (?,?) "
                           "ON CONFLICT(account_code) DO UPDATE SET amount_cents=excluded.amount_cents", (code, amt))
                db.execute("UPDATE accounts SET active=1 WHERE code=?", (code,))
            self.note(db, by, "opening_balances_set", fiscal_year=key, accounts=len(rows))
        return self.opening_report(key)

    def delete_opening(self, account_code, by):
        code = str(account_code or "").strip()
        with self.tx() as db:
            n = db.execute("DELETE FROM opening_balances WHERE account_code=?", (code,)).rowcount
            if not n:
                raise Refused("NOT_FOUND", f"No opening balance on {code}.")
            if not db.execute("SELECT 1 FROM opening_balances LIMIT 1").fetchone():
                db.execute("DELETE FROM settings WHERE key='bridge_year'")
            self.note(db, by, "opening_balance_deleted", account=code)
        return {"deleted": code}

    def opening(self, key):
        """(balance-sheet account → opening balance, debit positive; result of earlier years not yet closed
        to equity, profit positive) for the fiscal year key. UB becomes IB: the bridge plus everything
        posted between the start of the books and the start of this year."""
        start, _ = self.fy_range(key)
        bridge, out, lower = self.bridge_year(), {}, "0000-00-00"
        if bridge:
            bstart, _ = self.fy_range(bridge)
            if start < bstart:
                return {}, 0
            out = {r[0]: r[1] for r in self.q("SELECT account_code, amount_cents FROM opening_balances")}
            lower = bstart
        result = 0
        for code, net in self.q("SELECT l.account_code, SUM(l.debit_cents) - SUM(l.credit_cents) FROM lines l "
                                "JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' AND e.entry_date>=? AND e.entry_date<? "
                                "GROUP BY l.account_code", (lower, start)):
            if self.is_balance(code):
                out[code] = out.get(code, 0) + net
            else:
                result -= net
        return {k: v for k, v in out.items() if v}, result

    def state_opening(self, db, key, amounts, source):
        """Keep what a source says the year opened with, to compare the book's own figure with."""
        db.execute("DELETE FROM stated_openings WHERE fiscal_year=?", (key,))
        db.executemany("INSERT INTO stated_openings(fiscal_year, account_code, amount_cents, source, noted_at) VALUES (?,?,?,?,?)",
                       [(key, c, v, source, now_utc()) for c, v in sorted(amounts.items()) if v])

    def compare_opening(self, stated, derived, unclosed):
        """(accounts where stated and derived differ, whether the year before only lacks its closing entry): many
        systems show last year's result on 2099 in the next year's IB before 8999/2099 is booked."""
        diffs = [{"account_code": c, "file_cents": stated.get(c, 0), "book_cents": derived.get(c, 0)}
                 for c in sorted(set(stated) | set(derived)) if stated.get(c, 0) != derived.get(c, 0)]
        only_result = bool(unclosed and len(diffs) == 1 and diffs[0]["account_code"].startswith("20")
                           and diffs[0]["file_cents"] - diffs[0]["book_cents"] == -unclosed)
        return diffs, only_result

    def openings(self):
        """Every year's opening balance: where it comes from, its accounts, and whether it agrees with what a SIE
        file (or the book's earlier start) said the year opened with."""
        bridge, names, out = self.bridge_year(), {r[0]: r[1] for r in self.q("SELECT code, name FROM accounts")}, []
        years = [y for y in self.fiscal_years() if y["status"] != "upcoming"]
        for i, y in enumerate(years):
            key = y["fiscal_year"]
            ob, unclosed = self.opening(key)
            rows = self.q("SELECT account_code, amount_cents, source, noted_at FROM stated_openings WHERE fiscal_year=?", (key,))
            stated = {r[0]: r[1] for r in rows}
            kind = "stored" if key == bridge else "missing" if bridge and key < bridge else "none" if i == 0 else "derived"
            total = sum(ob.values()) - unclosed
            item = {"fiscal_year": key, "label": y["label"], "date": y["date_from"], "kind": kind, "entries": y["entries"],
                    "from_year": years[i - 1]["fiscal_year"] if kind == "derived" else None,
                    "accounts": [{"account_code": c, "account_name": names.get(c, ""), "amount_cents": v,
                                  **({"stated_cents": stated.get(c, 0)} if rows else {})}
                                 for c, v in sorted((dict.fromkeys(stated, 0) | ob).items())],
                    "result_not_closed_cents": unclosed, "balanced": total == 0, "difference_cents": total}
            if rows:
                diffs, only_result = self.compare_opening(stated, ob, unclosed)
                item["compared_with"] = {"source": rows[0][2], "noted_at": rows[0][3], "agrees": not diffs or only_result,
                                         "differences": diffs, **({"only_result_not_closed": True} if only_result else {})}
            out.append(item)
        return out

    def opening_report(self, key):
        bridge = self.bridge_year()
        stored = self.q("SELECT o.account_code, a.name, o.amount_cents FROM opening_balances o JOIN accounts a ON a.code=o.account_code ORDER BY 1")
        total = sum(r[2] for r in stored)
        out = {"bridge_year": bridge,
               "bridge": [{"account_code": r[0], "account_name": r[1], "amount_cents": abs(r[2]),
                           "balance_type": "debit" if r[2] >= 0 else "credit"} for r in stored],
               "bridge_balanced": total == 0, **({"bridge_difference_cents": total} if total else {})}
        if not key:
            out["years"] = [{k: v for k, v in y.items() if k != "accounts"} for y in self.openings()]
        if key:
            ob, unclosed = self.opening(int(key))
            names = {r[0]: r[1] for r in self.q("SELECT code, name FROM accounts")}
            out["fiscal_year"] = int(key)
            out["derived_opening_balances"] = [{"account_code": k, "account_name": names.get(k, ""), "net_cents": v}
                                               for k, v in sorted(ob.items())]
            year = next((y for y in self.openings() if y["fiscal_year"] == int(key)), None)
            if year:
                out |= {k: year[k] for k in ("kind", "from_year", "date", "balanced", "compared_with") if year.get(k) is not None}
            if unclosed:
                out["earlier_result_not_closed_cents"] = unclosed
                out["note"] = ("Earlier years' result has not been moved to equity (no closing entry): the balance sheet "
                               "shows it as its own line until the year-end entry (8999 / 2099) is booked.")
        return out

    # --- periods ----------------------------------------------------------------------------------
    def books_start(self):
        firsts = []
        if self.bridge_year():
            firsts.append(self.fy_range(self.bridge_year())[0][:7])
        r = self.q1("SELECT MIN(entry_date) FROM entries WHERE status='posted'")
        if r[0]:
            firsts.append(r[0][:7])
        return min(firsts) if firsts else None

    def kept_from(self):
        """The first month kept in this book itself. Earlier years imported afterwards were closed and filed in the
        system they came from: no open months, no deadlines."""
        start, kept = self.books_start(), self.setting("kept_from")
        return max(start, kept) if start and kept else start

    def first_day(self):
        """The first day of the book's first fiscal year (of its opening balances or first posted verification);
        None for an empty book."""
        years = [k for k in (self.bridge_year(),) if k]
        r = self.q1("SELECT MIN(fiscal_year) FROM entries WHERE status='posted'")
        if r[0]:
            years.append(r[0])
        return self.fy_range(min(years))[0] if years else None

    def check_date(self, d, allow_future=False, allow_earlier_year=False):
        """What an agent's date should be: not after today, not before the book's first year."""
        today = self.today()
        if d > today and not allow_future:
            raise Refused("FUTURE_DATE", f"{d} is after today ({today}). Book what has happened, dated when it happened; "
                          "if a later date is really meant (a planned accrual), pass allow_future=true.")
        first = self.first_day()
        if first and d < first and not allow_earlier_year:
            raise Refused("BEFORE_BOOKS_START", f"{d} is before the book's first year, which starts {first}. A verification "
                          "there opens a year without opening balances: import that year's SIE file first, or pass "
                          "allow_earlier_year=true if the year is really to be kept here.")

    def same_document(self, docs, live="e.reverses_id IS NULL AND e.reversed_by_id IS NULL"):
        for doc in docs:
            for col in ("ref", "url"):
                if doc.get(col):
                    r = self.q1(f"SELECT e.id FROM entries e JOIN attachments t ON t.entry_id=e.id WHERE t.{col}=? "
                                f"AND t.removed_at IS NULL AND {live}", (doc[col],))
                    if r:
                        return self.entry(r[0]), f"the same document ({doc[col]})"
        return None, None

    def find_duplicate(self, d, total, reference=None, description=None, docs=(), exclude=None):
        """A verification already in the book that this one repeats: the same day and amount with the same reference
        (or, with none, the same text), or the same document. Reversed ones and reversals do not count."""
        live = "e.reverses_id IS NULL AND e.reversed_by_id IS NULL" + (f" AND e.id<>{int(exclude)}" if exclude else "")
        twin, why = self.same_document(docs, live)
        if twin:
            return twin, why
        rows = self.q("SELECT e.id, e.reference, e.description FROM entries e WHERE e.entry_date=? AND "
                      f"(SELECT SUM(debit_cents) FROM lines WHERE entry_id=e.id)=? AND {live}", (d, total))
        ref = (str(reference or "").strip().lower()) or None
        for eid, r, text in rows:
            if ref and (r or "").strip().lower() == ref:
                return self.entry(eid), f"the same date, amount and reference ({reference})"
            if not ref and not r and description and text.strip().lower() == str(description).strip().lower():
                return self.entry(eid), "the same date, amount and text"
        return None, None

    def periods(self, fiscal_year=None):
        key = int(fiscal_year) if fiscal_year else self.fy_of(self.today())
        frm, to = self.fy_range(key)
        closed = {r["month"]: r for r in self.q("SELECT * FROM periods WHERE month BETWEEN ? AND ?", (frm[:7], to[:7]))}
        out = []
        for m in self.months(frm, to):
            r = self.q1("SELECT COUNT(*), SUM(e.status='draft') FROM entries e WHERE substr(e.entry_date,1,7)=?", (m,))
            p = closed.get(m)
            out.append({"month": m, "status": "closed" if p else "open", "entries": r[0], "drafts": r[1] or 0,
                        **({"closed_by": p["closed_by"], "closed_at": p["closed_at"]} if p else {}),
                        **({"notes": p["notes"]} if p and p["notes"] else {})})
        return {"fiscal_year": key, "date_from": frm, "date_to": to, "months": out}

    def close_month(self, month, by, notes=None):
        m = month_of(month)
        if self.q1("SELECT 1 FROM periods WHERE month=?", (m,)):
            raise Refused("ALREADY_CLOSED", f"{m} is already closed.")
        if month_end(m) >= self.today():
            raise Refused("NOT_ENDED", f"{m} has not ended: a month is closed after its last day.")
        start = self.books_start()
        prev = add_months(m, -1)
        if start and prev >= start and not self.q1("SELECT 1 FROM periods WHERE month=?", (prev,)):
            raise Refused("PREVIOUS_OPEN", f"Months close in order: close {prev} first (month_close_checklist month={prev}).")
        drafts = self.q1("SELECT COUNT(*) FROM entries WHERE status='draft' AND substr(entry_date,1,7)=?", (m,))[0]
        if drafts:
            raise Refused("DRAFTS_LEFT", f"{drafts} draft(s) dated in {m}: post or delete them first "
                          f"(manage_journal_entry action=list status=draft date_from={m}-01).")
        import plans
        due = plans.due_in(self, m)
        if due:
            raise Refused("PLANS_LEFT", f"{sum(len(x) for _, x in due)} part(s) of accruals and depreciation up to {m} are not booked ({', '.join(p['name'] for p, _ in due[:5])}): "
                          "book them first (manage_accrual_plan action=book), or stop a plan that no longer holds.")
        tot = self.q1("SELECT COUNT(DISTINCT e.id), COALESCE(SUM(l.debit_cents),0) FROM entries e JOIN lines l ON l.entry_id=e.id "
                      "WHERE e.status='posted' AND substr(e.entry_date,1,7)=?", (m,))
        with self.tx() as db:
            db.execute("INSERT INTO periods(month, fiscal_year, closed_by, closed_at, notes, debit_cents, entry_count) VALUES (?,?,?,?,?,?,?)",
                       (m, self.fy_of(month_end(m)), by, now_utc(), (notes or None), tot[1], tot[0]))
            self.note(db, by, "month_closed", month=m, entries=tot[0])
        return {"closed": m, "entries": tot[0], "debit_cents": tot[1]}

    def close_through(self, month, by, notes=None):
        """Every open month up to and including this one, in order. All are checked first: it closes them all or none."""
        last = month_of(month)
        with self.lock:
            if month_end(last) >= self.today():
                raise Refused("NOT_ENDED", f"{last} has not ended: a month is closed after its last day.")
            start = self.books_start()
            closed = {r[0] for r in self.q("SELECT month FROM periods")}
            todo = [m for m in self.months(f"{start}-01", month_end(last)) if m not in closed] if start and start <= last else []
            if not todo:
                raise Refused("NOTHING_TO_CLOSE", f"No month up to {last} is open.")
            drafts = self.q("SELECT substr(entry_date,1,7), COUNT(*) FROM entries WHERE status='draft' AND entry_date BETWEEN ? AND ? "
                            "GROUP BY 1 ORDER BY 1", (f"{todo[0]}-01", month_end(last)))
            if drafts:
                raise Refused("DRAFTS_LEFT", "Drafts are left in " + ", ".join(f"{r[0]} ({r[1]})" for r in drafts) + ": post or delete "
                              "them first (manage_journal_entry action=list status=draft). No month was closed.")
            import plans
            due = plans.due_in(self, last)
            if due:
                raise Refused("PLANS_LEFT", f"{sum(len(x) for _, x in due)} part(s) of accruals and depreciation up to {last} are not booked: book them first "
                              f"(manage_accrual_plan action=book month={last}). No month was closed.")
            return [self.close_month(m, by, notes) for m in todo]

    def reopen_month(self, month, by, reason):
        m = month_of(month)
        if not str(reason or "").strip():
            raise Refused("REASON_REQUIRED", "Say why the month is reopened; it is kept in the history.")
        if not self.q1("SELECT 1 FROM periods WHERE month=?", (m,)):
            raise Refused("NOT_CLOSED", f"{m} is not closed.")
        later = self.q1("SELECT month FROM periods WHERE month>? ORDER BY month DESC LIMIT 1", (m,))
        if later:
            raise Refused("LATER_CLOSED", f"{later[0]} is closed after it: months reopen from the latest.")
        with self.tx() as db:
            db.execute("DELETE FROM periods WHERE month=?", (m,))
            self.note(db, by, "month_reopened", month=m, reason=str(reason).strip()[:300])
        return {"reopened": m}

    # --- voucher series ---------------------------------------------------------------------------
    def voucher_gaps(self, fiscal_year=None, series=None):
        where, args = ["status='posted'"], []
        if fiscal_year:
            where.append("fiscal_year=?")
            args.append(int(fiscal_year))
        if series:
            where.append("series=?")
            args.append(str(series).upper())
        out = []
        for fy, s in self.q(f"SELECT DISTINCT fiscal_year, series FROM entries WHERE {' AND '.join(where)} ORDER BY 1, 2", args):
            nums = [r[0] for r in self.q("SELECT number FROM entries WHERE fiscal_year=? AND series=? AND number IS NOT NULL ORDER BY number", (fy, s))]
            expected = 1
            for n in nums:
                if n > expected:
                    after = self.q1("SELECT entry_date FROM entries WHERE fiscal_year=? AND series=? AND number=?", (fy, s, expected - 1)) if expected > 1 else None
                    out.append({"fiscal_year": fy, "series": s, "missing_from": expected, "missing_to": n - 1,
                                "gap_size": n - expected, **({"after_date": after[0]} if after else {})})
                expected = n + 1
        return out

    # --- filings ----------------------------------------------------------------------------------
    def record_filing(self, by, kind, period_to, period_from=None, due_date=None, filed_at=None, reference=None,
                      amount_cents=None, notes=None):
        kinds = ("vat_return", "employer_declaration", "income_tax_return", "annual_report", "periodic_summary", "other")
        if kind not in kinds:
            raise Refused("BAD_KIND", f"kind is one of {', '.join(kinds)}.")
        pt = day(period_to, "period_to")
        filed = day(filed_at, "filed_at") if filed_at else self.today()
        if filed > self.today():
            raise Refused("IN_THE_FUTURE", "filed_at cannot be in the future: record a filing once it is made.")
        amt = cents(amount_cents, "amount_cents") if amount_cents not in (None, "") else None
        with self.tx() as db:
            db.execute("INSERT INTO filings(kind, period_from, period_to, due_date, filed_at, reference, amount_cents, notes, recorded_by, recorded_at) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(kind, period_to) DO UPDATE SET period_from=COALESCE(excluded.period_from, period_from), "
                       "due_date=COALESCE(excluded.due_date, due_date), filed_at=excluded.filed_at, reference=COALESCE(excluded.reference, reference), "
                       "amount_cents=COALESCE(excluded.amount_cents, amount_cents), notes=COALESCE(excluded.notes, notes), "
                       "recorded_by=excluded.recorded_by, recorded_at=excluded.recorded_at",
                       (kind, day(period_from, "period_from") if period_from else None, pt, day(due_date, "due_date") if due_date else None,
                        filed, (reference or None), amt, (notes or None), by, now_utc()))
            self.note(db, by, "filing_recorded", kind=kind, period_to=pt, filed_at=filed)
        return dict(self.q1("SELECT * FROM filings WHERE kind=? AND period_to=?", (kind, pt)))

    def filings(self, date_from=None, date_to=None):
        return [dict(r) for r in self.q("SELECT * FROM filings WHERE period_to>=? AND period_to<=? ORDER BY period_to",
                                        (date_from or "0000", date_to or "9999"))]

    def delete_filing(self, filing_id, by):
        with self.tx() as db:
            r = db.execute("SELECT kind, period_to FROM filings WHERE id=?", (filing_id,)).fetchone()
            if not r:
                raise Refused("NOT_FOUND", f"No filing {filing_id}.")
            db.execute("DELETE FROM filings WHERE id=?", (filing_id,))
            self.note(db, by, "filing_deleted", kind=r[0], period_to=r[1])
        return {"deleted": filing_id}

    # --- counts -----------------------------------------------------------------------------------
    def counts(self):
        r = self.q1("SELECT COUNT(*), SUM(status='posted'), SUM(status='draft'), MIN(entry_date), MAX(entry_date) FROM entries")
        return {"entries": r[0], "posted": r[1] or 0, "drafts": r[2] or 0, "first_date": r[3], "last_date": r[4],
                "accounts_active": self.q1("SELECT COUNT(*) FROM accounts WHERE active=1")[0],
                "templates": self.q1("SELECT COUNT(*) FROM templates WHERE active=1")[0]}

    # --- agent keys made on the book page ---------------------------------------------------------
    # A key is ab_<book>_<48 hex>: the book is in it, so a request finds its book without trying every
    # one; only its SHA-256 is kept, and the person sees it once. Keys in MCP_KEYS stay the operator's.
    KEY_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,31}")

    def agent_keys(self):
        seen = {r["name"]: r["at"] for r in self.q("SELECT name, at FROM agent_seen")}
        return [dict(r) | {"last_used": seen.get(r["name"])} for r in
                self.q("SELECT id, name, hint, created_at, created_by FROM agent_keys WHERE revoked_at IS NULL ORDER BY id")]

    def seen_at(self, name):
        r = self.q1("SELECT at FROM agent_seen WHERE name=?", (name,))
        return r[0] if r else None

    def create_agent_key(self, name, by, taken=()):
        import hashlib
        import secrets
        name = (name or "").strip()
        if not self.KEY_NAME.fullmatch(name):
            raise Refused("BAD_NAME", "An agent's name is 1-32 letters, digits, space, dot, - or _, starting with a letter or digit.")
        if name.lower() in {t.lower() for t in taken} or self.q1(
                "SELECT 1 FROM agent_keys WHERE lower(name)=lower(?) AND revoked_at IS NULL", (name,)):
            raise Refused("NAME_TAKEN", f"An agent called {name!r} already has a key here. Choose another name.")
        key = f"ab_{self.slug}_{secrets.token_hex(24)}"
        with self.tx() as db:
            db.execute("INSERT INTO agent_keys(name, hash, hint, created_at, created_by) VALUES (?,?,?,?,?)",
                       (name, hashlib.sha256(key.encode()).hexdigest(), key[:len(self.slug) + 8] + "…" + key[-4:], now_utc(), by))
            self.note(db, by, "agent_key_created", name=name)
        return key

    def revoke_agent_key(self, kid, by):
        r = self.q1("SELECT name FROM agent_keys WHERE id=? AND revoked_at IS NULL", (int(kid),))
        if not r:
            raise Refused("NOT_FOUND", "No such key, or it is already revoked.")
        with self.tx() as db:
            db.execute("UPDATE agent_keys SET revoked_at=?, revoked_by=? WHERE id=?", (now_utc(), by, int(kid)))
            self.note(db, by, "agent_key_revoked", name=r[0])
        return r[0]

    def agent_of_key(self, key):
        """The name of the agent a page-made key belongs to, or None."""
        import hashlib
        import hmac
        digest = hashlib.sha256(key.encode()).hexdigest()
        r = self.q1("SELECT name, hash FROM agent_keys WHERE hash=? AND revoked_at IS NULL", (digest,))
        return r[0] if r and hmac.compare_digest(r[1], digest) else None

    def mark_seen(self, name):
        """When an agent last called, kept at most once every five minutes."""
        import time
        seen = self.__dict__.setdefault("_seen", {})
        if time.monotonic() - seen.get(name, -1e9) < 300:
            return
        seen[name] = time.monotonic()
        with self.tx() as db:
            db.execute("INSERT INTO agent_seen(name, at) VALUES (?,?) ON CONFLICT(name) DO UPDATE SET at=excluded.at", (name, now_utc()))

    def history(self, limit=50, entry_id=None):
        rows = self.q("SELECT * FROM history" + (" WHERE entry_id=?" if entry_id else "") + " ORDER BY id DESC LIMIT ?",
                      ((entry_id,) if entry_id else ()) + (max(1, min(int(limit or 50), 500)),))
        return [dict(r) | {"detail": json.loads(r["detail"]) if r["detail"] else None} for r in rows]
