// Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
// MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
/* script-editor.js — the episode editor's state, loading and clock (moved as it was from script-editor.html's inline script).
   A classic script, the first of script-editor.html's own (after editor_data.js); the others share its globals. */
'use strict';
const $ = s => document.querySelector(s);
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) e.append(k);
  return e;
};
const url = p => p ? '../' + p.split('/').map(encodeURIComponent).join('/') : '';   // from editor/ to the archive (and YOU_TUBE/, the series)
const store = { get(k, d) { try { const v = localStorage.getItem('wbs-ed-' + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
                set(k, v) { try { localStorage.setItem('wbs-ed-' + k, JSON.stringify(v)); } catch (e) {} } };

// ------------------------------------------------------------------ state
let DATA = window.EDITOR_DATA || { episodes: [] };
let ep = null, edl = null, edits = null, events = [], selId = null, selKey = 0, dirty = false, server = false;
let mode = 'preview', pps = store.get('pps', 14), tab = store.get('tab', 'move');
const FPS = 30, ZMAX = 3.0, ZMIN = 0.4, FADE = 0.5, OFF = 50;   // OFF: room for the track names
// a clear space opens the timeline before each chapter (display only: time runs on through it)
const GAP = 30;
let chapters = [];            // [time, beat] where each chapter after the first begins
const gapsBefore = t => { let n = 0; for (const [c] of chapters) { if (c <= t + 1e-6) n++; else break; } return n; };
const X = t => OFF + t * pps + GAP * gapsBefore(t);
function tAt(x) {             // the time at a timeline x (in a chapter's space: that chapter's start)
  x -= OFF;
  let g = 0;
  for (const [c] of chapters) {
    const end = c * pps + (g + 1) * GAP;
    if (x < end - GAP) break;
    if (x < end) return c;
    g++;
  }
  return Math.max(0, (x - g * GAP) / pps);
}
const voice = $('#voice');

// how a move speeds up and slows down between keyframes, as video.py's EASES
const EASES = { smooth: q => 0.5 - 0.5 * Math.cos(Math.PI * q), linear: q => q, in: q => q * q, out: q => 1 - (1 - q) * (1 - q) };
const EASE_NAMES = { smooth: 'Smooth: starts and ends gently', linear: 'Constant speed', in: 'Ease in: starts slow, ends fast', out: 'Ease out: starts fast, ends slow' };
const ease = (q, kind) => (EASES[kind] || EASES.smooth)(Math.min(1, Math.max(0, q)));
function keyed(keys, idx, p, kind) {
  const at = (i) => keys[i][idx] || 0;      // a missing value (the rotation, on older keyframes) is 0
  if (keys.length === 1) return at(0);
  for (let i = 0; i < keys.length - 1; i++) {
    const [t0] = keys[i], [t1] = keys[i + 1];
    if (p < t1) return at(i) + (at(i + 1) - at(i)) * ease((p - t0) / Math.max(1e-6, t1 - t0), kind);
  }
  return at(keys.length - 1);
}
// the camera at progress p, as video.py's zoom_filter draws it: zoom z and the view's top-left (x, y) as fractions of the canvas
function viewAt(keys, p, box, kind) {
  const [ox, oy, fw, fh] = box;
  const zfill = Math.min(ZMAX, Math.max(1 / fw, 1 / fh));
  const per = zfill > 1 ? zfill - 1 : 0.35, m = keyed(keys, 3, p, kind);
  const z = Math.max(ZMIN, Math.min(ZMAX, 1 + m * per));
  // zoom below 0: out past the picture's edge, the camera roaming a dark ground around it (as video.py's zoom_filter)
  const zmin = Math.min(1, Math.max(ZMIN, Math.min(...keys.map(k => 1 + (k[3] || 0) * per))));
  const lo = (1 - 1 / zmin) / 2, hi = lo + 1 / zmin;
  const cx = ox + keyed(keys, 1, p, kind) * fw, cy = oy + keyed(keys, 2, p, kind) * fh;
  const w = 1 / z, r = keyed(keys, 4, p, kind), a = r * Math.PI / 180;
  const cover = Math.abs(Math.cos(a)) + Math.abs(Math.sin(a)) * 16 / 9;     // zoomed in so the turned frame shows no corners
  const cl = (c) => Math.max(lo, Math.min(hi - w, c - w / 2));
  return { z, x: cl(cx), y: cl(cy), w, r, cover, zmin, lo };
}
const tc = t => { let f = Math.max(0, Math.round(t * FPS)); const ff = f % FPS; f = (f - ff) / FPS;
  return [Math.floor(f / 3600), Math.floor(f / 60) % 60, f % 60, ff].map(n => String(n).padStart(2, '0')).join(':'); };
const mmss = t => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
const beatOf = ev => edl.beats[ev.beat - 1];
const boxOf = ev => ev.kind === 'card' ? [0, 0, 1, 1] : (ev.frame && (ev.frame.ink || ev.frame.pic)) || [0.03, 0.03, 0.94, 0.94];
const label = ev => ev.caption || ev.title || ev.src || '';
const thumbOf = ev => ev.frame ? ev.frame.thumb || ev.frame.view : ev.frames ? ev.frames[0].thumb : ev.src;
const totalDur = () => events.reduce((a, e) => a + e.dur, 0);

function retime() {
  let t = 0; chapters = [];
  events.forEach((e, i) => { if (i && e.beat !== events[i - 1].beat) chapters.push([t, e.beat]); e.start = t; t += e.dur; });
}
function setDirty(v = true) { dirty = v; status(dirty ? 'Unsaved edits' : '', dirty); }
function status(msg, warn) { const s = $('#status'); s.textContent = msg; s.className = warn ? 'dirty' : ''; s.title = msg; }
function shotEdit(id) { follow(id); touched(id); return (edits.shots[id] = edits.shots[id] || {}); }
// the shots you edit, latest first: the render takes them first (edits.json "recent")
function touched(id) { edits.recent = [id, ...(edits.recent || []).filter(x => x !== id)].slice(0, 40); }
// an edit brings the playhead to it: into the shot, or to the keyframe being edited (not while playing)
function follow(id, key) {
  const e = events.find(x => x.id === id); if (!e || playing) return;
  if (key != null && e.keys && e.keys[key]) seek(Math.min(e.start + spanOf(e) - 0.02, e.start + e.keys[key][0] * spanOf(e) + 0.001));
  else { const t = now(); if (t < e.start || t >= e.start + e.dur) seek(e.start + 0.01); }
}
function idx(id) { return events.findIndex(e => e.id === id); }
const sel = () => events.find(e => e.id === selId);

// ------------------------------------------------------------------ loading
// The place you are at, in the URL (?ep=1&shot=18&tab=move&key=2&t=164.00) and remembered per episode, so a reload, a
// bookmark or coming back to an episode opens where you left off.
let posReady = false, urlT = null;
function syncUrl() {
  if (!posReady || !ep) return;
  clearTimeout(urlT);
  urlT = setTimeout(() => {
    const s = sel(), t = now(), P = new URLSearchParams({ ep: ep.num });
    if (s) { P.set('shot', idx(s.id) + 1); P.set('tab', tab); if (tab === 'move' && s.keys && s.keys.length) P.set('key', selKey + 1); }
    P.set('t', t.toFixed(2));
    history.replaceState(null, '', '?' + P.toString().replace(/%2F/g, '/'));
    document.title = `Ep ${ep.num}${s ? ' · Shot ' + (idx(s.id) + 1) : ''} · ${tc(t)} · Episode Editor`;
    store.set('pos:' + ep.dir, { shot: s ? idx(s.id) + 1 : null, id: s ? s.id : null, tab, key: selKey + 1, t });
  }, 250);
}
function restorePos(p) {
  if (!p || !events.length) return;
  const s = (p.id && events.find(e => e.id === p.id)) || (p.shot && events[p.shot - 1]);
  if (p.tab && ['picture', 'move', 'timing', 'beat'].includes(p.tab)) tab = p.tab;
  if (s) { select(s.id); if (p.key && s.keys && p.key <= s.keys.length) { selKey = p.key - 1; renderInspector(); } }
  if (p.t != null && isFinite(p.t)) seek(p.t); else if (s) seek(s.start + 0.01);
}
function loadEpisode(dir, keepSel) {
  ep = DATA.episodes.find(e => e.dir === dir) || DATA.episodes[0];
  if (!ep) { $('#stage').textContent = 'No episodes found. Run build_series.py first.'; return; }
  store.set('ep', ep.dir);
  $('#epTitle').value = ep.title.replace(/- /g, ': ');
  edl = ep.edl;
  edits = JSON.parse(JSON.stringify(ep.edits || {}));
  for (const k of ['beats', 'shots', 'order']) edits[k] = edits[k] || {};
  edits.add = edits.add || [];
  if (!edl) {
    events = []; renderAll();
    $('#stage').innerHTML = '<div style="color:#fff;padding:20px">This episode has no edit decision list yet. Press Re-plan to make one.</div>';
    return;
  }
  events = edl.events.map(e => Object.assign({}, e, { keys: (e.keys || []).map(k => k.slice()) }));
  retime();
  voice.src = url(edl.voice) + '?v=' + Math.round(ep.edl_time);
  loadWave(voice.src);
  $('#ab').dataset.key = '';
  if (!keepSel || !events.some(e => e.id === selId)) selId = null;
  setDirty(false);
  renderAll();
  seek(1);
}
function reloadData(keepSel) {
  return new Promise(res => {
    const s = document.createElement('script');
    s.src = 'editor_data.js?t=' + Date.now();
    s.onload = () => { DATA = window.EDITOR_DATA; fillEpisodes(); const t = now(); loadEpisode(ep && ep.dir, keepSel); seek(t); s.remove(); res(); };
    s.onerror = () => { s.remove(); res(); };
    document.head.append(s);
  });
}
function fillEpisodes() {
  const sel = $('#epSel'); sel.innerHTML = '';
  for (const e of DATA.episodes) sel.append(el('option', { value: e.dir, 'data-num': e.num, text: epLabel(e) }));
  if (ep) sel.value = ep.dir;
}
// each episode's render, in the picker: ✓ rendered, ▶ rendering, ○ queued, ✗ failed
let epMarks = {};
const epLabel = e => `${epMarks[e.num] ? epMarks[e.num] + ' ' : ''}${e.num}. ${e.title}${e.edl ? '' : ' (not planned)'}`;
function markEpisodes(q) {
  const m = {};
  for (const [n, l] of Object.entries(q.last || {})) m[n] = l.code === 0 ? '✓' : l.code === 'stopped' ? '○' : '✗';
  for (const n of [...(q.order || []), ...Object.keys(q.pending || {})]) m[n] = '○';
  if (q.ep) m[q.ep] = '▶';
  epMarks = m;
  document.querySelectorAll('#epSel option').forEach(o => { const e = DATA.episodes.find(x => x.num === o.dataset.num); if (e) o.textContent = epLabel(e); });
}

// ------------------------------------------------------------------ the clock
let clockT = 0, clockStart = null, playing = false;
let rate = 1, startT = 0, armed = false;      // J/K/L: the speed (below 0: backwards), where play began, the clip loop on
let inPt = null, outPt = null;                // the In and Out marks (I, O)
const vid = () => $('#stage video');
function now() {
  if (mode === 'video' && vid() && !(playing && rate < 0)) return vid().currentTime;
  if (playing && rate > 0 && voice.readyState >= 2 && !voice.paused) return voice.currentTime;
  if (playing && clockStart !== null) return clockT + rate * (performance.now() - clockStart) / 1000;
  return clockT;
}
function seek(t) {
  t = Math.max(0, Math.min(totalDur(), t));
  if (!playing) syncUrl();
  clockT = t; if (playing) clockStart = performance.now();
  try { voice.currentTime = t; } catch (e) {}
  if (mode === 'video' && vid()) vid().currentTime = t;
  draw(t);
}
// a selected clip loops: from its start through its dissolve into the next shot
let looping = store.get('loop', true);
// In to Out when both are marked, else the selected clip
function loopRange() {
  if (txRun) return txRun;           // ▶ Run in the A/B viewer: the transition, over and over
  if (!looping) return null;
  if (inPt !== null && outPt !== null && outPt > inPt) return [inPt, outPt];
  const s = sel();
  return s ? [s.start, Math.min(totalDur(), s.start + spanOf(s))] : null;
}
// play from the playhead at speed r (below 0: backwards, silent), or stop
function play(on = !playing, r = 1, loopClip = false) {
  clockT = now(); rate = r; playing = on;
  if (!on) syncUrl();
  const L = loopRange();
  // the selected clip loops only when you play it with the Play button; Space, J and L play on through, the selection following
  startT = clockT; armed = !!L && r > 0 && clockT >= L[0] - 0.05 && clockT < L[1] && (loopClip || (inPt !== null && outPt !== null));
  $('#play').textContent = on ? (r === 1 ? '❚❚ Pause' : `❚❚ ${r > 0 ? '▶' : '◀'} ${Math.abs(r)}×`) : '▶ Play';
  voice.pause();
  if (mode === 'video' && vid()) { if (on && r > 0) { vid().playbackRate = r; vid().play(); } else vid().pause(); }
  else if (on && r > 0) { voice.playbackRate = r; voice.currentTime = clockT; voice.play().catch(() => {}); }
  clockStart = performance.now();
  if (on) requestAnimationFrame(tick);
}
function tick() {
  if (!playing) return;
  const t = now(), L = loopRange();
  if (rate > 0) {
    if (L && armed && t >= L[1]) { seek(L[0]); requestAnimationFrame(tick); return; }
    if (!armed && outPt !== null && startT < outPt && t >= outPt) { play(false); seek(outPt); return; }
    if (t >= totalDur()) { play(false); seek(totalDur()); return; }
  } else {
    const floor = inPt !== null && startT > inPt ? inPt : 0;
    if (t <= floor) { play(false); seek(floor); return; }
    if (mode === 'video' && vid()) vid().currentTime = t;
  }
  draw(t, true);
  // the clip playing is the one selected: the timeline marks it and the inspector shows it, clip to clip
  if (!armed && edl) { const e = eventAt(t); if (e && e.id !== selId) { const k = tab; select(e.id); tab = k; } }
  requestAnimationFrame(tick);
}
// Space: from the In mark, or the start; J / L: back / forward from the playhead, faster each press; K: stop
function playFromIn() { if (playing) return play(false); seek(inPt !== null ? inPt : 0); play(true); }
function shuttle(dir) {
  const r = playing && Math.sign(rate) === dir ? Math.max(-8, Math.min(8, rate * 2)) : dir;
  play(true, r);
}
function mark(which, clear) {
  const t = now();
  if (which === 'in') inPt = clear ? null : t; else outPt = clear ? null : t;
  if (inPt !== null && outPt !== null && outPt < inPt) [inPt, outPt] = [outPt, inPt];
  status(clear ? `${which === 'in' ? 'In' : 'Out'} cleared` : `${which === 'in' ? 'In' : 'Out'} at ${tc(t)}`);
  renderTimeline();
}
