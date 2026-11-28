"""Sekisan App v2 — Streamlit entry point."""

from __future__ import annotations

import json

import streamlit as st
import streamlit.components.v1 as components

from views.header_bar import render_header_bar
from views.state import init_state
from views.summary_panel import render_summary_panel
from views.tree_editor import render_tree_editor


def main() -> None:
    st.set_page_config(
        page_title="Sekisan App - 見積作成システム",
        page_icon="📊",
        layout="wide",
    )

    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 3.0rem !important;
            padding-bottom: 1.5rem;
        }
        div[data-testid="stVerticalBlock"] > div {
            gap: 0.35rem;
        }

        /* High-density flat tree table styles */
        div[class*="st-key-sekisan_tree_table"] div[data-testid="stVerticalBlock"] {
            gap: 0.15rem !important;
        }
        div[class*="st-key-sekisan_tree_table"] div[data-testid="stHorizontalBlock"] {
            gap: 0.25rem !important;
            align-items: center;
        }
        div[class*="st-key-sekisan_tree_table"] [data-testid="stTextInput"] input,
        div[class*="st-key-sekisan_tree_table"] [data-testid="stNumberInput"] input {
            height: 28px !important;
            min-height: 28px !important;
            padding: 0 6px !important;
            font-size: 0.85rem !important;
            line-height: 1.2 !important;
        }
        div[class*="st-key-sekisan_tree_table"] [data-testid="stNumberInput"] button {
            height: 28px !important;
            min-height: 28px !important;
            padding: 0 4px !important;
        }
        div[class*="st-key-sekisan_tree_table"] [data-testid="stSelectbox"] div[data-baseweb="select"] > div {
            min-height: 28px !important;
            height: 28px !important;
            padding-top: 0 !important;
            padding-bottom: 0 !important;
            font-size: 0.85rem !important;
        }
        div[class*="st-key-sekisan_tree_table"] [data-testid="stSelectbox"] div[data-baseweb="select"] span {
            font-size: 0.85rem !important;
            line-height: 1.2 !important;
        }
        div[class*="st-key-sekisan_tree_table"] button[kind="secondary"],
        div[class*="st-key-sekisan_tree_table"] button[data-testid="stPopoverButton"] {
            height: 28px !important;
            min-height: 28px !important;
            padding: 0 4px !important;
            font-size: 0.8rem !important;
            line-height: 1 !important;
        }
        div[class*="st-key-sekisan_tree_table"] button p {
            font-size: 0.8rem !important;
            margin: 0 !important;
        }

        /* Hierarchy row background colors and bottom borders */
        div[class*="st-key-row_l1_"] {
            background-color: #E6EEF8;
            border-bottom: 1px solid #E0E0E0;
            padding: 2px 4px;
        }
        div[class*="st-key-row_l2_"] {
            background-color: #EBF5EB;
            border-bottom: 1px solid #E0E0E0;
            padding: 2px 4px;
        }
        div[class*="st-key-row_l3_"] {
            background-color: #FFF9E6;
            border-bottom: 1px solid #E0E0E0;
            padding: 2px 4px;
        }
        div[class*="st-key-row_l4_"] {
            background-color: #FFFFFF;
            border-bottom: 1px solid #E0E0E0;
            padding: 2px 4px;
        }
        div[class*="st-key-tree_table_header"] {
            background-color: #EEF2F7;
            border-bottom: 2px solid #CBD5E1;
            border-radius: 4px 4px 0 0;
            padding: 0;
            margin: 0;
        }
        div[class*="st-key-tree_table_header"] [data-testid="stMarkdownContainer"],
        div[class*="st-key-tree_table_header"] [data-testid="stMarkdownContainer"] p {
            margin: 0 !important;
            padding: 0 !important;
        }
        .sekisan-th {
            box-sizing: border-box;
            font-family: inherit;
            font-size: 0.85rem;
            font-weight: 700;
            line-height: 1.4;
            height: auto;
            min-height: 36px;
            display: flex;
            align-items: center;
            margin: 0;
            padding: 6px 8px;
            background-color: #EEF2F7;
            color: #1E293B;
            white-space: nowrap;
        }
        .sekisan-th-right {
            justify-content: flex-end;
        }
        .sekisan-th-center {
            justify-content: center;
        }
        iframe[height="0"] {
            display: block;
            height: 0 !important;
            margin: 0 !important;
            padding: 0 !important;
            border: 0 !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    controller = init_state()
    render_header_bar(controller)

    left_col, right_col = st.columns([7, 3])
    with left_col:
        render_tree_editor(controller)
    with right_col:
        render_summary_panel(controller)

    # Auto-select numeric inputs & Tab-to-next-row-name navigation (installed once via guard flags)
    components.html(
        """
        <script>
        (function() {
            const parentWin = window.parent;
            if (!parentWin) {
                return;
            }
            const doc = parentWin.document;

            if (!parentWin.__sekisanAutoSelectInstalled) {
                parentWin.__sekisanAutoSelectInstalled = true;

                doc.addEventListener("focusin", function(e) {
                    const target = e.target;
                    if (target && target.matches && target.matches('input[type="number"]')) {
                        target.dataset.sekisanJustFocused = "1";
                        setTimeout(function() {
                            try { target.select(); } catch (_) {}
                        }, 0);
                    }
                }, true);

                doc.addEventListener("mouseup", function(e) {
                    const target = e.target;
                    if (
                        target &&
                        target.matches &&
                        target.matches('input[type="number"]') &&
                        target.dataset.sekisanJustFocused === "1"
                    ) {
                        e.preventDefault();
                        delete target.dataset.sekisanJustFocused;
                    }
                }, true);
            }

            if (!parentWin.__sekisanTabNavInstalled) {
                parentWin.__sekisanTabNavInstalled = true;

                doc.addEventListener("keydown", function(e) {
                    if (e.key !== "Tab" || e.shiftKey) {
                        return;
                    }
                    const target = e.target;
                    if (!target || !target.matches || !target.matches('input[aria-label^="item_remarks_"]')) {
                        return;
                    }
                    const ordered = Array.from(
                        doc.querySelectorAll('input[aria-label^="item_name_"], input[aria-label^="item_remarks_"]')
                    );
                    const idx = ordered.indexOf(target);
                    if (idx < 0) {
                        return;
                    }
                    let nextNameEl = null;
                    for (let i = idx + 1; i < ordered.length; i++) {
                        const cand = ordered[i];
                        const aria = cand.getAttribute("aria-label") || "";
                        if (aria.startsWith("item_name_")) {
                            nextNameEl = cand;
                            break;
                        }
                    }
                    if (!nextNameEl) {
                        return;
                    }

                    e.preventDefault();
                    const nextLabel = nextNameEl.getAttribute("aria-label");
                    parentWin.__sekisanPendingTabTarget = nextLabel;

                    // Commit remarks edit if dirty, then focus next row's item name and reinforce across reruns
                    try { target.blur(); } catch (_) {}
                    try { nextNameEl.focus(); } catch (_) {}

                    [50, 150, 300, 500].forEach(function(delayMs) {
                        setTimeout(function() {
                            if (parentWin.__sekisanPendingTabTarget !== nextLabel) {
                                return;
                            }
                            const el = doc.querySelector('input[aria-label="' + nextLabel + '"]');
                            if (el && doc.activeElement !== el) {
                                try { el.focus(); } catch (_) {}
                            }
                        }, delayMs);
                    });

                    setTimeout(function() {
                        if (parentWin.__sekisanPendingTabTarget === nextLabel) {
                            parentWin.__sekisanPendingTabTarget = null;
                        }
                    }, 600);
                }, true);
            }
        })();
        </script>
        """,
        height=0,
    )

    # Auto-focus newly added row's item name input (one-shot, immediately cleared)
    pending_focus_uid = st.session_state.get("pending_focus_uid")
    if pending_focus_uid:
        st.session_state["pending_focus_uid"] = None
        target_aria_json = json.dumps(f"item_name_{pending_focus_uid}")
        components.html(
            f"""
            <script>
            (function() {{
                const parentWin = window.parent;
                if (!parentWin) return;
                const doc = parentWin.document;
                const ariaLabel = {target_aria_json};
                let attempts = 0;
                const maxAttempts = 20;

                function tryFocus() {{
                    const el = doc.querySelector('input[aria-label="' + ariaLabel + '"]');
                    if (el) {{
                        try {{ el.scrollIntoView({{ behavior: "smooth", block: "center" }}); }} catch (_) {{}}
                        try {{ el.focus(); }} catch (_) {{}}
                        return;
                    }}
                    attempts += 1;
                    if (attempts < maxAttempts) {{
                        setTimeout(tryFocus, 50);
                    }}
                }}
                tryFocus();
            }})();
            </script>
            """,
            height=0,
        )


if __name__ == "__main__":
    main()
