# AgentBook

Part of [AgentHotel](https://www.agenthotel.org).

Double-entry bookkeeping and invoicing that an agent keeps over MCP, in one SQLite file per company, with a page for the person whose books they are. Open source, self-hosted, and it runs with whatever model the agent runs on: nothing in it calls a model.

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

The person opens their link and sees the same books, with the pages on the left and on the right what happened, who did it and when (the agent's work and their own), opening the verification or invoice behind each line: what needs attention, the deadlines, the drafts that wait for them, every verification with its document, the ledger, the income statement and balance sheet, the VAT return box by box, and the months to close.

## Where it comes from

AgentBook is the accounting module of [FlowWink](https://github.com/magnusfroste/flowwink) made small enough to stand alone. FlowWink's accounting is part of a whole business system on Supabase; AgentBook is the same ledger without the rest: no Postgres, no edge functions, no build step. Python's standard library and SQLite, a 181 MB image.

The tools carry FlowWink's names and arguments, so an agent that has booked in one can book in the other:

| In AgentBook | From FlowWink |
| --- | --- |
| `manage_journal_entry`, `post_journal_entry`, `manage_journal_entry_document` | the same: create / list / void (a mirror entry, never an edit) / delete drafts, template booking with `template_id` + `amount_cents` |
| `manage_files`, `import_archive` | AgentBook's own: the receipts and invoices kept as files, and a year with all of them read from another AgentBook |
| `manage_chart_of_accounts` | the same, with the whole BAS 2026 chart (1 282 accounts, the common 450 active), searched with everyday words: *usb-hubb* finds 5410, *domän* 6540 (`data/account_words.json`; add words there) |
| `manage_accounting_template`, `suggest_accounting_template` | 109 templates, each checked against the official BAS 2026 workbook (`data/bas2026_official.json`): every account is a BAS account and books what the template's name says |
| `accounting_reports` | balance sheet, income statement, trial balance, general ledger; new here: the month's report |
| `manage_accrual_plan` | new here: accruals and depreciation as a plan approved once and booked month by month |
| `manage_opening_balances` | the same rule: only the first year is stored, every later year is derived (UB becomes IB) |
| `income_tax_return`, `annual_report` | new here: Inkomstdeklaration 2 with its SRU files, and the annual report after K2 built of blocks |
| `year_end_checklist` | new here: the year-end step by step, in order, with VAT settlement, tax and result ready to book, and questions only the person can answer |
| `list_fiscal_years`, `manage_fiscal_year`, `list_accounting_periods`, `month_close_checklist`, `close_accounting_period` | the same; reopening is the person's, on the page |
| `prepare_vat_return`, `manage_account_tax_boxes` | the same SKV 4700 box map, as data in the book |
| `statutory_deadlines`, `manage_statutory_filing`, `check_books`, `list_voucher_gaps` | the same |
| `read_sie_file`, `import_sie_file`, `export_accounting` | read, import and write SIE 4, in CP437 as the format says |
| `manage_bank_statement` | new here: a bank statement row by row, checked against its balances, each row ticked off as it is booked |
| `agent_context`, `manage_book_settings`, `book_history` | the company, today, the rules; settings; who did what |
| `manage_customer`, `manage_invoice`, `create_credit_note`, `record_invoice_payment` | customer invoices: draft, issue, send, credit, pay |
| `invoice_overdue_check`, `ar_aging_report`, `send_dunning_reminders` | what is late, by age, checked against account 1510; reminders |

Left out on purpose: quotes, Peppol e-invoices, late-payment interest invoices, subscriptions, a live bank connection, payroll, an asset register (depreciation is a plan), budgets, analytic accounts, approval chains and multi-currency. Those are other agent apps (AgentScan holds the receipts) or a later version.

## What the ledger itself refuses

These hold in the database (SQLite triggers), not only in the code, so no other writer can break them either:

- **A posted verification is final.** Its lines, date and text cannot change, and it cannot be deleted. A mistake is corrected with `action=void`: a mirror entry dated in an open month, linked both ways. Reversing twice is refused.
- **Debit equals credit**, over at least two lines, before anything is posted.
- **A closed month takes nothing new.** Months close in order, after their last day, with no drafts left. A person reopens from the latest, with a reason.
- **Voucher numbers are given at posting**, per series and fiscal year, so AgentBook makes no gaps.
- **The history is written once**: who created, posted, voided, closed, imported or changed what.

And in the code: a booking that repeats one in the book (the same day, amount and reference, or the same document) is refused as `DUPLICATE` unless the agent says `allow_duplicate`, and `idempotency_key` makes a retry return the first result; a date after today or before the book's first year is refused; a negative amount is refused, not turned; `check_books` names pairs that look booked twice; an unknown account is refused with its neighbours named; an opening balance for a later year is refused (`IB_IS_DERIVED`); the VAT return lists any VAT account that moved but belongs to no box, warns when box 30–32 has VAT but 20–24 no base (a purchase booked on a cost account), when 60–62 has import VAT but 50 no base, and when sales without VAT sit on an account no box reads, and leaves verifications against 2650 (the settlement) out of the boxes; a SIE file read as text somewhere (å ä ö destroyed) is refused at import.

## Agents' bookings as drafts

By default an agent posts directly. The person can switch the book to **drafts** on the page: then what an agent books waits under *Väntar på dig* until the person posts it, or says yes in the chat where the book approves there. Only the person can change this.

## Documents

Every verification should carry its underlag (Bokföringslagen 5 kap. 7 §), and AgentBook keeps the file itself, whatever way it came: a photo sent to the agent in the chat, an invoice from the mail, a folder of downloads, a scan from [AgentScan](https://github.com/magnusfroste/agentscan).

```
Person:  [photo of a receipt]  Lunch with Kund AB, I paid it myself.
Agent:   create_upload_link(purpose="document")                      → a link; one takes many files
         curl --data-binary @IMG_2231.jpg -H 'X-File-Name: IMG_2231.jpg' <link>
                                                                     → {"ref": "file:12", …}
         manage_expenses(action="create", …, document={"ref": "file:12"})
```

- **The original, once.** A file lies in `documents/` next to the database, under its SHA-256. The same bytes sent again are the same file, and the answer says what it is booked on already.
- **Where a document can be given** (`manage_journal_entry`, `manage_expenses`, `manage_bank_statement`, `manage_accrual_plan`), `{"ref": "file:12"}` is one. A ref that is not a file in the book is refused, so none is made up. A link, or a reference such as `scan:412`, still works for what lies elsewhere.
- **What something booked rests on stays.** The database refuses to delete it. `manage_files` lists the files, those on nothing yet too.
- **The person** sees each file on its verification and expense, adds one there or many under *Verifikationer → Filer*, on the phone as well. PDFs and pictures are shown; anything else is downloaded, never opened as a page.
- **`check_books`** reads the files through and names one that is gone or changed. Sending the same file again puts it back.
- PDF, JPG, PNG, HEIC, WebP, TIFF, office files and text, at most 20 MB each. A backup is the whole book folder, not `book.sqlite` alone.

`check_books`, the month-end and the year-end name the verifications and expenses that have none.

### The year in one zip

A SIE 4 file has no place for a document, so a year moved with one loses its receipts. `export_accounting format=archive`, or *Inställningar → Årsarkiv*, gives a zip with the SIE file, every receipt named after its verification, the issued invoices, a register, the reports as CSV and checksums. Nothing in it needs AgentBook to be read.

```
underlag/U3_2026-03-31_Kvitto Kjell 2026-03-14.pdf
register.csv          which file belongs to what, and what has none
exempel-ab-2026.se    the figures, for any accounting program
arkiv.json            the same, for another AgentBook
```

`import_archive` reads it into another book: the verifications, and every receipt back where it was. Expenses and invoices come along as files to read, not as expenses and invoices.

## Who approves, and how

A small firm keeps its books through its agent, and nobody should have to open a web page to approve a month's expenses. A company where some enter and others approve wants the page. So the person chooses, under *Inställningar → Godkännanden* (`approvals`):

| | |
|---|---|
| `chat` | The agent asks in the chat, the person answers, and the agent passes the answer on. The default in a new book. |
| `person` | It waits on the page until a person approves. |
| `agent` | Agents approve by themselves. |

One kind may differ from the rest: `expense_approval`, `plan_approval`, `invoice_sending`. Drafts an agent made (`agent_posting=draft`) and reopening a closed month always need the person, in the chat where the book approves there. Whatever the choice, the page can approve too. In [creative mode](#run-it) nothing waits for a person.

```text
Agent:   approve_expense_report(report_ids=[16, 17])
         → done: false, ask: [{id: 4, "Rapport 16, Utlägg Anna Ek november 2026: 3 utlägg, 1 156,90 kr … Godkänner du?"}, {id: 5, …}]
Person:  ja, godkänn båda
Agent:   person_approval(action="yes", ids=[4, 5], person="Anna", said="ja, godkänn båda")
         → booked, by "Anna via hermes"
```

- **AgentBook writes the question**, from what the book holds: how many, how much, what is missing, when it is booked.
- **The yes covers what was shown and nothing else.** If a report, plan or email changes after the question, or a week passes, the yes does not count and it is asked anew.
- **An agent cannot answer in the same breath**: an answer within ten seconds of the question is refused, and so is one without the person's name and words.
- **The words are kept**: the question, the answer, who, through which agent and when, shown under *Agenter* and on the report, and the database refuses to change them.
- **What it cannot do** is prove that a person answered. It takes the agent's word, which is why the words are kept. Where that is not enough, choose `person`.

## Bank statements

The statement says what happened; the book has to say what it was. The agent takes the statement in and books from its rows, so nothing on it is forgotten and nothing is booked twice.

```text
Person:  Here is October's bank statement (a photo). Book it.
Agent:   manage_bank_statement(action="add", rows=[{date, text, amount_cents, balance_cents}, …], document={"ref": "scan:31"})
                                             → statement 1, 7 rows, 1 in the book already, 6 to book
         manage_bank_statement(action="book", statement_id=1, bookings=[
              {"rows": [4, 7], "account_code": "6570", "description": "Bankavgift"},
              {"row": 1, "account_code": "5010", "vat_rate": 25, "documents": [{"label": "Hyresavi", "ref": "scan:29"}]}])
                                             → A2, A3, A4; 3 rows left: what were they?
```

- **It has to add up.** The opening balance plus the rows must be the closing balance, and each row's own balance must follow from the one before. A row misread from a picture, left out or read twice is named, and nothing is taken in.
- **The rows** come from the agent, or from the bank's CSV export (`csv`, or `upload_id`), whatever the columns are called. Skatteverket's file from the tax account (skattekontot), which has no heading, goes in as it is, on 1630. The person can read a CSV file in on the page *Bank*.
- **Each row is its own verification**, dated as the row, with the bank's side filled in and the row as its document (`bank:1#4`). The other side is an account (with VAT taken out of the price), lines or a template. Several are booked in one call; one that is refused says why and does not stop the others.
- **What is booked already is ticked off** when day and amount are the same and there is no doubt: an invoice payment, an expense report paid back, a SIE import. What is a few days off is proposed, and `match` ties it. A voided verification gives its row back.
- **A row not booked carries what is known**: how one like it was booked last time, the invoice or expense report it may be.
- **The balances are compared**, and `get` says why they differ: rows not booked, verifications on the account that no row stands for, or something wrong before the statement begins.
- The whole statement is refused as the document of a single verification: what is not on it, such as the annual meeting's decision, needs its own. A purchase that rests on the statement alone is named by `check_books`, since the statement shows the payment and not what was bought.
- The same works for the tax account: `account_code=1630`.

![A bank statement on the page](docs/bank.png)

## Invoices

An agent writes the invoice as data, not as a document: a customer, lines (text, quantity, unit, price, VAT rate) and a VAT treatment. AgentBook renders every invoice from one fixed template as a PDF, so an invoice always carries what Mervärdesskattelagen (2023:200) 17 kap. asks for, and the agent cannot forget the VAT number or the F-skatt line.

```text
Person:  Invoice Nordbygg for the 36 hours in November and send it to Lisa.
Agent:   manage_customer(action="list", search="Nordbygg")
         manage_invoice(action="create", customer_id=3, lines=[{"description": "Konsulttimmar november",
              "quantity": 36, "unit": "tim", "unit_price_cents": 125000, "vat_rate": 25}], issue=true)
                                                         → invoice 1015, OCR 10157, verification B4
         manage_invoice(action="send", invoice_id=4, message="Hej Lisa! …")
                                                         → prepared: waiting for you to send it on the page
```

![An invoice on the page, with the mail the agent prepared](docs/invoice.png)

- **Issuing is booking.** The invoice gets the next number in one unbroken series (from `invoice_start_number`), an OCR number (the invoice number with a Luhn check digit) and a verification in series B: 1510 against revenue and output VAT per rate. Its PDF is frozen with its SHA-256; the ledger's triggers refuse any change to an issued invoice, as to a posted verification.
- **A mistake is a credit note**, never an edit: whole, or a few lines, booked in reverse.
- **A payment** books 1930 against 1510 in series C; a part payment leaves the rest open, too much is refused.
- **VAT treatments**: Swedish VAT at 25, 12, 6 or 0 %, EU services and goods (reverse charge, the buyer's VAT number required), export of goods and services, and domestic construction reverse charge. Each lands on its own account and box in the VAT return.
- **Mail goes from the company's own mailbox** over SMTP (`SMTP_URL`, `SMTP_FROM`), with the PDF attached, a reply-to and a copy to the company's invoice address. Without SMTP the page shows the PDF to send by hand and *mark as sent*.
- **Who presses send** is the person's choice: an agent prepares the mail, and it goes when the person says so, in the chat or on the page. The person can let the agent send by itself. See [Who approves, and how](#who-approves-and-how). If the book holds agents' bookings as drafts, an agent cannot issue invoices or record payments either.
- `check_books` names overdue invoices, mail waiting to be sent, invoices never sent and reminders due (`reminder_days`, default 7 and 14 days after the due date).

![The PDF](docs/invoice-pdf.png)

## The month-end

`month_close_checklist` has two sorts of checks. A **blocking** one stops the close: the month has not ended, an earlier one is open, drafts are left, a plan's part is not booked. The others (`look_at`) are what a careful bookkeeper goes through first, and each says what it found:

- **Does the book agree** with the bank statement on the last day, and with the tax account? A month without a statement is named, not passed over.
- **Who owes, and who is owed?** Items on 1510 (outside AgentBook's own invoices) and 2440 older than 45 days, and payments that settle nothing.
- **Is something missing?** A cost booked in each of the three months before, or every third month, and not in this one: the rent, the phone bill.
- **Does something belong to other months?** A yearly insurance or licence in one month, a cost of November invoiced in December. Small items are left alone: under 7 000 kr (5 000 before 2026) a small company need not spread them (K2, BFNAR 2016:10).
- **Assets nobody writes down**, expenses and invoices left, documents missing.

What covers several months is a **plan** (`manage_accrual_plan`), approved once by the person under *Perioder*:

```text
Agent:   manage_accrual_plan(action="create", kind="prepaid_cost", source_voucher="A33", months=12)
                                             → proposed: 18 000 kr, 1 500 a month, March 2026 – February 2027
Person:  "ja" (in the chat, or on the page)  → A37 moves 18 000 kr from 6310 to 1730
Agent:   manage_accrual_plan(action="book")  → every part due, dated the last day of its month
```

- **Five kinds**: `prepaid_cost`, `prepaid_income`, `accrued_cost` (turned back the month after, or when the invoice is expected), `accrued_income` and `depreciation` (from the purchase; the accounts are filled in).
- **A part is booked when a verification for it stands.** Void it and it falls due again; book twice and the second does nothing. The parts add up to the total to the öre.
- **Months closed before the plan was made** are caught up together in the first open one, and the person sees how much that is before approving.
- `stop` ends a plan early: the rest is taken at once, or left on the balance account to be booked with the sale or the refund.
- **Who approves** is the person's choice: see [Who approves, and how](#who-approves-and-how).

`accounting_reports type=month_report` is what to show after the close: the month beside the one before, the same month last year and the year so far, the accounts that differ most from what they usually are with the verifications behind it, what is owned and owed, and what was not settled. The page shows and prints the same under *Rapporter*.

![The month's report](docs/month.png)

## The year-end

`year_end_checklist` says what is done and what is left, in the order it has to be done: everything of the year is in the books, the VAT is settled, the tax, the result to equity, the months closed, the new year opened. Each entry comes ready to book, with its calculation as the document. The agent does `next`, calls it again, and stops at what only the person can answer: do the balances agree with the bank, is anything missing, what loss is left from earlier tax returns. The person sees the same list under *Perioder* and can do every step there.

The tax is an estimate from the books (20.6 %, with the not deductible accounts added back); the tax return decides. No company tax is computed for a sole trader or a partnership.

### The tax return and the annual report

Both come from one table (`k2.py`): every account to its row in K2 and its field in INK2R, after BAS's own list, in whole kronor that always add up. So the annual report and the tax return never show different figures.

- **Inkomstdeklaration 2** (`income_tax_return`, or *Perioder* on the page): page 1, INK2R and INK2S box by box. What the books cannot know is asked for and kept: the loss left, what fund units were worth on 1 January, saved losses on shares, whether an auditor has been in. The answers also go into the year-end's tax. The page shows the form filled in, in its own order: the person signs in to Skatteverket's service *Inkomstdeklaration 2, 3 och 4*, clicks an amount to copy it, and signs with BankID. An agent that can use a browser where the person is signed in may type it for them, and stops before the signature. The other way is `action=file`: INFO.SRU and BLANKETTER.SRU for Skatteverket's Filöverföring, in the format of SKV 269 with the fields of 2026P4 (try them in Skatteverket's test function first).
- **The annual report** (`annual_report`) for a small aktiebolag after K2 (BFNAR 2016:10, as it reads from 2026), as a PDF to sign. K2 fixes the headings and rows, and nothing may be added to them. The rest is **blocks**: required by the figures (a comment when sales vary more than 30 %, depreciation times, employees), questions (pledges, guarantees, events after the year), and suggestions from the figures and the line of business (dependence on one customer, fixed-price work, permits, property). Each says why it is there. The agent proposes and writes, the person decides; blocks and key figures of one's own go where K2 lets a company say more. A text with [brackets] left in it is not finished, and the PDF says UTKAST until nothing is missing. After the annual general meeting, `certified` makes the copy for Bolagsverket with its fastställelseintyg.

Not here: K3, groups, the cash flow statement, K10, and digital filing with Bolagsverket (iXBRL). The report is printed and signed, or its figures are entered in another service. Have someone who knows accounting read the first one.

## Expenses

What someone paid for the company out of their own pocket (utlägg). The agent records one expense per receipt, often straight from AgentScan, and gathers them per person and month; the person approves.

```text
Person:  Here are Anna's receipts from October. Do her expense report.
Agent:   manage_expenses(action="create", person="Anna Ek", spent_on="2026-10-14", merchant="SJ",
              purpose="Tåg till Göteborg, möte Nordbygg", account_code="5810", total_cents=84800,
              vat_cents=4800, vat_rate=6, document={"ref": "scan:101"})              … one per receipt
         manage_expenses(action="create", person="Anna Ek", kind="mileage", distance_km=146,
              purpose="Bil till kund i Uppsala t/r")                   → 365,00 kr on 7331 (25 kr/mil)
         generate_monthly_expense_report(person="Anna Ek", month="2026-10")
                                                     → report 1, 2 512,00 kr, waiting for you to approve
```

![An expense report waiting for approval](docs/expenses.png)

- **People** who are paid back are a small register (`manage_expense_person`): employees, or the owner. In an enskild firma the owner's expenses are booked as their own money put in (2018), with nothing to pay back.
- **Approving is booking**, in series U: each cost account and the input VAT (2641) against what the company owes the person (2820), with every receipt attached to the verification. An approved report is final, kept so by the database; a report not yet approved can be sent back with a reason, and its expenses are unreported again to correct. While it waits, a receipt, the invoice number, the purpose and the attendees can still be added. A receipt found after it is booked is added too (`action=update` with `expense_id` and `document`): it goes on the verification, as that expense's, and until then the month-end and the year-end say it is missing.
- **Paying back** books 2820 against the bank (several reports in one transfer: `report_ids`, one verification), or is marked paid with the salary, which the payroll books.
- **Mileage** in one's own car needs no receipt: kilometres times the book's rate (`manage_expense_rate`; Skatteverket's tax-free 25 kr/mil by default), booked on 7331.
- **Bought from abroad** (hosting from Germany, a cloud service from the US): `reverse_charge=eu_services`, `non_eu_services` or `eu_goods`. The cost stays on its own account (an advertisement on 5910, hosting on 6540), so the profit and loss says what was bought; the base goes to the box of the VAT return through the account it reads (4535, 4531, 4515) against 4599, which together are nothing; and the VAT is booked both ways, 2645 against 2614. Without a cost account, the purchase itself is booked on 4535. VAT the supplier charged anyway is given as `foreign_vat_cents` and becomes a cost (6991), never a deduction.
- **A list in a file goes in as a file.** An agent that retypes a long spreadsheet misreads rows, leaves some out and makes others up, while the sum still looks right. So `manage_expenses action=import` takes the Excel or CSV file itself (`create_upload_link purpose=expenses`, or *Läs in lista…* on the page). `dry_run` says what it read: the columns, the rows, the sum against the file's own, the months, every row that cannot go in. Then the whole list goes in, or nothing. An amount in another currency is never taken for kronor. Reading the file again adds only what is new, and names the expenses in the book that the file does not have.
- **Two receipts with a number each are two purchases**, also when day, merchant and amount are the same. Without a number to tell them apart, the second is refused as a duplicate.
- **Who approves** is the person's choice: see [Who approves, and how](#who-approves-and-how).
- AgentBook warns about a receipt missing and about representation without attendees, and `check_books` names reports waiting, money owed, expenses unreported after 45 days and receipts missing.

## Language and country

The page is in Swedish or English: what the book has chosen under *Inställningar* (`language`), else `PAGE_LANG`, else the browser's language, else English. The language changes only the page.

What the book follows is another matter, and it is Sweden: the BAS chart, the VAT return, SIE, K2, INK2 and the filing dates. *Inställningar* shows it as the accounting pack (`se-bas2026`). There is one pack so far; another country would be one of its own, with its chart, returns and dates.

The chart is BAS 2026 since 0.27. A book made with BAS 2024 is updated when it opens, and the history says how many accounts came, went and changed name. Nothing booked moves:

- An account BAS has dropped stays if the book uses it, and goes otherwise.
- Some numbers mean something else now (4010 was material and is goods for resale, 1240 was vehicles and is free). If the book uses one, it keeps its old name and its old row in the annual report and the tax return, and the templates and the word search go on pointing at it.
- An SIE file from a program still on BAS 2024 is read the same way: the accounts it books on keep the meaning they have in the file.

## Run it

```bash
cp env.example .env   # set MCP_KEYS, OPERATOR_TOKEN, LINK_SECRET, PUBLIC_URL (and SMTP_URL, SMTP_FROM to send invoices)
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

Open `https://<domain>/` and paste `OPERATOR_TOKEN`: with one book it opens, with several it lists each book with the **link for its owner**. `curl -H "Authorization: Bearer $OPERATOR_TOKEN" https://<domain>/health/books` gives the same list as JSON. The owner opens their link, or pastes it or its code on the same front page; it sets a session cookie for 30 days and takes the code out of the address bar.

**Switching company.** The browser remembers every book it has opened (in a signed cookie, 30 days); with `OPERATOR_TOKEN` it may open every book. With more than one, the company name at the top of the left panel is a menu to switch between them without a new link. Signing out forgets them all. A browser with only one company's link never sees the others.

**Connecting another agent is the person's to do**, on the page under *Agenter*: it shows the MCP address, makes a key for a named agent (shown once, kept only as its SHA-256, `ab_<book>_…`), gives the lines to paste into Hermes, Claude Code or any MCP client's JSON, lists every agent with access and when it last called, and revokes a key. A key made there reaches that book only, and only books the service already keeps. Keys in `MCP_KEYS` stay the operator's and are listed there but changed under Environment.

![Connecting an agent on the book page](docs/agents.png)

**What stays the person's.** By default only the person, on the page, changes what an agent may do without them (`agent_posting`, `approvals`, `invoice_sending`, `expense_approval`, `plan_approval`), sets the mileage rates, reopens a closed month and makes agent keys. An operator who wants it otherwise opens these to agents by name with `AGENT_UNLOCK`, a comma list of `agent_posting`, `approvals`, `invoice_sending`, `expense_approval`, `plan_approval`, `mileage_rates`, `reopen_month` and `agent_keys`, or `all` (or `true`). That list is for every book; `book:locks` is for one book, and several are separated by `;` or spaces. A book named on its own gets exactly its list, not the shared one: `AGENT_UNLOCK=all; liteit:none` opens everything except in `liteit`, and `main:all` opens everything only in `main`. With `reopen_month` opened an agent reopens a month without asking, and `agent_keys` adds `manage_agent_keys`. `agent_context` tells the agent what is opened, and the Agenter page tells the person.

**Creative mode.** For a small business putting a year together after the fact, with receipts and invoices found in the mail later, or for testing: with `CREATIVE_MODE=true` (every book) or `CREATIVE_MODE=main,demo` (only the books named) the agent can take in an SIE file and work freely before the annual accounts. In this mode:
- `manage_journal_entry action=update` changes a posted verification in place (text, date, reference, lines). Moved into another fiscal year, it takes that year's next number.
- `action=delete` removes a posted verification, by an agent or on the page.
- An agent may reopen a closed month.
- **The agent does everything itself.** It approves expense reports and plans, posts drafts, issues invoices and sends them by email without a question first, whatever *Godkännanden* and `agent_posting` say. Those choices are kept, and apply again when the mode is off.
- `empty_book` clears the whole book to begin again, invoices and expenses too: a dry run says what goes, and it cannot be undone. The company, settings, chart, templates, agents' keys and history stay. The page has it under *Inställningar*.
- `approve_expense_report decision=reject` also takes back a booked or paid report: its verifications go, and its expenses are unreported again.
- `import_sie_file replace=true` empties the book's verifications, opening balances and closed months, and imports again from scratch.

Every change is in the history, with what it was before. What would leave something pointing at nothing is still refused: an invoice's booking (credit it instead), an expense report's on its own (take back the report), or a verification with a reversal. `import_sie_file replace=true` refuses a book with issued invoices or booked expense reports: empty it first.

The page shows a warning at the bottom of the left panel, `agent_context` says `creative_mode`, and `check_books` names it. Turn it off before the books are final: until then it is not a book under Bokföringslagen. `ALLOW_DELETE_POSTED`, its first name, still turns it on.

One service holds several books: a key names its book (`name:key:book`) and reaches nothing else. Each book is `/data/books/<book>/book.sqlite`; back up `/data`.

### Moving in from another system

Export SIE 4 from Fortnox, Visma or Bokio. On the page, *Inställningar → Importera SIE-fil* shows what would happen and imports on a second click. An agent sends the bytes as base64 to `import_sie_file` (`dry_run` first), or the raw file:

```bash
curl -sS --data-binary @export.se -H "Authorization: Bearer <key>" "https://<domain>/import/sie?dry_run=true"
```

The first file's `#IB 0` becomes the opening balances; a later file's `#IB` is compared with the derived balances instead. An **earlier** year can be added afterwards, one at a time with the latest first: if it closes with exactly what the book opens with, the book's start moves back and that year's months are closed; if not, nothing is imported and the accounts that differ are named. The page *Ingående balans* shows where every year's comes from and whether it agrees with its file. Verifications keep their series and numbers, and a second import of the same file imports nothing twice.

## Tests

```bash
python3 -m unittest discover -s tests
```

## Security

- Agents send a key of 32+ characters; people hold a link with a 40-character code derived from `OPERATOR_TOKEN`. Changing the token ends every session and makes new links.
- Wrong keys, codes and tokens are logged with their address and answered 429 after 20 in ten minutes.
- The page's calls need the session cookie and a header a form on another site cannot set. The page is served with a strict Content-Security-Policy and builds everything with `textContent`: nothing from the books is put on the page as HTML.
- The log names tools and dates, never descriptions, amounts' texts or documents.
- Download links are signed and last an hour. An issued invoice's PDF has a permanent signed link (`/i/…`) for the customer; drafts have none.
- The SMTP password stays in the environment: no tool, page or log returns it.

In 0.2 the VAT box map was corrected: export of goods (3105) moved from box 35 to 36, export of services (3305, 3306) from 41 to 40, and construction reverse charge (3231) is box 41. Books made with 0.1 are moved when they open (the history says so). FlowWink's map had the same mistake.

Verify the VAT box map and the deadlines with an accountant before filing: AgentBook prepares, it does not file.
