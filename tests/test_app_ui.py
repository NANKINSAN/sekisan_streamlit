"""UI integration tests using Streamlit AppTest for unified estimates schema."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from controllers.estimate_controller import EstimateController
from models.database import DatabaseManager
from views.state import ESTIMATE_SELECT_KEY


def _app_path() -> str:
    return str(Path(__file__).resolve().parent.parent / "app.py")


def test_app_boot_edit_5_fields_add_hierarchy_and_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "ui_test.db"
    monkeypatch.setenv("SEKISAN_DB_PATH", str(db_file))
    monkeypatch.setenv("SEKISAN_LOG_PATH", str(tmp_path / "ui_test.log"))

    ctrl = EstimateController(DatabaseManager(db_file))
    eid, _ = ctrl.create_estimate(
        "次期基幹システム開発", "株式会社テスト", "1.0", "担当太郎", "初期概要"
    )

    at = AppTest.from_file(_app_path(), default_timeout=15)
    at.run()

    assert not at.exception
    assert at.session_state["is_dirty"] is False
    assert len(at.session_state["roots"]) == 0

    # Verify removed legacy widgets do not exist and unified 5 fields do exist
    assert all(ti.label != "特記事項" for ti in at.text_input)
    assert all("新規見積" not in b.label for b in at.button)
    for expected_label in ("案件名", "クライアント名", "版数", "担当者", "概要"):
        assert any(ti.label == expected_label for ti in at.text_input)

    # Select seeded estimate -> loads all 5 basic properties
    next(sb for sb in at.selectbox if sb.key == ESTIMATE_SELECT_KEY).set_value(eid).run()
    assert not at.exception
    assert at.session_state["current_estimate_id"] == eid
    assert at.session_state["estimate_name"] == "次期基幹システム開発"
    assert at.session_state["estimate_client_name"] == "株式会社テスト"
    assert at.session_state["estimate_author"] == "担当太郎"
    assert at.session_state["estimate_description"] == "初期概要"

    # Editing basic info ("概要") sets is_dirty = True
    desc_input = next(ti for ti in at.text_input if ti.label == "概要")
    desc_input.set_value("更新後の案件概要").run()
    assert not at.exception
    assert at.session_state["is_dirty"] is True
    assert at.session_state["estimate_description"] == "更新後の案件概要"

    # Click "➕ 大分類を追加" -> default name is "" and pending_focus_uid is reset to None
    next(b for b in at.button if "大分類を追加" in b.label).click().run()
    assert not at.exception
    assert len(at.session_state["roots"]) == 1
    assert at.session_state["roots"][0].name == ""
    assert at.session_state["pending_focus_uid"] is None

    large_uid = at.session_state["roots"][0].uid
    assert any(ti.label == f"item_name_{large_uid}" for ti in at.text_input)
    assert any(ti.label == f"item_remarks_{large_uid}" for ti in at.text_input)

    # Add Medium -> Small -> Detail (all default names are "")
    next(b for b in at.button if b.key == f"add_child_{large_uid}").click().run()
    med_uid = at.session_state["roots"][0].children[0].uid
    next(b for b in at.button if b.key == f"add_child_{med_uid}").click().run()
    small_uid = at.session_state["roots"][0].children[0].children[0].uid
    next(b for b in at.button if b.key == f"add_child_{small_uid}").click().run()
    assert not at.exception

    # Enter man-days and save atomically with basic info
    at.number_input[0].set_value(5.5).run()
    next(b for b in at.button if b.label == "💾 保存").click().run()
    assert not at.exception
    assert at.session_state["is_dirty"] is False

    header, loaded_roots = ctrl.load_estimate(eid)
    assert header["name"] == "次期基幹システム開発"
    assert header["description"] == "更新後の案件概要"
    assert loaded_roots[0].man_days == pytest.approx(5.5)


def test_dirty_estimate_switch_cancel_save_and_post_switch_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "switch_test.db"
    monkeypatch.setenv("SEKISAN_DB_PATH", str(db_file))
    monkeypatch.setenv("SEKISAN_LOG_PATH", str(tmp_path / "switch_test.log"))

    ctrl = EstimateController(DatabaseManager(db_file))
    eid_a, _ = ctrl.create_estimate("案件A", "クライアントA", "1.0", "担当A", "")
    eid_b, _ = ctrl.create_estimate("案件B", "クライアントB", "1.0", "担当B", "")

    at = AppTest.from_file(_app_path(), default_timeout=15)
    at.run()
    assert not at.exception

    # Switch cleanly to Estimate A
    next(sb for sb in at.selectbox if sb.key == ESTIMATE_SELECT_KEY).set_value(eid_a).run()
    assert at.session_state["current_estimate_id"] == eid_a
    assert at.session_state["is_dirty"] is False

    # Edit Estimate A (marks is_dirty = True)
    next(b for b in at.button if "大分類を追加" in b.label).click().run()
    large_a = at.session_state["roots"][0].uid
    next(b for b in at.button if b.key == f"add_child_{large_a}").click().run()
    med_a = at.session_state["roots"][0].children[0].uid
    next(b for b in at.button if b.key == f"add_child_{med_a}").click().run()
    small_a = at.session_state["roots"][0].children[0].children[0].uid
    next(b for b in at.button if b.key == f"add_child_{small_a}").click().run()
    at.number_input[0].set_value(8.0).run()

    # Scenario 1: Dirty switch to B -> Cancel
    next(sb for sb in at.selectbox if sb.key == ESTIMATE_SELECT_KEY).set_value(eid_b).run()
    assert at.session_state["current_estimate_id"] == eid_a
    next(b for b in at.button if b.label == "キャンセル").click().run()
    assert not at.exception
    assert at.session_state["current_estimate_id"] == eid_a
    assert at.session_state[ESTIMATE_SELECT_KEY] == eid_a
    assert at.session_state["is_dirty"] is True
    assert at.session_state["roots"][0].man_days == pytest.approx(8.0)

    # Scenario 2: Dirty switch to B -> Save & Switch
    next(sb for sb in at.selectbox if sb.key == ESTIMATE_SELECT_KEY).set_value(eid_b).run()
    next(b for b in at.button if b.label == "💾 保存して切替").click().run()
    assert not at.exception
    assert at.session_state["current_estimate_id"] == eid_b
    assert at.session_state[ESTIMATE_SELECT_KEY] == eid_b
    assert at.session_state["is_dirty"] is False

    # Confirm A was saved
    header_a, roots_a = ctrl.load_estimate(eid_a)
    assert header_a["total_man_days"] == pytest.approx(8.0)
    assert roots_a[0].man_days == pytest.approx(8.0)

    # Scenario 3: Edit B after switch -> Save
    next(b for b in at.button if "大分類を追加" in b.label).click().run()
    large_b = at.session_state["roots"][0].uid
    next(b for b in at.button if b.key == f"add_child_{large_b}").click().run()
    med_b = at.session_state["roots"][0].children[0].uid
    next(b for b in at.button if b.key == f"add_child_{med_b}").click().run()
    small_b = at.session_state["roots"][0].children[0].children[0].uid
    next(b for b in at.button if b.key == f"add_child_{small_b}").click().run()
    at.number_input[0].set_value(3.25).run()

    next(b for b in at.button if b.label == "💾 保存").click().run()
    assert not at.exception
    assert at.session_state["is_dirty"] is False
    assert ctrl.get_estimate(eid_b)["total_man_days"] == pytest.approx(3.25)

    # Switch back to A -> reloads A cleanly
    next(sb for sb in at.selectbox if sb.key == ESTIMATE_SELECT_KEY).set_value(eid_a).run()
    assert at.session_state["current_estimate_id"] == eid_a
    assert at.session_state["roots"][0].man_days == pytest.approx(8.0)


def test_master_dialog_has_two_tabs_and_does_not_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "dialog_test.db"
    monkeypatch.setenv("SEKISAN_DB_PATH", str(db_file))
    monkeypatch.setenv("SEKISAN_LOG_PATH", str(tmp_path / "dialog_test.log"))

    at = AppTest.from_file(_app_path(), default_timeout=15)
    at.run()
    assert not at.exception

    next(b for b in at.button if b.label == "⚙️ マスタ・設定").click().run()
    assert not at.exception
    assert any(b.label == "閉じる" for b in at.button)
    # Only 2 tabs: Type Master and App Settings (no Project Master tab)
    tab_labels = [t.label for t in at.tabs]
    assert tab_labels == ["🏷️ 種別マスタ", "⚙️ アプリ設定（換算係数）"]

    # Subsequent action does not reopen master dialog
    next(b for b in at.button if "大分類を追加" in b.label).click().run()
    assert not at.exception
    assert all(b.label != "閉じる" for b in at.button)


def test_delete_confirmation_dialogs_open_and_do_not_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "del_dialog_test.db"
    monkeypatch.setenv("SEKISAN_DB_PATH", str(db_file))
    monkeypatch.setenv("SEKISAN_LOG_PATH", str(tmp_path / "del_dialog_test.log"))

    ctrl = EstimateController(DatabaseManager(db_file))
    eid, _ = ctrl.create_estimate("削除確認案件")

    at = AppTest.from_file(_app_path(), default_timeout=15)
    at.run()

    next(sb for sb in at.selectbox if sb.key == ESTIMATE_SELECT_KEY).set_value(eid).run()
    next(b for b in at.button if "大分類を追加" in b.label).click().run()
    large_uid = at.session_state["roots"][0].uid
    next(b for b in at.button if b.key == f"add_child_{large_uid}").click().run()

    # Row delete opens confirmation dialog
    next(b for b in at.button if b.key == f"del_{large_uid}").click().run()
    assert not at.exception
    assert len(at.session_state["roots"]) == 1
    assert any(b.label == "🗑️ 削除する" for b in at.button)

    # Estimate/project delete opens confirmation dialog
    next(b for b in at.button if b.label == "🗑️ 削除").click().run()
    assert not at.exception
    assert ctrl.get_estimate(eid) is not None
    assert any("完全に削除されます" in w.value for w in at.warning)

    # Another action does not reopen delete dialog
    next(b for b in at.button if "大分類を追加" in b.label).click().run()
    assert not at.exception
    assert all(b.label != "🗑️ 削除する" for b in at.button)
