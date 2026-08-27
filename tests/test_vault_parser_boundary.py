"""Trusted documents are parsed outside the API/worker process."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest


def test_linux_bubblewrap_command_denies_network_and_write_access(monkeypatch, tmp_path):
    from cyrenza.vault import parser_boundary

    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()
    input_path = input_dir / "input.bin"
    output_path = output_dir / "output.json"
    monkeypatch.setattr(parser_boundary.sys, "platform", "linux")
    monkeypatch.setattr(parser_boundary.shutil, "which", lambda name: "/usr/bin/bwrap")
    command = parser_boundary._parser_command(
        work_dir=tmp_path,
        input_path=input_path,
        output_path=output_path,
        document_type="pdf",
        pages=None,
        strategy=None,
        isolation_mode="bubblewrap",
        environment={"LANG": "C.UTF-8"},
    )

    assert command[0] == "/usr/bin/bwrap"
    assert "--unshare-net" in command
    assert ["--ro-bind", "/", "/"] == command[
        command.index("--ro-bind"):command.index("--ro-bind") + 3
    ]
    bind_index = command.index("--bind")
    assert command[bind_index + 1:bind_index + 3] == [
        str(output_dir), str(output_dir),
    ]
    read_only_binds = [
        command[index:index + 3]
        for index, value in enumerate(command)
        if value == "--ro-bind"
    ]
    assert ["--ro-bind", str(input_path), str(input_path)] in read_only_binds
    assert ["--setenv", "LANG", "C.UTF-8"] == command[
        command.index("--setenv"):command.index("--setenv") + 3
    ]
    assert "--clearenv" in command
    assert command.count("--tmpfs") == 3


def test_bubblewrap_rejects_shared_input_and_output_directory(monkeypatch, tmp_path):
    from cyrenza.vault import parser_boundary

    monkeypatch.setattr(parser_boundary.sys, "platform", "linux")
    monkeypatch.setattr(parser_boundary.shutil, "which", lambda name: "/usr/bin/bwrap")
    with pytest.raises(parser_boundary.ParserBoundaryError, match="separate directories"):
        parser_boundary._parser_command(
            work_dir=tmp_path,
            input_path=tmp_path / "input.bin",
            output_path=tmp_path / "output.json",
            document_type="pdf",
            pages=None,
            strategy=None,
            isolation_mode="bubblewrap",
        )


def test_bubblewrap_mode_fails_closed_when_binary_is_missing(monkeypatch, tmp_path):
    from cyrenza.vault import parser_boundary

    monkeypatch.setattr(parser_boundary.sys, "platform", "linux")
    monkeypatch.setattr(parser_boundary.shutil, "which", lambda name: None)
    with pytest.raises(parser_boundary.ParserBoundaryError, match="unavailable"):
        parser_boundary._parser_command(
            work_dir=tmp_path,
            input_path=tmp_path / "input.bin",
            output_path=tmp_path / "output.json",
            document_type="pdf",
            pages=None,
            strategy=None,
            isolation_mode="bubblewrap",
        )


@pytest.mark.asyncio
async def test_text_parser_runs_in_restricted_child_process():
    from cyrenza.vault.parser_boundary import extract_text_isolated

    async def chunks(*args, **kwargs):
        yield b"Lease commencement and annual rent"

    settings = SimpleNamespace(
        vault_parser_timeout_seconds=30,
        vault_parser_memory_mb=1024,
        vault_parser_max_output_mb=10,
    )
    with (
        patch("cyrenza.vault.parser_boundary.get_settings", return_value=settings),
        patch("cyrenza.vault.storage.file_chunk_iterator", chunks),
    ):
        result = await extract_text_isolated(
            "trusted/vault/t1/ws1/f1/lease.txt", "txt", backend="local",
        )

    assert result.text == "Lease commencement and annual rent"
    assert result.extraction_method == "digital"
    assert result.ocr_used is False


@pytest.mark.asyncio
async def test_inline_bytes_use_restricted_child_process():
    from cyrenza.vault.parser_boundary import extract_bytes_isolated

    settings = SimpleNamespace(
        max_file_size_mb=10,
        vault_parser_timeout_seconds=30,
        vault_parser_memory_mb=1024,
        vault_parser_max_output_mb=10,
    )
    with patch("cyrenza.vault.parser_boundary.get_settings", return_value=settings):
        result = await extract_bytes_isolated(
            b"Atlantic Quarter in-place NOI is R42 million.", "txt",
        )

    assert result.text == "Atlantic Quarter in-place NOI is R42 million."
    assert result.extraction_method == "digital"


def test_scanned_documents_receive_a_separate_bounded_parser_budget():
    from cyrenza.vault.parser_boundary import _parser_timeout_seconds

    settings = SimpleNamespace(
        vault_parser_timeout_seconds=120,
        vault_ocr_parser_timeout_seconds=900,
    )
    assert _parser_timeout_seconds(settings, "txt") == 120
    assert _parser_timeout_seconds(settings, "pdf") == 900
    assert _parser_timeout_seconds(settings, "image") == 900


@pytest.mark.asyncio
async def test_native_pdf_reader_fails_closed_in_api_process():
    from cyrenza.vault.reader import VaultReadError, _extract_pdf

    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(VaultReadError, match="parser_boundary"):
            await _extract_pdf(b"untrusted-pdf")


@pytest.mark.asyncio
async def test_parser_rejects_oversized_trusted_object_before_starting_child():
    from cyrenza.vault import parser_boundary

    async def chunks(*args, **kwargs):
        yield b"x" * (1024 * 1024 + 1)

    settings = SimpleNamespace(
        max_file_size_mb=1,
        vault_parser_timeout_seconds=30,
        vault_parser_memory_mb=1024,
        vault_parser_max_output_mb=10,
        vault_parser_isolation_mode="resource",
        vault_parser_require_seccomp=False,
    )
    with (
        patch("cyrenza.vault.parser_boundary.get_settings", return_value=settings),
        patch("cyrenza.vault.storage.file_chunk_iterator", chunks),
        patch("cyrenza.vault.parser_boundary.asyncio.create_subprocess_exec") as spawn,
        pytest.raises(parser_boundary.ParserBoundaryError, match="input limit"),
    ):
        await parser_boundary.extract_text_isolated(
            "trusted/vault/t1/ws1/f1/oversized.pdf", "pdf", backend="local",
        )
    spawn.assert_not_called()


@pytest.mark.asyncio
async def test_pdf_parser_returns_page_state_and_layout_regions():
    import io

    from reportlab.pdfgen import canvas

    from cyrenza.vault.parser_boundary import extract_text_isolated

    buffer = io.BytesIO()
    document = canvas.Canvas(buffer)
    document.drawString(
        72,
        720,
        "Atlantic Quarter lease schedule with commencement, expiry, rent, and escalation terms.",
    )
    document.save()
    payload = buffer.getvalue()

    async def chunks(*args, **kwargs):
        yield payload

    settings = SimpleNamespace(
        vault_parser_timeout_seconds=30,
        vault_parser_memory_mb=1024,
        vault_parser_max_output_mb=10,
    )
    with (
        patch("cyrenza.vault.parser_boundary.get_settings", return_value=settings),
        patch("cyrenza.vault.storage.file_chunk_iterator", chunks),
    ):
        result = await extract_text_isolated(
            "trusted/vault/t1/ws1/f1/lease.pdf", "pdf", backend="local",
        )

    assert len(result.pages) == 1
    assert result.pages[0]["state"] == "native_text"
    assert result.pages[0]["layout_regions"]
    assert len(result.pages[0]["layout_regions"][0]["bbox"]) == 4
