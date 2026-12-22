"""CPU-only GGUF chat. The model file is chosen in Settings and run with llama.cpp."""

from __future__ import annotations

import gc
import os
import struct
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from nyapsole.config import ModelSpec


class LlmError(Exception):
    pass


@dataclass
class ChatMessage:
    role: str
    content: str


@dataclass
class GgufInfo:
    path: Path
    size: int
    name: str
    architecture: str
    quant: str
    context: int

    def summary(self) -> str:
        label = self.name or self.path.name
        bits = [label]
        if self.architecture:
            bits.append(self.architecture)
        if self.quant:
            bits.append(self.quant)
        if self.context:
            bits.append(f"trained context {self.context}")
        bits.append(_format_bytes(self.size))
        return " · ".join(bits)


_FTYPE = {
    0: "F32",
    1: "F16",
    2: "Q4_0",
    3: "Q4_1",
    7: "Q8_0",
    8: "Q5_0",
    9: "Q5_1",
    10: "Q2_K",
    11: "Q3_K",
    12: "Q4_K",
    13: "Q5_K",
    14: "Q6_K",
    15: "IQ2_XXS",
    16: "IQ2_XS",
    17: "IQ3_XXS",
    18: "IQ1_S",
    19: "IQ4_NL",
    20: "IQ3_S",
    21: "IQ2_S",
    22: "IQ4_XS",
    23: "IQ1_M",
}

_SCALAR = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}

_lock = threading.Lock()
_llama = None
_loaded_key: tuple[str, int, int] | None = None


def _format_bytes(n: int) -> str:
    if n < 1024 * 1024:
        return f"{n / 1024:.0f} KB"
    if n < 1024 ** 3:
        return f"{n / (1024 ** 2):.1f} MB"
    return f"{n / (1024 ** 3):.2f} GB"


def model_file(path: str) -> Path:
    text = (path or "").strip()
    if not text:
        raise LlmError("No model selected. Open Settings and choose a .gguf file.")
    file = Path(text).expanduser()
    if not file.is_file():
        raise LlmError(f"Model file not found: {file}")
    return file


def _read_exact(handle, n: int) -> bytes:
    buf = handle.read(n)
    if len(buf) != n:
        raise LlmError("The file ended before the GGUF header finished.")
    return buf


def _read_string(handle) -> str:
    (n,) = struct.unpack("<Q", _read_exact(handle, 8))
    if n > 1_000_000:
        raise LlmError("GGUF string is unexpectedly long.")
    return _read_exact(handle, n).decode("utf-8", "replace")


def _read_value(handle, vtype: int):
    if vtype == 8:
        return _read_string(handle)
    if vtype == 9:
        (subtype,) = struct.unpack("<I", _read_exact(handle, 4))
        (count,) = struct.unpack("<Q", _read_exact(handle, 8))
        if count > 200_000:
            raise LlmError("GGUF metadata is larger than Nyapsole will scan.")
        scalar = _SCALAR.get(subtype)
        if scalar is not None:
            handle.seek(scalar * count, 1)
            return None
        if subtype in {8, 9}:
            for _ in range(count):
                _read_value(handle, subtype)
            return None
        raise LlmError(f"Unsupported GGUF array type {subtype}.")
    size = _SCALAR.get(vtype)
    if size is None:
        raise LlmError(f"Unsupported GGUF value type {vtype}.")
    raw = _read_exact(handle, size)
    if vtype in {4, 10}:
        return struct.unpack("<I" if vtype == 4 else "<Q", raw)[0]
    if vtype == 7:
        return raw[0] != 0
    return None


def inspect_gguf(path: str) -> GgufInfo:
    file = model_file(path)
    size = file.stat().st_size
    meta: dict[str, object] = {}
    with file.open("rb") as handle:
        if handle.read(4) != b"GGUF":
            raise LlmError("That file is not a GGUF model. Choose a .gguf file.")
        (version,) = struct.unpack("<I", _read_exact(handle, 4))
        if version < 2:
            raise LlmError(f"GGUF version {version} is too old. Export a current GGUF.")
        _tensor_count, kv_count = struct.unpack("<QQ", _read_exact(handle, 16))
        for _ in range(min(kv_count, 512)):
            if handle.tell() > 8_000_000:
                break
            key = _read_string(handle)
            (vtype,) = struct.unpack("<I", _read_exact(handle, 4))
            meta[key] = _read_value(handle, vtype)
    architecture = meta.get("general.architecture")
    arch = architecture if isinstance(architecture, str) else ""
    name = meta.get("general.name")
    if not isinstance(name, str) or not name.strip():
        base = meta.get("general.basename")
        name = base if isinstance(base, str) else ""
    ftype = meta.get("general.file_type")
    quant = _FTYPE.get(ftype, "") if isinstance(ftype, int) else ""
    ctx = meta.get(f"{arch}.context_length") if arch else None
    context = int(ctx) if isinstance(ctx, int) else 0
    return GgufInfo(file, size, name.strip(), arch, quant, context)


def _threads(requested: int) -> int:
    if requested > 0:
        return requested
    cpus = os.cpu_count() or 2
    return max(1, cpus - 1)


def _close_locked() -> None:
    global _llama, _loaded_key
    engine = _llama
    _llama = None
    _loaded_key = None
    if engine is None:
        return
    close = getattr(engine, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass
    del engine
    gc.collect()


def _engine(spec: ModelSpec):
    """Caller holds _lock."""
    global _llama, _loaded_key
    path = model_file(spec.path)
    info = inspect_gguf(str(path))
    threads = _threads(spec.n_threads)
    n_ctx = min(32768, max(256, int(spec.n_ctx)))
    key = (str(path.resolve()), n_ctx, threads)
    if _llama is not None and _loaded_key == key:
        return _llama
    _close_locked()
    try:
        from llama_cpp import Llama
    except ImportError as exc:
        raise LlmError(
            "The CPU runtime is missing. From the Nyapsole source tree: pip install -r requirements.txt"
        ) from exc
    try:
        engine = Llama(
            model_path=str(info.path),
            n_ctx=n_ctx,
            n_threads=threads,
            n_gpu_layers=0,
            verbose=False,
        )
    except Exception as exc:
        raise LlmError(f"Couldn't load the model on the CPU: {exc}") from exc
    _llama = engine
    _loaded_key = key
    return engine


def check_model(spec: ModelSpec) -> str:
    summary = inspect_gguf(spec.path).summary()
    with _lock:
        _engine(spec)
    threads = _threads(spec.n_threads)
    return f"{summary}\nLoaded on the CPU ({threads} threads, context {spec.n_ctx}). GPU offload is off."


def stream_chat(
    spec: ModelSpec,
    messages: list[ChatMessage],
    temperature: float,
) -> Iterator[str]:
    payload = [{"role": m.role, "content": m.content} for m in messages if m.content.strip()]
    if not payload:
        raise LlmError("Nothing to send.")
    temp = min(2.0, max(0.0, float(temperature)))
    with _lock:
        engine = _engine(spec)
        try:
            chunks = engine.create_chat_completion(
                messages=payload,
                temperature=temp,
                stream=True,
                max_tokens=1024,
            )
        except Exception as exc:
            raise LlmError(f"The model failed to start: {exc}") from exc
        yielded = False
        try:
            for chunk in chunks:
                choices = []
                if isinstance(chunk, dict):
                    choices = chunk.get("choices") or []
                if not choices:
                    continue
                choice = choices[0] if isinstance(choices[0], dict) else {}
                delta = (choice.get("delta") or {}).get("content") or ""
                if not delta:
                    delta = (choice.get("message") or {}).get("content") or ""
                if delta:
                    yielded = True
                    yield str(delta)
        except LlmError:
            raise
        except Exception as exc:
            raise LlmError(f"Generation stopped: {exc}") from exc
        if not yielded:
            raise LlmError("The model returned no text.")


def collect_stream(
    spec: ModelSpec,
    messages: list[ChatMessage],
    temperature: float,
    on_delta: Callable[[str], None],
) -> str:
    parts: list[str] = []
    for delta in stream_chat(spec, messages, temperature):
        parts.append(delta)
        on_delta(delta)
    return "".join(parts)
