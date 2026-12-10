# TomatoBot Leaf Disease Analyzer

A web app that checks tomato leaf photos for visible disease symptoms using **Python + OpenCV**.
It finds the leaf, marks the yellow/brown (affected) areas, and computes:

```
Visible Disease Severity (%) = (Visibly Affected Pixels / Total Leaf Pixels) × 100
```

Results (numbers + original and processed images) are saved to a **TiDB Cloud** database and can be downloaded as a CSV file.

> The ESP32-CAM robot car (prototype) is **not used** in this online version.
> Photos come from a phone camera or an uploaded image.

---

## Project folders

| Folder | What it is |
| :--- | :--- |
| `web_app/` | **Online version** (Flask + OpenCV + TiDB). This is what runs on Render. |
| `TomatoBot_ESP32CAM/` | Arduino C++ code for the ESP32-CAM prototype (not used online). |
| `laptop_receiver/` | Old local laptop version that talks to the prototype over Wi-Fi. |
| `pc_simulator/` | Old early test tool. |
| `render.yaml` | Render settings (tells Render how to build and start `web_app`). |

---

## Run it on your own computer

```bash
cd web_app
pip install -r requirements.txt
python app.py
```

Open http://localhost:5051. Without TiDB settings, results are saved to a local file `web_app/local_results.db`.

---

## Deploy online (TiDB Cloud + Render)

### 1. Create the TiDB Cloud database
1. Sign up at https://tidbcloud.com and create a free **Serverless / Starter** cluster.
2. Click **Connect** and note the **Host**, **Port** (`4000`), **User**, and **Password**.
3. Open **SQL Editor** and run:
   ```sql
   CREATE DATABASE IF NOT EXISTS tomatobot;
   ```
   The app creates the `leaf_results` table by itself.

### 2. Deploy on Render
1. Sign up at https://render.com using your GitHub account.
2. Click **New → Blueprint**, pick this GitHub repository, and click **Apply**
   (Render reads `render.yaml`).
3. When asked, fill in the environment variables from TiDB:
   - `TIDB_HOST` – e.g. `gateway01.ap-southeast-1.prod.aws.tidbcloud.com`
   - `TIDB_USER` – e.g. `xxxxxxxx.root`
   - `TIDB_PASSWORD` – your TiDB password
4. Wait for the build to finish. Your live link looks like
   `https://tomatobot-leaf-analyzer.onrender.com`.

### Notes
- Render's free plan **sleeps after 15 minutes** with no visitors. The first visit after that takes about a minute to wake up.
- The phone camera only works on the `https://` link.
- Anyone with the link can see and download saved results.
