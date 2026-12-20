# AgentBook

Part of [AgentHotel](https://www.agenthotel.org).

Double-entry bookkeeping that an agent keeps over MCP, in one SQLite file per company, with a page for the person whose books they are. Open source, self-hosted, and it runs with whatever model the agent runs on: nothing in it calls a model.

```text
Person:  Book yesterday's receipt from the office supplier and tell me what the VAT for Q4 looks like.
Agent:   agent_context()                                   today, the fiscal year, whether December is open
         manage_accounting_template(action="list", search="kontorsmaterial")
         manage_journal_entry(action="create", description="Kontorsmaterial, december",
              entry_date="2026-12-19", lines=[6110 D 360,00 · 2641 D 90,00 · 1930 K 450,00],
              documents=[{label: "Kvitto", ref: "scan:418"}])               → A51
         prepare_vat_return(year=2026, quarter=4)          → box 49: 46 385 kr to pay, due 2027-02-12
```

![The book page: overview](docs/overview.png)

The person opens their link and sees the same books: what needs attention, the deadlines, the drafts that wait for them, every verification with its document, the ledger, the income statement and balance sheet, the VAT return box by box, and the months to close.

## Where it comes from

AgentBook is the accounting module of [FlowWink](https://github.com/magnusfroste/flowwink) made small enough to stand alone. FlowWink's accounting is part of a whole business system on Supabase; AgentBook is the same ledger without the rest: no Postgres, no edge functions, no build step. Python's standard library and SQLite, a 181 MB image.

The tools carry FlowWink's names and arguments, so an agent that has booked in one can book in the other:

| In AgentBook | From FlowWink |
| --- | --- |
| `manage_journal_entry`, `post_journal_entry`, `manage_journal_entry_document` | the same: create / list / void (a mirror entry, never an edit) / delete drafts, template booking with `template_id` + `amount_cents` |
| `manage_accounting_template`, `suggest_accounting_template` | the same, with FlowWink's 98 BAS templates |
| `manage_chart_of_accounts` | the same, with the whole BAS 2024 chart (1 262 accounts, the common 460 active) |
| `accounting_reports` | balance sheet, income statement, trial balance, general ledger |
| `manage_opening_balances` | the same rule: only the first year is stored, every later year is derived (UB becomes IB) |
| `list_fiscal_years`, `manage_fiscal_year`, `list_accounting_periods`, `month_close_checklist`, `close_accounting_period` | the same; reopening is the person's, on the page |
| `prepare_vat_return`, `manage_account_tax_boxes` | the same SKV 4700 box map, as data in the book |
| `statutory_deadlines`, `manage_statutory_filing`, `check_books`, `list_voucher_gaps` | the same |
| `read_sie_file`, `import_sie_file`, `export_accounting` | read, import and write SIE 4, in CP437 as the format says |
| `agent_context`, `manage_book_settings`, `book_history` | the company, today, the rules; settings; who did what |

Left out on purpose: invoicing, bank reconciliation, expenses, payroll, fixed assets, budgets, analytic accounts, approval chains and multi-currency. Those are other agent apps (AgentScan holds the receipts) or a later version.

## What the ledger itself refuses

These hold in the database (SQLite triggers), not only in the code, so no other writer can break them either:

- **A posted verification is final.** Its lines, date and text cannot change, and it cannot be deleted. A mistake is corrected with `action=void`: a mirror entry dated in an open month, linked both ways. Reversing twice is refused.
- **Debit equals credit**, over at least two lines, before anything is posted.
- **A closed month takes nothing new.** Months close in order, after their last day, with no drafts left. A person reopens from the latest, with a reason.
- **Voucher numbers are given at posting**, per series and fiscal year, so AgentBook makes no gaps.
- **The history is written once**: who created, posted, voided, closed, imported or changed what.

And in the code: an unknown account is refused with its neighbours named; an opening balance for a later year is refused (`IB_IS_DERIVED`); the VAT return lists any VAT account that moved but belongs to no box, and leaves verifications against 2650 (the settlement) out of the boxes; a SIE file read as text somewhere (å ä ö destroyed) is refused at import.

## Agents' bookings as drafts

By default an agent posts directly. The person can switch the book to **drafts** on the page: then what an agent books waits under *Väntar på dig* until the person posts it, and `post_journal_entry` from an agent is refused. Only the person can change this.

## Documents

Every verification should carry its underlag (Bokföringslagen 5 kap. 7 §). AgentBook keeps a reference, not the file: a link, a `ref` such as `scan:412` for [AgentScan](https://github.com/magnusfroste/agentscan) document 412, and optionally its SHA-256. `check_books` and the month-close checklist name the verifications that have none.

## Run it

```bash
cp env.example .env   # set MCP_KEYS, OPERATOR_TOKEN, LINK_SECRET, PUBLIC_URL
docker compose up -d --build
```

Connect the agent to `https://<domain>/mcp` with `Authorization: Bearer <its key>`. For Hermes, in `config.yaml`:

```yaml
mcp_servers:
  book:
    url: https://book.example.com/mcp
    headers:
      Authorization: Bearer <key>
```

`curl -H "Authorization: Bearer $OPERATOR_TOKEN" https://<domain>/health/books` lists every book with the **link for its owner**. The link sets a session cookie for 30 days and takes the code out of the address bar.

One service holds several books: a key names its book (`name:key:book`) and reaches nothing else. Each book is `/data/books/<book>/book.sqlite`; back up `/data`.

### Moving in from another system

Export SIE 4 from Fortnox, Visma or Bokio. On the page, *Inställningar → Importera SIE-fil* shows what would happen and imports on a second click. An agent sends the bytes as base64 to `import_sie_file` (`dry_run` first), or the raw file:

```bash
curl -sS --data-binary @export.se -H "Authorization: Bearer <key>" "https://<domain>/import/sie?dry_run=true"
```

The first file's `#IB 0` becomes the opening balances; a later file's `#IB` is compared with the derived balances instead. Verifications keep their series and numbers, and a second import of the same file imports nothing twice.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Security

- Agents send a key of 32+ characters; people hold a link with a 40-character code derived from `OPERATOR_TOKEN`. Changing the token ends every session and makes new links.
- Wrong keys, codes and tokens are logged with their address and answered 429 after 20 in ten minutes.
- The page's calls need the session cookie and a header a form on another site cannot set. The page is served with a strict Content-Security-Policy and builds everything with `textContent`: nothing from the books is put on the page as HTML.
- The log names tools and dates, never descriptions, amounts' texts or documents.
- Download links are signed and last an hour.

Verify the VAT box map and the deadlines with an accountant before filing: AgentBook prepares, it does not file.
