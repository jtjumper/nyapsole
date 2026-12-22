"""Headless checks for the screen, OSC sniffer, and a real PTY."""

from __future__ import annotations

import os
import time
import unittest

import pyte

from nyapsole.osc import OscSniffer
from nyapsole.pty_session import PtySession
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


if __name__ == "__main__":
    unittest.main()
