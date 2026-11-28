# 아키텍처

## 전체 그림

```
 ┌──────────── 사내 폐쇄망 ────────────────────────────────────────────┐
 │                                                                      │
 │  [AI 글래스] ──BLE/Wi-Fi── [PC 또는 폰 앱] ──┐                        │
 │   카메라·마이크·스피커·HUD     (v0: 브라우저)  │  HTTPS / WebSocket     │
 │                                              ▼                        │
 │                                   ┌───────────────────┐               │
 │                                   │   LENSAX Hub      │               │
 │                                   │  브리핑·알림·회의  │               │
 │                                   │  문서검색·프로필   │               │
 │                                   └─┬──────┬──────┬───┘               │
 │                     ┌───────────────┘      │      └──────────────┐    │
 │                     ▼                      ▼                     ▼    │
 │             [SLM 서버]              [STT 서버]          [커넥터]       │
 │         Ollama/llama.cpp/vLLM      whisper 계열     메일·JIRA·캘린더   │
 │                                                      메신저·문서저장소 │
 └──────────────────────────────────────────────────────────────────────┘
```

## 설계 원칙

1. **안경은 얇게, 허브는 두껍게.** 안경은 입력(음성/영상)과 출력(HUD/음성)만 담당한다.
   배터리, 발열, 무게 때문에 모델 추론은 허브(사내 GPU 서버)에서 한다.
2. **SLM에게는 쉬운 일만.** 정렬, 필터, 우선순위, 권한 체크 같은 구조적인 일은 코드가 하고
   모델에는 "짧게 말로 정리하기", "초안 쓰기"만 맡긴다. 그래서 3B~8B급 모델로도 충분히 쓸 만하다.
3. **모델이 죽어도 안경은 동작한다.** 모든 LLM 호출에는 규칙 기반 fallback이 있다.
4. **부서 = 프로필.** 프롬프트, 문서 접근 범위, 브리핑 관점을 YAML 하나로 정의한다.
   권한 밖 문서는 검색 단계에서 아예 제외된다 (모델에게 "보지 마"라고 부탁하는 방식이 아님).
5. **교체 가능한 부품.** LLM은 OpenAI 호환 API, 검색은 `search()` 인터페이스, 사내 시스템은 `Connector` 인터페이스로 분리했다.

## 주요 흐름

**출근 (안경 착용)**
WebSocket 연결 → `GET /api/briefing/{user}` → 커넥터에서 항목 수집 → 코드로 우선순위 정리 → SLM이 3문장 요약 → HUD + TTS

**알림**
`Notifier`가 주기적으로 커넥터를 확인 → 회의 N분 전 리마인더, 새 항목 → 해당 사용자의 WebSocket으로 전송

**회의**
`POST /api/meetings` → 발화마다 `segments` 추가 → 발화로 문서 검색, 점수가 높으면 참고 카드 푸시 →
종료 시 SLM이 회의록 작성 (fallback: 키워드 기반 결정/액션 추출) → `data/minutes/`에 저장

## API 요약

| Method | Path | 설명 |
|---|---|---|
| GET | `/api/health` | LLM/STT/문서 상태 |
| GET | `/api/users` | 사용자 목록 |
| GET | `/api/briefing/{user_id}` | 아침 브리핑 |
| GET | `/api/items/{user_id}?kind=` | 커넥터 항목 |
| POST | `/api/ask` | 질문 (`meeting_id` 주면 회의 맥락 포함) |
| POST | `/api/reply-draft` | 답장 초안 |
| POST | `/api/meetings` | 회의 시작 |
| POST | `/api/meetings/{id}/segments` | 발화 추가 → 참고 정보 |
| POST | `/api/meetings/{id}/end` | 회의록 생성 |
| POST | `/api/stt` | 음성 → 텍스트 (faster-whisper 필요) |
| POST | `/api/demo/inject` | 데모: 새 메일/메시지 주입 |
| WS | `/ws/{user_id}` | 실시간 알림 |

## 폐쇄망 배포 시 고려사항

- **패키지 반입:** 인터넷 되는 곳에서 `pip download -r requirements.txt -d wheels/` 후 반입해서 `pip install --no-index -f wheels/`로 설치
- **모델 반입:** GGUF/safetensors 파일을 반입한 뒤 Ollama(`ollama create`)나 llama.cpp로 서빙
- **모델 후보 (한국어):** Qwen 계열, EXAONE 계열, Gemma 계열 등 3B~8B. **상업적 사용 라이선스는 모델마다 다르니 반드시 확인**
- **인증:** v0에는 인증이 없다. 실제 도입 시 사내 SSO/AD 연동과 기기 인증서가 필요하다
- **로그/감사:** 누가 어떤 문서를 조회했는지 감사 로그가 필요하다 (보안팀 요구사항)
- **회의 녹음 동의:** 회의 기록 시 참석자 고지/동의 절차가 필요하다
