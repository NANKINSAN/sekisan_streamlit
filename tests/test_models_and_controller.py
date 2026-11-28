"""Unit & integration tests for paths, unified database, migration, tree model, controller, and exports."""

from __future__ import annotations

import csv
import io
import sqlite3
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

from controllers.estimate_controller import EstimateController, OptimisticLockError
from models.database import DEFAULT_TYPES, DatabaseManager
from models.tree_item import (
    LEVEL_LARGE,
    LEVEL_SMALL,
    EstimateNode,
    calculate_total_man_days,
    copy_node_to_parent,
    move_node_by_uid,
    remove_node_by_uid,
)
from utils import paths


def _build_sample_tree(types: list[dict]) -> list[EstimateNode]:
    """Create a sample 4-tier tree with 2 large categories and 3 detail items."""
    t_req = types[0]  # 要件定義
    t_be = types[4]   # バックエンド実装

    large1 = EstimateNode(name="管理画面", level=LEVEL_LARGE, remarks="管理機能一式")
    med1 = large1.create_child("ユーザー管理")
    small1 = med1.create_child("一覧・検索機能")
    small1.create_child(
        "画面要件ヒアリング",
        type_id=t_req["id"],
        type_name=t_req["name"],
        manual_man_days=2.5,
        remarks="初回打合せ含む",
    )
    small1.create_child(
        "API設計・実装",
        type_id=t_be["id"],
        type_name=t_be["name"],
        manual_man_days=7.5,
        remarks="REST API",
    )

    large2 = EstimateNode(name="バッチ処理", level=LEVEL_LARGE)
    med2 = large2.create_child("日次集計")
    small2 = med2.create_child("売上バッチ")
    small2.create_child(
        "バッチ本体実装",
        type_id=t_be["id"],
        type_name=t_be["name"],
        manual_man_days=10.0,
    )

    return [large1, large2]


def test_db_initialization_wal_unified_schema_and_seed(tmp_path: Path) -> None:
    db_file = tmp_path / "test_sekisan.db"
    db = DatabaseManager(db_file)

    with db.connection() as conn:
        journal = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        timeout = conn.execute("PRAGMA busy_timeout;").fetchone()[0]

        assert str(journal).lower() == "wal"
        assert fk == 1
        assert timeout == 10000

        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "project_master" not in tables
        expected_tables = {
            "type_master",
            "app_settings",
            "estimates",
            "large_categories",
            "medium_categories",
            "small_categories",
            "detail_items",
        }
        assert expected_tables.issubset(tables)

        est_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(estimates)").fetchall()
        }
        assert {
            "id",
            "name",
            "client_name",
            "version",
            "author",
            "description",
            "total_man_days",
            "created_at",
            "updated_at",
        }.issubset(est_cols)

    ctrl = EstimateController(db)
    types = ctrl.list_types()
    assert len(types) == len(DEFAULT_TYPES) == 12
    assert all(t["color"].startswith("#") for t in types)
    assert ctrl.get_setting("man_days_per_month") == "20.0"
    assert ctrl.get_man_days_per_month() == 20.0


def test_legacy_schema_auto_migration(tmp_path: Path) -> None:
    """Verify legacy DB with project_master + estimates(title, project_id, notes) migrates cleanly."""
    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_file))
    try:
        conn.executescript(
            """
            CREATE TABLE project_master (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                client_name TEXT DEFAULT '',
                description TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE estimates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER,
                title TEXT NOT NULL,
                version TEXT DEFAULT '1.0',
                author TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                total_man_days REAL DEFAULT 0.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (project_id) REFERENCES project_master(id) ON DELETE SET NULL
            );
            CREATE TABLE large_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                estimate_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                order_num INTEGER DEFAULT 0,
                remarks TEXT DEFAULT '',
                FOREIGN KEY (estimate_id) REFERENCES estimates(id) ON DELETE CASCADE
            );
            INSERT INTO project_master (id, name, client_name, description)
            VALUES (1, '旧案件A', '旧クライアントA', '旧概要A'),
                   (2, '見積なし旧案件B', '旧クライアントB', '旧概要B');
            INSERT INTO estimates (id, project_id, title, version, author, notes, total_man_days)
            VALUES (10, 1, '旧タイトルA', '2.0', '山田', '旧メモ', 12.5);
            INSERT INTO large_categories (id, estimate_id, name, order_num, remarks)
            VALUES (100, 10, '移行大分類', 0, '');
            """
        )
        conn.commit()
    finally:
        conn.close()

    # Opening DatabaseManager triggers automatic migration
    db = DatabaseManager(db_file)
    ctrl = EstimateController(db)

    with db.connection() as c:
        tables = {
            r["name"]
            for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "project_master" not in tables

    all_est = ctrl.list_estimates()
    names = {e["name"] for e in all_est}
    assert names == {"旧案件A", "見積なし旧案件B"}

    header_a, roots_a = ctrl.load_estimate(10)
    assert header_a["name"] == "旧案件A"
    assert header_a["client_name"] == "旧クライアントA"
    assert header_a["version"] == "2.0"
    assert header_a["author"] == "山田"
    assert header_a["description"] == "旧概要A"
    assert len(roots_a) == 1
    assert roots_a[0].name == "移行大分類"


def test_master_crud_duplicate_name_and_cascade_delete(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "crud.db")
    ctrl = EstimateController(db)

    # Type CRUD
    tid = ctrl.create_type("セキュリティ診断", 99, "#112233")
    assert any(t["id"] == tid and t["color"] == "#112233" for t in ctrl.list_types())
    ctrl.update_type(tid, "脆弱性診断", 98, "#445566")
    assert any(t["id"] == tid and t["name"] == "脆弱性診断" for t in ctrl.list_types())

    # Settings CRUD
    ctrl.set_man_days_per_month(18.5)
    assert ctrl.get_man_days_per_month() == 18.5

    # Create & duplicate name check
    eid, ts = ctrl.create_estimate("基幹システム刷新", "株式会社テスト", "1.0", "担当A", "フェーズ1")
    with pytest.raises(ValueError, match="同じ案件名"):
        ctrl.create_estimate("基幹システム刷新")

    # Save with 4-tier tree + custom type
    large = EstimateNode("L1", LEVEL_LARGE)
    med = large.create_child("M1")
    small = med.create_child("S1")
    small.create_child("D1", type_id=tid, type_name="脆弱性診断", manual_man_days=3.0)

    eid, _ = ctrl.save_estimate(
        estimate_id=eid,
        name="基幹システム刷新v2",
        client_name="株式会社テスト",
        version="1.1",
        author="担当B",
        description="更新後概要",
        roots=[large],
        expected_updated_at=ts,
    )

    # Deleting type sets detail_items.type_id = NULL (ON DELETE SET NULL)
    ctrl.delete_type(tid)
    header, roots_after = ctrl.load_estimate(eid)
    assert header["name"] == "基幹システム刷新v2"
    assert header["description"] == "更新後概要"
    detail = roots_after[0].children[0].children[0].children[0]
    assert detail.type_id is None
    assert detail.type_name == "脆弱性診断"

    # Deleting estimate cascades to all 4 child tables
    ctrl.delete_estimate(eid)
    assert ctrl.get_estimate(eid) is None
    with db.connection() as conn:
        for tbl in ("large_categories", "medium_categories", "small_categories", "detail_items"):
            assert conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0] == 0


def test_tree_rollup_clone_and_mutations(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "tree.db")
    ctrl = EstimateController(db)
    roots = _build_sample_tree(ctrl.list_types())

    assert roots[0].man_days == pytest.approx(10.0)
    assert roots[0].children[0].man_days == pytest.approx(10.0)
    assert roots[0].children[0].children[0].man_days == pytest.approx(10.0)
    assert roots[1].man_days == pytest.approx(10.0)
    assert calculate_total_man_days(roots) == pytest.approx(20.0)

    with pytest.raises(ValueError):
        roots[0].add_child(EstimateNode("飛び級", LEVEL_SMALL))
    detail_node = roots[0].children[0].children[0].children[0]
    with pytest.raises(ValueError):
        detail_node.create_child("不可")

    roots[0].db_id = 123
    cloned = roots[0].clone()
    assert cloned.uid != roots[0].uid
    assert cloned.db_id is None
    assert cloned.man_days == pytest.approx(10.0)
    cloned.children[0].children[0].children[0].manual_man_days = 99.0
    assert roots[0].man_days == pytest.approx(10.0)

    src_small = roots[0].children[0].children[0]
    target_med = roots[1].children[0]
    copied_small = copy_node_to_parent(roots, src_small.uid, target_med.uid)
    assert copied_small.uid != src_small.uid
    assert len(target_med.children) == 2
    assert roots[1].man_days == pytest.approx(20.0)

    assert move_node_by_uid(roots, roots[1].uid, -1) is True
    assert roots[0].name == "バッチ処理"
    assert remove_node_by_uid(roots, copied_small.uid) is True
    assert roots[0].man_days == pytest.approx(10.0)


def test_optimistic_locking_and_force_overwrite(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "lock.db")
    ctrl = EstimateController(db)
    roots = _build_sample_tree(ctrl.list_types())

    eid, ts1 = ctrl.save_estimate(
        estimate_id=None,
        name="初期見積",
        client_name="クライアントA",
        version="1.0",
        author="UserA",
        description="初期概要",
        roots=roots,
    )

    _, ts2 = ctrl.save_estimate(
        estimate_id=eid,
        name="UserB更新版",
        client_name="クライアントA",
        version="1.1",
        author="UserB",
        description="B更新",
        roots=roots,
        expected_updated_at=ts1,
    )
    assert ts2 != ts1

    with pytest.raises(OptimisticLockError) as exc_info:
        ctrl.save_estimate(
            estimate_id=eid,
            name="UserA競合版",
            version="1.2",
            author="UserA",
            roots=roots,
            expected_updated_at=ts1,
            force=False,
        )
    assert exc_info.value.current_updated_at == ts2

    header, _ = ctrl.load_estimate(eid)
    assert header["name"] == "UserB更新版"

    _, ts3 = ctrl.save_estimate(
        estimate_id=eid,
        name="UserA強制上書き版",
        version="1.2",
        author="UserA",
        roots=roots,
        expected_updated_at=ts1,
        force=True,
    )
    assert ts3 != ts2
    header_after, _ = ctrl.load_estimate(eid)
    assert header_after["name"] == "UserA強制上書き版"

    ctrl.delete_estimate(eid)
    with pytest.raises(OptimisticLockError):
        ctrl.save_estimate(
            estimate_id=eid,
            name="削除済みへの保存",
            roots=roots,
            expected_updated_at=ts3,
            force=True,
        )


def test_excel_export_structure_and_man_months(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "excel.db")
    ctrl = EstimateController(db)
    ctrl.set_man_days_per_month(20.0)
    roots = _build_sample_tree(ctrl.list_types())

    buf = ctrl.export_to_excel(
        name="サンプル案件",
        client_name="株式会社テスト",
        version="1.0",
        author="見積太郎",
        description="前提条件テスト概要",
        roots=roots,
    )
    assert isinstance(buf, io.BytesIO)

    wb = load_workbook(buf)
    assert wb.sheetnames == ["見積内訳書"]
    ws = wb["見積内訳書"]

    assert ws.views.sheetView[0].showGridLines is True
    assert ws["A1"].value == "サンプル案件 見積書"
    assert ws["A1"].font.name == "Meiryo UI"
    assert ws["A1"].font.size == 15
    assert ws["A1"].font.bold is True
    assert ws["B2"].value == "株式会社テスト"
    assert ws["F2"].value == "1.0"
    assert ws["B3"].value == "見積太郎"
    assert ws["B5"].value == "前提条件テスト概要"
    assert ws["B5"].alignment.wrap_text is True
    assert "20.00 人・日" in str(ws["B4"].value)
    assert "1.00 人月" in str(ws["B4"].value)

    assert [ws.cell(7, c).value for c in range(1, 8)] == [
        "大分類",
        "中分類",
        "小分類",
        "詳細項目",
        "種別 (工程)",
        "工数 (人・日)",
        "備考",
    ]
    assert ws["A8"].fill.start_color.rgb.endswith("E6EEF8")
    assert ws["B9"].fill.start_color.rgb.endswith("EBF5EB")
    assert ws["C10"].fill.start_color.rgb.endswith("FFF9E6")

    total_row = next(
        r for r in range(8, ws.max_row + 1) if ws.cell(r, 1).value == "総合計"
    )
    assert ws.cell(total_row, 6).value == pytest.approx(20.0)
    assert ws.cell(total_row, 1).fill.start_color.rgb.endswith("FCE4D6")
    assert ws.cell(total_row, 1).border.bottom.style == "double"

    assert [ws.cell(7, c).value for c in range(9, 13)] == [
        "工程 / 種別",
        "工数 (人・日)",
        "工数 (人・月)",
        "構成比 (%)",
    ]
    assert ws["I8"].value == "バックエンド実装"
    assert ws["J8"].value == pytest.approx(17.5)
    assert ws["K8"].value == pytest.approx(17.5 / 20.0)
    assert ws["L8"].value == pytest.approx(0.875)
    assert ws["I10"].value == "合計"
    assert ws["K10"].value == pytest.approx(1.0)
    assert ws["L10"].value == pytest.approx(1.0)
    assert ws["I10"].border.bottom.style == "double"

    # Empty description also exports cleanly to file path
    out_file = tmp_path / "out.xlsx"
    res = ctrl.export_to_excel(
        name="ファイル出力テスト",
        client_name="",
        version="1.0",
        author="",
        description="",
        roots=roots,
        output=out_file,
    )
    assert res == out_file
    assert out_file.exists() and out_file.stat().st_size > 0


def test_csv_export_utf8_sig_format(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "csv.db")
    ctrl = EstimateController(db)
    roots = _build_sample_tree(ctrl.list_types())

    buf = ctrl.export_to_csv(
        name="サンプル案件",
        client_name="株式会社テスト",
        version="1.2",
        author="担当太郎",
        description="CSVテスト概要",
        roots=roots,
    )
    raw = buf.getvalue()
    assert raw.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM

    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    assert rows[0] == ["案件名", "サンプル案件"]
    assert rows[1] == ["クライアント名", "株式会社テスト", "版数", "1.2", "担当者", "担当太郎"]
    assert rows[2] == ["概要", "CSVテスト概要"]
    assert rows[3] == []
    assert rows[4] == ["大分類", "中分類", "小分類", "詳細項目", "種別", "工数(人・日)", "備考"]
    assert rows[5][:6] == [
        "管理画面",
        "ユーザー管理",
        "一覧・検索機能",
        "画面要件ヒアリング",
        "要件定義",
        "2.50",
    ]
    assert rows[-1] == ["合計工数", "", "", "", "", "20.00", "人・日"]


def test_paths_frozen_and_normal(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    assert paths.get_resource_path("app.py").name == "app.py"
    assert paths.get_db_path().name == "sekisan.db"

    fake_meipass = tmp_path / "_internal"
    fake_exe = tmp_path / "SekisanApp.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_meipass), raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))

    assert paths.get_resource_path("app.py") == fake_meipass / "app.py"
    assert paths.get_app_data_dir() == tmp_path.resolve()
    assert paths.get_db_path() == tmp_path.resolve() / "sekisan.db"


def test_models_and_controllers_have_no_streamlit_import() -> None:
    root = Path(__file__).resolve().parent.parent
    for folder in ("models", "controllers"):
        for py_file in (root / folder).glob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            assert "import streamlit" not in content
            assert "from streamlit" not in content
