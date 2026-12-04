"""모델과 무관한 오디오 처리: 디코딩, 리샘플, 무음 다듬기, Praat(PSOLA) 속도·피치 조작, 음량 정규화."""
from __future__ import annotations

import io
import subprocess

import numpy as np
import parselmouth
import soundfile as sf
from parselmouth.praat import call

TARGET_SR = 24000
PITCH_FLOOR, PITCH_CEIL = 75, 600


def to_mono(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    return x.mean(axis=1) if x.ndim == 2 else x


def decode(data: bytes, fmt: str = "auto", pcm_sr: int | None = None) -> tuple[np.ndarray, int]:
    """API 응답 바이트를 float32 mono 로. fmt="pcm16" 이면 헤더 없는 16bit LE PCM."""
    if fmt == "pcm16":
        assert pcm_sr, "pcm16 needs pcm_sr"
        return np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0, pcm_sr
    try:
        x, sr = sf.read(io.BytesIO(data), dtype="float32")
        return to_mono(x), sr
    except Exception:
        # libsndfile 가 못 읽는 형식은 ffmpeg 로
        out = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-f", "f32le", "-ac", "1", "-ar", str(TARGET_SR), "pipe:1"],
            input=data, capture_output=True, check=True,
        ).stdout
        return np.frombuffer(out, dtype=np.float32).copy(), TARGET_SR


def resample(x: np.ndarray, sr: int, target: int = TARGET_SR) -> np.ndarray:
    if sr == target or len(x) == 0:
        return x
    snd = parselmouth.Sound(x.astype(np.float64), sampling_frequency=sr).resample(target)
    return snd.values[0].astype(np.float32)


def silence(ms: float, sr: int = TARGET_SR) -> np.ndarray:
    return np.zeros(int(round(sr * ms / 1000)), dtype=np.float32)


def trim(x: np.ndarray, sr: int, thresh_db: float = -45.0, pad_ms: float = 15.0) -> np.ndarray:
    """앞뒤 무음 제거 (최대 진폭 대비 thresh_db). 내부 휴지는 건드리지 않아요."""
    if len(x) == 0:
        return x
    hop = max(1, int(sr * 0.005))
    frames = len(x) // hop
    if frames == 0:
        return x
    rms = np.sqrt(np.mean(x[: frames * hop].reshape(frames, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms / (rms.max() + 1e-12))
    voiced = np.where(db > thresh_db)[0]
    if len(voiced) == 0:
        return x[:0]
    pad = int(sr * pad_ms / 1000)
    a = max(0, voiced[0] * hop - pad)
    b = min(len(x), (voiced[-1] + 1) * hop + pad)
    return x[a:b]


def fragment(x: np.ndarray, sr: int, ms: float, fade_ms: float = 12.0) -> np.ndarray:
    """앞부분 ms 만큼 잘라 끝을 짧게 페이드아웃 (말 더듬기 반복 조각). 딸깍 소리 방지."""
    y = x[: int(sr * ms / 1000)].copy()
    n = min(len(y), int(sr * fade_ms / 1000))
    if n:
        y[-n:] *= np.linspace(1, 0, n, dtype=np.float32)
    return y


def _sound(x: np.ndarray, sr: int) -> parselmouth.Sound:
    return parselmouth.Sound(x.astype(np.float64), sampling_frequency=sr)


def change_rate(x: np.ndarray, sr: int, rate: float) -> np.ndarray:
    """PSOLA 로 피치는 유지한 채 길이만 바꿔요. rate 0.85 → 15% 느리게."""
    if abs(rate - 1.0) < 1e-6 or len(x) == 0:
        return x
    snd = call(_sound(x, sr), "Lengthen (overlap-add)", PITCH_FLOOR, PITCH_CEIL, 1.0 / rate)
    return snd.values[0].astype(np.float32)


def change_pitch(x: np.ndarray, sr: int, shift_st: float = 0.0, final_rise_st: float = 0.0,
                 rise_window_s: float = 0.4) -> np.ndarray:
    """전체 피치 이동(반음)과 문장 끝 상승 억양(마지막 rise_window_s 동안 0→final_rise_st 반음 선형 상승)."""
    if (abs(shift_st) < 1e-6 and abs(final_rise_st) < 1e-6) or len(x) == 0:
        return x
    snd = _sound(x, sr)
    manip = call(snd, "To Manipulation", 0.01, PITCH_FLOOR, PITCH_CEIL)
    tier = call(manip, "Extract pitch tier")
    if abs(shift_st) > 1e-6:
        call(tier, "Shift frequencies", snd.xmin, snd.xmax, shift_st, "semitones")
    if abs(final_rise_st) > 1e-6:
        n = int(call(tier, "Get number of points"))
        pts = [(call(tier, "Get time from index", i), call(tier, "Get value at index", i)) for i in range(1, n + 1)]
        if pts:
            end = pts[-1][0]  # 마지막 유성음 지점 기준 (끝 무음 무시)
            start = end - rise_window_s
            call(tier, "Remove points between", start, end + 1)
            for t, f in pts:
                if t >= start:
                    frac = (t - start) / rise_window_s
                    call(tier, "Add point", t, f * 2 ** (final_rise_st * frac / 12))
    call([tier, manip], "Replace pitch tier")
    out = call(manip, "Get resynthesis (overlap-add)")
    return out.values[0].astype(np.float32)


def loudness_normalize(x: np.ndarray, sr: int, target_lufs: float = -23.0) -> tuple[np.ndarray, float | None]:
    """음량을 맞춰서 크기가 단서와 섞이지 않게 해요. 측정값(LUFS)을 같이 돌려줘요."""
    import pyloudnorm as pyln

    if len(x) < int(sr * 0.5):
        return x, None
    meter = pyln.Meter(sr)
    loud = meter.integrated_loudness(x.astype(np.float64))
    if not np.isfinite(loud):
        return x, None
    y = pyln.normalize.loudness(x.astype(np.float64), loud, target_lufs)
    peak = np.max(np.abs(y))
    if peak > 0.99:  # 클리핑 방지
        y = y * (0.99 / peak)
    return y.astype(np.float32), float(loud)


def write_wav(path, x: np.ndarray, sr: int = TARGET_SR) -> None:
    sf.write(str(path), x, sr, subtype="PCM_16")


def read_wav(path) -> tuple[np.ndarray, int]:
    x, sr = sf.read(str(path), dtype="float32")
    return to_mono(x), sr
