"""Restricted subprocess boundary for trusted-document parsing."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from cyrenza.config import get_settings


class ParserBoundaryError(RuntimeError):
    """A document parser failed, timed out, or breached its output limit."""


@dataclass(frozen=True)
class IsolatedTextResult:
    text: str
    extraction_method: str
    ocr_used: bool
    pages: tuple[dict, ...]


def _parser_command(
    *,
    work_dir: Path,
    input_path: Path,
    output_path: Path,
    document_type: str,
    pages: str | None,
    strategy: str | None,
    isolation_mode: str,
) -> list[str]:
    worker = [
        sys.executable,
        "-m",
        "cyrenza.vault.parser_worker",
        str(input_path),
        str(output_path),
        document_type,
        pages or "",
        strategy or "",
    ]
    if isolation_mode == "resource":
        return worker
    if isolation_mode != "bubblewrap":
        raise ParserBoundaryError(f"unknown parser isolation mode: {isolation_mode}")
    if not sys.platform.startswith("linux"):
        raise ParserBoundaryError("bubblewrap parser isolation requires Linux")
    binary = shutil.which("bwrap")
    if not binary:
        raise ParserBoundaryError("bubblewrap parser isolation is unavailable")

    repository = Path(__file__).resolve().parents[2]
    return [
        binary,
        "--die-with-parent",
        "--new-session",
        "--unshare-net",
        "--unshare-ipc",
        "--unshare-uts",
        "--unshare-pid",
        "--ro-bind", "/", "/",
        "--tmpfs", "/tmp",
        "--tmpfs", "/home",
        "--tmpfs", "/root",
        "--proc", "/proc",
        "--dev", "/dev",
        "--bind", str(work_dir), str(work_dir),
        "--chdir", str(repository),
        "--",
        *worker,
    ]


async def extract_text_isolated(
    storage_path: str,
    document_type: str,
    *,
    backend: str | None = None,
    pages: str | None = None,
    strategy: str | None = None,
) -> IsolatedTextResult:
    """Materialize a trusted object and parse it in a constrained child."""
    payload = await _run_isolated(
        storage_path,
        document_type,
        backend=backend,
        pages=pages,
        strategy=strategy,
        mode="text",
    )
    return IsolatedTextResult(
        text=str(payload.get("text") or ""),
        extraction_method=str(payload.get("extraction_method") or "unknown"),
        ocr_used=bool(payload.get("ocr_used")),
        pages=tuple(payload.get("pages") or ()),
    )


async def extract_quality_isolated(
    storage_path: str,
    document_type: str,
    *,
    backend: str | None = None,
    pages: str | None = None,
) -> dict:
    return await _run_isolated(
        storage_path,
        document_type,
        backend=backend,
        pages=pages,
        mode="quality",
    )


async def extract_tabular_isolated(
    storage_path: str,
    document_type: str,
    *,
    backend: str | None = None,
    max_rows: int,
    sheet_name: str | None = None,
) -> dict:
    return await _run_isolated(
        storage_path,
        document_type,
        backend=backend,
        mode="tabular",
        max_rows=max_rows,
        sheet_name=sheet_name,
    )


async def _run_isolated(
    storage_path: str,
    document_type: str,
    *,
    backend: str | None,
    mode: str,
    pages: str | None = None,
    strategy: str | None = None,
    max_rows: int | None = None,
    sheet_name: str | None = None,
) -> dict:
    from cyrenza.vault.storage import file_chunk_iterator

    settings = get_settings()
    with tempfile.TemporaryDirectory(prefix="cyrenza-parser-") as raw_dir:
        work_dir = Path(raw_dir)
        input_path = work_dir / "input.bin"
        output_path = work_dir / "output.json"
        import aiofiles
        async with aiofiles.open(input_path, "wb") as destination:
            async for chunk in file_chunk_iterator(storage_path, backend=backend):
                await destination.write(chunk)

        allowed_env = {
            key: value
            for key, value in os.environ.items()
            if key in {"PATH", "LANG", "LC_ALL", "TMPDIR", "TESSDATA_PREFIX"}
        }
        allowed_env.update({
            "CYRENZA_PARSER_MODE": mode,
            "CYRENZA_PARSER_MEMORY_MB": str(settings.vault_parser_memory_mb),
            "CYRENZA_PARSER_OUTPUT_MB": str(settings.vault_parser_max_output_mb),
            "CYRENZA_PARSER_CPU_SECONDS": str(settings.vault_parser_timeout_seconds),
            "CYRENZA_PARSER_MAX_ROWS": str(max_rows or 0),
            "CYRENZA_PARSER_SHEET": sheet_name or "",
            "CYRENZA_PARSER_REQUIRE_SECCOMP": (
                "1" if getattr(settings, "vault_parser_require_seccomp", False) else "0"
            ),
        })
        command = _parser_command(
            work_dir=work_dir,
            input_path=input_path,
            output_path=output_path,
            document_type=document_type,
            pages=pages,
            strategy=strategy,
            isolation_mode=getattr(
                settings, "vault_parser_isolation_mode", "resource",
            ),
        )
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=str(Path(__file__).resolve().parents[2]),
            env=allowed_env,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        try:
            _, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=float(settings.vault_parser_timeout_seconds),
            )
        except TimeoutError as exc:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            await process.wait()
            raise ParserBoundaryError("document parser timed out") from exc

        if process.returncode != 0:
            detail = stderr.decode("utf-8", errors="replace")[-1000:]
            raise ParserBoundaryError(
                f"document parser exited with code {process.returncode}: {detail}"
            )
        max_output = int(settings.vault_parser_max_output_mb) * 1024 * 1024
        if not output_path.is_file() or output_path.stat().st_size > max_output:
            raise ParserBoundaryError("document parser output is missing or too large")
        payload = json.loads(output_path.read_text(encoding="utf-8"))
        if payload.get("error"):
            raise ParserBoundaryError(str(payload["error"])[:1000])
        return payload


__all__ = [
    "IsolatedTextResult",
    "ParserBoundaryError",
    "extract_quality_isolated",
    "extract_tabular_isolated",
    "extract_text_isolated",
]
