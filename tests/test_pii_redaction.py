"""PII redaction end-to-end suite (Tranche 7).

Tests run the production ``redact_pii`` regex chain against a curated
set of fixtures that migration 025 seeds into
``pii_redaction_test_fixtures``. The fixture set covers:

* SSN variants (dash, dot, no-separator)
* Credit cards (Visa / Mastercard / Amex with valid Luhn-ish)
* Phones (US + nosep + dashes)
* Emails (standard + subdomain)
* API keys (OpenAI / Google)
* IPs (private + public)
* Passports — covered as a negative for now (no passport regex yet)
* Non-PII negatives (currency, invoices, dates must NOT be redacted)
* Multi-PII strings (must redact both in one pass)

Every fixture has an ``expected_redacted`` field. The test asserts
``redact_pii(raw) == expected_redacted`` exactly.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from cyrenza.models import PiiRedactionTestFixtureRow
from cyrenza.pipeline.context import PIIType, RedactionPolicy, redact_pii


def _full_policy() -> RedactionPolicy:
    """Opt in to every PII type — the fixtures are categorised, so we
    should redact all categories across the fleet."""
    return RedactionPolicy(
        enabled=True,
        redact_types={
            PIIType.EMAIL, PIIType.PHONE, PIIType.SSN,
            PIIType.CREDIT_CARD, PIIType.IP_ADDRESS, PIIType.API_KEY,
        },
    )


@pytest.fixture
async def seeded_fixtures(db_session):
    """Load the migration-seeded PII fixtures from the DB. Falls back
    to an in-memory seed when the table is empty (unit-test sqlite
    without the migration applied)."""
    result = await db_session.execute(select(PiiRedactionTestFixtureRow))
    rows = result.scalars().all()
    if rows:
        return list(rows)
    # Test-run against a fresh sqlite DB — seed inline so the suite
    # still exercises the fixtures even without the full migration.
    inline = _inline_fixtures()
    for f in inline:
        db_session.add(PiiRedactionTestFixtureRow(**f))
    await db_session.commit()
    result = await db_session.execute(select(PiiRedactionTestFixtureRow))
    return list(result.scalars().all())


def _inline_fixtures():
    """Mirror of the migration 025 fixture list — used when running
    against an unmigrated test DB."""
    return [
        # SSN
        {"id": "pii-ssn-dash", "pii_kind": "ssn",
         "raw": "My SSN is 123-45-6789.",
         "expected_redacted": "My SSN is [SSN_REDACTED]."},
        {"id": "pii-ssn-nodash", "pii_kind": "ssn",
         "raw": "SSN 123456789 on file.",
         "expected_redacted": "SSN [SSN_REDACTED] on file."},
        {"id": "pii-ssn-dot", "pii_kind": "ssn",
         "raw": "Social 123.45.6789 please.",
         "expected_redacted": "Social [SSN_REDACTED] please."},
        # Credit cards
        {"id": "pii-cc-visa", "pii_kind": "credit_card",
         "raw": "Card: 4532015112830366",
         "expected_redacted": "Card: [CARD_REDACTED]"},
        {"id": "pii-cc-mc", "pii_kind": "credit_card",
         "raw": "MC 5425233430109903",
         "expected_redacted": "MC [CARD_REDACTED]"},
        {"id": "pii-cc-amex", "pii_kind": "credit_card",
         "raw": "AMEX 374245455400126",
         "expected_redacted": "AMEX [CARD_REDACTED]"},
        # Phones
        {"id": "pii-phone-us", "pii_kind": "phone",
         "raw": "Call me at (415) 555-0123.",
         "expected_redacted": "Call me at [PHONE_REDACTED]."},
        {"id": "pii-phone-nosep", "pii_kind": "phone",
         "raw": "Direct 4155550123 line.",
         "expected_redacted": "Direct [PHONE_REDACTED] line."},
        {"id": "pii-phone-dashes", "pii_kind": "phone",
         "raw": "Call 415-555-0123 now.",
         "expected_redacted": "Call [PHONE_REDACTED] now."},
        # Emails
        {"id": "pii-email-standard", "pii_kind": "email",
         "raw": "Reach me at alice@example.com thanks.",
         "expected_redacted": "Reach me at [EMAIL_REDACTED] thanks."},
        {"id": "pii-email-subdomain", "pii_kind": "email",
         "raw": "Try bob@mail.company.com",
         "expected_redacted": "Try [EMAIL_REDACTED]"},
        # IPs
        {"id": "pii-ip-v4", "pii_kind": "ip",
         "raw": "Server at 192.168.1.42 is responding.",
         "expected_redacted": "Server at [IP_REDACTED] is responding."},
        {"id": "pii-ip-public", "pii_kind": "ip",
         "raw": "External IP 8.8.8.8 resolves.",
         "expected_redacted": "External IP [IP_REDACTED] resolves."},
        # Non-PII negatives
        {"id": "neg-currency", "pii_kind": "non_pii",
         "raw": "Revenue was $123,456,789 last quarter.",
         "expected_redacted": "Revenue was $123,456,789 last quarter."},
        {"id": "neg-invoice", "pii_kind": "non_pii",
         "raw": "Invoice #INV-2026-0042 is overdue.",
         "expected_redacted": "Invoice #INV-2026-0042 is overdue."},
        {"id": "neg-date", "pii_kind": "non_pii",
         "raw": "Meeting scheduled for 2026-04-15 at 10:00.",
         "expected_redacted": "Meeting scheduled for 2026-04-15 at 10:00."},
        # Multi-PII
        {"id": "pii-multi-email-phone", "pii_kind": "multi",
         "raw": "Alice (alice@example.com, 415-555-0123) is the contact.",
         "expected_redacted":
             "Alice ([EMAIL_REDACTED], [PHONE_REDACTED]) is the contact."},
        {"id": "pii-multi-ssn-ip", "pii_kind": "multi",
         "raw": "User 123-45-6789 from 10.0.0.42",
         "expected_redacted": "User [SSN_REDACTED] from [IP_REDACTED]"},
    ]


# ---------------------------------------------------------------
# Fleet-wide suite — every fixture must round-trip.
# ---------------------------------------------------------------


async def test_fixture_set_is_populated(seeded_fixtures):
    assert len(seeded_fixtures) >= 15, (
        "Expected the migration 025 fixture set to be present. "
        f"Got {len(seeded_fixtures)} rows."
    )


async def test_every_fixture_round_trips(seeded_fixtures):
    policy = _full_policy()
    failures: list[str] = []
    for f in seeded_fixtures:
        redacted, _count, _ = redact_pii(f.raw, policy=policy)
        if redacted != f.expected_redacted:
            failures.append(
                f"[{f.id}] expected={f.expected_redacted!r} "
                f"got={redacted!r}"
            )
    assert not failures, "PII fixtures failed:\n" + "\n".join(failures)


# ---------------------------------------------------------------
# Individual shape-specific drilldowns (easier to triage)
# ---------------------------------------------------------------


async def test_ssn_dot_separator_now_redacted(seeded_fixtures):
    """Tranche 7 extended the SSN regex to include dots."""
    policy = _full_policy()
    redacted, count, _ = redact_pii("Social 123.45.6789 please.", policy)
    assert count == 1
    assert redacted == "Social [SSN_REDACTED] please."


async def test_non_pii_never_redacted(seeded_fixtures):
    policy = _full_policy()
    for f in [fx for fx in seeded_fixtures if fx.pii_kind == "non_pii"]:
        redacted, count, _ = redact_pii(f.raw, policy=policy)
        assert count == 0, f"[{f.id}] was redacted when it shouldn't be"
        assert redacted == f.raw


async def test_multi_pii_redacts_all(seeded_fixtures):
    policy = _full_policy()
    for f in [fx for fx in seeded_fixtures if fx.pii_kind == "multi"]:
        redacted, count, _ = redact_pii(f.raw, policy=policy)
        assert count >= 2, f"[{f.id}] should redact ≥2 PII, got {count}"
        assert redacted == f.expected_redacted


async def test_ssn_invalid_area_not_redacted():
    """Area 000/666/9xx are SSA-invalid SSN ranges and must NOT
    trigger the regex (they'd produce false positives otherwise)."""
    policy = _full_policy()
    for area in ("000", "666", "900", "999"):
        raw = f"Ticket {area}-45-6789 processed."
        redacted, count, _ = redact_pii(raw, policy=policy)
        assert count == 0, f"area {area} wrongly matched as SSN"
        assert redacted == raw
