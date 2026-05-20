"""Build + upload Project Triton matter — end-to-end driver.

Generates all 12 documents, then uploads them to the dev user's vault under:

    dev-workspace / Active Matters / Project Triton — Polaris Materials Acquisition

After running this script, the workflow:

    legal.m_and_a.draft-no-shop-provision-review

can be invoked against the uploaded "04_Draft_Acquisition_Agreement.docx".
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Add the project root to sys.path so the package imports resolve cleanly
ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.demo_vault import triton, upload


def main() -> int:
    print("=== Project Triton — Build & Upload ===\n")

    output_dir = Path(__file__).parent / "_output" / "Project Triton — Polaris Materials Acquisition"

    print("Generating documents...")
    paths = triton.generate_all(output_dir)
    for p in paths:
        size = p.stat().st_size
        print(f"  generated: {p.name} ({size:,} bytes)")
    print()

    print("Uploading to vault...")
    # Flat, single-level folder structure: each matter is a top-level
    # folder under dev-workspace. The vault-folder list API only returns
    # top-level folders, so nested folders aren't visible to the FE.
    summary = upload.upload_matter_flat(
        folder_name="Project Triton — Polaris Materials Acquisition",
        file_paths=paths,
    )
    print()

    print("=== Summary ===")
    print(f"Folder ID:        {summary['folder_id']}")
    print(f"Folder name:      {summary['folder_name']}")
    print(f"Files uploaded:   {len(summary['files'])}")
    print()
    print("Folder path in vault:")
    print(f"  dev-workspace / {summary['folder_name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
