"""Konsole-style terminal view: PTY, scrollback, selection, search, links."""

from __future__ import annotations

import codecs
import os
import re
from collections import deque

import pyte
from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QKeyEvent,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollBar,
    QVBoxLayout,
    QWidget,
)

from nyapsole.osc import OscSniffer
from nyapsole.paths import package_root
from nyapsole.pty_session import PtySession
from nyapsole.screen import NekoScreen
from nyapsole.theme import Palette, color_of

URL_RE = re.compile(r"https?://[^\s<>'\"]+")


def shell_argv(shell: str) -> tuple[list[str], dict[str, str]]:
    chosen = (shell or os.environ.get("SHELL") or "/bin/bash").strip()
    if not os.path.isfile(chosen) or not os.access(chosen, os.X_OK):
        chosen = "/bin/bash" if os.path.isfile("/bin/bash") else "/bin/sh"
    base = os.path.basename(chosen)
    root = package_root()
    env: dict[str, str] = {}
    if base == "bash":
        return [chosen, "--init-file", str(root / "shell" / "bashrc"), "-i"], env
    if base == "zsh":
        env["ZDOTDIR"] = str(root / "shell" / "zsh")
        return [chosen, "-i"], env
    return [chosen, "-i"], env


def line_text(chars: list) -> str:
    parts: list[str] = []
    skip = False
    for char in chars:
        if skip:
            skip = False
            continue
        data = char.data or " "
        parts.append(data if data else " ")
        if data and len(data) == 1 and _width(data) == 2:
            skip = True
    return "".join(parts).rstrip()


def _width(ch: str) -> int:
    try:
        from wcwidth import wcwidth

        w = wcwidth(ch)
        return 1 if w < 1 else w
    except Exception:
        return 1


class TerminalView(QWidget):
    title_changed = Signal(str)
    cwd_changed = Signal(str)
    bell_rang = Signal()
    exited = Signal(int)
    command_finished = Signal(int)
    shortcut = Signal(object)

    def __init__(self, palette: Palette, font: QFont, shell: str, scrollback: int, parent=None) -> None:
        super().__init__(parent)
        self.palette = palette
        self.font = font
        self.copy_on_select = True
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self.setMouseTracking(True)
        self._font_metrics()
        self.screen = NekoScreen(80, 24, history=scrollback)
        self.stream = pyte.Stream(self.screen)
        self.sniffer = OscSniffer()
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.queue: deque[bytes] = deque()
        self.scroll_offset = 0
        self._sb_len = 0
        self._select_anchor: tuple[int, int] | None = None
        self._select_mark: tuple[int, int] | None = None
        self._selecting = False
        self._cursor_on = True
        self._closed = False
        self._title = ""
        cwd = os.path.expanduser("~")
        if not os.path.isdir(cwd):
            cwd = "/"
        argv, env = shell_argv(shell)
        self.session = PtySession(argv, cwd, 24, 80, env)
        self.session.start_reader(self.queue.append, self._on_eof)
        self._pump = QTimer(self)
        self._pump.timeout.connect(self._drain)
        self._pump.start(16)
        self._blink = QTimer(self)
        self._blink.timeout.connect(self._toggle_cursor)
        self._blink.start(530)
        self._cwd = cwd
        self.shortcut_filter = None

    def _font_metrics(self) -> None:
        metrics = QFontMetrics(self.font)
        self.cell_w = max(1, metrics.horizontalAdvance("M"))
        self.cell_h = max(1, metrics.height())
        self.ascent = metrics.ascent()

    def set_font(self, font: QFont) -> None:
        self.font = font
        self._font_metrics()
        self._apply_size()
        self.update()

    def set_palette(self, palette: Palette) -> None:
        self.palette = palette
        self.update()

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._pump.stop()
        self.session.close()

    def recent_text(self, lines: int) -> str:
        total = self.screen.document_length
        start = max(0, total - max(1, lines))
        rows = []
        for index in range(start, total):
            rows.append(line_text(self.screen.line_at(index)))
        text = "\n".join(rows).strip("\n")
        return text[-20000:]

    def selected_text(self) -> str:
        span = self._selection()
        if not span:
            return ""
        (r0, c0), (r1, c1) = span
        rows: list[str] = []
        for row in range(r0, r1 + 1):
            chars = self.screen.line_at(row)
            left = c0 if row == r0 else 0
            right = c1 if row == r1 else max(0, len(chars) - 1)
            piece = []
            col = 0
            skip = False
            for char in chars:
                if skip:
                    skip = False
                    col += 1
                    continue
                data = char.data or " "
                wide = bool(data) and len(data) == 1 and _width(data) == 2
                if left <= col <= right and data:
                    piece.append(data)
                col += 2 if wide else 1
                if wide:
                    skip = True
            rows.append("".join(piece).rstrip())
        return "\n".join(rows).strip("\n")

    def copy_selection(self) -> None:
        text = self.selected_text()
        if text:
            QGuiApplication.clipboard().setText(text)

    def paste_clipboard(self) -> None:
        text = QGuiApplication.clipboard().text() or ""
        if not text:
            return
        data = text.replace("\r\n", "\n").replace("\n", "\r").encode("utf-8")
        if self.screen.bracketed_paste:
            data = b"\x1b[200~" + data + b"\x1b[201~"
        self.session.write(data)
        self.scroll_to_bottom()

    def scroll_to_bottom(self) -> None:
        self.scroll_offset = 0
        self._sync_scrollbar()
        self.update()

    def search(self, needle: str, start_after: tuple[int, int] | None = None) -> tuple[int, int] | None:
        if not needle:
            return None
        needle_l = needle.lower()
        total = self.screen.document_length
        begin_row = 0
        begin_col = 0
        if start_after:
            begin_row, begin_col = start_after
            begin_col += 1
        for row in list(range(begin_row, total)) + list(range(0, begin_row)):
            text = line_text(self.screen.line_at(row))
            hay = text.lower()
            col = hay.find(needle_l, begin_col if row == begin_row else 0)
            if col >= 0:
                return row, col
        return None

    # --- internals -----------------------------------------------------

    def _on_eof(self) -> None:
        self.queue.append(b"")

    def _drain(self) -> None:
        dirty = False
        while self.queue:
            chunk = self.queue.popleft()
            if not chunk:
                continue
            text = self.decoder.decode(chunk)
            for kind, value in self.sniffer.feed(text):
                if kind == "cwd" and value != self._cwd:
                    self._cwd = value
                    self.cwd_changed.emit(value)
                elif kind == "exit":
                    try:
                        code = int(value)
                    except ValueError:
                        code = 1
                    self.command_finished.emit(code)
            self.stream.feed(text)
            dirty = True
        if self.screen.bell_pending:
            self.screen.bell_pending = False
            self.bell_rang.emit()
        if self.screen.title and self.screen.title != self._title:
            self._title = self.screen.title
            self.title_changed.emit(self._title)
        if dirty:
            added = len(self.screen.scrollback) - self._sb_len
            if self.scroll_offset > 0 and added > 0:
                self.scroll_offset += added
            self._sb_len = len(self.screen.scrollback)
            self._sync_scrollbar()
            self.update()
        status = self.session.poll()
        if status is not None and not self._closed:
            self._closed = True
            self.exited.emit(status)

    def _toggle_cursor(self) -> None:
        if self.hasFocus() and self.scroll_offset == 0:
            self._cursor_on = not self._cursor_on
            self.update()

    def _sync_scrollbar(self) -> None:
        bar = getattr(self, "scrollbar", None)
        if bar is None:
            return
        bar.blockSignals(True)
        bar.setMaximum(len(self.screen.scrollback))
        bar.setPageStep(self.screen.lines)
        bar.setValue(max(0, len(self.screen.scrollback) - self.scroll_offset))
        bar.blockSignals(False)

    def scrollbar_moved(self, value: int) -> None:
        self.scroll_offset = max(0, len(self.screen.scrollback) - value)
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_size()

    def _apply_size(self) -> None:
        cols = max(2, self.width() // self.cell_w)
        rows = max(2, self.height() // self.cell_h)
        if cols == self.screen.columns and rows == self.screen.lines:
            return
        self.screen.resize(rows, cols)
        self.session.resize(rows, cols)
        self._sync_scrollbar()

    def _view_top(self) -> int:
        total = self.screen.document_length
        return max(0, total - self.screen.lines - self.scroll_offset)

    def _cell_from_pos(self, pos) -> tuple[int, int]:
        col = int(pos.x() // self.cell_w)
        row = int(pos.y() // self.cell_h)
        col = max(0, min(self.screen.columns - 1, col))
        row = max(0, min(self.screen.lines - 1, row))
        return self._view_top() + row, col

    def _selection(self) -> tuple[tuple[int, int], tuple[int, int]] | None:
        if self._select_anchor is None or self._select_mark is None:
            return None
        a, b = self._select_anchor, self._select_mark
        if a == b:
            return None
        if (a[0], a[1]) <= (b[0], b[1]):
            return a, b
        return b, a

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setFont(self.font)
        pal = self.palette
        painter.fillRect(self.rect(), QColor(pal.bg))
        top = self._view_top()
        span = self._selection()
        cursor_doc = len(self.screen.scrollback) + self.screen.cursor.y
        for row in range(self.screen.lines):
            doc_row = top + row
            if doc_row >= self.screen.document_length:
                break
            chars = self.screen.line_at(doc_row)
            col = 0
            index = 0
            while index < len(chars) and col < self.screen.columns:
                char = chars[index]
                data = char.data if char.data != "" else " "
                if data == "" and index > 0:
                    index += 1
                    continue
                wide = 2 if data and data != " " and len(data) == 1 and _width(data) == 2 else 1
                fg = color_of(char.fg, pal.fg, pal, bold=char.bold)
                bg = color_of(char.bg, pal.bg, pal)
                if char.reverse:
                    fg, bg = bg, fg
                selected = False
                if span:
                    (r0, c0), (r1, c1) = span
                    if r0 <= doc_row <= r1:
                        left = c0 if doc_row == r0 else 0
                        right = c1 if doc_row == r1 else self.screen.columns
                        selected = left <= col <= right
                if selected:
                    bg = QColor(pal.selection)
                rect = QRect(col * self.cell_w, row * self.cell_h, self.cell_w * wide, self.cell_h)
                if bg != QColor(pal.bg):
                    painter.fillRect(rect, bg)
                if (
                    self._cursor_on
                    and self.scroll_offset == 0
                    and not self.screen.cursor.hidden
                    and doc_row == cursor_doc
                    and col == self.screen.cursor.x
                    and self.hasFocus()
                ):
                    painter.fillRect(rect, QColor(pal.cursor))
                    fg = QColor(pal.bg)
                painter.setPen(fg)
                font = QFont(self.font)
                font.setBold(bool(char.bold))
                font.setItalic(bool(char.italics))
                painter.setFont(font)
                painter.drawText(
                    rect.adjusted(0, 0, 0, 0),
                    int(Qt.AlignLeft | Qt.AlignVCenter),
                    data if data != "" else " ",
                )
                if char.underscore:
                    painter.setPen(QPen(fg))
                    y = rect.bottom() - 1
                    painter.drawLine(rect.left(), y, rect.right(), y)
                col += wide
                index += 1
        painter.end()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_PageUp and event.modifiers() & Qt.ShiftModifier:
            self.scroll_offset = min(len(self.screen.scrollback), self.scroll_offset + self.screen.lines)
            self._sync_scrollbar()
            self.update()
            return
        if event.key() == Qt.Key_PageDown and event.modifiers() & Qt.ShiftModifier:
            self.scroll_offset = max(0, self.scroll_offset - self.screen.lines)
            self._sync_scrollbar()
            self.update()
            return
        self.setFocus()
        handler = self.shortcut_filter
        if handler is not None and handler(event):
            return
        data = self._encode_key(event)
        if data:
            self.session.write(data)
            if self.scroll_offset:
                self.scroll_to_bottom()

    def _encode_key(self, event: QKeyEvent) -> bytes:
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        alt = bool(mods & Qt.AltModifier)
        shift = bool(mods & Qt.ShiftModifier)
        text = event.text() or ""

        if ctrl and shift:
            return b""
        if ctrl and not alt and Qt.Key_A <= key <= Qt.Key_Z:
            return bytes([key - Qt.Key_A + 1])
        if ctrl and key == Qt.Key_Space:
            return b"\x00"
        if ctrl and key == Qt.Key_Backspace:
            return b"\x17"

        app = self.screen.app_cursor
        arrows = {
            Qt.Key_Up: ("A", "A"),
            Qt.Key_Down: ("B", "B"),
            Qt.Key_Right: ("C", "C"),
            Qt.Key_Left: ("D", "D"),
        }
        if key in arrows and (ctrl or alt or shift):
            code = 1
            if shift:
                code += 1
            if alt:
                code += 2
            if ctrl:
                code += 4
            return f"\x1b[1;{code}{arrows[key][0]}".encode()
        simple = {
            Qt.Key_Up: b"\x1bOA" if app else b"\x1b[A",
            Qt.Key_Down: b"\x1bOB" if app else b"\x1b[B",
            Qt.Key_Right: b"\x1bOC" if app else b"\x1b[C",
            Qt.Key_Left: b"\x1bOD" if app else b"\x1b[D",
            Qt.Key_Home: b"\x1b[H",
            Qt.Key_End: b"\x1b[F",
            Qt.Key_PageUp: b"\x1b[5~",
            Qt.Key_PageDown: b"\x1b[6~",
            Qt.Key_Insert: b"\x1b[2~",
            Qt.Key_Delete: b"\x1b[3~",
            Qt.Key_F1: b"\x1bOP",
            Qt.Key_F2: b"\x1bOQ",
            Qt.Key_F3: b"\x1bOR",
            Qt.Key_F4: b"\x1bOS",
            Qt.Key_F5: b"\x1b[15~",
            Qt.Key_F6: b"\x1b[17~",
            Qt.Key_F7: b"\x1b[18~",
            Qt.Key_F8: b"\x1b[19~",
            Qt.Key_F9: b"\x1b[20~",
            Qt.Key_F10: b"\x1b[21~",
            Qt.Key_F11: b"\x1b[23~",
            Qt.Key_F12: b"\x1b[24~",
            Qt.Key_Backspace: b"\x7f",
            Qt.Key_Escape: b"\x1b",
            Qt.Key_Tab: b"\t",
            Qt.Key_Return: b"\r",
            Qt.Key_Enter: b"\r",
        }
        if key in simple and not alt:
            return simple[key]
        if text and not ctrl:
            encoded = text.encode("utf-8")
            if alt:
                return b"\x1b" + encoded
            return encoded
        return b""

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        if event.button() == Qt.MiddleButton:
            text = QGuiApplication.clipboard().text(QGuiApplication.clipboard().Selection) or QGuiApplication.clipboard().text()
            if text:
                self.session.write(text.replace("\n", "\r").encode("utf-8"))
            return
        if event.button() == Qt.LeftButton:
            if event.modifiers() & Qt.ControlModifier:
                self._open_link(event.position())
                return
            self._select_anchor = self._cell_from_pos(event.position())
            self._select_mark = self._select_anchor
            self._selecting = True
            self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._selecting and event.buttons() & Qt.LeftButton:
            self._select_mark = self._cell_from_pos(event.position())
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._selecting:
            self._selecting = False
            self._select_mark = self._cell_from_pos(event.position())
            text = self.selected_text()
            if text and self.copy_on_select:
                clip = QGuiApplication.clipboard()
                clip.setText(text, clip.Clipboard)
                clip.setText(text, clip.Selection)
            self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        row, col = self._cell_from_pos(event.position())
        chars = self.screen.line_at(row)
        text = "".join((c.data or " ") for c in chars)
        if col >= len(text):
            return
        left = col
        while left > 0 and not text[left - 1].isspace():
            left -= 1
        right = col
        while right < len(text) - 1 and not text[right + 1].isspace():
            right += 1
        self._select_anchor = (row, left)
        self._select_mark = (row, right)
        if self.copy_on_select:
            self.copy_selection()
        self.update()

    def wheelEvent(self, event) -> None:
        steps = event.angleDelta().y() // 120
        if not steps:
            return
        self.scroll_offset = max(0, min(len(self.screen.scrollback), self.scroll_offset + (steps * 3)))
        self._sync_scrollbar()
        self.update()

    def _open_link(self, pos) -> None:
        row, col = self._cell_from_pos(pos)
        text = line_text(self.screen.line_at(row))
        for match in URL_RE.finditer(text):
            if match.start() <= col <= match.end():
                from PySide6.QtGui import QDesktopServices
                from PySide6.QtCore import QUrl

                QDesktopServices.openUrl(QUrl(match.group(0)))
                return

    def focusInEvent(self, event) -> None:
        self._cursor_on = True
        self.update()
        super().focusInEvent(event)


class TerminalPage(QWidget):
    """Terminal plus search strip and the 'that command failed' toast."""

    ask_mochi = Signal(str)

    def __init__(self, view: TerminalView, parent=None) -> None:
        super().__init__(parent)
        self.view = view
        self.view.scrollbar = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.search_bar = QWidget()
        search_row = QHBoxLayout(self.search_bar)
        search_row.setContentsMargins(8, 6, 8, 6)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search scrollback")
        self.search_edit.returnPressed.connect(self._find_next)
        next_btn = QPushButton("Next")
        next_btn.clicked.connect(self._find_next)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.hide_search)
        search_row.addWidget(self.search_edit, 1)
        search_row.addWidget(next_btn)
        search_row.addWidget(close_btn)
        self.search_bar.hide()
        layout.addWidget(self.search_bar)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.bar = QScrollBar(Qt.Vertical)
        self.view.scrollbar = self.bar
        self.bar.valueChanged.connect(self.view.scrollbar_moved)
        body.addWidget(self.view, 1)
        body.addWidget(self.bar)
        layout.addLayout(body, 1)

        self.toast = QWidget()
        toast_row = QHBoxLayout(self.toast)
        toast_row.setContentsMargins(10, 6, 10, 6)
        self.toast_label = QLabel("Command failed.")
        self.toast_label.setObjectName("muted")
        ask = QPushButton("Ask Mochi")
        ask.setObjectName("primary")
        ask.clicked.connect(self._ask)
        dismiss = QPushButton("Dismiss")
        dismiss.clicked.connect(self.toast.hide)
        toast_row.addWidget(self.toast_label, 1)
        toast_row.addWidget(ask)
        toast_row.addWidget(dismiss)
        self.toast.hide()
        layout.addWidget(self.toast)
        self._match: tuple[int, int] | None = None
        self._exit_code = 0

    def show_search(self) -> None:
        self.search_bar.show()
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def hide_search(self) -> None:
        self.search_bar.hide()
        self.view.setFocus()

    def _find_next(self) -> None:
        found = self.view.search(self.search_edit.text(), self._match)
        self._match = found
        if not found:
            return
        row, _col = found
        live_start = len(self.view.screen.scrollback)
        if row < live_start:
            self.view.scroll_offset = live_start - row
        else:
            self.view.scroll_offset = 0
        self.view._sync_scrollbar()
        self.view._select_anchor = (row, found[1])
        self.view._select_mark = (row, found[1] + max(0, len(self.search_edit.text()) - 1))
        self.view.update()

    def show_failure(self, code: int) -> None:
        self._exit_code = code
        self.toast_label.setText(f"Last command exited {code}.")
        self.toast.show()

    def _ask(self) -> None:
        self.toast.hide()
        selected = self.view.selected_text().strip()
        if selected:
            prompt = "Look at this selection from my terminal and tell me what it means, then what I should do next:\n\n" + selected
        else:
            prompt = (
                f"The last command exited {self._exit_code}. "
                "Read the terminal context, explain the failure in plain language, and give me the command to try next."
            )
        self.ask_mochi.emit(prompt)

    def focus_term(self) -> None:
        self.view.setFocus()
