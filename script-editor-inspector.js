// Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
// MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
/* script-editor-inspector.js — the inspector (moved as it was from script-editor.html's inline script).
   A classic script of script-editor.html's own (after editor_data.js); it shares script-editor.js's globals. */
'use strict';
// ------------------------------------------------------------------ the inspector
function select(id) {
  if (id !== selId) stopRun();         // a running transition belongs to the shot it was started on
  selId = id; selKey = 0; if (tab === 'beat') tab = store.get('tab', 'move'); renderTimeline(); renderInspector();
  const s = sel(); if (!s) return;
  renderScript(s.beat);
  const sc = $('#tlscroll'); if (X(s.start) < sc.scrollLeft + 50 || X(s.start + s.dur) > sc.scrollLeft + sc.clientWidth) sc.scrollLeft = X(s.start) - 150;
}
// the shot's properties in tabs: Picture, Move, Timing; and the chapter's shots
function renderInspector() {
  syncUrl();
  const r = $('#right'); r.innerHTML = '';
  if (!edl) return;
  const s = sel();
  const n = s ? s.beat : scriptBeat || 1;
  const tabBtn = (k, label) => el('button', { class: tab === k ? 'on' : '', text: label, onclick: () => { tab = k; if (k !== 'beat') store.set('tab', k); renderInspector(); } });
  if (!s && tab !== 'beat') tab = 'beat';
  r.append(el('div', { class: 'tabs' }, ...(s ? [tabBtn('picture', 'Picture'), tabBtn('move', 'Move'), tabBtn('timing', 'Timing')] : []),
    tabBtn('beat', `Chapter ${n}`)));
  if (tab === 'beat' || !s) return renderBeatList(r, n);
  const i = idx(s.id), b = beatOf(s);
  r.append(el('h2', {}, el('span', { text: `Shot ${i + 1} · ${s.kind === 'pic' ? s.move : s.kind}`, title: s.id }),
    el('button', { text: '◀', title: tab === 'move' ? 'Previous keyframe (then the shot before)' : 'Previous shot (←)', onclick: () => tab === 'move' ? stepKey(-1) : step(-1) }),
    el('button', { text: '▶', title: tab === 'move' ? 'Next keyframe (then the next shot)' : 'Next shot (→)', onclick: () => tab === 'move' ? stepKey(1) : step(1) })));
  const row = (lab, input) => el('div', { class: 'row' }, el('label', { text: lab }), input);
  const inp = (val, on, attrs = {}) => { const x = el('input', Object.assign({ value: val ?? '' }, attrs)); x.addEventListener('change', () => on(x.value)); return x; };
  const body = el('div', { class: 'tabbody' });
  r.append(body);
  if (tab === 'picture') {
    if (s.kind === 'card') {
      const cardText = (k, lab, hint) => body.append(row(lab, inp(s[k], v => { shotEdit(s.id)[k] = v; s[k] = v; setDirty(); shownId = null; draw(now()); renderTimeline(); },
                                                              { placeholder: hint })));
      cardText('title', 'Title', 'the title on the card');
      cardText('top', 'Above', 'the small line above it');
      cardText('sub', 'Below', 'the line under it');
      body.append(row('Picture', inp(s.under || '', v => { shotEdit(s.id).under = v.trim(); setDirty(); status('Re-plan to lay the title over the new picture', true); }, { placeholder: 'archive path of the picture under the title' })));
      body.append(row('', el('button', { text: 'Choose picture…', onclick: () => browse(p => { shotEdit(s.id).under = p; setDirty(); status('Re-plan to lay the title over the new picture', true); renderInspector(); }, s.under) })));
      body.append(suggestBox(s, p => { shotEdit(s.id).under = p; s.under = p; setDirty(); status('Re-plan to lay the title over the new picture', true); renderInspector(); }, s.under));
      body.append(row('Turn', turnSelect(s)));
      body.append(el('p', { class: 'hint', text: 'Turn stands the picture a quarter turn at a time. To tilt it by any angle, or turn it slowly, use Rotate on the Move tab.' }));
    } else {
      body.append(row('Caption', inp(s.caption, v => { shotEdit(s.id).caption = v; s.caption = v; setDirty(); shownId = null; draw(now()); })));
      if (s.kind === 'pic') {
        body.append(row('Picture', inp(s.src, v => { shotEdit(s.id).src = v.trim(); setDirty(); status('Re-plan to fit the new picture', true); })));
        body.append(row('', el('div', {}, el('button', { text: 'Swap picture…', onclick: () => browse(p => { shotEdit(s.id).src = p; setDirty(); status('Re-plan to fit the new picture', true); }, s.src) }),
          ' ', el('a', { href: url(s.src), target: '_blank', text: 'open' }))));
        body.append(row('Turn', turnSelect(s)));
        body.append(suggestBox(s, p => { shotEdit(s.id).src = p; s.src = p; setDirty(); status(`Shot ${i + 1} will show ${p.split('/').pop()}: Re-plan to fit it`, true); renderInspector(); }, s.src));
        body.append(row('', el('button', { text: '+ Make it a two-up…', title: 'Add a second picture: the two share the frame', onclick: () => browse(p => setPanels(s, [s.src, p])) })));
        if (s.traceable || s.lift) {
          const fx = el('select', { 'aria-label': 'Effect' }, ...[['', 'Automatic'], ['lift', 'Schematic overlay: the traced drawing lifts off the scan'], ['none', 'None: the camera move only']]
            .map(([v, n]) => el('option', { value: v, text: n, selected: (s.effect || '') === v })));
          fx.addEventListener('change', () => { if (fx.value) shotEdit(s.id).effect = fx.value; else delete shotEdit(s.id).effect; s.effect = fx.value || undefined;
            setDirty(); status('Re-plan to apply the effect', true); });
          body.append(row('Effect', fx));
        }
      } else if (s.kind === 'triple') {
        const lay = el('select', { 'aria-label': 'Layout' }, ...[['', `Automatic (${triLayout({ ...s, layout: '' })})`], ['side', 'Side by side'], ['stack', 'Top and bottom'],
                                                                ['half', 'One on the left half, two stacked right'], ['grid', 'Grid, two by two']]
          .map(([v, n]) => el('option', { value: v, text: n, selected: (s.layout || '') === v })));
        lay.addEventListener('change', () => { s.layout = lay.value || undefined; if (lay.value) shotEdit(s.id).layout = lay.value; else delete shotEdit(s.id).layout;
          setDirty(); shownId = null; draw(now()); renderTimeline(); });
        body.append(row('Layout', lay));
        s.srcs.forEach((p, k) => body.append(row(`Panel ${k + 1}`, el('div', { class: 'panel' },
          el('img', { src: url((frameFor(p) || {}).thumb || p), alt: '' }), el('span', { text: p.split('/').pop(), title: p }),
          el('button', { text: 'Swap…', onclick: () => browse(q => { const l = s.srcs.slice(); l[k] = q; setPanels(s, l); }, p) }),
          el('button', { class: 'x', text: '×', title: s.srcs.length > 2 ? 'Remove this panel' : 'Remove this panel: the other one fills the frame',
            onclick: () => setPanels(s, s.srcs.filter((_, q) => q !== k)) })))));
        if (s.srcs.length < 4) body.append(row('', el('button', { text: '+ Add a panel…', onclick: () => browse(q => setPanels(s, [...s.srcs, q])) })));
      } else (s.srcs || []).forEach(p => body.append(row('', el('a', { href: url(p), target: '_blank', class: 'hint', text: p.split('/').pop() }))));
      if (s.named && s.named.length) body.append(el('p', { class: 'hint', text: '★ The script names it: ' + [...new Set(s.named.map(k => (b.words[k] || {}).w))].join(', ') }));
    }
  } else if (tab === 'timing') {
    const cueW = s.cue != null ? (b.words[s.cue] || {}).w : null;
    body.append(row('Length', el('div', {},
      inp(s.dur.toFixed(2), v => { const d = Math.max(1, +v || s.dur); s.dur = d; s.hold = d; shotEdit(s.id).hold = d; retime(); setDirty(); renderTimeline(); }, { type: 'number', step: '0.1', min: '1', style: 'width:80px' }),
      ' s ', s.hold ? el('button', { text: 'auto', title: 'Let the plan time it again', onclick: () => { delete shotEdit(s.id).hold; s.hold = null; setDirty(); status('Re-plan to retime', true); renderInspector(); } }) : el('span', { class: 'hint', text: '(timed by the plan)' }))));
    body.append(row('Starts at', el('span', { text: tc(s.start) })));
    if (s.kind !== 'card') body.append(row('Cut on', el('div', {},
      el('b', { text: cueW ? `“${cueW}”` : '—' }), ' ',
      el('button', { text: 'none', title: 'Not cued to a word', onclick: () => { shotEdit(s.id).cue = -1; s.cue = null; setDirty(); renderAll(); } }), ' ',
      el('button', { text: 'auto', title: 'Find the word that names it', onclick: () => { delete shotEdit(s.id).cue; setDirty(); status('Re-plan to find the cue again', true); } }),
      el('div', { class: 'hint', text: 'Click a word in the script to cut there.' }))));
    body.append(el('p', { class: 'hint', text: `It dissolves into the next shot over ${dissolveOf()} s; drag its right edge on the timeline to hold it longer.` }));
  } else {
    if (s.kind === 'pic' || s.kind === 'card') {
      body.append(movePalette(s));
      if (s.lift) body.append(el('p', { class: 'hint', text: 'Schematic overlay: the scan dims and the traced drawing lifts off it, with its shadow. Its move is fixed; set Effect to None (Picture tab) to give it a camera move instead.' }));
      if (s.keys.length) { body.append(keyStage(s), moveTiming(s), keyTable(s));
        body.append(el('p', { class: 'hint', text: 'Each box is the camera at a keyframe: drag it to move, scroll on it to zoom. u, v: where the camera centres (0–1 across, down the picture); zoom: 0 the whole picture, 1 filling the screen, above 1 into detail, below 0 out past its edge. Handles: drag a box to move the camera, a corner to zoom, the round handle above it to turn (Shift: 15° steps). The dashed box is the camera at the playhead. turn°: the picture turning, in degrees (+ clockwise).' })); }
    } else body.append(el('p', { class: 'hint', text: s.kind === 'xfade' ? 'Cross-fade: the drawing, pushing in, dissolves into the module. Its move is fixed.' : 'Stack-up: two to four pictures sharing the frame, each with its own slow move.' }));
  }
  r.append(el('div', { class: 'actions' },
    el('button', { class: 'primary', text: '▶ Preview render', title: 'Render this shot with the ones before and after it, dissolves and voice, as it will cut together (P)', onclick: () => previewRender(s) }),
    el('button', { text: 'Remove', title: 'Remove from the show (Delete)', onclick: () => dropShot(s) }),
    edits.shots[s.id] && Object.keys(edits.shots[s.id]).length ? el('button', { text: 'Undo my edits', onclick: () => { delete edits.shots[s.id]; setDirty(); status('Re-plan to put the shot back as it was', true); renderInspector(); } }) : null));
}
// a shot's pictures: two or three share the frame (a two- or three-up); one is a single picture
function frameFor(p) {
  for (const e of events) {
    if (e.src === p && e.frame && e.kind === 'pic') return e.frame;
    const k = (e.srcs || []).indexOf(p); if (k >= 0 && e.frames && e.frames[k]) return e.frames[k];
  }
  return { view: p, thumb: p, pic: [0.03, 0.03, 0.94, 0.94], ink: [0.03, 0.03, 0.94, 0.94] };
}
function setPanels(s, list) {
  list = list.slice(0, 4);
  const add = edits.add.find(a => a.src === s.id || (a.srcs && 'triple:' + a.srcs.join(' | ') === s.id));
  if (add) { delete add.src; add.srcs = list; } else shotEdit(s.id).srcs = list;
  s.srcs = list; s.src = list[0];
  if (list.length > 1) { s.kind = 'triple'; s.frames = list.map(frameFor); s.keys = []; }
  else { s.kind = 'pic'; s.frame = frameFor(list[0]); s.keys = s.keys && s.keys.length ? s.keys : edl.moves.push.map(k => k.slice()); }
  setDirty(); status(list.length > 1 ? `A ${['', '', 'two', 'three', 'four'][list.length]}-up: Re-plan to fit its panels` : 'One picture again: Re-plan to fit it', true);
  shownId = null; renderAll(); draw(now());
}
function addMulti(n, count) {
  const b = edl.beats[n - 1], picked = [];
  const next = () => browse(p => {
    picked.push(p);
    if (picked.length < count) return setTimeout(next, 50);
    const id = 'triple:' + picked.join(' | ');
    edits.add.push({ beat: b.title, srcs: picked });
    const last = events.reduce((a, e, i) => e.beat === n && e.kind !== 'card' ? i : a, events.findIndex(e => e.beat === n));
    const ev = { id, beat: n, kind: 'triple', srcs: picked, src: picked[0], frames: picked.map(frameFor), keys: [], move: 'triple', dur: 5.5, cue: null,
                 caption: [...new Set(picked.map(q => q.split('/').slice(-2, -1)[0]))].join(' · ') };
    events.splice(last + 1, 0, ev);
    retime(); setDirty(); select(ev.id); status(`Added a ${count === 2 ? 'two' : 'three'}-up. Re-plan to fit it.`, true);
  });
  next();
}
// a quarter turn of the shot's picture (the picture under a title card, for a card)
function turnSelect(s) {
  const turn = el('select', { 'aria-label': 'Turn the picture' }, ...[[0, 'As filed'], [90, '90° left'], [180, 'Upside down (180°)'], [270, '90° right']]
    .map(([v, n]) => el('option', { value: v, text: n, selected: (s.turn || 0) === v })));
  turn.addEventListener('change', () => { const v = +turn.value; s.turn = v || undefined; if (v) shotEdit(s.id).turn = v; else delete shotEdit(s.id).turn;
    setDirty(); status('Re-plan to stand the picture the new way up', true); });
  return turn;
}
// on the Move tab: through the shot's keyframes in order, then on into the next shot's first (or the last shot's last)
function stepKey(d) {
  const s = sel(); if (!s) return step(d);
  const n = (s.keys || []).length;
  if (n && selKey + d >= 0 && selKey + d < n) { selKey += d; follow(s.id, selKey); renderInspector(); return; }
  for (let i = idx(s.id) + d; events[i]; i += d) {
    const e = events[i];
    if (e.keys && e.keys.length) { select(e.id); selKey = d > 0 ? 0 : e.keys.length - 1; follow(e.id, selKey); renderInspector(); return; }
  }
}
function step(d) { const i = idx(selId) + d; if (events[i]) { select(events[i].id); seek(events[i].start + 0.01); } }
function setKeys(s, keys) {
  keys.sort((a, b) => a[0] - b[0]);
  s.keys = keys; shotEdit(s.id).keys = keys.map(k => k.map(v => Math.round(v * 1000) / 1000)); setDirty();
  shownId = null; renderInspector(); draw(now());
}
// the moves to start from, each drawn as its path: where the camera starts (dashed), where it ends (solid), the way between
// each keyframe's colour, the same wherever it shows: its box on the picture, its diamond on the timing strip, its row
const KCOL = ['#4fc3f7', '#ffd54f', '#81c784', '#f06292', '#ba68c8', '#ff8a65'];
const kcol = j => KCOL[j % KCOL.length];
function movePalette(s) {
  const edited = !!(edits.shots[s.id] && edits.shots[s.id].keys);
  const box = el('div', { class: 'mpal' });
  const sketch = keys => {
    const fr = keys.map(k => { const z = Math.max(0.55, 1 + (k[3] || 0) * 0.55), w = 160 / z, h = 90 / z;
      return { x: Math.max(-20, Math.min(180 - w, k[1] * 160 - w / 2)), y: Math.max(-12, Math.min(102 - h, k[2] * 90 - h / 2)), w, h, cx: k[1] * 160, cy: k[2] * 90 }; });
    const a = fr[0], b = fr[fr.length - 1];
    return `<svg viewBox="-22 -14 204 118" aria-hidden="true"><rect x="0" y="0" width="160" height="90" class="pic"/>` +
      fr.slice(1, -1).map(f => `<rect x="${f.x}" y="${f.y}" width="${f.w}" height="${f.h}" class="mid"/>`).join('') +
      `<rect x="${a.x}" y="${a.y}" width="${a.w}" height="${a.h}" class="a"/><rect x="${b.x}" y="${b.y}" width="${b.w}" height="${b.h}" class="b"/>` +
      `<polyline points="${fr.map(f => f.cx + ',' + f.cy).join(' ')}" class="path"/><circle cx="${b.cx}" cy="${b.cy}" r="5" class="end"/></svg>`;
  };
  for (const [name, keys] of Object.entries(edl.moves)) {
    if (name === 'push_on' || (name === 'card' && s.kind !== 'card')) continue;
    const b = el('button', { class: 'mv' + (!edited && s.move === name ? ' on' : ''), title: `${name}: start the shot from this move (its keyframes, which you can then drag)`,
                             onclick: () => { s.move = name; setKeys(s, keys.map(k => k.slice())); } });
    b.innerHTML = sketch(keys);
    b.append(el('span', { text: name.replace(/_/g, ' ') }));
    box.append(b);
  }
  // folded away until you want another move (it stays open once opened, until you close it)
  const open = store.get('mpal', false);
  box.hidden = !open;
  const tog = el('button', { text: open ? 'Close moves' : 'Change move…', onclick: () => { const o = box.hidden; store.set('mpal', o); box.hidden = !o; tog.textContent = o ? 'Close moves' : 'Change move…'; } });
  return el('div', {}, el('div', { class: 'mphead' }, el('span', { class: 'hint', text: `Move: ${s.move.replace(/_/g, ' ')}${edited ? ', edited' : ''}` }), tog), box);
}
function keyStage(s) {
  const f = s.frame || { view: s.src, pic: [0.03, 0.03, 0.94, 0.94] }, box = boxOf(s);
  const wrap = el('div', { class: 'mini' });
  const z0 = viewAt(s.keys, 0, box), zm = z0.zmin, lo = z0.lo;
  const inner = el('div', { style: `position:absolute;inset:0;transform:scale(${zm});transform-origin:50% 50%` });
  wrap.append(inner);
  if (s.kind === 'card') inner.append(el('img', { src: url(f.view), alt: '', style: 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:brightness(.6)' }));
  else {
    inner.append(el('img', { src: url(f.view), alt: '', style: 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:blur(8px) brightness(.4)' }));
    const [x, y, w, h] = f.pic;
    inner.append(el('img', { src: url(f.view), alt: '', style: `position:absolute;left:${x * 100}%;top:${y * 100}%;width:${w * 100}%;height:${h * 100}%` }));
  }
  const NS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(NS, 'svg'); svg.setAttribute('viewBox', `${lo * 1600} ${lo * 900} ${1600 / zm} ${900 / zm}`); svg.setAttribute('preserveAspectRatio', 'none');
  const colours = KCOL;
  // each keyframe: its camera box with handles. Drag the box to move the camera, a corner to zoom (the box's size),
  // the round handle above it to turn (Shift: 15° steps). The box is what the camera sees: it leans the other way to the turn.
  const per = (() => { const zf = Math.min(ZMAX, Math.max(1 / box[2], 1 / box[3])); return zf > 1 ? zf - 1 : 0.35; })();
  const toCanvas = (R, m) => [lo + (m.clientX - R.left) / R.width / zm, lo + (m.clientY - R.top) / R.height / zm];
  const DIAG = Math.hypot(1600, 900);
  const paints = [];      // each box's painter: run again when the picture changes size, so the handles keep their screen size
  new ResizeObserver(() => paints.forEach(p => p())).observe(wrap);
  const mk = (tag, attrs) => { const e = document.createElementNS(NS, tag); for (const [a, b] of Object.entries(attrs)) e.setAttribute(a, b); return e; };
  s.keys.forEach((k, j) => {
    // only the selected keyframe is live: the others are grey outlines, and a click on one selects it
    const live = j === selKey;
    const g = mk('g', { class: 'kbox' + (live ? ' on' : ' off') });
    svg.append(g);
    const colour = colours[j % colours.length];
    const paint = () => {
      const v = viewAt(s.keys, k[0] + 1e-9, box);
      const cx = (v.x + v.w / 2) * 1600, cy = (v.y + v.w / 2) * 900, W = v.w * 1600, H = v.w * 900;
      g.innerHTML = '';
      g.setAttribute('transform', `rotate(${-(k[4] || 0)} ${cx} ${cy})`);
      const hs = 8 / zm * (1600 / (svg.clientWidth || 400));      // a handle's size, about 16 screen pixels whatever the picture's size
      const rc = mk('rect', { x: cx - W / 2, y: cy - H / 2, width: W, height: H, stroke: colour, fill: colour, class: 'body', 'stroke-width': j === selKey ? 4 : 2 });
      const tx = mk('text', { x: cx - W / 2 + 8, y: cy - H / 2 + 20 }); tx.textContent = `${j + 1} · ${(k[0] * spanOf(s)).toFixed(1)}s${k[4] ? ' · ' + (+k[4]).toFixed(1) + '°' : ''}`;
      if (!live) { rc.setAttribute('stroke-dasharray', '10 8'); rc.setAttribute('title', `Keyframe ${j + 1}: click to edit it`); g.append(rc, tx); return { cx, cy }; }
      const stem = mk('line', { x1: cx, y1: cy - H / 2, x2: cx, y2: cy - H / 2 - hs * 2.2, stroke: colour, class: 'stem' });
      const grab = mk('circle', { cx, cy: cy - H / 2 - hs * 2.2, r: hs, fill: 'transparent', class: 'hit', 'data-h': 'rot', style: 'cursor:grab' });
      const knob = mk('circle', { cx, cy: cy - H / 2 - hs * 2.2, r: hs * 0.6, fill: colour, class: 'rot', 'data-h': 'rot', 'pointer-events': 'none' });
      g.append(rc, tx, stem, grab, knob);
      // eight handles, as on a crop: the corners and the middle of each edge. Each is a ball with a wider ring that catches the
      // mouse; any of them sizes the box (so the zoom), which keeps the screen's shape
      [[-1, -1, 'size'], [0, -1, 'sy'], [1, -1, 'size'], [1, 0, 'sx'], [1, 1, 'size'], [0, 1, 'sy'], [-1, 1, 'size'], [-1, 0, 'sx']].forEach(([a, b, h]) => {
        const cur = h === 'sx' ? 'ew' : h === 'sy' ? 'ns' : a * b < 0 ? 'nesw' : 'nwse';
        const at = { cx: cx + a * W / 2, cy: cy + b * H / 2, 'data-h': h, style: `cursor:${cur}-resize` };
        g.append(mk('circle', Object.assign({ r: hs, fill: 'transparent', class: 'hit' }, at)),
                 mk('circle', Object.assign({ r: hs * (h === 'size' ? 0.5 : 0.42), fill: colour, class: 'corner', 'pointer-events': 'none' }, at)));
      });
      return { cx, cy };
    };
    paint(); paints.push(paint);
    g.addEventListener('pointerdown', ev => {
      ev.preventDefault(); ev.stopPropagation();
      if (!live) { selKey = j; follow(s.id, j); renderInspector(); return; }
      follow(s.id, j);
      const R = svg.getBoundingClientRect(), k0 = k.slice(), what = ev.target.dataset.h || 'move';
      const [px0, py0] = toCanvas(R, ev);
      const mv = m => {
        const [px, py] = toCanvas(R, m);
        const v = viewAt(s.keys, k[0] + 1e-9, box), cx = v.x + v.w / 2, cy = v.y + v.w / 2;
        if (what === 'move') {
          k[1] = +(k0[1] + (px - px0) / box[2]).toFixed(3); k[2] = +(k0[2] + (py - py0) / box[3]).toFixed(3);
        } else if (what === 'size' || what === 'sx' || what === 'sy') {   // a handle's distance from the middle sets the box's size, so its zoom
          const w = what === 'sx' ? 2 * Math.abs(px - cx) : what === 'sy' ? 2 * Math.abs(py - cy) : 2 * Math.hypot((px - cx) * 1600, (py - cy) * 900) / DIAG;
          const z = Math.max(ZMIN, Math.min(ZMAX, 1 / Math.max(1e-3, w)));
          k[3] = +((z - 1) / per).toFixed(3);
        } else {                             // the handle's angle around the middle: the turn (the box leans against it)
          let a = Math.atan2((px - cx) * 1600, -(py - cy) * 900) * 180 / Math.PI;
          if (m.shiftKey) a = Math.round(a / 15) * 15;
          k[4] = +(-a).toFixed(1);
        }
        paint(); draw(now()); showInput(null, j);
      };
      const up = () => { removeEventListener('pointermove', mv); removeEventListener('pointerup', up); setKeys(s, s.keys); };
      addEventListener('pointermove', mv); addEventListener('pointerup', up);
    });
    // the wheel on a handle: the knob turns (0.5° a notch, Shift 5°), a corner or the box zooms
    g.addEventListener('wheel', ev => {
      if (!live) return;
      ev.preventDefault(); follow(s.id, j);
      const d = -Math.sign(ev.deltaY);
      if (ev.target.dataset.h === 'rot') k[4] = +((k[4] || 0) - d * (ev.shiftKey ? 5 : 0.5)).toFixed(1);
      else k[3] = +Math.max(-2, Math.min(3, k[3] + d * (ev.shiftKey ? 0.2 : 0.05))).toFixed(3);
      clearTimeout(g._t); g._t = setTimeout(() => setKeys(s, s.keys), 400);
      paint(); draw(now()); showInput(ev, j, ev.target.dataset.h || 'move');
    }, { passive: false });
    // hovering a handle: it pulses, and a box to type its value appears beside it
    if (live) g.addEventListener('pointerover', ev => showInput(ev, j, ev.target.dataset.h || 'move'));
    g.addEventListener('pointerout', () => hideInput());
  });
  // in one place under the picture: the keyframe's values, to read and type. The box under the mouse, else the selected one.
  const pop = el('div', { class: 'hin' });
  let popFor = null, popT = null;
  const hideInput = () => { clearTimeout(popT); popT = setTimeout(() => { if (!pop.contains(document.activeElement)) showInput(null, Math.min(selKey, s.keys.length - 1)); }, 400); };
  function showInput(ev, j) {
    clearTimeout(popT);
    const k = s.keys[j]; if (!k) return;
    const vals = [k[1], k[2], k[3], k[4] || 0];
    if (popFor !== j) {
      popFor = j; pop.innerHTML = '';
      pop.append(el('b', { text: `Keyframe ${j + 1}`, style: `color:${colours[j % colours.length]}` }));
      [['u', 1, '0.01'], ['v', 2, '0.01'], ['zoom', 3, '0.05'], ['turn°', 4, '0.5']].forEach(([label, c, step]) => {
        const x = el('input', { type: 'number', step, value: vals[c - 1], 'aria-label': label });
        x.addEventListener('input', () => { if (x.value !== '' && !isNaN(+x.value)) { k[c] = +x.value; follow(s.id, j); draw(now()); } });
        x.addEventListener('change', () => setKeys(s, s.keys));
        x.addEventListener('keydown', e => { if (e.key === 'Enter') { x.blur(); setKeys(s, s.keys); } });
        pop.append(el('label', {}, label, x));
      });
    } else pop.querySelectorAll('input').forEach((x, q) => { if (document.activeElement !== x) x.value = vals[q]; });
  }
  showInput(null, Math.min(selKey, s.keys.length - 1));
  const nowR = document.createElementNS(NS, 'rect'); nowR.id = 'nowRect';
  nowR.setAttribute('stroke', '#fff'); nowR.setAttribute('stroke-dasharray', '8 6'); nowR.setAttribute('pointer-events', 'none');
  svg.append(nowR); wrap.append(svg);
  setTimeout(() => drawNowRect(now()));
  return el('div', {}, wrap, pop);
}
// when the move starts and stops in the shot, and how it speeds up: a strip of the shot with its keyframes on it
function moveTiming(s) {
  const L = spanOf(s);      // the shot and its dissolve into the next: what the keyframe times are fractions of
  const k0 = s.keys[0], kn = s.keys[s.keys.length - 1];
  const box = el('div', { class: 'timing' });
  const strip = el('div', { class: 'strip', title: 'The shot, start to end. Drag a keyframe to move it in time.' });
  strip.append(el('div', { class: 'band', style: `left:${k0[0] * 100}%;width:${(kn[0] - k0[0]) * 100}%` }));
  // the curve of the move between its first and last keyframe
  const NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '0 0 100 30'); svg.setAttribute('preserveAspectRatio', 'none');
  const pts = []; for (let i = 0; i <= 60; i++) { const p = i / 60; let prog = 0;
    for (let j = 0; j < s.keys.length - 1; j++) { const a = s.keys[j][0], b = s.keys[j + 1][0];
      if (p >= b) prog = j + 1; else if (p > a) { prog = j + ease((p - a) / Math.max(1e-6, b - a), s.ease); break; } }
    pts.push(`${p * 100},${28 - 26 * prog / Math.max(1, s.keys.length - 1)}`); }
  const pl = document.createElementNS(NS, 'polyline'); pl.setAttribute('points', pts.join(' ')); svg.append(pl); strip.append(svg);
  s.keys.forEach((k, j) => {
    const d = el('div', { class: 'kf' + (j === selKey ? ' on' : ' off'), style: `left:${k[0] * 100}%;--kc:${kcol(j)}`,
                          title: `Keyframe ${j + 1} at ${(k[0] * L).toFixed(2)} s${j === selKey ? '' : ': click to edit it'}` }, String(j + 1));
    d.addEventListener('pointerdown', ev => {
      ev.preventDefault();
      if (j !== selKey) { selKey = j; follow(s.id, j); renderInspector(); return; }
      follow(s.id, j);
      const R = strip.getBoundingClientRect();
      const lo = j ? s.keys[j - 1][0] + 0.01 : 0, hi = j < s.keys.length - 1 ? s.keys[j + 1][0] - 0.01 : 1;
      const mv = m => { k[0] = +Math.min(hi, Math.max(lo, (m.clientX - R.left) / R.width)).toFixed(3); d.style.left = k[0] * 100 + '%'; follow(s.id, j); draw(now()); };
      const up = () => { removeEventListener('pointermove', mv); removeEventListener('pointerup', up); setKeys(s, s.keys); };
      addEventListener('pointermove', mv); addEventListener('pointerup', up);
    });
    strip.append(d);
  });
  strip.append(el('div', { id: 'timingNow', class: 'now' }));
  box.append(strip);
  // start and stop: the whole move squeezed or stretched between them, its keyframes keeping their spacing
  const span = (a, b) => {
    a = Math.min(Math.max(0, a), 1); b = Math.min(Math.max(a + 0.02, b), 1);
    const a0 = k0[0], b0 = kn[0], w = Math.max(1e-6, b0 - a0);
    s.keys.forEach((k, j) => { k[0] = s.keys.length === 1 ? a : +(a + (k[0] - a0) / w * (b - a)).toFixed(3); });
    setKeys(s, s.keys);
  };
  const num = (v, on, attrs = {}) => { const x = el('input', Object.assign({ type: 'number', value: v, style: 'width:72px' }, attrs)); x.addEventListener('change', () => on(+x.value)); return x; };
  const row = (lab, ...kids) => el('div', { class: 'row' }, el('label', { text: lab }), el('div', {}, ...kids));
  box.append(row('Starts', num(+(k0[0] * L).toFixed(2), v => span(v / L, kn[0]), { step: '0.1', min: '0', 'aria-label': 'Move starts, seconds into the shot' }), ' s  · stops ',
                 num(+(kn[0] * L).toFixed(2), v => span(k0[0], v / L), { step: '0.1', min: '0', 'aria-label': 'Move stops, seconds into the shot' }), ' s'));
  const cur = el('select', { 'aria-label': 'How the move speeds up' }, ...Object.entries(EASE_NAMES).map(([k, n]) => el('option', { value: k, text: n, selected: (s.ease || 'smooth') === k })));
  cur.addEventListener('change', () => { s.ease = cur.value === 'smooth' ? undefined : cur.value; shotEdit(s.id).ease = s.ease; if (!s.ease) delete shotEdit(s.id).ease; setDirty(); shownId = null; renderInspector(); draw(now()); });
  box.append(row('Rate', cur));
  if (s.keys.length > 1) {
    const secs = (kn[0] - k0[0]) * L, dz = kn[3] - k0[3];
    box.append(row('Zoom', num(k0[3], v => { k0[3] = v; setKeys(s, s.keys); }, { step: '0.05', 'aria-label': 'Zoom at the start' }), ' → ',
                   num(kn[3], v => { kn[3] = v; setKeys(s, s.keys); }, { step: '0.05', 'aria-label': 'Zoom at the end' })));
    box.append(row('Rotate', num(k0[4] || 0, v => { k0[4] = v; setKeys(s, s.keys); }, { step: '0.5', 'aria-label': 'Turn at the start, degrees' }), ' → ',
                   num(kn[4] || 0, v => { kn[4] = v; setKeys(s, s.keys); }, { step: '0.5', 'aria-label': 'Turn at the end, degrees' }), ' °'));
    box.append(el('p', { class: 'hint', text: `Holds ${(k0[0] * L).toFixed(1)} s, moves for ${secs.toFixed(1)} s` +
      (Math.abs(dz) > 1e-3 ? ` (zoom ${dz > 0 ? 'in' : 'out'} ${Math.abs(dz / Math.max(0.1, secs)).toFixed(2)} a second)` : '') +
      `, holds ${((1 - kn[0]) * L).toFixed(1)} s.` }));
  }
  return box;
}
function drawNowRect(t) {
  const s = sel(), r = document.getElementById('nowRect'); if (!s || !r || !s.keys.length) return;
  const p = Math.min(1, Math.max(0, (t - s.start) / spanOf(s))), v = viewAt(s.keys, p, boxOf(s), s.ease);
  const ph = document.getElementById('timingNow'); if (ph) ph.style.left = p * 100 + '%';
  for (const [a, b] of Object.entries({ x: v.x * 1600, y: v.y * 900, width: v.w * 1600, height: v.w * 900 })) r.setAttribute(a, b);
  r.setAttribute('transform', v.r ? `rotate(${-v.r} ${(v.x + v.w / 2) * 1600} ${(v.y + v.w / 2) * 900})` : '');
}
function keyTable(s) {
  const t = el('table', { class: 'keys' }, el('tr', {}, ...['#', 'at (s)', 'u', 'v', 'zoom', 'turn°', ''].map(h => el('th', { text: h }))));
  s.keys.forEach((k, j) => {
    const tr = el('tr', { class: j === selKey ? 'on' : 'off', title: j === selKey ? '' : `Keyframe ${j + 1}: click to edit it` },
      el('td', {}, el('span', { class: 'kn', text: j + 1, style: `--kc:${kcol(j)}` })));
    if (j !== selKey) tr.addEventListener('click', () => { selKey = j; follow(s.id, j); renderInspector(); });
    [0, 1, 2, 3, 4].forEach(c => {
      const x = el('input', { type: 'number', step: c === 0 ? '0.1' : c === 3 ? '0.05' : c === 4 ? '0.5' : '0.01',
                              value: c === 0 ? +(k[0] * spanOf(s)).toFixed(2) : k[c] || 0,
                              'aria-label': ['at, seconds into the shot', 'u', 'v', 'zoom', 'turn, degrees (+ is clockwise)'][c] });
      if (j !== selKey) { x.readOnly = true; x.tabIndex = -1; }
      x.addEventListener('change', () => { k[c] = c === 0 ? Math.min(1, Math.max(0, +x.value / spanOf(s))) : +x.value; follow(s.id, j); setKeys(s, s.keys); });
      tr.append(el('td', {}, x));
    });
    tr.append(el('td', {}, el('button', { class: 'x', text: '×', title: 'Delete keyframe', onclick: () => { if (s.keys.length > 1) { s.keys.splice(j, 1); selKey = 0; setKeys(s, s.keys); } } })));
    t.append(tr);
  });
  const add = el('button', { text: '+ Keyframe at the playhead', onclick: () => {
    const p = +Math.min(1, Math.max(0, (now() - s.start) / spanOf(s))).toFixed(3);
    if (s.keys.some(k => Math.abs(k[0] - p) < 0.01)) return;
    s.keys.push([p, ...[1, 2, 3, 4].map(i => +keyed(s.keys, i, p, s.ease).toFixed(3))]);
    selKey = s.keys.findIndex(k => k[0] === p); setKeys(s, s.keys);
  } });
  return el('div', {}, t, el('div', { style: 'margin-top:6px' }, add));
}
function renderBeatList(r, n) {
  const b = edl.beats[n - 1];
  r.append(el('h2', {}, el('span', { text: `${n}. ${b.title}` }),
    el('button', { text: '◀', title: 'Previous chapter', onclick: () => { if (n > 1) { scriptBeat = n - 1; renderScript(n - 1); renderInspector(); } } }),
    el('button', { text: '▶', title: 'Next chapter', onclick: () => { if (n < edl.beats.length) { scriptBeat = n + 1; renderScript(n + 1); renderInspector(); } } })));
  r.append(el('p', { class: 'hint', text: edits.order[b.title] ? 'In your order (drag to change it).' : 'In the order the voice names them. Drag to set your own order.' }));
  const list = el('div', { class: 'list' });
  events.filter(e => e.beat === n).forEach(e => {
    const i = idx(e.id);
    const it = el('div', { class: `item ${e.kind}${e.id === selId ? ' sel' : ''}`, draggable: e.kind !== 'card', 'data-id': e.id },
      el('span', { class: 'h', text: e.kind === 'card' ? '' : '⋮⋮' }),
      thumbOf(e) ? el('img', { src: url(thumbOf(e)), alt: '', loading: 'lazy' }) : el('span', { class: 'ph' }),
      el('span', { class: 't' }, document.createTextNode(`${i + 1}. ${label(e)}`),
        el('small', { text: `${e.named && e.named.length ? '★ ' : ''}${e.kind === 'pic' ? e.move : e.kind} · ${e.dur.toFixed(1)} s${e.cue != null ? ' · on “' + (b.words[e.cue] || {}).w + '”' : ''}` })),
      e.kind === 'card' ? el('span') : el('button', { class: 'x', text: '×', title: 'Remove from the show', onclick: ev => { ev.stopPropagation(); dropShot(e); } }));
    it.addEventListener('click', () => { selId = e.id; seek(e.start + 0.01); renderTimeline(); renderScript(n); renderInspector(); });
    if (e.kind !== 'card') { dragSource(it, e); dropTarget(it, e); }
    list.append(it);
  });
  r.append(list);
  r.append(el('div', { style: 'margin-top:10px;display:flex;gap:6px;flex-wrap:wrap' },
    el('button', { text: '+ Add a picture…', onclick: () => browse(p => addPicture(n, p), lastFolder()) }),
    el('button', { text: '+ Two-up…', title: 'Two pictures sharing the frame: pick them one after the other', onclick: () => addMulti(n, 2) }),
    el('button', { text: '+ Three-up…', title: 'Three pictures sharing the frame: pick them one after the other', onclick: () => addMulti(n, 3) }),
    edits.order[b.title] ? el('button', { text: 'Back to the voice’s order', onclick: () => { delete edits.order[b.title]; setDirty(); status('Re-plan to order by the voice again', true); renderInspector(); } }) : null));
  const dropped = Object.entries(edits.shots).filter(([id, e]) => e.drop);
  const added = edits.add.filter(a => a.beat === b.title);
  if (dropped.length) {
    r.append(el('h2', { style: 'margin-top:14px' }, el('span', { text: 'Removed (all chapters)' })));
    dropped.forEach(([id]) => r.append(el('div', { class: 'item', style: 'grid-template-columns:1fr auto' }, el('span', { class: 't', text: id.split('/').pop() }),
      el('button', { text: 'Restore', onclick: () => { delete edits.shots[id].drop; setDirty(); status('Re-plan to bring it back', true); renderInspector(); } }))));
  }
  if (added.length) r.append(el('p', { class: 'hint', text: `${added.length} picture(s) you added to this chapter.` }));
}
function dropShot(s) {
  const i = idx(s.id); if (i < 0) return;
  const a = edits.add.findIndex(x => x.src === s.id || (x.srcs && 'triple:' + x.srcs.join(' | ') === s.id));
  if (a >= 0) edits.add.splice(a, 1); else shotEdit(s.id).drop = true;
  events.splice(i, 1);
  if (selId === s.id) selId = events[i] ? events[i].id : null;
  retime(); setDirty(); status('Removed. Re-plan to retime the chapter.', true); renderAll();
}
// Pictures from the archive for a shot: those whose names and text best match what the voice says over it (and its chapter).
// Click one to put it in the shot; + adds it to the chapter as a shot of its own. Typed words narrow them.
const suggCache = new Map();
function suggestBox(s, pick, current) {
  const b = beatOf(s), box = el('div', { class: 'sugg' }), grid = el('div', { class: 'grid' });
  const lt0 = s.start - b.start - 2, lt1 = s.start - b.start + spanOf(s) + 2;
  const near = b.words.filter(w => w.t >= lt0 && w.t <= lt1).map(w => w.w).join(' ') + ' ' + (s.caption || s.title || '');
  const q = el('input', { placeholder: 'narrow: e.g. console, 1972, CBC', 'aria-label': 'Words to look for', value: store.get('sq:' + s.id, '') });
  box.append(el('div', { class: 'sbar' }, el('b', { text: 'Suggested for these words' }), q), grid);
  const fill = async () => {
    if (!server) { grid.replaceWith(el('p', { class: 'hint', text: 'Start the editor with python3 youtube-editor/editor.py to see pictures that match the script.' })); return; }
    const key = s.id + '|' + current + '|' + q.value;
    grid.innerHTML = '<span class="hint">Looking through the archive…</span>';
    let pics = suggCache.get(key);
    if (!pics) {
      try {
        const r = await fetch('/api/suggest', { method: 'POST', body: JSON.stringify({ near, beat: b.text, query: q.value,
          exclude: [current].filter(Boolean), used: [...new Set(events.flatMap(e => [e.src, e.under, ...(e.srcs || [])]).filter(Boolean))] }) });
        pics = (await r.json()).pictures || [];
        suggCache.set(key, pics);
      } catch (e) { grid.innerHTML = '<span class="hint">Could not reach the editor server.</span>'; return; }
    }
    grid.innerHTML = '';
    if (!pics.length) grid.append(el('span', { class: 'hint', text: 'Nothing in the archive matches these words. Type others above.' }));
    for (const p of pics) {
      const why = el('div', { class: 'why' }, ...(p.why.length ? p.why.flatMap((w, k) => [k ? ' · ' : '', el('b', { text: w })]) : ['']), p.y ? ` · ${p.y}` : '');
      grid.append(el('div', { class: 'tile', title: `${p.p}\nClick: use it in this shot`, onclick: () => pick(p.p) },
        el('img', { src: url(p.t || p.p), alt: p.n, loading: 'lazy' }), why,
        p.used ? el('span', { class: 'used', text: 'in episode' }) : null,
        s.kind === 'pic' ? el('button', { class: 'addb', text: '+', title: 'Add it to this chapter as a shot of its own',
          onclick: ev => { ev.stopPropagation(); addPicture(s.beat, p.p); } }) : null));
    }
  };
  let t; q.addEventListener('input', () => { store.set('sq:' + s.id, q.value); clearTimeout(t); t = setTimeout(fill, 350); });
  fill();
  return box;
}
function addPicture(n, path) {
  const b = edl.beats[n - 1];
  if (events.some(e => e.id === path)) { status('That picture is already in the show', true); return; }
  edits.add.push({ beat: b.title, src: path });
  const last = events.reduce((a, e, i) => e.beat === n && e.kind !== 'card' ? i : a, events.findIndex(e => e.beat === n));
  const ev = { id: path, beat: n, kind: 'pic', src: path, caption: path.split('/').pop().replace(/\.[^.]+$/, ''), move: 'push', keys: edl.moves.push.map(k => k.slice()), dur: 3.5, cue: null };
  events.splice(last + 1, 0, ev);
  retime(); setDirty(); select(ev.id); status('Added. Re-plan to fit it and find its cue.', true);
}
