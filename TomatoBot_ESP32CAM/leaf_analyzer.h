#pragma once

#include <Arduino.h>
#include <math.h>
#include "config.h"

struct LeafAnalysisResult {
  uint32_t totalPixels;
  uint32_t healthyPixels;
  uint32_t diseasedPixels;
  uint32_t backgroundPixels;
  float affectedPercent;
  const char* status;  // "Healthy", "Disease Symptoms Detected", or "No Leaf Detected"
};

/**
 * Convert 8-bit RGB to HSV.
 * Output: h in [0, 360), s in [0, 255], v in [0, 255].
 */
static inline void rgbToHsv(uint8_t r, uint8_t g, uint8_t b, uint16_t& h, uint8_t& s, uint8_t& v) {
  uint8_t maxVal = max(r, max(g, b));
  uint8_t minVal = min(r, min(g, b));
  uint8_t delta = maxVal - minVal;

  v = maxVal;
  if (maxVal == 0 || delta == 0) {
    s = 0;
    h = 0;
    return;
  }

  s = (uint16_t(delta) * 255) / maxVal;

  int32_t hue = 0;
  if (maxVal == r) {
    hue = 60 * (int32_t(g) - int32_t(b)) / delta;
    if (hue < 0) hue += 360;
  } else if (maxVal == g) {
    hue = 60 * (int32_t(b) - int32_t(r)) / delta + 120;
  } else {
    hue = 60 * (int32_t(r) - int32_t(g)) / delta + 240;
  }
  h = static_cast<uint16_t>(hue);
}

/**
 * Analyze an RGB565 frame buffer from ESP32-CAM.
 * Counts healthy (green) vs. symptomatic (yellow/brown) leaf pixels
 * and computes the percentage of affected leaf area.
 */
inline LeafAnalysisResult analyzeLeafRGB565(const uint8_t* buf, size_t len) {
  LeafAnalysisResult res = {0, 0, 0, 0, 0.0f, "No Leaf Detected"};
  if (!buf || len < 2) return res;

  res.totalPixels = len / 2;

  for (size_t i = 0; i + 1 < len; i += 2) {
    // ESP32-CAM RGB565 is big-endian: RRRRRGGG GGGBBBBB
    uint16_t px = (static_cast<uint16_t>(buf[i]) << 8) | buf[i + 1];
    uint8_t r = ((px >> 11) & 0x1F) * 255 / 31;
    uint8_t g = ((px >> 5) & 0x3F) * 255 / 63;
    uint8_t b = (px & 0x1F) * 255 / 31;

    uint16_t h = 0;
    uint8_t s = 0, v = 0;
    rgbToHsv(r, g, b, h, s, v);

    // Filter out shadows, washed-out glare, and neutral gray/white background
    if (v < HSV_MIN_V || s < HSV_MIN_S || (v > HSV_MAX_V_WHITE && s < 60)) {
      res.backgroundPixels++;
      continue;
    }

    if (h >= HEALTHY_H_MIN && h <= HEALTHY_H_MAX) {
      res.healthyPixels++;
    } else if (h >= DISEASE_H_MIN && h <= DISEASE_H_MAX) {
      res.diseasedPixels++;
    } else {
      res.backgroundPixels++;
    }
  }

  uint32_t leafPixels = res.healthyPixels + res.diseasedPixels;
  uint32_t minRequired = static_cast<uint32_t>(res.totalPixels * MIN_LEAF_COVERAGE_RATIO);

  if (leafPixels < minRequired || leafPixels == 0) {
    res.affectedPercent = 0.0f;
    res.status = "No Leaf Detected";
  } else {
    res.affectedPercent = (static_cast<float>(res.diseasedPixels) * 100.0f) / static_cast<float>(leafPixels);
    res.status = (res.affectedPercent >= DISEASE_THRESHOLD_PERCENT)
                     ? "Disease Symptoms Detected"
                     : "Healthy";
  }

  return res;
}

