"""환경 변수 기반 설정. 폐쇄망 배포를 고려해 외부 호출 주소는 모두 사내 주소로 지정한다."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Settings:
    # LLM: OpenAI 호환 API (Ollama, llama.cpp server, vLLM 모두 지원)
    llm_mode: str = field(default_factory=lambda: os.getenv("LENSAX_LLM_MODE", "mock"))  # mock | openai
    llm_base_url: str = field(default_factory=lambda: os.getenv("LENSAX_LLM_BASE_URL", "http://localhost:11434/v1"))
    llm_model: str = field(default_factory=lambda: os.getenv("LENSAX_LLM_MODEL", "qwen2.5:3b"))
    # 비전 모델 (사진 이해). 비우면 vision 기능은 텍스트 fallback으로만 동작
    vlm_model: str = field(default_factory=lambda: os.getenv("LENSAX_VLM_MODEL", "qwen2.5vl:3b"))
    llm_timeout: float = field(default_factory=lambda: float(os.getenv("LENSAX_LLM_TIMEOUT", "60")))

    data_dir: Path = field(default_factory=lambda: Path(os.getenv("LENSAX_DATA_DIR", ROOT / "data")))
    profiles_dir: Path = field(default_factory=lambda: Path(os.getenv("LENSAX_PROFILES_DIR", ROOT / "profiles")))

    # 회의 몇 분 전에 알림을 줄지
    meeting_reminder_minutes: int = field(default_factory=lambda: int(os.getenv("LENSAX_MEETING_REMINDER_MIN", "10")))
    notifier_interval_sec: float = field(default_factory=lambda: float(os.getenv("LENSAX_NOTIFIER_INTERVAL", "15")))

    # 선택: faster-whisper 로컬 모델 (STT)
    stt_model: str = field(default_factory=lambda: os.getenv("LENSAX_STT_MODEL", "small"))


settings = Settings()
