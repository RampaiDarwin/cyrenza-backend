"""Lease schedules remain temporal, exact-source evidence rather than scalars."""

from datetime import date

from cyrenza.cre.document_structure import CanonicalDocument
from cyrenza.cre.lease_economics import extract_lease_economics


def _canonical(*paragraphs: str) -> CanonicalDocument:
    return CanonicalDocument(
        status="complete",
        source_hash="authentic-sec-source",
        nodes=tuple(
            {
                "id": f"paragraph:{index}",
                "kind": "paragraph",
                "text": text,
                "locator": {"paragraph": index},
                "source_hash": f"node-{index}",
            }
            for index, text in enumerate(paragraphs, start=1)
        ),
        metrics={"node_count": len(paragraphs)},
    )


def test_authentic_sec_summary_becomes_one_ordered_monthly_rent_schedule() -> None:
    canonical = _canonical(
        "Tenant: Nuance Communications, Inc.,",
        "Term: July 1, 2004 (“Commencement Date”) through August 14, 2009 (“Expiration Date”)",
        "Base Rent (¶3): Twenty-Eight Thousand Seven Hundred Twenty-Three and 00/100 Dollars ($28,723.00) per month",
        "Adjustments to Base Rent: Period Monthly Rent/NNN",
        "July 1, 2005 – June 30, 2006 $29,585.00",
        "July 1, 2006 – June 30, 2007 $30,475.00",
        "July 1, 2007 – June 30, 2008 $31,387.00",
        "July 1, 2008 – August 14, 2009 $32,328.00",
    )

    observations = extract_lease_economics(canonical)
    rent = [item for item in observations if item.canonical_key == "lease.base_rent"]

    assert len(observations) == 7
    assert [(item.effective_date, item.period["end_date"], item.value) for item in rent] == [
        (date(2004, 7, 1), "2005-06-30", 28723.0),
        (date(2005, 7, 1), "2006-06-30", 29585.0),
        (date(2006, 7, 1), "2007-06-30", 30475.0),
        (date(2007, 7, 1), "2008-06-30", 31387.0),
        (date(2008, 7, 1), "2009-08-14", 32328.0),
    ]
    assert [source.node_id for source in rent[0].additional_sources] == [
        "paragraph:2",
        "paragraph:5",
    ]
    assert all(item.currency == "USD" for item in rent)
    assert all(not item.validation_findings for item in observations)


def test_schedule_gap_blocks_all_schedule_amounts() -> None:
    canonical = _canonical(
        "Term: July 1, 2004 (Commencement Date) through August 14, 2009 (Expiration Date)",
        "Base Rent: Twenty-Eight Thousand Dollars ($28,000.00) per month",
        "Adjustments to Base Rent: Period Monthly Rent/NNN",
        "July 1, 2005 – June 30, 2006 $29,000.00",
        "July 2, 2006 – June 30, 2007 $30,000.00",
    )

    observations = extract_lease_economics(canonical)
    rent = [item for item in observations if item.canonical_key == "lease.base_rent"]

    assert len(rent) == 1
    assert rent[0].value is None
    assert rent[0].validation_findings[0]["code"] == "lease_schedule_period_gap_or_overlap"


def test_ordinary_lease_prose_never_becomes_a_schedule() -> None:
    canonical = _canonical(
        "Tenant shall pay Base Rent on the first day of each month.",
        "The Term may be extended if Tenant exercises its option.",
        "From July 1, 2008 through August 14, 2009 the parties may negotiate rent.",
    )

    assert extract_lease_economics(canonical) == ()
