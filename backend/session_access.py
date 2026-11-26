"""Local bearer-cookie sessions. Only token digests are retained on disk."""
from hashlib import sha256
import os
from secrets import token_urlsafe
from time import time

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse

from backend.audit_trail import local_actor

COOKIE = "wpa_session"
SESSION_SECONDS = 180 * 86400


def digest(secret):
    return sha256(secret.encode()).hexdigest()


class SessionAccess:
    def __init__(self, store):
        self.store = store

    async def middleware(self, request: Request, call_next):
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        token = request.cookies.get(COOKIE) or ""
        session_id = digest(token)
        starts_session = request.method == "POST" and request.url.path in {
            "/api/workspaces", "/api/mappings", "/api/workspace-access/claim", "/api/chat",
        }
        if os.environ.get("WPA_BUSINESS_PILOT") == "1":
            starts_session = request.method == "POST" and request.url.path == "/api/workspaces"
        known = bool(token) and self.store.one("SELECT 1 FROM sessions WHERE id=? AND expires>?", (session_id, time()))
        if not known:
            token = token_urlsafe(32)
            session_id = digest(token)
            if starts_session:
                with self.store.transaction() as db:
                    db.execute("INSERT INTO sessions VALUES(?,?)", (session_id, time() + SESSION_SECONDS))
        request.state.session_token = session_id
        parts = request.url.path.strip("/").split("/")
        if parts[:4] == ["api", "operations", "v1", "workspaces"] and len(parts) > 4:
            if not self.allows(session_id, parts[4]):
                return JSONResponse(status_code=404, content={"detail": "Unknown workspace."}, headers={"Cache-Control": "no-store"})
        with local_actor(session_id):
            response = await call_next(request)
        if not known and starts_session:
            response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="lax",
                                secure=request.url.scheme == "https")
        if len(parts) > 1 and parts[1] != "health":
            response.headers["Cache-Control"] = "no-store"
        return response

    def add(self, token, workspace):
        with self.store.transaction() as db:
            db.execute("INSERT OR IGNORE INTO grants VALUES(?,?)", (token, workspace))

    def allows(self, token, workspace):
        return self.store.one("SELECT 1 FROM grants WHERE session_id=? AND workspace_id=?", (token, workspace)) is not None

    def require(self, token, workspace):
        if not self.allows(token, workspace):
            raise HTTPException(404, "Unknown workspace.")

    def create_transfer(self, token, workspace):
        code = token_urlsafe(32)
        with self.store.transaction() as db:
            self.require(token, workspace)
            db.execute("DELETE FROM transfers WHERE expires<=?", (time(),))
            db.execute("INSERT INTO transfers VALUES(?,?,?)", (digest(code), workspace, time() + 600))
        return code

    def claim(self, token, workspace, code):
        with self.store.transaction() as db:
            if not db.execute("DELETE FROM transfers WHERE code=? AND workspace_id=? AND expires>?",
                              (digest(code), workspace, time())).rowcount:
                raise HTTPException(404, "The workspace transfer has expired or already been used.")
            self.add(token, workspace)


def actor(request: Request) -> str:
    return request.state.session_token
