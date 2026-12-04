"""NVIDIA GPU 전용 모델 (Ming-3.0-tts, Step-Audio-EditX).

맥에서는 요청만 만들어서 out/remote_jobs/<provider>.jsonl 로 내보내고,
GPU 서버에서 remote/run_jobs.py 로 <key>.wav 를 만든 뒤 import-remote 로 캐시에 넣어요.
그다음 synth 를 다시 돌리면 다른 모델과 똑같이 후처리·manifest 가 만들어져요.
"""
from __future__ import annotations

from ..cues import Cues, Segment
from .base import Provider, Request


class NotGenerated(Exception):
    pass


class RemoteProvider(Provider):
    remote = True

    def identity(self):
        return {"provider": self.name, **{k: v for k, v in self.cfg.items() if k in ("model", "ref_wav", "ref_text", "language_id")}}

    def check(self):
        from .base import ROOT
        if not self.cfg.get("ref_wav") or not self.cfg.get("ref_text"):
            return f"providers.yaml 의 {self.name}.ref_wav / ref_text (한국어 참조 음성과 그 대본) 가 필요해요"
        if not (ROOT / self.cfg["ref_wav"]).exists():
            return f"참조 음성 파일이 없어요: {self.cfg['ref_wav']}"
        return None

    def synthesize(self, req: Request):
        raise NotGenerated(f"{self.name}: 아직 GPU 에서 생성되지 않은 요청이에요 (synth --export-remote → remote/run_jobs.py → import-remote)")

    def _text_with_tags(self, segs: list[Segment], cues: Cues, chunk: tuple[int, int] = (0, 1)) -> str:
        """위치 태그: prefix 는 첫 조각 앞, mid 는 "|" 뒤 텍스트 앞 (조각으로 나뉜 경우 마지막 조각 앞)."""
        style = self.style(cues) or {}
        i, n = chunk
        if n > 1:
            text = " ".join(s.text for s in segs if not s.is_pause)
            if i == 0 and style.get("prefix"):
                text = f"{style['prefix']} {text}"
            elif i == n - 1 and style.get("mid"):
                text = f"{style['mid']} {text}"
            return text
        parts, text_seen = [], 0
        for s in segs:
            if s.is_pause:
                continue
            if text_seen == 1 and style.get("mid"):
                parts.append(style["mid"])
            parts.append(s.text)
            text_seen += 1
        text = " ".join(parts)
        return f"{style['prefix']} {text}" if style.get("prefix") else text


class MingTTS(RemoteProvider):
    name = "ming_tts"
    native = frozenset({"style"})

    def build(self, segs, cues, take, chunk=(0, 1)):
        return Request(text=self._text_with_tags(segs, cues, chunk),
                       params={"task": "MULTILINGUAL", "language_id": self.cfg.get("language_id", "ko"), "seed": 1234 + take})


class StepAudioEditX(RemoteProvider):
    """참조 음성으로 같은 목소리의 기준 문장을 만든 뒤(clone), 태그가 들어간 문장으로 paralinguistic 편집."""
    name = "step_audio_editx"
    native = frozenset({"style"})

    def build(self, segs, cues, take, chunk=(0, 1)):
        plain = " ".join(s.text for s in segs if not s.is_pause)
        tagged = self._text_with_tags(segs, cues, chunk)
        return Request(text=plain, params={"edit_text": tagged if tagged != plain else None, "take": take})
