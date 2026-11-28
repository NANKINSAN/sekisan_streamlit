"""Application logging setup writing to both sekisan_app.log (rotating) and stdout."""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from utils.paths import get_app_data_dir

_LOGGER_ROOT_NAME = "sekisan"
_CONFIGURED = False


def get_log_file_path() -> Path:
    """Return the path to the rotating log file."""
    env_path = os.environ.get("SEKISAN_LOG_PATH")
    if env_path:
        return Path(env_path)
    return get_app_data_dir() / "sekisan_app.log"


def _configure_root_logger() -> logging.Logger:
    global _CONFIGURED
    root = logging.getLogger(_LOGGER_ROOT_NAME)
    if _CONFIGURED and root.handlers:
        return root

    root.setLevel(logging.INFO)
    root.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler (stdout)
    if not any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler)
        for h in root.handlers
    ):
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setLevel(logging.INFO)
        stream_handler.setFormatter(formatter)
        root.addHandler(stream_handler)

    # Rotating file handler
    if not any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        try:
            log_path = get_log_file_path()
            log_path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                str(log_path),
                maxBytes=2 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
            file_handler.setLevel(logging.INFO)
            file_handler.setFormatter(formatter)
            root.addHandler(file_handler)
        except OSError:
            # Fall back to stdout-only logging if file path is not writable
            pass

    _CONFIGURED = True
    return root


def get_logger(module_name: str) -> logging.Logger:
    """Return a child logger under the 'sekisan' namespace."""
    _configure_root_logger()
    if module_name.startswith(f"{_LOGGER_ROOT_NAME}."):
        return logging.getLogger(module_name)
    return logging.getLogger(f"{_LOGGER_ROOT_NAME}.{module_name}")
