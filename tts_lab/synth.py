"""문장 × 조건 × 모델 → wav + manifest.csv"""
from __future__ import annotations

import csv
import json
import time
from pathlib import Path

import numpy as np

from . import audio
from .cues import ROOT, Condition, Item, Segment, segments, spoken
from .providers import Provider, Request
from .providers.remote import NotGenerated


class Pending(Exception):
    """GPU 서버에서 생성해야 해서 지금은 건너뛰는 음성."""

MANIFEST_FIELDS = [
    "file", "provider", "identity", "item_id", "condition", "mode", "take", "text_plain", "text_spoken",
    "requests", "native_cues", "post_cues", "dropped_cues", "cues", "item_meta",
    "duration_s", "source_lufs", "api_calls", "cache_hits", "synth_seconds", "created",
]


def out_dir(run: str) -> Path:
    return ROOT / "out" / run


CACHE_ONLY = False  # True 면 새로 생성하지 않고 캐시에 있는 것만 써요 (API 한도 소진 시)


def cached_synth(p: Provider, req: Request, stats: dict, dry: bool, jobs: dict | None = None) -> tuple[np.ndarray, int]:
    cache = ROOT / "out" / "cache" / p.name
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"{req.key(p.identity())}.wav"
    if path.exists():
        stats["cache_hits"] += 1
        return audio.read_wav(path)
    stats["new_chars"] += len(req.text)
    if CACHE_ONLY and not dry:
        raise Pending()
    if dry:
        stats["api_calls"] += 1
        return audio.silence(500), audio.TARGET_SR
    t = time.time()
    try:
        x, sr = p.synthesize(req)
    except NotGenerated:
        if jobs is None:
            raise
        jobs[path.stem] = {"key": path.stem, "provider": p.name, "text": req.text, "params": req.params}
        raise Pending()
    stats["synth_seconds"] += time.time() - t
    stats["api_calls"] += 1
    if len(x) < sr * 0.15 or float(np.max(np.abs(x))) < 1e-3:
        # 빈 음성은 캐시에 남기지 않고 실패로 처리해요 (macOS 남자 음성 등에서 확인된 문제)
        raise RuntimeError(f"{p.name}: 빈 음성이 나왔어요 ({len(x) / sr:.2f}s) · '{req.text[:30]}'")
    audio.write_wav(path, x, sr)
    return audio.read_wav(path)  # 저장된 16bit 와 동일하게 맞춰서 캐시 적중 여부와 무관하게 같은 결과


def render(p: Provider, item: Item, cond: Condition, mode: str, take: int, dry: bool = False,
           jobs: dict | None = None) -> tuple[np.ndarray, dict]:
    cues = cond.cues
    active = cues.active()
    native = set(p.native & active) if mode == "native" else set()
    if "style" in native and not p.supports_style(cues.style):
        native.discard("style")  # 이 모델 styles 표에 없는 말투 → 적용 불가
    segs = segments(item, cues)
    # 음성 조각 반복(stutter)은 "|" 에서 조각을 나눠 생성해야 해서, 휴지도 정확한 무음 방식으로 바뀌어요
    splice = any(s.is_pause and not s.stutter_ms for s in segs) and "pause" not in native or "stutter" in active
    if splice:
        native.discard("pause")
    dropped = {"style"} & (active - native)
    post = active - native - dropped
    model_cues = cues.without(active - native)
    stats = {"api_calls": 0, "cache_hits": 0, "synth_seconds": 0.0, "new_chars": 0}
    pending = False
    reqs: list[Request] = []
    sr = audio.TARGET_SR

    def speech(chunk: list[Segment], last: bool, pos: tuple[int, int] = (0, 1)) -> np.ndarray:
        req = p.build(chunk, model_cues, take, pos)
        reqs.append(req)
        nonlocal pending
        try:
            x, s = cached_synth(p, req, stats, dry, jobs)
        except Pending:  # 다른 조각 요청도 모두 모으기 위해 계속 진행
            pending = True
            return audio.silence(10, sr)
        x = audio.trim(audio.resample(x, s), sr)
        if "rate" in post:
            x = audio.change_rate(x, sr, cues.rate)
        if "pitch" in post or ("final_rise" in post and last):
            x = audio.change_pitch(x, sr, cues.pitch_st if "pitch" in post else 0.0,
                                   cues.final_rise_st if ("final_rise" in post and last) else 0.0)
        return x

    if not splice:
        # 한 번에 생성 (휴지는 모델이 표현하거나 아예 없음)
        parts = [speech(segs, last=True)]
    else:
        # 텍스트 조각을 따로 생성하고 정확한 길이의 무음으로 이어붙여요
        parts, stutter = [], None
        text_idx = [i for i, s in enumerate(segs) if not s.is_pause]
        for i, s in enumerate(segs):
            if s.is_pause and s.stutter_ms:
                stutter = s
            elif s.is_pause:
                parts.append(audio.silence(s.ms, sr))
            else:
                x = speech([s], last=(i == text_idx[-1]), pos=(text_idx.index(i), len(text_idx)))
                if stutter:
                    parts += [audio.fragment(x, sr, stutter.stutter_ms), audio.silence(stutter.ms, sr)]
                    stutter = None
                parts.append(x)

    if pending:
        raise Pending()
    x = np.concatenate([audio.silence(cues.lead_ms, sr), *parts, audio.silence(200, sr)])
    x, src_lufs = audio.loudness_normalize(x, sr)
    info = {
        "requests": json.dumps([{"text": r.text, "params": r.params} for r in reqs], ensure_ascii=False),
        "native_cues": ",".join(sorted(native)), "post_cues": ",".join(sorted(post)),
        "dropped_cues": ",".join(sorted(dropped)), "text_spoken": spoken(segs), "cues": json.dumps(cues.to_dict(), ensure_ascii=False),
        "duration_s": round(len(x) / sr, 3), "source_lufs": None if src_lufs is None else round(src_lufs, 2),
        "synth_seconds": round(stats["synth_seconds"], 2), "api_calls": stats["api_calls"], "cache_hits": stats["cache_hits"],
        "new_chars": stats["new_chars"],
    }
    return x, info


def read_manifest(run: str) -> list[dict]:
    path = out_dir(run) / "manifest.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_manifest(run: str, rows: list[dict]) -> Path:
    path = out_dir(run) / "manifest.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(rows, key=lambda r: (r["provider"], r["item_id"], r["condition"], r["mode"], int(r["take"])))
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    return path


def merge_rows(run: str, new: list[dict]) -> Path:
    keep = {r["file"]: r for r in read_manifest(run)}
    keep.update({r["file"]: r for r in new})
    return write_manifest(run, list(keep.values()))


def run_matrix(run: str, providers: list[Provider], items: list[Item], conds: list[Condition],
               modes: list[str], takes: int, dry: bool) -> None:
    adir = out_dir(run) / "audio"
    adir.mkdir(parents=True, exist_ok=True)
    rows, total_chars, failures, pending, remote_jobs = [], 0, [], 0, {}
    jobs = [(p, it, c, m, t) for p in providers for it in items for c in conds for m in modes for t in range(takes)]
    for n, (p, it, c, m, t) in enumerate(jobs, 1):
        fname = f"{p.name}__{it.id}__{c.id}__{m}__t{t}.wav"
        label = f"[{n}/{len(jobs)}] {fname}"
        try:
            x, info = render(p, it, c, m, t, dry=dry, jobs=remote_jobs)
        except Pending:
            pending += 1
            continue
        except Exception as e:  # 한 개 실패해도 나머지는 계속
            failures.append((fname, repr(e)))
            print(f"{label}  실패: {e}")
            continue
        reqs = json.loads(info["requests"])
        total_chars += info.pop("new_chars")
        if dry:
            print(f"{label}\n    → {' / '.join(r['text'] for r in reqs)}   (post: {info['post_cues'] or '-'}, dropped: {info['dropped_cues'] or '-'})")
            continue
        audio.write_wav(adir / fname, x)
        print(f"{label}  {info['duration_s']}s  호출 {info['api_calls']} 캐시 {info['cache_hits']}")
        rows.append({"file": f"audio/{fname}", "provider": p.name, "identity": json.dumps(p.identity(), ensure_ascii=False),
                     "item_id": it.id, "condition": c.id, "mode": m, "take": t, "text_plain": it.plain,
                     "item_meta": json.dumps(it.meta, ensure_ascii=False), "created": time.strftime("%Y-%m-%d %H:%M:%S"), **info})
    if dry:
        print(f"\n[dry-run] 새로 호출할 요청 텍스트 합계 약 {total_chars}자 (유료 API 요금 추정용, 캐시에 있는 건 제외)")
    else:
        path = merge_rows(run, rows)
        print(f"\n저장: {path}  ({len(rows)}개 생성, 실패 {len(failures)}개)")
    for f, e in failures:
        print(f"  실패 {f}: {e}")
    if remote_jobs:
        jdir = ROOT / "out" / "remote_jobs"
        jdir.mkdir(parents=True, exist_ok=True)
        by_p: dict[str, list] = {}
        for j in remote_jobs.values():
            by_p.setdefault(j["provider"], []).append(j)
        for name, js in by_p.items():
            path = jdir / f"{name}.jsonl"
            old = {}
            if path.exists():
                old = {d["key"]: d for d in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if d}
            old.update({j["key"]: j for j in js})
            path.write_text("\n".join(json.dumps(j, ensure_ascii=False) for j in old.values()) + "\n", encoding="utf-8")
            print(f"GPU 생성 대기 {pending}개 음성 → 요청 {len(js)}개를 {path} 에 저장했어요 (remote/README 참고)")
