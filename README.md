# LENSAX (렌삭스)

**모든 직원의 시야에 AI를.** 폐쇄망 + 소형 언어모델(SLM) 기반, 전 직원이 함께 쓰는 업무용 AI 글래스

> **LENS + AX(AI Transformation).** 아이언맨 혼자 쓰는 자비스가 아니라, 회사의 모든 직원이 각자의 부서에 맞춘 자비스의 도움을 받는다.

출근해서 안경을 쓰면 오늘 할 일과 회의가 정리되어 보이고, 메일·메신저·JIRA 알림을 받고,
회의에 들어가면 회의록을 기록하면서 필요한 사내 정보를 띄워 준다. 모든 데이터와 모델은 사내망 안에만 있다.

## 지금 상태 (v0, naive 프로토타입)

실제 안경 하드웨어 없이 **브라우저 시뮬레이터**로 전체 흐름을 검증하는 단계입니다.

| 기능 | 상태 | 설명 |
|---|---|---|
| 아침 브리핑 | ✅ | 회의/JIRA/회신 필요 항목을 모아 우선순위 정리 + 음성 요약 |
| 실시간 알림 | ✅ | 회의 N분 전 리마인더, 새 메일/메시지/JIRA (WebSocket) |
| 사내 문서 Q&A | ✅ | 부서별 접근 범위가 적용된 문서 검색(BM25) + 출처 표시 |
| 답장 초안 | ✅ | 받은 메일/메시지 + 관련 사내 문서로 초안 생성 |
| 회의 모드 | ✅ | 발화 기록, 관련 문서 자동 추천, 종료 시 회의록(결정/액션) |
| 부서별 프로필 | ✅ | `profiles/*.yaml`: 프롬프트, 문서 범위, 브리핑 관점 |
| 음성 인식(STT) | ⚙️ 선택 | `faster-whisper` 설치 시 누르고 말하기 |
| 사진 보고 답하기 | ✅ | `POST /api/look`: 안경 카메라 사진 + 질문 → 로컬 비전 모델 |
| 안경 펌웨어 | 🧪 v0 | XIAO ESP32-S3 Sense: 버튼으로 촬영/음성 질문 → [하드웨어 가이드](docs/HARDWARE.md) |
| 자리 PC 브릿지 | ✅ | 안경 ↔ 허브 중계, 이어폰 음성 출력, 실시간 알림 읽어 주기 |
| 실제 사내 시스템 연동 | ⏳ | 현재는 `data/mock/*.json` 목 데이터 |

## 빠른 시작

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn hub.main:app --reload --port 8000
```

브라우저에서 http://localhost:8000 을 열고 사용자를 고른 뒤 **안경 착용 (출근)** 을 누르세요.

기본값은 `mock` 모드라서 모델 없이도 동작합니다(규칙 기반 응답).

### 로컬 SLM 연결

OpenAI 호환 API를 제공하는 사내 모델 서버라면 무엇이든 붙일 수 있습니다 (Ollama, llama.cpp `llama-server`, vLLM).

```bash
# 예: Ollama
ollama pull qwen2.5:7b
export LENSAX_LLM_MODE=openai
export LENSAX_LLM_BASE_URL=http://localhost:11434/v1
export LENSAX_LLM_MODEL=qwen2.5:7b
uvicorn hub.main:app --port 8000
```

모델 서버가 응답하지 않으면 자동으로 규칙 기반 응답으로 대체되므로, 글래스는 계속 동작합니다.

### 테스트

```bash
pytest -q
```

## 웹캠으로 먼저 써 보기 (보드 없이)

XIAO 보드가 없어도 **PC 웹캠과 마이크를 안경 대신** 쓸 수 있습니다.

1. 허브 실행 후 http://localhost:8000 열기 → **안경 착용 (출근)**
2. 오른쪽 패널의 **카메라** 체크 (웹캠 권한 허용)
3. 사용 방법
   - **P** 또는 **📷 이거 뭐야**: 웹캠 화면을 찍어서 설명 듣기
   - 질문 입력: "이 문서에 적힌 내용 맞아?"처럼 보이는 것을 물으면 사진을 보고, "오늘 회의 몇 시야?"처럼 물으면 사내 문서와 일정에서 답함
   - **스페이스를 누른 채 말하기**: 음성 질문 (허브에 `faster-whisper` 설치 필요)

웹캠을 노트북 화면 위에 두고 책상 위 문서를 비추면, 안경으로 문서를 보는 것과 비슷하게 테스트할 수 있습니다.

## 안경 만들기

👉 **[docs/HARDWARE.md](docs/HARDWARE.md)**: 구매 목록, 조립, 펌웨어 업로드, 전체 연결 테스트

## 구조

```
firmware/lensax-glass/  안경 펌웨어 (PlatformIO, XIAO ESP32-S3 Sense)
bridge/              자리 PC용 브릿지 (안경 ↔ 허브, 음성 출력)
tools/fake_glass.py  하드웨어 없이 브릿지 테스트
hub/                 중앙 허브 서버 (사내 서버 1대에서 실행)
  main.py            API + WebSocket + 시뮬레이터 정적 파일 제공
  assistant.py       브리핑 / 질의응답 / 답장 초안
  meeting.py         회의 모드 (기록, 실시간 참고 정보, 회의록)
  notifier.py        글래스로 실시간 알림 전송
  rag.py             사내 문서 검색 (BM25, 한글 2-gram)
  llm.py             OpenAI 호환 로컬 LLM 클라이언트 (+ mock)
  connectors/        메일/JIRA/캘린더/메신저 커넥터 (현재 mock)
  profiles.py        부서별 프로필 로더
profiles/            부서별 설정 (default, dev, sales)
data/                사용자, 목 데이터, 사내 문서(scope별 폴더)
web/                 글래스 시뮬레이터 (HUD)
docs/                아키텍처, 로드맵
```

자세한 설계는 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)를 보세요.

## 부서 추가하기

1. `profiles/<부서>.yaml` 작성 (`extends: default`)
2. `data/docs/<부서>/` 폴더에 그 부서만 볼 문서 넣기
3. `data/users.yaml`에서 사용자의 `department` 지정
