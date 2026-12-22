"""Model file, theme, and shell settings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QDoubleSpinBox,
    QVBoxLayout,
    QWidget,
)

from nyapsole.config import Config, ModelSpec, save_config
from nyapsole.llm import LlmError, check_model
from nyapsole.theme import THEMES


class _CheckThread(QThread):
    ok = Signal(str)
    fail = Signal(str)

    def __init__(self, spec: ModelSpec) -> None:
        super().__init__()
        self.spec = spec

    def run(self) -> None:
        try:
            self.ok.emit(check_model(self.spec))
        except LlmError as exc:
            self.fail.emit(str(exc))
        except Exception as exc:
            self.fail.emit(str(exc))


class SettingsDialog(QDialog):
    def __init__(self, config: Config, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nyapsole settings")
        self.resize(560, 560)
        self.config = config
        self._thread: _CheckThread | None = None

        root = QVBoxLayout(self)
        form = QFormLayout()

        self.model_path = QLineEdit(config.model_path)
        self.model_path.setPlaceholderText("No model selected")
        browse = QPushButton("Choose…")
        browse.clicked.connect(self._browse)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model_path, 1)
        model_row.addWidget(browse)
        model_wrap = QWidget()
        model_wrap.setLayout(model_row)

        self.n_ctx = QSpinBox()
        self.n_ctx.setRange(256, 32768)
        self.n_ctx.setSingleStep(256)
        self.n_ctx.setValue(config.n_ctx)

        self.n_threads = QSpinBox()
        self.n_threads.setRange(0, 64)
        self.n_threads.setSpecialValueText("Auto")
        self.n_threads.setValue(config.n_threads)

        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0, 2)
        self.temperature.setSingleStep(0.1)
        self.temperature.setValue(config.temperature)

        self.context_lines = QSpinBox()
        self.context_lines.setRange(10, 2000)
        self.context_lines.setValue(config.context_lines)
        self.include_context = QCheckBox("Send recent terminal output with each message")
        self.include_context.setChecked(config.include_terminal_context)

        self.neko_name = QLineEdit(config.neko_name)
        self.theme = QComboBox()
        for key, pal in THEMES.items():
            self.theme.addItem(pal.label, key)
        index = self.theme.findData(config.theme)
        if index >= 0:
            self.theme.setCurrentIndex(index)

        self.font_size = QSpinBox()
        self.font_size.setRange(8, 32)
        self.font_size.setValue(config.font_size)
        self.shell = QLineEdit(config.shell)
        self.shell.setPlaceholderText("Blank uses $SHELL")
        self.copy_on_select = QCheckBox("Copy to clipboard when you select text")
        self.copy_on_select.setChecked(config.copy_on_select)

        form.addRow("Model file", model_wrap)
        form.addRow("Context", self.n_ctx)
        form.addRow("CPU threads", self.n_threads)
        form.addRow("Temperature", self.temperature)
        form.addRow("Context lines", self.context_lines)
        form.addRow("", self.include_context)
        form.addRow("Companion name", self.neko_name)
        form.addRow("Theme", self.theme)
        form.addRow("Font size", self.font_size)
        form.addRow("Shell", self.shell)
        form.addRow("", self.copy_on_select)
        root.addLayout(form)

        self.status = QLabel(
            "Pick a .gguf file. Mochi loads it with llama.cpp on the CPU only — no server and no GPU offload. "
            "Auto threads keeps one core free for the terminal."
        )
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        check = QPushButton("Load model")
        check.clicked.connect(self._check)
        root.addWidget(check)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _browse(self) -> None:
        current = self.model_path.text().strip()
        start = str(Path.home())
        if current:
            parent = Path(current).expanduser().parent
            if parent.is_dir():
                start = str(parent)
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Choose a GGUF model",
            start,
            "GGUF models (*.gguf);;All files (*)",
        )
        if path:
            self.model_path.setText(path)

    def _spec(self) -> ModelSpec:
        return ModelSpec(self.model_path.text().strip(), int(self.n_ctx.value()), int(self.n_threads.value()))

    def _check(self) -> None:
        if self._thread and self._thread.isRunning():
            return
        self.status.setText("Loading the model on the CPU…")
        thread = _CheckThread(self._spec())
        thread.ok.connect(self.status.setText)
        thread.fail.connect(self.status.setText)
        self._thread = thread
        thread.start()

    def _save(self) -> None:
        self.config.model_path = self.model_path.text().strip()
        self.config.n_ctx = int(self.n_ctx.value())
        self.config.n_threads = int(self.n_threads.value())
        self.config.temperature = float(self.temperature.value())
        self.config.context_lines = int(self.context_lines.value())
        self.config.include_terminal_context = self.include_context.isChecked()
        self.config.neko_name = self.neko_name.text().strip() or "Mochi"
        self.config.theme = self.theme.currentData()
        self.config.font_size = int(self.font_size.value())
        self.config.shell = self.shell.text().strip()
        self.config.copy_on_select = self.copy_on_select.isChecked()
        save_config(self.config)
        self.accept()
