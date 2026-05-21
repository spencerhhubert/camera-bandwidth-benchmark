import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class FormatMode:
    pixel_format: str
    width: int
    height: int
    fps_options: list[float]


@dataclass
class CameraInfo:
    device_path: str
    device_index: int
    card_name: str
    bus_info: str
    driver: str
    usb_path: str
    usb_speed_mbps: int | None = None
    formats: list[FormatMode] = field(default_factory=list)


def _run(cmd: list[str]) -> str:
    try:
        return subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True)
    except Exception:
        return ""


def _usb_path_from_bus(bus_info: str) -> str:
    # bus_info like "usb-fc800000.usb-1.2" → "1.2"
    m = re.search(r"usb-[\w.]+\.usb-(\S+)$", bus_info)
    return m.group(1) if m else bus_info


def _usb_speed_mbps(device_path: str) -> int | None:
    """Read USB negotiated speed (Mbps) from sysfs for the given video device."""
    dev_name = Path(device_path).name
    sysfs = Path(f"/sys/class/video4linux/{dev_name}/device")
    try:
        real = sysfs.resolve()
        for p in [real, *real.parents]:
            speed_file = p / "speed"
            if speed_file.exists():
                return int(speed_file.read_text().strip())
    except Exception:
        pass
    return None


def _parse_formats(device_path: str) -> list[FormatMode]:
    out = _run(["v4l2-ctl", "--list-formats-ext", f"--device={device_path}"])
    modes: list[FormatMode] = []
    current_fmt: str | None = None
    current_w: int | None = None
    current_h: int | None = None
    fps_list: list[float] = []

    def flush():
        if current_fmt and current_w and fps_list:
            existing = next(
                (m for m in modes if m.pixel_format == current_fmt
                 and m.width == current_w and m.height == current_h),
                None,
            )
            if existing:
                for f in fps_list:
                    if f not in existing.fps_options:
                        existing.fps_options.append(f)
            else:
                modes.append(FormatMode(current_fmt, current_w, current_h, list(fps_list)))

    for line in out.splitlines():
        fmt_m = re.search(r"'(\w+)'\s+\(", line)
        if fmt_m:
            flush()
            current_fmt = fmt_m.group(1)
            current_w = current_h = None
            fps_list = []
            continue
        size_m = re.search(r"Size: Discrete (\d+)x(\d+)", line)
        if size_m:
            flush()
            current_w, current_h = int(size_m.group(1)), int(size_m.group(2))
            fps_list = []
            continue
        fps_m = re.search(r"Interval: Discrete [\d.]+s \(([\d.]+) fps\)", line)
        if fps_m:
            fps = float(fps_m.group(1))
            if fps not in fps_list:
                fps_list.append(fps)

    flush()
    return modes


def discoverCameras() -> list[CameraInfo]:
    # Find all capture-capable video devices (skip metadata nodes)
    devices = sorted(
        (p for p in Path("/dev").glob("video*") if p.name[5:].isdigit()),
        key=lambda p: int(p.name[5:]),
    )
    cameras: list[CameraInfo] = []
    seen_bus: set[str] = set()

    for dev in devices:
        out = _run(["v4l2-ctl", f"--device={dev}", "--info"])
        if not out:
            continue
        # Only keep devices that support video capture
        caps_m = re.search(r"Device Caps\s*:.*\n((?:\t\t.*\n)*)", out)
        if caps_m:
            caps_block = caps_m.group(0)
        else:
            caps_block = out
        if "Video Capture" not in caps_block:
            continue

        card_m = re.search(r"Card type\s*:\s*(.+)", out)
        bus_m = re.search(r"Bus info\s*:\s*(\S+)", out)
        driver_m = re.search(r"Driver name\s*:\s*(\S+)", out)

        card = card_m.group(1).strip() if card_m else str(dev)
        bus = bus_m.group(1).strip() if bus_m else str(dev)
        driver = driver_m.group(1).strip() if driver_m else ""

        # De-duplicate: each physical camera exposes two nodes (video0/video1);
        # keep only the first one (lower index).
        if bus in seen_bus:
            continue
        seen_bus.add(bus)

        idx = len(cameras)
        usb_path = _usb_path_from_bus(bus)
        formats = _parse_formats(str(dev))
        speed = _usb_speed_mbps(str(dev))

        cameras.append(CameraInfo(
            device_path=str(dev),
            device_index=idx,
            card_name=card,
            bus_info=bus,
            driver=driver,
            usb_path=usb_path,
            usb_speed_mbps=speed,
            formats=formats,
        ))

    return cameras
