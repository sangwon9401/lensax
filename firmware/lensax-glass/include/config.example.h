// 이 파일을 config.h 로 복사한 뒤 값을 채우세요. (config.h 는 git에 올라가지 않습니다)
#pragma once

#define WIFI_SSID      "your-wifi"
#define WIFI_PASS      "your-password"

// 자리 PC에서 실행 중인 LENSAX 브릿지 주소
#define BRIDGE_HOST    "192.168.0.10"
#define BRIDGE_PORT    8765

// 안경 고유 ID (자리/사용자별로 다르게)
#define DEVICE_ID      "lensax-001"

// 마이크 증폭 배수 (소리가 작으면 올리기, 1~8)
#define MIC_GAIN       2

// 안경 앞쪽에 외부 촬영 표시 LED를 달았다면 핀 번호, 없으면 -1
#define PRIVACY_LED_PIN -1
