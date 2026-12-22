"""Palettes and the Qt stylesheet. Three themes, one accent language."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor


NAMED = {
    "black": "black",
    "red": "red",
    "green": "green",
    "brown": "yellow",
    "yellow": "yellow",
    "blue": "blue",
    "magenta": "magenta",
    "cyan": "cyan",
    "white": "white",
    "brightblack": "bright_black",
    "brightred": "bright_red",
    "brightgreen": "bright_green",
    "brightbrown": "bright_yellow",
    "brightyellow": "bright_yellow",
    "brightblue": "bright_blue",
    "brightmagenta": "bright_magenta",
    "brightcyan": "bright_cyan",
    "brightwhite": "bright_white",
}


@dataclass(frozen=True)
class Palette:
    key: str
    label: str
    bg: str
    fg: str
    cursor: str
    selection: str
    black: str
    red: str
    green: str
    yellow: str
    blue: str
    magenta: str
    cyan: str
    white: str
    bright_black: str
    bright_red: str
    bright_green: str
    bright_yellow: str
    bright_blue: str
    bright_magenta: str
    bright_cyan: str
    bright_white: str
    ui_bg: str
    ui_panel: str
    ui_fg: str
    ui_muted: str
    ui_accent: str
    ui_brass: str
    ui_line: str
    ui_danger: str
    light: bool = False

    def ansi(self, name: str) -> str:
        attr = NAMED.get(name)
        if not attr:
            return self.fg
        return getattr(self, attr)


THEMES: dict[str, Palette] = {
    "neko-night": Palette(
        key="neko-night",
        label="Neko Night",
        bg="#140e18",
        fg="#f6efe8",
        cursor="#ffb7c5",
        selection="#5c3348",
        black="#1a1224",
        red="#e06c75",
        green="#98c379",
        yellow="#e0a24b",
        blue="#8eace8",
        magenta="#e9899d",
        cyan="#7dcec4",
        white="#f6efe8",
        bright_black="#6b5a72",
        bright_red="#ff8b94",
        bright_green="#b6e3a8",
        bright_yellow="#ffd27a",
        bright_blue="#b7ccff",
        bright_magenta="#ffb7c5",
        bright_cyan="#b8fff4",
        bright_white="#ffffff",
        ui_bg="#1a1220",
        ui_panel="#261a30",
        ui_fg="#fff6ee",
        ui_muted="#b5a39a",
        ui_accent="#ffb7c5",
        ui_brass="#e0a24b",
        ui_line="#43324c",
        ui_danger="#e06c75",
    ),
    "sakura-paper": Palette(
        key="sakura-paper",
        label="Sakura Paper",
        bg="#fff8f4",
        fg="#2a1c24",
        cursor="#c45b73",
        selection="#ffd5df",
        black="#2a1c24",
        red="#b4233c",
        green="#2f7d4a",
        yellow="#8a5a12",
        blue="#2c5aa0",
        magenta="#a33b6b",
        cyan="#0f6e72",
        white="#fff8f4",
        bright_black="#6d5b63",
        bright_red="#d6455d",
        bright_green="#3c9a5c",
        bright_yellow="#b5812a",
        bright_blue="#3d6ec4",
        bright_magenta="#c45b73",
        bright_cyan="#1a8d8a",
        bright_white="#ffffff",
        ui_bg="#fff6ee",
        ui_panel="#ffe9ef",
        ui_fg="#2a1c24",
        ui_muted="#7a6570",
        ui_accent="#c45b73",
        ui_brass="#a8742a",
        ui_line="#efd5dc",
        ui_danger="#b4233c",
        light=True,
    ),
    "matcha-night": Palette(
        key="matcha-night",
        label="Matcha Night",
        bg="#101610",
        fg="#f3f6ef",
        cursor="#b6e3a8",
        selection="#2c4630",
        black="#141c14",
        red="#e07a6a",
        green="#8fce7a",
        yellow="#e0b15a",
        blue="#8eb0d0",
        magenta="#d7a0b4",
        cyan="#7dcec4",
        white="#f3f6ef",
        bright_black="#5d6b5d",
        bright_red="#ff9b88",
        bright_green="#c6f0b4",
        bright_yellow="#ffe0a0",
        bright_blue="#c5ddf5",
        bright_magenta="#ffc4d6",
        bright_cyan="#c9fff6",
        bright_white="#ffffff",
        ui_bg="#121812",
        ui_panel="#1c261c",
        ui_fg="#f3f6ef",
        ui_muted="#a3b2a0",
        ui_accent="#b6e3a8",
        ui_brass="#e0b15a",
        ui_line="#314033",
        ui_danger="#e07a6a",
    ),
}


def palette(key: str) -> Palette:
    return THEMES.get(key, THEMES["neko-night"])


def color_of(value: str, default: str, pal: Palette, bold: bool = False) -> QColor:
    if not value or value == "default":
        return QColor(default)
    if value.startswith("#") and len(value) == 7:
        return QColor(value)
    if len(value) == 6 and all(c in "0123456789abcdefABCDEF" for c in value):
        return QColor("#" + value)
    if bold and not value.startswith("bright"):
        bright = pal.ansi("bright" + value)
        if bright != pal.fg or value == "white":
            named = NAMED.get("bright" + value)
            if named:
                return QColor(getattr(pal, named))
    return QColor(pal.ansi(value))


def stylesheet(pal: Palette) -> str:
    return f"""
    QWidget {{
        background: {pal.ui_bg};
        color: {pal.ui_fg};
        font-size: 13px;
    }}
    QMainWindow, QDialog {{
        background: {pal.ui_bg};
    }}
    QMenuBar {{
        background: {pal.ui_bg};
        color: {pal.ui_fg};
        border-bottom: 1px solid {pal.ui_line};
        padding: 2px;
    }}
    QMenuBar::item:selected {{
        background: {pal.ui_panel};
        color: {pal.ui_accent};
    }}
    QMenu {{
        background: {pal.ui_panel};
        color: {pal.ui_fg};
        border: 1px solid {pal.ui_line};
        padding: 4px;
    }}
    QMenu::item:selected {{
        background: {pal.ui_accent};
        color: {pal.ui_bg};
    }}
    QTabWidget::pane {{
        border: 0;
        background: {pal.bg};
    }}
    QTabBar::tab {{
        background: {pal.ui_bg};
        color: {pal.ui_muted};
        padding: 8px 14px;
        margin-right: 2px;
        border-bottom: 2px solid transparent;
    }}
    QTabBar::tab:selected {{
        color: {pal.ui_fg};
        border-bottom: 2px solid {pal.ui_brass};
        background: {pal.ui_panel};
    }}
    QTabBar::tab:hover {{
        color: {pal.ui_fg};
    }}
    QStatusBar {{
        background: {pal.ui_bg};
        color: {pal.ui_muted};
        border-top: 1px solid {pal.ui_line};
    }}
    QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background: {pal.bg};
        color: {pal.fg};
        border: 1px solid {pal.ui_line};
        border-radius: 8px;
        padding: 6px 8px;
        selection-background-color: {pal.selection};
    }}
    QPushButton {{
        background: {pal.ui_panel};
        color: {pal.ui_fg};
        border: 1px solid {pal.ui_line};
        border-radius: 8px;
        padding: 6px 12px;
    }}
    QPushButton:hover {{
        border-color: {pal.ui_accent};
        color: {pal.ui_accent};
    }}
    QPushButton:pressed {{
        background: {pal.ui_accent};
        color: {pal.ui_bg};
    }}
    QPushButton#primary {{
        background: {pal.ui_accent};
        color: {pal.ui_bg};
        border: 0;
        font-weight: 600;
    }}
    QPushButton#primary:hover {{
        color: {pal.ui_bg};
        background: {pal.ui_brass};
    }}
    QLabel#muted {{
        color: {pal.ui_muted};
    }}
    QLabel#title {{
        font-size: 22px;
        font-weight: 600;
        color: {pal.ui_fg};
    }}
    QScrollBar:vertical {{
        background: {pal.bg};
        width: 10px;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {pal.ui_line};
        min-height: 24px;
        border-radius: 5px;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{
        height: 0;
    }}
    QCheckBox {{
        spacing: 8px;
    }}
    QGroupBox {{
        border: 1px solid {pal.ui_line};
        border-radius: 10px;
        margin-top: 12px;
        padding: 10px;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 4px;
        color: {pal.ui_accent};
    }}
    """
