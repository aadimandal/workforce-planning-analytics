"""Create and verify a source-only teammate package from a committed candidate."""

from argparse import ArgumentParser
import csv
from hashlib import sha256
from io import BytesIO
from io import StringIO
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from examples.security_secret_scan import assert_release_content


ROOT = Path(__file__).resolve().parents[1]
STUDY = "34e154f97c093e9e3584442ad750d89c58b57f55"
MANIFEST = "TEAM-CANDIDATE.json"
FIXTURES = ("configuration.json", "studio.csv", "studio-roster.csv", "studio-availability.csv")
PILOT_FIXTURES = ("studio-pilot-roster.csv", "studio-pilot-availability.csv")
SOURCE = (".env.example", ".gitignore", "README.md", "requirements.txt", "start.ps1", "Start Planner.bat", "backend", "frontend", "src", "tests",
          "examples", "configs", "data", "docs", "reports/edelman-external-validation",
          "reports/workforce-ai-security-and-privacy",
          "reports/workforce-ai-release-assurance",
          "reports/workforce-ai-zero-trust-assurance",
          "reports/edelman-evidence-first-decision-studio", "reports/edelman-breakthrough",
          "reports/edelman-competition-validation")
UNSHIPPED = {"node_modules", "dist", ".git", ".github", ".env", "outputs", "__pycache__", ".venv"}
SAMPLE_DATA = {".gitkeep", "README.md", "sample/attendance_sample.csv", "sample/coffee_shop_sales.xlsx",
               "sample/payroll_monthly_sample.csv", "sample/revenue_sample.csv", "sample/session_detail_source.csv",
               "sample/shifts_sample.csv", "sample/shifts_tasked_sample.csv", "sample/synthetic_demand_16_weeks.csv"}
SECRET = re.compile(rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|\bgh[pousr]_[A-Za-z0-9]{35,}|\bgithub_pat_[A-Za-z0-9_]{40,}")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def audit(name, contents):
    path = PurePosixPath(name)
    if (path.is_absolute() or ".." in path.parts or "\\" in name or set(path.parts) & UNSHIPPED
            or path.suffix in {".db", ".db-wal", ".sqlite", ".sqlite3", ".zip", ".gguf", ".exe", ".pyc"}):
        raise ValueError(f"Unexpected package entry {name!r}.")
    if path.parts[0] == "data" and path.relative_to("data").as_posix() not in SAMPLE_DATA:
        raise ValueError(f"Data outside the known synthetic sample list: {name!r}.")
    if path.parts[0] == "team-fixtures" and name not in {f"team-fixtures/{file}" for file in (*FIXTURES, *PILOT_FIXTURES)}:
        raise ValueError(f"Unexpected fixture entry {name!r}.")
    if path.suffix not in {".xlsx", ".png"} and SECRET.search(contents):
        raise ValueError(f"Possible credential material in {name!r}.")
    assert_release_content(name, contents)


def pilot_workforce_fixtures(roster, availability):
    """Derive deterministic opaque labels from the fixed fictional studio case."""
    employees = list(csv.DictReader(StringIO(roster.decode("utf-8"))))
    codes = {identifier: f"worker-{index:02d}" for index, identifier in enumerate(
        sorted(row["worker_id"] for row in employees), 1)}
    tables = [employees, list(csv.DictReader(StringIO(availability.decode("utf-8"))))]
    outputs = {}
    for name, rows in zip(PILOT_FIXTURES, tables):
        output = StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            row = {**row, "worker_id": codes[row["worker_id"]]}
            if "display_name" in row:
                row["display_name"] = row["worker_id"]
            writer.writerow(row)
        outputs[name] = output.getvalue().encode("utf-8")
    return outputs, codes


def create(output):
    if git("status", "--porcelain=v1"):
        raise ValueError("Commit the candidate before packaging.")
    sha = git("rev-parse", "HEAD").decode().strip()
    contents = {}
    with tarfile.open(fileobj=BytesIO(git("archive", "--format=tar", sha, *SOURCE))) as archive:
        for entry in archive:
            if entry.isdir():
                continue
            if not entry.isfile():
                raise ValueError(f"Unexpected source entry type for {entry.name!r}.")
            contents[entry.name] = archive.extractfile(entry).read()
    with TemporaryDirectory(prefix="edelman-team-fixtures-") as directory:
        subprocess.run([sys.executable, "-m", "examples.edelman_grand_workflow", "--fixtures", "--out", directory],
                       cwd=ROOT, check=True, env={**os.environ, "PYTHONPATH": str(ROOT / "src"),
                                                    "WPA_CHAT_PROVIDER": "disabled", "WPA_GEMINI_ENABLED": "0"})
        for file in FIXTURES:
            contents[f"team-fixtures/{file}"] = (Path(directory) / file).read_bytes()
        pilot_files, _ = pilot_workforce_fixtures(contents["team-fixtures/studio-roster.csv"],
                                                contents["team-fixtures/studio-availability.csv"])
        for name, data in pilot_files.items():
            contents[f"team-fixtures/{name}"] = data
    for name, data in contents.items():
        audit(name, data)
    manifest = {"candidate_sha": sha, "candidate_branch": git("branch", "--show-current").decode().strip(),
                "frozen_study_sha": STUDY, "profile": "model-disabled local Decision Studio",
                "business_pilot": {"activation": "WPA_BUSINESS_PILOT=1", "scope": "canonical_role_and_named_shadow_v1",
                                   "human_and_platform_acceptance": "required; not certified by this package"},
                "sha256_by_file": {name: sha256(data).hexdigest() for name, data in sorted(contents.items())}}
    contents[MANIFEST] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"workforce-ai-team-{sha[:12]}.zip"
    with ZipFile(target, "w") as archive:
        for name, data in sorted(contents.items()):
            entry = ZipInfo(name)
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
    digest = sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii")
    return target


def verify(path):
    digest = sha256(path.read_bytes()).hexdigest()
    with ZipFile(path) as archive:
        manifest = json.loads(archive.read(MANIFEST))
        files = manifest["sha256_by_file"]
        if set(archive.namelist()) != {*files, MANIFEST} or len(archive.namelist()) != len(files) + 1:
            raise ValueError("ZIP entries disagree with the manifest.")
        if manifest["frozen_study_sha"] != STUDY or not re.fullmatch("[a-f0-9]{40}", manifest["candidate_sha"]):
            raise ValueError("The candidate and frozen study identifiers must be exact Git SHAs.")
        for name, expected in files.items():
            data = archive.read(name)
            audit(name, data)
            if sha256(data).hexdigest() != expected:
                raise ValueError(f"A file checksum does not match: {name!r}.")
    return {"candidate_sha": manifest["candidate_sha"], "frozen_study_sha": STUDY, "files_verified": len(files),
            "archive_sha256": digest, "file": str(path)}


def main():
    parser = ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output-dir", type=Path)
    action.add_argument("--verify", type=Path)
    args = parser.parse_args()
    target = create(args.output_dir) if args.output_dir else args.verify
    print(json.dumps(verify(target), indent=2))


if __name__ == "__main__":
    main()
