"""Build the static candidate-selection hub from a hub_data.json export.

Reads the real matcher/shortlist export and writes a single self-contained
index.html with the data embedded, so it opens from disk with no server. In
production the Select/Reject/Submit actions call the MCP tools
(recruit_set_candidate_status, recruit_submit_selected); here they update the
slate in memory and surface the exact tool payload, so the loop is visible.
"""
import json, os, html

HERE = os.path.dirname(os.path.abspath(__file__))
data = json.load(open(os.path.join(os.path.dirname(HERE), "hub_data.json")))

HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Recruit Ops — Candidate Selection Hub</title>
<style>
  :root{
    --ink:#0f1722; --ink-2:#33414f; --muted:#6b7a8d; --line:#e5e9f0;
    --bg:#f6f8fb; --card:#ffffff; --accent:#1f6f6b; --accent-2:#0d4d49;
    --strong:#15803d; --strong-bg:#e7f6ec; --possible:#b45309; --possible-bg:#fdf3e3;
    --weak:#6b7280; --weak-bg:#eef0f3; --sel:#1f6f6b; --sel-bg:#e4f1f0; --rej:#b42318; --rej-bg:#fdecea;
    --shadow:0 1px 2px rgba(16,24,40,.04),0 8px 24px rgba(16,24,40,.06);
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);-webkit-font-smoothing:antialiased}
  a{color:inherit}
  .wrap{max-width:1080px;margin:0 auto;padding:0 24px}
  header.top{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.86);backdrop-filter:saturate(1.4) blur(8px);border-bottom:1px solid var(--line)}
  .top .wrap{display:flex;align-items:center;justify-content:space-between;height:60px}
  .brand{display:flex;align-items:center;gap:10px;font-weight:650;letter-spacing:.2px}
  .brand .dot{width:22px;height:22px;border-radius:6px;background:linear-gradient(135deg,var(--accent),var(--accent-2));display:inline-block}
  .brand small{display:block;font-weight:500;color:var(--muted);font-size:11px;letter-spacing:.3px;margin-top:-2px}
  .tag{font-size:11px;color:var(--accent-2);background:var(--sel-bg);border:1px solid #cfe6e3;padding:4px 9px;border-radius:999px;font-weight:600}

  .hero{padding:30px 0 8px}
  .crumbs{font-size:12.5px;color:var(--muted);margin-bottom:10px}
  .hero h1{margin:0 0 4px;font-size:24px;letter-spacing:-.2px}
  .hero .sub{color:var(--ink-2);font-size:14.5px}
  .jobcard{display:grid;grid-template-columns:1.1fr .9fr;gap:18px;background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow);padding:18px 20px;margin:16px 0 8px}
  .jobcard h3{margin:0 0 8px;font-size:13px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted)}
  .facts{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:13.5px;color:var(--ink-2)}
  .facts b{color:var(--ink);font-weight:600}
  .chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}
  .chip{font-size:12px;padding:3px 9px;border-radius:999px;background:#eef2f7;color:#3b4a5a;border:1px solid #e2e8f0}
  .chip.req{background:#eaf2ff;border-color:#d6e4ff;color:#1d4ed8}
  .chip.nice{background:#f4f0ff;border-color:#e7defc;color:#6d28d9}

  .slatebar{display:flex;align-items:center;justify-content:space-between;margin:22px 0 10px}
  .slatebar h2{font-size:15px;margin:0;letter-spacing:-.1px}
  .slatebar .meta{font-size:12.5px;color:var(--muted)}

  .card{background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow);padding:16px 18px;margin-bottom:14px;transition:border-color .15s,opacity .15s}
  .card.rejected{opacity:.55}
  .card.selected{border-color:#a9d6d2;box-shadow:0 0 0 1px #a9d6d2,var(--shadow)}
  .row{display:flex;gap:16px;align-items:flex-start}
  .rank{font-variant-numeric:tabular-nums;color:var(--muted);font-weight:700;font-size:13px;width:24px;padding-top:8px}
  .score{flex:0 0 auto;width:62px;height:62px;border-radius:14px;display:flex;flex-direction:column;align-items:center;justify-content:center;font-weight:750}
  .score .n{font-size:22px;line-height:1}
  .score .b{font-size:10px;text-transform:uppercase;letter-spacing:.5px;margin-top:2px;font-weight:700}
  .score.strong{background:var(--strong-bg);color:var(--strong)}
  .score.possible{background:var(--possible-bg);color:var(--possible)}
  .score.weak{background:var(--weak-bg);color:var(--weak)}
  .main{flex:1;min-width:0}
  .nm{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
  .nm h3{margin:0;font-size:16.5px;letter-spacing:-.2px}
  .pill{font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;text-transform:uppercase;letter-spacing:.4px}
  .pill.candidate{background:#eef0f3;color:#5b6776}
  .pill.selected{background:var(--sel-bg);color:var(--accent-2)}
  .pill.submitted{background:#e6efff;color:#1d4ed8}
  .pill.rejected{background:var(--rej-bg);color:var(--rej)}
  .who{color:var(--muted);font-size:13px;margin-top:3px}
  .rationale{color:var(--ink-2);font-size:14px;margin:9px 0 4px;line-height:1.5}
  .skills{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 2px}
  .toggle{margin-top:8px;font-size:12.5px;color:var(--accent-2);background:none;border:none;cursor:pointer;padding:0;font-weight:600}
  .breakdown{display:none;margin-top:10px;border-top:1px dashed var(--line);padding-top:10px}
  .breakdown.open{display:block}
  .comp{margin:7px 0}
  .comp .lbl{display:flex;justify-content:space-between;font-size:12.5px;color:var(--ink-2);margin-bottom:3px}
  .comp .lbl b{color:var(--ink)}
  .bar{height:7px;background:#eef0f3;border-radius:6px;overflow:hidden}
  .bar > i{display:block;height:100%;background:linear-gradient(90deg,var(--accent),var(--accent-2));border-radius:6px}
  .comp .detail{font-size:12px;color:var(--muted);margin-top:3px}
  .note{font-size:12.5px;color:var(--accent-2);background:var(--sel-bg);border:1px solid #cfe6e3;border-radius:8px;padding:6px 9px;margin-top:9px}
  .actions{display:flex;gap:8px;margin-top:12px}
  .btn{font:inherit;font-size:13px;font-weight:600;padding:7px 14px;border-radius:9px;border:1px solid var(--line);background:#fff;color:var(--ink);cursor:pointer;transition:.12s}
  .btn:hover{border-color:#cdd6e2}
  .btn.sel{background:var(--accent);border-color:var(--accent);color:#fff}
  .btn.sel:hover{background:var(--accent-2)}
  .btn.rej:hover{border-color:#e7b3ad;color:var(--rej)}
  .btn.ghost{color:var(--muted)}

  .submitbar{position:sticky;bottom:0;z-index:15;background:rgba(255,255,255,.9);backdrop-filter:blur(8px);border-top:1px solid var(--line);margin-top:18px}
  .submitbar .wrap{display:flex;align-items:center;justify-content:space-between;height:64px}
  .submitbar .count{font-size:14px;color:var(--ink-2)}
  .submitbar .count b{color:var(--ink)}
  .submit{font-size:14px;font-weight:650;padding:10px 18px;border-radius:10px;border:none;background:var(--accent);color:#fff;cursor:pointer}
  .submit:disabled{background:#c3ccd6;cursor:not-allowed}
  .footnote{color:var(--muted);font-size:12px;padding:20px 0 40px;line-height:1.6}
  dialog{border:none;border-radius:14px;box-shadow:0 24px 60px rgba(16,24,40,.28);padding:0;max-width:560px;width:92%}
  dialog::backdrop{background:rgba(15,23,34,.45)}
  .modal{padding:20px 22px}
  .modal h3{margin:0 0 6px;font-size:16px}
  .modal p{color:var(--muted);font-size:13px;margin:0 0 12px}
  pre{background:#0f1722;color:#d7e6e4;border-radius:10px;padding:14px;font-size:12px;overflow:auto;line-height:1.5;max-height:320px}
  .modal .x{margin-top:14px;text-align:right}
  @media(max-width:720px){.jobcard{grid-template-columns:1fr}.score{width:54px;height:54px}}
</style>
</head>
<body>
<header class="top"><div class="wrap">
  <div class="brand"><span class="dot"></span><span>Recruit Ops<small>Candidate Selection Hub</small></span></div>
  <span class="tag">Slate auto-built by Claude · MCP</span>
</div></header>

<div class="wrap">
  <section class="hero">
    <div class="crumbs" id="crumbs"></div>
    <h1 id="title"></h1>
    <div class="sub" id="subtitle"></div>

    <div class="jobcard">
      <div>
        <h3>Role</h3>
        <div class="facts" id="jobfacts"></div>
      </div>
      <div>
        <h3>Requirements</h3>
        <div class="chips" id="jobskills"></div>
      </div>
    </div>
  </section>

  <div class="slatebar">
    <h2>Ranked slate</h2>
    <div class="meta" id="slatemeta"></div>
  </div>
  <div id="slate"></div>
</div>

<div id="mineWrap" style="display:none;">
  <div class="slatebar" style="margin-top:26px;"><h2>Silver medalists — strong past candidates not yet on the slate</h2><div class="meta" id="mineMeta"></div></div>
  <div id="mine"></div>
</div>

<div class="submitbar"><div class="wrap">
  <div class="count" id="count"></div>
  <button class="submit" id="submitBtn">Submit selected to CRM</button>
</div></div>

<div class="wrap"><div class="footnote" id="foot"></div></div>

<dialog id="payload"><div class="modal">
  <h3>MCP call preview</h3>
  <p>In production the hub calls these tools directly. This is the exact payload your decisions generate.</p>
  <pre id="payloadText"></pre>
  <div class="x"><button class="btn" onclick="document.getElementById('payload').close()">Close</button></div>
</div></dialog>

<script>
const DATA = __DATA__;
const esc = s => String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const money = n => n==null?'—':'$'+Number(n).toLocaleString();
const reqSet = new Set((DATA.job.required_skills||[]).map(s=>s.toLowerCase()));
const state = DATA.entries.map(e=>({...e}));

function jobHeader(){
  const j=DATA.job;
  document.getElementById('crumbs').textContent = `${DATA.client_name}  ›  ${j.title}  ›  Shortlist ${DATA.shortlist_id}`;
  document.getElementById('title').textContent = j.title;
  document.getElementById('subtitle').innerHTML =
    `Client slate for <b>${esc(DATA.client_name)}</b> · ${state.length} candidates ranked by the matcher`;
  document.getElementById('jobfacts').innerHTML = [
    `<span>Seniority <b>${esc(j.seniority||'—')}</b></span>`,
    `<span>Work <b>${esc(j.work_pref||'—')}</b></span>`,
    `<span>Location <b>${esc(j.location||'—')}</b></span>`,
    `<span>Comp band <b>${money(j.comp_min)}–${money(j.comp_max)}</b></span>`,
  ].join('');
  document.getElementById('jobskills').innerHTML =
    (j.required_skills||[]).map(s=>`<span class="chip req">${esc(s)}</span>`).join('')+
    (j.nice_skills||[]).map(s=>`<span class="chip nice">${esc(s)} · nice</span>`).join('');
}

function card(e,i){
  const c=e.candidate||{};
  const skills=(c.skills||[]).map(s=>{
    const hit=reqSet.has(s.toLowerCase());
    return `<span class="chip ${hit?'req':''}">${esc(s)}</span>`;}).join('');
  const comps=(e.components||[]).map(m=>{
    const pct=Math.round(m.score*100);
    return `<div class="comp"><div class="lbl"><span>${esc(m.name.replace('_',' '))} <span style="color:var(--muted)">· weight ${Math.round(m.weight*100)}%</span></span><b>${pct}%</b></div>
      <div class="bar"><i style="width:${pct}%"></i></div>
      <div class="detail">${esc(m.detail)}</div></div>`;}).join('');
  const note = e.note ? `<div class="note">Note: ${esc(e.note)}</div>`:'';
  return `<div class="card ${e.status}" data-id="${e.candidate_id}">
    <div class="row">
      <div class="rank">${i+1}</div>
      <div class="score ${e.band}"><span class="n">${e.score}</span><span class="b">${e.band}</span></div>
      <div class="main">
        <div class="nm"><h3>${esc(e.candidate_name)}</h3><span class="pill ${e.status}">${e.status}</span></div>
        <div class="who">${esc(c.seniority||'')} · ${esc(c.work_pref||'')} · ${esc(c.location||'')} · seeks ${money(c.desired_comp)}</div>
        <div class="rationale">${esc(e.rationale)}</div>
        <div class="skills">${skills}</div>
        <button class="toggle" onclick="this.nextElementSibling.classList.toggle('open');this.textContent=this.nextElementSibling.classList.contains('open')?'Hide score breakdown':'Why this score ›'">Why this score ›</button>
        <div class="breakdown">${comps}</div>
        ${note}
        <div class="actions">
          <button class="btn sel" onclick="setStatus('${e.candidate_id}','selected')">Select</button>
          <button class="btn rej" onclick="setStatus('${e.candidate_id}','rejected')">Reject</button>
          <button class="btn ghost" onclick="setStatus('${e.candidate_id}','candidate')">Reset</button>
        </div>
      </div>
    </div></div>`;
}

function render(){
  document.getElementById('slate').innerHTML = state.map(card).join('');
  document.getElementById('slatemeta').textContent =
    `${state.filter(e=>e.band==='strong').length} strong · ${state.filter(e=>e.band==='possible').length} possible`;
  const sel=state.filter(e=>e.status==='selected'||e.status==='submitted').length;
  document.getElementById('count').innerHTML = `<b>${sel}</b> selected of ${state.length} on the slate`;
  document.getElementById('submitBtn').disabled = sel===0;
}
function setStatus(id,status){
  const e=state.find(x=>x.candidate_id===id); if(!e)return;
  e.status = e.status===status && status!=='candidate' ? 'candidate' : status;
  render();
}
document.getElementById('submitBtn').onclick=()=>{
  const sel=state.filter(e=>e.status==='selected');
  const payload={tool:"recruit_submit_selected",arguments:{shortlist_id:DATA.shortlist_id,
    candidates:sel.map(e=>({candidate_id:e.candidate_id,name:e.candidate_name,score:e.score}))}};
  document.getElementById('payloadText').textContent=JSON.stringify(payload,null,2);
  sel.forEach(e=>e.status='submitted'); render();
  document.getElementById('payload').showModal();
};
document.getElementById('foot').innerHTML =
  'Every score and rationale on this slate is computed by the deterministic matcher in <code>recruit_documenter/matcher.py</code> — the LLM extracts inputs, code decides the number. '+
  'Select / Reject / Submit map to <code>recruit_set_candidate_status</code> and <code>recruit_submit_selected</code>. Synthetic data only.';

// ---- live mode: use the API when served over HTTP, else embedded data ----
async function api(path, opts){ const r = await fetch(path, opts); if(!r.ok) throw new Error(r.status); return r.json(); }
let LIVE = false;
function applyShortlist(sl){
  state.length = 0; (sl.entries||[]).forEach(e => state.push({...e}));
  if(sl.client_name) DATA.client_name = sl.client_name;
  render();
}
function mineCard(m){
  const band = m.band || 'possible';
  const bg = band==='strong' ? 'var(--strong-bg)' : band==='possible' ? 'var(--possible-bg)' : 'var(--weak-bg)';
  const fg = band==='strong' ? 'var(--strong)' : band==='possible' ? 'var(--possible)' : 'var(--weak)';
  return `<div class="card" style="display:flex;align-items:center;gap:14px;">
    <div class="score ${band}" style="background:${bg};color:${fg};width:50px;height:50px;border-radius:12px;display:flex;flex-direction:column;align-items:center;justify-content:center;">
      <span style="font-size:18px;font-weight:750;">${m.score}</span></div>
    <div style="flex:1;min-width:0;">
      <div style="font-weight:500;">${esc(m.candidate_name)}</div>
      <div style="font-size:13px;color:var(--muted);">${esc(m.rationale||'')}</div>
    </div>
    <button class="btn sel" onclick="addToSlate('${m.candidate_id}')">Add to slate</button>
  </div>`;
}
function renderMine(list){
  const wrap=document.getElementById('mineWrap');
  if(!list || !list.length){ wrap.style.display='none'; return; }
  document.getElementById('mine').innerHTML = list.map(mineCard).join('');
  document.getElementById('mineMeta').textContent = `${list.length} surfaced from the full pool`;
  wrap.style.display='block';
}
async function loadMine(){
  if(!LIVE) return;
  try{ const r = await api('/api/shortlist/'+DATA.shortlist_id+'/mine'); renderMine(r.candidates||[]); }
  catch(e){ /* mining optional */ }
}
async function addToSlate(id){
  if(!LIVE) return;
  try{
    const sl = await api('/api/shortlist/'+DATA.shortlist_id+'/add',
      {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({candidate_id:id})});
    applyShortlist(sl); loadMine();
  }catch(e){}
}

async function initLive(){
  if(location.protocol === 'file:') return;            // opened from disk -> embedded
  try{
    const sl = await api('/api/shortlist/' + DATA.shortlist_id);
    applyShortlist(sl); LIVE = true; loadMine();
    const tag = document.querySelector('.tag'); if(tag) tag.textContent = 'Live \u00b7 connected to API';
  }catch(e){ /* API not present -> keep embedded data */ }
}
const _setStatus = setStatus;
setStatus = function(id, status){
  if(!LIVE) return _setStatus(id, status);
  const e = state.find(x => x.candidate_id === id);
  const next = (e && e.status === status && status !== 'candidate') ? 'candidate' : status;
  api('/api/shortlist/' + DATA.shortlist_id + '/status',
      {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({candidate_id:id, status:next})})
    .then(applyShortlist).catch(()=>{});
};
const _submit = document.getElementById('submitBtn').onclick;
document.getElementById('submitBtn').onclick = function(){
  if(!LIVE) return _submit();
  api('/api/shortlist/' + DATA.shortlist_id + '/submit',
      {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({crm:'mock'})})
    .then(r => { const el=document.getElementById('payloadText'); el.textContent = JSON.stringify(r, null, 2); document.getElementById('payload').showModal(); return api('/api/shortlist/' + DATA.shortlist_id); })
    .then(applyShortlist).catch(()=>{});
};

jobHeader(); render();
initLive();
</script>
</body>
</html>
"""
out = HTML.replace("__DATA__", json.dumps(data))
open(os.path.join(HERE,"index.html"),"w").write(out)
print("index.html written:", len(out), "bytes")
