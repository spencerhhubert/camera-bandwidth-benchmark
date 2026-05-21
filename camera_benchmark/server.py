import threading
from flask import Flask, jsonify, render_template_string, request, send_file

from .bench import DEFAULT_CAPTURE_DURATION_SEC
from .db import connect, init_db
from .discover import discoverCameras
from .runner import executeRun

app = Flask(__name__)
_benchmark_state: dict = {"running": False, "progress": None, "error": None}

HTML = """
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Camera Bandwidth Benchmark</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Courier New', monospace; background: #0d0d0d; color: #e0e0e0; padding: 24px; }
  h1 { font-size: 1.4rem; color: #fff; margin-bottom: 8px; letter-spacing: 0.05em; }
  .subtitle { color: #666; font-size: 0.8rem; margin-bottom: 24px; }
  .controls { display: flex; gap: 12px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
  button { background: #1a1a1a; border: 1px solid #444; color: #e0e0e0; padding: 10px 22px;
           font-family: inherit; font-size: 0.85rem; cursor: pointer; border-radius: 3px; }
  button:hover:not(:disabled) { border-color: #00ff88; color: #00ff88; }
  button:disabled { opacity: 0.4; cursor: not-allowed; }
  #status { font-size: 0.8rem; color: #888; }
  #status.running { color: #ffcc00; }
  #status.error { color: #ff4444; }
  .run-selector { background: #1a1a1a; border: 1px solid #333; color: #e0e0e0;
                  padding: 8px 12px; font-family: inherit; font-size: 0.8rem; border-radius: 3px; }
  .dur-input { background: #1a1a1a; border: 1px solid #333; color: #e0e0e0;
               padding: 8px 10px; font-family: inherit; font-size: 0.8rem; border-radius: 3px;
               width: 80px; text-align: right; }
  .dur-label { font-size: 0.8rem; color: #555; }
  h2 { font-size: 0.9rem; color: #666; margin: 28px 0 10px; text-transform: uppercase;
       letter-spacing: 0.08em; border-bottom: 1px solid #1e1e1e; padding-bottom: 6px; }
  table { width: 100%; border-collapse: collapse; font-size: 0.78rem; }
  th { text-align: left; color: #555; font-weight: normal; padding: 6px 10px; border-bottom: 1px solid #1e1e1e; }
  td { padding: 5px 10px; border-bottom: 1px solid #161616; vertical-align: top; }
  tr:hover td { background: #111; }
  .good { color: #00ff88; }
  .warn { color: #ffcc00; }
  .bad { color: #ff4444; }
  .tag { display: inline-block; background: #181818; border: 1px solid #2a2a2a;
         padding: 1px 6px; border-radius: 2px; font-size: 0.72rem; color: #999; }
  .no-data { color: #333; font-size: 0.85rem; margin-top: 40px; }
  .progress-bar { height: 3px; background: #1a1a1a; border-radius: 2px; margin-bottom: 20px; width: 400px; max-width: 100%; }
  .progress-fill { height: 100%; background: #00ff88; border-radius: 2px; transition: width 0.4s; }
  .cam-chips { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 16px; }
  .cam-chip { background: #111; border: 1px solid #2a2a2a; padding: 4px 10px; border-radius: 2px;
              font-size: 0.75rem; color: #888; }
  .cam-chip b { color: #ccc; }
  .bw-bar-wrap { display: inline-flex; align-items: center; gap: 6px; }
  .bw-bar { display: inline-block; height: 7px; border-radius: 2px; min-width: 2px; vertical-align: middle; }
  .snap-thumb { width: 120px; height: auto; border-radius: 2px; border: 1px solid #2a2a2a;
                cursor: pointer; display: block; }
  .snap-thumb:hover { border-color: #00ff88; }
  .mixed-tag { background: #0d1a12; border-color: #1a3325; color: #00cc66; }
  #lightbox { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.92);
              align-items: center; justify-content: center; z-index: 1000; cursor: pointer; }
  #lightbox.open { display: flex; }
  #lightbox img { max-width: 92vw; max-height: 92vh; border-radius: 3px; box-shadow: 0 0 60px #000; }
  #lightbox-label { position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%);
                    background: #111; border: 1px solid #333; padding: 6px 16px; border-radius: 3px;
                    font-size: 0.78rem; color: #aaa; pointer-events: none; }
</style>
</head>
<body>
<h1>camera bandwidth benchmark</h1>
<p class="subtitle">orange pi 5 · all cameras simultaneously</p>

<div class="controls">
  <button id="runBtn" onclick="startRun()">▶ Run Benchmark</button>
  <select class="run-selector" id="runSelect" onchange="loadRun(this.value)"></select>
  <label style="display:flex;align-items:center;gap:6px">
    <span class="dur-label">duration</span>
    <input class="dur-input" type="number" id="durInput" value="10" min="2" max="300">
    <span class="dur-label">sec</span>
  </label>
  <span id="status"></span>
</div>
<div id="camPicker" style="margin-bottom:16px;display:none">
  <div style="display:flex;align-items:center;gap:10px;margin-bottom:8px">
    <span style="font-size:0.75rem;color:#555;text-transform:uppercase;letter-spacing:0.06em">Cameras to include</span>
    <button onclick="loadCameras()" style="padding:3px 10px;font-size:0.72rem">↺ Refresh</button>
  </div>
  <div id="camChecks" style="display:flex;gap:10px;flex-wrap:wrap"></div>
</div>
<div class="progress-bar" id="progressBar" style="display:none">
  <div class="progress-fill" id="progressFill" style="width:0%"></div>
</div>

<div id="report"><p class="no-data">No run selected. Run a benchmark or select a previous run.</p></div>

<div id="lightbox" onclick="closeLightbox()">
  <img id="lightbox-img" src="" alt="">
  <div id="lightbox-label"></div>
</div>

<script>
function openLightbox(src, label) {
  document.getElementById('lightbox-img').src = src;
  document.getElementById('lightbox-label').textContent = label;
  document.getElementById('lightbox').classList.add('open');
}
function closeLightbox() {
  document.getElementById('lightbox').classList.remove('open');
}
document.addEventListener('keydown', e => { if (e.key === 'Escape') closeLightbox(); });
</script>

<script>
let pollTimer = null;

async function loadCameras() {
  const container = document.getElementById('camChecks');
  container.innerHTML = '<span style="color:#555;font-size:0.78rem">scanning for cameras...</span>';
  document.getElementById('camPicker').style.display = 'block';
  const cams = await fetch('/api/cameras').then(r => r.json());
  if (cams.length === 0) {
    container.innerHTML = '<span style="color:#ff4444;font-size:0.78rem">no cameras found</span>';
    return;
  }
  container.innerHTML = cams.map(c => {
    const speed = c.usb_speed_mbps ? ` <span class="tag">USB ${c.usb_speed_mbps >= 5000 ? '3.0' : '2.0'} · ${c.usb_speed_mbps} Mbps</span>` : '';
    return `<label style="display:flex;align-items:center;gap:6px;background:#111;border:1px solid #2a2a2a;padding:6px 10px;border-radius:3px;cursor:pointer;font-size:0.78rem">
      <input type="checkbox" value="${c.device_path}" checked style="accent-color:#00ff88">
      <span><b style="color:#ccc">${c.card_name}</b> <span class="tag">${c.usb_path}</span>${speed} <span style="color:#444">${c.device_path}</span></span>
    </label>`;
  }).join('');
}

async function startRun() {
  const checked = [...document.querySelectorAll('#camChecks input:checked')].map(el => el.value);
  if (checked.length === 0) { setStatus('error', 'Select at least one camera.'); return; }
  const dur = parseFloat(document.getElementById('durInput').value) || 10;
  document.getElementById('runBtn').disabled = true;
  document.getElementById('progressBar').style.display = 'block';
  setStatus('running', 'Starting...');
  await fetch('/api/run', {method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({device_paths: checked, duration_sec: dur})});
  pollProgress();
}

function pollProgress() {
  clearTimeout(pollTimer);
  fetch('/api/status').then(r => r.json()).then(d => {
    if (d.running) {
      if (d.progress) {
        setStatus('running', d.progress.msg);
        document.getElementById('progressFill').style.width = d.progress.pct + '%';
      }
      pollTimer = setTimeout(pollProgress, 800);
    } else if (d.error) {
      setStatus('error', 'Error: ' + d.error);
      document.getElementById('runBtn').disabled = false;
      document.getElementById('progressBar').style.display = 'none';
    } else {
      setStatus('', 'Done.');
      document.getElementById('runBtn').disabled = false;
      document.getElementById('progressBar').style.display = 'none';
      refreshRuns().then(() => {
        const sel = document.getElementById('runSelect');
        if (sel.options.length > 0) loadRun(sel.options[0].value);
      });
    }
  });
}

function setStatus(cls, msg) {
  const el = document.getElementById('status');
  el.className = cls;
  el.textContent = msg;
}

async function refreshRuns() {
  const runs = await fetch('/api/runs').then(r => r.json());
  const sel = document.getElementById('runSelect');
  sel.innerHTML = runs.map(run => {
    const dur = run.duration_sec ? ` · ${run.duration_sec}s` : '';
    return `<option value="${run.id}">#${run.id} — ${run.started_at.replace('T',' ').slice(0,19)} UTC${dur} (${run.status})</option>`;
  }).join('');
}

async function loadRun(runId) {
  if (!runId) return;
  const data = await fetch('/api/run/' + runId).then(r => r.json());
  renderReport(data);
}

function fmtFps(v, target) {
  if (v == null) return '<span class="bad">—</span>';
  const ratio = v / target;
  const cls = ratio >= 0.9 ? 'good' : ratio >= 0.5 ? 'warn' : 'bad';
  return `<span class="${cls}">${v.toFixed(1)}</span>`;
}

function fmtMbps(v) {
  if (v == null) return '—';
  const cls = v >= 150 ? 'good' : v >= 40 ? 'warn' : 'bad';
  return `<span class="${cls}">${v.toFixed(1)}</span>`;
}

function fmtBwPct(mbps, speedMbps) {
  if (mbps == null || !speedMbps) return '—';
  const pct = mbps / speedMbps * 100;
  // USB protocol overhead means ~80% is practical max for sustained throughput
  const cls = pct >= 80 ? 'bad' : pct >= 50 ? 'warn' : 'good';
  const barColor = pct >= 80 ? '#ff4444' : pct >= 50 ? '#ffcc00' : '#00ff88';
  const barW = Math.min(60, Math.round(pct * 0.6));
  return `<span class="bw-bar-wrap"><span class="bw-bar" style="width:${barW}px;background:${barColor}"></span><span class="${cls}">${pct.toFixed(1)}%</span></span>`;
}

function snapCell(r, labelStr) {
  if (!r.has_snapshot) return '<span style="color:#333">—</span>';
  const safe = labelStr.replace(/'/g, "\\'");
  return `<img class="snap-thumb" src="/api/snapshots/${r.id}" loading="lazy"
    onclick="openLightbox('/api/snapshots/${r.id}', '${safe}')">`;
}

function renderReport(data) {
  if (!data.cameras || data.cameras.length === 0) {
    document.getElementById('report').innerHTML = '<p class="no-data">No data in this run.</p>';
    return;
  }

  const camById = Object.fromEntries(data.cameras.map(c => [c.id, c]));

  // Separate uniform configs from mixed (per-camera) configs
  const uniformGroups = new Map();
  const mixedGroups   = new Map();
  for (const r of data.results) {
    if (r.config_label) {
      if (!mixedGroups.has(r.config_label)) mixedGroups.set(r.config_label, []);
      mixedGroups.get(r.config_label).push(r);
    } else {
      const key = `${r.pixel_format} ${r.width}x${r.height} @ ${r.requested_fps}fps`;
      if (!uniformGroups.has(key)) uniformGroups.set(key, { key, fmt: r.pixel_format, w: r.width, h: r.height, fps: r.requested_fps, rows: [] });
      uniformGroups.get(key).rows.push(r);
    }
  }

  let html = '';

  // Camera chips with USB speed
  html += '<h2>Cameras</h2><div class="cam-chips">';
  for (const cam of data.cameras) {
    const speed = cam.usb_speed_mbps
      ? ` · <span class="tag">USB ${cam.usb_speed_mbps >= 5000 ? '3.0' : '2.0'} · ${cam.usb_speed_mbps} Mbps</span>`
      : '';
    html += `<div class="cam-chip"><b>${cam.card_name}</b> · ${cam.device_path} · <span class="tag">${cam.usb_path}</span>${speed}</div>`;
  }
  html += '</div>';

  if (data.duration_sec) {
    html += `<p style="font-size:0.75rem;color:#555;margin-bottom:16px">capture duration: ${data.duration_sec}s per config</p>`;
  }

  // ── Uniform configs ──────────────────────────────────────────────────────
  if (uniformGroups.size) {
    html += '<h2>Results — all cameras running simultaneously per config</h2>';
    html += '<table>';
    html += '<tr><th>Config</th><th>Camera</th><th>Snapshot</th><th>Actual fps</th><th>Throughput (Mbps)</th><th>% of port</th><th>Frames</th><th>Dropped</th><th>Error</th></tr>';
    for (const cfg of uniformGroups.values()) {
      const label = `<span class="tag">${cfg.fmt}</span> ${cfg.w}x${cfg.h} @ ${cfg.fps}fps`;
      cfg.rows.forEach((r, i) => {
        const cam = camById[r.camera_id];
        const camCell = cam ? `${cam.card_name} <span class="tag">${cam.usb_path}</span>` : r.camera_id;
        const speedMbps = cam ? cam.usb_speed_mbps : null;
        const snapLbl = `${cam ? cam.card_name : r.camera_id} — ${cfg.fmt} ${cfg.w}x${cfg.h} @ ${cfg.fps}fps`;
        html += `<tr>
          <td>${i === 0 ? label : ''}</td>
          <td>${camCell}</td>
          <td>${snapCell(r, snapLbl)}</td>
          <td>${fmtFps(r.actual_fps, cfg.fps)}</td>
          <td>${fmtMbps(r.throughput_mbps)}</td>
          <td>${fmtBwPct(r.throughput_mbps, speedMbps)}</td>
          <td>${r.frames_captured ?? '—'}</td>
          <td class="${r.frames_dropped > 0 ? 'warn' : ''}">${r.frames_dropped ?? '—'}</td>
          <td>${r.error ? '<span class="bad">' + r.error + '</span>' : ''}</td>
        </tr>`;
      });
      html += '<tr style="height:6px"><td colspan="9"></td></tr>';
    }
    html += '</table>';
  }

  // ── Mixed (per-camera) configs ───────────────────────────────────────────
  if (mixedGroups.size) {
    html += '<h2>Per-camera configs — each camera at its own best settings simultaneously</h2>';
    html += '<table>';
    html += '<tr><th>Mode</th><th>Camera</th><th>Config used</th><th>Snapshot</th><th>Actual fps</th><th>Throughput (Mbps)</th><th>% of port</th><th>Frames</th><th>Dropped</th><th>Error</th></tr>';
    for (const [label, rows] of mixedGroups.entries()) {
      rows.forEach((r, i) => {
        const cam = camById[r.camera_id];
        const camCell = cam ? `${cam.card_name} <span class="tag">${cam.usb_path}</span>` : r.camera_id;
        const speedMbps = cam ? cam.usb_speed_mbps : null;
        const configUsed = `<span class="tag">${r.pixel_format}</span> ${r.width}x${r.height} @ ${r.requested_fps}fps`;
        const snapLbl = `${cam ? cam.card_name : r.camera_id} — ${label} (${r.pixel_format} ${r.width}x${r.height} @ ${r.requested_fps}fps)`;
        html += `<tr>
          <td>${i === 0 ? `<span class="tag mixed-tag">${label}</span>` : ''}</td>
          <td>${camCell}</td>
          <td>${configUsed}</td>
          <td>${snapCell(r, snapLbl)}</td>
          <td>${fmtFps(r.actual_fps, r.requested_fps)}</td>
          <td>${fmtMbps(r.throughput_mbps)}</td>
          <td>${fmtBwPct(r.throughput_mbps, speedMbps)}</td>
          <td>${r.frames_captured ?? '—'}</td>
          <td class="${r.frames_dropped > 0 ? 'warn' : ''}">${r.frames_dropped ?? '—'}</td>
          <td>${r.error ? '<span class="bad">'+r.error+'</span>' : ''}</td>
        </tr>`;
      });
      html += '<tr style="height:6px"><td colspan="10"></td></tr>';
    }
    html += '</table>';
  }

  document.getElementById('report').innerHTML = html;
}

loadCameras();
refreshRuns().then(() => {
  const sel = document.getElementById('runSelect');
  if (sel.options.length > 0) loadRun(sel.options[0].value);
});

fetch('/api/status').then(r => r.json()).then(d => {
  if (d.running) {
    document.getElementById('runBtn').disabled = true;
    document.getElementById('progressBar').style.display = 'block';
    pollProgress();
  }
});
</script>
</body>
</html>
"""


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/api/cameras")
def api_cameras():
    cams = discoverCameras()
    return jsonify([
        {"device_path": c.device_path, "card_name": c.card_name,
         "usb_path": c.usb_path, "bus_info": c.bus_info,
         "usb_speed_mbps": c.usb_speed_mbps}
        for c in cams
    ])


@app.route("/api/runs")
def api_runs():
    conn = connect()
    rows = conn.execute(
        "SELECT id, started_at, finished_at, status FROM runs ORDER BY id DESC"
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/run/<int:run_id>")
def api_run(run_id: int):
    conn = connect()
    run = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    cameras = conn.execute("SELECT * FROM cameras WHERE run_id=?", (run_id,)).fetchall()
    results = conn.execute("SELECT * FROM results WHERE run_id=?", (run_id,)).fetchall()
    conn.close()
    results_out = []
    for r in results:
        d = dict(r)
        d["has_snapshot"] = bool(d.pop("snapshot_path", None))
        results_out.append(d)
    return jsonify({
        "duration_sec": dict(run).get("duration_sec") if run else None,
        "cameras": [dict(c) for c in cameras],
        "results": results_out,
    })


@app.route("/api/snapshots/<int:result_id>")
def api_snapshot(result_id: int):
    conn = connect()
    row = conn.execute("SELECT snapshot_path FROM results WHERE id=?", (result_id,)).fetchone()
    conn.close()
    if not row or not row["snapshot_path"]:
        return ("not found", 404)
    return send_file(row["snapshot_path"], mimetype="image/jpeg")


@app.route("/api/status")
def api_status():
    return jsonify({
        "running": _benchmark_state["running"],
        "progress": _benchmark_state["progress"],
        "error": _benchmark_state["error"],
    })


@app.route("/api/trigger", methods=["GET"])
def api_trigger_get():
    """Trigger a run via GET — e.g. curl http://host:7777/api/trigger?duration_sec=5"""
    if _benchmark_state["running"]:
        return jsonify({"error": "already running"}), 409
    duration_sec = float(request.args.get("duration_sec") or DEFAULT_CAPTURE_DURATION_SEC)
    device_paths_raw = request.args.get("device_paths")
    device_paths: list[str] | None = device_paths_raw.split(",") if device_paths_raw else None
    _start_run(device_paths=device_paths, duration_sec=duration_sec)
    return jsonify({"ok": True, "duration_sec": duration_sec})


def _start_run(device_paths: list[str] | None, duration_sec: float) -> None:
    def _progress_cb(done: int, total: int, fmt: str, w: int, h: int, fps: float) -> None:
        pct = int(done / total * 100) if total else 0
        msg = f"{fmt} {w}x{h} @ {fps}fps ({done}/{total})" if fmt else f"done ({done}/{total})"
        _benchmark_state["progress"] = {"done": done, "total": total, "pct": pct, "msg": msg}

    def _run() -> None:
        _benchmark_state["running"] = True
        _benchmark_state["progress"] = None
        _benchmark_state["error"] = None
        try:
            executeRun(progress_cb=_progress_cb, device_paths=device_paths, duration_sec=duration_sec)
        except Exception as e:
            _benchmark_state["error"] = str(e)
        finally:
            _benchmark_state["running"] = False
            _benchmark_state["progress"] = None

    threading.Thread(target=_run, daemon=True).start()


@app.route("/api/run", methods=["POST"])
def api_run_post():
    if _benchmark_state["running"]:
        return jsonify({"error": "already running"}), 409
    body = request.get_json(silent=True) or {}
    device_paths: list[str] | None = body.get("device_paths") or None
    duration_sec: float = float(body.get("duration_sec") or DEFAULT_CAPTURE_DURATION_SEC)
    _start_run(device_paths=device_paths, duration_sec=duration_sec)
    return jsonify({"ok": True})


def main() -> None:
    init_db()
    app.run(host="0.0.0.0", port=7777, debug=False)
