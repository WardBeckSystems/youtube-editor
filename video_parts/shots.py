# video.py, stage 2 of 7: moves and shots: the eases and moves, the zoom filter, render_shot, the panel layouts, the b-roll, moves_for.
# Not a module of its own: video.py runs this file in its own namespace, after the stages before it, so it uses
# video.py's imports and settings as they are and everything it defines is video.<name> (see video.py, 'the stages').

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
