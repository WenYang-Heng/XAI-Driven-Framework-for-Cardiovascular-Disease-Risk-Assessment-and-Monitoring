"""Reminder email delivery over SMTP (e.g. a project Gmail account with an app password).

Settings are read on every send, so a changed .env takes effect after a restart without import-order surprises.
"""

import asyncio
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr


DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 465  # implicit TLS; 587 uses STARTTLS


@dataclass
class EmailResult:
    provider: str
    message_id: str | None = None


class EmailNotConfiguredError(RuntimeError):
    pass


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or "").strip() or default


def email_configured() -> bool:
    return bool(_env("SMTP_USER") and _env("SMTP_PASSWORD"))


def smtp_from_address() -> str:
    """Gmail only sends as the signed-in account (or a verified alias), so the default sender is SMTP_USER."""
    return _env("REMINDER_EMAIL_FROM") or formataddr(("CardioXAI", _env("SMTP_USER")))


def build_message(from_address: str, to_email: str, subject: str, text_body: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = from_address
    message["To"] = to_email
    message["Subject"] = subject
    domain = parseaddr(from_address)[1].rpartition("@")[2] or None
    message["Message-ID"] = make_msgid(domain=domain)
    message.set_content(text_body)
    return message


def _send_smtp(message: EmailMessage) -> None:
    host = _env("SMTP_HOST", DEFAULT_SMTP_HOST)
    port = int(_env("SMTP_PORT", str(DEFAULT_SMTP_PORT)))
    user, password = _env("SMTP_USER"), _env("SMTP_PASSWORD").replace(" ", "")  # Gmail shows app passwords in groups of 4
    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=context, timeout=30) as server:
            server.login(user, password)
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.starttls(context=context)
            server.login(user, password)
            server.send_message(message)


async def send_reminder_email(
    to_email: str,
    subject: str,
    text_body: str,
) -> EmailResult:
    if not email_configured():
        raise EmailNotConfiguredError("Email is not configured: set SMTP_USER and SMTP_PASSWORD.")
    message = build_message(smtp_from_address(), to_email, subject, text_body)
    await asyncio.to_thread(_send_smtp, message)
    return EmailResult(provider="smtp", message_id=message["Message-ID"])
