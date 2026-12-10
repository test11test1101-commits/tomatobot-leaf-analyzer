#include <WiFi.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include "esp_camera.h"
#include "soc/soc.h"
#include "soc/rtc_cntl_reg.h"

#include "config.h"
#include "web_ui.h"

WebServer server(80);

// ============================================================================
// Motor Control Helpers (L298N)
// ============================================================================
void setupMotors() {
  pinMode(MOTOR_IN1, OUTPUT);
  pinMode(MOTOR_IN2, OUTPUT);
  pinMode(MOTOR_IN3, OUTPUT);
  pinMode(MOTOR_IN4, OUTPUT);
  digitalWrite(MOTOR_IN1, LOW);
  digitalWrite(MOTOR_IN2, LOW);
  digitalWrite(MOTOR_IN3, LOW);
  digitalWrite(MOTOR_IN4, LOW);
}

void setMotors(bool in1, bool in2, bool in3, bool in4) {
  digitalWrite(MOTOR_IN1, in1);
  digitalWrite(MOTOR_IN2, in2);
  digitalWrite(MOTOR_IN3, in3);
  digitalWrite(MOTOR_IN4, in4);
}

void handleMove() {
  String dir = server.hasArg("dir") ? server.arg("dir") : "S";
  if (dir == "F") {
    setMotors(HIGH, LOW, HIGH, LOW);
  } else if (dir == "B") {
    setMotors(LOW, HIGH, LOW, HIGH);
  } else if (dir == "L") {
    setMotors(LOW, HIGH, HIGH, LOW);
  } else if (dir == "R") {
    setMotors(HIGH, LOW, LOW, HIGH);
  } else {
    setMotors(LOW, LOW, LOW, LOW);
  }
  server.send(200, "text/plain", "OK");
}

// ============================================================================
// Camera Setup (RGB565 at QVGA for fast on-device pixel analysis)
// ============================================================================
bool setupCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = FRAMESIZE_VGA;  // 640x480 for crisp OpenCV analysis
  config.jpeg_quality = 12;
  config.fb_count = 1;
  config.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Camera init failed with error 0x%x\n", err);
    return false;
  }
  return true;
}

// ============================================================================
// HTTP Handlers
// ============================================================================
void handleRoot() {
  server.send_P(200, "text/html", INDEX_HTML);
}

void handleCapture() {
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    server.send(500, "text/plain", "Camera capture failed");
    return;
  }

  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.sendHeader("Cache-Control", "no-store");
  server.send_P(200, "image/jpeg", reinterpret_cast<const char*>(fb->buf), fb->len);
  esp_camera_fb_return(fb);
}

void handlePushToLaptop() {
  if (WiFi.status() != WL_CONNECTED) {
    server.send(503, "text/plain", "Not connected to hotspot");
    return;
  }
  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    server.send(500, "text/plain", "Camera capture failed");
    return;
  }

  HTTPClient http;
  http.begin(LAPTOP_UPLOAD_URL);
  http.addHeader("Content-Type", "image/jpeg");
  int code = http.POST(fb->buf, fb->len);
  String resp = http.getString();
  http.end();
  esp_camera_fb_return(fb);

  server.sendHeader("Access-Control-Allow-Origin", "*");
  server.send(code > 0 ? code : 500, "application/json", resp);
}

// ============================================================================
// Setup & Loop
// ============================================================================
void setup() {
  WRITE_PERI_REG(RTC_CNTL_BROWN_OUT_REG, 0);  // Prevent brownout resets during motor/Wi-Fi peaks
  Serial.begin(115200);

  setupMotors();
  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);

  if (!setupCamera()) {
    Serial.println("Halting: Camera failed to initialize.");
    return;
  }

  bool connectedToHotspot = false;
  if (strlen(WIFI_STA_SSID) > 0) {
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_STA_SSID, WIFI_STA_PASS);
    Serial.print("Connecting to Smartphone Hotspot: ");
    Serial.println(WIFI_STA_SSID);

    unsigned long startMs = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - startMs < 10000) {
      delay(400);
      Serial.print(".");
    }
    Serial.println();

    if (WiFi.status() == WL_CONNECTED) {
      connectedToHotspot = true;
      Serial.print("Connected! ESP32-CAM IP: http://");
      Serial.println(WiFi.localIP());
    } else {
      Serial.println("Hotspot connection timed out. Falling back to AP mode...");
    }
  }

  if (!connectedToHotspot) {
    WiFi.mode(WIFI_AP);
    WiFi.softAP(WIFI_AP_SSID, WIFI_AP_PASS);
    Serial.print("AP Started. Connect to Wi-Fi: ");
    Serial.println(WIFI_AP_SSID);
    Serial.print("Open browser at: http://");
    Serial.println(WiFi.softAPIP());
  }

  server.on("/", HTTP_GET, handleRoot);
  server.on("/move", HTTP_GET, handleMove);
  server.on("/capture", HTTP_GET, handleCapture);
  server.on("/push_to_laptop", HTTP_GET, handlePushToLaptop);
  server.begin();
}

void loop() {
  server.handleClient();
}

