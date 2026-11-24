"""Session-scoped access to the local planner and explicit handoffs to a browser."""

from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse

COOKIE = "wpa_session"


class SessionAccess:
    def __init__(self):
        self.sessions: dict[str, set[str]] = {}
        self.transfers: dict[str, tuple[str, float]] = {}
        self.lock = Lock()

    async def middleware(self, request: Request, call_next):
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        token = request.cookies.get(COOKIE)
        starts_session = request.method == "POST" and request.url.path in {
            "/api/workspaces", "/api/mappings", "/api/workspace-access/claim", "/api/chat",
        }
        with self.lock:
            known = token in self.sessions
            if not known:
                token = token_urlsafe(32)
                if starts_session:
                    self.sessions[token] = set()
        request.state.session_token = token
        parts = request.url.path.strip("/").split("/")
        if parts[:4] == ["api", "operations", "v1", "workspaces"] and len(parts) > 4:
            if not self.allows(token, parts[4]):
                return JSONResponse(status_code=404, content={"detail": "Unknown workspace."})
        response = await call_next(request)
        if not known and starts_session:
            response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=request.url.scheme == "https")
        if len(parts) > 1 and parts[1] != "health":
            response.headers["Cache-Control"] = "no-store"
        return response

    def add(self, token, workspace):
        with self.lock:
            self.sessions[token].add(workspace)

    def allows(self, token, workspace):
        with self.lock:
            return workspace in self.sessions.get(token, ())

    def require(self, token, workspace):
        if not self.allows(token, workspace):
            raise HTTPException(404, "Unknown workspace.")

    def create_transfer(self, token, workspace):
        self.require(token, workspace)
        now = monotonic()
        code = token_urlsafe(32)
        with self.lock:
            self.transfers = {key: value for key, value in self.transfers.items() if value[1] > now}
            self.transfers[code] = (workspace, now + 600)
        return code

    def claim(self, token, workspace, code):
        with self.lock:
            grant = self.transfers.get(code)
            if grant is None or grant[0] != workspace or grant[1] <= monotonic():
                raise HTTPException(404, "The workspace transfer has expired or already been used.")
            del self.transfers[code]
            self.sessions[token].add(workspace)


def actor(request: Request) -> str:
    return request.state.session_token
