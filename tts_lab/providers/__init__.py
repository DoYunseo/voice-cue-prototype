"""모델 어댑터 등록부. 무거운 패키지는 실제로 쓸 때만 import 해요."""
from __future__ import annotations

import importlib
from pathlib import Path

import yaml

from .base import Provider, Request

ROOT = Path(__file__).resolve().parents[2]

REGISTRY = {
    "macos_say": "macos_say:MacSay",
    "elevenlabs": "elevenlabs:ElevenLabs",
    "gemini": "gemini:Gemini",
    "typecast": "typecast:Typecast",
    "qwen3_tts": "qwen3_tts:Qwen3TTS",
    "supertonic": "supertonic:Supertonic",
    "ming_tts": "remote:MingTTS",
    "step_audio_editx": "remote:StepAudioEditX",
}


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config" / "providers.yaml").read_text(encoding="utf-8")) or {}


def names(config: dict | None = None) -> list[str]:
    """기본 모델 + providers.yaml 의 목소리 변형(base: 를 가진 항목)"""
    cfg = config or load_config()
    return list(REGISTRY) + [k for k, v in cfg.items() if isinstance(v, dict) and v.get("base") in REGISTRY and k not in REGISTRY]


def get(name: str, config: dict | None = None) -> Provider:
    cfg = config or load_config()
    entry = cfg.get(name) or {}
    base = name if name in REGISTRY else entry.get("base")
    if base not in REGISTRY:
        raise SystemExit(f"모르는 provider: {name} (가능: {', '.join(names(cfg))})")
    mod, cls = REGISTRY[base].split(":")
    klass = getattr(importlib.import_module(f".{mod}", __name__), cls)
    if base == name:
        return klass(entry)
    p = klass({**(cfg.get(base) or {}), **{k: v for k, v in entry.items() if k != "base"}})
    p.name = name  # 캐시 폴더, manifest, 페이지 열 이름이 이 이름이 돼요
    return p


__all__ = ["Provider", "Request", "REGISTRY", "names", "get", "load_config"]
