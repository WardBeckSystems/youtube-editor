# video.py, stage 3 of 7: people, and a gentle camera: faces_in, figure_in and the keys that frame them.
# Not a module of its own: video.py runs this file in its own namespace, after the stages before it, so it uses
# video.py's imports and settings as they are and everything it defines is video.<name> (see video.py, 'the stages').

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
