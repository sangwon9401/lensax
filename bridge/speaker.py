"""음성 출력. PC에 연결된 블루투스/골전도 이어폰으로 나간다.

오프라인 TTS(pyttsx3: Windows SAPI5 / macOS NSSpeech / Linux espeak)를 쓰고,
없으면 화면 출력으로 대신한다. 말하는 동안 다음 요청을 막지 않도록 별도 스레드에서 처리한다.
"""
from __future__ import annotations

import logging
import queue
import threading

log = logging.getLogger(__name__)


class Speaker:
    def __init__(self, enabled: bool = True, rate: int = 190):
        self.q: queue.Queue[str] = queue.Queue()
        self.spoken: list[str] = []  # 테스트/상태 페이지용 기록
        self.enabled = enabled
        self.rate = rate
        threading.Thread(target=self._run, daemon=True).start()

    def say(self, text: str) -> None:
        text = (text or "").strip()
        if text:
            self.spoken.append(text)
            self.spoken[:] = self.spoken[-50:]
            self.q.put(text)

    def _run(self) -> None:
        engine = None
        if self.enabled:
            try:
                import pyttsx3

                engine = pyttsx3.init()
                engine.setProperty("rate", self.rate)
                for v in engine.getProperty("voices"):
                    if "ko" in (str(getattr(v, "languages", "")) + v.id + v.name).lower():
                        engine.setProperty("voice", v.id)
                        break
            except Exception as e:
                log.warning("TTS 사용 불가, 텍스트로만 출력합니다: %s", e)
                engine = None
        while True:
            text = self.q.get()
            print(f"🔊 {text}", flush=True)
            if engine:
                try:
                    engine.say(text)
                    engine.runAndWait()
                except Exception as e:
                    log.warning("TTS 실패: %s", e)
