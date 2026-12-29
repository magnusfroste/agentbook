"use strict";
// AgentBook — the person's page. Everything shown is built with textContent: nothing from the books
// is ever put on the page as HTML.
(() => {
  const root = document.getElementById("app");
  const LANG = document.documentElement.lang === "sv" ? "sv" : "en";
  const L = {
    sv: {
      invoices: "Fakturor", customers: "Kunder", customer: "Kund", newInvoice: "Ny faktura", newCustomer: "Ny kund",
      invNo: "Nr", invDate: "Fakturadatum", dueDate: "Förfaller", total: "Belopp", left: "Kvar", unpaid: "Obetalda",
      overdueTab: "Förfallna", paidTab: "Betalda", toSend: "Att skicka", creditTab: "Kreditfakturor",
      st: { draft: "utkast", unpaid: "obetald", partly_paid: "delbetald", paid: "betald", overdue: "förfallen", credited: "krediterad", credit_note: "kreditfaktura" },
      waitingSend: "väntar på att skickas", sentOn: "skickad", notSent: "ej skickad", receivables: "Kundfordringar", overdueN: "förfallna",
      issue: "Utfärda", confirmIssue: "Utfärda fakturan? Den får nästa nummer, bokförs och kan sedan bara krediteras.",
      edit: "Redigera", preview: "Förhandsgranska PDF", openPdf: "Öppna PDF", sendDots: "Skicka…", sendNow: "Skicka nu",
      markSent: "Markera skickad", markSentPrompt: "Hur skickades den? (t.ex. eget mejl, post)", pay: "Registrera betalning…",
      payPrompt: "Belopp i kronor:", payDate: "Betaldatum (ÅÅÅÅ-MM-DD):", creditAll: "Kreditera hela…",
      creditPrompt: "Varför krediteras fakturan? (står på kreditfakturan)", prepared: "Förberett mejl", preparedBy: "förberett av",
      cancelSend: "Avbryt utskick", to: "Till", cc: "Kopia", subject: "Ämne", message: "Meddelande", sentOk: "Skickat.",
      noMail: "E-post är inte inställd för boken (SMTP_URL). Öppna PDF:en, skicka den själv och markera den skickad.",
      payments: "Betalningar", sends: "Utskick", qty: "Antal", unit: "Enhet", price: "À-pris kr", vatRate: "Moms",
      addLine: "+ Rad", netEx: "Summa exkl. moms", toPayT: "Att betala", creditsInv: "Krediterar", creditNotes: "Kreditfakturor",
      yourRef: "Er referens", ourRef: "Vår referens", delivery: "Leveransdatum", note: "Text på fakturan", treatment: "Momsbehandling",
      ocr: "OCR", reminder: "påminnelse", email: "E-post", address: "Adress", postal: "Postnummer", city: "Ort", country: "Land",
      contact: "Kontaktperson", terms: "Betalningsvillkor (dagar)", language: "Språk", vatNo: "Momsreg.nr", openAmt: "Att få",
      invoicing: "Fakturering", invoicingHint: "Uppgifterna som står på varje faktura.", fskatt: "Godkänd för F-skatt",
      seat: "Styrelsens säte", bankgiro: "Bankgiro", plusgiro: "Plusgiro", iban: "IBAN", bic: "BIC", invEmail: "Fakturamejl (svar och kopia)",
      phone: "Telefon", web: "Webbplats", termsDays: "Betalningsvillkor (dagar)", lateInt: "Dröjsmålsränta (text)",
      startNo: "Första fakturanummer",
      remDays: "Påminnelser (dagar efter förfallodag)", mailOn: "E-post skickas via", mailOff: "E-post är inte inställd (SMTP_URL saknas)",
      treat: { domestic: "Sverige, moms", eu_services: "Tjänster till företag i EU", eu_goods: "Varor till företag i EU", export_goods: "Varor utanför EU", export_services: "Tjänster utanför Sverige", construction_reverse_charge: "Byggtjänster, omvänd moms" },
      overview: "Översikt", entries: "Verifikationer", ledger: "Huvudbok", reports: "Rapporter", vat: "Moms",
      periods: "Perioder", accounts: "Kontoplan", settings: "Inställningar", fy: "Räkenskapsår",
      result: "Årets resultat", cash: "Kassa och bank", vatPeriod: "Moms för perioden", drafts: "Utkast som väntar",
      toPay: "att betala", toGet: "att få tillbaka", attention: "Behöver uppmärksamhet", allGood: "Inget behöver göras just nu.",
      deadlines: "Kommande deadlines", waiting: "Väntar på dig", waitingHint: "agentens bokningar som utkast",
      recent: "Senaste verifikationer", none: "Inget här ännu.", post: "Bokför", del: "Ta bort", show: "Visa",
      voucher: "Ver", date: "Datum", text: "Text", amount: "Belopp", docs: "Underlag", status: "Status",
      draft: "utkast", posted: "bokförd", search: "Sök text eller referens", all: "Alla", onlyDrafts: "Utkast",
      onlyPosted: "Bokförda", withoutDocs: "Utan underlag", account: "Konto", debit: "Debet", credit: "Kredit",
      paper: {
        ink: "Inkomstdeklaration 2", over: "Överskott", under: "Underskott", tax: "Bolagsskatt", booked: "bokförd skatt", kr: "kr", byHand: "satt för hand", copy: "Kopiera", copied: "Kopierat", minus: "avdrag",
        how: "Så här ser blanketten ut ifylld. Logga in i e-tjänsten Inkomstdeklaration 2, 3 och 4 hos Skatteverket, fyll i samma rutor och skriv under med BankID. Kopiera ett belopp genom att klicka på det, eller låt en agent fylla i åt dig i en webbläsare där du är inloggad. Rutor som inte visas lämnas tomma.",
        preview: "Beloppen kan ändras tills bokslutet är klart och frågorna är besvarade.", service: "Till e-tjänsten, via Skatteverkets sida", copyAll: "Kopiera alla rutor", files: "Skicka som filer i stället",
        parts: { page_1: "Sida 1: Inkomstdeklaration 2", balance: "Räkenskapsschema (INK2R): balansräkning", income: "Räkenskapsschema (INK2R): resultaträkning", adjust: "Skattemässiga justeringar (INK2S)", info: "Övriga uppgifter (INK2S)" },
        ticks: { assisted: "Uppdragstagare har biträtt vid upprättandet av årsredovisningen", audited: "Årsredovisningen har varit föremål för revision" },
        sru: "Ladda ner filerna till Skatteverket", sruHint: "En zip med två filer. Packa upp den, prova filerna i testfunktionen på skatteverket.se/filoverforing, skicka dem där och skriv under på Mina sidor. Inget skickas härifrån.",
        asks: { LOSS: "Hur stort underskott finns kvar från förra deklarationen (ruta 1.2)? 0 om inget.", FUNDS: "Vad var bolagets fondandelar värda den 1 januari (marknadsvärde, i bankens årsbesked)? 0,4 % av det beskattas. 0 om det inte var fonder.",
          SHARE_LOSSES: "Finns det sparade förluster på aktier eller fonder från tidigare år? De minskar den skattepliktiga vinsten. 0 om inga.", RESERVE_RATE: "Schablonintäkten på periodiseringsfonder (ruta 4.6a) saknar räntesats för året.",
          ASSISTED: "Har en redovisningskonsult hjälpt till med årsredovisningen?", AUDITED: "Har årsredovisningen reviderats?" }, answered: "Svar", yes: "Ja", no: "Nej", save: "Spara",
        ar: "Årsredovisning (K2)", draft: "Utkast", ready: "Klar att skriva under", left: "Kvar att göra", open: "Öppna som PDF", certified: "Exemplar till Bolagsverket", industry: "Bransch", pick: "Välj bransch",
        industryHint: "Branschen avgör vilka block som föreslås. Agenten kan skriva texterna, du bestämmer.", req: "Krävs", ask: "Fråga", sug: "Föreslås", own: "Eget", opt: "Valbart", more: "Fler block", none: "Finns inte",
        figures: "Nyckeltal utöver de tre som alltid är med", sugFig: "föreslås", ideas: "Egna nyckeltal som brukar passa: ", people: "Medelantal anställda", dividend: "Utdelning som föreslås (kr)", place: "Ort", signed: "Underskriftsdag",
        agm: "Årsstämmans dag", signers: "Vem skriver under: namn, roll. En per rad.", years: "Tidigare år i flerårsöversikten", sales: "Nettoomsättning", result: "Resultat efter finansiella poster", solid: "Soliditet %",
        details: "Uppgifter och underskrifter", below: "fyll i nedan", starting: "Använd förslaget", add: "Ta med", notK2: "Den här delen gäller aktiebolag.",
        lack: { registered_office: "Bolagets säte saknas (Inställningar).", company: "Bolagets namn eller organisationsnummer saknas (Inställningar).", previous: "Förra årets resultaträkning finns inte i boken. Agenten kan lägga in den.",
          signers: "Vem som skriver under.", balance: "Balansräkningen går inte ihop.", year_ended: "Året är inte slut.", year_end: "Bokslutet är inte klart.", sign_date: "Underskriftsdagen ligger före årets slut.", years: (y) => y + " i flerårsöversikten.",
          block: (t, asked) => t + (asked ? ": svara ja eller nej." : ": text saknas.") },
      },
      vatPer: ["Varje månad", "Varje kvartal", "En gång om året", "Inte momsregistrerat"], lang: "Språk", langAuto: "Som webbläsaren",
      pack: { title: "Bokföringspaket", hint: "det här kör boken", country: "Land", se: "Sverige", chart: "Kontoplan", counts: (p) => p.accounts + " konton, " + p.accounts_active + " aktiva" + (p.accounts_added ? ", " + p.accounts_added + " egna eller importerade" : "") + (p.accounts_kept ? ", " + p.accounts_kept + " kvar från BAS 2024" : ""),
        templates: "Konteringsmallar", vat: "Momsdeklaration", tax: "Inkomstdeklaration", report: "Årsredovisning", file: "Filformat", who: "Datum och regler från", currency: "Valuta",
        note: "Boken är byggd för svenska regler. Fler länder finns inte än, men skulle bli egna paket. Språket ändrar bara sidan: konton, blanketter och årsredovisning är på svenska." },
      ye: {
        title: "Bokslut", done: "Året är klart.", confirm: "Kontrollerat", book: "Bokför", loss: "Underskott kvar från förra deklarationen (kr, 0 om inget)", use: "Räkna om",
        waits: "Väntar på stegen före.", closeNow: "Stäng", tax: "Så räknas skatten",
        name: { year_ended: "Året är slut", no_drafts: "Inga utkast kvar", expenses_booked: "Utläggen är bokförda", invoices_issued: "Fakturorna är utfärdade", bank_rows_booked: "Kontoutdraget är bokfört", plans_booked: "Periodiseringar och avskrivningar är bokförda",
          documents: "Underlag finns", balances_agree: "Saldona stämmer", accruals: "Allt som hör till året är med", vat_settled: "Momsen är avräknad",
          tax: "Skatt på årets resultat", result_to_equity: "Årets resultat till eget kapital", months_closed: "Månaderna är stängda",
          next_year_opened: "Nya året är öppnat", filings: "Deklarationer och årsredovisning" },
        text: {
          year_ended: { wait: (s, c) => "Året slutar " + c.date_to + ". Bokslutet bokförs efter det. Beloppen nedan gäller i dag." },
          no_drafts: { todo: (s) => s.count + " utkast är daterade i året. Bokför eller ta bort dem under Verifikationer." },
          expenses_booked: { todo: (s) => s.unreported + " utlägg finns inte i någon rapport och " + s.to_approve + " rapporter väntar på godkännande, under Utlägg." },
          invoices_issued: { todo: (s) => s.count + " fakturautkast är daterade i året. Utfärda eller ta bort dem under Fakturor." },
          bank_rows_booked: { todo: (s) => s.count + " rader på kontoutdraget är inte bokförda. De finns under Bank." },
          plans_booked: { todo: (s) => s.count + " delar är inte bokförda. Bokför dem under Perioder." },
          documents: { ask: (s) => [s.count ? s.count + " verifikationer saknar underlag" : "", s.receipts_missing ? s.receipts_missing + " utlägg saknar kvitto" : ""].filter(Boolean).join(" och ") + ". Leta upp dem, eller markera som kontrollerat om de inte finns.",
            done: (s) => s.receipts_missing || s.count ? [s.count ? s.count + " verifikationer saknar underlag" : "", s.receipts_missing ? s.receipts_missing + " utlägg saknar kvitto" : ""].filter(Boolean).join(" och ") + "." : "" },
          balances_agree: { ask: () => "Stämmer banken och skattekontot med utdragen på årets sista dag?" },
          accruals: { ask: (s) => "Saknas något som hör till året: leverantörsfakturor, förutbetalda kostnader eller intäkter, lager, räntor?" + (s.depreciation_missing ? " Det finns anläggningstillgångar men inga avskrivningar är bokförda." : "")
            + (s.maybe ? " Kan gälla även nästa år: " + s.maybe.map((x) => x.voucher + " " + x.what + ", " + money(x.amount_cents) + " kr").join(" · ") + "." : "") },
          vat_settled: { none: () => "Företaget är inte momsregistrerat.", todo: (s) => (s.incomplete ? "Momsrapporten är inte komplett för " + s.incomplete.join(", ") + ". Läs varningarna under Moms." : "Momsen flyttas till 2650 i hela kronor.") },
          tax: { none: () => "Ingen bolagsskatt räknas ut för den här bolagsformen.",
            ask: (s) => "Böckerna visar " + money(s.previous_loss_cents) + " kr i förlust från tidigare. Ange det underskott som finns kvar enligt senaste inkomstdeklarationen, så räknas skatten rätt.",
            todo: (s) => "Skatten är en uppskattning från bokföringen: " + money(s.estimate.tax_cents) + " kr, 20,6 % av " + money(s.estimate.taxable_cents) + " kr. Deklarationen avgör. Ska något sättas av till periodiseringsfond bokförs det först.",
            wait: (s) => "Uppskattas till " + money(s.estimate.tax_cents) + " kr.", done: (s) => (s.booked_cents ? money(s.booked_cents) + " kr är bokfört." : "Ingen skatt: det finns ingen skattepliktig vinst i bokföringen.") },
          result_to_equity: { ask: (s) => "Resultatet är " + money(s.result_cents) + " kr. Vart det förs beror på bolagsformen och, i ett handelsbolag, på delägarna.",
            todo: (s) => "Årets sista post: resultatet " + money(s.result_cents) + " kr förs till eget kapital.", wait: (s) => "Resultatet är " + money(s.result_cents) + " kr.", done: (s) => money(s.result_cents) + " kr är fört till eget kapital." },
          months_closed: { todo: (s) => s.open_months.length + " månader är öppna. De stängs i ordning.", wait: (s) => s.open_months.length + " månader är öppna." },
          next_year_opened: { todo: () => "Förra årets resultat lämnar kontot, så att det är tomt för det nya året." },
          filings: { ask: (s) => s.deadlines.map((d) => d.label + " senast " + d.due_date).join(" · ") },
        },
      },
      openingPage: "Ingående balans", obWhere: "Kommer från", obAccounts: "Ingående balans per konto", obYears: "Alla år",
      obNoMeet: (y, b, d) => y + " stänger inte med det som " + b + " öppnar med i boken, så inget importeras. Skillnad på " + d + ". Något saknas i filen, eller så öppnade boken med andra belopp. Saknas åren emellan importerar du dem först, senaste året först.",
      obAgainst: "mot",
      expWarn: [["No receipt", "Kvitto saknas. Utan kvitto går varken kostnaden eller momsen att dra av."],
        ["Representation needs", "Representation: skriv vilka som deltog och varför. Skatteverket frågar efter det."],
        ["Representation: input VAT", "Representation: momsen får bara dras av inom Skatteverkets gräns per person och tillfälle. Kontrollera momsen före godkännande."],
        ["The supplier charged VAT", "Säljaren har lagt på moms fast bolaget ska redovisa den själv. Den bokas som kostnad på 6991 och dras inte av. Ge säljaren bolagets momsnummer så kommer nästa faktura utan moms."]], obStated: "Enligt filen", obDiff: "Skillnad",
      obKind: { stored: "bokens start", derived: "utgående balans", missing: "saknas", none: "börjar på noll" },
      obAgrees: "stämmer med", obDiffers: "skiljer sig från", obNoCompare: "inget att jämföra med", obNotClosed: "Tidigare års resultat, inte fört till eget kapital",
      obHint: "Bokens första år har en lagrad ingående balans. Varje senare år öppnar med det som året före stängde med, så en rättelse följer med framåt. För att lägga till ett tidigare år importerar du dess SIE-fil under Inställningar: det går om året stänger med exakt det som boken öppnar med.",
      obMissing: "Året har verifikationer men ingen ingående balans. Importera årets SIE-fil igen.",
      obMeets: "Året stänger med det som boken öppnar med. Bokens start flyttas till", obBlocked: "Kan inte importeras:",
      revCharge: "omvänd moms", revChargeVat: "moms som bolaget redovisar", foreignVat: "utländsk moms, kostnad",
      balance: "Saldo", opening: "Ingående", closing: "Utgående", movement: "Period", sum: "Summa",
      income: "Resultaträkning", balanceSheet: "Balansräkning", trial: "Råbalans", from: "Från", to: "Till",
      asOf: "Per", assets: "Tillgångar", eqLiab: "Eget kapital och skulder", operating: "Rörelseresultat",
      afterFin: "Resultat efter finansiella poster", beforeTax: "Resultat före skatt", net: "Årets resultat",
      balanced: "Balansräkningen balanserar.", notBalanced: "Balansräkningen balanserar inte — skillnad",
      box: "Ruta", showAll: "Visa alla rutor", net49: "Moms att betala / få tillbaka", filed: "inlämnad",
      overdue: "försenad", dueSoon: "snart", upcoming: "kommande", markFiled: "Markera inlämnad",
      refPrompt: "Skatteverkets referens / kvittensnummer (frivilligt):", datePrompt: "Inlämnad datum (ÅÅÅÅ-MM-DD):",
      unmapped: "Momskonton som rört sig men inte hör till någon ruta — beloppen saknas i deklarationen:",
      month: "Månad", open: "öppen", closed: "stängd", close: "Stäng…", reopen: "Öppna igen", closeMonth: "Stäng månaden",
      reopenPrompt: "Varför öppnas månaden igen? (sparas i historiken)", checklist: "Checklista inför stängning",
      ready: "Klar att stänga.", notReady: "Inte klar att stänga:", code: "Konto", name: "Namn", type: "Typ",
      active: "Aktiv", inactive: "Inaktiv", keptAccount: "från BAS 2024, kvar för att boken använder det", includeInactive: "Visa hela BAS-kontoplanen", activate: "Aktivera",
      deactivate: "Inaktivera", save: "Spara", saved: "Sparat.", company: "Företagsnamn", orgnr: "Organisationsnummer",
      legal: "Bolagsform", vatp: "Momsperiod", euTrade: "Köper eller säljer från/till andra EU-länder, t.ex. en molntjänst (styr datum för helårsmoms)", yes: "Ja", no: "Nej", startMonth: "Räkenskapsårets första månad", tz: "Tidszon",
      agentPosting: "Agentens bokningar", direct: "Bokförs direkt", asDraft: "Blir utkast som du bokför",
      sieImport: "Importera SIE-fil", sieImportHint: "Från Fortnox, Visma, Bokio m.fl. — kontoplan, ingående balanser och verifikationer. Du ser först vad som skulle hända.",
      empty: { title: "Töm boken", hint: "kreativt läge", text: "Tar bort allt som är inlagt: verifikationer, ingående balans, fakturor, utlägg, kontoutdrag, periodiseringar och filer. Företagsuppgifter, inställningar, kontoplan, mallar, agentnycklar och historik ligger kvar.",
        btn: "Töm boken…", ask: (l) => "Tömma boken? Det går inte att ångra.\n\nDet här försvinner: " + l + ".", nothing: "Boken är redan tom.", done: "Boken är tömd",
        kinds: { entries: "verifikationer", invoices: "fakturor", customers: "kunder", expenses: "utlägg", expense_reports: "utläggsrapporter", expense_people: "personer", bank_statements: "kontoutdrag", plans: "periodiseringar", periods: "stängda månader", files: "filer", filings: "inlämnade deklarationer" } },
      sieExport: "Exportera SIE 4", sieExportHint: "Hela året för revisorn eller nästa system.", download: "Ladda ner",
      importNow: "Importera", history: "Historik", templates: "Konteringsmallar", uses: "användningar",
      lines: "Rader", documents: "Underlag", createdBy: "Skapad av", postedBy: "Bokförd av", reference: "Referens",
      reverses: "Rättar", reversedBy: "Rättad av", correct: "Rätta (spegelverifikation)…",
      voidPrompt: "Varför rättas verifikationen? Den finns kvar; en spegelverifikation daterad i dag tar ut den.",
      confirmDelete: "Ta bort utkastet?", confirmPost: "Bokför utkastet? Bokfört kan inte ändras, bara rättas.",
      error: "Det gick inte", closeX: "Stäng", noDocs: "Inget underlag bifogat.",
      fl: { tab: "Filer", add: "Lägg till fil", addMany: "Lägg till filer", none: "Inga filer ännu. Skicka kvittot till agenten i chatten, eller lägg till det här.", hint: "Originalen, som de kom in",
        name: "Namn", size: "Storlek", used: "Hör till", unused: "Inte använd", loose: "Bara de som inte hör till något", came: "Kom in", del: "Ta bort", confirmDel: "Ta bort filen ur boken?",
        here: "Filen fanns redan i boken", zip: "Årsarkiv", zipHint: "En zip med SIE-filen, alla kvitton namngivna efter verifikation, register och rapporter. Spara den tillsammans med bokslutet.",
        what: { verification: "", expense: "utlägg", bank_statement: "kontoutdrag", plan: "periodisering" },
        err: { BAD_FILE: "Filtypen går inte att spara här. PDF, bilder, kalkylark och textfiler går bra.", TOO_LARGE: "Filen är större än 20 MB.", EMPTY_FILE: "Filen är tom.", FILE_IN_USE: "Filen är underlag för något bokfört och kan inte tas bort.",
          DUPLICATE: "Filen är redan kvitto på ett annat utlägg.", DISK_FULL: "Disken är nästan full. Ingenting sparades." } }, removed: "borttaget",
      newestTop: "Nyast överst", oldestTop: "Äldst överst", sortBy: "Sortering",
      page: "Sida", prev: "Föregående", next: "Nästa", byAgent: "agent", byPerson: "du", bySie: "SIE-import",
      agentCol: "Agent", agents: "Agenter", connectTitle: "Anslut en agent", connectHint: "Alla agenter som talar MCP: Hermes, Claude Code, Cursor och andra.",
      step1: "1. Adressen", step2: "2. En nyckel för agenten", step3: "3. Lägg in den i agenten",
      agentName: "Agentens namn", agentNamePh: "t.ex. claude eller hermes-anna", makeKey: "Skapa nyckel",
      keyOnce: "Kopiera nyckeln nu. Den sparas bara som ett fingeravtryck och kan inte visas igen.", copy: "Kopiera", copied: "Kopierat.",
      keyPh: "<nyckel>", withAccess: "Agenter med åtkomst", source: "Nyckel", lastUsed: "Senast använd", never: "aldrig",
      byOperator: "från driften (MCP_KEYS)", madeHere: "skapad här", revoke: "Spärra", confirmRevoke: "Spärra nyckeln för {n}? Agenten når inte boken längre.",
      revoked: "Spärrad.", operatorNote: "Nycklar från driften ändras under Environment i AgentHotel.",
      rulesTitle: "Vad agenten får göra", rulesKey: "Nyckeln når bara den här boken, inget annat på servern.",
      rulesDirect: "Agentens bokningar bokförs direkt.", rulesDraft: "Agentens bokningar blir utkast som du bokför, och den kan inte utfärda fakturor.",
      unlockedTitle: "Driften har dessutom gett agenter rätt att:",
      unlockedHint: "Det styrs av AGENT_UNLOCK i AgentHotel, inte här.",
      locks: { agent_posting: "ändra om agentens bokningar bokförs direkt", approvals: "ändra hur du godkänner", invoice_sending: "ändra vem som skickar fakturamejl",
        expense_approval: "ändra vem som godkänner utlägg", plan_approval: "ändra vem som godkänner periodiseringar", mileage_rates: "sätta milersättningen", reopen_month: "öppna en stängd månad",
        agent_keys: "skapa och spärra nycklar för andra agenter" },
      ap: { title: "Godkännanden", hint: "hur du säger ja till det som väntar på dig", all: "Så godkänner du", same: (t) => "Som ovan (" + t + ")",
        m: { chat: "I chatten med agenten", person: "Här på sidan", agent: "Agenten själv" },
        text: { chat: "Agenten visar vad det gäller och frågar. Du svarar i chatten och ditt svar sparas. Du kan alltid godkänna på sidan också.", person: "Det väntar här på sidan tills du godkänner. Passar när flera lägger in och någon annan godkänner.", agent: "Agenten godkänner utan att fråga dig." },
        k: { expense_approval: "Utläggsrapporter", plan_approval: "Periodiseringar och avskrivningar", invoice_sending: "Fakturamejl" }, except: "Undantag",
        rest: "Utkast från agenten och att öppna en stängd månad kräver alltid ditt ja.",
        creative: "Kreativt läge är på: agenten godkänner, bokför och skickar själv, utan att fråga dig. Valen här gäller när läget är avstängt.", log: "Svar i chatten", logHint: "sparas och kan inte ändras", yes: "ja", no: "nej", via: "via", none: "Inga svar ännu.",
        rule: (k, m) => k + ": " + { chat: "du svarar i chatten", person: "du godkänner på sidan", agent: "agenten själv" }[m] + "." },
      rulesChange: "Du ändrar det under Inställningar.", rulesTools: "verktyg över MCP", testIt: "Testa",
      switchBook: "Byt bolag", otherBooks: "Bolag du har öppnat här",
      monthCheck: {
        month_ended: ["Månaden är slut", "Månaden stängs efter sin sista dag."], previous_month_closed: ["Månaden före är stängd", "Månader stängs i ordning."],
        no_drafts: ["Inga utkast kvar", "Bokför eller ta bort utkasten under Verifikationer."], balanced: ["Debet och kredit är lika", "Debet och kredit skiljer sig."],
        voucher_series_unbroken: ["Obruten nummerserie", "Det saknas nummer i serien."], documents_attached: ["Underlag finns", "Verifikationer saknar underlag eller utlägg saknar kvitto."],
        bank_rows_booked: ["Kontoutdraget är bokfört", "Rader på kontoutdraget är inte bokförda, under Bank."],
        expenses_booked: ["Utläggen är bokförda", "Utlägg från månaden väntar på att redovisas eller godkännas. Stänger du nu bokförs de i en senare månad."],
        invoices_issued: ["Fakturorna är utfärdade", "Det finns fakturautkast daterade i månaden. Utfärda eller ta bort dem, annars behöver de ett senare datum."],
        vat_period_ends: ["En momsperiod slutar med månaden", ""],
        bank_agrees: ["Boken och banken stämmer", (x) => stmtText(x)], tax_account_agrees: ["Skattekontot stämmer", (x) => stmtText(x)],
        receivables_known: ["Kundfordringarna är aktuella", (x) => itemText(x)], payables_known: ["Leverantörsskulderna är aktuella", (x) => itemText(x)],
        usual_costs: ["Det som brukar komma varje månad är med", (x) => "Saknas den här månaden: " + x.missing.map((u) => u.what + " (" + u.account_code + ", ungefär " + money(u.usual_cents) + " kr)").join(" · ") + ". Kommer fakturan senare kan agenten boka den som upplupen."],
        plans_booked: ["Periodiseringar och avskrivningar är bokförda", (x) => "Månadens delar är inte bokförda: " + [...new Set(x.parts.map((q) => q.name))].join(", ") + "."],
        accruals: ["Inget som hör till andra månader", (x) => [
          x.spread ? "Kan gälla flera månader: " + x.spread.map((i) => i.voucher + " " + i.what + ", " + money(i.amount_cents) + " kr").join(" · ") + "." : "",
          x.belongs_here ? "Bokfört senare men kan höra hit: " + x.belongs_here.map((i) => i.voucher + " " + i.what + ", " + money(i.amount_cents) + " kr").join(" · ") + "." : "",
          x.set_aside ? "Ligger på balanskonto utan plan: " + x.set_aside.map((i) => (i.voucher || L.ckOpening) + ", " + money(i.amount_cents) + " kr på " + i.account_code).join(" · ") + ". Be agenten göra en plan, så kommer det tillbaka rätt månad." : "",
          x.vat_ahead ? "Moms avdragen innan fakturan har kommit: " + x.vat_ahead.map((i) => i.voucher + ", " + money(i.amount_cents) + " kr").join(" · ") + "." : "",
          x.to_approve ? x.to_approve + " planer väntar på ditt godkännande." : ""].filter(Boolean).join(" ")],
        depreciation: ["Avskrivningar", (x) => "Tillgångar utan avskrivningsplan: " + x.assets.map((a) => a.account_code + " " + a.account_name + ", " + money(a.value_cents) + " kr").join(" · ") + ". Bestäm hur länge de används, senast vid bokslutet."],
      },
      ckNone: (a) => a.account_code + ": inget kontoutdrag till månadens slut" + (a.statement_until ? " (det senaste slutar " + a.statement_until + ")" : "") + ". Boken har " + money(a.book_cents) + " kr.",
      ckOff: (a) => a.account_code + ": boken har " + money(a.book_cents) + " kr och utdraget " + money(a.statement_cents) + " kr" + (a.unbooked_rows ? ", " + a.unbooked_rows + " rader är inte bokförda" : "") + ".",
      ckItems: "Titta på: ", ckOpening: "ingående balans", ckNothing: "betalning utan faktura", lookTitle: "Går att stänga. Det som är markerat med ! är inte klart: rätta det, fråga, eller stäng ändå.",
      bookParts: "Bokför månadens delar", monthReport: "Månad", printIt: "Skriv ut", preliminary: "Preliminär: månaden är inte stängd.",
      mr: { month: "Månaden", previous_month: "Månaden före", same_month_last_year: "Samma månad i fjol", year_to_date: "Året hittills", last_year_to_date: "I fjol till samma tid",
        changes: "Störst skillnad mot det vanliga", changesHint: (n) => n === 1 ? "mot månaden före" : "mot snittet av " + n + " månader före", usual: "Brukar vara", now: "Nu", diff: "Skillnad", position: "Ställning", open: "Inte klart",
        margin: "Rörelsemarginal", none: "Inget konto avviker mer än 500 kr.",
        pos: { bank_and_cash: "Bank och kassa", tax_account: "Skattekonto", customers_owe: "Kunderna är skyldiga", suppliers_owed: "Skuld till leverantörer", vat_to_pay: "Moms att betala",
          paid_ahead: "Förutbetalt", accrued_and_received_ahead: "Upplupet och förskott" },
        rows: {} },
      pl: { title: "Periodiseringar och avskrivningar", hint: "bokförs månad för månad", add: "Ny plan…", name: "Vad det är", total: "Belopp", months: "Månader", per: "Per månad", left: "Kvar", start: "Första månaden",
        kind: { prepaid_cost: "Förutbetald kostnad", prepaid_income: "Förutbetald intäkt", accrued_cost: "Upplupen kostnad", accrued_income: "Upplupen intäkt", depreciation: "Avskrivning" },
        status: { proposed: "att godkänna", active: "pågår", done: "klar", stopped: "avslutad" }, period: "Tid", accounts: "Konton", source: "Bygger på", note: "Så är det räknat",
        moved: (p) => money(p.total_cents) + " kr flyttas först från " + p.result_account + " till " + p.balance_account + ", för hela beloppet är bokfört på en gång.",
        catches: (p) => p.catches_up.months + " månader är redan stängda. Deras del, " + money(p.catches_up.amount_cents) + " kr, bokförs samlat i " + monthName(p.catches_up.booked_in) + "."
          + (p.catches_up.earlier_years_cents ? " " + money(p.catches_up.earlier_years_cents) + " kr av det hör till ett tidigare år." : ""),
        turned: (p) => "Vänds i " + monthName(p.turned_back_in) + ", när fakturan väntas.", gone: "Verifikationen planen bygger på är rättad. Avsluta planen och rätta det den har bokfört.",
        approve: "Godkänn", approveAsk: "Godkänna planen? Delarna bokförs sedan månad för månad utan fler frågor.", decline: "Neka", declineAsk: "Varför? (agenten ser det i historiken)",
        book: "Bokför det som är dags", stop: "Avsluta…", stopAsk: "Varför avslutas planen?", restAsk: (n) => money(n) + " kr är kvar. OK tar det som kostnad eller intäkt nu. Avbryt låter det ligga kvar på balanskontot, till exempel för en tillgång som är såld.",
        entries: "Bokfört", part: { move: "Flyttad till balansräkningen", part: "Månadens del", reverse: "Vänd" }, nothing: "Inget bokfört än.", voucher: "Verifikation (t.ex. A12)", voucherHint: "Fakturan eller köpet. Belopp och konto hämtas därifrån.",
        amount: "Belopp utan moms, kr (tomt = verifikationens)", acc: "Kostnads- eller intäktskonto (tomt = verifikationens)", make: "Skapa plan",
        empty: "Inga planer ännu. En årsförsäkring, en faktura som gäller flera månader eller en dator som ska skrivas av: be agenten föreslå en plan, så godkänner du den en gång." },
      vatWarn: {
        NOT_BOOKED_YET: (w) => "Rapporten visar bara det som är bokfört. " + [
          w.expenses ? w.expenses + " utlägg väntar på att redovisas eller godkännas (" + money(w.input_vat_cents) + " kr moms att dra av" + (w.reverse_charge_vat_cents ? ", " + money(w.reverse_charge_vat_cents) + " kr omvänd moms" : "") + ")." : "",
          w.invoice_drafts ? w.invoice_drafts + " fakturautkast är inte utfärdade (" + money(w.output_vat_cents) + " kr moms)." : ""].filter(Boolean).join(" ") + " Bokför dem eller ta bort dem innan du deklarerar.",
        REVERSE_CHARGE_WITHOUT_BASE: "Ruta 30–32 har moms men ruta 20–24 är tom: inköpet ligger på ett konto som ingen ruta läser. Låt kostnaden stå kvar och bokför underlaget också: debet 4535 tjänst från EU (4531 utanför EU, 4515 varor från EU), kredit 4599. Deklarationen saknar belopp.",
        REVERSE_CHARGE_BASE_MISMATCH: "Momsen i ruta 30–32 stämmer inte med inköpen i ruta 20–24: en del av ett inköp eller dess moms ligger på ett konto som ingen ruta läser.",
        BASE_WITHOUT_REVERSE_CHARGE: "Ruta 20–24 har inköp där köparen redovisar momsen, men ruta 30–32 är tom. Momsen ska bokas åt båda håll: debet 2645, kredit 2614. Deklarationen saknar belopp.",
        IMPORT_BASE_WITHOUT_VAT: "Ruta 50 har importerade varor men ruta 60–62 är tom: boka importmomsen åt båda håll, debet 2645 och kredit 2615.",
        IMPORT_VAT_WITHOUT_BASE: "Ruta 60–62 har importmoms men ruta 50 är tom: bokför varorna på 4545–4547 (4085–4087 om de säljs vidare).",
        SALES_WITHOUT_VAT_UNBOXED: "Försäljning utan moms på konton som ingen ruta läser. Är det försäljning till EU eller export hör den hemma i ruta 35–40 (3308, 3305, 3106/3108, 3105).",
      },
      menu: "Meny", activity: "Aktivitet", showActivity: "Visa aktivitet", hideActivity: "Dölj aktivitet", logout: "Logga ut",
      you: "Du", owner: "Bokens ägare · personlig länk", today: "Idag", yesterday: "Igår", noActivity: "Ingen aktivitet ännu.",
      system: "AgentBook",
      act: { bank_statement_added: "läste in kontoutdraget för", bank_statement_removed: "tog bort kontoutdraget för", bank_row_matched: "prickade av en bankrad", bank_row_unmatched: "släppte en bankrad", plan_proposed: "föreslog en periodisering:", plan_approved: "godkände planen", plan_stopped: "avslutade planen", plan_deleted: "tog bort planen", created: "skapade en verifikation", posted: "bokförde", draft_deleted: "tog bort ett utkast", documents_attached: "bifogade underlag", file_added: "lade till en fil", file_deleted: "tog bort en fil",
        document_removed: "tog bort underlag", invoice_drafted: "skapade ett fakturautkast", credit_note_drafted: "skapade ett kreditfakturautkast",
        invoice_draft_updated: "ändrade ett fakturautkast", invoice_draft_deleted: "tog bort ett fakturautkast", invoice_issued: "utfärdade faktura",
        credit_issued: "utfärdade kreditfaktura", invoice_payment: "registrerade betalning på faktura", invoice_sent: "skickade faktura",
        invoice_send_prepared: "förberedde mejl för faktura", invoice_marked_sent: "markerade som skickad: faktura",
        invoice_send_cancelled: "avbröt ett utskick", customer_created: "lade till kunden", customer_updated: "ändrade en kund",
        customer_activated: "aktiverade en kund", customer_deactivated: "inaktiverade en kund", month_closed: "stängde", month_reopened: "öppnade",
        settings: "ändrade inställningar", sie_imported: "importerade en SIE-fil", opening_balances_set: "satte ingående balanser",
        opening_balance_deleted: "tog bort en ingående balans", filing_recorded: "registrerade en inlämnad deklaration",
        filing_deleted: "tog bort en registrerad deklaration", fiscal_year_set: "lade upp räkenskapsår", fiscal_year_deleted: "tog bort räkenskapsår",
        book_created: "boken skapades", tax_box_map_updated: "momsrutorna uppdaterades", templates_updated: "konteringsmallarna rättades", chart_updated: "kontoplanen uppdaterades", template_created: "skapade konteringsmallen",
        template_updated: "ändrade en konteringsmall", account_added: "lade till konto", account_updated: "ändrade konto",
        agent_key_created: "gav en nyckel till agenten", agent_key_revoked: "spärrade nyckeln för agenten",
        posted_deleted: "raderade (kreativt läge)", posted_edited: "ändrade (kreativt läge)", book_started_over: "tömde boken för ny import", book_emptied: "tömde boken", expense_created: "förde in ett utlägg för", expenses_imported: "läste in en lista med utlägg för", expense_created_n: "förde in utlägg för", expense_updated: "ändrade ett utlägg för", expense_deleted: "tog bort ett utlägg",
        expense_report_submitted: "sammanställde utlägg för", expense_report_approved: "godkände och bokförde utlägg för",
        expense_report_rejected: "skickade tillbaka utlägg för", expense_report_paid: "betalade ut utlägg till", approval_no: "sa nej i chatten",
        expense_person_created: "lade till", expense_person_updated: "ändrade uppgifter för", expense_person_activated: "aktiverade",
        expense_person_deactivated: "inaktiverade" },
      bank: "Bank", bk: {
        empty: "Inget kontoutdrag i boken ännu. Ge agenten utdraget, som fil eller bild, eller läs in bankens CSV-fil här. Raderna prickas av när de bokförs, så att inget glöms.",
        read: "Läs in kontoutdrag", readHint: "Bankens export som CSV, med datum, text, belopp och saldo. Skattekontots fil från Skatteverket går också bra. PDF och bilder läser agenten.", acc: "Konto",
        period: "Period", rows: "Rader", left: "Ej bokförda", bankSays: "Enligt banken", bookSays: "I boken", diff: "Skillnad", agrees: "stämmer", off: "stämmer inte",
        stmt: "Kontoutdrag", onDay: "saldo", leftSum: "att bokföra", all: "Alla rader", onlyLeft: "Ej bokförda", back: "Alla kontoutdrag", unbooked: "ej bokförd",
        openDiff: (n) => "Boken hade " + n + " kr fel redan innan utdraget börjar: något tidigare är inte bokat än, saknas eller är fel bokat.",
        loose: "Bokfört på kontot men inte på utdraget", looseHint: "Titta på var och en: fel konto, fel datum eller bokat två gånger.",
        gap: (d) => "Ett kontoutdrag saknas före det här: det förra slutade " + d + " på ett annat saldo.",
        what: "Vad var det?", maybe: "Kan vara", before: "Förra gången", tieIt: "Det är den här", invoice: "Kan vara betalning av faktura", report: "Kan vara utbetalning av",
        booked: "Bokförd.", vat: "Moms i beloppet", noVat: "Ingen moms", accPh: "t.ex. 6570", remove: "Ta bort utdraget", confirmRemove: "Ta bort kontoutdraget? Bokförda verifikationer påverkas inte.",
        err: { NOT_CSV: "Filen gick inte att läsa som CSV. Exportera kontoutdraget som CSV från banken, eller ge PDF:en eller bilden till agenten.",
          STATEMENT_DOES_NOT_ADD_UP: "Utdraget går inte ihop: ingående saldo plus raderna blir inte utgående saldo. Inget lästes in.",
          STATEMENT_OVERLAPS: "Perioden finns redan i ett annat kontoutdrag. Läs in bara raderna efter det.", MISSING: "Filen saknar saldo på raderna, så det går inte att se om den är komplett. Exportera med saldo, eller låt agenten läsa in den.",
          DUPLICATE: "Det finns redan en verifikation på samma belopp de dagarna.", NO_SUCH_ACCOUNT: "Kontot finns inte i kontoplanen." },
      },
      creative: "Kreativt läge", creativeShort: "Bokfört kan ändras och raderas. Stäng av före bokslutet.",
      creativeHint: "CREATIVE_MODE är på: bokförda verifikationer kan ändras och raderas, månader öppnas och en SIE-fil läsas in på nytt. Allt loggas. Det är ingen bok enligt bokföringslagen förrän driften stänger av det.",
      takeBack: "Ta tillbaka (kreativt läge)…", takeBackPrompt: "Verifikationen tas bort och utläggen blir oredovisade igen. Varför?", delTest: "Radera (kreativt läge)", confirmDelTest: "Radera den bokförda verifikationen? Den försvinner helt och numret blir en lucka i serien. Det står kvar i historiken.",
      expenses: "Utlägg", toApprove: "Att godkänna", toPayBack: "Att betala ut", allReports: "Alla rapporter", unreported: "Ej redovisade",
      people: "Personer", person: "Person", period: "Period", nExp: "utlägg", owedTo: "Bolaget är skyldigt", owedHint: "godkända, ej utbetalda",
      unrepHint: "utlägg som inte är med i någon rapport", l2820: "2820 i bokföringen", l2820Hint: "skulder till anställda",
      exst: { submitted: "att godkänna", approved: "att betala", paid: "betald", unreported: "ej redovisad" },
      approveBook: "Godkänn och bokför", confirmApprove: "Godkänna rapporten? Den bokförs som en verifikation och kan sedan inte ändras.",
      rejectDots: "Skicka tillbaka…", rejectPrompt: "Varför? (agenten ser det och rättar)", paidBank: "Utbetald från banken…",
      paidSalary: "Betalas med lönen", paidPrompt: "Utbetalningsdag (ÅÅÅÅ-MM-DD):", confirmSalary: "Markera som betald med lönen? Lönen bokför utbetalningen.",
      merchant: "Säljare", purpose: "Syfte", receipt: "Kvitto", vatAmt: "Moms", mileage: "Milersättning", km: "km",
      viaBank: "banken", viaSalary: "lönen", viaOwn: "egen insättning", paidVia: "Betald via", approvedBy: "Godkänd av",
      newPerson: "Ny person", kindEmployee: "Anställd", kindOwner: "Ägare", kind: "Typ", reportsN: "rapporter",
      expRules: "Regler för utlägg", approval: "Godkänns av",
      ownCar: "Milersättning egen bil (kr/mil)", ownCarHint: "Skatteverkets skattefria belopp är 25 kr/mil. Mer än så är lön.",
      xl: { btn: "Läs in lista…", title: "Läs in en lista med utlägg", hint: "Excel eller CSV med en rad per kvitto: datum, leverantör, vad det var, belopp i SEK och konto. AgentBook läser filen själv och visar vad som finns i den innan något sparas.",
        person: "Vem betalade?", noPerson: "Lägg först till personen under Personer.", pick: "Välj fil", rows: "Rader i filen", sum: "Summa", vat: "Varav moms", fresh: "Nya", known: "Finns redan", columns: "Kolumner",
        notUsed: "Används inte", month: "Månad", n: "Antal", left: "Utelämnade rader", row: "Rad", go: (n) => "Läs in " + n + " utlägg", nothing: "Allt i filen finns redan i boken.",
        problems: "Inget läses in förrän det här är rättat", differs: (n) => n + " utlägg finns redan i boken men med annat datum, belopp, konto eller annan moms.",
        extra: (n, kr) => n + " utlägg i boken (" + kr + " kr) under samma tid finns inte i filen. Kontrollera dem om filen ska vara hela listan.", pairs: (n) => n + " par har samma dag, leverantör och belopp men olika nummer. De läses in som egna köp.",
        remarks: "Anmärkningar i filen", noReceipt: (n) => n + " saknar bifogat kvitto. Utan kvitto får varken kostnad eller moms dras av.", sumOk: "stämmer med filens egen summa", why: { skip_rows: "utelämnad", "the file's own sum": "filens summarad", "no date and no amount": "varken datum eller belopp" },
        f: { spent_on: "Datum", merchant: "Säljare", purpose: "Syfte", total: "Belopp", vat: "Moms", vat_rate: "Momssats", account_code: "Konto", currency: "Valuta", reference: "Nummer", document: "Fil", attendees: "Deltagare", reverse_charge: "Omvänd moms", remark: "Anmärkning" },
        err: { NOT_IN_SEK: "Beloppet är i utländsk valuta och ingen kolumn anger det i SEK.", NO_VALUE: "Cellen är en formel utan sparat resultat. Öppna och spara filen i Excel.", BAD_AMOUNT: "Beloppet går inte att läsa, eller är inte större än 0.",
          BAD_DATE: "Datumet går inte att läsa.", MISSING: "Konto eller syfte saknas på raden. Lägg till det i filen, eller låt agenten läsa in listan.", NO_SUCH_ACCOUNT: "Kontot finns inte i kontoplanen.", BAD_ACCOUNT: "Kontot är inget kostnadskonto.",
          USE_REVERSE_CHARGE: "Kontot är för omvänd moms. Låt agenten läsa in listan.", BAD_VAT: "Momsen är högre än beloppet kan innehålla.", SUM_DIFFERS: "Filens egen summa stämmer inte med raderna.", TWICE_IN_FILE: "Samma kvittonummer finns flera gånger i filen.",
          DUPLICATE: "Kvittolänken finns redan på ett annat utlägg.", FUTURE_DATE: "Datumet ligger efter dagens datum.", NO_HEADING: "Hittar ingen rubrikrad med datum, belopp och leverantör eller syfte.", BAD_FILE: "Filen går inte att läsa. Spara den som .xlsx eller CSV.",
          WHICH_SHEET: "Flera blad ser ut som listor. Spara bladet med utläggen som en egen fil.", EMPTY: "Listan har inga rader.", INACTIVE: "Personen är inaktiverad." } },
      expEmpty: "Inga utlägg ännu. Be agenten föra in kvittona: den skapar personen, ett utlägg per kvitto och en rapport per månad.",
      setup: "Boken är ny. Fyll i företagsuppgifterna och importera förra årets SIE-fil, eller låt agenten lägga in ingående balanser.",
      nobank: "inga bankkonton bokförda",
      f: {
        FILING_OVERDUE: "Deklaration inte registrerad som inlämnad", FILING_DUE_SOON: "Deklaration snart",
        DRAFTS: "Utkast som inte är bokförda", MONTHS_OPEN: "Månader som borde vara stängda",
        NO_DOCUMENT: "Verifikationer utan underlag", FILE_DAMAGED: "Filer som saknas eller har ändrats", FILES_UNATTACHED: "Filer som inte hör till något", BANK_ROWS_UNBOOKED: "Rader på kontoutdraget som inte är bokförda", BANK_DIFFERS: "Boken och banken stämmer inte", BANK_STATEMENT_GAP: "Ett kontoutdrag saknas emellan", RECEIPT_MISSING: "Köp utan kvitto (bara kontoutdraget)", PLANS_TO_APPROVE: "Periodiseringar att godkänna", PLANS_DUE: "Periodiseringar att bokföra", PLAN_SOURCE_REVERSED: "En periodisering bygger på en rättad verifikation", VAT_ACCOUNT_UNMAPPED: "Momskonto utanför deklarationen",
        VOUCHER_GAPS: "Luckor i verifikationsnummer (importerad historik)", YEAR_NOT_CLOSED: "Året är inte bokslutat",
        BRIDGE_UNBALANCED: "Ingående balanser balanserar inte", IB_DIFFERS: "Ingående balans skiljer sig från SIE-filen", IB_MISSING: "Ingående balans saknas", NO_COMPANY: "Företagsnamn saknas", EMPTY_BOOK: "Boken är tom",
        INVOICES_OVERDUE: "Förfallna kundfakturor", INVOICES_TO_SEND: "Fakturamejl att skicka", INVOICES_NOT_SENT: "Utfärdade fakturor som inte skickats",
        REMINDERS_DUE: "Påminnelser att skicka",
      },
    },
    en: {
      invoices: "Invoices", customers: "Customers", customer: "Customer", newInvoice: "New invoice", newCustomer: "New customer",
      invNo: "No.", invDate: "Invoice date", dueDate: "Due", total: "Amount", left: "Left", unpaid: "Unpaid",
      overdueTab: "Overdue", paidTab: "Paid", toSend: "To send", creditTab: "Credit notes",
      st: { draft: "draft", unpaid: "unpaid", partly_paid: "partly paid", paid: "paid", overdue: "overdue", credited: "credited", credit_note: "credit note" },
      waitingSend: "waiting to be sent", sentOn: "sent", notSent: "not sent", receivables: "Receivables", overdueN: "overdue",
      issue: "Issue", confirmIssue: "Issue the invoice? It gets the next number, is booked, and can then only be credited.",
      edit: "Edit", preview: "Preview PDF", openPdf: "Open PDF", sendDots: "Send…", sendNow: "Send now",
      markSent: "Mark as sent", markSentPrompt: "How was it sent? (e.g. own email, post)", pay: "Record payment…",
      payPrompt: "Amount in kronor:", payDate: "Paid on (YYYY-MM-DD):", creditAll: "Credit in full…",
      creditPrompt: "Why is the invoice credited? (printed on the credit note)", prepared: "Prepared email", preparedBy: "prepared by",
      cancelSend: "Cancel", to: "To", cc: "Cc", subject: "Subject", message: "Message", sentOk: "Sent.",
      noMail: "Email is not set up for this book (SMTP_URL). Open the PDF, send it yourself and mark it as sent.",
      payments: "Payments", sends: "Sent", qty: "Qty", unit: "Unit", price: "Unit price", vatRate: "VAT",
      addLine: "+ Line", netEx: "Subtotal excl. VAT", toPayT: "Total due", creditsInv: "Credits", creditNotes: "Credit notes",
      yourRef: "Your reference", ourRef: "Our reference", delivery: "Delivery date", note: "Text on the invoice", treatment: "VAT treatment",
      ocr: "OCR", reminder: "reminder", email: "Email", address: "Address", postal: "Postal code", city: "City", country: "Country",
      contact: "Contact", terms: "Payment terms (days)", language: "Language", vatNo: "VAT no", openAmt: "Owes",
      invoicing: "Invoicing", invoicingHint: "What every invoice carries.", fskatt: "Approved for F-tax",
      seat: "Registered office", bankgiro: "Bankgiro", plusgiro: "Plusgiro", iban: "IBAN", bic: "BIC", invEmail: "Invoice email (replies and copy)",
      phone: "Phone", web: "Website", termsDays: "Payment terms (days)", lateInt: "Late interest (text)",
      startNo: "First invoice number",
      remDays: "Reminders (days after due date)", mailOn: "Email goes through", mailOff: "Email is not set up (no SMTP_URL)",
      treat: { domestic: "Sweden, with VAT", eu_services: "Services to an EU business", eu_goods: "Goods to an EU business", export_goods: "Goods outside the EU", export_services: "Services outside Sweden", construction_reverse_charge: "Construction, reverse charge" },
      overview: "Overview", entries: "Verifications", ledger: "Ledger", reports: "Reports", vat: "VAT",
      periods: "Periods", accounts: "Chart", settings: "Settings", fy: "Fiscal year",
      result: "Result this year", cash: "Cash and bank", vatPeriod: "VAT this period", drafts: "Drafts waiting",
      toPay: "to pay", toGet: "to get back", attention: "Needs attention", allGood: "Nothing needs doing right now.",
      deadlines: "Coming deadlines", waiting: "Waiting for you", waitingHint: "the agent's bookings as drafts",
      recent: "Latest verifications", none: "Nothing here yet.", post: "Post", del: "Delete", show: "Show",
      voucher: "No.", date: "Date", text: "Text", amount: "Amount", docs: "Docs", status: "Status",
      draft: "draft", posted: "posted", search: "Search text or reference", all: "All", onlyDrafts: "Drafts",
      onlyPosted: "Posted", withoutDocs: "Without document", account: "Account", debit: "Debit", credit: "Credit",
      paper: {
        ink: "Tax return (INK2)", over: "Taxable profit", under: "Taxable loss", tax: "Company tax", booked: "tax booked", kr: "kr", byHand: "set by hand", copy: "Copy", copied: "Copied", minus: "deducted",
        how: "This is the form filled in. Sign in to Skatteverket's service Inkomstdeklaration 2, 3 och 4, fill in the same boxes and sign with BankID. Click an amount to copy it, or let an agent fill it in for you in a browser where you are signed in. Leave the boxes not shown empty.",
        preview: "The amounts can change until the year-end is done and the questions are answered.", service: "To the service, by way of Skatteverket", copyAll: "Copy every box", files: "Send as files instead",
        parts: { page_1: "Page 1: Inkomstdeklaration 2", balance: "Accounts (INK2R): balance sheet", income: "Accounts (INK2R): income statement", adjust: "Tax adjustments (INK2S)", info: "Other information (INK2S)" },
        ticks: { assisted: "A consultant helped with the annual report", audited: "The annual report has been audited" },
        sru: "Download the files for Skatteverket", sruHint: "A zip with two files. Unpack it, try the files in the test function at skatteverket.se/filoverforing, send them there and sign on Mina sidor. Nothing is sent from here.",
        asks: { LOSS: "How much loss is left in the last tax return (box 1.2)? 0 if none.", FUNDS: "What were the company's fund units worth on 1 January (market value)? 0.4 % of it is taxed. 0 if none were funds.",
          SHARE_LOSSES: "Are there saved losses on shares or funds from earlier years? They lower the taxable gain. 0 if none.", RESERVE_RATE: "Box 4.6a (periodiseringsfonder) lacks the year's rate.",
          ASSISTED: "Has an accounting consultant helped with the annual report?", AUDITED: "Has the annual report been audited?" }, answered: "Answers", yes: "Yes", no: "No", save: "Save",
        ar: "Annual report (K2)", draft: "Draft", ready: "Ready to sign", left: "Left to do", open: "Open as PDF", certified: "Copy for Bolagsverket", industry: "Line of business", pick: "Choose",
        industryHint: "It decides which blocks are suggested. The agent can write the texts, you decide. The report itself is in Swedish, as the law says.", req: "Required", ask: "Question", sug: "Suggested", own: "Own", opt: "Optional", more: "More blocks", none: "Does not apply",
        figures: "Key figures beside the three that are always there", sugFig: "suggested", ideas: "Own key figures that often fit: ", people: "Average number of employees", dividend: "Proposed dividend (kr)", place: "Place", signed: "Day of signing",
        agm: "Day of the annual general meeting", signers: "Who signs: name, role. One per line.", years: "Earlier years in the overview", sales: "Net sales", result: "Result after financial items", solid: "Solidity %",
        details: "Details and signatures", below: "fill in below", starting: "Use the suggestion", add: "Include", notK2: "This part is for an aktiebolag.",
        lack: { registered_office: "The registered office is missing (Settings).", company: "The company's name or org number is missing (Settings).", previous: "Last year's income statement is not in the book. The agent can add it.",
          signers: "Who signs.", balance: "The balance sheet does not balance.", year_ended: "The year has not ended.", year_end: "The year-end is not finished.", sign_date: "The day of signing is before the year's end.", years: (y) => y + " in the overview.",
          block: (t, asked) => t + (asked ? ": answer yes or no." : ": the text is missing.") },
      },
      vatPer: ["Every month", "Every quarter", "Once a year", "Not registered for VAT"], lang: "Language", langAuto: "Same as the browser",
      pack: { title: "Accounting pack", hint: "what this book runs on", country: "Country", se: "Sweden", chart: "Chart of accounts", counts: (p) => p.accounts + " accounts, " + p.accounts_active + " active" + (p.accounts_added ? ", " + p.accounts_added + " added or imported" : "") + (p.accounts_kept ? ", " + p.accounts_kept + " kept from BAS 2024" : ""),
        templates: "Posting templates", vat: "VAT return", tax: "Tax return", report: "Annual report", file: "File format", who: "Dates and rules from", currency: "Currency",
        note: "The book is built for Swedish rules. There are no other countries yet; each would be a pack of its own. The language changes only this page: accounts, forms and the annual report are in Swedish." },
      ye: { title: "Year-end", done: "The year is done.", confirm: "Checked", book: "Book", loss: "Loss left in the last tax return (kr, 0 if none)", use: "Recompute",
        waits: "Waits for the steps before.", closeNow: "Close", tax: "How the tax is computed", text: {},
        name: { year_ended: "The year has ended", no_drafts: "No drafts left", expenses_booked: "Expenses are booked", bank_rows_booked: "The bank statement is booked", plans_booked: "Accruals and depreciation are booked", invoices_issued: "Invoices are issued",
          documents: "Documents are there", balances_agree: "Balances agree", accruals: "Everything of the year is in", vat_settled: "VAT is settled",
          tax: "Tax on the result", result_to_equity: "Result to equity", months_closed: "Months are closed", next_year_opened: "The new year is opened", filings: "Tax return and annual report" } },
      openingPage: "Opening balances", obWhere: "Comes from", obAccounts: "Opening balance per account", obYears: "Every year", obNoMeet: null, obAgainst: "against", expWarn: [], obStated: "According to the file", obDiff: "Difference",
      obKind: { stored: "the book's start", derived: "closing balance", missing: "missing", none: "starts at zero" },
      obAgrees: "agrees with", obDiffers: "differs from", obNoCompare: "nothing to compare with", obNotClosed: "Earlier years' result, not moved to equity",
      obHint: "The book's first year has a stored opening balance. Every later year opens with what the year before closed with, so a correction follows along. To add an earlier year, import its SIE file under Settings: it works if the year closes with exactly what the book opens with.",
      obMissing: "The year has verifications but no opening balance. Import the year's SIE file again.",
      obMeets: "The year closes with what the book opens with. The book's start moves to", obBlocked: "Cannot be imported:",
      revCharge: "reverse charge", revChargeVat: "VAT the company accounts for", foreignVat: "foreign VAT, a cost",
      balance: "Balance", opening: "Opening", closing: "Closing", movement: "Period", sum: "Total",
      income: "Income statement", balanceSheet: "Balance sheet", trial: "Trial balance", from: "From", to: "To",
      asOf: "As of", assets: "Assets", eqLiab: "Equity and liabilities", operating: "Operating result",
      afterFin: "Result after financial items", beforeTax: "Result before tax", net: "Net result",
      balanced: "The balance sheet balances.", notBalanced: "The balance sheet does not balance — difference",
      box: "Box", showAll: "Show every box", net49: "VAT to pay / to get back", filed: "filed",
      overdue: "overdue", dueSoon: "soon", upcoming: "upcoming", markFiled: "Mark as filed",
      refPrompt: "The agency's reference / receipt number (optional):", datePrompt: "Filed on (YYYY-MM-DD):",
      unmapped: "VAT accounts that moved but belong to no box — their amounts are missing from the return:",
      month: "Month", open: "open", closed: "closed", close: "Close…", reopen: "Reopen", closeMonth: "Close the month",
      reopenPrompt: "Why is the month reopened? (kept in the history)", checklist: "Checklist before closing",
      ready: "Ready to close.", notReady: "Not ready to close:", code: "Account", name: "Name", type: "Type",
      active: "Active", inactive: "Inactive", keptAccount: "from BAS 2024, kept because the book uses it", includeInactive: "Show the whole BAS chart", activate: "Activate",
      deactivate: "Deactivate", save: "Save", saved: "Saved.", company: "Company name", orgnr: "Organisation number",
      legal: "Legal form", vatp: "VAT period", euTrade: "Buys from or sells to other EU countries, e.g. a cloud service (decides the yearly VAT date)", yes: "Yes", no: "No", startMonth: "First month of the fiscal year", tz: "Time zone",
      agentPosting: "The agent's bookings", direct: "Posted directly", asDraft: "Drafts that you post",
      sieImport: "Import a SIE file", sieImportHint: "From Fortnox, Visma, Bokio and others — chart, opening balances and verifications. You see what would happen first.",
      empty: { title: "Empty the book", hint: "creative mode", text: "Removes everything entered: verifications, opening balances, invoices, expenses, bank statements and accruals. The company, settings, chart, templates, agent keys and history stay.",
        btn: "Empty the book…", ask: (l) => "Empty the book? It cannot be undone.\n\nThis goes: " + l + ".", nothing: "The book is empty already.", done: "The book is empty",
        kinds: { entries: "verifications", invoices: "invoices", customers: "customers", expenses: "expenses", expense_reports: "expense reports", expense_people: "people", bank_statements: "bank statements", plans: "accruals", periods: "closed months", files: "files", filings: "filed returns" } },
      sieExport: "Export SIE 4", sieExportHint: "The whole year, for the accountant or the next system.", download: "Download",
      importNow: "Import", history: "History", templates: "Posting templates", uses: "uses",
      lines: "Lines", documents: "Documents", createdBy: "Created by", postedBy: "Posted by", reference: "Reference",
      reverses: "Corrects", reversedBy: "Corrected by", correct: "Correct (mirror entry)…",
      voidPrompt: "Why is the verification corrected? It stays; a mirror entry dated today cancels it.",
      confirmDelete: "Delete the draft?", confirmPost: "Post the draft? What is posted cannot change, only be corrected.",
      error: "That did not work", closeX: "Close", noDocs: "No document attached.",
      fl: { tab: "Files", add: "Add a file", addMany: "Add files", none: "No files yet. Send the receipt to the agent in the chat, or add it here.", hint: "The originals, as they came",
        name: "Name", size: "Size", used: "Belongs to", unused: "Not used", loose: "Only those on nothing", came: "Came in", del: "Remove", confirmDel: "Remove the file from the book?",
        here: "The file was in the book already", zip: "Yearly archive", zipHint: "A zip with the SIE file, every receipt named after its verification, a register and the reports. Keep it with the annual accounts.",
        what: { verification: "", expense: "expense", bank_statement: "statement", plan: "accrual" }, err: {} }, removed: "removed",
      newestTop: "Newest first", oldestTop: "Oldest first", sortBy: "Order",
      page: "Page", prev: "Previous", next: "Next", byAgent: "agent", byPerson: "you", bySie: "SIE import",
      agentCol: "Agent", agents: "Agents", connectTitle: "Connect an agent", connectHint: "Any agent that speaks MCP: Hermes, Claude Code, Cursor and others.",
      step1: "1. The address", step2: "2. A key for the agent", step3: "3. Put it in the agent",
      agentName: "The agent's name", agentNamePh: "e.g. claude or hermes-anna", makeKey: "Make a key",
      keyOnce: "Copy the key now. It is kept only as a fingerprint and cannot be shown again.", copy: "Copy", copied: "Copied.",
      keyPh: "<key>", withAccess: "Agents with access", source: "Key", lastUsed: "Last used", never: "never",
      byOperator: "from the operator (MCP_KEYS)", madeHere: "made here", revoke: "Revoke", confirmRevoke: "Revoke the key of {n}? The agent no longer reaches the books.",
      revoked: "Revoked.", operatorNote: "Keys from the operator are changed under Environment in AgentHotel.",
      rulesTitle: "What the agent may do", rulesKey: "The key reaches these books only, nothing else on the server.",
      rulesDirect: "The agent's bookings are posted at once.", rulesDraft: "The agent's bookings wait as drafts for you to post, and it cannot issue invoices.",
      unlockedTitle: "The operator also lets agents:",
      unlockedHint: "That is AGENT_UNLOCK in AgentHotel, not set here.",
      locks: { agent_posting: "change whether the agent's bookings post directly", approvals: "change how you approve", invoice_sending: "change who sends invoice mail",
        expense_approval: "change who approves expenses", plan_approval: "change who approves accruals", mileage_rates: "set the mileage rates", reopen_month: "reopen a closed month",
        agent_keys: "make and revoke keys for other agents" },
      ap: { title: "Approvals", hint: "how you say yes to what waits for you", all: "You approve", same: (t) => "As above (" + t + ")",
        m: { chat: "In the chat with the agent", person: "Here on the page", agent: "The agent itself" },
        text: { chat: "The agent shows what it is about and asks. You answer in the chat, and your answer is kept. You can always approve on the page too.", person: "It waits here on the page until you approve. Suits a company where several enter and someone else approves.", agent: "The agent approves without asking you." },
        k: { expense_approval: "Expense reports", plan_approval: "Accruals and depreciation", invoice_sending: "Invoice emails" }, except: "Exceptions",
        rest: "Drafts from the agent, and reopening a closed month, always need your yes.",
        creative: "Creative mode is on: the agent approves, books and sends by itself, without asking you. The choices here apply when it is off.", log: "Answers in the chat", logHint: "kept, and cannot be changed", yes: "yes", no: "no", via: "through", none: "No answers yet.",
        rule: (k, m) => k + ": " + { chat: "you answer in the chat", person: "you approve on the page", agent: "the agent itself" }[m] + "." },
      rulesChange: "You change this under Settings.", rulesTools: "tools over MCP", testIt: "Test",
      switchBook: "Switch company", otherBooks: "Companies opened here",
      monthCheck: {}, vatWarn: {},
      ckItems: "", lookTitle: "It can be closed. What is marked ! is not settled: fix it, ask, or close anyway.",
      bookParts: "Book the month's parts", monthReport: "Month", printIt: "Print", preliminary: "Preliminary: the month is not closed.",
      mr: { month: "The month", previous_month: "The month before", same_month_last_year: "Same month last year", year_to_date: "Year so far", last_year_to_date: "Last year to the same time",
        changes: "Differs most from the usual", changesHint: (n) => n === 1 ? "against the month before" : "against the mean of " + n + " months before", usual: "Usually", now: "Now", diff: "Difference", position: "Position", open: "Not settled",
        margin: "Operating margin", none: "No account differs by more than 500 kr.",
        pos: { bank_and_cash: "Bank and cash", tax_account: "Tax account", customers_owe: "Customers owe", suppliers_owed: "Owed to suppliers", vat_to_pay: "VAT to pay",
          paid_ahead: "Paid ahead", accrued_and_received_ahead: "Accrued and received ahead" },
        rows: { net_sales: "Net sales", other_operating_income: "Other operating income", goods: "Goods and materials", external: "Other external costs", personnel: "Personnel", depreciation: "Depreciation",
          other_operating_costs: "Other operating costs", operating_result: "Operating result", financial: "Financial items", result_after_financial: "Result after financial items", appropriations: "Appropriations", tax: "Tax", net_result: "Result" } },
      pl: { title: "Accruals and depreciation", hint: "booked month by month", add: "New plan…", name: "What it is", total: "Amount", months: "Months", per: "A month", left: "Left", start: "First month",
        kind: { prepaid_cost: "Prepaid cost", prepaid_income: "Income received ahead", accrued_cost: "Accrued cost", accrued_income: "Accrued income", depreciation: "Depreciation" },
        status: { proposed: "to approve", active: "running", done: "done", stopped: "ended" }, period: "Time", accounts: "Accounts", source: "Rests on", note: "How it was arrived at",
        moved: (p) => money(p.total_cents) + " kr is first moved from " + p.result_account + " to " + p.balance_account + ", since all of it was booked at once.",
        catches: (p) => p.catches_up.months + " months are closed. Their part, " + money(p.catches_up.amount_cents) + " kr, is booked together in " + monthName(p.catches_up.booked_in) + "."
          + (p.catches_up.earlier_years_cents ? " " + money(p.catches_up.earlier_years_cents) + " kr of it belongs to an earlier year." : ""),
        turned: (p) => "Turned back in " + monthName(p.turned_back_in) + ", when the invoice is expected.", gone: "The verification the plan rests on is reversed. End the plan and correct what it booked.",
        approve: "Approve", approveAsk: "Approve the plan? Its parts are then booked month by month with no more questions.", decline: "Decline", declineAsk: "Why? (the agent sees it in the history)",
        book: "Book what is due", stop: "End…", stopAsk: "Why does the plan end?", restAsk: (n) => money(n) + " kr is left. OK takes it to the result now. Cancel leaves it on the balance account, for an asset that was sold for example.",
        entries: "Booked", part: { move: "Moved to the balance sheet", part: "The month's part", reverse: "Turned back" }, nothing: "Nothing booked yet.", voucher: "Verification (e.g. A12)", voucherHint: "The invoice or the purchase. Amount and account come from it.",
        amount: "Amount without VAT, kr (empty = the verification's)", acc: "Cost or income account (empty = the verification's)", make: "Make the plan",
        empty: "No plans yet. A yearly insurance, an invoice for several months or a computer to write down: ask the agent to propose a plan, and you approve it once." },
      menu: "Menu", activity: "Activity", showActivity: "Show activity", hideActivity: "Hide activity", logout: "Sign out",
      you: "You", owner: "Owner of the books · personal link", today: "Today", yesterday: "Yesterday", noActivity: "No activity yet.",
      system: "AgentBook",
      act: { bank_statement_added: "read in the statement of", bank_statement_removed: "removed the statement of", bank_row_matched: "ticked off a bank row", bank_row_unmatched: "released a bank row", plan_proposed: "proposed an accrual:", plan_approved: "approved the plan", plan_stopped: "ended the plan", plan_deleted: "removed the plan", created: "created a verification", posted: "posted", draft_deleted: "deleted a draft", documents_attached: "attached documents", file_added: "added a file", file_deleted: "removed a file",
        document_removed: "removed a document", invoice_drafted: "drafted an invoice", credit_note_drafted: "drafted a credit note",
        invoice_draft_updated: "changed an invoice draft", invoice_draft_deleted: "deleted an invoice draft", invoice_issued: "issued invoice",
        credit_issued: "issued credit note", invoice_payment: "recorded a payment on invoice", invoice_sent: "sent invoice",
        invoice_send_prepared: "prepared the mail for invoice", invoice_marked_sent: "marked as sent: invoice",
        invoice_send_cancelled: "cancelled a send", customer_created: "added the customer", customer_updated: "changed a customer",
        customer_activated: "activated a customer", customer_deactivated: "deactivated a customer", month_closed: "closed", month_reopened: "reopened",
        settings: "changed the settings", sie_imported: "imported a SIE file", opening_balances_set: "set the opening balances",
        opening_balance_deleted: "deleted an opening balance", filing_recorded: "recorded a filed return",
        filing_deleted: "deleted a recorded return", fiscal_year_set: "set up fiscal year", fiscal_year_deleted: "deleted fiscal year",
        book_created: "the book was created", tax_box_map_updated: "the VAT boxes were updated", templates_updated: "the posting templates were corrected", chart_updated: "the chart of accounts was updated", template_created: "created the posting template",
        template_updated: "changed a posting template", account_added: "added account", account_updated: "changed account",
        agent_key_created: "gave a key to the agent", agent_key_revoked: "revoked the key of the agent",
        posted_deleted: "deleted (creative mode)", posted_edited: "changed (creative mode)", book_started_over: "emptied the book to import again", book_emptied: "emptied the book", expense_created: "recorded an expense for", expenses_imported: "read in a list of expenses for", expense_created_n: "recorded expenses for", expense_updated: "changed an expense for", expense_deleted: "deleted an expense",
        expense_report_submitted: "gathered expenses for", expense_report_approved: "approved and booked expenses for",
        expense_report_rejected: "sent back expenses for", expense_report_paid: "paid back expenses to", approval_no: "said no in the chat",
        expense_person_created: "added", expense_person_updated: "changed the details of", expense_person_activated: "activated",
        expense_person_deactivated: "deactivated" },
      bank: "Bank", bk: {
        empty: "No bank statement in the book yet. Give it to the agent, as a file or a picture, or read the bank's CSV file here. The rows are ticked off as they are booked, so nothing is forgotten.",
        read: "Read a statement", readHint: "The bank's CSV export, with date, text, amount and balance. Skatteverket's file for the tax account works too. The agent reads PDFs and pictures.", acc: "Account",
        period: "Period", rows: "Rows", left: "Not booked", bankSays: "The bank says", bookSays: "In the book", diff: "Difference", agrees: "agrees", off: "differs",
        stmt: "Bank statement", onDay: "balance", leftSum: "to book", all: "All rows", onlyLeft: "Not booked", back: "All statements", unbooked: "not booked",
        openDiff: (n) => "The book was " + n + " kr off before the statement begins: something earlier is not booked yet, missing or booked wrong.",
        loose: "Booked on the account but not on the statement", looseHint: "Look at each: the wrong account, the wrong date, or booked twice.",
        gap: (d) => "A statement is missing before this one: the last ended " + d + " with another balance.",
        what: "What was it?", maybe: "May be", before: "Last time", tieIt: "This is it", invoice: "May be a payment of invoice", report: "May be the payout of",
        booked: "Booked.", vat: "VAT in the amount", noVat: "No VAT", accPh: "e.g. 6570", remove: "Remove the statement", confirmRemove: "Remove the statement? Booked verifications are not changed.",
        err: { NOT_CSV: "The file could not be read as CSV. Export the statement as CSV from the bank, or give the PDF or picture to the agent.",
          STATEMENT_DOES_NOT_ADD_UP: "The statement does not add up: the opening balance plus the rows is not the closing balance. Nothing was read in.",
          STATEMENT_OVERLAPS: "The period is in another statement already. Read in only the rows after it.", MISSING: "The rows have no balance, so nothing shows whether the file is complete. Export with the balance, or let the agent read it.",
          DUPLICATE: "There is a verification of the same amount around that day already.", NO_SUCH_ACCOUNT: "The account is not in the chart." },
      },
      creative: "Creative mode", creativeShort: "Posted entries can change and go. Turn it off before year-end.",
      creativeHint: "CREATIVE_MODE is on: posted verifications can be changed and deleted, months reopened and an SIE file read in again. Everything is logged. It is not a book under the Swedish Bookkeeping Act until the operator turns it off.",
      takeBack: "Take back (creative mode)…", takeBackPrompt: "The verification is removed and the expenses are unreported again. Why?", delTest: "Delete (creative mode)", confirmDelTest: "Delete the posted verification? It is gone entirely and its number becomes a gap in the series. It stays in the history.",
      expenses: "Expenses", toApprove: "To approve", toPayBack: "To pay back", allReports: "All reports", unreported: "Unreported",
      people: "People", person: "Person", period: "Period", nExp: "expenses", owedTo: "The company owes", owedHint: "approved, not paid back",
      unrepHint: "expenses in no report", l2820: "2820 in the ledger", l2820Hint: "owed to employees",
      exst: { submitted: "to approve", approved: "to pay", paid: "paid", unreported: "unreported" },
      approveBook: "Approve and book", confirmApprove: "Approve the report? It is booked as a verification and cannot change afterwards.",
      rejectDots: "Send back…", rejectPrompt: "Why? (the agent sees it and corrects)", paidBank: "Paid from the bank…",
      paidSalary: "Paid with the salary", paidPrompt: "Paid on (YYYY-MM-DD):", confirmSalary: "Mark as paid with the salary? The payroll books the payment.",
      merchant: "Merchant", purpose: "Purpose", receipt: "Receipt", vatAmt: "VAT", mileage: "Mileage", km: "km",
      viaBank: "the bank", viaSalary: "the salary", viaOwn: "own money put in", paidVia: "Paid via", approvedBy: "Approved by",
      newPerson: "New person", kindEmployee: "Employee", kindOwner: "Owner", kind: "Kind", reportsN: "reports",
      expRules: "Rules for expenses", approval: "Approved by",
      ownCar: "Mileage, own car (kr/mil)", ownCarHint: "Skatteverket's tax-free rate is 25 kr/mil. Above it is salary.",
      xl: { btn: "Read in a list…", title: "Read in a list of expenses", hint: "Excel or CSV with one row per receipt: date, merchant, what it was, the amount in SEK and the account. AgentBook reads the file itself and shows what is in it before anything is saved.",
        person: "Who paid?", noPerson: "Add the person under People first.", pick: "Choose a file", rows: "Rows in the file", sum: "Total", vat: "VAT in it", fresh: "New", known: "In the book already", columns: "Columns",
        notUsed: "Not used", month: "Month", n: "Number", left: "Rows left out", row: "Row", go: (n) => "Read in " + n + " expenses", nothing: "Everything in the file is in the book already.",
        problems: "Nothing is read in until this is corrected", differs: (n) => n + " expenses are in the book already, with another date, amount, account or VAT.",
        extra: (n, kr) => n + " expenses in the book (" + kr + " kr) of the same time are not in the file. Check them if the file should be the whole list.", pairs: (n) => n + " pairs have the same day, merchant and amount but different numbers. They are read in as purchases of their own.",
        remarks: "Remarks in the file", noReceipt: (n) => n + " have no receipt attached. Without it neither the cost nor the VAT is deductible.", sumOk: "agrees with the file's own sum", why: { skip_rows: "left out", "the file's own sum": "the file's sum row", "no date and no amount": "neither date nor amount" },
        f: { spent_on: "Date", merchant: "Merchant", purpose: "Purpose", total: "Amount", vat: "VAT", vat_rate: "VAT rate", account_code: "Account", currency: "Currency", reference: "Number", document: "File", attendees: "Attendees", reverse_charge: "Reverse charge", remark: "Remark" }, err: {} },
      expEmpty: "No expenses yet. Ask the agent to record the receipts: it adds the person, one expense per receipt and a report per month.",
      setup: "The book is new. Fill in the company, then import last year's SIE file or let the agent set the opening balances.",
      nobank: "no bank accounts booked",
      f: {
        FILING_OVERDUE: "Return not recorded as filed", FILING_DUE_SOON: "Return due soon",
        DRAFTS: "Drafts not posted", MONTHS_OPEN: "Months that should be closed",
        NO_DOCUMENT: "Verifications without a document", FILE_DAMAGED: "Files gone or changed", FILES_UNATTACHED: "Files on nothing yet", BANK_ROWS_UNBOOKED: "Rows on the bank statement not booked", BANK_DIFFERS: "The book and the bank differ", BANK_STATEMENT_GAP: "A bank statement is missing in between", PLANS_TO_APPROVE: "Accruals to approve", PLANS_DUE: "Accruals to book", PLAN_SOURCE_REVERSED: "An accrual rests on a reversed verification", RECEIPT_MISSING: "Purchases without a receipt (only the statement)", VAT_ACCOUNT_UNMAPPED: "VAT account outside the return",
        VOUCHER_GAPS: "Gaps in voucher numbers (imported history)", YEAR_NOT_CLOSED: "The year is not closed",
        BRIDGE_UNBALANCED: "Opening balances do not balance", IB_DIFFERS: "Opening balance differs from the SIE file", IB_MISSING: "Opening balance missing", NO_COMPANY: "Company name missing", EMPTY_BOOK: "The book is empty",
        INVOICES_OVERDUE: "Overdue customer invoices", INVOICES_TO_SEND: "Invoice emails to send", INVOICES_NOT_SENT: "Issued invoices not sent",
        REMINDERS_DUE: "Reminders to send",
      },
    },
  }[LANG];
  const TABS = ["overview", "invoices", "expenses", "bank", "entries", "ledger", "opening", "reports", "vat", "periods", "accounts", "agents", "settings"];
  const S = { ctx: null, years: [], fy: null, tab: "overview", sub: {}, drafts: 0 };

  const tabName = (t) => (t === "opening" ? L.openingPage : L[t]);  // L.opening is the column "Ingående"

  // --- helpers ---------------------------------------------------------------------------------------
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false) continue;
      el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }
  function fill(el, ...kids) {
    el.replaceChildren(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false));
  }
  const NF = new Intl.NumberFormat(LANG === "sv" ? "sv-SE" : "en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const money = (c) => (c < 0 ? "−" : "") + NF.format(Math.abs(c || 0) / 100);
  const short = (c) => (c < 0 ? "−" : "") + new Intl.NumberFormat(LANG === "sv" ? "sv-SE" : "en-GB", { maximumFractionDigits: 0 }).format(Math.abs(c || 0) / 100);
  const numTd = (c, cls) => h("td", { class: "num" + (c < 0 ? " neg" : "") + (cls ? " " + cls : "") }, c === null || c === undefined ? "" : money(c));
  const MONTHS = LANG === "sv"
    ? ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober", "november", "december"]
    : ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const monthName = (m) => MONTHS[parseInt(m.slice(5), 10) - 1] + " " + m.slice(0, 4);
  const who = (by) => (by === "person" ? L.byPerson : by);
  const stmtText = (x) => x.accounts.filter((a) => !a.covered || a.difference_cents).map((a) => (a.covered ? L.ckOff : L.ckNone)(a)).join(" ");
  const itemText = (x) => L.ckItems + x.items.slice(0, 5).map((i) => (i.voucher ? i.voucher + " " + i.what : L.ckOpening) + ", " + i.date + ", " + money(i.amount_cents) + " kr" + (i.amount_cents < 0 ? " (" + L.ckNothing + ")" : "")).join(" · ")
    + (x.items.length > 5 ? " …" : "") + ".";

  async function api(name, args) {
    const r = await fetch("/api/" + name, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-Book": "1" }, body: JSON.stringify(args || {}),
    });
    let data = null;
    try { data = await r.json(); } catch (_) { /* empty */ }
    if (r.status === 401) { location.reload(); throw new Error("session"); }
    if (!r.ok) throw new Error((data && data.error) || r.statusText);
    return data;
  }
  function toast(text, bad) {
    const t = h("div", { class: "toast" + (bad ? " bad" : "") }, text);
    document.body.append(t);
    setTimeout(() => t.remove(), bad ? 7000 : 2500);
  }
  async function act(fn, okText) {
    try { const r = await fn(); if (okText) toast(okText); return r; }
    catch (e) { toast(L.error + ": " + e.message, true); return null; }
  }
  const fyRange = () => { const y = S.years.find((x) => x.fiscal_year === S.fy); return y ? [y.date_from, y.date_to] : [null, null]; };
  const card = (title, hint, ...body) => h("section", { class: "card" }, h("h2", null, title, hint ? h("span", { class: "hint" }, hint) : null), body);
  const chip = (text, cls) => h("span", { class: "chip " + (cls || "") }, text);

  // --- frame: pages on the left, the person at the bottom left, what happened on the right ------------
  const ICONS = {
    overview: "M3 11.5 12 4l9 7.5M5.5 9.5V20h13V9.5",
    invoices: "M7 3h8l4 4v14H7zM14.5 3v4.5H19M10 12.5h6M10 16.5h6",
    expenses: "M6 3.5h12v17l-2-1.5-2 1.5-2-1.5-2 1.5-2-1.5-2 1.5zM9 8h6M9 11.5h6M9 15h3.5",
    bank: "M4 9.5 12 4l8 5.5zM6 10v7M10 10v7M14 10v7M18 10v7M4 20h16",
    entries: "M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01",
    ledger: "M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5zM5 19.5A1.5 1.5 0 0 0 6.5 21H19",
    opening: "M4 4.5v15M20 12H8M12.5 7.5 8 12l4.5 4.5",
    reports: "M4 20h16M7 16.5v-5M12 16.5V6M17 16.5v-8",
    vat: "M18 6 6 18M8 6.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0zM19 17.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0z",
    periods: "M4.5 6h15v14h-15zM4.5 10h15M8.5 3.5v4M15.5 3.5v4",
    accounts: "M4.5 4.5h6v6h-6zM13.5 4.5h6v6h-6zM4.5 13.5h6v6h-6zM13.5 13.5h6v6h-6z",
    settings: "M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1M15 5v4M9 10v4M17 15v4",
    agents: "M9 3.5v4M15 3.5v4M6.5 7.5h11v3.5a5.5 5.5 0 0 1-11 0zM12 16.5v4",
    panel: "M4 5h16v14H4zM14.5 5v14", burger: "M4 7h16M4 12h16M4 17h16", close: "M6 6l12 12M18 6 6 18",
    logout: "M14 4h5v16h-5M10 8l-4 4 4 4M6 12h10",
  };
  function ico(name) {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("class", "ico"); svg.setAttribute("aria-hidden", "true");
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", ICONS[name]);
    svg.append(p);
    return svg;
  }
  const wide = () => window.matchMedia("(min-width: 1280px)").matches;
  const small = () => window.matchMedia("(max-width: 860px)").matches;
  let shell, main, nav, bar, feed, actBtn, menuPop;
  S.activity = localStorage.getItem("ab.activity") === null ? wide() : localStorage.getItem("ab.activity") === "1";

  function frame() {
    const fySel = h("select", { "aria-label": L.fy, onchange: (e) => { S.fy = parseInt(e.target.value, 10); show(); } },
      S.years.map((y) => h("option", { value: y.fiscal_year, selected: y.fiscal_year === S.fy }, y.label)));
    const company = S.ctx.company || root.dataset.company;
    nav = h("nav", { class: "sidenav", "aria-label": L.menu });
    main = h("main", { class: "view" });
    bar = h("h1", { class: "bar-title" });
    feed = h("div", { class: "feed" });
    actBtn = h("button", { class: "icon-btn", onclick: () => setActivity(!S.activity) }, ico("panel"));
    menuPop = h("div", { class: "profile-menu", hidden: true },
      h("div", { class: "pm-head" }, h("strong", null, L.you), h("div", { class: "small muted" }, L.owner)),
      h("button", { class: "pm-item", onclick: logout }, ico("logout"), L.logout));
    shell = h("div", { class: "shell" },
      h("aside", { class: "side" },
        h("div", { class: "side-top" },
          brand(company),
          h("label", { class: "fy" }, h("span", null, L.fy), fySel)),
        nav,
        h("div", { class: "side-foot" }, menuPop,
          S.ctx.creative_mode ? h("div", { class: "creative", role: "note", title: L.creativeHint }, h("strong", null, L.creative), h("span", null, L.creativeShort)) : null,
          h("button", { class: "profile", "aria-haspopup": "menu", onclick: (e) => { e.stopPropagation(); menuPop.hidden = !menuPop.hidden; } },
            h("span", { class: "avatar" }, (company || "A").trim().charAt(0).toUpperCase()),
            h("span", { class: "who" }, h("span", { class: "name" }, L.you), h("span", { class: "role" }, company))))),
      h("div", { class: "scrim-side", onclick: () => shell.classList.remove("side-open") }),
      h("div", { class: "center" },
        h("header", { class: "bar" },
          h("button", { class: "icon-btn burger", "aria-label": L.menu, onclick: () => shell.classList.toggle("side-open") }, ico("burger")),
          bar, h("div", { class: "grow" }), actBtn),
        main),
      h("aside", { class: "activity", "aria-label": L.activity },
        h("header", null, h("h2", null, L.activity),
          h("button", { class: "icon-btn", "aria-label": L.hideActivity, onclick: () => setActivity(false) }, ico("close"))),
        feed));
    fill(root, shell);
    document.addEventListener("click", () => { menuPop.hidden = true; });
    drawNav();
    setActivity(S.activity, true);
  }
  // The company at the top: with more than one book opened in this browser, a menu to switch between them.
  function brand(company) {
    const inner = [h("div", { class: "mark" }, "AB"),
      h("div", { class: "brand-text" }, h("div", { class: "company" }, company),
        h("div", { class: "sub" }, [S.ctx.org_number, S.ctx.legal_form].filter(Boolean).join(" · ") || "AgentBook"))];
    const others = (S.books || []);
    if (others.length < 2) return h("div", { class: "brand" }, ...inner);
    const pop = h("div", { class: "profile-menu book-menu", role: "menu", hidden: true },
      h("div", { class: "pm-head small muted" }, L.otherBooks),
      others.map((b) => h("button", { class: "pm-item", role: "menuitemradio", "aria-checked": b.book === S.ctx.book ? "true" : "false",
        onclick: async (e) => {
          e.stopPropagation();
          if (b.book === S.ctx.book) { pop.hidden = true; return; }
          const r = await fetch("/switch", { method: "POST", credentials: "same-origin",
            headers: { "Content-Type": "application/json", "X-Book": "1" }, body: JSON.stringify({ book: b.book }) });
          if (r.ok) { location.hash = "overview"; location.reload(); } else toast(L.error);
        } },
        h("span", { class: "avatar small" }, (b.company || "?").trim().charAt(0).toUpperCase()),
        h("span", { class: "who" }, h("span", { class: "name" }, b.company), h("span", { class: "role" }, [b.org_number, b.book].filter(Boolean).join(" · "))),
        b.book === S.ctx.book ? h("span", { class: "check", "aria-hidden": "true" }, "✓") : null)));
    document.addEventListener("click", () => { pop.hidden = true; });
    return h("div", { class: "brand-wrap" },
      h("button", { class: "brand switch", "aria-haspopup": "menu", title: L.switchBook,
                    onclick: (e) => { e.stopPropagation(); pop.hidden = !pop.hidden; } }, ...inner, h("span", { class: "chev", "aria-hidden": "true" }, "▾")),
      pop);
  }
  function drawNav() {
    fill(nav, ...TABS.map((t) => h("button", {
      "aria-current": S.tab === t ? "page" : null,
      onclick: () => { location.hash = t; shell.classList.remove("side-open"); },
    }, ico(t), h("span", { class: "label" }, tabName(t)), t === "entries" && S.drafts ? h("span", { class: "count" }, S.drafts) : null,
      t === "invoices" && S.toSend ? h("span", { class: "count" }, S.toSend) : null,
      t === "bank" && S.bankLeft ? h("span", { class: "count" }, S.bankLeft) : null,
      t === "periods" && S.plansWait ? h("span", { class: "count" }, S.plansWait) : null,
      t === "expenses" && S.toApprove ? h("span", { class: "count" }, S.toApprove) : null)));
    if (bar) bar.textContent = tabName(S.tab);
  }
  async function logout() {
    await fetch("/logout", { method: "POST", credentials: "same-origin", headers: { "X-Book": "1" } }).catch(() => null);
    location.href = "/";
  }

  // --- activity: the book's history, newest first, who did what ----------------------------------------
  function setActivity(on, quiet) {
    S.activity = on;
    if (!quiet) localStorage.setItem("ab.activity", on ? "1" : "0");
    shell.classList.toggle("with-activity", on);
    actBtn.setAttribute("aria-pressed", on ? "true" : "false");
    actBtn.setAttribute("aria-label", on ? L.hideActivity : L.showActivity);
    actBtn.title = on ? L.hideActivity : L.showActivity;
    if (on) loadActivity();
  }
  const dayKey = (d) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  function dayLabel(d) {
    const today = new Date(), y = new Date(); y.setDate(today.getDate() - 1);
    if (dayKey(d) === dayKey(today)) return L.today;
    if (dayKey(d) === dayKey(y)) return L.yesterday;
    return d.toLocaleDateString(LANG === "sv" ? "sv-SE" : "en-GB", { day: "numeric", month: "long", year: d.getFullYear() === today.getFullYear() ? undefined : "numeric" });
  }
  function what(x) {
    const d = x.detail || {};
    let key = x.action;
    if (key === "invoice_issued" && d.kind === "credit") key = "credit_issued";
    const verb = (d.n > 1 && L.act[key + "_n"]) || L.act[key] || x.action.replace(/_/g, " ");
    const extra = [];
    if (d.voucher) extra.push(d.voucher);
    if (d.number) extra.push(String(d.number));
    if (d.name && (key === "customer_created" || key === "template_created" || key === "account_added" || key.startsWith("agent_key") || key.startsWith("expense_person") || key.startsWith("plan_"))) extra.push(d.name);
    if (d.person && /^expenses?_/.test(key)) extra.push(d.person);
    if (d.n > 1) extra.push("(" + d.n + " " + L.nExp + ")");
    if (d.code && key.startsWith("bank_statement")) extra.push(d.code + (d.date_from ? " " + d.date_from + " – " + d.date_to : ""));
    if (d.code && key.startsWith("account_")) extra.unshift(d.code);
    if (d.month) extra.push(monthName(d.month));
    if (d.fiscal_year && key.startsWith("fiscal_year")) extra.push(String(d.fiscal_year));
    const amount = d.amount_cents !== undefined ? d.amount_cents : d.total_cents;
    return [verb + (extra.length ? " " + extra.join(" ") : ""), amount !== undefined && amount !== null ? money(amount) + " kr" : null];
  }
  async function loadActivity() {
    if (!S.activity || !feed) return;
    let rows;
    try { rows = (await api("book_history", { limit: 60 })).history; } catch (_) { return; }
    const newest = rows.length ? rows[0].id || rows[0].at : null;
    if (newest === S.lastSeen && feed.childElementCount) return;
    S.lastSeen = newest;
    if (!rows.length) return fill(feed, h("p", { class: "muted small pad" }, L.noActivity));
    // One thing done is one line: an invoice's or a payment's verification is not listed again as
    // created and posted, a verification created and posted is one line, and a draft issued at once
    // is only the issue.
    const byInvoice = new Set(rows.filter((x) => x.entry_id && /^(invoice_(issued|payment)|expense_report_(approved|paid))$/.test(x.action)).map((x) => x.entry_id));
    const postedIds = new Set(rows.filter((x) => x.action === "posted").map((x) => x.entry_id));
    const issuedBy = new Set(rows.filter((x) => x.action === "invoice_issued" && x.detail).map((x) => x.by + ":" + x.detail.invoice));
    const createdTotal = {};
    rows.forEach((x) => { if (x.action === "created" && x.detail) createdTotal[x.entry_id] = x.detail.total_cents; });
    const shown = rows.filter((x) => !((x.action === "created" || x.action === "posted") && byInvoice.has(x.entry_id))
      && !(x.action === "created" && postedIds.has(x.entry_id))
      && !(/^(invoice|credit_note)_drafted$/.test(x.action) && x.detail && issuedBy.has(x.by + ":" + x.detail.invoice)));
    const atOf = (x) => new Date(x.at.endsWith("Z") ? x.at : x.at + "Z");
    const merged = [];
    for (const x of shown) {
      const prev = merged[merged.length - 1];
      if (prev && x.action === "expense_created" && prev.action === "expense_created" && prev.by === x.by && prev.detail && x.detail
        && prev.detail.person === x.detail.person && dayKey(atOf(prev)) === dayKey(atOf(x))) {
        prev.detail = { ...prev.detail, n: (prev.detail.n || 1) + 1, total_cents: (prev.detail.total_cents || 0) + (x.detail.total_cents || 0) };
        continue;
      }
      merged.push({ ...x, detail: x.detail ? { ...x.detail } : x.detail });
    }
    const out = []; let day = null, gone = false; // what was done before the book was emptied has nothing left to open
    for (const x of merged) {
      const at = new Date(x.at.endsWith("Z") ? x.at : x.at + "Z");
      if (dayKey(at) !== day) { day = dayKey(at); out.push(h("div", { class: "day" }, dayLabel(at))); }
      const person = x.by === "person", sys = !x.by || x.by === "agentbook";
      if (x.action === "posted" && createdTotal[x.entry_id] !== undefined) x.detail = { ...(x.detail || {}), total_cents: createdTotal[x.entry_id] };
      const [text, amount] = what(x);
      const d = x.detail || {};
      if (x.action === "book_emptied" || x.action === "book_started_over") gone = true;
      const open = gone ? null : d.report && x.action !== "expense_report_rejected" ? () => openReport(d.report)
        : x.entry_id && x.action !== "draft_deleted" ? () => openEntry(x.entry_id)
        : d.invoice && !/deleted/.test(x.action) ? () => openInvoice(d.invoice) : null;
      out.push(h(open ? "button" : "div", { class: "event" + (open ? " click" : ""), onclick: open },
        h("span", { class: "avatar small" + (person ? " you" : sys ? " sys" : "") }, person ? L.you.charAt(0) : (sys ? "A" : x.by.charAt(0).toUpperCase())),
        h("span", { class: "ev-body" },
          h("span", { class: "ev-line" }, h("strong", null, person ? L.you : sys ? L.system : x.by), " ", text),
          h("span", { class: "ev-meta" }, at.toLocaleTimeString(LANG === "sv" ? "sv-SE" : "en-GB", { hour: "2-digit", minute: "2-digit" }),
            amount ? " · " + amount : ""))));
    }
    fill(feed, out);
  }
  setInterval(async () => {
    if (document.hidden || !shell) return;
    const before = [S.drafts, S.toSend, S.toApprove, S.bankLeft, S.plansWait];
    try { await refreshCtx(); } catch (_) { return; }
    if (S.activity) loadActivity();
    if (before[0] !== S.drafts || before[1] !== S.toSend || before[2] !== S.toApprove || before[3] !== S.bankLeft || before[4] !== S.plansWait) drawNav();
  }, 20000);
  async function refreshCtx() {
    S.ctx = await api("agent_context");
    S.drafts = S.ctx.drafts_waiting || 0;
    S.toSend = (S.ctx.invoicing && S.ctx.invoicing.waiting_to_send) || 0;
    S.toApprove = (S.ctx.expenses && S.ctx.expenses.to_approve) || 0;
    S.bankLeft = (S.ctx.bank && S.ctx.bank.unbooked_rows) || 0;
    S.plansWait = (S.ctx.accrual_plans && S.ctx.accrual_plans.to_approve) || 0;
    if (nav) drawNav();
  }
  async function show() {
    const [tab, sub] = (location.hash.slice(1) || "overview").split("/");
    S.tab = TABS.includes(tab) ? tab : "overview";
    if (sub) S.sub[S.tab] = decodeURIComponent(sub);
    drawNav();
    fill(main, h("p", { class: "loading" }, "…"));
    try { await VIEWS[S.tab](); }
    catch (e) { fill(main, h("div", { class: "note bad" }, L.error + ": " + e.message)); }
    loadActivity();
  }

  // --- drawer --------------------------------------------------------------------------------------------
  function drawer(...body) {
    const scrim = h("div", { class: "scrim", onclick: () => closeDrawer() });
    const d = h("aside", { class: "drawer", role: "dialog" }, h("button", { class: "btn small close", onclick: () => closeDrawer() }, L.closeX), body);
    closeDrawer();
    document.body.append(scrim, d);
    document.addEventListener("keydown", escClose);
    return d;
  }
  function closeDrawer() {
    document.querySelectorAll(".scrim, .drawer").forEach((x) => x.remove());
    document.removeEventListener("keydown", escClose);
  }
  function escClose(e) { if (e.key === "Escape") closeDrawer(); }

  // --- the files the book keeps: added here or by the agent, shown where they belong -----------------------
  const fileId = (d) => { const m = /^file:(\d+)$/.exec((d && d.ref) || ""); return m ? m[1] : null; };
  const fileUrl = (id) => "/document/" + id;
  const isPicture = (d) => /^image\/(jpeg|png|gif|webp)$/.test(d.type || "");
  const kb = (n) => (n < 1024 * 1024 ? Math.max(1, Math.round(n / 1024)) + " kB" : (n / 1024 / 1024).toFixed(1).replace(".", LANG === "sv" ? "," : ".") + " MB");
  const fileErr = (e) => L.fl.err[(e.message || "").split(":")[0]] || e.message;
  async function putFile(f) {
    return api("manage_files", { action: "add", name: f.name, content_base64: b64(await f.arrayBuffer()) });
  }
  // A button that takes a file and does something with its ref.
  function fileButton(label, use, opts) {
    const inp = h("input", { type: "file", hidden: true, multiple: Boolean(opts && opts.many), accept: ".pdf,.jpg,.jpeg,.png,.heic,.webp,.gif,.tif,.tiff,.xlsx,.docx,.csv,.txt,.xml,.eml,image/*,application/pdf", onchange: async () => {
      btn.disabled = true;
      try {
        for (const f of inp.files) { const got = await putFile(f); if (got.already_here && opts && opts.many) toast(f.name + ": " + L.fl.here); if (use) await use(got); }
        toast(L.saved);
        if (opts && opts.after) opts.after();
      } catch (e) { toast(L.error + ": " + fileErr(e), true); }
      btn.disabled = false; inp.value = "";
    } });
    const btn = h("button", { class: "btn small", type: "button", onclick: () => inp.click() }, label);
    return h("span", null, inp, btn);
  }

  async function openEntry(id) {
    const e = await api("manage_journal_entry", { action: "get", entry_id: id });
    const sumD = e.lines.reduce((s, l) => s + l.debit_cents, 0), sumC = e.lines.reduce((s, l) => s + l.credit_cents, 0);
    const after = async () => { closeDrawer(); await refreshCtx(); show(); };
    const actions = h("div", { class: "row section-gap" });
    if (e.status === "draft") {
      actions.append(
        h("button", { class: "btn primary", onclick: async () => { if (confirm(L.confirmPost) && await act(() => api("post_journal_entry", { entry_id: e.id }), L.posted)) after(); } }, L.post),
        h("button", { class: "btn danger", onclick: async () => { if (confirm(L.confirmDelete) && await act(() => api("manage_journal_entry", { action: "delete", entry_id: e.id }))) after(); } }, L.del));
    } else if (!e.reversed_by && !e.reverses) {
      actions.append(h("button", { class: "btn", onclick: async () => {
        const reason = prompt(L.voidPrompt);
        if (reason === null) return;
        const r = await act(() => api("manage_journal_entry", { action: "void", entry_id: e.id, reason }));
        if (r) { await refreshCtx(); openEntry(r.id); show(); }
      } }, L.correct));
    }
    if (e.status === "posted" && S.ctx.creative_mode && !e.reversed_by) {
      actions.append(h("button", { class: "btn danger", onclick: async () => {
        if (confirm(L.confirmDelTest) && await act(() => api("manage_journal_entry", { action: "delete", entry_id: e.id }), L.removed)) after();
      } }, L.delTest));
    }
    const link = (x) => h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); openEntry(x.id); } }, x.voucher || ("#" + x.id));
    drawer(
      h("h2", null, (e.voucher || L.draft) + " · " + e.description),
      h("div", { class: "row" }, chip(e.status === "draft" ? L.draft : L.posted, e.status === "draft" ? "draft" : "good"), h("span", { class: "muted" }, e.date)),
      h("dl", { class: "facts" },
        h("dt", null, L.createdBy), h("dd", null, who(e.created_by) + " · " + e.created_at.replace("T", " ").slice(0, 16)),
        e.posted_by ? [h("dt", null, L.postedBy), h("dd", null, who(e.posted_by) + " · " + e.posted_at.replace("T", " ").slice(0, 16))] : null,
        e.reference ? [h("dt", null, L.reference), h("dd", null, e.reference)] : null,
        e.reverses ? [h("dt", null, L.reverses), h("dd", null, link(e.reverses))] : null,
        e.reversed_by ? [h("dt", null, L.reversedBy), h("dd", null, link(e.reversed_by))] : null),
      h("h3", null, L.lines),
      h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, L.account), h("th", null, ""), h("th", { class: "num" }, L.debit), h("th", { class: "num" }, L.credit))),
        h("tbody", null, e.lines.map((l) => h("tr", null, h("td", { class: "code" }, l.account_code),
          h("td", null, l.account_name, l.description ? h("div", { class: "small muted" }, l.description) : null),
          h("td", { class: "num" }, l.debit_cents ? money(l.debit_cents) : ""), h("td", { class: "num" }, l.credit_cents ? money(l.credit_cents) : ""))),
          h("tr", { class: "sum" }, h("td", null, L.sum), h("td"), numTd(sumD), numTd(sumC))))),
      h("h3", null, L.documents),
      e.documents.length ? h("ul", null, e.documents.map((d) => h("li", null,
        fileId(d) ? h("a", { href: fileUrl(fileId(d)), target: "_blank", rel: "noopener" }, d.label) : d.url ? h("a", { href: d.url, target: "_blank", rel: "noopener noreferrer" }, d.label) : d.label,
        d.ref && d.ref.startsWith("plan:") ? [" · ", h("a", { class: "small", href: "#periods", onclick: (ev) => { ev.preventDefault(); openPlan(parseInt(d.ref.slice(5), 10)); } }, L.show)] : d.ref && d.ref.startsWith("bank:") ? [" · ", h("a", { class: "small", href: "#bank/" + d.ref.slice(5).split("#")[0], onclick: () => closeDrawer() }, L.bk.stmt)] : d.ref && !fileId(d) ? h("span", { class: "muted small" }, " · " + d.ref) : null,
        h("span", { class: "muted small" }, " · " + who(d.added_by)),
        fileId(d) && isPicture(d) ? h("a", { href: fileUrl(fileId(d)), target: "_blank", rel: "noopener" }, h("img", { class: "doc-picture", src: fileUrl(fileId(d)), alt: d.label, loading: "lazy" })) : null))) : h("p", { class: "empty" }, L.noDocs),
      fileButton(L.fl.add, (f) => api("manage_journal_entry_document", { action: "attach", entry_id: e.id, documents: [{ ref: f.ref }] }), { after: () => { openEntry(e.id); loadActivity(); } }),
      (e.documents_removed || []).length ? h("ul", { class: "muted small" }, e.documents_removed.map((d) => h("li", null, h("s", null, d.label), " — " + L.removed + ": " + (d.removed_reason || "")))) : null,
      actions,
      h("h3", null, L.history),
      h("ul", { class: "small muted" }, (e.history || []).map((x) => h("li", null, x.at.replace("T", " ").slice(0, 16) + " · " + who(x.by) + " · " + x.action))));
  }

  function entriesTable(rows, opts) {
    opts = opts || {};
    if (!rows.length) return h("p", { class: "empty" }, L.none);
    return h("div", { class: "table-wrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, L.voucher), h("th", null, L.date), h("th", null, L.text),
        h("th", { class: "num" }, L.amount), h("th", { class: "hide-sm" }, L.docs), opts.actions ? h("th") : null)),
      h("tbody", null, rows.map((r) => h("tr", { class: "click", onclick: () => openEntry(r.id) },
        h("td", { class: "code" }, r.voucher || chip(L.draft, "draft")), h("td", { class: "code" }, r.date),
        h("td", null, r.description, r.reversed_by ? h("span", { class: "muted small" }, " · " + L.reversedBy.toLowerCase()) : null),
        numTd(r.total_cents), h("td", { class: "hide-sm muted" }, r.documents ? "📎 " + r.documents : (r.status === "posted" && r.origin !== "sie" && !r.reverses ? "—" : "")),
        opts.actions ? h("td", { class: "num" }, opts.actions(r)) : null)))));
  }

  // --- views -----------------------------------------------------------------------------------------------
  const VIEWS = {};

  function vatPeriods() {
    const [from, to] = fyRange();
    const vp = S.ctx.vat_period, out = [];
    if (vp === "none" || !from) return out;
    if (vp === "yearly") return [{ label: String(S.fy), from, to }];
    let m = from.slice(0, 7);
    while (m <= to.slice(0, 7)) {
      const y = +m.slice(0, 4), mo = +m.slice(5);
      if (vp === "monthly") out.push({ label: monthName(m), from: m + "-01", to: m + "-" + String(new Date(y, mo, 0).getDate()).padStart(2, "0") });
      else if (mo % 3 === 0) out.push({ label: y + " kv" + mo / 3, from: y + "-" + String(mo - 2).padStart(2, "0") + "-01", to: m + "-" + String(new Date(y, mo, 0).getDate()).padStart(2, "0") });
      const n = new Date(y, mo, 1); m = n.getFullYear() + "-" + String(n.getMonth() + 1).padStart(2, "0");
    }
    return out;
  }
  function currentVatPeriod() {
    const ps = vatPeriods(), today = S.ctx.today;
    return ps.find((p) => p.from <= today && today <= p.to) || ps[ps.length - 1];
  }

  function findingText(f) {
    const title = L.f[f.code] || f.code;
    let detail = "";
    if (f.label) detail = f.label + (f.due_date ? " · " + f.due_date : "");
    else if (f.count !== undefined) detail = String(f.count);
    else if (f.months) detail = f.months.map(monthName).slice(0, 4).join(", ") + (f.months.length > 4 ? " …" : "");
    else if (f.accounts) detail = f.accounts.join(", ");
    else if (f.result_cents !== undefined) detail = f.fiscal_year + ": " + money(f.result_cents);
    return [title, detail];
  }
  const FINDING_TAB = { DRAFTS: "entries/draft", NO_DOCUMENT: "entries/nodocs", FILE_DAMAGED: "entries/files", FILES_UNATTACHED: "entries/files", BANK_ROWS_UNBOOKED: "bank/all", BANK_DIFFERS: "bank/all", BANK_STATEMENT_GAP: "bank/all", MONTHS_OPEN: "periods", PLANS_TO_APPROVE: "periods", PLANS_DUE: "periods", PLAN_SOURCE_REVERSED: "periods", FILING_OVERDUE: "vat",
    FILING_DUE_SOON: "vat", VAT_ACCOUNT_UNMAPPED: "vat", BRIDGE_UNBALANCED: "opening", IB_DIFFERS: "opening", IB_MISSING: "opening", NO_COMPANY: "settings",
    EMPTY_BOOK: "settings", YEAR_NOT_CLOSED: "reports/income", VOUCHER_GAPS: "entries",
    INVOICES_OVERDUE: "invoices/overdue", INVOICES_TO_SEND: "invoices/to_send", INVOICES_NOT_SENT: "invoices/to_send", REMINDERS_DUE: "invoices/overdue" };

  async function markFiled(d, after) {
    const ref = prompt(L.refPrompt, "");
    if (ref === null) return;
    const filed = prompt(L.datePrompt, S.ctx.today);
    if (!filed) return;
    if (await act(() => api("manage_statutory_filing", { action: "record", kind: d.kind, period_from: d.period_from, period_to: d.period_to,
      due_date: d.due_date, filed_at: filed, reference: ref || null }), L.saved)) after();
  }

  VIEWS.overview = async () => {
    const [from, to] = fyRange();
    const vp = currentVatPeriod();
    const [check, inc, tb, drafts, recent, cal, vat] = await Promise.all([
      api("check_books"), api("accounting_reports", { type: "income_statement", fiscal_year: S.fy }),
      api("accounting_reports", { type: "trial_balance", fiscal_year: S.fy }),
      api("manage_journal_entry", { action: "list", status: "draft", limit: 20 }),
      api("manage_journal_entry", { action: "list", fiscal_year: S.fy, status: "posted", newest_first: true, limit: 8 }),
      api("statutory_deadlines", { days: 120 }),
      vp ? api("prepare_vat_return", { from: vp.from, to: vp.to }) : Promise.resolve(null)]);
    const [aging, toSend] = await Promise.all([api("ar_aging_report"), api("manage_invoice", { action: "list", status: "to_send", limit: 20 })]);
    const sendRows = toSend.invoices.filter((r) => r.waiting_to_send);
    const bank = tb.accounts.filter((a) => a.account_code.startsWith("19"));
    const cash = bank.reduce((s, a) => s + a.closing_cents, 0);
    const kpi = (label, value, note, cls) => h("div", { class: "card kpi" }, h("div", { class: "label" }, label),
      h("div", { class: "value" + (cls ? " " + cls : "") }, value), note ? h("div", { class: "kpi-note" }, note) : null);
    const reload = () => { refreshCtx(); show(); };
    fill(main, 
      S.ctx.setup ? h("div", { class: "note warn" + " gap-below" }, L.setup) : null,
      h("div", { class: "grid kpis" },
        kpi(L.result, short(inc.net_result_cents) + " kr", from + " – " + (S.ctx.today < to ? S.ctx.today : to)),
        kpi(L.cash, short(cash) + " kr", bank.length ? bank.map((a) => a.account_code).join(", ") : L.nobank),
        kpi(L.vatPeriod, vat ? short(Math.abs(vat.net_to_pay_cents)) + " kr" : "—", vat ? vp.label + " · " + (vat.net_to_pay_cents >= 0 ? L.toPay : L.toGet) : S.ctx.vat_period),
        kpi(L.receivables, short(aging.totals.total) + " kr", aging.totals.total - aging.totals.current
          ? short(aging.totals.total - aging.totals.current) + " kr " + L.overdueN : (drafts.total ? drafts.total + " " + L.drafts.toLowerCase() : ""))),
      h("div", { class: "grid two section-gap" },
        card(L.attention, null, check.findings.length ? check.findings.map((f) => {
          const [title, detail] = findingText(f);
          const tab = FINDING_TAB[f.code];
          return h("div", { class: "finding" }, h("span", { class: "sev " + f.severity }), h("div", { class: "grow" },
            h("div", null, title), detail ? h("div", { class: "small muted" }, detail) : null),
          tab ? h("button", { class: "btn small", onclick: () => { location.hash = tab; } }, L.show) : null);
        }) : h("p", { class: "note good" }, L.allGood)),
        card(L.deadlines, null, cal.deadlines.filter((d) => d.status !== "filed" || d.days_left >= -30).length ?
          h("div", { class: "table-wrap" }, h("table", null, h("tbody", null, cal.deadlines.slice(0, 8).map((d) => h("tr", null,
            h("td", null, d.label, h("div", { class: "small muted" }, d.period_from + " – " + d.period_to)),
            h("td", { class: "code" }, d.due_date),
            h("td", null, chip(L[{ filed: "filed", overdue: "overdue", due_soon: "dueSoon", upcoming: "upcoming" }[d.status]],
              { filed: "good", overdue: "bad", due_soon: "draft" }[d.status])),
            h("td", { class: "num" }, d.status !== "filed" && d.days_left < 30 ? h("button", { class: "btn small", onclick: () => markFiled(d, reload) }, L.markFiled) : null))))))
          : h("p", { class: "empty" }, L.none), cal.note && LANG === "en" ? h("p", { class: "small muted" }, cal.note) : null)),
      sendRows.length ? h("div", { class: "section-gap" }, card(L.waiting, L.toSend, invoiceTable(sendRows))) : null,
      drafts.total ? h("div", { class: "section-gap" }, card(L.waiting, L.waitingHint, entriesTable(drafts.entries, { actions: (r) => [
        h("button", { class: "btn small primary", onclick: async (ev) => { ev.stopPropagation(); if (await act(() => api("post_journal_entry", { entry_id: r.id }), L.posted)) reload(); } }, L.post), " ",
        h("button", { class: "btn small danger", onclick: async (ev) => { ev.stopPropagation(); if (confirm(L.confirmDelete) && await act(() => api("manage_journal_entry", { action: "delete", entry_id: r.id }))) reload(); } }, L.del)] }))) : null,
      h("div", { class: "section-gap" }, card(L.recent, null, entriesTable(recent.entries))));
  };

  // --- invoices --------------------------------------------------------------------------------------------
  const STATE_CLS = { draft: "draft", unpaid: "", partly_paid: "draft", paid: "good", overdue: "bad", credited: "closed", credit_note: "closed" };
  const parseKr = (v) => {
    const n = parseFloat(String(v || "").replace(/\s/g, "").replace(/\u2212/g, "-").replace(",", "."));
    return Number.isFinite(n) ? Math.round(n * 100) : null;
  };
  const mailOn = () => S.ctx.invoicing && S.ctx.invoicing.mail && S.ctx.invoicing.mail.configured;
  const invTitle = (r) => (r.kind === "credit" ? (LANG === "sv" ? "Kreditfaktura " : "Credit note ") : (LANG === "sv" ? "Faktura " : "Invoice ")) + (r.number || L.draft);

  function invoiceTable(rows) {
    if (!rows.length) return h("p", { class: "empty" }, L.none);
    return h("div", { class: "table-wrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, L.invNo), h("th", null, L.customer), h("th", { class: "hide-sm" }, L.invDate),
        h("th", { class: "hide-sm" }, L.dueDate), h("th", { class: "num" }, L.total), h("th", { class: "num" }, L.left), h("th", null, L.status))),
      h("tbody", null, rows.map((r) => h("tr", { class: "click", onclick: () => openInvoice(r.id) },
        h("td", { class: "code" }, r.number ? String(r.number) : chip(L.draft, "draft")),
        h("td", null, r.customer), h("td", { class: "code hide-sm" }, r.invoice_date), h("td", { class: "code hide-sm" }, r.due_date || ""),
        numTd(r.kind === "credit" ? -r.total_cents : r.total_cents), h("td", { class: "num" }, r.outstanding_cents ? money(r.outstanding_cents) : ""),
        h("td", null, chip(L.st[r.state] || r.state, STATE_CLS[r.state]),
          r.waiting_to_send ? chip(L.waitingSend, "draft") : (r.status === "issued" && !r.sent_at && r.state !== "credited" ? h("span", { class: "small muted" }, " " + L.notSent) : null)))))));
  }

  async function openInvoice(id) {
    const r = await api("manage_invoice", { action: "get", invoice_id: id });
    const after = async (keepId) => { await refreshCtx(); show(); if (keepId) openInvoice(keepId); else closeDrawer(); };
    const lines = r.lines.map((l) => h("tr", null, h("td", null, l.description), h("td", { class: "num" }, String(l.quantity).replace(".", LANG === "sv" ? "," : ".") + (l.unit ? " " + l.unit : "")),
      h("td", { class: "num hide-sm" }, money(l.unit_price_cents)), h("td", { class: "num hide-sm muted" }, l.vat_rate + " %"), numTd(l.net_cents)));
    const tot = [h("tr", { class: "sub" }, h("td", { colspan: 4 }, L.netEx), numTd(r.net_cents))]
      .concat(r.vat_by_rate.filter((v) => v.vat_cents).map((v) => h("tr", { class: "sub" }, h("td", { colspan: 4 }, L.vatRate + " " + v.vat_rate + " %"), numTd(v.vat_cents))))
      .concat([h("tr", { class: "total" }, h("td", { colspan: 4 }, L.toPayT), numTd(r.total_cents))]);
    const actions = h("div", { class: "row section-gap" });
    const compose = h("div");
    const pdf = r.pdf_link || r.preview_link;
    if (pdf) actions.append(h("a", { class: "btn", href: pdf, target: "_blank", rel: "noopener noreferrer" }, r.status === "draft" ? L.preview : L.openPdf));
    if (r.status === "draft") {
      actions.append(
        h("button", { class: "btn", onclick: () => editInvoice(r) }, L.edit),
        h("button", { class: "btn primary", onclick: async () => { if (confirm(L.confirmIssue) && await act(() => api("manage_invoice", { action: "issue", invoice_id: r.id }), L.saved)) after(r.id); } }, L.issue),
        h("button", { class: "btn danger", onclick: async () => { if (confirm(L.confirmDelete) && await act(() => api("manage_invoice", { action: "delete", invoice_id: r.id }))) after(); } }, L.del));
    } else {
      actions.append(h("button", { class: "btn" + (r.send_request ? "" : " primary"), onclick: () => composeMail(r, compose, after) }, L.sendDots),
        h("button", { class: "btn", onclick: async () => {
          const note = prompt(L.markSentPrompt, "");
          if (note !== null && await act(() => api("manage_invoice", { action: "mark_sent", invoice_id: r.id, note }), L.saved)) after(r.id);
        } }, L.markSent));
      if (r.kind === "invoice" && r.outstanding_cents > 0) actions.append(h("button", { class: "btn", onclick: async () => {
        const amount = prompt(L.payPrompt, (r.outstanding_cents / 100).toFixed(2).replace(".", ","));
        if (amount === null) return;
        const paidOn = prompt(L.payDate, S.ctx.today);
        if (!paidOn) return;
        if (await act(() => api("record_invoice_payment", { invoice_id: r.id, amount_cents: parseKr(amount), paid_on: paidOn }), L.saved)) after(r.id);
      } }, L.pay));
      if (r.kind === "invoice" && r.state !== "credited" && !r.credit_notes.some((c) => c.status === "draft")) actions.append(h("button", { class: "btn danger", onclick: async () => {
        const reason = prompt(L.creditPrompt, "");
        if (reason === null) return;
        const c = await act(() => api("create_credit_note", { invoice_id: r.id, reason }), L.saved);
        if (c) after(c.id);
      } }, L.creditAll));
    }
    const req = r.send_request;
    const link = (x, text) => h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); openInvoice(x.id); } }, text);
    drawer(
      h("h2", null, invTitle(r) + " · " + r.customer.name),
      h("div", { class: "row" }, chip(L.st[r.state] || r.state, STATE_CLS[r.state]), r.waiting_to_send ? chip(L.waitingSend, "draft") : null,
        r.sent_at ? h("span", { class: "muted small" }, L.sentOn + " " + r.sent_at.slice(0, 10)) : null),
      h("dl", { class: "facts" },
        h("dt", null, L.invDate), h("dd", null, r.invoice_date),
        r.due_date ? [h("dt", null, L.dueDate), h("dd", null, r.due_date)] : null,
        r.ocr ? [h("dt", null, L.ocr), h("dd", { class: "code" }, r.ocr)] : null,
        r.your_reference ? [h("dt", null, L.yourRef), h("dd", null, r.your_reference)] : null,
        r.our_reference ? [h("dt", null, L.ourRef), h("dd", null, r.our_reference)] : null,
        r.vat_treatment !== "domestic" ? [h("dt", null, L.treatment), h("dd", null, L.treat[r.vat_treatment] || r.vat_treatment)] : null,
        r.verification ? [h("dt", null, L.voucher), h("dd", null, h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); openEntry(r.verification.id); } }, r.verification.voucher))] : null,
        r.credits ? [h("dt", null, L.creditsInv), h("dd", null, link(r.credits, String(r.credits.number)))] : null,
        r.credit_notes.length ? [h("dt", null, L.creditNotes), h("dd", null, r.credit_notes.map((c, i) => [i ? ", " : "", link(c, c.number ? String(c.number) : L.draft)]))] : null,
        r.kind === "invoice" && r.status === "issued" ? [h("dt", null, L.left), h("dd", null, money(r.outstanding_cents) + " kr")] : null),
      req ? h("div", { class: "note warn section-gap" }, h("strong", null, L.prepared), " · " + L.preparedBy + " " + who(req.prepared_by),
        h("div", { class: "small" }, L.to + ": " + req.to.join(", ") + (req.cc && req.cc.length ? " · " + L.cc + ": " + req.cc.join(", ") : "")),
        h("div", { class: "small" }, L.subject + ": " + req.subject), req.message ? h("p", { class: "pre small" }, req.message) : null,
        h("div", { class: "row" }, h("button", { class: "btn small primary", disabled: !mailOn(), onclick: async () => {
          if (await act(() => api("manage_invoice", { action: "send", invoice_id: r.id }), L.sentOk)) after(r.id);
        } }, L.sendNow), h("button", { class: "btn small", onclick: async () => {
          if (await act(() => api("manage_invoice", { action: "cancel_send", invoice_id: r.id }))) after(r.id);
        } }, L.cancelSend)), mailOn() ? null : h("p", { class: "small" }, L.noMail)) : null,
      h("h3", null, L.lines),
      h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, L.text), h("th", { class: "num" }, L.qty), h("th", { class: "num hide-sm" }, L.price),
          h("th", { class: "num hide-sm" }, L.vatRate), h("th", { class: "num" }, L.amount))),
        h("tbody", null, lines, tot))),
      r.note ? h("p", { class: "small muted" }, r.note) : null,
      actions, compose,
      r.payments.length ? [h("h3", null, L.payments), h("ul", { class: "small" }, r.payments.map((p) => h("li", null,
        p.paid_on + " · " + money(p.amount_cents) + " kr · " + p.account_code + (p.voucher ? " · " + p.voucher : "") + " · " + who(p.by))))] : null,
      r.sends.length ? [h("h3", null, L.sends), h("ul", { class: "small muted" }, r.sends.map((x) => h("li", null,
        x.at.replace("T", " ").slice(0, 16) + " · " + (x.kind === "reminder" ? L.reminder + " · " : "") + (x.channel === "email" ? x.recipients + " × e-post" : (x.note || L.markSent.toLowerCase())) +
        " · " + who(x.sent_by) + (x.prepared_by && x.prepared_by !== x.sent_by ? " (" + L.preparedBy + " " + who(x.prepared_by) + ")" : ""))))] : null);
  }

  function composeMail(r, box, after) {
    const req = r.send_request || {};
    const to = h("input", { type: "text", value: (req.to || []).join(", ") || r.customer.email || "" });
    const cc = h("input", { type: "text", value: (req.cc || []).join(", ") || r.customer.cc || "" });
    const subject = h("input", { type: "text", value: req.subject || "", placeholder: invTitle(r) + " · " + (S.ctx.company || "") });
    const msg = h("textarea", { rows: 5 }, req.message || "");
    fill(box, h("form", { class: "settings section-gap", onsubmit: async (e) => {
      e.preventDefault();
      if (await act(() => api("manage_invoice", { action: "send", invoice_id: r.id, to: to.value, cc: cc.value, subject: subject.value || null, message: msg.value }), L.sentOk)) after(r.id);
    } }, h("label", null, h("span", null, L.to), to), h("label", null, h("span", null, L.cc), cc), h("label", null, h("span", null, L.subject), subject),
    h("label", null, h("span", null, L.message), msg), mailOn() ? null : h("p", { class: "note warn small" }, L.noMail),
    h("button", { class: "btn primary", type: "submit", disabled: !mailOn() }, L.sendNow)));
  }

  async function editInvoice(r) {
    const cs = (await api("manage_customer", { action: "list" })).customers;
    if (!cs.length) { toast(L.newCustomer + "…"); editCustomer(null); return; }
    const sel = h("select", null, cs.map((c) => h("option", { value: c.id, selected: r && r.customer_id === c.id }, c.name)));
    const v = (x) => (r && r[x]) || "";
    const date = h("input", { type: "date", value: v("invoice_date") || S.ctx.today });
    const due = h("input", { type: "date", value: v("due_date") });
    const deliv = h("input", { type: "date", value: v("delivery_date") });
    const yref = h("input", { type: "text", value: v("your_reference") }), oref = h("input", { type: "text", value: v("our_reference") });
    const treat = h("select", null, Object.entries(L.treat).map(([k, t]) => h("option", { value: k, selected: (v("vat_treatment") || "domestic") === k }, t)));
    const note = h("textarea", { rows: 2 }, v("note"));
    const body = h("tbody");
    const row = (l) => {
      const tr = h("tr", null,
        h("td", null, h("input", { type: "text", class: "w-desc", value: (l && l.description) || "" })),
        h("td", null, h("input", { type: "text", class: "w-num", value: l ? String(l.quantity).replace(".", ",") : "1" })),
        h("td", null, h("input", { type: "text", class: "w-unit", value: (l && l.unit) || "" })),
        h("td", null, h("input", { type: "text", class: "w-num", value: l ? (l.unit_price_cents / 100).toFixed(2).replace(".", ",") : "" })),
        h("td", null, h("select", null, [25, 12, 6, 0].map((x) => h("option", { value: x, selected: (l ? l.vat_rate : 25) === x }, x + " %")))),
        h("td", null, h("button", { class: "btn small", type: "button", onclick: () => tr.remove() }, "×")));
      body.append(tr);
    };
    (r && r.lines && r.lines.length ? r.lines : [null]).forEach(row);
    const form = h("form", { class: "settings", onsubmit: async (e) => {
      e.preventDefault();
      const lines = [...body.querySelectorAll("tr")].map((tr) => {
        const [d, q, u, p] = [...tr.querySelectorAll("input")].map((x) => x.value);
        return { description: d, quantity: parseFloat(q.replace(",", ".")), unit: u || null, unit_price_cents: parseKr(p), vat_rate: parseInt(tr.querySelector("select").value, 10) };
      }).filter((l) => l.description);
      const args = { action: r && r.id ? "update" : "create", invoice_id: r && r.id, customer_id: parseInt(sel.value, 10), invoice_date: date.value,
        due_date: due.value || null, delivery_date: deliv.value || null, your_reference: yref.value, our_reference: oref.value,
        vat_treatment: treat.value, note: note.value, lines };
      const saved = await act(() => api("manage_invoice", args), L.saved);
      if (saved) { await refreshCtx(); show(); openInvoice(saved.id); }
    } },
    h("label", null, h("span", null, L.customer), sel),
    h("div", { class: "grid three" }, h("label", null, h("span", null, L.invDate), date), h("label", null, h("span", null, L.dueDate), due), h("label", null, h("span", null, L.delivery), deliv)),
    h("div", { class: "grid two" }, h("label", null, h("span", null, L.yourRef), yref), h("label", null, h("span", null, L.ourRef), oref)),
    h("label", null, h("span", null, L.treatment), treat),
    h("div", { class: "table-wrap" }, h("table", { class: "edit" }, h("thead", null, h("tr", null, h("th", null, L.text), h("th", null, L.qty), h("th", null, L.unit), h("th", null, L.price), h("th", null, L.vatRate), h("th"))), body)),
    h("div", null, h("button", { class: "btn small", type: "button", onclick: () => row(null) }, L.addLine)),
    h("label", null, h("span", null, L.note), note),
    h("button", { class: "btn primary", type: "submit" }, L.save));
    drawer(h("h2", null, r && r.id ? invTitle(r) : L.newInvoice), form);
  }

  function editCustomer(c) {
    const f = (k, label, type) => h("label", null, h("span", null, label), h("input", { type: type || "text", name: k, value: (c && c[k] !== null && c[k] !== undefined) ? c[k] : "" }));
    const form = h("form", { class: "settings", onsubmit: async (e) => {
      e.preventDefault();
      const data = { action: c ? "update" : "create", customer_id: c && c.id };
      new FormData(form).forEach((v, k) => { data[k] = v === "" ? null : v; });
      if (await act(() => api("manage_customer", data), L.saved)) { closeDrawer(); show(); }
    } },
    f("name", L.name), h("div", { class: "grid two" }, f("org_number", L.orgnr), f("vat_number", L.vatNo)),
    f("contact", L.contact), f("address", L.address), h("div", { class: "grid three" }, f("postal_code", L.postal), f("city", L.city), f("country", L.country)),
    f("email", L.email), f("cc", L.cc), h("div", { class: "grid two" }, f("payment_terms_days", L.terms),
      h("label", null, h("span", null, L.language), h("select", { name: "language" }, [["sv", "svenska"], ["en", "English"]].map(([k, t]) => h("option", { value: k, selected: ((c && c.language) || "sv") === k }, t))))),
    h("button", { class: "btn primary", type: "submit" }, L.save));
    drawer(h("h2", null, c ? c.name : L.newCustomer), form);
  }

  VIEWS.invoices = async () => {
    const st = S.sub.invoices || "all";
    const seg = h("div", { class: "seg" }, [["all", L.all], ["draft", L.onlyDrafts], ["unpaid", L.unpaid], ["overdue", L.overdueTab], ["to_send", L.toSend], ["customers", L.customers]].map(([k, label]) =>
      h("button", { "aria-pressed": st === k ? "true" : "false", onclick: () => { location.hash = "invoices/" + k; } }, label)));
    if (st === "customers") {
      const cs = await api("manage_customer", { action: "list" });
      fill(main, h("div", { class: "toolbar" }, seg, h("span", { class: "grow" }), h("button", { class: "btn primary", onclick: () => editCustomer(null) }, L.newCustomer)),
        card(L.customers, null, cs.customers.length ? h("div", { class: "table-wrap" }, h("table", null,
          h("thead", null, h("tr", null, h("th", null, L.name), h("th", { class: "hide-sm" }, L.orgnr), h("th", { class: "hide-sm" }, L.email), h("th", { class: "hide-sm" }, L.city), h("th", { class: "num" }, L.openAmt))),
          h("tbody", null, cs.customers.map((c) => h("tr", { class: "click", onclick: () => editCustomer(c) }, h("td", null, c.name),
            h("td", { class: "code hide-sm" }, c.org_number || ""), h("td", { class: "hide-sm muted" }, c.email || ""), h("td", { class: "hide-sm" }, c.city || ""),
            h("td", { class: "num" }, c.open_cents ? money(c.open_cents) : "")))))) : h("p", { class: "empty" }, L.none)));
      return;
    }
    const [r, aging] = await Promise.all([api("manage_invoice", { action: "list", status: st === "all" ? null : st, limit: 200 }), api("ar_aging_report")]);
    const t = aging.totals;
    fill(main, h("div", { class: "toolbar" }, seg, h("span", { class: "grow" }), h("button", { class: "btn primary", onclick: () => editInvoice(null) }, L.newInvoice)),
      h("div", { class: "grid kpis gap-below" },
        h("div", { class: "card kpi" }, h("div", { class: "label" }, L.receivables), h("div", { class: "value" }, short(t.total) + " kr"), h("div", { class: "kpi-note" }, aging.customers.length + " " + L.customers.toLowerCase())),
        h("div", { class: "card kpi" }, h("div", { class: "label" }, L.overdueTab), h("div", { class: "value" + (t.total - t.current ? " neg" : "") }, short(t.total - t.current) + " kr"),
          h("div", { class: "kpi-note" }, "1–30: " + short(t["1_30"]) + " · 31+: " + short(t["31_60"] + t["61_90"] + t.over_90))),
        h("div", { class: "card kpi" }, h("div", { class: "label" }, L.toSend), h("div", { class: "value" }, String(S.toSend)), h("div", { class: "kpi-note" }, L.waitingSend)),
        h("div", { class: "card kpi" }, h("div", { class: "label" }, "E-post"), h("div", { class: "value small-value" }, mailOn() ? "✓" : "—"),
          h("div", { class: "kpi-note" }, mailOn() ? S.ctx.invoicing.mail.from : L.mailOff))),
      card(L.invoices, r.total + "", invoiceTable(r.invoices)));
  };

  // --- expenses: what people paid themselves, gathered in reports, approved, paid back ---------------------
  const exChip = (st) => chip(L.exst[st] || st, st === "submitted" ? "draft" : st === "paid" ? "good" : st === "approved" ? "warn" : "");
  const kmText = (x) => (x.kind === "mileage" ? L.mileage + " " + String(x.distance_km).replace(".", LANG === "sv" ? "," : ".") + " " + L.km : x.merchant || "");
  const expWarn = (w) => { const t = L.expWarn.find(([start]) => w.startsWith(start)); return t ? t[1] : w; };
  function receiptCell(x, again) {
    const d = x.document;
    if (!d || !(d.url || d.ref)) {
      return h("td", { class: "muted small" }, x.kind === "mileage" ? "" : again ? fileButton(L.fl.add, (f) => api("manage_expenses", { action: "update", expense_id: x.id, document: { ref: f.ref } }), { after: again }) : "—");
    }
    if (fileId(d)) return h("td", { class: "small" }, h("a", { href: fileUrl(fileId(d)), target: "_blank", rel: "noopener", title: d.label || "" }, L.show));
    return h("td", { class: "small code" }, d.url ? h("a", { href: d.url, target: "_blank", rel: "noopener" }, d.ref || d.label || L.show) : d.ref || d.label);
  }
  function reportTable(rows) {
    if (!rows.length) return h("p", { class: "empty" }, L.none);
    return h("div", { class: "table-wrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", { class: "hide-sm" }, L.person), h("th", null, L.text), h("th", { class: "hide-sm" }, L.period),
        h("th", { class: "num hide-sm" }, L.vatAmt), h("th", { class: "num" }, L.amount), h("th", null, L.status))),
      h("tbody", null, rows.map((r) => h("tr", { class: "click", onclick: () => openReport(r.id) },
        h("td", { class: "hide-sm" }, r.person), h("td", null, r.title, h("div", { class: "small muted" }, r.expenses + " " + L.nExp)),
        h("td", { class: "code hide-sm" }, r.period_from + " – " + r.period_to), h("td", { class: "num hide-sm" }, money(r.vat_cents)),
        h("td", { class: "num" }, money(r.total_cents)), h("td", { class: "nowrap" }, exChip(r.status), r.warnings ? h("span", { class: "warn-dot", title: r.warnings.map(expWarn).join("\n") }, " !") : null))))));
  }
  function expenseTable(rows, withPerson, again) {
    if (!rows.length) return h("p", { class: "empty" }, L.none);
    return h("div", { class: "table-wrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, L.date), withPerson ? h("th", null, L.person) : null, h("th", null, L.merchant + " · " + L.purpose),
        h("th", { class: "hide-sm" }, L.account), h("th", { class: "num hide-sm" }, L.vatAmt), h("th", { class: "num" }, L.amount), h("th", null, L.receipt))),
      h("tbody", null, rows.map((x) => h("tr", null,
        h("td", { class: "code" }, x.spent_on), withPerson ? h("td", null, x.person) : null,
        h("td", null, kmText(x), h("div", { class: "small muted" }, x.purpose + (x.reference ? " · " + x.reference : "") + (x.attendees ? " · " + x.attendees : "")),
          x.reverse_charge ? h("div", { class: "small muted" }, L.revCharge + ": " + L.revChargeVat + " " + money(x.reverse_charge_vat_cents)
            + (x.foreign_vat_cents ? " · " + L.foreignVat + " " + money(x.foreign_vat_cents) : "")) : null),
        h("td", { class: "code hide-sm", title: x.account_name || "" }, x.account_code), h("td", { class: "num hide-sm" }, x.vat_cents ? money(x.vat_cents) : ""),
        h("td", { class: "num" }, money(x.total_cents)), receiptCell(x, again)))),
      h("tfoot", null, h("tr", { class: "sum" }, h("td", { colspan: withPerson ? 4 : 3 }, L.sum),
        h("td", { class: "num hide-sm" }, money(rows.reduce((s, x) => s + x.vat_cents, 0))),
        h("td", { class: "num" }, money(rows.reduce((s, x) => s + x.total_cents, 0))), h("td")))));
  }
  async function openReport(id) {
    let r;
    try { r = await api("list_expense_reports", { report_id: id }); } catch (e) { toast(L.error + ": " + e.message, true); return; }
    const after = async () => { await refreshCtx(); show(); openReport(id); };
    const actions = h("div", { class: "row section-gap" });
    if (r.status === "submitted") {
      actions.append(
        h("button", { class: "btn primary", onclick: async () => { if (confirm(L.confirmApprove) && await act(() => api("approve_expense_report", { report_id: id }), L.posted)) after(); } }, L.approveBook),
        h("button", { class: "btn", onclick: async () => {
          const reason = prompt(L.rejectPrompt);
          if (reason === null) return;
          if (await act(() => api("approve_expense_report", { report_id: id, decision: "reject", reason }))) { closeDrawer(); await refreshCtx(); show(); }
        } }, L.rejectDots));
    } else if (r.status === "approved") {
      actions.append(
        h("button", { class: "btn primary", onclick: async () => {
          const d = prompt(L.paidPrompt, S.ctx.today);
          if (d && await act(() => api("mark_expense_report_paid", { report_id: id, paid_on: d, via: "bank" }), L.saved)) after();
        } }, L.paidBank),
        h("button", { class: "btn", onclick: async () => { if (confirm(L.confirmSalary) && await act(() => api("mark_expense_report_paid", { report_id: id, via: "salary" }), L.saved)) after(); } }, L.paidSalary));
    }
    if (r.status !== "submitted" && S.ctx.creative_mode) {
      actions.append(h("button", { class: "btn danger", onclick: async () => {
        const reason = prompt(L.takeBackPrompt);
        if (reason === null) return;
        if (await act(() => api("approve_expense_report", { report_id: id, decision: "reject", reason }))) { closeDrawer(); await refreshCtx(); show(); }
      } }, L.takeBack));
    }
    const vlink = (v) => v ? h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); openEntry(v.id); } }, v.voucher || "#" + v.id) : "—";
    const via = { bank: L.viaBank, salary: L.viaSalary, own_money: L.viaOwn }[r.paid_via];
    drawer(
      h("h2", null, r.title),
      h("div", { class: "row" }, exChip(r.status), h("span", { class: "muted" }, r.period_from + " – " + r.period_to)),
      r.warnings ? h("div", { class: "note warn section-gap" }, h("ul", { class: "rules" }, r.warnings.map((w) => h("li", null, expWarn(w))))) : null,
      h("dl", { class: "facts" },
        h("dt", null, L.person), h("dd", null, r.person),
        h("dt", null, L.amount), h("dd", null, money(r.total_cents) + " kr" + (r.vat_cents ? " (" + L.vatAmt.toLowerCase() + " " + money(r.vat_cents) + ")" : "")),
        h("dt", null, L.createdBy), h("dd", null, who(r.created_by) + " · " + r.created_at.replace("T", " ").slice(0, 16)),
        r.approved_at ? [h("dt", null, L.approvedBy), h("dd", null, who(r.approved_by) + " · " + r.approved_at.replace("T", " ").slice(0, 16) + " · ", vlink(r.verification), r.approval ? h("div", { class: "small muted" }, "”" + r.approval.said + "”") : null)] : null,
        r.status === "paid" ? [h("dt", null, L.paidVia), h("dd", null, via + (r.paid_on ? " · " + r.paid_on : "") + (r.payment ? " · " : ""), r.payment ? vlink(r.payment) : null)] : null),
      expenseTable(r.lines, false, () => openReport(id)),
      actions);
  }
  function editPerson(p) {
    const f = h("form", { class: "settings", onsubmit: async (e) => {
      e.preventDefault();
      const data = Object.fromEntries(new FormData(f).entries());
      const args = p ? { action: "update", person_id: p.id, ...data } : { action: "create", ...data };
      if (await act(() => api("manage_expense_person", args), L.saved)) { closeDrawer(); show(); }
    } },
      h("label", null, h("span", null, L.name), h("input", { name: "name", required: true, maxlength: 80, value: p ? p.name : "" })),
      h("label", null, h("span", null, L.email), h("input", { name: "email", type: "email", value: p ? p.email || "" : "" })),
      h("label", null, h("span", null, L.kind), h("select", { name: "kind" },
        [["employee", L.kindEmployee], ["owner", L.kindOwner]].map(([k, t]) => h("option", { value: k, selected: p ? p.kind === k : k === "employee" }, t)))),
      h("div", { class: "row" }, h("button", { class: "btn primary", type: "submit" }, L.save),
        p ? h("button", { class: "btn", type: "button", onclick: async () => {
          if (await act(() => api("manage_expense_person", { action: p.active ? "deactivate" : "activate", person_id: p.id }), L.saved)) { closeDrawer(); show(); }
        } }, p.active ? L.deactivate : L.activate) : null));
    drawer(h("h2", null, p ? p.name : L.newPerson), f);
  }
  // A list of expenses in a file: AgentBook reads it, the person sees what is in it, then all of it goes in.
  async function readList() {
    const X = L.xl, people = (await api("manage_expense_person", { action: "list" })).people;
    if (!people.length) { drawer(h("h2", null, X.title), h("p", { class: "note" }, X.noPerson)); return; }
    const say = (code, message) => X.err[code] || message;
    const who_ = h("select", { "aria-label": X.person }, people.map((p) => h("option", { value: p.id }, p.name)));
    const file = h("input", { type: "file", accept: ".xlsx,.csv,.txt,text/csv", "aria-label": X.pick });
    const plan = h("div", { class: "section-gap" });
    let content = null;
    const send = (dry) => api("manage_expenses", { action: "import", person_id: Number(who_.value), content_base64: content, dry_run: dry });
    const look = async () => {
      if (!file.files[0]) return;
      content = b64(await file.files[0].arrayBuffer());
      fill(plan, h("p", { class: "muted" }, "…"));
      let r;
      try { r = await send(true); } catch (e) { const m = (e.message || "").split(":"); fill(plan, h("div", { class: "note bad" }, say(m[0], e.message))); return; }
      const left = r.left_out.filter((x) => x.why !== "the file's own sum"), extra = r.in_book_not_in_file;
      const fact = (k, v) => [h("dt", null, k), h("dd", null, v)];
      const list = (items) => h("ul", { class: "rules" }, items.map((t) => h("li", null, t)));
      fill(plan,
        r.problems ? h("div", { class: "note bad" }, h("strong", null, X.problems), list(r.problems.map((p) => X.row + " " + p.rows.slice(0, 12).join(", ") + (p.rows.length > 12 ? " …" : "") + ": " + say(p.code, p.message)))) : null,
        h("dl", { class: "facts" },
          fact(X.rows, String(r.rows)), fact(X.sum, money(r.total_cents) + " kr" + (r.file_sum && r.file_sum.agrees ? " · " + X.sumOk : "")), fact(X.vat, money(r.vat_cents) + " kr"),
          fact(X.fresh, r.new + " · " + money(r.new_cents) + " kr"), r.already_in_book ? fact(X.known, String(r.already_in_book)) : null,
          fact(X.columns, Object.entries(r.columns).map(([k, v]) => X.f[k] + " = " + v).join(", ")), r.columns_not_used.length ? fact(X.notUsed, r.columns_not_used.join(", ")) : null),
        extra || r.in_book_but_different || r.same_day_and_amount || r.without_receipt ? h("div", { class: "note warn section-gap" }, list([
          extra ? X.extra(extra.expenses, money(extra.total_cents)) : null, r.in_book_but_different ? X.differs(r.in_book_but_different.length) : null,
          r.same_day_and_amount ? X.pairs(r.same_day_and_amount.length) : null, r.without_receipt ? X.noReceipt(r.without_receipt) : null].filter(Boolean))) : null,
        r.problems ? null : r.new ? h("div", { class: "row section-gap" }, h("button", { class: "btn primary", onclick: async (ev) => {
          ev.target.disabled = true;
          if (await act(() => send(false), L.saved)) { closeDrawer(); await refreshCtx(); if (location.hash === "#expenses/unreported") show(); else location.hash = "expenses/unreported"; } else ev.target.disabled = false;
        } }, X.go(r.new))) : h("div", { class: "note good section-gap" }, X.nothing),
        h("div", { class: "table-wrap section-gap" }, h("table", null, h("thead", null, h("tr", null, h("th", null, X.month), h("th", { class: "num" }, X.n), h("th", { class: "num" }, X.sum))),
          h("tbody", null, Object.entries(r.months).map(([m, v]) => h("tr", null, h("td", null, monthName(m)), h("td", { class: "num" }, v.expenses), h("td", { class: "num" }, money(v.total_cents))))))),
        r.remarks ? h("details", { class: "section-gap" }, h("summary", null, X.remarks + " (" + r.remarks.length + ")"), list(r.remarks.map((x) => X.row + " " + x.row + ", " + (x.merchant || "") + " " + money(x.total_cents) + ": " + x.remark))) : null,
        left.length ? h("details", { class: "section-gap" }, h("summary", null, X.left + " (" + left.length + ")"), list(left.map((x) => X.row + " " + x.row + ", " + (X.why[x.why] || x.why) + ": " + x.text))) : null);
    };
    file.addEventListener("change", look);
    who_.addEventListener("change", look);
    drawer(h("h2", null, X.title), h("p", { class: "small muted" }, X.hint),
      h("div", { class: "row" }, people.length > 1 ? h("label", { class: "row small" }, h("span", null, X.person), who_) : h("span", { class: "small muted" }, people[0].name), file), plan);
  }
  VIEWS.expenses = async () => {
    const st = S.sub.expenses || (S.toApprove ? "submitted" : "all");
    const seg = h("div", { class: "seg" }, [["submitted", L.toApprove], ["to_pay", L.toPayBack], ["all", L.allReports], ["unreported", L.unreported], ["people", L.people]].map(([k, label]) =>
      h("button", { "aria-pressed": st === k ? "true" : "false", onclick: () => { location.hash = "expenses/" + k; } }, label)));
    const listBtn = h("button", { class: "btn", onclick: readList }, L.xl.btn);
    const sum = (await api("list_expense_reports", { status: "submitted", limit: 1 })).summary;
    const kpis = h("div", { class: "grid kpis gap-below" },
      h("div", { class: "card kpi" }, h("div", { class: "label" }, L.toApprove), h("div", { class: "value" }, short(sum.to_approve_cents) + " kr"), h("div", { class: "kpi-note" }, sum.to_approve + " " + L.reportsN)),
      h("div", { class: "card kpi" }, h("div", { class: "label" }, L.owedTo), h("div", { class: "value" }, short(sum.to_pay_cents) + " kr"), h("div", { class: "kpi-note" }, L.owedHint)),
      h("div", { class: "card kpi" }, h("div", { class: "label" }, L.unreported), h("div", { class: "value" }, short(sum.unreported_cents) + " kr"), h("div", { class: "kpi-note" }, sum.unreported + " " + L.unrepHint)),
      h("div", { class: "card kpi" }, h("div", { class: "label" }, L.l2820), h("div", { class: "value" }, short(sum.ledger_2820_cents) + " kr"), h("div", { class: "kpi-note" }, L.l2820Hint)));
    if (st === "people") {
      const ps = await api("manage_expense_person", { action: "list", include_inactive: true });
      const rates = await api("manage_expense_rate", { action: "list" });
      const car = h("input", { name: "own_car", inputmode: "decimal", value: ((rates.rates_cents_per_mil.own_car || 0) / 100).toString().replace(".", ",") });
      const rules = h("form", { class: "settings", onsubmit: async (e) => {
        e.preventDefault();
        const c = Math.round(parseFloat(car.value.replace(",", ".")) * 100);
        const ok = await act(async () => {
          if (c > 0) await api("manage_expense_rate", { action: "set", key: "own_car", cents_per_mil: c });
        }, L.saved);
        if (ok !== null) { await refreshCtx(); show(); }
      } },
        h("p", { class: "small" }, L.approval + ": ", h("a", { href: "#settings" }, L.ap.m[S.ctx.expenses.approval.split(" ")[0]])),
        h("label", null, h("span", null, L.ownCar), car), h("p", { class: "small muted" }, L.ownCarHint),
        h("button", { class: "btn primary", type: "submit" }, L.save));
      fill(main, h("div", { class: "toolbar" }, seg, h("span", { class: "grow" }), h("button", { class: "btn primary", onclick: () => editPerson(null) }, L.newPerson)), kpis,
        h("div", { class: "grid two" },
          card(L.people, ps.people.length + "", ps.people.length ? h("div", { class: "table-wrap" }, h("table", null,
            h("thead", null, h("tr", null, h("th", null, L.name), h("th", { class: "num" }, L.unreported), h("th", { class: "num" }, L.owedTo))),
            h("tbody", null, ps.people.map((p) => h("tr", { class: "click" + (p.active ? "" : " muted"), onclick: () => editPerson(p) },
              h("td", null, p.name, p.kind === "owner" ? [" ", chip(L.kindOwner)] : null, p.active ? null : [" ", chip(L.inactive)],
                p.email ? h("div", { class: "small muted" }, p.email) : null),
              h("td", { class: "num" }, p.unreported_cents ? money(p.unreported_cents) : ""), h("td", { class: "num" }, p.owed_cents ? money(p.owed_cents) : "")))))) : h("p", { class: "empty" }, L.expEmpty)),
          card(L.expRules, null, rules)));
      return;
    }
    if (st === "unreported") {
      const r = await api("manage_expenses", { action: "list", status: "unreported", limit: 500 });
      fill(main, h("div", { class: "toolbar" }, seg, h("span", { class: "grow" }), listBtn), kpis, card(L.unreported, r.total + "", r.total ? expenseTable(r.expenses, true, () => show()) : h("p", { class: "empty" }, L.none)));
      return;
    }
    const r = await api("list_expense_reports", { status: st === "all" ? null : st, limit: 200 });
    const empty = !r.total && !sum.unreported && st === "all";
    fill(main, h("div", { class: "toolbar" }, seg, h("span", { class: "grow" }), listBtn), kpis,
      card({ submitted: L.toApprove, to_pay: L.toPayBack, all: L.allReports }[st], r.total + "", empty ? h("p", { class: "empty" }, L.expEmpty) : reportTable(r.reports)));
  };

  // --- bank: the statements, row by row, and whether the book and the bank agree ---------------------------
  const bankErr = (e) => { const c = (e.message || "").split(":")[0]; return L.bk.err[c] || e.message; };
  async function bankAct(fn, okText) {
    try { const r = await fn(); if (okText) toast(okText); return r; } catch (e) { toast(L.error + ": " + bankErr(e), true); return null; }
  }
  const agreeChip = (s) => s.unbooked ? chip(s.unbooked + " " + L.bk.unbooked, "draft") : s.in_drafts ? chip(s.in_drafts + " " + L.draft, "draft") : s.agrees ? chip(L.bk.agrees, "good") : chip(L.bk.off, "bad");
  VIEWS.bank = async () => {
    if (S.sub.bank && S.sub.bank !== "all") return bankStatement(S.sub.bank);
    const r = await api("manage_bank_statement", { action: "list" });
    const acc = h("input", { type: "text", value: "1930", size: "5", "aria-label": L.bk.acc, inputmode: "numeric" });
    const file = h("input", { type: "file", accept: ".csv,.txt,text/csv", "aria-label": L.bk.read, onchange: async () => {
      const f = file.files[0];
      if (!f) return;
      const s = await bankAct(async () => api("manage_bank_statement", { action: "add", ...(acc.value.trim() === "1930" ? {} : { account_code: acc.value.trim() }), content_base64: b64(await f.arrayBuffer()), document: { ref: f.name, label: f.name } }), L.saved);
      file.value = "";
      if (s) { await refreshCtx(); location.hash = "bank/" + s.id; }
    } });
    const list = r.statements.slice().reverse();
    fill(main,
      card(L.bank, r.statements.length + "", list.length ? h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, L.bk.period), h("th", null, L.bk.acc), h("th", { class: "num hide-sm" }, L.bk.rows), h("th", { class: "num hide-sm" }, L.bk.bankSays),
          h("th", { class: "num hide-sm" }, L.bk.bookSays), h("th", { class: "num" }, L.bk.diff), h("th", null, L.status))),
        h("tbody", null, list.map((s) => h("tr", { class: "click", onclick: () => { location.hash = "bank/" + s.id; } },
          h("td", { class: "code" }, s.date_from + " – " + s.date_to, s.gap_before ? h("div", { class: "small muted" }, L.bk.gap(s.gap_before.after)) : null), h("td", { class: "code" }, s.account_code),
          h("td", { class: "num hide-sm" }, s.rows), h("td", { class: "num hide-sm" }, money(s.closing_cents)), h("td", { class: "num hide-sm" }, money(s.book_balance_cents)),
          numTd(s.difference_cents), h("td", { class: "nowrap" }, agreeChip(s))))))) : h("p", { class: "empty" }, L.bk.empty)),
      h("div", { class: "grid two section-gap" }, card(L.bk.read, null, h("p", { class: "small muted" }, L.bk.readHint),
        h("div", { class: "row" }, h("label", { class: "row small" }, h("span", null, L.bk.acc), acc), file))));
  };
  async function bankStatement(id) {
    const s = await api("manage_bank_statement", { action: "get", statement_id: id, limit: 1000 });
    let only = s.unbooked > 0 && (S.sub.bankOnly !== false);
    const list = h("div");
    const seg = h("div", { class: "seg" });
    const draw = () => {
      fill(seg, [[true, L.bk.onlyLeft + " (" + s.unbooked + ")"], [false, L.bk.all + " (" + s.rows + ")"]].map(([v, t]) =>
        h("button", { "aria-pressed": only === v ? "true" : "false", onclick: () => { only = v; S.sub.bankOnly = v; draw(); } }, t)));
      const rows = s.statement_rows.filter((r) => !only || !r.booked);
      fill(list, rows.length ? h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", { class: "hide-sm" }, "#"), h("th", null, L.date), h("th", null, L.text), h("th", { class: "num" }, L.amount), only ? null : h("th", null, L.voucher))),
        h("tbody", null, rows.map((r) => h("tr", { class: "click", onclick: () => (r.booked ? openEntry(r.entry_ids[0]) : bookRow(s, r)) },
          h("td", { class: "code muted hide-sm" }, r.row), h("td", { class: "code" }, r.date), h("td", null, r.text, r.reference ? h("div", { class: "small muted" }, r.reference) : null),
          numTd(r.amount_cents), only ? null : h("td", { class: "nowrap" }, r.booked ? h("span", { class: "code" }, r.booked.join(", ")) : chip(L.bk.unbooked, "draft"))))))) : h("p", { class: "empty" }, L.none));
    };
    draw();
    const kpi = (label, value, note, cls) => h("div", { class: "card kpi" }, h("div", { class: "label" }, label), h("div", { class: "value" + (cls ? " " + cls : "") }, value), h("div", { class: "kpi-note" }, note));
    fill(main,
      h("div", { class: "toolbar" }, h("button", { class: "btn small", onclick: () => { location.hash = "bank/all"; } }, "← " + L.bk.back),
        h("strong", null, L.bk.stmt + " " + s.account_code), h("span", { class: "muted" }, s.date_from + " – " + s.date_to), agreeChip(s), h("span", { class: "grow" }), seg),
      h("div", { class: "grid kpis gap-below" },
        kpi(L.bk.bankSays, money(s.closing_cents), L.bk.onDay + " " + s.date_to), kpi(L.bk.bookSays, money(s.book_balance_cents), L.bk.onDay + " " + s.date_to),
        kpi(L.bk.diff, money(s.difference_cents), s.agrees ? L.bk.agrees : "", s.difference_cents ? "neg" : ""), kpi(L.bk.left, String(s.unbooked), money(s.unbooked_cents) + " kr " + L.bk.leftSum)),
      s.opening_difference_cents ? h("div", { class: "note warn gap-below" }, L.bk.openDiff(money(s.opening_difference_cents))) : null,
      card(L.bk.rows, s.document ? s.document.label || s.document.ref : null, list),
      s.not_on_statement ? h("div", { class: "section-gap" }, card(L.bk.loose, s.not_on_statement.length + "", h("p", { class: "small muted" }, L.bk.looseHint),
        h("div", { class: "table-wrap" }, h("table", null, h("tbody", null, s.not_on_statement.map((e) => h("tr", { class: "click", onclick: () => openEntry(e.id) },
          h("td", { class: "code" }, e.voucher), h("td", { class: "code" }, e.date), h("td", null, e.description), numTd(e.amount_cents)))))))) : null,
      s.statement_rows.some((r) => r.booked) ? null : h("div", { class: "row end section-gap" }, h("button", { class: "btn small danger", onclick: async () => {
        if (confirm(L.bk.confirmRemove) && await bankAct(() => api("manage_bank_statement", { action: "remove", statement_id: s.id }), L.removed)) { await refreshCtx(); location.hash = "bank/all"; }
      } }, L.bk.remove)));
  }
  function bookRow(s, r) {
    const done = async (x) => { if (x) { closeDrawer(); await refreshCtx(); show(); } };
    const book = (extra) => bankAct(async () => {
      const x = await api("manage_bank_statement", { action: "book", statement_id: s.id, bookings: [{ row: r.row, ...extra }] });
      if (x.refused) throw new Error(x.refused[0].error);
      return x;
    }, L.bk.booked);
    const acc = h("input", { type: "text", name: "account_code", required: true, list: "bank-accounts", placeholder: L.bk.accPh, value: r.before && r.before.accounts.length === 1 ? r.before.accounts[0] : "", autocomplete: "off" });
    const opts = h("datalist", { id: "bank-accounts" });
    let timer;
    acc.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(async () => {
      if (acc.value.trim().length < 2) return;
      try { fill(opts, (await api("manage_chart_of_accounts", { action: "list", search: acc.value.trim(), limit: 10 })).accounts.map((a) => h("option", { value: a.code }, a.code + " " + a.name))); } catch (_) { /* typing on */ }
    }, 250); });
    const f = h("form", { class: "settings", onsubmit: async (e) => {
      e.preventDefault();
      const d = Object.fromEntries(new FormData(f).entries());
      done(await book({ account_code: d.account_code.trim().split(" ")[0], description: d.description, ...(d.vat_rate !== "0" ? { vat_rate: +d.vat_rate } : {}) }));
    } },
      h("label", null, h("span", null, L.account), acc, opts),
      h("label", null, h("span", null, L.bk.vat), h("select", { name: "vat_rate" }, [["0", L.bk.noVat], ["25", "25 %"], ["12", "12 %"], ["6", "6 %"]].map(([k, t]) => h("option", { value: k }, t)))),
      h("label", null, h("span", null, L.text), h("input", { type: "text", name: "description", value: r.text, maxlength: 200 })),
      h("button", { class: "btn primary", type: "submit" }, L.post));
    drawer(h("h2", null, r.text), h("div", { class: "row" }, h("strong", null, money(r.amount_cents) + " kr"), h("span", { class: "muted" }, r.date)),
      (r.maybe || []).length ? [h("h3", null, L.bk.maybe), h("ul", { class: "rules" }, r.maybe.map((m) => h("li", null, m.voucher + " · " + m.date + " · " + m.description + " ",
        h("button", { class: "btn small", onclick: async () => done(await bankAct(() => api("manage_bank_statement", { action: "match", statement_id: s.id, row: r.row, entry_id: m.id }), L.saved)) }, L.bk.tieIt))))] : null,
      (r.invoices || []).map((i) => h("p", null, L.bk.invoice + " ", h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); openInvoice(i.invoice_id); } }, String(i.number)), " · " + i.customer + " · " + money(i.outstanding_cents) + " kr")),
      (r.expense_reports || []).map((x) => h("p", null, L.bk.report + " ", h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); openReport(x.report_id); } }, x.title))),
      h("h3", null, L.bk.what), r.before ? h("p", { class: "small muted" }, L.bk.before + ": " + r.before.voucher + " · " + r.before.accounts.join(", ")) : null, f);
  }

  // Date order, newest or oldest on top: kept per list in the browser.
  function newestFirst(list, dflt) {
    const v = localStorage.getItem("ab.sort." + list);
    return v === null ? dflt : v === "newest";
  }
  function sortSeg(list, dflt, redraw) {
    const newest = newestFirst(list, dflt);
    return h("div", { class: "seg", role: "group", "aria-label": L.sortBy }, [[true, L.newestTop], [false, L.oldestTop]].map(([v, label]) =>
      h("button", { "aria-pressed": newest === v ? "true" : "false",
                    onclick: () => { localStorage.setItem("ab.sort." + list, v ? "newest" : "oldest"); redraw(); } }, label)));
  }

  VIEWS.entries = async () => {
    const st = S.sub.entries || "all";
    let page = 0;
    const search = h("input", { type: "search", placeholder: L.search, class: "grow" });
    const list = h("div");
    const seg = h("div", { class: "seg" }, [["all", L.all], ["posted", L.onlyPosted], ["draft", L.onlyDrafts], ["nodocs", L.withoutDocs], ["files", L.fl.tab]].map(([k, label]) =>
      h("button", { "aria-pressed": st === k ? "true" : "false", onclick: () => { location.hash = "entries/" + k; } }, label)));
    if (st === "files") {
      const loose = h("input", { type: "checkbox", onchange: () => { page = 0; draw(); } });
      const usedBy = (u) => h("div", null, u.what === "verification" ? h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); openEntry(u.entry_id); } }, u.removed ? h("s", null, u.voucher) : u.voucher)
        : u.what === "bank_statement" ? h("a", { href: "#bank/" + u.id }, L.fl.what[u.what] + " " + u.text) : L.fl.what[u.what] + " " + (u.what === "expense" ? u.spent_on + " " + (u.merchant || "") : u.text));
      const draw = async () => {
        const r = await api("manage_files", { action: "list", unattached: loose.checked, search: search.value || null, limit: 100, offset: page * 100 });
        const pages = Math.max(1, Math.ceil(r.total / 100));
        fill(list, r.files.length ? h("div", { class: "table-wrap" }, h("table", null,
          h("thead", null, h("tr", null, h("th", null, L.fl.name), h("th", null, L.fl.used), h("th", { class: "hide-sm" }, L.fl.came), h("th", { class: "num hide-sm" }, L.fl.size), h("th"))),
          h("tbody", null, r.files.map((f) => h("tr", null,
            h("td", { class: "wrap" }, h("a", { href: fileUrl(f.file_id), target: "_blank", rel: "noopener" }, f.name)),
            h("td", null, f.used_by.length ? f.used_by.map(usedBy) : h("span", { class: "muted small" }, L.fl.unused)),
            h("td", { class: "hide-sm small muted" }, f.added_at.slice(0, 10) + " · " + who(f.added_by)), h("td", { class: "num hide-sm" }, kb(f.bytes)),
            h("td", { class: "num" }, f.used_by.length ? null : h("button", { class: "btn small", onclick: async () => {
              if (!confirm(L.fl.confirmDel)) return;
              try { await api("manage_files", { action: "delete", file_id: f.file_id }); toast(L.removed); } catch (e) { toast(L.error + ": " + fileErr(e), true); }
              draw();
            } }, L.fl.del))))))) : h("p", { class: "empty" }, L.fl.none),
        pages > 1 ? h("div", { class: "row end section-gap" },
          h("button", { class: "btn small", disabled: page === 0, onclick: () => { page--; draw(); } }, L.prev), h("span", { class: "muted small" }, L.page + " " + (page + 1) + " / " + pages),
          h("button", { class: "btn small", disabled: page + 1 >= pages, onclick: () => { page++; draw(); } }, L.next)) : null);
      };
      let wait;
      search.addEventListener("input", () => { clearTimeout(wait); wait = setTimeout(() => { page = 0; draw(); }, 250); });
      fill(main, h("div", { class: "toolbar" }, search, seg, fileButton(L.fl.addMany, null, { many: true, after: draw })),
        card(L.fl.tab, L.fl.hint, h("label", { class: "row small gap-below" }, loose, L.fl.loose), list));
      return draw();
    }
    async function load() {
      const args = { action: "list", limit: 100, offset: page * 100, newest_first: newestFirst("entries", true), search: search.value || null };
      if (st !== "draft") args.fiscal_year = S.fy;
      if (st === "posted" || st === "draft") args.status = st;
      if (st === "nodocs") args.without_documents = true;
      const r = await api("manage_journal_entry", args);
      const pages = Math.max(1, Math.ceil(r.total / 100));
      fill(list, entriesTable(r.entries), pages > 1 ? h("div", { class: "row end section-gap" },
        h("button", { class: "btn small", disabled: page === 0, onclick: () => { page--; load(); } }, L.prev),
        h("span", { class: "muted small" }, L.page + " " + (page + 1) + " / " + pages),
        h("button", { class: "btn small", disabled: page + 1 >= pages, onclick: () => { page++; load(); } }, L.next)) : null);
    }
    let timer;
    search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { page = 0; load(); }, 250); });
    fill(main, h("div", { class: "toolbar" }, search, seg, sortSeg("entries", true, VIEWS.entries)), card(L.entries, null, list));
    await load();
  };

  VIEWS.ledger = async () => {
    const tb = await api("accounting_reports", { type: "trial_balance", fiscal_year: S.fy });
    if (!tb.accounts.length) { fill(main, card(L.ledger, null, h("p", { class: "empty" }, L.none))); return; }
    const chosen = S.sub.ledger && tb.accounts.some((a) => a.account_code === S.sub.ledger) ? S.sub.ledger : (tb.accounts.find((a) => a.account_code.startsWith("19")) || tb.accounts[0]).account_code;
    const sel = h("select", { onchange: (e) => { location.hash = "ledger/" + e.target.value; } },
      tb.accounts.map((a) => h("option", { value: a.account_code, selected: a.account_code === chosen }, a.account_code + " " + a.account_name)));
    const gl = await api("accounting_reports", { type: "general_ledger", fiscal_year: S.fy, account_code: chosen });
    const a = gl.accounts[0];
    const newest = newestFirst("ledger", false);
    const opening = h("tr", { class: "sub" }, h("td"), h("td"), h("td", null, L.opening), h("td"), h("td"), numTd(a.opening_cents));
    const closing = h("tr", { class: "sum" }, h("td"), h("td"), h("td", null, L.closing), numTd(a.debit_cents), numTd(a.credit_cents), numTd(a.closing_cents));
    const txs = a.transactions.map((t) => h("tr", { class: "click", onclick: () => openEntry(t.entry_id) },
      h("td", { class: "code" }, t.voucher), h("td", { class: "code" }, t.date), h("td", null, t.description),
      h("td", { class: "num" }, t.debit_cents ? money(t.debit_cents) : ""), h("td", { class: "num" }, t.credit_cents ? money(t.credit_cents) : ""),
      numTd(t.balance_cents)));
    fill(main, h("div", { class: "toolbar" }, sel, sortSeg("ledger", false, VIEWS.ledger)),
      card(a.account_code + " " + a.account_name, gl.from_date + " – " + gl.to_date, h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, L.voucher), h("th", null, L.date), h("th", null, L.text),
          h("th", { class: "num" }, L.debit), h("th", { class: "num" }, L.credit), h("th", { class: "num" }, L.balance))),
        h("tbody", null, newest ? [closing, ...txs.reverse(), opening] : [opening, ...txs, closing])))));
  };

  // --- opening balances: where each year's comes from, and whether it agrees with the file it came with -------
  VIEWS.opening = async () => {
    const [all, r] = await Promise.all([api("manage_opening_balances", { action: "list" }), api("manage_opening_balances", { action: "list", fiscal_year: S.fy })]);
    const from = (y) => L.obKind[y.kind] + (y.kind === "derived" ? " " + y.from_year : "");
    const cmp = (y) => (y.compared_with
      ? chip((y.compared_with.agrees ? L.obAgrees : L.obDiffers) + " " + y.compared_with.source, y.compared_with.agrees ? "good" : "bad")
      : h("span", { class: "muted small" }, L.obNoCompare));
    const c = r.compared_with, diff = {};
    ((c && !c.agrees && c.differences) || []).forEach((d) => { diff[d.account_code] = d; });
    const rows = (r.derived_opening_balances || []).slice();
    Object.keys(diff).forEach((k) => { if (!rows.some((x) => x.account_code === k)) rows.push({ account_code: k, account_name: "", net_cents: 0 }); });
    rows.sort((a, b) => (a.account_code < b.account_code ? -1 : 1));
    const bad = Object.keys(diff).length > 0, unclosed = r.earlier_result_not_closed_cents || 0;
    const sum = rows.reduce((s, x) => s + x.net_cents, 0) - unclosed;
    fill(main, h("div", { class: "note gap-below" }, L.obHint),
      h("div", { class: "gap-below" }, card(L.obYears, null, h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, L.fy), h("th", { class: "hide-sm" }, L.date), h("th", null, L.obWhere), h("th", null, L.status))),
        h("tbody", null, all.years.slice().reverse().map((y) => h("tr", null,
          h("td", null, y.label), h("td", { class: "code hide-sm" }, y.date), h("td", null, from(y)), h("td", null, cmp(y))))))))),
      card(L.obAccounts, String(S.fy), r.kind === "missing" ? h("div", { class: "note bad" }, L.obMissing) : null,
        rows.length ? h("div", { class: "table-wrap" }, h("table", null,
          h("thead", null, h("tr", null, h("th", null, L.code), h("th", null, L.name), h("th", { class: "num" }, L.opening),
            bad ? h("th", { class: "num" }, L.obStated) : null, bad ? h("th", { class: "num" }, L.obDiff) : null)),
          h("tbody", null, rows.map((x) => {
            const d = diff[x.account_code], said = d ? d.file_cents : x.net_cents;
            return h("tr", { class: "click", onclick: () => { location.hash = "ledger/" + x.account_code; } }, h("td", { class: "code" }, x.account_code),
              h("td", { class: "wrap" }, x.account_name), numTd(x.net_cents), bad ? numTd(said) : null, bad ? numTd(d ? x.net_cents - said : null) : null);
          }),
          unclosed ? h("tr", { class: "sub" }, h("td"), h("td", null, L.obNotClosed), numTd(-unclosed), bad ? h("td") : null, bad ? h("td") : null) : null,
          h("tr", { class: "total" }, h("td", { colspan: 2 }, L.sum), numTd(sum), bad ? h("td") : null, bad ? h("td") : null)))) : h("p", { class: "empty" }, L.none)));
  };

  async function monthReport(seg) {
    const [from, to] = fyRange(), ended = S.ctx.today.slice(0, 7), months = [];
    for (let m = from.slice(0, 7); m <= to.slice(0, 7) && m <= ended;) {
      months.push(m);
      const n = new Date(+m.slice(0, 4), +m.slice(5), 1); m = n.getFullYear() + "-" + String(n.getMonth() + 1).padStart(2, "0");
    }
    const kept = S.reportMonth && months.includes(S.reportMonth) ? S.reportMonth
      : S.ctx.last_closed_month && months.includes(S.ctx.last_closed_month) ? S.ctx.last_closed_month : months.length > 1 ? months[months.length - 2] : months[0];
    const sel = h("select", { onchange: (e) => { S.reportMonth = e.target.value; load(); } }, months.map((m) => h("option", { value: m, selected: m === kept }, monthName(m))));
    const body = h("div");
    fill(main, h("div", { class: "toolbar" }, seg, h("span", { class: "grow" }), sel, h("button", { class: "btn", onclick: () => window.print() }, L.printIt)), body);
    async function load() {
      const r = await api("accounting_reports", { type: "month_report", month: sel.value });
      const cols = ["month", "previous_month", "same_month_last_year", "year_to_date", "last_year_to_date"].filter((k) => r.columns[k]);
      const krTd = (c, cls) => h("td", { class: "num" + (c < 0 ? " neg" : "") + (cls || "") }, short(c));
      const minor = (c) => (c === "previous_month" || c === "last_year_to_date" || c === "same_month_last_year" ? " hide-sm" : "");
      fill(body,
        h("h2", { class: "print-only" }, (r.company || "") + " · " + monthName(r.month)),
        r.preliminary ? h("div", { class: "note warn gap-below" }, L.preliminary) : null,
        card(monthName(r.month), r.entries + " " + L.entries.toLowerCase(), h("div", { class: "table-wrap" }, h("table", { class: "month-report" },
          h("thead", null, h("tr", null, h("th"), cols.map((c) => h("th", { class: "num" + minor(c) }, L.mr[c])))),
          h("tbody", null, r.rows.map((x) => h("tr", { class: x.total ? "total" : "" }, h("td", null, L.mr.rows[x.key] || x.label), cols.map((c) => krTd(x.amounts_cents[c], minor(c))))),
            Object.values(r.operating_margin_percent).some((v) => v !== null) ? h("tr", { class: "muted" }, h("td", null, L.mr.margin), cols.map((c) => h("td", { class: "num" + minor(c) },
              r.operating_margin_percent[c] === null ? "" : String(r.operating_margin_percent[c]).replace(".", LANG === "sv" ? "," : ".").replace("-", "−") + " %"))) : null)))),
        h("div", { class: "section-gap" }, card(L.mr.changes, r.changes.length ? L.mr.changesHint(r.changes[0].compared_with_months) : null, r.changes.length ? h("div", { class: "table-wrap" }, h("table", null,
            h("thead", null, h("tr", null, h("th", null, L.account), h("th", { class: "num hide-sm" }, L.mr.usual), h("th", { class: "num" }, L.mr.now), h("th", { class: "num" }, L.mr.diff))),
            h("tbody", null, r.changes.map((x) => h("tr", { class: "click", onclick: () => { location.hash = "ledger/" + x.account_code; } },
              h("td", { class: "words" }, x.account_code + " " + x.account_name, x.because.length ? h("div", { class: "small muted" }, x.because.map((b) => b.voucher + " " + b.what).join(" · ")) : null),
              krTd(x.usual_cents, " hide-sm"), krTd(x.amount_cents), krTd(x.difference_cents)))))) : h("p", { class: "empty" }, L.mr.none))),
          h("div", { class: "grid two section-gap" },
            card(L.mr.position, r.position_cents.as_of, h("table", null, h("tbody", null, Object.keys(L.mr.pos).filter((k) => r.position_cents[k]).map((k) =>
              h("tr", null, h("td", null, L.mr.pos[k]), krTd(r.position_cents[k])))))),
            r.open_questions.length ? card(L.mr.open, null, h("ul", { class: "rules" }, r.open_questions.map((q) =>
              h("li", null, L.monthCheck[q.check] ? said(q) : q.detail)))) : null));
    }
    await load();
  }

  VIEWS.reports = async () => {
    const kind = S.sub.reports || "income";
    const [from, to] = fyRange();
    const seg = h("div", { class: "seg" }, [["month", L.monthReport], ["income", L.income], ["balance", L.balanceSheet], ["trial", L.trial]].map(([k, label]) =>
      h("button", { "aria-pressed": kind === k ? "true" : "false", onclick: () => { location.hash = "reports/" + k; } }, label)));
    if (kind === "month") return monthReport(seg);
    const fromIn = h("input", { type: "date", value: from, min: from, max: to });
    const toIn = h("input", { type: "date", value: S.ctx.today < to && S.ctx.today > from ? S.ctx.today : to, min: from, max: to });
    const body = h("div");
    const bar = h("div", { class: "toolbar" }, seg, h("span", { class: "grow" }),
      kind !== "balance" ? h("label", { class: "row small muted" }, L.from, fromIn) : null,
      h("label", { class: "row small muted" }, kind === "balance" ? L.asOf : L.to, toIn));
    async function load() {
      if (kind === "income") {
        const r = await api("accounting_reports", { type: "income_statement", from_date: fromIn.value, to_date: toIn.value });
        const rows = [];
        const total = (label, c) => rows.push(h("tr", { class: "total" }, h("td", { colspan: 2 }, label), numTd(c)));
        r.sections.forEach((s) => {
          if (!s.accounts.length && !s.amount_cents) return;
          rows.push(h("tr", { class: "head" }, h("td", { colspan: 2 }, s.label), numTd(s.amount_cents)));
          s.accounts.forEach((a) => rows.push(h("tr", { class: "click", onclick: () => { location.hash = "ledger/" + a.account_code; } },
            h("td", { class: "code" }, a.account_code), h("td", null, a.account_name), numTd(a.amount_cents))));
          if (s.key === "other_operating_costs") total(L.operating, r.operating_result_cents);
          if (s.key === "financial") total(L.afterFin, r.result_after_financial_cents);
          if (s.key === "appropriations") total(L.beforeTax, r.result_before_tax_cents);
        });
        total(L.net, r.net_result_cents);
        fill(body, card(L.income, r.from_date + " – " + r.to_date, h("table", null, h("tbody", null, rows))));
      } else if (kind === "balance") {
        const r = await api("accounting_reports", { type: "balance_sheet", to_date: toIn.value });
        const side = (key, label, total) => {
          const rows = [];
          r.sections.filter((s) => s.side === key && (s.accounts.length || s.amount_cents)).forEach((s) => {
            rows.push(h("tr", { class: "head" }, h("td", { colspan: 2 }, s.label), h("td"), h("td"), numTd(s.amount_cents)));
            s.accounts.forEach((a) => rows.push(h("tr", a.account_code ? { class: "click", onclick: () => { location.hash = "ledger/" + a.account_code; } } : null,
              h("td", { class: "code" }, a.account_code || ""), h("td", null, a.account_name),
              a.opening_cents !== undefined ? numTd(a.opening_cents) : h("td"), a.movement_cents !== undefined ? numTd(a.movement_cents) : h("td"), numTd(a.balance_cents))));
          });
          rows.push(h("tr", { class: "total" }, h("td", { colspan: 4 }, L.sum + " " + label.toLowerCase()), numTd(total)));
          return card(label, null, h("div", { class: "table-wrap" }, h("table", null,
            h("thead", null, h("tr", null, h("th"), h("th"), h("th", { class: "num" }, L.opening), h("th", { class: "num" }, L.movement), h("th", { class: "num" }, L.closing))),
            h("tbody", null, rows))));
        };
        fill(body, h("div", { class: "note " + (r.balanced ? "good" : "bad") + " gap-below" },
          r.balanced ? L.balanced : L.notBalanced + " " + money(r.difference_cents)),
        h("div", { class: "grid" }, side("assets", L.assets, r.total_assets_cents), side("equity_liabilities", L.eqLiab, r.total_equity_liabilities_cents)));
      } else {
        const r = await api("accounting_reports", { type: "trial_balance", from_date: fromIn.value, to_date: toIn.value });
        fill(body, card(L.trial, r.from_date + " – " + r.to_date, h("div", { class: "table-wrap" }, h("table", null,
          h("thead", null, h("tr", null, h("th", null, L.code), h("th", null, L.name), h("th", { class: "num" }, L.opening),
            h("th", { class: "num" }, L.debit), h("th", { class: "num" }, L.credit), h("th", { class: "num" }, L.closing))),
          h("tbody", null, r.accounts.map((a) => h("tr", { class: "click", onclick: () => { location.hash = "ledger/" + a.account_code; } },
            h("td", { class: "code" }, a.account_code), h("td", null, a.account_name), numTd(a.opening_cents), numTd(a.debit_cents),
            numTd(a.credit_cents), numTd(a.closing_cents))),
          h("tr", { class: "total" }, h("td", { colspan: 2 }, L.sum), numTd(r.totals_cents.opening), numTd(r.totals_cents.debit),
            numTd(r.totals_cents.credit), numTd(r.totals_cents.closing)))))));
      }
    }
    fromIn.addEventListener("change", load);
    toIn.addEventListener("change", load);
    fill(main, bar, body);
    await load();
  };

  VIEWS.vat = async () => {
    const ps = vatPeriods();
    if (!ps.length) { fill(main, card(L.vat, null, h("p", { class: "empty" }, "vat_period = none"))); return; }
    const today = S.ctx.today;
    const done = ps.filter((p) => p.to < today);
    let cur = ps.find((p) => p.from + "_" + p.to === S.sub.vat) || done[done.length - 1] || ps[0];
    let showAll = false;
    const sel = h("select", { onchange: (e) => { location.hash = "vat/" + e.target.value; } },
      ps.map((p) => h("option", { value: p.from + "_" + p.to, selected: p === cur }, p.label)));
    const allBtn = h("label", { class: "row small muted" }, h("input", { type: "checkbox", onchange: (e) => { showAll = e.target.checked; load(); } }), L.showAll);
    const body = h("div");
    async function load() {
      const [r, cal] = await Promise.all([api("prepare_vat_return", { from: cur.from, to: cur.to }),
        api("statutory_deadlines", { from: cur.to, days: 120 })]);
      const dl = cal.deadlines.find((d) => d.kind === "vat_return" && d.period_to === cur.to);
      const boxes = r.boxes.filter((b) => showAll || b.amount_cents || b.code === "49");
      fill(body, 
        h("div", { class: "grid kpis" },
          h("div", { class: "card kpi" }, h("div", { class: "label" }, L.net49), h("div", { class: "value" }, short(r.net_to_pay_cents) + " kr"),
            h("div", { class: "kpi-note" }, r.net_to_pay_cents >= 0 ? L.toPay : L.toGet)),
          dl ? h("div", { class: "card kpi" }, h("div", { class: "label" }, dl.label), h("div", { class: "value" }, dl.due_date),
            h("div", { class: "row kpi-note" }, chip(L[{ filed: "filed", overdue: "overdue", due_soon: "dueSoon", upcoming: "upcoming" }[dl.status]],
              { filed: "good", overdue: "bad", due_soon: "draft" }[dl.status]),
            dl.filing && dl.filing.reference ? h("span", null, dl.filing.reference) : null,
            dl.status !== "filed" ? h("button", { class: "btn small", onclick: () => markFiled(dl, load) }, L.markFiled) : null)) : null),
        r.coverage.unmapped_vat_accounts.length ? h("div", { class: "note bad section-gap" }, L.unmapped + " " +
          r.coverage.unmapped_vat_accounts.map((a) => a.account_code + " " + a.account_name).join(", ")) : null,
        (r.coverage.warnings || []).map((w) => h("div", { class: "note " + (w.code === "NOT_BOOKED_YET" ? "warn" : "bad") + " section-gap" }, typeof L.vatWarn[w.code] === "function" ? L.vatWarn[w.code](w) : L.vatWarn[w.code] || w.text,
          w.accounts ? " (" + w.accounts.map((a) => a.account_code + " " + a.account_name).join(", ") + ")" : "")),
        r.drafts_in_period ? h("div", { class: "note warn section-gap" }, r.drafts_in_period + " " + L.drafts.toLowerCase()) : null,
        h("div", { class: "section-gap" }, card("SKV 4700 · " + cur.label, r.period.from + " – " + r.period.to, h("table", null,
          h("thead", null, h("tr", null, h("th", null, L.box), h("th", null, ""), h("th", { class: "num" }, L.amount))),
          h("tbody", null, boxes.map((b) => h("tr", { class: b.code === "49" ? "total" : "" }, h("td", { class: "code" }, b.code), h("td", null, b.label),
            h("td", { class: "num" }, short(b.amount_cents)))))))));
    }
    fill(main, h("div", { class: "toolbar" }, sel, allBtn), body);
    await load();
  };

  // --- the year-end: the same checklist the agent follows; the person answers what only they can see ----------
  const YE = {};  // what the person has answered, per year, while the page is open
  async function yearEnd(el, reload) {
    const a = YE[S.fy] || (YE[S.fy] = { confirmed: [] });
    const c = await api("year_end_checklist", { fiscal_year: S.fy, confirmed: a.confirmed, ...(a.loss === undefined ? {} : { tax_loss_carryforward_cents: a.loss }) });
    const again = () => yearEnd(el, reload);
    const mark = { done: ["ok", "✓"], todo: ["no", "→"], ask: ["info", "?"], wait: ["wait", "·"], none: ["wait", "–"] };
    const lines = (e) => h("table", { class: "ye-lines" }, h("tbody", null, e.lines.map((l) => h("tr", null, h("td", { class: "code" }, l.account_code),
      h("td", { class: "wrap" }, l.account_name || ""), numTd(l.debit_cents || null), numTd(l.credit_cents || null)))));
    const row = (s) => {
      const t = (L.ye.text[s.step] || {})[s.status], more = [];
      const text = t ? t(s, c) : LANG === "sv" ? (s.status === "wait" ? L.ye.waits : "") : s.text;
      if (["documents", "balances_agree", "accruals"].includes(s.step) && (s.status === "ask" || a.confirmed.includes(s.step))) {
        more.push(h("label", { class: "row small" }, h("input", { type: "checkbox", checked: a.confirmed.includes(s.step), onchange: (e) => {
          a.confirmed = a.confirmed.filter((x) => x !== s.step).concat(e.target.checked ? [s.step] : []); again();
        } }), L.ye.confirm));
      }
      if (s.accounts && s.status === "ask") more.push(h("div", { class: "small muted" }, s.accounts.map((x) => x.account_code + ": " + money(x.amount_cents) + " kr").join(" · ")));
      if (s.step === "tax" && s.previous_loss_cents && !s.booked_cents) {
        const inp = h("input", { inputmode: "decimal", class: "short", value: a.loss === undefined ? "" : String(a.loss / 100).replace(".", LANG === "sv" ? "," : ".") });
        more.push(h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); const n = parseKr(inp.value); if (n !== null && n >= 0) { a.loss = n; again(); } } },
          h("label", { class: "small" }, L.ye.loss, " ", inp), h("button", { class: "btn small" }, L.ye.use)));
      }
      if (s.entry && s.status === "todo") {
        more.push(lines(s.entry), h("button", { class: "btn small primary", onclick: async (e) => {
          e.target.disabled = true;
          if (await act(() => api("manage_journal_entry", { action: "create", ...s.entry }), L.saved)) reload(); else e.target.disabled = false;
        } }, L.ye.book));
      }
      return h("div", { class: "check " + mark[s.status][0] }, h("span", { class: "mark2" }, mark[s.status][1]),
        h("div", { class: "grow" }, h("div", null, L.ye.name[s.step]), text ? h("div", { class: "small muted" }, text) : null, more));
    };
    fill(el, card(L.ye.title, c.label, c.done ? h("div", { class: "note good" }, L.ye.done) : null, c.steps.map(row)));
  }

  // --- the tax return and the annual report: the books' figures, and what only people can add -------------------
  const whole = (n) => money(n * 100).replace(/[.,]00$/, "");
  async function taxReturn(el) {
    const P = L.paper, load = (r) => draw(r);
    const set = async (a) => { const r = await act(() => api("income_tax_return", { action: "set", fiscal_year: S.fy, ...a }), L.saved); if (r) load(r); };
    const question = (q) => {
      const text = P.asks[q.code] || q.text;
      if (q.key === "boxes") return h("div", { class: "check info" }, h("span", { class: "mark2" }, "?"), h("div", { class: "grow" }, text));
      if (q.code === "ASSISTED" || q.code === "AUDITED") {
        return h("div", { class: "check info" }, h("span", { class: "mark2" }, "?"), h("div", { class: "grow" }, text, h("div", { class: "row" },
          h("button", { class: "btn small", onclick: () => set({ [q.key]: true }) }, P.yes), h("button", { class: "btn small", onclick: () => set({ [q.key]: false }) }, P.no))));
      }
      const inp = h("input", { inputmode: "decimal", class: "short", "aria-label": text });
      return h("div", { class: "check info" }, h("span", { class: "mark2" }, "?"), h("div", { class: "grow" }, text,
        h("form", { class: "row", onsubmit: (e) => { e.preventDefault(); const n = parseKr(inp.value); if (n !== null && n >= 0) set({ [q.key]: n }); } }, inp, h("button", { class: "btn small" }, P.save))));
    };
    const copy = async (text) => {
      try { await navigator.clipboard.writeText(text); toast(P.copied + ": " + (text.includes("\n") ? P.copyAll.toLowerCase() : text)); } catch (e) { toast(L.error + ": " + e.message, true); }
    };
    // as on the form: the amount without its printed sign, which is what one types
    const boxes = (rows) => rows.map((x) => h("tr", null, h("td", { class: "code" }, x.box), h("td", { class: "wrap" }, x.label, x.sign === "-" && !["1.2", "4.2", "4.16"].includes(x.box) ? h("span", { class: "small muted" }, " (−, " + P.minus + ")") : null,
      x.by_hand ? h("span", { class: "small muted" }, " · " + P.byHand) : null), h("td", { class: "num" }, h("button", { class: "amount", title: P.copy, "aria-label": P.copy + " " + x.box, onclick: () => copy(String(x.kr)) }, whole(x.kr)))));
    const part = (title, rows, more) => rows.length || more ? [h("h3", { class: "form-part" }, title), h("table", { class: "boxes" }, h("tbody", null, boxes(rows), more))] : null;
    function draw(r) {
      const all = [...r.page_1, ...r.schedule_INK2R, ...r.adjustments_INK2S, ...r.information_INK2S];
      const ticks = ["assisted", "audited"].filter((k) => r.given[k] !== undefined).map((k) => h("tr", null, h("td"), h("td", { class: "wrap" }, P.ticks[k]), h("td", { class: "num" }, r.given[k] ? P.yes : P.no)));
      const top = r.page_1[0], tax = r.checks.find((c) => c.code === "TAX_BOOKED");
      fill(el, card(P.ink, r.period, h("p", null, (r.taxable_kr >= 0 ? P.over : P.under) + " ", h("strong", null, whole(top.kr) + " " + P.kr), " · " + P.tax + " ", h("strong", null, whole(r.tax_kr) + " " + P.kr),
          tax && !tax.ok ? h("span", { class: "muted" }, " (" + P.booked + " " + whole(r.tax_booked_kr) + " " + P.kr + ")") : null),
        r.ask_person.map(question),
        h("p", { class: "section-gap" }, P.how), r.ready ? null : h("div", { class: "note warn" }, P.preview),
        h("div", { class: "row section-gap" }, h("a", { class: "btn small primary", target: "_blank", rel: "noopener", href: r.web_form.url }, P.service),
          h("button", { class: "btn small", onclick: () => copy(all.map((x) => x.box + "\t" + x.kr + "\t" + x.label).join("\n")) }, P.copyAll)),
        h("div", { class: "form-paper section-gap" }, h("p", { class: "small muted" }, S.ctx.company + " · " + (S.ctx.org_number || "") + " · " + r.date_from + " – " + r.date_to),
          part(P.parts.page_1, r.page_1), part(P.parts.balance, r.schedule_INK2R.filter((x) => x.box.startsWith("2."))), part(P.parts.income, r.schedule_INK2R.filter((x) => x.box.startsWith("3."))),
          part(P.parts.adjust, r.adjustments_INK2S), part(P.parts.info, r.information_INK2S, ticks.length ? ticks : null)),
        h("details", { class: "section-gap" }, h("summary", null, P.files), h("p", { class: "small muted" }, P.sruHint), h("a", { class: "btn small", href: "/export/ink2?fiscal_year=" + S.fy }, P.sru))));
    }
    try { load(await api("income_tax_return", { fiscal_year: S.fy })); } catch (e) { fill(el, card(P.ink, null, h("p", { class: "muted" }, e.message))); }
  }
  async function annualReport(el) {
    const P = L.paper, opened = {};
    const set = async (a) => { const r = await act(() => api("annual_report", { action: "set", fiscal_year: S.fy, ...a }), L.saved); if (r) draw(r); };
    const tag = { required: [P.req, "draft"], ask: [P.ask, "draft"], suggested: [P.sug, "good"], optional: [P.opt, ""], own: [P.own, ""] };
    function block(b) {
      const area = h("textarea", { rows: 3, "aria-label": b.title, placeholder: b.starting_text || "" });
      area.value = b.text || "";
      const own = b.status === "own", silent = b.key === "employees";
      const keep = () => { if (area.value.trim() && area.value.trim() !== (b.text || "").trim()) set({ blocks: { [b.key]: area.value } }); };
      const row = h("div", { class: "row" });
      if (!own) {
        if (b.starting_text && !b.text) row.append(h("button", { class: "btn small", onclick: () => { area.value = b.starting_text; area.focus(); } }, P.starting));
        if (!silent || b.text) row.append(h("button", { class: "btn small primary", onclick: keep }, P.save));
        if (b.status !== "required") row.append(h("button", { class: "btn small", onclick: () => set({ blocks: { [b.key]: false } }) }, P.none));
      }
      const editing = b.use || opened[b.key];
      const body = editing ? [own ? h("p", { class: "small" }, b.text) : silent && !b.text ? h("div", { class: "small muted" }, P.people + ": " + (last.given.employees === undefined ? P.below : last.given.employees)) : area, row]
        : [h("div", { class: "row" }, h("button", { class: "btn small", onclick: () => { if (silent) set({ blocks: { [b.key]: true } }); else { opened[b.key] = true; draw(last); } } }, b.status === "ask" ? P.yes : P.add),
          b.status === "ask" && b.unanswered ? h("button", { class: "btn small", onclick: () => set({ blocks: { [b.key]: false } }) }, P.no) : null)];
      return h("div", { class: "check " + (b.missing ? "info" : b.use ? "ok" : "maybe") }, h("span", { class: "mark2" }, b.missing ? "?" : b.use ? "✓" : "+"),
        h("div", { class: "grow" }, h("div", null, b.title + " ", chip(tag[b.status][0], tag[b.status][1])), b.why ? h("div", { class: "small muted" }, b.why) : null, body));
    }
    let last;
    function draw(r) {
      last = r;
      const g = r.given, front = r.blocks.filter((b) => b.status !== "optional" || b.use || opened[b.key]), rest = r.blocks.filter((b) => !front.includes(b));
      const lack = (m) => { const [k, v] = m.what.split(":"), b = r.blocks.find((x) => x.key === v), t = P.lack[k]; return k === "block" ? t(b.title, b.unanswered) : typeof t === "function" ? t(v) : t || m.text; };
      const industry = h("select", { "aria-label": P.industry, onchange: (e) => e.target.value && set({ industry: e.target.value }) }, h("option", { value: "" }, P.pick),
        Object.entries(r.industries).map(([k, v]) => h("option", { value: k, selected: g.industry === k }, v)));
      const chosen = g.figures || [];
      const figs = Object.entries(r.figures).map(([k, v]) => h("label", { class: "row small" }, h("input", { type: "checkbox", checked: chosen.includes(k), onchange: (e) => set({ figures: chosen.filter((x) => x !== k).concat(e.target.checked ? [k] : []) }) }),
        v, r.suggested_figures.includes(k) ? chip(P.sugFig, "good") : null));
      const lines = (g.signers || []).map((x) => x.name + ", " + x.role).join("\n");
      const details = h("form", { class: "settings", onsubmit: (e) => {
        e.preventDefault();
        const f = Object.fromEntries(new FormData(e.target).entries()), a = { place: f.place, sign_date: f.sign_date || null, agm_date: f.agm_date || null,
          signers: f.signers.split("\n").map((x) => x.split(",")).filter((x) => x[0].trim()).map((x) => ({ name: x[0].trim(), role: x.slice(1).join(",").trim() })) };
        a.employees = f.employees.trim() ? Number(f.employees.replace(",", ".")) : null;
        a.dividend_cents = f.dividend.trim() ? parseKr(f.dividend) : null;
        const years = {};
        for (const m of missing) {
          const n = parseKr(f["s" + m] || ""), q = parseKr(f["r" + m] || ""), s = Number((f["p" + m] || "").replace(",", ".") || NaN);
          if (n !== null && q !== null && !Number.isNaN(s)) years[m] = { net_sales_cents: n, result_cents: q, solidity_percent: s };
        }
        if (Object.keys(years).length) a.years = years;
        set(a);
      } });
      const missing = r.missing.filter((m) => m.what.startsWith("years:")).map((m) => m.what.slice(6));
      const inp = (name, label, value, type) => h("label", null, h("span", null, label), h("input", { name, type: type || "text", value: value === undefined || value === null ? "" : String(value) }));
      const signers = h("textarea", { name: "signers", rows: 2 });
      signers.value = lines;
      details.append(h("div", { class: "cols" }, inp("employees", P.people, g.employees), inp("dividend", P.dividend, g.dividend_cents ? g.dividend_cents / 100 : ""), inp("place", P.place, g.place),
        inp("sign_date", P.signed, g.sign_date, "date"), inp("agm_date", P.agm, g.agm_date, "date")), h("label", null, h("span", null, P.signers), signers),
        ...missing.map((y) => h("div", { class: "cols" }, inp("s" + y, y + ": " + P.sales), inp("r" + y, y + ": " + P.result), inp("p" + y, y + ": " + P.solid))), h("button", { class: "btn small primary" }, P.save));
      fill(el, card(P.ar, h("span", null, chip(r.draft ? P.draft : P.ready, r.draft ? "draft" : "good")),
        h("div", { class: "row" }, h("a", { class: "btn small", target: "_blank", rel: "noopener", href: "/export/annual?fiscal_year=" + S.fy }, P.open),
          !r.draft && g.agm_date ? h("a", { class: "btn small", target: "_blank", rel: "noopener", href: "/export/annual?certified=1&fiscal_year=" + S.fy }, P.certified) : null),
        r.missing.length ? h("div", { class: "note section-gap" }, h("strong", null, P.left), h("ul", { class: "rules" }, r.missing.map((m) => h("li", null, lack(m))))) : null,
        h("label", { class: "row section-gap" }, P.industry, industry), h("p", { class: "small muted" }, P.industryHint),
        front.map(block),
        h("details", { class: "section-gap" }, h("summary", null, P.more), rest.map(block)),
        h("details", { class: "section-gap" }, h("summary", null, P.figures), figs, r.own_figure_ideas.length ? h("p", { class: "small muted" }, P.ideas + r.own_figure_ideas.join(" · ")) : null),
        h("details", { class: "section-gap", open: r.missing.some((m) => m.what === "signers" || m.what.startsWith("years:")) }, h("summary", null, P.details), details)));
    }
    try { draw(await api("annual_report", { fiscal_year: S.fy })); } catch (e) { fill(el, card(P.ar, null, h("p", { class: "muted" }, e.message))); }
  }

  const said = (x) => { const t = L.monthCheck[x.check][1]; return typeof t === "function" ? t(x) : t; };

  // --- plans: what is spread over months, approved once and booked month by month ------------------------------
  const planChip = (p) => chip(L.pl.status[p.status], { proposed: "draft", active: "good", stopped: "closed" }[p.status]);
  const planTime = (p) => monthName(p.start_month) + (p.end_month > p.start_month ? " – " + monthName(p.end_month) : "");
  const afterPlan = async (id) => { await refreshCtx(); await show(); if (id) openPlan(id); };
  async function openPlan(id) {
    const p = await api("manage_accrual_plan", { action: "get", plan_id: id });
    const run = (args, ok) => act(() => api("manage_accrual_plan", { plan_id: id, ...args }), ok);
    const buttons = h("div", { class: "row section-gap" });
    if (p.status === "proposed") {
      buttons.append(
        h("button", { class: "btn primary", onclick: async () => { if (confirm(L.pl.approveAsk) && await run({ action: "approve" }, L.saved)) afterPlan(id); } }, L.pl.approve),
        h("button", { class: "btn danger", onclick: async () => {
          const reason = prompt(L.pl.declineAsk);
          if (reason !== null && await run({ action: "delete", reason }, L.removed)) { closeDrawer(); afterPlan(); }
        } }, L.pl.decline));
    } else {
      if (p.due.length) buttons.append(h("button", { class: "btn primary", onclick: async () => { if (await run({ action: "book" }, L.posted)) afterPlan(id); } }, L.pl.book));
      if (p.status === "active") buttons.append(h("button", { class: "btn", onclick: async () => {
        const reason = prompt(L.pl.stopAsk);
        if (!reason) return;
        const rest = p.left_cents && confirm(L.pl.restAsk(p.left_cents)) ? "now" : "leave";
        if (await run({ action: "stop", reason, rest }, L.saved)) afterPlan(id);
      } }, L.pl.stop));
    }
    drawer(h("h2", null, p.name), h("div", { class: "row" }, planChip(p), h("span", { class: "muted" }, L.pl.kind[p.kind])),
      p.source_reversed ? h("div", { class: "note bad section-gap" }, L.pl.gone) : null,
      h("dl", { class: "facts" },
        h("dt", null, L.pl.total), h("dd", null, money(p.total_cents) + " kr"),
        h("dt", null, L.pl.period), h("dd", null, planTime(p) + " · " + p.months + " " + L.pl.months.toLowerCase()),
        h("dt", null, L.pl.per), h("dd", null, money(p.month_cents) + " kr"),
        h("dt", null, L.pl.left), h("dd", null, money(p.left_cents) + " kr"),
        h("dt", null, L.pl.accounts), h("dd", null, p.result_account + " " + p.result_account_name + " · " + p.balance_account + " " + p.balance_account_name),
        p.source ? [h("dt", null, L.pl.source), h("dd", null, h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); openEntry(p.source.entry_id); } }, p.source.voucher), " " + p.source.description)] : null,
        p.document ? [h("dt", null, L.documents), h("dd", null, p.document.url ? h("a", { href: p.document.url, target: "_blank", rel: "noopener noreferrer" }, p.document.label) : p.document.label + (p.document.ref ? " · " + p.document.ref : ""))] : null,
        p.note ? [h("dt", null, L.pl.note), h("dd", null, p.note)] : null,
        h("dt", null, L.createdBy), h("dd", null, who(p.created_by) + (p.approved_by ? " · " + L.approvedBy.toLowerCase() + " " + who(p.approved_by).toLowerCase() : "")),
        p.stop_reason ? [h("dt", null, L.pl.status.stopped), h("dd", null, p.stop_reason)] : null),
      p.status === "proposed" && p.moved_first ? h("div", { class: "note section-gap" }, L.pl.moved(p)) : null,
      p.catches_up ? h("div", { class: "note warn section-gap" }, L.pl.catches(p)) : null,
      p.turned_back_in && p.status !== "done" ? h("div", { class: "note section-gap" }, L.pl.turned(p)) : null,
      buttons, h("h3", null, L.pl.entries),
      p.entries.length ? h("div", { class: "table-wrap" }, h("table", null, h("tbody", null, p.entries.map((e) => h("tr", { class: "click", onclick: () => openEntry(e.entry_id) },
        h("td", { class: "code" }, e.voucher || chip(L.draft, "draft")), h("td", { class: "code" }, e.date),
        h("td", null, L.pl.part[e.part], e.part === "part" ? h("div", { class: "small muted" }, monthName(e.months[0]) + (e.months[1] > e.months[0] ? " – " + monthName(e.months[1]) : "")) : null), numTd(e.amount_cents)))))) : h("p", { class: "empty" }, L.pl.nothing));
  }
  function newPlan() {
    const kind = h("select", { name: "kind" }, Object.entries(L.pl.kind).map(([k, t]) => h("option", { value: k }, t)));
    const row = (label, name, attrs) => h("label", null, h("span", null, label), h("input", { type: "text", name, ...attrs }));
    const f = h("form", { class: "settings", onsubmit: async (e) => {
      e.preventDefault();
      const d = Object.fromEntries([...new FormData(f).entries()].filter(([, v]) => String(v).trim()));
      const total = d.total ? parseKr(d.total) : null; delete d.total;
      const p = await act(() => api("manage_accrual_plan", { action: "create", fiscal_year: S.fy, ...d, months: +d.months, ...(total ? { total_cents: total } : {}) }), L.saved);
      if (p) afterPlan(p.id);
    } }, h("label", null, h("span", null, L.kind), kind), row(L.pl.voucher, "source_voucher", {}), h("p", { class: "small muted" }, L.pl.voucherHint), row(L.pl.name, "name", { maxlength: 200 }),
      row(L.pl.months, "months", { inputmode: "numeric", pattern: "\\d{1,3}", required: true }), row(L.pl.start + " (ÅÅÅÅ-MM)", "start_month", { pattern: "\\d{4}-\\d{2}", placeholder: S.ctx.today.slice(0, 7) }),
      row(L.pl.amount, "total", { inputmode: "decimal" }), row(L.pl.acc, "result_account", { placeholder: "6310" }), row(L.pl.note, "note", {}),
      h("button", { class: "btn primary", type: "submit" }, L.pl.make));
    drawer(h("h2", null, L.pl.add.replace("…", "")), f);
  }
  async function planCard() {
    const r = await api("manage_accrual_plan", { action: "list" });
    return card(L.pl.title, L.pl.hint, r.plans.length ? h("div", { class: "table-wrap" }, h("table", null,
      h("thead", null, h("tr", null, h("th", null, L.pl.name), h("th", { class: "hide-sm" }, L.pl.period), h("th", { class: "num hide-sm" }, L.pl.per), h("th", { class: "num" }, L.pl.left), h("th", null, L.status))),
      h("tbody", null, r.plans.map((p) => h("tr", { class: "click", onclick: () => openPlan(p.id) },
        h("td", { class: "wrap" }, p.name, h("div", { class: "small muted" }, L.pl.kind[p.kind] + " · " + money(p.total_cents) + " kr")), h("td", { class: "hide-sm" }, planTime(p)),
        h("td", { class: "num hide-sm" }, money(p.month_cents)), h("td", { class: "num" }, money(p.left_cents)), h("td", { class: "nowrap" }, planChip(p))))))) : h("p", { class: "empty" }, L.pl.empty),
      h("div", { class: "row section-gap" }, h("button", { class: "btn", onclick: newPlan }, L.pl.add),
        r.summary.parts_to_book ? h("button", { class: "btn primary", onclick: async () => { if (await act(() => api("manage_accrual_plan", { action: "book" }), L.posted)) afterPlan(); } }, L.pl.book) : null));
  }

  VIEWS.periods = async () => {
    const r = await api("list_accounting_periods", { fiscal_year: S.fy });
    const plansCard = await planCard();
    const lastClosed = [...r.months].reverse().find((m) => m.status === "closed");
    const reload = () => { refreshCtx(); show(); };
    async function closeFlow(m) {
      const c = await api("month_close_checklist", { month: m.month });
      drawer(h("h2", null, L.checklist), h("p", { class: "muted" }, monthName(m.month)),
        c.checks.map((x) => h("div", { class: "check " + (x.ok ? "ok" : x.blocking ? "no" : "info") },
          h("span", { class: "mark2" }, x.ok ? "✓" : x.blocking ? "✕" : "!"), h("div", { class: "grow" },
            L.monthCheck[x.check] ? [h("div", null, L.monthCheck[x.check][0]), x.ok ? null : h("div", { class: "small muted" }, said(x))]
              : [h("div", null, x.check.replace(/_/g, " ")), h("div", { class: "small muted" }, x.detail)],
            x.check === "plans_booked" && !x.ok ? h("button", { class: "btn small", onclick: async () => {
              if (await act(() => api("manage_accrual_plan", x.fix.args), L.posted)) { await refreshCtx(); closeFlow(m); }
            } }, L.bookParts) : null))),
        h("div", { class: "note section-gap " + (c.ready && !c.look_at.length ? "good" : "warn") }, c.ready ? (c.look_at.length ? L.lookTitle : L.ready)
          : L.notReady + " " + c.checks.filter((x) => x.blocking && !x.ok).map((x) => L.monthCheck[x.check] ? said(x) : x.detail).join(" ")),
        h("div", { class: "row section-gap" }, h("button", { class: "btn primary", disabled: !c.ready, onclick: async () => {
          if (await act(() => api("close_accounting_period", { month: m.month }), L.closed)) { closeDrawer(); reload(); }
        } }, L.closeMonth)));
    }
    const ye = h("div", { class: "section-gap" });
    fill(main, card(L.periods, r.date_from + " – " + r.date_to, h("table", null,
      h("thead", null, h("tr", null, h("th", null, L.month), h("th", { class: "num hide-sm" }, L.entries), h("th", { class: "num hide-sm" }, L.onlyDrafts), h("th", null, L.status), h("th"))),
      h("tbody", null, r.months.map((m) => h("tr", null, h("td", null, monthName(m.month)), h("td", { class: "num hide-sm" }, m.entries),
        h("td", { class: "num hide-sm" }, m.drafts || ""),
        h("td", null, chip(m.status === "closed" ? L.closed : L.open, m.status === "closed" ? "closed" : ""),
          m.closed_by ? h("span", { class: "small muted" }, " " + who(m.closed_by) + " " + m.closed_at.slice(0, 10)) : null),
        h("td", { class: "num" },
          m.status === "open" && m.month + "-28" < S.ctx.today ? h("button", { class: "btn small", onclick: () => closeFlow(m) }, L.close) : null,
          lastClosed && m.month === lastClosed.month ? h("button", { class: "btn small", onclick: async () => {
            const reason = prompt(L.reopenPrompt);
            if (reason && await act(() => api("reopen_accounting_period", { month: m.month, reason }), L.open)) reload();
          } }, L.reopen) : null)))))), h("div", { class: "section-gap" }, plansCard), ye);
    if (r.date_from <= S.ctx.today) {
      await yearEnd(ye, reload);
      if (S.ctx.legal_form === "AB") {
        const tax = h("div", { class: "section-gap" }), report = h("div", { class: "section-gap" });
        main.append(report, tax);
        await Promise.all([annualReport(report), taxReturn(tax)]);
      }
    }
  };

  VIEWS.accounts = async () => {
    let all = false;
    const search = h("input", { type: "search", placeholder: L.search, class: "grow" });
    const list = h("div");
    async function load() {
      const r = await api("manage_chart_of_accounts", { action: "list", search: search.value || null, include_inactive: all, limit: 2000 });
      fill(list, h("p", { class: "small muted" }, r.total + " " + L.accounts.toLowerCase()), h("div", { class: "table-wrap" }, h("table", null,
        h("thead", null, h("tr", null, h("th", null, L.code), h("th", null, L.name), h("th", { class: "hide-sm" }, L.type), h("th"))),
        h("tbody", null, r.accounts.map((a) => h("tr", null, h("td", { class: "code" }, a.account_code || a.code),
          h("td", null, a.name, h("div", { class: "small muted" }, a.category + (a.origin === "bas2024" ? " · " + L.keptAccount : ""))), h("td", { class: "hide-sm muted" }, a.type),
          h("td", { class: "num" }, h("button", { class: "btn small", onclick: async () => {
            if (await act(() => api("manage_chart_of_accounts", { action: a.active ? "deactivate" : "activate", account_code: a.code }), L.saved)) load();
          } }, a.active ? L.deactivate : L.activate))))))));
    }
    let timer;
    search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(load, 250); });
    fill(main, h("div", { class: "toolbar" }, search,
      h("label", { class: "row small muted" }, h("input", { type: "checkbox", onchange: (e) => { all = e.target.checked; load(); } }), L.includeInactive)),
    card(L.accounts, (await api("manage_book_settings", { action: "get" })).accounting_pack.chart, list));
    await load();
  };

  function b64(buf) {
    const bytes = new Uint8Array(buf);
    let s = "";
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(s);
  }

  // --- agents: how an agent outside reaches the books, and who already does --------------------------
  function copyBox(text, cls) {
    const pre = h("pre", { class: "snippet" + (cls ? " " + cls : "") }, text);
    return h("div", { class: "copybox" }, pre, h("button", {
      class: "btn small copy", onclick: async () => {
        try { await navigator.clipboard.writeText(text); toast(L.copied); }
        catch (_) { const r = document.createRange(); r.selectNodeContents(pre); const s = getSelection(); s.removeAllRanges(); s.addRange(r); }
      },
    }, L.copy));
  }
  const SNIPPETS = {
    "Hermes": (u, k) => "# config.yaml\nmcp_servers:\n  book:\n    url: " + u + "\n    headers:\n      Authorization: Bearer " + k,
    "Claude Code": (u, k) => "claude mcp add --transport http book " + u + " \\\n  --header \"Authorization: Bearer " + k + "\"",
    "JSON": (u, k) => JSON.stringify({ mcpServers: { book: { type: "http", url: u, headers: { Authorization: "Bearer " + k } } } }, null, 2),
    "curl": (u, k) => "curl -s " + u + " \\\n  -H \"Authorization: Bearer " + k + "\" -H \"Content-Type: application/json\" \\\n  -d '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}'",
  };
  VIEWS.agents = async () => {
    const r = await api("agent_keys", { action: "list" });
    const said = (await api("person_approval", { action: "list" })).answered;
    const url = r.mcp_url;
    let key = null, kind = S.sub.snippet || "Hermes";
    const howTo = h("div");
    const keyBox = h("div");
    const drawHow = () => fill(howTo,
      h("div", { class: "seg section-gap" }, Object.keys(SNIPPETS).map((n) => h("button", {
        "aria-pressed": n === kind ? "true" : "false", onclick: () => { kind = n; S.sub.snippet = n; drawHow(); },
      }, n))),
      copyBox(SNIPPETS[kind](url, key || L.keyPh), key ? "" : "placeholder"));
    const name = h("input", { type: "text", placeholder: L.agentNamePh, maxlength: "32", "aria-label": L.agentName });
    const make = h("form", { class: "row", onsubmit: async (e) => {
      e.preventDefault();
      const made = await act(() => api("agent_keys", { action: "create", name: name.value }));
      if (!made) return;
      key = made.key;
      fill(keyBox, h("div", { class: "note warn section-gap" }, h("strong", null, made.name), " · ", L.keyOnce), copyBox(key, "key"));
      name.value = "";
      drawHow(); drawList(await api("agent_keys", { action: "list" }));
    } }, name, h("button", { class: "btn primary", type: "submit" }, L.makeKey));
    const listCard = h("div");
    const when = (t) => (t ? t.replace("T", " ").slice(0, 16) : L.never);
    const drawList = (x) => fill(listCard, card(L.withAccess, String(x.operator_keys.length + x.keys.length),
      h("div", { class: "table-wrap" }, h("table", null, h("thead", null, h("tr", null, h("th", null, L.agentCol), h("th", null, L.source), h("th", null, L.lastUsed), h("th", null, ""))),
        h("tbody", null,
          x.operator_keys.map((k) => h("tr", null, h("td", null, h("strong", null, k.name)), h("td", { class: "small muted" }, L.byOperator),
            h("td", { class: "code small" }, when(k.last_used)), h("td", null))),
          x.keys.map((k) => h("tr", null, h("td", null, h("strong", null, k.name)),
            h("td", { class: "small muted" }, L.madeHere + " " + k.created_at.slice(0, 10), h("div", { class: "code small" }, k.hint)),
            h("td", { class: "code small" }, when(k.last_used)),
            h("td", { class: "num" }, h("button", { class: "btn small danger", onclick: async () => {
              if (!confirm(L.confirmRevoke.replace("{n}", k.name))) return;
              if (await act(() => api("agent_keys", { action: "revoke", key_id: k.id }), L.revoked)) drawList(await api("agent_keys", { action: "list" }));
            } }, L.revoke))))))),
      x.operator_keys.length ? h("p", { class: "small muted" }, L.operatorNote) : null));
    drawHow(); drawList(r);
    fill(main,
      h("div", { class: "grid two" },
        card(L.connectTitle, L.connectHint,
          h("h3", { class: "step" }, L.step1), copyBox(url),
          h("h3", { class: "step" }, L.step2), make, keyBox,
          h("h3", { class: "step" }, L.step3), howTo),
        h("div", { class: "grid" },
          card(L.rulesTitle, null, h("ul", { class: "rules" },
            h("li", null, L.rulesKey),
            h("li", null, r.policy.agent_posting === "draft" ? L.rulesDraft : L.rulesDirect),
            Object.entries(L.ap.k).map(([k, t]) => h("li", null, L.ap.rule(t, r.policy[k]))),
            h("li", null, r.tools + " " + L.rulesTools)),
            r.unlocked && r.unlocked.length ? h("div", { class: "note warn section-gap" }, h("strong", null, L.unlockedTitle),
              h("ul", { class: "rules" }, r.unlocked.map((k) => h("li", null, L.locks[k] || k))), h("div", { class: "small" }, L.unlockedHint)) : null,
            h("p", { class: "small muted" }, L.rulesChange)),
          listCard)),
      h("div", { class: "section-gap" }, card(L.ap.log, L.ap.logHint, said.length ? h("div", { class: "table-wrap" }, h("table", null, h("tbody", null, said.map((x) => h("tr", null,
        h("td", { class: "code small nowrap" }, when(x.at)), h("td", null, h("strong", null, x.person), h("span", { class: "muted small" }, " " + L.ap.via + " " + x.agent),
          h("div", null, "”" + x.said + "”")), h("td", null, chip(x.answer === "yes" ? L.ap.yes : L.ap.no, x.answer === "yes" ? "good" : "bad")), h("td", { class: "small" }, x.question))))))
        : h("p", { class: "empty" }, L.ap.none))));
  };

  VIEWS.settings = async () => {
    const [st, tpl] = await Promise.all([api("manage_book_settings", { action: "get" }),
      api("manage_accounting_template", { action: "list", limit: 200 })]);
    const s = st.settings, pk = st.accounting_pack;
    const field = (key, label, input) => h("label", null, h("span", null, label), input);
    const inp = (key) => h("input", { type: "text", name: key, value: s[key] || "" });
    const sel = (key, opts) => h("select", { name: key }, opts.map(([v, t]) => h("option", { value: v, selected: s[key] === v }, t)));
    const form = h("form", { class: "settings", onsubmit: async (e) => {
      e.preventDefault();
      const data = { action: "set" };
      new FormData(form).forEach((v, k) => { data[k] = v; });
      if (await act(() => api("manage_book_settings", data), L.saved)) {
        if (data.language !== (s.language || "")) { location.reload(); return; }
        await refreshCtx(); frame(); show();
      }
    } },
    field("company_name", L.company, inp("company_name")), field("org_number", L.orgnr, inp("org_number")),
    field("legal_form", L.legal, sel("legal_form", [["", "—"], ["AB", "Aktiebolag (AB)"], ["EF", "Enskild firma (EF)"], ["HB", "Handelsbolag (HB)"], ["KB", "Kommanditbolag (KB)"], ["EK", "Ekonomisk förening"], ["IF", "Ideell förening"]])),
    field("vat_period", L.vatp, sel("vat_period", [["monthly", L.vatPer[0]], ["quarterly", L.vatPer[1]], ["yearly", L.vatPer[2]], ["none", L.vatPer[3]]])),
    field("eu_trade", L.euTrade, sel("eu_trade", [["", "—"], ["yes", L.yes], ["no", L.no]])),
    field("fiscal_start_month", L.startMonth, sel("fiscal_start_month", MONTHS.map((m, i) => [String(i + 1), m]))),
    field("time_zone", L.tz, inp("time_zone")),
    field("language", L.lang, sel("language", [["", L.langAuto], ["sv", "Svenska"], ["en", "English"]])),
    field("agent_posting", L.agentPosting, sel("agent_posting", [["direct", L.direct], ["draft", L.asDraft]])),
    h("button", { class: "btn primary", type: "submit" }, L.save));

    const file = h("input", { type: "file", accept: ".se,.si,.sie,.txt" });
    const plan = h("div", { class: "section-gap" });
    file.addEventListener("change", async () => {
      const f = file.files[0];
      if (!f) return;
      const content = b64(await f.arrayBuffer());
      fill(plan, h("p", { class: "muted" }, "…"));
      const p = await act(() => api("import_sie_file", { content_base64: content, file_name: f.name, dry_run: true }));
      if (!p) { fill(plan, ); return; }
      const v = p.verifications || {}, ob = p.opening_balances || {}, ac = p.accounts || {};
      fill(plan, h("dl", { class: "facts" },
        h("dt", null, L.company), h("dd", null, (p.company.name || "—") + (p.company.org_number ? " · " + p.company.org_number : "")),
        h("dt", null, "Encoding"), h("dd", null, p.encoding),
        h("dt", null, L.accounts), h("dd", null, "+" + (ac.to_add_count || 0)),
        h("dt", null, L.openingPage), h("dd", null, ob.skipped ? ob.skipped : (ob.rows || 0) + (ob.balanced === false ? " ⚠︎" : "")),
        h("dt", null, L.entries), h("dd", null, (v.to_import || 0) + (v.dates ? " (" + v.dates.first + " – " + v.dates.last + ")" : "") +
          (v.skipped_already_in_book ? " · " + v.skipped_already_in_book + " redan i boken" : ""))),
      ob.meets && ob.meets.agrees ? h("div", { class: "note good" }, L.obMeets + " " + ob.fiscal_year + ".") : null,
      p.blocked ? h("div", { class: "note bad" }, L.obBlocked + " " + (L.obNoMeet && ob.meets && ob.meets.differences.length
        ? L.obNoMeet(ob.fiscal_year, ob.meets.year, ob.meets.differences.slice(0, 8).map((d) => d.account_code + " (" + money(d.closes_with_cents) + " " + L.obAgainst + " " + money(d.book_opens_with_cents) + ")").join(", "))
        : p.blocked.message)) :
      h("div", { class: "row section-gap" }, h("button", { class: "btn primary", onclick: async () => {
        const r = await act(() => api("import_sie_file", { content_base64: content, file_name: f.name, dry_run: false }));
        if (r) { toast(L.saved); S.years = (await api("list_fiscal_years")).fiscal_years; await refreshCtx(); frame(); show(); }
      } }, L.importNow)));
    });

    const inv = h("form", { class: "settings", onsubmit: async (e) => {
      e.preventDefault();
      const data = { action: "set" };
      new FormData(inv).forEach((v, k) => { data[k] = v; });
      if (await act(() => api("manage_book_settings", data), L.saved)) { await refreshCtx(); show(); }
    } },
    field("address", L.address, inp("address")),
    h("div", { class: "grid two" }, field("postal_code", L.postal, inp("postal_code")), field("city", L.city, inp("city"))),
    h("div", { class: "grid two" }, field("vat_number", L.vatNo, inp("vat_number")), field("f_skatt", L.fskatt, sel("f_skatt", [["yes", L.yes], ["no", L.no]]))),
    field("registered_office", L.seat, inp("registered_office")),
    h("div", { class: "grid two" }, field("bankgiro", L.bankgiro, inp("bankgiro")), field("plusgiro", L.plusgiro, inp("plusgiro"))),
    h("div", { class: "grid two" }, field("iban", L.iban, inp("iban")), field("bic", L.bic, inp("bic"))),
    field("invoice_email", L.invEmail, inp("invoice_email")),
    h("div", { class: "grid two" }, field("phone", L.phone, inp("phone")), field("website", L.web, inp("website"))),
    h("div", { class: "grid two" }, field("payment_terms_days", L.termsDays, inp("payment_terms_days")), field("invoice_start_number", L.startNo, inp("invoice_start_number"))),
    field("late_interest", L.lateInt, inp("late_interest")),
    field("reminder_days", L.remDays, inp("reminder_days")),
    h("p", { class: "small muted" }, mailOn() ? L.mailOn + " " + S.ctx.invoicing.mail.host + " · " + S.ctx.invoicing.mail.from : L.mailOff),
    h("button", { class: "btn primary", type: "submit" }, L.save));

    // how the person says yes: one choice for everything, and one kind may differ
    const how = sel("approvals", Object.entries(L.ap.m));
    const kinds = Object.entries(L.ap.k).map(([k, t]) => [t, sel(k, [["", ""], ...Object.entries(L.ap.m)])]);
    const howText = h("p", { class: "small muted" });
    const drawAp = () => { fill(howText, L.ap.text[how.value]); kinds.forEach(([, el]) => { el.options[0].textContent = L.ap.same(L.ap.m[how.value]); }); };
    how.addEventListener("change", drawAp);
    drawAp();
    const ap = h("form", { class: "settings", onsubmit: async (e) => {
      e.preventDefault();
      const data = { action: "set" };
      new FormData(ap).forEach((v, k) => { data[k] = v; });
      if (await act(() => api("manage_book_settings", data), L.saved)) { await refreshCtx(); show(); }
    } },
    S.ctx.creative_mode ? h("div", { class: "note warn" }, L.ap.creative) : null,
    h("label", null, h("span", null, L.ap.all), how), howText,
    h("details", { open: kinds.some(([, el]) => el.value !== "") }, h("summary", null, L.ap.except), kinds.map(([t, el]) => h("label", { class: "section-gap" }, h("span", null, t), el))),
    h("p", { class: "small muted" }, L.ap.rest),
    h("button", { class: "btn primary", type: "submit" }, L.save));

    fill(main, h("div", { class: "grid two" },
      h("div", { class: "grid" }, card(L.settings, null, form), card(L.invoicing, L.invoicingHint, inv)),
      h("div", { class: "grid" },
        card(L.pack.title, L.pack.hint, h("dl", { class: "facts" }, [[L.pack.country, L.pack[pk.country.toLowerCase()] || pk.country], [L.pack.chart, pk.chart + " · " + L.pack.counts(pk)], [L.pack.templates, String(pk.templates)],
          [L.pack.vat, pk.vat_return], [L.pack.tax, pk.tax_return], [L.pack.report, pk.annual_report], [L.pack.file, pk.exchange], [L.pack.currency, s.currency], [L.pack.who, pk.authority]]
          .map(([k, v]) => [h("dt", null, k), h("dd", null, v)])), h("p", { class: "small muted" }, L.pack.note)),
        card(L.ap.title, L.ap.hint, ap),
        card(L.sieImport, null, h("p", { class: "small muted" }, L.sieImportHint), file, plan),
        card(L.sieExport, null, h("p", { class: "small muted" }, L.sieExportHint),
          h("div", { class: "row" }, S.years.filter((y) => y.entries).map((y) => h("a", { class: "btn small", href: "/export/sie?fiscal_year=" + y.fiscal_year }, L.download + " " + y.label)))),
        card(L.fl.zip, null, h("p", { class: "small muted" }, L.fl.zipHint),
          h("div", { class: "row" }, S.years.filter((y) => y.entries).map((y) => h("a", { class: "btn small", href: "/export/archive?fiscal_year=" + y.fiscal_year }, L.download + " " + y.label)))),
        S.ctx.creative_mode ? card(L.empty.title, L.empty.hint, h("p", { class: "small muted" }, L.empty.text), h("button", { class: "btn danger", type: "button", onclick: async () => {
          const had = (await api("empty_book")).would_remove;
          const list = Object.entries(L.empty.kinds).filter(([k]) => had[k]).map(([k, t]) => t + ": " + had[k]).join(", ");
          if (!list) { toast(L.empty.nothing); return; }
          if (confirm(L.empty.ask(list)) && await act(() => api("empty_book", { dry_run: false }), L.empty.done)) location.reload();
        } }, L.empty.btn)) : null)),
    h("div", { class: "grid section-gap" },
      card(L.templates, tpl.templates.length + "", h("table", null, h("tbody", null, tpl.templates.slice(0, 40).map((t) => h("tr", null,
        h("td", null, t.name, h("div", { class: "small muted" }, t.lines.map((l) => l.account_code + (l.debit_pct ? " D" + l.debit_pct : " K" + l.credit_pct)).join(" · "))),
        h("td", { class: "num small muted" }, t.usage_count ? t.usage_count + " " + L.uses : ""))))))));
  };

  // --- start ---------------------------------------------------------------------------------------------
  async function start() {
    try {
      await refreshCtx();
      S.years = (await api("list_fiscal_years")).fiscal_years;
      S.books = await fetch("/books", { method: "POST", credentials: "same-origin", headers: { "X-Book": "1" } })
        .then((r) => (r.ok ? r.json() : null)).then((d) => (d ? d.books : []), () => []);
      S.fy = S.ctx.fiscal_year.key;
      frame();
      window.addEventListener("hashchange", show);
      await show();
    } catch (e) {
      fill(root, h("div", { class: "message" }, h("h1", null, L.error), h("p", null, e.message)));
    }
  }
  start();
})();
