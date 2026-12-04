"""Qwen3-TTS CustomVoice (로컬, Apple Silicon MPS). https://github.com/QwenLM/Qwen3-TTS
MPS 동작은 공식 문서가 아니라 커뮤니티 보고 기준이에요. 안 되면 providers.yaml 에서 device: cpu."""
from __future__ import annotations

import os

import numpy as np

# huggingface_hub 가 import 될 때 읽는 설정이라 맨 위에서 정해요
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # Xet 방식 다운로드가 멈추는 문제 회피

from ..cues import Cues, Segment
from .base import Provider, Request

_MODEL = {}  # (모델, 장치) → 로드된 모델. 화자만 다른 목소리 변형은 같은 모델을 같이 써요


def _match(want, options, what):
    """지원 목록과 대소문자를 맞춰요 (모델은 'korean', 'sohee' 처럼 소문자를 써요)"""
    if not options:
        return want
    for o in options:
        if str(o).lower() == str(want).lower():
            return o
    raise SystemExit(f"Qwen3-TTS {what} 목록에 {want!r} 가 없어요: {options}")


class Qwen3TTS(Provider):
    name = "qwen3_tts"
    native = frozenset({"style"})

    def check(self):
        try:
            import qwen_tts  # noqa: F401
        except ImportError:
            return "pip install -r requirements-local.txt 가 필요해요 (qwen-tts)"
        return None

    def identity(self):
        c = self.cfg
        return {"provider": self.name, "model": c.get("model"), "speaker": c.get("speaker")}

    def _model(self):
        key = (self.cfg.get("model"), self.cfg.get("device"))
        if key not in _MODEL:
            os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
            import torch
            from huggingface_hub import snapshot_download
            from qwen_tts import Qwen3TTSModel
            # 공개 모델이라 토큰 없이 받아요 (저장된 HF 토큰이 만료돼 있으면 공개 모델도 거절되는 문제 회피)
            path = snapshot_download(self.cfg["model"], token=None if self.cfg.get("use_hf_token") else False)
            dtype = getattr(torch, self.cfg.get("dtype", "float16"))
            m = Qwen3TTSModel.from_pretrained(path, device_map=self.cfg.get("device", "mps"), dtype=dtype)
            _MODEL[key] = m
        return _MODEL[key]

    def build(self, segs: list[Segment], cues: Cues, take: int, chunk: tuple[int, int] = (0, 1)) -> Request:
        text = " ".join(s.text for s in segs if not s.is_pause)
        instruct = self.style(cues) or self.cfg.get("base_instruct", "")
        return Request(text=text, params={"instruct": instruct, "seed": 1234 + take})

    def synthesize(self, req: Request):
        """생성형 TTS 는 가끔 말을 끝내지 못하고 길게 이어가요. 음절 수에 비해 너무 길면 다른 시드로 다시 만들어요."""
        import re

        import torch

        from ..audio import trim
        model = self._model()
        lang = _match(self.cfg.get("language", "Korean"), model.get_supported_languages(), "언어")
        speaker = _match(self.cfg.get("speaker", "Sohee"), model.get_supported_speakers(), "화자")
        syl = len(re.findall(r"[가-힣]", req.text)) or len(req.text.split())
        limit = syl * 0.32 + 1.2  # 초. 한국어 보통 속도 약 5~7음절/초 + 여유
        best = None
        for k in range(3):
            torch.manual_seed(req.params["seed"] + 1000 * k)
            wavs, sr = model.generate_custom_voice(
                text=req.text, language=lang, speaker=speaker, instruct=req.params["instruct"] or None)
            x = np.asarray(wavs[0], dtype=np.float32)
            d = len(trim(x, int(sr))) / sr
            if best is None or d < best[0]:
                best = (d, x, int(sr))
            if d <= limit:
                break
            print(f"    Qwen3 길이 이상 {d:.1f}s > {limit:.1f}s → 다시 생성 ({k + 1}/3): {req.text}")
        return best[1], best[2]
