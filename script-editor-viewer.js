// Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
// MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
/* script-editor-viewer.js — the viewer and the A/B viewer (moved as they were from script-editor.html's inline script).
   A classic script of script-editor.html's own (after editor_data.js); it shares script-editor.js's globals. */
'use strict';
// ------------------------------------------------------------------ the viewer
let shownId = null;
function eventAt(t) {
  let lo = 0, hi = events.length - 1;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (events[m].start <= t) lo = m; else hi = m - 1; }
  return events[lo];
}
// a shot runs its handle into the next one, the two dissolving (edl.dissolve seconds); its move spans all of that
const dissolveOf = () => (edl && edl.dissolve) || 0;
const handleOf = e => idx(e.id) < events.length - 1 ? dissolveOf() : 0;
const spanOf = e => e.dur + handleOf(e);
// a stack-up's layout: yours, else two side by side (each half the screen), three side by side when all are tall (else one
// on the left half, two stacked on the right), four in a grid
function triLayout(ev) {
  const fr = ev.frames || [], n = (ev.srcs || fr).length;
  if (ev.layout) return ev.layout;
  if (n >= 4) return 'grid';
  if (n === 3) return fr.length && fr.every(f => f.pic[2] * 16 < f.pic[3] * 9) ? 'side' : 'half';
  return 'side';
}
let brollSel = null;            // the b-roll block picked (from its lane or the checklist)
// the b-roll (V2) behind the A-roll at time t
const brollAt = t => ((edl && edl.broll) || []).find(b => t >= b.start && t < b.start + b.dur + dissolveOf()) || null;
function brollLayer(b) {
  const tri = el('div', { class: 'tri ' + triLayout(b) });
  (b.frames && b.frames.length ? b.frames.map(f => f.view) : b.srcs).forEach(p => tri.append(el('div', {}, el('img', { src: url(p), alt: '' }))));
  return el('div', { class: 'broll', 'data-id': b.id }, tri);
}
function buildShot(ev) {
  const wrap = el('div', { class: 'shotwrap', 'data-id': ev.id });
  const rot = el('div', { class: 'rot' });
  wrap.append(rot);
  const cv = el('div', { class: 'cv' });
  if (ev.kind === 'card') {
    // the camera moves over the picture (or paper); the shade and the type stand still on it, as video.py renders a card
    cv.append(ev.frame ? el('img', { class: 'under', src: url(ev.frame.view), alt: '' }) : el('div', { class: 'paper' }));
    rot.append(cv);
    const ink = ev.frame ? '#f3efe4' : '#1c1c1c', soft = ev.frame ? '#d8d0bf' : '#6d6a63';
    if (ev.frame) wrap.append(el('div', { class: 'grad' }));
    wrap.append(el('div', { class: 'ctop', style: `color:${soft}`, text: ev.top || '' }), el('div', { class: 'cbar' }),
                el('div', { class: 'ctitle', style: `color:${ink}`, text: ev.title || '' }),
                el('div', { class: 'csub', style: `color:${soft}`, text: ev.sub || '' }));
  } else if (ev.kind === 'triple') {
    const tri = el('div', { class: 'tri ' + triLayout(ev) });
    (ev.frames || []).forEach(f => tri.append(el('div', {}, el('img', { src: url(f.view), alt: '' }))));
    wrap.append(tri);
  } else {
    const layers = ev.kind === 'xfade' && ev.frames ? ev.frames : [ev.frame || { view: ev.src, pic: [0.03, 0.03, 0.94, 0.94] }];
    const overB = ev.kind === 'pic' && !ev.lift && edl.broll && edl.broll.length;    // the b-roll shows around the picture
    if (overB) wrap.classList.add('overb');
    layers.forEach((f, i) => {
      const c = i ? el('div', { class: 'cv' }) : cv;
      if (!overB) c.append(el('img', { class: 'bgblur', src: url(f.thumb || f.view), alt: '' }));
      const [x, y, w, h] = f.pic;
      // the thumbnail at once, the full picture when it has loaded
      const fg = el('img', { class: 'fg', src: url(f.thumb || f.view), alt: '', style: `left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%` });
      if (f.thumb) { const full = new Image(); full.onload = () => { fg.src = full.src; }; full.src = url(f.view); }
      c.append(fg);
      rot.append(c);
    });
    if (ev.lift) wrap.append(el('span', { class: 'badge', text: 'layer lift: the traced drawing rises off the scan' }));
  }
  if (ev.kind !== 'card') wrap.append(el('div', { class: 'cap', text: ev.caption || '' }));
  return wrap;
}
function animateShot(ev, wrap, t) {
  const lt = t - ev.start, p = Math.min(1, Math.max(0, lt / Math.max(1e-3, spanOf(ev))));
  const cvs = wrap.querySelectorAll('.cv');
  if (ev.kind === 'xfade' && ev.frames) {
    const m = edl.moves;
    const place = (c, keys, box) => { const v = viewAt(keys, p, box); c.style.transform = `scale(${v.z}) translate(${-v.x * 100}%,${-v.y * 100}%)`; };
    place(cvs[0], m.push, ev.frames[0].ink); place(cvs[1], m.push_on, ev.frames[1].ink);
    const mix = Math.min(2.4, spanOf(ev) * 0.3);
    cvs[1].style.opacity = Math.min(1, Math.max(0, (lt - spanOf(ev) * 0.42) / mix));
  } else if (ev.kind === 'triple') {
    wrap.querySelectorAll('.tri img').forEach((im, i) => {
      const e = ease(p), z = i % 2 ? 1.18 - 0.14 * e : 1.04 + 0.14 * e;
      im.style.transform = `scale(${z})`; im.parentNode.style.opacity = Math.min(1, Math.max(0, (lt - 0.25 - 0.55 * i) / 0.9));
    });
  } else if (cvs[0] && ev.keys.length) {
    const v = viewAt(ev.keys, p, boxOf(ev), ev.ease);
    cvs[0].style.transform = `scale(${v.z}) translate(${-v.x * 100}%,${-v.y * 100}%)`;
    wrap.querySelector('.rot').style.transform = v.r ? `rotate(${v.r}deg) scale(${v.cover})` : '';
  }
}
function draw(t, auto) {
  $('#tc').textContent = tc(t);
  $('#playhead').style.left = X(t) + 'px';
  if (!edl) return;
  const ev = eventAt(t), st = $('#stage');
  st.style.setProperty('--u', st.clientHeight / 2160 + 'px');
  if (mode === 'video') {
    if (shownId !== '__video') {
      shownId = '__video'; st.innerHTML = '';
      if (ep.video) {
        const v = el('video', { src: url(ep.video) + '?v=' + Math.round(ep.video_time), controls: false, preload: 'auto' });
        v.addEventListener('loadedmetadata', () => { v.currentTime = clockT; });
        st.append(v);
        if (ep.edl_time > ep.video_time + 5) st.append(el('span', { class: 'badge', text: 'Rendered before the latest plan' }));
      } else st.append(el('div', { style: 'color:#fff;padding:20px', text: 'Not rendered yet. Press Render.' }));
    }
  } else if (ev) {
    // the shot now and, while it dissolves in, the one before it underneath
    if (shownId === '__video' || shownId === null) { st.innerHTML = ''; shownId = 'shots'; }
    const i = idx(ev.id), D = dissolveOf();
    const prev = i > 0 && t < ev.start + D ? events[i - 1] : null;
    const want = prev ? [prev, ev] : [ev];
    [...st.querySelectorAll('.shotwrap')].forEach(w => { if (!want.some(e => e.id === w.dataset.id)) w.remove(); });
    let black = st.querySelector('.black');
    if (!black) { black = el('div', { class: 'black' }); st.append(black); }
    const B = brollAt(t), bl = st.querySelector('.broll');
    if (bl && (!B || bl.dataset.id !== B.id)) bl.remove();
    if (B && !st.querySelector('.broll')) st.prepend(brollLayer(B));
    const bnow = st.querySelector('.broll');
    if (bnow) {             // each panel drifting, as the render moves them
      const q = ease((t - B.start) / Math.max(1e-3, B.dur));
      bnow.querySelectorAll('img').forEach((im, k) => { im.style.transform = `scale(${k % 2 ? 1.18 - 0.14 * q : 1.04 + 0.14 * q})`; });
    }
    want.forEach(e => {
      let w = st.querySelector(`.shotwrap[data-id="${CSS.escape(e.id)}"]`);
      if (!w) { w = buildShot(e); st.insertBefore(w, black); }
      animateShot(e, w, t);
    });
    st.querySelectorAll('.shotwrap').forEach(w => {
      const isNew = w.dataset.id === ev.id;
      txStyle(w, prev ? (isNew ? 'in' : 'out') : '', prev ? Math.min(1, Math.max(0, (t - ev.start) / D)) : 1, prev ? txOf(ev) : 'fade');
    });
    if (prev) st.insertBefore(st.querySelector(`.shotwrap[data-id="${CSS.escape(ev.id)}"]`), black);    // the new shot on top
    const T = totalDur(), F = (edl && edl.fade) || FADE;
    black.style.opacity = 1 - Math.min(1, t / F, (T - t) / F);     // only the episode's start and end go through black
    const nx = events[i + 1];
    if (nx && nx.frame) new Image().src = url(nx.frame.view);
  }
  // the timeline follows, the script lights the word being said, the inspector shows the camera now
  if (auto) {
    const sc = $('#tlscroll'), x = X(t);
    if (x < sc.scrollLeft + 50 || x > sc.scrollLeft + sc.clientWidth - 80) sc.scrollLeft = x - 120;
  }
  if (ev) {
    const b = beatOf(ev);
    if (scriptBeat !== b.n && !scriptEditing) renderScript(b.n);
    const lt = t - b.start;
    let k = -1; b.words.forEach((w, i) => { if (w.t <= lt) k = i; });
    document.querySelectorAll('#words .w.now').forEach(w => w.classList.remove('now'));
    const w = document.querySelector(`#words .w[data-i="${k}"]`); if (w) w.classList.add('now');
    if (sel()) drawNowRect(t);
  }
  drawAB(t);
}

// ------------------------------------------------------------------ the A/B viewer
// The dissolve at the playhead (or the next one): A, the shot going out, and B, the shot coming in, each on its own at that
// moment, with the mix between them. Scrub it with the slider, stop anywhere, click A or B to edit its move.
let abOn = store.get('ab', true), txRun = null;
// the transitions a cut can have (ffmpeg xfade's names, so the render does the same): faked live here, rendered by video.py
const TX = { fade: 'Dissolve', fadeblack: 'Dip to black', wipeleft: 'Wipe', slideleft: 'Push', cut: 'Cut' };
const txOf = e => (e && TX[e.transition]) ? e.transition : 'fade';
// one side of a transition at f (0..1 through it): side 'out' (A, leaving), 'in' (B, arriving), or '' (no transition)
function txStyle(w, side, f, kind) {
  let o = 1, tr = '', clip = '';
  if (side === 'in') {
    if (kind === 'fade') o = f;
    else if (kind === 'fadeblack') o = Math.max(0, f * 2 - 1);
    else if (kind === 'wipeleft') clip = `inset(0 0 0 ${(1 - f) * 100}%)`;
    else if (kind === 'slideleft') tr = `translateX(${(1 - f) * 100}%)`;
    else if (kind === 'cut') o = f > 0 ? 1 : 0;
  } else if (side === 'out') {
    if (kind === 'fadeblack') o = Math.max(0, 1 - f * 2);
    else if (kind === 'slideleft') tr = `translateX(${-f * 100}%)`;
  }
  w.style.opacity = o; w.style.transform = tr; w.style.clipPath = clip;
}
function stopRun() { if (!txRun) return; txRun = null; play(false); const b = $('#ab .run'); if (b) b.classList.remove('on'); }
function abPair(t) {
  const D = dissolveOf(); if (!D || events.length < 2) return null;
  const s = sel(), k = s ? idx(s.id) : -1;
  if (s && k < events.length - 1) return { a: s, b: events[k + 1], i: k + 1, D };       // the selected shot, and the next
  let i = idx(eventAt(t).id);
  if (!(i > 0 && t < events[i].start + D)) i = Math.min(events.length - 1, i + 1);    // not in one: the next
  return i > 0 ? { a: events[i - 1], b: events[i], i, D } : null;
}
function drawAB(t) {
  const box = $('#ab');
  box.hidden = !abOn || mode !== 'preview' || !edl;
  if (box.hidden) return;
  const P = abPair(t);
  if (!P) { box.innerHTML = '<span class="hint">No dissolves in this episode.</span>'; box.dataset.key = ''; return; }
  const { a, b, i, D } = P, inside = t >= b.start && t < b.start + D;
  const tt = inside ? t : b.start, f = Math.min(1, Math.max(0, (tt - b.start) / D));
  const key = a.id + '>' + b.id;
  if (box.dataset.key !== key) {
    box.dataset.key = key; box.innerHTML = '';
    const range = el('input', { type: 'range', min: 0, max: 1000, value: 0, 'aria-label': 'Through the dissolve' });
    range.oninput = () => { play(false); seek(b.start + (+range.value / 1000) * D * 0.999); };
    const side = (e, n, lab) => {
      const st = el('div', { class: 'stage' });
      const w = el('div', { class: 'side', 'data-id': e.id, title: `Edit ${lab}: shot ${n}'s move (the playhead stays here)`,
                            onclick: () => { play(false); const keep = now(); tab = 'move'; store.set('tab', 'move'); select(e.id); seek(keep); } },
        el('div', { class: 'lbl' }, el('span', {}, el('b', { text: lab }), ` · ${n}. ${e.kind === 'pic' ? e.move : e.kind}`),
          el('span', { class: 'pct' })),
        st);
      st.append(buildShot(e));
      return w;
    };
    const kind = el('select', { 'aria-label': 'The transition into B', title: 'How A goes into B (the render does the same)',
      onchange: () => { b.transition = kind.value === 'fade' ? undefined : kind.value; const se = shotEdit(b.id);
        if (b.transition) se.transition = b.transition; else delete se.transition; setDirty(); box.dataset.key = ''; draw(now()); } },
      ...Object.entries(TX).map(([v, n]) => el('option', { value: v, text: n, selected: v === txOf(b) || undefined })));
    const run = el('button', { class: 'run' + (txRun ? ' on' : ''), text: txRun ? '❚❚ Stop' : '▶ Run',
      title: 'Play the transition over and over on the picture above (Esc stops)',
      onclick: () => {
        if (txRun) { stopRun(); run.textContent = '▶ Run'; return; }
        txRun = [Math.max(0, b.start - 1.5), Math.min(totalDur(), b.start + D + 1.5)];
        run.classList.add('on'); run.textContent = '❚❚ Stop'; seek(txRun[0]); play(true, 1, true);
      } });
    box.append(el('div', { class: 'abbar' },
      el('b', { text: `${i}. current → ${i + 1}. next` }), kind, run, el('span', { class: 'what' }), range,
      el('button', { text: 'Edit A', onclick: () => box.querySelectorAll('.side')[0].click() }),
      el('button', { text: 'Edit B', onclick: () => box.querySelectorAll('.side')[1].click() })),
      el('div', { class: 'pair' }, side(a, i, 'A · current'), side(b, i + 1, 'B · next')),
      el('div', { class: 'mixbar' }, el('div')));
    box._range = range;
  }
  box.querySelector('.what').textContent = inside ? `${tc(tt)} · ${(D * f).toFixed(2)} of ${D} s` : `next, at ${tc(b.start)}`;
  if (document.activeElement !== box._range) box._range.value = Math.round(f * 1000);
  box.querySelector('.mixbar div').style.width = f * 100 + '%';
  box.querySelectorAll('.side').forEach((w, k) => {
    const e = k ? b : a, st = w.querySelector('.stage');
    st.style.setProperty('--u', st.clientHeight / 2160 + 'px');
    w.classList.toggle('on', e.id === selId);
    w.querySelector('.pct').textContent = `${Math.round((k ? f : 1 - f) * 100)}%`;
    animateShot(e, st.querySelector('.shotwrap'), tt);
  });
}
// the voice's waveform: peaks a hundredth of a second apart, from edl.voice
const WAVE_RATE = 100;
let wave = null, waveSrc = '';
async function loadWave(src) {
  if (src === waveSrc) return; waveSrc = src; wave = null;
  try {
    const buf = await (await fetch(src)).arrayBuffer();
    const au = await new OfflineAudioContext(1, 1, 22050).decodeAudioData(buf);
    const d = au.getChannelData(0), per = au.sampleRate / WAVE_RATE, n = Math.ceil(d.length / per), pk = new Float32Array(n);
    for (let i = 0; i < n; i++) { let m = 0; for (let j = Math.floor(i * per), e = Math.min(d.length, Math.floor((i + 1) * per)); j < e; j++) { const v = Math.abs(d[j]); if (v > m) m = v; } pk[i] = m; }
    let top = 0; for (const v of pk) if (v > top) top = v;
    if (top) for (let i = 0; i < n; i++) pk[i] /= top;
    if (src === waveSrc) { wave = pk; renderTimeline(); }
  } catch (e) { /* opened from the disk, or no voice yet: the voice stays as plain blocks */ }
}
function waveCanvas(t0, dur) {
  const w = Math.max(1, Math.round(dur * pps)), h = 56, dpr = Math.min(2, devicePixelRatio || 1);
  const c = el('canvas', { class: 'wave', width: Math.min(32000, Math.round(w * dpr)), height: h * dpr, style: `left:${X(t0)}px;width:${w}px` });
  const g = c.getContext('2d'), sx = c.width / w;
  g.scale(sx, dpr);
  g.fillStyle = getComputedStyle(document.documentElement).getPropertyValue('--acc') || '#b0412e';
  for (let x = 0; x < w; x++) {
    const i0 = Math.floor((t0 + x / pps) * WAVE_RATE), i1 = Math.max(i0 + 1, Math.floor((t0 + (x + 1) / pps) * WAVE_RATE));
    let m = 0; for (let i = i0; i < i1 && i < wave.length; i++) if (wave[i] > m) m = wave[i];
    const a = Math.max(0.5, Math.sqrt(m) * (h / 2 - 2));
    g.fillRect(x, h / 2 - a, 1, a * 2);
  }
  return c;
}
