"""Right-column real-time estimate summary panel."""

from __future__ import annotations

import html
import re

import streamlit as st

from controllers.estimate_controller import EstimateController
from models.tree_item import (
    EstimateNode,
    aggregate_by_type,
    calculate_man_months,
    calculate_total_man_days,
)

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _safe_color(color: str) -> str:
    return color if HEX_COLOR_RE.match(color or "") else "#9CA3AF"


def render_summary_panel(controller: EstimateController) -> None:
    """Render total estimate card and process/type breakdown cards in real time."""
    roots: list[EstimateNode] = st.session_state.roots
    rate = controller.get_man_days_per_month()
    type_colors = controller.get_type_color_map()

    total_days = calculate_total_man_days(roots)
    total_months = calculate_man_months(total_days, rate)
    breakdown = aggregate_by_type(roots, rate, type_colors)

    st.markdown("#### 📈 リアルタイム集計サマリー")

    # Grand total card
    st.markdown(
        f"""
        <div style="
            background: linear-gradient(135deg, #1F497D 0%, #2C66A8 100%);
            color: #FFFFFF;
            padding: 18px 20px;
            border-radius: 10px;
            margin-bottom: 16px;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.12);
        ">
            <div style="font-size: 0.9rem; opacity: 0.9; margin-bottom: 4px;">総見積工数</div>
            <div style="font-size: 2.0rem; font-weight: 800; line-height: 1.2;">
                {total_days:.2f} <span style="font-size: 1.0rem; font-weight: 600;">人・日</span>
            </div>
            <div style="font-size: 0.95rem; margin-top: 8px; opacity: 0.95;">
                約 <b>{total_months:.2f}</b> 人月 / 換算: {rate:.1f}日/月
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("##### 🏷️ 工程・種別別内訳")

    if not breakdown:
        st.caption("詳細項目を追加すると、ここに工程・種別別の集計結果が表示されます。")
        return

    cards_html: list[str] = []
    for item in breakdown:
        color = _safe_color(str(item["color"]))
        name = html.escape(str(item["type_name"]))
        days = float(item["man_days"])
        months = float(item["man_months"])
        ratio = float(item["ratio"])

        cards_html.append(
            f"""
            <div style="
                border-left: 5px solid {color};
                background: #FFFFFF;
                border-top: 1px solid #E5E7EB;
                border-right: 1px solid #E5E7EB;
                border-bottom: 1px solid #E5E7EB;
                border-radius: 6px;
                padding: 10px 14px;
                margin-bottom: 8px;
                box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
            ">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <span style="font-weight:700; color:#111827; font-size:0.95rem;">{name}</span>
                    <span style="font-weight:700; color:#374151; font-size:0.85rem;">構成比: {ratio:.1f}%</span>
                </div>
                <div style="color:#4B5563; font-size:0.9rem; margin-top:4px;">
                    <b>{days:.2f}</b> 人・日 / 約 <b>{months:.2f}</b> 人月
                </div>
            </div>
            """
        )

    st.markdown("".join(cards_html), unsafe_allow_html=True)
