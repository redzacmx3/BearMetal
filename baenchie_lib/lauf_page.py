"""Seite /lauf: Serverstatus, Läufe starten und verfolgen."""

PAGE = r"""<!doctype html><meta charset=utf-8><title>baenchie · Lauf starten</title>
<style>
body{font-family:sans-serif;margin:1rem;max-width:70rem}
.box{border:1px solid #ccc;border-radius:6px;padding:.6rem .9rem;margin-bottom:1rem}
.ok{color:#080}.bad{color:#b00}.warn{color:#a60}
fieldset{border:1px solid #ddd;margin:.4rem 0;padding:.4rem .7rem}legend{font-weight:bold}
label{margin-right:.8rem;white-space:nowrap;display:inline-block}
#models label{min-width:14rem}
#queue{border-collapse:collapse;margin:.4rem 0}#queue td,#queue th{border:1px solid #ccc;padding:.25rem .4rem;font-size:.85rem}
#queue button{font-size:.75rem;padding:.1rem .4rem;margin-right:.2rem}
pre{background:#111;color:#ddd;padding:.6rem;max-height:32rem;overflow:auto;font-size:.8rem;white-space:pre-wrap}
button{font-size:.95rem;padding:.3rem .8rem;margin-right:.4rem}
.hide{display:none}small{color:#666}
</style>
<p><a href='/'>← Übersicht</a> · <a href='/rangliste'>Rangliste</a> · <a href='/stats'>Statistik</a></p>
<h1>baenchie · Lauf starten</h1>

<div class=box><b>Status</b> <button onclick="loadStatus()" style="font-size:.8rem">neu prüfen</button>
<ul id=status><li>prüfe …</li></ul></div>

<div class=box id=formbox>
<fieldset><legend>Test</legend>
<label><input type=radio name=befehl value=aufgaben checked> Aufgaben <small>(Code, Extraktion, Kontext, Agent)</small></label>
<label><input type=radio name=befehl value=giraffe> Giraffe</label>
<label><input type=radio name=befehl value=parcours> Parcours <small>(Tempo)</small></label>
<label><input type=radio name=befehl value=korrektheit> Korrektheit <small>(Perplexity)</small></label>
</fieldset>
<fieldset><legend>Modelle <small><a href="#" onclick="all_('m',true);return false">alle</a> · <a href="#" onclick="all_('m',false);return false">keins</a></small></legend><div id=models></div></fieldset>
<fieldset><legend>Backends</legend>
<label><input type=checkbox name=b value=vulkan checked> Vulkan</label>
<label><input type=checkbox name=b value=rocm checked> ROCm</label>
<label><input type=checkbox id=ohne_neustart> laufenden Server nutzen, nicht neu starten <small>(nur erstes Backend, nur Aufgaben)</small></label>
</fieldset>
<fieldset id=opt_aufgaben><legend>Aufgaben</legend>
Profil <select id=profil></select>
<span id=bereiche></span>
Seed <input id=seed type=number value=1 min=0 style="width:5rem">
<label><input type=checkbox id=greedy> greedy (temperature 0)</label>
</fieldset>
<fieldset id=opt_parcours class=hide><legend>Parcours</legend>
Wiederholungen <input id=runs type=number value=3 min=1 max=10 style="width:4rem"></fieldset>
<p><button onclick="startJob(false)"><b>Einreihen</b></button>
<button onclick="startJob(true)">Selbsttest (Prüfer + Sandbox, ohne GPU)</button>
<span id=msg></span></p>
<p><small>Jobs kommen in die Warteschlange und starten nacheinander. Benchmarks starten den llama-Container neu (Backend-Wechsel) und brauchen Docker-Rechte.
Ein Lauf über alle Modelle und beide Backends dauert Stunden; das Fenster darf geschlossen werden.</small></p>
</div>

<div class=box><b>Warteschlange</b> <span id=qstate></span>
<button id=pausebtn onclick="pauseQ()" style="font-size:.8rem"></button>
<table id=queue><tr><th>Eingereiht</th><th>Test</th><th>Status</th><th>Dauer</th><th></th></tr></table>
<p><small>Es arbeitet immer nur ein Job, die übrigen warten. Jobs laufen weiter, wenn der Browser zu ist,
und auch nach einem Neustart von serve. Von der Konsole gestartete Läufe halten die Warteschlange an, bis sie fertig sind.</small></p></div>

<div class=box><b>Log</b> <span id=jobstate>–</span> <span id=ergebnis></span>
<div><small id=jobcmd></small></div>
<pre id=log></pre></div>

<script>
const $ = s => document.querySelector(s);
function all_(n, v){ document.querySelectorAll(`input[name=${n}]`).forEach(c => c.checked = v); }
function li(ok, label, text){ const c = ok===true?'ok':ok===false?'bad':'warn';
  return `<li><b>${label}:</b> <span class=${c}>${ok===true?'✔':ok===false?'✘':'?'} ${esc(text)}</span></li>`; }
function esc(s){ return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function dauer(s){ return s == null ? '' : `${Math.floor(s/3600) ? Math.floor(s/3600)+' h ' : ''}${Math.floor(s/60)%60} min`; }
let filled = false, shown = null, follow = true, paused = false;
async function loadStatus(){
  $('#status').innerHTML = '<li>prüfe …</li>';
  const s = await (await fetch('/api/status')).json();
  const l = s.llama;
  let h = li(l.ok, 'llama-server', `${l.url} ${l.text}` + (l.geladen && l.geladen.length ? ` · geladen: ${l.geladen.join(', ')}` : '')
              + (l.ok ? ` · ${s.models.length} Modelle` : ''));
  h += li(s.docker.ok, 'Docker', s.docker.text + (s.docker.backend ? ` · Backend ${s.docker.backend} (${s.docker.image})` : ''));
  h += li(s.gpu.ok, 'GPU', s.gpu.text);
  h += li(s.sandbox.ok ? true : null, 'Code-Sandbox', s.sandbox.text);
  $('#status').innerHTML = h;
  if (!filled) {
    filled = true;
    const live = new Set(s.models);
    $('#models').innerHTML = s.auswahl.models.map(m =>
      `<label><input type=checkbox name=m value="${esc(m)}"> ${esc(m)}${live.size && !live.has(m) ? ' <small>(nicht in /v1/models)</small>' : ''}</label>`).join('');
    $('#profil').innerHTML = s.auswahl.profile.map(p => `<option>${p}</option>`).join('');
    $('#bereiche').innerHTML = 'Bereiche ' + s.auswahl.bereiche.map(b =>
      `<label><input type=checkbox name=ber value=${b} checked> ${b}</label>`).join('');
  }
}
function showOpts(){ const b = document.querySelector('input[name=befehl]:checked').value;
  $('#opt_aufgaben').classList.toggle('hide', b !== 'aufgaben'); $('#opt_parcours').classList.toggle('hide', b !== 'parcours'); }
document.querySelectorAll('input[name=befehl]').forEach(r => r.onchange = showOpts);
const vals = n => [...document.querySelectorAll(`input[name=${n}]:checked`)].map(c => c.value);
async function api(path, body){
  const r = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  const j = await r.json(); if (!r.ok) { alert(j.error); return null; } return j;
}
async function startJob(selbsttest){
  const p = {selbsttest, befehl: document.querySelector('input[name=befehl]:checked').value, models: vals('m'),
    backends: vals('b'), profil: $('#profil').value, bereiche: vals('ber'), seed: +$('#seed').value,
    greedy: $('#greedy').checked, ohne_neustart: $('#ohne_neustart').checked, runs: +$('#runs').value};
  if (!selbsttest && !confirm(`${p.befehl} einreihen: ${p.models.length} Modell(e) × ${p.backends.length} Backend(s)?`)) return;
  const j = await api('/api/job', p);
  if (j) { $('#msg').innerHTML = `<span class=ok>eingereiht (${esc(j.status)})</span>`; follow = true; shown = null; refresh(); }
}
async function stopJob(id, running, force){
  const q = !running ? 'Wartenden Job aus der Warteschlange nehmen?' : force ?
    'Prozess sofort beenden? Der Container bleibt evtl. im falschen Backend.' : 'Job stoppen? Er räumt noch auf (Standard-Backend).';
  if (confirm(q) && await api('/api/job/stop', {id, force})) refresh();
}
async function moveJob(id, richtung){ if (await api('/api/job/move', {id, richtung})) refresh(); }
async function pauseQ(){ if (await api('/api/queue/pause', {an: !paused})) refresh(); }
function showLog(id){ shown = id; follow = false; refresh(); }
function cls(st){ return st==='läuft'||st==='wartet'?'warn':st==='fertig'?'ok':'bad'; }
let timer = null;
async function refresh(){
  clearTimeout(timer);
  const q = await (await fetch('/api/jobs')).json();
  paused = q.angehalten;
  $('#pausebtn').textContent = paused ? 'fortsetzen' : 'anhalten';
  $('#qstate').innerHTML = paused ? '<span class=bad>angehalten (startet keine neuen Jobs)</span>' : '';
  const run = q.jobs.find(j => j.status === 'läuft');
  const lief = q.jobs.find(j => j.dauer_s != null);
  if (follow) shown = run ? run.id : (lief ? lief.id : null);
  $('#queue').innerHTML = '<tr><th>Eingereiht</th><th>Test</th><th>Status</th><th>Dauer</th><th></th></tr>' + q.jobs.map(j => {
    let b = `<button onclick="showLog('${j.id}')">Log</button>`;
    if (j.status === 'wartet') b += `<button onclick="moveJob('${j.id}','hoch')">▲</button><button onclick="moveJob('${j.id}','runter')">▼</button>`
                                 + `<button onclick="stopJob('${j.id}',false,false)">entfernen</button>`;
    if (j.status === 'läuft') b += `<button onclick="stopJob('${j.id}',true,false)">Stoppen</button><button onclick="stopJob('${j.id}',true,true)">Hart beenden</button>`;
    if (j.ergebnis) b += ` <a href="${esc(j.ergebnis)}">Ergebnis</a>`;
    return `<tr${j.id===shown?' style="background:#eef"':''}><td>${esc(j.erstellt)}</td><td style="text-align:left;max-width:34rem"><b>${esc(j.name)}</b> <small>${esc(j.befehl)}</small></td>`
      + `<td class=${cls(j.status)}>${esc(j.status)}${j.blockiert ? `<br><small>${esc(j.blockiert)}</small>` : ''}</td><td>${dauer(j.dauer_s)}</td><td style="text-align:left">${b}</td></tr>`;
  }).join('');
  if (shown) {
    const j = await (await fetch('/api/job?id=' + encodeURIComponent(shown))).json();
    $('#jobstate').innerHTML = `<span class=${cls(j.status)}>${esc(j.status)}</span>` + (j.dauer_s != null ? ` · ${dauer(j.dauer_s)}` : '');
    $('#jobcmd').textContent = `baenchie.py ${j.befehl} · results/jobs/${j.log}`;
    $('#ergebnis').innerHTML = j.ergebnis ? `<a href="${esc(j.ergebnis)}">Ergebnis öffnen</a>` : '';
    const pre = $('#log'); const end = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 20;
    pre.textContent = (j.zeilen || []).join('\n'); if (end) pre.scrollTop = pre.scrollHeight;
  }
  timer = setTimeout(refresh, (run || q.jobs.some(j => j.status === 'wartet')) ? 2000 : 10000);
}
loadStatus(); refresh(); showOpts();
</script>"""
