"""Email provider implementations.

``EmailProvider`` is a minimal Protocol — any object with ``async
send_email(to, subject, body_text)`` qualifies. Tests swap in their
own fake instead of monkey-patching module globals.

Design notes:
  * All sends are fire-and-forget from the caller's perspective
    beyond the return value (sent / failed); there's no delivery
    receipt contract. The brief-delivery layer treats any exception
    as a channel-level failure and records it.
  * SMTP runs inside :func:`asyncio.to_thread` because ``smtplib``
    is synchronous. For Cyrenza's volume (one brief per user per
    day), thread-pool overhead is negligible; for any higher
    cadence path, swap in ``aiosmtplib`` as a drop-in replacement.
"""

from __future__ import annotations

import asyncio
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

import structlog

logger = structlog.get_logger(__name__)


class EmailProvider(Protocol):
    async def send_email(
        self,
        *,
        to: str,
        subject: str,
        body_text: str,
    ) -> dict: ...


@dataclass
class SendResult:
    """Provider-agnostic send outcome."""

    provider: str
    status: str  # "sent" | "failed:<reason>"
    detail: dict


class StubEmailProvider:
    """No-op provider. Logs instead of sending.

    Safe in dev / test / first-time production. Default when
    ``settings.email_provider`` is anything other than ``"smtp"``
    or when required SMTP settings are missing.
    """

    async def send_email(
        self,
        *,
        to: str,
        subject: str,
        body_text: str,
    ) -> dict:
        logger.info(
            "email_sent_stub",
            to=to[:120],
            subject_preview=subject[:80],
            body_chars=len(body_text),
        )
        return {
            "provider": "stub",
            "status": "sent",
            "detail": {"bytes": len(body_text)},
        }


class SmtpEmailProvider:
    """SMTP send via stdlib ``smtplib`` run in a worker thread.

    Configuration lives on :class:`cyrenza.config.Settings`:

      * ``email_smtp_host`` (e.g. ``"email-smtp.us-east-1.amazonaws.com"``)
      * ``email_smtp_port`` (typical: 587 for STARTTLS, 465 for SMTPS)
      * ``email_smtp_user`` / ``email_smtp_password`` — credentials
      * ``email_smtp_starttls`` — bool, default True. Set False for
        465 (implicit TLS) or plaintext dev servers.
      * ``email_from_address`` — envelope + header From.

    Any transport failure is wrapped in ``{"status": "failed:..."}``
    so the brief-delivery layer records the exact reason without
    surfacing stack traces into agent turns.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        user: str | None,
        password: str | None,
        from_address: str,
        starttls: bool = True,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.from_address = from_address
        self.starttls = starttls
        self.timeout_seconds = timeout_seconds

    def _send_sync(
        self,
        *,
        to: str,
        subject: str,
        body_text: str,
    ) -> dict:
        """Runs on a thread via asyncio.to_thread."""
        msg = EmailMessage()
        msg["From"] = self.from_address
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body_text)

        if self.port == 465:
            # Implicit TLS port — use SMTP_SSL.
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(
                self.host,
                self.port,
                timeout=self.timeout_seconds,
                context=context,
            ) as smtp:
                if self.user and self.password:
                    smtp.login(self.user, self.password)
                smtp.send_message(msg)
            return {"bytes": len(body_text), "port": self.port}

        with smtplib.SMTP(
            self.host,
            self.port,
            timeout=self.timeout_seconds,
        ) as smtp:
            smtp.ehlo()
            if self.starttls:
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            if self.user and self.password:
                smtp.login(self.user, self.password)
            smtp.send_message(msg)
        return {"bytes": len(body_text), "port": self.port}

    async def send_email(
        self,
        *,
        to: str,
        subject: str,
        body_text: str,
    ) -> dict:
        try:
            detail = await asyncio.to_thread(
                self._send_sync,
                to=to,
                subject=subject,
                body_text=body_text,
            )
        # rationale: SMTP send best-effort; brief-delivery layer records the failure reason
        except smtplib.SMTPAuthenticationError as e:
            return {
                "provider": "smtp",
                "status": "failed:smtp_auth",
                "detail": {"error": str(e)[:200]},
            }
        except (smtplib.SMTPException, OSError, TimeoutError) as e:
            return {
                "provider": "smtp",
                "status": f"failed:smtp_{type(e).__name__.lower()}",
                "detail": {"error": str(e)[:200]},
            }
        return {
            "provider": "smtp",
            "status": "sent",
            "detail": detail,
        }


def get_email_provider() -> EmailProvider:
    """Build the provider from current settings.

    Falls back to the stub when ``email_provider`` is unset, set to
    anything other than ``"smtp"``, OR when required SMTP settings
    are missing. Ops can deploy without email without touching any
    other config — the brief-delivery path stays green.
    """
    from cyrenza.config import get_settings

    settings = get_settings()
    provider_name = str(getattr(settings, "email_provider", "stub") or "stub").lower()

    if provider_name == "smtp":
        host = getattr(settings, "email_smtp_host", "") or ""
        port = int(getattr(settings, "email_smtp_port", 587) or 587)
        from_address = getattr(settings, "email_from_address", "") or ""
        if not host or not from_address:
            logger.warning(
                "email_smtp_provider_misconfigured_falling_back_to_stub",
                has_host=bool(host),
                has_from=bool(from_address),
            )
            return StubEmailProvider()
        return SmtpEmailProvider(
            host=host,
            port=port,
            user=getattr(settings, "email_smtp_user", None) or None,
            password=getattr(settings, "email_smtp_password", None) or None,
            from_address=from_address,
            starttls=bool(
                getattr(settings, "email_smtp_starttls", True),
            ),
        )
    return StubEmailProvider()


async def send_email(
    *,
    to: str,
    subject: str,
    body_text: str,
) -> dict:
    """Convenience wrapper — fetches the configured provider and
    sends once. Used by :mod:`cyrenza.scheduler.brief_delivery` + any
    future caller (password-reset, invite emails) that wants one-line
    send + structured result."""
    provider = get_email_provider()
    return await provider.send_email(
        to=to,
        subject=subject,
        body_text=body_text,
    )
