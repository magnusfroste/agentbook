"""The annual report (årsredovisning) of a small aktiebolag after K2: BFNAR 2016:10, as it reads from 2026.

K2 fixes the frame: the order of the parts, the headings, and every row of the income statement and the balance sheet, where
nothing may be added. That is built from the books. What a company says about itself is blocks: the ones K2 asks for given
these figures (required, ask), and the ones that fit the line of business (suggested, optional), put where K2 lets a company
say more: under Verksamheten, among the key figures and in the notes. An agent proposes and writes, the person decides.
"""
import re
from datetime import date

import k2
import pdf
import reports
from ledger import Refused, cents, day, kr

LEFT, RIGHT, TOP, FOOT = 56, 539, 92, 770
INK, GREY, RULE = "#1c1c1a", "#6b6b66", "#c9c9c2"

IS_FORM = (  # (heading, leaves, sum row)
    ("Rörelseintäkter, lagerförändringar m.m.", ("net_sales", "stock_change", "own_work", "other_income"), "Summa rörelseintäkter, lagerförändringar m.m."),
    ("Rörelsekostnader", ("materials", "goods_cost", "external", "personnel", "depreciation", "current_writedowns", "other_costs"), "Summa rörelsekostnader"),
    ("Finansiella poster", ("group_result", "associate_result", "interest_result", "securities_result", "interest_income", "financial_writedowns", "interest_costs"),
     "Summa finansiella poster"),
    ("Bokslutsdispositioner", ("group_received", "group_given", "reserve_change", "excess_change", "other_appropriations"), "Summa bokslutsdispositioner"),
    ("Skatter", ("tax", "other_tax"), None),
)
FIXED = (
    ("Immateriella anläggningstillgångar", ("concessions", "leaseholds", "goodwill", "other_intangible", "intangible_advances"), "Summa immateriella anläggningstillgångar"),
    ("Materiella anläggningstillgångar", ("buildings", "machines", "equipment", "leasehold_improvements", "other_tangible", "tangible_advances"),
     "Summa materiella anläggningstillgångar"),
    ("Finansiella anläggningstillgångar", ("group_shares", "group_long", "associate_shares", "associate_long", "interest_shares", "interest_long", "securities_long",
                                           "owner_loans", "other_long"), "Summa finansiella anläggningstillgångar"),
)
CURRENT = (
    ("Varulager m.m.", ("raw_materials", "in_production", "finished", "goods", "other_stock", "work_for_others", "supplier_advances"), "Summa varulager m.m."),
    ("Kortfristiga fordringar", ("receivables", "group_short", "associate_short", "interest_short", "other_receivables", "accrued_sales", "prepaid"),
     "Summa kortfristiga fordringar"),
    ("Kortfristiga placeringar", ("group_shares_short", "securities_short"), "Summa kortfristiga placeringar"),
    ("Kassa och bank", ("cash",), "Summa kassa och bank"),
)
BOUND = ("share_capital", "unregistered_capital", "revaluation", "reserve", "bound_premium")
FREE = ("free_premium", "retained", "result")
DEBTS = (
    ("Obeskattade reserver", ("tax_reserves", "excess_depreciation", "other_reserves"), "Summa obeskattade reserver"),
    ("Avsättningar", ("pensions_law", "pensions", "provisions"), "Summa avsättningar"),
    ("Långfristiga skulder", ("bonds", "overdraft_long", "bank_long", "group_debt_long", "associate_debt_long", "interest_debt_long", "other_debt_long"),
     "Summa långfristiga skulder"),
    ("Kortfristiga skulder", ("overdraft", "bank_short", "customer_advances", "work_for_others_debt", "invoiced_ahead", "payables", "bills", "group_debt", "associate_debt",
                              "interest_debt", "tax_debt", "other_debt", "accrued"), "Summa kortfristiga skulder"),
)
LONG_DEBT = DEBTS[2][1]
STOCK = CURRENT[0][1]

# --- the blocks: key -> (part, title, starting text). A text with [brackets] is not finished until they are filled in.
PARTS = ("business", "events", "figures", "disposition", "principles", "income_notes", "balance_notes", "other_notes")
BLOCKS = {
    "business": ("business", "Allmänt om verksamheten", ""),
    "one_customer": ("business", "Beroende av en kund", "Bolaget har i huvudsak en kund, som står för [andel] procent av nettoomsättningen."),
    "one_supplier": ("business", "Beroende av en leverantör", "Bolaget är beroende av en leverantör, [namn], för [vad]."),
    "leases": ("business", "Hyrda lokaler och leasade tillgångar", "Bolaget är i hög grad beroende av hyrda lokaler och leasade tillgångar. Avtalet för [lokal] löper till och med [datum]."),
    "grants": ("business", "Offentliga bidrag", "Bolagets verksamhet är beroende av offentliga bidrag, under året från [bidragsgivare]."),
    "permits": ("business", "Tillstånd", "Verksamheten kräver tillstånd: [vilka, och till när de gäller]."),
    "outside": ("business", "Påverkan utifrån", "Bolaget har under året påverkats av [marknad, räntor, valutakurser, råvarupriser] genom [hur]."),
    "name_change": ("business", "Tidigare företagsnamn", "Bolaget har bytt företagsnamn från [tidigare namn]."),
    "properties": ("business", "Fastigheter", "Bolaget äger [antal] fastigheter i [ort] med en uthyrningsbar yta på [antal] kvadratmeter."),
    "events": ("events", "Väsentliga händelser under räkenskapsåret", ""),
    "securities_sold": ("events", "Försäljning av värdepapper", "Bolaget har under året sålt värdepapper, vilket gav ett resultat på {securities_result} kr."),
    "capital_short": ("events", "Kontrollbalansräkning", "Bolagets eget kapital understiger hälften av aktiekapitalet. Styrelsen har [upprättat kontrollbalansräkning den datum / "
                      "ska upprätta kontrollbalansräkning]."),
    "going_concern": ("events", "Fortsatt drift", "Bolaget förutsätts inte fortsätta sin verksamhet: [skäl]."),
    "turnover": ("figures", "Kommentar till nettoomsättningen", "Nettoomsättningen har varierat mer än 30 procent mellan åren, vilket beror på [orsak]."),
    "sustainability": ("figures", "Hållbarhet", ""),
    "dividend": ("disposition", "Styrelsens yttrande om utdelningen", "Styrelsen bedömer att den föreslagna utdelningen är försvarlig med hänsyn till de krav som verksamhetens art, "
                 "omfattning och risker ställer på storleken av det egna kapitalet samt bolagets konsolideringsbehov, likviditet och ställning i övrigt."),
    "fixed_price": ("principles", "Tjänste- och entreprenaduppdrag", "Uppdrag till fast pris redovisas enligt [huvudregeln / alternativregeln]."),
    "own_production": ("principles", "Egentillverkade varor", "Indirekta tillverkningskostnader ingår i anskaffningsvärdet för egentillverkade varor."),
    "corrected": ("principles", "Rättelse av fel", "Företaget har rättat fel genom att redovisa effekterna av rättelsen i resultaträkningen för innevarande år."),
    "not_comparable": ("principles", "Bristande jämförbarhet", "[Vad som har ändrats, varför, och hur det påverkar jämförelsen med föregående år.] Jämförelsetalen har inte räknats om."),
    "depreciation": ("principles", "Avskrivningar", "Anläggningstillgångar skrivs av linjärt över nyttjandeperioden: [inventarier 5 år]."),
    "employees": ("income_notes", "Medelantalet anställda", ""),
    "exceptional": ("income_notes", "Exceptionella intäkter och kostnader", "[Art och belopp, till exempel: Resultat vid försäljning av värdepapper {securities_result} kr.]"),
    "loans": ("balance_notes", "Lån till ledande befattningshavare", "[Belopp, ränta, huvudsakliga villkor, återbetalt under året och vilken anknytning personen har till bolaget.]"),
    "long_debts": ("balance_notes", "Långfristiga skulder", "Skulder som ska betalas senare än fem år efter balansdagen: [belopp] kr."),
    "pledges": ("other_notes", "Ställda säkerheter", "[Företagsinteckningar belopp / belånade tillgångar, redovisat värde] kr."),
    "contingent": ("other_notes", "Eventualförpliktelser", "[Summan av borgensåtaganden, garantier och liknande] kr."),
    "after_year": ("other_notes", "Väsentliga händelser efter räkenskapsårets slut", "[Vad som har hänt och den ekonomiska effekten, eller att den inte kan uppskattas.]"),
}
LINK = {}  # "report" and "certified": how a link to the PDF is made; the server fills it in
FIGURES = {  # key figures beside the three K2 asks for; percent unless said
    "operating_margin": ("Rörelsemarginal (%)", "rörelseresultat i procent av nettoomsättningen"),
    "gross_margin": ("Bruttomarginal (%)", "nettoomsättning minus varor och material, i procent av nettoomsättningen"),
    "equity_return": ("Avkastning på eget kapital (%)", "resultat efter finansiella poster i procent av justerat eget kapital"),
    "quick_ratio": ("Kassalikviditet (%)", "omsättningstillgångar utom varulager i procent av kortfristiga skulder"),
    "staff_share": ("Personalkostnader (%)", "personalkostnader i procent av nettoomsättningen"),
    "total_assets": ("Balansomslutning (kr)", "summa tillgångar"),
}
INDUSTRIES = {  # what usually matters to a reader in the line of business: blocks, key figures the book computes, figures only the company has
    "konsult": ("Konsultverksamhet", ("one_customer", "fixed_price", "employees"), ("operating_margin", "staff_share"), ("Beläggningsgrad (%)", "Omsättning per anställd (tkr)")),
    "it": ("IT och programvara", ("one_customer", "fixed_price", "one_supplier", "employees"), ("operating_margin", "staff_share"),
           ("Återkommande intäkter (%)", "Antal kunder")),
    "handel": ("Handel", ("one_supplier", "outside", "leases"), ("gross_margin", "quick_ratio"), ("Lageromsättningshastighet (ggr)", "Antal butiker")),
    "e-handel": ("E-handel", ("one_supplier", "outside"), ("gross_margin", "operating_margin"), ("Antal order", "Returgrad (%)")),
    "restaurang": ("Restaurang och hotell", ("permits", "leases", "employees"), ("gross_margin", "staff_share"), ("Beläggning (%)", "Antal gäster")),
    "bygg": ("Bygg och entreprenad", ("fixed_price", "one_customer", "outside", "contingent", "employees"), ("operating_margin", "quick_ratio"), ("Orderstock (tkr)",)),
    "tillverkning": ("Tillverkning", ("own_production", "outside", "one_customer", "depreciation"), ("gross_margin", "operating_margin"), ("Orderingång (tkr)",)),
    "fastighet": ("Fastigheter", ("properties", "long_debts", "pledges", "outside", "depreciation"), ("operating_margin", "equity_return"),
                  ("Uthyrningsgrad (%)", "Belåningsgrad (%)")),
    "transport": ("Transport", ("permits", "leases", "outside", "depreciation"), ("operating_margin",), ("Antal fordon", "Körda mil")),
    "vård": ("Vård och omsorg", ("permits", "one_customer", "employees"), ("operating_margin", "staff_share"), ("Antal besök",)),
    "utbildning": ("Utbildning", ("grants", "one_customer", "employees"), ("operating_margin", "staff_share"), ("Antal deltagare",)),
    "holding": ("Förvaltning av värdepapper", ("securities_sold", "outside"), ("equity_return", "total_assets"), ("Marknadsvärde värdepapper (tkr)",)),
    "annat": ("Annat", (), ("operating_margin",), ()),
}
LIMITS = {"text": 4000, "title": 120}
PRINCIPLES = "Årsredovisningen är upprättad i enlighet med årsredovisningslagen och Bokföringsnämndens allmänna råd (BFNAR 2016:10) om årsredovisning i mindre företag."


def num(n):
    return ("-" if n < 0 else "") + f"{abs(n):,}".replace(",", " ")


def pct(n):
    return None if n is None else f"{n:.1f}".replace(".", ",").replace("-0,0", "0,0")


# --- the facts --------------------------------------------------------------------------------------------------

def _kept(book, fy):
    """Whether the book holds the year itself, not only its opening balances."""
    frm, to = book.fy_range(fy)
    return bool(book.q1("SELECT 1 FROM entries e JOIN lines l ON l.entry_id=e.id WHERE e.status='posted' AND e.entry_date BETWEEN ? AND ? "
                        "AND substr(l.account_code, 1, 1) BETWEEN '3' AND '8' LIMIT 1", (frm, to)))


def _figures(rows):
    """The key figures of a year from its rows, in kronor and percent."""
    i, a, d = rows["income"], rows["assets"], rows["debts"]
    ops = sum(i.get(k, 0) for part in IS_FORM[:2] for k in part[1])
    after = ops + sum(i.get(k, 0) for k in IS_FORM[2][1])
    own = sum(d.get(k, 0) for k in BOUND + FREE) + sum(d.get(k, 0) for k in DEBTS[0][1]) * 0.794
    sales, short = i.get("net_sales", 0), sum(d.get(k, 0) for k in DEBTS[3][1])
    liquid = sum(a.get(k, 0) for part in CURRENT[1:] for k in part[1])
    share = lambda n, of: n * 100 / of if of else None
    return {"net_sales": sales, "result": after, "solidity": share(own, rows["total"]), "operating_margin": share(ops, sales), "total_assets": rows["total"],
            "gross_margin": share(sales + i.get("materials", 0) + i.get("goods_cost", 0), sales), "equity_return": share(after, own) if own > 0 else None,
            "quick_ratio": share(liquid, short), "staff_share": share(-i.get("personnel", 0), sales)}


def facts(book, fy):
    d = book.year_report(fy, "annual")
    goods = book.year_report(fy, "ink2").get("goods")
    cur = k2.year(book, fy, goods)
    opened, _ = book.opening(fy)
    if _kept(book, fy - 1):
        prev, known = k2.year(book, fy - 1, goods), True
    else:  # the year before was kept elsewhere: its balance sheet is what this year opened with, its result what is on 2099
        prev, known = k2.opening(book, fy), False
        res = k2.whole(-opened.get("2099", 0))
        if res:
            prev["debts"]["retained"] = prev["debts"].get("retained", 0) - res
            prev["debts"]["result"] = res
        prev["result"] = res
        told = {k: k2.whole(v) for k, v in (d.get("previous") or {}).items()}
        if told:
            prev["income"] = told
            known = sum(told.values()) == res
    return d, cur, prev, known, bool(opened)


# --- which blocks, and why ----------------------------------------------------------------------------------------

def _customers(book, frm, to):
    """The largest customer's share of what was invoiced in the year, in percent, when the book makes the invoices."""
    r = [x[0] for x in book.q("SELECT SUM(net_cents) FROM (SELECT i.customer_id c, SUM(l.credit_cents - l.debit_cents) net_cents FROM invoices i JOIN lines l ON l.entry_id=i.entry_id "
                              "WHERE i.status='issued' AND i.invoice_date BETWEEN ? AND ? AND substr(l.account_code, 1, 1)='3' GROUP BY i.id) GROUP BY c ORDER BY 1 DESC", (frm, to))]
    return round(max(r) * 100 / sum(r)) if len(r) and sum(r) > 0 else None


def needs(book, fy, d, cur, prev, known, years):
    """{block: (status, why)} from the figures and the line of business. required: K2 asks for it here. ask: K2 asks for it
    if it is so, and only the person knows. suggested: the figures or the line of business speak for it."""
    frm, to = book.fy_range(fy)
    i, a, debts = cur["income"], cur["assets"], cur["debts"]
    out = {"business": ("required", "Säte och vad bolaget faktiskt gör ska alltid stå med (K2 punkt 5.2 och 5.3).")}
    out["events"] = ("ask", "Beslutade viktiga förändringar, stora avtal, investeringar eller yttre händelser under året (punkt 5.4).")
    out["after_year"] = ("ask", "Har något väsentligt hänt efter årets slut (punkt 18.20)?")
    out["pledges"] = ("ask", "Har bolaget ställt säkerheter, till exempel företagsinteckning (punkt 18.13)?")
    out["contingent"] = ("ask", "Har bolaget gått i borgen eller lämnat garantier (punkt 18.16)?")
    own = sum(debts.get(k, 0) for k in BOUND + FREE)
    capital = debts.get("share_capital", 0)
    if capital and own + sum(debts.get(k, 0) for k in DEBTS[0][1]) * 0.794 < capital / 2:
        out["capital_short"] = ("required", f"Eget kapital {num(own)} kr är mindre än hälften av aktiekapitalet (punkt 5.7).")
    sales = [y["net_sales"] for y in years if y and y.get("net_sales") is not None]
    if any(max(x, y) > 0 and abs(x - y) > 0.3 * abs(y) for x, y in zip(sales, sales[1:])):
        out["turnover"] = ("required", "Nettoomsättningen varierar mer än 30 procent mellan åren (punkt 5.5).")
    if d.get("dividend_cents"):
        out["dividend"] = ("required", "Vid utdelning ska styrelsen motivera att den är försvarlig (18 kap. 4 § aktiebolagslagen).")
    written = [k for k in FIXED[0][1] + FIXED[1][1] if a.get(k) or prev["assets"].get(k)]
    if written or i.get("depreciation"):
        out["depreciation"] = ("required", "Nyttjandeperioden ska anges för varje post som skrivs av (punkt 18.4).")
    if i.get("personnel"):
        out["employees"] = ("required", "Bolaget har personalkostnader: medelantalet anställda ska anges (punkt 18.9).")
    if any(debts.get(k) for k in LONG_DEBT):
        out["long_debts"] = ("ask", "Ska någon del av de långfristiga skulderna betalas senare än fem år efter balansdagen (5 kap. 13 § ÅRL)?")
    if a.get("owner_loans") or prev["assets"].get("owner_loans"):
        out["loans"] = ("required", "Lån till styrelseledamot eller vd ska beskrivas (5 kap. 18 § ÅRL).")
    after = _figures(cur)["result"]
    sec = i.get("securities_result", 0)
    if sec and abs(sec) > 0.3 * max(1, abs(after)):
        out["securities_sold"] = ("suggested", f"Värdepapper gav {num(sec)} kr av resultatet efter finansiella poster, {num(after)} kr.")
        out["exceptional"] = ("suggested", "Försäljningen är stor mot årets resultat: är den exceptionell ska art och belopp anges i not (5 kap. 19 § ÅRL).")
    if a.get("work_for_others") or debts.get("work_for_others_debt") or a.get("accrued_sales") or debts.get("invoiced_ahead"):
        out["fixed_price"] = ("required", "Uppdrag till fast pris: huvudregeln eller alternativregeln ska anges (punkt 18.5).")
    big = _customers(book, frm, to)
    if big and big >= 50:
        out["one_customer"] = ("suggested", f"Den största kunden är {big} procent av det som är fakturerat i boken. En enda kund ska nämnas (punkt 5.3).")
    ind = INDUSTRIES.get(d.get("industry") or "")
    for key in ind[1] if ind else ():
        out.setdefault(key, ("suggested", f"Brukar vara viktigt för den som läser i branschen {ind[0].lower()}."))
    return {k: out.get(k, ("optional", "")) for k in BLOCKS}


def _fill(text, cur):
    return text.replace("{securities_result}", num(cur["income"].get("securities_result", 0)))


def blocks(book, fy, d, cur, prev, known, years):
    """Every block with its state: used or not, the text, and whether something is missing in it."""
    got, out = d.get("blocks") or {}, []
    for key, (status, why) in needs(book, fy, d, cur, prev, known, years).items():
        part, title, start = BLOCKS[key]
        b = got.get(key) or {}
        answered = "use" in b
        use = b["use"] if answered else status == "required"
        text = (b.get("text") or "").strip()
        start = _fill(start, cur)
        shown = text or (start if key == "dividend" or "[" not in start and start else "")
        lack = use and (not shown or "[" in shown)
        if key == "employees" and d.get("employees") is not None:
            shown, lack = shown if text else "", False
        if key == "depreciation" and use and not text:
            lack = True
        out.append({"key": key, "part": part, "title": title, "status": status, **({"why": why} if why else {}), "use": use, "text": shown if use else text,
                    **({"starting_text": start} if start and not text else {}), "missing": bool(lack or (status == "ask" and not answered)),
                    **({"unanswered": True} if status == "ask" and not answered else {})})
    for n, c in enumerate(d.get("custom") or [], 1):
        out.append({"key": f"custom_{n}", "part": c["part"], "title": c["title"], "status": "own", "use": True, "text": c["text"], "missing": "[" in c["text"]})
    return out


# --- what is kept --------------------------------------------------------------------------------------------------

def _t(v, n, what):
    v = str(v or "").replace("\r", "").strip()
    if len(v) > n:
        raise Refused("TOO_LONG", f"{what} is at most {n} characters.")
    return v


def save(book, by, fy, a):
    k2.need_company(book, "AB")
    fy = int(fy)
    d, changed = book.year_report(fy, "annual"), []

    def put(k, v):
        if v in (None, "", {}, []):
            d.pop(k, None)
        else:
            d[k] = v
        changed.append(k)

    if "industry" in a:
        if a["industry"] and a["industry"] not in INDUSTRIES:
            raise Refused("BAD_INDUSTRY", f"industry is one of {', '.join(INDUSTRIES)}.")
        put("industry", a["industry"])
    for k in ("sign_date", "agm_date"):
        if k in a:
            put(k, day(a[k], k) if a[k] else None)
    if "place" in a:
        put("place", _t(a["place"], 60, "place"))
    if "signers" in a:
        s = [{"name": _t(x.get("name"), 80, "name"), "role": _t(x.get("role"), 60, "role") or "Styrelseledamot"} for x in a["signers"] or [] if isinstance(x, dict)]
        if any(not x["name"] for x in s):
            raise Refused("MISSING", "Each signer has a name: signers=[{name, role}]. All of the board sign, and the VD.")
        put("signers", s)
    if "employees" in a:
        try:
            n = None if a["employees"] is None else round(float(a["employees"]), 1)
        except (TypeError, ValueError):
            raise Refused("BAD_NUMBER", "employees is the average number during the year, like 2 or 0.5.") from None
        if n is not None and n < 0:
            raise Refused("BAD_NUMBER", "employees is not negative.")
        d.pop("employees", None)
        if n is not None:
            d["employees"] = n
        changed.append("employees")
    if "dividend_cents" in a:
        put("dividend_cents", None if a["dividend_cents"] is None else cents(a["dividend_cents"], "dividend_cents"))
        if d.get("dividend_cents", 0) < 0 or d.get("dividend_cents", 0) % 100:
            raise Refused("BAD_AMOUNT", "dividend_cents is a positive amount in whole kronor.")
    if "previous" in a:
        p = a["previous"] or {}
        rows = {x[0] for x in k2.INCOME}
        if not isinstance(p, dict) or set(p) - rows:
            raise Refused("BAD_ROW", f"previous is the year before's income statement, {{row: öre, costs negative}}. The rows are {', '.join(sorted(rows))}.")
        put("previous", {k: cents(v, k) for k, v in p.items()})
    if "years" in a:
        y = dict(d.get("years") or {})
        for key, v in (a["years"] or {}).items():
            if not re.fullmatch(r"\d{4}", str(key)) or int(key) >= fy:
                raise Refused("BAD_YEAR", "years is {'2024': {net_sales_cents, result_cents, solidity_percent, total_assets_cents}}, for years before this one.")
            if v is None:
                y.pop(str(key), None)
            elif v.get("none"):
                y[str(key)] = {"none": True}
            else:
                y[str(key)] = {**{k: cents(v[k], k) for k in ("net_sales_cents", "result_cents", "total_assets_cents") if v.get(k) is not None},
                               **({"solidity_percent": float(v["solidity_percent"])} if v.get("solidity_percent") is not None else {})}
        put("years", y)
    if "figures" in a:
        f = list(dict.fromkeys(a["figures"] or []))
        if set(f) - set(FIGURES):
            raise Refused("BAD_FIGURE", f"figures are key figures the book computes: {', '.join(FIGURES)}. Others go in own_figures.")
        put("figures", f)
    if "own_figures" in a:
        rows = []
        for x in a["own_figures"] or []:
            label, vals = _t(x.get("label"), 60, "label"), x.get("values") or {}
            if not label or not isinstance(vals, dict) or any(not re.fullmatch(r"\d{4}", str(k)) for k in vals):
                raise Refused("BAD_FIGURE", "own_figures is [{label: 'Beläggningsgrad (%)', values: {'2026': 82, '2025': 79}}].")
            rows.append({"label": label, "values": {str(k): _t(v, 14, "value") for k, v in vals.items() if v is not None}})
        put("own_figures", rows)
    if "custom" in a:
        rows = []
        for x in a["custom"] or []:
            part = x.get("part") or "other_notes"
            if part not in ("business", "events", "other_notes"):
                raise Refused("BAD_PART", "A block of your own goes in business, events or other_notes: K2 allows no new headings or rows elsewhere.")
            rows.append({"part": part, "title": _t(x.get("title"), LIMITS["title"], "title"), "text": _t(x.get("text"), LIMITS["text"], "text")})
            if not rows[-1]["title"] or not rows[-1]["text"]:
                raise Refused("MISSING", "Each block of your own has a title and a text.")
        put("custom", rows)
    if "blocks" in a:
        b = {k: dict(v) for k, v in (d.get("blocks") or {}).items()}
        for key, v in (a["blocks"] or {}).items():
            if key not in BLOCKS:
                raise Refused("NO_SUCH_BLOCK", f"No block {key!r}. The blocks are {', '.join(BLOCKS)}; one of your own goes in custom.")
            if v is None:
                b.pop(key, None)
                continue
            v = {"text": v} if isinstance(v, str) else {"use": v} if isinstance(v, bool) else v
            if not isinstance(v, dict):
                raise Refused("BAD_BLOCK", "A block is a text, or {use: true or false, text}.")
            row = b.setdefault(key, {})
            if "text" in v:
                row["text"] = _t(v["text"], LIMITS["text"], key)
                row["use"] = True
            if "use" in v:
                row["use"] = bool(v["use"])
        put("blocks", b)
    if not changed:
        raise Refused("MISSING", "Give what is to be kept: industry, blocks, figures, own_figures, custom, years, previous, employees, dividend_cents, signers, place, sign_date, agm_date.")
    if d.get("dividend_cents"):
        cur = k2.year(book, fy)
        free = sum(cur["debts"].get(k, 0) for k in FREE)
        if d["dividend_cents"] // 100 > free:
            raise Refused("TOO_MUCH", f"The dividend is more than the free equity, {num(free)} kr.")
    book.save_year_report(by, fy, "annual", d, changed)
    return view(book, fy)


# --- the report -------------------------------------------------------------------------------------------------------

def _years(book, fy, d, cur, prev, known):
    """The key figures of the year and the three before: from the book where it holds the year, else as given."""
    out = [_figures(cur)]
    for y in range(fy - 1, fy - 4, -1):
        told = (d.get("years") or {}).get(str(y))
        if y == fy - 1 and known:
            out.append(_figures(prev))
        elif y < fy - 1 and _kept(book, y):
            out.append(_figures(k2.year(book, y)))
        elif told and told.get("none"):
            out.append(None)
        elif told:
            f = {"net_sales": told.get("net_sales_cents"), "result": told.get("result_cents"), "total_assets": told.get("total_assets_cents")}
            f = {k: None if v is None else k2.whole(v) for k, v in f.items()}
            if y == fy - 1 and f["total_assets"] is None and prev["total"]:
                f["total_assets"] = prev["total"]
            f["solidity"] = told.get("solidity_percent")
            if f["solidity"] is None and y == fy - 1 and prev["total"]:
                f["solidity"] = _figures(prev)["solidity"]
            out.append(f)
        else:
            out.append({})
    return out


def _statement(cur, prev, notes, known):
    """The income statement's rows: (style, key, label, note, this year, year before)."""
    c, p, rows, run = cur["income"], prev["income"] if known else {}, [], [0, 0]
    val = lambda k: (c.get(k, 0), p.get(k, 0))
    after = {0: None, 1: "Rörelseresultat", 2: "Resultat efter finansiella poster", 3: "Resultat före skatt", 4: "Årets resultat"}
    for n, (head, keys, total) in enumerate(IS_FORM):
        used = [k for k in keys if any(val(k))]
        part = [sum(val(k)[j] for k in used) for j in (0, 1)]
        run = [run[0] + part[0], run[1] + part[1]]
        if used:
            if n == 0 and used == ["net_sales"]:
                head, total = "Rörelseintäkter", "Summa rörelseintäkter"
            rows.append(("head", None, head, None, None, None))
            for k in used:
                label = k2.LABEL[k]
                rows.append(("row", k, label, notes.get(k), *val(k)))
            if total:
                rows.append(("sum", None, total, None, *part))
        if after[n] and (used or n in (1, 4)):
            rows.append(("total", None, after[n], None, *run))
    return rows


def _balance(cur, prev, notes):
    rows, a, b = [], cur["assets"], prev["assets"]
    d, e = cur["debts"], prev["debts"]

    def part(forms, x, y):
        s = [0, 0]
        for head, keys, total in forms:
            used = [k for k in keys if x.get(k) or y.get(k)]
            if not used:
                continue
            t = [sum(x.get(k, 0) for k in used), sum(y.get(k, 0) for k in used)]
            rows.append(("sub", None, head, None, None, None))
            rows.extend(("row", k, k2.LABEL[k], notes.get(k), x.get(k, 0), y.get(k, 0)) for k in used)
            rows.append(("sum", None, total, None, *t))
            s = [s[0] + t[0], s[1] + t[1]]
        return s

    rows.append(("head", None, "TILLGÅNGAR", None, None, None))
    unpaid = [a.get("unpaid_capital", 0), b.get("unpaid_capital", 0)]
    if any(unpaid):
        rows.append(("row", "unpaid_capital", k2.LABEL["unpaid_capital"], None, *unpaid))
    for title, forms, total in (("Anläggningstillgångar", FIXED, "Summa anläggningstillgångar"), ("Omsättningstillgångar", CURRENT, "Summa omsättningstillgångar")):
        at = len(rows)
        rows.append(("head", None, title, None, None, None))
        s = part(forms, a, b)
        if len(rows) == at + 1:
            rows.pop()
        else:
            rows.append(("total", None, total, None, *s))
    rows.append(("total", None, "SUMMA TILLGÅNGAR", None, cur["total"], prev["total"]))
    rows.append(("head", None, "EGET KAPITAL OCH SKULDER", None, None, None))
    rows.append(("head", None, "Eget kapital", None, None, None))
    s1 = part((("Bundet eget kapital", BOUND, "Summa bundet eget kapital"), ("Fritt eget kapital", FREE, "Summa fritt eget kapital")), d, e)
    rows.append(("total", None, "Summa eget kapital", None, *s1))
    part(DEBTS, d, e)
    rows.append(("total", None, "SUMMA EGET KAPITAL OCH SKULDER", None, sum(d.values()), sum(e.values())))
    return rows


def _equity(cur, prev, opened):
    """How equity changed: columns and rows, each a list of kronor."""
    d, e = cur["debts"], prev["debts"]
    cols = [k for k in BOUND + FREE if d.get(k) or e.get(k) or k in ("share_capital", "retained", "result")]
    start = [e.get(k, 0) for k in cols]
    end = [d.get(k, 0) for k in cols]
    rows, now = [("Belopp vid årets ingång", start)], list(start)

    def add(label, change):
        if any(change.values()):
            rows.append((label, [change.get(k, 0) for k in cols]))
            for n, k in enumerate(cols):
                now[n] += change.get(k, 0)

    last = e.get("result", 0)
    add("Balanseras i ny räkning", {"result": -last, "retained": last})
    add("Årets resultat", {"result": d.get("result", 0)})
    rest = {k: end[n] - now[n] for n, k in enumerate(cols)}
    if set(k for k, v in rest.items() if v) == {"retained"} and rest["retained"] < -1:
        add("Utdelning", rest)
    elif all(abs(v) <= 1 for v in rest.values()):
        add("Avrundning", rest)
    else:
        add("Övriga förändringar", rest)
    if len(rows) > 3 and rows[-1][0] != "Årets resultat":  # the year's own result comes last
        rows.append(rows.pop(next(n for n, r in enumerate(rows) if r[0] == "Årets resultat"))) if any(r[0] == "Årets resultat" for r in rows) else None
    rows.append(("Belopp vid årets utgång", end))
    return {"columns": [k2.LABEL[k] for k in cols] + ["Totalt"], "rows": [(label, v + [sum(v)]) for label, v in rows]}


def _fixed_notes(book, fy, cur, prev):
    """For each row of fixed assets: what was bought, sold and written off in the year (5 kap. 8 § ÅRL)."""
    frm, to = book.fy_range(fy)
    opened, _ = book.opening(fy)
    kept = book.kept()
    moved = {}  # day by day, so a booking and its correction the same day are neither a purchase nor a sale
    for code, n in book.q("SELECT l.account_code, SUM(l.debit_cents) - SUM(l.credit_cents) FROM lines l JOIN entries e ON e.id=l.entry_id WHERE e.status='posted' "
                          "AND e.entry_date BETWEEN ? AND ? AND l.account_code LIKE '1%' AND e.reversed_by_id IS NULL AND e.reverses_id IS NULL "
                          "GROUP BY l.account_code, e.entry_date", (frm, to)):
        up, down = moved.get(code, (0, 0))
        moved[code] = (up + max(0, n), down + max(0, -n))
    out = {}
    for _, keys, _ in FIXED:
        for key in keys:
            accs = sorted(c for c in set(opened) | set(moved) if k2.leaf(c, kept) == key)
            if not accs or not (cur["assets"].get(key) or prev["assets"].get(key) or any(moved.get(c) for c in accs)):
                continue
            kinds = {"cost": [], "written_off": [], "written_down": []}
            for c in accs:
                kinds["cost" if c in ("1088", "1188", "1288") or c[3] not in "89" else "written_off" if c[3] == "9" else "written_down"].append(c)
            o = {k: sum(opened.get(c, 0) for c in v) for k, v in kinds.items()}
            up = {k: sum(moved.get(c, (0, 0))[0] for c in v) for k, v in kinds.items()}
            down = {k: -sum(moved.get(c, (0, 0))[1] for c in v) for k, v in kinds.items()}
            start = k2.settle(o, prev["assets"].get(key, 0))
            end = k2.settle({k: o[k] + up[k] + down[k] for k in o}, cur["assets"].get(key, 0))
            rows = []
            for k, words in (("cost", ("Ingående anskaffningsvärden", "Inköp", "Försäljningar och utrangeringar", "Utgående anskaffningsvärden")),
                             ("written_off", ("Ingående avskrivningar", "Återförda avskrivningar på försäljningar och utrangeringar", "Årets avskrivningar", "Utgående avskrivningar")),
                             ("written_down", ("Ingående nedskrivningar", "Återförda nedskrivningar", "Årets nedskrivningar", "Utgående nedskrivningar"))):
                if not kinds[k] or not any((o[k], up[k], down[k])):
                    continue
                change = k2.settle({"up": up[k], "down": down[k]}, end[k] - start[k])
                rows += [("row", words[0], start[k])] + [("row", w, n) for w, n in ((words[1], change["up"]), (words[2], change["down"])) if n] + [("sum", words[3], end[k])]
            rows.append(("total", "Redovisat värde", cur["assets"].get(key, 0)))
            out[key] = {"title": k2.LABEL[key], "rows": rows}
    return out


def build(book, fy):
    """Everything the report says, ready to be shown or set."""
    k2.need_company(book, "AB")
    fy = int(fy)
    d, cur, prev, known, opened = facts(book, fy)
    if not cur["total"] and not cur["income"]:
        raise Refused("EMPTY_YEAR", f"The book has nothing posted in {fy}.")
    frm, to = book.fy_range(fy)
    s, years = book.settings(), _years(book, fy, d, cur, prev, known)
    bl = blocks(book, fy, d, cur, prev, known, years)
    used = {b["key"]: b for b in bl if b["use"]}
    started = not opened and not known  # the company's first year
    missing = [{"what": f"block:{b['key']}", "text": f"{b['title']}: " + ("answer yes or no" if b.get("unanswered") else "write the text" if not b["text"] else "fill in what is in brackets"),
                **({"why": b["why"]} if b.get("why") else {})} for b in bl if b["missing"]]

    def lack(what, text):
        missing.append({"what": what, "text": text})

    if not s["registered_office"].strip():
        lack("registered_office", "The company's registered office, säte (manage_book_settings).")
    if not s["company_name"].strip() or not s["org_number"].strip():
        lack("company", "The company's name and org number (manage_book_settings).")
    if not started:
        if not known:
            lack("previous", "The income statement of the year before is not in the book: give previous={row: öre}; it must sum to last year's result, "
                 f"{num(prev['result'])} kr.")
        for y, f in zip(range(fy - 1, fy - 4, -1), years[1:]):
            if f is not None and (f.get("net_sales") is None or f.get("result") is None or f.get("solidity") is None):
                lack(f"years:{y}", f"{y} in the four-year overview: years={{'{y}': {{net_sales_cents, result_cents, solidity_percent}}}}, or {{none: true}} if the company did not exist.")
    if not d.get("signers"):
        lack("signers", "Who signs: every board member, and the VD (signers=[{name, role}]).")
    if not cur["balanced"]:
        lack("balance", f"The balance sheet is {kr(cur['difference_cents'])} off: correct the opening balances first.")
    if to >= book.today():
        lack("year_ended", f"The year ends {to}: until then this is a draft.")
    else:
        import yearend
        if yearend.checklist(book, fy, confirmed=list(yearend.CONFIRM))["done"] is False:
            lack("year_end", "The year-end is not finished (year_end_checklist): VAT, tax and the result are booked first.")
    if d.get("sign_date") and d["sign_date"] <= to:
        lack("sign_date", "The report is signed after the year has ended.")

    # notes: principles, then those of the statements in their order, then the others
    notes, ref = [], {}

    def note(title, body, *keys):
        notes.append({"number": len(notes) + 1, "title": title, **body})
        for k in keys:
            ref[k] = len(notes)

    note("Redovisningsprinciper", {"paragraphs": [PRINCIPLES], "parts": [(b["title"], b["text"]) for b in bl if b["use"] and b["part"] == "principles" and b["text"]]})
    if "employees" in used:
        n = d.get("employees")
        text = used["employees"]["text"] or (f"Medelantalet anställda under året: {str(n).rstrip('0').rstrip('.').replace('.', ',') or '0'}." if n else
                                             "Bolaget har inte haft några anställda." if n == 0 else "")
        note("Medelantalet anställda", {"paragraphs": [text]}, "personnel")
    if "exceptional" in used:
        note("Exceptionella intäkter och kostnader", {"paragraphs": [used["exceptional"]["text"]]}, "securities_result" if cur["income"].get("securities_result") else "other_income")
    for key, t in _fixed_notes(book, fy, cur, prev).items():
        note(t["title"], {"table": t["rows"]}, key)
    for key, row in (("loans", "owner_loans"), ("long_debts", None)):
        if key in used:
            note(BLOCKS[key][1], {"paragraphs": [used[key]["text"]]}, *([row] if row else [k for k in LONG_DEBT if cur["debts"].get(k)]))
    for b in bl:
        if b["use"] and b["part"] == "other_notes":
            note(b["title"], {"paragraphs": [b["text"]]})

    free = [(k2.LABEL[k], cur["debts"].get(k, 0)) for k in FREE if cur["debts"].get(k) or k != "free_premium"]
    total = sum(n for _, n in free)
    dividend = (d.get("dividend_cents") or 0) // 100
    chosen = d["figures"] if "figures" in d else []
    ys = [str(y) for y in range(fy, fy - 4, -1)]
    keep = [n for n, f in enumerate(years) if f is not None]
    show = lambda f, k: "" if not f or f.get(k) is None else pct(f[k]) if k not in ("net_sales", "result", "total_assets") else num(f[k])
    overview = [("Nettoomsättning (kr)", [show(f, "net_sales") for f in years]), ("Resultat efter finansiella poster (kr)", [show(f, "result") for f in years]),
                ("Soliditet (%)", [show(f, "solidity") for f in years])]
    overview += [(FIGURES[k][0], [show(f, k) for f in years]) for k in chosen] + [(x["label"], [x["values"].get(y, "") for y in ys]) for x in d.get("own_figures") or []]
    defs = ["Soliditet: justerat eget kapital i procent av balansomslutningen."] + [f"{FIGURES[k][0].split(' (')[0]}: {FIGURES[k][1]}." for k in chosen]
    ind = INDUSTRIES.get(d.get("industry") or "")
    return {"fiscal_year": fy, "date_from": frm, "date_to": to, "company": s["company_name"], "org_number": s["org_number"], "seat": s["registered_office"], "given": d,
            "blocks": bl, "missing": missing, "draft": bool(missing), "previous_known": known or not started,
            "overview": {"years": [ys[n] for n in keep], "rows": [(label, [v[n] for n in keep]) for label, v in overview], "definitions": defs},
            "equity": _equity(cur, prev, opened), "disposition": {"free": free, "total": total, "dividend": dividend, "carried": total - dividend},
            "income_statement": _statement(cur, prev, ref, known), "balance_sheet": _balance(cur, prev, ref), "notes": notes, "has_previous": not started,
            "previous_from": book.fy_range(fy - 1)[0], "previous_to": book.fy_range(fy - 1)[1],
            "suggested_figures": list(ind[2]) if ind else [], "own_figure_ideas": list(ind[3]) if ind else []}


def view(book, fy):
    """What the agent and the page work with: the state of every block, what is missing, and the report's figures."""
    r = build(book, fy)
    row = lambda x: {"style": x[0], "label": x[2], **({"note": x[3]} if x[3] else {}), **({"kr": x[4], "previous_kr": x[5]} if x[4] is not None else {})}
    return {k: r[k] for k in ("fiscal_year", "company", "seat", "draft", "missing", "blocks", "given", "overview", "disposition", "suggested_figures", "own_figure_ideas")} | {
        "equity": {"columns": r["equity"]["columns"], "rows": [{"label": a, "kr": b} for a, b in r["equity"]["rows"]]},
        "overview": r["overview"] | {"rows": [{"label": a, "values": b} for a, b in r["overview"]["rows"]]},
        "disposition": r["disposition"] | {"free": [{"label": a, "kr": b} for a, b in r["disposition"]["free"]]},
        "income_statement": [row(x) for x in r["income_statement"]], "balance_sheet": [row(x) for x in r["balance_sheet"]],
        "notes": [{"number": n["number"], "title": n["title"]} for n in r["notes"]], "industries": {k: v[0] for k, v in INDUSTRIES.items()},
        "figures": {k: v[0] for k, v in FIGURES.items()}}


# --- the document --------------------------------------------------------------------------------------------------------

class _Doc:
    def __init__(self, r, copy):
        self.r, self.copy = r, copy
        self.doc = pdf.Pdf(title=f"Årsredovisning {r['company']} {r['date_to']}", author=r["company"])
        self.y, self.first = TOP, True
        self.mark()

    def mark(self):
        if self.r["draft"]:
            self.doc.watermark("UTKAST")

    def page(self):
        self.doc.new_page()
        self.mark()
        self.y = TOP

    def room(self, h):
        if self.y + h > FOOT:
            self.page()

    def h1(self, t):
        self.page()
        self.doc.text(LEFT, self.y, t, 17, True, INK)
        self.y += 30

    def h2(self, t, keep=60):
        self.room(keep)
        self.y += 8
        self.doc.text(LEFT, self.y, t, 11.5, True, INK)
        self.y += 17

    def h3(self, t, body=""):
        self.room(20 + min(120, 14 * len(pdf.wrap(body, RIGHT - LEFT, 9.5))))  # a heading stays with its text
        self.y += 3
        self.doc.text(LEFT, self.y, t, 9.5, True, INK)
        self.y += 14

    def p(self, t, size=9.5, color=INK, gap=8, width=RIGHT - LEFT):
        lines = pdf.wrap(t, width, size)
        self.room(min(120, 14 * len(lines)))
        for ln in lines:
            self.room(14)
            self.doc.text(LEFT, self.y, ln, size, color=color)
            self.y += size * 1.42
        self.y += gap

    def years_head(self, balance):
        r = self.r
        a = (r["date_to"], None) if balance else (r["date_from"], r["date_to"])
        b = (r["previous_to"], None) if balance else (r["previous_from"], r["previous_to"])
        self.doc.text(400, self.y, "Not", 8.5, True, GREY, "right")
        for x, (one, two) in ((470, a), (RIGHT, b)):
            if x == RIGHT and not r["has_previous"]:
                continue
            self.doc.text(x, self.y, one, 8.5, True, GREY, "right")
            if two:
                self.doc.text(x, self.y + 10, "– " + two, 8.5, True, GREY, "right")
        self.y += 16 if balance else 26

    def rows(self, rows, balance):
        self.years_head(balance)
        for n, (style, _, label, note, cur, prev) in enumerate(rows):
            lines = pdf.wrap(label, 318, 9.5, style != "row")
            need = 13 * len(lines) + (46 if style in ("head", "sub") else 4)
            if self.y + need > FOOT:
                self.page()
                self.years_head(balance)
            bold = style in ("head", "total") or (style == "sub")
            if style == "head":
                self.y += 9
            elif style == "sub":
                self.y += 4
            for i, ln in enumerate(lines):
                self.doc.text(LEFT, self.y + 12.5 * i, ln, 10 if style == "head" else 9.5, bold, INK)
            at = self.y + 12.5 * (len(lines) - 1)
            if cur is not None:
                if style in ("sum", "total"):
                    self.doc.line(412, at - 10, RIGHT, at - 10, 0.5, RULE)
                if note:
                    self.doc.text(400, at, str(note), 9.5, color=INK, align="right")
                self.doc.text(470, at, num(cur), 9.5, style == "total", INK, "right")
                if self.r["has_previous"]:
                    self.doc.text(RIGHT, at, num(prev), 9.5, style == "total", INK, "right")
            self.y = at + (17 if style == "total" else 13.5)

    def grid(self, head, rows, first=150, size=8.5, bold_last=False):
        """A small table with a label column and right-aligned columns of the same width."""
        w = (RIGHT - LEFT - first) / len(head)
        heads = [pdf.wrap(h, w - 6, size - 0.5, True) for h in head]
        self.room(30 + 14 * len(rows))
        tall = max(len(h) for h in heads)
        for n, h in enumerate(heads):
            for i, ln in enumerate(h):
                self.doc.text(LEFT + first + w * (n + 1), self.y + 10 * (tall - len(h) + i), ln, size - 0.5, True, GREY, "right")
        self.y += 10 * tall + 5
        for n, (label, vals) in enumerate(rows):
            last = bold_last and n == len(rows) - 1
            lines = pdf.wrap(label, first - 6, size, last)
            if last:
                self.doc.line(LEFT, self.y - 10, RIGHT, self.y - 10, 0.5, RULE)
            for i, ln in enumerate(lines):
                self.doc.text(LEFT, self.y + 11 * i, ln, size, last, INK)
            for i, v in enumerate(vals):
                self.doc.text(LEFT + first + w * (i + 1), self.y, v if isinstance(v, str) else num(v) if v else "", size, last, INK, "right")
            self.y += 11 * len(lines) + 3
        self.y += 8


def long_day(d):
    from expenses import MONTHS_SV
    return f"{int(d[8:10])} {MONTHS_SV[int(d[5:7]) - 1]} {d[:4]}"


def render(book, fy, certificate=False):
    """The PDF. certificate: the copy for Bolagsverket, with the fastställelseintyg on its first page."""
    r = build(book, fy)
    d = r["given"]
    if certificate:
        if not d.get("agm_date") or not d.get("signers"):
            raise Refused("MISSING", "The copy for Bolagsverket needs the day of the annual general meeting (agm_date) and who signs (signers).")
        if r["draft"]:
            raise Refused("NOT_FINISHED", "The report is not finished: " + "; ".join(m["text"] for m in r["missing"][:4]))
        if d["agm_date"] <= r["date_to"]:
            raise Refused("BAD_DATE", "The annual general meeting is held after the year has ended.")
    D = _Doc(r, certificate)
    doc, y = D.doc, 200
    doc.text(LEFT, y, "Årsredovisning", 30, True, INK)
    doc.text(LEFT, y + 34, f"för räkenskapsåret {r['date_from']} – {r['date_to']}", 12, color=GREY)
    doc.text(LEFT, y + 84, r["company"], 18, True, INK)
    doc.text(LEFT, y + 104, f"Organisationsnummer {r['org_number']}", 11, color=INK)
    doc.text(LEFT, y + 134, "Alla belopp är i hela svenska kronor (SEK) om inget annat anges.", 9.5, color=GREY)
    contents = ["Förvaltningsberättelse", "Resultaträkning", "Balansräkning", "Noter", "Underskrifter"]
    D.y = y + 176
    where = D.y
    if certificate:
        D.y = 520
        D.h2("Fastställelseintyg")
        D.p(f"Undertecknad intygar att resultaträkningen och balansräkningen har fastställts på årsstämma den {long_day(d['agm_date'])}. Årsstämman beslutade att godkänna "
            "styrelsens förslag till resultatdisposition.")
        D.p("Undertecknad intygar också att innehållet i denna årsredovisning stämmer överens med originalet.")
        D.y += 34
        doc.line(LEFT, D.y, 300, D.y, 0.6, INK)
        doc.text(LEFT, D.y + 13, f"{d['signers'][0]['name']}, {d['signers'][0]['role'].lower()}", 9.5, color=INK)
        doc.text(330, D.y + 13, "Ort och datum", 9.5, color=GREY)
        doc.line(330, D.y, RIGHT, D.y, 0.6, INK)
    pages = {}

    def begin(title):
        D.h1(title)
        pages[title] = len(doc.pages)

    by = lambda part: [b for b in r["blocks"] if b["use"] and b["part"] == part and b["text"]]
    begin("Förvaltningsberättelse")
    D.h2("Verksamheten")
    D.h3("Allmänt om verksamheten")
    for b in by("business"):
        D.p(b["text"])
    D.p(f"Bolaget har sitt säte i {r['seat']}." if r["seat"] else "[Säte saknas]")
    if by("events"):
        D.h3("Väsentliga händelser under räkenskapsåret")
        for b in by("events"):
            D.p(b["text"])
    D.h2("Flerårsöversikt", 110)
    D.grid(r["overview"]["years"], r["overview"]["rows"], 200)
    D.p(" ".join(r["overview"]["definitions"]), 8, GREY)
    for b in by("figures"):
        if b["key"] == "sustainability":
            D.h2("Hållbarhet")
        D.p(b["text"])
    D.h2("Förändringar i eget kapital", 130)
    D.grid(r["equity"]["columns"], r["equity"]["rows"], 130, 8.5, True)
    D.h2("Resultatdisposition", 150)
    p = r["disposition"]
    D.p("Till årsstämmans förfogande står följande medel (kr):", gap=4)

    def money(rows):
        for label, n, total in rows:
            if total:
                doc.line(LEFT, D.y - 10, 330, D.y - 10, 0.5, RULE)
            doc.text(LEFT, D.y, label, 9.5, total, INK)
            doc.text(330, D.y, num(n), 9.5, total, INK, "right")
            D.y += 13.5
        D.y += 8
    money([(a, n, False) for a, n in p["free"]] + [("Summa", p["total"], True)])
    D.p("Styrelsen föreslår att medlen disponeras så att:" if p["total"] >= 0 else "Styrelsen föreslår att förlusten behandlas så att:", gap=4)
    money(([("till aktieägarna utdelas", p["dividend"], False)] if p["dividend"] else []) + [("i ny räkning överförs", p["carried"], False), ("Summa", p["total"], True)])
    for b in by("disposition"):
        D.h3(b["title"], b["text"])
        D.p(b["text"])
    begin("Resultaträkning")
    D.rows(r["income_statement"], False)
    begin("Balansräkning")
    D.rows(r["balance_sheet"], True)
    begin("Noter")
    for n in r["notes"]:
        D.h2(f"Not {n['number']}  {n['title']}", 50 + 14 * len(n.get("table") or ()))
        for t in n.get("paragraphs") or ():
            D.p(t)
        for title, t in n.get("parts") or ():
            D.h3(title, t)
            D.p(t)
        if n.get("table"):
            doc.text(RIGHT, D.y, r["date_to"], 8.5, True, GREY, "right")
            D.y += 14
            for style, label, v in n["table"]:
                if style != "row":
                    doc.line(LEFT, D.y - 10, RIGHT, D.y - 10, 0.5, RULE)
                doc.text(LEFT, D.y, label, 9.5, style == "total", INK)
                doc.text(RIGHT, D.y, num(v), 9.5, style == "total", INK, "right")
                D.y += 13.5
            D.y += 8
    signers = d.get("signers") or []
    D.room(90 + 58 * max(1, len(signers)))
    D.h2("Underskrifter")
    pages["Underskrifter"] = len(doc.pages)
    D.p(f"{d.get('place') or r['seat'] or '[ort]'} den {long_day(d['sign_date']) if d.get('sign_date') else '____________________'}", gap=36)
    for x in signers or [{"name": "[namn]", "role": "Styrelseledamot"}]:
        doc.line(LEFT, D.y, 300, D.y, 0.6, INK)
        doc.text(LEFT, D.y + 13, x["name"], 10, True, INK)
        doc.text(LEFT, D.y + 26, x["role"], 9, color=GREY)
        D.y += 58
    # the contents and the feet, now that the pages are known
    doc.ops = doc.pages[0]
    for n, t in enumerate(contents):
        doc.text(LEFT, where + 16 * n, t, 10, color=INK)
        doc.text(300, where + 16 * n, str(pages[t]), 10, color=INK, align="right")
    for n, ops in enumerate(doc.pages, 1):
        doc.ops = ops
        if n > 1:
            doc.text(LEFT, 50, r["company"], 8.5, color=GREY)
            doc.text(RIGHT, 50, r["org_number"], 8.5, color=GREY, align="right")
            doc.line(LEFT, 58, RIGHT, 58, 0.5, RULE)
        doc.text(RIGHT, 812, f"Sida {n} av {len(doc.pages)}", 8, color=GREY, align="right")
    stem = re.sub(r"[^0-9A-Za-z]+", "_", r["company"].translate(str.maketrans("åäöÅÄÖ", "aaoAAO"))).strip("_") or "bolaget"
    return doc.render(), f"Arsredovisning_{stem}_{r['date_to'][:4]}{'_faststalld' if certificate else ''}{'_utkast' if r['draft'] else ''}.pdf", r
