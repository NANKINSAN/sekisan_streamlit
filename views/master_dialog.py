"""Independent modal dialogs: New Estimate (5-field) dialog and 2-tab Master/Settings dialog."""

from __future__ import annotations

import sqlite3

import streamlit as st

from controllers.estimate_controller import EstimateController
from utils.logger import get_logger
from views.state import load_estimate_into_state, set_flash

logger = get_logger(__name__)


@st.dialog("新規案件の追加")
def render_new_estimate_dialog(controller: EstimateController) -> None:
    """Dedicated 5-field dialog for creating a new unified project/estimate and selecting it."""
    logger.info("Opened dialog: 新規案件の追加")
    with st.form("standalone_new_estimate_form", clear_on_submit=False):
        name = st.text_input("案件名 *", placeholder="例: 基幹システム刷新プロジェクト")
        c1, c2 = st.columns([2, 1])
        client_name = c1.text_input("クライアント名", placeholder="例: 株式会社〇〇")
        version = c2.text_input("版数", value="1.0", placeholder="1.0")
        author = st.text_input("担当者", placeholder="担当者名")
        description = st.text_area("概要", height=80, placeholder="案件の概要・前提条件など")

        b1, b2 = st.columns(2)
        submitted = b1.form_submit_button("➕ 登録して選択", type="primary", use_container_width=True)
        cancelled = b2.form_submit_button("キャンセル", use_container_width=True)

        if cancelled:
            logger.info("Cancelled dialog: 新規案件の追加")
            st.rerun()

        if submitted:
            try:
                new_id, _ = controller.create_estimate(
                    name=name,
                    client_name=client_name,
                    version=version,
                    author=author,
                    description=description,
                )
                logger.info("Created new estimate via dialog: id=%s name=%r", new_id, name.strip())
                load_estimate_into_state(controller, new_id)
                set_flash("success", f"案件「{name.strip()}」を登録し、選択しました。")
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
            except Exception as exc:
                logger.exception("Unexpected error creating estimate")
                st.error(f"エラーが発生しました: {exc}")


def _render_type_master_tab(controller: EstimateController) -> None:
    st.markdown("##### 新規種別の登録")
    with st.form("add_type_form", clear_on_submit=True):
        c1, c2, c3 = st.columns([4, 1.5, 1.5])
        t_name = c1.text_input("種別名称 *")
        t_order = c2.number_input("表示順", min_value=0, value=20, step=1)
        t_color = c3.color_picker("識別カラー", value="#4A90E2")
        submitted = st.form_submit_button("➕ 種別を登録", type="primary")
        if submitted:
            try:
                tid = controller.create_type(t_name, int(t_order), t_color)
                logger.info("Created type: id=%s name=%r", tid, t_name.strip())
                st.success(f"種別「{t_name.strip()}」を登録しました。")
                st.rerun(scope="fragment")
            except sqlite3.IntegrityError:
                st.error("同じ種別名称が既に登録されています。")
            except ValueError as exc:
                st.error(str(exc))
            except Exception as exc:
                logger.exception("Error creating type")
                st.error(f"エラーが発生しました: {exc}")

    st.divider()
    st.markdown("##### 登録済み種別一覧")
    types = controller.list_types()
    if not types:
        st.info("登録されている種別はありません。")
        return

    for t in types:
        tid = t["id"]
        cols = st.columns([3.5, 1.2, 1.2, 1.1, 1.1])
        with cols[0]:
            u_name = st.text_input(
                "種別名称",
                value=t["name"],
                key=f"type_name_{tid}",
                label_visibility="collapsed",
            )
        with cols[1]:
            u_order = st.number_input(
                "表示順",
                min_value=0,
                value=int(t["order_num"]),
                step=1,
                key=f"type_order_{tid}",
                label_visibility="collapsed",
            )
        with cols[2]:
            u_color = st.color_picker(
                "色",
                value=t["color"] or "#4A90E2",
                key=f"type_color_{tid}",
                label_visibility="collapsed",
            )
        with cols[3]:
            if st.button("更新", key=f"type_upd_{tid}", use_container_width=True):
                try:
                    controller.update_type(tid, u_name, int(u_order), u_color)
                    logger.info("Updated type: id=%s name=%r", tid, u_name.strip())
                    st.success("種別を更新しました。")
                    st.rerun(scope="fragment")
                except sqlite3.IntegrityError:
                    st.error("同じ種別名称が既に存在します。")
                except ValueError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    logger.exception("Error updating type id=%s", tid)
                    st.error(f"エラーが発生しました: {exc}")
        with cols[4]:
            if st.button("削除", key=f"type_del_{tid}", use_container_width=True):
                try:
                    controller.delete_type(tid)
                    logger.info("Deleted type: id=%s", tid)
                    st.info("種別を削除しました。")
                    st.rerun(scope="fragment")
                except Exception as exc:
                    logger.exception("Error deleting type id=%s", tid)
                    st.error(f"エラーが発生しました: {exc}")


def _render_app_settings_tab(controller: EstimateController) -> None:
    st.markdown("##### 人月換算係数の設定")
    current_rate = controller.get_man_days_per_month()

    if "settings_rate_input" not in st.session_state:
        st.session_state.settings_rate_input = current_rate

    rate_val = st.number_input(
        "1人月あたりの稼働人日数",
        min_value=0.50,
        max_value=100.00,
        step=0.50,
        format="%.2f",
        key="settings_rate_input",
    )

    st.markdown("###### リアルタイム換算プレビュー")
    p1, p2, p3 = st.columns(3)
    p1.metric("10.0 人・日", f"約 {10.0 / rate_val:.2f} 人月")
    p2.metric("20.0 人・日", f"約 {20.0 / rate_val:.2f} 人月")
    p3.metric("40.0 人・日", f"約 {40.0 / rate_val:.2f} 人月")

    b1, b2 = st.columns(2)
    with b1:
        if st.button("標準値 (20.00人日) にリセット", use_container_width=True):
            st.session_state.settings_rate_input = 20.0
            st.rerun(scope="fragment")
    with b2:
        if st.button("💾 設定を保存", type="primary", use_container_width=True):
            try:
                controller.set_man_days_per_month(float(rate_val))
                logger.info("Saved man_days_per_month=%.2f", float(rate_val))
                st.session_state.pop("settings_rate_input", None)
                set_flash("success", f"人月換算係数を {rate_val:.2f} 人・日/月 に保存しました。")
                st.rerun()
            except Exception as exc:
                logger.exception("Error saving app settings")
                st.error(f"エラーが発生しました: {exc}")


@st.dialog("マスタ・アプリ設定", width="large")
def render_master_dialog(controller: EstimateController) -> None:
    """Render the 2-tab modal dialog for Type Master and App Settings."""
    logger.info("Opened dialog: マスタ・アプリ設定")
    tab1, tab2 = st.tabs(["🏷️ 種別マスタ", "⚙️ アプリ設定（換算係数）"])
    with tab1:
        _render_type_master_tab(controller)
    with tab2:
        _render_app_settings_tab(controller)

    st.divider()
    if st.button("閉じる", use_container_width=True):
        logger.info("Closed dialog: マスタ・アプリ設定")
        st.session_state.pop("settings_rate_input", None)
        st.rerun()
