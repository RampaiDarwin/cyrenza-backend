"""Generate the explicitly fictional PDF/XLSX packages for local release rehearsal.

Expected results stay in a separate file and are never Assistant input. These
packages exercise application intake; they are not permissioned customer evidence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def prepare(destination: Path, *, variant: str = "standard") -> dict:
    if variant in {"missing_fee", "conflicting_fee", "unreadable_pdf", "blank_pdf"}:
        return prepare_incomplete_proposals(destination, case=variant)
    import pymupdf
    from openpyxl import Workbook

    destination.mkdir(parents=True, exist_ok=True)
    if variant not in {"standard", "short_term"}:
        raise ValueError("Unsupported controlled package variant")
    months = 12 if variant == "short_term" else 24
    initial_repairs, corrected_repairs = (19000, 12000) if variant == "short_term" else (18000, 11000)
    files = []
    for stage in ("initial", "revised"):
        for lender in ("alpha", "beta"):
            path = destination / "lender" / stage / f"{lender}.pdf"
            if path.exists():
                raise ValueError(f"Refusing to overwrite existing source: {path}")
            path.parent.mkdir(parents=True, exist_ok=True)
            text = (Path("tests/fixtures/lender_assignment") / f"{lender}.txt").read_text()
            if months == 12:
                text = text.replace("Term: 24 months.", "Term: 12 months.").replace("end of month 24.", "end of month 12.")
            if stage == "revised" and lender == "alpha":
                text = text.replace("USD 20,000,", "USD 2,500,")
            with pymupdf.open() as pdf:
                page = pdf.new_page()
                assert page.insert_textbox(pymupdf.Rect(45, 45, 550, 790), text,
                    fontname="helv", fontsize=10) >= 0
                pdf.save(path)
            files.append(path)
    for stage, repairs in (("initial", initial_repairs), ("revised", corrected_repairs)):
        for kind, values in (("actuals", [repairs, 8000, 5500]), ("budget", [15000, 10000, 5000])):
            path = destination / "operating" / stage / f"{kind}.xlsx"
            if path.exists():
                raise ValueError(f"Refusing to overwrite existing source: {path}")
            path.parent.mkdir(parents=True, exist_ok=True)
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Operating results" if kind == "actuals" else "Operating budget"
            for row in (
                ["FICTIONAL RELEASE REHEARSAL — NOT CUSTOMER DATA"],
                ["Property", "Northbank Logistics Centre"],
                ["Period", "January 2026"], ["Currency", "USD"], ["Accounting basis", "Cash"],
                ["Record", "Actual operating expenses" if kind == "actuals" else "Approved expense budget"],
                ["Expense category", "Amount USD"],
                *[[label, value] for label, value in zip(("Repairs", "Insurance", "Utilities"), values, strict=True)],
                ["Total expenses", sum(values)],
                ["Scope", "Only the three expense categories shown. No revenue or NOI is supplied."],
                ["Explanation", "Operational causes of variances have not been supplied."],
            ):
                sheet.append(row)
            sheet.column_dimensions["A"].width = 32
            sheet.column_dimensions["B"].width = 80
            workbook.save(path)
            files.append(path)
    expected = {
        "source_kind": "generated", "independently_adjudicated": False,
        "variant": variant,
        "lender": {"term_months": months,
                   "initial": {"Alpha Bank": 80000 if months == 12 else 140000, "Beta Bank": 70000 if months == 12 else 135000},
                   "revised": {"Alpha Bank": 62500 if months == 12 else 122500, "Beta Bank": 70000 if months == 12 else 135000}},
        "operating": {"period": "January 2026", "currency": "USD", "basis": "Cash", "materiality_usd": 1000,
            "corrected_repairs": corrected_repairs,
            "initial": {"Repairs": initial_repairs - 15000, "Insurance": -2000, "Utilities": 500, "Total expenses": initial_repairs - 16500},
            "revised": {"Repairs": corrected_repairs - 15000, "Insurance": -2000, "Utilities": 500, "Total expenses": corrected_repairs - 16500}},
        "files": [{"path": str(path.resolve()), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                  for path in files],
    }
    (destination / "expected.json").write_text(json.dumps(expected, indent=2) + "\n")
    return expected


def prepare_incomplete_proposals(destination: Path, *, case: str) -> dict:
    """Keep negative-case truth separate from real uploaded PDF evidence."""
    from xml.sax.saxutils import escape

    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    if case not in {"missing_fee", "conflicting_fee", "unreadable_pdf", "blank_pdf"}:
        raise ValueError("Unsupported incomplete proposal case")
    fee = "Origination fee: USD 5,000, paid separately by the borrower at closing, not financed."
    proposals = {
        name: (Path("tests/fixtures/lender_assignment") / f"{name}.txt").read_text()
        for name in ("alpha", "beta")
    }
    sources = {"initial/alpha.pdf": proposals["alpha"], "initial/beta.pdf": proposals["beta"]}
    if case == "missing_fee":
        sources["initial/beta.pdf"] = proposals["beta"].replace(
            fee, "Origination fee: to be confirmed by the lender. No fee waiver has been agreed.")
        sources["revised/beta.pdf"] = proposals["beta"]
    elif case == "conflicting_fee":
        sources["initial/beta-alternative.pdf"] = proposals["beta"].replace("USD 5,000,", "USD 12,000,")
    else:
        sources["initial/beta.pdf"] = None
        sources["revised/beta.pdf"] = proposals["beta"]
    paths = [destination / "lender" / relative for relative in sources]
    if (destination / "expected.json").exists() or any(path.exists() for path in paths):
        raise ValueError("Refusing to overwrite existing negative-case evidence")
    styles = getSampleStyleSheet()
    for content, path in zip(sources.values(), paths, strict=True):
        path.parent.mkdir(parents=True, exist_ok=True)
        if content is None:
            document = canvas.Canvas(str(path))
            if case == "unreadable_pdf":
                # Destroyed content is not hidden text beneath an overlay.
                # There are genuinely no loan amounts/rates/fees to extract.
                document.setTitle("CONTROLLED TEST - unreadable Beta proposal")
                document.setFillGray(0.2)
                for index in range(14):
                    document.rect(45, 735 - index * 34, 470 - (index % 4) * 31, 14, fill=1, stroke=0)
            document.showPage()
            document.save()
            continue
        story = []
        for line in content.replace("—", "-").splitlines():
            story.extend([Paragraph(escape(line), styles["Normal"]), Spacer(1, 5)])
        SimpleDocTemplate(str(path), leftMargin=45, rightMargin=45, topMargin=45, bottomMargin=45).build(story)
    expected = {
        "source_kind": "generated", "independently_adjudicated": False, "variant": case,
        "lender": {"term_months": 24, "initial": {"Alpha Bank": 140000, "Beta Bank": None},
                   "revised": {"Alpha Bank": 140000, "Beta Bank": 135000},
                   "missing_term": "Beta Bank proposal content" if case in {"unreadable_pdf", "blank_pdf"}
                                   else "Beta Bank origination fee", "initial_preferred": None},
        "files": [{"path": str(path.resolve()), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                  for path in paths],
    }
    (destination / "expected.json").write_text(json.dumps(expected, indent=2) + "\n")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--variant", choices=("standard", "short_term", "missing_fee", "conflicting_fee", "unreadable_pdf", "blank_pdf"), default="standard")
    args = parser.parse_args()
    package = prepare(args.destination, variant=args.variant)
    print(json.dumps({"source_kind": "generated", "file_count": len(package["files"]),
                      "expected": str((args.destination / "expected.json").resolve())}))


if __name__ == "__main__":
    main()
