# GPU 서버에서 Ming-3.0-tts / Step-Audio-EditX 돌리기

두 모델 모두 NVIDIA GPU(CUDA)가 필요해서 맥에서는 돌아가지 않아요. 흐름은 이래요.

```
맥:   synth --providers ming_tts ...   → out/remote_jobs/ming_tts.jsonl  (보낼 문장 목록)
GPU:  python run_jobs.py ming ...      → out_ming/<key>.wav
맥:   import-remote out_ming --provider ming_tts
맥:   synth 같은 명령 다시 실행          → out/<run>/audio/*.wav + manifest (다른 모델과 같은 후처리)
```

## 0. 참조 음성 준비 (맥)
두 모델 모두 목소리를 **참조 음성**으로 정해요.
- `stimuli/ref/ko_ref.wav`: 5~15초 분량의 깨끗한 한국어 음성이에요. 직접 녹음해도 되고, 다른 모델로 만든 기준 조건(C0) 음성을 써도 돼요. 같은 목소리로 맞춰서 모델끼리 비교할 수 있어요.
- `config/providers.yaml`의 `ref_text`: 위 음성의 정확한 대본이에요.

## 1. GPU 환경
- **권장:** L4(24GB)나 A100 런타임이에요. Colab Pro, RunPod, Lambda 등에서 빌릴 수 있어요.
- **Step-Audio-EditX:** 공식 최소 사양이 12GB, 권장이 16GB 이상이에요. Python 3.12 이상, PyTorch 2.9.1 이상이 필요해요.
- **Ming-3.0-tts-0.5B:** 공식 테스트 환경은 H800/H20이에요. 0.5B라서 L4에서도 돌아갈 가능성이 높지만 직접 확인해야 해요.

필요한 파일 세 가지를 GPU 서버에 올리세요.
- `remote/run_jobs.py`
- `out/remote_jobs/*.jsonl`
- `stimuli/ref/ko_ref.wav`

## 2-a. Ming-3.0-tts
```bash
git clone https://github.com/inclusionAI/Ming-3.0-tts.git && cd Ming-3.0-tts
pip install -r requirements.txt
hf download inclusionAI/Ming-3.0-tts-0.5B --local-dir Ming-3.0-tts-0.5b
cp /path/run_jobs.py /path/ming_tts.jsonl /path/ko_ref.wav .
python run_jobs.py ming --jobs ming_tts.jsonl --ref-wav ko_ref.wav --ref-text "참조 대본" \
  --model-path Ming-3.0-tts-0.5b --out out_ming
```
- `HF sekkit/Ming-3.0-tts-0.5B`는 비공식 복사본이에요. 공식 저장소는 `inclusionAI/`예요.
- `[Uhm]`, `[Breathing]` 같은 태그는 중국어와 영어 기준으로 문서화돼 있어요. 한국어 문장 안에서 어떻게 들리는지가 파일럿에서 확인할 부분이에요.
- 한국어 생성은 `MULTILINGUAL` 작업으로 돌려요. 피치, 속도, 음량을 수치로 조절하는 `BASIC` 작업은 한 호출에 같이 쓸 수 없다고 문서에 적혀 있어요. 그래서 속도와 피치는 하네스가 Praat로 후처리해요 (post).

## 2-b. Step-Audio-EditX
```bash
git clone https://github.com/stepfun-ai/Step-Audio-EditX.git && cd Step-Audio-EditX
uv sync --refresh && source .venv/bin/activate
git lfs install
git clone https://huggingface.co/stepfun-ai/Step-Audio-Tokenizer
git clone https://huggingface.co/stepfun-ai/Step-Audio-EditX
cp /path/run_jobs.py /path/step_audio_editx.jsonl /path/ko_ref.wav .
python run_jobs.py step --jobs step_audio_editx.jsonl --ref-wav ko_ref.wav --ref-text "참조 대본" \
  --model-path Step-Audio-EditX --tokenizer-path Step-Audio-Tokenizer --out out_step
```
- **처리 순서:** 먼저 참조 목소리로 `[Korean]` 기준 문장을 만들어요 (clone). 그다음 같은 음성에 `[Uhm]` 같은 태그만 넣어 편집해요 (paralinguistic). 그래서 "같은 목소리, 같은 문장, 단서만 다른" 짝 자극이 나와요.
- **속도:** 요청마다 `tts_infer.py`를 새로 띄워서 모델 로딩 시간이 매번 들어요. 파일럿 규모(수십 개)라면 괜찮아요.
- **확인할 점:** 공식 예시가 중국어라, 한국어 음성에서 paralinguistic 편집이 잘 되는지는 확인되지 않았어요.

## 3. 맥으로 가져오기
```bash
python -m tts_lab import-remote ~/Downloads/out_ming --provider ming_tts
python -m tts_lab synth --run pilot01 --providers ming_tts      # 처음과 같은 옵션으로
```
