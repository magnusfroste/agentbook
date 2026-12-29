"""Who says yes, and how: on the page, in the chat with the agent, or the agent by itself.

A small firm keeps its books through its agent, and nobody should have to open a web page to approve a month's
expenses. In chat mode the agent asks: AgentBook writes the question from what the book holds, the agent shows it, the
person answers, and the agent passes the answer on with the person's own words. Then AgentBook does exactly what was
asked and nothing else: if a report changed after the question, the yes no longer counts and it is asked again.

AgentBook cannot prove that a person said yes; it takes the agent's word for it, as a bank takes a clerk's. So the
question, the words, the name, the agent and the time are kept, and cannot be changed afterwards.
"""
import contextvars
import hashlib
import json
import time

from ledger import Refused, kr, now_utc

PERSON = "person"
KINDS = {"expense_approval": "expense reports", "plan_approval": "accrual and depreciation plans", "invoice_sending": "invoice emails"}
MODES = ("person", "chat", "agent")
SOON = 10            # seconds: nobody reads a question and answers it faster, but an agent that answers itself does
KEPT = 7 * 86400     # an answer to a question older than this is asked again
ACTING = contextvars.ContextVar("acting", default=False)  # doing what a person just said yes to

SCHEMA = """
CREATE TABLE IF NOT EXISTS approvals(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, tool TEXT NOT NULL, args TEXT NOT NULL, subject TEXT NOT NULL,
  question TEXT NOT NULL, digest TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting'
    CHECK(status IN ('waiting', 'yes', 'no', 'lapsed')),
  asked_by TEXT NOT NULL, asked_at TEXT NOT NULL, asked_time REAL NOT NULL,
  person TEXT, said TEXT, passed_on_by TEXT, answered_at TEXT);
CREATE INDEX IF NOT EXISTS approvals_subject ON approvals(subject);
CREATE TRIGGER IF NOT EXISTS approvals_kept_u BEFORE UPDATE ON approvals WHEN OLD.status<>'waiting'
BEGIN SELECT RAISE(ABORT, 'APPROVAL_IS_KEPT: What a person answered cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS approvals_kept_d BEFORE DELETE ON approvals WHEN OLD.status<>'waiting'
BEGIN SELECT RAISE(ABORT, 'APPROVAL_IS_KEPT: What a person answered cannot be removed'); END;
"""


class Waiting(Refused):
    """Not a refusal: nothing is done yet, and a person is to be asked. result is what the agent gets."""

    def __init__(self, result):
        super().__init__("ASK_THE_PERSON", " ".join(x["question"] for x in result["ask"]) + " " + result["next"])
        self.result = result


def mode(book, key):
    """person, chat or agent, for one kind; its own setting, or the book's. In creative mode the agent does it all."""
    if book.creative:
        return "agent"
    if key in KINDS:
        return book.setting(key) or book.setting("approvals")
    # an agent's draft and a closed month always wait for a person; in the chat only where the book approves there
    return "chat" if book.setting("approvals") == "chat" else "person"


def modes(book):
    return {k: mode(book, k) for k in KINDS}


def context(book):
    say = {"person": "a person approves on the book page", "chat": "you ask the person in the chat and pass their answer on (person_approval)",
           "agent": "agents approve by themselves"}
    n = len(waiting(book))
    if book.creative:
        say["agent"] = "creative mode: do it yourself, no question to the person"
    return {**{KINDS[k]: f"{m}: {say[m]}" for k, m in modes(book).items()}, **({"questions_waiting": n} if n else {})}


# --- what is asked ------------------------------------------------------------------------------------

def _month(m):
    from expenses import MONTHS_SV
    return f"{MONTHS_SV[int(m[5:7]) - 1]} {m[:4]}"


def _expense_report(book, a):
    import expenses
    r = expenses.report(book, a["report_id"])
    if r["status"] != "submitted":
        raise Refused("ALREADY_APPROVED", f"Report {r['id']} is already {r['status']}.")
    lines = [dict(x) for x in book.q("SELECT * FROM expenses WHERE report_id=? ORDER BY id", (r["id"],))]
    without = sum(1 for x in lines if x["kind"] == "receipt" and not (x["doc_ref"] or x["doc_url"]))
    vat, top = sum(x["vat_cents"] for x in lines), sorted(lines, key=lambda x: -x["total_cents"])[:3]
    d = expenses._entry_date(book, r)
    text = (f"Rapport {r['id']}, {r['title']}: {len(lines)} utlägg, {kr(r['total_cents'])}" + (f", varav moms {kr(vat)}" if vat else "") + ". "
            + ("Störst: " + ", ".join(f"{x['merchant'] or x['purpose']} {kr(x['total_cents'])}" for x in top) + ". " if len(lines) > 1 else "")
            + (f"{without} saknar kvitto. " if without else "") + f"Bokförs {d} och kan sedan inte ändras. Godkänner du?")
    keep = ("id", "spent_on", "merchant", "purpose", "account_code", "total_cents", "vat_cents", "reverse_charge", "foreign_vat_cents")
    return f"expense_report:{r['id']}", text, [r["liability_account"], [[x[k] for k in keep] for x in lines]]


def _expense_paid(book, a):
    import expenses
    rs = expenses.to_pay(book, a.get("report_ids") or [a["report_id"]])
    return (f"expense_report_paid:{','.join(str(r['id']) for r in rs)}", f"{', '.join(r['title'] for r in rs)}: bokföra att {kr(sum(r['total_cents'] for r in rs))} "
            f"har betalats ut från banken {a.get('paid_on') or book.today()}. Stämmer det?", [[r["status"], r["total_cents"]] for r in rs])


def _plan(book, a):
    import plans
    p = dict(plans.plan(book, a["plan_id"]))
    stop = a.get("action") == "stop"
    if not stop and p["status"] != "proposed":
        raise Refused("NOT_PROPOSED", f"Plan {p['id']} is {p['status']} already.")
    text = (f"Avsluta planen {p['name']}" + (f" ({a['reason']})" if a.get("reason") else "") + ". Godkänner du?" if stop else
            f"{plans.KINDS[p['kind']]}: {p['name']}, {kr(p['total_cents'])} fördelat på {p['months']} månader från {_month(p['start_month'])}, "
            f"cirka {kr(p['total_cents'] // p['months'])} per månad (konto {p['result_account']} mot {p['balance_account']}). "
            "Delarna bokförs sedan månad för månad utan ny fråga. Godkänner du?")
    keep = ("kind", "name", "total_cents", "start_month", "months", "result_account", "balance_account", "move", "source_entry_id", "status")
    return f"plan:{p['id']}", text, [stop, *(p[k] for k in keep)]


def _invoice(book, a):
    import invoicing
    i = dict(invoicing.invoice(book, a["invoice_id"]))
    c = invoicing.customer(book, i["customer_id"])
    lines = [list(r) for r in book.q("SELECT description, quantity_milli, unit_price_cents, vat_rate FROM invoice_lines WHERE invoice_id=? ORDER BY id", (i["id"],))]
    what = "Kreditfaktura" if i["kind"] == "credit" else "Faktura"
    base = [i["status"], i["customer_id"], i["total_cents"], i["invoice_date"], i["due_date"], lines]
    if a.get("action") == "send":
        req = json.loads(i["send_request"] or "{}")
        reminder = (req.get("kind") or a.get("kind")) == "reminder"
        to = ", ".join((req.get("to") or []) + (req.get("cc") or []))
        return (f"invoice_send:{i['id']}", f"Skicka {'en påminnelse om faktura' if reminder else what.lower()} {i['number']} till {c['name']} ({to}), "
                f"{kr(i['total_cents'])}. Ämne: {req.get('subject')}." + (f" Meddelande: {req['message']}" if req.get("message") else "") + " Ska den skickas?",
                [base, req.get("to"), req.get("cc"), req.get("subject"), req.get("message"), req.get("kind")])
    if "amount_cents" in a or "paid_on" in a or a.get("payment"):
        n = a.get("amount_cents")
        return (f"invoice_payment:{i['id']}", f"Bokföra betalning av {what.lower()} {i['number']} från {c['name']}: {kr(int(n)) if n else 'hela det som återstår'}, "
                f"{a.get('paid_on') or book.today()}. Stämmer det?", [base, invoicing.paid(book, i["id"])])
    return (f"invoice:{i['id']}", f"{what} till {c['name']}: {kr(i['total_cents'])} inklusive moms, daterad {i['invoice_date']}, förfaller {i['due_date']}. "
            "Den får sitt nummer och bokförs, och kan sedan bara krediteras. Ska den utfärdas?", base)


def _draft(book, a):
    e = book.entry(a["entry_id"])
    if e["status"] != "draft":
        raise Refused("NOT_A_DRAFT", "The verification is posted already.")
    lines = [list(r) for r in book.q("SELECT account_code, debit_cents, credit_cents FROM lines WHERE entry_id=? ORDER BY id", (e["id"],))]
    text = "; ".join(f"{c} {'debet' if d else 'kredit'} {kr(d or k)}" for c, d, k in lines[:8]) + (" …" if len(lines) > 8 else "")
    return f"entry:{e['id']}", f"{e['entry_date']}, {e['description']}: {text}. Ska det bokföras?", [e["entry_date"], e["description"], lines]


def _reopen(book, a):
    r = book.q1("SELECT closed_at, entry_count FROM periods WHERE month=?", (a["month"],))
    if not r:
        raise Refused("NOT_CLOSED", f"{a['month']} is not closed.")
    return (f"month:{a['month']}", f"Öppna {_month(a['month'])} igen ({r[1]} verifikationer), för: {a['reason']}. Månaden kan då ändras tills den stängs på nytt. "
            "Godkänner du?", list(r))


ASKS = {"approve_expense_report": _expense_report, "mark_expense_report_paid": _expense_paid, "manage_accrual_plan": _plan, "manage_invoice": _invoice,
        "record_invoice_payment": _invoice, "post_journal_entry": _draft, "reopen_accounting_period": _reopen}


def _look(book, tool, args):
    """(subject, question, digest) as the book stands now."""
    subject, question, facts = ASKS[tool](book, args)
    return subject, question, hashlib.sha256(json.dumps([tool, args, facts], sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def ask(book, by, key, tool, args):
    """The question for the person, kept until it is answered. The same question asked again is the same one."""
    args = {k: v for k, v in args.items() if v not in (None, "")}
    with book.lock:
        subject, question, digest = _look(book, tool, args)
        for r in book.q("SELECT id, digest, asked_time FROM approvals WHERE status='waiting' AND subject=?", (subject,)):
            if r["digest"] == digest and time.time() - r["asked_time"] < KEPT:
                with book.tx() as db:  # the day it would be booked may have moved on
                    db.execute("UPDATE approvals SET question=? WHERE id=?", (question, r["id"]))
                return {"id": r["id"], "question": question}
            _lapse(book, r["id"])
        with book.tx() as db:
            i = db.execute("INSERT INTO approvals(kind, tool, args, subject, question, digest, asked_by, asked_at, asked_time) VALUES (?,?,?,?,?,?,?,?,?)",
                           (key, tool, json.dumps(args, ensure_ascii=False), subject, question, digest, by, now_utc(), time.time())).lastrowid
    return {"id": i, "question": question}


def _lapse(book, i):
    with book.tx() as db:
        db.execute("UPDATE approvals SET status='lapsed', answered_at=? WHERE id=?", (now_utc(), i))


def result(asks, **more):
    ids = [x["id"] for x in asks]
    return {"done": False, "waiting_for": "the person's answer", "ask": asks, **more,
            "next": "Nothing is done yet. Show the person " + ("the question" if len(ids) == 1 else f"all {len(ids)} questions (one yes can answer them all)")
                    + " as written here, in their language, and END YOUR TURN. When they have answered: person_approval "
                    f"{{action: 'yes', ids: {ids}, person: '<their name>', said: '<their answer, word for word>'}}, or action 'no'."}


def held(book, key, what, may=False):
    """The refusal in a book where a person approves on the page, and the way to have it otherwise."""
    k = key if key in KINDS else "approvals"
    how = (f"You may change it when the person asks for it: manage_book_settings {{action: 'set', {k}: 'chat'}}." if may else
           "The person changes it on the book page, under Inställningar (Godkännanden).")
    return Refused("HELD_FOR_PERSON", f"In this book a person does this on the book page: {what}. It is there for them; tell them it waits. "
                   f"To let them say yes here in the chat instead, the book's {k} is set to chat. {how}")


def gate(book, caller, key, what, tool, args, may=False):
    """Pass, or stop with the question for the person (chat) or with who does it (page)."""
    if caller == PERSON or ACTING.get():
        return
    m = mode(book, key)
    if m == "agent":
        return
    if m == "chat":
        raise Waiting(result([ask(book, caller, key, tool, args)]))
    raise held(book, key, what, may)


# --- the answer ---------------------------------------------------------------------------------------

def waiting(book):
    """The questions still open. One whose matter changed, or was settled on the page meanwhile, lapses here."""
    out = []
    with book.lock:
        for r in book.q("SELECT * FROM approvals WHERE status='waiting' ORDER BY id"):
            try:
                same = _look(book, r["tool"], json.loads(r["args"]))[2] == r["digest"] and time.time() - r["asked_time"] < KEPT
            except (Refused, KeyError, TypeError):
                same = False
            if same:
                out.append({"id": r["id"], "question": r["question"], "asked_by": r["asked_by"], "asked_at": r["asked_at"]})
            else:
                _lapse(book, r["id"])
    return out


def given(book, limit=50, subject=None):
    """The answers kept, newest first."""
    where, args = ("AND subject=? ", (subject,)) if subject else ("", ())
    return [{"id": r["id"], "answer": r["status"], "question": r["question"], "person": r["person"], "said": r["said"], "agent": r["passed_on_by"],
             "at": r["answered_at"]} for r in book.q(f"SELECT * FROM approvals WHERE status IN ('yes', 'no') {where}ORDER BY answered_at DESC, id DESC LIMIT ?",
                                                     (*args, max(1, min(int(limit or 50), 200))))]


def answer(book, caller, tools, yes, ids, person, said):
    """Pass on the person's answer. Each yes does what was asked, one by one; one that cannot be done says why."""
    person, said = " ".join(str(person or "").split())[:60], str(said or "").strip()[:500]
    if not isinstance(ids, list) or not ids:
        raise Refused("MISSING", "ids: which questions the person answered.")
    if not person or person.lower() in (caller.lower(), PERSON, "user", "användaren", "agent"):
        raise Refused("MISSING", "person is the name of the person who answered, not yours.")
    if not said:
        raise Refused("MISSING", "said is the person's answer in their own words: it is kept with the approval. Without an answer there is no approval.")
    out, now, ids = [], time.time(), list(dict.fromkeys(int(x) for x in ids))
    asked = {i: book.q1("SELECT * FROM approvals WHERE id=?", (i,)) for i in ids}
    if any(r and r["status"] == "waiting" and now - r["asked_time"] < SOON for r in asked.values()):
        raise Refused("TOO_SOON", "The question was asked seconds ago, and the person cannot have answered it. What they said before it does not count: "
                      "show them the question, end your turn and wait for their answer.")
    for i, r in asked.items():
        if not r:
            out.append({"id": i, "done": False, "error": "NOT_FOUND: no such question. person_approval action=list shows those that wait."})
            continue
        if r["status"] != "waiting":
            out.append({"id": i, "done": False, "error": f"NOT_WAITING: this question is {'answered' if r['status'] in ('yes', 'no') else 'no longer valid'} already."})
            continue
        args, tool = json.loads(r["args"]), r["tool"]
        if not yes:
            with book.tx() as db:
                _keep(db, r, "no", person, said, caller)
                book.note(db, f"{person} via {caller}", "approval_no", question=r["question"], said=said)
            out.append({"id": i, "done": True, "answer": "no"})
            continue
        with book.lock:  # looked at and done in one step
            try:
                fresh = _look(book, tool, args)[2] == r["digest"] and now - r["asked_time"] < KEPT
            except Refused:
                fresh = False
            if not fresh:
                _lapse(book, i)
                out.append({"id": i, "done": False, "error": "CHANGED: what was asked about has changed or been settled since, so the yes does not cover it. "
                            f"Call {tool} again for a new question."})
                continue
            token = ACTING.set(True)
            try:
                res = tools[tool](book, args, f"{person} via {caller}")
            except Refused as e:
                out.append({"id": i, "done": False, "error": str(e), "note": "The question still waits: put this right and pass the same yes on again."})
                continue
            finally:
                ACTING.reset(token)
            with book.tx() as db:
                _keep(db, r, "yes", person, said, caller)
        out.append({"id": i, "done": True, "result": {k: v for k, v in res.items() if k not in ("lines", "warnings", "parts", "history")}})
    n = sum(x["done"] for x in out)
    return {"done": n == len(out), "answered": n, "results": out}


def _keep(db, r, status, person, said, caller):
    db.execute("UPDATE approvals SET status=?, person=?, said=?, passed_on_by=?, answered_at=? WHERE id=?", (status, person, said, caller, now_utc(), r["id"]))
