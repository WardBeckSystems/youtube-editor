// Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
// MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
/* script-editor-timeline.js — the timeline and the script (moved as they were from script-editor.html's inline script).
   A classic script of script-editor.html's own (after editor_data.js); it shares script-editor.js's globals. */
'use strict';
// ------------------------------------------------------------------ the timeline
function renderTimeline() {
  const T = totalDur(), W = Math.max(X(T) + 200, $('#tlscroll').clientWidth);
  $('#tlin').style.width = W + 'px';
  for (const id of ['#ruler', '#beats', '#tt', '#v2', '#v1', '#bv', '#wl', '#a1']) $(id).style.width = W + 'px';
  $('#tlinfo').textContent = edl ? `${events.length} shots · ${mmss(T)} · ${edl.beats.length} chapters` : '';
  const ruler = $('#ruler'); ruler.innerHTML = '';
  const L = loopRange();
  if (L) ruler.append(el('div', { class: 'loop', style: `left:${X(L[0])}px;width:${X(L[1]) - X(L[0])}px`, title: 'Looping (Ctrl+L to stop)' }));
  if (inPt !== null && outPt !== null) ruler.append(el('div', { class: 'inout', style: `left:${X(inPt)}px;width:${X(outPt) - X(inPt)}px` }));
  if (inPt !== null) ruler.append(el('div', { class: 'mk', style: `left:${X(inPt)}px`, text: 'In' }));
  if (outPt !== null) ruler.append(el('div', { class: 'mk', style: `left:${X(outPt)}px`, text: 'Out' }));
  const step = [1, 2, 5, 10, 15, 30, 60, 120].find(s => s * pps >= 60) || 300;
  for (let s = 0; s <= T; s += step) ruler.append(el('div', { class: 'tick', style: `left:${X(s)}px`, text: mmss(s) }));
  const beats = $('#beats'), v1 = $('#v1'), v2 = $('#v2'), bv = $('#bv'), tt = $('#tt'), wl = $('#wl'), a1 = $('#a1'), cues = $('#cues');
  [beats, tt, v2, v1, bv, wl, a1].forEach(l => { while (l.children.length > 1) l.lastChild.remove(); });
  cues.innerHTML = '';
  if (!edl) return;
  // the chapter marks: a clear space with the chapter's number, across the tracks
  for (const [c, n] of chapters) {
    const b = edl.beats[n - 1];
    cues.append(el('div', { class: 'chmark', style: `left:${X(c) - GAP}px;width:${GAP}px`, title: `Chapter ${n}: ${b.title}`,
                            onclick: () => { seek(c); renderScript(n); if (tab === 'beat') renderInspector(); } }, el('span', { text: n })));
  }
  // chapter spans follow the shots now in them (a reorder or a held shot moves them before the next plan)
  const span = {};
  for (const e of events) { const s = span[e.beat] = span[e.beat] || [e.start, e.start + e.dur]; s[0] = Math.min(s[0], e.start); s[1] = Math.max(s[1], e.start + e.dur); }
  for (const b of edl.beats) {
    const [s0, s1] = span[b.n] || [b.start, b.start + b.dur];
    beats.append(el('div', { class: 'blk beat', style: `left:${X(s0)}px;width:${(s1 - s0) * pps}px`, title: b.title, text: `${b.n}. ${b.title}`,
                             onclick: () => { seek(s0); renderScript(b.n); } }));
    if (wave) a1.append(waveCanvas(b.start, b.dur));
    else a1.append(el('div', { class: 'blk voice', style: `left:${X(b.start + (b.lead ?? 0.6))}px;width:${b.voice * pps}px`, title: `voice, chapter ${b.n}` }));
    const cueAt = {};
    events.filter(e => e.beat === b.n && e.cue != null).forEach(e => { cueAt[e.cue] = (cueAt[e.cue] || []).concat(idx(e.id) + 1); });
    // the words that fit, on two rows; the cue words always, on their own row
    const ends = [-1e9, -1e9];
    b.words.forEach((w, i) => {
      const x = X(b.start + w.t), width = w.w.length * 6 + 6;
      let top = 2;
      if (!cueAt[i]) { const r = ends[0] <= x ? 0 : ends[1] <= x ? 1 : -1; if (r < 0) return; ends[r] = x + width; top = 22 + r * 18; }
      wl.append(el('div', { class: 'wd' + (cueAt[i] ? ' cue' : ''), style: `left:${x}px;top:${top}px`,
                            text: w.w, title: `${w.w} · ${tc(b.start + w.t)}`, onclick: () => seek(b.start + w.t) }));
    });
  }
  const D = dissolveOf();
  // the b-roll: each stack-up held behind several A-roll shots
  ((edl && edl.broll) || []).forEach((b, k) => {
    const pics = b.frames && b.frames.length ? b.frames.map(f => f.thumb || f.view) : b.srcs;
    bv.append(el('div', { class: 'blk broll' + (b.id === brollSel ? ' sel' : ''), 'data-id': b.id, style: `left:${X(b.start)}px;width:${Math.max(2, X(b.start + b.dur + (k < edl.broll.length - 1 ? D : 0)) - X(b.start) - 1)}px;${panelsBg(pics, triLayout(b))}`,
                          title: `B-roll ${k + 1}: ${b.caption || ''}\n${(b.srcs || []).map(p => p.split('/').pop()).join('\n')}\n${tc(b.start)} · ${b.dur.toFixed(1)} s`,
                          onclick: () => { brollSel = b.id; seek(b.start + 0.01); renderTimeline(); } }, el('span', { text: b.caption || 'b-roll' })));
  });
  events.forEach((e, i) => {
    // shots alternate between V1 and V2, each running on through its dissolve into the next: the overlaps are the cross-fades
    const end = e.start + spanOf(e), lane = i % 2 ? v2 : v1;
    const pics = e.frames && e.frames.length ? e.frames.map(f => f.thumb || f.view) : [thumbOf(e)].filter(Boolean);
    const bg = panelsBg(pics, e.kind === 'xfade' ? 'side' : triLayout(e));
    const blk = el('div', { class: `blk shot ${e.kind}${e.id === selId ? ' sel' : ''}${e.pinned ? ' pinned' : ''}${e.hold ? ' held' : ''}`,
                            style: `left:${X(e.start)}px;width:${Math.max(2, X(end) - X(e.start) - 1)}px;${bg}`,
                            title: `${i + 1}. ${label(e)}\n${e.move} · ${e.dur.toFixed(2)} s${e.cue != null ? ' · cut on “' + (beatOf(e).words[e.cue] || {}).w + '”' : ''}`,
                            draggable: e.kind !== 'card', 'data-id': e.id });
    if (i) blk.append(el('div', { class: 'dz', style: `width:${D * pps}px`, title: 'dissolving in from the shot before' }));
    if (i < events.length - 1) blk.append(el('div', { class: 'dzout', style: `width:${D * pps}px`, title: 'dissolving out into the next shot' }));
    if (i) {        // the dissolve, animated: the shot before fading into this one; click for the A/B viewer
      const pa = events[i - 1], ta = pa.frames && pa.frames.length ? pa.frames[pa.frames.length - 1].thumb : thumbOf(pa);
      cues.append(el('div', { class: 'xf' + (abOn && $('#ab').dataset.key === pa.id + '>' + e.id ? ' on' : ''),
                              style: `left:${X(e.start)}px;width:${D * pps}px;--xd:${Math.max(1, D)}s`,
                              title: `Dissolve ${i} → ${i + 1} (${D} s): click to see A and B`,
                              onclick: () => { play(false); abOn = true; store.set('ab', true); $('#abBtn').classList.toggle('on', true); seek(e.start + D / 2); renderTimeline(); } },
        ta ? el('img', { src: url(ta), alt: '', loading: 'lazy' }) : null,
        thumbOf(e) ? el('img', { class: 'b', src: url(thumbOf(e)), alt: '', loading: 'lazy' }) : null));
    }
    // the titles layer: a card's title, a picture's caption
    tt.append(el('div', { class: 'blk title' + (e.kind === 'card' ? ' card' : ''), style: `left:${X(e.start)}px;width:${Math.max(2, e.dur * pps - 1)}px`,
                          text: e.kind === 'card' ? e.title : e.caption || '', title: e.kind === 'card' ? `Title: ${e.title}` : `Caption: ${e.caption || ''}`,
                          onclick: () => { select(e.id); tab = 'picture'; store.set('tab', 'picture'); renderInspector(); seek(e.start + 0.01); } }));
    blk.append(el('span', { class: 'num', text: i + 1 }));
    if (e.named && e.named.length) blk.append(el('span', { class: 'star', text: '★',
      title: 'The script names this picture: ' + [...new Set(e.named.map(k => (beatOf(e).words[k] || {}).w))].join(', ') }));
    if (e.dur * pps > 40) blk.append(el('span', { class: 'k', text: e.kind === 'pic' ? e.move : e.kind }));
    const grip = el('div', { class: 'grip', title: 'Drag to hold this shot longer or shorter' });
    grip.style.right = (i < events.length - 1 ? D * pps : 0) + 'px';      // at the cut, before the dissolve
    blk.append(grip);
    blk.addEventListener('click', ev => { if (ev.target !== grip) { select(e.id); seek(e.start + 0.01); } });
    grip.addEventListener('pointerdown', ev => holdDrag(ev, e));
    if (e.kind !== 'card') dragSource(blk, e);
    dropTarget(blk, e);
    lane.append(blk);
    if (e.cue != null && e.kind !== 'card') cues.append(el('div', { class: 'cueline', style: `left:${X(e.start)}px` }));
  });
  draw(now());
  paintRenderState();
}
// a block's thumbnail: its pictures laid out as the shot lays them out
function panelsBg(pics, lay) {
  const n = pics.length;
  if (n < 2) return `background-image:url("${pics[0] ? url(pics[0]) : ''}")`;
  const at = k => lay === 'grid' ? ['50% 50%', `${k % 2 * 100}% ${k >> 1 ? 100 : 0}%`]
    : lay === 'half' ? (k ? ['50% 50%', `100% ${k === 1 ? 0 : 100}%`] : ['50% 100%', '0 0'])
    : lay === 'stack' ? [`100% ${100 / n}%`, `0 ${k * 100 / (n - 1)}%`] : [`${100 / n}% 100%`, `${k * 100 / (n - 1)}% 0`];
  const ps = pics.map((_, k) => at(k));
  return `background-image:${pics.map(p => `url("${url(p)}")`).join(',')};background-size:${ps.map(a => a[0]).join(',')};` +
    `background-position:${ps.map(a => a[1]).join(',')};background-repeat:no-repeat`;
}
function holdDrag(ev, e) {
  ev.stopPropagation(); ev.preventDefault();
  const x0 = ev.clientX, d0 = e.dur;
  const move = m => { e.dur = Math.max(1, Math.round((d0 + (m.clientX - x0) / pps) * FPS) / FPS); retime(); renderTimeline(); };
  const up = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', up);
    shotEdit(e.id).hold = e.dur; e.hold = e.dur; setDirty(); renderInspector(); };
  addEventListener('pointermove', move); addEventListener('pointerup', up);
}
let dragId = null;
function dragSource(node, e) {
  node.addEventListener('dragstart', ev => { dragId = e.id; ev.dataTransfer.effectAllowed = 'move'; ev.dataTransfer.setData('text/plain', e.id); });
  node.addEventListener('dragend', () => { dragId = null; document.querySelectorAll('.dropbefore,.dropafter,.over').forEach(n => n.classList.remove('dropbefore', 'dropafter', 'over')); });
}
// drop on a shot's left or right edge: in before or after it; on its middle: the two swap places (and chapters).
// Drop on a title card: the first picture of that chapter.
function dropTarget(node, e) {
  const zone = ev => {
    if (e.kind === 'card') return 'into';
    const r = node.getBoundingClientRect(), list = node.classList.contains('item');
    const f = list ? (ev.clientY - r.top) / r.height : (ev.clientX - r.left) / r.width;
    return f < 0.3 ? 'before' : f > 0.7 ? 'after' : 'swap';
  };
  const clear = () => node.classList.remove('dropbefore', 'dropafter', 'dropswap', 'over');
  node.addEventListener('dragover', ev => {
    const d = events.find(x => x.id === dragId);
    if (!d || d.id === e.id) return;
    ev.preventDefault();
    const z = zone(ev); clear();
    node.classList.add('over', z === 'swap' ? 'dropswap' : z === 'after' ? 'dropafter' : 'dropbefore');
  });
  node.addEventListener('dragleave', clear);
  node.addEventListener('drop', ev => { ev.preventDefault(); const z = zone(ev); clear(); moveShot(dragId, e.id, z); });
}
// your order: the shots move, their chapters keep that order from now on (edits.order); a shot moved to another chapter
// is filed there (edits.shots[id].beat) and loses its cue word, which belonged to the other chapter's script
function moveShot(id, targetId, how) {
  const m = events.find(e => e.id === id), t = events.find(e => e.id === targetId);
  if (!m || !t || m === t) return;
  const was = new Set([m.beat, t.beat]);
  if (how === 'swap') {
    const a = idx(m.id), b = idx(t.id);
    [events[a], events[b]] = [t, m];
    if (m.beat !== t.beat) { const bm = m.beat; refile(m, t.beat); refile(t, bm); }
  } else {
    events.splice(idx(m.id), 1);
    let to = idx(t.id);
    if (how === 'into') { while (events[to + 1] && events[to + 1].beat === t.beat && events[to + 1].kind === 'card') to++; to++; }
    else if (how === 'after') to++;
    events.splice(to, 0, m);
    if (m.beat !== t.beat) refile(m, t.beat);
  }
  was.forEach(n => pinBeat(n, true));
  retime(); setDirty(); renderAll();
}
function refile(e, n) {
  e.beat = n; e.cue = null;
  const se = shotEdit(e.id); se.beat = edl.beats[n - 1].title; se.cue = -1;
}
function pinBeat(n, quiet) {
  const b = edl.beats[n - 1];
  edits.order[b.title] = events.filter(e => e.beat === n && e.kind !== 'card').map(e => e.id);
  events.forEach(e => { if (e.beat === n) e.pinned = true; });
  if (!quiet) { retime(); setDirty(); renderAll(); }
}

// ------------------------------------------------------------------ the script
let scriptBeat = null, scriptEditing = false;
function renderScript(n) {
  const box = $('#script'); box.innerHTML = '';
  if (!edl) return;
  const b = edl.beats[(n || 1) - 1]; scriptBeat = b.n;
  const text = (edits.beats[b.title] && edits.beats[b.title].text) || b.text;
  const s = sel();
  box.append(el('h3', {}, el('span', { text: `${b.n}. ${b.title}` }),
    el('button', { text: scriptEditing ? 'Done' : 'Edit text', onclick: () => { scriptEditing = !scriptEditing; renderScript(b.n); } })));
  if (scriptEditing) {
    const ta = el('textarea', { 'aria-label': 'Voice-over' }); ta.value = text;
    ta.addEventListener('input', () => { edits.beats[b.title] = { text: ta.value }; setDirty(); });
    box.append(ta, el('p', { class: 'hint', text: 'Notes in [square brackets] are not read aloud. A changed script is voiced again and its cues found again on Re-plan.' }));
    return;
  }
  const cueAt = {};
  events.filter(e => e.beat === b.n && e.cue != null).forEach(e => { cueAt[e.cue] = (cueAt[e.cue] || []).concat(idx(e.id) + 1); });
  // the spoken words are the ones the plan timed; notes in brackets show greyed between them
  const words = el('div', { id: 'words' });
  let k = 0;
  for (const part of text.split(/(\[[^\]]*\])/)) {
    if (part.startsWith('[')) { words.append(el('span', { class: 'note', text: part }), ' '); continue; }
    for (const tok of part.split(/(\s+)/)) {
      if (!tok.trim()) { if (tok) words.append(' '); continue; }
      if (!/[A-Za-z0-9]/.test(tok)) { words.append(tok); continue; }
      const i = k++;
      const w = el('span', { class: 'w' + (cueAt[i] ? ' cue' : ''), 'data-i': i, text: tok,
        title: s && s.beat === b.n ? `Cut shot ${idx(s.id) + 1} on this word` : 'Play from here',
        onclick: () => {
          const s = sel();
          if (s && s.beat === b.n && s.kind !== 'card') { setCue(s, i); }
          else if (b.words[i]) seek(b.start + b.words[i].t);
        } });
      if (cueAt[i]) w.append(el('sup', { text: cueAt[i].join(',') }));
      words.append(w);
    }
  }
  box.append(words);
  box.append(el('p', { class: 'hint', text: s && s.beat === b.n && s.kind !== 'card'
    ? `Click a word to cut shot ${idx(s.id) + 1} on it. Underlined words are where shots cut (the shot numbers are beside them).`
    : 'Underlined words are where shots cut in. Select a shot, then click a word to cut it there.' }));
}
function setCue(s, i) {
  shotEdit(s.id).cue = i; s.cue = i; setDirty();
  status(`Shot ${idx(s.id) + 1} will cut on “${(beatOf(s).words[i] || {}).w}”. Re-plan to retime.`, true);
  renderScript(s.beat); renderTimeline(); renderInspector();
}
