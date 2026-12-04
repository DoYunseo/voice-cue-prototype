"""Supertonic 3 (Supertone, 로컬 CPU · ONNX). 한국어 lang="ko", 프리셋 목소리 M1~M5 / F1~F5.

저장소는 2026년에 보관(archive) 처리돼 업데이트가 없어요. 모델: supertone-oss-archive/supertonic-3 (OpenRAIL-M).
표현 태그: <breath>, <sigh>, <laugh> 등 (공식 문서는 10개라고만 하고 전체 목록은 공개 안 됨).
"""
from __future__ import annotations

import numpy as np

from ..cues import ROOT, Cues, Segment
from .base import Provider, Request

_TTS = {}


class Supertonic(Provider):
    name = "supertonic"
    native = frozenset({"rate", "style"})

    def _dir(self):
        return ROOT / self.cfg.get("model_dir", "models/supertonic-3")

    def check(self):
        try:
            import supertonic  # noqa: F401
        except ImportError:
            return "pip install -r requirements-local.txt 가 필요해요 (supertonic)"
        if not (self._dir() / "onnx").exists():
            return f"모델이 없어요: {self._dir()} (README 의 Supertonic 설치 참고)"
        return None

    def identity(self):
        c = self.cfg
        return {"provider": self.name, "model": "supertonic-3", "voice": c.get("voice", "F1"), "steps": c.get("total_steps", 8)}

    def _tts(self):
        key = str(self._dir())
        if key not in _TTS:
            from supertonic import TTS
            _TTS[key] = TTS(model_dir=self._dir(), auto_download=False)
        return _TTS[key]

    def build(self, segs: list[Segment], cues: Cues, take: int, chunk: tuple[int, int] = (0, 1)) -> Request:
        style = self.style(cues) or {}
        parts, i, n = [], chunk[0], chunk[1]
        texts = [s.text for s in segs if not s.is_pause]
        for j, t in enumerate(texts):
            if j == 1 and style.get("mid"):
                parts.append(style["mid"])
            parts.append(t)
        text = " ".join(parts)
        if n > 1 and i == n - 1 and style.get("mid"):
            text = f"{style['mid']} {text}"
        if style.get("prefix") and i == 0:
            text = f"{style['prefix']} {text}"
        speed = round(self.cfg.get("base_speed", 1.05) * cues.rate, 3)
        return Request(text=text, params={"speed": speed, "voice": self.cfg.get("voice", "F1"), "take": take})

    def synthesize(self, req: Request):
        tts = self._tts()
        style = tts.get_voice_style(voice_name=req.params["voice"])
        wav, _ = tts.synthesize(req.text, voice_style=style, lang=self.cfg.get("lang", "ko"),
                                speed=req.params["speed"], total_steps=self.cfg.get("total_steps", 8))
        return np.asarray(wav, dtype=np.float32).reshape(-1), int(getattr(tts, "sample_rate", 44100))
