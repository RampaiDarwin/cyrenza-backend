"""Email delivery primitives — Capability 5 follow-up.

Cyrenza's daily-brief composer produces a rendered email body; this
module turns that body into an actual send. Two providers ship:

  * :class:`StubEmailProvider` — default. Logs a structured
    ``email_sent_stub`` event with the subject + body size.
    Used in dev / test and as the fallback when SMTP config is
    incomplete.
  * :class:`SmtpEmailProvider` — stdlib ``smtplib`` via
    ``asyncio.to_thread``. Works against any SMTP-speaking provider
    — Amazon SES (smtp.*.amazonaws.com), Postmark, Mailgun, or an
    internal mail relay. No extra package needed.

Selection happens via :func:`get_email_provider` which reads
``settings.email_provider`` ("stub" | "smtp"). Configuration for
the SMTP path lives on ``cyrenza.config.Settings`` as
``email_smtp_*`` fields.
"""

from __future__ import annotations

from cyrenza.email.providers import (
    EmailProvider,
    SmtpEmailProvider,
    StubEmailProvider,
    get_email_provider,
    send_email,
)

__all__ = [
    "EmailProvider",
    "SmtpEmailProvider",
    "StubEmailProvider",
    "get_email_provider",
    "send_email",
]
