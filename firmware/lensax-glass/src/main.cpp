// LENSAX 글래스 펌웨어 v0 (DFRobot DFR1154 / Seeed XIAO ESP32-S3 Sense)
//
// 조작 (보드의 BOOT 버튼 하나로 동작, 납땜 불필요):
//   - 짧게 누르기 : 사진 촬영 → "지금 보고 있는 것" 설명 요청
//   - 길게 누르기 : 누르고 있는 동안 음성 녹음 → 놓으면 사진 1장과 함께 질문 전송
//
// 데이터 흐름: 안경 --Wi-Fi(HTTP)--> 자리 PC의 LENSAX 브릿지 --> 사내 허브
// 개인정보 원칙: 버튼을 누를 때만 촬영/녹음하고, 안경에는 아무것도 저장하지 않는다.

#include <Arduino.h>
#include <HTTPClient.h>
#include <WiFi.h>
#include <driver/i2s.h>
#include <esp_camera.h>

// 사용자 설정: include/config.h (없으면 config.example.h 값으로 빌드)
// 프레임워크에도 config.h 라는 파일이 있어 이름만으로는 구분이 안 되므로,
// 설정값(WIFI_SSID)이 실제로 정의됐는지로 판단한다.
#if __has_include("../include/config.h")
#include "../include/config.h"
#endif
#ifndef WIFI_SSID
#warning "include/config.h 가 없어 config.example.h 값으로 빌드합니다"
#include "../include/config.example.h"
#endif

#include "boards.h" // 보드별 핀 (platformio.ini 의 env 로 선택)

// ---- 동작 파라미터 ----
static const uint32_t SAMPLE_RATE = 16000;
static const uint32_t MAX_RECORD_SEC = 15;
static const uint32_t LONG_PRESS_MS = 350;
static const uint32_t HEARTBEAT_MS = 30000;
static const size_t AUDIO_CHUNK = 1024;

static uint32_t g_seq = 0;
static uint32_t g_lastHeartbeat = 0;

// ------------------------------------------------------------------ LED
static void led(bool on) {
  digitalWrite(USER_LED_PIN, (on != USER_LED_ACTIVE_LOW) ? HIGH : LOW);
  if (PRIVACY_LED_PIN >= 0) digitalWrite(PRIVACY_LED_PIN, on ? HIGH : LOW);
}

static void blink(int times, int ms = 80) {
  for (int i = 0; i < times; i++) {
    led(true);
    delay(ms);
    led(false);
    delay(ms);
  }
}

// ------------------------------------------------------------------ 카메라
static bool initCamera() {
  camera_config_t c = {};
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer = LEDC_TIMER_0;
  c.pin_d0 = CAM_PIN_D0;
  c.pin_d1 = CAM_PIN_D1;
  c.pin_d2 = CAM_PIN_D2;
  c.pin_d3 = CAM_PIN_D3;
  c.pin_d4 = CAM_PIN_D4;
  c.pin_d5 = CAM_PIN_D5;
  c.pin_d6 = CAM_PIN_D6;
  c.pin_d7 = CAM_PIN_D7;
  c.pin_xclk = CAM_PIN_XCLK;
  c.pin_pclk = CAM_PIN_PCLK;
  c.pin_vsync = CAM_PIN_VSYNC;
  c.pin_href = CAM_PIN_HREF;
  c.pin_sccb_sda = CAM_PIN_SDA;
  c.pin_sccb_scl = CAM_PIN_SCL;
  c.pin_pwdn = -1;
  c.pin_reset = -1;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size = FRAMESIZE_SVGA; // 800x600: 문서 글자 읽기와 전송 속도의 절충
  c.jpeg_quality = 12;
  c.fb_count = 1;
  c.fb_location = CAMERA_FB_IN_PSRAM;
  c.grab_mode = CAMERA_GRAB_LATEST;

  esp_err_t err = esp_camera_init(&c);
  if (err != ESP_OK) {
    Serial.printf("[cam] init 실패 0x%x\n", err);
    return false;
  }
  sensor_t *s = esp_camera_sensor_get();
  if (s) {
    Serial.printf("[cam] sensor PID=0x%x\n", s->id.PID);
    if (s->id.PID == OV3660_PID) { // DFR1154: Espressif 예제와 같은 기본 보정
      s->set_vflip(s, 1);
      s->set_brightness(s, 1);
      s->set_saturation(s, -2);
    }
  }
  return true;
}

// 자동 노출이 맞도록 몇 프레임 버리고 마지막 프레임을 쓴다
static camera_fb_t *capturePhoto() {
  for (int i = 0; i < 2; i++) {
    camera_fb_t *fb = esp_camera_fb_get();
    if (fb) esp_camera_fb_return(fb);
  }
  return esp_camera_fb_get();
}

// ------------------------------------------------------------------ 마이크
static bool initMic() {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX | I2S_MODE_PDM);
  cfg.sample_rate = SAMPLE_RATE;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.intr_alloc_flags = 0;
  cfg.dma_buf_count = 8;
  cfg.dma_buf_len = 512;
  cfg.use_apll = false;

  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = I2S_PIN_NO_CHANGE;
  pins.ws_io_num = MIC_CLK_PIN;
  pins.data_out_num = I2S_PIN_NO_CHANGE;
  pins.data_in_num = MIC_DATA_PIN;

  if (i2s_driver_install(I2S_NUM_0, &cfg, 0, nullptr) != ESP_OK) return false;
  if (i2s_set_pin(I2S_NUM_0, &pins) != ESP_OK) return false;
  return true;
}

static void writeWavHeader(uint8_t *h, uint32_t dataBytes) {
  auto le32 = [&](int off, uint32_t v) { for (int i = 0; i < 4; i++) h[off + i] = (v >> (8 * i)) & 0xff; };
  auto le16 = [&](int off, uint16_t v) { h[off] = v & 0xff; h[off + 1] = v >> 8; };
  memcpy(h, "RIFF", 4);
  le32(4, 36 + dataBytes);
  memcpy(h + 8, "WAVEfmt ", 8);
  le32(16, 16);
  le16(20, 1);               // PCM
  le16(22, 1);               // mono
  le32(24, SAMPLE_RATE);
  le32(28, SAMPLE_RATE * 2); // byte rate
  le16(32, 2);               // block align
  le16(34, 16);              // bits
  memcpy(h + 36, "data", 4);
  le32(40, dataBytes);
}

// 버튼을 누르고 있는 동안 녹음한다. 반환된 버퍼(WAV)는 호출자가 free 해야 한다.
static uint8_t *recordWhileHeld(size_t *outLen) {
  const size_t maxData = SAMPLE_RATE * 2 * MAX_RECORD_SEC;
  uint8_t *buf = (uint8_t *)ps_malloc(44 + maxData);
  if (!buf) return nullptr;
  i2s_zero_dma_buffer(I2S_NUM_0);

  size_t len = 0;
  while (digitalRead(BUTTON_PIN) == LOW && len + AUDIO_CHUNK <= maxData) {
    size_t got = 0;
    i2s_read(I2S_NUM_0, buf + 44 + len, AUDIO_CHUNK, &got, portMAX_DELAY);
    int16_t *s = (int16_t *)(buf + 44 + len);
    for (size_t i = 0; i < got / 2; i++) {
      int32_t v = (int32_t)s[i] * MIC_GAIN;
      s[i] = (int16_t)constrain(v, -32768, 32767);
    }
    len += got;
  }
  writeWavHeader(buf, len);
  *outLen = 44 + len;
  return buf;
}

// ------------------------------------------------------------------ 네트워크
static String bridgeUrl(const char *path) {
  return String("http://") + BRIDGE_HOST + ":" + BRIDGE_PORT + path + "?device=" + DEVICE_ID;
}

static void ensureWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("[wifi] 연결 중");
  uint32_t t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000) {
    delay(300);
    Serial.print(".");
  }
  Serial.printf("\n[wifi] %s %s\n", WiFi.status() == WL_CONNECTED ? "연결됨" : "실패",
                WiFi.localIP().toString().c_str());
}

static int post(const String &url, const char *contentType, const uint8_t *data, size_t len) {
  ensureWifi();
  HTTPClient http;
  http.setTimeout(20000);
  http.begin(url);
  http.addHeader("Content-Type", contentType);
  int code = http.POST((uint8_t *)data, len);
  http.end();
  Serial.printf("[http] POST %s (%u bytes) -> %d\n", url.c_str(), (unsigned)len, code);
  return code;
}

static void heartbeat() {
  ensureWifi();
  HTTPClient http;
  http.setTimeout(3000);
  http.begin(bridgeUrl("/glass/hello") + "&rssi=" + WiFi.RSSI() + "&uptime=" + millis() / 1000);
  int code = http.GET();
  http.end();
  if (code != 200) Serial.printf("[hello] 브릿지 응답 없음 (%d)\n", code);
}

// ------------------------------------------------------------------ 동작
static void onTap() {
  uint32_t sid = ++g_seq;
  led(true);
  camera_fb_t *fb = capturePhoto();
  led(false);
  if (!fb) return blink(5);
  int code = post(bridgeUrl("/glass/photo") + "&sid=" + sid + "&mode=describe", "image/jpeg", fb->buf, fb->len);
  esp_camera_fb_return(fb);
  if (code != 200) blink(5);
}

static void onHold() {
  uint32_t sid = ++g_seq;
  led(true); // 녹음 중 표시
  size_t wavLen = 0;
  uint8_t *wav = recordWhileHeld(&wavLen);
  camera_fb_t *fb = capturePhoto(); // 말을 마친 시점에 보고 있는 장면
  led(false);

  if (fb) {
    post(bridgeUrl("/glass/photo") + "&sid=" + sid + "&mode=attach", "image/jpeg", fb->buf, fb->len);
    esp_camera_fb_return(fb);
  }
  if (wav) {
    int code = post(bridgeUrl("/glass/voice") + "&sid=" + sid, "audio/wav", wav, wavLen);
    free(wav);
    if (code != 200) blink(5);
  } else {
    blink(5);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  pinMode(USER_LED_PIN, OUTPUT);
  if (PRIVACY_LED_PIN >= 0) pinMode(PRIVACY_LED_PIN, OUTPUT);
  if (IR_LED_PIN >= 0) { // 적외선 조명은 v0에서 쓰지 않으므로 꺼 둔다
    pinMode(IR_LED_PIN, OUTPUT);
    digitalWrite(IR_LED_PIN, LOW);
  }
  led(false);
  delay(500);

  Serial.println("\n=== LENSAX glass v0 (" BOARD_NAME ") ===");
  bool cam = initCamera();
  bool mic = initMic();
  Serial.printf("[init] camera=%d mic=%d psram=%u\n", cam, mic, (unsigned)ESP.getPsramSize());
  ensureWifi();
  heartbeat();
  blink(cam && mic ? 2 : 6);
}

void loop() {
  if (digitalRead(BUTTON_PIN) == LOW) {
    uint32_t t0 = millis();
    delay(30); // 디바운스
    while (digitalRead(BUTTON_PIN) == LOW && millis() - t0 < LONG_PRESS_MS) delay(5);
    if (digitalRead(BUTTON_PIN) == LOW) {
      onHold();
    } else {
      onTap();
    }
    while (digitalRead(BUTTON_PIN) == LOW) delay(5);
  }

  if (millis() - g_lastHeartbeat > HEARTBEAT_MS) {
    g_lastHeartbeat = millis();
    heartbeat();
  }
  delay(10);
}
