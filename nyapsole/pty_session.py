"""A real pseudo-terminal. The child is the user's shell."""

from __future__ import annotations

import os
import pty
import signal
import struct
import sys
import termios
import threading
import fcntl
from collections.abc import Callable

# AppRun stashes the desktop value before PyInstaller prepends the bundle.
_ORIG_LD = "NYAPSOLE_ORIG_LD_LIBRARY_PATH"


def shell_environ(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for the user's shell.

    The AppImage and PyInstaller put the bundled ``libreadline.so.8`` on
    ``LD_LIBRARY_PATH``. The system bash then loads that copy and dies with
    ``undefined symbol: rl_full_quoting_desired``. The shell, and everything
    it starts, must see the desktop's library path instead.
    """

    env = os.environ.copy()
    if extra:
        env.update(extra)
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    env.setdefault("LANG", "C.UTF-8")
    env["NYAPSOLE"] = "1"
    _restore_library_path(env)
    return env


def _restore_library_path(env: dict[str, str]) -> None:
    if _ORIG_LD in env:
        original = env.pop(_ORIG_LD)
        if original:
            env["LD_LIBRARY_PATH"] = original
        else:
            env.pop("LD_LIBRARY_PATH", None)
        return
    bundled = _bundled_lib_dirs()
    if not bundled:
        return
    kept: list[str] = []
    for part in env.get("LD_LIBRARY_PATH", "").split(":"):
        if not part:
            continue
        real = os.path.realpath(part)
        if any(real == root or real.startswith(root + os.sep) for root in bundled):
            continue
        kept.append(part)
    if kept:
        env["LD_LIBRARY_PATH"] = ":".join(kept)
    else:
        env.pop("LD_LIBRARY_PATH", None)


def _bundled_lib_dirs() -> list[str]:
    if not getattr(sys, "frozen", False):
        return []
    roots = [os.path.dirname(os.path.realpath(sys.executable))]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(os.path.realpath(meipass))
    # AppImage layout: <AppDir>/usr/bin/nyapsole/nyapsole and <AppDir>/usr/lib.
    usr = os.path.dirname(os.path.dirname(roots[0]))
    lib = os.path.join(usr, "lib")
    if os.path.isdir(lib):
        roots.append(os.path.realpath(lib))
    return roots


class PtySession:
    def __init__(self, argv: list[str], cwd: str, rows: int, cols: int, env: dict[str, str] | None = None) -> None:
        self.argv = argv
        self.alive = True
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                os.chdir(cwd)
                os.execvpe(argv[0], argv, shell_environ(env))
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
