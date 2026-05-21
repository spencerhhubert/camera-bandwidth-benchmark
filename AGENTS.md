# camera-bandwidth-benchmark

This tool benchmarks USB camera performance on an Orange Pi 5 to figure out the maximum throughput we can actually get out of the cameras we have plugged in.

## why this exists

We run a Lego sorting machine that uses USB cameras for piece classification. We've had recurring issues with camera bandwidth — frames dropping, pipelines stalling, throughput not matching what the camera specs advertise. This benchmark exists to answer: given the cameras currently plugged into the Orange Pi, what are the real-world limits? What resolution, format, and fps can we actually sustain, and what happens when multiple cameras run simultaneously?

The goal is to find the best configuration — format (MJPG vs YUYV), resolution, fps — to get the most out of the hardware without saturating the USB bus.

## the machine

**Orange Pi 5** running Ubuntu. SSH access:

```
ssh root@100.112.251.96
```

Or via Tailscale hostname: `sorter-dark-brown-axle-0ffbef`

The project lives at `/home/orangepi/camera-bandwidth-benchmark/`.

## running the server

```bash
ssh root@100.112.251.96
cd /home/orangepi/camera-bandwidth-benchmark
uv run python main.py
```

It's also set up as a systemd service (`camera-benchmark.service`) that starts automatically. The web UI is at port 7777.

## what it does

- Discovers all USB cameras via v4l2, including their full format/resolution/fps capability lists
- Benchmarks every mode (format × resolution × fps) for each camera: measures actual fps, throughput in Mbps, bytes per frame, dropped frames
- Stores every run in a SQLite database (`benchmark.db`) so results persist across sessions
- Serves a web UI at `:7777` where you can trigger a run and browse historical results
