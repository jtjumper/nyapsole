"""Headless checks for the screen, OSC sniffer, a real PTY, and the CPU model file."""

from __future__ import annotations

import os
import struct
import tempfile
import time
import unittest
from pathlib import Path

import pyte

from nyapsole import config as cfgmod
from nyapsole.llm import ChatMessage, LlmError, inspect_gguf, stream_chat
from nyapsole.osc import OscSniffer
from nyapsole.pty_session import PtySession, shell_environ
from nyapsole.screen import NekoScreen


class OscTests(unittest.TestCase):
    def test_cwd_and_exit(self) -> None:
        sniffer = OscSniffer()
        self.assertEqual(sniffer.feed("\x1b]7;file://box/home/me\x07"), [("cwd", "/home/me")])
        # First prompt is ignored.
        self.assertEqual(sniffer.feed("\x1b]133;D;0\x07"), [])
        self.assertEqual(sniffer.feed("\x1b]133;D;2\x07"), [("exit", "2")])

    def test_split_osc(self) -> None:
        sniffer = OscSniffer()
        self.assertEqual(sniffer.feed("\x1b]7;file://h"), [])
        self.assertEqual(sniffer.feed("/tmp/proj\x07"), [("cwd", "/tmp/proj")])


class ScreenTests(unittest.TestCase):
    def test_scrollback_and_alt(self) -> None:
        screen = NekoScreen(8, 3, history=20)
        stream = pyte.Stream(screen)
        stream.feed("one\r\ntwo\r\nthree\r\nfour\r\n")
        text = "\n".join("".join(ch.data for ch in screen.line_at(i)).rstrip() for i in range(screen.document_length))
        self.assertIn("one", text)
        self.assertIn("four", text)
        stream.feed("\x1b[?1049h")
        self.assertTrue(screen._alt)
        stream.feed("vimmy")
        self.assertIn("vimmy", "".join(screen.display))
        stream.feed("\x1b[?1049l")
        self.assertFalse(screen._alt)
        restored = "\n".join(screen.display)
        self.assertNotIn("vimmy", restored)


class PtyTests(unittest.TestCase):
    def test_echo(self) -> None:
        session = PtySession(["/bin/bash", "-c", "printf 'hello-nyapsole\\n'"], "/", 24, 80)
        chunks = []
        deadline = time.time() + 4
        while time.time() < deadline and session.alive:
            chunk = session.read_ready(0.2)
            if chunk:
                chunks.append(chunk)
        data = b"".join(chunks)
        session.close()
        session.poll()
        self.assertIn(b"hello-nyapsole", data)
        screen = NekoScreen(40, 8)
        pyte.Stream(screen).feed(data.decode())
        self.assertTrue(any("hello-nyapsole" in line for line in screen.display))

    def test_shell_does_not_inherit_bundled_libs(self) -> None:
        saved_ld = os.environ.get("LD_LIBRARY_PATH")
        saved_orig = os.environ.get("NYAPSOLE_ORIG_LD_LIBRARY_PATH")
        try:
            os.environ["NYAPSOLE_ORIG_LD_LIBRARY_PATH"] = "/opt/custom/lib"
            os.environ["LD_LIBRARY_PATH"] = (
                "/tmp/.mount_Nyapsole/usr/bin/nyapsole/_internal:/tmp/.mount_Nyapsole/usr/lib:/opt/custom/lib"
            )
            env = shell_environ({})
            self.assertEqual(env["LD_LIBRARY_PATH"], "/opt/custom/lib")
            self.assertNotIn("NYAPSOLE_ORIG_LD_LIBRARY_PATH", env)

            os.environ["NYAPSOLE_ORIG_LD_LIBRARY_PATH"] = ""
            session = PtySession(
                ["/bin/bash", "-c", "printf '%s\\n' \"${LD_LIBRARY_PATH-unset}\""],
                "/",
                24,
                80,
            )
            chunks = []
            deadline = time.time() + 4
            while time.time() < deadline and session.alive:
                chunk = session.read_ready(0.2)
                if chunk:
                    chunks.append(chunk)
            session.close()
            session.poll()
            text = b"".join(chunks).decode(errors="replace")
            self.assertIn("unset", text)
            self.assertNotIn("_internal", text)
        finally:
            if saved_ld is None:
                os.environ.pop("LD_LIBRARY_PATH", None)
            else:
                os.environ["LD_LIBRARY_PATH"] = saved_ld
            if saved_orig is None:
                os.environ.pop("NYAPSOLE_ORIG_LD_LIBRARY_PATH", None)
            else:
                os.environ["NYAPSOLE_ORIG_LD_LIBRARY_PATH"] = saved_orig


class ModelTests(unittest.TestCase):
    def test_gguf_header_and_config(self) -> None:
        def gguf_string(text: str) -> bytes:
            raw = text.encode()
            return struct.pack("<Q", len(raw)) + raw

        blob = b"GGUF" + struct.pack("<I", 3) + struct.pack("<QQ", 0, 4)
        blob += gguf_string("general.architecture") + struct.pack("<I", 8) + gguf_string("llama")
        blob += gguf_string("general.name") + struct.pack("<I", 8) + gguf_string("Mochi Tiny")
        blob += gguf_string("general.file_type") + struct.pack("<I", 4) + struct.pack("<I", 12)
        blob += gguf_string("llama.context_length") + struct.pack("<I", 4) + struct.pack("<I", 2048)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mochi.gguf"
            path.write_bytes(blob)
            info = inspect_gguf(str(path))
            self.assertEqual(info.name, "Mochi Tiny")
            self.assertEqual(info.architecture, "llama")
            self.assertEqual(info.quant, "Q4_K")
            self.assertEqual(info.context, 2048)
            self.assertIn("Mochi Tiny", info.summary())

            junk = Path(tmp) / "notes.txt"
            junk.write_text("hello", encoding="utf-8")
            with self.assertRaises(LlmError):
                inspect_gguf(str(junk))
            with self.assertRaises(LlmError):
                list(stream_chat(cfgmod.ModelSpec("", 2048, 0), [ChatMessage("user", "hi")], 0.7))

            old_dir, old_path, old_chat = cfgmod.CONFIG_DIR, cfgmod.CONFIG_PATH, cfgmod.CHAT_PATH
            cfgmod.CONFIG_DIR = Path(tmp)
            cfgmod.CONFIG_PATH = Path(tmp) / "config.json"
            cfgmod.CHAT_PATH = Path(tmp) / "chat.json"
            try:
                cfgmod.CONFIG_PATH.write_text(
                    '{"provider": "openai", "openai_key": "sk-test", "n_ctx": 90000, "model_path": "  '
                    + str(path)
                    + '  "}',
                    encoding="utf-8",
                )
                loaded = cfgmod.load_config()
                self.assertEqual(loaded.model_path, str(path))
                self.assertEqual(loaded.n_ctx, 32768)
                self.assertFalse(hasattr(loaded, "provider"))
                loaded.n_threads = 3
                cfgmod.save_config(loaded)
                saved = cfgmod.CONFIG_PATH.read_text(encoding="utf-8")
                self.assertNotIn("openai", saved)
                self.assertNotIn("sk-test", saved)
                self.assertIn("mochi.gguf", saved)
                mode = os.stat(cfgmod.CONFIG_PATH).st_mode & 0o777
                self.assertEqual(mode, 0o600)
            finally:
                cfgmod.CONFIG_DIR, cfgmod.CONFIG_PATH, cfgmod.CHAT_PATH = old_dir, old_path, old_chat


if __name__ == "__main__":
    unittest.main()
