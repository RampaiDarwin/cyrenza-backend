"""Child-process entry point for document text extraction."""

from __future__ import annotations

import asyncio
import ctypes
import ctypes.util
import errno
import json
import os
import socket
import sys
from pathlib import Path


def _apply_linux_process_controls() -> None:
    if not sys.platform.startswith("linux"):
        return

    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
        raise OSError(ctypes.get_errno(), "failed to set no_new_privs")

    if os.environ.get("CYRENZA_PARSER_REQUIRE_SECCOMP") != "1":
        return
    library_path = ctypes.util.find_library("seccomp")
    if not library_path:
        raise RuntimeError("libseccomp is required for parser isolation")
    seccomp = ctypes.CDLL(library_path, use_errno=True)
    seccomp.seccomp_init.argtypes = [ctypes.c_uint32]
    seccomp.seccomp_init.restype = ctypes.c_void_p
    seccomp.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    seccomp.seccomp_syscall_resolve_name.restype = ctypes.c_int
    seccomp.seccomp_rule_add.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint,
    ]
    seccomp.seccomp_rule_add.restype = ctypes.c_int
    seccomp.seccomp_load.argtypes = [ctypes.c_void_p]
    seccomp.seccomp_load.restype = ctypes.c_int
    seccomp.seccomp_release.argtypes = [ctypes.c_void_p]

    context = seccomp.seccomp_init(0x7FFF0000)  # SCMP_ACT_ALLOW
    if not context:
        raise RuntimeError("failed to initialize parser seccomp filter")
    deny = 0x00050000 | errno.EPERM  # SCMP_ACT_ERRNO(EPERM)
    try:
        blocked = (
            b"socket", b"socketpair", b"connect", b"bind", b"listen",
            b"accept", b"accept4", b"sendto", b"sendmsg", b"recvfrom",
            b"recvmsg", b"sendmmsg", b"recvmmsg", b"ptrace",
            b"process_vm_readv", b"process_vm_writev", b"mount", b"umount2",
            b"pivot_root", b"chroot", b"setns", b"unshare", b"bpf",
            b"kexec_load", b"init_module", b"finit_module", b"delete_module",
            b"keyctl", b"add_key", b"request_key", b"perf_event_open",
            b"open_by_handle_at", b"name_to_handle_at", b"userfaultfd",
            b"io_uring_setup", b"io_uring_enter", b"io_uring_register",
            b"fanotify_init", b"reboot", b"swapon", b"swapoff", b"iopl",
            b"ioperm", b"acct", b"quotactl", b"mknod", b"mknodat",
        )
        for name in blocked:
            syscall = seccomp.seccomp_syscall_resolve_name(name)
            if syscall >= 0 and seccomp.seccomp_rule_add(
                context, deny, syscall, 0,
            ) != 0:
                raise RuntimeError(
                    f"failed to add parser seccomp rule for {name.decode()}"
                )
        if seccomp.seccomp_load(context) != 0:
            raise RuntimeError("failed to load parser seccomp filter")
    finally:
        seccomp.seccomp_release(context)


def _apply_resource_limits() -> None:
    if os.name != "posix":
        return
    import resource

    memory_bytes = int(os.environ["CYRENZA_PARSER_MEMORY_MB"]) * 1024 * 1024
    output_bytes = int(os.environ["CYRENZA_PARSER_OUTPUT_MB"]) * 1024 * 1024
    cpu_seconds = max(1, int(os.environ["CYRENZA_PARSER_CPU_SECONDS"]))

    def lower_soft_limit(limit: int, desired: int) -> None:
        _, hard = resource.getrlimit(limit)
        bounded = desired if hard == resource.RLIM_INFINITY else min(desired, hard)
        resource.setrlimit(limit, (bounded, hard))

    lower_soft_limit(resource.RLIMIT_CPU, cpu_seconds)
    lower_soft_limit(resource.RLIMIT_FSIZE, output_bytes)
    lower_soft_limit(resource.RLIMIT_NOFILE, 64)
    # macOS refuses lowering RLIMIT_AS below the interpreter's existing
    # virtual address space. Linux enforces it reliably for parser workers.
    if sys.platform.startswith("linux") and hasattr(resource, "RLIMIT_AS"):
        lower_soft_limit(resource.RLIMIT_AS, memory_bytes)


def _sandbox_probe(input_path: Path, output_path: Path) -> dict[str, bool]:
    libc = ctypes.CDLL(None, use_errno=True)
    no_new_privs = libc.prctl(39, 0, 0, 0, 0) == 1  # PR_GET_NO_NEW_PRIVS
    seccomp_filter = False
    try:
        status = Path("/proc/self/status").read_text(encoding="utf-8")
        seccomp_filter = any(
            line.strip() == "Seccomp:\t2" for line in status.splitlines()
        )
    except OSError:
        pass

    try:
        network_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    except PermissionError:
        network_denied = True
    else:
        network_denied = False
        network_socket.close()

    try:
        with input_path.open("ab") as handle:
            handle.write(b"blocked")
    except OSError:
        input_read_only = True
    else:
        input_read_only = False

    readonly_probe = input_path.parent / "write-probe"
    try:
        readonly_probe.write_bytes(b"blocked")
    except OSError:
        input_directory_read_only = True
    else:
        input_directory_read_only = False
        readonly_probe.unlink(missing_ok=True)

    writable_probe = output_path.parent / "write-probe"
    try:
        writable_probe.write_bytes(b"allowed")
        output_directory_writable = writable_probe.read_bytes() == b"allowed"
    except OSError:
        output_directory_writable = False
    finally:
        writable_probe.unlink(missing_ok=True)

    return {
        "no_new_privs": no_new_privs,
        "seccomp_filter": seccomp_filter,
        "network_denied": network_denied,
        "input_read_only": input_read_only,
        "input_directory_read_only": input_directory_read_only,
        "output_directory_writable": output_directory_writable,
    }


def main() -> int:
    if len(sys.argv) != 6:
        return 64
    input_path = Path(sys.argv[1])
    output_path = Path(sys.argv[2])
    document_type = sys.argv[3]
    requested_pages = sys.argv[4] or None
    strategy = sys.argv[5] or None
    try:
        _apply_resource_limits()
        _apply_linux_process_controls()
        mode = os.environ.get("CYRENZA_PARSER_MODE", "text")
        if mode == "sandbox_probe":
            output_path.write_text(
                json.dumps(_sandbox_probe(input_path, output_path)),
                encoding="utf-8",
            )
            return 0
        from cyrenza.vault import reader

        raw_bytes = input_path.read_bytes()
        if mode == "tabular":
            from cyrenza.tools.vault.tabular import _parse_csv, _parse_xlsx

            max_rows = max(1, int(os.environ["CYRENZA_PARSER_MAX_ROWS"]))
            sheet_name = os.environ.get("CYRENZA_PARSER_SHEET") or None
            if document_type == "csv":
                payload = _parse_csv(raw_bytes, max_rows)
            elif document_type in {"xlsx", "xls"}:
                payload = _parse_xlsx(
                    raw_bytes, max_rows, sheet_name=sheet_name,
                )
            else:
                payload = {
                    "error": f"Unsupported tabular type: {document_type!r}",
                    "headers": [],
                    "rows": [],
                }
            if payload.get("headers") or payload.get("rows"):
                from cyrenza.tools.vault.table_normalizer import (
                    normalization_applies,
                    normalize_table,
                )
                normalized = normalize_table([
                    payload["headers"], *payload["rows"],
                ])
                if normalization_applies(normalized):
                    payload["normalized"] = normalized
            output_path.write_text(
                json.dumps(payload, default=str), encoding="utf-8",
            )
            return 0

        text = asyncio.run(
            reader._extract_content_from_bytes(
                raw_bytes, document_type, requested_pages, strategy=strategy,
            )
        )
        page_records: list[dict[str, object]] = []
        if document_type == "pdf":
            import pymupdf as fitz

            document = fitz.open(stream=raw_bytes, filetype="pdf")
            for page_number in range(1, document.page_count + 1):
                page = document[page_number - 1]
                native_text = page.get_text().strip()
                if len(native_text) >= reader._SPARSE_TEXT_THRESHOLD:
                    state = "native_text"
                    confidence = 0.95
                elif reader._last_ocr_used:
                    state = "ocr_complete"
                    confidence = 0.80
                else:
                    state = "ocr_required"
                    confidence = 0.0
                if state == "native_text":
                    regions = [
                        {
                            "bbox": [round(float(value), 2) for value in block[:4]],
                            "text": str(block[4]).strip()[:1000],
                            "confidence": None,
                            "kind": "native_block",
                        }
                        for block in page.get_text("blocks")[:200]
                        if str(block[4]).strip()
                    ]
                else:
                    regions = reader._last_ocr_page_regions.get(page_number, [])
                page_records.append({
                    "page_number": page_number,
                    "state": state,
                    "confidence": confidence,
                    "width": float(page.rect.width),
                    "height": float(page.rect.height),
                    "rotation": int(page.rotation),
                    "text_length": reader._last_page_text_lengths.get(
                        page_number, len(native_text),
                    ),
                    "layout_regions": regions,
                    "extraction_version": "reader-v2",
                })
        elif document_type == "image":
            import pymupdf as fitz

            image_document = fitz.open(stream=raw_bytes)
            image_page = image_document[0]
            page_records.append({
                "page_number": 1,
                "state": "ocr_complete" if reader._last_ocr_used else "ocr_required",
                "confidence": 0.80 if reader._last_ocr_used else 0.0,
                "width": float(image_page.rect.width),
                "height": float(image_page.rect.height),
                "rotation": int(image_page.rotation),
                "text_length": reader._last_page_text_lengths.get(1, len(text)),
                "layout_regions": reader._last_ocr_page_regions.get(1, []),
                "extraction_version": "reader-v2",
            })
        payload = {
            "text": text,
            "extraction_method": reader._last_extraction_method,
            "ocr_used": reader._last_ocr_used,
            "pages": page_records,
        }
        if mode == "quality":
            tables = reader._extract_tables_from_bytes(raw_bytes, document_type)
            confidence_map = {
                "digital": 0.95,
                "ocr_tesseract": 0.80,
                "ocr_vision": 0.90,
                "raw_decode": 0.50,
            }
            payload["tables"] = tables
            payload["quality"] = {
                "method": reader._last_extraction_method,
                "confidence": confidence_map.get(
                    reader._last_extraction_method, 0.50,
                ),
                "ocr_used": reader._last_ocr_used,
                "page_count": len(page_records) or None,
                "char_count": len(text),
                "has_tables": bool(tables),
            }
    except BaseException as exc:
        payload = {"error": f"{type(exc).__name__}: {exc}"}
    output_path.write_text(json.dumps(payload, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
