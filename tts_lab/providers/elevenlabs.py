"""ElevenLabs (eleven_v4 등). 문서: https://elevenlabs.io/docs/api-reference/text-to-speech/convert"""
from __future__ import annotations

import requests

from ..audio import decode
from ..cues import Cues, Segment
from .base import Provider, Request, env

API = "https://api.elevenlabs.io"


class ElevenLabs(Provider):
    name = "elevenlabs"
    native = frozenset({"pause", "style"})
    paid = True

    def _key(self):
        return env("ELEVENLABS_API_KEY")

    def check(self):
        if not self._key():
            return ".env 에 ELEVENLABS_API_KEY 가 없어요"
        if not self.cfg.get("voice_id"):
            return "providers.yaml 의 elevenlabs.voice_id 가 비어 있어요 (python -m tts_lab voices elevenlabs)"
        return None

    def identity(self):
        c = self.cfg
        return {"provider": self.name, "model": c.get("model_id"), "voice": c.get("voice_id"),
                "settings": c.get("voice_settings"), "format": c.get("output_format")}

    def build(self, segs: list[Segment], cues: Cues, take: int, chunk: tuple[int, int] = (0, 1)) -> Request:
        style = self.style(cues) or {}
        text = self.join(segs, mid_marker=style.get("mid"))
        if style.get("prefix"):
            text = f"{style['prefix']} {text}"
        body = {"model_id": self.cfg.get("model_id", "eleven_v4"),
                "language_code": self.cfg.get("language_code", "ko"),
                "voice_settings": self.cfg.get("voice_settings") or {}}
        if self.cfg.get("seed") is not None:
            body["seed"] = int(self.cfg["seed"]) + take
        return Request(text=text, params=body)

    def synthesize(self, req: Request):
        fmt = self.cfg.get("output_format", "pcm_24000")
        r = requests.post(f"{API}/v1/text-to-speech/{self.cfg['voice_id']}", params={"output_format": fmt},
                          headers={"xi-api-key": self._key(), "Content-Type": "application/json"},
                          json={"text": req.text, **req.params}, timeout=120)
        if r.status_code >= 400:
            raise RuntimeError(f"ElevenLabs {r.status_code}: {r.text[:400]}")
        if fmt.startswith("pcm_"):
            return decode(r.content, "pcm16", pcm_sr=int(fmt.split("_")[1]))
        return decode(r.content)

    def list_voices(self):
        r = requests.get(f"{API}/v2/voices", headers={"xi-api-key": self._key()},
                         params={"language": "ko", "page_size": 100}, timeout=60)
        r.raise_for_status()
        out = []
        for v in r.json().get("voices", []):
            langs = ",".join(sorted({l.get("language", "") for l in v.get("verified_languages") or []}))
            out.append({"id": v["voice_id"], "name": v.get("name"), "category": v.get("category"),
                        "labels": v.get("labels"), "languages": langs, "preview": v.get("preview_url")})
        return out
