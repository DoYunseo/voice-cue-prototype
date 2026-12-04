"""Google Gemini TTS (Gemini API 키 사용). 문서: https://aistudio.google.com/docs/speech-generation

api: interactions      → client.interactions.create (2026 년 문서 방식, google-genai>=2.25)
api: generate_content  → client.models.generate_content(response_modalities=["AUDIO"]) (예전 방식)
"""
from __future__ import annotations

import base64

from ..audio import decode
from ..cues import Cues, Segment
from .base import Provider, Request, env


class Gemini(Provider):
    name = "gemini"
    native = frozenset({"pause", "style", "rate"})
    paid = True

    def _client(self):
        from google import genai
        return genai.Client(api_key=env("GEMINI_API_KEY"), http_options={"api_version": "v1beta"})

    def check(self):
        if not env("GEMINI_API_KEY"):
            return ".env 에 GEMINI_API_KEY 가 없어요"
        try:
            import google.genai  # noqa: F401
        except ImportError:
            return "pip install -r requirements-api.txt 가 필요해요 (google-genai)"
        return None

    def identity(self):
        return {"provider": self.name, "api": self.cfg.get("api"), "model": self.cfg.get("model"), "voice": self.cfg.get("voice")}

    def build(self, segs: list[Segment], cues: Cues, take: int, chunk: tuple[int, int] = (0, 1)) -> Request:
        text = self.join(segs)
        style = [self.cfg.get("base_style", "")]
        if abs(cues.rate - 1) > 1e-6:
            style.append((self.cfg.get("rate_style") or {}).get("slow" if cues.rate < 1 else "fast", ""))
        if cues.style:
            style.append(self.style(cues))
        return Request(text=text, params={"style": " ".join(s for s in style if s)})

    def synthesize(self, req: Request):
        client = self._client()
        model, voice = self.cfg.get("model"), self.cfg.get("voice", "Kore")
        if self.cfg.get("api", "interactions") == "interactions":
            it = client.interactions.create(
                model=model,
                input=[{"type": "user_input", "content": [{"type": "text", "text": req.text,
                        "annotations": [{"type": "speech_metadata", "style": req.params["style"]}]}]}],
                response_format={"type": "audio"},
                generation_config={"speech_config": [{"voice": voice}]},
            )
            data = it.output_audio.data
            data = base64.b64decode(data) if isinstance(data, str) else data
            return decode(data) if data[:4] == b"RIFF" else decode(data, "pcm16", pcm_sr=24000)
        from google.genai import types
        resp = client.models.generate_content(
            model=model,
            contents=f"{req.params['style']}\n\n{req.text}",
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)))),
        )
        data = resp.candidates[0].content.parts[0].inline_data.data
        return decode(data, "pcm16", pcm_sr=24000)
