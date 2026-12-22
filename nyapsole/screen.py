"""VT screen with scrollback and an alternate buffer (vim, less, htop)."""

from __future__ import annotations

from collections import deque

import pyte
from pyte.screens import Cursor, Margins


class NekoScreen(pyte.Screen):
    def __init__(self, columns: int, lines: int, history: int = 8000) -> None:
        super().__init__(columns, lines)
        self.scrollback: deque[list[pyte.screens.Char]] = deque(maxlen=history)
        self._alt = False
        self._main: tuple | None = None
        self.bracketed_paste = False
        self.app_cursor = False
        self.bell_pending = False

    def _freeze(self, line) -> list:
        return [line[x] for x in range(self.columns)]

    def index(self) -> None:
        top, bottom = self.margins or Margins(0, self.lines - 1)
        full = top == 0 and bottom == self.lines - 1
        if not self._alt and full and self.cursor.y == bottom:
            self.scrollback.append(self._freeze(self.buffer[top]))
        super().index()

    def erase_in_display(self, how: int = 0, *args, **kwargs) -> None:
        super().erase_in_display(how, *args, **kwargs)
        if how == 3 and not self._alt:
            self.scrollback.clear()

    def resize(self, lines: int | None = None, columns: int | None = None) -> None:
        new_lines = lines or self.lines
        if not self._alt and new_lines < self.lines:
            for y in range(self.lines - new_lines):
                self.scrollback.append(self._freeze(self.buffer[y]))
        super().resize(lines, columns)

    def bell(self, *args, **kwargs) -> None:
        self.bell_pending = True

    def set_mode(self, *modes: int, **kwargs) -> None:
        if kwargs.get("private"):
            for mode in modes:
                if mode in (47, 1047, 1049):
                    self._enter_alt()
                elif mode == 2004:
                    self.bracketed_paste = True
                elif mode == 1:
                    self.app_cursor = True
        super().set_mode(*modes, **kwargs)

    def reset_mode(self, *modes: int, **kwargs) -> None:
        if kwargs.get("private"):
            for mode in modes:
                if mode in (47, 1047, 1049):
                    self._leave_alt()
                elif mode == 2004:
                    self.bracketed_paste = False
                elif mode == 1:
                    self.app_cursor = False
        super().reset_mode(*modes, **kwargs)

    def _enter_alt(self) -> None:
        if self._alt:
            return
        self._main = (
            [self._freeze(self.buffer[y]) for y in range(self.lines)],
            self.cursor.x,
            self.cursor.y,
            self.cursor.hidden,
            self.cursor.attrs,
        )
        self._alt = True
        self.erase_in_display(2)
        self.cursor_position()

    def _leave_alt(self) -> None:
        if not self._alt or self._main is None:
            self._alt = False
            return
        lines, x, y, hidden, attrs = self._main
        self.buffer.clear()
        for row, line in enumerate(lines):
            if row >= self.lines:
                break
            for col, char in enumerate(line):
                if col < self.columns:
                    self.buffer[row][col] = char
        self.cursor.x = min(x, max(0, self.columns - 1))
        self.cursor.y = min(y, max(0, self.lines - 1))
        self.cursor.hidden = hidden
        self.cursor.attrs = attrs
        self._alt = False
        self._main = None
        self.dirty.update(range(self.lines))

    def line_at(self, index: int) -> list:
        """Absolute line: scrollback first, then the live screen."""
        if index < len(self.scrollback):
            return self.scrollback[index]
        row = index - len(self.scrollback)
        line = self.buffer[row]
        return [line[x] for x in range(self.columns)]

    @property
    def document_length(self) -> int:
        return len(self.scrollback) + self.lines


def cursor_copy(cursor: Cursor) -> tuple[int, int]:
    return cursor.x, cursor.y
