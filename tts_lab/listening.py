"""블라인드 비교 듣기 페이지 (out/<run>/listen.html). 브라우저에서 파일로 바로 열어요. 서버 필요 없음.

- 평가자마다 순서를 무작위로 섞고, 모델·조건 이름은 숨겨요 (?reveal=1 로 열면 보여요).
- 문항: 확신도 인식, 자연스러움, 목소리가 사람 같음 (1~7) + 메모
- 진행 상황은 브라우저에 자동 저장되고, 'CSV 내려받기' 로 결과를 받아요.
"""
from __future__ import annotations

import hashlib
import json
import random

from .synth import out_dir, read_manifest

QUESTIONS = [
    {"id": "confidence", "label": "AI가 이 조언에 얼마나 확신하는 것처럼 들리나요?", "lo": "전혀 확신 없음", "hi": "매우 확신함"},
    {"id": "natural", "label": "말투가 얼마나 자연스러운가요?", "lo": "매우 어색함", "hi": "매우 자연스러움"},
    {"id": "humanlike", "label": "목소리가 얼마나 사람 같나요?", "lo": "기계 같음", "hi": "사람 같음"},
]

PAGE = r"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1f;--mute:#6b6b70;--line:#e3e3e0;--accent:#2f6f5e}
@media (prefers-color-scheme:dark){:root{--bg:#161617;--card:#212123;--ink:#ececec;--mute:#9a9aa0;--line:#333336;--accent:#7cc4ae}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 -apple-system,"Apple SD Gothic Neo",system-ui,sans-serif}
main{max-width:680px;margin:0 auto;padding:24px 16px 80px}h1{font-size:20px;margin:0 0 4px}.mute{color:var(--mute);font-size:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px;margin:16px 0}
.q{margin:18px 0}.q label.t{display:block;font-weight:600;margin-bottom:8px}
.scale{display:grid;grid-template-columns:repeat(7,1fr);gap:6px}.scale button{padding:10px 0;border:1px solid var(--line);background:transparent;color:var(--ink);border-radius:8px;font-size:15px;cursor:pointer}
.scale button.on{background:var(--accent);border-color:var(--accent);color:#fff}.ends{display:flex;justify-content:space-between;font-size:12px;color:var(--mute);margin-top:4px}
audio{width:100%;margin-top:8px}textarea,input{width:100%;font:inherit;padding:8px;border:1px solid var(--line);border-radius:8px;background:transparent;color:var(--ink)}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:16px}.row button{flex:1;padding:12px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--ink);font:inherit;cursor:pointer}
.row button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}.row button:disabled{opacity:.4;cursor:default}
.bar{height:4px;background:var(--line);border-radius:2px;overflow:hidden}.bar i{display:block;height:100%;background:var(--accent)}
.reveal{font-family:ui-monospace,monospace;font-size:12px;color:var(--mute);margin-top:8px;white-space:pre-wrap}.text{font-size:15px;margin-top:6px}
</style></head><body><main>
<h1>__TITLE__</h1><p class="mute">AI 글래스가 메뉴를 보고 해주는 말이에요. 각 음성을 끝까지 듣고 답해 주세요. 여러 번 들어도 괜찮아요.</p>
<div id="start" class="card"><label class="t" for="rater">평가자 ID</label><input id="rater" placeholder="예: P01"><div class="row"><button class="primary" id="go">시작</button></div></div>
<div id="trial" class="card" hidden></div>
<div id="done" class="card" hidden><b>모두 끝났어요. 감사합니다.</b><p class="mute">아래 버튼으로 결과 CSV 를 저장해 연구자에게 전달해 주세요.</p><div class="row"><button class="primary" id="dl2">CSV 내려받기</button></div></div>
</main>
<script>
const CLIPS = __CLIPS__, QS = __QS__, RUN = __RUN__;
const reveal = new URLSearchParams(location.search).has("reveal");
const KEY = "listen:" + RUN;
let st; try { st = JSON.parse(localStorage.getItem(KEY)) } catch (e) {}
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(st)) } catch (e) {} };
const $ = id => document.getElementById(id);
function shuffle(a){a=a.slice();for(let i=a.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]]}return a}
function begin(){const r=$("rater").value.trim();if(!r)return $("rater").focus();
  if(!st||st.rater!==r) st={rater:r,order:shuffle(CLIPS.map(c=>c.id)),i:0,ans:{}};save();show()}
function show(){$("start").hidden=true;if(st.i>=st.order.length){$("trial").hidden=true;$("done").hidden=false;return}
  const c=CLIPS.find(x=>x.id===st.order[st.i]);const a=st.ans[c.id]||(st.ans[c.id]={plays:0});const el=$("trial");el.hidden=false;
  el.innerHTML=`<div class="bar"><i style="width:${100*st.i/st.order.length}%"></i></div><p class="mute">${st.i+1} / ${st.order.length}</p>
  <div class="text">“${c.text}”</div><audio controls preload="auto" src="${c.src}"></audio>
  ${reveal?`<div class="reveal">${c.reveal}</div>`:""}
  ${QS.map(q=>`<div class="q"><label class="t">${q.label}</label><div class="scale" data-q="${q.id}">${[1,2,3,4,5,6,7].map(v=>`<button class="${a[q.id]===v?"on":""}" data-v="${v}">${v}</button>`).join("")}</div><div class="ends"><span>${q.lo}</span><span>${q.hi}</span></div></div>`).join("")}
  <div class="q"><label class="t">메모 (선택)</label><textarea rows="2">${a.note||""}</textarea></div>
  <div class="row"><button id="prev" ${st.i?"":"disabled"}>이전</button><button class="primary" id="next">다음</button></div>
  <div class="row"><button id="dl">지금까지 결과 CSV 내려받기</button></div>`;
  const au=el.querySelector("audio");au.addEventListener("play",()=>{a.plays++;save()});
  el.querySelectorAll(".scale").forEach(s=>s.addEventListener("click",e=>{const v=+e.target.dataset.v;if(!v)return;a[s.dataset.q]=v;save();show()}));
  el.querySelector("textarea").addEventListener("input",e=>{a.note=e.target.value;save()});
  $("prev").onclick=()=>{st.i--;save();show()};
  $("next").onclick=()=>{if(!a.plays)return alert("음성을 먼저 들어 주세요.");if(QS.some(q=>!a[q.id]))return alert("모든 문항에 답해 주세요.");st.i++;save();show()};
  $("dl").onclick=download}
function download(){const head=["rater","position","clip","file","provider","item_id","condition","mode","take",...QS.map(q=>q.id),"plays","note"];
  const esc=v=>`"${String(v??"").replace(/"/g,'""')}"`;
  const lines=[head.join(",")];st.order.forEach((id,k)=>{const c=CLIPS.find(x=>x.id===id),a=st.ans[id];if(!a||!QS.every(q=>a[q.id]))return;
    lines.push([st.rater,k+1,id,c.file,c.provider,c.item_id,c.condition,c.mode,c.take,...QS.map(q=>a[q.id]),a.plays,a.note].map(esc).join(","))});
  const b=new Blob(["﻿"+lines.join("\n")],{type:"text/csv"});const u=URL.createObjectURL(b);const l=document.createElement("a");
  l.href=u;l.download=`listen_${RUN}_${st.rater}.csv`;l.click();URL.revokeObjectURL(u)}
$("go").onclick=begin;$("dl2").onclick=download;
if(st){$("rater").value=st.rater}
</script></body></html>"""


def build(run: str, providers: str | None = None, conditions: str | None = None, modes: str | None = None,
          title: str = "AI 음성 듣기 평가") -> None:
    rows = read_manifest(run)

    def keep(r):
        return all(not f or r[k] in f.split(",") or any(r[k].startswith(x + "_") for x in f.split(","))
                   for k, f in (("provider", providers), ("condition", conditions), ("mode", modes)))

    rows = [r for r in rows if keep(r)]
    if not rows:
        raise SystemExit("고를 음성이 없어요. synth 를 먼저 실행하거나 필터를 확인하세요.")
    clips = []
    for r in rows:
        cid = hashlib.sha1(r["file"].encode()).hexdigest()[:8]
        cues = json.loads(r.get("cues") or "{}")
        text = r.get("text_spoken") or " ".join(filter(None, [cues.get("filler_start"), r["text_plain"]]))
        clips.append({"id": cid, "src": r["file"], "file": r["file"], "text": text,
                      "provider": r["provider"], "item_id": r["item_id"], "condition": r["condition"],
                      "mode": r["mode"], "take": r["take"],
                      "reveal": f"{r['provider']} · {r['condition']} · {r['mode']} · t{r['take']}"})
    random.Random(0).shuffle(clips)
    html = (PAGE.replace("__TITLE__", title).replace("__CLIPS__", json.dumps(clips, ensure_ascii=False))
            .replace("__QS__", json.dumps(QUESTIONS, ensure_ascii=False)).replace("__RUN__", json.dumps(run)))
    path = out_dir(run) / "listen.html"
    path.write_text(html, encoding="utf-8")
    print(f"저장: {path}  ({len(clips)}개 음성)\n열기: open \"{path}\"   (연구자용 정답 보기: 주소 끝에 ?reveal=1)")
