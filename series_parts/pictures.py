# build_series.py, stage 1 of 3: the pictures: pulling archive material, beauty shots (cross-fades, stack-ups), kinds, captions and traces.
# Not a module of its own: build_series.py runs this file in its own namespace, after the stages before it, so it
# uses build_series.py's imports and settings as they are (see build_series.py, 'the stages').

# ---------------------------------------------------------------- pulling archive material

# How telling a file name is, as [regex on the upper-cased name, points] (style.json heuristics.score)
SCORE = [(re.compile(rx), pts) for rx, pts in style_guide.heuristic(
    STYLE, "score", [[r"FUNCTIONAL|SCHEMATIC|FRONT PANEL|LAYOUT|OUTLINE", 3], [r"IMG_|PROMO|PICTURE|FRONT|PHOTO", 3]])]


def score(name):
    u = name.upper()
    return sum(pts for rx, pts in SCORE if rx.search(u))


def norm(name):
    return re.sub(r"\s*\((\d+|[a-z]?)\)|\s+copy( \d+)?|_small", "", os.path.splitext(name)[0], flags=re.I).lower()


def candidates(spec):
    folder, rx = (spec, None) if isinstance(spec, str) else spec
    base = P.full(folder)
    if os.path.isfile(base):
        return [folder]
    if not os.path.isdir(base):
        return []
    out = []
    for dp, dns, fns in os.walk(base):
        dns[:] = [d for d in dns if not d.startswith(("_", "."))]
        for f in fns:
            if not f.lower().endswith(IMG) or (rx and not re.search(rx, f, re.I)):
                continue
            full = os.path.join(dp, f)
            if "_small" in f or os.path.getsize(full) < 40_000:
                continue
            out.append(P.rel(full))
    return sorted(out, key=lambda p: (-score(os.path.basename(p)), p))


# ---------------------------------------------------------------- beauty shots
# A module's drawing dissolving into a photo of the module ("xfade"), and two or three photos sharing the frame, each with
# its own slow zoom ("triple"). Drawings are known from the archive's title blocks (timelines/wbs_timeline.db), else by name.

DOC_NAME = _rx("doc_name", r"SCHEMATIC|FUNCTIONAL|FRONT PANEL|LAYOUT|OUTLINE|WIRING|DIAGRAM|SPEC SHEET|INFORMATION SHEET|"
              r"BROCHURE|MANUAL", re.I)
LOOKS_F = os.path.join(P.STATE, ".picture_looks.json")   # what each picture looks like, kept between builds
try:
    _saved = json.load(open(LOOKS_F))
    LOOKS, SIGS = {k: tuple(v) for k, v in _saved.get("looks", {}).items()}, _saved.get("sigs", {})
except (OSError, ValueError, AttributeError):
    LOOKS, SIGS = {}, {}


def save_looks():
    with open(LOOKS_F + ".tmp", "w") as f:
        json.dump(dict(looks=LOOKS, sigs=SIGS), f)
    os.replace(LOOKS_F + ".tmp", LOOKS_F)


def sig(rel):
    """What a picture looks like in 64 bits (each pixel of a 9x8 grey thumbnail brighter than the next or not): the same
    photo under two names, or scanned twice, comes out within a few bits."""
    if rel not in SIGS:
        try:
            px = subprocess.run(["convert", P.full(rel) + "[0]", "-auto-orient", "-flatten", "-colorspace", "gray",
                                 "-resize", "9x8!", "-depth", "8", "gray:-"], capture_output=True, check=True).stdout
            SIGS[rel] = sum(1 << i for i, (r, c) in enumerate((r, c) for r in range(8) for c in range(8))
                            if px[r * 9 + c] > px[r * 9 + c + 1]) if len(px) >= 72 else None
        except subprocess.CalledProcessError:
            SIGS[rel] = None
    return SIGS[rel]


class Shown:
    """What an episode shows: by path, by name ('x.jpg', 'x (1).jpg') and by look (sig), so no picture comes round twice."""
    def __init__(self):
        self.keys, self.sigs = set(), []

    def has(self, p):
        if p in self.keys or norm(os.path.basename(p)) in self.keys:
            return True
        g = sig(p) if is_image(p) else None
        return g is not None and any(bin(g ^ h).count("1") <= 6 for h in self.sigs)

    def add(self, p):
        self.keys.update((p, norm(os.path.basename(p))))
        g = sig(p) if is_image(p) else None
        if g is not None:
            self.sigs.append(g)


def _drawings():
    """The library's drawings, known by their title blocks (style.json library.drawings_db: a SQLite catalogue)."""
    import sqlite3
    db = _lib("drawings_db", "")
    if not db or not os.path.exists(P.full(db)):
        return set()
    try:
        con = sqlite3.connect(f"file:{P.full(db)}?mode=ro", uri=True)
        shas = {h for (h,) in con.execute("SELECT DISTINCT sha256 FROM title_blocks WHERE dtype_name != '' OR number != ''")}
        return {d for d, h in con.execute("SELECT dest, sha256 FROM files") if h in shas}
    except sqlite3.Error:
        return set()


DRAWINGS = _drawings()


def looks(rel):
    """(brightness, share of dark pixels, colour) of a picture, 0..1: a page is bright with almost nothing dark; a photo is not;
    a scan of a page has no colour at all."""
    if rel not in LOOKS:
        f = P.full(rel) + "[0]"
        try:
            out = subprocess.run(["convert", f, "-auto-orient", "-flatten", "-resize", "64x64!", "(", "+clone", "-colorspace", "HSL",
                                  "-channel", "G", "-separate", "+channel", "-format", "%[fx:mean] ", "-write", "info:", "+delete", ")",
                                  "-colorspace", "gray", "-format", "%[fx:mean] ", "-write", "info:",
                                  "-threshold", "25%", "-negate", "-format", "%[fx:mean]", "info:"],
                                 capture_output=True, text=True, check=True).stdout.split()
            LOOKS[rel] = float(out[1]), float(out[2]), float(out[0])
        except (subprocess.CalledProcessError, ValueError, IndexError):
            LOOKS[rel] = 1.0, 0.0, 0.0
    return LOOKS[rel]


def is_doc(rel):
    """A drawing (by its title block or its name), or a page: a sheet, brochure or manual page (bright, nothing dark on it)."""
    if rel in DRAWINGS or _search(DOC_NAME, os.path.basename(rel)) or rel.lower().endswith(".pdf"):
        return True
    mean, dark, _ = looks(rel)
    return mean >= .85 and dark < .02


NOT_PHOTO_NAME = _rx("not_photo_name", r"_small|^\d+px-|PRICE|\bTOC\b|COVER", re.I)   # names that are never a photo
PAGE_NAME = _rx("page_name", r"BROCHURE|MANUAL|PRICE|COVER", re.I)     # names of pages: brochures, manual pages, price lists


def is_photo(rel):
    name = os.path.basename(rel)
    if not is_image(rel) or _search(NOT_PHOTO_NAME, name) or rel in DRAWINGS or _search(DOC_NAME, name):
        return False
    mean, dark, colour = looks(rel)
    return colour > .01 and (mean < .85 or dark > .04)


def aspect(rel):
    if "aspect:" + rel not in SIGS:
        SIGS["aspect:" + rel] = _aspect(rel)
    return SIGS["aspect:" + rel]


def _aspect(rel):
    try:
        w, h = map(int, subprocess.run(["identify", "-format", "%w %h", P.full(rel) + "[0]"],
                                       capture_output=True, text=True, check=True).stdout.split()[:2])
    except (subprocess.CalledProcessError, ValueError):
        return 0
    return w / h if min(w, h) >= 500 else 0       # too small to fill a panel


def folders_of(title, pics, specs):
    """The module and product folders a beat is about: its own pictures' folders, its pulls, and the module it looks inside."""
    out = []
    for p in [p for p, _ in pics] + [sp if isinstance(sp, str) else sp[0] for sp in specs]:
        d = p if os.path.isdir(P.full(p)) else os.path.dirname(p)
        if d.split("/")[0] in PRODUCT_FOLDERS and d.count("/") >= 2 and d not in out:
            out.append(d)
    m = re.match(r"Inside (?:the )?(\S+)", title)
    if m:
        hit = [d for d in MODULE_DIRS if os.path.basename(d) == m.group(1)]
        out = hit[:1] + [d for d in out if d not in hit]
    return out


MODULE_DIRS = [os.path.join(top, cat, code) for top in PRODUCT_FOLDERS if os.path.isdir(P.full(top))
               for cat in sorted(os.listdir(P.full(top))) if os.path.isdir(P.full(top, cat))
               for code in sorted(os.listdir(P.full(top, cat))) if os.path.isdir(P.full(top, cat, code))]


def files_in(d):
    """The pictures of a folder and of its kind folders (a module repo keeps them in PHOTOS/, MANUALS/, SCHEMATICS/…)."""
    full, out = P.full(d), []
    for dp, dns, fns in os.walk(full):
        dns[:] = [x for x in dns if not x.startswith(("_", ".")) and x != "SOFTWARE"]
        out += [os.path.join(d, os.path.relpath(os.path.join(dp, f), full)) for f in fns
                if f.lower().endswith(IMG + (".pdf",)) and os.path.getsize(os.path.join(dp, f)) > 40_000]
    return sorted(out, key=lambda p: (-score(os.path.basename(p)), p))


STACK_SIZES = (2, 3, 4, 2, 4, 3)      # stack-ups take turns at these sizes, so no two in a row look alike


def stack_dirs(title, pics, specs, more=()):
    """The folders a beat's stack-ups draw on: the modules it is about, then its pulls and its own pictures' folders."""
    out = folders_of(title, pics, specs)
    for sp in [sp if isinstance(sp, str) else sp[0] for sp in list(specs) + list(more)] + [p for p, _ in pics]:
        d = sp if os.path.isdir(P.full(sp)) else os.path.dirname(sp)
        if d and d not in out and os.path.isdir(P.full(d)):
            out.append(d)
    return out


def stackup(n, dirs, shown, state, kind="triple", pages=False):
    """A stack-up: two to four photos sharing the frame, none shown before in the episode and no two alike. Matching photos
    first: as many as it wants from one module's folder; else the beat's folders together. None when there are not two.
    pages: pages and drawings will do as well as photos (b-roll, when the photos have run out)."""
    want = STACK_SIZES[state["k"] % len(STACK_SIZES)]
    pools = []
    for d in dirs[:24]:
        pool, alike = [], Shown()
        for f in files_in(d)[:16]:
            if len(pool) < 4 and (is_photo(f) or pages and is_image(f)) and aspect(f) and not shown.has(f) and not alike.has(f):
                pool.append(f); alike.add(f)
        if pool:
            pools.append((d, pool))
        if len(pool) >= want:        # a full set of matching photos: enough looking
            break
    full = max(pools, key=lambda dp: len(dp[1]), default=(None, []))
    if len(full[1]) >= 2:
        group = full[1][:want]
    else:                       # not two in any one folder: one from each
        group, alike = [], Shown()
        for _, pool in pools:
            if len(group) < want and not alike.has(pool[0]):
                group.append(pool[0]); alike.add(pool[0])
        if len(group) < 2:
            return None
    for f in group:
        shown.add(f)
    state["k"] += 1
    names = sorted({f.split("/")[-2] for f in group})
    return dict(beat=n, kind=kind, srcs=group, caption=" · ".join(names), auto=True)


def beauty(n, title, pics, specs, room_for, shown, state):
    """Up to room_for beauty shots for a beat: a drawing-to-module cross-fade, then up to two stack-ups of matching photos."""
    shots, folders = [], folders_of(title, pics, specs)[:6]
    if room_for >= 1:
        for d in folders:
            if d in state["xfaded"]:
                continue
            fs = files_in(d)
            docs = sorted((f for f in fs if is_doc(f) and not _search(PRIVATE, f) and not shown.has(f)),
                          key=lambda f: (not re.search(r"FRONT PANEL", f, re.I), not re.search(r"SCHEMATIC|SPEC|INFORMATION", f, re.I)))
            photos = [f for f in fs if is_photo(f) and aspect(f) and not shown.has(f)]
            if docs and photos:
                code = os.path.basename(d)
                state["xfaded"].add(d)
                shown.add(docs[0]); shown.add(photos[0])
                shots.append(dict(beat=n, kind="xfade", srcs=[docs[0], photos[0]], caption=f"{code}: from the drawing to the module", auto=True))
                break
    dirs = stack_dirs(title, pics, specs)
    while len(shots) < room_for and sum(s["kind"] == "triple" for s in shots) < 2:
        st = stackup(n, dirs, shown, state)
        if not st:
            break
        shots.append(st)
    return shots


GENERIC = re.compile(r"(?i)^(" + "|".join(_words("generic_names", ("img", "dsc", "dscn", "p", "scan", "file", "image", "picture",
                                                                   "photo", "untitled", "copy", "doc"))) + r"|\d+|[_\-\s.]+)+$")


def weak(rel):
    """A pulled picture that says little: not a photo, and a name with nothing in it (IMG_1300, 20170522_121429_001)."""
    parts = [t for t in os.path.splitext(os.path.basename(rel))[0].split(" - ") if not re.fullmatch(r"(19|20)(\d\d|xx)", t)]
    folder = rel.split("/")[-2]
    rest = " ".join(t for t in parts if t != folder and t.upper() != "DOC")
    plain = not rest.strip() or bool(GENERIC.match(re.sub(r"-?\d{4}-\d{2}-\d{2}", "", rest)))
    return plain and score(os.path.basename(rel)) <= 3 and not is_photo(rel)


PRIVATE = _rx("private", r"(?i)\.(eml|msg)$")      # never shown in a cross-fade


DRAWN = _rx("drawn", r"LAYOUT|OUTLINE|FRONT PANEL|WIRING|DIAGRAM|FUNCTIONAL", re.I)


def kind_of(rel):
    """Which kind of picture it is, for the mix (style.json "mix"): photo, product, schematic, drawing or page."""
    name = os.path.basename(rel)
    if re.search(r"SCHEMATIC", name, re.I):
        return "schematic"
    if rel in DRAWINGS or _search(DRAWN, name):
        return "drawing"
    mean, dark, colour = looks(rel)                 # a photo by how it looks (archive names call every document "DOC")
    if not is_image(rel) or _search(PAGE_NAME, name) or (mean >= .85 and dark < .02) or colour <= .01:
        return "page"
    return "product" if rel.startswith(tuple(f + "/" for f in PRODUCT_FOLDERS)) else "photo"


def gather(specs, n, used, tally=None, shares=None):
    """Up to n pictures from the specs, best first, taking turns between the folders so one doesn't crowd out the rest.
    With a mix (shares of each kind, and the tally of kinds the episode has so far) it takes the kind the episode is most
    short of each time, so the episode comes out near its mix."""
    pools = [candidates(s) for s in specs]
    order, seen = [], set()
    while any(pools) and len(order) < max(n * 6, 24):        # the candidates in turn-taking order
        for pool in pools:
            while pool:
                p = pool.pop(0)
                k = norm(os.path.basename(p))
                if k not in seen and not used.has(p):
                    seen.add(k); order.append(p)
                    break
    got = []
    while len(got) < n and order:
        if shares:
            kinds = {}
            for p in order:
                kinds.setdefault(kind_of(p), p)
            total = sum(tally.values()) + 1
            pick = max(kinds, key=lambda k: (shares.get(k, 0) * total - tally.get(k, 0), -order.index(kinds[k])))
            p = kinds[pick]
            tally[pick] = tally.get(pick, 0) + 1
        else:
            p = order[0]
        order.remove(p)
        if used.has(p):             # alike one already taken (the same scan under another name)
            continue
        used.add(p); got.append(p)
    return got


CAPS = [(r"\bDRN\b\.?\s*", "drawn by "), (r"\bENG\b\.?\s*", "eng. "), (r"\bCKD\b\.?\s*", "checked by "), (r"\bISS\b\.?\s*", "issue ")]


def _people():
    """The library's table of initials on the drawings (style.json library.people): {'ELJ': 'Eugene L. Johnson', …}."""
    try:
        return {k: v["name"] for k, v in json.load(open(P.full(_lib("people", "timelines/people.json")), encoding="utf-8"))["people"].items()}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


PEOPLE = _people()
CAPTION_SKIP = set(_words("caption_skip", ("DOC", "Archived", "promo", "PHOTO")))   # file-name tokens a caption leaves out
CODE_FOLDER = _rx("code_folder", r"^[A-Z]{1,3}\d")      # a folder named by a model code: the caption leads with it


def caption_for(path):
    """A readable caption from an archive file name: '1974 - M460M - 460-04-028 - INPUT MODULE FRONT PANEL.jpg'
    -> 'M460M · 460-04-028 · Input Module Front Panel · 1974|7'."""
    parts = os.path.splitext(os.path.basename(path))[0].split(" - ")
    year = int(parts[0]) if re.fullmatch(r"(19|20)\d\d", parts[0]) else None
    if re.fullmatch(r"(19|20)(\d\d|xx)", parts[0]):
        parts = parts[1:]
    folder = path.split("/")[-2]
    code = folder if CODE_FOLDER and CODE_FOLDER.match(folder) else ""
    keep = []
    for t in parts:
        if t in CAPTION_SKIP or t == code:
            continue
        who = re.fullmatch(r"(DRN|ENG|CKD|APP)\.?\s+([A-Z]{2,4})", t)      # a title block's initials: the person's name
        if who:
            keep.append({"DRN": "drawn by", "ENG": "engineered by", "CKD": "checked by", "APP": "approved by"}[who.group(1)] + " " +
                        PEOPLE.get(who.group(2), who.group(2)))
            continue
        if t.isupper() and len(t) > 4:
            t = t.title()
        for a, b in CAPS:
            t = re.sub(a, b, t)
        t = re.sub(r"\b(drawn by|eng\.|checked by) ([A-Z]{2,4})\b", lambda m: f"{m.group(1)} {PEOPLE.get(m.group(2), m.group(2))}", t)
        keep.append(t)
    text = " · ".join(([code] if code else []) + keep)
    return (text + (f" · {y(year)}" if year else ""))[:140]


TRACES = None


def trace_for(path):
    """The traced CAD of a drawing, when the tracer made one and the sheet was not turned."""
    global TRACES
    if TRACES is None:
        TRACES = {}
        tdir = P.full("_catalog", "traces")
        for f in sorted(os.listdir(tdir)) if os.path.isdir(tdir) else []:
            if f.endswith(".json"):
                TRACES.update(json.load(open(os.path.join(tdir, f))))
    t = TRACES.get(path)
    if not t:
        return None
    svg = P.full("_traces", t[0] + ".svg")
    if not os.path.exists(svg):
        return None
    text = open(svg, encoding="utf-8").read()
    # the lift draws the tracer's centre lines; only upright sheets that have them
    return svg if 'data-rotate="0"' in text[:400] and 'class="cl-' in text else None
