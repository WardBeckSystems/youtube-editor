# video.py, stage 1 of 7: pictures to canvases: stills, canvases, ink boxes, captions and cards, traced layers.
# Not a module of its own: video.py runs this file in its own namespace, after the stages before it, so it uses
# video.py's imports and settings as they are and everything it defines is video.<name> (see video.py, 'the stages').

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
