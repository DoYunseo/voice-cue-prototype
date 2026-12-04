"""macOS 내장 say (Yuna). 무료·오프라인 기준선이자 파이프라인 점검용. [[slnc ms]] 로 휴지를 정확히 넣을 수 있어요."""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from ..audio import read_wav
from ..cues import Cues, Segment
from .base import Provider, Request


class MacSay(Provider):
    name = "macos_say"
    native = frozenset({"pause", "rate"})

    def check(self):
        if sys.platform != "darwin":
            return "macOS 에서만 돼요"
        voices = subprocess.run(["say", "-v", "?"], capture_output=True, text=True).stdout
        v = self.cfg.get("voice", "Yuna")
        return None if any(line.split()[0] == v for line in voices.splitlines() if line.strip()) else f"say 음성 {v} 가 없어요"

    def identity(self):
        return {"provider": self.name, "voice": self.cfg.get("voice", "Yuna")}

    def build(self, segs: list[Segment], cues: Cues, take: int, chunk: tuple[int, int] = (0, 1)) -> Request:
        text = " ".join(f"[[slnc {s.ms}]]" if s.is_pause else s.text for s in segs)
        return Request(text=text, params={"rate_wpm": round(self.cfg.get("rate_wpm", 180) * cues.rate)})

    def synthesize(self, req: Request):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "o.wav"
            subprocess.run(["say", "-v", self.cfg.get("voice", "Yuna"), "-r", str(req.params["rate_wpm"]),
                            "-o", str(out), "--file-format=WAVE", "--data-format=LEI16@24000", req.text], check=True)
            return read_wav(out)
