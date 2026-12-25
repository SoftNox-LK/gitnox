#!/usr/bin/env python3
"""JSON-lines bridge in front of a real gitnox PTY."""

from __future__ import annotations

import base64
import errno
import fcntl
import json
import os
import select
import signal
import struct
import sys
import termios

ROOT = os.environ.get("GITNOX_ROOT", "/workspace/gitnox")


def emit(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def set_winsize(fd: int, rows: int, cols: int) -> None:
    rows = max(2, min(int(rows), 400))
    cols = max(2, min(int(cols), 500))
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        view = view[written:]


def main() -> None:
    master, slave = os.openpty()
    set_winsize(slave, 30, 100)
    pid = os.fork()
    if pid == 0:
        try:
            os.setsid()
            fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
        except OSError:
            pass
        os.dup2(slave, 0)
        os.dup2(slave, 1)
        os.dup2(slave, 2)
        os.close(master)
        os.close(slave)
        env = os.environ.copy()
        env["TERM"] = "xterm-256color"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
        os.execvpe(sys.executable, [sys.executable, "-m", "gitnox"], env)
        os._exit(127)

    os.close(slave)
    flags = fcntl.fcntl(master, fcntl.F_GETFL)
    fcntl.fcntl(master, fcntl.F_SETFL, flags | os.O_NONBLOCK)
    flags = fcntl.fcntl(0, fcntl.F_GETFL)
    fcntl.fcntl(0, fcntl.F_SETFL, flags | os.O_NONBLOCK)

    pending = b""
    alive = True

    def stop_child() -> None:
        nonlocal alive
        if not alive:
            return
        alive = False
        try:
            os.kill(pid, signal.SIGHUP)
        except OSError:
            pass

    try:
        while alive:
            try:
                readable, _, _ = select.select([master, 0], [], [], 0.25)
            except (OSError, ValueError):
                break
            if master in readable:
                try:
                    chunk = os.read(master, 65536)
                except OSError as exc:
                    if exc.errno in (errno.EIO, errno.EBADF):
                        chunk = b""
                    else:
                        raise
                if chunk:
                    emit({"t": "out", "d": base64.b64encode(chunk).decode("ascii")})
                else:
                    break
            if 0 in readable:
                try:
                    incoming = os.read(0, 65536)
                except OSError:
                    incoming = b""
                if not incoming:
                    stop_child()
                    break
                pending += incoming
                while b"\n" in pending:
                    line, pending = pending.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    op = msg.get("op")
                    if op == "in":
                        try:
                            raw = base64.b64decode(msg.get("d") or b"", validate=False)
                        except Exception:
                            continue
                        try:
                            write_all(master, raw)
                        except OSError:
                            alive = False
                            break
                    elif op == "resize":
                        try:
                            set_winsize(
                                master,
                                int(msg.get("rows") or 30),
                                int(msg.get("cols") or 100),
                            )
                        except (OSError, TypeError, ValueError):
                            pass
                    elif op == "kill":
                        stop_child()
                        break
    finally:
        try:
            os.close(master)
        except OSError:
            pass
        try:
            _pid, status = os.waitpid(pid, 0)
        except ChildProcessError:
            status = 0
        code = os.waitstatus_to_exitcode(status)
        emit({"t": "exit", "code": code})


if __name__ == "__main__":
    main()
