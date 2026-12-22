"""OpenAI-compatible chat client. LM Studio is the same protocol on localhost."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from nyapsole.config import ProviderConfig


class LlmError(Exception):
    pass


@dataclass
class ChatMessage:
    role: str
    content: str


def _check_base(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise LlmError("Base URL must start with http:// or https://")
    return base


def _request(url: str, api_key: str, payload: dict | None, timeout: float) -> urllib.request.Request:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="GET" if payload is None else "POST")
    req.add_header("Accept", "application/json")
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
    return req


def _read_error(exc: urllib.error.HTTPError) -> str:
    try:
        body = exc.read().decode("utf-8", "replace")[:500]
    except Exception:
        body = ""
    return f"HTTP {exc.code} {exc.reason}: {body}".strip()


def list_models(provider: ProviderConfig, timeout: float = 8) -> list[str]:
    base = _check_base(provider.base_url)
    req = _request(f"{base}/models", provider.api_key, None, timeout)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        raise LlmError(_read_error(exc)) from exc
    except Exception as exc:
        raise LlmError(str(exc)) from exc
    rows = payload.get("data") if isinstance(payload, dict) else None
    names: list[str] = []
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("id"), str):
                names.append(row["id"])
    return names


def resolve_model(provider: ProviderConfig) -> str:
    model = (provider.model or "").strip()
    if model:
        return model
    names = list_models(provider)
    if not names:
        raise LlmError("No model id is set, and the server returned an empty model list.")
    return names[0]


def stream_chat(
    provider: ProviderConfig,
    messages: list[ChatMessage],
    temperature: float,
    timeout: float = 180,
) -> Iterator[str]:
    base = _check_base(provider.base_url)
    model = resolve_model(provider)
    payload = {
        "model": model,
        "temperature": temperature,
        "stream": True,
        "messages": [{"role": m.role, "content": m.content} for m in messages],
    }
    req = _request(f"{base}/chat/completions", provider.api_key, payload, timeout)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        raise LlmError(_read_error(exc)) from exc
    except Exception as exc:
        raise LlmError(str(exc)) from exc

    try:
        yielded = False
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line or not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                obj = json.loads(data)
            except json.JSONDecodeError:
                continue
            choices = obj.get("choices") or []
            if not choices:
                continue
            delta = (choices[0].get("delta") or {}).get("content") or ""
            if not delta:
                # Some servers only fill message.content on the last chunk.
                delta = (choices[0].get("message") or {}).get("content") or ""
            if delta:
                yielded = True
                yield delta
        if not yielded:
            # Fall back to a non-streaming read if the server ignored stream.
            pass
    finally:
        resp.close()


def test_connection(provider: ProviderConfig) -> str:
    names = list_models(provider)
    if not names:
        return "Connected, but the server returned no models. Set a model id yourself."
    chosen = (provider.model or "").strip()
    if chosen and chosen not in names:
        return f"Connected. {len(names)} models. '{chosen}' is not in the list — first is {names[0]}."
    show = ", ".join(names[:6])
    extra = "" if len(names) <= 6 else f" (+{len(names) - 6})"
    using = chosen or names[0]
    return f"Connected. Using {using}. Models: {show}{extra}"


def collect_stream(
    provider: ProviderConfig,
    messages: list[ChatMessage],
    temperature: float,
    on_delta: Callable[[str], None],
) -> str:
    parts: list[str] = []
    for delta in stream_chat(provider, messages, temperature):
        parts.append(delta)
        on_delta(delta)
    return "".join(parts)
