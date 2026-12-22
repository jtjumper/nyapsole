"""Provider, theme, and shell settings."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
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

from nyapsole.config import Config, save_config
from nyapsole.llm import LlmError, ProviderConfig, list_models, test_connection
from nyapsole.theme import THEMES


class _NetThread(QThread):
    ok = Signal(str)
    fail = Signal(str)

    def __init__(self, kind: str, provider: ProviderConfig) -> None:
        super().__init__()
        self.kind = kind
        self.provider = provider

    def run(self) -> None:
        try:
            if self.kind == "test":
                self.ok.emit(test_connection(self.provider))
            else:
                names = list_models(self.provider)
                self.ok.emit("\n".join(names) if names else "")
        except LlmError as exc:
            self.fail.emit(str(exc))
        except Exception as exc:
            self.fail.emit(str(exc))


class SettingsDialog(QDialog):
    def __init__(self, config: Config, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nyapsole settings")
        self.resize(560, 640)
        self.config = config
        self._thread: _NetThread | None = None

        root = QVBoxLayout(self)
        form = QFormLayout()

        self.provider = QComboBox()
        self.provider.addItem("LM Studio", "lmstudio")
        self.provider.addItem("OpenAI-compatible", "openai")
        self.provider.setCurrentIndex(0 if config.provider == "lmstudio" else 1)
        self.provider.currentIndexChanged.connect(self._on_provider)
        self._shown = self.provider.currentData()

        self.preset = QComboBox()
        self.preset.addItem("Custom", "")
        self.preset.addItem("OpenAI", "https://api.openai.com/v1")
        self.preset.addItem("Ollama", "http://127.0.0.1:11434/v1")
        self.preset.addItem("llama.cpp server", "http://127.0.0.1:8080/v1")
        self.preset.currentIndexChanged.connect(self._apply_preset)

        self.url = QLineEdit()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.model = QLineEdit()
        self.show_key = QCheckBox("Show API key")
        self.show_key.toggled.connect(lambda on: self.key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))

        model_row = QHBoxLayout()
        model_row.addWidget(self.model, 1)
        list_btn = QPushButton("List models")
        list_btn.clicked.connect(self._list_models)
        model_row.addWidget(list_btn)
        model_wrap = QWidget()
        model_wrap.setLayout(model_row)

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

        form.addRow("Backend", self.provider)
        form.addRow("Preset", self.preset)
        form.addRow("Base URL", self.url)
        form.addRow("API key", self.key)
        form.addRow("", self.show_key)
        form.addRow("Model", model_wrap)
        form.addRow("Temperature", self.temperature)
        form.addRow("Context lines", self.context_lines)
        form.addRow("", self.include_context)
        form.addRow("Companion name", self.neko_name)
        form.addRow("Theme", self.theme)
        form.addRow("Font size", self.font_size)
        form.addRow("Shell", self.shell)
        form.addRow("", self.copy_on_select)
        root.addLayout(form)

        self.status = QLabel("LM Studio needs its local server running. OpenAI-compatible covers OpenAI, Ollama, and llama.cpp.")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        test = QPushButton("Test connection")
        test.clicked.connect(self._test)
        root.addWidget(test)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._sync_provider()

    def _current_provider(self) -> ProviderConfig:
        url = self.url.text().strip()
        key = self.key.text()
        model = self.model.text().strip()
        return ProviderConfig(url, key, model)

    def _on_provider(self) -> None:
        new = self.provider.currentData()
        if new == self._shown:
            return
        if self._shown == "lmstudio":
            self.config.lmstudio_url = self.url.text().strip() or self.config.lmstudio_url
            self.config.lmstudio_key = self.key.text()
            self.config.lmstudio_model = self.model.text().strip()
        else:
            self.config.openai_url = self.url.text().strip() or self.config.openai_url
            self.config.openai_key = self.key.text()
            self.config.openai_model = self.model.text().strip()
        self._shown = new
        self._sync_provider()

    def _sync_provider(self) -> None:
        kind = self.provider.currentData()
        self.preset.setEnabled(kind == "openai")
        if kind == "lmstudio":
            self.url.setText(self.config.lmstudio_url)
            self.key.setText(self.config.lmstudio_key)
            self.model.setText(self.config.lmstudio_model)
            self.url.setPlaceholderText("http://127.0.0.1:1234/v1")
            self.model.setPlaceholderText("Blank uses the first loaded model")
        else:
            self.url.setText(self.config.openai_url)
            self.key.setText(self.config.openai_key)
            self.model.setText(self.config.openai_model)
            self.url.setPlaceholderText("https://api.openai.com/v1")
            self.model.setPlaceholderText("gpt-4o-mini")

    def _apply_preset(self) -> None:
        url = self.preset.currentData()
        if url and self.provider.currentData() == "openai":
            self.url.setText(url)

    def _remember_fields(self) -> None:
        kind = self.provider.currentData()
        if kind == "lmstudio":
            self.config.lmstudio_url = self.url.text().strip() or "http://127.0.0.1:1234/v1"
            self.config.lmstudio_key = self.key.text()
            self.config.lmstudio_model = self.model.text().strip()
        else:
            self.config.openai_url = self.url.text().strip() or "https://api.openai.com/v1"
            self.config.openai_key = self.key.text()
            self.config.openai_model = self.model.text().strip()

    def _test(self) -> None:
        self._remember_fields()
        self._run("test", self._current_provider())

    def _list_models(self) -> None:
        self._remember_fields()
        self._run("list", self._current_provider())

    def _run(self, kind: str, provider: ProviderConfig) -> None:
        if self._thread and self._thread.isRunning():
            return
        self.status.setText("Contacting the server…")
        thread = _NetThread(kind, provider)
        thread.ok.connect(lambda text, k=kind: self._net_ok(k, text))
        thread.fail.connect(lambda text: self.status.setText(text))
        self._thread = thread
        thread.start()

    def _net_ok(self, kind: str, text: str) -> None:
        if kind == "list":
            names = [line for line in text.splitlines() if line.strip()]
            if not names:
                self.status.setText("Connected, but no models were returned.")
                return
            self.model.setText(names[0] if not self.model.text().strip() else self.model.text())
            self.status.setText("Models: " + ", ".join(names[:8]))
            return
        self.status.setText(text)

    def _save(self) -> None:
        self._remember_fields()
        self.config.provider = self.provider.currentData()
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
