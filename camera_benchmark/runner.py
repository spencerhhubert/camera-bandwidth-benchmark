import sqlite3
from datetime import datetime, timezone

from .db import connect, SNAPSHOTS_DIR
from .discover import CameraInfo, FormatMode, discoverCameras
from .bench import DEFAULT_CAPTURE_DURATION_SEC, SWEEP_CONFIGS, benchmarkConfig, benchmarkMixedConfig, CamResult


# ── per-camera config helpers ─────────────────────────────────────────────────

def _mjpg_modes(cam: CameraInfo) -> list[FormatMode]:
    return [m for m in cam.formats if m.pixel_format == "MJPG"]


def _max_res_mode(cam: CameraInfo, max_pixels: int | None = None) -> FormatMode | None:
    modes = _mjpg_modes(cam)
    if max_pixels is not None:
        modes = [m for m in modes if m.width * m.height <= max_pixels]
    if not modes:
        return None
    return max(modes, key=lambda m: m.width * m.height)


def _per_cam_configs(
    cameras: list[tuple[CameraInfo, int]],
    label: str,
    fps_fn,
    max_pixels: int | None = None,
) -> list[tuple[CameraInfo, int, str, int, int, float]]:
    out = []
    for cam, cam_id in cameras:
        mode = _max_res_mode(cam, max_pixels=max_pixels)
        if mode is None:
            continue
        fps = fps_fn(mode)
        out.append((cam, cam_id, "MJPG", mode.width, mode.height, fps))
    return out


# Each camera runs at its own best config simultaneously.
# (label, fps_fn, max_pixels)
MIXED_MODES: list[tuple[str, object, int | None]] = [
    ("max res @ 10fps",        lambda m: 10.0,                None),
    ("max res @ max fps",      lambda m: max(m.fps_options),  None),
    ("max res ≤1440p @ 30fps", lambda m: 30.0,                2560 * 1440),
    ("max res ≤1440p @ 10fps", lambda m: 10.0,                2560 * 1440),
]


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


def _insertResult(conn: sqlite3.Connection, run_id: int, r: CamResult) -> int:
    cur = conn.execute(
        """INSERT INTO results
           (run_id, camera_id, pixel_format, width, height, requested_fps,
            actual_fps, frames_captured, frames_dropped, throughput_mbps, error, config_label)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (run_id, r.camera_id, r.pixel_format, r.width, r.height, r.requested_fps,
         r.actual_fps, r.frames_captured, r.frames_dropped, r.throughput_mbps,
         r.error, r.config_label),
    )
    conn.commit()
    return cur.lastrowid  # type: ignore[return-value]


def _saveSnapshot(conn: sqlite3.Connection, result_id: int, jpeg_bytes: bytes) -> None:
    path = SNAPSHOTS_DIR / f"result_{result_id}.jpg"
    path.write_bytes(jpeg_bytes)
    conn.execute("UPDATE results SET snapshot_path=? WHERE id=?", (str(path), result_id))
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

    total = len(SWEEP_CONFIGS) + len(MIXED_MODES)
    step = 0

    for fmt, w, h, fps in SWEEP_CONFIGS:
        if progress_cb:
            progress_cb(step, total, fmt, w, h, fps)
        results = benchmarkConfig(camera_ids, fmt, w, h, fps, duration_sec=duration_sec)
        for r in results:
            result_id = _insertResult(conn, run_id, r)
            if r.snapshot_jpeg:
                _saveSnapshot(conn, result_id, r.snapshot_jpeg)
        step += 1

    for label, fps_fn, max_pixels in MIXED_MODES:
        if progress_cb:
            progress_cb(step, total, label, 0, 0, 0)
        per_cam = _per_cam_configs(camera_ids, label, fps_fn, max_pixels)
        if per_cam:
            results = benchmarkMixedConfig(per_cam, duration_sec=duration_sec)
            for r in results:
                r.config_label = label
                result_id = _insertResult(conn, run_id, r)
                if r.snapshot_jpeg:
                    _saveSnapshot(conn, result_id, r.snapshot_jpeg)
        step += 1

    if progress_cb:
        progress_cb(total, total, "", 0, 0, 0)

    conn.execute(
        "UPDATE runs SET finished_at=?, status='done' WHERE id=?",
        (datetime.now(timezone.utc).isoformat(), run_id),
    )
    conn.commit()
    conn.close()
    return run_id
