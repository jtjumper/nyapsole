"""Nyapsole main window: terminal tabs plus Mochi's tab."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QFont, QIcon, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QMenu,
    QMessageBox,
    QTabWidget,
)

from nyapsole import __version__
from nyapsole.config import Config, load_config
from nyapsole.neko_tab import NekoTab
from nyapsole.paths import asset_path
from nyapsole.settings_dialog import SettingsDialog
from nyapsole.terminal_view import TerminalPage, TerminalView
from nyapsole.theme import palette, stylesheet


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.status_bar = self.statusBar()
        self.config = load_config()
        self.palette = palette(self.config.theme)
        self.setWindowTitle("Nyapsole")
        icon = asset_path("icon.png")
        if icon.exists():
            self.setWindowIcon(QIcon(str(icon)))
        self.resize(1180, 760)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.tabBarDoubleClicked.connect(self._rename_tab)
        self.setCentralWidget(self.tabs)
        self.neko = NekoTab(self.config)
        self.neko.set_context_provider(self._terminal_context)
        self.neko_index = self.tabs.addTab(self.neko, self.config.neko_name)
        self.tabs.tabBar().setTabButton(self.neko_index, self.tabs.tabBar().ButtonPosition.RightSide, None)
        self._build_menu()
        self.apply_theme()
        self.new_terminal()
        self._focus_term()

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction("New terminal", self.new_terminal, "Ctrl+Shift+T")
        file_menu.addAction("Close tab", self.close_current, "Ctrl+Shift+W")
        file_menu.addSeparator()
        file_menu.addAction("Settings…", self.open_settings, "Ctrl+,")
        file_menu.addSeparator()
        file_menu.addAction("Quit", self.close, "Ctrl+Q")

        edit_menu = self.menuBar().addMenu("Edit")
        edit_menu.addAction("Copy", self.copy_selection, "Ctrl+Shift+C")
        edit_menu.addAction("Paste", self.paste, "Ctrl+Shift+V")
        edit_menu.addAction("Find", self.find, "Ctrl+Shift+F")
        edit_menu.addSeparator()
        edit_menu.addAction("Zoom in", self.zoom_in, "Ctrl++")
        edit_menu.addAction("Zoom out", self.zoom_out, "Ctrl+-")
        edit_menu.addAction("Reset zoom", self.zoom_reset, "Ctrl+0")

        view_menu = self.menuBar().addMenu("View")
        view_menu.addAction(f"Show {self.config.neko_name}", self.show_neko, "Ctrl+Shift+N")
        for key, pal in (
            ("neko-night", "Neko Night"),
            ("sakura-paper", "Sakura Paper"),
            ("matcha-night", "Matcha Night"),
        ):
            view_menu.addAction(pal, lambda _checked=False, k=key: self.set_theme(k))

        neko_menu = self.menuBar().addMenu(self.config.neko_name)
        neko_menu.addAction("Ask about the selection", self.ask_selection, "Ctrl+Shift+A")
        neko_menu.addAction("Explain the last output", lambda: self.neko.send_prompt(
            "Explain the recent terminal output. What happened, and what matters?"
        ))

        help_menu = self.menuBar().addMenu("Help")
        help_menu.addAction("About Nyapsole", self.about)

    def apply_theme(self) -> None:
        self.palette = palette(self.config.theme)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(stylesheet(self.palette))
        font = self._mono()
        for index in range(self.tabs.count()):
            page = self.tabs.widget(index)
            if isinstance(page, TerminalPage):
                page.view.set_palette(self.palette)
                page.view.set_font(font)
                page.view.copy_on_select = self.config.copy_on_select
        self._status()

    def _mono(self) -> QFont:
        font = QFont(self.config.font_family or "DejaVu Sans Mono", self.config.font_size)
        font.setStyleHint(QFont.Monospace)
        font.setFixedPitch(True)
        return font

    def new_terminal(self) -> None:
        view = TerminalView(self.palette, self._mono(), self.config.shell, self.config.scrollback)
        view.copy_on_select = self.config.copy_on_select
        view.shortcut_filter = self._shortcut
        page = TerminalPage(view)
        page.ask_mochi.connect(self._ask)
        view.title_changed.connect(lambda title, p=page: self._retitle(p, title))
        view.cwd_changed.connect(lambda _cwd, p=page: self._retitle(p, view.screen.title))
        view.command_finished.connect(lambda code, p=page: self._on_exit(p, code))
        view.exited.connect(lambda _code, p=page: self._on_shell_exit(p))
        view.bell_rang.connect(lambda p=page: self._flash(p))
        index = self.tabs.insertTab(self.neko_index, page, "Terminal")
        self.neko_index = self.tabs.indexOf(self.neko)
        self.tabs.setCurrentIndex(index)
        self._retitle(page, "")
        page.focus_term()

    def _shortcut(self, event: QKeyEvent) -> bool:
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        shift = bool(mods & Qt.ShiftModifier)
        if ctrl and shift and key == Qt.Key_T:
            self.new_terminal()
            return True
        if ctrl and shift and key == Qt.Key_W:
            self.close_current()
            return True
        if ctrl and shift and key == Qt.Key_C:
            self.copy_selection()
            return True
        if ctrl and shift and key == Qt.Key_V:
            self.paste()
            return True
        if ctrl and shift and key == Qt.Key_F:
            self.find()
            return True
        if ctrl and shift and key == Qt.Key_A:
            self.ask_selection()
            return True
        if ctrl and shift and key == Qt.Key_N:
            self.show_neko()
            return True
        if ctrl and key in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom_in()
            return True
        if ctrl and key == Qt.Key_Minus:
            self.zoom_out()
            return True
        if ctrl and key == Qt.Key_0:
            self.zoom_reset()
            return True
        if ctrl and key == Qt.Key_Tab:
            self._cycle(1 if not shift else -1)
            return True
        if ctrl and key == Qt.Key_PageDown:
            self._cycle(1)
            return True
        if ctrl and key == Qt.Key_PageUp:
            self._cycle(-1)
            return True
        return False

    def _cycle(self, step: int) -> None:
        count = self.tabs.count()
        if count < 2:
            return
        self.tabs.setCurrentIndex((self.tabs.currentIndex() + step) % count)
        self._focus_term()

    def current_page(self) -> TerminalPage | None:
        widget = self.tabs.currentWidget()
        return widget if isinstance(widget, TerminalPage) else None

    def copy_selection(self) -> None:
        page = self.current_page()
        if page:
            page.view.copy_selection()

    def paste(self) -> None:
        page = self.current_page()
        if page:
            page.view.paste_clipboard()
            page.focus_term()

    def find(self) -> None:
        page = self.current_page()
        if page:
            page.show_search()

    def zoom_in(self) -> None:
        self.config.font_size = min(32, self.config.font_size + 1)
        self.apply_theme()

    def zoom_out(self) -> None:
        self.config.font_size = max(8, self.config.font_size - 1)
        self.apply_theme()

    def zoom_reset(self) -> None:
        self.config.font_size = 13
        self.apply_theme()

    def set_theme(self, key: str) -> None:
        self.config.theme = key
        self.apply_theme()

    def show_neko(self) -> None:
        self.tabs.setCurrentWidget(self.neko)
        self.neko.input.setFocus()

    def ask_selection(self) -> None:
        page = self.current_page()
        if not page:
            self.show_neko()
            return
        selected = page.view.selected_text().strip()
        if selected:
            prompt = "Explain this selection from my terminal and tell me what to do next:\n\n" + selected
        else:
            prompt = "Look at the recent terminal output and tell me the most useful next step."
        self._ask(prompt)

    def _ask(self, prompt: str) -> None:
        self.show_neko()
        self.neko.send_prompt(prompt)

    def _terminal_context(self) -> tuple[str, str]:
        page = self._latest_terminal()
        if not page:
            return ("", "")
        index = self.tabs.indexOf(page)
        title = self.tabs.tabText(index)
        return title, page.view.recent_text(self.config.context_lines)

    def _latest_terminal(self) -> TerminalPage | None:
        current = self.current_page()
        if current:
            return current
        for index in range(self.tabs.count() - 1, -1, -1):
            widget = self.tabs.widget(index)
            if isinstance(widget, TerminalPage):
                return widget
        return None

    def _retitle(self, page: TerminalPage, title: str) -> None:
        index = self.tabs.indexOf(page)
        if index < 0:
            return
        cwd = page.view._cwd or ""
        short = os.path.basename(cwd) or title or "Terminal"
        label = title.strip() or short
        if len(label) > 28:
            label = label[:27] + "…"
        self.tabs.setTabText(index, label)
        self._status()

    def _on_exit(self, page: TerminalPage, code: int) -> None:
        self.neko.note_exit(code)
        if code != 0 and self.tabs.indexOf(page) == self.tabs.currentIndex():
            page.show_failure(code)
        self._status()

    def _on_shell_exit(self, page: TerminalPage) -> None:
        index = self.tabs.indexOf(page)
        if index >= 0:
            self.tabs.setTabText(index, self.tabs.tabText(index) + " · done")

    def _flash(self, page: TerminalPage) -> None:
        index = self.tabs.indexOf(page)
        if index >= 0 and index != self.tabs.currentIndex():
            self.tabs.setTabText(index, "• " + self.tabs.tabText(index).lstrip("• "))

    def _close_tab(self, index: int) -> None:
        if index == self.tabs.indexOf(self.neko):
            return
        widget = self.tabs.widget(index)
        self.tabs.removeTab(index)
        if isinstance(widget, TerminalPage):
            widget.view.shutdown()
            widget.deleteLater()
        self.neko_index = self.tabs.indexOf(self.neko)
        if not any(isinstance(self.tabs.widget(i), TerminalPage) for i in range(self.tabs.count())):
            self.new_terminal()

    def close_current(self) -> None:
        self._close_tab(self.tabs.currentIndex())

    def _rename_tab(self, index: int) -> None:
        from PySide6.QtWidgets import QInputDialog

        if index == self.tabs.indexOf(self.neko):
            return
        text, ok = QInputDialog.getText(self, "Rename tab", "Tab name", text=self.tabs.tabText(index))
        if ok and text.strip():
            self.tabs.setTabText(index, text.strip())

    def _tab_changed(self, _index: int) -> None:
        self._status()
        self._focus_term()

    def _focus_term(self) -> None:
        page = self.current_page()
        if page:
            page.focus_term()

    def _status(self) -> None:
        page = self.current_page()
        where = page.view._cwd if page else ""
        provider = "LM Studio" if self.config.provider == "lmstudio" else "OpenAI-compatible"
        active = self.config.active()
        model = active.model or "auto"
        self.status_bar.showMessage(f"  {where}    {self.config.neko_name} · {provider} · {model}")

    def open_settings(self) -> None:
        dialog = SettingsDialog(self.config, self)
        if dialog.exec():
            self.config = dialog.config
            self.neko.apply_config(self.config)
            self.tabs.setTabText(self.tabs.indexOf(self.neko), self.config.neko_name)
            self.apply_theme()
            from nyapsole.config import save_config

            save_config(self.config)

    def about(self) -> None:
        QMessageBox.about(
            self,
            "Nyapsole",
            f"<b>Nyapsole {__version__}</b><br>"
            "A Linux terminal with Mochi, a catgirl who actually reads the scrollback.<br><br>"
            "Backends: LM Studio and any OpenAI-compatible API.<br>"
            "<a href='https://github.com/jtjumper/nyapsole'>github.com/jtjumper/nyapsole</a>",
        )

    def closeEvent(self, event) -> None:
        from nyapsole.config import save_config

        save_config(self.config)
        for index in range(self.tabs.count()):
            widget = self.tabs.widget(index)
            if isinstance(widget, TerminalPage):
                widget.view.shutdown()
        event.accept()
