"""Typecast SSFM (ssfm-v30/v31). 문서: https://typecast.ai/docs/api-reference/text-to-speech/text-to-speech
휴지 전용 문법이 일반 TTS 엔드포인트에서 확인되지 않아 휴지는 하네스가 무음으로 이어붙여요."""
from __future__ import annotations

import requests

from ..audio import decode
from ..cues import Cues, Segment
from .base import Provider, Request, env

API = "https://api.typecast.ai"


class Typecast(Provider):
    name = "typecast"
    native = frozenset({"style", "rate", "pitch"})
    paid = True

    def _key(self):
        return env("TYPECAST_API_KEY")

    def check(self):
        if not self._key():
            return ".env 에 TYPECAST_API_KEY 가 없어요"
        if not self.cfg.get("voice_id"):
            return "providers.yaml 의 typecast.voice_id 가 비어 있어요 (python -m tts_lab voices typecast)"
        return None

    def identity(self):
        return {"provider": self.name, "model": self.cfg.get("model"), "voice": self.cfg.get("voice_id")}

    def build(self, segs: list[Segment], cues: Cues, take: int, chunk: tuple[int, int] = (0, 1)) -> Request:
        text = " ".join(s.text for s in segs if not s.is_pause)
        prompt = self.style(cues) or self.cfg.get("default_prompt")
        output = {"volume": 100, "audio_pitch": int(round(cues.pitch_st)),
                  "audio_tempo": round(cues.rate, 3), "audio_format": self.cfg.get("audio_format", "wav")}
        body = {"voice_id": self.cfg["voice_id"], "model": self.cfg.get("model", "ssfm-v30"),
                "language": self.cfg.get("language", "kor"), "output": output}
        if prompt:
            body["prompt"] = prompt
        if take:
            body["_take"] = take  # API 에는 안 보내요. 같은 요청을 여러 번 받을 때 캐시 구분용
        return Request(text=text, params=body)

    def synthesize(self, req: Request):
        body = {k: v for k, v in req.params.items() if not k.startswith("_")}
        r = requests.post(f"{API}/v1/text-to-speech", headers={"X-API-KEY": self._key()},
                          json={"text": req.text, **body}, timeout=120)
        if r.status_code >= 400:
            raise RuntimeError(f"Typecast {r.status_code}: {r.text[:400]}")
        return decode(r.content)

    def list_voices(self):
        r = requests.get(f"{API}/v3/voices", headers={"X-API-KEY": self._key()},
                         params={"model": self.cfg.get("model", "ssfm-v30")}, timeout=60)
        r.raise_for_status()
        data = r.json()
        voices = data if isinstance(data, list) else data.get("voices", data.get("data", []))
        out = []
        for v in voices:
            name = v.get("voice_name")
            if isinstance(name, dict):
                name = name.get("kor") or name.get("eng")
            emos = sorted({e for m in v.get("models") or [] for e in (m.get("emotions") or [])})
            out.append({"id": v.get("voice_id"), "name": name, "gender": v.get("gender"), "age": v.get("age"),
                        "emotions": ",".join(emos)})
        return out
