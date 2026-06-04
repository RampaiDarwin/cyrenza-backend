"""Build + upload all 10 additional matters (matters 8-17).

Each matter is uploaded as a flat top-level folder under dev-workspace.
Token caching prevents auth rate-limiting.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.demo_vault import (
    asset_management,
    compliance,
    consulting_research,
    employment_investigation,
    equity_research,
    litigation_defense,
    marketing,
    rre_buyer,
    specialty_insurance,
    treasury,
    upload,
)

# (module, output sub-folder name == vault folder name)
MATTERS = [
    (litigation_defense, "Cabrera FLSA Litigation Defense (Polaris)"),
    (employment_investigation, "Project Cardinal — Aurora HR Investigation"),
    (specialty_insurance, "Aurora Specialty Insurance Portfolio (P&C)"),
    (treasury, "Aurora Q4 2026 Treasury & Cash Forecast"),
    (equity_research, "Aurora Capital Strategy — RPM Initiation"),
    (asset_management, "Aurora Industrial Properties I — Asset Management"),
    (marketing, "Aurora 2026 Brand & Marketing Pack"),
    (compliance, "Aurora Compliance & Vendor Risk Library"),
    (consulting_research, "Specialty Industrial Coatings — Industry Research"),
    (rre_buyer, "Westchester Property Search — Executive Relocation"),
]


def main() -> int:
    output_root = Path(__file__).parent / "_output"

    print("=== Building 10 additional matters ===\n")
    all_uploads: list[tuple[str, list[Path]]] = []
    for matter_module, folder_name in MATTERS:
        print(f"-- {folder_name} --")
        matter_dir = output_root / folder_name
        paths = matter_module.generate_all(matter_dir)
        for p in paths:
            print(f"  generated: {p.name}  ({p.stat().st_size:,} bytes)")
        all_uploads.append((folder_name, paths))
        print()

    print("=== Uploading 10 additional matters to dev vault ===\n")
    for folder_name, paths in all_uploads:
        print(f"-- {folder_name} --")
        summary = upload.upload_matter_flat(
            folder_name=folder_name,
            file_paths=paths,
        )
        print(f"  folder_id: {summary['folder_id']}")
        print()

    print("=== ALL 10 ADDITIONAL MATTERS UPLOADED ===")
    print(f"\nTotal new folders: {len(MATTERS)}")
    total_files = sum(len(p) for _, p in all_uploads)
    print(f"Total new files:   {total_files}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
