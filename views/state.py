"""Streamlit session_state initialization, error tracking, and unified estimate state helpers."""

from __future__ import annotations

import os
import traceback
from typing import Any

import streamlit as st

from controllers.estimate_controller import EstimateController, OptimisticLockError
from models.database import DatabaseManager
from models.tree_item import EstimateNode
from utils.logger import get_logger

logger = get_logger(__name__)

ESTIMATE_SELECT_KEY = "estimate_selector_widget"


def get_controller() -> EstimateController:
    """Return the session's EstimateController, creating one if needed."""
    if "controller" not in st.session_state:
        env_db_path = os.environ.get("SEKISAN_DB_PATH")
        db_manager = DatabaseManager(env_db_path) if env_db_path else DatabaseManager()
        st.session_state.controller = EstimateController(db_manager)
    return st.session_state.controller


def init_state() -> EstimateController:
    """Ensure all required session_state keys exist and return the controller."""
    controller = get_controller()

    defaults: dict[str, Any] = {
        "current_estimate_id": None,
        "estimate_name": "",
        "estimate_client_name": "",
        "estimate_version": "1.0",
        "estimate_author": "",
        "estimate_description": "",
        "loaded_updated_at": None,
        "roots": [],
        "is_dirty": False,
        "collapsed_uids": set(),
        "form_revision": 0,
        "lock_conflict_message": None,
        "flash_message": None,
        "last_error": None,
        "pending_focus_uid": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val

    return controller


def mark_dirty() -> None:
    """Mark the current estimate as having unsaved changes."""
    st.session_state.is_dirty = True


def set_flash(level: str, message: str) -> None:
    """Store a one-shot flash notification ('success', 'info', 'warning', 'error')."""
    st.session_state.flash_message = (level, message)


def record_error(exc: Exception, context: str) -> None:
    """Log exception with traceback and store it for UI display."""
    logger.exception("Error during %s: %s", context, exc)
    st.session_state.last_error = (str(exc), traceback.format_exc())


def clear_error() -> None:
    """Clear the last displayed UI error."""
    st.session_state.last_error = None


def sync_estimate_selector() -> None:
    """Schedule the estimate selectbox widget to sync with current_estimate_id before next render."""
    st.session_state._sync_estimate_selector = True


def reset_to_empty_state() -> None:
    """Reset the editor state to an unselected blank state."""
    logger.info("Resetting editor to empty unselected state")
    st.session_state.current_estimate_id = None
    st.session_state.estimate_name = ""
    st.session_state.estimate_client_name = ""
    st.session_state.estimate_version = "1.0"
    st.session_state.estimate_author = ""
    st.session_state.estimate_description = ""
    st.session_state.loaded_updated_at = None
    st.session_state.roots = []
    st.session_state.collapsed_uids = set()
    st.session_state.is_dirty = False
    st.session_state.lock_conflict_message = None
    st.session_state.form_revision += 1
    sync_estimate_selector()


def load_estimate_into_state(controller: EstimateController, estimate_id: int | None) -> bool:
    """Load an existing estimate from DB into session_state, or reset if estimate_id is None."""
    if estimate_id is None:
        reset_to_empty_state()
        clear_error()
        return True

    try:
        loaded = controller.load_estimate(estimate_id)
    except Exception as exc:
        record_error(exc, f"load_estimate({estimate_id})")
        sync_estimate_selector()
        return False

    if loaded is None:
        set_flash("error", "指定された案件・見積もりが見つかりませんでした。")
        reset_to_empty_state()
        return False

    header, roots = loaded
    st.session_state.current_estimate_id = header["id"]
    st.session_state.estimate_name = header["name"] or ""
    st.session_state.estimate_client_name = header["client_name"] or ""
    st.session_state.estimate_version = header["version"] or "1.0"
    st.session_state.estimate_author = header["author"] or ""
    st.session_state.estimate_description = header["description"] or ""
    st.session_state.loaded_updated_at = header["updated_at"]
    st.session_state.roots = roots
    st.session_state.collapsed_uids = set()
    st.session_state.is_dirty = False
    st.session_state.lock_conflict_message = None
    st.session_state.form_revision += 1
    clear_error()
    sync_estimate_selector()
    logger.info(
        "Loaded estimate into state: id=%s name=%r updated_at=%s",
        header["id"],
        header["name"],
        header["updated_at"],
    )
    return True


def save_current_estimate(controller: EstimateController, *, force: bool = False) -> bool:
    """Persist all 5 basic properties and 4-tier tree from session_state atomically."""
    name = (st.session_state.estimate_name or "").strip()
    if not name:
        set_flash("error", "案件名を入力してください。")
        return False

    roots: list[EstimateNode] = st.session_state.roots
    logger.info(
        "Saving current estimate: id=%s name=%r force=%s",
        st.session_state.current_estimate_id,
        name,
        force,
    )
    try:
        saved_id, new_updated_at = controller.save_estimate(
            estimate_id=st.session_state.current_estimate_id,
            name=name,
            client_name=st.session_state.estimate_client_name,
            version=st.session_state.estimate_version,
            author=st.session_state.estimate_author,
            description=st.session_state.estimate_description,
            roots=roots,
            expected_updated_at=st.session_state.loaded_updated_at,
            force=force,
        )
    except OptimisticLockError as exc:
        logger.warning("OptimisticLockError on save: %s", exc)
        st.session_state.lock_conflict_message = str(exc)
        return False
    except ValueError as exc:
        logger.warning("Validation error on save: %s", exc)
        set_flash("error", str(exc))
        return False
    except Exception as exc:
        record_error(exc, "save_current_estimate")
        return False

    st.session_state.current_estimate_id = saved_id
    st.session_state.estimate_name = name
    st.session_state.loaded_updated_at = new_updated_at
    st.session_state.is_dirty = False
    st.session_state.lock_conflict_message = None
    st.session_state.form_revision += 1
    clear_error()
    sync_estimate_selector()
    set_flash("success", f"案件「{name}」を保存しました。")
    logger.info("Save complete: id=%s updated_at=%s", saved_id, new_updated_at)
    return True
