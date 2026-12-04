"""문장 + 조건 → 단서 계획. 모델에 넘기기 전의 모델 독립적 표현."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
MID = "|"


@dataclass(frozen=True)
class Cues:
    lead_ms: int = 0
    filler_start: str | None = None
    pause_start_ms: int = 0
    filler_mid: str | None = None
    pause_mid_ms: int = 0
    rate: float = 1.0
    pitch_st: float = 0.0
    final_rise_st: float = 0.0
    style: str | None = None
    repeat_mid: str | None = None   # "word" | "syllable": "|" 뒤 첫 단어/음절을 텍스트로 반복 (모든 모델)
    repeat_sep: str = ", "
    stutter_mid_ms: int = 0         # "|" 뒤 첫 부분 음성을 이만큼 잘라 한 번 더 붙임 (하네스 후처리)
    stutter_gap_ms: int = 80

    def active(self) -> set[str]:
        """기본값이 아닌 단서 이름 (lead 와 filler 제외: 이 둘은 항상 하네스가 처리해요)."""
        on = set()
        if self.pause_start_ms or self.pause_mid_ms:
            on.add("pause")
        if abs(self.rate - 1) > 1e-6:
            on.add("rate")
        if abs(self.pitch_st) > 1e-6:
            on.add("pitch")
        if abs(self.final_rise_st) > 1e-6:
            on.add("final_rise")
        if self.style:
            on.add("style")
        if self.stutter_mid_ms:
            on.add("stutter")
        return on

    def without(self, names: set[str]) -> "Cues":
        reset = {}
        if "pause" in names:
            reset |= {"pause_start_ms": 0, "pause_mid_ms": 0}
        if "rate" in names:
            reset["rate"] = 1.0
        if "pitch" in names:
            reset["pitch_st"] = 0.0
        if "final_rise" in names:
            reset["final_rise_st"] = 0.0
        if "style" in names:
            reset["style"] = None
        if "stutter" in names:
            reset["stutter_mid_ms"] = 0
        return replace(self, **reset)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Segment:
    """text 또는 silence(ms). 모델은 text 만 읽고, silence 는 모델이 표현하거나 하네스가 무음으로 붙여요."""
    text: str | None = None
    ms: int = 0
    stutter_ms: int = 0  # >0 이면 휴지가 아니라 "다음 조각 앞부분 반복" 표시 (ms 는 반복 뒤 간격)

    @property
    def is_pause(self) -> bool:
        return self.text is None


@dataclass
class Item:
    id: str
    text: str
    meta: dict = field(default_factory=dict)

    @property
    def plain(self) -> str:
        return " ".join(self.text.replace(MID, " ").split())


@dataclass
class Condition:
    id: str
    desc: str
    cues: Cues


def segments(item: Item, cues: Cues) -> list[Segment]:
    """filler 는 텍스트에 붙이고 휴지는 별도 Segment 로. 순서: filler_start, pause_start, 앞부분, filler_mid, pause_mid, 뒷부분."""
    pre, _, post = item.text.partition(MID)
    pre, post = pre.strip(), post.strip()
    has_mid = MID in item.text
    out: list[Segment] = []

    def add_text(t: str | None):
        if not t:
            return
        if out and not out[-1].is_pause:
            out[-1] = Segment(text=f"{out[-1].text} {t}")
        else:
            out.append(Segment(text=t))

    def add_pause(ms: int):
        if ms > 0:
            out.append(Segment(ms=ms))

    add_text(cues.filler_start)
    add_pause(cues.pause_start_ms)
    add_text(pre)
    if has_mid:
        add_text(cues.filler_mid)
        add_pause(cues.pause_mid_ms)
        if cues.repeat_mid and post:
            post = f"{repeated_part(post, cues.repeat_mid)}{cues.repeat_sep}{post}"
        if cues.stutter_mid_ms:
            out.append(Segment(ms=cues.stutter_gap_ms, stutter_ms=cues.stutter_mid_ms))
    add_text(post)
    return out


def repeated_part(text: str, unit: str) -> str:
    """'버섯 크림…' → word: '버섯', syllable: '버'. 끝의 조사·문장부호는 그대로 둬요."""
    word = text.split()[0].strip(",.?!…")
    if unit == "word":
        return word
    if unit == "syllable":
        return word[0]
    raise ValueError(f"repeat_mid 는 word 또는 syllable: {unit}")


def spoken(segs: list[Segment]) -> str:
    return " ".join(s.text for s in segs if not s.is_pause)


def load_items(path: Path | None = None) -> list[Item]:
    data = yaml.safe_load((path or ROOT / "stimuli" / "advice_ko.yaml").read_text(encoding="utf-8"))
    return [Item(id=str(d["id"]), text=d["text"], meta=d.get("meta") or {}) for d in data["items"]]


def load_conditions(path: Path | None = None) -> list[Condition]:
    data = yaml.safe_load((path or ROOT / "config" / "conditions.yaml").read_text(encoding="utf-8"))
    defaults = data.get("defaults") or {}
    names = {f.name for f in fields(Cues)}
    out = []
    for cid, spec in (data.get("conditions") or {}).items():
        spec = dict(spec or {})
        desc = spec.pop("desc", "")
        unknown = set(spec) - names
        if unknown:
            raise ValueError(f"{cid}: 알 수 없는 단서 {sorted(unknown)}")
        out.append(Condition(id=cid, desc=desc, cues=Cues(**{**defaults, **spec})))
    return out


def pick(all_: list, wanted: str | None, attr: str = "id") -> list:
    if not wanted or wanted == "all":
        return all_
    keys = [w.strip() for w in wanted.split(",") if w.strip()]
    chosen = [x for x in all_ if any(getattr(x, attr) == k or getattr(x, attr).startswith(k + "_") for k in keys)]
    missing = [k for k in keys if not any(getattr(x, attr) == k or getattr(x, attr).startswith(k + "_") for x in all_)]
    if missing:
        raise SystemExit(f"찾을 수 없어요: {missing}")
    return chosen
