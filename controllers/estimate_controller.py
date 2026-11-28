"""Business logic controller for Sekisan App (pure Python, no Streamlit dependency)."""

from __future__ import annotations

import csv
import io
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from models.database import DEFAULT_MAN_DAYS_PER_MONTH, DatabaseManager
from models.tree_item import (
    LEVEL_DETAIL,
    LEVEL_LARGE,
    LEVEL_MEDIUM,
    LEVEL_SMALL,
    EstimateNode,
    aggregate_by_type,
    calculate_man_months,
    calculate_total_man_days,
)
from utils.logger import get_logger

logger = get_logger(__name__)


class OptimisticLockError(Exception):
    """Raised when an estimate was modified or deleted concurrently before saving."""

    def __init__(self, message: str, current_updated_at: str | None = None) -> None:
        super().__init__(message)
        self.current_updated_at = current_updated_at


def _now_timestamp(after: str | None = None) -> str:
    """Return a microsecond-precision timestamp string strictly greater than `after`."""
    now = datetime.now()
    ts = now.strftime("%Y-%m-%d %H:%M:%S.%f")
    if after and ts <= after:
        try:
            prev = datetime.strptime(after, "%Y-%m-%d %H:%M:%S.%f")
            ts = (prev + timedelta(microseconds=1)).strftime("%Y-%m-%d %H:%M:%S.%f")
        except ValueError:
            ts = (now + timedelta(microseconds=1)).strftime("%Y-%m-%d %H:%M:%S.%f")
    return ts


class EstimateController:
    """Handles unified estimates CRUD, type/settings master CRUD, optimistic locking, and exports."""

    def __init__(self, db_manager: DatabaseManager | None = None) -> None:
        self.db = db_manager if db_manager is not None else DatabaseManager()

    # ------------------------------------------------------------------
    # Type Master CRUD
    # ------------------------------------------------------------------
    def list_types(self) -> list[dict[str, Any]]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, name, order_num, color, created_at
                FROM type_master
                ORDER BY order_num ASC, id ASC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def get_type_color_map(self) -> dict[str, str]:
        return {t["name"]: t["color"] for t in self.list_types()}

    def create_type(
        self, name: str, order_num: int = 0, color: str = "#4A90E2"
    ) -> int:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("種別名称を入力してください。")
        with self.db.connection() as conn:
            cur = conn.execute(
                "INSERT INTO type_master (name, order_num, color) VALUES (?, ?, ?)",
                (clean_name, int(order_num), color or "#4A90E2"),
            )
            conn.commit()
            return int(cur.lastrowid)

    def update_type(
        self, type_id: int, name: str, order_num: int, color: str
    ) -> None:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("種別名称を入力してください。")
        with self.db.connection() as conn:
            conn.execute(
                """
                UPDATE type_master
                SET name = ?, order_num = ?, color = ?
                WHERE id = ?
                """,
                (clean_name, int(order_num), color or "#4A90E2", type_id),
            )
            conn.commit()

    def delete_type(self, type_id: int) -> None:
        with self.db.connection() as conn:
            conn.execute("DELETE FROM type_master WHERE id = ?", (type_id,))
            conn.commit()

    # ------------------------------------------------------------------
    # App Settings
    # ------------------------------------------------------------------
    def get_setting(self, key: str, default: str = "") -> str:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?", (key,)
            ).fetchone()
            return str(row["value"]) if row is not None else default

    def set_setting(
        self, key: str, value: str, description: str | None = None
    ) -> None:
        with self.db.connection() as conn:
            if description is None:
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value)
                    VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (key, str(value)),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO app_settings (key, value, description)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value = excluded.value,
                        description = excluded.description
                    """,
                    (key, str(value), description),
                )
            conn.commit()

    def get_man_days_per_month(self) -> float:
        raw = self.get_setting("man_days_per_month", DEFAULT_MAN_DAYS_PER_MONTH)
        try:
            val = float(raw)
            return val if val > 0 else float(DEFAULT_MAN_DAYS_PER_MONTH)
        except ValueError:
            return float(DEFAULT_MAN_DAYS_PER_MONTH)

    def set_man_days_per_month(self, value: float) -> None:
        rate = float(value)
        if rate <= 0:
            raise ValueError("1人月あたりの稼働人日数は0より大きい値を指定してください。")
        self.set_setting(
            "man_days_per_month",
            f"{rate:.2f}",
            "1人月あたりの稼働人日数",
        )

    # ------------------------------------------------------------------
    # Unified Estimates (Project + Estimate 1:1) CRUD & Optimistic Locking
    # ------------------------------------------------------------------
    def list_estimates(self) -> list[dict[str, Any]]:
        """List all unified estimate/project headers ordered by most recently updated."""
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, name, client_name, version, author, description,
                       total_man_days, created_at, updated_at
                FROM estimates
                ORDER BY updated_at DESC, id DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def get_estimate(self, estimate_id: int) -> dict[str, Any] | None:
        with self.db.connection() as conn:
            row = conn.execute(
                """
                SELECT id, name, client_name, version, author, description,
                       total_man_days, created_at, updated_at
                FROM estimates
                WHERE id = ?
                """,
                (estimate_id,),
            ).fetchone()
            return dict(row) if row is not None else None

    def create_estimate(
        self,
        name: str,
        client_name: str = "",
        version: str = "1.0",
        author: str = "",
        description: str = "",
    ) -> tuple[int, str]:
        """Create a new unified estimate/project record with an empty tree."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("案件名を入力してください。")

        now_ts = _now_timestamp()
        logger.info("Creating new estimate: name=%r client=%r", clean_name, client_name.strip())
        with self.db.connection() as conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO estimates (
                        name, client_name, version, author, description,
                        total_man_days, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, 0.0, ?, ?)
                    """,
                    (
                        clean_name,
                        client_name.strip(),
                        version.strip() or "1.0",
                        author.strip(),
                        description.strip(),
                        now_ts,
                        now_ts,
                    ),
                )
                conn.commit()
                new_id = int(cur.lastrowid)
                logger.info("Created estimate id=%s name=%r", new_id, clean_name)
                return new_id, now_ts
            except sqlite3.IntegrityError as exc:
                raise ValueError("同じ案件名が既に登録されています。") from exc

    def load_estimate(
        self, estimate_id: int
    ) -> tuple[dict[str, Any], list[EstimateNode]] | None:
        """Load an estimate header and reconstruct its 4-tier EstimateNode tree."""
        logger.info("Loading estimate_id=%s", estimate_id)
        with self.db.connection() as conn:
            header_row = conn.execute(
                """
                SELECT id, name, client_name, version, author, description,
                       total_man_days, created_at, updated_at
                FROM estimates
                WHERE id = ?
                """,
                (estimate_id,),
            ).fetchone()
            if header_row is None:
                return None

            header = dict(header_row)

            large_rows = conn.execute(
                """
                SELECT id, name, order_num, remarks
                FROM large_categories
                WHERE estimate_id = ?
                ORDER BY order_num ASC, id ASC
                """,
                (estimate_id,),
            ).fetchall()

            roots: list[EstimateNode] = []
            large_map: dict[int, EstimateNode] = {}
            for row in large_rows:
                node = EstimateNode(
                    name=row["name"],
                    level=LEVEL_LARGE,
                    db_id=row["id"],
                    remarks=row["remarks"] or "",
                )
                roots.append(node)
                large_map[row["id"]] = node

            if not large_map:
                return header, roots

            medium_rows = conn.execute(
                """
                SELECT m.id, m.large_category_id, m.name, m.order_num, m.remarks
                FROM medium_categories m
                INNER JOIN large_categories l ON l.id = m.large_category_id
                WHERE l.estimate_id = ?
                ORDER BY m.order_num ASC, m.id ASC
                """,
                (estimate_id,),
            ).fetchall()

            medium_map: dict[int, EstimateNode] = {}
            for row in medium_rows:
                parent = large_map.get(row["large_category_id"])
                if parent is None:
                    continue
                node = EstimateNode(
                    name=row["name"],
                    level=LEVEL_MEDIUM,
                    db_id=row["id"],
                    remarks=row["remarks"] or "",
                )
                parent.add_child(node)
                medium_map[row["id"]] = node

            if not medium_map:
                return header, roots

            small_rows = conn.execute(
                """
                SELECT s.id, s.medium_category_id, s.name, s.order_num, s.remarks
                FROM small_categories s
                INNER JOIN medium_categories m ON m.id = s.medium_category_id
                INNER JOIN large_categories l ON l.id = m.large_category_id
                WHERE l.estimate_id = ?
                ORDER BY s.order_num ASC, s.id ASC
                """,
                (estimate_id,),
            ).fetchall()

            small_map: dict[int, EstimateNode] = {}
            for row in small_rows:
                parent = medium_map.get(row["medium_category_id"])
                if parent is None:
                    continue
                node = EstimateNode(
                    name=row["name"],
                    level=LEVEL_SMALL,
                    db_id=row["id"],
                    remarks=row["remarks"] or "",
                )
                parent.add_child(node)
                small_map[row["id"]] = node

            if not small_map:
                return header, roots

            detail_rows = conn.execute(
                """
                SELECT d.id, d.small_category_id, d.name, d.type_id,
                       COALESCE(t.name, d.type_name, '') AS resolved_type_name,
                       d.man_days, d.remarks, d.order_num
                FROM detail_items d
                INNER JOIN small_categories s ON s.id = d.small_category_id
                INNER JOIN medium_categories m ON m.id = s.medium_category_id
                INNER JOIN large_categories l ON l.id = m.large_category_id
                LEFT JOIN type_master t ON t.id = d.type_id
                WHERE l.estimate_id = ?
                ORDER BY d.order_num ASC, d.id ASC
                """,
                (estimate_id,),
            ).fetchall()

            for row in detail_rows:
                parent = small_map.get(row["small_category_id"])
                if parent is None:
                    continue
                node = EstimateNode(
                    name=row["name"],
                    level=LEVEL_DETAIL,
                    db_id=row["id"],
                    type_id=row["type_id"],
                    type_name=row["resolved_type_name"] or "",
                    manual_man_days=float(row["man_days"] or 0.0),
                    remarks=row["remarks"] or "",
                )
                parent.add_child(node)

            return header, roots

    def save_estimate(
        self,
        *,
        estimate_id: int | None,
        name: str,
        client_name: str = "",
        version: str = "1.0",
        author: str = "",
        description: str = "",
        roots: list[EstimateNode],
        expected_updated_at: str | None = None,
        force: bool = False,
    ) -> tuple[int, str]:
        """Atomically save all 5 basic properties and 4-tier hierarchy inside BEGIN IMMEDIATE.

        Enforces optimistic locking via estimates.updated_at unless force=True.
        Returns (estimate_id, new_updated_at).
        """
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("案件名を入力してください。")

        total_man_days = calculate_total_man_days(roots)
        new_updated_at = _now_timestamp()
        logger.info(
            "Starting save_estimate: estimate_id=%s name=%r total_man_days=%.2f force=%s",
            estimate_id,
            clean_name,
            total_man_days,
            force,
        )

        conn = self.db.get_connection()
        conn.isolation_level = None  # Explicit transaction control for BEGIN IMMEDIATE
        try:
            conn.execute("BEGIN IMMEDIATE;")
            logger.info("DB transaction BEGIN IMMEDIATE acquired")

            if estimate_id is None:
                cur = conn.execute(
                    """
                    INSERT INTO estimates (
                        name, client_name, version, author, description,
                        total_man_days, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean_name,
                        client_name.strip(),
                        version.strip() or "1.0",
                        author.strip(),
                        description.strip(),
                        total_man_days,
                        new_updated_at,
                        new_updated_at,
                    ),
                )
                saved_estimate_id = int(cur.lastrowid)
            else:
                existing = conn.execute(
                    "SELECT updated_at FROM estimates WHERE id = ?", (estimate_id,)
                ).fetchone()
                if existing is None:
                    conn.execute("ROLLBACK;")
                    logger.warning("OptimisticLockError: estimate_id=%s was deleted", estimate_id)
                    raise OptimisticLockError(
                        "対象の案件・見積もりは他のユーザーによって削除されています。",
                        current_updated_at=None,
                    )

                current_updated_at = str(existing["updated_at"])
                if not force and expected_updated_at != current_updated_at:
                    conn.execute("ROLLBACK;")
                    logger.warning(
                        "OptimisticLockError: estimate_id=%s expected=%s current=%s",
                        estimate_id,
                        expected_updated_at,
                        current_updated_at,
                    )
                    raise OptimisticLockError(
                        "他のユーザーによって見積もりが更新されています。"
                        "最新データを再読み込みするか、確認のうえ強制上書きしてください。",
                        current_updated_at=current_updated_at,
                    )

                new_updated_at = _now_timestamp(after=current_updated_at)

                conn.execute(
                    """
                    UPDATE estimates
                    SET name = ?, client_name = ?, version = ?, author = ?,
                        description = ?, total_man_days = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        clean_name,
                        client_name.strip(),
                        version.strip() or "1.0",
                        author.strip(),
                        description.strip(),
                        total_man_days,
                        new_updated_at,
                        estimate_id,
                    ),
                )
                conn.execute(
                    "DELETE FROM large_categories WHERE estimate_id = ?",
                    (estimate_id,),
                )
                saved_estimate_id = int(estimate_id)

            # Persist 4-tier tree
            for l_idx, large in enumerate(roots):
                if large.level != LEVEL_LARGE:
                    raise ValueError(f"Root node must be Level 1, got {large.level}.")
                l_cur = conn.execute(
                    """
                    INSERT INTO large_categories (estimate_id, name, order_num, remarks)
                    VALUES (?, ?, ?, ?)
                    """,
                    (saved_estimate_id, large.name, l_idx, large.remarks),
                )
                large.db_id = int(l_cur.lastrowid)

                for m_idx, medium in enumerate(large.children):
                    m_cur = conn.execute(
                        """
                        INSERT INTO medium_categories (large_category_id, name, order_num, remarks)
                        VALUES (?, ?, ?, ?)
                        """,
                        (large.db_id, medium.name, m_idx, medium.remarks),
                    )
                    medium.db_id = int(m_cur.lastrowid)

                    for s_idx, small in enumerate(medium.children):
                        s_cur = conn.execute(
                            """
                            INSERT INTO small_categories (medium_category_id, name, order_num, remarks)
                            VALUES (?, ?, ?, ?)
                            """,
                            (medium.db_id, small.name, s_idx, small.remarks),
                        )
                        small.db_id = int(s_cur.lastrowid)

                        for d_idx, detail in enumerate(small.children):
                            d_cur = conn.execute(
                                """
                                INSERT INTO detail_items (
                                    small_category_id, name, type_id, type_name,
                                    man_days, remarks, order_num
                                )
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    small.db_id,
                                    detail.name,
                                    detail.type_id,
                                    detail.type_name,
                                    float(detail.manual_man_days),
                                    detail.remarks,
                                    d_idx,
                                ),
                            )
                            detail.db_id = int(d_cur.lastrowid)

            conn.execute("COMMIT;")
            logger.info(
                "Committed save_estimate: estimate_id=%s updated_at=%s",
                saved_estimate_id,
                new_updated_at,
            )
            return saved_estimate_id, new_updated_at
        except OptimisticLockError:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        except sqlite3.IntegrityError as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            logger.warning("Duplicate estimate name on save: %r", clean_name)
            raise ValueError("同じ案件名が既に登録されています。") from exc
        except Exception:
            if conn.in_transaction:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    logger.exception("Failed to rollback save_estimate transaction")
            logger.exception("Unexpected error during save_estimate")
            raise
        finally:
            conn.close()

    def delete_estimate(self, estimate_id: int) -> None:
        """Delete an estimate record; all 4 child tiers are removed via ON DELETE CASCADE."""
        logger.info("Deleting estimate_id=%s (cascading 4 tiers)", estimate_id)
        with self.db.connection() as conn:
            conn.execute("DELETE FROM estimates WHERE id = ?", (estimate_id,))
            conn.commit()

    # ------------------------------------------------------------------
    # Excel Export (.xlsx)
    # ------------------------------------------------------------------
    def export_to_excel(
        self,
        *,
        name: str,
        client_name: str = "",
        version: str = "1.0",
        author: str = "",
        description: str = "",
        roots: list[EstimateNode],
        man_days_per_month: float | None = None,
        output: str | Path | io.BytesIO | None = None,
    ) -> Path | io.BytesIO:
        """Generate a presentation-ready Excel workbook with unified 5-field header and 4-tier WBS."""
        rate = (
            float(man_days_per_month)
            if man_days_per_month is not None
            else self.get_man_days_per_month()
        )
        total_days = calculate_total_man_days(roots)
        total_months = calculate_man_months(total_days, rate)
        type_summary = aggregate_by_type(roots, rate, self.get_type_color_map())

        wb = Workbook()
        ws = wb.active
        ws.title = "見積内訳書"
        ws.views.sheetView[0].showGridLines = True

        # Shared styles
        font_family = "Meiryo UI"
        title_font = Font(name=font_family, size=15, bold=True, color="1F497D")
        label_font = Font(name=font_family, size=10, bold=True, color="333333")
        normal_font = Font(name=font_family, size=10, bold=False, color="000000")
        bold_font = Font(name=font_family, size=10, bold=True, color="000000")
        header_font = Font(name=font_family, size=10, bold=True, color="FFFFFF")

        header_fill = PatternFill(fill_type="solid", start_color="1F497D", end_color="1F497D")
        large_fill = PatternFill(fill_type="solid", start_color="E6EEF8", end_color="E6EEF8")
        medium_fill = PatternFill(fill_type="solid", start_color="EBF5EB", end_color="EBF5EB")
        small_fill = PatternFill(fill_type="solid", start_color="FFF9E6", end_color="FFF9E6")
        detail_fill = PatternFill(fill_type="solid", start_color="FFFFFF", end_color="FFFFFF")
        total_fill = PatternFill(fill_type="solid", start_color="FCE4D6", end_color="FCE4D6")

        thin_side = Side(style="thin", color="BFBFBF")
        double_side = Side(style="double", color="333333")
        top_thin_dark = Side(style="thin", color="333333")

        cell_border = Border(
            left=thin_side, right=thin_side, top=thin_side, bottom=thin_side
        )
        total_border = Border(
            left=thin_side, right=thin_side, top=top_thin_dark, bottom=double_side
        )

        align_left = Alignment(horizontal="left", vertical="center", wrap_text=True)
        align_center = Alignment(horizontal="center", vertical="center")
        align_right = Alignment(horizontal="right", vertical="center")

        # Header Block (Rows 1..5) — unified 5 basic properties
        clean_name = (name or "").strip()
        ws["A1"] = f"{clean_name} 見積書" if clean_name else "見積書"
        ws["A1"].font = title_font
        ws.row_dimensions[1].height = 26

        ws["A2"] = "クライアント名"
        ws["A2"].font = label_font
        ws["B2"] = (client_name or "").strip()
        ws["B2"].font = normal_font
        ws["E2"] = "版数"
        ws["E2"].font = label_font
        ws["F2"] = (version or "1.0").strip()
        ws["F2"].font = normal_font

        ws["A3"] = "担当者"
        ws["A3"].font = label_font
        ws["B3"] = (author or "").strip()
        ws["B3"].font = normal_font
        ws["E3"] = "出力日時"
        ws["E3"].font = label_font
        ws["F3"] = datetime.now().strftime("%Y/%m/%d %H:%M")
        ws["F3"].font = normal_font

        ws["A4"] = "総見積工数"
        ws["A4"].font = label_font
        ws["B4"] = f"{total_days:.2f} 人・日  (約 {total_months:.2f} 人月)"
        ws["B4"].font = Font(name=font_family, size=11, bold=True, color="1F497D")
        ws["E4"] = "人月換算レート"
        ws["E4"].font = label_font
        ws["F4"] = f"{rate:.1f} 人・日 / 人月"
        ws["F4"].font = normal_font

        ws["A5"] = "概要"
        ws["A5"].font = label_font
        ws.merge_cells("B5:G5")
        ws["B5"] = (description or "").strip()
        ws["B5"].font = normal_font
        ws["B5"].alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
        ws.row_dimensions[5].height = 22

        # Estimate Detail Table Header (Row 7, Columns A..G)
        detail_headers = [
            "大分類",
            "中分類",
            "小分類",
            "詳細項目",
            "種別 (工程)",
            "工数 (人・日)",
            "備考",
        ]
        ws.row_dimensions[7].height = 22
        for col_idx, text in enumerate(detail_headers, start=1):
            cell = ws.cell(row=7, column=col_idx, value=text)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = cell_border
            cell.alignment = align_center

        # Populate Estimate Detail Rows (Row 8+)
        row_idx = 8
        for large in roots:
            self._write_excel_detail_row(
                ws,
                row_idx,
                values=[large.name, "", "", "", "", large.man_days, large.remarks],
                font=bold_font,
                fill=large_fill,
                border=cell_border,
                align_left=align_left,
                align_right=align_right,
            )
            row_idx += 1

            for medium in large.children:
                self._write_excel_detail_row(
                    ws,
                    row_idx,
                    values=["", medium.name, "", "", "", medium.man_days, medium.remarks],
                    font=bold_font,
                    fill=medium_fill,
                    border=cell_border,
                    align_left=align_left,
                    align_right=align_right,
                )
                row_idx += 1

                for small in medium.children:
                    self._write_excel_detail_row(
                        ws,
                        row_idx,
                        values=["", "", small.name, "", "", small.man_days, small.remarks],
                        font=bold_font,
                        fill=small_fill,
                        border=cell_border,
                        align_left=align_left,
                        align_right=align_right,
                    )
                    row_idx += 1

                    for detail in small.children:
                        self._write_excel_detail_row(
                            ws,
                            row_idx,
                            values=[
                                "",
                                "",
                                "",
                                detail.name,
                                detail.type_name,
                                detail.man_days,
                                detail.remarks,
                            ],
                            font=normal_font,
                            fill=detail_fill,
                            border=cell_border,
                            align_left=align_left,
                            align_right=align_right,
                        )
                        row_idx += 1

        # Grand Total Row (Columns A..G)
        self._write_excel_detail_row(
            ws,
            row_idx,
            values=["総合計", "", "", "", "", total_days, f"約 {total_months:.2f} 人月"],
            font=bold_font,
            fill=total_fill,
            border=total_border,
            align_left=align_left,
            align_right=align_right,
        )

        # Process/Type Summary Table Header (Row 7, Columns I..L)
        summary_headers = [
            "工程 / 種別",
            "工数 (人・日)",
            "工数 (人・月)",
            "構成比 (%)",
        ]
        for offset, text in enumerate(summary_headers):
            col_idx = 9 + offset  # I=9, J=10, K=11, L=12
            cell = ws.cell(row=7, column=col_idx, value=text)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = cell_border
            cell.alignment = align_center

        # Populate Summary Rows (Row 8+)
        s_row = 8
        for item in type_summary:
            c_name = ws.cell(row=s_row, column=9, value=str(item["type_name"]))
            c_days = ws.cell(row=s_row, column=10, value=float(item["man_days"]))
            c_months = ws.cell(row=s_row, column=11, value=float(item["man_months"]))
            c_ratio = ws.cell(row=s_row, column=12, value=float(item["ratio"]) / 100.0)

            for cell in (c_name, c_days, c_months, c_ratio):
                cell.font = normal_font
                cell.fill = detail_fill
                cell.border = cell_border

            c_name.alignment = align_left
            c_days.alignment = align_right
            c_days.number_format = "0.00"
            c_months.alignment = align_right
            c_months.number_format = "0.00"
            c_ratio.alignment = align_right
            c_ratio.number_format = "0.0%"
            s_row += 1

        # Summary Total Row (Columns I..L)
        t_name = ws.cell(row=s_row, column=9, value="合計")
        t_days = ws.cell(row=s_row, column=10, value=total_days)
        t_months = ws.cell(row=s_row, column=11, value=total_months)
        t_ratio = ws.cell(row=s_row, column=12, value=1.0 if total_days > 0 else 0.0)

        for cell in (t_name, t_days, t_months, t_ratio):
            cell.font = bold_font
            cell.fill = total_fill
            cell.border = total_border

        t_name.alignment = align_left
        t_days.alignment = align_right
        t_days.number_format = "0.00"
        t_months.alignment = align_right
        t_months.number_format = "0.00"
        t_ratio.alignment = align_right
        t_ratio.number_format = "0.0%"

        # Column widths
        col_widths = {
            "A": 22,
            "B": 22,
            "C": 22,
            "D": 28,
            "E": 20,
            "F": 15,
            "G": 28,
            "H": 4,
            "I": 24,
            "J": 15,
            "K": 15,
            "L": 14,
        }
        for col_letter, width in col_widths.items():
            ws.column_dimensions[col_letter].width = width

        # Save to BytesIO or file path
        if output is None:
            buf = io.BytesIO()
            wb.save(buf)
            buf.seek(0)
            return buf
        if isinstance(output, io.BytesIO):
            wb.save(output)
            output.seek(0)
            return output

        target_path = Path(output)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        wb.save(str(target_path))
        return target_path

    @staticmethod
    def _write_excel_detail_row(
        ws: Any,
        row_idx: int,
        *,
        values: list[Any],
        font: Font,
        fill: PatternFill,
        border: Border,
        align_left: Alignment,
        align_right: Alignment,
    ) -> None:
        for col_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.font = font
            cell.fill = fill
            cell.border = border
            if col_idx == 6:
                cell.alignment = align_right
                cell.number_format = "0.00"
            else:
                cell.alignment = align_left

    # ------------------------------------------------------------------
    # CSV Export (.csv, utf-8-sig)
    # ------------------------------------------------------------------
    def export_to_csv(
        self,
        *,
        name: str,
        client_name: str = "",
        version: str = "1.0",
        author: str = "",
        description: str = "",
        roots: list[EstimateNode],
        output: str | Path | io.BytesIO | None = None,
    ) -> Path | io.BytesIO:
        """Generate a UTF-8 with BOM CSV with unified 5-field header and flat detail rows."""
        total_days = calculate_total_man_days(roots)

        text_buf = io.StringIO()
        writer = csv.writer(text_buf, lineterminator="\r\n")
        writer.writerow(["案件名", (name or "").strip()])
        writer.writerow(
            [
                "クライアント名",
                (client_name or "").strip(),
                "版数",
                (version or "1.0").strip(),
                "担当者",
                (author or "").strip(),
            ]
        )
        writer.writerow(["概要", (description or "").strip()])
        writer.writerow([])
        writer.writerow(
            ["大分類", "中分類", "小分類", "詳細項目", "種別", "工数(人・日)", "備考"]
        )

        for large in roots:
            for medium in large.children:
                for small in medium.children:
                    for detail in small.children:
                        writer.writerow(
                            [
                                large.name,
                                medium.name,
                                small.name,
                                detail.name,
                                detail.type_name,
                                f"{detail.man_days:.2f}",
                                detail.remarks,
                            ]
                        )

        writer.writerow(["合計工数", "", "", "", "", f"{total_days:.2f}", "人・日"])
        encoded = text_buf.getvalue().encode("utf-8-sig")

        if output is None:
            buf = io.BytesIO(encoded)
            buf.seek(0)
            return buf
        if isinstance(output, io.BytesIO):
            output.write(encoded)
            output.seek(0)
            return output

        target_path = Path(output)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(encoded)
        return target_path
