"""Project Triton — Aurora Holdings' acquisition of Polaris Materials.

12 documents in this matter, each in its own module so the content stays
auditable. ``generate_all(output_dir)`` produces every file.
"""

from __future__ import annotations

from pathlib import Path

from . import (
    engagement_letter,
    nda,
    loi,
    acquisition_agreement,
    disclosure_schedules,
    working_capital,
    target_financials,
    management_presentation,
    escrow_agreement,
    voting_agreement,
    diligence_memo,
    closing_checklist,
)


# Order matters only for generation telemetry; nothing depends on it
DOCUMENTS = [
    ("01_Engagement_Letter_Sterling_Crest.docx", engagement_letter.generate),
    ("02_Mutual_NDA.docx", nda.generate),
    ("03_Letter_of_Intent.docx", loi.generate),
    ("04_Draft_Acquisition_Agreement.docx", acquisition_agreement.generate),
    ("05_Disclosure_Schedules.docx", disclosure_schedules.generate),
    ("06_Working_Capital_Methodology.xlsx", working_capital.generate),
    ("07_Polaris_FY2025_Financials.xlsx", target_financials.generate),
    ("08_Management_Presentation_Notes.docx", management_presentation.generate),
    ("09_Indemnification_Escrow_Agreement.docx", escrow_agreement.generate),
    ("10_Stockholder_Voting_Support_Agreement.docx", voting_agreement.generate),
    ("11_Buyer_Diligence_Memo.docx", diligence_memo.generate),
    ("12_Closing_Checklist.xlsx", closing_checklist.generate),
]


def generate_all(output_dir: Path) -> list[Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for filename, gen_fn in DOCUMENTS:
        path = output_dir / filename
        gen_fn(path)
        paths.append(path)
    return paths
