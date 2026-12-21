#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>

static const char* WIFI_SSID = "P12.6";
static const char* WIFI_PASS = "chaukhongbiet";
static const char* PC_IP     = "192.168.1.230";
static const uint16_t PC_PORT = 5005;

static const int RXD2_PIN = 16;
static const int TXD2_PIN = 17;
static const uint32_t UART_BAUD = 115200;
static const uint32_t WIFI_RETRY_INTERVAL_MS = 15000;

WiFiUDP udp;
String rxLine;
static uint32_t lastWifiAttemptMs = 0;

void startWifiNonBlocking(bool waitInitial) {
  if (WiFi.status() == WL_CONNECTED) {
    return;
  }
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  lastWifiAttemptMs = millis();

  if (waitInitial) {
    uint32_t startMs = millis();
    while (WiFi.status() != WL_CONNECTED && (millis() - startMs) < 5000) {
      delay(200);
    }
  }
}

void ensureWifiNonBlocking() {
  if (WiFi.status() == WL_CONNECTED) {
    return;
  }
  uint32_t now = millis();
  if ((now - lastWifiAttemptMs) >= WIFI_RETRY_INTERVAL_MS) {
    lastWifiAttemptMs = now;
    WiFi.disconnect(false, false);
    WiFi.begin(WIFI_SSID, WIFI_PASS);
  }
}

void setup() {
  Serial.begin(115200);
  Serial2.begin(UART_BAUD, SERIAL_8N1, RXD2_PIN, TXD2_PIN);

  startWifiNonBlocking(true);
  Serial.println("ESP32 UART-to-UDP ready");
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("ESP32 IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("ESP32 WiFi: connecting in background");
  }
}

void loop() {
  ensureWifiNonBlocking();

  while (Serial2.available() > 0) {
    char c = (char)Serial2.read();
    if (c == '\r') {
      continue;
    }
    if (c == '\n') {
      rxLine.trim();
      if (rxLine.length() > 0) {
        Serial.print("[UART RX] ");
        Serial.println(rxLine);

        if (rxLine.startsWith("{\"test\":\"uart\"")) {
          Serial2.println("ACK");
        }

        if (WiFi.status() == WL_CONNECTED) {
          udp.beginPacket(PC_IP, PC_PORT);
          udp.write((const uint8_t*)rxLine.c_str(), rxLine.length());
          int ok = udp.endPacket();
          Serial.println(ok ? "[UDP TX] OK" : "[UDP TX] FAIL");
        } else {
          Serial.println("[UDP TX] No WiFi");
        }
      }
      rxLine = "";
    } else if (rxLine.length() < 256) {
      rxLine += c;
    } else {
      rxLine = "";
    }
  }
}