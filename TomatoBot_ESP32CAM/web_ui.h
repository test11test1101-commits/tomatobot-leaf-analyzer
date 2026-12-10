#pragma once

#include <pgmspace.h>

const char INDEX_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no" />
  <title>TomatoBot Leaf Analyzer</title>
  <style>
    * { box-sizing: border-box; font-family: system-ui, -apple-system, sans-serif; }
    body { margin: 0; padding: 14px; background: #111827; color: #f9fafb; text-align: center; }
    h1 { font-size: 1.25rem; margin: 4px 0 12px; color: #34d399; }
    .card { background: #1f2937; border-radius: 12px; padding: 12px; margin-bottom: 12px; }
    img { width: 100%; max-width: 360px; border-radius: 8px; background: #000; min-height: 180px; object-fit: contain; }
    .badge { display: inline-block; padding: 6px 14px; border-radius: 999px; font-weight: 700; margin: 8px 0; font-size: 0.95rem; }
    .healthy { background: #065f46; color: #a7f3d0; }
    .diseased { background: #7f1d1d; color: #fecaca; }
    .none { background: #374151; color: #d1d5db; }
    .stats { font-size: 0.9rem; color: #d1d5db; line-height: 1.5; }
    .btn { border: none; border-radius: 10px; padding: 12px 16px; font-size: 1rem; font-weight: 600; cursor: pointer; color: #fff; touch-action: manipulation; }
    .btn-primary { background: #10b981; width: 100%; margin-top: 8px; }
    .btn-secondary { background: #3b82f6; width: 100%; margin-top: 8px; }
    .dpad { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; max-width: 240px; margin: 8px auto 0; }
    .btn-move { background: #374151; padding: 16px 0; font-size: 1.1rem; }
    .btn-stop { background: #dc2626; padding: 16px 0; }
    .btn:active { opacity: 0.75; }
  </style>
</head>
<body>
  <h1>TomatoBot Leaf Analyzer</h1>

  <div class="card">
    <img id="preview" src="/last.jpg" alt="Captured Leaf" />
    <button class="btn btn-primary" onclick="analyzeLeaf()">Capture &amp; Analyze Leaf</button>
    <button class="btn btn-secondary" onclick="refreshPreview()">Quick Preview</button>
  </div>

  <div class="card">
    <div id="statusBadge" class="badge none">Ready</div>
    <div class="stats">
      <div><strong>Affected Area:</strong> <span id="pct">--</span>%</div>
      <div><strong>Healthy Pixels:</strong> <span id="healthyPx">--</span> | <strong>Symptomatic:</strong> <span id="diseasedPx">--</span></div>
    </div>
  </div>

  <div class="card">
    <div style="font-weight: 600; margin-bottom: 6px;">Robot Car Control</div>
    <div class="dpad">
      <div></div>
      <button class="btn btn-move" ontouchstart="move('F')" ontouchend="move('S')" onmousedown="move('F')" onmouseup="move('S')">&#9650;</button>
      <div></div>
      <button class="btn btn-move" ontouchstart="move('L')" ontouchend="move('S')" onmousedown="move('L')" onmouseup="move('S')">&#9664;</button>
      <button class="btn btn-stop" onclick="move('S')">STOP</button>
      <button class="btn btn-move" ontouchstart="move('R')" ontouchend="move('S')" onmousedown="move('R')" onmouseup="move('S')">&#9654;</button>
      <div></div>
      <button class="btn btn-move" ontouchstart="move('B')" ontouchend="move('S')" onmousedown="move('B')" onmouseup="move('S')">&#9660;</button>
      <div></div>
    </div>
  </div>

  <script>
    function move(dir) {
      fetch('/move?dir=' + dir).catch(() => {});
    }

    function refreshPreview() {
      document.getElementById('preview').src = '/capture?t=' + Date.now();
    }

    async function analyzeLeaf() {
      const badge = document.getElementById('statusBadge');
      badge.className = 'badge none';
      badge.textContent = 'Analyzing...';
      try {
        const res = await fetch('/analyze');
        const data = await res.json();
        document.getElementById('preview').src = '/last.jpg?t=' + Date.now();
        document.getElementById('pct').textContent = data.affectedPercent.toFixed(2);
        document.getElementById('healthyPx').textContent = data.healthyPixels;
        document.getElementById('diseasedPx').textContent = data.diseasedPixels;

        badge.textContent = data.status;
        if (data.status === 'Healthy') {
          badge.className = 'badge healthy';
        } else if (data.status === 'Disease Symptoms Detected') {
          badge.className = 'badge diseased';
        } else {
          badge.className = 'badge none';
        }
      } catch (e) {
        badge.className = 'badge diseased';
        badge.textContent = 'Connection Error';
      }
    }
  </script>
</body>
</html>
)rawliteral";

