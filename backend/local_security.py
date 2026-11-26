"""Local browser boundary and bounded request buffering before application mutation."""
import asyncio
from ipaddress import ip_address
import os
from pathlib import Path
import shutil
from urllib.parse import urlsplit

from starlette.responses import JSONResponse


LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173",
               "http://localhost:15173", "http://127.0.0.1:15173"}
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_UPLOAD_BYTES = 26 * 1024 * 1024
MAX_DATABASE_BYTES = 512 * 1024 * 1024
MIN_FREE_BYTES = 256 * 1024 * 1024
BODY_SECONDS = 15
SECURITY_HEADERS = {
    "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "x-frame-options": "DENY",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
    "content-security-policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "font-src 'self'; img-src 'self' data: blob:; connect-src 'self' http://localhost:5173 "
        "http://127.0.0.1:5173 ws://localhost:5173 ws://127.0.0.1:5173 "
        "ws://127.0.0.1:15173; frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'",
}
PILOT_SECURITY_HEADERS = {**SECURITY_HEADERS, "content-security-policy":
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
    "img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; "
    "base-uri 'self'; form-action 'self'"}


class LocalSecurity:
    def __init__(self, app, database_path=None):
        self.app = app
        self.active = 0
        self.database_path = Path(database_path) if database_path else None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        async def protected_send(message):
            if message["type"] == "http.response.start":
                policy = PILOT_SECURITY_HEADERS if os.environ.get("WPA_BUSINESS_PILOT") == "1" else SECURITY_HEADERS
                message["headers"] = [*message["headers"], *[(key.encode(), value.encode()) for key, value in policy.items()]]
            await send(message)

        async def reject(status, message):
            await JSONResponse({"detail": message}, status_code=status)(scope, receive, protected_send)

        peer = scope.get("client")
        local_peer = peer == ("testclient", 50000)  # In-process Starlette test transport only.
        if peer and not local_peer:
            try:
                address = ip_address(peer[0])
                local_peer = address.is_loopback or bool(getattr(address, "ipv4_mapped", None)
                                                         and address.ipv4_mapped.is_loopback)
            except ValueError:
                pass
        if not local_peer:
            return await reject(403, "The planner accepts only direct loopback connections. Shared deployment is unsupported.")

        headers = {}
        single = {"host", "origin", "content-length", "content-type", "sec-fetch-site", "transfer-encoding"}
        for key, value in scope["headers"]:
            name = key.decode("latin1").lower()
            if name in single and name in headers:
                return await reject(400, "Ambiguous request headers are not supported.")
            headers[name] = value.decode("latin1")
        if "transfer-encoding" in headers and "content-length" in headers:
            return await reject(400, "Conflicting request framing is not supported.")

        try:
            authority = urlsplit("http://" + headers.get("host", ""))
            local_test_transport = scope.get("client") == ("testclient", 50000) and authority.hostname == "testserver"
            host_ok = ((authority.hostname in LOOPBACK_HOSTS or local_test_transport) and authority.username is None and authority.password is None
                       and not authority.path and not authority.query and not authority.fragment)
            authority.port
        except ValueError:
            host_ok = False
        if not host_ok:
            return await reject(400, "Use a loopback hostname for the local planner.")
        api = scope["path"].startswith("/api/")
        origin = headers.get("origin")
        origins = {scope.get("scheme", "http") + "://" + headers.get("host", "")}
        if os.environ.get("WPA_BUSINESS_PILOT") != "1":
            origins |= DEV_ORIGINS
        if api and ((origin and origin not in origins)
                    or headers.get("sec-fetch-site") == "cross-site"):
            return await reject(403, "This browser origin cannot access the local planner.")
        if api and scope["method"] in {"POST", "PUT", "PATCH"} and self.database_path:
            try:
                paths = [Path(str(self.database_path) + suffix) for suffix in ("", "-wal", "-shm")]
                used = 0
                for path in paths:
                    try:
                        used += path.stat().st_size
                    except FileNotFoundError:
                        continue
                free = shutil.disk_usage(self.database_path.parent).free
            except OSError:
                return await reject(503, "Local storage is unavailable.")
            if used >= MAX_DATABASE_BYTES or free < MIN_FREE_BYTES:
                return await reject(507, "Local storage needs attention. Remove obsolete workspaces or free disk space before continuing.")
        if self.active >= 16:
            return await reject(429, "The local planner is busy. Retry after current requests finish.")
        self.active += 1
        try:
            body = bytearray()
            buffered = api and scope["method"] in {"POST", "PUT", "PATCH", "DELETE"}
            if buffered:
                content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
                limit = MAX_UPLOAD_BYTES if content_type == "multipart/form-data" else MAX_JSON_BYTES
                try:
                    length = int(headers.get("content-length", "0"))
                except ValueError:
                    return await reject(400, "Invalid request length.")
                if length < 0 or length > limit:
                    return await reject(413, "Request exceeds the local size limit.")
                deadline = asyncio.get_running_loop().time() + BODY_SECONDS
                try:
                    while True:
                        remaining = deadline - asyncio.get_running_loop().time()
                        if remaining <= 0:
                            raise TimeoutError
                        message = await asyncio.wait_for(receive(), timeout=remaining)
                        if message["type"] == "http.disconnect":
                            return
                        body.extend(message.get("body", b""))
                        if len(body) > limit:
                            return await reject(413, "Request exceeds the local size limit.")
                        if not message.get("more_body"):
                            break
                except TimeoutError:
                    return await reject(408, "Request body timed out.")
                if body and content_type not in {"application/json", "multipart/form-data"}:
                    return await reject(415, "Use JSON or a supported multipart upload.")
            delivered = False

            async def bounded_receive():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            await self.app(scope, bounded_receive if buffered else receive, protected_send)
        finally:
            self.active -= 1
