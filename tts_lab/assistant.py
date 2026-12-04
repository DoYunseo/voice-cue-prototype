"""실시간 대화 서버: 질문 → LLM(답 + 확신도) → 불확실성 단서 조건 선택 → TTS(+후처리) → wav.

  python -m tts_lab assistant                 # config/assistant.yaml 설정으로 시작
  python -m tts_lab assistant --llm mock      # Gemini 키 없이 흐름만 시험 (미리 정한 답 + 무작위 확신도)

iOS 앱(대화 탭)이 같은 Wi-Fi 에서 이 서버로 질문을 보내요.
  GET  /health            사용 가능한 TTS 모델, 조건 목록, 현재 설정
  POST /ask               {"question", "cue_mode": "auto"|"fixed", "condition", "provider", "mode", "context"}
  GET  /audio/<파일>       생성된 음성
모든 대화는 out/live/<날짜>/log.jsonl 에 기록돼요 (질문, 답, 확신도, 조건, 모델 요청, 지연 시간).
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
import traceback
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

from . import audio
from . import providers as P
from .cues import ROOT, MID, Condition, Item, load_conditions
from .providers.base import env
from .synth import render

CONFIG = ROOT / "config" / "assistant.yaml"

SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "description": "사용자에게 소리로 들려줄 한국어 답 (해요체, 1~2문장, 마크다운 없음). 자연스러운 끊김 지점 한 곳에 | 를 넣어요."},
        "confidence": {"type": "number", "description": "답이 맞을 확률에 대한 스스로의 추정 (0~1)"},
        "reason": {"type": "string", "description": "확신도를 그렇게 매긴 짧은 이유 (연구 기록용, 읽어주지 않음)"},
    },
    "required": ["answer", "confidence", "reason"],
}


def load_config() -> dict:
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8")) or {}


# ---------------------------------------------------------------- LLM
class GeminiLLM:
    def __init__(self, cfg: dict):
        from google import genai
        from google.genai import types
        key = env("GEMINI_API_KEY")
        if not key:
            raise SystemExit(".env 에 GEMINI_API_KEY 가 없어요. 흐름만 시험하려면 --llm mock")
        self.types = types
        self.client = genai.Client(api_key=key)
        self.model = cfg.get("llm_model", "gemini-3.8-flash")
        self.fallbacks = cfg.get("llm_fallback_models") or []
        self.cooldown: dict[str, float] = {}  # 과부하 난 모델은 잠시 건너뛰어요
        self.system = cfg["system_prompt"]
        self.hedge_rules = cfg.get("hedge_rules") or {}
        self.temperature = cfg.get("temperature", 0.4)

    def ask(self, question: str, context: str | None, history: list[dict], hedges: bool = True) -> dict:
        parts = []
        if context:
            parts.append(f"[현재 상황 / 메뉴 정보]\n{context}")
        for h in history[-4:]:
            parts.append(f"[이전 질문] {h['question']}\n[이전 답] {h['answer']}")
        parts.append(f"[질문] {question}")
        cfg = self.types.GenerateContentConfig(
            system_instruction=self.system + "\n" + self.hedge_rules.get("on" if hedges else "off", ""), temperature=self.temperature,
            response_mime_type="application/json", response_json_schema=SCHEMA)
        last = None
        # 일시적인 과부하(503/429)면 잠깐 쉬고 다시, 그래도 안 되면 대체 모델로
        order = [m for m in dict.fromkeys([self.model, *self.fallbacks]) if self.cooldown.get(m, 0) < time.time()]
        for model in order or [self.model]:
            try:
                resp = self.client.models.generate_content(model=model, contents="\n\n".join(parts), config=cfg)
                d = parse_json(resp.text)
                d["llm_model"] = model
                return d
            except Exception as e:
                msg = str(e)
                if not any(c in msg for c in ("503", "UNAVAILABLE", "429", "overloaded", "high demand", "404", "NOT_FOUND")):
                    raise
                skip = 600 if ("404" in msg or "NOT_FOUND" in msg) else 60
                self.cooldown[model] = time.time() + skip
                print(f"  {model}: {msg[:60]} → {skip}초 동안 건너뛰고 다음 모델")
                last = e
        raise last


class MockLLM:
    """키 없이 흐름 시험용. 답은 고정 문장, 확신도는 무작위."""
    model = "mock"
    ANSWERS = ["이 메뉴 중에서는 | 버섯 크림 파스타에 땅콩이 들어가지 않아요.",
               "매운 걸 못 드시면 | 짜장면이 제일 무난해요.",
               "가격은 | 만 이천 원이에요."]

    def ask(self, question, context, history, hedges=True):
        return {"answer": random.choice(self.ANSWERS), "confidence": round(random.random(), 2), "reason": "mock"}


def parse_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    d = json.loads(text)
    d["confidence"] = float(min(1, max(0, d.get("confidence", 0.5))))
    return d


def ensure_mid(answer: str) -> str:
    """'|' 가 없거나 여러 개면 한 개로 맞춰요 (첫 쉼표 뒤, 없으면 가운데 어절 사이)."""
    answer = " ".join(answer.replace("\n", " ").split())
    if answer.count(MID) == 1:
        return answer
    plain = answer.replace(MID, " ")
    plain = " ".join(plain.split())
    if "," in plain[: max(1, len(plain) - 3)]:
        i = plain.index(",") + 1
        return f"{plain[:i]} {MID} {plain[i:].strip()}"
    words = plain.split()
    if len(words) < 2:
        return plain
    k = max(1, len(words) // 3)
    return " ".join(words[:k]) + f" {MID} " + " ".join(words[k:])


def pick_condition(conf: float, cfg: dict) -> str:
    for rule in cfg.get("auto_map", []):
        if conf >= rule["min"]:
            return rule["condition"]
    return cfg["auto_map"][-1]["condition"]


# ---------------------------------------------------------------- 서버
class Assistant:
    def __init__(self, llm_name: str | None = None):
        self.cfg = load_config()
        self.llm = MockLLM() if (llm_name or self.cfg.get("llm")) == "mock" else GeminiLLM(self.cfg)
        self.pcfg = P.load_config()
        self.conds = {c.id: c for c in load_conditions()}
        self.providers = {}
        for name in P.names(self.pcfg):
            p = P.get(name, self.pcfg)
            if not getattr(p, "remote", False) and p.check() is None:
                self.providers[name] = p
        if not self.providers:
            raise SystemExit("쓸 수 있는 TTS 모델이 없어요 (python -m tts_lab check)")
        self.day = time.strftime("%Y%m%d")
        self.dir = ROOT / "out" / "live" / self.day
        (self.dir / "audio").mkdir(parents=True, exist_ok=True)
        self.history: list[dict] = []
        self.lock = threading.Lock()  # 로컬 모델(Qwen) 동시 호출 방지

    def health(self) -> dict:
        d = self.cfg.get("defaults", {})
        return {"llm": self.llm.model, "providers": list(self.providers),
                "conditions": [{"id": c.id, "desc": c.desc} for c in self.conds.values()],
                "auto_map": self.cfg.get("auto_map", []),
                "default_provider": d.get("provider") if d.get("provider") in self.providers else next(iter(self.providers)),
                "default_mode": d.get("mode", "native"), "lexical_hedges": bool(self.cfg.get("lexical_hedges", True))}

    def ask(self, req: dict) -> dict:
        t0 = time.time()
        q = (req.get("question") or "").strip()
        if not q:
            raise ValueError("질문이 비어 있어요")
        if req.get("reset"):
            self.history.clear()
        hedges = bool(req.get("lexical_hedges", self.cfg.get("lexical_hedges", True)))
        res = self.llm.ask(q, req.get("context") or self.cfg.get("default_context"), self.history, hedges)
        t_llm = time.time() - t0
        answer = ensure_mid(res["answer"])
        conf = res["confidence"]
        cue_mode = req.get("cue_mode", "auto")
        cond_id = pick_condition(conf, self.cfg) if cue_mode == "auto" else req.get("condition")
        if cond_id not in self.conds:
            raise ValueError(f"모르는 조건: {cond_id}")
        provider = req.get("provider") or self.health()["default_provider"]
        if provider not in self.providers:
            raise ValueError(f"쓸 수 없는 TTS 모델: {provider}")
        mode = req.get("mode") or self.cfg.get("defaults", {}).get("mode", "native")
        turn = len(self.history) + 1
        stamp = time.strftime("%H%M%S")
        item = Item(id=f"live{turn:03d}", text=answer)
        with self.lock:
            x, info = render(self.providers[provider], item, self.conds[cond_id], mode, take=0)
        fname = f"{stamp}_{turn:03d}_{provider}_{cond_id}_{mode}.wav"
        audio.write_wav(self.dir / "audio" / fname, x)
        out = {
            "id": f"{self.day}-{stamp}-{turn}", "question": q, "answer": item.plain, "answer_marked": answer,
            "spoken": info["text_spoken"], "confidence": conf, "reason": res.get("reason", ""),
            "cue_mode": cue_mode, "lexical_hedges": hedges, "condition": cond_id, "condition_desc": self.conds[cond_id].desc,
            "provider": provider, "mode": mode, "native": info["native_cues"], "post": info["post_cues"],
            "dropped": info["dropped_cues"], "duration": info["duration_s"],
            "audio_url": f"/audio/{self.day}/{fname}", "llm_model": res.get("llm_model", self.llm.model),
            "timing": {"llm_s": round(t_llm, 2), "tts_s": round(time.time() - t0 - t_llm, 2), "total_s": round(time.time() - t0, 2)},
        }
        self.history.append({"question": q, "answer": item.plain})
        with (self.dir / "log.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({**out, "context": req.get("context"), "requests": json.loads(info["requests"]),
                                "time": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False) + "\n")
        print(f"[{stamp}] Q: {q}\n         A: {item.plain}  (확신도 {conf:.2f} → {cond_id}, {provider}/{mode}, {out['timing']['total_s']}s)")
        return out


def make_handler(app: Assistant):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # 접속 로그는 생략
            pass

        def _json(self, code: int, obj: dict):
            body = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/health":
                return self._json(200, app.health())
            m = re.fullmatch(r"/audio/(\d{8})/([\w.\-]+\.wav)", self.path)
            if m:
                f = ROOT / "out" / "live" / m.group(1) / "audio" / m.group(2)
                if f.exists():
                    data = f.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            self._json(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/ask":
                return self._json(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                req = json.loads(self.rfile.read(n) or b"{}")
                self._json(200, app.ask(req))
            except Exception as e:
                msg = str(e)
                if "402" in msg or "prepayment credits" in msg:
                    msg = "Gemini 크레딧이 없어요 (402). AI Studio 프로젝트 결제·크레딧을 확인하세요."
                elif "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    msg = "Gemini 사용 한도를 넘었어요 (429). 잠시 뒤 다시 시도하거나 한도를 확인하세요."
                else:
                    traceback.print_exc()
                    msg = f"{type(e).__name__}: {e}"
                print("  오류:", msg)
                self._json(500, {"error": msg})
    return H


def serve(port: int = 8766, llm: str | None = None) -> None:
    from .app_export import lan_ip
    app = Assistant(llm)
    h = app.health()
    print(f"LLM: {h['llm']} · TTS: {', '.join(h['providers'])} (기본 {h['default_provider']}/{h['default_mode']})")
    print(f"자동 단서 규칙: " + " / ".join(f"확신도≥{r['min']} → {r['condition']}" for r in h["auto_map"]))
    print(f"\n폰 앱 > 대화 탭 > 서버 주소:  http://{lan_ip()}:{port}\n(같은 Wi-Fi, 끝내려면 Ctrl+C)\n")
    # 같은 Wi-Fi 의 앱이 주소 없이도 찾을 수 있게 Bonjour 로 알려요 (macOS 내장 dns-sd)
    import subprocess
    bonjour = None
    try:
        bonjour = subprocess.Popen(["dns-sd", "-R", "VoiceCueLab", "_voicecue._tcp", "local", str(port),
                                    f"url=http://{lan_ip()}:{port}"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("Bonjour 광고 중: _voicecue._tcp (앱이 자동으로 찾아요)")
        import atexit
        import signal
        atexit.register(bonjour.terminate)
        signal.signal(signal.SIGTERM, lambda *_: (bonjour.terminate(), exit(0)))
    except OSError:
        pass
    with ThreadingHTTPServer(("0.0.0.0", port), make_handler(app)) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\n종료")
        finally:
            if bonjour:
                bonjour.terminate()
