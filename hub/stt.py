"""(선택) 로컬 음성 인식. faster-whisper가 설치되어 있으면 사용한다.

폐쇄망에서는 모델 파일을 미리 반입해서 JARVIS_STT_MODEL에 로컬 경로를 지정한다.
"""
from __future__ import annotations

import tempfile

_model = None


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def transcribe(audio: bytes, model_name: str, suffix: str = ".webm") -> str:
    global _model
    from faster_whisper import WhisperModel

    if _model is None:
        _model = WhisperModel(model_name, device="auto", compute_type="int8")
    with tempfile.NamedTemporaryFile(suffix=suffix) as f:
        f.write(audio)
        f.flush()
        segments, _ = _model.transcribe(f.name, language="ko", vad_filter=True)
        return " ".join(s.text.strip() for s in segments)
