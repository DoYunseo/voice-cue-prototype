"""python -m tts_lab <명령>

  check                       모델별 준비 상태 (키, 패키지, 음성 ID)
  voices <provider>           ElevenLabs / Typecast 한국어 음성 목록
  synth  --run R --providers P [--items ..] [--conditions ..] [--mode native,post] [--takes N] [--dry-run]
  analyze R                   음향 측정 → acoustics.csv, summary.csv
  browse R                    생성된 음성 둘러보기 (파형·피치·휴지·측정값) → index.html
  listen R [--providers ..]   블라인드 듣기 평가 페이지 → listen.html
  export-app R [필터]         iOS 앱에 넣을 자극 패키지 → ios/VoiceCueLab/Stimuli/R
  serve R [필터]              같은 패키지를 Wi-Fi 로 폰에 보내기 (앱 설정 > Mac에서 받기)
  assistant [--llm mock]      실시간 대화 서버 (질문 → Gemini 답·확신도 → 단서 → TTS). 앱 대화 탭이 접속
  merge --into R --runs A,B    여러 run 을 한 비교 페이지로 (예: Yuna + Qwen3)
  import-remote <폴더> --provider ming_tts|step_audio_editx   GPU 서버 결과를 캐시에 넣기
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import providers as P
from .cues import ROOT, load_conditions, load_items, pick


def cmd_check(_):
    cfg = P.load_config()
    for name in P.names(cfg):
        p = P.get(name, cfg)
        why = p.check()
        kind = "GPU 원격" if getattr(p, "remote", False) else ("유료 API" if p.paid else "로컬 무료")
        print(f"{'OK ' if not why else '-- '} {name:<17} [{kind}]  {why or p.identity()}")


def cmd_voices(a):
    p = P.get(a.provider)
    for v in p.list_voices():
        print("  ".join(f"{k}={v[k]}" for k in v if v[k] not in (None, "", {})))


def cmd_synth(a):
    from . import synth
    from .synth import run_matrix
    synth.CACHE_ONLY = a.cache_only
    cfg = P.load_config()
    provs = []
    for name in a.providers.split(","):
        p = P.get(name.strip(), cfg)
        why = p.check()
        if why and not a.dry_run:
            sys.exit(f"{p.name} 준비 안 됨: {why}")
        provs.append(p)
    items = pick(load_items(Path(a.items_file) if a.items_file else None), a.items)
    conds = pick(load_conditions(Path(a.conditions_file) if a.conditions_file else None), a.conditions)
    modes = [m.strip() for m in a.mode.split(",")]
    if set(modes) - {"native", "post"}:
        sys.exit("--mode 는 native, post 중에서 골라요")
    n = len(provs) * len(items) * len(conds) * len(modes) * a.takes
    paid = [p.name for p in provs if p.paid]
    print(f"{n}개 음성 생성: 모델 {len(provs)} × 문장 {len(items)} × 조건 {len(conds)} × 모드 {len(modes)} × 테이크 {a.takes}")
    if paid and not a.dry_run and not a.yes and n > 30:
        if input(f"유료 API({', '.join(paid)}) 포함 {n}개예요. 진행할까요? [y/N] ").strip().lower() != "y":
            sys.exit("취소했어요. --dry-run 으로 요청 내용을 먼저 볼 수 있어요.")
    run_matrix(a.run, provs, items, conds, modes, a.takes, a.dry_run)


def cmd_analyze(a):
    from .analyze import analyze
    analyze(a.run, min_pause_ms=a.min_pause_ms)


def cmd_listen(a):
    from .listening import build
    build(a.run, a.providers, a.conditions, a.mode, a.title)


def cmd_browse(a):
    from .browse import build
    build(a.run)


def _filters(a):
    return {"providers": a.providers, "conditions": a.conditions, "mode": a.mode, "items": a.items}


def cmd_export_app(a):
    from .app_export import APP_STIMULI, export
    export(a.run, APP_STIMULI / (a.name or a.run), **_filters(a))
    print("Xcode 에서 다시 빌드·실행하면 앱에 들어가요.")


def cmd_serve(a):
    from .app_export import serve
    serve(a.run, a.port, **_filters(a))


def cmd_assistant(a):
    from .assistant import serve
    serve(a.port, a.llm)


def cmd_merge(a):
    """여러 run 을 한 페이지에서 비교하도록 합쳐요. 음성은 복사하지 않고 원래 폴더를 가리켜요."""
    from .synth import merge_rows, out_dir, read_manifest
    items = set(a.items.split(",")) if a.items else None
    provs = set(a.providers.split(",")) if a.providers else None
    rows = []
    for run in a.runs.split(","):
        for r in read_manifest(run):
            if items and r["item_id"] not in items:
                continue
            if provs and r["provider"] not in provs:
                continue
            rows.append({**r, "file": f"../{run}/{r['file']}"})
    if not rows:
        sys.exit("합칠 음성이 없어요.")
    out_dir(a.into).mkdir(parents=True, exist_ok=True)
    print(f"{len(rows)}개 → out/{a.into}/manifest.csv")
    merge_rows(a.into, rows)
    from .browse import build
    build(a.into)


def cmd_import(a):
    src = Path(a.folder)
    dst = ROOT / "out" / "cache" / a.provider
    dst.mkdir(parents=True, exist_ok=True)
    wavs = list(src.glob("*.wav"))
    for w in wavs:
        shutil.copy2(w, dst / w.name)
    print(f"{len(wavs)}개를 {dst} 에 넣었어요. 이제 같은 synth 명령을 다시 실행하면 완성돼요.")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m tts_lab", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(f=cmd_check)
    s = sub.add_parser("voices"); s.add_argument("provider"); s.set_defaults(f=cmd_voices)
    s = sub.add_parser("synth")
    s.add_argument("--run", required=True, help="결과 폴더 이름 (out/<run>)")
    s.add_argument("--providers", required=True, help="쉼표로 구분: macos_say,elevenlabs,gemini,typecast,qwen3_tts,ming_tts,step_audio_editx (+ providers.yaml 의 목소리 변형)")
    s.add_argument("--items", default="all", help="예: m01,m03")
    s.add_argument("--conditions", default="all", help="예: C0,C1 (접두어로 골라요)")
    s.add_argument("--mode", default="native", help="native, post, 또는 native,post")
    s.add_argument("--takes", type=int, default=1, help="같은 조건을 다른 시드로 여러 번 (좋은 것 골라 쓰기용)")
    s.add_argument("--items-file"); s.add_argument("--conditions-file")
    s.add_argument("--dry-run", action="store_true", help="API 호출 없이 보낼 텍스트만 출력")
    s.add_argument("-y", "--yes", action="store_true", help="유료 API 확인 질문 생략")
    s.add_argument("--cache-only", action="store_true", help="새로 생성하지 않고 이미 만든(캐시) 음성만으로 결과 만들기")
    s.set_defaults(f=cmd_synth)
    s = sub.add_parser("analyze"); s.add_argument("run"); s.add_argument("--min-pause-ms", type=int, default=150); s.set_defaults(f=cmd_analyze)
    s = sub.add_parser("listen"); s.add_argument("run")
    s.add_argument("--providers"); s.add_argument("--conditions"); s.add_argument("--mode")
    s.add_argument("--title", default="AI 음성 듣기 평가"); s.set_defaults(f=cmd_listen)
    s = sub.add_parser("browse"); s.add_argument("run"); s.set_defaults(f=cmd_browse)
    for name, fn in (("export-app", cmd_export_app), ("serve", cmd_serve)):
        s = sub.add_parser(name); s.add_argument("run")
        s.add_argument("--providers"); s.add_argument("--conditions"); s.add_argument("--mode"); s.add_argument("--items")
        if name == "export-app":
            s.add_argument("--name", help="앱에 보일 패키지 이름 (기본: run 이름)")
        else:
            s.add_argument("--port", type=int, default=8765)
        s.set_defaults(f=fn)
    s = sub.add_parser("assistant"); s.add_argument("--port", type=int, default=8766)
    s.add_argument("--llm", choices=["gemini", "mock"], help="기본은 config/assistant.yaml"); s.set_defaults(f=cmd_assistant)
    s = sub.add_parser("merge"); s.add_argument("--into", required=True); s.add_argument("--runs", required=True)
    s.add_argument("--items", help="공통 문장만 (예: m01,m03)")
    s.add_argument("--providers", help="이 모델만 (예: qwen3_tts,supertonic)"); s.set_defaults(f=cmd_merge)
    s = sub.add_parser("import-remote"); s.add_argument("folder"); s.add_argument("--provider", required=True); s.set_defaults(f=cmd_import)
    a = ap.parse_args(argv)
    a.f(a)


if __name__ == "__main__":
    main()
