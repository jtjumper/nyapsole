"""Filesystem locations for source runs and PyInstaller bundles."""

from __future__ import annotations

import sys
from pathlib import Path


def package_root() -> Path:
    if getattr(sys, "frozen", False):
        meipass = Path(getattr(sys, "_MEIPASS"))
        bundled = meipass / "nyapsole"
        if bundled.exists():
            return bundled
        return meipass
    return Path(__file__).resolve().parent


def asset_path(name: str) -> Path:
    return package_root() / "assets" / name
