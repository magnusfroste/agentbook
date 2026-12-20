"""The person's page: a shell that loads static/app.js and static/app.css, and short message pages.
Swedish or English, after the browser (or PAGE_LANG)."""
import hashlib
import html
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def _read(name):
    with open(os.path.join(HERE, "static", name), "rb") as f:
        return f.read()


JS, CSS = _read("app.js"), _read("app.css")
VERSION = hashlib.sha256(JS + CSS).hexdigest()[:10]

TEXT = {
    "sv": {"home": "Här förs bokföring av agenter. Den som äger böckerna öppnar dem med sin personliga länk.",
           "expired": "Länken fungerar inte", "expired_text": "Länken är fel eller gammal. Be om en ny.",
           "link_expired": "Nedladdningslänken har gått ut (den gäller en timme). Be agenten om en ny.",
           "open_label": "Länk, länkkod eller OPERATOR_TOKEN", "open": "Öppna",
           "open_hint": "OPERATOR_TOKEN står under Credentials för den här gästen i AgentHotel. Den öppnar alla böcker här; ge bara länken till den som äger en bok.",
           "wrong": "Det gick inte att öppna", "wrong_text": "Koden är fel. Kontrollera att hela koden kom med.",
           "books": "Böcker", "books_text": "Öppna en bok, eller kopiera dess länk till den som äger den."},
    "en": {"home": "Books kept by agents. The owner of the books opens them with their personal link.",
           "expired": "The link does not work", "expired_text": "The link is wrong or old. Ask for a new one.",
           "link_expired": "The download link has run out (it lasts an hour). Ask the agent for a new one.",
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
            f'<title>{html.escape(title)}</title><link rel="stylesheet" href="/static/app.css?v={VERSION}"></head>'
            f'<body>{body}</body></html>').encode()


def message_page(lang, title, text):
    return _shell(lang, title, f'<main class="message"><div class="mark">AB</div><h1>{html.escape(title)}</h1>'
                               f'<p>{html.escape(text)}</p></main>')


def home_page(lang, wrong=False):
    """The front door: a link, a link code or the operator's token. A plain form, no script."""
    t = TEXT[lang]
    head = (f'<h1>{html.escape(t["wrong"])}</h1><p class="bad">{html.escape(t["wrong_text"])}</p>' if wrong
            else f'<h1>AgentBook</h1><p>{html.escape(t["home"])}</p>')
    return _shell(lang, "AgentBook", f'<main class="message"><div class="mark">AB</div>{head}'
                  '<form class="open" method="post" action="/open">'
                  f'<label>{html.escape(t["open_label"])}<input type="password" name="code" autocomplete="off" required autofocus></label>'
                  f'<button class="btn primary" type="submit">{html.escape(t["open"])}</button></form>'
                  f'<p class="small">{html.escape(t["open_hint"])}</p></main>')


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
