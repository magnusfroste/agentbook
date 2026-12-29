"""Inkomstdeklaration 2 from the books: the first page, the accounts (INK2R) and the tax adjustments (INK2S), box by box,
and the two SRU files Skatteverket's Filöverföring takes. Fields after Skatteverket's field tables for 2026P4.

The books decide most of it. What they cannot know (a loss left from the last return, the value of fund units on 1 January,
whether an auditor has been in) is asked for and kept for the year. Nothing is filed from here: the person uploads and signs.
"""
import io
import re
import zipfile
from datetime import datetime

import k2
from ledger import Refused, cents, kr

FUND_PER_MILLE = 4                       # schablonintäkt: 0,4 % of what fund units were worth when the calendar year began
RESERVE_RATE = {2025: 196, 2026: 255}    # statslåneräntan 30 November the year before, in hundredths of a percent (at least 50)
LINK = {}                                # "sru": how a link to the files is made; the server fills it in
SHARES = ("8220", "8221", "8223", "8350")         # results from selling shares, fund units and the like
NOT_DEDUCTIBLE = ("5099", "5199", "6072", "6342", "6982", "6992", "7622", "7623", "7632", "8423")
TAX_FREE = ("8254", "8314")
FIRST_YEAR = 2025                        # the oldest year this file's fields were read for

SCHEDULE = [  # box, fields, what it is; the leaves come from k2
    ("2.1", "7201", "Koncessioner, patent, licenser, varumärken, hyresrätter, goodwill och liknande rättigheter"),
    ("2.2", "7202", "Pågående förbättringar och förskott, immateriella anläggningstillgångar"),
    ("2.3", "7214", "Byggnader och mark"), ("2.4", "7215", "Maskiner, inventarier och övriga materiella anläggningstillgångar"),
    ("2.5", "7216", "Förbättringsutgifter på annans fastighet"), ("2.6", "7217", "Pågående nyanläggningar och förskott, materiella anläggningstillgångar"),
    ("2.7", "7230", "Andelar i koncernföretag"), ("2.8", "7231", "Andelar i intresseföretag och gemensamt styrda företag"),
    ("2.9", "7233", "Ägarintressen i övriga företag och andra långfristiga värdepappersinnehav"),
    ("2.10", "7232", "Fordringar hos koncern-, intresse- och gemensamt styrda företag (långfristiga)"),
    ("2.11", "7234", "Lån till delägare eller närstående"), ("2.12", "7235", "Andra långfristiga fordringar"),
    ("2.13", "7241", "Råvaror och förnödenheter"), ("2.14", "7242", "Varor under tillverkning"), ("2.15", "7243", "Färdiga varor och handelsvaror"),
    ("2.16", "7244", "Övriga lagertillgångar"), ("2.17", "7245", "Pågående arbeten för annans räkning"), ("2.18", "7246", "Förskott till leverantörer"),
    ("2.19", "7251", "Kundfordringar"), ("2.20", "7252", "Fordringar hos koncern-, intresse- och gemensamt styrda företag"),
    ("2.21", "7261", "Övriga fordringar"), ("2.22", "7262", "Upparbetad men ej fakturerad intäkt"),
    ("2.23", "7263", "Förutbetalda kostnader och upplupna intäkter"), ("2.24", "7270", "Andelar i koncernföretag (kortfristiga)"),
    ("2.25", "7271", "Övriga kortfristiga placeringar"), ("2.26", "7281", "Kassa, bank och redovisningsmedel"),
    ("2.27", "7301", "Bundet eget kapital"), ("2.28", "7302", "Fritt eget kapital"), ("2.29", "7321", "Periodiseringsfonder"),
    ("2.30", "7322", "Ackumulerade överavskrivningar"), ("2.31", "7323", "Övriga obeskattade reserver"),
    ("2.32", "7331", "Avsättningar för pensioner enligt lag (1967:531)"), ("2.33", "7332", "Övriga avsättningar för pensioner"),
    ("2.34", "7333", "Övriga avsättningar"), ("2.35", "7350", "Obligationslån"), ("2.36", "7351", "Kontokredit (långfristig)"),
    ("2.37", "7352", "Övriga skulder till kreditinstitut (långfristiga)"), ("2.38", "7353", "Skulder till koncern-, intresse- och gemensamt styrda företag (långfristiga)"),
    ("2.39", "7354", "Övriga skulder (långfristiga)"), ("2.40", "7360", "Kontokredit"), ("2.41", "7361", "Övriga skulder till kreditinstitut"),
    ("2.42", "7362", "Förskott från kunder"), ("2.43", "7363", "Pågående arbeten för annans räkning"), ("2.44", "7364", "Fakturerad men ej upparbetad intäkt"),
    ("2.45", "7365", "Leverantörsskulder"), ("2.46", "7366", "Växelskulder"), ("2.47", "7367", "Skulder till koncern-, intresse- och gemensamt styrda företag"),
    ("2.48", "7369", "Övriga skulder"), ("2.49", "7368", "Skatteskulder"), ("2.50", "7370", "Upplupna kostnader och förutbetalda intäkter"),
    ("3.1", "7410", "Nettoomsättning"), ("3.2", "7411 7510", "Förändring av lager och pågående arbete"), ("3.3", "7412", "Aktiverat arbete för egen räkning"),
    ("3.4", "7413", "Övriga rörelseintäkter"), ("3.5", "7511", "Råvaror och förnödenheter"), ("3.6", "7512", "Handelsvaror"),
    ("3.7", "7513", "Övriga externa kostnader"), ("3.8", "7514", "Personalkostnader"), ("3.9", "7515", "Av- och nedskrivningar av anläggningstillgångar"),
    ("3.10", "7516", "Nedskrivningar av omsättningstillgångar utöver normala"), ("3.11", "7517", "Övriga rörelsekostnader"),
    ("3.12", "7414 7518", "Resultat från andelar i koncernföretag"), ("3.13", "7415 7519", "Resultat från andelar i intresseföretag och gemensamt styrda företag"),
    ("3.14", "7423 7530", "Resultat från övriga företag som det finns ett ägarintresse i"),
    ("3.15", "7416 7520", "Resultat från övriga finansiella anläggningstillgångar"), ("3.16", "7417", "Övriga ränteintäkter och liknande resultatposter"),
    ("3.17", "7521", "Nedskrivningar av finansiella anläggningstillgångar och kortfristiga placeringar"), ("3.18", "7522", "Räntekostnader och liknande resultatposter"),
    ("3.19", "7524", "Lämnade koncernbidrag"), ("3.20", "7419", "Mottagna koncernbidrag"), ("3.21", "7420", "Återföring av periodiseringsfond"),
    ("3.22", "7525", "Avsättning till periodiseringsfond"), ("3.23", "7421 7526", "Förändring av överavskrivningar"),
    ("3.24", "7422 7527", "Övriga bokslutsdispositioner"), ("3.25", "7528", "Skatt på årets resultat"),
    ("3.26", "7450", "Årets resultat, vinst"), ("3.27", "7550", "Årets resultat, förlust"),
]
MINUS = {"7510", "7511", "7512", "7513", "7514", "7515", "7516", "7517", "7518", "7519", "7530", "7520", "7521", "7522", "7524", "7525", "7526",
         "7527", "7528", "7550"}
ADJUST = [  # box, field, sign in the sum, what it is
    ("4.1", "7650", 1, "Årets resultat, vinst"), ("4.2", "7750", -1, "Årets resultat, förlust"),
    ("4.3a", "7651", 1, "Bokförda kostnader som inte ska dras av: skatt på årets resultat"),
    ("4.3b", "7652", 1, "Bokförda kostnader som inte ska dras av: nedskrivning av finansiella tillgångar"),
    ("4.3c", "7653", 1, "Bokförda kostnader som inte ska dras av: andra bokförda kostnader"),
    ("4.4a", "7751", -1, "Kostnader som ska dras av men inte ingår i resultatet: lämnade koncernbidrag"),
    ("4.4b", "7764", -1, "Kostnader som ska dras av men inte ingår i resultatet: andra ej bokförda kostnader"),
    ("4.5a", "7752", -1, "Bokförda intäkter som inte ska tas upp: ackordsvinster"), ("4.5b", "7753", -1, "Bokförda intäkter som inte ska tas upp: utdelning"),
    ("4.5c", "7754", -1, "Bokförda intäkter som inte ska tas upp: andra bokförda intäkter"),
    ("4.6a", "7654", 1, "Schablonintäkt på periodiseringsfonder vid beskattningsårets ingång"),
    ("4.6b", "7668", 1, "Schablonintäkt på fondandelar ägda vid kalenderårets ingång"),
    ("4.6c", "7655", 1, "Intäkter som ska tas upp men inte ingår i resultatet: mottagna koncernbidrag"),
    ("4.6d", "7673", 1, "Uppräknat belopp vid återföring av periodiseringsfond"), ("4.6e", "7665", 1, "Andra ej bokförda intäkter"),
    ("4.7a", "7755", -1, "Avyttring av delägarrätter: bokförd vinst"), ("4.7b", "7656", 1, "Avyttring av delägarrätter: bokförd förlust"),
    ("4.7c", "7756", -1, "Uppskov med kapitalvinst enligt blankett N4"), ("4.7d", "7657", 1, "Återfört uppskov med kapitalvinst enligt blankett N4"),
    ("4.7e", "7658", 1, "Kapitalvinst för beskattningsåret"), ("4.7f", "7757", -1, "Kapitalförlust som ska dras av"),
    ("4.8a", "7758", -1, "Andel i handelsbolag: bokförd intäkt/vinst"), ("4.8b", "7659", 1, "Andel i handelsbolag: skattemässigt överskott enligt N3B"),
    ("4.8c", "7660", 1, "Andel i handelsbolag: bokförd kostnad/förlust"), ("4.8d", "7759", -1, "Andel i handelsbolag: skattemässigt underskott enligt N3B"),
    ("4.9+", "7666", 1, "Justering för avskrivningar på byggnader och restvärdesavskrivning (+)"),
    ("4.9-", "7765", -1, "Justering för avskrivningar på byggnader och restvärdesavskrivning (−)"),
    ("4.10+", "7661", 1, "Korrigering vid avyttring av näringsfastighet (+)"), ("4.10-", "7760", -1, "Korrigering vid avyttring av näringsfastighet (−)"),
    ("4.11", "7761", -1, "Skogs-/substansminskningsavdrag"), ("4.12", "7662", 1, "Återföringar vid avyttring av fastighet"),
    ("4.13+", "7663", 1, "Andra skattemässiga justeringar (+)"), ("4.13-", "7762", -1, "Andra skattemässiga justeringar (−)"),
    ("4.14a", "7763", -1, "Outnyttjat underskott från föregående år"), ("4.14b", "7671", 1, "Reduktion av underskott: beloppsspärr, ackord eller konkurs"),
    ("4.14c", "7672", 1, "Reduktion av underskott: koncernbidragsspärr, fusionsspärr m.m."),
]
OTHER = [("4.17", "8020", "Värdeminskningsavdrag på byggnader vid årets utgång"), ("4.18", "8021", "Värdeminskningsavdrag på markanläggningar vid årets utgång"),
         ("4.19", "8023", "Vid restvärdesavskrivning: återförda belopp"), ("4.20", "8026", "Lån från aktieägare (fysisk person) vid räkenskapsårets utgång"),
         ("4.21", "8022", "Pensionskostnader som ingår i 3.8"), ("4.22", "8028", "Koncernbidragsspärrat och fusionsspärrat underskott")]
OWN = {"4.1", "4.2", "4.3a"}  # from the books alone
SETTABLE = {b for b, *_ in ADJUST} - OWN | {b for b, *_ in OTHER}
AMOUNTS = {"loss_cents": "Loss left in the last tax return (box 1.2 or 4.16 of it), positive",
           "fund_value_cents": "What the company's fund units were worth on 1 January of the calendar year (the bank's yearly statement)",
           "share_loss_cents": "Losses on shares and fund units from earlier years, not used yet (they are only deducted from such gains)",
           "share_gain_cents": "The taxable gain on shares and fund units, when it is not the booked one"}
ANSWERS = {"assisted": "An accounting firm or consultant helped with the annual report", "audited": "The annual report has been audited"}


WEB_FORM = {
    "url": "https://www.skatteverket.se/foretag/inkomstdeklaration/deklareraatettaktiebolagellerenekonomiskforening/saharlamnarduinochfylleriinkomstdeklarationen.4.262c54c219391f2e96322d7.html",
    "name": "Inkomstdeklaration 2, 3 och 4",
    "how": "The simplest way to hand it in: the person signs in to Skatteverket's service, the boxes of page_1, schedule_INK2R, adjustments_INK2S and information_INK2S are filled "
           "in, and the person signs with BankID. If you can use a browser where the person is signed in, you may offer to fill it in: only when ready is true and they have said yes, "
           "and only the boxes given here. Type kr as it stands, without a sign, since the form has it printed (a negative kr is typed with its minus); leave other boxes empty. Then compare the "
           "service's own sums with 3.26 or 3.27, 4.15 or 4.16 and 1.1 or 1.2, and stop: the person reads it through and signs. Never sign in, sign or submit for them. When it is signed, "
           "record it with manage_statutory_filing. The SRU files (action=file) are the other way."}


def period(to):
    y, m = int(to[:4]), int(to[5:7])
    return f"{y}P{1 if m <= 4 else 2 if m <= 6 else 3 if m <= 8 else 4}"


def given(book, fy):
    return book.year_report(fy, "ink2")


def save(book, by, fy, a):
    """What the books do not know. null takes an answer back."""
    k2.need_company(book, "AB", "EK")
    d, changed = given(book, fy), []
    for k in (*AMOUNTS, *ANSWERS, "goods", "boxes"):
        if k not in a:
            continue
        v = a[k]
        if k in AMOUNTS and v is not None:
            v = cents(v, k)
            if v < 0:
                raise Refused("BAD_AMOUNT", f"{k} is a positive amount.")
        elif k in ANSWERS and v is not None and not isinstance(v, bool):
            raise Refused("BAD_ANSWER", f"{k} is true or false.")
        elif k == "goods" and v not in (None, "handelsvaror", "råvaror"):
            raise Refused("BAD_ANSWER", "goods is handelsvaror (what is bought is sold on as it is) or råvaror (it is used in the work).")
        elif k == "boxes":
            if not isinstance(v, dict) or set(v) - SETTABLE:
                raise Refused("BAD_BOX", f"boxes is {{box: öre}}, and the boxes one can set are {', '.join(sorted(SETTABLE))}.")
            v = {b: n for b, n in ((d.get("boxes") or {}) | {b: None if x is None else cents(x, b) for b, x in v.items()}).items() if n is not None}
            if any(n < 0 for n in v.values()):
                raise Refused("BAD_AMOUNT", "A box is a positive amount: its sign is in the form.")
        if v is None or v == {}:
            d.pop(k, None)
        else:
            d[k] = v
        changed.append(k)
    if not changed:
        raise Refused("MISSING", f"Give what is to be kept: {', '.join((*AMOUNTS, *ANSWERS, 'goods', 'boxes'))}.")
    book.save_year_report(by, fy, "ink2", d, changed)
    return compute(book, fy)


def adjustments(book, fy, rows, g):
    """The boxes of INK2S in öre, before what the person has set by hand. rows: k2.year."""
    acc, frm = rows["income_accounts"], book.fy_range(fy)[0]
    gain = sum(max(0, acc.get(c, 0)) for c in SHARES)
    loss = sum(max(0, -acc.get(c, 0)) for c in SHARES)
    opened, _ = book.opening(fy)
    reserves = -sum(v for c, v in opened.items() if "2110" <= c[:4] <= "2139")
    rate = RESERVE_RATE.get(int(frm[:4]))
    boxes = {
        "4.3a": -sum(v for c, v in acc.items() if c[:2] == "89"),
        "4.3b": max(0, -sum(v for c, v in acc.items() if c[:3] in ("807", "808", "817", "818", "827", "828", "837", "838"))),
        "4.3c": -sum(acc.get(c, 0) for c in NOT_DEDUCTIBLE),
        "4.5c": sum(acc.get(c, 0) for c in TAX_FREE),
        "4.6a": reserves * rate // 10000 if reserves > 0 and rate else 0,
        "4.6b": (g.get("fund_value_cents") or 0) * FUND_PER_MILLE // 1000,
        "4.7a": gain, "4.7b": loss,
        "4.7e": g["share_gain_cents"] if g.get("share_gain_cents") is not None else gain,
        "4.14a": g.get("loss_cents") or 0,
        "4.21": -sum(v for c, v in acc.items() if c[:2] == "74"),
        "4.20": max(0, -rows["balances"].get("2893", 0)) + max(0, -rows["balances"].get("2393", 0)),
    }
    boxes["4.7f"] = min(boxes["4.7e"], loss + (g.get("share_loss_cents") or 0))
    # a cost box with an income in it changes sides
    for a, b in (("4.3c", "4.5c"), ("4.5c", "4.3c")):
        if boxes[a] < 0:
            boxes[b] += -boxes[a]
            boxes[a] = 0
    return boxes, {"reserves": reserves, "rate": rate, "share_loss_kept": loss + (g.get("share_loss_cents") or 0) - boxes["4.7f"]}


def compute(book, fy):
    k2.need_company(book, "AB", "EK")
    fy = int(fy)
    frm, to = book.fy_range(fy)
    if int(to[:4]) < FIRST_YEAR:
        raise Refused("TOO_OLD", f"The fields of the tax return are known here from {FIRST_YEAR}.")
    g = given(book, fy)
    rows = k2.year(book, fy, g.get("goods"))
    if not rows["income_accounts"] and not rows["total"]:
        raise Refused("EMPTY_YEAR", f"The book has nothing posted in {fy}.")
    fields = {}
    for table, got, plus in ((k2.ASSETS, rows["assets"], 1), (k2.EQUITY + k2.LIABILITIES, rows["debts"], 1)):
        for key, _, field, _ in table:
            if got.get(key):
                fields[field] = fields.get(field, 0) + plus * got[key]
    for key, _, (pos, neg), _ in k2.INCOME:
        n = rows["income"].get(key, 0)
        if n:
            f = pos if n > 0 else neg
            fields[f] = fields.get(f, 0) + (-n if f in MINUS else n)
    res = rows["result"]
    fields["7450" if res >= 0 else "7550"] = abs(res)
    schedule = [{"box": box, "field": f, "label": label, "kr": fields[f]} for box, fs, label in SCHEDULE for f in fs.split() if fields.get(f)]
    raw, about = adjustments(book, fy, rows, g)
    byhand = g.get("boxes") or {}
    raw |= byhand
    kr_of = {b: abs(n) // 100 for b, n in raw.items()}  # öre are dropped, as the form says
    tax_kr = -(rows["income"].get("tax", 0) + rows["income"].get("other_tax", 0))
    kr_of["4.3a"] = max(0, tax_kr)
    if tax_kr < 0 and "4.5c" not in byhand:  # tax of an earlier year that came back is no income either
        kr_of["4.5c"] = kr_of.get("4.5c", 0) - tax_kr
    kr_of["4.1"], kr_of["4.2"] = max(0, res), max(0, -res)
    taxable = sum(sign * kr_of.get(b, 0) for b, _, sign, _ in ADJUST)
    lines = [{"box": b, "field": f, "sign": "+" if s > 0 else "-", "label": label, "kr": kr_of[b], **({"by_hand": True} if b in byhand else {})}
             for b, f, s, label in ADJUST if kr_of.get(b)]
    lines.append({"box": "4.15", "field": "7670", "sign": "+", "label": "Överskott", "kr": taxable} if taxable >= 0 else
                 {"box": "4.16", "field": "7770", "sign": "-", "label": "Underskott", "kr": -taxable})
    other = [{"box": b, "field": f, "label": label, "kr": kr_of[b]} for b, f, label in OTHER if kr_of.get(b)]
    base = max(0, taxable) // 10 * 10
    tax = base * 206 // 1000
    booked = kr_of["4.3a"]
    page1 = [{"box": "1.1", "field": "7104", "label": "Överskott av näringsverksamhet", "kr": taxable} if taxable >= 0 else
             {"box": "1.2", "field": "7114", "label": "Underskott av näringsverksamhet", "kr": -taxable}]
    if kr_of.get("4.21"):
        page1.append({"box": "1.4", "field": "7132", "label": "Underlag för särskild löneskatt på pensionskostnader", "kr": kr_of["4.21"]})
    asks = questions(book, fy, rows, g, about)
    ended = to < book.today()
    checks = [{"code": "YEAR_ENDED", "ok": ended, "text": "The year has ended." if ended else f"The year ends {to}: these are the figures as of today."},
              {"code": "BALANCED", "ok": rows["balanced"], "text": "Assets equal equity and debts." if rows["balanced"] else
               f"Assets and debts differ by {kr(rows['difference_cents'])}: correct the opening balances first."},
              {"code": "TAX_BOOKED", "ok": abs(booked - tax) <= 3, "booked_kr": booked, "tax_kr": tax, "text": f"The tax booked is {booked} kr, and the return gives {tax} kr."
               + ("" if abs(booked - tax) <= 3 else " Book the difference before the annual report is signed, or say why they differ.")}]
    return {"fiscal_year": fy, "date_from": frm, "date_to": to, "period": period(to), "page_1": page1, "schedule_INK2R": schedule, "adjustments_INK2S": lines,
            "information_INK2S": other, "taxable_kr": taxable, "tax_kr": tax, "tax_booked_kr": booked, "given": g, "ask_person": asks, "checks": checks,
            **({"share_losses_to_keep_kr": about["share_loss_kept"] // 100} if about["share_loss_kept"] else {}),
            "ready": not asks and all(c["ok"] for c in checks), "web_form": WEB_FORM}


def questions(book, fy, rows, g, about):
    """What only a person can answer, when the books say it matters."""
    out = []
    opened, unclosed = book.opening(fy)
    start = book.fy_range(fy)[0]
    prev = -sum(n for c, n in opened.items() if c in ("2091", "2098", "2099")) + unclosed
    lost = -opened.get("2099", 0) + unclosed < 0 or prev < 0
    if lost and g.get("loss_cents") is None:
        out.append({"key": "loss_cents", "code": "LOSS", "text": "The year before made a loss. How much loss is left in its tax return (box 1.2)? 0 if none."})
    funds = sum(n for c, n in opened.items() if c[:3] == "135" or "1800" <= c[:4] <= "1899" and c[:3] != "186")
    if funds > 0 and g.get("fund_value_cents") is None:
        out.append({"key": "fund_value_cents", "code": "FUNDS", "book_value_cents": funds, "text": f"The company held securities for {kr(funds)} when {start[:4]} began. What "
                    f"were its fund units worth on 1 January {start[:4]} (market value, in the bank's yearly statement)? 0.4 % of it is taxed. 0 if none were funds."})
    if any(rows["income_accounts"].get(c, 0) > 0 for c in SHARES) and g.get("share_loss_cents") is None:
        out.append({"key": "share_loss_cents", "code": "SHARE_LOSSES", "text": "Shares or fund units were sold with a gain. Are there losses on such from earlier years, "
                    "saved and not used? They lower the taxable gain. 0 if none."})
    if about["reserves"] > 0 and not about["rate"] and "4.6a" not in (g.get("boxes") or {}):
        out.append({"key": "boxes", "code": "RESERVE_RATE", "text": f"The company has periodiseringsfonder of {kr(about['reserves'])}: box 4.6a is that times "
                    "statslåneräntan on 30 November the year before, at least 0.5 %. The rate is not known here for the year: look it up at Skatteverket and set boxes={'4.6a': öre}."})
    for k, text in ANSWERS.items():
        if g.get(k) is None:
            out.append({"key": k, "code": k.upper(), "text": text + "? true or false."})
    return out


def base_items(book, fy):
    """What the tax return adds to the taxable result beyond the booked one, for the tax estimate of the year-end: [{what, amount_cents}].
    The costs and incomes by account (4.3c, 4.5c) and the loss left (4.14a) the estimate counts itself."""
    g = given(book, fy)
    try:
        rows = k2.year(book, fy, g.get("goods"))
    except Refused:
        return []  # an account without a row: the tax return says which
    auto, _ = adjustments(book, fy, rows, g)
    hand = g.get("boxes") or {}
    raw, out = auto | hand, []
    for b, _, sign, label in ADJUST:
        if b in OWN or b in ("4.7a", "4.7b", "4.7e", "4.7f"):
            continue
        n = raw.get(b, 0) - (auto[b] if b in ("4.3c", "4.5c", "4.14a") else 0)
        if n:
            out.append({"what": f"INK2 {b}: {label}", "amount_cents": sign * (n // 100 * 100)})
    shares = -raw["4.7a"] + raw["4.7b"] + raw["4.7e"] - raw["4.7f"]
    if shares:
        out.append({"what": "INK2 4.7: the taxable result on shares and fund units against the booked", "amount_cents": shares})
    return out


# --- the files ----------------------------------------------------------------------------------------------

def sru(book, fy, now=None):
    """(zip with INFO.SRU and BLANKETTER.SRU, its name): what Skatteverket's Filöverföring takes, in ISO 8859-1."""
    r = compute(book, fy)
    s = book.settings()
    org = re.sub(r"\D", "", s["org_number"])
    lacking = [k for k in ("company_name", "postal_code", "city") if not s[k].strip()] + ([] if len(org) == 10 else ["org_number"])
    if lacking:
        raise Refused("SETTINGS_MISSING", f"The file needs the company's {', '.join(lacking)} (manage_book_settings).")
    org, now = "16" + org, now or datetime.now()
    day, clock, text = now.strftime("%Y%m%d"), now.strftime("%H%M%S"), lambda v: re.sub(r"\s+", " ", v.replace("#", "")).strip()[:250]
    info = ["#DATABESKRIVNING_START", "#PRODUKT SRU", f"#SKAPAD {day} {clock}", "#PROGRAM AgentBook", "#FILNAMN BLANKETTER.SRU", "#DATABESKRIVNING_SLUT", "#MEDIELEV_START",
            f"#ORGNR {org}", f"#NAMN {text(s['company_name'])}", *([f"#ADRESS {text(s['address'])}"] if s["address"].strip() else []),
            f"#POSTNR {re.sub(r'[^0-9]', '', s['postal_code'])}", f"#POSTORT {text(s['city'])}", *([f"#EMAIL {text(s['invoice_email'])}"] if s["invoice_email"] else []),
            *([f"#TELEFON {text(s['phone'])[:15]}"] if s["phone"].strip() else []), "#MEDIELEV_SLUT"]
    dates = [("7011", r["date_from"].replace("-", "")), ("7012", r["date_to"].replace("-", ""))]
    ticks = [(yes if r["given"][k] else no, "X") for k, yes, no in (("assisted", "8040", "8041"), ("audited", "8044", "8045")) if r["given"].get(k) is not None]
    forms = []
    for name, vals in (("INK2", [(x["field"], x["kr"]) for x in r["page_1"]]), ("INK2R", [(x["field"], x["kr"]) for x in r["schedule_INK2R"]]),
                       ("INK2S", [(x["field"], x["kr"]) for x in r["adjustments_INK2S"] + r["information_INK2S"]] + ticks)):
        forms += [f"#BLANKETT {name}-{r['period']}", f"#IDENTITET {org} {day} {clock}", f"#NAMN {text(s['company_name'])}",
                  *(f"#UPPGIFT {f} {v}" for f, v in dates + vals), "#BLANKETTSLUT"]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, rows in (("INFO.SRU", info), ("BLANKETTER.SRU", [*forms, "#FIL_SLUT"])):
            z.writestr(name, ("\r\n".join(rows) + "\r\n").encode("iso-8859-1", "replace"))
    return out.getvalue(), f"INK2_{org[2:]}_{r['period']}.zip"
