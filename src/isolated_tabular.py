"""Parent supervision and primitive JSON decoding for the file-parser process."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
import stat


PARSER_SECONDS = 20
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
PARSER_SLOTS = BoundedSemaphore(2)
WORKER = Path(__file__).with_name("tabular_worker.py")


def unique_json_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("The file parser returned repeated JSON fields.")
        value[key] = item
    return value


def decode_cell(value, *, text_limit=None):
    if text_limit is None:
        from tabular_input import MAX_CSV_FIELD_CHARS
        text_limit = MAX_CSV_FIELD_CHARS
    if isinstance(value, str) and len(value) > text_limit:
        raise ValueError("The file parser returned an oversized text cell.")
    if type(value) is int and (value.bit_length() > 1024 or abs(value) > sys.float_info.max):
        raise ValueError("The file parser returned an out-of-range integer cell.")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("The file parser returned a nonfinite cell.")
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if not isinstance(value, dict) or set(value) != {"type", "value"}:
        raise ValueError("The file parser returned an invalid cell.")
    decoders = {"datetime": datetime.fromisoformat, "date": date.fromisoformat,
                "time": time.fromisoformat, "timedelta": lambda seconds: timedelta(seconds=seconds)}
    kind, encoded = value["type"], value["value"]
    if not isinstance(kind, str) or kind not in decoders:
        raise ValueError("The file parser returned an unsupported cell type.")
    if kind == "timedelta":
        if type(encoded) not in {int, float} or (isinstance(encoded, float) and not math.isfinite(encoded)):
            raise ValueError("The file parser returned an invalid duration cell.")
    elif not isinstance(encoded, str) or len(encoded) > 64:
        raise ValueError("The file parser returned an invalid date/time cell.")
    try:
        decoded = decoders[kind](encoded)
        if kind != "timedelta" and decoded.isoformat() != encoded:
            raise ValueError("Date/time cells must use the canonical worker representation.")
        return decoded
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("The file parser returned an invalid typed cell.") from error


def worker_environment(directory):
    return {"PATH": os.defpath, "HOME": str(directory), "TEMP": str(directory), "TMP": str(directory),
            "TMPDIR": str(directory), "PYTHONUTF8": "1", "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1"}


def parse_isolated(name, content, *, sheet, content_type):
    if not PARSER_SLOTS.acquire(blocking=False):
        raise ValueError("Two file parsers are already active. Retry after an import finishes.")
    try:
        with TemporaryDirectory(prefix="workforce-parser-") as temporary:
            directory = Path(temporary)
            if os.name == "posix":
                directory.chmod(0o700)
            for filename, data in (("input.bin", content), ("request.json", json.dumps({
                    "name": name, "sheet": sheet, "content_type": content_type}).encode("utf-8"))):
                descriptor = os.open(directory / filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "wb") as output:
                    output.write(data)
            try:
                process = subprocess.Popen([sys.executable, "-I", "-B", str(WORKER)], cwd=directory,
                                           env=worker_environment(directory), stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
            except OSError as error:
                raise ValueError("The isolated file parser could not start. Retry the import.") from error
            try:
                process.wait(timeout=PARSER_SECONDS)
            except subprocess.TimeoutExpired as error:
                process.kill()
                process.wait()
                raise ValueError("File parsing timed out. Use a smaller values-only export.") from error
            output_path = directory / "output.json"
            if process.returncode != 0 or not output_path.exists():
                raise ValueError("The isolated file parser stopped before a validated result was ready.")
            metadata = output_path.lstat()
            if not stat.S_ISREG(metadata.st_mode):
                raise ValueError("The isolated file parser returned an unsafe output file.")
            if metadata.st_size > MAX_OUTPUT_BYTES:
                raise ValueError("Normalized file output exceeds the 64 MiB limit.")
            try:
                descriptor = os.open(output_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                with os.fdopen(descriptor, "rb") as output:
                    body = output.read(MAX_OUTPUT_BYTES + 1)
                if len(body) > MAX_OUTPUT_BYTES:
                    raise ValueError("Normalized file output exceeds the 64 MiB limit.")
                response = json.loads(body, object_pairs_hook=unique_json_object)
            except (ValueError, UnicodeError, RecursionError, OSError) as error:
                raise ValueError("The isolated file parser returned an invalid result.") from error
            if not isinstance(response, dict) or type(response.get("ok")) is not bool:
                raise ValueError("The isolated file parser returned an invalid result.")
            if not response["ok"]:
                raise ValueError(str(response.get("message", "The file parser rejected this export."))[:300])
            return validated_response(response, source_format=Path(name).suffix.lower())
    finally:
        PARSER_SLOTS.release()


def validated_response(response, *, source_format=None):
    from tabular_input import MAX_COLUMNS, MAX_ROWS, MAX_CELLS, MAX_SHEETS, MAX_CSV_FIELD_CHARS, MAX_XLSX_TEXT_CHARS

    headers, rows, sheets, selected = (response.get(key) for key in ("columns", "rows", "sheets", "selected"))
    if (not isinstance(headers, list) or not headers or len(headers) > MAX_COLUMNS
            or any(not isinstance(header, str) or not header.strip() or len(header) > 255 for header in headers)
            or len(set(headers)) != len(headers) or not isinstance(rows, list) or len(rows) + 1 > MAX_ROWS
            or (len(rows) + 1) * len(headers) > MAX_CELLS
            or not isinstance(sheets, list) or len(sheets) > MAX_SHEETS
            or any(not isinstance(sheet, str) or not sheet or len(sheet) > 31 for sheet in sheets)
            or len(set(sheets)) != len(sheets)
            or (selected is not None and selected not in sheets)):
        raise ValueError("The file parser returned an invalid table shape.")
    if ((source_format == ".xlsx" and (not sheets or not isinstance(selected, str)))
            or (source_format == ".csv" and (sheets or selected is not None))):
        raise ValueError("The file parser returned inconsistent worksheet metadata.")
    text_limit = MAX_XLSX_TEXT_CHARS if source_format == ".xlsx" or (source_format is None and sheets) else MAX_CSV_FIELD_CHARS
    decoded = []
    for row in rows:
        if not isinstance(row, list) or len(row) != len(headers):
            raise ValueError("The file parser returned an invalid row.")
        decoded.append([decode_cell(cell, text_limit=text_limit) for cell in row])
    return headers, decoded, sheets, selected
