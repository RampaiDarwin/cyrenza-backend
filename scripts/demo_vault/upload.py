"""Vault uploader — auth, folder creation, file upload via the platform API.

Idempotent: existing folders are reused (folder names are unique within a
parent in the dev workspace), and existing files in the same folder with
the same name are replaced (the upload endpoint accepts duplicate names
and creates a new VaultFileRow, so we cleanup before re-upload).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import requests

BASE_URL = "http://localhost:8000"
DEV_EMAIL = "dev@cyrenza.com"
DEV_PASSWORD = "CyrenzaDev2026!"
DEV_WORKSPACE_ID = "dev-workspace"


def login() -> str:
    r = requests.post(
        f"{BASE_URL}/v1/auth/login",
        json={"email": DEV_EMAIL, "password": DEV_PASSWORD},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()["access_token"]


def list_folders(
    token: str, *, workspace_id: str = DEV_WORKSPACE_ID,
) -> list[dict[str, Any]]:
    r = requests.get(
        f"{BASE_URL}/v1/vault/folders",
        params={"workspace_id": workspace_id},
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    )
    r.raise_for_status()
    body = r.json()
    return body if isinstance(body, list) else body.get("folders", [])


def create_folder(
    token: str, name: str, *,
    parent_id: str | None = None,
    workspace_id: str = DEV_WORKSPACE_ID,
) -> str:
    payload = {"name": name, "workspace_id": workspace_id}
    if parent_id:
        payload["parent_id"] = parent_id
    r = requests.post(
        f"{BASE_URL}/v1/vault/folders",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    )
    r.raise_for_status()
    body = r.json()
    return body.get("id") or body["folder_id"]


def ensure_folder(
    token: str, name: str, *,
    parent_id: str | None = None,
    workspace_id: str = DEV_WORKSPACE_ID,
) -> str:
    """Idempotent folder creation."""
    folders = list_folders(token, workspace_id=workspace_id)
    for f in folders:
        if (
            f.get("name") == name
            and (f.get("parent_id") or None) == parent_id
        ):
            return f.get("id") or f["folder_id"]
    return create_folder(
        token, name, parent_id=parent_id, workspace_id=workspace_id,
    )


def list_files_in_folder(
    token: str, folder_id: str, *, workspace_id: str = DEV_WORKSPACE_ID,
) -> list[dict[str, Any]]:
    r = requests.get(
        f"{BASE_URL}/v1/vault/files",
        params={"workspace_id": workspace_id, "folder_id": folder_id},
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    )
    r.raise_for_status()
    body = r.json()
    return body if isinstance(body, list) else body.get("files", [])


def delete_file(
    token: str, file_id: str,
) -> None:
    requests.delete(
        f"{BASE_URL}/v1/vault/files/{file_id}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    )


def upload_file(
    token: str, file_path: Path, folder_id: str, *,
    workspace_id: str = DEV_WORKSPACE_ID,
) -> dict[str, Any]:
    with open(file_path, "rb") as fh:
        files = {"file": (file_path.name, fh, _content_type(file_path))}
        r = requests.post(
            f"{BASE_URL}/v1/vault/upload",
            params={"workspace_id": workspace_id, "folder_id": folder_id},
            headers={"Authorization": f"Bearer {token}"},
            files=files,
            timeout=60,
        )
    r.raise_for_status()
    return r.json()


def _content_type(path: Path) -> str:
    ext = path.suffix.lower()
    return {
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".pdf": "application/pdf",
        ".csv": "text/csv",
        ".txt": "text/plain",
        ".md": "text/markdown",
    }.get(ext, "application/octet-stream")


# Cache a single token across multiple calls to avoid hitting the auth
# rate-limit when uploading several deals in rapid succession.
_CACHED_TOKEN: str | None = None


def _get_token() -> str:
    global _CACHED_TOKEN
    if _CACHED_TOKEN is None:
        _CACHED_TOKEN = login()
    return _CACHED_TOKEN


def upload_deal_flat(
    folder_name: str,
    file_paths: list[Path],
) -> dict[str, Any]:
    """Upload a deal into a single top-level folder under dev-workspace.

    Folder shape: {workspace} / {folder_name}
    e.g.            dev-workspace / Project Triton — Polaris Materials Acquisition

    Single-level structure ensures the folder is visible in the FE's
    workspace-level folder listing (the /v1/vault/folders endpoint only
    surfaces top-level folders, so nested folders never reach the FE).
    """
    token = _get_token()

    # Top-level deal folder (no parent)
    deal_folder_id = ensure_folder(token, folder_name)

    # Cleanup any existing files with the same names so the re-upload is idempotent
    existing = list_files_in_folder(token, deal_folder_id)
    by_name = {
        f.get("name") or f.get("filename"): (f.get("id") or f.get("file_id"))
        for f in existing
    }
    upload_names = {p.name for p in file_paths}
    for name, fid in by_name.items():
        if name in upload_names:
            delete_file(token, fid)

    # Upload
    uploaded = []
    for p in file_paths:
        result = upload_file(token, p, deal_folder_id)
        uploaded.append({
            "file_id": result.get("file_id") or result.get("id"),
            "filename": p.name,
            "size_bytes": p.stat().st_size,
        })
        print(f"  uploaded: {p.name}  ({p.stat().st_size:,} bytes)")

    return {
        "folder_name": folder_name,
        "folder_id": deal_folder_id,
        "files": uploaded,
    }


if __name__ == "__main__":
    print(json.dumps(login()))
