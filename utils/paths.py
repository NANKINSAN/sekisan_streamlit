"""Path resolution utilities supporting both standard Python and PyInstaller frozen execution."""

from __future__ import annotations

import sys
from pathlib import Path


def get_resource_path(relative_path: str = "") -> Path:
    """Resolve a bundled resource path for standard execution or PyInstaller (--onedir/--onefile)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base_dir = Path(sys._MEIPASS)
    else:
        base_dir = Path(__file__).resolve().parent.parent
    return base_dir / relative_path if relative_path else base_dir


def get_app_data_dir() -> Path:
    """Resolve the writable application data directory (next to .exe when frozen, project root otherwise)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_db_path(filename: str = "sekisan.db") -> Path:
    """Return the path to the SQLite database file."""
    return get_app_data_dir() / filename
