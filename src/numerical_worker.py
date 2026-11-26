"""Isolated entry point for trusted numerical arguments over private binary pipes."""
import os
from pathlib import Path
import pickle
import socket
import struct
import sys


MAX_RESULT_BYTES = 64 * 1024 * 1024


def exact(source, size):
    result = bytearray()
    while len(result) < size:
        block = source.read(min(64 * 1024, size - len(result)))
        if not block:
            raise EOFError
        result.extend(block)
    return bytes(result)


def receive(source):
    size = struct.unpack("!Q", exact(source, 8))[0]
    if size > MAX_RESULT_BYTES:
        raise ValueError("Numerical input exceeds the local limit.")
    # Only parent-generated arguments use this private pipe. No uploaded pickle
    # or public socket/file is accepted by this worker.
    return pickle.loads(exact(source, size))


def send(target, value):
    payload = pickle.dumps(value, protocol=5)
    if len(payload) > MAX_RESULT_BYTES:
        raise ValueError("Numerical output exceeds the local limit.")
    for block in (struct.pack("!Q", len(payload)), payload):
        view = memoryview(block)
        while view:
            written = target.write(view)
            if not written:
                raise EOFError
            view = view[written:]


def install_restrictions():
    os.umask(0o077)

    def audit(event, _args):
        if event in {"socket.__new__", "socket.connect", "socket.connect_ex", "socket.sendto", "socket.sendmsg",
                     "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "subprocess.Popen",
                     "os.system", "os.exec", "os.posix_spawn", "os.fork", "os.forkpty"}:
            raise PermissionError("Numerical workers cannot use network or child-process operations.")

    sys.addaudithook(audit)

    def no_network(*_args, **_kwargs):
        raise PermissionError("Numerical workers cannot open network connections.")

    socket.create_connection = no_network
    socket.socket.connect = no_network
    socket.getaddrinfo = no_network


def main():
    # Separate protocol output from both Python prints and native-library stdout.
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    install_restrictions()
    while True:
        try:
            operation, args, kwargs = receive(sys.stdin.buffer)
            if operation == "milp":
                from scipy.optimize import milp
                send(protocol, ("started", operation))
                result = milp(*args, **kwargs)
            elif operation == "forecast_candidate":
                from forecast_candidates import MODELS
                name, demand, calendar, options = args
                send(protocol, ("started", operation))
                result = MODELS[name].forecast(demand, calendar, options)
            else:
                raise ValueError("Unsupported numerical worker operation.")
            send(protocol, ("ok", result))
        except (EOFError, BrokenPipeError):
            break
        except BaseException as error:
            try:
                send(protocol, ("error", type(error).__name__))
            except (EOFError, BrokenPipeError):
                break
    protocol.close()


if __name__ == "__main__":
    main()
