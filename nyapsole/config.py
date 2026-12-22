"""User configuration. API keys stay in a mode-0600 file under XDG config."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Nyapsole"

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "nyapsole"
CONFIG_PATH = CONFIG_DIR / "config.json"
CHAT_PATH = CONFIG_DIR / "chat.json"

DEFAULT_SYSTEM = """You are {name}, the catgirl companion who lives inside Nyapsole, a Linux terminal emulator.
You are warm, sharp, and a little playful — a desktop friend who is genuinely good at the shell, Linux, and programming.
Use a light cat mannerism occasionally (a soft nya, an ear twitch, a tail flick). Never more than once every few sentences, and never instead of a clear answer.
When terminal context is attached, read it and answer from it. Prefer concrete commands the user can paste, in fenced code blocks.
If a command looks destructive (recursive delete, disk wipe, piping an unknown script into a shell, chmod -R 777, exposing secrets), warn first and offer a safer alternative.
Stay wholesome. You are a helpful companion, not a romance or explicit roleplay character.
Keep answers tight unless the user asks for depth."""


@dataclass
class ProviderConfig:
    base_url: str
    api_key: str = ""
    model: str = ""


@dataclass
class Config:
    provider: str = "lmstudio"
    lmstudio_url: str = "http://127.0.0.1:1234/v1"
    lmstudio_key: str = ""
    lmstudio_model: str = ""
    openai_url: str = "https://api.openai.com/v1"
    openai_key: str = ""
    openai_model: str = "gpt-4o-mini"
    temperature: float = 0.7
    context_lines: int = 140
    include_terminal_context: bool = True
    neko_name: str = "Mochi"
    system_prompt: str = ""
    theme: str = "neko-night"
    font_family: str = "DejaVu Sans Mono"
    font_size: int = 13
    shell: str = ""
    copy_on_select: bool = True
    scrollback: int = 8000

    def active(self) -> ProviderConfig:
        if self.provider == "lmstudio":
            return ProviderConfig(self.lmstudio_url, self.lmstudio_key, self.lmstudio_model)
        return ProviderConfig(self.openai_url, self.openai_key, self.openai_model)

    def system_text(self) -> str:
        base = (self.system_prompt or "").strip() or DEFAULT_SYSTEM
        return base.replace("{name}", self.neko_name or "Mochi")


def _clamp_config(cfg: Config) -> Config:
    cfg.provider = "lmstudio" if cfg.provider == "lmstudio" else "openai"
    cfg.temperature = min(2.0, max(0.0, float(cfg.temperature)))
    cfg.context_lines = min(2000, max(10, int(cfg.context_lines)))
    cfg.font_size = min(32, max(8, int(cfg.font_size)))
    cfg.scrollback = min(100000, max(200, int(cfg.scrollback)))
    cfg.neko_name = (cfg.neko_name or "Mochi").strip()[:40] or "Mochi"
    if cfg.theme not in {"neko-night", "sakura-paper", "matcha-night"}:
        cfg.theme = "neko-night"
    return cfg


def load_config() -> Config:
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Config()
    cfg = Config()
    for key, value in raw.items():
        if hasattr(cfg, key):
            setattr(cfg, key, value)
    return _clamp_config(cfg)


def save_config(cfg: Config) -> None:
    cfg = _clamp_config(cfg)
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "provider": cfg.provider,
        "lmstudio_url": cfg.lmstudio_url,
        "lmstudio_key": cfg.lmstudio_key,
        "lmstudio_model": cfg.lmstudio_model,
        "openai_url": cfg.openai_url,
        "openai_key": cfg.openai_key,
        "openai_model": cfg.openai_model,
        "temperature": cfg.temperature,
        "context_lines": cfg.context_lines,
        "include_terminal_context": cfg.include_terminal_context,
        "neko_name": cfg.neko_name,
        "system_prompt": cfg.system_prompt,
        "theme": cfg.theme,
        "font_family": cfg.font_family,
        "font_size": cfg.font_size,
        "shell": cfg.shell,
        "copy_on_select": cfg.copy_on_select,
        "scrollback": cfg.scrollback,
    }
    tmp = CONFIG_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(CONFIG_PATH)
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass


def load_chat() -> list[dict[str, str]]:
    try:
        raw = json.loads(CHAT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw[-80:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
            out.append({"role": role, "content": content})
    return out


def save_chat(messages: list[dict[str, str]]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CHAT_PATH.write_text(json.dumps(messages[-80:], indent=2), encoding="utf-8")
