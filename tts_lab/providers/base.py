from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..cues import Cues, Segment

ROOT = Path(__file__).resolve().parents[2]


def env(key: str) -> str | None:
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    return os.environ.get(key) or None


@dataclass
class Request:
    """모델에 실제로 보내는 내용. manifest 에 그대로 기록돼서 나중에 어떤 지시로 만든 음성인지 추적할 수 있어요."""
    text: str
    params: dict = field(default_factory=dict)

    def key(self, identity: dict) -> str:
        blob = json.dumps({"id": identity, "text": self.text, "params": self.params}, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:20]


class Provider:
    name = "base"
    native: frozenset[str] = frozenset()
    paid = False

    def __init__(self, cfg: dict):
        self.cfg = cfg
        if "native" in cfg:
            self.native = frozenset(cfg["native"])

    # --- 하위 클래스가 구현 ---
    def check(self) -> str | None:
        """준비됐으면 None, 아니면 이유."""
        return None

    def identity(self) -> dict:
        return {"provider": self.name}

    def build(self, segs: list[Segment], cues: Cues, take: int, chunk: tuple[int, int] = (0, 1)) -> Request:
        """chunk=(i, n): 휴지를 무음으로 이어붙일 때 문장을 n 조각으로 나눠 생성하며, 그중 i 번째 조각이에요."""
        raise NotImplementedError

    def synthesize(self, req: Request) -> tuple[np.ndarray, int]:
        raise NotImplementedError

    def list_voices(self) -> list[dict]:
        raise SystemExit(f"{self.name}: 음성 목록 기능이 없어요.")

    # --- 공용 도우미 ---
    def supports_style(self, name: str | None) -> bool:
        return bool(name) and name in (self.cfg.get("styles") or {})

    def style(self, cues: Cues):
        if not cues.style:
            return None
        styles = self.cfg.get("styles") or {}
        if cues.style not in styles:
            raise SystemExit(f"{self.name}: providers.yaml 에 styles.{cues.style} 가 없어요.")
        return styles[cues.style]

    def pause_tag(self, ms: int) -> str:
        tags = self.cfg.get("pause_tags") or {}
        return tags.get("long" if ms >= tags.get("long_from_ms", 600) else "short", "…")

    def join(self, segs: list[Segment], mid_marker: str | None = None) -> str:
        """Segment 들을 한 문자열로. 휴지는 pause_tag 로, mid_marker 는 두 번째 텍스트 조각 앞에."""
        parts, text_seen = [], 0
        for s in segs:
            if s.is_pause:
                if not s.stutter_ms:
                    parts.append(self.pause_tag(s.ms))
            else:
                if mid_marker and text_seen == 1:
                    parts.append(mid_marker)
                parts.append(s.text)
                text_seen += 1
        return " ".join(parts)
