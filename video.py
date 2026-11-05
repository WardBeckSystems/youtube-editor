"""Render an episode's slides into slow shots, voice the script, and stitch the episode together.

Shots (one per slide, cached by what they are made of, so only new or changed slides are rendered):
  card   a typed title card on paper, slow push in
  push   / pull   a slow zoom in or out on the picture, drifting toward a focal point
  pan_v  a page taller than the screen: fill the width, travel top to bottom
  pan_h  a strip wider than the screen: fill the height, travel left to right
  lift   a drawing the archive has traced: the scan dims and the traced CAD line work lifts off it, with its shadow
Each shot fades in and out of black, carries a small caption, and has no sound (they are clean b-roll as well).

Voice-over (one chunk per beat): vo/recorded/NN.wav if you recorded it, else a scratch voice: the voice_synth worker
over the bus when APK_VOICE_BUS names a broker (voice_bus.py), else Piper (.tts/),
else silence timed at 150 words a minute. Each beat's shots cut on the words that name them (plan_episode), written out as
an edit decision list (edl.json for editor.py, episode.edl for an NLE); stitched: shots back to back, the voice under them.
"""
import hashlib, json, math, os, re, shutil, subprocess, time, wave
from multiprocessing import Pool

W, H, FPS = 1920, 1080, 30
RENDER_FPS = 200            # moves are rendered at this rate, then blended down to FPS (smooth motion, natural blur)
BLUR = 7                    # render frames blended into each output frame (7/200 s, about a 360-degree shutter at 30)
CW, CH = 3840, 2160          # canvas the moves are cut from (2x, so slow zooms stay smooth)
# the look, the pace and the camera come from the style guide (<project>/style.json; use_style applies an episode's own)
PAPER, INK, ACCENT = '#f3efe4', '#1c1c1c', '#b0412e'
FONT = '/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf'
FONT_R = '/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf'
TITLE_SIZE, CAPTION_SIZE, CARD_DARKEN = 150, 26, 38
FADE = 1.5                   # the episode fades in from black and out to it
HANDLE = 2.0                 # each shot runs this far into the next, and they dissolve slowly one into the other
PAN_RATE, ZOOM_RATE = 0.06, 0.08   # the camera's top speed: 6% of the picture a second across, zoom 0.08 a second
FACE_RATE = 0.3                    # pulling out from the people in a photo: at most this much zoom a second
SPAN = 0.5                         # no move travels more than half the page, or zooms more than this
VERSION = 5                  # bump to render every shot again
import paths as P
import voice_bus
HERE = P.EDITOR       # youtube-editor/: with the voices (.tts) and face models (.models)
ARCHIVE = P.ARCHIVE   # the media library
TTS = os.environ.get('APK_TTS_DIR') or os.path.join(HERE, '.tts')    # Piper and its voices, for a voice made here
PIPER = os.path.join(TTS, 'bin', 'piper')
VOICE = os.path.join(TTS, 'voices', 'en_GB-cori-high.onnx')   # British female (Piper 'Cori', high quality)
READER = os.path.join(TTS, 'voices', 'en_US-ryan-high.onnx')  # «quoted documents», read in a second voice
TTS_RATE = 22050
LENGTH_SCALE, SENTENCE_SILENCE = 1.0, 0.35   # the voice's pace: how drawn out its words are, and the pause between sentences


def use_style(st):
    """Take the look, pace, camera and voices from a style guide (style.load())."""
    global PAPER, INK, ACCENT, FONT, FONT_R, TITLE_SIZE, CAPTION_SIZE, CARD_DARKEN, FADE, HANDLE, PAN_RATE, ZOOM_RATE, FACE_RATE, SPAN
    global ZMAX, ZMIN, PANEL_BG, CUT_MIN_PIC, VOICE, READER, LEAD, TAIL, LENGTH_SCALE, SENTENCE_SILENCE
    use_heuristics(st)
    lk, pc, cam, vc = st.get('look', {}), st.get('pace', {}), st.get('camera', {}), st.get('voice', {})
    PAPER, INK, ACCENT = lk.get('paper', PAPER), lk.get('ink', INK), lk.get('accent', ACCENT)
    FONT, FONT_R = lk.get('font', FONT), lk.get('font_regular', FONT_R)
    TITLE_SIZE, CAPTION_SIZE, CARD_DARKEN = lk.get('title_size', TITLE_SIZE), lk.get('caption_size', CAPTION_SIZE), lk.get('card_darken', CARD_DARKEN)
    PANEL_BG = '0x' + lk.get('panel_ground', '#' + PANEL_BG[2:]).lstrip('#')
    FADE, HANDLE = pc.get('fade', FADE), pc.get('dissolve', HANDLE)
    CUT_MIN_PIC = pc.get('min_shot', CUT_MIN_PIC)
    for k, v in CUT_MIN_BASE.items():          # the other moves' least lengths keep in step with the shortest picture
        CUT_MIN[k] = v * CUT_MIN_PIC / CUT_MIN_PIC_BASE
    CUT_MIN['card'] = pc.get('card', CUT_MIN['card'])
    LEAD, TAIL = pc.get('lead', LEAD), pc.get('tail', TAIL)
    LENGTH_SCALE, SENTENCE_SILENCE = vc.get('length_scale', LENGTH_SCALE), vc.get('sentence_silence', SENTENCE_SILENCE)
    PAN_RATE, ZOOM_RATE, SPAN = cam.get('pan_rate', PAN_RATE), cam.get('zoom_rate', ZOOM_RATE), cam.get('max_span', SPAN)
    FACE_RATE, ZMAX, ZMIN = cam.get('people_rate', FACE_RATE), cam.get('zoom_max', ZMAX), cam.get('zoom_min', ZMIN)
    for name, key in (('VOICE', 'narrator'), ('READER', 'reader')):
        if vc.get(key):
            globals()[name] = os.path.join(TTS, 'voices', vc[key] + '.onnx')


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(' '.join(map(str, cmd[:6])) + ' …\n' + r.stderr[-1500:])
    return r.stdout


def key_of(*parts):
    return hashlib.sha1(json.dumps([VERSION, *parts], default=str).encode()).hexdigest()[:16]


def size_of(path):
    w, h = run(['identify', '-format', '%w %h', path + '[0]']).split()[:2]
    return int(w), int(h)


# ---------------------------------------------------------------- pictures to canvases

def _rotations():
    """The archive's turns (_catalog/rotation.js, make_rotation.py): {library path: degrees counter-clockwise},
    with your corrections (timelines/data/rotation_overrides.json) winning, as they do there."""
    turns = {}
    try:
        text = open(P.full('_catalog', 'rotation.js'), encoding='utf-8').read()
        turns = json.loads(text.split('=', 1)[1].strip().rstrip(';'))
    except (OSError, ValueError, IndexError):
        pass
    try:
        turns.update({k: int(v) % 360 for k, v in json.load(open(P.full('timelines', 'data', 'rotation_overrides.json'))).items()})
    except (OSError, ValueError):
        pass
    return turns


ROTATE = _rotations()


def upright(src):
    """How a picture is turned to stand upright: (degrees counter-clockwise from the archive, its camera orientation tag)."""
    if not src:
        return 0, ''
    turn = ROTATE.get(P.rel(src).replace(os.sep, '/'), 0)
    if src.lower().endswith('.pdf'):
        return turn, ''
    try:
        tag = run(['identify', '-format', '%[orientation]', src + '[0]']).strip()
    except RuntimeError:
        tag = ''
    return turn, '' if tag in ('', 'Undefined', 'TopLeft') else tag


def still(src, cache, extra=0):
    """A raster still for any picked file (PDFs: their first page), standing upright; extra: your turn for this shot
    (degrees counter-clockwise), on top of the archive's."""
    turn, tag = upright(src)
    turn = (turn + (extra or 0)) % 360
    if src.lower().endswith('.pdf'):
        out = os.path.join(cache, 'pdf-' + key_of(src, os.path.getmtime(src)) + '.png')
        if not os.path.exists(out):
            run(['pdftoppm', '-png', '-r', '110', '-f', '1', '-l', '1', '-singlefile', src, out[:-4]])
        src = out
    if not turn and not tag:
        return src
    out = os.path.join(cache, 'up-' + key_of(src, os.path.getmtime(src), turn) + '.png')
    if not os.path.exists(out):
        run(['convert', src + '[0]', '-auto-orient', '-rotate', str(-turn), '+repage', out])
    return out


def canvas(src, out, fit=.94, matte=None):
    """The picture fitted on a blurred, darkened copy of itself, 3840x2160. Returns the fitted box.
    matte: also write where the picture is (white on black), to lay it over the b-roll behind it."""
    w, h = size_of(src)
    s = min(CW * fit / w, CH * fit / h)
    fw, fh = int(w * s), int(h * s)
    ox, oy = (CW - fw) // 2, (CH - fh) // 2
    ink = ink_box(src, w, h)
    run(['convert', src + '[0]', '-auto-orient', '-flatten',
         '(', '+clone', '-resize', f'{CW}x{CH}^', '-gravity', 'center', '-extent', f'{CW}x{CH}', '-blur', '0x45', '-modulate', '45,60', ')',
         '(', '-clone', '0', '-resize', f'{fw}x{fh}!', ')', '-delete', '0',
         '-gravity', 'northwest', '-geometry', f'+{ox}+{oy}', '-composite', '-strip', out])
    if matte:
        run(['convert', '-size', f'{CW}x{CH}', 'xc:black', '-fill', 'white', '-draw', f'rectangle {ox},{oy} {ox + fw - 1},{oy + fh - 1}',
             '-colorspace', 'gray', '-strip', matte])
    ix, iy, iw, ih = ink
    return ox, oy, fw, fh, w / h, ox + ix * fw, oy + iy * fh, iw * fw, ih * fh


def ink_box(src, w, h, n=96):
    """Where the content is on the picture, as fractions (x, y, w, h): the camera works there, not on bare paper.
    Ink is a mark darker than the paper around it; solid dark bands (scanner edges, a dark background) are not ink.
    The box holds the middle 92% of the ink, so a stray speck does not stretch it."""
    try:
        pgm = subprocess.run(['convert', src + '[0]', '-auto-orient', '-flatten', '-colorspace', 'gray',
                              '-resize', f'{n}x{n}!', 'pgm:-'], capture_output=True, check=True).stdout
        head = pgm.split(b'\n', 3)
        px = head[3][:n * n]
        rows = [px[r * n:(r + 1) * n] for r in range(n)]
        paper = sorted(px)[int(len(px) * .75)]           # the light that most of the sheet is
        dark = lambda v: v < paper - 38
        band_c = {c for c in range(n) if sum(dark(rows[r][c]) for r in range(n)) > .7 * n}
        band_r = {r for r in range(n) if sum(dark(rows[r][c]) for c in range(n)) > .7 * n}
        xs, ys = [], []
        for r in range(n):
            if r in band_r:
                continue
            for c in range(n):
                if c not in band_c and dark(rows[r][c]):
                    xs.append(c); ys.append(r)
        if len(xs) < 12 or paper < 90:                   # no clear ink, or not a light sheet (a photo): all of it
            return 0, 0, 1, 1
        xs.sort(); ys.sort()
        q = lambda v, f: v[min(len(v) - 1, int(len(v) * f))]
        x0, x1, y0, y1 = q(xs, .04) / n, (q(xs, .96) + 1) / n, q(ys, .04) / n, (q(ys, .96) + 1) / n
        pad = .03
        x0, y0, x1, y1 = max(0, x0 - pad), max(0, y0 - pad), min(1, x1 + pad), min(1, y1 + pad)
        if (x1 - x0) * (y1 - y0) < .02:
            return 0, 0, 1, 1
        return x0, y0, x1 - x0, y1 - y0
    except (subprocess.CalledProcessError, IndexError, ValueError):
        return 0, 0, 1, 1


def caption_png(text, out):
    """Lower-left caption on transparent 1920x1080."""
    run(['convert', '-size', f'{W}x{H}', 'xc:none', '-font', FONT_R, '-pointsize', str(CAPTION_SIZE),
         '-fill', '#000000a0', '-draw', f'rectangle 0,{H - 70},{W},{H}',
         '-fill', '#f3efe4', '-gravity', 'southwest', '-annotate', '+48+22', im_text(text[:120]), out])


def im_text(t):
    """Text ImageMagick prints as written: % is its escape, a leading @ would read a file, and empty text is an error."""
    t = (t or ' ').replace('%', '%%')
    return ' ' + t if t.startswith('@') else t


def card_png(top, title, sub, out, under=None):
    """A typed title card, in two layers: out, the ground the camera moves over (a picture from the chapter, darkened, or
    paper), and out-type.png, what stands still on it (the type, and over a picture the shade deepest behind the type)."""
    if under:
        ground = ['convert', under + '[0]', '-auto-orient', '-flatten', '-colorspace', 'sRGB', '-type', 'TrueColor', '-resize', f'{CW}x{CH}^',
                  '-gravity', 'center', '-extent', f'{CW}x{CH}', '-fill', 'black', '-colorize', str(CARD_DARKEN),   # darkened evenly (-modulate turns paper's faint tint purple)
                  '-type', 'TrueColor', out]
        shade = ['(', '-size', f'{CH}x{CW}', 'gradient:rgba(0,0,0,0.9)-rgba(0,0,0,0.12)', '-rotate', '-90', ')', '-compose', 'over', '-composite']
        top_c, ink, sub_c = '#d8d0bf', PAPER, '#d8d0bf'
    else:
        ground = ['convert', '-size', f'{CW}x{CH}', f'xc:{PAPER}', '-attenuate', '.25', '+noise', 'Gaussian', '-blur', '0x1', out]
        shade = []
        top_c, ink, sub_c = '#6d6a63', INK, '#6d6a63'
    run(ground)
    sub_layer = ['(', '-size', '3200x', '-background', 'none', '-fill', sub_c, '-font', FONT_R, '-pointsize', '72',
                 f'caption:{im_text(sub)}', ')', '-gravity', 'southwest', '-geometry', '+300+360', '-composite'] if (sub or '').strip() else []
    run(['convert', '-size', f'{CW}x{CH}', 'xc:none', *shade, '-compose', 'over',
         '-fill', top_c, '-font', FONT_R, '-pointsize', '64', '-gravity', 'northwest', '-annotate', '+300+360', im_text(top.upper()),
         '(', '-size', '3200x', '-background', 'none', '-fill', ink, '-font', FONT, '-pointsize', str(TITLE_SIZE), f'caption:{im_text(title)}', ')',
         '-gravity', 'northwest', '-geometry', '+300+560', '-composite', *sub_layer,
         '-fill', ACCENT, '-draw', 'rectangle 300,500 900,512', out[:-4] + '-type.png'])


def trace_layers(trace_svg, box, cache, k):
    """The traced line work and its shadow, placed over the scan's fitted box, on 1920x1080 transparent canvases."""
    ox, oy, fw, fh = [v / 2 for v in box[:4]]
    fg, sh = os.path.join(cache, f'{k}-fg.png'), os.path.join(cache, f'{k}-sh.png')
    if not os.path.exists(fg):
        # the tracer's centre lines (one-pixel skeleton of the ink, walked and simplified), drawn as pen strokes: clean CAD line work
        with open(trace_svg, encoding='utf-8') as f:
            svg = f.read()
        lines = re.findall(r'<path class="cl-[a-z]+" d="[^"]+"', svg)
        pen = os.path.join(cache, f'{k}-trace.svg')
        with open(pen, 'w', encoding='utf-8') as f:
            f.write(svg[:svg.index('>') + 1] + '<g fill="none" stroke="#d6ecff" stroke-width="3.2" stroke-linecap="round" '
                    'stroke-linejoin="round">' + ''.join(l + '/>' for l in lines) + '</g></svg>')
        run(['convert', '-background', 'none', '-density', '150', pen, '-resize', f'{int(fw)}x{int(fh)}!',
             '(', '-size', f'{W}x{H}', 'xc:none', ')', '+swap',
             '-gravity', 'northwest', '-geometry', f'+{int(ox)}+{int(oy)}', '-composite', fg])
        run(['convert', fg, '-fill', 'black', '-colorize', '100', '-channel', 'A', '-evaluate', 'multiply', '.55', '+channel',
             '-blur', '0x9', sh])
    return fg, sh


# ---------------------------------------------------------------- moves

# How a move speeds up and slows down between its keyframes (the shot's 'ease', set in the editor):
# smooth starts and ends gently, linear keeps one speed, in starts slow, out ends slow.
EASES = {
    'smooth': '(0.5-0.5*cos(PI*{q}))',
    'linear': '({q})',
    'in':     '(({q})*({q}))',
    'out':    '(1-(1-({q}))*(1-({q})))',
}


def ease(p, kind='smooth'):
    return EASES.get(kind, EASES['smooth']).format(q=f'min(1,max(0,{p}))')


# A move is a list of keyframes (t, u, v, m): at time t (0..1) the camera centres on (u, v) of the picture
# (0..1 across and down) with zoom mix m: 0 shows the whole picture, 1 fills the screen with it, above 1 goes into detail.
MOVES = {
    'push':      [(0, .5, .45, 0), (1, .5, .45, .35)],
    'pull':      [(0, .5, .5, .35), (1, .5, .5, 0)],
    'pan_r':     [(0, .1, .5, 1), (1, .9, .5, 1)],
    'pan_l':     [(0, .9, .5, 1), (1, .1, .5, 1)],
    'tilt_d':    [(0, .5, .1, 1), (1, .5, .6, 1)],
    'sweep':     [(0, .12, .12, 1.15), (1, .88, .88, 1.15)],
    'sweep_up':  [(0, .12, .88, 1.15), (1, .88, .12, 1.15)],
    'scroll':    [(0, .5, .12, 1), (1, .5, .62, 1)],          # a page of text: the width of it, from the top down
    'dive':      [(0, .5, .5, 0), (.35, .5, .5, 0.15), (1, .62, .4, 1.6)],
    'dive_b':    [(0, .5, .5, 0), (.35, .5, .5, 0.15), (1, .35, .68, 1.6)],
    'reveal':    [(0, .4, .35, 1.7), (.3, .45, .4, 1.55), (1, .5, .5, 0)],
    'reveal_b':  [(0, .7, .7, 1.7), (.3, .65, .65, 1.55), (1, .5, .5, 0)],
    'console_in': [(0, .5, .5, 0), (1, .5, .5, 1.1)],        # a console: start wide, go slowly toward its centre
    # settle on a detail: the camera rests there, hardly drifting, then moves on (each stretch eases in and out, so it
    # comes to rest at every keyframe)
    'settle':    [(0, .3, .32, 1.5), (.45, .33, .35, 1.55), (1, .64, .6, 1.45)],      # a detail, then across to another
    'settle_b':  [(0, .7, .66, 1.5), (.45, .67, .63, 1.55), (1, .36, .4, 1.45)],
    'settle_up': [(0, .36, .72, 1.5), (.45, .38, .69, 1.55), (1, .62, .3, 1.45)],
    'settle_out': [(0, .6, .4, 1.6), (.5, .58, .42, 1.65), (1, .5, .5, .1)],          # a detail, then out to the whole
    'settle_in': [(0, .5, .5, .1), (.5, .42, .4, 1.3), (1, .43, .41, 1.36)],          # in to a detail, and rest there
    'settle_top': [(0, .5, .2, 1.4), (.45, .5, .22, 1.45), (1, .5, .55, 1.2)],        # a page: rest on its head, then down
    'card':      [(0, .5, .5, 0), (1, .5, .5, .25)],
    'push_on':   [(0, .5, .45, .2), (1, .5, .45, .55)],   # the second half of a cross-fade: the push carries on
}
ZMAX = 3.0
ZMIN = 0.4          # how far out past the picture's edge the camera can go (zoom below 0)


def keyed(keys, idx, p, kind='smooth'):
    """ffmpeg expression for keyframe value idx along progress p, each stretch eased (before the first key: its value)."""
    if len(keys) == 1:
        return f'{keys[0][idx]}'
    out = f'{keys[-1][idx]}'
    for (t0, *a), (t1, *b) in reversed(list(zip(keys, keys[1:]))):
        v0, v1 = (a[idx - 1], b[idx - 1])
        q = f'(({p})-{t0})/{max(1e-6, t1 - t0)}'
        out = f'if(lt({p},{t1}),{v0}+({v1}-{v0})*{ease(q, kind)},{out})'
    return out


def zoom_filter(keys, box, frames, kind='smooth', ground=None):
    """keys: a MOVES name or a list of keyframes (t, u, v, m); kind: how each stretch eases (EASES)."""
    ox, oy, fw, fh = box[5:9] if len(box) > 5 else box[:4]     # the content's box on the canvas
    zfill = min(ZMAX, max(CW / fw, CH / fh))       # the picture fills the screen
    p = f'(on/{frames - 1})'
    keys = [tuple(k) + (0,) * (5 - len(k)) for k in (MOVES[keys] if isinstance(keys, str) else keys)]
    turning = any(k[4] for k in keys)       # degrees, a fifth keyframe value: the picture turns slowly as the camera moves
    m = keyed(keys, 3, p, kind)
    per = zfill - 1 if zfill > 1 else 0.35
    z = f'max({ZMIN},min({ZMAX},1+({m})*{per:.4f}))'
    # zoom below 0 goes out past the picture's edge: the canvas is shrunk onto a dark ground and the camera works on that
    zmin = min(1.0, max(ZMIN, min(1 + k[3] * per for k in keys)))
    pre = ''
    if zmin < 1:
        pre = (f"scale={int(CW * zmin) // 2 * 2}:{int(CH * zmin) // 2 * 2},"
               f"pad={CW}:{CH}:(ow-iw)/2:(oh-ih)/2:color={ground or PANEL_BG},")
        z = f'max(1,({z})/{zmin:.5f})'
        ox, oy, fw, fh = CW / 2 + (ox - CW / 2) * zmin, CH / 2 + (oy - CH / 2) * zmin, fw * zmin, fh * zmin
    if turning:     # zoomed in just enough that the turned frame has no corners showing
        a = f'(({keyed(keys, 4, p, kind)})*PI/180)'
        z = f'({z})*(abs(cos({a}))+abs(sin({a}))*{W / H:.4f})'
    cx = f'({ox}+({keyed(keys, 1, p, kind)})*{fw})'
    cy = f'({oy}+({keyed(keys, 2, p, kind)})*{fh})'
    x = f'max(0,min(iw-iw/zoom,{cx}-iw/zoom/2))'
    y = f'max(0,min(ih-ih/zoom,{cy}-ih/zoom/2))'
    pan = f"{pre}zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={RENDER_FPS}"
    if turning:
        pan += f",rotate=a='({keyed(keys, 4, f'(n/{frames - 1})', kind)})*PI/180':c=black"
    return pan


def render_shot(job):
    """job: dict(kind, src, caption, title, top, sub, under, move, keys, ease, dur, out, cache, trace)."""
    # the shot plus its handle (the dissolve into the next one); only the episode's first and last shots fade with black
    out, cache, outframes = job['out'], job['cache'], int(round((job['dur'] + job.get('handle', 0)) * FPS))
    dur = outframes / FPS
    frames = int(round(dur * RENDER_FPS))
    down = f'tmix=frames={BLUR},fps={FPS}'
    k = os.path.basename(out)[:-4]
    cv = os.path.join(cache, f'{k}-canvas.png')
    fade = ','.join(([f'fade=t=in:st=0:d={FADE}'] if job.get('fade_in') else []) +
                    ([f'fade=t=out:st={dur - FADE:.3f}:d={FADE}'] if job.get('fade_out') else [])) or 'null'
    if job['kind'] == 'xfade':
        # the drawing, the camera pushing in, dissolving into the module itself as the push carries on
        cap = os.path.join(cache, f'{k}-cap.png')
        caption_png(job['caption'], cap)
        cvs = [os.path.join(cache, f'{k}-cv{n}.png') for n in range(2)]
        boxes = [canvas(still(p, cache), cv) for p, cv in zip(job['srcs'], cvs)]
        inputs = [a for f in cvs + [cap] for a in ('-loop', '1', '-framerate', str(RENDER_FPS), '-i', f)]
        mix = min(2.4, dur * .3)
        vf = (f"[0]{zoom_filter('push', boxes[0], frames)}[a];"
              f"[1]{zoom_filter('push_on', boxes[1], frames)},format=rgba,fade=t=in:st={dur * .42:.3f}:d={mix:.3f}:alpha=1[b];"
              f"[a][b]overlay[ab];[ab][2]overlay,{fade},{down},format=yuv420p[v]")
    elif job['kind'] == 'triple':
        cap = os.path.join(cache, f'{k}-cap.png')
        caption_png(job['caption'], cap)
        vf, inputs = triple(job, cache, k, frames, dur), []
        for n, p in enumerate(job['srcs']):
            inputs += ['-loop', '1', '-framerate', str(RENDER_FPS), '-i', os.path.join(cache, f'{k}-panel{n}.png')]
        inputs += ['-loop', '1', '-framerate', str(RENDER_FPS), '-i', cap]
        vf += f"[{len(job['srcs'])}]overlay,{fade},{down},format=yuv420p[v]"
    elif job['kind'] == 'card':
        card_png(job['top'], job['title'], job['sub'], cv, still(job['under'], cache, job.get('turn')) if job.get('under') else None)
        # the camera moves over the picture; the type stands still on it
        vf = (f"[0]{zoom_filter(job['keys'], (0, 0, CW, CH), frames, job.get('ease') or 'smooth')}[g];[1]scale={W}:{H}[t];"
              f"[g][t]overlay,{fade},{down},format=yuv420p[v]")
        inputs = ['-loop', '1', '-framerate', str(RENDER_FPS), '-i', cv, '-loop', '1', '-framerate', str(RENDER_FPS), '-i', cv[:-4] + '-type.png']
    else:
        behind = job.get('broll') if job.get('broll') and os.path.exists(job['broll']['out']) and job['move'] != 'lift' else None
        mt = os.path.join(cache, f'{k}-matte.png') if behind else None
        box = canvas(still(job['src'], cache, job.get('turn')), cv, *((.86, mt) if behind else ()))   # a little smaller over b-roll
        cap = os.path.join(cache, f'{k}-cap.png')
        caption_png(job['caption'], cap)
        inputs = ['-loop', '1', '-framerate', str(RENDER_FPS), '-i', cv, '-loop', '1', '-framerate', str(RENDER_FPS), '-i', cap]
        if job['move'] == 'lift' and job.get('trace'):
            small = os.path.join(cache, f'{k}-bg.png')
            run(['convert', cv, '-resize', f'{W}x{H}!', small])
            fg, sh = trace_layers(job['trace'], box, cache, k)
            E = ease(f't/{dur:.3f}')
            inputs = [a for f in (small, cap, fg, sh) for a in ('-loop', '1', '-framerate', str(RENDER_FPS), '-i', f)]
            vf = (f"color=c=black@0.6:s={W}x{H}:r={RENDER_FPS}:d={dur:.3f},format=rgba,fade=t=in:st=0.8:d=3:alpha=1[dim];"
                  f"[0]format=rgba[bg];[bg][dim]overlay=shortest=1[b1];"
                  f"[3]scale=w='iw*(1+0.04*{E})':h=-2:eval=frame[s];[b1][s]overlay=x='(W-w)/2+16*{E}':y='(H-h)/2+20*{E}'[b2];"
                  f"[2]scale=w='iw*(1+0.04*{E})':h=-2:eval=frame,fade=t=in:st=0.4:d=2.4:alpha=1[f];"
                  f"[b2][f]overlay=x='(W-w)/2':y='(H-h)/2-12*{E}'[b3];[b3][1]overlay,{fade},{down},format=yuv420p[v]")
        elif behind:
            # V2: the picture (by its matte) over the b-roll that runs behind this stretch of shots, with a soft shadow
            keys, ez = job['keys'], job.get('ease') or 'smooth'
            inputs += ['-loop', '1', '-framerate', str(RENDER_FPS), '-i', mt, '-ss', f"{behind['off']:.3f}", '-i', behind['out']]
            vf = (f"[0]{zoom_filter(keys, box, frames, ez)}[c];[2]{zoom_filter(keys, box, frames, ez, ground='black')},format=gray,split[m][m2];"
                  f"[c][m]alphamerge[a];[m2]boxblur=28:2,lutyuv=y=val*0.75[ms];color=c=black:s={W}x{H}:r={RENDER_FPS}:d={dur:.3f}[k];"
                  f"[k][ms]alphamerge[sh];[3]setpts=PTS-STARTPTS,fps={RENDER_FPS},tpad=stop_mode=clone:stop_duration={dur:.3f}[b];"
                  f"[b][sh]overlay=x=14:y=18[b1];[b1][a]overlay[b2];[b2][1]overlay,{fade},{down},format=yuv420p[v]")
        else:
            vf = f"[0]{zoom_filter(job['keys'], box, frames, job.get('ease') or 'smooth')}[z];[z][1]overlay,{fade},{down},format=yuv420p[v]"
    run(['ffmpeg', '-v', 'error', '-y', *inputs, '-filter_complex', vf, '-map', '[v]', '-frames:v', str(outframes),
         '-r', str(FPS), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p', '-an', out + '.part.mp4'])
    os.replace(out + '.part.mp4', out)      # a stopped render leaves no half shot that would count as done
    for f in os.listdir(cache):
        if f.startswith(k + '-'):
            os.remove(os.path.join(cache, f))
    return out


GUTTER, PANEL_BG = 12, '0x141311'


def layout_of(n, aspects, lay=None):
    """How a stack-up shares the frame: 'side' (columns), 'stack' (rows), 'half' (one on the left half, the others stacked on
    the right) or 'grid' (two by two). Yours wins; else two split the screen in halves, three tall ones stand side by side and
    other threes take a half and two quarters, four make a grid."""
    if lay in ('side', 'stack') or (lay == 'half' and n == 3) or (lay == 'grid' and n == 4):
        return lay
    if n == 2:
        return 'side'
    if n == 3:
        return 'side' if all(a < 1 for a in aspects) else 'half'
    return 'grid' if n == 4 else 'side'


def spots_of(n, lay):
    """The panels' (x, y, w, h) on the frame, a gutter between them."""
    G = GUTTER
    if lay == 'stack':
        ph = (H - G * (n + 1)) // n
        return [(G, G + i * (ph + G), W - 2 * G, ph) for i in range(n)]
    if lay == 'half':
        hw, hh = (W - 3 * G) // 2, (H - 3 * G) // 2
        return [(G, G, hw, H - 2 * G), (2 * G + hw, G, hw, hh), (2 * G + hw, 2 * G + hh, hw, hh)]
    if lay == 'grid':
        hw, hh = (W - 3 * G) // 2, (H - 3 * G) // 2
        return [(G + c * (hw + G), G + r * (hh + G), hw, hh) for r in range(2) for c in range(2)]
    pw = (W - G * (n + 1)) // n
    return [(G + i * (pw + G), G, pw, H - 2 * G) for i in range(n)]


def triple(job, cache, k, frames, dur, rate=None):
    """Two to four pictures sharing the frame (layout_of), each cut to fill its panel and moving slowly on its own, along
    its panel's long side. Each panel fades in a beat after the one before. Returns the filter, up to the caption."""
    rate = rate or RENDER_FPS
    srcs, n = job['srcs'], len(job['srcs'])
    aspects = [size_of(still(p, cache))[0] / size_of(still(p, cache))[1] for p in srcs]
    spots = spots_of(n, layout_of(n, aspects, job.get('layout')))
    p = f'(on/{frames - 1})'
    e = ease(p)
    parts = [f"color=c={PANEL_BG}:s={W}x{H}:r={rate}:d={dur:.3f}[bg0]"]
    for i, src in enumerate(srcs):
        x0, y0, pw, ph = spots[i]
        pw, ph = pw - pw % 2, ph - ph % 2
        out = os.path.join(cache, f'{k}-panel{i}.png')
        run(['convert', still(src, cache) + '[0]', '-auto-orient', '-flatten', '-resize', f'{2 * pw}x{2 * ph}^',
             '-gravity', 'center', '-extent', f'{2 * pw}x{2 * ph}', '-strip', out])
        # in, drifting along the panel's long side; alternate panels travel opposite ways
        z = f"1.04+0.14*{e}" if i % 2 == 0 else f"1.18-0.14*{e}"
        t = e if i % 2 == 0 else f'(1-{e})'
        x, y = (f"(iw-iw/zoom)/2", f"(ih-ih/zoom)*{t}") if pw < ph else (f"(iw-iw/zoom)*{t}", f"(ih-ih/zoom)/2")
        parts.append(f"[{i}]zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={pw}x{ph}:fps={rate},format=rgba,"
                     f"fade=t=in:st={0.25 + 0.55 * i:.2f}:d=0.9:alpha=1[p{i}]")
        parts.append(f"[bg{i}][p{i}]overlay=x={x0}:y={y0}[bg{i + 1}]")
    return ';'.join(parts) + f';[bg{n}]'


BROLL_FPS, BROLL_DIM = 60, .58      # the b-roll behind the pictures: rendered at this rate, and this bright


def render_broll(job):
    """A V2 b-roll clip: a stack-up of matching photos, darkened, that runs behind several shots (job: srcs, layout, dur, out, cache)."""
    out, cache = job['out'], job['cache']
    if os.path.exists(out):
        return out
    dur = job['dur']
    frames = int(round(dur * BROLL_FPS))
    k = os.path.basename(out)[:-4]
    vf = triple(job, cache, k, frames, dur, rate=BROLL_FPS)
    inputs = [a for i in range(len(job['srcs'])) for a in ('-loop', '1', '-framerate', str(BROLL_FPS), '-i', os.path.join(cache, f'{k}-panel{i}.png'))]
    vf += f"colorchannelmixer=rr={BROLL_DIM}:gg={BROLL_DIM}:bb={BROLL_DIM},tmix=frames=2,fps={FPS},format=yuv420p[v]"
    run(['ffmpeg', '-v', 'error', '-y', *inputs, '-filter_complex', vf, '-map', '[v]', '-frames:v', str(int(round(dur * FPS))),
         '-r', str(FPS), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p', '-an', out + '.part.mp4'])
    os.replace(out + '.part.mp4', out)
    for f in os.listdir(cache):
        if f.startswith(k + '-'):
            os.remove(os.path.join(cache, f))
    return out


# Which pictures get which moves, by name (style.json "heuristics": "drawing", "console"; None: nothing matches)
DRAWING = re.compile(r"SCHEMATIC|FUNCTIONAL|LAYOUT|OUTLINE|WIRING|DIAGRAM|FRONT PANEL", re.I)
CONSOLE = None          # a wide subject (a console, a room) the camera starts wide on and goes slowly toward


def moves_for(src, up=(0, '')):
    """The camera paths that suit a picture (as it stands upright)."""
    try:
        w, h = size_of(src) if not src.lower().endswith('.pdf') else (850, 1100)
    except RuntimeError:
        return ('push',)
    if (up[0] in (90, 270)) != (up[1] in ('RightTop', 'LeftBottom', 'LeftTop', 'RightBottom')):
        w, h = h, w
    a, name = w / h, os.path.basename(src)
    if DRAWING and DRAWING.search(name):
        cycle = (('settle', 'pan_r', 'dive', 'settle_out', 'sweep', 'reveal', 'settle_b', 'pan_l', 'dive_b', 'settle_in',
                  'sweep_up', 'reveal_b', 'settle_up') if a >= 1.1
                 else ('settle_up', 'tilt_d', 'dive', 'settle_out', 'reveal', 'settle', 'sweep', 'dive_b', 'settle_in'))
    elif CONSOLE and CONSOLE.search(src) and a >= .8:
        cycle = ('console_in', 'settle_out', 'settle_in', 'settle')
    elif a < .9:                     # pages: scroll from the top down, rest on their head, or a slow push into them
        cycle = ('scroll', 'settle_top', 'push', 'settle_out', 'settle_in')
    else:
        cycle = ('settle', 'pan_r', 'dive', 'settle_out', 'sweep', 'pan_l', 'settle_b', 'reveal', 'sweep_up', 'settle_in',
                 'dive_b', 'pull')
    return cycle


# ---------------------------------------------------------------- people, and a gentle camera

def _models():
    """OpenCV's face cascades (opencv/data/haarcascades): APK_VIDEO_MODELS, else .models beside this file, else OpenCV's own."""
    for d in (os.environ.get('APK_VIDEO_MODELS'), os.path.join(HERE, '.models')):
        if d and os.path.isdir(d):
            return d
    try:
        import cv2
        return cv2.data.haarcascades
    except (ImportError, AttributeError):
        return '/usr/share/opencv4/haarcascades'


MODELS = _models()
_CASCADES = None


def faces_in(src):
    """Faces in a photo, as (x, y, w, h) fractions of it. A face counts when two face detectors agree on it; at least one
    must also show an eye and, in a colour photo, skin, so that connectors and knobs are not taken for people."""
    global _CASCADES
    try:
        import cv2, numpy as np
    except ImportError:
        return []
    if _CASCADES is None:
        names = ('frontalface_default', 'frontalface_alt2', 'eye')
        _CASCADES = [cv2.CascadeClassifier(os.path.join(MODELS, f'haarcascade_{n}.xml')) for n in names]
        if any(c.empty() for c in _CASCADES):
            _CASCADES = []
    if not _CASCADES or DRAWING.search(os.path.basename(src)):
        return []
    face, alt, eye = _CASCADES
    col = cv2.imread(src)
    if col is None:
        return []
    h, w = col.shape[:2]
    sc = 1000 / max(h, w)
    col = cv2.resize(col, (max(1, int(w * sc)), max(1, int(h * sc))))
    grey = cv2.equalizeHist(cv2.cvtColor(col, cv2.COLOR_BGR2GRAY))
    ycc = cv2.cvtColor(col, cv2.COLOR_BGR2YCrCb)
    colour = float(np.std(ycc[:, :, 1].astype(float)) + abs(np.mean(ycc[:, :, 1]) - 128)) > 3
    mn = max(12, int(min(grey.shape) * .04))
    a = alt.detectMultiScale(grey, 1.08, 4, minSize=(mn, mn))
    agreed = [(x, y, fw, fh) for x, y, fw, fh in face.detectMultiScale(grey, 1.08, 6, minSize=(mn, mn))
              if any(max(0, min(x + fw, x2 + w2) - max(x, x2)) * max(0, min(y + fh, y2 + h2) - max(y, y2)) > .4 * fw * fh
                     for x2, y2, w2, h2 in a)]

    def person(x, y, fw, fh):
        if not len(eye.detectMultiScale(grey[y:y + fh * 6 // 10, x:x + fw], 1.1, 3, minSize=(max(4, fw // 8),) * 2)):
            return False
        if colour:
            r = ycc[y + fh // 4:y + fh * 3 // 4, x + fw // 4:x + fw * 3 // 4]
            cr, cb = r[:, :, 1], r[:, :, 2]
            return float(np.mean((cr > 133) & (cr < 180) & (cb > 77) & (cb < 130))) >= .3
        return True
    if not any(person(*f) for f in agreed):
        return []
    gh, gw = grey.shape
    return [[x / gw, y / gh, fw / gw, fh / gh] for x, y, fw, fh in agreed]


def figure_in(src):
    """The biggest photo printed on a page (an ad, a brochure, a magazine), as (x, y, w, h) fractions of it; None on a photo,
    a drawing or a page of text. A printed photo is a dense block of mid tones on light paper."""
    try:
        import cv2, numpy as np
    except ImportError:
        return None
    if DRAWING.search(os.path.basename(src)):
        return None
    g0 = cv2.imread(src, cv2.IMREAD_GRAYSCALE)
    if g0 is None:
        return None
    h, w = g0.shape
    sc = 240 / max(h, w)
    g = cv2.resize(g0, (max(1, int(w * sc)), max(1, int(h * sc))), interpolation=cv2.INTER_AREA)
    paper = np.percentile(g, 85)
    if paper < 165 or np.mean(g > paper * .9) < .35:           # not a light page
        return None
    t = cv2.resize(g0, (max(1, int(w * 700 / max(h, w))), max(1, int(h * 700 / max(h, w)))), interpolation=cv2.INTER_AREA)
    _, _, st, _ = cv2.connectedComponentsWithStats((t < paper * .6).astype(np.uint8))
    if sum(1 for x, y, bw, bh, a in st[1:] if 3 <= a <= 80 and bw < 25 and bh < 25) < 100:
        return None                                            # hardly any letters: a photo on a white ground, not a page
    mask = cv2.morphologyEx((cv2.blur(g, (7, 7)) < paper * .72).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, _, st, _ = cv2.connectedComponentsWithStats(mask)
    H, W = g.shape
    best = None
    for x, y, bw, bh, a in st[1:]:
        if not .03 * H * W <= bw * bh <= .6 * H * W or a / (bw * bh) < .55 or bw > .95 * W or bh > .95 * H:
            continue
        if np.std(g[y:y + bh, x:x + bw]) < 25:                   # flat: a dark band, not a picture
            continue
        if best is None or bw * bh > best[2] * best[3]:
            best = (x, y, bw, bh)
    return None if best is None else [best[0] / W, best[1] / H, best[2] / W, best[3] / H]


def focus_keys(frame, boxes, tight):
    """Start close on boxes in the picture (fractions of it), hold a moment, then pull all the way out. tight: how much of the
    frame's height the boxes take up. None when they are already big on screen."""
    px, py, pw, ph = frame['pic']
    ix, iy, iw, ih = frame['ink']
    x0 = min(f[0] for f in boxes); x1 = max(f[0] + f[2] for f in boxes)
    y0 = min(f[1] for f in boxes); y1 = max(f[1] + f[3] for f in boxes)
    gw, gh = (x1 - x0) * pw, (y1 - y0) * ph                     # the boxes on the canvas
    z = min(ZMAX, 1 / max(gh / tight, gw / min(.9, tight * 2), 1e-3))
    if z < 1.35:
        return None
    zfill = min(ZMAX, max(1 / iw, 1 / ih))
    m = round(min(3.0, (z - 1) / (zfill - 1) if zfill > 1.01 else (z - 1) / .35), 3)
    u = round((px + (x0 + x1) / 2 * pw - ix) / iw, 3)
    v = round((py + ((y0 + y1) / 2 + (.25 * (y1 - y0) if tight < .5 else 0)) * ph - iy) / ih, 3)
    return [[0, u, v, m], [.18, u, v, m], [1, .5, .5, 0]]


def face_keys(frame):
    """People in a photo: start on them (their faces and shoulders), then pull out."""
    return focus_keys(frame, frame['faces'], .36) if frame.get('faces') else None


def figure_keys(frame):
    """A page with a photo printed on it: start on the photo, then pull out to the page."""
    return focus_keys(frame, [frame['figure']], .85) if frame.get('figure') else None


def gentle(keys, dur):
    """The move slowed to the camera's top speed (PAN_RATE, ZOOM_RATE) and kept within half the page (SPAN): it starts where
    it would have, and goes less far, so a short shot gets a shorter move, not a faster one."""
    f = 1.0
    for i in (1, 2, 3):
        span = max(k[i] for k in keys) - min(k[i] for k in keys)
        if span > SPAN:
            f = min(f, SPAN / span)
    for (t0, *a), (t1, *b) in zip(keys, keys[1:]):
        secs = max(1e-3, (t1 - t0) * dur)
        for d, rate in ((abs(b[0] - a[0]), PAN_RATE), (abs(b[1] - a[1]), PAN_RATE), (abs(b[2] - a[2]), ZOOM_RATE)):
            if d > rate * secs:
                f = min(f, rate * secs / d)
    if f >= 1:
        return [list(k) for k in keys]
    first = keys[0][1:]
    return [[k[0]] + [round(first[i] + (k[i + 1] - first[i]) * f, 3) for i in range(3)] + list(k[4:]) for k in keys]


# ---------------------------------------------------------------- voice

def spoken(text):
    """What the narrator reads: the script without bracketed archivist notes."""
    return re.sub(r'\s+', ' ', re.sub(r'\[[^\]]*\]', '', text)).strip()


ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
TENS = 'zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()
YEAR = re.compile(r"(?<![\w.-])(1[1-9]\d\d|20\d\d)(s)?(?![\w-])")


def two_digits(n):
    return ONES[n] if n < 20 else TENS[n // 10] + ('' if n % 10 == 0 else '-' + ONES[n % 10])


def say_year(m):
    """1970 -> nineteen seventy, 1905 -> nineteen oh five, 2005 -> two thousand five, 2014 -> twenty fourteen, 1970s -> nineteen seventies."""
    y = int(m.group(1))
    hi, lo = divmod(y, 100)
    if 2000 <= y < 2010:
        w = 'two thousand' + ('' if lo == 0 else ' ' + ONES[lo])
    elif lo == 0:
        w = two_digits(hi) + ' hundred'
    else:
        w = two_digits(hi) + (' oh ' if lo < 10 else ' ') + two_digits(lo)
    if m.group(2):
        w = w[:-1] + 'ies' if w.endswith('y') else w + 's'
    return w


DRAWING_NO = re.compile(r"(?<![\w.])(\d\d)(\d{4})((?:-\d{1,3})*)(?![\w-])")


def say_part(p):
    """A short number part as it is read off a drawing: 02 -> oh two, 006 -> oh oh six, 12 -> twelve, 123 -> one twenty-three."""
    zeros = len(p) - len(p.lstrip('0'))
    n = int(p) if p.strip('0') else 0
    rest = '' if not n else two_digits(n) if n < 100 else ONES[n // 100] + (' hundred' if n % 100 == 0 else
                                                                          (' oh ' + ONES[n % 10] if n % 100 < 10 else ' ' + two_digits(n % 100)))
    return ' '.join(['oh'] * (zeros if n else len(p)) + ([rest] if rest else []))


def say_drawing(m):
    """A six-digit drawing or job number in two parts: 970922 -> ninety-seven, nine twenty-two; 790236 -> seventy-nine,
    two thirty-six; 820200 -> eighty-two, two hundred; 790236-02-006 -> seventy-nine, two thirty-six, oh two, oh oh six."""
    a, n = int(m.group(1)), int(m.group(2))
    head = two_digits(a) if a >= 10 else 'oh ' + ONES[a]
    hi, lo = divmod(n, 100)
    if n < 10:
        tail = 'oh oh ' + ONES[n]
    elif n < 100:
        tail = 'oh ' + two_digits(n)
    elif lo == 0:
        tail = two_digits(hi) + ' hundred'
    else:
        tail = two_digits(hi) + (' oh ' if lo < 10 else ' ') + two_digits(lo)
    return f'{head}, {tail}' + ''.join(', ' + say_part(p) for p in m.group(3).split('-')[1:])


def said(text):
    """What Piper is given: years spelled the way they are spoken, and drawing numbers in their two parts."""
    text = re.sub(r"(?<![\w.-])(1[1-9]\d\d|20\d\d)[-–](1[1-9]\d\d|20\d\d)(?![\w-])", r"\1 to \2", text)
    return DRAWING_NO.sub(say_drawing, YEAR.sub(say_year, text))


def wav_seconds(path):
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


def voice_id(model):
    """A Piper voice's name, as the voice_synth worker knows it: en_GB-cori-high."""
    return os.path.splitext(os.path.basename(model))[0]


def voice_chunk(text, vo_dir, n):
    """The beat's voice as 22050 Hz mono 16-bit: your recording, else the scratch voice (the voice_synth worker over the
    bus when APK_VOICE_BUS is set, else Piper here), else None (silence). Each piece is cached by what it is made of, so a
    voice made here and one made by the worker from the same voice and words are the same file to the plan."""
    os.makedirs(os.path.join(vo_dir, 'recorded'), exist_ok=True)
    os.makedirs(os.path.join(vo_dir, 'tts'), exist_ok=True)
    rec = os.path.join(vo_dir, 'recorded', f'{n:02d}.wav')
    if os.path.exists(rec):
        out = os.path.join(vo_dir, 'tts', f'{n:02d}-recorded-{key_of(os.path.getmtime(rec))}.wav')
        if not os.path.exists(out):
            run(['ffmpeg', '-v', 'error', '-y', '-i', rec, '-ac', '1', '-ar', str(TTS_RATE), '-sample_fmt', 's16', out])
        return out
    words = said(spoken(text))
    by_bus = voice_bus.enabled()
    if not words or not (by_bus or (os.path.exists(PIPER) and os.path.exists(VOICE))):
        return None
    pace = (LENGTH_SCALE, SENTENCE_SILENCE)
    out = os.path.join(vo_dir, 'tts', f'{n:02d}-piper-{key_of(os.path.basename(VOICE), os.path.basename(READER), words, *pace)}.wav')
    if os.path.exists(out):
        return out
    # narration in the narrator's voice; «quoted documents» in the reader's, with a breath between
    parts = [(t.strip(), i % 2 == 1) for i, t in enumerate(re.split(r'[«»]', words)) if t.strip(' .,')]
    pieces = []
    for k, (t, quoted) in enumerate(parts):
        model = READER if quoted and (by_bus or os.path.exists(READER)) else VOICE
        f = os.path.join(vo_dir, 'tts', f'{n:02d}-part{k}-{key_of(os.path.basename(model), t, *pace)}.wav')
        if not os.path.exists(f) and by_bus:
            voice_bus.speak(t, voice_id(model), LENGTH_SCALE, SENTENCE_SILENCE, f, rate=TTS_RATE)
        elif not os.path.exists(f):
            subprocess.run([PIPER, '-m', model, '-f', f, '--sentence_silence', str(SENTENCE_SILENCE),
                            '--length_scale', str(LENGTH_SCALE)], input=t, text=True,
                           capture_output=True, check=True)
        pieces.append(f)
    with wave.open(out, 'wb') as o:
        o.setnchannels(1); o.setsampwidth(2); o.setframerate(TTS_RATE)
        for f in pieces:
            with wave.open(f) as w:
                o.writeframes(w.readframes(w.getnframes()))
            o.writeframes(b'\0\0' * int(SENTENCE_SILENCE * TTS_RATE))
    return out


def beat_audio(chunks, durations, out):
    """Each beat's voice from LEAD seconds into its shots, silence to the end of them; all beats in one track."""
    with wave.open(out, 'wb') as o:
        o.setnchannels(1); o.setsampwidth(2); o.setframerate(TTS_RATE)
        for chunk, dur in zip(chunks, durations):
            total = int(round(dur * TTS_RATE))
            lead = int(LEAD * TTS_RATE)
            data = b''
            if chunk:
                with wave.open(chunk) as w:
                    data = w.readframes(w.getnframes())
            body = (b'\0\0' * lead + data)[:total * 2]
            o.writeframes(body + b'\0\0' * (total - len(body) // 2))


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


def write_edl(ep_dir, events, beat_info, total, track=None):
    """edl.json (what the editor reads) and episode.edl (CMX 3600 for an NLE: one clip per shot, each dissolving into the
    next over its handle, the voice on A1)."""
    rel = lambda p: P.rel(p) if p else None
    keep = ('beat', 'kind', 'caption', 'title', 'top', 'sub', 'move', 'keys', 'ease', 'dur', 'start', 'id', 'cue', 'hold', 'auto',
            'frame', 'frames', 'pinned', 'turn', 'effect', 'traceable', 'named', 'layout', 'transition')
    out = []
    for i, e in enumerate(events, 1):
        d = {k: e[k] for k in keep if e.get(k) is not None}
        d.update(n=i, src=rel(e.get('src')), srcs=[rel(p) for p in e.get('srcs') or []], under=rel(e.get('under')), trace=rel(e.get('trace')),
                 shot=rel(e['out']), rendered=os.path.exists(e['out']), lift=bool(e.get('trace')))
        out.append(d)
    if track is None:          # (after a render: the track the plan laid)
        try:
            track = [dict(b, out=P.full(b['shot']), srcs=[P.full(p) for p in b['srcs']])
                     for b in json.load(open(os.path.join(ep_dir, 'edl.json'))).get('broll', [])]
        except (OSError, ValueError, KeyError):
            track = []
    broll = [dict(id=b['id'], beat=b['beat'], start=b['start'], dur=b['dur'], srcs=[rel(p) for p in b['srcs']], layout=b.get('layout'),
                  caption=b.get('caption'), shot=rel(b['out']), rendered=os.path.exists(b['out'])) for b in track]
    edl = dict(fps=FPS, duration=round(total, 3), voice=rel(os.path.join(ep_dir, 'video', 'voice.wav')),
               dissolve=HANDLE, fade=FADE, beats=beat_info, events=out, broll=broll, moves=MOVES)
    try:            # the list it replaces goes to history/, with what changed (edl_history.py)
        import edl_history
        edl_history.archive_and_delta(ep_dir, edl)
    except ImportError:
        pass
    with open(os.path.join(ep_dir, 'edl.json'), 'w') as f:
        json.dump(edl, f, indent=1)
    lines = [f'TITLE: {os.path.basename(ep_dir)[:60]}', 'FCM: NON-DROP FRAME', '']
    d = int(round(HANDLE * FPS))
    for i, e in enumerate(events, 1):
        rin, rout, name = tc(e['start']), tc(e['start'] + e['dur']), os.path.basename(e['out'])
        if i == 1:
            lines += [f'{i:03d}  AX       V     C        {tc(0, 0)} {tc(e["dur"], 0)} {rin} {rout}', f'* FROM CLIP NAME: {name}']
        else:
            prev = events[i - 2]
            lines += [f'{i:03d}  AX       V     C        {tc(prev["dur"], 0)} {tc(prev["dur"], 0)} {rin} {rin}',
                      f'{i:03d}  AX       V     D    {d:03d} {tc(0, 0)} {tc(e["dur"], 0)} {rin} {rout}',
                      f'* FROM CLIP NAME: {os.path.basename(prev["out"])}', f'* TO CLIP NAME: {name}']
        lines += [f'* COMMENT: {(e.get("caption") or e.get("title") or "")[:120]}', '']
    for j, b in enumerate(track, len(events) + 1):
        lines += [f'{j:03d}  AX       V2    C        {tc(0, 0)} {tc(b["dur"], 0)} {tc(b["start"])} {tc(b["start"] + b["dur"])}',
                  f'* FROM CLIP NAME: {os.path.basename(b["out"])}', f'* COMMENT: b-roll {(b.get("caption") or "")[:100]}', '']
    lines += [f'{len(events) + len(track) + 1:03d}  AX       A     C        {tc(0, 0)} {tc(total, 0)} {tc(0)} {tc(total)}',
              '* FROM CLIP NAME: voice.wav', '']
    with open(os.path.join(ep_dir, 'episode.edl'), 'w') as f:
        f.write('\n'.join(lines))


# ---------------------------------------------------------------- the episode

TRANSITIONS = {'fade', 'fadeblack', 'wipeleft', 'slideleft', 'cut'}     # into a shot (its 'transition'; else a dissolve)


def dissolve(events, out, script):
    """The shots one after another, each going into the next over its handle (at its start in the edit decision list): a
    dissolve, or the transition you chose for it (a cut takes one frame)."""
    parts, last = [], '0:v'
    for i, e in enumerate(events[1:], 1):
        nxt = 'v' if i == len(events) - 1 else f'x{i}'
        kind = e.get('transition') if e.get('transition') in TRANSITIONS else 'fade'
        d = 1 / FPS if kind == 'cut' else HANDLE
        parts.append(f'[{last}][{i}:v]xfade=transition={"fade" if kind == "cut" else kind}:duration={d:.4f}:offset={e["start"]:.4f}[{nxt}]')
        last = nxt
    with open(script, 'w') as f:
        f.write(';\n'.join(parts) if parts else '[0:v]null[v]')
    run(['ffmpeg', '-v', 'error', '-y', *[a for e in events for a in ('-i', e['out'])], '-filter_complex_script', script,
         '-map', '[v]', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p', '-an', out])


def _render_one(job):
    i, e = job
    render_shot(e)
    return i


def _render_broll(job):
    i, b = job
    render_broll(b)
    return i


def render_episode(ep_dir, slides, beats, label, jobs=6, log=print):
    """slides: dicts (beat, kind, src, caption, title, trace, under, and your keys/hold/cue). beats: [(title, text)].
    Renders the shots plan_episode lays out and writes <ep_dir>/<label>.mp4."""
    events = plan_episode(ep_dir, slides, beats, log)
    vdir = os.path.join(ep_dir, 'video')
    shots_dir = os.path.join(vdir, 'shots')
    outs = [e['out'] for e in events]
    work = [e for e in events if not os.path.exists(e['out'])]
    track = [dict(b, out=P.full(b['shot']), srcs=[P.full(p) for p in b['srcs']],
                  cache=os.path.join(vdir, 'cache')) for b in json.load(open(os.path.join(ep_dir, 'edl.json'))).get('broll', [])]
    keep = {os.path.basename(o) for o in outs} | {os.path.basename(b['out']) for b in track}
    for f in os.listdir(shots_dir):          # shots no slide uses any more
        if f.endswith('.mp4') and f not in keep:
            os.remove(os.path.join(shots_dir, f))
    # the shot you are on, then the ones you edited, latest first (edits.json "recent", from the editor), then the rest in order
    try:
        recent = json.load(open(os.path.join(ep_dir, 'edits.json'), encoding='utf-8')).get('recent') or []
    except (OSError, ValueError):
        recent = []
    first = {i: n for n, i in reversed(list(enumerate(recent)))}
    work.sort(key=lambda e: (first.get(e['id'], len(first)), e['start']))
    log(f'  {len(events)} shots, {len(work)} to render' + (f', {sum(e["id"] in first for e in work)} you edited first' if first else ''))
    state_f = os.path.join(vdir, 'render_state.json')     # for the editor: the checklist, what is done and what is next
    todo = [b for b in track if not os.path.exists(b['out'])]
    num = {e['id']: i for i, e in enumerate(events, 1)}
    steps = ([dict(id=b['id'], kind='broll', n=None, label='B-roll · ' + (b.get('caption') or '')) for b in todo] +
             [dict(id=e['id'], kind='shot', n=num[e['id']], label=e.get('caption') or e.get('title') or '') for e in work] +
             [dict(id='stitch', kind='stitch', n=None, label='Stitch the shots, lay the voice under them')])
    name = lambda st: (f"{st['n']:03d} " if st['n'] else '') + st['label'][:70]

    def state(done):
        """Each step done, running (the ones out with the workers), next, or still to do."""
        left = [st for st in steps if st['id'] not in done]
        running = {st['id'] for st in left[:jobs] if st['kind'] != 'stitch' or len(left) == 1}
        nxt = next((st for st in left if st['id'] not in running), None)
        for st in steps:
            st['status'] = 'done' if st['id'] in done else 'running' if st['id'] in running else \
                'next' if nxt is st else 'todo'
        with open(state_f + '.tmp', 'w') as f:
            json.dump(dict(order=[st['id'] for st in steps], done=sorted(done), jobs=jobs, at=time.time(), steps=steps,
                           current=left[0]['id'] if left else None, next=nxt['id'] if nxt else None,
                           total=len(steps), done_count=len(done)), f)
        os.replace(state_f + '.tmp', state_f)
        return nxt

    def tick(st, done):
        """Done, then next: a line of the checklist."""
        done.add(st['id'])
        nxt = state(done)
        log(f"    [{len(done):>3}/{len(steps)}] \u2713 {name(st)}" + (f"  \u2192 next: {name(nxt)}" if nxt else ''))
    done = set()
    state(done)
    log(f'  checklist: {len(steps)} steps ({len(todo)} b-roll, {len(work)} shots, the stitch)')
    if todo:                                  # V2 first: the pictures are laid over it
        log(f'  {len(track)} b-roll stack-ups behind the pictures, {len(todo)} to render')
        with Pool(jobs) as pool:
            for i in pool.imap_unordered(_render_broll, list(enumerate(todo))):
                tick(steps[i], done)
    if work:
        with Pool(jobs) as pool:
            for i in pool.imap_unordered(_render_one, list(enumerate(work))):
                tick(steps[len(todo) + i], done)

    silent = os.path.join(vdir, 'picture.mp4')
    dissolve(events, silent, os.path.join(vdir, 'dissolves.txt'))
    final = os.path.join(ep_dir, label + '.mp4')
    run(['ffmpeg', '-v', 'error', '-y', '-i', silent, '-i', os.path.join(vdir, 'voice.wav'), '-c:v', 'copy', '-c:a', 'aac',
         '-b:a', '192k', '-shortest', '-movflags', '+faststart', final])
    secs = sum(e['dur'] for e in events)
    write_edl(ep_dir, events, json.load(open(os.path.join(ep_dir, 'edl.json')))['beats'], secs, track)   # now marked rendered
    tick(steps[-1], done)
    log(f'  -> {os.path.basename(final)}  {int(secs // 60)}:{int(secs % 60):02d}')
    return final
