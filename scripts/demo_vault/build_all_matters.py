"""Build + upload all 7 demo matters into the dev vault.

Each matter is a flat top-level folder under dev-workspace.
Idempotent — re-running replaces files in-place.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add the project root to sys.path so the package imports resolve cleanly
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.demo_vault import (
    do_renewal,
    hr_transformation,
    lakeside,
    market_entry,
    sea_point,
    sox_audit,
    triton,
    upload,
)

# ((matter generator package, output sub-folder name, vault folder name))
MATTERS = [
    (triton, "Project Triton — Polaris Materials Acquisition",
     "Project Triton — Polaris Materials Acquisition"),
    (sea_point, "Sea Point Apartment Acquisition (Aurora SA)",
     "Sea Point Apartment Acquisition (Aurora SA)"),
    (lakeside, "Lakeside Industrial Park — Phase II Development",
     "Lakeside Industrial Park — Phase II Development"),
    (sox_audit, "Aurora FY2026 Q3 SOX 404 Audit",
     "Aurora FY2026 Q3 SOX 404 Audit"),
    (do_renewal, "Aurora FY2027 D&O Liability Renewal",
     "Aurora FY2027 D&O Liability Renewal"),
    (market_entry, "Project Asteria — SEA Market Entry Strategy",
     "Project Asteria — SEA Market Entry Strategy"),
    (hr_transformation, "Project Compass — Aurora HR Transformation",
     "Project Compass — Aurora HR Transformation"),
]


def main() -> int:
    output_root = Path(__file__).parent / "_output"

    print("=== Building all 7 matters ===\n")
    all_uploads: list[tuple[str, list[Path]]] = []
    for matter_module, output_subdir, vault_folder_name in MATTERS:
        print(f"-- {vault_folder_name} --")
        matter_dir = output_root / output_subdir
        paths = matter_module.generate_all(matter_dir)
        for p in paths:
            print(f"  generated: {p.name}  ({p.stat().st_size:,} bytes)")
        all_uploads.append((vault_folder_name, paths))
        print()

    print("=== Uploading all matters to dev vault ===\n")
    for vault_folder_name, paths in all_uploads:
        print(f"-- {vault_folder_name} --")
        summary = upload.upload_matter_flat(
            folder_name=vault_folder_name,
            file_paths=paths,
        )
        print(f"  folder_id: {summary['folder_id']}")
        print()

    print("=== ALL MATTERS UPLOADED ===")
    print(f"\nTotal folders: {len(MATTERS)}")
    total_files = sum(len(p) for _, p in all_uploads)
    print(f"Total files:   {total_files}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
