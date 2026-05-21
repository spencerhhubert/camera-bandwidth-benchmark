import time
import threading
from dataclasses import dataclass, field

import cv2

from .discover import CameraInfo

DEFAULT_CAPTURE_DURATION_SEC = 10.0
WARMUP_FRAMES = 3

# Configs to sweep: (pixel_format, width, height, fps)
# Covers the most useful combinations across the cameras we have
SWEEP_CONFIGS: list[tuple[str, int, int, float]] = [
    ("MJPG", 640,  480,  10.0),
    ("MJPG", 640,  480,  30.0),
    ("MJPG", 640,  480,  60.0),
    ("MJPG", 1280, 720,  10.0),
    ("MJPG", 1280, 720,  30.0),
    ("MJPG", 1280, 720,  60.0),
    ("MJPG", 1920, 1080, 10.0),
    ("MJPG", 1920, 1080, 30.0),
    ("MJPG", 1920, 1080, 60.0),
    ("YUYV", 640,  480,  10.0),
    ("YUYV", 640,  480,  30.0),
    ("YUYV", 1280, 720,  10.0),
]


@dataclass
class CamResult:
    camera_id: int
    pixel_format: str
    width: int
    height: int
    requested_fps: float
    actual_fps: float | None
    frames_captured: int
    frames_dropped: int
    throughput_mbps: float | None
    error: str | None
    snapshot_jpeg: bytes | None = field(default=None, repr=False)
    config_label: str | None = None


def _fourcc(fmt: str) -> int:
    return cv2.VideoWriter.fourcc(*fmt[:4].ljust(4))


def _captureCam(
    cam: CameraInfo, camera_id: int,
    fmt: str, w: int, h: int, fps: float,
    duration_sec: float,
    out: list[CamResult],
) -> None:
    cap = cv2.VideoCapture(cam.device_path, cv2.CAP_V4L2)
    try:
        cap.set(cv2.CAP_PROP_FOURCC, _fourcc(fmt))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        cap.set(cv2.CAP_PROP_FPS, fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 2)

        if not cap.isOpened():
            out.append(CamResult(camera_id, fmt, w, h, fps, None, 0, 0, None, "failed to open"))
            return

        for _ in range(WARMUP_FRAMES):
            cap.read()

        # Grab snapshot as BGR before disabling RGB conversion
        snapshot_jpeg: bytes | None = None
        ok_snap, snap_frame = cap.read()
        if ok_snap and snap_frame is not None:
            ok_enc, buf = cv2.imencode('.jpg', snap_frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if ok_enc:
                snapshot_jpeg = bytes(buf)

        # Don't convert to BGR — keep raw V4L2 bytes so frame.nbytes reflects
        # actual USB wire size (compressed MJPEG or raw YUYV, not decoded BGR).
        cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)

        frames = 0
        dropped = 0
        total_bytes = 0
        t_start = time.monotonic()
        deadline = t_start + duration_sec

        while time.monotonic() < deadline:
            ok, frame = cap.read()
            if not ok:
                dropped += 1
                continue
            frames += 1
            total_bytes += frame.nbytes

        duration = time.monotonic() - t_start
        out.append(CamResult(
            camera_id=camera_id,
            pixel_format=fmt,
            width=w,
            height=h,
            requested_fps=fps,
            actual_fps=frames / duration if duration > 0 else None,
            frames_captured=frames,
            frames_dropped=dropped,
            throughput_mbps=(total_bytes * 8 / 1e6) / duration if duration > 0 and total_bytes > 0 else None,
            error=None,
            snapshot_jpeg=snapshot_jpeg,
        ))
    except Exception as e:
        out.append(CamResult(camera_id, fmt, w, h, fps, None, 0, 0, None, str(e)))
    finally:
        cap.release()


def benchmarkConfig(
    cameras: list[tuple[CameraInfo, int]],
    fmt: str, w: int, h: int, fps: float,
    duration_sec: float = DEFAULT_CAPTURE_DURATION_SEC,
) -> list[CamResult]:
    """Open all cameras simultaneously at the given config and capture in parallel."""
    results: list[CamResult] = []
    threads = [
        threading.Thread(target=_captureCam, args=(cam, cam_id, fmt, w, h, fps, duration_sec, results))
        for cam, cam_id in cameras
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def benchmarkMixedConfig(
    cameras_with_configs: list[tuple[CameraInfo, int, str, int, int, float]],
    duration_sec: float = DEFAULT_CAPTURE_DURATION_SEC,
) -> list[CamResult]:
    """Open all cameras simultaneously, each at its own (fmt, w, h, fps)."""
    results: list[CamResult] = []
    threads = [
        threading.Thread(target=_captureCam, args=(cam, cam_id, fmt, w, h, fps, duration_sec, results))
        for cam, cam_id, fmt, w, h, fps in cameras_with_configs
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results
