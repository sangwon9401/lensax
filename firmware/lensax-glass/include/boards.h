// 보드별 핀 배치. platformio.ini 의 환경(env)이 BOARD_* 플래그를 정한다.
//   pio run -e dfr1154               → DFRobot ESP32-S3 AI Camera (DFR1154)
//   pio run -e xiao_esp32s3_sense    → Seeed XIAO ESP32-S3 Sense
#pragma once

#if defined(BOARD_DFR1154)
// ---- DFRobot ESP32-S3 AI Camera (DFR1154) ----
// 출처: DFRobot 상품 페이지/위키의 GPIO 표 (CAM, MIC, Other)
#define BOARD_NAME "DFRobot DFR1154"
static const int BUTTON_PIN = 0;            // BOOT 버튼, 눌리면 LOW
static const int USER_LED_PIN = 3;          // 온보드 LED
static const bool USER_LED_ACTIVE_LOW = false;
static const int IR_LED_PIN = 47;           // 적외선 조명: v0에서는 항상 끔
static const int MIC_CLK_PIN = 38;          // PDM 마이크
static const int MIC_DATA_PIN = 39;

static const int CAM_PIN_XCLK = 5;
static const int CAM_PIN_SDA = 8;
static const int CAM_PIN_SCL = 9;
static const int CAM_PIN_VSYNC = 1;
static const int CAM_PIN_HREF = 2;
static const int CAM_PIN_PCLK = 15;
static const int CAM_PIN_D0 = 16; // Y2
static const int CAM_PIN_D1 = 18; // Y3
static const int CAM_PIN_D2 = 21; // Y4
static const int CAM_PIN_D3 = 17; // Y5
static const int CAM_PIN_D4 = 14; // Y6
static const int CAM_PIN_D5 = 7;  // Y7
static const int CAM_PIN_D6 = 6;  // Y8
static const int CAM_PIN_D7 = 4;  // Y9

#elif defined(BOARD_XIAO_ESP32S3_SENSE)
// ---- Seeed XIAO ESP32-S3 Sense ----
#define BOARD_NAME "Seeed XIAO ESP32-S3 Sense"
static const int BUTTON_PIN = 0;            // BOOT 버튼, 눌리면 LOW
static const int USER_LED_PIN = 21;         // 보드 LED, LOW 일 때 켜짐
static const bool USER_LED_ACTIVE_LOW = true;
static const int IR_LED_PIN = -1;
static const int MIC_CLK_PIN = 42;          // PDM 마이크
static const int MIC_DATA_PIN = 41;

static const int CAM_PIN_XCLK = 10;
static const int CAM_PIN_SDA = 40;
static const int CAM_PIN_SCL = 39;
static const int CAM_PIN_VSYNC = 38;
static const int CAM_PIN_HREF = 47;
static const int CAM_PIN_PCLK = 13;
static const int CAM_PIN_D0 = 15;
static const int CAM_PIN_D1 = 17;
static const int CAM_PIN_D2 = 18;
static const int CAM_PIN_D3 = 16;
static const int CAM_PIN_D4 = 14;
static const int CAM_PIN_D5 = 12;
static const int CAM_PIN_D6 = 11;
static const int CAM_PIN_D7 = 48;

#else
#error "보드를 정해 주세요: pio run -e dfr1154 또는 -e xiao_esp32s3_sense"
#endif
