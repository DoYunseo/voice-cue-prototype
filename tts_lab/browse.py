"""생성된 음성 둘러보기 페이지 (out/<run>/index.html). 브라우저에서 파일로 바로 열어요.

문장을 고르면 조건(행) × 모델(열) 표가 나오고, 각 칸에서 재생·파형·피치 곡선·휴지 구간·C0 대비 측정값을 볼 수 있어요.
모든 파형은 같은 시간축이라 응답 지연과 휴지 길이를 눈으로 비교할 수 있어요.
"""
from __future__ import annotations

import json

import numpy as np
import parselmouth
from parselmouth.praat import call

from .analyze import METRICS, measure, spoken_text
from .cues import load_conditions, load_items
from .synth import out_dir, read_manifest

ENV_STEP = 0.02  # 파형 해상도 (초)
F0_STEP = 0.02


def trace(path, min_pause_ms=150):
    snd = parselmouth.Sound(str(path))
    x, sr = snd.values[0], snd.sampling_frequency
    hop = int(sr * ENV_STEP)
    n = len(x) // hop
    rms = np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms / (rms.max() + 1e-12))
    env = np.clip((db + 50) / 50, 0, 1)
    pitch = snd.to_pitch_ac(time_step=F0_STEP, pitch_floor=75, pitch_ceiling=500)
    f0 = pitch.selected_array["frequency"]
    st = [round(float(12 * np.log2(f / 100)), 2) if f > 0 else None for f in f0]
    tg = call(snd, "To TextGrid (silences)", 100, 0.0, -25.0, min_pause_ms / 1000, 0.05, "silent", "sounding")
    k = int(call(tg, "Get number of intervals", 1))
    iv = [(call(tg, "Get start time of interval", 1, i), call(tg, "Get end time of interval", 1, i),
           call(tg, "Get label of interval", 1, i)) for i in range(1, k + 1)]
    snd_iv = [(a, b) for a, b, l in iv if l == "sounding"]
    pauses, lead = [], None
    if snd_iv:
        on, off = snd_iv[0][0], snd_iv[-1][1]
        lead = round(on, 3)
        pauses = [[round(a, 3), round(b, 3)] for a, b, l in iv if l == "silent" and a >= on and b <= off]
    return {"dur": round(snd.duration, 3), "env": [round(float(v), 3) for v in env],
            "f0": st, "f0_t0": round(float(pitch.xs()[0]), 4) if len(f0) else 0, "lead": lead, "pauses": pauses}


def collect(run: str, rows: list[dict] | None = None) -> dict:
    """manifest + 음향 측정 + 파형/피치 궤적 → 페이지와 iOS 앱이 같이 쓰는 데이터."""
    rows = read_manifest(run) if rows is None else rows
    if not rows:
        raise SystemExit(f"out/{run}/manifest.csv 가 없어요. 먼저 synth 를 실행하세요.")
    d = out_dir(run)
    items = {i.id: i for i in load_items()}
    conds = {c.id: c for c in load_conditions()}
    clips = []
    for n, r in enumerate(rows, 1):
        print(f"\r분석 {n}/{len(rows)}", end="", flush=True)
        m = measure(d / r["file"], spoken_text(r))
        clips.append({"spoken": spoken_text(r),
            "file": r["file"], "provider": r["provider"], "item": r["item_id"], "cond": r["condition"],
            "mode": r["mode"], "take": int(r["take"]), "requests": json.loads(r.get("requests") or "[]"),
            "native": r.get("native_cues", ""), "post": r.get("post_cues", ""), "dropped": r.get("dropped_cues", ""),
            "identity": json.loads(r.get("identity") or "{}"),
            "m": {k: m.get(k) for k in METRICS}, **trace(d / r["file"]),
        })
    print()
    base = {(c["provider"], c["item"], c["mode"], c["take"]): c for c in clips if c["cond"].startswith("C0")}
    for c in clips:
        b = base.get((c["provider"], c["item"], c["mode"], c["take"]))
        c["delta"] = {k: (round(c["m"][k] - b["m"][k], 2) if b and c["m"].get(k) is not None and b["m"].get(k) is not None else None)
                      for k in METRICS} if b and b is not c else None
    meta = {
        "run": run,
        "items": [{"id": i, "text": items[i].plain if i in items else next(c for c in rows if c["item_id"] == i)["text_plain"],
                   "meta": items[i].meta if i in items else {}} for i in dict.fromkeys(r["item_id"] for r in rows)],
        "conds": [{"id": cid, "desc": conds[cid].desc if cid in conds else "", "cues": conds[cid].cues.to_dict() if cid in conds else {}}
                  for cid in sorted(dict.fromkeys(r["condition"] for r in rows),
                                    key=lambda c: (list(conds).index(c) if c in conds else 999, c))],
        "providers": list(dict.fromkeys(r["provider"] for r in rows)),
        "modes": list(dict.fromkeys(r["mode"] for r in rows)),
    }
    return {"meta": meta, "clips": clips}


def build(run: str) -> None:
    data = collect(run)
    d = out_dir(run)
    html = PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    html = html.replace("__RUN__", run)
    path = d / "index.html"
    path.write_text(html, encoding="utf-8")
    print(f"저장: {path}  ({len(data['clips'])}개 음성)\n열기: open \"{path}\"")


PAGE = r"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Voice Cue Browser</title>
<style>
:root{--bg:#f6f5f2;--card:#fff;--ink:#1c1c1e;--mute:#6e6e73;--line:#e4e2dd;--soft:#efede8;
--wave:#9aa3ad;--pitch:#1f6f8b;--pause:#f2c46d55;--lead:#c9c4ff55;--play:#d1495b;--accent:#1f6f8b;--up:#2e7d4f;--down:#b5452f}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#141416;--card:#1e1e21;--ink:#ececee;--mute:#9b9ba1;--line:#323236;--soft:#26262a;
--wave:#5f6670;--pitch:#6cc3e0;--pause:#f2c46d40;--lead:#9d94ff40;--play:#ff6b7d;--accent:#6cc3e0;--up:#6fcf97;--down:#f08a6c}}
:root[data-theme="dark"]{--bg:#141416;--card:#1e1e21;--ink:#ececee;--mute:#9b9ba1;--line:#323236;--soft:#26262a;
--wave:#5f6670;--pitch:#6cc3e0;--pause:#f2c46d40;--lead:#9d94ff40;--play:#ff6b7d;--accent:#6cc3e0;--up:#6fcf97;--down:#f08a6c}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 -apple-system,"Apple SD Gothic Neo",system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:14px 16px 10px}
h1{font-size:17px;margin:0 0 2px;font-weight:650}.mute{color:var(--mute)}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden;background:var(--card)}
.seg button{border:0;background:transparent;color:var(--ink);padding:6px 10px;font:inherit;cursor:pointer}
.seg button.on{background:var(--accent);color:var(--bg)}
select{font:inherit;padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);max-width:100%}
label.chk{display:inline-flex;gap:4px;align-items:center;padding:4px 8px;border:1px solid var(--line);border-radius:999px;background:var(--card);cursor:pointer;user-select:none}
.sentence{margin-top:10px;font-size:16px}.sentence .tag{font-size:12px;color:var(--mute);margin-left:6px}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--mute);margin-top:6px}
.legend i{display:inline-block;width:12px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}
main{padding:12px 16px 120px;overflow-x:auto}
table{border-collapse:separate;border-spacing:8px;margin:-8px}
th{font-weight:600;text-align:left;vertical-align:bottom;padding:0 4px;white-space:nowrap}
th.cond{vertical-align:top;width:170px;min-width:150px;white-space:normal;padding-top:8px}
th.cond small{display:block;font-weight:400;color:var(--mute);font-size:12px;margin-top:2px}
.chips{display:flex;flex-wrap:wrap;gap:3px;margin-top:5px}.chips span{font-size:11px;padding:1px 6px;border-radius:999px;background:var(--soft);color:var(--mute);font-weight:400}
td{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px;vertical-align:top;min-width:250px;width:300px}
td.empty{background:transparent;border-style:dashed;color:var(--mute);font-size:12px;text-align:center;vertical-align:middle}
td.playing{outline:2px solid var(--play);outline-offset:-1px}
.cell-top{display:flex;align-items:center;gap:8px}
.pb{width:30px;height:30px;border-radius:50%;border:0;background:var(--accent);color:var(--bg);cursor:pointer;flex:none;display:grid;place-items:center}
.pb svg{width:12px;height:12px;fill:currentColor}
.dur{font-variant-numeric:tabular-nums;color:var(--mute);font-size:12px}
.info{margin-left:auto;border:1px solid var(--line);background:transparent;color:var(--mute);border-radius:6px;font:inherit;font-size:12px;padding:2px 7px;cursor:pointer}
svg.viz{display:block;width:100%;height:70px;margin-top:6px;cursor:pointer}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:2px 6px;margin-top:6px;font-size:11px;font-variant-numeric:tabular-nums}
.metrics div{white-space:nowrap}.metrics b{display:block;font-weight:400;color:var(--mute);font-size:10px}
.up{color:var(--up)}.down{color:var(--down)}
.axis{font-size:10px;fill:var(--mute)}
#drawer{position:fixed;left:0;right:0;bottom:0;max-height:45vh;overflow:auto;background:var(--card);border-top:1px solid var(--line);padding:14px 16px;box-shadow:0 -6px 24px #0002;transform:translateY(100%);transition:transform .18s}
#drawer.open{transform:none}#drawer h3{margin:0 0 6px;font-size:15px}#drawer pre{white-space:pre-wrap;background:var(--soft);padding:8px;border-radius:8px;font-size:12px;margin:6px 0}
#drawer table{border-spacing:0;margin:0;font-size:12px}#drawer td,#drawer th{border:0;background:none;padding:2px 10px 2px 0;min-width:0;width:auto;font-variant-numeric:tabular-nums}
#close{float:right;border:1px solid var(--line);background:transparent;color:var(--ink);border-radius:6px;padding:2px 8px;cursor:pointer}
.kbd{font-size:11px;border:1px solid var(--line);border-radius:4px;padding:0 4px}
</style></head><body>
<header>
  <h1>Voice Cue Browser <span class="mute" style="font-weight:400">· __RUN__</span></h1>
  <div class="bar">
    <select id="item"></select>
    <span class="seg" id="modes"></span>
    <span id="provs" style="display:flex;gap:6px;flex-wrap:wrap"></span>
    <span class="seg" id="scale"><button data-v="shared" class="on" title="모든 칸 같은 시간축">같은 시간축</button><button data-v="fit">칸에 맞춤</button></span>
  </div>
  <div class="sentence" id="sentence"></div>
  <div class="legend"><span><i style="background:var(--wave)"></i>파형(음량)</span><span><i style="background:var(--pitch);height:3px"></i>피치(F0)</span>
  <span><i style="background:var(--lead)"></i>응답 지연</span><span><i style="background:var(--pause)"></i>내부 휴지</span>
  <span>Δ = 같은 모델 C0 대비 · 파형 클릭: 그 위치부터 재생 · <span class="kbd">space</span> 정지</span></div>
</header>
<main><table id="grid"></table></main>
<div id="drawer"><button id="close">닫기</button><div id="dbody"></div></div>
<script>
const DATA=__DATA__;const {meta,clips}=DATA;
const S={item:meta.items[0].id,mode:meta.modes[0],provs:new Set(meta.providers),scale:"shared"};
try{Object.assign(S,JSON.parse(localStorage.getItem("browse:"+meta.run)||"{}"));S.provs=new Set(S.provs||meta.providers)}catch(e){S.provs=new Set(meta.providers)}
if(!meta.items.some(i=>i.id===S.item))S.item=meta.items[0].id;if(!meta.modes.includes(S.mode))S.mode=meta.modes[0];
const save=()=>{try{localStorage.setItem("browse:"+meta.run,JSON.stringify({...S,provs:[...S.provs]}))}catch(e){}};
const $=id=>document.getElementById(id);
const audio=new Audio();let cur=null,raf=0;
const PLAY='<svg viewBox="0 0 12 12"><path d="M2 1l9 5-9 5z"/></svg>',STOP='<svg viewBox="0 0 12 12"><rect x="2" y="2" width="8" height="8"/></svg>';
const LABEL={onset_ms:["지연","ms"],pause_total_ms:["휴지","ms"],speech_rate:["속도","음절/s"],final_slope_st_s:["끝억양","st/s"],
  f0_sd_st:["피치변동","st"],f0_mean_hz:["F0","Hz"],articulation_rate:["조음속도","음절/s"],pause_count:["휴지수",""],pause_max_ms:["최대휴지","ms"],
  speech_dur_s:["발화길이","s"],f0_range_st:["피치범위","st"],intensity_db:["강도","dB"]};
const SHOW=["onset_ms","pause_total_ms","speech_rate","final_slope_st_s"];
function find(p,c){return clips.find(x=>x.provider===p&&x.item===S.item&&x.cond===c&&x.mode===S.mode&&x.take===0)}
function f0range(){const v=[];clips.forEach(c=>c.f0.forEach(x=>x!=null&&v.push(x)));v.sort((a,b)=>a-b);return[v[Math.floor(v.length*.02)]-1,v[Math.floor(v.length*.98)]+1]}
const [F0LO,F0HI]=f0range();
function viz(c,maxDur){const W=c.dur*1000,T=S.scale==="shared"?maxDur*1000:W,H=70,mid=34;
  let s=`<svg class="viz" viewBox="0 0 ${T} ${H}" preserveAspectRatio="none" data-f="${c.file}">`;
  if(c.lead)s+=`<rect x="0" y="0" width="${c.lead*1000}" height="${H}" fill="var(--lead)"/>`;
  c.pauses.forEach(([a,b])=>s+=`<rect x="${a*1000}" y="0" width="${(b-a)*1000}" height="${H}" fill="var(--pause)"/>`);
  let top="",bot="";c.env.forEach((v,i)=>{const x=(i+.5)*20,h=v*28;top+=`${x},${mid-h} `;bot=`${x},${mid+h} `+bot});
  s+=`<polygon points="${top}${bot}" fill="var(--wave)"/>`;
  let path="",pen=false;c.f0.forEach((v,i)=>{const x=(c.f0_t0+i*0.02)*1000;if(v==null){pen=false;return}
    const y=H-4-(v-F0LO)/(F0HI-F0LO)*(H-8);path+=(pen?"L":"M")+x.toFixed(0)+","+y.toFixed(1);pen=true});
  s+=`<path d="${path}" fill="none" stroke="var(--pitch)" stroke-width="2.2" vector-effect="non-scaling-stroke"/>`;
  s+=`<line class="ph" x1="-10" x2="-10" y1="0" y2="${H}" stroke="var(--play)" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;return s}
function fmt(k,v,delta){if(v==null)return"–";const d=k.endsWith("ms")?0:2;const t=(delta&&v>0?"+":"")+Number(v).toFixed(d);
  if(!delta||Math.abs(v)<(k.endsWith("ms")?40:0.05))return t;return`<span class="${v>0?"up":"down"}">${t}</span>`}
function cueChips(c){const q=c.cues||{},o=[];if(q.lead_ms&&q.lead_ms!==300)o.push(`지연 ${q.lead_ms}ms`);if(q.filler_start)o.push(`앞 “${q.filler_start}”`);
  if(q.pause_start_ms)o.push(`filler 뒤 ${q.pause_start_ms}ms`);if(q.filler_mid)o.push(`중간 “${q.filler_mid}”`);if(q.pause_mid_ms)o.push(`중간 휴지 ${q.pause_mid_ms}ms`);
  if(q.repeat_mid)o.push(q.repeat_mid==="word"?"단어 반복":"음절 반복");if(q.stutter_mid_ms)o.push(`음성 반복 ${q.stutter_mid_ms}ms`);
  if(q.rate&&q.rate!==1)o.push(`속도 ×${q.rate}`);if(q.pitch_st)o.push(`피치 ${q.pitch_st}st`);if(q.final_rise_st)o.push(`끝 +${q.final_rise_st}st`);if(q.style)o.push(`말투 ${q.style}`);
  return o.length?`<div class="chips">${o.map(x=>`<span>${x}</span>`).join("")}</div>`:""}
function render(){save();stop();
  $("item").innerHTML=meta.items.map(i=>`<option value="${i.id}" ${i.id===S.item?"selected":""}>${i.id} · ${i.text}</option>`).join("");
  $("modes").innerHTML=meta.modes.map(m=>`<button data-v="${m}" class="${m===S.mode?"on":""}">${m}</button>`).join("");
  $("provs").innerHTML=meta.providers.map(p=>`<label class="chk"><input type="checkbox" value="${p}" ${S.provs.has(p)?"checked":""}>${p}</label>`).join("");
  [...$("scale").children].forEach(b=>b.classList.toggle("on",b.dataset.v===S.scale));
  const it=meta.items.find(i=>i.id===S.item);const mt=it.meta||{};
  $("sentence").innerHTML=`“${it.text}”`+(mt.advice_correct!=null?`<span class="tag">조언 ${mt.advice_correct?"맞음":"틀림"}</span>`:"")+(mt.topic?`<span class="tag">${mt.topic}</span>`:"");
  const provs=meta.providers.filter(p=>S.provs.has(p));
  const shown=clips.filter(c=>c.item===S.item&&c.mode===S.mode&&S.provs.has(c.provider));const maxDur=Math.max(1,...shown.map(c=>c.dur));
  let h=`<tr><th></th>${provs.map(p=>`<th>${p}</th>`).join("")}</tr>`;
  meta.conds.forEach(cd=>{h+=`<tr><th class="cond">${cd.id}<small>${cd.desc||""}</small>${cueChips(cd)}</th>`;
    provs.forEach(p=>{const c=find(p,cd.id);if(!c){h+=`<td class="empty">없음</td>`;return}
      const D=c.delta;h+=`<td data-f="${c.file}"><div class="cell-top"><button class="pb" data-f="${c.file}" aria-label="재생">${PLAY}</button>
      <span class="dur" title="${c.spoken}">${c.dur.toFixed(2)}s</span>${c.dropped?`<span class="dur" title="이 모델이 표현 못 한 단서">⚠ ${c.dropped} 미적용</span>`:""}
      <button class="info" data-i="${c.file}">자세히</button></div>${viz(c,maxDur)}
      <div class="metrics">${SHOW.map(k=>`<div><b>${D?"Δ":""}${LABEL[k][0]}</b>${fmt(k,D?D[k]:c.m[k],!!D)}</div>`).join("")}</div></td>`});h+="</tr>"});
  $("grid").innerHTML=h}
function stop(){audio.pause();cancelAnimationFrame(raf);if(cur){const td=document.querySelector(`td[data-f="${cur}"]`);if(td){td.classList.remove("playing");td.querySelector(".pb").innerHTML=PLAY;td.querySelector(".ph").setAttribute("x1",-10);td.querySelector(".ph").setAttribute("x2",-10)}}cur=null}
function play(f,at=0){const again=cur===f&&at===0;stop();if(again)return;cur=f;audio.src=f;audio.currentTime=at;audio.play();
  const td=document.querySelector(`td[data-f="${f}"]`);td.classList.add("playing");td.querySelector(".pb").innerHTML=STOP;const ph=td.querySelector(".ph");
  const tick=()=>{const x=audio.currentTime*1000;ph.setAttribute("x1",x);ph.setAttribute("x2",x);if(!audio.paused)raf=requestAnimationFrame(tick)};tick()}
audio.onended=stop;
document.addEventListener("click",e=>{const pb=e.target.closest(".pb");if(pb)return play(pb.dataset.f);
  const sv=e.target.closest("svg.viz");if(sv){const r=sv.getBoundingClientRect(),vb=sv.viewBox.baseVal;const t=(e.clientX-r.left)/r.width*vb.width/1000;
    const c=clips.find(x=>x.file===sv.dataset.f);return play(c.file,Math.min(Math.max(0,t),c.dur-0.05))}
  const inf=e.target.closest(".info");if(inf)return detail(inf.dataset.i);
  const sb=e.target.closest("#modes button,#scale button");if(sb){if(sb.parentNode.id==="modes")S.mode=sb.dataset.v;else S.scale=sb.dataset.v;render()}});
$("item").onchange=e=>{S.item=e.target.value;render()};
$("provs").onchange=e=>{e.target.checked?S.provs.add(e.target.value):S.provs.delete(e.target.value);render()};
$("close").onclick=()=>$("drawer").classList.remove("open");
document.addEventListener("keydown",e=>{if(e.code==="Space"&&e.target.tagName!=="SELECT"&&e.target.tagName!=="INPUT"){e.preventDefault();stop()}
  if(e.key==="Escape")$("drawer").classList.remove("open")});
function detail(f){const c=clips.find(x=>x.file===f);const esc=s=>String(s).replace(/[&<>]/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[m]));
  $("dbody").innerHTML=`<h3>${c.provider} · ${c.item} · ${c.cond} · ${c.mode}</h3><div class="mute">${esc(JSON.stringify(c.identity))}</div>
  <div style="margin-top:6px">모델이 표현: <b>${c.native||"–"}</b> · 하네스 후처리: <b>${c.post||"–"}</b> · 미적용: <b>${c.dropped||"–"}</b></div>
  <div class="mute" style="margin-top:8px">모델에 보낸 요청 (${c.requests.length}개${c.requests.length>1?", 무음으로 이어붙임":""})</div>
  ${c.requests.map(r=>`<pre>${esc(r.text)}\n<span class="mute">${esc(JSON.stringify(r.params))}</span></pre>`).join("")}
  <table><tr><th>측정</th><th>값</th><th>Δ C0</th></tr>${Object.keys(LABEL).map(k=>`<tr><td>${LABEL[k][0]} <span class="mute">${LABEL[k][1]}</span></td><td>${fmt(k,c.m[k])}</td><td>${c.delta?fmt(k,c.delta[k],true):"–"}</td></tr>`).join("")}</table>
  <div class="mute" style="margin-top:6px">${c.file}</div>`;$("drawer").classList.add("open")}
render();
</script></body></html>"""
