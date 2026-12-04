"""iOS 앱(VoiceCueLab)용 자극 패키지 만들기와 폰으로 보내기.

export-app R  → ios/VoiceCueLab/Stimuli/<이름>/  (stimuli.json + audio/*.wav). Xcode 로 빌드하면 앱 안에 들어가요.
serve R       → 같은 패키지를 out/<R>/app_package 에 만들고 HTTP 로 열어요. 앱 설정 > "Mac에서 받기" 로 받아요.
"""
from __future__ import annotations

import functools
import http.server
import json
import shutil
import socket
import subprocess
import time
from pathlib import Path

from .browse import collect
from .cues import ROOT
from .synth import out_dir, read_manifest

APP_STIMULI = ROOT / "ios" / "VoiceCueLab" / "Stimuli"
KEEP_METRICS = ["onset_ms", "pause_total_ms", "pause_count", "speech_rate", "articulation_rate",
                "f0_mean_hz", "f0_sd_st", "final_slope_st_s"]


def _chips(cues: dict) -> list[str]:
    o = []
    if cues.get("lead_ms") and cues["lead_ms"] != 300: o.append(f"지연 {cues['lead_ms']}ms")
    if cues.get("filler_start"): o.append(f"앞 “{cues['filler_start']}”")
    if cues.get("pause_start_ms"): o.append(f"filler 뒤 {cues['pause_start_ms']}ms")
    if cues.get("filler_mid"): o.append(f"중간 “{cues['filler_mid']}”")
    if cues.get("pause_mid_ms"): o.append(f"중간 휴지 {cues['pause_mid_ms']}ms")
    if cues.get("repeat_mid"): o.append("단어 반복" if cues["repeat_mid"] == "word" else "음절 반복")
    if cues.get("stutter_mid_ms"): o.append(f"음성 반복 {cues['stutter_mid_ms']}ms")
    if cues.get("rate") not in (None, 1, 1.0): o.append(f"속도 ×{cues['rate']}")
    if cues.get("pitch_st"): o.append(f"피치 {cues['pitch_st']}st")
    if cues.get("final_rise_st"): o.append(f"끝 +{cues['final_rise_st']}st")
    if cues.get("style"): o.append(f"말투 {cues['style']}")
    return o


def _downsample(v: list, n: int) -> list:
    if len(v) <= n:
        return v
    step = len(v) / n
    out = []
    for i in range(n):
        seg = [x for x in v[int(i * step): int((i + 1) * step)] if x is not None]
        out.append(round(max(seg), 3) if seg and isinstance(seg[0], float) and all(isinstance(x, float) for x in seg) else (seg[len(seg) // 2] if seg else None))
    return out


def _filt(rows, key, wanted):
    if not wanted:
        return rows
    keys = [w.strip() for w in wanted.split(",") if w.strip()]
    return [r for r in rows if any(r[key] == k or r[key].startswith(k + "_") for k in keys)]


def export(run: str, dest: Path, providers=None, conditions=None, mode=None, items=None, takes0=True) -> Path:
    rows = read_manifest(run)
    rows = _filt(_filt(_filt(_filt(rows, "provider", providers), "condition", conditions), "mode", mode), "item_id", items)
    if takes0:
        rows = [r for r in rows if r["take"] in ("0", 0)]
    if not rows:
        raise SystemExit("내보낼 음성이 없어요. 필터를 확인하세요.")
    data = collect(run, rows)
    meta = data["meta"]
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "audio").mkdir(parents=True)
    clips = []
    for c in data["clips"]:
        name = Path(c["file"]).name
        shutil.copy2(out_dir(run) / c["file"], dest / "audio" / name)
        clips.append({
            "id": Path(name).stem, "file": f"audio/{name}", "provider": c["provider"], "item": c["item"], "cond": c["cond"],
            "mode": c["mode"], "spoken": c["spoken"], "dur": c["dur"], "lead": c["lead"], "pauses": c["pauses"],
            "env": _downsample(c["env"], 160),
            "f0": c["f0"][::2], "f0_step": 0.04, "f0_t0": c["f0_t0"],
            "native": c["native"], "post": c["post"], "dropped": c["dropped"],
            "metrics": {k: c["m"].get(k) for k in KEEP_METRICS},
            "delta": {k: c["delta"].get(k) for k in KEEP_METRICS} if c["delta"] else None,
        })
    pkg = {
        "run": dest.name, "created": time.strftime("%Y-%m-%d %H:%M"),
        "items": [{"id": i["id"], "text": i["text"], "topic": (i.get("meta") or {}).get("topic"),
                   "correct": (i.get("meta") or {}).get("advice_correct")} for i in meta["items"]],
        "conds": [{"id": c["id"], "desc": c["desc"], "chips": _chips(c["cues"])} for c in meta["conds"]],
        "providers": meta["providers"], "modes": meta["modes"], "clips": clips,
    }
    (dest / "stimuli.json").write_text(json.dumps(pkg, ensure_ascii=False), encoding="utf-8")
    size = sum(f.stat().st_size for f in dest.rglob("*") if f.is_file()) / 2**20
    print(f"패키지: {dest}  ({len(clips)}개 음성, {size:.1f} MB)")
    return dest


def lan_ip() -> str:
    for iface in ("en0", "en1"):
        ip = subprocess.run(["ipconfig", "getifaddr", iface], capture_output=True, text=True).stdout.strip()
        if ip:
            return ip
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def serve(run: str, port: int = 8765, **filters) -> None:
    pkg = export(run, out_dir(run) / "app_package" / run, **filters)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(pkg))
    url = f"http://{lan_ip()}:{port}"
    print(f"\n폰 앱 > 설정 > Mac에서 받기 에 이 주소를 넣으세요:  {url}\n(폰과 맥이 같은 Wi-Fi 여야 해요. 끝내려면 Ctrl+C)")
    with http.server.ThreadingHTTPServer(("0.0.0.0", port), handler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n종료")
