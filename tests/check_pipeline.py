"""오프라인 점검 (API 키 없이). 실행: .venv/bin/python tests/check_pipeline.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import parselmouth

from tts_lab import audio
from tts_lab.cues import Cues, Item, load_conditions, load_items, segments
from tts_lab.providers.elevenlabs import ElevenLabs
from tts_lab.providers.gemini import Gemini
from tts_lab.providers.qwen3_tts import Qwen3TTS
from tts_lab.providers.remote import MingTTS, StepAudioEditX
from tts_lab.providers.typecast import Typecast
from tts_lab.providers import load_config

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL", name)


item = Item("t", "이 메뉴는 | 땅콩이 없어요.")
# --- 문장 분해
s = segments(item, Cues(filler_start="음…", pause_start_ms=300, pause_mid_ms=700))
check("seg order", [(x.text, x.ms) for x in s] == [("음…", 0), (None, 300), ("이 메뉴는", 0), (None, 700), ("땅콩이 없어요.", 0)])
s = segments(item, Cues())
check("seg merge", [x.text for x in s] == ["이 메뉴는 땅콩이 없어요."])
s = segments(Item("t", "마커 없는 문장"), Cues(pause_mid_ms=500, filler_mid="그…"))
check("no mid marker ignores mid cues", [x.text for x in s] == ["마커 없는 문장"])
check("active cues", Cues(rate=0.9, style="uncertain", pause_mid_ms=1).active() == {"rate", "style", "pause"})
check("without", Cues(rate=0.9, style="x").without({"rate"}) == Cues(style="x"))

# --- 말 더듬기 / 반복
from tts_lab.cues import spoken
s = segments(item, Cues(repeat_mid="word"))
check("repeat word", spoken(s) == "이 메뉴는 땅콩이, 땅콩이 없어요.")
s = segments(item, Cues(repeat_mid="syllable"))
check("repeat syllable", spoken(s) == "이 메뉴는 땅, 땅콩이 없어요.")
s = segments(item, Cues(stutter_mid_ms=160, stutter_gap_ms=80))
check("stutter marker", [(x.text, x.ms, x.stutter_ms) for x in s] == [("이 메뉴는", 0, 0), (None, 80, 160), ("땅콩이 없어요.", 0, 0)])
check("stutter active", "stutter" in Cues(stutter_mid_ms=1).active())

# --- 설정 파일
items, conds = load_items(), load_conditions()
check("items load", len(items) >= 5 and all("|" in i.text for i in items[:7]))
check("conditions load", conds[0].id.startswith("C0") and conds[0].cues.lead_ms == 300)

# --- 모델별 요청 렌더링
cfg = load_config()
c7 = next(c for c in conds if c.id.startswith("C7")).cues
segs = segments(items[0], c7)
el = ElevenLabs({**cfg["elevenlabs"], "voice_id": "v"}).build(segs, c7.without({"rate"}), 0)
check("eleven tags", el.text.startswith("[hesitant, unsure] 음…") and "[thoughtful]" in el.text and "[long pause]" in el.text)
check("eleven body", el.params["language_code"] == "ko" and el.params["seed"] == 1234)
ge = Gemini(cfg["gemini"]).build(segs, c7, 0)
check("gemini style", "망설" in ge.params["style"] and "느리게" in ge.params["style"] and "<short pause>" in ge.text)
tc = Typecast({**cfg["typecast"], "voice_id": "tc_x"}).build([x for x in segs if not x.is_pause], c7, 0)
check("typecast", tc.params["output"]["audio_tempo"] == 0.9 and tc.params["prompt"]["emotion_preset"] == "tonedown" and "음…" in tc.text)
qw = Qwen3TTS(cfg["qwen3_tts"]).build(segs, Cues(), 0)
check("qwen default instruct", qw.params["instruct"] == cfg["qwen3_tts"]["base_instruct"])
mi = MingTTS(cfg["ming_tts"])
check("ming tag one chunk", mi.build(segs, c7, 0).text.startswith("[Uhm] 음…"))
chunks = [x for x in segs if not x.is_pause]
texts = [mi.build([x], c7, 0, (i, len(chunks))).text for i, x in enumerate(chunks)]
check("ming tag chunks", texts[0].startswith("[Uhm]") and not texts[1].startswith("[") and texts[2].startswith("[Breathing]"))
st = StepAudioEditX(cfg["step_audio_editx"]).build(segs, Cues(), 0)
check("step no edit when no style", st.params["edit_text"] is None)

# --- 오디오 후처리 정확도 (합성 모음 신호로)
sr = audio.TARGET_SR
t = np.arange(int(sr * 1.5)) / sr
f0 = 180.0
x = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 12)).astype(np.float32) * 0.2
slow = audio.change_rate(x, sr, 0.8)
check("rate 0.8 → 1.25x 길이", abs(len(slow) / len(x) - 1.25) < 0.03)
up = audio.change_pitch(x, sr, shift_st=2.0)
p = parselmouth.Sound(up.astype(float), sr).to_pitch_ac().selected_array["frequency"]
check("pitch +2st", abs(np.median(p[p > 0]) - f0 * 2 ** (2 / 12)) < 4)
rise = audio.change_pitch(x, sr, final_rise_st=3.0)
p = parselmouth.Sound(rise.astype(float), sr).to_pitch_ac().selected_array["frequency"]
v = p[p > 0]
check("final rise ≈ +3st", abs(12 * np.log2(v[-3] / v[len(v) // 3]) - 3.0) < 0.6)
padded = np.concatenate([audio.silence(400), x, audio.silence(300)])
tr = audio.trim(padded, sr)
check("trim", abs(len(tr) - len(x)) < sr * 0.05)
fr = audio.fragment(x, sr, 160)
check("fragment length + fade", len(fr) == int(sr * 0.16) and abs(fr[-1]) < 1e-6)
n, lufs = audio.loudness_normalize(x, sr)
import pyloudnorm as pyln
check("lufs -23", abs(pyln.Meter(sr).integrated_loudness(n.astype(float)) + 23) < 0.5)

print(f"{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
