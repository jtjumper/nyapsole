"""Tiny, escaped markdown for chat bubbles. Code fences stay monospaced."""

from __future__ import annotations

import html
import re

_FENCE = re.compile(r"```([^\n`]*)\n(.*?)```", re.S)
_INLINE = re.compile(r"`([^`\n]+)`")
_BOLD = re.compile(r"\*\*([^*]+)\*\*")


def to_html(text: str) -> str:
    escaped = html.escape(text or "")
    blocks: list[str] = []

    def fence(match: re.Match) -> str:
        blocks.append(match.group(2).rstrip("\n"))
        return f"@@CODE{len(blocks) - 1}@@"

    # Fences were escaped, so the markers are still ``` in escaped text.
    escaped = _FENCE.sub(fence, escaped)
    escaped = _INLINE.sub(r"<code>\1</code>", escaped)
    escaped = _BOLD.sub(r"<b>\1</b>", escaped)
    escaped = escaped.replace("\n", "<br>")
    for index, block in enumerate(blocks):
        escaped = escaped.replace(
            f"@@CODE{index}@@",
            f"<pre style='font-family: monospace;'>{block}</pre>",
        )
    return escaped


def code_blocks(text: str) -> list[str]:
    return [m.group(2).rstrip("\n") for m in re.finditer(r"```[^\n`]*\n(.*?)```", text or "", re.S)]
