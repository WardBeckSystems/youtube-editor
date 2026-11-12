// Part of the APK.audio project — http://APK.audio — made by Anthony Kuzub
// MIT Licence. Free, for everyone, for ever. Full text in LICENSE at the root.
/* script-editor-wiring.js — the wiring (buttons, keys, sashes); it starts the editor (moved as it was from script-editor.html's inline script).
   A classic script of script-editor.html's own (after editor_data.js); it shares script-editor.js's globals. */
'use strict';
// ------------------------------------------------------------------ wiring
function renderAll() { renderTimeline(); renderScript(sel() ? sel().beat : scriptBeat || 1); renderInspector(); }
$('#epTitle').onchange = async () => {
  const t = $('#epTitle').value.trim(); if (!t) return;
  if (!server) { alert('Start the editor with:  python3 youtube-editor/editor.py  to retitle an episode.'); return; }
  const r = await fetch('/api/title?ep=' + encodeURIComponent(ep.num), { method: 'POST', body: t });
  status(r.ok ? 'Title saved. Re-plan or Render to rename the episode, its folder and its video.' : 'Could not save the title', true);
};
$('#epSel').onchange = () => { if (dirty && !confirm('Leave this episode without saving your edits?')) { $('#epSel').value = ep.dir; return; } play(false); loadEpisode($('#epSel').value);
  restorePos(store.get('pos:' + ep.dir, null)); syncUrl(); };
$('#play').onclick = () => {
  if (playing) return play(false);
  const L = loopRange(), t = now();
  if (L && (t < L[0] || t >= L[1] - 0.05)) seek(L[0]);
  play(true, 1, true);
};
$('#abBtn').classList.toggle('on', abOn);
$('#abBtn').onclick = () => { abOn = !abOn; store.set('ab', abOn); $('#abBtn').classList.toggle('on', abOn); $('#ab').dataset.key = ''; draw(now()); renderTimeline(); };
function setLoop(v) { looping = v; store.set('loop', v); $('#loop').classList.toggle('on', v); renderTimeline(); }
$('#loop').onclick = () => setLoop(!looping);
$('#loop').classList.toggle('on', looping);
$('#save').onclick = () => save();
$('#changes').onclick = () => showDelta(false);
$('#checkBtn').onclick = () => { checkOpen = !checkOpen; store.set('check', checkOpen); checkNextId = null; paintChecklist(checkLast); if (checkOpen && server) pollQueue(); };
$('#checkClose').onclick = () => { checkOpen = false; store.set('check', false); paintChecklist(checkLast); };
$('#deltaClose').onclick = () => $('#delta').close();
$('#saveLater').onclick = () => save(true);
$('#replan').onclick = () => run('plan');
$('#render').onclick = () => run('render');
$('#mode').onclick = e => { const m = e.target.dataset.m; if (!m) return; play(false); mode = m;
  document.querySelectorAll('#mode button').forEach(b => b.classList.toggle('on', b.dataset.m === m)); shownId = null; seek(clockT); };
$('#zoom').value = pps;
$('#zoom').oninput = () => { const sc = $('#tlscroll'), mid = tAt(sc.scrollLeft + sc.clientWidth / 2); pps = +$('#zoom').value; store.set('pps', pps); renderTimeline(); sc.scrollLeft = X(mid) - sc.clientWidth / 2; };
$('#ruler').addEventListener('pointerdown', e => { const R = $('#tlin').getBoundingClientRect(); seek(tAt(e.clientX - R.left)); });
voice.addEventListener('error', () => {});
addEventListener('resize', () => { shownId = null; draw(now()); });
addEventListener('keydown', e => {
  if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
  const k = e.key.toLowerCase();
  if (k === 'l' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); setLoop(!looping); }
  else if (e.ctrlKey || e.metaKey) { if (k === 's') { e.preventDefault(); save(e.shiftKey); } }     // Ctrl+Shift+S: save for later
  else if (e.key === ' ') { e.preventDefault(); playFromIn(); }
  else if (k === 'j') shuttle(-1);
  else if (k === 'k') play(false);
  else if (k === 'l') shuttle(1);
  else if (e.code === 'KeyI') mark('in', e.altKey);
  else if (e.code === 'KeyO') mark('out', e.altKey);
  else if (e.key === 'ArrowRight') { e.preventDefault(); step(1); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
  else if (e.key === 'Home') { e.preventDefault(); seek(0); $('#tlscroll').scrollLeft = 0; }        // to the start of the timeline
  else if (e.key === 'End' && edl) { e.preventDefault(); seek(totalDur()); const sc = $('#tlscroll'); sc.scrollLeft = sc.scrollWidth; }
  else if ((e.key === 'Delete' || e.key === 'Backspace') && sel() && sel().kind !== 'card') dropShot(sel());
  else if ((e.key === 'p' || e.key === 'P') && sel()) previewRender(sel());
  else if (e.key === 'Escape' && txRun) stopRun();
  else if (e.key === 'Escape') { const pv = document.querySelector('.stage .pv'); if (pv) pv.remove(); else if (selId) { selId = null; renderAll(); } }
});
// the menu under the title; the viewer opens on the selected shot's picture. Each page says how old it is, each episode
// how long ago it was rendered and planned
function ago(sec) {
  if (!sec) return 'never';
  const d = Math.max(0, Date.now() / 1000 - sec);
  return d < 60 ? 'just now' : d < 3600 ? Math.round(d / 60) + ' min ago' : d < 86400 ? Math.round(d / 3600) + ' h ago' : Math.round(d / 86400) + ' d ago';
}
function fillMenu() {
  const s = sel(), p = s && (s.src || (s.srcs || [])[0]);
  $('#toViewer').href = '../viewer.html' + (p ? '?f=' + encodeURIComponent(p) : '');
  $('#toViewer').title = p ? 'Opens on ' + p.split('/').pop() : 'The archive viewer';
  const box = $('#appMenu .eps'); box.innerHTML = '';
  for (const e of DATA.episodes) {
    const a = el('a', { role: 'menuitem', href: '#', class: ep && e.dir === ep.dir ? 'cur' : '',
      title: `Rendered ${ago(e.video_time)} · planned ${ago(e.edl_time)}` }, `${e.num}. ${e.title}`,
      el('small', { text: e.video ? 'rendered ' + ago(e.video_time) : 'planned ' + ago(e.edl_time) }));
    a.onclick = ev => { ev.preventDefault(); $('#appMenu').classList.remove('open'); if (ep && e.dir === ep.dir) return;
      $('#epSel').value = e.dir; $('#epSel').onchange(); };
    box.append(a);
  }
  // the pages: their age from the server (Last-Modified); opened from the disk, none
  if (!location.protocol.startsWith('http')) return;
  document.querySelectorAll('#appMenu a[data-age]').forEach(async a => {
    try {
      const r = await fetch(a.href.split('?')[0], { method: 'HEAD', cache: 'no-store' }), lm = r.headers.get('Last-Modified');
      if (lm) a.querySelector('small').textContent = 'updated ' + ago(Date.parse(lm) / 1000);
    } catch (e) {}
  });
}
$('#appBtn').onclick = e => {
  e.stopPropagation();
  const m = $('#appMenu'), open = !m.classList.contains('open');
  if (open) fillMenu();
  m.classList.toggle('open', open); $('#appBtn').setAttribute('aria-expanded', open);
  if (open) $('#toViewer').focus();
};
addEventListener('click', e => { if (!e.target.closest('#appMenu')) { $('#appMenu').classList.remove('open'); $('#appBtn').setAttribute('aria-expanded', false); } });
$('#appMenu').addEventListener('keydown', e => {
  if (e.key === 'Escape') { e.stopPropagation(); $('#appMenu').classList.remove('open'); $('#appBtn').focus(); }
});
addEventListener('beforeunload', e => { if (dirty) { e.preventDefault(); e.returnValue = ''; } });

// the sash bars
function sash(id, prop, compute, min, max) {
  const root = document.documentElement, bar = $(id);
  const set = v => { v = Math.max(min(), Math.min(max(), v)); root.style.setProperty(prop, v + 'px'); return v; };
  const saved = store.get('sash' + prop); if (saved) set(saved);
  bar.addEventListener('pointerdown', e => {
    e.preventDefault(); bar.classList.add('on'); bar.setPointerCapture(e.pointerId);
    const mv = m => { store.set('sash' + prop, set(compute(m))); shownId = null; draw(now()); };
    const up = () => { bar.classList.remove('on'); bar.removeEventListener('pointermove', mv); bar.removeEventListener('pointerup', up); renderTimeline(); };
    bar.addEventListener('pointermove', mv); bar.addEventListener('pointerup', up);
  });
}
sash('#sashV', '--rw', m => innerWidth - m.clientX, () => 260, () => innerWidth * 0.7);
sash('#sashT', '--th', m => innerHeight - m.clientY, () => 120, () => innerHeight * 0.7);
sash('#sashS', '--sh', m => m.clientY - $('#stage').getBoundingClientRect().top, () => 120, () => innerHeight * 0.85);
// the timeline scrolls sideways with the wheel; Ctrl + wheel zooms it
$('#tlscroll').addEventListener('wheel', e => {
  e.preventDefault();
  if (e.ctrlKey) { const z = $('#zoom'); z.value = Math.max(+z.min, Math.min(+z.max, +z.value * (e.deltaY < 0 ? 1.15 : 1 / 1.15))); z.oninput(); return; }
  $('#tlscroll').scrollLeft += (Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY);
}, { passive: false });

(async () => {
  try { server = location.protocol.startsWith('http') && (await fetch('/api/ping')).ok; } catch (e) { server = false; }
  if (!server) status('Opened from disk: Save downloads edits.json. Run python3 youtube-editor/editor.py to save, re-plan and render from here.');
  fillEpisodes();
  // where to open: the place in the URL, else where you left off (in the last episode you had open)
  const Q = new URLSearchParams(location.search), want = Q.get('ep');
  const first = DATA.episodes.find(e => e.num === want) || DATA.episodes.find(e => e.dir === store.get('ep')) || DATA.episodes[0];
  if (first) {
    $('#epSel').value = first.dir; loadEpisode(first.dir);
    restorePos(Q.has('shot') || Q.has('t') ? { shot: +Q.get('shot') || null, t: Q.has('t') ? +Q.get('t') : null, tab: Q.get('tab'), key: +Q.get('key') || null }
                                           : store.get('pos:' + first.dir, null));
  }
  posReady = true; syncUrl();
  if (server) { const d = await (await fetch('/api/job')).json(); if (d.running) watchJob(); pollQueue(); setInterval(pollQueue, 2500); }
})();
