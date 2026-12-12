"""
TomatoBot Leaf Disease Analyzer - Online Version (no prototype device).

Runs on Render (Flask + Gunicorn) and saves results to TiDB Cloud.
If no TiDB settings are given, it falls back to a local SQLite file
so you can test it on your own computer.

Formula:
    disease_severity = (affected_pixels / total_leaf_pixels) * 100
"""

import base64
import csv
import io
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, Response, jsonify, render_template, request

# ============================================================================
# Image-processing rules (OpenCV HSV: H 0..179, S 0..255, V 0..255)
# ============================================================================
ANALYSIS_MAX_SIDE = 640          # Longest side of the photo used for analysis
MIN_LEAF_COVERAGE_RATIO = 0.03   # At least 3% of the photo must be leaf
MILD_THRESHOLD_PERCENT = 0.25    # 0.25% - 4.99% -> "Mild / Early Symptoms"
DISEASE_THRESHOLD_PERCENT = 5.0  # >= 5% affected -> "Disease Symptoms Detected"
HSV_MIN_S = 40
HSV_MIN_V = 30
HEALTHY_H_MIN, HEALTHY_H_MAX = 26, 85   # green (~52-170 degrees)
DISEASE_H_MIN, DISEASE_H_MAX = 4, 26    # yellow / brown / olive-brown (~8-52 degrees)

PH_TIME = timezone(timedelta(hours=8))  # Philippine time for saved results

# ============================================================================
# Database settings (TiDB Cloud on Render, SQLite when testing locally)
# ============================================================================
TIDB_HOST = os.environ.get("TIDB_HOST", "").strip()
TIDB_PORT = int(os.environ.get("TIDB_PORT", "4000"))
TIDB_USER = os.environ.get("TIDB_USER", "").strip()
TIDB_PASSWORD = os.environ.get("TIDB_PASSWORD", "")
TIDB_DATABASE = os.environ.get("TIDB_DATABASE", "tomatobot").strip()
USE_TIDB = bool(TIDB_HOST and TIDB_USER)

SQLITE_PATH = Path(__file__).resolve().parent / "local_results.db"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB upload limit

# Set to True (or env MAINTENANCE_MODE=true) to show the Maintenance page
MAINTENANCE_MODE = os.environ.get("MAINTENANCE_MODE", "true").lower() in ("1", "true", "yes")

MAINTENANCE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Under Maintenance</title>
  <style>
    body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
           background: #0f172a; color: #f8fafc; font-family: system-ui, -apple-system, sans-serif;
           padding: 20px; text-align: center; }
    .box { background: #1e293b; border-radius: 14px; padding: 30px 24px; max-width: 440px;
           border: 1px solid #334155; }
    h1 { margin: 0 0 12px; font-size: 1.45rem; color: #fbbf24; }
    p { margin: 0; color: #cbd5e1; line-height: 1.6; font-size: 1rem; }
  </style>
</head>
<body>
  <div class="box">
    <h1>Site Under Maintenance</h1>
    <p>Sorry for the inconvenience, this site is under maintenance. Please check back later.</p>
  </div>
</body>
</html>
"""

_table_ready = False


@app.before_request
def check_maintenance():
    if not MAINTENANCE_MODE or request.path == "/healthz":
        return None
    if request.path.startswith("/api/"):
        return jsonify({"error": "Sorry for the inconvenience, this site is under maintenance."}), 503
    return Response(MAINTENANCE_HTML, status=503, mimetype="text/html")


def get_connection():
    if USE_TIDB:
        import certifi
        import pymysql

        return pymysql.connect(
            host=TIDB_HOST,
            port=TIDB_PORT,
            user=TIDB_USER,
            password=TIDB_PASSWORD,
            database=TIDB_DATABASE,
            ssl_ca=certifi.where(),
            ssl_verify_cert=True,
            ssl_verify_identity=True,
            autocommit=True,
            connect_timeout=10,
        )
    return sqlite3.connect(SQLITE_PATH)


def run_sql(sql, params=(), fetch=None):
    """Run one SQL statement. Write queries with %s placeholders."""
    if not USE_TIDB:
        sql = sql.replace("%s", "?")
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        if fetch == "one":
            result = cur.fetchone()
        elif fetch == "all":
            result = cur.fetchall()
        else:
            result = cur.lastrowid
        if not USE_TIDB:
            conn.commit()
        return result
    finally:
        conn.close()


def ensure_table():
    global _table_ready
    if _table_ready:
        return
    if USE_TIDB:
        run_sql(
            """
            CREATE TABLE IF NOT EXISTS leaf_results (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                created_at DATETIME NOT NULL,
                source VARCHAR(32) NOT NULL,
                total_leaf_pixels INT NOT NULL,
                affected_pixels INT NOT NULL,
                disease_severity DECIMAL(6,2) NOT NULL,
                status VARCHAR(40) NOT NULL,
                original_image MEDIUMBLOB,
                processed_image MEDIUMBLOB
            )
            """
        )
    else:
        run_sql(
            """
            CREATE TABLE IF NOT EXISTS leaf_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                source TEXT NOT NULL,
                total_leaf_pixels INTEGER NOT NULL,
                affected_pixels INTEGER NOT NULL,
                disease_severity REAL NOT NULL,
                status TEXT NOT NULL,
                original_image BLOB,
                processed_image BLOB
            )
            """
        )
    _table_ready = True


# ============================================================================
# Leaf analysis (Python + OpenCV)
# ============================================================================
def analyze_leaf(img_bytes):
    arr = np.frombuffer(img_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("The file is not a valid image.")

    # Resize (keep shape) so every test uses a similar size
    h, w = img.shape[:2]
    scale = ANALYSIS_MAX_SIDE / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

    # 1) Find sharp foreground green leaf (suppresses out-of-focus background leaves)
    green_mask = cv2.inRange(
        hsv,
        np.array([HEALTHY_H_MIN, HSV_MIN_S, HSV_MIN_V], dtype=np.uint8),
        np.array([HEALTHY_H_MAX, 255, 255], dtype=np.uint8),
    )
    glare = cv2.inRange(hsv, np.array([0, 0, 245], np.uint8), np.array([179, 60, 255], np.uint8))
    green_mask = cv2.bitwise_and(green_mask, cv2.bitwise_not(glare))

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=3))
    sharp_map = cv2.GaussianBlur(lap, (21, 21), 0)
    if np.percentile(sharp_map, 90) > 5.0:
        sharp_mask = (sharp_map > np.percentile(sharp_map, 35)).astype(np.uint8) * 255
        green_fg = cv2.bitwise_and(green_mask, sharp_mask)
    else:
        green_fg = green_mask

    k5 = np.ones((5, 5), np.uint8)
    green_clean = cv2.morphologyEx(green_fg, cv2.MORPH_CLOSE, k5)
    green_clean = cv2.morphologyEx(green_clean, cv2.MORPH_OPEN, k5)

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(green_clean)
    if num_labels > 1:
        largest_label = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        main_green = np.where(labels == largest_label, 255, 0).astype(np.uint8)
    else:
        main_green = green_clean

    # 2) Refine leaf boundary with GrabCut (half-res for speed)
    gh, gw = max(1, img.shape[0] // 2), max(1, img.shape[1] // 2)
    small_img = cv2.resize(img, (gw, gh), interpolation=cv2.INTER_AREA)
    small_green = cv2.resize(main_green, (gw, gh), interpolation=cv2.INTER_NEAREST)
    sure_fg = cv2.erode(small_green, k5, iterations=2)
    sure_bg = cv2.bitwise_not(cv2.dilate(small_green, k5, iterations=4))

    gc_mask = np.full((gh, gw), cv2.GC_PR_BGD, dtype=np.uint8)
    gc_mask[small_green > 0] = cv2.GC_PR_FGD
    gc_mask[sure_bg > 0] = cv2.GC_BGD
    gc_mask[sure_fg > 0] = cv2.GC_FGD

    refined_leaf = main_green
    if np.any(gc_mask == cv2.GC_FGD) and np.any(gc_mask == cv2.GC_BGD):
        try:
            bgd_m = np.zeros((1, 65), np.float64)
            fgd_m = np.zeros((1, 65), np.float64)
            cv2.grabCut(small_img, gc_mask, None, bgd_m, fgd_m, 3, cv2.GC_INIT_WITH_MASK)
            fg_small = np.where(
                (gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0
            ).astype(np.uint8)
            fg_big = cv2.resize(fg_small, (img.shape[1], img.shape[0]), interpolation=cv2.INTER_NEAREST)
            n2, l2, s2, _ = cv2.connectedComponentsWithStats(fg_big)
            if n2 > 1:
                lg2 = 1 + int(np.argmax(s2[1:, cv2.CC_STAT_AREA]))
                refined_leaf = np.where(l2 == lg2, 255, 0).astype(np.uint8)
        except cv2.error:
            pass

    # 3) Fill only enclosed interior holes of the main leaf (never background soil)
    inv = cv2.bitwise_not(refined_leaf)
    h_m, w_m = inv.shape
    ff_mask = np.zeros((h_m + 2, w_m + 2), np.uint8)
    for x in range(w_m):
        if inv[0, x] == 255:
            cv2.floodFill(inv, ff_mask, (x, 0), 0)
        if inv[h_m - 1, x] == 255:
            cv2.floodFill(inv, ff_mask, (x, h_m - 1), 0)
    for y in range(h_m):
        if inv[y, 0] == 255:
            cv2.floodFill(inv, ff_mask, (0, y), 0)
        if inv[y, w_m - 1] == 255:
            cv2.floodFill(inv, ff_mask, (w_m - 1, y), 0)

    leaf_mask = cv2.bitwise_or(refined_leaf, inv)
    k3 = np.ones((3, 3), np.uint8)
    leaf_interior = cv2.erode(leaf_mask, k3, iterations=1)

    # 3) Detect visibly affected spots ONLY inside the isolated leaf
    disease_mask = cv2.inRange(
        hsv,
        np.array([DISEASE_H_MIN, 20, 20], dtype=np.uint8),
        np.array([DISEASE_H_MAX, 255, 255], dtype=np.uint8),
    )
    disease_mask = cv2.bitwise_and(disease_mask, leaf_interior)
    healthy_mask = cv2.bitwise_and(leaf_mask, cv2.bitwise_not(disease_mask))

    # 4) Count pixels
    total_pixels = img.shape[0] * img.shape[1]
    total_leaf_pixels = int(cv2.countNonZero(leaf_mask))
    affected_pixels = int(cv2.countNonZero(disease_mask))

    # 5) Compute the affected-area percentage
    if total_leaf_pixels == 0 or total_leaf_pixels < total_pixels * MIN_LEAF_COVERAGE_RATIO:
        severity = 0.0
        status = "No Leaf Detected"
    else:
        severity = affected_pixels / total_leaf_pixels * 100.0
        if severity >= DISEASE_THRESHOLD_PERCENT:
            status = "Disease Symptoms Detected"
        elif severity >= MILD_THRESHOLD_PERCENT:
            status = "Mild / Early Symptoms"
        else:
            status = "Healthy"

    # 6) Build the processed image: dark background, real leaf colors, red affected areas
    processed = np.full_like(img, (25, 20, 20))
    processed[healthy_mask > 0] = img[healthy_mask > 0]
    processed[disease_mask > 0] = (68, 68, 239)
    contours, _ = cv2.findContours(disease_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(processed, contours, -1, (0, 255, 255), 1)

    _, orig_jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    _, proc_jpg = cv2.imencode(".jpg", processed, [cv2.IMWRITE_JPEG_QUALITY, 85])

    return {
        "total_leaf_pixels": total_leaf_pixels,
        "affected_pixels": affected_pixels,
        "disease_severity": round(severity, 2),
        "status": status,
        "original_jpg": orig_jpg.tobytes(),
        "processed_jpg": proc_jpg.tobytes(),
    }


# ============================================================================
# Web routes
# ============================================================================
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/healthz")
def healthz():
    return "ok"


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    file = request.files.get("photo")
    if file is None:
        return jsonify({"error": "No photo was sent."}), 400
    source = request.form.get("source", "upload")
    if source not in ("upload", "phone_camera"):
        source = "upload"

    try:
        result = analyze_leaf(file.read())
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    created_at = datetime.now(PH_TIME).strftime("%Y-%m-%d %H:%M:%S")
    saved_id = None
    save_error = None
    try:
        ensure_table()
        saved_id = run_sql(
            """
            INSERT INTO leaf_results
                (created_at, source, total_leaf_pixels, affected_pixels,
                 disease_severity, status, original_image, processed_image)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                created_at,
                source,
                result["total_leaf_pixels"],
                result["affected_pixels"],
                result["disease_severity"],
                result["status"],
                result["original_jpg"],
                result["processed_jpg"],
            ),
        )
    except Exception as e:  # Still show the result even if saving fails
        app.logger.exception("Saving result failed")
        save_error = f"Result shown but not saved: {e}"

    return jsonify({
        "id": saved_id,
        "created_at": created_at,
        "total_leaf_pixels": result["total_leaf_pixels"],
        "affected_pixels": result["affected_pixels"],
        "disease_severity": result["disease_severity"],
        "status": result["status"],
        "original_image": "data:image/jpeg;base64," + base64.b64encode(result["original_jpg"]).decode(),
        "processed_image": "data:image/jpeg;base64," + base64.b64encode(result["processed_jpg"]).decode(),
        "save_error": save_error,
    })


@app.route("/api/history")
def api_history():
    ensure_table()
    rows = run_sql(
        """
        SELECT id, created_at, source, total_leaf_pixels, affected_pixels,
               disease_severity, status
        FROM leaf_results ORDER BY id DESC LIMIT 20
        """,
        fetch="all",
    )
    return jsonify([
        {
            "id": r[0],
            "created_at": str(r[1]),
            "source": r[2],
            "total_leaf_pixels": r[3],
            "affected_pixels": r[4],
            "disease_severity": float(r[5]),
            "status": r[6],
        }
        for r in rows
    ])


@app.route("/images/<int:result_id>/<kind>.jpg")
def get_image(result_id, kind):
    if kind not in ("original", "processed"):
        return "Not found", 404
    ensure_table()
    column = "original_image" if kind == "original" else "processed_image"
    row = run_sql(f"SELECT {column} FROM leaf_results WHERE id = %s", (result_id,), fetch="one")
    if not row or row[0] is None:
        return "Not found", 404
    return Response(bytes(row[0]), mimetype="image/jpeg")


@app.route("/results.csv")
def results_csv():
    ensure_table()
    rows = run_sql(
        """
        SELECT id, created_at, source, total_leaf_pixels, affected_pixels,
               disease_severity, status
        FROM leaf_results ORDER BY id ASC
        """,
        fetch="all",
    )
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([
        "id", "created_at", "source", "total_leaf_pixels", "affected_pixels",
        "disease_severity_percent", "status",
    ])
    for r in rows:
        writer.writerow([r[0], r[1], r[2], r[3], r[4], float(r[5]), r[6]])
    return Response(
        out.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=tomato_leaf_results.csv"},
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5051"))
    print(f"Database: {'TiDB Cloud' if USE_TIDB else 'Local SQLite (' + str(SQLITE_PATH) + ')'}")
    print(f"Open http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)

