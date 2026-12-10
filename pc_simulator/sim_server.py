#!/usr/bin/env python3
"""
PC Simulator for TomatoBot_ESP32CAM.
Runs the exact web UI from TomatoBot_ESP32CAM/web_ui.h and the HSV leaf
analysis algorithm from TomatoBot_ESP32CAM/leaf_analyzer.h on localhost:8000.
"""

import http.server
import io
import json
import os
import re
import socketserver
import urllib.parse
from pathlib import Path
from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
SKETCH_DIR = ROOT_DIR / "TomatoBot_ESP32CAM"
SAMPLES_DIR = Path(__file__).resolve().parent / "samples"

# Mirror thresholds from config.h
MIN_LEAF_COVERAGE_RATIO = 0.03
DISEASE_THRESHOLD_PERCENT = 5.0
HSV_MIN_S = 40
HSV_MIN_V = 35
HSV_MAX_V_WHITE = 245
HEALTHY_H_MIN = 52
HEALTHY_H_MAX = 165
DISEASE_H_MIN = 8
DISEASE_H_MAX = 51

CURRENT_IMAGE_BYTES = None


def ensure_sample_images():
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    healthy_path = SAMPLES_DIR / "sample_healthy.png"
    diseased_path = SAMPLES_DIR / "sample_diseased.png"

    if not healthy_path.exists():
        img = Image.new("RGB", (320, 240), (220, 220, 220))
        d = ImageDraw.Draw(img)
        d.ellipse([60, 30, 260, 210], fill=(45, 160, 55))
        img.save(healthy_path)

    if not diseased_path.exists():
        img = Image.new("RGB", (320, 240), (220, 220, 220))
        d = ImageDraw.Draw(img)
        d.ellipse([60, 30, 260, 210], fill=(45, 160, 55))
        d.ellipse([110, 75, 175, 130], fill=(205, 170, 35))
        d.ellipse([160, 125, 215, 170], fill=(140, 85, 30))
        img.save(diseased_path)


def load_web_ui_html():
    web_ui_path = SKETCH_DIR / "web_ui.h"
    text = web_ui_path.read_text(encoding="utf-8")
    match = re.search(r'R"rawliteral\((.*?)\)rawliteral"', text, re.DOTALL)
    if not match:
        raise RuntimeError("Could not parse INDEX_HTML from web_ui.h")
    html = match.group(1)

    # Inject a PC-only sample/upload bar at the top so the user can test photos
    sim_bar = """
    <div class="card" style="border: 1px dashed #34d399;">
      <div style="font-weight:600; color:#34d399; margin-bottom:6px;">PC Simulator Mode (No ESP32-CAM Needed)</div>
      <div style="display:flex; gap:6px; flex-wrap:wrap; justify-content:center;">
        <button class="btn" style="background:#059669; padding:8px 12px; font-size:0.85rem;" onclick="loadSample('sample_healthy.png')">Load Healthy Sample</button>
        <button class="btn" style="background:#b45309; padding:8px 12px; font-size:0.85rem;" onclick="loadSample('sample_diseased.png')">Load Diseased Sample</button>
        <label class="btn" style="background:#4b5563; padding:8px 12px; font-size:0.85rem;">
          Upload Leaf Photo
          <input type="file" accept="image/*" style="display:none;" onchange="uploadPhoto(this.files[0])" />
        </label>
      </div>
    </div>
    <script>
      async function loadSample(name) {
        await fetch('/sim/sample?name=' + encodeURIComponent(name));
        refreshPreview();
      }
      async function uploadPhoto(file) {
        if (!file) return;
        const buf = await file.arrayBuffer();
        await fetch('/sim/upload', { method: 'POST', body: buf });
        refreshPreview();
      }
    </script>
    """
    return html.replace("<h1>TomatoBot Leaf Analyzer</h1>", "<h1>TomatoBot Leaf Analyzer</h1>" + sim_bar)


def rgb_to_hsv_esp(r, g, b):
    max_val = max(r, g, b)
    min_val = min(r, g, b)
    delta = max_val - min_val
    v = max_val
    if max_val == 0 or delta == 0:
        return 0, 0, v
    s = (delta * 255) // max_val
    if max_val == r:
        hue = (60 * (g - b)) // delta
        if hue < 0:
            hue += 360
    elif max_val == g:
        hue = (60 * (b - r)) // delta + 120
    else:
        hue = (60 * (r - g)) // delta + 240
    return hue, s, v


def analyze_image_bytes(img_bytes):
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB").resize((320, 240))
    pixels = list(img.getdata())
    total_pixels = len(pixels)
    healthy = 0
    diseased = 0
    background = 0

    for r, g, b in pixels:
        h, s, v = rgb_to_hsv_esp(r, g, b)
        if v < HSV_MIN_V or s < HSV_MIN_S or (v > HSV_MAX_V_WHITE and s < 60):
            background += 1
            continue
        if HEALTHY_H_MIN <= h <= HEALTHY_H_MAX:
            healthy += 1
        elif DISEASE_H_MIN <= h <= DISEASE_H_MAX:
            diseased += 1
        else:
            background += 1

    leaf_pixels = healthy + diseased
    min_required = int(total_pixels * MIN_LEAF_COVERAGE_RATIO)
    if leaf_pixels < min_required or leaf_pixels == 0:
        affected = 0.0
        status = "No Leaf Detected"
    else:
        affected = (diseased * 100.0) / leaf_pixels
        status = "Disease Symptoms Detected" if affected >= DISEASE_THRESHOLD_PERCENT else "Healthy"

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=80)
    return {
        "status": status,
        "affectedPercent": round(affected, 2),
        "healthyPixels": healthy,
        "diseasedPixels": diseased,
        "backgroundPixels": background,
    }, out.getvalue()


class SimHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Keep terminal output clean

    def do_GET(self):
        global CURRENT_IMAGE_BYTES
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/":
            html = load_web_ui_html().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html)

        elif parsed.path == "/move":
            d = params.get("dir", ["S"])[0]
            labels = {"F": "FORWARD", "B": "BACKWARD", "L": "LEFT", "R": "RIGHT", "S": "STOP"}
            print(f"[MOTOR SIM] Command: {d} ({labels.get(d, 'STOP')})")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")

        elif parsed.path in ("/capture", "/last.jpg"):
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(CURRENT_IMAGE_BYTES)

        elif parsed.path == "/analyze":
            result, jpg = analyze_image_bytes(CURRENT_IMAGE_BYTES)
            CURRENT_IMAGE_BYTES = jpg
            print(f"[ANALYZER] {result['status']} | Affected: {result['affectedPercent']}% "
                  f"(Healthy: {result['healthyPixels']}, Diseased: {result['diseasedPixels']})")
            payload = json.dumps(result).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(payload)

        elif parsed.path == "/sim/sample":
            name = os.path.basename(params.get("name", ["sample_diseased.png"])[0])
            sample_path = SAMPLES_DIR / name
            if sample_path.exists():
                img = Image.open(sample_path).convert("RGB").resize((320, 240))
                out = io.BytesIO()
                img.save(out, format="JPEG", quality=85)
                CURRENT_IMAGE_BYTES = out.getvalue()
                print(f"[SIM] Loaded sample image: {name}")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        global CURRENT_IMAGE_BYTES
        if self.path == "/sim/upload":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            img = Image.open(io.BytesIO(raw)).convert("RGB").resize((320, 240))
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=85)
            CURRENT_IMAGE_BYTES = out.getvalue()
            print(f"[SIM] Uploaded custom image ({len(raw)} bytes)")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    ensure_sample_images()
    default_img = Image.open(SAMPLES_DIR / "sample_diseased.png").convert("RGB").resize((320, 240))
    buf = io.BytesIO()
    default_img.save(buf, format="JPEG", quality=85)
    CURRENT_IMAGE_BYTES = buf.getvalue()

    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    socketserver.TCPServer.allow_reuse_address = True
    try:
        httpd = socketserver.TCPServer(("0.0.0.0", port), SimHandler)
    except OSError:
        httpd = socketserver.TCPServer(("0.0.0.0", 0), SimHandler)
    actual_port = httpd.server_address[1]
    print(f"TomatoBot PC Simulator running at: http://localhost:{actual_port}")
    print("Press Ctrl+C to stop.")
    with httpd:
        httpd.serve_forever()

