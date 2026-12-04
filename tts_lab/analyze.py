"""조작 점검(manipulation check)용 음향 측정. Praat(parselmouth) 사용.

측정값 (파일별 acoustics.csv)
  onset_ms            말 시작까지 무음 (응답 지연)
  speech_dur_s        첫 발화 시작 ~ 마지막 발화 끝
  pause_count/total_ms/max_ms  발화 내부 무음 구간 (min_pause_ms 이상)
  syllables           한글 음절 수 (filler 포함)
  speech_rate         음절/초 (휴지 포함)
  articulation_rate   음절/초 (휴지 제외)
  f0_mean_hz, f0_sd_st, f0_range_st   피치 평균, 변동(반음), 범위(5~95 백분위, 반음)
  final_slope_st_s    마지막 400ms 피치 기울기 (반음/초, +면 끝이 올라감)
  intensity_db        평균 강도
summary.csv : 모델 × 조건 × 모드별 평균과, 같은 문장 C0 대비 차이(delta_*)
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from statistics import mean

import numpy as np
import parselmouth
from parselmouth.praat import call

from .synth import out_dir, read_manifest

HANGUL = re.compile(r"[가-힣]")
METRICS = ["onset_ms", "speech_dur_s", "pause_count", "pause_total_ms", "pause_max_ms", "speech_rate",
           "articulation_rate", "f0_mean_hz", "f0_sd_st", "f0_range_st", "final_slope_st_s", "intensity_db"]


def spoken_text(row: dict) -> str:
    if row.get("text_spoken"):
        return row["text_spoken"]
    cues = json.loads(row.get("cues") or "{}")
    return " ".join(filter(None, [cues.get("filler_start"), cues.get("filler_mid"), row.get("text_plain")]))


def measure(path, text: str, min_pause_ms: int = 150, silence_db: float = -25.0) -> dict:
    snd = parselmouth.Sound(str(path))
    tg = call(snd, "To TextGrid (silences)", 100, 0.0, silence_db, min_pause_ms / 1000, 0.05, "silent", "sounding")
    n = int(call(tg, "Get number of intervals", 1))
    iv = [(call(tg, "Get start time of interval", 1, i), call(tg, "Get end time of interval", 1, i),
           call(tg, "Get label of interval", 1, i)) for i in range(1, n + 1)]
    sounding = [(a, b) for a, b, lab in iv if lab == "sounding"]
    if not sounding:
        return {"error": "no speech"}
    on, off = sounding[0][0], sounding[-1][1]
    pauses = [(b - a) * 1000 for a, b, lab in iv if lab == "silent" and a >= on and b <= off]
    phon = sum(b - a for a, b in sounding)
    syl = len(HANGUL.findall(text))

    pitch = snd.to_pitch_ac(pitch_floor=75, pitch_ceiling=500)
    f0 = pitch.selected_array["frequency"]
    t = pitch.xs()
    voiced = f0 > 0
    st = 12 * np.log2(np.where(voiced, f0, 1) / 100.0)
    res = {
        "onset_ms": round(on * 1000), "speech_dur_s": round(off - on, 3),
        "pause_count": len(pauses), "pause_total_ms": round(sum(pauses)), "pause_max_ms": round(max(pauses, default=0)),
        "syllables": syl,
        "speech_rate": round(syl / (off - on), 2) if off > on else None,
        "articulation_rate": round(syl / phon, 2) if phon else None,
        "intensity_db": round(call(snd.to_intensity(), "Get mean", on, off, "energy"), 1),
    }
    if voiced.sum() >= 5:
        v = st[voiced]
        res |= {"f0_mean_hz": round(float(np.mean(f0[voiced])), 1), "f0_sd_st": round(float(np.std(v)), 2),
                "f0_range_st": round(float(np.percentile(v, 95) - np.percentile(v, 5)), 2)}
        last_voiced_t = t[voiced][-1]
        win = voiced & (t >= last_voiced_t - 0.4)
        if win.sum() >= 4:
            res["final_slope_st_s"] = round(float(np.polyfit(t[win], st[win], 1)[0]), 2)
    return res


def analyze(run: str, min_pause_ms: int = 150) -> None:
    rows = read_manifest(run)
    if not rows:
        raise SystemExit(f"out/{run}/manifest.csv 가 없어요. 먼저 synth 를 실행하세요.")
    d = out_dir(run)
    measured = []
    for r in rows:
        m = measure(d / r["file"], spoken_text(r), min_pause_ms=min_pause_ms)
        measured.append({k: r[k] for k in ("file", "provider", "item_id", "condition", "mode", "take")} | m)

    # 같은 모델·문장·모드·테이크의 C0 대비 차이
    base = {(m["provider"], m["item_id"], m["mode"], m["take"]): m for m in measured if m["condition"].startswith("C0")}
    for m in measured:
        b = base.get((m["provider"], m["item_id"], m["mode"], m["take"]))
        for k in METRICS:
            if b and isinstance(m.get(k), (int, float)) and isinstance(b.get(k), (int, float)):
                m[f"delta_{k}"] = round(m[k] - b[k], 3)

    fields = ["file", "provider", "item_id", "condition", "mode", "take", "syllables", "error", *METRICS,
              *[f"delta_{k}" for k in METRICS]]
    with (d / "acoustics.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(measured)

    groups = defaultdict(list)
    for m in measured:
        groups[(m["provider"], m["condition"], m["mode"])].append(m)
    show = ["onset_ms", "pause_total_ms", "speech_rate", "f0_sd_st", "final_slope_st_s"]
    sfields = ["provider", "condition", "mode", "n", *METRICS, *[f"delta_{k}" for k in METRICS]]
    summary = []
    for (p, c, mo), ms in sorted(groups.items()):
        row = {"provider": p, "condition": c, "mode": mo, "n": len(ms)}
        for k in [*METRICS, *[f"delta_{k}" for k in METRICS]]:
            vals = [x[k] for x in ms if isinstance(x.get(k), (int, float))]
            row[k] = round(mean(vals), 2) if vals else None
        summary.append(row)
    with (d / "summary.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=sfields)
        w.writeheader()
        w.writerows(summary)

    print(f"{'provider':<12}{'condition':<17}{'mode':<7}" + "".join(f"{'Δ' + k:>20}" for k in show))
    for s in summary:
        print(f"{s['provider']:<12}{s['condition']:<17}{s['mode']:<7}"
              + "".join(f"{'' if s.get('delta_' + k) is None else s['delta_' + k]:>20}" for k in show))
    print(f"\n저장: {d / 'acoustics.csv'}, {d / 'summary.csv'}")
