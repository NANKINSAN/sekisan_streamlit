"""High-density flat table 4-tier WBS tree editor UI."""

from __future__ import annotations

from typing import Any

import streamlit as st

from controllers.estimate_controller import EstimateController
from models.tree_item import (
    DEFAULT_NEW_NODE_NAMES,
    LEVEL_DETAIL,
    LEVEL_LARGE,
    LEVEL_MEDIUM,
    LEVEL_SMALL,
    EstimateNode,
    copy_node_to_parent,
    list_nodes_at_level,
    move_node_by_uid,
    remove_node_by_uid,
)
from utils.logger import get_logger
from views.state import mark_dirty

logger = get_logger(__name__)

# Table column proportions:
# [階層・項目名] | [種別] | [工数(人・日)] | [備考] | [操作(＋/▲/▼/📋/🗑️)]
TABLE_COL_WEIGHTS = [3.8, 1.75, 1.15, 2.0, 2.3]

LEVEL_META: dict[int, tuple[str, str, str]] = {
    LEVEL_LARGE: ("#1F497D", "大分類", "中分類を追加"),
    LEVEL_MEDIUM: ("#1E6B3A", "中分類", "小分類を追加"),
    LEVEL_SMALL: ("#8A6D1B", "小分類", "詳細項目を追加"),
}

LEVEL_PLACEHOLDERS: dict[int, str] = {
    LEVEL_LARGE: "大分類名を入力...",
    LEVEL_MEDIUM: "中分類名を入力...",
    LEVEL_SMALL: "小分類名を入力...",
    LEVEL_DETAIL: "詳細項目名を入力...",
}


def _display_node_name(node: EstimateNode) -> str:
    return (node.name or "").strip() or "(名称未入力)"


def _count_descendants(node: EstimateNode) -> int:
    """Count all descendant nodes under the given node."""
    total = 0
    for child in node.children:
        total += 1 + _count_descendants(child)
    return total


@st.dialog("項目の削除確認")
def render_delete_node_dialog(roots: list[EstimateNode], node: EstimateNode) -> None:
    """Confirm deletion of a single tree node (and its descendants if any)."""
    display_name = _display_node_name(node)
    desc_count = _count_descendants(node)
    logger.info(
        "Opened dialog: 項目の削除確認 (level=%s name=%r descendants=%d)",
        node.level_label,
        display_name,
        desc_count,
    )
    st.write(f"**[{node.level_label}] 「{display_name}」** を削除しますか？")
    if desc_count > 0:
        st.warning(f"※配下の分類・詳細項目（計 {desc_count} 件）もすべて削除されます。")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("🗑️ 削除する", type="primary", use_container_width=True):
            remove_node_by_uid(roots, node.uid)
            st.session_state.collapsed_uids.discard(node.uid)
            mark_dirty()
            logger.info("Deleted tree node: uid=%s name=%r", node.uid, display_name)
            st.rerun()
    with c2:
        if st.button("キャンセル", use_container_width=True):
            st.rerun()


def _collect_collapsible_uids(roots: list[EstimateNode]) -> set[str]:
    """Collect UIDs of all Level 1..3 nodes that can be collapsed."""
    uids: set[str] = set()

    def _walk(nodes: list[EstimateNode]) -> None:
        for node in nodes:
            if node.level < LEVEL_DETAIL:
                uids.add(node.uid)
                _walk(node.children)

    _walk(roots)
    return uids


def _render_copy_popover(roots: list[EstimateNode], node: EstimateNode) -> None:
    """Render a popover allowing deep-copy of a node into a chosen destination parent."""
    with st.popover("📋", help="別階層へ複写", use_container_width=True):
        st.markdown(f"**「{_display_node_name(node)}」を複写**")
        if node.level == LEVEL_LARGE:
            st.caption("大分類一覧の末尾へ配下ごと複製します。")
            if st.button("複写を実行", key=f"exec_copy_{node.uid}", type="primary"):
                copy_node_to_parent(roots, node.uid, None)
                mark_dirty()
                st.rerun()
        else:
            parent_level = node.level - 1
            candidates = list_nodes_at_level(roots, parent_level)
            if not candidates:
                st.info("コピー先の親カテゴリがありません。")
                return
            candidate_uids = [c[0].uid for c in candidates]
            candidate_labels = {c[0].uid: c[1] for c in candidates}
            target_uid = st.selectbox(
                "コピー先の親カテゴリ",
                options=candidate_uids,
                format_func=lambda uid: candidate_labels[uid],
                key=f"copy_target_{node.uid}",
            )
            if st.button("複写を実行", key=f"exec_copy_{node.uid}", type="primary"):
                copy_node_to_parent(roots, node.uid, target_uid)
                mark_dirty()
                st.rerun()


def _render_tree_row(
    roots: list[EstimateNode],
    node: EstimateNode,
    idx: int,
    total_siblings: int,
    type_options: list[str],
    type_name_to_id: dict[str, int],
    default_type_name: str,
    default_type_id: int | None,
) -> None:
    """Render a single flat table row for any hierarchy level (1..4)."""
    collapsed_uids: set[str] = st.session_state.collapsed_uids
    is_collapsed = node.uid in collapsed_uids

    name_key = f"name_{node.uid}"
    remarks_key = f"remarks_{node.uid}"

    def _on_name() -> None:
        node.name = st.session_state[name_key]
        mark_dirty()

    def _on_remarks() -> None:
        node.remarks = st.session_state[remarks_key]
        mark_dirty()

    with st.container(key=f"row_l{node.level}_{node.uid}"):
        cols = st.columns(TABLE_COL_WEIGHTS)

        # Column 0: Indented hierarchy toggle + Item Name
        with cols[0]:
            if node.level == LEVEL_LARGE:
                inner = st.columns([0.45, 3.35])
                toggle_col, input_col = inner[0], inner[1]
            elif node.level == LEVEL_MEDIUM:
                inner = st.columns([0.28, 0.45, 3.07])
                toggle_col, input_col = inner[1], inner[2]
            elif node.level == LEVEL_SMALL:
                inner = st.columns([0.56, 0.45, 2.79])
                toggle_col, input_col = inner[1], inner[2]
            else:
                inner = st.columns([0.84, 0.25, 2.71])
                toggle_col, input_col = inner[1], inner[2]

            with toggle_col:
                if node.level < LEVEL_DETAIL:
                    toggle_icon = "▶" if is_collapsed else "▼"
                    if st.button(
                        toggle_icon,
                        key=f"toggle_{node.uid}",
                        disabled=(len(node.children) == 0),
                        help="配下を展開 / 折りたたむ",
                        use_container_width=True,
                    ):
                        if is_collapsed:
                            collapsed_uids.discard(node.uid)
                        else:
                            collapsed_uids.add(node.uid)
                        st.rerun()
                else:
                    st.markdown(
                        "<div style='text-align:center;color:#9CA3AF;font-size:0.8rem;line-height:28px;'>└</div>",
                        unsafe_allow_html=True,
                    )

            with input_col:
                st.text_input(
                    f"item_name_{node.uid}",
                    value=node.name,
                    key=name_key,
                    on_change=_on_name,
                    label_visibility="collapsed",
                    placeholder=LEVEL_PLACEHOLDERS[node.level],
                )

        # Column 1: Type (Level 4 selectbox; Level 1..3 level badge)
        with cols[1]:
            if node.level == LEVEL_DETAIL:
                type_key = f"type_{node.uid}"

                def _on_type() -> None:
                    selected = st.session_state[type_key]
                    node.type_name = "" if selected == "（未選択）" else selected
                    node.type_id = type_name_to_id.get(node.type_name)
                    mark_dirty()

                options = ["（未選択）"] + list(type_options)
                if node.type_name and node.type_name not in options:
                    options.append(node.type_name)
                current_type_label = node.type_name if node.type_name else "（未選択）"

                st.selectbox(
                    "種別",
                    options=options,
                    index=options.index(current_type_label),
                    key=type_key,
                    on_change=_on_type,
                    label_visibility="collapsed",
                )
            else:
                text_color, level_label, _ = LEVEL_META[node.level]
                st.markdown(
                    f"<div style='font-size:0.78rem;font-weight:700;color:{text_color};"
                    f"line-height:28px;padding-left:4px;'>{level_label}</div>",
                    unsafe_allow_html=True,
                )

        # Column 2: Man-days (Level 4 number_input; Level 1..3 read-only subtotal)
        with cols[2]:
            if node.level == LEVEL_DETAIL:
                days_key = f"days_{node.uid}"

                def _on_days() -> None:
                    node.manual_man_days = float(st.session_state[days_key])
                    mark_dirty()

                st.number_input(
                    "工数(人・日)",
                    min_value=0.0,
                    value=float(node.manual_man_days),
                    step=0.25,
                    format="%.2f",
                    key=days_key,
                    on_change=_on_days,
                    label_visibility="collapsed",
                )
            else:
                text_color, _, _ = LEVEL_META[node.level]
                st.markdown(
                    f"<div style='text-align:right;font-size:0.85rem;font-weight:700;"
                    f"color:{text_color};line-height:28px;padding-right:6px;'>"
                    f"{node.man_days:.2f}</div>",
                    unsafe_allow_html=True,
                )

        # Column 3: Remarks
        with cols[3]:
            st.text_input(
                f"item_remarks_{node.uid}",
                value=node.remarks,
                key=remarks_key,
                on_change=_on_remarks,
                label_visibility="collapsed",
                placeholder="備考",
            )

        # Column 4: Operations (＋ / ▲ / ▼ / 📋 / 🗑️)
        with cols[4]:
            op_cols = st.columns([1, 1, 1, 1, 1])
            with op_cols[0]:
                if node.level < LEVEL_DETAIL:
                    _, _, add_help = LEVEL_META[node.level]
                    if st.button(
                        "＋",
                        key=f"add_child_{node.uid}",
                        help=add_help,
                        use_container_width=True,
                    ):
                        if node.level == LEVEL_SMALL:
                            new_child = node.create_child(
                                name="",
                                type_id=default_type_id,
                                type_name=default_type_name,
                                manual_man_days=0.0,
                            )
                        else:
                            new_child = node.create_child(name="")
                        collapsed_uids.discard(node.uid)
                        st.session_state["pending_focus_uid"] = new_child.uid
                        mark_dirty()
                        st.rerun()
            with op_cols[1]:
                if st.button(
                    "▲",
                    key=f"up_{node.uid}",
                    disabled=(idx == 0),
                    help="上へ移動",
                    use_container_width=True,
                ):
                    move_node_by_uid(roots, node.uid, -1)
                    mark_dirty()
                    st.rerun()
            with op_cols[2]:
                if st.button(
                    "▼",
                    key=f"down_{node.uid}",
                    disabled=(idx >= total_siblings - 1),
                    help="下へ移動",
                    use_container_width=True,
                ):
                    move_node_by_uid(roots, node.uid, 1)
                    mark_dirty()
                    st.rerun()
            with op_cols[3]:
                _render_copy_popover(roots, node)
            with op_cols[4]:
                if st.button(
                    "🗑️",
                    key=f"del_{node.uid}",
                    help="削除（配下含む）",
                    use_container_width=True,
                ):
                    render_delete_node_dialog(roots, node)

    # Recursively render visible children directly as flat table rows
    if node.children and not is_collapsed:
        for c_idx, child in enumerate(node.children):
            _render_tree_row(
                roots,
                child,
                c_idx,
                len(node.children),
                type_options,
                type_name_to_id,
                default_type_name,
                default_type_id,
            )


def render_tree_editor(controller: EstimateController) -> None:
    """Render the left-column high-density flat table 4-tier WBS editor."""
    roots: list[EstimateNode] = st.session_state.roots
    types: list[dict[str, Any]] = controller.list_types()
    type_options = [t["name"] for t in types]
    type_name_to_id = {t["name"]: int(t["id"]) for t in types}
    default_type_name = types[0]["name"] if types else ""
    default_type_id = int(types[0]["id"]) if types else None

    collapsible_uids = _collect_collapsible_uids(roots)
    all_collapsed = bool(collapsible_uids) and collapsible_uids.issubset(
        st.session_state.collapsed_uids
    )

    top_col1, top_col2, top_col3 = st.columns([3.5, 2.0, 2.0])
    with top_col1:
        st.markdown(
            "<div style='font-size:1.05rem;font-weight:700;padding-top:4px;'>"
            "🌲 見積内訳（4階層ツリー）</div>",
            unsafe_allow_html=True,
        )
    with top_col2:
        if st.button("➕ 大分類を追加", type="primary", use_container_width=True):
            new_large = EstimateNode(
                name=DEFAULT_NEW_NODE_NAMES[LEVEL_LARGE],
                level=LEVEL_LARGE,
            )
            roots.append(new_large)
            st.session_state["pending_focus_uid"] = new_large.uid
            mark_dirty()
            st.rerun()
    with top_col3:
        toggle_label = "▶️ すべて展開" if all_collapsed else "🔽 すべて折りたたむ"
        if st.button(toggle_label, use_container_width=True):
            if all_collapsed:
                st.session_state.collapsed_uids = set()
            else:
                st.session_state.collapsed_uids = set(collapsible_uids)
            st.rerun()

    if not roots:
        st.info(
            "まだ大分類が登録されていません。「➕ 大分類を追加」ボタンから見積内訳を作成してください。"
        )
        return

    with st.container(key="sekisan_tree_table"):
        # Single flat table header row with uniform font & vertical alignment
        with st.container(key="tree_table_header"):
            h_cols = st.columns(TABLE_COL_WEIGHTS, vertical_alignment="center")
            h_cols[0].markdown('<div class="sekisan-th">階層・項目名</div>', unsafe_allow_html=True)
            h_cols[1].markdown('<div class="sekisan-th">種別</div>', unsafe_allow_html=True)
            h_cols[2].markdown(
                '<div class="sekisan-th sekisan-th-right">工数 (人・日)</div>',
                unsafe_allow_html=True,
            )
            h_cols[3].markdown('<div class="sekisan-th">備考</div>', unsafe_allow_html=True)
            h_cols[4].markdown(
                '<div class="sekisan-th sekisan-th-center">操作</div>',
                unsafe_allow_html=True,
            )

        # Render all rows in depth-first flat order
        for idx, large in enumerate(roots):
            _render_tree_row(
                roots,
                large,
                idx,
                len(roots),
                type_options,
                type_name_to_id,
                default_type_name,
                default_type_id,
            )

    # Bottom scroll spacer so the last row can be scrolled to center of viewport
    st.markdown(
        '<div style="height: 45vh; pointer-events: none;" aria-hidden="true"></div>',
        unsafe_allow_html=True,
    )
