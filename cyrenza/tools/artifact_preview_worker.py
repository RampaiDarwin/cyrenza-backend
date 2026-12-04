"""Native PDF rasterisation worker for artifact previews."""

from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) not in {3, 4}:
        return 64
    source = Path(sys.argv[1])
    destination = Path(sys.argv[2])
    dpi = int(sys.argv[3]) if len(sys.argv) == 4 else 150
    if not 72 <= dpi <= 600:
        return 64
    try:
        import pymupdf

        with pymupdf.open(source) as document:
            if document.page_count == 0:
                return 2
            pixmap = document[0].get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72))
            destination.write_bytes(pixmap.tobytes("png"))
    except BaseException as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
