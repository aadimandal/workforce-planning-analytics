"""Child-process protocol for bounded values-only business file parsing."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
import json
import math
import mimetypes
import os
from pathlib import Path
import socket
import sys


MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MEMORY_BYTES = 1536 * 1024 * 1024
CPU_SECONDS = 12


def install_limits(directory):
    """Apply available process limits and a Python audit boundary, without an OS sandbox claim."""
    os.umask(0o077)
    applied = {"cpu_seconds": None, "address_space_bytes": None, "file_bytes": None,
               "python_network_denied": True, "python_file_boundary": True}
    if os.name == "posix":
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS + 1))
        resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT_BYTES, MAX_OUTPUT_BYTES))
        applied.update(cpu_seconds=CPU_SECONDS, file_bytes=MAX_OUTPUT_BYTES)
        # macOS commonly maps a large shared-cache address range. RLIMIT_AS is not
        # a reliable resident-memory bound there. Linux can enforce the address cap.
        if sys.platform.startswith("linux"):
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
            applied["address_space_bytes"] = MEMORY_BYTES

    roots = [directory.resolve(), Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve(),
             Path(__file__).resolve().parent]
    system_reads = tuple(Path(path).resolve() for path in ("/usr/share/zoneinfo", "/private/var/db/timezone",
                                                         "/System/Library/Frameworks"))
    system_files = {Path(path).resolve() for path in (*mimetypes.knownfiles, "/dev/null", "/etc/localtime")}

    def inside(path, candidates):
        return any(path == root or root in path.parents for root in candidates)

    def audit(event, args):
        if event in {"socket.__new__", "socket.connect", "socket.connect_ex", "socket.sendto", "socket.sendmsg",
                     "socket.getaddrinfo", "socket.gethostbyname",
                     "socket.gethostbyaddr", "subprocess.Popen", "os.system", "os.exec", "os.posix_spawn",
                     "os.fork", "os.forkpty"}:
            raise PermissionError("File parsing cannot use network or child-process operations.")
        if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
            path = Path(os.fsdecode(args[0])).resolve()
            flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
            write = bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
            if write and not inside(path, [directory.resolve()]):
                raise PermissionError("File parsing writes only to its temporary directory.")
            if not write and path not in system_files and not inside(path, [*roots, *system_reads]):
                raise PermissionError("File parsing cannot read application records.")

    sys.addaudithook(audit)

    def blocked(*_args, **_kwargs):
        raise PermissionError("File parsing cannot use network operations.")

    socket.create_connection = blocked
    socket.socket.connect = blocked
    socket.getaddrinfo = blocked
    return applied


def encode_cell(value):
    from pandas import isna

    if value is None or isna(value):
        return None
    if isinstance(value, datetime):
        return {"type": "datetime", "value": value.isoformat()}
    if isinstance(value, date):
        return {"type": "date", "value": value.isoformat()}
    if isinstance(value, time):
        return {"type": "time", "value": value.isoformat()}
    if isinstance(value, timedelta):
        return {"type": "timedelta", "value": value.total_seconds()}
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError("The workbook contains an unsupported cell value.")


def write_response(path, response):
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    written = 0
    with path.open("wb") as output:
        for chunk in encoder.iterencode(response):
            data = chunk.encode("utf-8")
            written += len(data)
            if written > MAX_OUTPUT_BYTES:
                raise ValueError("Normalized file output exceeds the 64 MiB limit.")
            output.write(data)


def main():
    directory = Path.cwd()
    output = directory / "output.json"
    limits = install_limits(directory)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from tabular_input import read_upload

        metadata = json.loads((directory / "request.json").read_text(encoding="utf-8"))
        frame, sheets, selected = read_upload(metadata["name"], (directory / "input.bin").read_bytes(),
                                              sheet=metadata["sheet"], content_type=metadata["content_type"])
        # Keep Python scalar types explicit across the JSON boundary. Uploaded
        # dictionaries cannot become tagged values because input cells are scalars.
        rows = [[encode_cell(cell) for cell in row] for row in frame.itertuples(index=False, name=None)]
        response = {"ok": True, "columns": list(frame.columns), "rows": rows,
                    "sheets": sheets, "selected": selected, "limits": limits}
        write_response(output, response)
    except (ValueError, MemoryError) as error:
        message = str(error) if isinstance(error, ValueError) else "File parsing exceeded the process memory limit."
        write_response(output, {"ok": False, "message": message})
    except Exception:
        write_response(output, {"ok": False, "message": "The isolated file parser could not read this export."})


if __name__ == "__main__":
    main()
