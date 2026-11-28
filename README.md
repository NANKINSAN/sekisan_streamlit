# Sekisan App（アプリ開発見積もり作成システム）

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/badge/uv-package%20manager-DE5FE9)](https://docs.astral.sh/uv/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.40%2B-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![SQLite](https://img.shields.io/badge/SQLite-3-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)

ソフトウェア開発プロジェクトの工数見積（WBS）を、厳格な4階層構造とリアルタイム自動集計で効率的に作成・管理できる Web アプリケーションです。

**自PCでのローカル利用**、**社内サーバーでの複数人データ共有**、および **PyInstaller（フォルダ形式）による実行環境不要の配布** に対応しています。

---

## 主な特徴

### 1. 厳格な4階層構造とリアルタイム自動集計
- **大分類 ➔ 中分類 ➔ 小分類 ➔ 詳細項目** の4階層で構造化された見積を作成できます。
- 工数（人・日）と作業種別の入力は最下層の「詳細項目」に限定し、上位階層の小計・合計は自動ロールアップ計算することで計算ミスや構造崩れを防止します。
- 画面右側のサマリーパネルに、**総見積工数（人・日 / 人・月）** と **工程・種別別の内訳カード（人・日 / 人・月 / 構成比）** をリアルタイム描画します。

### 2. 表形式（高密度）エディタと快適な入力UX
- **省スペースな表レイアウト**: 階層ごとの背景色分けとインデント、折りたたみ表示により、縦に長い見積でも一覧性高く編集できます。
- **高速な連続入力サポート**:
  - 新規行追加時に、追加行の項目名入力欄へ自動フォーカス（デフォルト名称の自動入力なし）
  - 備考欄での `Tab` キー押下により、操作ボタン群をスキップして次の行の項目名へフォーカス移動
  - 工数セルをクリック・フォーカス時に数値を全選択し、そのまま数値キーで上書き入力可能
  - リスト最下部のスクロール余白により、入力行を画面中央付近に配置可能
- **別階層への複写**: 中分類・小分類・詳細項目を配下ごとディープコピーして別の親階層へ複製できます。
- **誤操作防止**: 未保存変更の検知（バナー表示・案件切替時の確認ダイアログ）、および案件削除・行削除時の確認ダイアログを備えています。

### 3. 案件＝見積の一元管理とデータの一貫性
- 案件基本情報（**案件名・クライアント名・版数・担当者・概要**）と4階層の内訳を単一データ階層として管理します。
- 登録・編集・保存・Excel/CSV出力のすべてで5項目の基本情報が一貫して扱われます。

### 4. 複数人共有を見据えた SQLite 設計
- 第3正規形まで正規化したテーブル構成（`PRAGMA foreign_keys = ON`、`ON DELETE CASCADE`）を採用。
- **WALモード**（`PRAGMA journal_mode = WAL`）とビジータイムアウト設定により、複数人同時アクセス時のロック競合を緩和します。
- `estimates.updated_at` による **楽観的ロック** により、複数人が同じ案件を同時編集した際の意図しない上書き（先祖返り）を防止します。

### 5. 帳票品質の Excel / CSV エクスポート
- **Excel (`.xlsx`)**: 案件基本情報ヘッダー、階層別色分け・小計行・二重下線付き総合計、および右側並列の「工程・種別別集計表（人・日 / 人・月 / 構成比）」を単一シート（`Meiryo UI`・グリッド線有効）に出力します。
- **CSV (`.csv`)**: Excel で文字化けしない BOM 付き UTF-8（`utf-8-sig`）でフラット展開出力します。

---

## 技術スタック

| 項目 | 採用技術 |
| :--- | :--- |
| **言語** | Python 3.11+（推奨: Python 3.12） |
| **環境・パッケージ管理** | [uv](https://docs.astral.sh/uv/) (`pyproject.toml` + `uv.lock`) |
| **GUIフレームワーク** | Streamlit |
| **データベース** | SQLite 3 (`sekisan.db`) |
| **帳票出力** | openpyxl / Python 標準 `csv` モジュール |
| **テスト** | pytest / `streamlit.testing.v1.AppTest` |
| **配布パッケージ化** | PyInstaller (`--onedir` フォルダ形式) |

---

## ディレクトリ構成

```text
Sekisan/
├── app.py                      # Streamlit アプリ本体（エントリポイント）
├── run_app.py                  # PyInstaller (.exe) 用起動ラッパー
├── pyproject.toml              # uv プロジェクト・依存関係定義
├── uv.lock                     # 依存関係ロックファイル
├── start_local.bat             # 自PC（ローカル）起動用バッチ
├── start_server.bat            # 社内サーバー共有起動用バッチ
├── build_exe.bat               # PyInstaller 軽量化ビルド用バッチ
├── sekisan.db                  # SQLiteデータベース（実行時に自動生成）
├── sekisan_app.log             # アプリケーション・エラーログ（実行時に自動生成）
├── utils/
│   ├── paths.py                # 通常実行 / EXE実行のパス自動解決
│   └── logger.py               # ファイル・標準出力ロガー設定
├── models/
│   ├── database.py             # SQLite接続・WAL設定・スキーマ定義・初期シード
│   └── tree_item.py            # 4階層データ構造（EstimateNode）・再帰集計
├── controllers/
│   └── estimate_controller.py  # CRUD・楽観的ロック・工種集計・Excel/CSV出力
├── views/
│   ├── state.py                # セッション状態・未保存フラグ管理
│   ├── header_bar.py           # 上部ヘッダー・案件操作・新規案件/削除ダイアログ
│   ├── tree_editor.py          # 高密度4階層ツリーエディタ・キーボードUX制御
│   ├── summary_panel.py        # 右側リアルタイム集計サマリーパネル
│   └── master_dialog.py        # マスタ・アプリ設定モーダル（種別マスタ / 換算係数）
└── tests/
    └── ...                     # pytest 単体テスト・Streamlit AppTest 結合テスト
```

---

## セットアップと起動方法

### 前提条件
- [uv](https://docs.astral.sh/uv/getting-started/installation/) がインストールされていること。

### 1. リポジトリの取得と依存関係の同期

```bash
git clone <repository-url>
cd Sekisan
uv sync
```

### 2. ローカル起動（自PCでの個人利用）

```bash
uv run streamlit run app.py
```
※ Windows 環境では `start_local.bat` のダブルクリックでも起動できます。起動後、ブラウザで `http://localhost:8501` が自動的に開きます。

### 3. サーバー起動（社内LAN等での複数人データ共有）

```bash
uv run streamlit run app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true
```
※ Windows 環境では `start_server.bat` を使用できます。  
同一ネットワーク内の利用者は、ブラウザから `http://<サーバーIP>:8501` にアクセスするだけで利用できます（利用者PCへの Python / uv インストールは不要です）。

> **運用上の注意**: SQLite データベース（`sekisan.db`）は共有フォルダ（NAS/SMB）上に置かず、サーバー本体のローカルディスク上に配置して Web 経由でアクセスする構成を推奨します。

---

## 配布用パッケージ（EXE / フォルダ形式）のビルド

Python 環境のない Windows PC へ配布する場合は、PyInstaller でフォルダ形式（`--onedir`）の実行パッケージを生成します。

```bat
build_exe.bat
```

- ビルドが完了すると `dist/SekisanApp/` フォルダが生成されます。
- 実行時依存を最小限（`streamlit`, `openpyxl`）に絞り、不要モジュールを除外することで配布サイズを削減しています。
- 配布時は `dist/SekisanApp/` フォルダを ZIP 圧縮して展開し、中の `SekisanApp.exe` を実行するだけで起動します。
- データベースファイル（`sekisan.db`）およびログファイル（`sekisan_app.log`）は `SekisanApp.exe` と同じフォルダに永続保存されます。

---

## テストの実行

DB・集計ロジック・楽観的ロック・Excel/CSV出力・UI結合テストを `pytest` で一括検証できます。

```bash
uv run pytest
```

---

## ログ出力とトラブルシューティング

実行時の操作履歴・DBトランザクション・例外スタックトレースは、アプリと同階層の `sekisan_app.log` に自動出力されます。不具合調査時は本ログファイルを確認してください。