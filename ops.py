"""What the editor can be asked to do, once: editor.py's web server and the APK.audio bus worker both call these.

Each op is a plain function that takes plain values and returns a JSON-ready dict, or raises OpError (an HTTP status,
a message, and a problem code for the bus). Nothing here knows about HTTP or MQTT.

    ping()                         {ok}
    episodes()                     every episode, in full (editor_data.js)
    episode_list()                 every episode, without its edit decision list: {num, dir, title, video, …}
    episode(ep)                    one episode, in full
    job_state()                    the plan running now: {running, what, log, code}
    queue_state()                  the background renders: {ep, progress, shots, secs, order, pending, last}
    queue(all=…, ep=…)             queue every episode (at the back) or one (next); → queue_state()
    delta(ep), history(ep)         what the last plan changed; the kept versions
    ls(path, offset, limit)        a library folder's folders and pictures
    title(num, title)              an episode's title (its folder and video follow on the next build)
    preview(ep, shots)             render a shot with the ones either side; waits for it → {ok, video}
    suggest(near, beat, query, …)  library pictures that match what is said over a shot
    save_edits(ep, edits, later)   write edits.json, queue the render, re-plan → {ok, queued, planning, later}
    saved(ep, later)               the page wrote episode.edl itself: queue the render, re-plan (the same answer)
    run(num, mode)                 'plan' (now) or 'render' (next in the queue)

Renders run one at a time behind the editor (start() runs the queue): see the queue section below.
"""
import hashlib, json, os, re, signal, subprocess, sys, threading, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import edl_file
import edl_history
import paths as P
import style as style_guide

TOOLS = P.EDITOR      # youtube-editor/: the editor page and the build
HERE = P.SERIES       # the project: an episode per folder
ARCHIVE = P.ARCHIVE   # the media library
JOB = {'proc': None, 'what': '', 'log': os.path.join(P.LOGS, 'editor_job.log')}
IMG = ('.jpg', '.jpeg', '.png', '.pdf')
EPISODE_DIR = re.compile(r'Episode ([\d.]+) - (.*)')


class OpError(Exception):
    """A request the editor cannot do: status (as HTTP would say it), the message, and the problem code."""
    def __init__(self, status, message, code='bad_input'):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


def _sorted_dirs():
    return sorted(os.listdir(HERE), key=lambda d: [float(x) if x.replace('.', '').isdigit() else x
                                                   for x in re.split(r'(\d+(?:\.\d+)?)', d)])


def _load(path, default):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _episode(d, full_data=True):
    m = EPISODE_DIR.match(d)
    full = os.path.join(HERE, d)
    if not m or not os.path.isdir(full):
        return None
    edl_path = os.path.join(full, 'edl.json')
    edl = _load(edl_path, None) if full_data else None
    video = os.path.join(full, d + '.mp4')
    out = dict(num=m.group(1), dir=d, title=m.group(2))
    if full_data:
        out.update(edl=edl, edits=_load(os.path.join(full, 'edits.json'), {}), edl_delta=_load(os.path.join(full, 'edl_delta.json'), None))
    else:
        out.update(planned=os.path.exists(edl_path))
    out.update(video=P.rel(video) if os.path.exists(video) else None,
               video_time=os.path.getmtime(video) if os.path.exists(video) else 0,
               edl_time=os.path.getmtime(edl_path) if os.path.exists(edl_path) and (edl or not full_data) else 0)
    return out


def episodes():
    """Every episode folder with its edit decision list and your edits."""
    return [e for e in (_episode(d) for d in _sorted_dirs()) if e]


def episode_list():
    """Every episode, small: what the picker needs, without the edit decision lists."""
    return [e for e in (_episode(d, full_data=False) for d in _sorted_dirs()) if e]


def episode(ep):
    """One episode in full: its edit decision list, your edits and the last change."""
    episode_dir(ep)
    return _episode(ep) or {}


def editor_data():
    return 'window.EDITOR_DATA = ' + json.dumps(dict(episodes=episodes()), separators=(',', ':')) + ';\n'


def write_editor_data():
    """editor_data.js, so the page opens from the disk too (build_series.py calls this after each build)."""
    with open(os.path.join(P.STATE, 'editor_data.js'), 'w', encoding='utf-8') as f:
        f.write(editor_data())


def inside(rel, root=ARCHIVE):
    full = os.path.realpath(os.path.join(root, rel))
    return full if full == os.path.realpath(root) or full.startswith(os.path.realpath(root) + os.sep) else None


def episode_dir(d):
    """An episode folder's path, or OpError 404."""
    d = str(d or '')
    full = inside(d, HERE)
    if not d.startswith('Episode ') or not full or not os.path.isdir(full):
        raise OpError(404, 'no such episode', 'video_editor_not_found')
    return full


def episode_num(num):
    num = str(num if num is not None else '')
    if not re.fullmatch(r'[\d.]+', num):
        raise OpError(400, 'bad request: an episode number is digits and dots')
    return num


def ping():
    return dict(ok=True)


def job_state():
    running = JOB['proc'] is not None and JOB['proc'].poll() is None
    try:
        log = open(JOB['log'], encoding='utf-8', errors='replace').read()[-6000:]
    except OSError:
        log = ''
    return dict(running=running, what=JOB['what'], log=log, code=None if running or JOB['proc'] is None else JOB['proc'].returncode)


def delta(ep):
    """What the last plan changed in the edit decision list."""
    return _load(os.path.join(episode_dir(ep), 'edl_delta.json'), {})


def history(ep):
    """The kept versions of an episode's edit decision list."""
    return dict(history=edl_history.history(episode_dir(ep)))


def ls(path='', offset=0, limit=None):
    """A library folder's folders and pictures, to pick a picture from. limit pages the files (the folders always come)."""
    rel = str(path or '').strip('/')
    full = inside(rel)
    if not full or not os.path.isdir(full):
        raise OpError(404, 'no such folder', 'video_editor_not_found')
    dirs, files = [], []
    for f in sorted(os.listdir(full), key=str.lower):
        if f.startswith(('.', '_')) or f == '__pycache__':
            continue
        (dirs if os.path.isdir(os.path.join(full, f)) else files).append(f)
    files = [f for f in files if f.lower().endswith(IMG)]
    if limit is None:
        return dict(path=rel, dirs=dirs, files=files)
    offset, limit = max(0, int(offset or 0)), max(1, int(limit))
    return dict(path=rel, dirs=dirs, files=files[offset:offset + limit], offset=offset, total=len(files))


def title(num, text):
    """An episode's title (its folder and video follow it on the next build)."""
    num = episode_num(num)
    text = re.sub(r'\s+', ' ', str(text or '')).strip()[:120]
    if not text:
        raise OpError(400, 'bad request: no title')
    path = os.path.join(HERE, 'titles.json')
    titles = _load(path, {})
    titles[num] = text
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(titles, f, indent=1, ensure_ascii=False)
    return dict(ok=True)


# ---------------------------------------------------------------- the preview
def preview_name(ep, shots):
    """The preview's file, named by what it is made of: P.rel name."""
    body = json.dumps(shots, sort_keys=True, separators=(',', ':')).encode()
    return P.rel(os.path.join(episode_dir(ep), 'video', 'preview', 'preview-' + hashlib.sha1(body).hexdigest()[:12] + '.mp4'))


def preview(ep, shots):
    """Render a shot with the ones either side (waits for it): {ok, video} (a P.rel name)."""
    full = episode_dir(ep)
    if not isinstance(shots, list) or not shots or not all(isinstance(s, dict) and 'start' in s for s in shots):
        raise OpError(400, 'bad request: shots is a list of the editor\'s events')
    out = preview_name(ep, shots)
    if not os.path.exists(P.full(out)):
        os.makedirs(os.path.join(full, 'video', 'preview'), exist_ok=True)
        job = os.path.join(full, 'video', 'preview', 'job.json')
        with open(job, 'w') as f:
            json.dump(dict(ep=ep, shots=shots, out=out), f)
        r = subprocess.run([sys.executable, os.path.abspath(__file__), '--preview', job], capture_output=True, text=True)
        if r.returncode:
            raise OpError(500, (r.stderr or 'preview failed')[-800:], 'video_editor_render_failed')
    return dict(ok=True, video=out)


def render_preview(job_file):
    """(Run in its own process.) A shot with the ones either side, as they will cut together: dissolves and the voice, at a
    lighter render quality so it comes back quickly. job_file: {ep, shots: [the editor's events], out}."""
    import video
    from multiprocessing import Pool
    video.RENDER_FPS, video.BLUR = 60, 2          # a preview: quicker, a little less smooth
    job = json.load(open(job_file, encoding='utf-8'))
    ep_dir = os.path.join(HERE, job['ep'])
    pdir = os.path.join(ep_dir, 'video', 'preview')
    cache = os.path.join(pdir, 'cache')
    os.makedirs(cache, exist_ok=True)
    fields = ('kind', 'src', 'srcs', 'under', 'trace', 'caption', 'title', 'top', 'sub', 'move', 'keys', 'ease', 'dur', 'turn', 'transition')
    shots, t0 = [], job['shots'][0]['start']
    for i, e in enumerate(job['shots']):
        j = {k: e.get(k) for k in fields}
        for k in ('src', 'under', 'trace'):
            j[k] = P.full(e[k]) if e.get(k) else None
        j['srcs'] = [P.full(p) for p in e.get('srcs') or []]
        j.update(handle=video.HANDLE if i < len(job['shots']) - 1 else 0, fade_in=False, fade_out=False, cache=cache,
                 start=round(e['start'] - t0, 4))
        j['out'] = os.path.join(pdir, 'shot-' + video.key_of('preview', video.RENDER_FPS, {k: j[k] for k in fields + ('handle',)}) + '.mp4')
        shots.append(j)
    todo = [j for j in shots if not os.path.exists(j['out'])]
    if todo:
        with Pool(min(3, len(todo))) as pool:
            pool.map(video.render_shot, todo)
    picture = os.path.join(pdir, 'picture.mp4')
    video.dissolve(shots, picture, os.path.join(pdir, 'dissolves.txt'))
    length = sum(j['dur'] for j in shots)
    out = P.full(job['out'])
    video.run(['ffmpeg', '-v', 'error', '-y', '-i', picture, '-ss', f'{t0:.3f}', '-t', f'{length:.3f}',
               '-i', os.path.join(ep_dir, 'video', 'voice.wav'), '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac',
               '-shortest', '-movflags', '+faststart', out])
    for f in os.listdir(pdir):          # earlier previews
        if f.startswith('preview-') and f != os.path.basename(out):
            os.remove(os.path.join(pdir, f))


# ---------------------------------------------------------------- rendering in the background
# Episodes render one at a time, behind the editor. Saving an episode's edits queues it: once the edits have rested for
# SETTLE seconds it goes first, ahead of the rest, stopping whatever was rendering (that goes back in the queue, next).
# Shots are cached by what they are made of, so a re-render redraws only the shots the edits changed, then re-stitches.
# The queue survives a restart of the editor (render_queue.json). on_finish callbacks hear each render end: (num, code).
SETTLE = 20
BG = dict(order=[], pending={}, proc=None, ep=None, started=0, last={}, lock=threading.Lock(), on_finish=[])
BG_FILE, BG_LOG = os.path.join(P.STATE, 'render_queue.json'), os.path.join(P.LOGS, 'render_bg.log')


def bg_save():
    with open(BG_FILE, 'w') as f:
        json.dump(dict(order=([BG['ep']] if BG['ep'] else []) + BG['order'], pending=list(BG['pending']), last=BG['last']), f, indent=1)


def bg_load():
    try:
        d = json.load(open(BG_FILE))
    except (OSError, ValueError):
        return
    BG['order'] = [n for n in d.get('order', []) if n]
    BG['last'] = d.get('last', {})
    for n in d.get('pending', []):
        BG['pending'][n] = 0


def bg_add(num, soon=False):
    """Queue an episode: soon, once its edits have rested (it goes first then); else at the back."""
    with BG['lock']:
        if soon:
            BG['pending'][num] = time.time()
        elif num not in BG['order'] and num != BG['ep']:
            BG['order'].append(num)
        bg_save()


def bg_stop():
    """Stop the render under way (its finished shots stay in the cache)."""
    if BG['proc'] is not None and BG['proc'].poll() is None:
        try:
            os.killpg(BG['proc'].pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        BG['proc'].wait()


def _finished(num, code):
    for fn in list(BG['on_finish']):
        try:
            fn(num, code)
        except Exception as e:          # noqa: BLE001 — a listener never stops the queue
            print(f'render listener failed for episode {num}: {e!r}', file=sys.stderr)


def bg_step(now=None):
    """One turn of the queue: start what is due, notice what finished. (bg_worker runs it every 2 s.)"""
    ended = None
    with BG['lock']:
        now = time.time() if now is None else now
        planning = JOB['proc'] is not None and JOB['proc'].poll() is None
        due = [n for n, t in sorted(BG['pending'].items(), key=lambda x: x[1]) if now - t >= SETTLE
               and not (planning and JOB['what'].endswith(' ' + n))]
        for n in due:
            del BG['pending'][n]
            if n in BG['order']:
                BG['order'].remove(n)
            BG['order'].insert(0, n)
            if BG['ep'] is not None:            # it goes first: stop what is rendering and put that back next
                cur = BG['ep']
                bg_stop()
                BG['last'][cur] = dict(code='stopped', at=now)
                BG['proc'], BG['ep'] = None, None
                if cur != n and cur not in BG['order']:
                    BG['order'].insert(1, cur)
        if BG['proc'] is not None and BG['proc'].poll() is not None:
            ended = (BG['ep'], BG['proc'].returncode)
            BG['last'][BG['ep']] = dict(code=BG['proc'].returncode, at=now, secs=round(now - BG['started']))
            BG['proc'], BG['ep'] = None, None
        if BG['proc'] is None and BG['order']:
            n = BG['order'].pop(0)
            log = open(BG_LOG, 'w')
            log.write(f'render episode {n}, {time.strftime("%H:%M:%S")}\n'); log.flush()
            BG['proc'] = subprocess.Popen([sys.executable, '-u', os.path.join(TOOLS, 'build_series.py'), '--episode', n, '--jobs', '6'],
                                          cwd=HERE, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            BG['ep'], BG['started'] = n, now
        if due or BG['proc'] is not None or ended:
            bg_save()
    if ended:
        _finished(*ended)


def bg_worker():
    while True:
        time.sleep(2)
        bg_step()


def queue_state():
    with BG['lock']:
        prog = ''
        if BG['ep']:
            try:
                tail = open(BG_LOG, encoding='utf-8', errors='replace').read()[-3000:]
                last = [x for x in re.findall(r'rendered \d+/\d+|\d+ shots, \d+ to render|planned \d+ shots[^\n]*', tail)]
                prog = last[-1] if last else 'planning'
            except OSError:
                pass
        now = time.time()
        shots = None             # the render's shots: in the order it takes them, and those done (video.py render_state.json)
        if BG['ep']:
            d = next((e for e in os.listdir(HERE) if e.startswith(f"Episode {BG['ep']} - ")), None)
            try:
                st = json.load(open(os.path.join(HERE, d, 'video', 'render_state.json')))
                if st.get('at', 0) >= BG['started'] - 1:
                    shots = st
            except (OSError, ValueError, TypeError):
                pass
        return dict(ep=BG['ep'], progress=prog, shots=shots, secs=round(now - BG['started']) if BG['ep'] else 0, order=BG['order'],
                    pending={n: max(0, round(SETTLE - (now - t))) for n, t in BG['pending'].items()}, last=BG['last'])


def queue(all=False, ep=None):
    """{"all": true}: every episode, at the back; {"ep": "2.1"}: that one, next."""
    if all:
        for e in episode_list():
            bg_add(e['num'])
    elif ep is not None and re.fullmatch(r'[\d.]+', str(ep)):
        bg_add(str(ep), soon=True)
        with BG['lock']:
            BG['pending'][str(ep)] = 0
    return queue_state()


def _plan(num):
    log = open(JOB['log'], 'w')
    JOB.update(proc=subprocess.Popen([sys.executable, '-u', os.path.join(TOOLS, 'build_series.py'), '--episode', num, '--no-video'],
                                     cwd=TOOLS, stdout=log, stderr=subprocess.STDOUT), what=f'plan episode {num}')


def save_edits(ep, edits, later=False):
    """Write an episode's edits.json (the old one kept in history/). Unless later, it renders again behind the editor once
    the edits have rested, and the edit decision list is re-planned at once when nothing else is planning."""
    full = episode_dir(ep)
    if not isinstance(edits, dict):
        raise OpError(400, 'bad request: edits is an object')
    edl_history.archive_edits(full)              # the edits you had, kept in history/
    with open(os.path.join(full, 'edits.json'), 'w', encoding='utf-8') as f:
        json.dump(edits, f, indent=1, ensure_ascii=False)
    m = re.match(r'Episode ([\d.]+) - ', ep)
    planning = False
    if later:                    # saved for later: kept, not rendered or planned until you save it again
        return dict(ok=True, queued=False, planning=False, later=True)
    if m:
        bg_add(m.group(1), soon=True)
        if BG['ep'] != m.group(1) and (JOB['proc'] is None or JOB['proc'].poll() is not None):
            _plan(m.group(1))
            planning = True
    return dict(ok=True, queued=bool(m), planning=planning)


def saved(ep, later=False):
    """The editor page saved the episode's EDL (<episode>.edl in its folder, its edit block the source — edl_file.py)
    into the project itself: it renders again behind the editor once the edits have rested, and is re-planned at once when nothing else
    is planning (as save_edits, without writing anything)."""
    full = episode_dir(ep)
    try:
        _, src = edl_file.edits_for(full)
    except edl_file.EdlError as e:
        raise OpError(400, str(e), e.code)
    if src is None or not src.endswith('.edl'):
        raise OpError(400, 'no saved EDL with an APK-VIDEO-EDIT block in the episode folder: save it there from the editor',
                      'video_editor_edl_invalid')
    if later:
        return dict(ok=True, queued=False, planning=False, later=True)
    m = re.match(r'Episode ([\d.]+) - ', ep)
    planning = False
    if m:
        bg_add(m.group(1), soon=True)
        if BG['ep'] != m.group(1) and (JOB['proc'] is None or JOB['proc'].poll() is not None):
            _plan(m.group(1))
            planning = True
    return dict(ok=True, queued=bool(m), planning=planning)


def run(num, mode='plan'):
    """'plan': rebuild the edit decision list now (no video); 'render': next in the background queue."""
    num = episode_num(num)
    if mode not in ('plan', 'render'):
        raise OpError(400, 'bad request: mode is plan or render')
    if mode == 'render':                       # renders go through the background queue: this one next
        with BG['lock']:
            BG['pending'][num] = 0
            bg_save()
        return dict(ok=True, queued=True, what=f'render episode {num}')
    if BG['ep'] == num:
        raise OpError(409, f'Episode {num} is rendering now; its plan comes with it', 'video_editor_busy')
    if JOB['proc'] is not None and JOB['proc'].poll() is None:
        raise OpError(409, 'busy: ' + JOB['what'], 'video_editor_busy')
    _plan(num)
    return dict(ok=True, what=JOB['what'])


def start():
    """Run the background render queue (once per process)."""
    if BG.get('thread'):
        return
    bg_load()
    BG['thread'] = threading.Thread(target=bg_worker, daemon=True, name='render-queue')
    BG['thread'].start()


def stop():
    """Stopped with the editor: the render goes back first in the queue (cached shots kept) for next time."""
    with BG['lock']:
        if BG['ep']:
            BG['order'].insert(0, BG['ep'])
            bg_stop()
            BG['ep'] = None
        bg_save()


# ---------------------------------------------------------------- pictures that match what is being said
# The library's catalogue (_catalog/catalog.json) has every picture with its name, model, year, category and the text read
# off it. A shot's suggestions are the pictures whose names and text share the most telling words (the rarer, the more
# telling) with what the voice says over the shot, and less so with the rest of its chapter.
STOP = set("""about above after again against also among and another any are aren around because been before being below between
    both but came can cannot come could did does doing done down during each even ever every few for from further get got had has
    have having her here hers him his how into its itself just last like made make many more most much must not now off once one
    only other our ours out over own same she should since some still such than that the their theirs them then there these they
    this those through too under until upon very was way were what when where which while who whom why will with within without
    would years year you your first second next new old said says say well back even also used uses using use know known
    all didn don doesn isn wasn weren won wouldn couldn shouldn haven hasn ain let lets may might need needs needed put see seen
    saw two three yes yet got going gone went take took taken give gave given keep kept look looked thing things something
    nothing everything anything someone everyone people time times day days way ways part parts kind lot lots little big long
    great good best better right left still just only really quite rather enough almost always never often already
    img jpg jpeg png pdf dsc doc page pages small copy scan scans content contents line lines""".split())
try:                     # the project's own words that say nothing (style.json heuristics.suggest_stop_extra)
    STOP |= set(style_guide.heuristic(style_guide.load(), 'suggest_stop_extra', []))
except (OSError, ValueError):
    pass
_INDEX = None


def words_in(text):
    """The telling words of a text, as matched: lower case, plurals folded, model codes and years kept whole."""
    out = []
    for w in re.findall(r"[A-Za-z0-9]+(?:-[0-9]+)?", text or ''):
        lw = w.lower()
        if lw in STOP or (len(lw) < 3 and not re.search(r'\d', lw)) or lw.isdigit() and not re.fullmatch(r'1[89]\d\d|20\d\d', lw):
            continue
        if len(lw) > 4 and lw.endswith('s') and not lw.endswith('ss') and not re.search(r'\d', lw):
            lw = lw[:-1]
        out.append(lw)
    return out


def picture_index():
    """{word: [(picture, weight)]}, the pictures, and how rare each word is (loaded once)."""
    global _INDEX
    if _INDEX is None:
        import math
        try:
            files = json.load(open(P.full('_catalog', 'catalog.json'), encoding='utf-8'))['files']
        except (OSError, ValueError, KeyError):
            files = []
        pics, post = [], {}
        for f in files:
            pth = f.get('p') or ''
            if f.get('k') != 'image' or pth.startswith((P.SERIES_AS + '/', '_')) or not os.path.exists(P.full(pth)):
                continue
            i = len(pics)
            pics.append(dict(p=pth, t=f.get('t'), y=f.get('y'), m=f.get('m') or '', n=f.get('n') or ''))
            strong = set(words_in(' '.join(str(f.get(k) or '') for k in ('n', 'm', 'mn', 'cat')) + ' ' + os.path.basename(f.get('o') or '')))
            weak = set(words_in((f.get('x') or '')[:700])) - strong
            for w in strong:
                post.setdefault(w, []).append((i, 3.0))
            for w in weak:
                post.setdefault(w, []).append((i, 1.0))
        idf = {w: math.log(1 + len(pics) / len(v)) for w, v in post.items()}
        _INDEX = (pics, post, idf)
    return _INDEX


def suggest(near='', beat='', query='', exclude=(), used=(), limit=18):
    """The pictures that best match a shot: near is what the voice says over it, beat the rest of its chapter, query typed words."""
    for v in (near, beat, query):
        if not isinstance(v, str):
            raise OpError(400, 'bad request: near, beat and query are text')
    pics, post, idf = picture_index()
    want = {}
    for text, wt in ((beat, .3), (near, 1.0), (query, 2.0)):
        for w in words_in(text):
            want[w] = max(want.get(w, 0), wt)
    score, why = {}, {}
    for w, wt in want.items():
        for i, fw in post.get(w, ()):
            if len(post[w]) > len(pics) * .25:          # in a quarter of the library: says nothing about this shot
                continue
            score[i] = score.get(i, 0) + wt * fw * idf[w]
            if fw > 1 or wt > .5:
                why.setdefault(i, []).append(w)
    exclude, used = set(exclude or ()), set(used or ())
    ranked = []
    for i in sorted(score, key=score.get, reverse=True):
        p = pics[i]
        if p['p'] in exclude:
            continue
        s = score[i] * (.5 if p['p'] in used else 1)
        ranked.append(dict(p, score=round(s, 2), why=sorted(set(why.get(i, [])), key=lambda w: -idf[w])[:5], used=p['p'] in used))
        if len(ranked) >= limit * 10:
            break
    ranked.sort(key=lambda d: -d['score'])
    # a mix of topics: no more than three from one folder while others are left
    seen = set()           # one of each scan: the .jpg and the .png of a page, a picture and its _small copy
    ranked = [d for d in ranked if not (re.sub(r'(_small)?\.[^.]+$', '', d['p']) in seen or seen.add(re.sub(r'(_small)?\.[^.]+$', '', d['p'])))]
    out, per = [], {}
    for d in ranked:
        f = os.path.dirname(d['p'])
        if per.get(f, 0) < 3:
            out.append(d); per[f] = per.get(f, 0) + 1
    out += [d for d in ranked if d not in out]
    return dict(ok=True, pictures=out[:limit])


if __name__ == '__main__':
    if '--preview' in sys.argv:
        render_preview(sys.argv[sys.argv.index('--preview') + 1])
