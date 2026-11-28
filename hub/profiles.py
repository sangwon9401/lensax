"""부서별 프로필: 시스템 프롬프트, 접근 가능한 문서 범위, 브리핑 관점."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Profile:
    key: str
    name: str
    system_prompt: str
    doc_scopes: list[str] = field(default_factory=lambda: ["common"])
    briefing_focus: str = ""


def load_profiles(directory: Path) -> dict[str, Profile]:
    raw = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) or {} for p in directory.glob("*.yaml")}
    out: dict[str, Profile] = {}

    def resolve(key: str) -> Profile:
        if key in out:
            return out[key]
        r = raw[key]
        base = resolve(r["extends"]) if r.get("extends") else None
        prompt = r.get("system_prompt") or (base.system_prompt if base else "")
        if r.get("system_prompt_extra"):
            prompt = prompt.rstrip() + "\n" + r["system_prompt_extra"]
        out[key] = Profile(
            key=key,
            name=r.get("name", key),
            system_prompt=prompt,
            doc_scopes=r.get("doc_scopes") or (base.doc_scopes if base else ["common"]),
            briefing_focus=r.get("briefing_focus") or (base.briefing_focus if base else ""),
        )
        return out[key]

    for k in raw:
        resolve(k)
    return out
