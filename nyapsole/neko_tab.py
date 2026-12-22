"""Mochi's tab: portrait, mood, and a streaming chat with the shell in context."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QThread, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from nyapsole.config import Config, load_chat, save_chat
from nyapsole.llm import ChatMessage, LlmError, collect_stream
from nyapsole.markdown import code_blocks, to_html
from nyapsole.paths import asset_path

MOODS = {
    "idle": ("mochi-idle.jpg", "Ears up. I'm here if the shell gets weird."),
    "happy": ("mochi-happy.jpg", "That one landed cleanly."),
    "think": ("mochi-think.jpg", "Let me look at that…"),
    "concern": ("mochi-concern.jpg", "Hmm. Non-zero. We'll sort it out."),
    "explain": ("mochi-explain.jpg", "Here's the useful part."),
}


class _ChatThread(QThread):
    delta = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, config: Config, messages: list[ChatMessage]) -> None:
        super().__init__()
        self.config = config
        self.messages = messages

    def run(self) -> None:
        try:
            text = collect_stream(
                self.config.active(),
                self.messages,
                self.config.temperature,
                lambda piece: self.delta.emit(piece),
            )
            self.finished_ok.emit(text)
        except LlmError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(str(exc))


class NekoTab(QWidget):
    def __init__(self, config: Config, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.messages: list[dict[str, str]] = load_chat()
        self._thread: _ChatThread | None = None
        self._context_provider = lambda: ("", "")
        self._mood = "idle"

        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(14)

        side = QVBoxLayout()
        self.portrait = QLabel()
        self.portrait.setAlignment(Qt.AlignCenter)
        self.portrait.setMinimumSize(220, 280)
        self.portrait.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        self.name_label = QLabel(config.neko_name)
        self.name_label.setObjectName("title")
        self.name_label.setAlignment(Qt.AlignCenter)
        self.mood_label = QLabel()
        self.mood_label.setObjectName("muted")
        self.mood_label.setWordWrap(True)
        self.mood_label.setAlignment(Qt.AlignCenter)
        side.addWidget(self.portrait)
        side.addWidget(self.name_label)
        side.addWidget(self.mood_label)
        for text, prompt in (
            ("Explain the last output", "Explain the recent terminal output. What happened, and what matters?"),
            ("Why did it fail?", "The last command may have failed. Explain why, using the terminal context, and give the next command."),
            ("Suggest a command", "Suggest the single most useful next command for what I'm doing. One command, then one sentence."),
            ("Make it safer", "If the recent commands are risky, rewrite them in a safer form and say what you changed."),
        ):
            button = QPushButton(text)
            button.clicked.connect(lambda _checked=False, p=prompt: self.send_prompt(p))
            side.addWidget(button)
        clear = QPushButton("Clear chat")
        clear.clicked.connect(self.clear_chat)
        side.addWidget(clear)
        side.addStretch(1)
        side_wrap = QWidget()
        side_wrap.setLayout(side)
        side_wrap.setFixedWidth(280)

        chat_col = QVBoxLayout()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.transcript = QWidget()
        self.transcript_layout = QVBoxLayout(self.transcript)
        self.transcript_layout.setAlignment(Qt.AlignTop)
        self.transcript_layout.addStretch(1)
        self.scroll.setWidget(self.transcript)
        chat_col.addWidget(self.scroll, 1)

        input_row = QHBoxLayout()
        self.input = QTextEdit()
        self.input.setPlaceholderText(f"Ask {config.neko_name} about a command, an error, or what to try next…")
        self.input.setFixedHeight(72)
        self.input.installEventFilter(self)
        send = QPushButton("Send")
        send.setObjectName("primary")
        send.clicked.connect(self.send_input)
        self.send_button = send
        input_row.addWidget(self.input, 1)
        input_row.addWidget(send)
        chat_col.addLayout(input_row)

        root.addWidget(side_wrap)
        root.addLayout(chat_col, 1)
        self.set_mood("idle")
        for message in self.messages:
            self._add_bubble(message["role"], message["content"])

    def eventFilter(self, obj, event) -> bool:
        if obj is self.input and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (event.modifiers() & Qt.ShiftModifier):
                self.send_input()
                return True
        return super().eventFilter(obj, event)

    def set_context_provider(self, provider) -> None:
        self._context_provider = provider

    def apply_config(self, config: Config) -> None:
        self.config = config
        self.name_label.setText(config.neko_name)
        self.input.setPlaceholderText(f"Ask {config.neko_name}…")

    def set_mood(self, mood: str) -> None:
        self._mood = mood if mood in MOODS else "idle"
        filename, caption = MOODS[self._mood]
        path = asset_path(filename)
        pixmap = QPixmap(str(path))
        if not pixmap.isNull():
            self.portrait.setPixmap(
                pixmap.scaled(self.portrait.width() or 240, 360, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
        self.mood_label.setText(caption)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.set_mood(self._mood)

    def note_exit(self, code: int) -> None:
        if self._thread and self._thread.isRunning():
            return
        self.set_mood("happy" if code == 0 else "concern")

    def send_prompt(self, text: str) -> None:
        self.input.setPlainText(text)
        self.send_input()

    def send_input(self) -> None:
        text = self.input.toPlainText().strip()
        if not text or (self._thread and self._thread.isRunning()):
            return
        self.input.clear()
        self._append("user", text)
        self.set_mood("think")
        self.send_button.setEnabled(False)
        context_title, context_body = self._context_provider()
        messages = [ChatMessage("system", self.config.system_text())]
        if self.config.include_terminal_context and context_body.strip():
            messages.append(
                ChatMessage(
                    "system",
                    f"Terminal context from {context_title or 'the active tab'}:\n```\n{context_body}\n```",
                )
            )
        for item in self.messages[-30:]:
            messages.append(ChatMessage(item["role"], item["content"]))
        # The newest user message is already in self.messages.
        thread = _ChatThread(self.config, messages)
        thread.delta.connect(self._on_delta)
        thread.finished_ok.connect(self._on_ok)
        thread.failed.connect(self._on_fail)
        self._thread = thread
        self._live = ""
        self._live_label = self._add_bubble("assistant", "")
        thread.start()

    def _append(self, role: str, content: str) -> None:
        self.messages.append({"role": role, "content": content})
        save_chat(self.messages)
        self._add_bubble(role, content)

    def _add_bubble(self, role: str, content: str) -> QLabel:
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 4, 0, 4)
        bubble = QLabel()
        bubble.setWordWrap(True)
        bubble.setTextFormat(Qt.RichText)
        bubble.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        bubble.setOpenExternalLinks(True)
        bubble.setText(to_html(content) if content else "…")
        bubble.setMaximumWidth(680)
        if role == "user":
            row.addStretch(1)
            row.addWidget(bubble)
        else:
            row.addWidget(bubble)
            row.addStretch(1)
        blocks = code_blocks(content)
        if blocks and role == "assistant":
            copy = QPushButton("Copy code")
            copy.clicked.connect(lambda _c=False, b="\n\n".join(blocks): self._copy(b))
            row.addWidget(copy)
        # Insert above the stretch.
        self.transcript_layout.insertWidget(self.transcript_layout.count() - 1, wrap)
        self._scroll_bottom()
        return bubble

    def _copy(self, text: str) -> None:
        from PySide6.QtGui import QGuiApplication

        QGuiApplication.clipboard().setText(text)

    def _on_delta(self, piece: str) -> None:
        self._live += piece
        if self._live_label is not None:
            self._live_label.setText(to_html(self._live))
            self._scroll_bottom()

    def _on_ok(self, text: str) -> None:
        if not text.strip():
            text = "I didn't get any text back from the model."
        self.messages.append({"role": "assistant", "content": text})
        save_chat(self.messages)
        if self._live_label is not None:
            self._live_label.setText(to_html(text))
        self.send_button.setEnabled(True)
        self.set_mood("explain")
        self._scroll_bottom()

    def _on_fail(self, message: str) -> None:
        hint = (
            f"I couldn't reach the model.\n\n{message}\n\n"
            "Open Settings and check the base URL. LM Studio's local server is usually "
            "http://127.0.0.1:1234/v1 with the server started and a model loaded. "
            "An OpenAI-compatible server (OpenAI, Ollama, llama.cpp) needs its own URL, key, and model id."
        )
        self.messages.append({"role": "assistant", "content": hint})
        save_chat(self.messages)
        if self._live_label is not None:
            self._live_label.setText(to_html(hint))
        self.send_button.setEnabled(True)
        self.set_mood("concern")

    def _scroll_bottom(self) -> None:
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def clear_chat(self) -> None:
        self.messages.clear()
        save_chat(self.messages)
        while self.transcript_layout.count() > 1:
            item = self.transcript_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self.set_mood("idle")
