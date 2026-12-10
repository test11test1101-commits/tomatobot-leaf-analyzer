# TomatoBot Leaf Disease Analyzer — Simple System Guide (Grade 10 Level)

When testing **without the hardware prototype** (using only a laptop or cellphone browser), the system runs on a single file: `laptop_receiver/server.py`.

---

## 1. What Programming Languages Are Used?

| Language / Tool | Role in the System (In Simple Words) |
| :--- | :--- |
| **Python** | The **"brain"** (backend). It runs the local server, receives the photo, computes the disease percentage, and saves the results. |
| **OpenCV & NumPy** *(Python Libraries)* | The **"eyes"** of Python. They check every tiny dot (*pixel*) in the photo to separate the leaf from the background and find the diseased spots. |
| **HTML** | The **"skeleton"** of the web page. It creates the buttons (*Open CP Camera*, *Upload Photo*, *Process*), image boxes, and results table. |
| **CSS** | The **"design"** of the web page. It handles the colors, layout, rounded corners, and makes the page fit nicely on a phone or laptop screen. |
| **JavaScript** | The **"action"** inside the browser. When you click a button, JavaScript opens the phone camera, sends the photo to Python, and updates the screen right away without reloading the page. |
| **JSON & CSV** | **Data formats:** **JSON** is how JavaScript and Python talk to each other; **CSV** (`results.csv`) is an Excel-ready file where all test results are saved. |

> **Quick Note (With vs. Without the Prototype):**
> **C++ (Arduino IDE)** is only used inside the ESP32-CAM robot car to connect to Wi-Fi, take photos, and spin the wheels. Without the prototype, C++ does not run—only **Python + HTML/CSS/JavaScript** are used.

---

## 2. How Does the System Work? (Step-by-Step)

1. **Take or Upload a Photo (HTML + JavaScript):**
   * In your phone or laptop browser, you either pick a saved photo (*Upload Photo*) or use your phone's live camera (*CP Camera*).
   * JavaScript sends that photo to the Python server.
2. **Separate the Leaf from the Background (Python + OpenCV):**
   * Python resizes the photo to **640×480** pixels so every test uses the same size.
   * It converts the colors from RGB to **HSV** (*Hue, Saturation, Value*), which makes it easier to tell colors apart even when lighting changes.
   * Anything that is too dark, too bright/glaring, or not leaf-colored is treated as background and turned black.
3. **Find Healthy vs. Affected Parts (OpenCV Color Rules):**
   * **Green pixels** → counted as **Healthy Leaf**.
   * **Yellow / Brown pixels** → counted as **Visibly Affected** and colored **bright red** in the *Processed Image* so you can clearly see them.
4. **Calculate the Disease Percentage (Python Math):**
   * Python adds the healthy and affected pixels together to get the **Total Leaf Pixels**.
   * It uses this formula:
     $$\text{Visible Disease Severity (\%)} = \left(\frac{\text{Affected Pixels}}{\text{Total Leaf Pixels}}\right) \times 100$$
   * Example: If there are `50,000` total leaf pixels and `10,000` are affected: `(10,000 ÷ 50,000) × 100 = 20%`.
   * If the result is `5%` or higher, it shows **`Disease Symptoms Detected`**; if below `5%`, it shows **`Healthy`**.
5. **Show and Save the Results (HTML + CSV):**
   * The **Original Image** and **Processed Image** are shown side by side on the screen.
   * Both images are saved in `research_results/images/`, and the numbers are saved in `research_results/results.csv` (which you can download and open in Excel or Google Sheets for your research paper).
