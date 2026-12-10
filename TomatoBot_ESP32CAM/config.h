#pragma once

// ============================================================================
// Wi-Fi Settings
// 1) Smartphone Hotspot Mode (Recommended when sending images to Laptop):
//    Put your phone's hotspot name and password below.
// 2) Fallback Access Point Mode:
//    If WIFI_STA_SSID is empty "" or fails to connect, ESP32-CAM starts its own AP.
// ============================================================================
#define WIFI_STA_SSID ""          // e.g. "GianHotspot"
#define WIFI_STA_PASS ""          // e.g. "hotspotpass123"

// Laptop Python Server URL (on the same Smartphone Hotspot)
// Used if you want the ESP32-CAM to push photos directly to the laptop
#define LAPTOP_UPLOAD_URL "http://192.168.43.100:37567/upload_from_esp"

#define WIFI_AP_SSID "TomatoBot-ESP32CAM"
#define WIFI_AP_PASS "12345678"  // Minimum 8 characters for WPA2

// ============================================================================
// L298N Motor Driver Pins
// NOTE: Verify these GPIO numbers against your Makerlab MLE05416 carrier
// board silkscreen/manual. GPIOs 12, 13, 14, 15 are free on AI-Thinker
// ESP32-CAM when the SD card slot is not used.
// ============================================================================
#define MOTOR_IN1 12  // Left motors forward
#define MOTOR_IN2 13  // Left motors backward
#define MOTOR_IN3 14  // Right motors forward
#define MOTOR_IN4 15  // Right motors backward

// Optional onboard Flash LED (GPIO 4 on AI-Thinker ESP32-CAM)
#define FLASH_LED_PIN 4

// ============================================================================
// Leaf Disease Detection Thresholds (HSV-based)
// ============================================================================
// Minimum fraction of image pixels that must belong to a leaf (0.0 - 1.0)
#define MIN_LEAF_COVERAGE_RATIO 0.03f

// Percentage of symptomatic pixels above which the plant is flagged diseased
#define DISEASE_THRESHOLD_PERCENT 5.0f

// HSV Ranges (H: 0..360, S: 0..255, V: 0..255)
// Background rejection
#define HSV_MIN_S 40
#define HSV_MIN_V 35
#define HSV_MAX_V_WHITE 245

// Healthy green leaf hue range (includes sunlit yellow-green leaves)
#define HEALTHY_H_MIN 52
#define HEALTHY_H_MAX 165

// Symptomatic (chlorosis / yellowing / brown spots) hue range
#define DISEASE_H_MIN 8
#define DISEASE_H_MAX 51

// ============================================================================
// AI-Thinker ESP32-CAM Pinout (Do not change unless using a different board)
// ============================================================================
#define PWDN_GPIO_NUM  32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM   0
#define SIOD_GPIO_NUM  26
#define SIOC_GPIO_NUM  27

#define Y9_GPIO_NUM    35
#define Y8_GPIO_NUM    34
#define Y7_GPIO_NUM    39
#define Y6_GPIO_NUM    36
#define Y5_GPIO_NUM    21
#define Y4_GPIO_NUM    19
#define Y3_GPIO_NUM    18
#define Y2_GPIO_NUM     5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM  23
#define PCLK_GPIO_NUM  22

