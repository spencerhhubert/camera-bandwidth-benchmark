import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent.parent / "benchmark.db"
SNAPSHOTS_DIR = Path(__file__).parent.parent / "snapshots"


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    SNAPSHOTS_DIR.mkdir(exist_ok=True)
    with connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS runs (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at   TEXT NOT NULL,
                finished_at  TEXT,
                status       TEXT NOT NULL DEFAULT 'running',
                duration_sec REAL,
                notes        TEXT
            );

            CREATE TABLE IF NOT EXISTS cameras (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id         INTEGER NOT NULL REFERENCES runs(id),
                device_path    TEXT NOT NULL,
                device_index   INTEGER NOT NULL,
                card_name      TEXT,
                bus_info       TEXT,
                driver         TEXT,
                usb_path       TEXT,
                usb_speed_mbps INTEGER
            );

            -- One row per (config × camera). All cameras in a config were running simultaneously.
            CREATE TABLE IF NOT EXISTS results (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id          INTEGER NOT NULL REFERENCES runs(id),
                camera_id       INTEGER NOT NULL REFERENCES cameras(id),
                pixel_format    TEXT NOT NULL,
                width           INTEGER NOT NULL,
                height          INTEGER NOT NULL,
                requested_fps   REAL NOT NULL,
                actual_fps      REAL,
                frames_captured INTEGER,
                frames_dropped  INTEGER,
                throughput_mbps REAL,
                error           TEXT,
                snapshot_path   TEXT,
                config_label    TEXT
            );
        """)
        # Migrate existing databases that lack the new columns.
        for ddl in [
            "ALTER TABLE runs ADD COLUMN duration_sec REAL",
            "ALTER TABLE cameras ADD COLUMN usb_speed_mbps INTEGER",
            "ALTER TABLE results ADD COLUMN snapshot_path TEXT",
            "ALTER TABLE results ADD COLUMN config_label TEXT",
        ]:
            try:
                conn.execute(ddl)
            except Exception:
                pass  # column already exists
