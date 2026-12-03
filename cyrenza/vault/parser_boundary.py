"""Restricted subprocess boundary for trusted-document parsing."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import sys
import tempfile
from collections.abc import Mapping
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
    environment: Mapping[str, str] | None = None,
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
    resolved_work_dir = work_dir.resolve()
    resolved_input_path = input_path.resolve()
    resolved_output_path = output_path.resolve()
    try:
        resolved_input_path.relative_to(resolved_work_dir)
        resolved_output_path.relative_to(resolved_work_dir)
    except ValueError as exc:
        raise ParserBoundaryError(
            "parser input and output must stay inside the parser work directory"
        ) from exc
    if resolved_input_path.parent == resolved_output_path.parent:
        raise ParserBoundaryError(
            "bubblewrap parser input and output require separate directories"
        )

    # This path is mounted as a private tmpfs inside the isolated bubblewrap
    # namespace; it is not a shared host temporary directory.
    sandbox_tmp_path = "/tmp"  # nosec B108
    command = [
        binary,
        "--die-with-parent",
        "--new-session",
        "--unshare-net",
        "--unshare-ipc",
        "--unshare-uts",
        "--unshare-pid",
        "--ro-bind", "/", "/",
        "--tmpfs", sandbox_tmp_path,
        "--tmpfs", "/home",
        "--tmpfs", "/root",
        "--proc", "/proc",
        "--dev", "/dev",
        # Restore only the application source after masking user homes. The
        # runtime image contains no repository metadata or environment files.
        "--ro-bind", str(repository), str(repository),
        "--ro-bind", str(input_path), str(input_path),
        "--bind", str(output_path.parent), str(output_path.parent),
        "--chdir", str(repository),
        "--clearenv",
    ]
    for key, value in sorted((environment or {}).items()):
        command.extend(("--setenv", key, value))
    command.extend([
        "--",
        *worker,
    ])
    return command


def _restricted_environment(
    settings,
    *,
    mode: str,
    max_rows: int | None = None,
    sheet_name: str | None = None,
    timeout_seconds: int | None = None,
) -> dict[str, str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key in {"PATH", "LANG", "LC_ALL", "TMPDIR", "TESSDATA_PREFIX"}
    }
    environment.update({
        "CYRENZA_PARSER_MODE": mode,
        "CYRENZA_PARSER_MEMORY_MB": str(settings.vault_parser_memory_mb),
        "CYRENZA_PARSER_OUTPUT_MB": str(settings.vault_parser_max_output_mb),
        "CYRENZA_PARSER_CPU_SECONDS": str(
            timeout_seconds or settings.vault_parser_timeout_seconds
        ),
        "CYRENZA_PARSER_MAX_ROWS": str(max_rows or 0),
        "CYRENZA_PARSER_SHEET": sheet_name or "",
        "CYRENZA_PARSER_REQUIRE_SECCOMP": (
            "1" if getattr(settings, "vault_parser_require_seccomp", False) else "0"
        ),
    })
    return environment


def _parser_timeout_seconds(settings, document_type: str) -> int:
    ordinary = getattr(settings, "vault_parser_timeout_seconds", 120)
    if not isinstance(ordinary, (int, float)) or ordinary <= 0:
        ordinary = 120
    if document_type not in {"pdf", "image"}:
        return int(ordinary)
    ocr_timeout = getattr(settings, "vault_ocr_parser_timeout_seconds", 900)
    if not isinstance(ocr_timeout, (int, float)) or ocr_timeout <= 0:
        ocr_timeout = 900
    return int(max(ordinary, ocr_timeout))


async def _execute_worker(
    *,
    command: list[str],
    output_path: Path,
    environment: Mapping[str, str],
    timeout_seconds: float,
    max_output_bytes: int,
) -> dict:
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=str(Path(__file__).resolve().parents[2]),
        env=dict(environment),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        _, stderr = await asyncio.wait_for(
            process.communicate(), timeout=timeout_seconds,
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
    if not output_path.is_file() or output_path.stat().st_size > max_output_bytes:
        raise ParserBoundaryError("document parser output is missing or too large")
    try:
        payload = json.loads(output_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ParserBoundaryError("document parser returned invalid output") from exc
    if not isinstance(payload, dict):
        raise ParserBoundaryError("document parser returned an invalid payload")
    if payload.get("error"):
        raise ParserBoundaryError(str(payload["error"])[:1000])
    return payload


async def validate_linux_parser_sandbox() -> dict[str, bool]:
    """Prove the configured Linux parser boundary is enforcing its controls."""
    settings = get_settings()
    if not sys.platform.startswith("linux"):
        raise ParserBoundaryError("parser sandbox validation requires Linux")
    if getattr(settings, "vault_parser_isolation_mode", "resource") != "bubblewrap":
        raise ParserBoundaryError("parser sandbox validation requires bubblewrap")
    if not getattr(settings, "vault_parser_require_seccomp", False):
        raise ParserBoundaryError("parser sandbox validation requires seccomp")

    with tempfile.TemporaryDirectory(prefix="cyrenza-parser-probe-") as raw_dir:
        work_dir = Path(raw_dir)
        input_dir = work_dir / "input"
        output_dir = work_dir / "output"
        input_dir.mkdir(mode=0o700)
        output_dir.mkdir(mode=0o700)
        input_path = input_dir / "probe.bin"
        output_path = output_dir / "probe.json"
        input_path.write_bytes(b"cyrenza-parser-sandbox-probe")
        input_path.chmod(0o400)

        environment = _restricted_environment(settings, mode="sandbox_probe")
        command = _parser_command(
            work_dir=work_dir,
            input_path=input_path,
            output_path=output_path,
            document_type="txt",
            pages=None,
            strategy=None,
            isolation_mode="bubblewrap",
            environment=environment,
        )
        payload = await _execute_worker(
            command=command,
            output_path=output_path,
            environment=environment,
            timeout_seconds=float(settings.vault_parser_timeout_seconds),
            max_output_bytes=int(settings.vault_parser_max_output_mb) * 1024 * 1024,
        )
        required = (
            "no_new_privs",
            "seccomp_filter",
            "network_denied",
            "input_read_only",
            "input_directory_read_only",
            "output_directory_writable",
        )
        failed = [name for name in required if payload.get(name) is not True]
        if failed:
            raise ParserBoundaryError(
                "parser sandbox controls failed: " + ", ".join(failed)
            )
        return {name: True for name in required}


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


async def extract_bytes_isolated(
    raw_bytes: bytes,
    document_type: str,
    *,
    pages: str | None = None,
    strategy: str | None = None,
) -> IsolatedTextResult:
    """Parse ephemeral bytes through the same child-process boundary as Vault.

    Inline chat attachments are not persisted to object storage, but they are
    still untrusted documents. Keeping this entry point here prevents native
    PDF/OCR libraries from ever loading into the API process.
    """
    payload = await _extract_bytes_isolated(
        raw_bytes,
        document_type,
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


async def extract_quality_bytes_isolated(
    raw_bytes: bytes,
    document_type: str,
    *,
    pages: str | None = None,
    strategy: str | None = None,
) -> dict:
    """Return the complete quality payload for ephemeral corpus evidence.

    The corpus runner must exercise the same untrusted-document boundary as a
    Vault upload.  A bytes entry point avoids copying evaluation evidence into
    configured object storage while retaining the parser process, resource
    limits, OCR path, table recovery and workbook inspection.
    """
    return await _extract_bytes_isolated(
        raw_bytes,
        document_type,
        pages=pages,
        strategy=strategy,
        mode="quality",
    )


async def inspect_pdf_safety_isolated(raw_bytes: bytes) -> dict:
    """Inspect quarantined PDF structure without extracting or executing it."""
    return await _extract_bytes_isolated(
        raw_bytes, "pdf", pages=None, strategy=None, mode="pdf_safety",
    )


async def _extract_bytes_isolated(
    raw_bytes: bytes,
    document_type: str,
    *,
    pages: str | None,
    strategy: str | None,
    mode: str,
) -> dict:
    settings = get_settings()
    max_input = int(getattr(settings, "max_file_size_mb", 100)) * 1024 * 1024
    if len(raw_bytes) > max_input:
        raise ParserBoundaryError("inline document exceeds the parser input limit")
    with tempfile.TemporaryDirectory(prefix="cyrenza-parser-") as raw_dir:
        work_dir = Path(raw_dir)
        input_dir = work_dir / "input"
        output_dir = work_dir / "output"
        input_dir.mkdir(mode=0o700)
        output_dir.mkdir(mode=0o700)
        input_path = input_dir / "document.bin"
        output_path = output_dir / "result.json"
        input_path.write_bytes(raw_bytes)
        input_path.chmod(0o400)

        timeout_seconds = (
            int(settings.vault_parser_timeout_seconds) if mode == "pdf_safety"
            else _parser_timeout_seconds(settings, document_type)
        )
        environment = _restricted_environment(
            settings, mode=mode, timeout_seconds=timeout_seconds,
        )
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
            environment=environment,
        )
        payload = await _execute_worker(
            command=command,
            output_path=output_path,
            environment=environment,
            timeout_seconds=float(timeout_seconds),
            max_output_bytes=int(settings.vault_parser_max_output_mb) * 1024 * 1024,
        )
    return payload


async def extract_quality_isolated(
    storage_path: str,
    document_type: str,
    *,
    backend: str | None = None,
    pages: str | None = None,
    strategy: str | None = None,
) -> dict:
    return await _run_isolated(
        storage_path,
        document_type,
        backend=backend,
        pages=pages,
        strategy=strategy,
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
        input_dir = work_dir / "input"
        output_dir = work_dir / "output"
        input_dir.mkdir(mode=0o700)
        output_dir.mkdir(mode=0o700)
        input_path = input_dir / "document.bin"
        output_path = output_dir / "result.json"
        max_input = int(getattr(settings, "max_file_size_mb", 100)) * 1024 * 1024
        input_size = 0
        import aiofiles
        async with aiofiles.open(input_path, "wb") as destination:
            async for chunk in file_chunk_iterator(storage_path, backend=backend):
                input_size += len(chunk)
                if input_size > max_input:
                    raise ParserBoundaryError(
                        "trusted document exceeds the parser input limit"
                    )
                await destination.write(chunk)
        input_path.chmod(0o400)

        timeout_seconds = _parser_timeout_seconds(settings, document_type)
        allowed_env = _restricted_environment(
            settings,
            mode=mode,
            max_rows=max_rows,
            sheet_name=sheet_name,
            timeout_seconds=timeout_seconds,
        )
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
            environment=allowed_env,
        )
        max_output = int(settings.vault_parser_max_output_mb) * 1024 * 1024
        return await _execute_worker(
            command=command,
            output_path=output_path,
            environment=allowed_env,
            timeout_seconds=float(timeout_seconds),
            max_output_bytes=max_output,
        )


__all__ = [
    "IsolatedTextResult",
    "ParserBoundaryError",
    "extract_bytes_isolated",
    "extract_quality_bytes_isolated",
    "extract_quality_isolated",
    "extract_tabular_isolated",
    "extract_text_isolated",
    "validate_linux_parser_sandbox",
]
