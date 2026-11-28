"""SQLite database management with WAL mode, foreign keys, unified schema, migration, and seeding."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from utils.logger import get_logger
from utils.paths import get_db_path

logger = get_logger(__name__)

DEFAULT_MAN_DAYS_PER_MONTH = "20.0"

DEFAULT_TYPES: list[tuple[str, int, str]] = [
    ("要件定義", 1, "#3B82F6"),
    ("基本設計", 2, "#6366F1"),
    ("詳細設計", 3, "#8B5CF6"),
    ("フロントエンド実装", 4, "#EC4899"),
    ("バックエンド実装", 5, "#10B981"),
    ("インフラ・環境構築", 6, "#F59E0B"),
    ("単体テスト", 7, "#06B6D4"),
    ("結合テスト", 8, "#0EA5E9"),
    ("総合テスト", 9, "#14B8A6"),
    ("PM・プロジェクト管理", 10, "#EF4444"),
    ("リリース・移行", 11, "#F97316"),
    ("その他・打合せ", 12, "#6B7280"),
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS type_master (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    order_num INTEGER DEFAULT 0,
    color TEXT DEFAULT '#4A90E2',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS estimates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    client_name TEXT DEFAULT '',
    version TEXT DEFAULT '1.0',
    author TEXT DEFAULT '',
    description TEXT DEFAULT '',
    total_man_days REAL DEFAULT 0.0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS large_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    estimate_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    order_num INTEGER DEFAULT 0,
    remarks TEXT DEFAULT '',
    FOREIGN KEY (estimate_id) REFERENCES estimates(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS medium_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    large_category_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    order_num INTEGER DEFAULT 0,
    remarks TEXT DEFAULT '',
    FOREIGN KEY (large_category_id) REFERENCES large_categories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS small_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    medium_category_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    order_num INTEGER DEFAULT 0,
    remarks TEXT DEFAULT '',
    FOREIGN KEY (medium_category_id) REFERENCES medium_categories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS detail_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    small_category_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    type_id INTEGER,
    type_name TEXT DEFAULT '',
    man_days REAL DEFAULT 0.0,
    remarks TEXT DEFAULT '',
    order_num INTEGER DEFAULT 0,
    FOREIGN KEY (small_category_id) REFERENCES small_categories(id) ON DELETE CASCADE,
    FOREIGN KEY (type_id) REFERENCES type_master(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_large_categories_estimate_id ON large_categories(estimate_id);
CREATE INDEX IF NOT EXISTS idx_medium_categories_large_id ON medium_categories(large_category_id);
CREATE INDEX IF NOT EXISTS idx_small_categories_medium_id ON small_categories(medium_category_id);
CREATE INDEX IF NOT EXISTS idx_detail_items_small_id ON detail_items(small_category_id);
"""


class DatabaseManager:
    """Manages SQLite connections, PRAGMA settings, schema initialization, migration, and seeding."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def get_connection(self) -> sqlite3.Connection:
        """Open a configured SQLite connection with foreign keys, WAL mode, and busy timeout."""
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Context manager yielding a configured SQLite connection, rolling back on error and always closing."""
        conn = self.get_connection()
        try:
            yield conn
        except Exception:
            if conn.in_transaction:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    logger.exception("Failed to rollback SQLite transaction")
            raise
        finally:
            conn.close()

    def _migrate_legacy_schema_if_needed(self, conn: sqlite3.Connection) -> None:
        """Migrate legacy (project_master + estimates) schema into unified estimates table."""
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        has_project_master = "project_master" in tables
        has_estimates = "estimates" in tables

        if not has_project_master and not has_estimates:
            return

        est_cols: set[str] = set()
        if has_estimates:
            est_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(estimates)").fetchall()
            }

        needs_estimates_migration = has_estimates and (
            "name" not in est_cols or "project_id" in est_cols
        )
        if not needs_estimates_migration and not has_project_master:
            return

        logger.info(
            "Detected legacy schema (project_master=%s, estimates_cols=%s). Running migration...",
            has_project_master,
            sorted(est_cols),
        )

        conn.execute("PRAGMA foreign_keys = OFF;")
        try:
            if needs_estimates_migration:
                conn.execute(
                    """
                    CREATE TABLE estimates_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT UNIQUE NOT NULL,
                        client_name TEXT DEFAULT '',
                        version TEXT DEFAULT '1.0',
                        author TEXT DEFAULT '',
                        description TEXT DEFAULT '',
                        total_man_days REAL DEFAULT 0.0,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    """
                )

                used_names: set[str] = set()
                migrated_project_ids: set[int] = set()

                def _unique_name(base: str, suffix: str) -> str:
                    candidate = (base or "").strip() or f"移行案件_{suffix}"
                    if candidate not in used_names:
                        used_names.add(candidate)
                        return candidate
                    candidate2 = f"{candidate} ({suffix})"
                    idx = 2
                    while candidate2 in used_names:
                        candidate2 = f"{candidate} ({suffix}_{idx})"
                        idx += 1
                    used_names.add(candidate2)
                    return candidate2

                if has_project_master:
                    rows = conn.execute(
                        """
                        SELECT
                            e.id, e.project_id, e.title, e.version, e.author,
                            e.notes, e.total_man_days, e.created_at, e.updated_at,
                            p.name AS proj_name, p.client_name AS proj_client,
                            p.description AS proj_desc
                        FROM estimates e
                        LEFT JOIN project_master p ON p.id = e.project_id
                        ORDER BY e.id ASC
                        """
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT
                            id, NULL AS project_id, title, version, author,
                            notes, total_man_days, created_at, updated_at,
                            NULL AS proj_name, '' AS proj_client, '' AS proj_desc
                        FROM estimates
                        ORDER BY id ASC
                        """
                    ).fetchall()

                for row in rows:
                    if row["project_id"] is not None:
                        migrated_project_ids.add(int(row["project_id"]))
                    base_name = row["proj_name"] or row["title"] or f"移行案件_{row['id']}"
                    final_name = _unique_name(base_name, f"#{row['id']}")
                    desc = row["proj_desc"] or row["notes"] or ""
                    conn.execute(
                        """
                        INSERT INTO estimates_new (
                            id, name, client_name, version, author, description,
                            total_man_days, created_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            row["id"],
                            final_name,
                            row["proj_client"] or "",
                            row["version"] or "1.0",
                            row["author"] or "",
                            desc,
                            float(row["total_man_days"] or 0.0),
                            row["created_at"],
                            row["updated_at"],
                        ),
                    )

                # Also preserve any project_master entries that had no estimate yet
                if has_project_master:
                    pm_rows = conn.execute(
                        "SELECT id, name, client_name, description, created_at, updated_at FROM project_master ORDER BY id ASC"
                    ).fetchall()
                    for pm in pm_rows:
                        if int(pm["id"]) in migrated_project_ids:
                            continue
                        final_name = _unique_name(pm["name"], f"p{pm['id']}")
                        conn.execute(
                            """
                            INSERT INTO estimates_new (
                                name, client_name, version, author, description,
                                total_man_days, created_at, updated_at
                            )
                            VALUES (?, ?, '1.0', '', ?, 0.0, ?, ?)
                            """,
                            (
                                final_name,
                                pm["client_name"] or "",
                                pm["description"] or "",
                                pm["created_at"],
                                pm["updated_at"],
                            ),
                        )

                conn.execute("DROP TABLE estimates;")
                conn.execute("ALTER TABLE estimates_new RENAME TO estimates;")

            if has_project_master:
                conn.execute("DROP TABLE IF EXISTS project_master;")

            conn.commit()
            logger.info("Legacy schema migration completed successfully.")
        finally:
            conn.execute("PRAGMA foreign_keys = ON;")

    def initialize(self) -> None:
        """Migrate legacy schema if present, create tables if needed, and seed default data."""
        logger.info("Initializing database at %s", self.db_path)
        with self.connection() as conn:
            self._migrate_legacy_schema_if_needed(conn)
            conn.executescript(SCHEMA_SQL)
            # Re-apply foreign_keys after executescript (executescript commits implicitly)
            conn.execute("PRAGMA foreign_keys = ON;")

            # Seed default 12 types only when type_master is empty
            row = conn.execute("SELECT COUNT(*) AS cnt FROM type_master").fetchone()
            if row["cnt"] == 0:
                conn.executemany(
                    "INSERT INTO type_master (name, order_num, color) VALUES (?, ?, ?)",
                    DEFAULT_TYPES,
                )

            # Seed default app settings if not present
            conn.execute(
                """
                INSERT OR IGNORE INTO app_settings (key, value, description)
                VALUES (?, ?, ?)
                """,
                ("man_days_per_month", DEFAULT_MAN_DAYS_PER_MONTH, "1人月あたりの稼働人日数"),
            )
            conn.commit()
