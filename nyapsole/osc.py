"""Sniff OSC 7 (cwd) and OSC 133 (shell integration) out of the PTY byte stream.

pyte consumes OSC 0/1/2 for the title and drops the rest, so Nyapsole watches
the same text before it is parsed.
"""

from __future__ import annotations

from urllib.parse import unquote, urlparse


class OscSniffer:
    def __init__(self) -> None:
        self._buf = ""
        self.cwd = ""
        self.saw_prompt = False

    def feed(self, text: str) -> list[tuple[str, str]]:
        """Return events: ('cwd', path) and ('exit', code)."""
        if not text:
            return []
        self._buf += text
        events: list[tuple[str, str]] = []
        while True:
            start = self._buf.find("\x1b]")
            if start < 0:
                self._buf = self._buf[-1:] if self._buf.endswith("\x1b") else ""
                break
            if start:
                self._buf = self._buf[start:]
            rest = self._buf[2:]
            bel = rest.find("\x07")
            st = rest.find("\x1b\\")
            ends = [n for n in (bel, st) if n >= 0]
            if not ends:
                if len(self._buf) > 8192:
                    self._buf = self._buf[-1:]
                break
            end = min(ends)
            payload = rest[:end]
            term_len = 1 if end == bel else 2
            self._buf = rest[end + term_len :]
            event = self._parse(payload)
            if event:
                events.append(event)
        return events

    def _parse(self, payload: str) -> tuple[str, str] | None:
        if ";" not in payload and not payload.startswith("133"):
            return None
        code, _, param = payload.partition(";")
        if code == "7":
            path = _file_url_path(param.strip())
            if path:
                self.cwd = path
                return ("cwd", path)
            return None
        if code == "133":
            # D;<exit> marks the end of a command, just before the next prompt.
            kind, _, value = param.partition(";")
            if kind.startswith("D"):
                raw = value if value else kind[1:]
                raw = raw.strip() or "0"
                code_s = raw.split(";", 1)[0]
                if not self.saw_prompt:
                    self.saw_prompt = True
                    return None
                return ("exit", code_s)
            if kind.startswith("A"):
                self.saw_prompt = True
        return None


def _file_url_path(value: str) -> str:
    if not value.startswith("file:"):
        return ""
    parsed = urlparse(value)
    path = unquote(parsed.path or "")
    return path if path.startswith("/") else ""
