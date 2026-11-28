# 運用設計・複数人共有対策・配布容量削減ガイド

本書では、Sekisan App（Streamlit + uv版）の運用パターン（ローカル利用 / サーバー共有）と、**実行環境の整備を最小限にしつつ配布ファイル容量を削減するための具体的な設計方針**を定義します。

---

## 1. 運用パターン別の起動方法

同じソースコードのまま、起動コマンドを切り替えるだけで2つの運用形態に対応できます。

### パターンA：自PC（ローカル）での個人利用
- **コマンド**: `uv run streamlit run app.py`（または `start_local.bat`）
- **アクセス先**: `http://localhost:8501`（自動でブラウザが開く）
- **DB保存先**: アプリと同じフォルダの `sekisan.db`

### パターンB：社内サーバー等での複数人データ共有
- **コマンド**: `uv run streamlit run app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true`（または `start_server.bat`）
- **アクセス先**: `http://<サーバーIP>:8501`
- **メリット**: 利用者PCへのインストール作業がゼロ。アップデートもサーバー側のみで完結。
- **注意点**:
  - Windowsファイアウォール等でポート `8501`（または任意の指定ポート）の受信を許可する。
  - SQLiteは共有フォルダ（SMB/NAS）上での同時アクセスは破損リスクがあるため、**必ずサーバーのローカルディスク上に `sekisan.db` を配置し、全員がWebブラウザ経由でアクセスする構成**にする。
  - 定期バックアップとして `sekisan.db` を日次コピー（または SQLite `.backup` コマンド）することを推奨。

---

## 2. 配布ファイル容量の削減と環境整備最小化の戦略

Streamlit アプリは内部にフロントエンド静的ファイルやデータ処理基盤（PyArrow等）を含むため、何も考えずに PyInstaller でビルドすると **300MB〜500MB以上** に膨らむことがあります。
以下の設計を徹底することで、**利用者側の環境構築ゼロ（展開してexeを叩くだけ）**を維持しつつ容量を大幅に削減します。

### 戦略1：依存パッケージの最小化（`pyproject.toml` 設計）
- **アプリ本体の必須依存は `streamlit` と `openpyxl` のみ**にする。
- 開発・テスト・ビルド用ツール（`pytest`, `pyinstaller` 等）は `[dependency-groups] dev` に厳格に分離し、ビルド時に混入させない。
- 集計やCSV出力は Python 標準モジュール（`csv`, `collections`, `dataclasses`）で実装し、余計な大型ライブラリ（`scipy`, `matplotlib`, `scikit-learn` 等）を追加しない。

### 戦略2：PyInstaller は `--onedir`（フォルダ形式）＋ 不要モジュール徹底除外
- `--onefile` ではなく **`--onedir`（フォルダ形式）** を採用する理由：
  1. 起動時の展開待ち時間（10〜20秒）がなくなり、数秒で起動する。
  2. 配布時はフォルダを ZIP / 7z で圧縮すれば配布サイズをさらに 1/2〜1/3 に圧縮できる。
  3. ウイルス対策ソフトによる誤検知率が `--onefile` より低い。
- **`--exclude-module` による軽量化**：
  Streamlit 実行に不要な標準・サードパーティモジュール（`tkinter`, `unittest`, `pytest`, `matplotlib`, `scipy`, `IPython`, `jupyter`, `notebook`, `PySide6`, `PyQt5`, `PyQt6`, `PIL.ImageQt`, `sphinx`, `docutils` 等）を明示的に除外する。

### 戦略3：パス解決の分離（`utils/paths.py`）
PyInstaller でパッケージ化した場合、読み取り専用リソースと書き込み可能なDBファイルの場所が異なります。

```python
import sys
from pathlib import Path

def get_resource_path(relative_path: str) -> Path:
    # PyInstaller 実行時は _internal (sys._MEIPASS) 配下を参照
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base_dir = Path(sys._MEIPASS)
    else:
        base_dir = Path(__file__).resolve().parent.parent
    return base_dir / relative_path

def get_app_data_dir() -> Path:
    # 永続データ (sekisan.db) は必ず .exe と同じフォルダに保存
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent

def get_db_path() -> Path:
    return get_app_data_dir() / "sekisan.db"
```

### 戦略4：（参考）さらに容量を極小化したい場合の代替配布方式「uvポータブル配布」
社内ネットワークがインターネット（PyPI）に接続可能な環境であれば、PyInstaller を使わずに以下の構成で配布することも可能です。

| 配布方式 | 配布サイズ目安 | 利用者の準備 | オフライン環境 | 起動速度 |
| :--- | :--- | :--- | :--- | :--- |
| **PyInstaller `--onedir` (ZIP配布)** | 約 80〜150MB (圧縮後) | **不要**（解凍してexe実行） | **完全対応** | 速い（数秒） |
| **`uv.exe` 同梱ソース配布** | **約 15〜20MB** | 不要（`start.bat` 実行のみ、初回のみ自動DL） | 不可（初回のみネット必須） | 2回目以降高速 |
| **社内サーバー運用（推奨）** | **0MB（配布不要）** | **不要**（ブラウザでURLを開くだけ） | LAN内完結 | 即時 |

※ 本設計では、**「社内サーバー運用」および「PyInstaller `--onedir` 配布」の両方を標準サポート**します。
