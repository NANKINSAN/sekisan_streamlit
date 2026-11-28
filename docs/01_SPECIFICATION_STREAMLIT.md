# アプリ開発見積もり作成システム（Sekisan App v2）詳細仕様書

本書は、Python・Streamlit・uv によって構築される階層型見積作成Webアプリケーション「**Sekisan App**」のシステム全体仕様、アーキテクチャ、データベース設計、業務ロジック、複数人共有対策、および配布仕様を定義するものです。

---

## 1. システム概要

### 1.1 背景と目的
ソフトウェア開発プロジェクトにおける工数見積は、システム構成や機能要件に応じた階層構造（WBS）に基づき作成されます。本システムは、スプレッドシートの手動計算による計算ミスや構造崩れを防ぎ、以下の要件を同時に満たすことを目的とします。

1. **厳格な4階層構造**とリアルタイム自動集計
2. **完全正規化SQLiteデータベース**による安全なデータ管理
3. **柔軟な運用形態**（自PCでの個人利用 / 社内サーバーでの複数人データ共有）
4. **モダンな環境管理（uv）**と**軽量なフォルダ形式配布（PyInstaller）**
5. **提出品質のExcel帳票およびCSV出力**

### 1.2 動作環境・技術スタック

| 項目 | 採用技術 / 仕様 |
| :--- | :--- |
| **対応OS** | Windows 10 / 11（サーバー運用時は Linux / Windows Server 可） |
| **言語** | Python 3.11+（推奨: Python 3.12） |
| **環境・パッケージ管理** | uv (`pyproject.toml` + `uv.lock`) |
| **GUIフレームワーク** | Streamlit (1.40+) |
| **データベース** | SQLite 3 (`sekisan.db`、外部キー有効化 + WALモード) |
| **帳票生成ライブラリ** | openpyxl (Excel `.xlsx` 生成)、標準 `csv` モジュール |
| **テスト** | pytest + `streamlit.testing.v1.AppTest` |
| **配布パッケージ化** | PyInstaller (`--onedir` フォルダ形式 + 不要モジュール除外) |
| **文字コード** | UTF-8 / UTF-8 with BOM (`utf-8-sig`, CSVエクスポート時) |

---

## 2. システムアーキテクチャ

### 2.1 ディレクトリ・ファイル構成

```text
Sekisan/
├── app.py                      # Streamlit エントリポイント
├── run_app.py                  # PyInstaller (.exe) 用起動ラッパー
├── pyproject.toml              # uv プロジェクト・依存関係定義
├── uv.lock                     # 依存関係ロックファイル
├── .python-version             # 使用Pythonバージョン固定
├── start_local.bat             # ローカル起動用バッチ
├── start_server.bat            # サーバー共有起動用バッチ
├── build_exe.bat               # PyInstaller ビルド用バッチ
├── sekisan.db                  # SQLiteデータベース（実行時に自動生成）
├── utils/
│   ├── __init__.py
│   └── paths.py                # 通常実行 / EXE実行のパス自動解決
├── models/
│   ├── __init__.py
│   ├── database.py             # SQLite接続・WAL設定・スキーマ初期化・シード処理
│   └── tree_item.py            # 階層データ構造クラス（EstimateNode・純Python実装）
├── controllers/
│   ├── __init__.py
│   └── estimate_controller.py  # ビジネスロジック・CRUD（楽観的ロック付）・Excel/CSV出力
├── views/
│   ├── __init__.py
│   ├── state.py                # st.session_state の初期化・状態管理ヘルパー
│   ├── header_bar.py           # 上部ヘッダー（案件選択・新規・保存・DL・設定ボタン）
│   ├── tree_editor.py          # 4階層ツリーエディタUI（追加・削除・並替・別階層複写）
│   ├── summary_panel.py        # 右側リアルタイム集計サマリーパネル
│   └── master_dialog.py        # マスタ・アプリ設定モーダル（@st.dialog）
└── tests/
    ├── test_models_and_controller.py  # DB・集計・楽観的ロック・Excel/CSV出力テスト
    └── test_app_ui.py                 # Streamlit AppTest によるUI結合テスト
```

### 2.2 レイヤー責務と独立性
- **Utils層 (`utils/paths.py`)**: 通常Python実行時と PyInstaller パッケージ実行時（`sys.frozen`）で、同梱リソースパスと永続データ（`sekisan.db`）の保存先を自動切替する。
- **Model層 (`models/`)**: Streamlit に一切依存しない純粋な Python モジュール。DB接続・スキーマ定義・ツリー構造・再帰工数集計を担う。
- **Controller層 (`controllers/`)**: Streamlit に依存せず、トランザクション・楽観的ロックによる保存・マスタCRUD・`BytesIO` 対応の Excel/CSV エクスポートを担う。
- **View層 (`views/`, `app.py`)**: Streamlit コンポーネントによるUI描画と `st.session_state` の状態管理のみを担う。

---

## 3. データベース・テーブル設計

### 3.1 設計方針（完全正規化 & 同時アクセス対策）
- 非構造化JSON保存を排除し、第3正規形まで正規化したテーブル構成を維持する。
- DB接続時に毎回以下を実行する：
  - `PRAGMA foreign_keys = ON;`（参照整合性およびカスケード削除の強制）
  - `PRAGMA journal_mode = WAL;`（複数人同時読み書きのロック競合を緩和）
  - `PRAGMA busy_timeout = 10000;`（ロック発生時に最大10秒リトライ待機）
- `sqlite3.connect(..., timeout=10.0)` を指定する。

### 3.2 ER図

```mermaid
erDiagram
    project_master ||--o{ estimates : "has"
    type_master ||--o{ detail_items : "assigned to"
    estimates ||--o{ large_categories : "contains"
    large_categories ||--o{ medium_categories : "contains"
    medium_categories ||--o{ small_categories : "contains"
    small_categories ||--o{ detail_items : "contains"
    app_settings
```

### 3.3 テーブル定義

#### (1) `project_master`（件名マスタ）
| カラム名 | データ型 | 制約 | 初期値 | 説明 |
| :--- | :--- | :--- | :--- | :--- |
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT | - | プロジェクトID |
| `name` | TEXT | UNIQUE, NOT NULL | - | 件名・プロジェクト名 |
| `client_name` | TEXT | NULL許容 | `''` | クライアント企業名・発注元 |
| `description` | TEXT | NULL許容 | `''` | 案件の概要・備考 |
| `created_at` | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | 現在日時 | 作成日時 |
| `updated_at` | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | 現在日時 | 更新日時 |

#### (2) `type_master`（種別マスタ / 工程分類）
| カラム名 | データ型 | 制約 | 初期値 | 説明 |
| :--- | :--- | :--- | :--- | :--- |
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT | - | 種別ID |
| `name` | TEXT | UNIQUE, NOT NULL | - | 種別名称 |
| `order_num` | INTEGER | DEFAULT 0 | 0 | 表示順 |
| `color` | TEXT | DEFAULT '#4A90E2' | `#4A90E2` | 識別用16進数カラーコード |
| `created_at` | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | 現在日時 | 作成日時 |

- **初期シードデータ（12種別）**:
  要件定義、基本設計、詳細設計、フロントエンド実装、バックエンド実装、インフラ・環境構築、単体テスト、結合テスト、総合テスト、PM・プロジェクト管理、リリース・移行、その他・打合せ（それぞれ視認性の高い識別カラーを割り当て）

#### (3) `app_settings`（アプリ設定テーブル）
| カラム名 | データ型 | 制約 | 説明 |
| :--- | :--- | :--- | :--- |
| `key` | TEXT | PRIMARY KEY | 設定識別キー |
| `value` | TEXT | NOT NULL | 設定値（文字列） |
| `description` | TEXT | NULL許容 | 説明文 |

- 初期登録キー: `man_days_per_month` = `"20.0"`（1人月あたりの稼働人日数）

#### (4) `estimates`（見積ヘッダー情報）
| カラム名 | データ型 | 制約 | 説明 |
| :--- | :--- | :--- | :--- |
| `id` | INTEGER | PRIMARY KEY AUTOINCREMENT | 見積もりID |
| `project_id` | INTEGER | FOREIGN KEY (`project_master.id`) ON DELETE SET NULL | プロジェクトID |
| `title` | TEXT | NOT NULL | 見積タイトル |
| `version` | TEXT | DEFAULT '1.0' | 見積版数 |
| `author` | TEXT | DEFAULT '' | 作成者名 |
| `notes` | TEXT | DEFAULT '' | 全体特記事項・メモ |
| `total_man_days` | REAL | DEFAULT 0.0 | 総見積工数（人・日） |
| `created_at` | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | 作成日時 |
| `updated_at` | TIMESTAMP | DEFAULT CURRENT_TIMESTAMP | 最終更新日時（楽観的ロック用） |

#### (5) `large_categories`（大分類 / Level 1）
`id` (PK), `estimate_id` (FK `estimates.id` ON DELETE CASCADE), `name` (NOT NULL), `order_num` (DEFAULT 0), `remarks` (DEFAULT `''`)

#### (6) `medium_categories`（中分類 / Level 2）
`id` (PK), `large_category_id` (FK `large_categories.id` ON DELETE CASCADE), `name` (NOT NULL), `order_num` (DEFAULT 0), `remarks` (DEFAULT `''`)

#### (7) `small_categories`（小分類 / Level 3）
`id` (PK), `medium_category_id` (FK `medium_categories.id` ON DELETE CASCADE), `name` (NOT NULL), `order_num` (DEFAULT 0), `remarks` (DEFAULT `''`)

#### (8) `detail_items`（詳細項目 / Level 4）
`id` (PK), `small_category_id` (FK `small_categories.id` ON DELETE CASCADE), `name` (NOT NULL), `type_id` (FK `type_master.id` ON DELETE SET NULL), `type_name` (DEFAULT `''`), `man_days` (REAL DEFAULT 0.0), `remarks` (DEFAULT `''`), `order_num` (DEFAULT 0)

### 3.4 楽観的ロックによる更新競合防止
複数人が同時に同じ見積もりを開いて編集した場合の上書き（先祖返り）を防ぐため、以下の制御を実装する。
1. 見積もり読込時に `estimates.updated_at`（ミリ秒または秒精度のISO文字列、あるいは明示的更新タイムスタンプ）を `st.session_state.loaded_updated_at` に保持する。
2. 保存時は `BEGIN IMMEDIATE` でトランザクションを開始し、DB上の最新 `updated_at` と比較する。
3. 不一致（または削除済み）の場合はロールバックして `OptimisticLockError` を送出する。
4. UI上では警告メッセージを表示し、「最新データを再読み込み」または「確認のうえ強制上書き」を選択可能にする。
5. 正常保存時は新しい `updated_at` を発行してDBを更新し、戻り値としてセッション状態へ反映する。

---

## 4. 階層データモデルと工数計算ロジック

### 4.1 厳格な4階層構造
```text
[大分類 (Level 1)]
  └── [中分類 (Level 2)]
        └── [小分類 (Level 3)]
              └── [詳細項目 (Level 4)]  ★工数(人・日) & 種別の入力対象
```
- `EstimateNode` クラスに各ノードを一意に識別する `uid`（UUID文字列）を持たせ、Streamlit ウィジェットの `key` 衝突を完全に防止する。
- `EstimateNode.clone()` メソッドにより、配下すべての子ノードを含めたディープコピー（`uid` は新規採番）を行う。
- 編集制約:
  - 工数（人・日）と種別の入力は Level 4（詳細項目）のみ許可。
  - Level 1〜3 は配下ノードの合計工数（`man_days` プロパティ）を自動表示（Read-Only）。
  - 項目名と備考は全階層で編集可能。

### 4.2 工数合算（ロールアップ）および人月換算
- ロールアップ:
  - 詳細項目: 手動入力値 `manual_man_days`
  - 大・中・小分類: `sum(child.man_days for child in self.children)`
- 人月換算:
  - 換算係数 `R = man_days_per_month`（デフォルト `20.0`、0より大きい値）
  - `人月 = 人日 / R`
- 工種別集計:
  - 全詳細項目を種別ごとに合算し、人日降順でソート。各工種について「人日」「人月」「構成比（%）」を算出する。

---

## 5. 画面・UI機能仕様（Streamlit版）

### 5.1 全体レイアウト（ワイドモード: `layout="wide"`）
- **ヘッダーエリア（上部）**:
  - 案件（件名）セレクトボックス ＋ 「➕ 新規件名」ボタン（またはマスタ設定へ遷移）
  - 選択中案件に紐づく見積もり一覧セレクトボックス（複数版数・複数見積の切替対応）
  - アクションボタン群: 「📄 新規見積」「💾 保存」「📗 Excel出力」「📊 CSV出力」「⚙️ マスタ・設定」
  - 見積メタ情報入力欄（横並び）: 見積タイトル、版数、作成者、特記事項（展開式）
  - 未保存バナー: `st.session_state.is_dirty == True` のとき `st.warning("● 未保存の変更があります")` を常時表示
- **メインエリア（2カラム構成: `st.columns([7, 3])`）**:
  - **左カラム（7割）**: 4階層ツリーエディタ
  - **右カラム（3割）**: リアルタイム集計サマリーパネル

### 5.2 4階層ツリーエディタUI
- 最上部に「➕ 大分類を追加」ボタンおよび「すべて展開 / 折りたたむ」トグルを配置。
- 各階層（大分類・中分類・小分類）は視覚的な階層インデント＋背景色帯（大:`#E6EEF8`, 中:`#EBF5EB`, 小:`#FFF9E6`）または枠線コンテナで明確に区別する。
- 各ノード行の操作コントロール:
  - 項目名入力、備考入力、自動計算された小計工数表示
  - `＋ 子追加`（大→中、中→小、小→詳細）
  - `▲` / `▼`（同一親内での順序入替）
  - `📋 複写`（`st.popover` 内にコピー先の親カテゴリ一覧を表示し、別階層へディープコピーを実行）
  - `🗑️`（削除・配下含む）
- 詳細項目（Level 4）行:
  - 項目名（`st.text_input`）、種別（`st.selectbox`）、工数・人日（`st.number_input`, `min_value=0.0`, `step=0.25`, `format="%.2f"`）、備考（`st.text_input`）、`▲`/`▼`/`📋`/`🗑️`
- いずれかの値が変更された瞬間に `is_dirty = True` とし、右カラムのサマリーが即時再計算・再描画される。

### 5.3 リアルタイム集計サマリーパネル
- **総見積工数カード**:
  - 総人日（太字・大サイズ）
  - 人月換算値および現在の換算レート（例: `約 1.25 人月 / 換算: 20.0日/月`）
- **工程・種別別内訳カード一覧**:
  - 種別マスタのカラーコードを左ボーダー（`border-left: 5px solid {color}`）に適用したHTMLカードを描画。
  - 表示項目: 種別名、`〇.〇〇 人・日 / 約 〇.〇〇 人月`、`構成比: 〇〇.〇%`

### 5.4 マスタ・アプリ設定モーダル（`@st.dialog("マスタ・アプリ設定", width="large")`）
3つのタブ（`st.tabs`）で構成する：
1. **📁 件名マスタ**: 一覧表示、新規登録、編集、削除（紐づく見積がある場合は注意表示）。
2. **🏷️ 種別マスタ**: 種別名・表示順・カラーピッカー（`st.color_picker`）による登録・編集・削除。
3. **⚙️ アプリ設定（換算係数）**:
   - `1人月あたりの稼働人日数`（`st.number_input`, 0.50〜100.00, step=0.50）
   - リアルタイム換算プレビュー（10.0人日・20.0人日・40.0人日の換算結果を即時表示）
   - 「標準値 (20.00人日) にリセット」ボタン
   - 「💾 設定を保存」ボタン（保存と同時にメイン画面へ即時反映）

### 5.5 未保存変更の検知・警告制御
- 案件切替、見積切替、新規見積作成の操作時に `is_dirty == True` の場合、`@st.dialog` で確認ダイアログを表示する。
- 選択肢:
  - 「💾 保存して続行」
  - 「🗑️ 破棄して続行」
  - 「キャンセル」

---

## 6. 外部入出力仕様（エクスポート）

Streamlit の `st.download_button` と連携するため、コントローラはファイルパスだけでなく `io.BytesIO` への直接書き出しをサポートする。

### 6.1 Excelエクスポート（`.xlsx`）
- シート名: `見積内訳書`
- フォント: `Meiryo UI` 統一、グリッド線有効（`ws.views.sheetView[0].showGridLines = True`）
- **ヘッダーブロック（行 1〜5）**:
  - 見積タイトル（サイズ15、太字、`#1F497D`）
  - 件名、版数、作成者、出力日時（`YYYY/MM/DD HH:MM`）
  - 総見積工数: `〇.〇〇 人・日  (約 〇.〇〇 人月)`
- **見積内訳明細テーブル（A列〜G列、ヘッダー行 7）**:
  - 列: 大分類、中分類、小分類、詳細項目、種別 (工程)、工数 (人・日)、備考
  - 背景色: 大分類 `#E6EEF8`（太字）、中分類 `#EBF5EB`（太字）、小分類 `#FFF9E6`（太字）、詳細項目 白、総合計 `#FCE4D6`（太字・二重下線）
- **工程・種別別集計表（I列〜L列、明細右側に並列配置）**:
  - 列: `工程 / 種別`、`工数 (人・日)`、`工数 (人・月)`、`構成比 (%)`
  - 人日降順ソート、合計行は `#FCE4D6`・太字・二重下線・`100.0%`

### 6.2 CSVエクスポート（`.csv`）
- エンコーディング: `utf-8-sig`（Excel文字化け防止のBOM付きUTF-8）
- 構成:
  - 1行目: `件名,<プロジェクト名>`
  - 2行目: 空行
  - 3行目: `大分類,中分類,小分類,詳細項目,種別,工数(人・日),備考`
  - 4行目以降: 全詳細項目のフラット展開データ
  - 末尾行: `合計工数,,,,,<総工数>,人・日`
