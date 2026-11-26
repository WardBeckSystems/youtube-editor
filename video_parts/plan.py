# video.py, stage 5 of 7: the edit decision list: cue words, place, plan_episode and the b-roll track.
# Not a module of its own: video.py runs this file in its own namespace, after the stages before it, so it uses
# video.py's imports and settings as they are and everything it defines is video.<name> (see video.py, 'the stages').

# ---------------------------------------------------------------- the edit decision list
# Each beat's pictures cut in on the word that names them: "M402A" in the voice, the M402A on screen. A picture whose caption
# or file name has a model code (M402A, R2K), a call sign or acronym (CKEY, CBC), a name (Ampex) or a year the beat speaks
# is cued to the first time the voice says it; the rest share the time between cues. Your edits (edits.json, from the editor)
# can fix a shot's length (hold), its cue word, and its keyframes.

LEAD = 0.6             # the voice starts this far into its beat
PRE_CUT = 0.3          # cut this far ahead of the word, so the picture is there when it is said
TAIL = 1.6             # a beat holds this long past its voice
CUT_MIN_BASE = {'lift': 6.0, 'xfade': 5.5, 'triple': 5.5, 'card': 3.5, 'face': 6.0, 'figure': 6.0}     # by move, at CUT_MIN_PIC_BASE
CUT_MIN_PIC_BASE = 4.0
CUT_MIN, CUT_MIN_PIC = dict(CUT_MIN_BASE), CUT_MIN_PIC_BASE
NOT_NAMES = set("""The This That These Those From With Front Panel Schematic Drawing Page Photo Img Module Modules Series Console
    Consoles Systems Inside Archived Promo Brochure Circuit Description Manual Issue Drawn Checked Sheet Cover Model Unit
    Card Cards And For Its Our Your Their When What Where Who How Why Then Here There Before After Every Each One Two Three Four
    Five Six Seven Eight Nine Ten Picture Detail Rear Side Top View Close Data Spec Information Block Diagram Layout Outline
    Functional Wiring Price List New Old First Second Third Last Doc Pdf Jpg Png Assembly Amplifier Amplifiers Equalizer Filter
    Power Supply Supplies Meter Meters Board Boards Rack Frame Studio Studios Radio Television Broadcast Broadcaster Canadian
    Canada Electronics Magazine Press Advertisement Image Photos Pictures""".split())
STOP_CAPS = {'AD', 'DOC', 'IMG', 'DRN', 'ISS', 'CKD', 'ENG', 'PDF', 'JPG', 'PNG', 'PHOTO', 'PROMO', 'TOC', 'DSC', 'VU'}
_NOT_NAMES, _STOP_CAPS = frozenset(NOT_NAMES), frozenset(STOP_CAPS)       # the generic ones; a project's style adds its own
CODE = re.compile(r"^[A-Z]{1,3}-?\d{2,5}[A-Z]{0,3}$")


def use_heuristics(st):
    """How a project's file names read (style.json "heuristics"): which are drawings and wide subjects, and the words that
    are never names or call signs (not_names_extra, stop_caps_extra: added to the generic ones)."""
    global DRAWING, CONSOLE, NOT_NAMES, STOP_CAPS
    h = st.get('heuristics') if isinstance(st, dict) else None
    h = h if isinstance(h, dict) else {}
    if 'drawing' in h:
        DRAWING = re.compile(h['drawing'], re.I) if h['drawing'] else None
    if 'console' in h:
        CONSOLE = re.compile(h['console'], re.I) if h['console'] else None
    NOT_NAMES = set(_NOT_NAMES) | set(h.get('not_names_extra') or ())
    STOP_CAPS = set(_STOP_CAPS) | set(h.get('stop_caps_extra') or ())


try:                          # the project's own, from the start (an episode's style.json overrides come with use_style)
    import style as _style
    use_heuristics(_style.load())
except (OSError, ValueError):
    pass


def tokens(text):
    """(word, start char) of the words in a text."""
    return [(re.sub(r"['’]s?$", '', m.group(0)), m.start()) for m in re.finditer(r"[A-Za-z0-9][A-Za-z0-9'’-]*", text)]


_META = None


def meta_names(src):
    """The archive catalogue's names for a file: its model, and the name it was first filed under."""
    global _META
    if _META is None:
        _META = {}
        try:
            text = open(P.full('_catalog', 'catalog.js'), encoding='utf-8').read()
            for f in json.loads(text[text.index('=') + 1:].strip().rstrip(';'))['files']:
                _META[f['p']] = ' '.join(x for x in (f.get('m') if f.get('m') not in ('AD', None) else '',
                                                     os.path.splitext(os.path.basename(f.get('o') or ''))[0]) if x)
        except (OSError, ValueError, KeyError):
            pass
    return _META.get(P.rel(src), '')


def cue_terms(s):
    """What a shot is of, strongest first: model codes, acronyms and call signs, names, years; from its caption, its file's
    name and the catalogue's names for it."""
    caption = re.sub(r"\b\d{4}\|-?\d+", '', ' '.join([s.get('caption') or '', s.get('title') or '']))   # not the filed year
    files = [p for p in (s.get('srcs') or [s.get('src') or '']) if p]
    text = ' '.join([caption] + [os.path.splitext(os.path.basename(p))[0].replace('_', ' ') for p in files] +
                    [meta_names(p).replace('_', ' ') for p in files])
    codes, caps, names, years = [], [], [], []
    for w, _ in tokens(text):
        if CODE.match(w) and not re.match(r"^(IMG|DSC|P)\d", w):
            codes.append(w)
        elif re.fullmatch(r"(19|20)\d\d", w):
            if re.search(rf"(?<![\d-]){w}(?![\d|-])", caption):   # a year the caption itself speaks of, not a file's date
                years.append(w)
        elif w.isupper() and len(w) >= 3 and w not in STOP_CAPS and not w.isdigit():
            caps.append(w)
        elif w[:1].isupper() and w[1:].islower() and len(w) >= 4 and w not in NOT_NAMES:
            names.append(w)
    return [t for group in (codes, caps, names, years) for t in dict.fromkeys(group)]


def base_code(w):
    return re.sub(r"[A-Z]+$", "", w) if CODE.match(w) else w


def find_all(terms, words):
    """Every word of the beat that names the shot."""
    return [k for k, (w, _) in enumerate(words)
            if any(w == t or (CODE.match(t) and CODE.match(w) and base_code(w) == base_code(t)) for t in terms)]


def find_cue(terms, words):
    """Index of the first word of the beat that says one of the terms (the strongest term said wins), or None."""
    for t in terms:
        for k, (w, _) in enumerate(words):
            if w == t or (CODE.match(t) and CODE.match(w) and base_code(w) == base_code(t)):
                return k
    return None


def spread(body, at, end):
    """The pictures in the order the voice names them; each one not named goes where the voice leaves the most time per shot."""
    cued = sorted((s for s in body if s['cue'] is not None), key=lambda s: s['cue'])
    groups, starts = [[]] + [[s] for s in cued], [0.0] + [at(s) for s in cued]
    ends = starts[1:] + [max(end, starts[-1])]
    for s in body:
        if s['cue'] is None:
            g = max(range(len(groups)), key=lambda i: ((ends[i] - starts[i]) / (len(groups[i]) + 1), -i))
            groups[g].append(s)
    return [s for g in groups for s in g]


def place(items, words, text_len, voice_len, total):
    """Lengths for a beat's shots, and the beat's length. items: dicts with min, cue (word index or None), hold (fixed length)."""
    n = len(items)
    if not n:
        return [], total
    at = lambda k: LEAD + voice_len * words[k][1] / max(1, text_len) - PRE_CUT
    starts = [None] * n
    starts[0] = 0.0
    for i in range(1, n):
        if items[i]['cue'] is not None and items[i]['cue'] < len(words):
            starts[i] = max(0.0, at(items[i]['cue']))
    # shots with no cue share the time between their neighbours' cuts
    anchors = [i for i in range(n) if starts[i] is not None] + [n]
    for a, b in zip(anchors, anchors[1:]):
        end = total if b == n else starts[b]
        for k, i in enumerate(range(a + 1, b), 1):
            starts[i] = starts[a] + (max(end, starts[a]) - starts[a]) * k / (b - a)
    lens = [it['hold'] or it['min'] for it in items]
    for _ in range(2):
        for i in range(1, n):                 # no shot shorter than its minimum, a held shot exactly its length
            starts[i] = starts[i - 1] + lens[i - 1] if items[i - 1]['hold'] else max(starts[i], starts[i - 1] + lens[i - 1])
        total = max(total, starts[-1] + lens[-1])
        for i in range(n - 1, 0, -1):         # and back from the end, so the last shots are not crushed
            nxt = starts[i + 1] if i + 1 < n else total
            if not items[i]['hold'] and not items[i - 1]['hold']:
                starts[i] = max(starts[i - 1] + lens[i - 1], min(starts[i], nxt - lens[i]))
    f = [int(round(t * FPS)) for t in starts] + [int(round(total * FPS))]
    return [(b - a) / FPS for a, b in zip(f, f[1:])], f[-1] / FPS


def ident(s):
    """A shot's name in edits.json: what it shows (what it first showed, when you swapped its picture)."""
    if s.get('ident'):
        return s['ident']
    if s['kind'] == 'card':
        return 'card:' + (s.get('title') or '')
    if s.get('srcs'):
        return s['kind'] + ':' + ' | '.join(P.rel(p) for p in s['srcs'])
    return P.rel(s['src'])


def boxes_for(src, cache, memo, turn=0):
    """The picture's fitted box and its ink box on the 16:9 canvas, as fractions: what the editor draws its keyframes on."""
    k = key_of(src, os.path.getmtime(src), *([turn] if turn else []))
    if k not in memo:
        st = still(src, cache, turn)
        w, h = size_of(st)
        sc = min(CW * .94 / w, CH * .94 / h)
        fw, fh = w * sc, h * sc
        ox, oy = (CW - fw) / 2, (CH - fh) / 2
        ix, iy, iw, ih = ink_box(st, w, h)
        thumb = os.path.join(cache, f'thumb-{k}.jpg')
        run(['convert', st + '[0]', '-auto-orient', '-flatten', '-thumbnail', '480x480', '-quality', '82', thumb])
        memo[k] = dict(view=P.rel(st), thumb=P.rel(thumb), pic=[ox / CW, oy / CH, fw / CW, fh / CH],
                       ink=[(ox + ix * fw) / CW, (oy + iy * fh) / CH, iw * fw / CW, ih * fh / CH])
    if 'faces' not in memo[k]:
        memo[k]['faces'] = faces_in(P.full(memo[k]['view']))
    if memo[k].get('figure_v') != 2:            # (bump when figure_in changes)
        memo[k].update(figure=figure_in(P.full(memo[k]['view'])), figure_v=2)
    return memo[k]


SHOT_KEY_SKIP = {'beat', 'cue', 'hold', 'pinned', 'ident', 'added', 'start', 'id', 'frame', 'frames', 'cache', 'auto', 'traceable', 'transition',
                 'effect', 'named'}


def tc(t, hour=1):
    f = int(round(t * FPS)) + hour * 3600 * FPS
    return f'{f // (3600 * FPS):02d}:{f // (60 * FPS) % 60:02d}:{f // FPS % 60:02d}:{f % FPS:02d}'


def plan_episode(ep_dir, slides, beats, log=print):
    """Voice each beat, cue its shots to the words, time and move every shot. Writes voice.wav, edl.json and episode.edl.
    Returns the events: the slides in cut order, with move, keys, dur, start and the shot file each renders to."""
    vdir, vo_dir = os.path.join(ep_dir, 'video'), os.path.join(ep_dir, 'vo')
    shots_dir, cache = os.path.join(vdir, 'shots'), os.path.join(vdir, 'cache')
    for d in (shots_dir, cache, vo_dir):
        os.makedirs(d, exist_ok=True)
    chunks, voice_lens = [], []
    for n, (title, text) in enumerate(beats, 1):
        with open(os.path.join(vo_dir, f'{n:02d} - {re.sub(r"[^A-Za-z0-9 ,.-]", "-", title)[:60]}.txt'), 'w') as f:
            f.write(spoken(text) + '\n')
        c = voice_chunk(text, vo_dir, n)
        chunks.append(c)
        voice_lens.append(wav_seconds(c) if c else len(spoken(text).split()) / 2.5)

    memo_f = os.path.join(cache, 'boxes.json')
    try:
        memo = {k: dict(v, **{f: P.rel(P.full(v[f])) for f in ('view', 'thumb') if v.get(f)})   # names as paths.py writes them
                for k, v in json.load(open(memo_f)).items() if os.path.exists(P.full(v.get('thumb', '-')))}
    except (OSError, ValueError):
        memo = {}
    brolls = [s for s in slides if s['kind'] == 'broll']      # V2: stack-ups that run behind the pictures
    slides = [s for s in slides if s['kind'] != 'broll']
    events, beat_info, t0, shown, dropped, last = [], [], 0.0, {}, [], None
    for n, (title, text) in enumerate(beats, 1):
        mine = [dict(s) for s in slides if s['beat'] == n]
        said_text = spoken(text)
        words = tokens(said_text)
        for s in mine:      # the words that name it (the editor marks those shots), and its cut
            s['named'] = [] if s['kind'] == 'card' else find_all(cue_terms(s), words)
        for s in mine:      # your cue (a word number; -1 for none) or the first word that names the shot
            s['cue'] = (None if s['cue'] < 0 else s['cue']) if isinstance(s.get('cue'), int) else \
                None if s['kind'] == 'card' else find_cue(cue_terms(s), words)
        # the beat's cards open it (the closing card stays last); the pictures between come in the order the voice names
        # them, unless you set the order in the editor
        lead = next((i for i, s in enumerate(mine) if s['kind'] != 'card'), len(mine))
        tail = next((i for i in range(len(mine), lead, -1) if mine[i - 1]['kind'] != 'card'), lead)
        body = mine[lead:tail]
        if not any(s.get('pinned') for s in body):
            at = lambda s: LEAD + voice_lens[n - 1] * words[s['cue']][1] / max(1, len(said_text))
            body = spread(body, at, voice_lens[n - 1] + TAIL)
        mine = mine[:lead] + body + mine[tail:]
        # each picture's move; a picture comes back in the episode only with a move it has not had (else it is left out,
        # unless you placed it). People in a photo: start on them, then pull out. No move twice running: it mixes them up.
        keep = []
        for s in mine:
            up = upright(s.get('src'))
            if s.get('turn') and s['kind'] == 'pic':
                up = ((up[0] + s['turn']) % 360, up[1])
            s['_up'] = up
            s['traceable'] = bool(s.get('trace')) and not up[0]
            if up[0]:
                s['trace'] = None    # the tracer drew the sheet as filed, not as it stands
            if s['kind'] in ('card', 'xfade', 'triple'):
                s['move'] = s['kind']
                for p in s.get('srcs') or []:
                    shown.setdefault(p, set()).add(s['kind'])
                keep.append(s)
                continue
            used = shown.setdefault(s['src'], set())
            if s.get('effect') == 'lift' and s.get('trace'):
                s['move'] = 'lift'                 # you asked for the schematic overlay
                used.add('lift')
                keep.append(s)
                continue
            if s.get('effect') == 'none':
                s['trace'] = None
            if s.get('keys'):
                s['trace'] = None
                s['move'] = 'yours'
                keep.append(s)
                continue
            pick = int(hashlib.sha1(s['src'].encode()).hexdigest()[:8], 16)
            cyc = list(moves_for(s['src'], up))
            cyc = cyc[pick % len(cyc):] + cyc[:pick % len(cyc)]
            fr = boxes_for(s['src'], cache, memo, s.get('turn'))
            opts = (['lift'] if s.get('trace') else []) + (['face'] if face_keys(fr) else []) + \
                (['figure'] if figure_keys(fr) else []) + cyc
            move = next((m for m in opts if m not in used and m != last), None) or next((m for m in opts if m not in used), None)
            if move is None and not (s.get('pinned') or s.get('added')):
                dropped.append(P.rel(s['src']))
                continue
            s['move'] = move or opts[0]
            if s['move'] != 'lift':
                s['trace'] = None
            used.add(s['move'])
            last = s['move']
            keep.append(s)
        mine = keep
        items = [dict(min=CUT_MIN.get(s['move'], CUT_MIN_PIC), cue=s['cue'], hold=s.get('hold')) for s in mine]
        durs, total = place(items, words, len(said_text), voice_lens[n - 1], voice_lens[n - 1] + TAIL)
        beat_info.append(dict(n=n, title=title, text=text, start=round(t0, 3), dur=total, voice=round(voice_lens[n - 1], 3), lead=LEAD,
                              words=[dict(w=w, t=round(LEAD + voice_lens[n - 1] * c / max(1, len(said_text)), 3)) for w, c in words]))
        for s, dur in zip(mine, durs):
            move, up = s.pop('move'), s.pop('_up')
            pic = s.get('under') if s['kind'] == 'card' else s.get('src')
            frame = boxes_for(pic, cache, memo, s.get('turn') if s['kind'] in ('pic', 'card') else 0) if pic else None
            seen = dur + HANDLE
            if s.get('keys'):
                keys = s['keys']
            elif move in ('face', 'figure'):
                keys = face_keys(frame) if move == 'face' else figure_keys(frame)
                m = min(keys[0][3], FACE_RATE * (1 - keys[1][0]) * seen)     # no faster than FACE_RATE
                keys = [[t, u, v, m] for t, u, v, _ in keys[:2]] + keys[2:]
            else:
                keys = gentle(MOVES.get(move, []), seen) if MOVES.get(move) else []
            ev = dict(s, move=move, keys=[list(q) for q in keys], dur=dur, start=round(t0, 3), id=ident(s), cache=cache, _up=up)
            if s['kind'] == 'card':
                ev['layers'] = 'moving picture, still type'     # how a card is made (part of its shot's cache key)
            if frame:
                ev['frame'] = frame
            if s.get('srcs'):
                ev['frames'] = [boxes_for(p, cache, memo) for p in s['srcs']]
            events.append(ev)
            t0 += dur
    track = lay_broll(events, brolls, shots_dir, cache)
    # every shot runs a handle into the next and dissolves into it; the first fades in from black, the last out to it
    for i, ev in enumerate(events):
        ev.update(handle=HANDLE if i < len(events) - 1 else 0, fade_in=i == 0, fade_out=i == len(events) - 1)
        up = ev.pop('_up')
        src_t = os.path.getmtime(ev['src']) if ev.get('src') else 0
        under_t = os.path.getmtime(ev['under']) if ev.get('under') else 0
        k = key_of({x: v for x, v in ev.items() if x not in SHOT_KEY_SKIP}, src_t, under_t, *([up] if any(up) else []))
        ev['out'] = os.path.join(shots_dir, f'{i + 1:03d}-{k}.mp4')
    if dropped:
        log(f'  left out {len(dropped)} repeats that had no new move: ' + '; '.join(os.path.basename(p) for p in dropped[:6]) +
            (' …' if len(dropped) > 6 else ''))
    json.dump(memo, open(memo_f, 'w'))

    beat_audio(chunks, [b['dur'] for b in beat_info], os.path.join(vdir, 'voice.wav'))
    write_edl(ep_dir, events, beat_info, t0, track)
    cued = sum(1 for e in events if e.get('cue') is not None)
    log(f'  planned {len(events)} shots, {int(t0 // 60)}:{int(t0 % 60):02d}; {cued} cut on the word that names them')
    return events


BROLL_RUN = 5          # a b-roll stack-up runs behind this many shots


def lay_broll(events, brolls, shots_dir, cache):
    """V2: each chapter's shots in runs of BROLL_RUN, a b-roll stack-up of the chapter (else one left over) behind each run.
    The pictures in the run are laid over it (their 'broll': the clip and how far into it they start). Returns the track."""
    mine = {}
    for b in brolls:
        mine.setdefault(b['beat'], []).append(b)
    spare = [b for b in brolls]
    track = []
    for n in sorted({e['beat'] for e in events}):
        shots = [e for e in events if e['beat'] == n]
        for r in range(0, len(shots), BROLL_RUN):
            run_ = shots[r:r + BROLL_RUN]
            if not any(e['kind'] == 'pic' for e in run_):
                continue
            b = next((x for x in mine.get(n, []) if x in spare), None) or next((x for x in spare if x['beat'] > n), None)
            if b is None:
                continue
            spare.remove(b)
            start = run_[0]['start']
            dur = round(sum(e['dur'] for e in run_) + HANDLE, 3)
            k = key_of('broll', [P.rel(p) for p in b['srcs']], b.get('layout'), dur, BROLL_FPS, BROLL_DIM)
            seg = dict(b, id=ident(b), beat=n, start=round(start, 3), dur=dur, out=os.path.join(shots_dir, f'broll-{k}.mp4'), cache=cache)
            track.append(seg)
            for e in run_:
                if e['kind'] == 'pic':
                    e['broll'] = dict(out=seg['out'], off=round(e['start'] - start, 3))
    return track
