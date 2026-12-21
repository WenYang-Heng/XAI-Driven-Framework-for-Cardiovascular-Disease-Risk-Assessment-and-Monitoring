"""Reminder email delivery over SMTP (no network: smtplib is replaced)."""

import asyncio

import pytest

from app.services import email_service


EMAIL_VARS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "REMINDER_EMAIL_FROM")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in EMAIL_VARS:
        monkeypatch.delenv(name, raising=False)


class FakeSMTP:
    instances: list["FakeSMTP"] = []

    def __init__(self, host, port, context=None, timeout=None):
        self.host, self.port, self.calls, self.sent = host, port, [], []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user, password))

    def send_message(self, message):
        self.sent.append(message)


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSMTP.instances = []
    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


def gmail(monkeypatch, **extra):
    monkeypatch.setenv("SMTP_USER", "reminders@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    for name, value in extra.items():
        monkeypatch.setenv(name, value)


def test_nothing_configured_raises_not_configured():
    assert not email_service.email_configured()
    with pytest.raises(email_service.EmailNotConfiguredError):
        asyncio.run(email_service.send_reminder_email("p@example.com", "s", "b"))


def test_smtp_needs_both_user_and_password(monkeypatch):
    monkeypatch.setenv("SMTP_USER", "reminders@example.com")
    assert not email_service.email_configured()
    monkeypatch.delenv("SMTP_USER")
    monkeypatch.setenv("SMTP_PASSWORD", "pw")
    assert not email_service.email_configured()


def test_gmail_defaults_use_implicit_tls_on_465(monkeypatch, fake_smtp):
    gmail(monkeypatch)
    result = asyncio.run(email_service.send_reminder_email("patient@example.com", "Reminder: Visit", "Hello"))

    server = fake_smtp.instances[0]
    assert (server.host, server.port) == ("smtp.gmail.com", 465)
    assert server.calls == [("login", "reminders@example.com", "abcdefghijklmnop")]  # spaces removed
    message = server.sent[0]
    assert message["To"] == "patient@example.com"
    assert message["Subject"] == "Reminder: Visit"
    assert message["From"] == "CardioXAI <reminders@example.com>"
    assert message.get_content().strip() == "Hello"
    assert result.provider == "smtp" and result.message_id == message["Message-ID"]
    assert result.message_id.endswith("@example.com>")


def test_port_587_uses_starttls(monkeypatch, fake_smtp):
    gmail(monkeypatch, SMTP_PORT="587")
    asyncio.run(email_service.send_reminder_email("patient@example.com", "s", "b"))
    assert fake_smtp.instances[0].port == 587
    assert fake_smtp.instances[0].calls[0] == "starttls"


def test_sender_defaults_to_the_account_and_can_be_overridden(monkeypatch):
    gmail(monkeypatch)
    assert email_service.smtp_from_address() == "CardioXAI <reminders@example.com>"
    monkeypatch.setenv("REMINDER_EMAIL_FROM", "CardioXAI Reminders <reminders@example.com>")
    assert email_service.smtp_from_address() == "CardioXAI Reminders <reminders@example.com>"


def test_smtp_failure_propagates(monkeypatch):
    gmail(monkeypatch)

    class Refused(FakeSMTP):
        def login(self, user, password):
            raise email_service.smtplib.SMTPAuthenticationError(535, b"bad credentials")

    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", Refused)
    with pytest.raises(email_service.smtplib.SMTPAuthenticationError):
        asyncio.run(email_service.send_reminder_email("patient@example.com", "s", "b"))
