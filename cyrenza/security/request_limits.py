"""Bound request bytes before JSON/form decoding; leave responses streaming."""
from __future__ import annotations

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class RequestBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, *, json_limit: int, multipart_limit: int):
        if json_limit <= 0 or multipart_limit <= 0:
            raise ValueError("Request body limits must be positive")
        self.app, self.json_limit, self.multipart_limit = app, json_limit, multipart_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = list(scope.get("headers", []))
        content_type = next((v for k,v in headers if k.lower()==b"content-type"), b"").lower()
        upload_path = str(scope.get("path", "")).rstrip("/") in {
            "/v1/vault/upload", "/v1/vault/upload/bulk", "/v1/vault/upload/folder",
        }
        limit = self.multipart_limit if upload_path and content_type.startswith(b"multipart/form-data") else self.json_limit
        lengths = [v for k,v in headers if k.lower()==b"content-length"]
        if lengths:
            try:
                if len(lengths)!=1 or not lengths[0].isdigit():
                    raise ValueError
                length = int(lengths[0])
            except ValueError:
                await JSONResponse({"detail":"Invalid request length"},status_code=400)(scope,receive,send)
                return
            if length>limit:
                await JSONResponse({"detail":"Request body exceeds the size limit"},status_code=413)(scope,receive,send)
                return
        consumed = 0
        response_started = False
        json_body = not content_type or content_type.split(b";",1)[0].strip().endswith((b"/json",b"+json"))
        nesting = 0
        in_string = escaped = False

        async def bounded_receive() -> Message:
            nonlocal consumed,nesting,in_string,escaped
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body",b""))
                if consumed>limit:
                    raise HTTPException(413,"Request body exceeds the size limit")
                if json_body:
                    for byte in message.get("body",b""):
                        if in_string:
                            if escaped:
                                escaped=False
                            elif byte==92:
                                escaped=True
                            elif byte==34:
                                in_string=False
                        elif byte==34:
                            in_string=True
                        elif byte in (91,123):
                            nesting+=1
                            if nesting>64:
                                raise HTTPException(413,"Request structure is too deeply nested")
                        elif byte in (93,125):
                            nesting-=1
            return message

        async def track_send(message: Message) -> None:
            nonlocal response_started
            if message["type"]=="http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope,bounded_receive,track_send)
        except HTTPException as exc:
            if exc.status_code != 413 or response_started:
                raise
            await JSONResponse({"detail":exc.detail},status_code=413)(scope,receive,send)
