import sqlite3
from datetime import datetime, timezone

from .db import connect
from .discover import CameraInfo, discoverCameras
from .bench import DEFAULT_CAPTURE_DURATION_SEC, SWEEP_CONFIGS, benchmarkConfig, CamResult


def _insertRun(conn: sqlite3.Connection, duration_sec: float) -> int:
    cur = conn.execute(
        "INSERT INTO runs (started_at, status, duration_sec) VALUES (?, 'running', ?)",
        (datetime.now(timezone.utc).isoformat(), duration_sec),
    )
    conn.commit()
    return cur.lastrowid  # type: ignore[return-value]


def _insertCamera(conn: sqlite3.Connection, run_id: int, cam: CameraInfo) -> int:
    cur = conn.execute(
        """INSERT INTO cameras
           (run_id, device_path, device_index, card_name, bus_info, driver, usb_path, usb_speed_mbps)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (run_id, cam.device_path, cam.device_index,
         cam.card_name, cam.bus_info, cam.driver, cam.usb_path, cam.usb_speed_mbps),
    )
    conn.commit()
    return cur.lastrowid  # type: ignore[return-value]


def _insertResult(conn: sqlite3.Connection, run_id: int, r: CamResult) -> None:
    conn.execute(
        """INSERT INTO results
           (run_id, camera_id, pixel_format, width, height, requested_fps,
            actual_fps, frames_captured, frames_dropped, throughput_mbps, error)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (run_id, r.camera_id, r.pixel_format, r.width, r.height, r.requested_fps,
         r.actual_fps, r.frames_captured, r.frames_dropped, r.throughput_mbps, r.error),
    )
    conn.commit()


def executeRun(
    progress_cb=None,
    device_paths: list[str] | None = None,
    duration_sec: float = DEFAULT_CAPTURE_DURATION_SEC,
) -> int:
    cameras = discoverCameras()
    if not cameras:
        raise RuntimeError("No cameras found")
    if device_paths is not None:
        cameras = [c for c in cameras if c.device_path in device_paths]
    if not cameras:
        raise RuntimeError("None of the requested cameras were found")

    conn = connect()
    run_id = _insertRun(conn, duration_sec)

    camera_ids: list[tuple[CameraInfo, int]] = []
    for cam in cameras:
        cam_id = _insertCamera(conn, run_id, cam)
        camera_ids.append((cam, cam_id))

    total = len(SWEEP_CONFIGS)
    for i, (fmt, w, h, fps) in enumerate(SWEEP_CONFIGS):
        if progress_cb:
            progress_cb(i, total, fmt, w, h, fps)
        results = benchmarkConfig(camera_ids, fmt, w, h, fps, duration_sec=duration_sec)
        for r in results:
            _insertResult(conn, run_id, r)

    if progress_cb:
        progress_cb(total, total, "", 0, 0, 0)

    conn.execute(
        "UPDATE runs SET finished_at=?, status='done' WHERE id=?",
        (datetime.now(timezone.utc).isoformat(), run_id),
    )
    conn.commit()
    conn.close()
    return run_id
