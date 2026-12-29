"""Everyday words to accounts: 'USB-hubb' is 5410, 'domän' is 6540, though neither word is in the chart's names.

data/account_words.json has, per account, the words people use (words), the ones that could also mean it (also) and
what decides when it is not obvious (note). was is the account BAS 2024 had for it: a book that uses that one keeps it. Swedish compounds end with what the thing is, so 'kontorsstol' is a stol."""
import json
import os
import re

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "account_words.json"), encoding="utf-8") as _f:
    LIST = {r["account"]: r for r in json.load(_f)}
ENDINGS = ("", "s", "n", "t", "r", "a", "en", "et", "ar", "er", "or", "na", "arna", "erna", "orna")
STOP = set("och eller till för från på av i en ett den det de med utan hos vid åt om som är jag vi köp köpt köpte inköp ny nya nytt min vår våra "
           "företag företaget företagets firma firman kr st the a an of for to and or from with my our new bought company".split())
STOP |= set("betala betalat betalade betalt handla handlat handlade fick hämtade beställde beställt fyllde behöver igen nu alla upp mig oss honom "
            "henne dem in ut paid ordered".split())
ABOUT = {"till": 0.5, "för": 0.5, "på": 0.5, "hos": 0.5, "i": 0.5, "for": 0.5, "to": 0.5, "at": 0.5, "in": 0.5, "av": 0.7, "of": 0.7, "med": 0.7, "with": 0.7}
ALSO, NAME = 0.6, 0.8


def _join(w):
    return w.replace("-", "")


def tokens(text):
    """Each word as the forms it can be known by, and its weight: 'usb-hubb' is usbhubb, hubb and usb, the last part
    first. What comes after 'till' or 'på' says where the thing went, not what it was: it weighs half."""
    out, weight = [], 1.0
    for w in re.findall(r"[^\W_]+(?:-[^\W_]+)*", str(text or "").lower()):
        if out and w in ABOUT:
            weight = ABOUT[w]
        if w in STOP or w in ABOUT or (len(w) < 2 and not w.isdigit()):
            continue
        out.append(([_join(w)] + ([p for p in reversed(w.split("-")) if len(p) > 1] if "-" in w else []), weight))
    return out


def same(a, b):
    """The same word, in another form at most."""
    if a == b:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 3 and long_.startswith(short) and long_[len(short):] in ENDINGS


def like(q, t):
    """How well a word someone wrote fits a word on the list, 0 to 1."""
    if q == t:
        return 1.0
    if same(q, t):
        return 0.95
    if len(t) >= 4 and len(q) > len(t) + 1:
        if any(q.endswith(t + e) for e in ENDINGS):
            return min(0.8, 0.6 + 0.02 * len(t))
        if q.startswith(t):
            return min(0.55, 0.4 + 0.02 * len(t))
    return 0.0


def _best(forms, words):
    top, which = 0.0, None
    for i, q in enumerate(forms):
        for w in words:
            s = like(q, _join(w)) * (1 if i == 0 else 0.9)
            if s > top:
                top, which = s, w
    return top, which


SPLIT = {c: [([w for w in r[k] if " " not in w], [(w, [_join(x) for x in w.split()]) for w in r[k] if " " in w], weight)
             for k, weight in (("words", 1.0), ("also", ALSO))] for c, r in LIST.items()}


def accounts_for(text, kept=()):
    """{account: (score, [the words that matched])} for what a person wrote. kept: the book's accounts from BAS 2024."""
    toks, out = tokens(text), {}
    flat = [f for forms, _ in toks for f in forms]
    for code, parts in SPLIT.items():
        per, found, phrases = [0.0] * len(toks), [], 0.0
        for single, multi, weight in parts:
            for i, (forms, much) in enumerate(toks):
                s, w = _best(forms, single)
                s *= much
                if s * weight > per[i]:
                    per[i] = s * weight
                    found.append(w)
            for phrase, ws in multi:
                if all(any(same(x, f) for f in flat) for x in ws):
                    phrases = max(phrases, weight * (1 + 0.35 * (len(ws) - 1)))
                    found.insert(0, phrase)
        score = max(phrases, sum(per))
        if score:
            out[place(code, kept)] = (score, list(dict.fromkeys(found)))
    return out


def name_score(text, name):
    """How well an account's own name fits: the whole phrase, or its words."""
    q, n = str(text).lower().strip(), name.lower()
    ws = [_join(w) for w in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", n) if w != "gruppkonto"]
    s = 0.0
    for forms, much in tokens(text):
        s += much * max((1.0 if same(f, w) else 0.7 if len(f) > 3 and w.startswith(f) else 0) for f in forms for w in ws) if ws else 0
    return NAME * max(s, 0.6 if len(q) > 3 and q in n else 0)


def place(code, kept):
    """Where the thing is in a book with accounts kept from BAS 2024: on the old account when the book uses it, or
    when the new number is one the book uses for something else."""
    was = LIST[code].get("was")
    return was if was and (was in kept or code in kept) else code


def notes(kept=()):
    """{account: note}, with the accounts the book has."""
    moved = {c: place(c, kept) for c in LIST}
    moved = {c: old for c, old in moved.items() if c != old}
    swap = (lambda t: re.sub(r"\b\d{4}\b", lambda m: moved.get(m[0], m[0]), t)) if moved else (lambda t: t)
    return {moved.get(c, c): swap(r["note"]) for c, r in LIST.items() if r.get("note")}
