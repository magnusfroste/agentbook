"""The person's page: a shell that loads static/app.js and static/app.css, and short message pages.
Swedish or English: the book's own choice, else PAGE_LANG, else the browser's."""
import hashlib
import html
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def _read(name):
    with open(os.path.join(HERE, "static", name), "rb") as f:
        return f.read()


JS, CSS = _read("app.js"), _read("app.css")
# The tab's and the home screen's picture: icon.svg is the drawing, the PNGs are it rendered square
# (phones round the corners themselves) for browsers and phones that take no SVG.
ICONS = {"icon.svg": (_read("icon.svg"), "image/svg+xml"),
         **{f"icon-{n}.png": (_read(f"icon-{n}.png"), "image/png") for n in (32, 180, 192, 512)}}
VERSION = hashlib.sha256(JS + CSS + b"".join(body for body, _ in ICONS.values())).hexdigest()[:10]

TEXT = {
    "sv": {"home": "Här förs bokföring av agenter. Den som äger böckerna öppnar dem med sin personliga länk.",
           "not_yet": "Inte klart än", "expired": "Länken fungerar inte", "expired_text": "Länken är fel eller gammal. Be om en ny.",
           "link_expired": "Nedladdningslänken har gått ut (den gäller en timme). Be agenten om en ny.",
           "pitch": "Bokföring som din agent sköter över MCP, med en sida för den som äger böckerna.",
           "points": ["Agenten bokför verifikationer med underlag, gör momsdeklarationen, stänger månader och skriver fakturor som PDF.",
                      "Du ser samma böcker på en sida: det som behöver uppmärksamhet, utkasten, fakturorna och rapporterna.",
                      "Öppen källkod, en SQLite-fil per företag på din egen server, och appen anropar ingen AI-modell."],
           "source": "Källkoden på GitHub", "part_of": "Del av AgentHotel", "door": "Har du en länk?",
           "door_text": "Öppna den personliga länk du har fått, eller klistra in den här.",
           "open_label": "Länk, länkkod eller OPERATOR_TOKEN", "open": "Öppna",
           "open_hint": "OPERATOR_TOKEN står under Credentials för den här gästen i AgentHotel. Den öppnar alla böcker här; ge bara länken till den som äger en bok.",
           "wrong": "Det gick inte att öppna", "wrong_text": "Koden är fel. Kontrollera att hela koden kom med.",
           "books": "Böcker", "books_text": "Öppna en bok, eller kopiera dess länk till den som äger den."},
    "en": {"home": "Books kept by agents. The owner of the books opens them with their personal link.",
           "not_yet": "Not ready yet", "expired": "The link does not work", "expired_text": "The link is wrong or old. Ask for a new one.",
           "link_expired": "The download link has run out (it lasts an hour). Ask the agent for a new one.",
           "pitch": "Bookkeeping your agent keeps over MCP, with a page for the person whose books they are.",
           "points": ["The agent books verifications with their documents, prepares the VAT return, closes months and writes invoices as PDF.",
                      "You see the same books on a page: what needs attention, the drafts, the invoices and the reports.",
                      "Open source, one SQLite file per company on your own server, and the app calls no AI model."],
           "source": "Source on GitHub", "part_of": "Part of AgentHotel", "door": "Have a link?",
           "door_text": "Open the personal link you were given, or paste it here.",
           "open_label": "Link, link code or OPERATOR_TOKEN", "open": "Open",
           "open_hint": "OPERATOR_TOKEN is under Credentials for this guest in AgentHotel. It opens every book here; give the owner of a book only its link.",
           "wrong": "That did not open anything", "wrong_text": "The code is wrong. Check that the whole code came along.",
           "books": "Books", "books_text": "Open a book, or copy its link to the person who owns it."},
}


def language(accept, forced=""):
    if forced in TEXT:
        return forced
    for part in (accept or "").lower().split(","):
        code = part.split(";")[0].strip()[:2]
        if code in TEXT:
            return code
    return "en"


def _shell(lang, title, body):
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex"><meta name="color-scheme" content="light dark">'
            f'<link rel="icon" href="/static/icon.svg?v={VERSION}" type="image/svg+xml">'
            f'<link rel="icon" href="/static/icon-32.png?v={VERSION}" sizes="32x32" type="image/png">'
            f'<link rel="apple-touch-icon" href="/static/icon-180.png?v={VERSION}">'
            f'<title>{html.escape(title)}</title><link rel="stylesheet" href="/static/app.css?v={VERSION}"></head>'
            f'<body>{body}</body></html>').encode()


def message_page(lang, title, text):
    return _shell(lang, title, f'<main class="message"><div class="mark">AB</div><h1>{html.escape(title)}</h1>'
                               f'<p>{html.escape(text)}</p></main>')


REPO = "https://github.com/magnusfroste/agentbook"


def home_page(lang, wrong=False):
    """The front door: a link, a link code or the operator's token. A plain form, no script."""
    t = TEXT[lang]
    points = "".join(f"<li>{html.escape(p)}</li>" for p in t["points"])
    landing = (f'<div class="mark">AB</div><h1>AgentBook</h1><p class="pitch">{html.escape(t["pitch"])}</p>'
               f'<ul class="points">{points}</ul>'
               f'<p class="links"><a href="{REPO}" rel="noopener">{html.escape(t["source"])} →</a>'
               f' · <a href="https://www.agenthotel.org" rel="noopener">{html.escape(t["part_of"])}</a></p>')
    door = (f'<h2>{html.escape(t["wrong"])}</h2><p class="bad">{html.escape(t["wrong_text"])}</p>' if wrong
            else f'<h2>{html.escape(t["door"])}</h2><p>{html.escape(t["door_text"])}</p>')
    return _shell(lang, "AgentBook", f'<main class="message landing">{landing}<section class="doorway">{door}'
                  '<form class="open" method="post" action="/open">'
                  f'<label>{html.escape(t["open_label"])}<input type="password" name="code" autocomplete="off" required autofocus></label>'
                  f'<button class="btn primary" type="submit">{html.escape(t["open"])}</button></form>'
                  f'<p class="small">{html.escape(t["open_hint"])}</p></section></main>')


def books_page(lang, books):
    """For the operator: every book with its owner's link."""
    t = TEXT[lang]
    rows = "".join(f'<li><a class="btn primary" href="{html.escape(b["link"])}">{html.escape(b["company"] or b["book"])}</a>'
                   f'<code>{html.escape(b["link"])}</code></li>' for b in books)
    return _shell(lang, t["books"], f'<main class="message"><div class="mark">AB</div><h1>{html.escape(t["books"])}</h1>'
                  f'<p>{html.escape(t["books_text"])}</p><ul class="books">{rows}</ul></main>')


def book_page(lang, company):
    return _shell(lang, company, f'<div id="app" data-company="{html.escape(company)}"><p class="loading">…</p></div>'
                                 f'<script src="/static/app.js?v={VERSION}"></script>')
