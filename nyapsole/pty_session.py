"""A real pseudo-terminal. The child is the user's shell."""

from __future__ import annotations

import os
import pty
import signal
import struct
import termios
import threading
import fcntl
from collections.abc import Callable


class PtySession:
    def __init__(self, argv: list[str], cwd: str, rows: int, cols: int, env: dict[str, str] | None = None) -> None:
        self.argv = argv
        self.alive = True
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                child_env = os.environ.copy()
                child_env.update(env or {})
                child_env["TERM"] = "xterm-256color"
                child_env["COLORTERM"] = "truecolor"
                child_env.setdefault("LANG", "C.UTF-8")
                child_env["NYAPSOLE"] = "1"
                os.chdir(cwd)
                os.execvpe(argv[0], argv, child_env)
            except Exception:
                os._exit(127)
        self._set_size(rows, cols)
        self._lock = threading.Lock()

    def _set_size(self, rows: int, cols: int) -> None:
        packed = struct.pack("HHHH", max(1, rows), max(2, cols), 0, 0)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, packed)

    def resize(self, rows: int, cols: int) -> None:
        if not self.alive:
            return
        try:
            self._set_size(rows, cols)
            if self.pid:
                os.kill(self.pid, signal.SIGWINCH)
        except OSError:
            self.alive = False

    def write(self, data: bytes) -> None:
        if not data or not self.alive:
            return
        with self._lock:
            view = memoryview(data)
            while view:
                try:
                    n = os.write(self.fd, view)
                except OSError:
                    self.alive = False
                    return
                view = view[n:]

    def read_ready(self, timeout: float) -> bytes:
        import select

        try:
            ready, _, _ = select.select([self.fd], [], [], timeout)
        except (OSError, ValueError):
            self.alive = False
            return b""
        if not ready:
            return b""
        try:
            chunk = os.read(self.fd, 65536)
        except OSError:
            self.alive = False
            return b""
        if not chunk:
            self.alive = False
        return chunk

    def start_reader(self, on_data: Callable[[bytes], None], on_eof: Callable[[], None]) -> None:
        def loop() -> None:
            while self.alive:
                chunk = self.read_ready(0.2)
                if chunk:
                    on_data(chunk)
                elif not self.alive:
                    break
            on_eof()

        threading.Thread(target=loop, name="nyapsole-pty", daemon=True).start()

    def close(self) -> None:
        self.alive = False
        if self.pid:
            try:
                os.kill(self.pid, signal.SIGHUP)
            except OSError:
                pass
        try:
            os.close(self.fd)
        except OSError:
            pass

    def poll(self) -> int | None:
        if not self.pid:
            return 0
        try:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            self.pid = 0
            return 0
        if pid == 0:
            return None
        self.pid = 0
        self.alive = False
        if os.WIFEXITED(status):
            return os.WEXITSTATUS(status)
        if os.WIFSIGNALED(status):
            return 128 + os.WTERMSIG(status)
        return status
