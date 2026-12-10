#!/usr/bin/env python3
"""
Laptop Research Server for TomatoBot (Smartphone Hotspot + ESP32-CAM).

Fulfills all 9 system requirements:
1-2. Receives/fetches leaf images from ESP32-CAM over Smartphone Hotspot (or manual upload)
3.   Separates leaf from background
4.   Identifies visibly symptomatic regions
5-6. Counts total_leaf_pixels and affected_pixels
7.   Computes disease_severity = (affected_pixels / total_leaf_pixels) * 100
8.   Displays Original and Processed images side-by-side with results
9.   Saves images and CSV results in research_results/ for research analysis
"""

import csv
import datetime
import http.server
import io
import json
import os
import socket
import socketserver
import sys
import urllib.parse
import urllib.request
from pathlib import Path
import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "research_results"
IMAGES_DIR = RESULTS_DIR / "images"
CSV_PATH = RESULTS_DIR / "results.csv"

# Set to True to show a Maintenance page to visitors
MAINTENANCE_MODE = False

# OpenCV HSV Thresholds (OpenCV H: 0..179, S: 0..255, V: 0..255)
MIN_LEAF_COVERAGE_RATIO = 0.03
DISEASE_THRESHOLD_PERCENT = 5.0
HSV_MIN_S = 40
HSV_MIN_V = 35
HEALTHY_H_MIN = 26   # ~52 deg
HEALTHY_H_MAX = 85   # ~170 deg
DISEASE_H_MIN = 4    # ~8 deg
DISEASE_H_MAX = 25   # ~50 deg

LATEST_RESULT = {
    "timestamp": "-",
    "total_leaf_pixels": 0,
    "affected_pixels": 0,
    "disease_severity": 0.0,
    "status": "Ready",
    "original_url": "",
    "processed_url": "",
}
PENDING_IMAGE_BYTES = None
PENDING_SOURCE = "manual_upload"


def ensure_storage():
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)
    if not CSV_PATH.exists():
        with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "timestamp",
                "source",
                "total_leaf_pixels",
                "affected_pixels",
                "disease_severity_percent",
                "status",
                "original_image",
                "processed_image",
            ])


def process_and_save_leaf(img_bytes, source="esp32cam"):
    global LATEST_RESULT
    ensure_storage()

    arr = np.frombuffer(img_bytes, dtype=np.uint8)
    orig_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if orig_bgr is None:
        raise ValueError("Invalid image data")

    # Standardize to 640x480 (VGA) for OpenCV analysis
    work_bgr = cv2.resize(orig_bgr, (640, 480), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(work_bgr, cv2.COLOR_BGR2HSV)

    # Step 3: Identify healthy leaf and visibly affected areas using OpenCV HSV rules
    healthy_mask = cv2.inRange(
        hsv,
        np.array([HEALTHY_H_MIN, HSV_MIN_S, HSV_MIN_V], dtype=np.uint8),
        np.array([HEALTHY_H_MAX, 255, 255], dtype=np.uint8),
    )
    disease_mask = cv2.inRange(
        hsv,
        np.array([DISEASE_H_MIN, HSV_MIN_S, HSV_MIN_V], dtype=np.uint8),
        np.array([DISEASE_H_MAX, 255, 255], dtype=np.uint8),
    )

    # Remove white/washed-out glare from leaf masks
    glare_mask = cv2.inRange(
        hsv,
        np.array([0, 0, 245], dtype=np.uint8),
        np.array([179, 60, 255], dtype=np.uint8),
    )
    not_glare = cv2.bitwise_not(glare_mask)
    healthy_mask = cv2.bitwise_and(healthy_mask, not_glare)
    disease_mask = cv2.bitwise_and(disease_mask, not_glare)

    # Morphological cleanup (remove tiny speck noise)
    kernel = np.ones((3, 3), np.uint8)
    healthy_mask = cv2.morphologyEx(healthy_mask, cv2.MORPH_OPEN, kernel)
    disease_mask = cv2.morphologyEx(disease_mask, cv2.MORPH_OPEN, kernel)

    leaf_mask = cv2.bitwise_or(healthy_mask, disease_mask)

    # Step 4 & 5: Count total leaf pixels and affected pixels
    total_pixels = work_bgr.shape[0] * work_bgr.shape[1]
    total_leaf_pixels = int(cv2.countNonZero(leaf_mask))
    affected_pixels = int(cv2.countNonZero(disease_mask))
    min_required = int(total_pixels * MIN_LEAF_COVERAGE_RATIO)

    # Step 6: Calculate affected-area percentage
    if total_leaf_pixels < min_required or total_leaf_pixels == 0:
        disease_severity = 0.0
        status = "No Leaf Detected"
    else:
        disease_severity = (affected_pixels / total_leaf_pixels) * 100.0
        status = (
            "Disease Symptoms Detected"
            if disease_severity >= DISEASE_THRESHOLD_PERCENT
            else "Healthy"
        )

    # Build Processed Image (Dark background, healthy leaf preserved, affected highlighted in red)
    proc_bgr = np.full_like(work_bgr, (25, 20, 20))
    proc_bgr[healthy_mask > 0] = work_bgr[healthy_mask > 0]
    proc_bgr[disease_mask > 0] = (68, 68, 239)  # Bright red in BGR
    contours, _ = cv2.findContours(disease_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(proc_bgr, contours, -1, (0, 255, 255), 1)

    # Step 7: Save original, processed image, and CSV row
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    orig_name = f"{ts}_original.jpg"
    proc_name = f"{ts}_processed.jpg"

    cv2.imwrite(str(IMAGES_DIR / orig_name), work_bgr, [cv2.IMWRITE_JPEG_QUALITY, 90])
    cv2.imwrite(str(IMAGES_DIR / proc_name), proc_bgr, [cv2.IMWRITE_JPEG_QUALITY, 90])

    severity_rounded = round(disease_severity, 2)
    with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            ts,
            source,
            total_leaf_pixels,
            affected_pixels,
            severity_rounded,
            status,
            orig_name,
            proc_name,
        ])

    LATEST_RESULT = {
        "timestamp": ts,
        "total_leaf_pixels": total_leaf_pixels,
        "affected_pixels": affected_pixels,
        "disease_severity": severity_rounded,
        "status": status,
        "original_url": f"/images/{orig_name}",
        "processed_url": f"/images/{proc_name}",
    }
    print(
        f"[OPENCV SAVED {ts}] {status} | Total Leaf: {total_leaf_pixels} | "
        f"Affected: {affected_pixels} | Severity: {severity_rounded}%"
    )
    return LATEST_RESULT


def read_recent_history(limit=15):
    ensure_storage()
    rows = []
    with open(CSV_PATH, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
    return list(reversed(rows[-limit:]))


HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>TomatoBot Research Analyzer (Laptop)</title>
  <style>
    * { box-sizing: border-box; font-family: system-ui, -apple-system, sans-serif; }
    body { margin: 0; padding: 16px; background: #0f172a; color: #f8fafc; }
    .container { max-width: 960px; margin: 0 auto; }
    h1 { color: #34d399; margin: 0 0 12px; font-size: 1.4rem; }
    .card { background: #1e293b; border-radius: 12px; padding: 14px; margin-bottom: 14px; }
    .row { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 12px; }
    input[type="text"] { padding: 10px; border-radius: 8px; border: 1px solid #475569; background: #0f172a; color: #fff; width: 190px; }
    .btn { border: none; border-radius: 8px; padding: 10px 14px; font-weight: 600; cursor: pointer; color: #fff; }
    .btn-green { background: #10b981; }
    .btn-blue { background: #3b82f6; }
    .btn-gray { background: #475569; }
    .btn-red { background: #dc2626; }
    .img-box { text-align: center; background: #0f172a; padding: 10px; border-radius: 10px; }
    .img-box img { width: 100%; max-width: 360px; border-radius: 8px; min-height: 180px; object-fit: contain; background: #000; }
    .badge { display: inline-block; padding: 6px 14px; border-radius: 999px; font-weight: 700; margin-bottom: 8px; }
    .healthy { background: #065f46; color: #a7f3d0; }
    .diseased { background: #7f1d1d; color: #fecaca; }
    .none { background: #334155; color: #cbd5e1; }
    .legend { font-size: 0.82rem; color: #cbd5e1; margin-top: 6px; }
    table { width: 100%; border-collapse: collapse; font-size: 0.85rem; }
    th, td { padding: 8px; border-bottom: 1px solid #334155; text-align: left; }
    th { color: #94a3b8; }
    .dpad { display: grid; grid-template-columns: repeat(3, 64px); gap: 6px; }
  </style>
</head>
<body>
<div class="container">
  <h1>TomatoBot OpenCV Leaf Analyzer (Prototype Connected)</h1>

  <div class="card">
    <div class="row" style="justify-content:space-between;">
      <div>
        <label style="font-size:0.85rem; color:#94a3b8;">ESP32-CAM IP (Smartphone Hotspot):</label><br/>
        <input id="espIp" type="text" placeholder="e.g. 192.168.43.120" />
        <button class="btn btn-green" onclick="captureFromEsp()">Capture &amp; Analyze from ESP32-CAM</button>
      </div>
      <div class="dpad">
        <div></div>
        <button class="btn btn-gray" ontouchstart="move('F')" ontouchend="move('S')" onmousedown="move('F')" onmouseup="move('S')">&#9650;</button>
        <div></div>
        <button class="btn btn-gray" ontouchstart="move('L')" ontouchend="move('S')" onmousedown="move('L')" onmouseup="move('S')">&#9664;</button>
        <button class="btn btn-red" onclick="move('S')">STOP</button>
        <button class="btn btn-gray" ontouchstart="move('R')" ontouchend="move('S')" onmousedown="move('R')" onmouseup="move('S')">&#9654;</button>
        <div></div>
        <button class="btn btn-gray" ontouchstart="move('B')" ontouchend="move('S')" onmousedown="move('B')" onmouseup="move('S')">&#9660;</button>
        <div></div>
      </div>
    </div>
    <div class="row" style="margin-top:10px; border-top:1px solid #334155; padding-top:10px;">
      <button class="btn btn-blue" onclick="toggleCpCamera()">CP Camera (Live)</button>
      <label class="btn btn-gray">
        Upload Photo
        <input type="file" accept="image/*" style="display:none;" onchange="stageUpload(this.files[0])" />
      </label>
      <button id="processBtn" class="btn btn-green" onclick="processStaged()" disabled style="opacity:0.5;">Process Staged Photo</button>
      <a class="btn btn-gray" href="/results.csv" style="text-decoration:none;">Download CSV</a>
    </div>
    <div id="cpCamBox" style="display:none; margin-top:12px; text-align:center;">
      <video id="cpVideo" autoplay playsinline style="width:100%; max-width:360px; border-radius:8px; background:#000;"></video>
      <div style="margin-top:8px; display:flex; gap:8px; justify-content:center; flex-wrap:wrap;">
        <button class="btn btn-green" onclick="snapCpCamera(false)">Snap Photo (Preview)</button>
        <button class="btn btn-blue" onclick="snapCpCamera(true)">Snap &amp; Process Now</button>
        <button class="btn btn-red" onclick="stopCpCamera()">Stop Camera</button>
      </div>
    </div>
  </div>

  <div class="card grid-2">
    <div class="img-box">
      <div style="font-weight:600; margin-bottom:6px;">Original Image</div>
      <img id="origImg" src="" alt="Original Leaf" />
    </div>
    <div class="img-box">
      <div style="font-weight:600; margin-bottom:6px;">Processed Image (Segmented)</div>
      <img id="procImg" src="" alt="Processed Leaf" />
      <div class="legend">Green = Healthy Leaf | Red = Visibly Affected | Dark = Background</div>
    </div>
  </div>

  <div class="card">
    <div id="statusBadge" class="badge none">Ready</div>
    <div><strong>Visible Disease Severity:</strong> <span id="severity">--</span>%</div>
    <div><strong>Total Leaf Pixels:</strong> <span id="totalPx">--</span></div>
    <div><strong>Visibly Affected Pixels:</strong> <span id="affectedPx">--</span></div>
    <div style="font-size:0.82rem; color:#94a3b8; margin-top:4px;">Formula: (Affected Pixels / Total Leaf Pixels) &times; 100</div>
  </div>

  <div class="card">
    <div style="font-weight:600; margin-bottom:8px;">Saved Research Results (research_results/results.csv)</div>
    <table>
      <thead>
        <tr>
          <th>Timestamp</th><th>Source</th><th>Total Leaf Px</th><th>Affected Px</th><th>Severity (%)</th><th>Status</th>
        </tr>
      </thead>
      <tbody id="historyBody"></tbody>
    </table>
  </div>
</div>

<script>
  function updateUI(data) {
    if (data.original_url) document.getElementById('origImg').src = data.original_url + '?t=' + Date.now();
    if (data.processed_url) document.getElementById('procImg').src = data.processed_url + '?t=' + Date.now();
    document.getElementById('severity').textContent = Number(data.disease_severity).toFixed(2);
    document.getElementById('totalPx').textContent = data.total_leaf_pixels;
    document.getElementById('affectedPx').textContent = data.affected_pixels;

    const badge = document.getElementById('statusBadge');
    badge.textContent = data.status;
    if (data.status === 'Healthy') badge.className = 'badge healthy';
    else if (data.status === 'Disease Symptoms Detected') badge.className = 'badge diseased';
    else badge.className = 'badge none';
    loadHistory();
  }

  async function captureFromEsp() {
    const ip = document.getElementById('espIp').value.trim();
    if (!ip) { alert('Enter ESP32-CAM IP address first.'); return; }
    localStorage.setItem('espIp', ip);
    const res = await fetch('/esp_capture?ip=' + encodeURIComponent(ip));
    const data = await res.json();
    if (data.error) { alert(data.error); return; }
    updateUI(data);
  }

  let cpStream = null;

  async function toggleCpCamera() {
    const box = document.getElementById('cpCamBox');
    if (cpStream) {
      stopCpCamera();
      return;
    }
    try {
      cpStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' } },
        audio: false
      });
      document.getElementById('cpVideo').srcObject = cpStream;
      box.style.display = 'block';
    } catch (err) {
      alert('Camera access failed (make sure you use the HTTPS link): ' + err.message);
    }
  }

  function stopCpCamera() {
    if (cpStream) {
      cpStream.getTracks().forEach(t => t.stop());
      cpStream = null;
    }
    document.getElementById('cpVideo').srcObject = null;
    document.getElementById('cpCamBox').style.display = 'none';
  }

  async function snapCpCamera(autoProcess = false) {
    const video = document.getElementById('cpVideo');
    if (!video.videoWidth) return;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);
    canvas.toBlob(async (blob) => {
      if (!blob) return;
      const buf = await blob.arrayBuffer();
      const res = await fetch('/stage_upload', { method: 'POST', body: buf });
      const data = await res.json();
      if (data.staged) {
        document.getElementById('origImg').src = data.preview_url + '?t=' + Date.now();
        document.getElementById('procImg').src = '';
        document.getElementById('severity').textContent = '--';
        document.getElementById('totalPx').textContent = '--';
        document.getElementById('affectedPx').textContent = '--';
        const badge = document.getElementById('statusBadge');
        badge.className = 'badge none';
        badge.textContent = 'Photo Captured - Click Process';
        const btn = document.getElementById('processBtn');
        btn.disabled = false;
        btn.style.opacity = '1';
        if (autoProcess) {
          await processStaged();
        }
      }
    }, 'image/jpeg', 0.92);
  }

  async function stageUpload(file) {
    if (!file) return;
    const buf = await file.arrayBuffer();
    const res = await fetch('/stage_upload', { method: 'POST', body: buf });
    const data = await res.json();
    if (data.staged) {
      document.getElementById('origImg').src = data.preview_url + '?t=' + Date.now();
      document.getElementById('procImg').src = '';
      document.getElementById('severity').textContent = '--';
      document.getElementById('totalPx').textContent = '--';
      document.getElementById('affectedPx').textContent = '--';
      const badge = document.getElementById('statusBadge');
      badge.className = 'badge none';
      badge.textContent = 'Photo Uploaded - Click Process';
      const btn = document.getElementById('processBtn');
      btn.disabled = false;
      btn.style.opacity = '1';
    }
  }

  async function processStaged() {
    const badge = document.getElementById('statusBadge');
    badge.className = 'badge none';
    badge.textContent = 'Processing...';
    const res = await fetch('/process_staged');
    const data = await res.json();
    if (data.error) { alert(data.error); return; }
    updateUI(data);
  }

  async function captureFromEsp() {
    const ip = document.getElementById('espIp').value.trim();
    if (!ip) { alert('Enter ESP32-CAM IP address first.'); return; }
    localStorage.setItem('espIp', ip);
    const badge = document.getElementById('statusBadge');
    badge.className = 'badge none';
    badge.textContent = 'Capturing from ESP32-CAM...';
    const res = await fetch('/esp_capture?ip=' + encodeURIComponent(ip));
    const data = await res.json();
    if (data.error) { alert(data.error); badge.textContent = 'Error'; return; }
    updateUI(data);
  }

  function move(dir) {
    const ip = document.getElementById('espIp').value.trim();
    if (!ip) return;
    fetch('/esp_move?ip=' + encodeURIComponent(ip) + '&dir=' + dir).catch(() => {});
  }

  async function loadHistory() {
    const res = await fetch('/history');
    const rows = await res.json();
    const tbody = document.getElementById('historyBody');
    tbody.innerHTML = rows.map(r => `
      <tr>
        <td>${r.timestamp}</td>
        <td>${r.source}</td>
        <td>${r.total_leaf_pixels}</td>
        <td>${r.affected_pixels}</td>
        <td>${r.disease_severity_percent}%</td>
        <td>${r.status}</td>
      </tr>
    `).join('');
  }

  document.getElementById('espIp').value = localStorage.getItem('espIp') || '';
  loadHistory();
</script>
</body>
</html>
"""


MAINTENANCE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Under Maintenance</title>
  <style>
    body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
           background: #0f172a; color: #f8fafc; font-family: system-ui, -apple-system, sans-serif; padding: 20px; text-align: center; }
    .box { background: #1e293b; border-radius: 14px; padding: 28px 24px; max-width: 420px; border: 1px solid #334155; }
    h1 { margin: 0 0 10px; font-size: 1.4rem; color: #fbbf24; }
    p { margin: 0; color: #cbd5e1; line-height: 1.5; font-size: 0.95rem; }
  </style>
</head>
<body>
  <div class="box">
    <h1>Site Under Maintenance</h1>
    <p>The TomatoBot Leaf Disease Analyzer is temporarily offline for maintenance. Please check back later.</p>
  </div>
</body>
</html>
"""


class ResearchHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_maintenance(self):
        self.send_response(503)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Retry-After", "3600")
        self.end_headers()
        self.wfile.write(MAINTENANCE_HTML.encode("utf-8"))

    def do_GET(self):
        if MAINTENANCE_MODE:
            self._send_maintenance()
            return
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML_PAGE.encode("utf-8"))

        elif parsed.path == "/esp_capture":
            ip = params.get("ip", [""])[0].strip()
            if not ip:
                self._json(400, {"error": "Missing ESP32-CAM IP"})
                return
            try:
                with urllib.request.urlopen(f"http://{ip}/capture", timeout=6) as resp:
                    img_bytes = resp.read()
                res = process_and_save_leaf(img_bytes, source=f"esp32cam:{ip}")
                self._json(200, res)
            except Exception as e:
                self._json(502, {"error": f"Failed to reach ESP32-CAM ({ip}): {e}"})

        elif parsed.path == "/esp_move":
            ip = params.get("ip", [""])[0].strip()
            d = params.get("dir", ["S"])[0]
            if ip:
                try:
                    urllib.request.urlopen(f"http://{ip}/move?dir={d}", timeout=2).read()
                except Exception:
                    pass
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")

        elif parsed.path == "/staged.jpg":
            if PENDING_IMAGE_BYTES:
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(PENDING_IMAGE_BYTES)
            else:
                self.send_response(404)
                self.end_headers()

        elif parsed.path == "/process_staged":
            if not PENDING_IMAGE_BYTES:
                self._json(400, {"error": "No uploaded photo yet. Upload a photo first."})
                return
            res = process_and_save_leaf(PENDING_IMAGE_BYTES, source=PENDING_SOURCE)
            self._json(200, res)

        elif parsed.path == "/history":
            self._json(200, read_recent_history())

        elif parsed.path == "/results.csv":
            ensure_storage()
            self.send_response(200)
            self.send_header("Content-Type", "text/csv")
            self.send_header("Content-Disposition", "attachment; filename=results.csv")
            self.end_headers()
            self.wfile.write(CSV_PATH.read_bytes())

        elif parsed.path.startswith("/images/"):
            fname = os.path.basename(parsed.path)
            fpath = IMAGES_DIR / fname
            if fpath.exists():
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.end_headers()
                self.wfile.write(fpath.read_bytes())
            else:
                self.send_response(404)
                self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if MAINTENANCE_MODE:
            self._send_maintenance()
            return
        global PENDING_IMAGE_BYTES, PENDING_SOURCE
        if self.path == "/stage_upload":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            arr = np.frombuffer(raw, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is None:
                self._json(400, {"error": "Invalid image"})
                return
            _, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])
            PENDING_IMAGE_BYTES = enc.tobytes()
            PENDING_SOURCE = "manual_upload"
            self._json(200, {"staged": True, "preview_url": "/staged.jpg"})
        elif self.path in ("/upload", "/upload_from_esp"):
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            src = "esp32cam_push" if self.path == "/upload_from_esp" else "manual_upload"
            res = process_and_save_leaf(raw, source=src)
            self._json(200, res)
        else:
            self.send_response(404)
            self.end_headers()

    def _json(self, code, data):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode("utf-8"))


if __name__ == "__main__":
    ensure_storage()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5051
    socketserver.TCPServer.allow_reuse_address = True
    try:
        httpd = socketserver.TCPServer(("0.0.0.0", port), ResearchHandler)
    except OSError:
        httpd = socketserver.TCPServer(("0.0.0.0", 0), ResearchHandler)
    actual_port = httpd.server_address[1]
    print(f"Laptop Research Server running at: http://localhost:{actual_port}")
    print(f"Results saved to: {CSV_PATH}")
    with httpd:
        httpd.serve_forever()

