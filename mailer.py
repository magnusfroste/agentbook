"""Email through the company's own SMTP server, with the standard library only.

  SMTP_URL          smtp://user:password@host:587 (STARTTLS) or smtps://user:password@host:465 (TLS).
                    Characters like @ or : in the password are %-encoded (%40, %3A).
  SMTP_FROM         the sender address; default the user name when it is an address. The SMTP account must be
                    allowed to send as it (in Google Workspace and Microsoft 365: the mailbox itself or an alias).
  SMTP_URL_<BOOK>,  the same for one book, when the books are different companies with their own mailboxes
  SMTP_FROM_<BOOK>  (book 'alfa-ab' -> SMTP_URL_ALFA_AB).

The invoice goes out From "<company> <SMTP_FROM>", with Reply-To and a blind copy to the company's
invoice_email, so the company keeps every invoice it sent in its own mailbox.
"""
import os
import smtplib
import ssl
import urllib.parse
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from ledger import Refused

TIMEOUT = 30


def _env(name, slug):
    return os.environ.get(f"{name}_{slug.upper().replace('-', '_')}") or os.environ.get(name) or ""


def config(slug):
    """(scheme, host, port, user, password, sender) or None when mail is not set up for this book."""
    url = _env("SMTP_URL", slug).strip()
    if not url:
        return None
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("smtp", "smtps") or not u.hostname:
        return None
    user = urllib.parse.unquote(u.username or "")
    password = urllib.parse.unquote(u.password or "")
    sender = _env("SMTP_FROM", slug).strip() or (user if "@" in user else "")
    if not sender:
        return None
    return u.scheme, u.hostname, u.port or (465 if u.scheme == "smtps" else 587), user, password, sender


def status(slug):
    """What an agent and the page may know: whether mail works, the host and the sender. Never the password."""
    c = config(slug)
    if not c:
        return {"configured": False}
    return {"configured": True, "host": c[1], "from": c[5]}


def send(slug, from_name, reply_to, to, cc, bcc, subject, text, attachment=None):
    c = config(slug)
    if not c:
        raise Refused("NO_MAIL", "Email is not set up for this book (SMTP_URL and SMTP_FROM in the service's environment). "
                      "Until it is: give the person the PDF link, and record that the invoice was sent with "
                      "manage_invoice action=mark_sent.")
    scheme, host, port, user, password, sender = c
    msg = EmailMessage()
    msg["From"] = formataddr((from_name or "", sender))
    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    if reply_to:
        msg["Reply-To"] = reply_to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2] or None)
    msg.set_content(text)
    if attachment:
        name, data = attachment
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    context = ssl.create_default_context()
    try:
        if scheme == "smtps":
            server = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=TIMEOUT)
            server.starttls(context=context)
        with server:
            if user:
                server.login(user, password)
            server.send_message(msg, from_addr=sender, to_addrs=[*to, *cc, *bcc])
    except smtplib.SMTPAuthenticationError:
        raise Refused("MAIL_FAILED", "The mail server refused the login: check SMTP_URL's user and password "
                      "(Google and Microsoft want an app password).") from None
    except (smtplib.SMTPException, OSError) as e:
        raise Refused("MAIL_FAILED", f"The email was not sent: {type(e).__name__}: {str(e)[:200]}. Nothing was recorded "
                      "as sent; try again, or send the PDF another way and mark it sent.") from None
    return msg["Message-ID"]
