"""Local redacted credential checks for Git history, release files and evidence.

This checker emits locations and credential categories only. It never emits a
matched value or source excerpt. Pattern coverage cannot establish key validity.
"""

from argparse import ArgumentParser
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
MAX_FILE = 64 * 1024 * 1024
MAX_ARCHIVE = 128 * 1024 * 1024
MAX_DEPTH = 4
PATTERNS = (
    ("private_key", rb"-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----"),
    ("github_token", rb"\b(?:gh[pousr]_[A-Za-z0-9]{35,}|github_pat_[A-Za-z0-9_]{40,})\b"),
    ("google_api_key", rb"\bAIza[A-Za-z0-9_-]{35}\b"),
    ("aws_access_key", rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    ("slack_token", rb"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    ("stripe_live_key", rb"\b(?:sk|rk)_live_[A-Za-z0-9]{20,}\b"),
    ("openai_or_anthropic_key", rb"\bsk-(?:proj-|ant-[A-Za-z0-9_-]*-)?[A-Za-z0-9_-]{32,}\b"),
    ("database_password_uri", rb"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s:/]{1,100}:[^\s/@]{8,}@"),
    ("credential_assignment", rb"(?i)\b(?:api[_-]?key|access[_-]?token|secret[_-]?key|client[_-]?secret|password)\b[\"']?\s*[:=]\s*[\"']([A-Za-z0-9_+./=-]{20,})[\"']"),
)
COMPILED = tuple((name, re.compile(pattern)) for name, pattern in PATTERNS)
PLACEHOLDER = re.compile(rb"(?i)(?:example|placeholder|dummy|canary|synthetic|not.?a.?real|redacted|your[_-]|test[_-]|fake)")


def scan_text(data):
    findings = []
    for category, pattern in COMPILED:
        for match in pattern.finditer(data):
            # Fixture markers are still findings in the full audit. The flag only
            # helps a reviewer classify them without copying the secret text.
            start = data.rfind(b"\n", 0, match.start()) + 1
            end = data.find(b"\n", match.end())
            line = data[start:end if end >= 0 else len(data)]
            findings.append({"category": category, "line": data.count(b"\n", 0, match.start()) + 1,
                             "fixture_marker": bool(PLACEHOLDER.search(line))})
    return findings


def scan_content(data, location, *, depth=0):
    archive_content = data.startswith(b"PK\x03\x04")
    findings = [] if archive_content else [{"location": location, **finding} for finding in scan_text(data)]
    limits = []
    entries = 1
    if archive_content:
        if depth >= MAX_DEPTH:
            return findings, [{"location": location, "reason": "archive_depth"}], entries
        try:
            with ZipFile(BytesIO(data)) as archive:
                if sum(item.file_size for item in archive.infolist()) > MAX_ARCHIVE:
                    return findings, [{"location": location, "reason": "archive_size"}], entries
                for item in archive.infolist():
                    if item.is_dir():
                        continue
                    member = location + "!" + item.filename
                    if item.flag_bits & 1 or item.file_size > MAX_FILE:
                        limits.append({"location": member, "reason": "encrypted_or_large_member"})
                        continue
                    nested, skipped, count = scan_content(archive.read(item), member, depth=depth + 1)
                    findings.extend(nested)
                    limits.extend(skipped)
                    entries += count
        except (BadZipFile, RuntimeError, ValueError, NotImplementedError):
            limits.append({"location": location, "reason": "archive_unreadable"})
    return findings, limits, entries


def assert_release_content(name, data):
    """Stop release creation on every candidate, including marked test keys."""
    findings, limits, _ = scan_content(data, name)
    if findings or limits:
        categories = sorted({finding["category"] for finding in findings})
        raise ValueError(f"Credential review required for {name!r}: categories={categories}, scan_limits={len(limits)}.")


def scan_git():
    objects = subprocess.check_output(["git", "rev-list", "--objects", "--all"], cwd=ROOT).splitlines()
    references = subprocess.check_output(["git", "for-each-ref", "--format=%(refname)"], cwd=ROOT).decode().splitlines()
    process = subprocess.Popen(["git", "cat-file", "--batch"], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    findings, limits, count, total = [], [], 0, 0
    try:
        for row in objects:
            object_id, _, name = row.partition(b" ")
            process.stdin.write(object_id + b"\n")
            process.stdin.flush()
            header = process.stdout.readline().split()
            size = int(header[2])
            data = process.stdout.read(size)
            process.stdout.read(1)
            if header[1] != b"blob":
                continue
            count += 1
            total += size
            location = "git:" + object_id.decode() + ":" + name.decode(errors="replace")
            if size > MAX_FILE:
                limits.append({"location": location, "reason": "large_blob"})
                continue
            found, skipped, _ = scan_content(data, location)
            findings.extend(found)
            limits.extend(skipped)
    finally:
        process.stdin.close()
        process.wait()
    return {"references": references, "blobs": count, "bytes": total, "findings": findings, "limits": limits}


def scan_paths(paths):
    findings, limits, count, total, entries = [], [], 0, 0, 0
    seen = set()
    for root in paths:
        candidates = root.rglob("*") if root.is_dir() else [root]
        for path in candidates:
            if path.is_symlink() or not path.is_file():
                continue
            if path in seen or {".git", ".venv", "node_modules", ".pytest_cache", "__pycache__"} & set(path.parts):
                continue
            seen.add(path)
            size = path.stat().st_size
            count += 1
            total += size
            location = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)
            if size > MAX_FILE:
                limits.append({"location": location, "reason": "large_file"})
                continue
            found, skipped, members = scan_content(path.read_bytes(), location)
            findings.extend(found)
            limits.extend(skipped)
            entries += members
    return {"files": count, "bytes": total, "including_archive_entries": entries,
            "findings": findings, "limits": limits}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--path", action="append", type=Path, default=[])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = {"method": "local patterns and compressed-member inspection; values and excerpts omitted"}
    if args.history:
        result["git"] = scan_git()
    if args.path:
        result["paths"] = scan_paths([path.resolve() for path in args.path])
    result["summary"] = {name: {"findings": len(part["findings"]), "limits": len(part["limits"]),
                                 "categories": dict(Counter(row["category"] for row in part["findings"]))}
                         for name, part in result.items() if name in {"git", "paths"}}
    content = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(content, encoding="utf-8")
    print(json.dumps(result["summary"], indent=2))
    return int(any(part["findings"] for name, part in result.items() if name in {"git", "paths"}))


if __name__ == "__main__":
    raise SystemExit(main())
