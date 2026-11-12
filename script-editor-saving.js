// Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
// MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
/* script-editor-saving.js — picking a picture from the archive, the rendered preview, saving and building, what changed and the checklist (moved as they were from script-editor.html's inline script).
   A classic script of script-editor.html's own (after editor_data.js); it shares script-editor.js's globals. */
'use strict';
// ------------------------------------------------------------------ picking a picture from the archive (served mode)
let pickCb = null;
const lastFolder = () => store.get('folder', '');
async function browse(cb, start) {
  pickCb = cb;
  if (!server) {
    const p = prompt('Archive path of the picture (relative to 2026/), e.g. Modules/FILTERS/M402A/…jpg', start || '');
    if (p) cb(p.trim().replace(/^\/+/, ''));
    return;
  }
  const folder = start && /\.[a-z0-9]+$/i.test(start) ? start.split('/').slice(0, -1).join('/') : (start || lastFolder());
  $('#browse').showModal(); listFolder(folder);
}
async function listFolder(path) {
  const r = await fetch('/api/ls?path=' + encodeURIComponent(path));
  if (!r.ok) { if (path) return listFolder(''); return; }
  const d = await r.json(); store.set('folder', d.path);
  $('#bPath').value = d.path;
  const g = $('#bgrid'); g.innerHTML = '';
  d.dirs.forEach(n => g.append(el('a', { class: 'dir', text: '📁 ' + n, onclick: () => listFolder((d.path ? d.path + '/' : '') + n) })));
  d.files.forEach(n => {
    const p = (d.path ? d.path + '/' : '') + n;
    g.append(el('a', { title: p, onclick: () => { $('#browse').close(); if (pickCb) pickCb(p); } },
      /\.pdf$/i.test(n) ? el('div', { class: 'dir', text: 'PDF' }) : el('img', { src: url(p), loading: 'lazy', alt: '' }), n));
  });
}
$('#bUp').onclick = () => listFolder($('#bPath').value.split('/').slice(0, -1).join('/'));
$('#bGo').onclick = () => listFolder($('#bPath').value.trim());
$('#bClose').onclick = () => $('#browse').close();

// ------------------------------------------------------------------ a rendered preview: the shot with the ones either side
const PREVIEW_FIELDS = ['kind', 'src', 'srcs', 'under', 'trace', 'caption', 'title', 'top', 'sub', 'move', 'keys', 'ease', 'dur', 'turn', 'start'];
async function previewRender(s) {
  if (!server) { alert('Start the editor with:  python3 youtube-editor/editor.py  to render previews.'); return; }
  const i = idx(s.id);
  const shots = [events[i - 1], s, events[i + 1]].filter(Boolean).map(e => Object.fromEntries(PREVIEW_FIELDS.map(k => [k, e[k] ?? null])));
  play(false);
  status(`Rendering shots ${Math.max(1, i)}–${Math.min(events.length, i + 2)}…`);
  const box = $('#stageWrap'); let pv = box.querySelector('.pv'); if (pv) pv.remove();
  pv = el('div', { class: 'pv' }, el('div', { class: 'pvmsg', text: 'Rendering the preview: this shot with the one before and after it…' }));
  box.querySelector('.stage').append(pv);
  try {
    const r = await fetch('/api/preview?ep=' + encodeURIComponent(ep.dir), { method: 'POST', body: JSON.stringify(shots) });
    const d = await r.json();
    if (!r.ok) throw new Error(d.error || 'failed');
    pv.innerHTML = '';
    const v = el('video', { src: url(d.video), controls: true, autoplay: true });
    pv.append(v, el('button', { class: 'pvx', text: '✕ Close preview', onclick: () => pv.remove() }));
    status(`Preview of shots ${Math.max(1, i)}–${Math.min(events.length, i + 2)}`);
  } catch (e) { pv.remove(); status('Preview failed: ' + e.message, true); }
}

// ------------------------------------------------------------------ saving and building
function cleanEdits() {
  const e = JSON.parse(JSON.stringify(edits));
  for (const [k, v] of Object.entries(e.shots)) if (!Object.keys(v).length) delete e.shots[k];
  return e;
}
// later: keep the edits without rendering them yet (they render the next time you Save, or Render)
async function save(later) {
  later = later === true;
  if (selId) touched(selId);                // the shot on screen renders first, whatever else
  const body = JSON.stringify(cleanEdits(), null, 1);
  if (server) {
    const r = await fetch('/api/edits?ep=' + encodeURIComponent(ep.dir) + (later ? '&later=1' : ''), { method: 'POST', body });
    if (!r.ok) { status('Save failed', true); return false; }
    ep.edits = JSON.parse(body); setDirty(false);
    if (later) { status('Saved for later: nothing renders until you Save (or Render)'); return true; }
    const d = await r.json().catch(() => ({}));
    pollQueue();
    if (d.planning) { status('Saved: re-planning (the old edit decision list is kept)…'); deltaAfterJob = true; watchJob(); }
    else status('Saved: it renders again in the background');
    return true;
  }
  const a = el('a', { href: URL.createObjectURL(new Blob([body], { type: 'application/json' })), download: 'edits.json' });
  a.click(); setDirty(false);
  status(`Downloaded edits.json: put it in “${ep.dir}/” and run build_series.py (or start editor.py to save directly)`);
  return true;
}
async function run(modeName) {
  if (!server) { alert('Start the editor with:  python3 youtube-editor/editor.py\nthen it can save, re-plan and render for you.'); return; }
  if (!(await save())) return;
  const r = await fetch(`/api/run?ep=${encodeURIComponent(ep.num)}&mode=${modeName}`, { method: 'POST' });
  const d = await r.json();
  if (!r.ok) { status(d.error || 'Could not start', true); return; }
  if (d.queued) { status(`Episode ${ep.num} renders next, behind the editor`); pollQueue(); return; }
  status(d.what + '…'); watchJob();
}
// the background renders, in the header; when one of the episode on screen finishes, the editor takes it up (unless you
// have edits not yet saved)
const qSeen = {};
// each shot's render, while its episode renders: done, being drawn now, or waiting (and where in the line)
let rstate = null;
function renderStateOf(id) {
  if (!rstate) return null;
  if (rstate.done.has(id)) return { k: 'done' };
  const n = rstate.wait.indexOf(id);
  if (n < 0) return null;
  return n < rstate.jobs ? { k: 'now' } : { k: 'wait', n: n - rstate.jobs + 1 };
}
function paintRenderState() {
  document.querySelectorAll('.blk.shot').forEach(b => {
    const r = renderStateOf(b.dataset.id);
    b.classList.toggle('rnow', !!r && r.k === 'now'); b.classList.toggle('rwait', !!r && r.k === 'wait'); b.classList.toggle('rdone', !!r && r.k === 'done');
    let t = b.querySelector('.rtag');
    const txt = !r ? '' : r.k === 'now' ? 'rendering' : r.k === 'wait' ? '#' + r.n : '✓';
    if (!txt) { if (t) t.remove(); return; }
    if (!t) { t = el('span', { class: 'rtag' }); b.append(t); }
    t.textContent = txt;
  });
  const s = sel(), r = s && renderStateOf(s.id), tag = $('#rnowtag');
  tag.textContent = !r ? '' : r.k === 'now' ? `Rendering shot ${idx(s.id) + 1} now…` : r.k === 'wait' ? `Shot ${idx(s.id) + 1}: ${r.n} ${r.n === 1 ? 'shot' : 'shots'} ahead of it to render` : `Shot ${idx(s.id) + 1} rendered`;
  tag.className = r ? r.k : '';
}          // per episode: when its latest render finished, as last seen
async function pollQueue() {
  let q; try { q = await (await fetch('/api/queue')).json(); } catch (e) { return; }
  const b = $('#bgq'), name = n => `Ep ${n}`;
  const wait = Object.entries(q.pending || {});
  const parts = [];
  if (q.ep) parts.push(`Rendering ${name(q.ep)} · ${q.progress || '…'}`);
  if (wait.length) parts.push(wait.map(([n, s]) => `${name(n)} ${s ? 'in ' + s + ' s' : 'next'}`).join(', '));
  if (q.order.length) parts.push(`then ${q.order.slice(0, 4).join(', ')}${q.order.length > 4 ? ' …' : ''}`);
  b.textContent = parts.join(' · ');
  b.classList.toggle('busy', !!q.ep);
  if (q.ep && ep && q.ep === ep.num && q.shots) {
    const done = new Set(q.shots.done);
    rstate = { done, wait: q.shots.order.filter(id => !done.has(id)), jobs: q.shots.jobs || 6 };
    b.textContent = `Rendering Ep ${q.ep} · ${done.size}/${q.shots.order.length} shots` + (parts.length > 1 ? ' · ' + parts.slice(1).join(' · ') : '');
  } else rstate = null;
  paintRenderState();
  markEpisodes(q);
  paintChecklist(q);
  b.title = 'Rendering behind the editor. Saved edits re-render on their own, about 20 s after the last save.\n' +
    Object.entries(q.last || {}).map(([n, l]) => `${name(n)}: ${l.code === 0 ? 'rendered' : l.code === 'stopped' ? 'stopped for edits' : 'failed'} ${new Date(l.at * 1000).toLocaleTimeString()}`).join('\n');
  const mine = ep && (q.last || {})[ep.num];
  if (mine && mine.code === 0) {
    if (qSeen[ep.num] && qSeen[ep.num] !== mine.at && !dirty) { await reloadData(true); status(`Episode ${ep.num} rendered with your edits`); }
    qSeen[ep.num] = mine.at;
  }
}
// ------------------------------------------------------------------ what changed
// Every save re-plans the edit decision list; the old one is kept in the episode's history/ with what changed (edl_history.py).
let deltaAfterJob = false;
function deltaHtml(d) {
  const box = el('div');
  if (!d || !d.summary) { box.append(el('p', { class: 'hint', text: 'No changes recorded yet: the next save that changes the edit decision list shows here.' })); return box; }
  const sh = v => Array.isArray(v) ? v.map(x => typeof x === 'string' ? x.split('/').pop() : JSON.stringify(x)).join(' | ') : v == null ? '—' : typeof v === 'string' ? v.split('/').pop() : String(v);
  const list = (title, items, fn) => { if (!items || !items.length) return; box.append(el('h4', { text: `${title} (${items.length})` }), el('ul', {}, ...items.map(fn))); };
  const fields = f => Object.entries(f).map(([k, [a, b]]) => el('span', {}, ` ${k}: `, el('span', { class: 'old', text: sh(a) }), ' → ', el('b', { text: sh(b) }), ';'));
  box.append(el('p', {}, el('b', { text: d.at || '' }), ' · ', d.summary));
  const [d0, d1] = d.duration || [];
  if (d0 != null && d1 != null) box.append(el('p', { text: `Length ${mmss(d0)} → ${mmss(d1)} (${d1 - d0 >= 0 ? '+' : ''}${(d1 - d0).toFixed(1)} s)` }));
  list('Added', d.added, e => el('li', { class: 'add', text: `+ ${e.label} · chapter ${e.beat} · ${e.kind}${e.start != null ? ' · ' + tc(e.start) : ''}` }));
  list('Removed', d.removed, e => el('li', { class: 'del', text: `− ${e.label} · chapter ${e.beat} · ${e.kind}` }));
  list('Changed', d.changed, c => el('li', {}, el('b', { text: `${c.n}. ${c.label}` }), ...fields(c.fields)));
  list('Moved', d.moved, m => el('li', { text: `${m.label}: ${m.was} → ${m.now}` }));
  list('Chapters rewritten', d.beats, b => el('li', { text: `${b.n}. ${b.title}` }));
  const br = d.broll || {};
  list('B-roll added', br.added, e => el('li', { class: 'add', text: `+ ${e.label} · chapter ${e.beat}${e.start != null ? ' · ' + tc(e.start) : ''}` }));
  list('B-roll removed', br.removed, e => el('li', { class: 'del', text: `− ${e.label}` }));
  list('B-roll changed', br.changed, c => el('li', {}, el('b', { text: c.label }), ...fields(c.fields)));
  return box;
}
async function showDelta(fresh) {
  if (!ep) return;
  const body = $('#deltaBody'); body.innerHTML = '';
  let d = ep.edl_delta, hist = [];
  if (server) {
    try { d = await (await fetch('/api/delta?ep=' + encodeURIComponent(ep.dir))).json(); } catch (e) {}
    try { hist = (await (await fetch('/api/history?ep=' + encodeURIComponent(ep.dir))).json()).history || []; } catch (e) {}
  }
  if (fresh && (!d || !d.summary)) return;           // a save that changed nothing in the plan: no dialog
  $('#deltaTitle').textContent = `Changes · Episode ${ep.num}`;
  const view = el('div'); view.append(deltaHtml(d));
  body.append(view);
  const older = hist.filter(h => h.delta);
  if (older.length) body.append(el('h4', { text: 'History (each kept in the episode’s history/ folder)' }), el('div', { class: 'hist' },
    ...older.map(h => el('button', { text: h.stamp.replace(/^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d).*/, '$1-$2-$3 $4:$5'), title: h.summary,
                                     onclick: () => { view.innerHTML = ''; view.append(deltaHtml(h.delta)); } }))));
  if (!$('#delta').open) $('#delta').showModal();
}
// ------------------------------------------------------------------ the checklist
// The render as a list of steps (video.py render_state.json): done ✓, next ▶, still to do ○, with the score at the top.
let checkOpen = store.get('check', false), checkLast = null, checkNextId = null;
function checkSteps(sh, mine) {
  if (sh.steps && sh.steps.length) return sh.steps;
  const done = new Set(sh.done || []), jobs = sh.jobs || 6;       // the older form: only the order and what is done
  let waiting = 0;
  return (sh.order || []).map(id => {
    const e = mine ? events.find(x => x.id === id) : null, isB = id.startsWith('broll:');
    const st = done.has(id) ? 'done' : waiting++ < jobs ? (waiting === 1 ? 'next' : 'running') : 'todo';
    return { id, kind: isB ? 'broll' : 'shot', n: e ? idx(e.id) + 1 : null, label: e ? label(e) : isB ? 'b-roll' : id.split(/[/:|]/).pop(), status: st };
  });
}
function paintChecklist(q) {
  checkLast = q;
  const box = $('#check'); box.hidden = !checkOpen; $('#checkBtn').classList.toggle('on', checkOpen);
  if (!checkOpen) return;
  const list = $('#checkList'), sh = q && q.shots, mine = q && ep && q.ep === ep.num;
  if (!q || !q.ep || !sh) {
    const l = ep && (q && q.last || {})[ep.num];
    $('#checkTitle').textContent = 'Checklist';
    $('#checkScore').innerHTML = ''; $('#checkScore').append(l && l.code === 0 ? '✓ All done' : 'Nothing rendering', el('small', { text: ep ? ` · Episode ${ep.num}` : '' }));
    $('#checkMeter').style.width = l && l.code === 0 ? '100%' : '0';
    $('#checkNext').textContent = (q && (q.order || []).length) ? `Next up: Episode ${q.order[0]}` : 'Save an edit, or Render, to start one.';
    list.innerHTML = ''; list.append(el('li', { class: 'empty', text: 'The steps show here while an episode renders.' }));
    return;
  }
  const steps = checkSteps(sh, mine), total = sh.total || steps.length, n = sh.done_count ?? steps.filter(s => s.status === 'done').length;
  const pct = total ? Math.round(n * 100 / total) : 0;
  const nx = steps.find(s => s.id === sh.next) || steps.find(s => s.status === 'next') || steps.find(s => s.status === 'running') || steps.find(s => s.status === 'todo');
  const num = s => s.kind === 'broll' ? 'B' : s.n != null ? String(s.n).padStart(3, '0') : '';
  $('#checkTitle').textContent = `Checklist · Episode ${q.ep}${mine ? '' : ' (another episode)'}`;
  $('#checkScore').innerHTML = ''; $('#checkScore').append(`${n} / ${total} done`, el('small', { text: ` · ${pct}%` }));
  $('#checkMeter').style.width = pct + '%';
  $('#checkNext').textContent = nx ? `next: ${num(nx)} ${nx.label || ''}` : 'done: stitching the episode';
  list.innerHTML = '';
  for (const s of steps) {
    const cur = s.id === sh.current || s.status === 'running';
    const st = s.status === 'done' ? 'done' : nx && s.id === nx.id ? 'next' : cur ? 'running' : 'todo';
    const li = el('li', { class: `${st} ${s.kind}`, title: `${st === 'done' ? 'Done' : st === 'next' ? 'Next' : st === 'running' ? 'Rendering now' : 'To do'}: ${s.label || s.id}` },
      el('span', { class: 'ic', text: st === 'done' ? '✓' : st === 'todo' ? '○' : '▶' }), el('span', { class: 'no', text: num(s) }), el('span', { class: 'lb', text: s.label || s.id }));
    li.onclick = () => checkPick(s, q.ep);
    list.append(li);
  }
  if (nx && nx.id !== checkNextId) {          // the next step comes into view as the render moves on
    checkNextId = nx.id;
    const li = list.querySelector('li.next'); if (li) li.scrollIntoView({ block: 'center' });
  }
}
function checkPick(s, num) {
  if (!ep || ep.num !== num) {
    const e = DATA.episodes.find(x => x.num === num);
    if (!e || (dirty && !confirm('Leave this episode without saving your edits?'))) return;
    play(false); $('#epSel').value = e.dir; loadEpisode(e.dir);
  }
  if (s.kind === 'broll') {
    const b = ((edl && edl.broll) || []).find(x => x.id === s.id);
    if (b) { brollSel = b.id; seek(b.start + 0.01); renderTimeline(); const blk = document.querySelector(`.blk.broll[data-id="${CSS.escape(b.id)}"]`); if (blk) blk.scrollIntoView({ block: 'nearest', inline: 'center' }); }
    return;
  }
  const e = events.find(x => x.id === s.id) || (s.n != null ? events[s.n - 1] : null);
  if (e) { select(e.id); seek(e.start + 0.01); }
}
async function watchJob() {
  const log = $('#joblog'); log.style.display = 'block';
  ['#replan', '#render'].forEach(b => $(b).disabled = true);
  for (;;) {
    const d = await (await fetch('/api/job')).json();
    log.textContent = d.log; log.scrollTop = log.scrollHeight;
    if (!d.running) {
      ['#replan', '#render'].forEach(b => $(b).disabled = false);
      status(d.code === 0 ? d.what + ': done' : d.what + ': failed (see the log)', d.code !== 0);
      if (d.code === 0) await reloadData(true);
      if (deltaAfterJob && d.code === 0) showDelta(true);
      deltaAfterJob = false;
      return;
    }
    status(d.what + '… ' + (d.log.trim().split('\n').pop() || ''));
    await new Promise(r => setTimeout(r, 1500));
  }
}
