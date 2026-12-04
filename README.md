# Prototype_Voice: 준언어적 불확실성 단서 TTS 테스트 환경

음성 전용 AI 글래스 연구용 환경이에요. AI 조언 문장에 망설임 단서를 넣은 한국어 음성을 여러 TTS 모델로 만들어요. 넣는 단서는 filler, 휴지, 응답 지연, 말속도, 끝억양, 말투예요. 그다음 아래 세 가지를 할 수 있어요.
1. 같은 조건으로 모델끼리 비교 듣기 (블라인드)
2. Praat 음향 측정으로 조작 점검 (manipulation check)
3. 확정된 자극을 미리 생성해 두기 (본 실험용)

## 지원 모델 (2026-12-03 공식 문서 기준)

| 이름 | 종류 | 어디서 | 모델이 직접 표현하는 단서 (native) |
|---|---|---|---|
| `macos_say` | macOS 내장 Yuna | 맥, 무료 | 휴지(정확한 ms), 속도 |
| `elevenlabs` | Eleven v4 (v3, v4 Turbo 등으로 바꿀 수 있음) | API | 휴지 태그, 말투 태그 `[hesitant, unsure]` |
| `gemini` | Gemini TTS (`gemini-3.8-flash-tts`) | API | 휴지 태그, 스타일 지시문(말투·속도) |
| `typecast` | Typecast SSFM v30/v31 | API | 감정 프리셋(말투), 속도, 피치 |
| `qwen3_tts` | Qwen3-TTS 1.7B CustomVoice (Sohee) | 맥 MPS, 무료 | 지시문(말투) |
| `supertonic` | Supertonic 3 (Supertone, 99M, 여자 F1 / `supertonic_male` 남자 M1) | 맥 CPU, 무료 | 속도, 숨 태그 `<breath>` |
| `ming_tts` | Ming-3.0-tts-0.5B (inclusionAI) | NVIDIA GPU | 위치 태그 `[Uhm]`, `[Breathing]` |
| `step_audio_editx` | Step-Audio-EditX | NVIDIA GPU | 같은 음성에 `[Uhm]` 편집 |

모델이 직접 표현하지 못하는 단서는 하네스가 대신 처리해요. 아래 표에서 "post"가 그 방식이에요.

- **OpenAI gpt-4o-mini-tts는 넣지 않았어요.** 2027-01-06에 서비스가 종료될 예정이에요.
- **ElevenLabs:** `[hesitates]`, `[nervous]`는 공식 태그 목록에 없어요. v4는 자유 서술 태그를 받긴 하지만 결과가 일정하지 않을 수 있어요.
- **Gemini:** 예전 모델 이름(`gemini-2.5-flash-preview-tts`)과 호출 방식은 문서에서 내려갔어요. 지금 설정은 새 `interactions` API를 기준으로 했어요. 안 되면 `providers.yaml`에서 `api: generate_content`로 바꿔 보세요.
- **Typecast:** 일반 TTS 요청에서 휴지 문법이 확인되지 않아요. 그래서 휴지는 항상 무음을 이어붙여 넣어요.

## 설치
```bash
cd Prototype_Voice
python3.12 -m venv .venv            # 이미 만들어져 있어요
.venv/bin/pip install -r requirements-api.txt     # 공통 + Gemini
.venv/bin/pip install -r requirements-local.txt   # Qwen3-TTS (선택, 첫 실행 때 모델 약 4GB 다운로드)
cp .env.example .env                # API 키 채우기
.venv/bin/python -m tts_lab check   # 모델별 준비 상태 확인
```
- ElevenLabs와 Typecast는 음성 ID가 필요해요.
  - `python -m tts_lab voices elevenlabs` 또는 `voices typecast`로 목록을 보세요.
  - 고른 ID를 `config/providers.yaml`의 `voice_id`에 넣으세요.
- 아래 명령의 `python`은 `.venv/bin/python`을 뜻해요. 먼저 `source .venv/bin/activate`를 하면 그냥 `python`으로 써도 돼요.

### Supertonic 3 설치 (로컬 CPU)
- 저장소는 2026년에 보관(archive) 처리돼서 업데이트가 없어요.
- 모델 라이선스는 OpenRAIL-M이에요.
```bash
.venv/bin/pip install -r requirements-local.txt
HF_HUB_DISABLE_XET=1 .venv/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('supertone-oss-archive/supertonic-3', revision='aafc6e32416a594460b32413efc49d7fe4ce6d46', local_dir='models/supertonic-3', token=False)"
```

### 알아둘 점
- **Gemini TTS 무료 등급:** 하루 약 10회까지만 생성돼요. 한도에 걸리면 다음 날 같은 명령을 다시 돌리면 돼요. 이미 만든 음성만으로 결과를 만들려면 `--cache-only`를 붙이세요.
- **macOS 남자 음성 (Reed, Eddy, Rocko):** 파일로 저장하면 대부분 빈 음성이 나와서 뺐어요. 빈 음성이 나오면 자동으로 실패 처리돼요.
- **Qwen3:** 가끔 말을 끝내지 못하고 길게 생성해요. 그러면 다른 시드로 최대 3번 다시 만들어요.
- **여러 세트 합치기:** `python -m tts_lab merge --into compare_all --runs A,B,C [--providers ..] [--items ..]`

## 사용 순서
```bash
# 1) 무엇을 보낼지 먼저 확인 (API 호출 없음, 요금 추정용 글자 수 출력)
python -m tts_lab synth --run pilot01 --providers elevenlabs,gemini,typecast --dry-run

# 2) 생성. 같은 요청은 out/cache 에 저장돼서 다시 돌려도 요금이 다시 나가지 않아요
python -m tts_lab synth --run pilot01 --providers macos_say,elevenlabs,gemini,typecast,qwen3_tts \
    --items m01,m03,m05 --conditions C0,C1,C2,C6,C7 --mode native

# 3) 음향 측정 → out/pilot01/acoustics.csv, summary.csv (C0 대비 차이 delta_*)
python -m tts_lab analyze pilot01

# 4) 둘러보기 페이지 → out/pilot01/index.html
#    문장별 조건×모델 표, 재생, 파형·피치 곡선·응답 지연·휴지 구간, C0 대비 측정값, 모델에 보낸 요청 보기
python -m tts_lab browse pilot01

# 5) 블라인드 듣기 평가 페이지 → out/pilot01/listen.html (브라우저로 열기, 결과 CSV 내려받기)
python -m tts_lab listen pilot01 --conditions C0,C1,C7
```
- `--takes 3`: 같은 조건을 다른 시드로 세 번 생성해요. 생성형 모델은 매번 결과가 달라서 들어보고 고를 때 써요.
- `--mode native,post`: 같은 조건을 두 방식으로 모두 만들어요.

## iOS 앱으로 AI 글래스에서 듣기 (VoiceCueLab)

`ios/VoiceCueLab/VoiceCueLab.xcodeproj`는 Prototype_Gesture와 같은 팀과 번들 규칙(`research.yunseo.VoiceCueLab`)을 쓰는 아이폰 앱이에요. **Ray-Ban Meta를 아이폰 블루투스에 연결하면 앱의 음성이 안경 스피커로 나와요.**

```bash
# A) 앱 안에 넣기: 내보낸 뒤 Xcode에서 VoiceCueLab 스킴 → 아이폰 선택 → Run
python -m tts_lab export-app pilot01 --mode native --conditions C0,C1,C2,C7

# B) 다시 빌드하지 않고 Wi-Fi로 보내기: 맥에서 서버를 켜고 앱 설정 > Mac에서 받기에 주소 입력
python -m tts_lab serve pilot01
```

| 탭 | 기능 |
|---|---|
| 상단 막대 | 현재 출력 장치 (안경이면 초록, 폰이면 주황) + 출력 장치 고르기 |
| 듣기 | 문장별 조건 비교 또는 모델 비교. 재생, 파형, 피치, 휴지·지연 구간, C0 대비 측정값, 단서 처리 내역 |
| 평가 | 블라인드 평가. 순서를 섞고 1~7점 3문항. 결과 CSV는 공유 버튼으로 내보내요 (출력 장치 이름도 기록돼요) |
| 설정 | 안경으로만 재생, 재생 전 추가 지연, 음성 세트 고르기, Mac에서 받기, 평가 결과 파일 |

- **안경 터치패드 탭:** 블루투스 재생/정지 명령으로 앱에 들어와요. 듣기 탭에서는 마지막 음성을 다시 재생하고, 평가 탭에서는 현재 문항을 재생해요. 재생 중에 탭하면 멈춰요.
  - 설정 화면에 "마지막 안경 탭"이 표시되니 실제로 신호가 들어오는지 확인하세요.
  - Meta AI 앱 설정에 따라 탭이 다른 동작에 쓰일 수 있어요. 실기기에서 확인이 필요해요.
- **음성 품질:** 음성 파일은 wav 원본 그대로 넣어요. 다만 블루투스 전송 중에 안경 쪽에서 압축돼요.
- **안경 마이크 주의:** 다른 앱(Meta AI 등)이 안경 마이크를 쓰고 있으면 출력이 통화 품질(HFP)로 바뀔 수 있어요. 상단 막대에 "블루투스 통화"가 보이면 그 상태예요.

## 실시간 대화: 질문하면 불확실성 단서가 담긴 목소리로 답하기

```bash
python -m tts_lab assistant            # 맥에서 서버 켜기 (주소가 출력돼요)
python -m tts_lab assistant --llm mock # Gemini 없이 흐름만 시험
```
앱 **대화 탭**에 주소를 넣고 연결하세요. 질문은 말로 하거나 글로 입력할 수 있어요. 그다음 이렇게 처리돼요.
1. **답과 확신도 생성:** Gemini가 답과 확신도(0~1)를 함께 내요.
2. **단서 조건 선택:**
   - 자동 모드에서는 `config/assistant.yaml`의 `auto_map` 규칙으로 정해요.
   - 고정 모드에서는 연구자가 고른 조건을 써요.
3. **음성 생성:** 고른 TTS 모델과 native/post 방식으로 만들어요.
4. **재생:** 안경으로 재생돼요.

- **안경 탭으로 대화하기:**
  - 탭하면 듣기 시작해요.
  - 다시 탭하면 질문을 보내요.
  - 답이 재생되는 중에 탭하면 멈춰요.
- **마이크:** 안경 마이크와 폰 마이크 중에서 골라요. 안경 마이크는 듣는 동안에만 블루투스 통화 모드(HFP)로 바뀌고, 재생할 때는 다시 고음질 출력으로 돌아가요.
- **LLM 프롬프트 규칙:** 답 문장에 "음", "아마" 같은 말을 넣지 않게 했어요. 불확실성은 목소리 단서로만 전달하려는 거예요.
- **기록:** 모든 대화는 `out/live/<날짜>/log.jsonl`과 `audio/`에 남아요. 질문, 답, 확신도, 확신도 이유, 고른 조건, 모델 요청, 지연 시간이 들어가요.
- **Gemini 과부하 대응:** 503이 나면 `llm_fallback_models`의 다음 모델로 넘어가요. 과부하 난 모델은 60초 동안 건너뛰어요.

## 두 가지 생성 방식: native와 post

| | native | post |
|---|---|---|
| 모델에 주는 것 | 태그, 지시문, 파라미터 | filler가 들어간 평문만 |
| 휴지 | 모델 태그. 길이가 대략적이에요 | 정확한 ms의 무음을 이어붙여요 (조각별로 생성) |
| 속도·피치·끝억양 | 모델 파라미터나 지시문 | Praat PSOLA로 정확한 양만큼 바꿔요 |
| 말투(style) | 모델 표현력 | 적용 안 함 (manifest에 `dropped`로 기록) |
| 쓰임 | 자연스러움, 생태 타당도 | 단서 하나만 정확히 바꾼 통제 자극 |

- native 모드에서도 모델이 표현하지 못하는 단서는 post 방식으로 채워요.
  - 예: ElevenLabs v4에는 속도 조절이 없어서 C4는 PSOLA로 처리해요.
  - 어떤 단서가 어느 쪽으로 처리됐는지는 manifest의 `native_cues`, `post_cues`, `dropped_cues` 열에 기록돼요.
- 응답 지연(lead_ms)과 filler 텍스트는 두 모드 모두 하네스가 처리해요.
- 모든 음성은 공통으로 처리돼요.
  - 앞뒤 무음을 잘라요.
  - 24kHz로 맞춰요.
  - 음량을 -23 LUFS로 정규화해요. 음량 차이가 단서와 섞이지 않게 하려는 거예요.

## 파일 구조
```
config/conditions.yaml   단서 조건 정의 (C0 기준 ~ C7 조합). 새 조건은 여기에 추가
config/providers.yaml    모델 이름, 음성, 단서→모델 지시 매핑 (styles)
stimuli/advice_ko.yaml   조언 문장. "|" 는 문장 중간 단서 위치. meta(정답 여부 등)는 기록만 해요
tts_lab/                 생성·후처리·측정·듣기 페이지 코드
remote/                  GPU 서버용 스크립트 (Ming, Step-Audio-EditX)
tests/check_pipeline.py  오프라인 점검 (키 없이 실행)
out/<run>/               audio/*.wav, manifest.csv, acoustics.csv, summary.csv, listen.html
out/cache/               모델 원본 응답 캐시 (지우면 다시 생성·과금)
```

### manifest.csv 주요 열
- `requests`: 모델에 실제로 보낸 텍스트와 파라미터. 논문에 자극 생성 방법을 적을 때 근거로 써요.
- `identity`: 모델, 음성, 설정이에요.
- `source_lufs`: 정규화 전 음량이에요.
- `api_calls`, `cache_hits`: 새로 생성한 요청 수와 캐시에서 가져온 요청 수예요.

### acoustics.csv 측정값
| 열 | 뜻 |
|---|---|
| `onset_ms` | 응답 지연 |
| `pause_count`, `pause_total_ms`, `pause_max_ms` | 발화 내부 휴지 |
| `speech_rate` | 음절/초, 휴지 포함 |
| `articulation_rate` | 음절/초, 휴지 제외 |
| `f0_mean_hz`, `f0_sd_st`, `f0_range_st` | 피치 평균, 변동, 범위 |
| `final_slope_st_s` | 마지막 400ms 피치 기울기. +이면 끝이 올라가요 |
| `intensity_db` | 평균 강도 |

- 음절 수는 한글 글자 수로 세요. filler도 포함돼요.
- 휴지 기준은 150ms 이상 무음이에요. `--min-pause-ms`로 바꿀 수 있어요.

## 확인된 것 (2026-12-03, macos_say로 128개 생성)
- **생성:** 문장 8 × 조건 8 × 모드 2. 실패 0개, `tests/check_pipeline.py` 20개 통과예요.
- **조작 점검 (post 모드, C0 대비 평균):**

| 조건 | 측정 결과 | 설계 값 |
|---|---|---|
| C3 응답 지연 | `onset` +1200ms | 1500−300 |
| C2 중간 휴지 | 휴지 +736ms | 700 |
| C1 filler 뒤 휴지 | +320ms | 300 |
| C5 끝억양 | 기울기 +7.4 반음/초 | 3반음/0.4초 = 7.5 |

- **아직 확인 못 한 것:**
  - 유료 API 3종은 키가 없어서 실제 호출을 못 했어요. 요청 형식은 공식 문서대로 맞췄어요.
  - Ming과 Step-Audio-EditX는 GPU가 필요해서 실제 생성을 못 했어요. 작업 내보내기부터 가져오기까지의 흐름만 확인했어요.

## 연구 메모
- **본 실험 자극:** 미리 생성해서 하나씩 들어보고 고정하는 걸 전제로 만들었어요.
  - 고른 음성 목록은 manifest에서 행을 골라 따로 저장하면 돼요.
  - 측정값은 acoustics.csv에서 조작 점검 표로 쓸 수 있어요.
- **태그가 한국어에서 어떻게 들리는지는 모델마다 직접 확인해야 해요.** 모든 모델의 태그 동작이 영어(Ming은 중국어·영어) 기준으로 문서화돼 있어요. 첫 파일럿은 C0, C1, C6, C7을 모델별로 비교 듣기하는 걸 추천해요.
- **목소리 떨림(tremor)은 따로 제어할 수 있는 모델이 없어요.** 그래서 조건에서 뺐어요.
- **말 더듬기·반복 조건은 세 가지로 만들어요 (C8~C11).**

| 조건 | 방식 | 처리 단계 |
|---|---|---|
| C8 단어 반복 | "땅콩이, 땅콩이 없어요" | 텍스트, 모든 모델 |
| C9 음절 반복 | "땅, 땅콩이 없어요" | 텍스트, 모든 모델 |
| C10 음성 조각 반복 | 첫 160ms를 잘라 한 번 더 붙임 | 음성 후처리, 길이를 ms 단위로 통제 |
| C11 모델 말투 | ElevenLabs `[stammers]` 태그, Gemini·Qwen 지시문 | 모델. Typecast는 해당 기능이 없어서 미적용으로 기록 |

- **해석 주의:** 단어 반복과 자기 수정 같은 비유창성은 화자의 불확실성 단서로 연구된 적이 있어요. 하지만 반복이 심하면 불확실성보다 긴장이나 말더듬 장애처럼 들릴 수 있어요. 그래서 떨림처럼 인식 파일럿에서 먼저 확인하는 게 좋아요.
