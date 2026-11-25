"""Opt-in manifest for the local comparative study interface."""
import os
from functools import lru_cache
from hashlib import sha256
from ipaddress import ip_address
from pathlib import Path
import re

from fastapi import FastAPI, HTTPException, Request


@lru_cache(maxsize=1)
def source_fingerprint() -> str:
    root = Path(__file__).resolve().parents[1]
    directories = (root / "backend", root / "src", root / "frontend/src")
    paths = [path for directory in directories for path in directory.rglob("*")
             if path.is_file() and path.suffix in {".py", ".tsx", ".ts", ".css", ".json"}]
    paths.extend((root / "requirements.txt", root / "backend/requirements.txt", root / "frontend/package-lock.json"))
    identity = sha256()
    for path in sorted(paths):
        identity.update(path.relative_to(root).as_posix().encode() + b"\0" + sha256(path.read_bytes()).digest())
    return identity.hexdigest()


def study_manifest(host: str | None, settings=os.environ) -> dict:
    mode = settings.get("WPA_STUDY_MODE", "")
    try:
        local = ip_address(host or "").is_loopback
    except ValueError:
        local = False
    if mode not in {"rehearsal", "approved"} or not local:
        raise HTTPException(404, "The controlled study is unavailable.")
    release = settings.get("WPA_STUDY_RELEASE_SHA", "")
    if mode == "approved" and not re.fullmatch(r"[a-f0-9]{40}", release):
        raise HTTPException(409, "Pin the approved study release to its full Git commit.")
    return {"mode": mode, "release_commit": release or None, "source_fingerprint": source_fingerprint(),
            "protocol": "same-optimizer-v1"}


def install_study_mode(app: FastAPI) -> None:
    @app.get("/api/research/study")
    def manifest(request: Request):
        return study_manifest(request.client.host if request.client else None)
