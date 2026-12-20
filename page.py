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
           "link_expired": "Nedladdningslänken har gått ut (den gäller en timme). Be agenten om en ny."},
    "en": {"home": "Books kept by agents. The owner of the books opens them with their personal link.",
           "expired": "The link does not work", "expired_text": "The link is wrong or old. Ask for a new one.",
           "link_expired": "The download link has run out (it lasts an hour). Ask the agent for a new one."},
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


def book_page(lang, company):
    return _shell(lang, company, f'<div id="app" data-company="{html.escape(company)}"><p class="loading">…</p></div>'
                                 f'<script src="/static/app.js?v={VERSION}"></script>')
