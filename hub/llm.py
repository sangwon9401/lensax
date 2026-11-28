"""로컬 SLM 클라이언트.

OpenAI 호환 /v1/chat/completions 엔드포인트를 호출한다.
Ollama, llama.cpp(llama-server), vLLM 모두 이 형식을 지원하므로 폐쇄망 안의 서버를 그대로 쓸 수 있다.
mode=mock 이면 모델 없이도 데모가 돌아가도록 규칙 기반 응답을 돌려준다.
"""
from __future__ import annotations

import base64
import logging

import httpx

from .config import Settings

log = logging.getLogger(__name__)


class LLM:
    def __init__(self, settings: Settings):
        self.s = settings

    @property
    def mode(self) -> str:
        return self.s.llm_mode

    async def chat(self, system: str, user: str, *, max_tokens: int = 400, temperature: float = 0.3,
                   fallback: str | None = None) -> str:
        if self.s.llm_mode != "openai":
            return fallback if fallback is not None else _mock_reply(user)
        payload = {
            "model": self.s.llm_model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(timeout=self.s.llm_timeout) as c:
                r = await c.post(f"{self.s.llm_base_url.rstrip('/')}/chat/completions", json=payload)
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:  # 모델 서버가 죽어도 글래스는 계속 동작해야 한다
            log.warning("LLM 호출 실패: %s", e)
            base = fallback if fallback is not None else _mock_reply(user)
            return f"(로컬 모델 응답 실패, 기본 응답) {base}"

    async def vision(self, system: str, question: str, image: bytes, *, mime: str = "image/jpeg",
                     max_tokens: int = 400, fallback: str | None = None) -> str:
        """사진 + 질문 → 답. OpenAI 호환 image_url(data URI) 형식을 쓴다 (Ollama, vLLM, llama.cpp 지원)."""
        fb = fallback if fallback is not None else f"[mock 모드] 사진({len(image) // 1024}KB)을 받았습니다. 비전 모델을 연결하면 내용을 설명합니다."
        if self.s.llm_mode != "openai" or not self.s.vlm_model:
            return fb
        url = f"data:{mime};base64,{base64.b64encode(image).decode()}"
        payload = {
            "model": self.s.vlm_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": [
                    {"type": "text", "text": question},
                    {"type": "image_url", "image_url": {"url": url}},
                ]},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.2,
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(timeout=self.s.llm_timeout * 2) as c:
                r = await c.post(f"{self.s.llm_base_url.rstrip('/')}/chat/completions", json=payload)
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            log.warning("VLM 호출 실패: %s", e)
            return f"(비전 모델 응답 실패, 기본 응답) {fb}"

    async def health(self) -> dict:
        if self.s.llm_mode != "openai":
            return {"mode": "mock", "ok": True}
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.get(f"{self.s.llm_base_url.rstrip('/')}/models")
                return {"mode": "openai", "ok": r.status_code == 200, "model": self.s.llm_model}
        except Exception as e:
            return {"mode": "openai", "ok": False, "error": str(e)}


def _mock_reply(user: str) -> str:
    first = user.strip().splitlines()[0] if user.strip() else ""
    return f"[mock 모드] 로컬 모델을 연결하면 여기에 답변이 생성됩니다. 요청: {first[:80]}"
