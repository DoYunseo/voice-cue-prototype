"""GPU 서버(Linux + NVIDIA)에서 실행: out/remote_jobs/<provider>.jsonl → <out>/<key>.wav

이 파일은 tts_lab 패키지 없이 단독으로 돌아가요. 사용법은 remote/README.md.

  # Ming-3.0-tts (Ming-3.0-tts 저장소 루트에서 실행)
  python run_jobs.py ming --jobs ming_tts.jsonl --ref-wav ko_ref.wav --ref-text "참조 대본" \
      --model-path inclusionAI/Ming-3.0-tts-0.5B --out out_ming

  # Step-Audio-EditX (Step-Audio-EditX 저장소 루트에서 실행)
  python run_jobs.py step --jobs step_audio_editx.jsonl --ref-wav ko_ref.wav --ref-text "참조 대본" \
      --model-path Step-Audio-EditX --tokenizer-path Step-Audio-Tokenizer --out out_step
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def load_jobs(path: str) -> list[dict]:
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


def run_ming(a, jobs):
    sys.path.insert(0, str(Path.cwd()))
    import torch
    from ming_tts import MingTTS  # Ming-3.0-tts 저장소 루트에서 실행해야 해요

    m = MingTTS(a.model_path, device="cuda:0", text_normalization=False)
    for j in jobs:
        dst = Path(a.out) / f"{j['key']}.wav"
        if dst.exists():
            continue
        torch.manual_seed(int(j["params"].get("seed", 1234)))
        m.synthesize(task=j["params"].get("task", "MULTILINGUAL"), language_id=j["params"].get("language_id", "ko"),
                     text=j["text"], prompt_wav_path=a.ref_wav, prompt_text=a.ref_text,
                     use_spk_emb=True, output_path=str(dst))
        print("ok", dst.name, j["text"])


def step_infer(a, prompt_text, prompt_audio, generated_text, edit_type, dst: Path):
    """tts_infer.py 는 출력 파일 이름을 직접 정하므로 빈 임시 폴더에 받아서 옮겨요."""
    with tempfile.TemporaryDirectory() as d:
        cmd = [sys.executable, "tts_infer.py", "--model-path", a.model_path, "--tokenizer-path", a.tokenizer_path,
               "--prompt-text", prompt_text, "--prompt-audio", str(prompt_audio),
               "--generated-text", generated_text, "--edit-type", edit_type, "--output-dir", d]
        subprocess.run(cmd, check=True)
        wavs = sorted(Path(d).rglob("*.wav"), key=lambda p: p.stat().st_mtime)
        if not wavs:
            raise RuntimeError(f"출력 wav 가 없어요: {cmd}")
        shutil.move(str(wavs[-1]), dst)


def run_step(a, jobs):
    work = Path(a.out) / "_base"
    work.mkdir(parents=True, exist_ok=True)
    for j in jobs:
        dst = Path(a.out) / f"{j['key']}.wav"
        if dst.exists():
            continue
        # 1) 참조 목소리로 기준 문장 생성 (clone). 같은 문장은 한 번만 만들어 재사용 → 단서 외에는 같은 음성
        base = work / (hashlib.sha1(f"{j['text']}|{j['params'].get('take', 0)}".encode()).hexdigest()[:16] + ".wav")
        if not base.exists():
            step_infer(a, a.ref_text, a.ref_wav, f"[Korean]{j['text']}", "clone", base)
        edit = j["params"].get("edit_text")
        if not edit:
            shutil.copy2(base, dst)
        else:
            # 2) 같은 음성에 [Uhm] 같은 준언어 요소만 덧붙이는 편집
            step_infer(a, j["text"], base, edit, "paralinguistic", dst)
        print("ok", dst.name, edit or j["text"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model", choices=["ming", "step"])
    ap.add_argument("--jobs", required=True)
    ap.add_argument("--ref-wav", required=True)
    ap.add_argument("--ref-text", required=True)
    ap.add_argument("--model-path", required=True)
    ap.add_argument("--tokenizer-path")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    jobs = load_jobs(a.jobs)
    t = time.time()
    (run_ming if a.model == "ming" else run_step)(a, jobs)
    print(f"{len(jobs)}개 요청 처리, {time.time() - t:.0f}초. {a.out} 폴더를 맥으로 가져와서 import-remote 하세요.")


if __name__ == "__main__":
    main()
