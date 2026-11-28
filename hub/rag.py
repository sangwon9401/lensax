"""아주 단순한 사내 문서 검색 (BM25).

임베딩 모델 없이도 동작하도록 한글은 글자 2-gram, 영문/숫자는 단어 단위로 토큰화한다.
나중에 사내 임베딩 모델(bge-m3 등) + 벡터DB로 교체할 수 있도록 search() 인터페이스만 유지하면 된다.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

_WORD = re.compile(r"[A-Za-z0-9_\-]+|[가-힣]+")


def tokenize(text: str) -> list[str]:
    toks: list[str] = []
    for w in _WORD.findall(text.lower()):
        if re.match(r"[가-힣]", w):
            if len(w) == 1:
                toks.append(w)
            toks.extend(w[i:i + 2] for i in range(len(w) - 1))
        elif len(w) > 1:
            toks.append(w)
    return toks


@dataclass
class Chunk:
    doc: str      # 문서 이름 (scope/파일명)
    scope: str
    heading: str
    text: str


@dataclass
class Hit:
    chunk: Chunk
    score: float

    def to_dict(self) -> dict:
        return {"doc": self.chunk.doc, "heading": self.chunk.heading, "text": self.chunk.text, "score": round(self.score, 3)}


def _split(text: str) -> list[tuple[str, str]]:
    """마크다운을 (제목, 본문) 단위로 나눈다."""
    title, heading, buf, out = "", "", [], []
    for line in text.splitlines():
        if line.startswith("#"):
            if buf and "".join(buf).strip():
                out.append((heading or title, "\n".join(buf).strip()))
            buf = []
            h = line.lstrip("#").strip()
            if line.startswith("# "):
                title = heading = h
            else:
                heading = f"{title} > {h}" if title else h
        else:
            buf.append(line)
    if buf and "".join(buf).strip():
        out.append((heading or title, "\n".join(buf).strip()))
    return out


class DocIndex:
    k1 = 1.5
    b = 0.75

    def __init__(self, docs_dir: Path):
        self.docs_dir = docs_dir
        self.chunks: list[Chunk] = []
        self._tf: list[Counter] = []
        self._df: Counter = Counter()
        self._avgdl = 0.0
        self.reload()

    def reload(self) -> None:
        self.chunks, self._tf, self._df = [], [], Counter()
        for p in sorted(self.docs_dir.rglob("*")):
            if p.suffix.lower() not in {".md", ".txt"}:
                continue
            scope = p.relative_to(self.docs_dir).parts[0] if len(p.relative_to(self.docs_dir).parts) > 1 else "common"
            for heading, body in _split(p.read_text(encoding="utf-8")):
                c = Chunk(doc=f"{scope}/{p.stem}", scope=scope, heading=heading, text=body)
                tf = Counter(tokenize(heading + " " + body))
                self.chunks.append(c)
                self._tf.append(tf)
                self._df.update(tf.keys())
        self._avgdl = (sum(sum(t.values()) for t in self._tf) / len(self._tf)) if self._tf else 0.0

    def search(self, query: str, scopes: list[str] | None = None, k: int = 3, min_score: float = 0.0) -> list[Hit]:
        q = tokenize(query)
        if not q or not self.chunks:
            return []
        n = len(self.chunks)
        hits: list[Hit] = []
        for c, tf in zip(self.chunks, self._tf):
            if scopes and c.scope not in scopes:
                continue
            dl = sum(tf.values())
            s = 0.0
            for t in set(q):
                f = tf.get(t)
                if not f:
                    continue
                idf = math.log(1 + (n - self._df[t] + 0.5) / (self._df[t] + 0.5))
                s += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self._avgdl))
            if s > min_score:
                hits.append(Hit(c, s))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:k]


def format_context(hits: list[Hit], max_chars: int = 1800) -> str:
    """SLM은 컨텍스트가 짧으므로 길이를 제한해서 붙인다."""
    parts, total = [], 0
    for h in hits:
        block = f"<{h.chunk.doc} | {h.chunk.heading}>\n{h.chunk.text}"
        if total + len(block) > max_chars:
            block = block[: max(0, max_chars - total)]
        parts.append(block)
        total += len(block)
        if total >= max_chars:
            break
    return "\n\n".join(parts) if parts else "(관련 문서 없음)"
