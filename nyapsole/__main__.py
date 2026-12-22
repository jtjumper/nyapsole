"""Launch Nyapsole."""

from __future__ import annotations

import sys
import traceback

from nyapsole.config import CONFIG_DIR


def _excepthook(exc_type, exc, tb) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with (CONFIG_DIR / "crash.log").open("a", encoding="utf-8") as handle:
            traceback.print_exception(exc_type, exc, tb, file=handle)
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc, tb)


def main() -> None:
    sys.excepthook = _excepthook
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from nyapsole.main_window import MainWindow

    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    app = QApplication(sys.argv)
    app.setApplicationName("Nyapsole")
    app.setOrganizationName("Nyapsole")
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
