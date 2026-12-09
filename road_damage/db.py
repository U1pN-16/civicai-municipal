import json
import sqlite3
from contextlib import closing

from . import config


def _conn():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with closing(_conn()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            username TEXT NOT NULL,
            media_type TEXT NOT NULL,
            file_name TEXT NOT NULL,
            result_name TEXT,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'processing',
            severity TEXT,
            det_count INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            reviewed_by TEXT,
            reviewed_at TEXT
        );
        CREATE TABLE IF NOT EXISTS detections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            report_id INTEGER NOT NULL,
            label TEXT NOT NULL,
            confidence REAL NOT NULL,
            severity TEXT NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS track_points (
            report_id INTEGER NOT NULL,
            seq INTEGER NOT NULL,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            PRIMARY KEY (report_id, seq)
        );
        CREATE TABLE IF NOT EXISTS good_roads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lat REAL NOT NULL,
            lon REAL NOT NULL,
            coords_json TEXT NOT NULL,
            created_by TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_reports_status ON reports(status);
        CREATE INDEX IF NOT EXISTS idx_det_report ON detections(report_id);
        """)
        # server restart ကြောင့် ကြားဖြတ်ခံရတဲ့ video job တွေကို failed အဖြစ် မှတ်
        c.execute("UPDATE reports SET status='failed', "
                  "error='Interrupted by server restart' WHERE status='processing'")
        c.commit()


def q(sql, args=()):
    with closing(_conn()) as c:
        return [dict(r) for r in c.execute(sql, args).fetchall()]


def one(sql, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None


def run(sql, args=()):
    with closing(_conn()) as c:
        cur = c.execute(sql, args)
        c.commit()
        return cur.lastrowid


def run_many(sql, rows):
    if not rows:
        return
    with closing(_conn()) as c:
        c.executemany(sql, rows)
        c.commit()


# ── reports ──────────────────────────────────────────────
def create_report(user_id, username, media_type, file_name, lat, lon, status="processing"):
    return run("INSERT INTO reports (user_id, username, media_type, file_name, lat, lon, status) "
               "VALUES (?, ?, ?, ?, ?, ?, ?)",
               (user_id, username, media_type, file_name, lat, lon, status))


def finish_report(report_id, status, severity=None, det_count=0, result_name=None, error=None):
    run("UPDATE reports SET status=?, severity=?, det_count=?, result_name=?, error=? WHERE id=?",
        (status, severity, det_count, result_name, error, report_id))


def review_report(report_id, status, reviewer):
    run("UPDATE reports SET status=?, reviewed_by=?, reviewed_at=CURRENT_TIMESTAMP "
        "WHERE id=? AND status IN ('new', 'verified', 'rejected')",
        (status, reviewer, report_id))


def get_report(report_id):
    return one("SELECT * FROM reports WHERE id=?", (report_id,))


def list_reports(status=None, limit=200):
    if status:
        return q("SELECT * FROM reports WHERE status=? ORDER BY id DESC LIMIT ?", (status, limit))
    return q("SELECT * FROM reports ORDER BY id DESC LIMIT ?", (limit,))


def user_reports(user_id, limit=50):
    return q("SELECT id, media_type, status, created_at FROM reports "
             "WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit))


def status_counts():
    out = {"processing": 0, "new": 0, "verified": 0, "rejected": 0, "failed": 0}
    for r in q("SELECT status, COUNT(*) AS n FROM reports GROUP BY status"):
        out[r["status"]] = r["n"]
    out["all"] = sum(out.values())
    return out


# ── detections / tracks ──────────────────────────────────
def add_detections(report_id, rows):
    run_many("INSERT INTO detections (report_id, label, confidence, severity, lat, lon) "
             "VALUES (?, ?, ?, ?, ?, ?)", [(report_id, *r) for r in rows])


def add_track(report_id, points):
    run_many("INSERT INTO track_points (report_id, seq, lat, lon) VALUES (?, ?, ?, ?)",
             [(report_id, i, la, lo) for i, (la, lo) in enumerate(points)])


def report_detections(report_id):
    return q("SELECT label, confidence, severity, lat, lon FROM detections "
             "WHERE report_id=? ORDER BY confidence DESC", (report_id,))


def report_track(report_id):
    return q("SELECT lat, lon FROM track_points WHERE report_id=? ORDER BY seq", (report_id,))


def verified_data():
    reps = q("SELECT id, media_type, lat, lon, severity FROM reports WHERE status='verified'")
    tracks = q("SELECT t.report_id, t.lat, t.lon FROM track_points t "
               "JOIN reports r ON r.id = t.report_id WHERE r.status='verified' "
               "ORDER BY t.report_id, t.seq")
    dets = q("SELECT d.report_id, d.label, d.confidence, d.lat, d.lon FROM detections d "
             "JOIN reports r ON r.id = d.report_id WHERE r.status='verified'")
    return reps, tracks, dets


# ── good roads (admin marked) ────────────────────────────
def list_good_roads():
    return q("SELECT id, lat, lon, coords_json, created_by, created_at "
             "FROM good_roads ORDER BY id")


def add_good_road(lat, lon, coords, created_by=None):
    """coords: [[lon, lat], ...] (GeoJSON order, as returned by osm_snap.snap_to_road)"""
    return run("INSERT INTO good_roads (lat, lon, coords_json, created_by) VALUES (?, ?, ?, ?)",
               (lat, lon, json.dumps(coords), created_by))


def delete_good_road(good_id):
    return run("DELETE FROM good_roads WHERE id=?", (good_id,))


def get_good_road(good_id):
    return one("SELECT id, lat, lon, coords_json, created_by, created_at "
               "FROM good_roads WHERE id=?", (good_id,))
