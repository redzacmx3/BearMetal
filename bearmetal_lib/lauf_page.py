"""Seite /lauf: Läufe starten und verfolgen."""

from . import ui

CSS = r"""
fieldset{border:1px solid var(--border);border-radius:8px;margin:.5rem 0;padding:.5rem .8rem}legend{font-weight:600;padding:0 .3rem}
label{margin-right:.9rem;white-space:nowrap;display:inline-block;padding:.12rem 0}
#models{display:grid;grid-template-columns:repeat(auto-fill,minmax(15rem,1fr));gap:.1rem .6rem}
#models label{white-space:normal;margin:0}
.qi{display:grid;grid-template-columns:6rem 6rem minmax(0,1fr) 7rem 4.5rem 15rem;gap:.6rem;align-items:center;padding:.22rem .5rem;
border-top:1px solid var(--border);font-size:.86rem}
.qi:first-child{border-top:0}.qi.sel{background:var(--row);border-radius:8px}
.qi .e,.qi .d{color:var(--muted);white-space:nowrap}.qi .d{text-align:right}
.qi .c{color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.qi .b{text-align:right;white-space:nowrap}
.qi.akt{padding:.4rem .5rem}
.qi button{font-size:.76rem;padding:.1rem .5rem;margin:0 0 0 .2rem}
#mehr{font-size:.8rem;padding:.2rem .6rem;margin-top:.5rem}
pre{max-height:32rem;font-size:.8rem;white-space:pre-wrap}
.hide{display:none}
#assistent{border-color:var(--cyan)}#assistent h2{margin:.1rem 0 .4rem;font-size:1.1rem}
.wsteps{display:flex;gap:.4rem;font-size:.78rem;color:var(--muted);margin-bottom:.6rem}.wsteps b{color:var(--cyan)}
.wkat{display:grid;grid-template-columns:auto minmax(0,1fr);gap:.1rem .6rem;padding:.5rem 0;border-top:1px solid var(--border)}
.wkat:first-of-type{border-top:0}.wkat input{margin-top:.25rem}.wkat small{color:var(--muted)}
.wkat details{grid-column:2;font-size:.82rem;color:var(--muted)}.wkat details ul{margin:.2rem 0 .2rem 1rem;padding:0}
.wjob{font-size:.86rem;padding:.25rem 0;border-top:1px solid var(--border)}.wjob:first-child{border-top:0}
.wtag{font-size:.72rem;padding:0 .35rem;border:1px solid var(--border);border-radius:4px;margin-left:.3rem;color:var(--muted)}
.row{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem}
@media (max-width:820px){
.qi,.qi.akt{grid-template-columns:auto minmax(0,1fr) auto;grid-template-areas:"t c s" "e d b";gap:.15rem .6rem;padding:.4rem .3rem}
.qi .t{grid-area:t}.qi .s{grid-area:s;text-align:right}.qi .c{grid-area:c}.qi .e{grid-area:e}.qi .d{grid-area:d;text-align:left}
.qi .b{grid-area:b;white-space:normal}.qi button{padding:.3rem .6rem}
#formbox button{width:100%;margin:.2rem 0}
label{white-space:normal}
}
"""

BODY = r"""<h1>Lauf starten</h1>

<div class="box hide" id=problem></div>

<div class="box hide" id=assistent></div>

<div class=box id=formbox>
<fieldset><legend>Test</legend>
<label><input type=radio name=befehl value=aufgaben checked> Aufgaben <small>(Code, Extraktion, Kontext, Agent, Anweisungen, Werkstatt; Vulkan reicht, gilt auch für ROCm)</small></label>
<label><input type=radio name=befehl value=lachsfang> Lachsfang <small>(Szene als Code; Vulkan reicht)</small></label>
<label><input type=radio name=befehl value=schreiben> Schreiben <small>(Geschichte, Gedicht, Werbetext, Brief; blind von Hand bewerten; Vulkan reicht)</small></label>
<label><input type=radio name=befehl value=parcours> Parcours <small>(Tempo)</small></label>
<label><input type=radio name=befehl value=korrektheit> Korrektheit <small>(KL-Divergenz)</small></label>
</fieldset>
<fieldset><legend>Modelle <small><a href="#" onclick="all_('m',true);return false">alle</a> · <a href="#" onclick="all_('m',false);return false">keins</a></small></legend><div id=models></div></fieldset>
<fieldset><legend>Backends</legend>
<label><input type=checkbox name=b value=vulkan checked> Vulkan</label>
<label><input type=checkbox name=b value=rocm checked> ROCm</label>
<label><input type=checkbox id=ohne_neustart> laufenden Server nutzen, nicht neu starten <small>(nur erstes Backend, nur Aufgaben)</small></label>
</fieldset>
<fieldset id=opt_aufgaben><legend>Aufgaben</legend>
Satz <select id=satz title="aktuell: die Aufgaben ab 0.8.0 · v2: eingefroren, vergleichbar mit alten Läufen"></select>
Profil <select id=profil title="voll: zählt in der Rangliste · schnell: kurzer Probelauf, zählt nicht"></select>
Token-Grenze <select id=maxtok><option value="">aus models.ini (n-predict)</option></select>
<span id=bereiche></span>
Seed <input id=seed type=number value=1 min=0 style="width:5rem">
<label><input type=checkbox id=greedy> greedy (temperature 0)</label>
</fieldset>
<fieldset id=opt_parcours class=hide><legend>Parcours</legend>
Wiederholungen <input id=runs type=number value=3 min=1 max=10 style="width:4rem"></fieldset>
<p class=row><button class=primary onclick="startJob(false)">Einreihen</button>
<button onclick="startJob(true)">Selbsttest (Prüfer + Sandbox, ohne GPU)</button>
<span id=msg></span></p>
<p><small>Jobs kommen in die Warteschlange und starten nacheinander. Benchmarks starten den llama-Container neu (Backend-Wechsel) und brauchen Docker-Rechte.
Ein Lauf über alle Modelle dauert Stunden; das Fenster darf geschlossen werden.</small></p>
</div>

<div class=box><b>Warteschlange</b> <span id=qstate></span>
<button id=pausebtn onclick="pauseQ()" style="font-size:.8rem"></button>
<div id=queue></div>
<p><small>Es arbeitet immer nur ein Job, die übrigen warten. Jobs laufen weiter, wenn der Browser zu ist,
und auch nach einem Neustart von serve. Von der Konsole gestartete Läufe halten die Warteschlange an, bis sie fertig sind.</small></p></div>

<div class=box><b>Log</b> <span id=jobstate>–</span> <span id=ergebnis></span>
<div><small id=jobcmd></small></div>
<pre id=log></pre></div>

<script>
const $ = s => document.querySelector(s);
function all_(n, v){ document.querySelectorAll(`input[name=${n}]`).forEach(c => c.checked = v); }
function esc(s){ return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function dauer(s){ return s == null ? '' : `${Math.floor(s/3600) ? Math.floor(s/3600)+' h ' : ''}${Math.floor(s/60)%60} min`; }
let filled = false, shown = null, follow = true, paused = false;
// Auswahlfelder füllen; die Einzelheiten stehen unter /status, hier nur ein Hinweis, wenn etwas fehlt
async function loadStatus(){
  const s = await (await fetch('/api/status')).json();
  const kaputt = [['llama-server', s.llama], ['Docker', s.docker], ['GPU', s.gpu]].filter(([, x]) => !x.ok).map(([n]) => n);
  $('#problem').classList.toggle('hide', !kaputt.length);
  $('#problem').innerHTML = `<span class=bad>✘ Nicht bereit: ${kaputt.join(', ')}.</span> <a href="/status">Status ansehen</a>`;
  if (!filled) {
    filled = true;
    const live = new Set(s.models);
    $('#models').innerHTML = s.auswahl.models.map(m =>
      `<label><input type=checkbox name=m value="${esc(m)}"> ${esc(m)}${live.size && !live.has(m) ? ' <small>(nicht in /v1/models)</small>' : ''}</label>`).join('');
    $('#profil').innerHTML = s.auswahl.profile.map(p => `<option${p === 'voll' ? ' selected' : ''}>${p}</option>`).join('');
    $('#satz').innerHTML = s.auswahl.saetze.map(x => `<option>${x}</option>`).join('');
    $('#maxtok').innerHTML += s.auswahl.max_tokens.map(x => `<option>${x}</option>`).join('');
    $('#bereiche').innerHTML = 'Bereiche ' + s.auswahl.bereiche.map(b =>
      `<label><input type=checkbox name=ber value=${b}${s.auswahl.standard.includes(b) ? ' checked' : ''}> ${b}`
      + (s.auswahl.standard.includes(b) ? '' : ' <small>(optional)</small>') + '</label>').join('');
  }
}
function showOpts(){ const b = document.querySelector('input[name=befehl]:checked').value;
  $('#opt_aufgaben').classList.toggle('hide', b !== 'aufgaben'); $('#opt_parcours').classList.toggle('hide', b !== 'parcours');
  // Qualität zählt von Vulkan für beide Backends; Tempo und Korrektheit misst man auf beiden
  document.querySelector('input[name=b][value=rocm]').checked = b === 'parcours' || b === 'korrektheit'; }
document.querySelectorAll('input[name=befehl]').forEach(r => r.onchange = showOpts);
const vals = n => [...document.querySelectorAll(`input[name=${n}]:checked`)].map(c => c.value);
async function api(path, body){
  const r = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(body)});
  const j = await r.json(); if (!r.ok) { alert(j.error); return null; } return j;
}
async function startJob(selbsttest){
  const p = {selbsttest, befehl: document.querySelector('input[name=befehl]:checked').value, models: vals('m'),
    backends: vals('b'), profil: $('#profil').value, bereiche: vals('ber'), seed: +$('#seed').value,
    satz: $('#satz').value, max_tokens: $('#maxtok').value ? +$('#maxtok').value : null,
    greedy: $('#greedy').checked, ohne_neustart: $('#ohne_neustart').checked, runs: +$('#runs').value};
  if (!selbsttest && !confirm(`${p.befehl} einreihen: ${p.models.length} Modell(e) × ${p.backends.length} Backend(s)?`)) return;
  const j = await api('/api/job', p);
  if (j) { $('#msg').innerHTML = `<span class=ok>eingereiht (${esc(j.status)})</span>`; follow = true; shown = null; refresh(); }
}
let JOBS = {};
async function stopJob(id, running, force){
  const j = JOBS[id];
  const q = !running ? 'Wartenden Job aus der Warteschlange nehmen?' + (j ? '\n\n' + j.name + ' · ' + beschreibung(j) : '') : force ?
    'Prozess sofort beenden? Der Container bleibt evtl. im falschen Backend.' : 'Job stoppen? Er räumt noch auf (Standard-Backend).';
  if (confirm(q) && await api('/api/job/stop', {id, force})) refresh();
}
async function moveJob(id, richtung){ if (await api('/api/job/move', {id, richtung})) refresh(); }
async function pauseQ(){ if (await api('/api/queue/pause', {an: !paused})) refresh(); }
function showLog(id){ shown = id; follow = false; refresh(); }
function cls(st){ return st==='läuft'||st==='wartet'?'warn':st==='fertig'?'ok':'bad'; }
// Laufende und wartende Jobs stehen immer da, beendete einzeilig; ältere erst auf Knopfdruck
const KURZ = 4;
let alle = false, timer = null;
function mehr(){ alle = !alle; refresh(); }
function beschreibung(j){
  // Bereiche gehören dazu: sonst sehen zwei Aufgaben-Jobs mit verschiedenen Bereichen gleich aus
  const ber = (j.bereiche || []).length > 5 ? `${j.bereiche.length} Bereiche` : (j.bereiche || []).join(', ');
  return [j.modelle.length > 2 ? `${j.modelle.length} Modelle` : j.modelle.join(', '), j.backends.join(' + '),
          j.profil, ber].filter(Boolean).join(' · ');
}
function zeile(j){
  JOBS[j.id] = j;
  const aktiv = j.status === 'läuft' || j.status === 'wartet';
  let b = '';
  if (j.ergebnis) b += `<a href="${esc(j.ergebnis)}">Ergebnis</a> `;
  if (j.status === 'wartet') b += `<button title="nach vorn" onclick="moveJob('${j.id}','hoch')">▲</button><button title="nach hinten" onclick="moveJob('${j.id}','runter')">▼</button>`
                               + `<button onclick="stopJob('${j.id}',false,false)">entfernen</button>`;
  if (j.status === 'läuft') b += `<button onclick="stopJob('${j.id}',true,false)">Stoppen</button><button onclick="stopJob('${j.id}',true,true)">Hart beenden</button>`;
  if (j.status !== 'wartet') b += `<button onclick="showLog('${j.id}')">Log</button>`;
  const was = beschreibung(j);
  return `<div class="qi${aktiv ? ' akt' : ''}${j.id===shown ? ' sel' : ''}"><div class=e>${esc(j.erstellt)}</div><div class=t><b>${esc(j.name)}</b></div>`
    + `<div class=c title="${esc(j.befehl)}">${esc(was)}</div>`
    + `<div class=s><span class="pill ${cls(j.status)}">${esc(j.status)}</span>${j.blockiert ? `<br><small>${esc(j.blockiert)}</small>` : ''}</div>`
    + `<div class=d>${dauer(j.dauer_s)}</div><div class=b>${b}</div></div>`;
}
async function refresh(){
  clearTimeout(timer);
  let pause = 10000;
  try {
    const q = await (await fetch('/api/jobs')).json();
    paused = q.angehalten;
    $('#pausebtn').textContent = paused ? 'fortsetzen' : 'anhalten';
    $('#qstate').innerHTML = paused ? '<span class=bad>angehalten (startet keine neuen Jobs)</span>' : '';
    const run = q.jobs.find(j => j.status === 'läuft');
    const lief = q.jobs.find(j => j.dauer_s != null);
    if (follow) shown = run ? run.id : (lief ? lief.id : null);
    // oben der laufende Job, darunter die wartenden in der Reihenfolge, in der sie drankommen
    const wartend = q.jobs.filter(j => j.status === 'wartet').reverse();
    const fertig = q.jobs.filter(j => j.status !== 'wartet' && j.status !== 'läuft');
    $('#queue').innerHTML = q.jobs.length
      ? [...(run ? [run] : []), ...wartend, ...(alle ? fertig : fertig.slice(0, KURZ))].map(zeile).join('')
        + (fertig.length > KURZ ? `<button id=mehr onclick="mehr()">${alle ? 'weniger anzeigen' : `${fertig.length - KURZ} ältere anzeigen`}</button>` : '')
      : '<p class=muted>Noch keine Jobs.</p>';
    if (shown) {
      const j = await (await fetch('/api/job?id=' + encodeURIComponent(shown))).json();
      $('#jobstate').innerHTML = `<span class=${cls(j.status)}>${esc(j.status)}</span>` + (j.dauer_s != null ? ` · ${dauer(j.dauer_s)}` : '');
      $('#jobcmd').textContent = `bearmetal.py ${j.befehl} · results/jobs/${j.log}`;
      $('#ergebnis').innerHTML = j.ergebnis ? `<a href="${esc(j.ergebnis)}">Ergebnis öffnen</a>` : '';
      const pre = $('#log'); const end = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 20;
      pre.textContent = (j.zeilen || []).join('\n'); if (end) pre.scrollTop = pre.scrollHeight;
    }
    pause = (run || q.jobs.some(j => j.status === 'wartet')) ? 2000 : 10000;
  } catch (e) {  // Server startet gerade neu: später weiter fragen
    $('#qstate').innerHTML = '<span class=bad>keine Verbindung, neuer Versuch …</span>';
  } finally {
    timer = setTimeout(refresh, pause);
  }
}
// Assistent: erscheint nur, wenn den Ranglisten etwas fehlt. Schritt 1 wählen, Schritt 2 prüfen, Schritt 3 fertig.
let wplan = null, wschritt = 1, woffen = false, wanzahl = 0;
const NAMEN = {aufgaben: 'Aufgaben', lachsfang: 'Lachsfang', schreiben: 'Schreiben', parcours: 'Parcours'};
async function loadAssistent(){
  wplan = await (await fetch('/api/assistent')).json();
  if (wschritt !== 3) wschritt = 1;
  zeigeAssistent();
}
const eintr = n => n === 1 ? '1 Eintrag' : `${n} Einträge`;
function wahl(){ return [...document.querySelectorAll('input[name=wk]:checked')].map(c => c.value); }
function schritte(){
  return '<div class=wsteps>' + ['Was fehlt', 'Plan prüfen', 'Eingereiht'].map((s, i) =>
    i + 1 === wschritt ? `<b>${i + 1}. ${s}</b>` : `<span>${i + 1}. ${s}</span>`).join(' › ') + '</div>';
}
function jobText(j){
  const ms = j.models.length > 3 ? `${j.models.length} Modelle` : j.models.join(', ');
  return `<b>${NAMEN[j.befehl]}</b>${j.profil ? `<span class=wtag>${esc(j.profil)}</span>` : ''} · ${esc(ms)} · `
    + esc(j.backends.join(' + ')) + (j.bereiche ? ` · <small>${esc(j.bereiche.join(', '))}</small>` : '');
}
function zeigeAssistent(){
  const box = $('#assistent'), p = wplan;
  const empf = p.kategorien.filter(k => k.empfohlen);
  if (wschritt === 3) {
    box.className = 'box'; box.id = 'assistent';
    box.innerHTML = '<h2>Assistent: Ranglisten vervollständigen</h2>' + schritte()
      + `<p class=ok>${wanzahl} Job(s) eingereiht. Sie laufen nacheinander, du siehst sie unten in der Warteschlange.</p>`
      + '<p class=row><button onclick="wschritt=1;woffen=false;loadAssistent()">Fertig</button></p>';
    return;
  }
  if (!p.noetig) { box.className = 'box hide'; return; }
  box.className = 'box';
  if (!empf.length && !p.bewertung.length && !woffen) {
    // nur noch Optionales (Deep Dive): eine Zeile statt Assistent
    const v = p.kategorien[0];
    box.innerHTML = `<p class=row><span class=ok>Die Standard-Rangliste ist vollständig.</span> <small class=muted>Optional: `
      + `${esc(v.titel)} für ${eintr(v.eintraege.length)}.</small> <button onclick="woffen=true;zeigeAssistent()">Assistent öffnen</button></p>`;
    return;
  }
  if (wschritt === 1) {
    let h = '<h2>Assistent: Ranglisten vervollständigen</h2>' + schritte()
      + '<p><small>Damit die Ranglisten fair vergleichen, brauchen alle Modelle dieselben Tests. Wähle, was ergänzt werden soll; '
      + 'bereits eingereihte Jobs sind schon abgezogen.</small></p>';
    h += p.kategorien.map(k => `<div class=wkat><input type=checkbox name=wk value="${k.key}" id="wk_${k.key}"${k.empfohlen ? ' checked' : ''}>`
      + `<label for="wk_${k.key}"><b>${esc(k.titel)}</b> · ${eintr(k.eintraege.length)}${k.empfohlen ? ' <span class=wtag>empfohlen</span>' : ' <span class=wtag>optional</span>'}`
      + `<br><small>${esc(k.text)}</small></label>`
      + `<details><summary>was genau fehlt</summary><ul>${k.eintraege.map(e => `<li>${esc(e)}</li>`).join('')}</ul></details></div>`).join('');
    if (p.bewertung.length)
      h += '<div class=wkat><span>★</span><div><b>Offene Bewertungen</b><br><small>Diese Ergebnisse brauchen noch deine Sterne, '
        + 'erst dann zählen sie: ' + p.bewertung.map(b => `<a href="${esc(b.link)}">${esc(b.test)} (${b.anzahl})</a>`).join(', ')
        + '</small></div></div>';
    if (p.kategorien.length)
      h += '<p class=row><button class=primary onclick="weiter()">Weiter</button><span id=wmsg></span></p>';
    if (p.wartend) h += `<p><small class=muted>${p.wartend} Job(s) warten oder laufen bereits.</small></p>`;
    box.innerHTML = h;
    return;
  }
  // Schritt 2: Plan
  const gewaehlt = p.kategorien.filter(k => wauswahl.includes(k.key));
  const js = gewaehlt.flatMap(k => k.jobs);
  box.innerHTML = '<h2>Assistent: Ranglisten vervollständigen</h2>' + schritte()
    + `<p><small>Diese ${js.length} Job(s) kommen in die Warteschlange. Jeder startet den llama-Container für sein Backend neu; `
    + 'die Seite darf danach geschlossen werden.</small></p>'
    + '<div>' + js.map(j => `<div class=wjob>${jobText(j)}</div>`).join('') + '</div>'
    + `<p class=row><button onclick="wschritt=1;zeigeAssistent()">Zurück</button>`
    + `<button class=primary onclick="wEinreihen()">${js.length} Job(s) einreihen</button></p>`;
}
let wauswahl = [];
function weiter(){
  wauswahl = wahl();
  if (!wauswahl.length) { $('#wmsg').innerHTML = '<span class=warn>Bitte mindestens einen Punkt wählen.</span>'; return; }
  wschritt = 2; zeigeAssistent();
}
async function wEinreihen(){
  const r = await api('/api/assistent', {kategorien: wauswahl});
  if (!r) return;
  wanzahl = r.eingereiht; wschritt = 3; follow = true; shown = null;
  await loadAssistent(); refresh();
}
if (location.hash === '#assistent') woffen = true;
loadStatus(); refresh(); showOpts(); loadAssistent();
</script>"""

PAGE = ui.page("BearMetal · Lauf", BODY, "lauf", CSS)
