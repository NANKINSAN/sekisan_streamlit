"""Top header bar: unified estimate/project selector, 5-field basic info editor, actions, and dialogs."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

import streamlit as st

from controllers.estimate_controller import EstimateController
from utils.logger import get_logger
from views.master_dialog import render_master_dialog, render_new_estimate_dialog
from views.state import (
    ESTIMATE_SELECT_KEY,
    clear_error,
    load_estimate_into_state,
    mark_dirty,
    record_error,
    reset_to_empty_state,
    save_current_estimate,
    set_flash,
    sync_estimate_selector,
)

logger = get_logger(__name__)


def _sanitize_filename(name: str, fallback: str = "estimate") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", (name or "").strip())
    return cleaned or fallback


def _execute_after_unsaved_resolution(
    controller: EstimateController, action: dict[str, Any]
) -> None:
    """Execute the deferred switch or new-estimate action after unsaved changes are handled."""
    action_type = action.get("type")
    if action_type == "switch_estimate":
        load_estimate_into_state(controller, action.get("estimate_id"))
    elif action_type == "open_new_estimate":
        st.session_state._open_new_estimate_once = True


def _clear_unsaved_dialog_state() -> None:
    """Clear pending unsaved switch state and restore selectbox on dialog dismiss."""
    st.session_state.pop("_unsaved_action", None)
    sync_estimate_selector()


@st.dialog("未保存の変更があります", on_dismiss=_clear_unsaved_dialog_state)
def render_unsaved_dialog(
    controller: EstimateController, action: dict[str, Any]
) -> None:
    """Prompt the user to save, discard, or cancel when switching with unsaved changes."""
    logger.info("Opened dialog: 未保存の変更があります (action=%s)", action)
    st.write("現在の案件に未保存の変更があります。どのように続行しますか？")
    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button("💾 保存して切替", type="primary", use_container_width=True):
            logger.info("Unsaved dialog choice: 保存して切替")
            st.session_state.pop("_unsaved_action", None)
            if save_current_estimate(controller, force=False):
                _execute_after_unsaved_resolution(controller, action)
            else:
                sync_estimate_selector()
            st.rerun()

    with col2:
        if st.button("🗑️ 破棄して切替", use_container_width=True):
            logger.info("Unsaved dialog choice: 破棄して切替")
            st.session_state.pop("_unsaved_action", None)
            _execute_after_unsaved_resolution(controller, action)
            st.rerun()

    with col3:
        if st.button("キャンセル", use_container_width=True):
            logger.info("Unsaved dialog choice: キャンセル")
            st.session_state.pop("_unsaved_action", None)
            sync_estimate_selector()
            st.rerun()


@st.dialog("案件の削除確認")
def render_delete_estimate_dialog(
    controller: EstimateController, estimate_id: int, estimate_name: str
) -> None:
    """Confirm complete deletion of an estimate/project and all its 4-tier breakdown items."""
    logger.info("Opened dialog: 案件の削除確認 (id=%s name=%r)", estimate_id, estimate_name)
    st.warning(
        f"案件「**{estimate_name}**」および紐づく見積内訳がすべて完全に削除されます。よろしいですか？"
    )
    c1, c2 = st.columns(2)
    with c1:
        if st.button("🗑️ 削除する", type="primary", use_container_width=True):
            try:
                controller.delete_estimate(estimate_id)
                remaining = controller.list_estimates()
                if remaining:
                    load_estimate_into_state(controller, int(remaining[0]["id"]))
                else:
                    reset_to_empty_state()
                set_flash("info", f"案件「{estimate_name}」と紐づく見積内訳を完全に削除しました。")
            except Exception as exc:
                record_error(exc, f"delete_estimate({estimate_id})")
            st.rerun()
    with c2:
        if st.button("キャンセル", use_container_width=True):
            logger.info("Cancelled dialog: 案件の削除確認")
            st.rerun()


def _on_estimate_select_change(controller: EstimateController) -> None:
    """Handle estimate/project selectbox change without causing rerun loops."""
    chosen_id = st.session_state.get(ESTIMATE_SELECT_KEY)
    current_id = st.session_state.current_estimate_id
    if chosen_id == current_id:
        return

    logger.info(
        "Estimate selectbox changed: %s -> %s (is_dirty=%s)",
        current_id,
        chosen_id,
        st.session_state.is_dirty,
    )
    if not st.session_state.is_dirty:
        load_estimate_into_state(controller, chosen_id)
    else:
        st.session_state._unsaved_action = {
            "type": "switch_estimate",
            "estimate_id": chosen_id,
        }


def render_header_bar(controller: EstimateController) -> None:
    """Render compact title, unified selector, action buttons, 5-field basic info, and banners."""
    st.markdown(
        """
        <div style="
            font-size: 1.4rem;
            font-weight: 700;
            line-height: 1.4;
            padding: 0.25rem 0;
            margin: 0 0 0.4rem 0;
            overflow: visible;
            color: #1F497D;
        ">
            📊 Sekisan App — アプリ開発見積もり作成システム
        </div>
        """,
        unsafe_allow_html=True,
    )

    # One-shot flash message
    if st.session_state.flash_message:
        level, msg = st.session_state.flash_message
        st.session_state.flash_message = None
        if level == "success":
            st.success(msg)
        elif level == "warning":
            st.warning(msg)
        elif level == "error":
            st.error(msg)
        else:
            st.info(msg)

    # Visible unexpected error + traceback expander
    if st.session_state.last_error:
        err_msg, tb_str = st.session_state.last_error
        st.error(f"エラーが発生しました: {err_msg}")
        with st.expander("詳細ログ"):
            st.code(tb_str)
            if st.button("エラー表示を閉じる", key="dismiss_last_error"):
                clear_error()
                st.rerun()

    # Unsaved changes warning banner
    if st.session_state.is_dirty:
        st.warning("● 未保存の変更があります")

    # Optimistic lock conflict banner
    if st.session_state.lock_conflict_message:
        st.error(f"⚠️ 更新競合を検知しました: {st.session_state.lock_conflict_message}")
        c_reload, c_force, _ = st.columns([2, 2, 6])
        with c_reload:
            if st.button("🔄 最新データを再読み込み", use_container_width=True):
                if st.session_state.current_estimate_id is not None:
                    load_estimate_into_state(controller, st.session_state.current_estimate_id)
                    set_flash("info", "最新データを再読み込みしました。")
                else:
                    st.session_state.lock_conflict_message = None
                st.rerun()
        with c_force:
            if st.button("⚠️ 確認のうえ強制上書き", type="primary", use_container_width=True):
                save_current_estimate(controller, force=True)
                st.rerun()

    try:
        estimates = controller.list_estimates()
    except Exception as exc:
        record_error(exc, "list_estimates")
        estimates = []

    estimate_map = {e["id"]: e["name"] for e in estimates}
    estimate_options: list[int | None] = [None] + [e["id"] for e in estimates]

    # Ensure current_estimate_id is still valid
    if st.session_state.current_estimate_id not in estimate_options:
        st.session_state.current_estimate_id = None

    # Check pending dialogs before rendering widgets
    pending_unsaved: dict[str, Any] | None = st.session_state.get("_unsaved_action")
    open_new_estimate_once: bool = bool(st.session_state.pop("_open_new_estimate_once", False))
    needs_sync: bool = bool(st.session_state.pop("_sync_estimate_selector", False))

    # Synchronize selectbox widget BEFORE instantiating it
    if pending_unsaved is None:
        if (
            needs_sync
            or ESTIMATE_SELECT_KEY not in st.session_state
            or st.session_state[ESTIMATE_SELECT_KEY] not in estimate_options
            or st.session_state[ESTIMATE_SELECT_KEY] != st.session_state.current_estimate_id
        ):
            st.session_state[ESTIMATE_SELECT_KEY] = st.session_state.current_estimate_id

    current_estimate_id = st.session_state.current_estimate_id
    current_name = st.session_state.estimate_name or estimate_map.get(current_estimate_id, "")
    rev = st.session_state.form_revision

    # Row 1: Unified Estimate/Project Selector + Action buttons
    row1 = st.columns([3.5, 1.2, 1.1, 1.2, 1.1, 1.4, 1.0])

    with row1[0]:
        st.selectbox(
            "📁 案件選択",
            options=estimate_options,
            format_func=lambda eid: "（案件未選択）" if eid is None else estimate_map[eid],
            key=ESTIMATE_SELECT_KEY,
            on_change=_on_estimate_select_change,
            args=(controller,),
        )

    btn_spacer = "<div style='height: 27px;'></div>"
    timestamp_tag = datetime.now().strftime("%Y%m%d_%H%M")
    safe_title = _sanitize_filename(current_name, "estimate")

    trigger_new_estimate = False
    trigger_master_dialog = False
    trigger_delete_estimate = False

    with row1[1]:
        st.markdown(btn_spacer, unsafe_allow_html=True)
        if st.button("➕ 新規案件", use_container_width=True):
            if st.session_state.is_dirty:
                st.session_state._unsaved_action = {"type": "open_new_estimate"}
                pending_unsaved = st.session_state._unsaved_action
            else:
                trigger_new_estimate = True

    with row1[2]:
        st.markdown(btn_spacer, unsafe_allow_html=True)
        if st.button("💾 保存", type="primary", use_container_width=True):
            save_current_estimate(controller, force=False)
            st.rerun()

    with row1[3]:
        st.markdown(btn_spacer, unsafe_allow_html=True)
        try:
            excel_bytes = controller.export_to_excel(
                name=st.session_state.estimate_name,
                client_name=st.session_state.estimate_client_name,
                version=st.session_state.estimate_version,
                author=st.session_state.estimate_author,
                description=st.session_state.estimate_description,
                roots=st.session_state.roots,
            ).getvalue()
        except Exception as exc:
            record_error(exc, "export_to_excel")
            excel_bytes = b""
        st.download_button(
            "📗 Excel",
            data=excel_bytes,
            file_name=f"{safe_title}_{timestamp_tag}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            disabled=(not excel_bytes),
            use_container_width=True,
        )

    with row1[4]:
        st.markdown(btn_spacer, unsafe_allow_html=True)
        try:
            csv_bytes = controller.export_to_csv(
                name=st.session_state.estimate_name,
                client_name=st.session_state.estimate_client_name,
                version=st.session_state.estimate_version,
                author=st.session_state.estimate_author,
                description=st.session_state.estimate_description,
                roots=st.session_state.roots,
            ).getvalue()
        except Exception as exc:
            record_error(exc, "export_to_csv")
            csv_bytes = b""
        st.download_button(
            "📊 CSV",
            data=csv_bytes,
            file_name=f"{safe_title}_{timestamp_tag}.csv",
            mime="text/csv",
            disabled=(not csv_bytes),
            use_container_width=True,
        )

    with row1[5]:
        st.markdown(btn_spacer, unsafe_allow_html=True)
        if st.button("⚙️ マスタ・設定", use_container_width=True):
            st.session_state.pop("settings_rate_input", None)
            trigger_master_dialog = True

    with row1[6]:
        st.markdown(btn_spacer, unsafe_allow_html=True)
        if st.button(
            "🗑️ 削除",
            disabled=(current_estimate_id is None),
            help="選択中の案件と紐づく見積内訳を完全削除",
            use_container_width=True,
        ):
            trigger_delete_estimate = True

    # Row 2 & 3: Unified 5-field basic info editor (all editable, all trigger is_dirty)
    name_key = f"meta_name_{rev}"
    client_key = f"meta_client_{rev}"
    version_key = f"meta_version_{rev}"
    author_key = f"meta_author_{rev}"
    desc_key = f"meta_desc_{rev}"

    def _on_name_change() -> None:
        st.session_state.estimate_name = st.session_state[name_key]
        mark_dirty()

    def _on_client_change() -> None:
        st.session_state.estimate_client_name = st.session_state[client_key]
        mark_dirty()

    def _on_version_change() -> None:
        st.session_state.estimate_version = st.session_state[version_key]
        mark_dirty()

    def _on_author_change() -> None:
        st.session_state.estimate_author = st.session_state[author_key]
        mark_dirty()

    def _on_desc_change() -> None:
        st.session_state.estimate_description = st.session_state[desc_key]
        mark_dirty()

    meta_c1, meta_c2, meta_c3, meta_c4 = st.columns([3.5, 3.0, 1.2, 2.3])
    with meta_c1:
        st.text_input(
            "案件名",
            value=st.session_state.estimate_name,
            key=name_key,
            on_change=_on_name_change,
            placeholder="案件名を入力...",
        )
    with meta_c2:
        st.text_input(
            "クライアント名",
            value=st.session_state.estimate_client_name,
            key=client_key,
            on_change=_on_client_change,
            placeholder="クライアント企業名",
        )
    with meta_c3:
        st.text_input(
            "版数",
            value=st.session_state.estimate_version,
            key=version_key,
            on_change=_on_version_change,
            placeholder="1.0",
        )
    with meta_c4:
        st.text_input(
            "担当者",
            value=st.session_state.estimate_author,
            key=author_key,
            on_change=_on_author_change,
            placeholder="担当者名",
        )

    st.text_input(
        "概要",
        value=st.session_state.estimate_description,
        key=desc_key,
        on_change=_on_desc_change,
        placeholder="案件の概要・前提条件・対象範囲など...",
    )

    st.markdown(
        "<hr style='margin: 0.4rem 0 0.6rem 0; border-color: #E5E7EB;'>",
        unsafe_allow_html=True,
    )

    # Open at most ONE dialog directly (never controlled by a persistent session_state flag)
    if pending_unsaved is not None:
        render_unsaved_dialog(controller, pending_unsaved)
    elif trigger_delete_estimate and current_estimate_id is not None:
        render_delete_estimate_dialog(
            controller,
            current_estimate_id,
            estimate_map.get(current_estimate_id, current_name),
        )
    elif trigger_new_estimate or open_new_estimate_once:
        render_new_estimate_dialog(controller)
    elif trigger_master_dialog:
        render_master_dialog(controller)
