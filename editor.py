#!/usr/bin/env python3
"""The episode editor: 'spript editor.html', served with what it needs to save your edits and build the episodes.

Run:  python3 editor.py    then open http://127.0.0.1:8767/editor/spript%20editor.html (it opens for you)

Each episode is an edit decision list (Episode …/edl.json, made by build_series.py): its beats with their script, and its
shots with their pictures, moves (keyframes), lengths and the words they cut on. The editor shows it on a timeline and
writes what you change to Episode …/edits.json, which build_series.py applies the next time it runs.
'Re-plan' rebuilds the edit decision list (quick, no video); 'Render' renders the episode. Episode titles go to titles.json;
the episode's folder and video are renamed to match on the next build.

Opened straight from the disk (file://), the page still shows everything from editor_data.js; Save then downloads edits.json
for you to put in the episode's folder.
"""
import json, os, re, signal, subprocess, sys, threading, time, webbrowser
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import edl_history

import paths as P
TOOLS = P.EDITOR      # youtube-editor/: the editor page, its data and the build
HERE = P.SERIES       # YOU_TUBE/: the episodes
ARCHIVE = P.ARCHIVE   # 2026/, served as the root, so the archive's pictures load by their own paths
PORT = 8767
PAGE = 'spript editor.html'
JOB = {'proc': None, 'what': '', 'log': os.path.join(P.LOGS, 'editor_job.log')}
IMG = ('.jpg', '.jpeg', '.png', '.pdf')


def episodes():
    """Every episode folder with its edit decision list and your edits."""
    out = []
    for d in sorted(os.listdir(HERE), key=lambda d: [float(x) if x.replace('.', '').isdigit() else x for x in re.split(r'(\d+(?:\.\d+)?)', d)]):
        m = re.match(r'Episode ([\d.]+) - (.*)', d)
        full = os.path.join(HERE, d)
        if not m or not os.path.isdir(full):
            continue
        try:
            edl = json.load(open(os.path.join(full, 'edl.json'), encoding='utf-8'))
        except (OSError, ValueError):
            edl = None
        try:
            edits = json.load(open(os.path.join(full, 'edits.json'), encoding='utf-8'))
        except (OSError, ValueError):
            edits = {}
        try:
            delta = json.load(open(os.path.join(full, 'edl_delta.json'), encoding='utf-8'))
        except (OSError, ValueError):
            delta = None
        video = os.path.join(full, d + '.mp4')
        out.append(dict(num=m.group(1), dir=d, title=m.group(2), edl=edl, edits=edits, edl_delta=delta,
                        video=P.rel(video) if os.path.exists(video) else None,
                        video_time=os.path.getmtime(video) if os.path.exists(video) else 0,
                        edl_time=os.path.getmtime(os.path.join(full, 'edl.json')) if edl else 0))
    return out


def editor_data():
    return 'window.EDITOR_DATA = ' + json.dumps(dict(episodes=episodes()), separators=(',', ':')) + ';\n'


def write_editor_data():
    """editor_data.js beside the page, so it opens from the disk too (build_series.py calls this after each build)."""
    with open(os.path.join(TOOLS, 'editor_data.js'), 'w', encoding='utf-8') as f:
        f.write(editor_data())


def render_preview(job_file):
    """(Run in its own process.) A shot with the ones either side, as they will cut together: dissolves and the voice, at a
    lighter render quality so it comes back quickly. job_file: {ep, shots: [the editor's events], out}."""
    import hashlib
    sys.path.insert(0, TOOLS)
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
# The queue survives a restart of the editor (render_queue.json).
SETTLE = 20
BG = dict(order=[], pending={}, proc=None, ep=None, started=0, last={}, lock=threading.Lock())
BG_FILE, BG_LOG = os.path.join(TOOLS, 'render_queue.json'), os.path.join(P.LOGS, 'render_bg.log')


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


def bg_worker():
    while True:
        time.sleep(2)
        with BG['lock']:
            now = time.time()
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
                BG['last'][BG['ep']] = dict(code=BG['proc'].returncode, at=now, secs=round(now - BG['started']))
                BG['proc'], BG['ep'] = None, None
            if BG['proc'] is None and BG['order']:
                n = BG['order'].pop(0)
                log = open(BG_LOG, 'w')
                log.write(f'render episode {n}, {time.strftime("%H:%M:%S")}\n'); log.flush()
                BG['proc'] = subprocess.Popen([sys.executable, '-u', os.path.join(TOOLS, 'build_series.py'), '--episode', n, '--jobs', '6'],
                                              cwd=HERE, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                BG['ep'], BG['started'] = n, now
            if due or BG['proc'] is not None:
                bg_save()


def bg_state():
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


# ---------------------------------------------------------------- pictures that match what is being said
# The archive catalogue (_catalog/catalog.json) has every picture with its name, model, year, category and the text read off it.
# A shot's suggestions are the pictures whose names and text share the most telling words (the rarer, the more telling) with
# what the voice says over the shot, and less so with the rest of its chapter.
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
    img jpg jpeg png pdf dsc doc page pages small copy scan scans content contents line lines wbsps wbs""".split())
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
            if f.get('k') != 'image' or pth.startswith(('YOU_TUBE/', '_')) or not os.path.exists(P.full(pth)):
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
    pics, post, idf = picture_index()
    want = {}
    for text, wt in ((beat, .3), (near, 1.0), (query, 2.0)):
        for w in words_in(text):
            want[w] = max(want.get(w, 0), wt)
    score, why = {}, {}
    for w, wt in want.items():
        for i, fw in post.get(w, ()):
            if len(post[w]) > len(pics) * .25:          # in a quarter of the archive: says nothing about this shot
                continue
            score[i] = score.get(i, 0) + wt * fw * idf[w]
            if fw > 1 or wt > .5:
                why.setdefault(i, []).append(w)
    exclude, used = set(exclude), set(used)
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
    return out[:limit]


def inside(rel, root=ARCHIVE):
    full = os.path.realpath(os.path.join(root, rel))
    return full if full == os.path.realpath(root) or full.startswith(os.path.realpath(root) + os.sep) else None


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ARCHIVE, **k)

    def translate_path(self, path):
        """URLs name files as paths.py does: /YOU_TUBE/… in the series, /editor/… in this folder, the rest in the archive."""
        for prefix, root in (('/editor/', TOOLS), ('/' + P.SERIES_AS + '/', HERE)):
            if path.startswith(prefix):
                archive, self.directory = self.directory, root
                try:
                    return super().translate_path(path[len(prefix) - 1:])
                finally:
                    self.directory = archive
        return super().translate_path(path)

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == '/editor/editor_data.js':           # always fresh when served
            body = editor_data().encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/javascript; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == '/api/ping':
            self.send_json(dict(ok=True))
        elif u.path == '/api/job':
            running = JOB['proc'] is not None and JOB['proc'].poll() is None
            try:
                log = open(JOB['log'], encoding='utf-8', errors='replace').read()[-6000:]
            except OSError:
                log = ''
            self.send_json(dict(running=running, what=JOB['what'], log=log,
                                code=None if running or JOB['proc'] is None else JOB['proc'].returncode))
        elif u.path == '/api/queue':
            self.send_json(bg_state())
        elif u.path in ('/api/delta', '/api/history'):    # what the last plan changed in the edit decision list; the kept versions
            d = (q.get('ep') or [''])[0]
            full = inside(d, HERE)
            if not d.startswith('Episode ') or not full or not os.path.isdir(full):
                return self.send_json(dict(error='no such episode'), 404)
            if u.path == '/api/history':
                return self.send_json(dict(history=edl_history.history(full)))
            try:
                self.send_json(json.load(open(os.path.join(full, 'edl_delta.json'), encoding='utf-8')))
            except (OSError, ValueError):
                self.send_json({})
        elif u.path == '/api/ls':                       # the archive's folders and pictures, to pick a picture from
            rel = (q.get('path') or [''])[0].strip('/')
            full = inside(rel)
            if not full or not os.path.isdir(full):
                return self.send_json(dict(error='no such folder'), 404)
            dirs, files = [], []
            for f in sorted(os.listdir(full), key=str.lower):
                if f.startswith(('.', '_')) or f == '__pycache__':
                    continue
                (dirs if os.path.isdir(os.path.join(full, f)) else files).append(f)
            self.send_json(dict(path=rel, dirs=dirs, files=[f for f in files if f.lower().endswith(IMG)]))
        else:
            super().do_GET()

    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if u.path == '/api/title':                      # an episode's title (its folder and video follow it on the next build)
            num = (q.get('ep') or [''])[0]
            title = re.sub(r'\s+', ' ', body.decode('utf-8', 'replace')).strip()[:120]
            if not re.fullmatch(r'[\d.]+', num) or not title:
                return self.send_json(dict(error='bad request'), 400)
            path = os.path.join(HERE, 'titles.json')
            try:
                titles = json.load(open(path, encoding='utf-8'))
            except (OSError, ValueError):
                titles = {}
            titles[num] = title
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(titles, f, indent=1, ensure_ascii=False)
            self.send_json(dict(ok=True))
        elif u.path == '/api/preview':                 # render a shot with the ones either side (waits for it)
            d = (q.get('ep') or [''])[0]
            full = inside(d, HERE)
            if not d.startswith('Episode ') or not full or not os.path.isdir(full):
                return self.send_json(dict(error='no such episode'), 404)
            shots = json.loads(body or b'[]')
            import hashlib
            name = 'preview-' + hashlib.sha1(body).hexdigest()[:12] + '.mp4'
            out = P.rel(os.path.join(full, 'video', 'preview', name))
            if not os.path.exists(P.full(out)):
                os.makedirs(os.path.join(full, 'video', 'preview'), exist_ok=True)
                job = os.path.join(full, 'video', 'preview', 'job.json')
                json.dump(dict(ep=d, shots=shots, out=out), open(job, 'w'))
                r = subprocess.run([sys.executable, os.path.abspath(__file__), '--preview', job], capture_output=True, text=True)
                if r.returncode:
                    return self.send_json(dict(error=(r.stderr or 'preview failed')[-800:]), 500)
            self.send_json(dict(ok=True, video=out))
        elif u.path == '/api/suggest':                 # pictures from the archive that match what is said over a shot
            try:
                req = json.loads(body or b'{}')
                self.send_json(dict(ok=True, pictures=suggest(req.get('near', ''), req.get('beat', ''), req.get('query', ''),
                                                              req.get('exclude') or [], req.get('used') or [])))
            except (ValueError, TypeError) as e:
                self.send_json(dict(error=str(e)), 400)
        elif u.path == '/api/edits':
            d = (q.get('ep') or [''])[0]
            full = inside(d, HERE)
            if not d.startswith('Episode ') or not full or not os.path.isdir(full):
                return self.send_json(dict(error='no such episode'), 404)
            edits = json.loads(body or b'{}')
            edl_history.archive_edits(full)              # the edits you had, kept in history/
            with open(os.path.join(full, 'edits.json'), 'w', encoding='utf-8') as f:
                json.dump(edits, f, indent=1, ensure_ascii=False)
            m = re.match(r'Episode ([\d.]+) - ', d)
            planning = False
            if (q.get('later') or [''])[0] == '1':      # saved for later: kept, not rendered or planned until you save it again
                return self.send_json(dict(ok=True, queued=False, planning=False, later=True))
            if m:
                bg_add(m.group(1), soon=True)        # it renders again behind the editor, once the edits have rested
                # and the edit decision list follows the save at once (the old one kept, with what changed), when nothing else is planning
                if BG['ep'] != m.group(1) and (JOB['proc'] is None or JOB['proc'].poll() is not None):
                    log = open(JOB['log'], 'w')
                    JOB.update(proc=subprocess.Popen([sys.executable, '-u', os.path.join(TOOLS, 'build_series.py'), '--episode', m.group(1), '--no-video'],
                                                     cwd=TOOLS, stdout=log, stderr=subprocess.STDOUT), what=f'plan episode {m.group(1)}')
                    planning = True
            self.send_json(dict(ok=True, queued=bool(m), planning=planning))
        elif u.path == '/api/queue':                   # {"all": true}: every episode, at the back; {"ep": "2.1"}: that one, next
            req = json.loads(body or b'{}')
            if req.get('all'):
                for e in episodes():
                    bg_add(e['num'])
            elif re.fullmatch(r'[\d.]+', str(req.get('ep', ''))):
                bg_add(str(req['ep']), soon=True)
                with BG['lock']:
                    BG['pending'][str(req['ep'])] = 0
            self.send_json(bg_state())
        elif u.path == '/api/run':
            num, mode = (q.get('ep') or [''])[0], (q.get('mode') or ['plan'])[0]
            if not re.fullmatch(r'[\d.]+', num) or mode not in ('plan', 'render'):
                return self.send_json(dict(error='bad request'), 400)
            if mode == 'render':                       # renders go through the background queue: this one next
                with BG['lock']:
                    BG['pending'][num] = 0
                    bg_save()
                return self.send_json(dict(ok=True, queued=True, what=f'render episode {num}'))
            if BG['ep'] == num:
                return self.send_json(dict(error=f'Episode {num} is rendering now; its plan comes with it'), 409)
            if JOB['proc'] is not None and JOB['proc'].poll() is None:
                return self.send_json(dict(error='busy: ' + JOB['what']), 409)
            cmd = [sys.executable, '-u', os.path.join(TOOLS, 'build_series.py'), '--episode', num] + (['--no-video'] if mode == 'plan' else [])
            log = open(JOB['log'], 'w')
            JOB.update(proc=subprocess.Popen(cmd, cwd=TOOLS, stdout=log, stderr=subprocess.STDOUT), what=f'{mode} episode {num}')
            self.send_json(dict(ok=True, what=JOB['what']))
        else:
            self.send_json(dict(error='not found'), 404)


if __name__ == '__main__':
    if '--preview' in sys.argv:
        render_preview(sys.argv[sys.argv.index('--preview') + 1])
        sys.exit()
    write_editor_data()
    bg_load()
    threading.Thread(target=bg_worker, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))      # stopped by kill: still put the render back in the queue
    url = f'http://127.0.0.1:{PORT}/editor/{quote(PAGE)}'
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    print(f'Editor at {url}   (Ctrl-C to stop)')
    if '--no-browser' not in sys.argv:
        threading.Timer(.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        with BG['lock']:
            if BG['ep']:                  # stopped with the editor; it starts again (cached shots kept) next time
                BG['order'].insert(0, BG['ep'])
                bg_stop()
                BG['ep'] = None
            bg_save()
