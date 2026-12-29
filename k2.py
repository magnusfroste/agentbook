"""The year as an aktiebolag reports it: every account to one row, in whole kronor, for the annual report and for INK2.

One table decides both, so the annual report (K2: BFNAR 2016:10, points 4.4 and 4.7) and the tax return (INK2R) can never
show different kronor. A leaf is a set of accounts with the K2 row it belongs to and the field of INK2R it is declared in,
after BAS's own table of accounts and SRU codes (bas.se, INK2 intervals).
"""
from ledger import Refused
import reports


def _r(text):
    out = set()
    for p in text.replace(" ", "").split(","):
        a, _, b = p.partition("-")
        lo, hi = a.replace("x", "0"), (b or a).replace("x", "9")
        out.update(range(int(lo), int(hi) + 1))
    return out


# key, K2 row, INK2R field (income: field when positive, field when negative), accounts
ASSETS = (
    ("unpaid_capital", "Tecknat men ej inbetalt kapital", "7261", "1690-1699"),
    ("concessions", "Koncessioner, patent, licenser, varumärken samt liknande rättigheter", "7201", "1000-1059"),
    ("leaseholds", "Hyresrätter och liknande rättigheter", "7201", "106x"),
    ("goodwill", "Goodwill", "7201", "107x"),
    ("other_intangible", "Övriga immateriella anläggningstillgångar", "7201", "1080-1087, 1089-1099"),
    ("intangible_advances", "Pågående förbättringar och förskott avseende immateriella anläggningstillgångar", "7202", "1088"),
    ("buildings", "Byggnader och mark", "7214", "1100-1119, 1130-1179, 1190-1199"),
    ("machines", "Maskiner och andra tekniska anläggningar", "7215", "1200-1219, 1230-1249"),
    ("equipment", "Inventarier, verktyg och installationer", "7215", "1220-1229, 1250-1279"),
    ("leasehold_improvements", "Förbättringsutgifter på annans fastighet", "7216", "112x"),
    ("other_tangible", "Övriga materiella anläggningstillgångar", "7215", "129x"),
    ("tangible_advances", "Pågående nyanläggningar och förskott avseende materiella anläggningstillgångar", "7217", "118x, 128x"),
    ("group_shares", "Andelar i koncernföretag", "7230", "131x"),
    ("group_long", "Fordringar hos koncernföretag", "7232", "132x"),
    ("associate_shares", "Andelar i intresseföretag och gemensamt styrda företag", "7231", "1330-1335, 1338-1339"),
    ("associate_long", "Fordringar hos intresseföretag och gemensamt styrda företag", "7232", "1340-1345, 1348-1349"),
    ("interest_shares", "Ägarintressen i övriga företag", "7233", "1336, 1337"),
    ("interest_long", "Fordringar hos övriga företag som det finns ett ägarintresse i", "7235", "1346, 1347"),
    ("securities_long", "Andra långfristiga värdepappersinnehav", "7233", "135x"),
    ("owner_loans", "Lån till delägare eller närstående", "7234", "136x"),
    ("other_long", "Andra långfristiga fordringar", "7235", "1300-1309, 137x, 138x, 139x"),
    ("raw_materials", "Råvaror och förnödenheter", "7241", "141x, 142x"),
    ("in_production", "Varor under tillverkning", "7242", "144x"),
    ("finished", "Färdiga varor", "7243", "145x"),
    ("goods", "Handelsvaror", "7243", "140x, 143x, 146x"),
    ("other_stock", "Övriga lagertillgångar", "7244", "149x"),
    ("work_for_others", "Pågående arbete för annans räkning", "7245", "147x"),
    ("supplier_advances", "Förskott till leverantörer", "7246", "148x"),
    ("receivables", "Kundfordringar", "7251", "150x-155x, 158x, 159x"),
    ("group_short", "Fordringar hos koncernföretag", "7252", "156x, 166x"),
    ("associate_short", "Fordringar hos intresseföretag och gemensamt styrda företag", "7252", "1570-1572, 1574-1579, 1670-1672, 1674-1679"),
    ("interest_short", "Fordringar hos övriga företag som det finns ett ägarintresse i", "7261", "1573, 1673"),
    ("other_receivables", "Övriga fordringar", "7261", "160x, 161x, 163x-165x, 1680-1689"),
    ("accrued_sales", "Upparbetad men ej fakturerad intäkt", "7262", "162x"),
    ("prepaid", "Förutbetalda kostnader och upplupna intäkter", "7263", "17xx"),
    ("group_shares_short", "Andelar i koncernföretag", "7270", "186x"),
    ("securities_short", "Övriga kortfristiga placeringar", "7271", "1800-1859, 1870-1899"),
    ("cash", "Kassa och bank", "7281", "19xx"),
)
EQUITY = (
    ("share_capital", "Aktiekapital", "7301", "2080-2081"),
    ("unregistered_capital", "Ej registrerat aktiekapital", "7301", "2082"),
    ("revaluation", "Uppskrivningsfond", "7301", "2085"),
    ("reserve", "Reservfond", "7301", "2083-2084, 2086, 2088-2089"),
    ("bound_premium", "Bunden överkursfond", "7301", "2087"),
    ("free_premium", "Fri överkursfond", "7302", "2097"),
    ("retained", "Balanserat resultat", "7302", "2090-2096, 2098-2099"),
    ("result", "Årets resultat", "7302", ""),
)
LIABILITIES = (
    ("tax_reserves", "Periodiseringsfonder", "7321", "210x-214x"),
    ("excess_depreciation", "Ackumulerade överavskrivningar", "7322", "215x"),
    ("other_reserves", "Övriga obeskattade reserver", "7323", "216x-219x"),
    ("pensions_law", "Avsättningar för pensioner och liknande förpliktelser enligt lagen (1967:531) om tryggande av pensionsutfästelse m.m.", "7331", "221x"),
    ("pensions", "Övriga avsättningar för pensioner och liknande förpliktelser", "7332", "223x"),
    ("provisions", "Övriga avsättningar", "7333", "220x, 2220-2229, 2240-2299"),
    ("bonds", "Obligationslån", "7350", "231x-232x"),
    ("overdraft_long", "Kontokredit", "7351", "233x"),
    ("bank_long", "Övriga skulder till kreditinstitut", "7352", "234x-235x"),
    ("group_debt_long", "Skulder till koncernföretag", "7353", "236x"),
    ("associate_debt_long", "Skulder till intresseföretag och gemensamt styrda företag", "7353", "2370-2372, 2374-2379"),
    ("interest_debt_long", "Skulder till övriga företag som det finns ett ägarintresse i", "7354", "2373"),
    ("other_debt_long", "Övriga skulder", "7354", "230x, 238x-239x"),
    ("overdraft", "Kontokredit", "7360", "248x"),
    ("bank_short", "Övriga skulder till kreditinstitut", "7361", "241x"),
    ("customer_advances", "Förskott från kunder", "7362", "242x"),
    ("work_for_others_debt", "Pågående arbete för annans räkning", "7363", "243x"),
    ("invoiced_ahead", "Fakturerad men ej upparbetad intäkt", "7364", "245x"),
    ("payables", "Leverantörsskulder", "7365", "244x"),
    ("bills", "Växelskulder", "7366", "2492"),
    ("group_debt", "Skulder till koncernföretag", "7367", "246x, 286x"),
    ("associate_debt", "Skulder till intresseföretag och gemensamt styrda företag", "7367", "2470-2472, 2474-2479, 2870-2872, 2874-2879"),
    ("interest_debt", "Skulder till övriga företag som det finns ett ägarintresse i", "7369", "2473, 2873"),
    ("tax_debt", "Skatteskulder", "7368", "25xx"),
    ("other_debt", "Övriga skulder", "7369", "240x, 2490-2491, 2493-2499, 26xx, 27xx, 280x-285x, 288x-289x"),
    ("accrued", "Upplupna kostnader och förutbetalda intäkter", "7370", "29xx"),
)
INCOME = (
    ("net_sales", "Nettoomsättning", ("7410", "7410"), "30xx-37xx"),
    ("stock_change", "Förändring av lager av produkter i arbete, färdiga varor och pågående arbete för annans räkning", ("7411", "7510"),
     "4900-4909, 4930-4959, 4970-4979, 4990-4999"),
    ("own_work", "Aktiverat arbete för egen räkning", ("7412", "7412"), "38xx"),
    ("other_income", "Övriga rörelseintäkter", ("7413", "7413"), "39xx"),
    ("materials", "Råvaror och förnödenheter", ("7511", "7511"), "43xx-48xx, 4910-4929"),
    ("goods_cost", "Handelsvaror", ("7512", "7512"), "40xx-42xx, 496x, 498x"),
    ("external", "Övriga externa kostnader", ("7513", "7513"), "50xx-69xx"),
    ("personnel", "Personalkostnader", ("7514", "7514"), "70xx-76xx"),
    ("depreciation", "Av- och nedskrivningar av materiella och immateriella anläggningstillgångar", ("7515", "7515"), "7700-7739, 7750-7789, 78xx"),
    ("current_writedowns", "Nedskrivningar av omsättningstillgångar utöver normala nedskrivningar", ("7516", "7516"), "774x, 779x"),
    ("other_costs", "Övriga rörelsekostnader", ("7517", "7517"), "79xx"),
    ("group_result", "Resultat från andelar i koncernföretag", ("7414", "7518"), "8000-8069, 8090-8099"),
    ("associate_result", "Resultat från andelar i intresseföretag och gemensamt styrda företag", ("7415", "7519"),
     "8100-8112, 8114-8117, 8119-8122, 8124-8132, 8134-8169, 8190-8199"),
    ("interest_result", "Resultat från övriga företag som det finns ett ägarintresse i", ("7423", "7530"), "8113, 8118, 8123, 8133"),
    ("securities_result", "Resultat från övriga finansiella anläggningstillgångar", ("7416", "7520"), "8200-8269, 8290-8299"),
    ("interest_income", "Övriga ränteintäkter och liknande resultatposter", ("7417", "7417"), "8300-8369, 8390-8399"),
    ("financial_writedowns", "Nedskrivningar av finansiella anläggningstillgångar och kortfristiga placeringar", ("7521", "7521"),
     "807x, 808x, 817x, 818x, 827x, 828x, 837x, 838x"),
    ("interest_costs", "Räntekostnader och liknande resultatposter", ("7522", "7522"), "84xx-87xx"),
    ("group_received", "Erhållna koncernbidrag", ("7419", "7419"), "882x"),
    ("group_given", "Lämnade koncernbidrag", ("7524", "7524"), "883x"),
    ("reserve_change", "Förändring av periodiseringsfonder", ("7420", "7525"), "880x, 881x"),
    ("excess_change", "Förändring av överavskrivningar", ("7421", "7526"), "885x"),
    ("other_appropriations", "Övriga bokslutsdispositioner", ("7422", "7527"), "884x, 886x-889x"),
    ("tax", "Skatt på årets resultat", ("7528", "7528"), "8900-8979"),
    ("other_tax", "Övriga skatter", ("7528", "7528"), "898x"),
)
LEAF = {}
for _table in (ASSETS, EQUITY, LIABILITIES, INCOME):
    for _key, _, _, _acc in _table:
        for _n in _r(_acc) if _acc else ():
            LEAF[_n] = _key
LABEL = {x[0]: x[1] for t in (ASSETS, EQUITY, LIABILITIES, INCOME) for x in t}
SIDE = {x[0]: s for s, t in (("asset", ASSETS), ("debt", EQUITY + LIABILITIES), ("income", INCOME)) for x in t}


# What BAS 2024 meant by numbers BAS 2026 uses otherwise, for the accounts a book has kept from it (Book.kept)
OLD_LEAF = {"123": "equipment", "124": "equipment", "125": "equipment", "126": "equipment", "40": "materials", "41": "materials"}
NOT_DEDUCTIBLE = ("5099", "5199", "5982", "6072", "6342", "6392", "6982", "6992", "7622", "7623", "7632", "8423")  # 5099, 5199: BAS 2024
TAX_FREE = ("8254", "8314")


def leaf(code, kept=()):
    if code in kept:
        old = OLD_LEAF.get(code[:3]) or OLD_LEAF.get(code[:2])
        if old:
            return old
    return LEAF.get(int(code[:4])) if code[:4].isdigit() else None


def whole(ore):
    """Öre to whole kronor, halves up."""
    return (ore + 50) // 100


def settle(amounts, total, fixed=()):
    """{key: öre} in whole kronor that sum to total: each is rounded down or up, never moved more than a krona.
    What is in fixed is rounded to the nearest and stands."""
    out = {k: whole(v) if k in fixed else v // 100 for k, v in amounts.items()}
    left = total - sum(out.values())
    loose = sorted((k for k in amounts if k not in fixed and amounts[k]), key=lambda k: (-(amounts[k] % 100), -abs(amounts[k])))
    while left and loose:
        step = 1 if left > 0 else -1
        for k in loose if step > 0 else reversed(loose):
            if not left:
                break
            out[k] += step
            left -= step
    return out


def _balances(book, fy, frm, to, opening_only=False):
    ob, unclosed = book.opening(fy)
    bal, income, closing = dict(ob), {}, 0
    for code, (d, c) in ({} if opening_only else reports.movements(book, frm, to)).items():
        if book.is_balance(code):
            bal[code] = bal.get(code, 0) + d - c
        elif code[:3] == "899":
            closing += c - d
        else:
            income[code] = income.get(code, 0) + c - d
    return bal, income, unclosed + closing


def year(book, fy, goods=None):
    """The year in K2's rows: {"assets": {leaf: kr}, "debts": {...}, "income": {...}, "total": kr, "result": kr, ...}.
    goods: 'handelsvaror' when what is bought on 43xx-48xx, or on an account kept from BAS 2024, is sold on as it is."""
    frm, to = book.fy_range(fy)
    return _rows(*_balances(book, fy, frm, to), goods, book.kept())


def opening(book, fy):
    """What the year opened with, as the balance sheet of the year before. Its income statement is not known from this."""
    return _rows(*_balances(book, fy, None, None, True), None, book.kept())


def _rows(bal, income, equity_left, goods, kept):
    notes, odd = [], []
    bal = {k: v for k, v in bal.items() if v}
    per = {}

    def put(key, n):
        per[key] = per.get(key, 0) + n

    # What is paid in advance on this year's tax lowers the tax debt (K2 point 4.7, Skatteskulder)
    owed = -sum(v for c, v in bal.items() if c[:2] == "25")
    paid = sum(v for c, v in bal.items() if c[:3] == "164")
    net = min(owed, paid) if owed > 0 and paid > 0 else 0
    if net:
        put("tax_debt", net)
        put("other_receivables", -net)
        notes.append({"code": "TAX_NETTED", "amount_cents": net})
    # Accounts that change side with their balance: a tax account in debt, VAT to get back, an overdrawn bank account
    groups = {"163": ("other_receivables", "other_debt"), "285": ("other_receivables", "other_debt"), "165": ("other_receivables", "other_debt"),
              "26": ("other_receivables", "other_debt"), "25": ("other_receivables", "tax_debt"), "244": ("other_receivables", "payables"),
              "151": ("receivables", "customer_advances")}
    seen = set()
    for g, (asset, debt) in groups.items():
        codes = [c for c in bal if c.startswith(g)]
        n = sum(bal[c] for c in codes)
        seen.update(codes)
        if n:
            put(asset if n > 0 else debt, n)
    result = sum(income.values())
    equity = 0
    for code, n in bal.items():
        if code in seen:
            continue
        key = leaf(code, kept)
        if key is None:
            odd.append(code)
            continue
        if key == "retained":
            equity += -n
        elif key == "cash" and n < 0:
            put("overdraft", n)
        elif code[:3] in ("289", "282", "284") and n > 0:
            put("other_receivables", n)
        else:
            put(key, n)
    inc = {}
    for code, n in income.items():
        key = leaf(code, kept)
        if key is None or SIDE[key] != "income":
            odd.append(code)
            continue
        inc[key] = inc.get(key, 0) + n
    if goods == "handelsvaror" and inc.get("materials"):
        inc["goods_cost"] = inc.get("goods_cost", 0) + inc.pop("materials")
    if odd:
        raise Refused("NOT_A_COMPANY_ACCOUNT", f"Account(s) {', '.join(sorted(set(odd)))} have no row in an aktiebolag's annual report: "
                      "move what is on them (manage_journal_entry) first.")
    # equity_left is the result not yet in equity: with it, what is on 209x is last year's and this year's together
    assets = {k: v for k, v in per.items() if SIDE[k] == "asset" and v}
    debts = {k: -v for k, v in per.items() if SIDE[k] == "debt" and v}
    debts["retained"] = equity + equity_left
    debts["result"] = result
    total, both = sum(assets.values()), sum(debts.values())
    res_kr = whole(result)
    a = settle(assets, whole(total))
    own = {k: v for k, v in debts.items() if v or k in ("retained", "result")}
    fixed = {x[0] for x in EQUITY}
    if not any(k not in fixed for k in own):
        fixed = {"result", "share_capital"}
    d = settle(own, whole(both), fixed)
    return {"assets": a, "debts": d, "income": settle({k: v for k, v in inc.items() if v}, res_kr), "result": res_kr, "total": whole(total),
            "balanced": total == both, "difference_cents": total - both, "result_cents": result, "notes": notes, "income_accounts": income, "balances": bal}


def need_company(book, *forms):
    form = book.setting("legal_form")
    if form not in forms:
        raise Refused("NOT_A_COMPANY", "This is for " + ("an aktiebolag" if forms == ("AB",) else "an aktiebolag or an ekonomisk förening")
                      + f": legal_form is {form or 'not set'} (manage_book_settings).")
