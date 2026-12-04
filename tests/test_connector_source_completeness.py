"""Provider omissions must not become successful, cursor-advancing imports."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from cyrenza.connectors.drive import google_drive, onedrive
from cyrenza.connectors.email import gmail, outlook

PROVIDERS = [
    (google_drive, google_drive.GoogleDriveConnector, "_fetch_files", "file:missing"),
    (onedrive, onedrive.OneDriveConnector, "_fetch_files", "file:missing"),
    (gmail, gmail.GmailConnector, "_fetch_messages", "message:missing"),
    (outlook, outlook.OutlookConnector, "_fetch_messages", "message:missing"),
]


def transport(monkeypatch, respond):
    client_class = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_class(
        transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr("cyrenza.connectors.runtime_credentials.get_decrypted_credentials",
        AsyncMock(return_value={"access_token": "controlled-token"}))
    monkeypatch.setattr("cyrenza.connectors.http.validate_external_url", lambda _: None)


@pytest.mark.asyncio
@pytest.mark.parametrize("module,provider,method,resource", PROVIDERS)
@pytest.mark.parametrize("status", [403, 404, 429, 503])
async def test_selected_source_failure_is_not_successful_empty_import(monkeypatch, module, provider, method, resource, status):
    transport(monkeypatch, lambda request: httpx.Response(status, json={}))
    with pytest.raises(ValueError, match="could not be read"):
        _ = [item async for item in getattr(provider(), method)(SimpleNamespace(), resource_ids=[resource])]


@pytest.mark.asyncio
@pytest.mark.parametrize("module,provider,method,resource", PROVIDERS)
async def test_incomplete_listing_cannot_silently_stop_at_page_limit(monkeypatch, module, provider, method, resource):
    limit = "_DRIVE_MAX_PAGES" if module is google_drive else "_GMAIL_MAX_PAGES" if module is gmail else "_GRAPH_MAX_PAGES"
    monkeypatch.setattr(module, limit, 1)
    transport(monkeypatch, lambda request: httpx.Response(200, json={
        "files": [], "messages": [], "value": [], "nextPageToken": "more",
        "@odata.nextLink": "https://graph.microsoft.com/v1.0/me/messages?next=controlled",
    }))
    with pytest.raises(ValueError, match="page limit reached"):
        _ = [item async for item in getattr(provider(), method)(SimpleNamespace())]


@pytest.mark.asyncio
@pytest.mark.parametrize("module,provider,method,resource", PROVIDERS)
async def test_genuinely_empty_source_is_allowed(monkeypatch, module, provider, method, resource):
    transport(monkeypatch, lambda request: httpx.Response(200, json={"files": [], "messages": [], "value": []}))
    assert [item async for item in getattr(provider(), method)(SimpleNamespace())] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", [google_drive.GoogleDriveConnector, onedrive.OneDriveConnector])
async def test_file_download_failure_is_not_discarded(monkeypatch, provider):
    def respond(request):
        if request.url.params.get("alt") == "media" or request.url.path.endswith("/content"):
            return httpx.Response(503)
        raw = {"id": "file-1", "name": "terms.txt", "mimeType": "text/plain", "size": 20,
               "file": {"mimeType": "text/plain"}}
        return httpx.Response(200, json={"files": [raw], "value": [raw]})
    transport(monkeypatch, respond)
    with pytest.raises(ValueError, match="could not be downloaded"):
        _ = [item async for item in provider()._fetch_files(SimpleNamespace())]


@pytest.mark.asyncio
async def test_message_download_failure_is_not_discarded(monkeypatch):
    transport(monkeypatch, lambda request: httpx.Response(200, json={"messages": [{"id": "message-1"}]})
        if request.url.path.endswith("/messages") else httpx.Response(503))
    with pytest.raises(ValueError, match="could not be read"):
        _ = [item async for item in gmail.GmailConnector()._fetch_messages(SimpleNamespace())]


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", [google_drive.GoogleDriveConnector, onedrive.OneDriveConnector])
async def test_oversized_source_is_explicit_not_silently_skipped(provider):
    kwargs = {"client": AsyncMock(), "headers": {},
        "raw": {"id": "large", "name": "large.pdf", "size": 2**40, "mimeType": "application/pdf"}}
    if provider is onedrive.OneDriveConnector:
        kwargs.update(folder_path="", since=None)
    with pytest.raises(ValueError, match="size limit"):
        await provider()._fetch_one_file(**kwargs)
    kwargs["client"].get.assert_not_awaited()
