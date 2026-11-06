#!/usr/bin/env python3
"""Build a project's videos: per episode a script (Markdown), viewing page (HTML) and shot list (CSV).

Every picture is a path relative to the library's root (see paths.py). The build stops if one is missing.
What is particular to one project (its titles, output names and how its library's file names read) is in its
style.json ("series", "project", "heuristics", "library"); the code holds generic defaults.
Each episode is also an edit decision list (Episode …/edl.json and episode.edl): script, shots, moves and the words they cut on.
Run:   python3 build_series.py                  (--no-video: the pages and the edit decision lists only; --episode 2.1: just that one)
Edit:  python3 editor.py                        ('spript editor.html': your changes go to Episode …/edits.json, applied here)
"""
import csv
import json
import re
import html
import os
import shutil
import subprocess
import sys
from urllib.parse import quote

import edl_file
import paths as P
TOOLS = P.EDITOR      # youtube-editor/: the build tools
HERE = P.SERIES       # the project: an episode per folder
ROOT = P.ARCHIVE      # the media library


def y(year):
    """A year as the project writes it: YYYY, or YYYY|n with n the years since style.json heuristics.year_epoch."""
    return f"{year}|{year - YEAR_EPOCH}" if YEAR_EPOCH is not None else f"{year}"


# ---------------------------------------------------------------------------
# The series. Each episode: timeline rows (year, event, media) and script beats
# (title, voice-over, pictures shown). Pictures are (path, caption).
# ---------------------------------------------------------------------------

import style as style_guide      # <project>/style.json: the settings the episodes share

STYLE = style_guide.load()
_SERIES = STYLE.get("series") or {}
SERIES_TITLE = _SERIES.get("title") or P.SERIES_AS
SERIES_SUB = _SERIES.get("subtitle", "")
AUTHOR = _SERIES.get("author", "")
SITES = _SERIES.get("sites", "")
VIDEO_SERIES = _SERIES.get("video_prefix") or SERIES_TITLE      # the videos' file names start with this
CLOSING_SUB = _SERIES.get("closing_sub", "{sites}").format(sites=SITES, title=SERIES_TITLE, author=AUTHOR)   # the last card
FOOTER = _SERIES.get("footer", "Built by build_series.py · {sites}").format(sites=SITES, title=SERIES_TITLE, author=AUTHOR)
OVERVIEW = _SERIES.get("overview_name", "Series")     # the project's overview: <OVERVIEW>.md and .html (and index.html)


def _rx(key, default, flags=0):
    """A heuristic regex from style.json, or None when it is empty (nothing matches)."""
    v = style_guide.heuristic(STYLE, key, default)
    return re.compile(v, flags) if v else None


def _words(key, default):
    """A heuristic word list: the generic default and style.json's <key>_extra."""
    return list(default) + list(style_guide.heuristic(STYLE, key + "_extra", []))


def _search(rx, text):
    return bool(rx and rx.search(text))


def _lib(key, default):
    """A file of the library's own (style.json "library": {key: path}); '' for none."""
    v = (STYLE.get("library") or {}).get(key, default)
    return v or ""


YEAR_EPOCH = style_guide.heuristic(STYLE, "year_epoch", None)
PRODUCT_FOLDERS = tuple(style_guide.heuristic(STYLE, "product_folders", []))   # top folders of product and module photos

# ---------------------------------------------------------------------------
# Each episode lives in its own folder: Episode N - Title/episode.py holds all of it — EPISODE (script and timeline),
# PULLS and FILL (the archive folders its beats take more pictures from) and CIRCUITS (its "Inside the …" beats) —
# with its edits.json from the editor, and what the build makes for it.

EPISODES = []      # in episode order
PULLS = {}         # episode number -> {beat-title prefix: archive folders to pull from}
FILL = {}          # episode number -> folders that top up its beats with time to spare


def apply_titles():
    """Your episode titles (titles.json, from the editor: {episode number: title}). An episode's folder and video are named
    by its title, so a retitled episode's folder is renamed to match, with everything in it."""
    try:
        titles = json.load(open(os.path.join(HERE, "titles.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return
    for ep in EPISODES:
        new = (titles.get(num_s(ep)) or "").strip()
        if not new or new == ep["title"]:
            continue
        old_dir, old_video = os.path.join(HERE, ep_dir(ep)), os.path.join(HERE, "Videos", video_name(ep))
        ep["title"] = new
        if os.path.exists(old_video) and not os.path.exists(os.path.join(HERE, "Videos", video_name(ep))):
            os.rename(old_video, os.path.join(HERE, "Videos", video_name(ep)))
        if os.path.isdir(old_dir) and not os.path.exists(os.path.join(HERE, ep_dir(ep))):
            os.rename(old_dir, os.path.join(HERE, ep_dir(ep)))
            for f in os.listdir(os.path.join(HERE, ep_dir(ep))):     # its video, by the old name
                if f == os.path.basename(old_dir) + ".mp4":
                    os.rename(os.path.join(HERE, ep_dir(ep), f), os.path.join(HERE, ep_dir(ep), ep_dir(ep) + ".mp4"))


def load_episodes():
    """Every Episode …/episode.py."""
    for d in sorted(os.listdir(HERE)):
        f = os.path.join(d, "episode.py")
        if d.startswith("Episode ") and os.path.isfile(os.path.join(HERE, f)):
            space = {}
            try:
                exec(open(os.path.join(HERE, f), encoding="utf-8").read(), space)
            except Exception as e:          # a draft that does not run yet is left out, not the whole build
                print(f"skipped {f}: {e!r}"[:200])
                continue
            ep = dict(space["EPISODE"], circuits=space.get("CIRCUITS", []), style=style_guide.load(space.get("STYLE")))
            EPISODES.append(ep)
            PULLS[ep["num"]] = space.get("PULLS", {})
            FILL[ep["num"]] = space.get("FILL", [])
    EPISODES.sort(key=lambda ep: ep["num"])


load_episodes()


# ---------------------------------------------------------------------------

# Circuit descriptions: for the modules each episode looks inside, narration written from the CIRCUIT DESCRIPTION
# pages of Ward-Beck's own manuals (episode.py CIRCUITS: [{code, title, narration, sources, pictures, cut?, after?}]).
# Each becomes an "Inside the …" beat, placed after the first beat that names the module (else before the closing beat).
CIRCUIT_TITLES = set()
CODE_VARIANT = _rx("code_variant", "")      # a module code whose trailing letters name a variant (M460M is an M460)


def apply_circuits():
    CIRCUIT_TITLES.update(it.get("title") or f"Inside the {it['code']}" for ep in EPISODES for it in ep.get("circuits", []))
    for ep in EPISODES:
        for it in ep.get("circuits", []):
            if it.get("cut"):          # held back to keep the episode near ten minutes
                continue
            pics = [(p, c) for p, c in it.get("pictures", []) if os.path.exists(P.full(p))]
            beat = (it.get("title") or f"Inside the {it['code']}", it["narration"], pics)
            code = it["code"].split("/")[0].strip()
            base = re.sub(r"[A-Z]+$", "", code) if _search(CODE_VARIANT, code) else code
            names = [n for n in (code, base) if n]
            after = it.get("after")       # a beat title to follow, when the module is not named where it belongs
            at = next((i + 1 for i, (t, x, pp) in enumerate(ep["beats"])
                       if (after and t.startswith(after)) or (not after and t not in CIRCUIT_TITLES
                           and any(n in t or n in x or any(n in q for q, _ in pp) for n in names))), None)
            if at is None:
                at = max(1, len(ep["beats"]) - 1)
            while at < len(ep["beats"]) and ep["beats"][at][0] in CIRCUIT_TITLES:
                at += 1        # after any circuit beats already placed there, in order
            ep["beats"].insert(at, beat)


apply_circuits()


# Extra archive material per beat, pulled in automatically, as many as the beat's voice has time for.
# A spec is a folder or file (relative to 2026/), or (folder, regex on the file name). Missing folders are skipped.
PER_BEAT = 6
WPM = STYLE["pace"]["words_per_minute"]      # the scratch voice's pace, near enough, to plan shots before the voice exists
TARGET = STYLE["pace"]["target_minutes"] * 60  # seconds: each episode aims for this
SHOT = STYLE["pace"]["shot"]                   # seconds a picture holds, on average (cut on the words that name them)

IMG = ('.jpg', '.jpeg', '.png')


def is_image(p):
    return bool(p) and p.lower().endswith(IMG)


def showable(p):
    return bool(p) and p.lower().endswith(IMG + ('.pdf',))


def words(text):
    return len(text.split())


def safe(name):
    return "".join(c if c.isalnum() or c in " .,-_()'" else "-" for c in name).strip()[:90]


def num_s(ep):
    return f"{ep['num']:g}"


def ep_dir(ep):
    return f"Episode {num_s(ep)} - {safe(ep['title'])}"


def video_name(ep):
    """The episode's file in Videos/: '<series.video_prefix> - Episode 1 - A Sound Idea.mp4'."""
    return f"{VIDEO_SERIES} - {ep_dir(ep)}.mp4"


def vo_words(ep):
    return sum(words(b[1]) for b in ep["beats"])


def check_paths():
    missing = []
    for ep in EPISODES:
        refs = [p for _, _, p in ep["timeline"] if p] + [p for _, _, pics in ep["beats"] for p, _ in pics]
        missing += [p for p in refs if not os.path.exists(P.full(p))]
    if missing:
        sys.exit("Missing media:\n  " + "\n  ".join(missing))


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
    full = P.full(d)
    return sorted((os.path.join(d, f) for f in os.listdir(full) if f.lower().endswith(IMG + (".pdf",))
                   and os.path.getsize(os.path.join(full, f)) > 40_000), key=lambda p: (-score(os.path.basename(p)), p))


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


def room(ep):
    """Pictures each beat has time for: its voice (a little stretched toward the target length), in shot-long shots, less its
    title card (the episode's style: pace)."""
    pace = ep["style"]["pace"]
    secs = [words(re.sub(r"\[[^\]]*\]", "", text)) * 60 / pace["words_per_minute"] + pace.get("lead", .6) + pace.get("tail", 1.6) for _, text, _ in ep["beats"]]
    stretch = min(1.15, max(1.0, pace["target_minutes"] * 60 / sum(secs)))
    return [max(1, int(stretch * t // pace["shot"]) - 1) for t in secs]


def build_slides(ep):
    """Title card per beat, the beat's chosen pictures, then archive material pulled for it, as many as its voice has time for."""
    pulls, used = PULLS.get(ep["num"], {}), Shown()
    shares, tally = style_guide.mix(ep["style"]), {}      # the episode's picture mix, and how far along it is
    for _, _, pics in ep["beats"]:
        for p, _ in pics:
            if showable(p):
                tally[kind_of(p)] = tally.get(kind_of(p), 0) + 1
    named = []           # the script's pictures, each once: one it names again (or one alike) is not shown again
    for _, _, pics in ep["beats"]:
        named.append([(p, c) for p, c in pics if showable(p) and not used.has(p)])
        for p, _ in named[-1]:
            used.add(p)
    per, fits, state = [], room(ep), dict(xfaded=set(), k=0)
    for n, (title, text, pics) in enumerate(ep["beats"], 1):
        specs = next((v for k, v in pulls.items() if title.startswith(k)), [])
        mine = [dict(beat=n, kind="pic", src=p, caption=c, auto=False) for p, c in named[n - 1]][:fits[n - 1]]
        fancy = beauty(n, title, pics, specs, min(3, fits[n - 1] - min(len(mine), 1)), used, state)
        mine = mine[:max(1, fits[n - 1] - len(fancy))] if mine else mine
        extra = gather(specs, min(PER_BEAT, fits[n - 1] - len(mine) - len(fancy)), used, tally, shares)
        auto = []
        for p in extra:      # a pulled picture that says little gives way to b-roll: a stack-up of matching photos
            st = stackup(n, stack_dirs(title, pics, specs, FILL.get(ep["num"], [])), used, state) if weak(p) else None
            auto.append(st or dict(beat=n, kind="pic", src=p, caption=caption_for(p), auto=True))
        # the cross-fade after the first picture, the triple-up to close the beat
        stacks = [f for f in fancy if f["kind"] == "triple"]     # one stack-up after the beat's first pictures, one to close it
        per.append(mine[:1] + [f for f in fancy if f["kind"] == "xfade"] + mine[1:] + stacks[:-1] + auto + stacks[-1:])
    short = [n for n in range(len(per)) for _ in range(fits[n] - len(per[n]))]
    fill = gather(FILL.get(ep["num"], []), len(short), used, tally, shares)
    for k, p in enumerate(fill):      # top up the beats with time to spare, spread across them
        n = short[(k * len(short)) // len(fill)]
        title, _, pics = ep["beats"][n]
        st = stackup(n + 1, stack_dirs(title, pics, [], FILL.get(ep["num"], [])), used, state) if weak(p) else None
        per[n].append(st or dict(beat=n + 1, kind="pic", src=p, caption=caption_for(p), auto=True))
    # V2: b-roll behind the pictures, a stack-up of matching photos for every BROLL_RUN shots, none shown elsewhere
    # (the chapter's folders first, then any of the episode's)
    import video
    broll, every = [], stack_dirs("", [p for _, _, ps in ep["beats"] for p in ps], [sp for v in pulls.values() for sp in v],
                                  FILL.get(ep["num"], []))
    for n, (title, _, pics) in enumerate(ep["beats"], 1):
        specs = next((v for k, v in pulls.items() if title.startswith(k)), [])
        own = stack_dirs(title, pics, specs, FILL.get(ep["num"], []))
        for _ in range(-(-(len(per[n - 1]) + 1) // video.BROLL_RUN)):
            dirs = own + [d for d in every if d not in own]
            st = stackup(n, dirs, used, state, kind="broll") or stackup(n, dirs, used, state, kind="broll", pages=True)
            if not st:
                break
            broll.append(st)
    # each title card is laid over a picture from its chapter: the first one shown (a photo if the chapter has one)
    def under(shots, last=False):
        pics = [s.get("src") or s["srcs"][-1] for s in shots if s["kind"] != "card"]
        pics = [p for p in pics if is_image(p)]
        photos = [p for p in pics if is_photo(p)]
        pick = (photos or pics)[-1 if last else 0] if pics else None
        return P.full(pick) if pick else None

    a, b = ep["span"]
    opener = next((p for _, _, p in ep["timeline"] if p and is_image(p) and is_photo(p)), None)
    slides = [dict(beat=1, kind="card", top=f"{SERIES_TITLE} · Episode {num_s(ep)}", title=ep["title"], sub=f"{y(a)} – {y(b)}",
                   under=P.full(opener) if opener else under(per[0], last=True))]
    for n, (title, _, _) in enumerate(ep["beats"], 1):
        shown = re.sub(r"(?i)^cold open\s*:?\s*", "", title.split("  [")[0]).strip()   # a title says what it is about
        shown = shown[:1].upper() + shown[1:]
        if shown:
            slides.append(dict(beat=n, kind="card", top=f"Episode {num_s(ep)} · {ep['title']}", title=shown, sub="",
                               under=under(per[n - 1])))
        slides += per[n - 1]
    slides.append(dict(beat=len(ep["beats"]), kind="card", top=SERIES_TITLE, title=f"{AUTHOR}",
                       sub=CLOSING_SUB, under=under(per[-1], last=True)))
    for s in slides:
        if s["kind"] == "pic":
            s["src"] = P.full(s["src"])
            s["trace"] = trace_for(P.rel(s["src"]))
        elif s.get("srcs"):
            s["srcs"] = [P.full(p) for p in s["srcs"]]
            s["src"] = s["srcs"][0]
    for b in broll:
        b["srcs"] = [P.full(p) for p in b["srcs"]]
        b["src"] = b["srcs"][0]
    save_looks()
    return slides + broll


# ---------------------------------------------------------------- your edits (editor.py writes <episode>/edits.json)
# {"beats": {beat title: {"text": voice-over}},
#  "shots": {shot id (video.ident): {"drop", "src", "under", "caption", "keys", "ease", "hold", "cue", "turn" (degrees, a quarter turn of the picture), "effect" ("lift": the schematic overlay, "none"),
#                                       "transition" (into this shot: "fadeblack", "wipeleft", "slideleft", "cut"; else a dissolve),
#                                       "beat" (the chapter you moved it to), "srcs" (its panels: 2 to 4 make a stack-up), "layout" ("side", "stack", "half", "grid"),
#                                       and for a card "title", "top", "sub"}},
#  "add":   [{"beat": beat title, "src": archive path, "caption"}, or {"beat", "srcs": [2 to 4 paths], "layout"} for a stack-up],
#  "order": {beat title: [shot ids in the order you want them]}}

EDL_IN = {}         # episode folder -> edits from an EDL named with --edl (the saved file is the source)


def load_edits(ep):
    """Your edits: from an EDL given with --edl, else the newest of the episode's saved EDL (<episode>.edl, episode.edl)
    and its edits.json (edl_file.edits_for)."""
    if ep_dir(ep) in EDL_IN:
        return EDL_IN[ep_dir(ep)]
    try:
        return edl_file.edits_for(os.path.join(HERE, ep_dir(ep)))[0]
    except edl_file.EdlError as e:
        sys.exit(f"{ep_dir(ep)}: its saved EDL: {e} [{e.code}]")


def edit_beats(ep, edits):
    texts = edits.get("beats", {})
    ep["beats"] = [(t, texts.get(t, {}).get("text") or x, p) for t, x, p in ep["beats"]]


def edit_slides(ep, slides, edits):
    import video
    shots, out = edits.get("shots", {}), []
    broll = [s for s in slides if s["kind"] == "broll" and not shots.get(video.ident(s), {}).get("drop")]   # V2 stays as it is
    for s in [s for s in slides if s["kind"] != "broll"]:
        e = shots.get(video.ident(s), {})
        if e.get("drop"):
            continue
        s = dict(s)
        for k in ("caption", "keys", "ease", "hold", "cue", "turn", "effect", "transition"):
            if e.get(k) is not None:
                s[k] = e[k]
        if s["kind"] == "card" and any(e.get(k) is not None for k in ("title", "top", "sub")):
            s["ident"] = video.ident(s)          # still known by the title it was made with
            s.update({k: e[k] for k in ("title", "top", "sub") if e.get(k) is not None})
        if e.get("src") and s["kind"] == "pic" and os.path.exists(P.full(e["src"])):
            s.update(ident=video.ident(s), src=P.full(e["src"]), trace=trace_for(e["src"]))
        if e.get("srcs") and all(os.path.exists(P.full(q)) for q in e["srcs"]) and s["kind"] in ("pic", "triple"):
            paths = [P.full(q) for q in e["srcs"]][:4]      # your panels: two to four make a stack-up
            s["ident"] = video.ident(s)
            if len(paths) > 1:
                s.update(kind="triple", srcs=paths, src=paths[0], trace=None)
            else:
                s.pop("srcs", None)
                s.update(kind="pic", src=paths[0], trace=trace_for(e["srcs"][0]), caption=s.get("caption") or caption_for(e["srcs"][0]))
        if e.get("layout"):
            s["layout"] = e["layout"]
        if e.get("under") and os.path.exists(P.full(e["under"])):
            s["under"] = P.full(e["under"])
        out.append(s)
    titles = [t for t, _, _ in ep["beats"]]
    for a in edits.get("add", []):
        if a.get("srcs") and a.get("beat") in titles and all(os.path.exists(P.full(q)) for q in a["srcs"]):
            n = titles.index(a["beat"]) + 1          # a two- or three-up you added
            paths = [P.full(q) for q in a["srcs"]][:4]
            at = max((i + 1 for i, s in enumerate(out) if s["beat"] == n and s["kind"] != "card"),
                     default=max(i + 1 for i, s in enumerate(out) if s["beat"] == n))
            out.insert(at, dict(beat=n, kind="triple", srcs=paths, src=paths[0], layout=a.get("layout") or None, added=True, auto=False,
                                caption=a.get("caption") or " · ".join(sorted({q.split("/")[-2] for q in a["srcs"]}))))
            continue
        if a.get("beat") not in titles or not showable(a.get("src")) or not os.path.exists(P.full(a["src"])):
            continue
        n = titles.index(a["beat"]) + 1
        at = max((i + 1 for i, s in enumerate(out) if s["beat"] == n and s["kind"] != "card"),
                 default=max(i + 1 for i, s in enumerate(out) if s["beat"] == n))
        out.insert(at, dict(beat=n, kind="pic", src=P.full(a["src"]), caption=a.get("caption") or caption_for(a["src"]),
                            auto=False, added=True, trace=trace_for(a["src"])))
    for i in [i for i, s in enumerate(out) if s["kind"] != "card" and shots.get(video.ident(s), {}).get("beat") in titles]:
        n = titles.index(shots[video.ident(out[i])]["beat"]) + 1      # a shot you moved to another chapter goes in after its pictures
        if out[i]["beat"] == n:
            continue
        s = dict(out.pop(i), beat=n)
        at = max((j + 1 for j, o in enumerate(out) if o["beat"] == n and o["kind"] != "card"),
                 default=max((j + 1 for j, o in enumerate(out) if o["beat"] == n), default=len(out)))
        lead = [j for j, o in enumerate(out) if o["beat"] == n and o["kind"] == "card"]
        if lead and at <= lead[0]:
            at = lead[0] + 1
        out.insert(at, s)
    for title, ids in edits.get("order", {}).items():     # your order for a beat's pictures (cards stay where they are)
        if title not in titles:
            continue
        n = titles.index(title) + 1
        spots = [i for i, s in enumerate(out) if s["beat"] == n and s["kind"] != "card"]
        rank = {k: r for r, k in enumerate(ids)}
        mine = sorted((out[i] for i in spots), key=lambda s: rank.get(video.ident(s), len(rank)))
        for i, s in zip(spots, mine):
            out[i] = dict(s, pinned=True)
    return out + broll


# ---------------------------------------------------------------- documents

BEAUTY = {"xfade": "Cross-fade: drawing to module", "triple": "Stack-up", "broll": "B-roll (V2, behind the pictures)"}


def media_name(i, s):
    if s["kind"] == "card" or s["kind"] in BEAUTY:     # the beauty shots link their archive files
        return None
    return f"{i:03d} - {safe(s['caption'])[:70]}{os.path.splitext(s['src'])[1].lower()}"


def ep_md(ep, slides, href, level=1):
    h = "#" * level
    a, b = ep["span"]
    vo = vo_words(ep)
    out = [f"{h} Episode {num_s(ep)}: {ep['title']} ({y(a)} – {y(b)})", "",
           f"**Runtime target:** {ep['runtime']} · **Voice-over:** ~{vo} words · **Slides:** {len(slides)}", "",
           f"> {ep['logline']}", "", f"{h}# Timeline", "", "| Year | What happened | Media |", "|---|---|---|"]
    for yr, ev, p in ep["timeline"]:
        out.append(f"| {y(yr)} | {ev} | {f'[{os.path.basename(p)}]({href(p)})' if p else '—'} |")
    out += ["", f"{h}# Script and slides", ""]
    for n, (title, text, _) in enumerate(ep["beats"], 1):
        out += [f"{h}## {num_s(ep)}.{n} {title}", "", f"**VO:** {text}", ""]
        for i, s in enumerate(slides, 1):
            if s["beat"] == n and s["kind"] == "pic":
                rel = P.rel(s["src"])
                out.append(f"- Slide {i}: [{s['caption']}]({href(rel, i, s)})" + (" _(pulled from the archive)_" if s.get("auto") else "") +
                           (" · layer lift" if s.get("trace") else ""))
            elif s["beat"] == n and s["kind"] in BEAUTY:
                parts = " → " if s["kind"] == "xfade" else " · "
                out.append(f"- Slide {i}: **{BEAUTY[s['kind']]}**, {s['caption']}: " +
                           parts.join(f"[{os.path.basename(p)}]({href(P.rel(p))})" for p in s["srcs"]))
        out.append("")
    return out


CSS = """
:root{--bg:#f6f4ef;--fg:#1d1c1a;--mut:#6b675f;--card:#fff;--line:#ddd8cc;--acc:#b0412e;--chip:#efe9dc}
@media (prefers-color-scheme:dark){:root{--bg:#151412;--fg:#ece8df;--mut:#a29d92;--card:#1f1d1a;--line:#36332d;--acc:#e0705a;--chip:#2a2722}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 80px}
header h1{font-size:2.2rem;margin:.2em 0 0;letter-spacing:-.01em}header p{color:var(--mut);margin:.3em 0}
nav{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0 8px}nav a{background:var(--chip);color:var(--fg);text-decoration:none;padding:6px 12px;border-radius:999px;font-size:.9rem}
section.ep{margin-top:48px;border-top:3px solid var(--acc);padding-top:12px}
.ep h2{font-size:1.6rem;margin:.2em 0}.meta{color:var(--mut);font-size:.9rem}.log{font-style:italic;margin:.6em 0 1em}
.tl{list-style:none;padding:0;margin:0 0 24px;border-left:2px solid var(--line)}
.tl li{display:grid;grid-template-columns:84px 1fr 72px;gap:12px;align-items:center;padding:8px 0 8px 14px;position:relative}
.tl li:before{content:"";position:absolute;left:-6px;top:50%;width:10px;height:10px;margin-top:-5px;border-radius:50%;background:var(--acc)}
.tl .yr{font-weight:700;font-variant-numeric:tabular-nums}.tl img{width:72px;height:54px;object-fit:cover;border-radius:4px;border:1px solid var(--line)}
.tl .doc{font-size:.75rem;color:var(--mut);word-break:break-all}
.beat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:14px 0}
.beat h4{margin:0 0 6px}.vo{margin:0 0 10px}.vo b{color:var(--acc)}
.pics{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.pics a{color:var(--fg);text-decoration:none;font-size:.8rem}.pics img{width:100%;height:120px;object-fit:cover;border-radius:6px;border:1px solid var(--line);display:block;margin-bottom:4px}
.pics .doc{display:flex;align-items:center;justify-content:center;height:120px;border:1px dashed var(--line);border-radius:6px;margin-bottom:4px;color:var(--mut)}
.pics .auto img{opacity:.92}.pics .n{color:var(--mut)}
.pics .beauty{grid-column:span 2}.pics .set{display:flex;gap:4px}.pics .set img{flex:1;min-width:0}
.pics .xfade .set img:first-child{filter:grayscale(1) contrast(1.1)}.pics .beauty b{color:var(--acc);font-weight:600}
video{width:100%;border-radius:10px;background:#000;margin:8px 0 18px}
footer{margin-top:60px;color:var(--mut);font-size:.85rem}
@media (max-width:560px){.tl li{grid-template-columns:64px 1fr}.tl li>a{display:none}header h1{font-size:1.7rem}}
@media print{nav{display:none}.beat{break-inside:avoid}}
"""


def ep_html(ep, slides, href, video=None):
    e = html.escape
    a, b = ep["span"]
    parts = [f"<section class='ep' id='ep{num_s(ep)}'><div class='meta'>Episode {num_s(ep)} · {y(a)} – {y(b)} · "
             f"target {e(ep['runtime'])} · VO ~{vo_words(ep)} words · {len(slides)} slides</div><h2>{e(ep['title'])}</h2>"
             f"<p class='log'>{e(ep['logline'])}</p>"]
    if video:
        parts.append(f"<video controls preload='metadata' src='{quote(video)}'></video>")
    parts.append("<h3>Timeline</h3><ul class='tl'>")
    for yr, ev, p in ep["timeline"]:
        media = ("<span></span>" if not p else f"<a href='{href(p)}'><img loading='lazy' src='{href(p)}' alt=''></a>" if is_image(p)
                 else f"<a class='doc' href='{href(p)}'>{e(os.path.basename(p))}</a>")
        parts.append(f"<li><span class='yr'>{y(yr)}</span><span>{e(ev)}</span>{media}</li>")
    parts.append("</ul><h3>Script and slides</h3>")
    for n, (title, text, _) in enumerate(ep["beats"], 1):
        parts.append(f"<div class='beat'><h4>{num_s(ep)}.{n} {e(title)}</h4><p class='vo'><b>VO</b> {e(text)}</p><div class='pics'>")
        for i, s in enumerate(slides, 1):
            if s["beat"] == n and s["kind"] in BEAUTY:
                cells = "".join(f"<img loading='lazy' src='{href(P.rel(p))}' alt=''>" if is_image(p) else "<span class='doc'>PDF</span>"
                                for p in s["srcs"])
                parts.append(f"<a class='beauty {s['kind']}' href='{href(P.rel(s['srcs'][-1]))}'><span class='set'>{cells}</span>"
                             f"<span class='n'>{i}.</span> <b>{e(BEAUTY[s['kind']])}</b> {e(s['caption'])}</a>")
                continue
            if s["beat"] != n or s["kind"] != "pic":
                continue
            rel = P.rel(s["src"])
            h = href(rel, i, s)
            thumb = (f"<img loading='lazy' src='{h}' alt=''>" if is_image(rel) else "<span class='doc'>PDF</span>")
            parts.append(f"<a class='{'auto' if s.get('auto') else ''}' href='{h}'>{thumb}<span class='n'>{i}.</span> {e(s['caption'])}</a>")
        parts.append("</div></div>")
    parts.append("</section>")
    return "".join(parts)


def page(title, nav, body):
    e = html.escape
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)}</title><style>{CSS}</style></head><body><main>"
            f"<header><h1>{e(SERIES_TITLE)}</h1><p>{e(SERIES_SUB)}</p><p>Script and timeline by {e(AUTHOR)} · {e(SITES)}</p></header>"
            f"<nav>{nav}</nav>{body}<footer>{e(FOOTER)}</footer></main></body></html>")


GENERATED = {"script.md", "script.html", "shot_list.csv", "media"}


def tidy_stale(current):
    """Remove episode folders this build no longer makes, but only when nothing in them is yours."""
    for d in os.listdir(HERE):
        full = os.path.join(HERE, d)
        if d.startswith("Episode ") and os.path.isdir(full) and d not in current:
            if set(os.listdir(full)) <= GENERATED:
                shutil.rmtree(full)
            else:
                print(f"left {d}: it holds files this build did not make")


def build_episode(ep, slides):
    d = os.path.join(HERE, ep_dir(ep))
    media = os.path.join(d, "media")
    if os.path.isdir(media):
        shutil.rmtree(media)          # made by this build, named by slide number
    os.makedirs(media)
    names = {}
    for i, s in enumerate(slides, 1):
        name = media_name(i, s)
        if name:
            shutil.copy2(s["src"], os.path.join(media, name))
            names[i] = name

    def href(p, i=None, s=None):
        return "media/" + quote(names[i]) if i in names else "../../" + quote(p)

    with open(os.path.join(d, "script.md"), "w") as f:
        f.write("\n".join(ep_md(ep, slides, href) + ["", f"_{SERIES_TITLE}_ · {AUTHOR} · {SITES}"]))
    nav = "<a href='../index.html'>← Series</a>" + "".join(
        f"<a href='../{quote(ep_dir(o))}/script.html'>{num_s(o)}. {html.escape(o['title'])}</a>" for o in EPISODES)
    video = ep_dir(ep) + ".mp4"
    with open(os.path.join(d, "script.html"), "w") as f:
        f.write(page(f"Episode {num_s(ep)}: {ep['title']}", nav, ep_html(ep, slides, href, video if os.path.exists(os.path.join(d, video)) else None)))
    with open(os.path.join(d, "shot_list.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["slide", "beat", "kind", "caption", "media_file", "archive_file", "layer_lift"])
        for i, s in enumerate(slides, 1):
            w.writerow([i, s["beat"], s["kind"], s.get("caption") or s.get("title"), names.get(i, ""),
                        " | ".join(P.rel(p) for p in s.get("srcs") or [s["src"]]) if s.get("src") else "",
                        "yes" if s.get("trace") else ""])
    return d


def build_overview(all_slides):
    md = [f"# {SERIES_TITLE}", "", f"_{SERIES_SUB}_", "", f"Script and timeline by {AUTHOR} · {SITES}", "", "## Episodes", ""]
    for ep in EPISODES:
        md.append(f"- Episode {num_s(ep)}: [{ep['title']}]({quote(ep_dir(ep))}/script.md) ({y(ep['span'][0])} – {y(ep['span'][1])}) · "
                  f"{len(all_slides[num_s(ep)])} slides · [video](Videos/{quote(video_name(ep))})")
    with open(os.path.join(HERE, OVERVIEW + ".md"), "w") as f:
        f.write("\n".join(md) + "\n")
    nav = "".join(f"<a href='{quote(ep_dir(ep))}/script.html'>{num_s(ep)}. {html.escape(ep['title'])}</a>" for ep in EPISODES)
    rows = "".join(
        f"<section class='ep'><div class='meta'>Episode {num_s(ep)} · {y(ep['span'][0])} – {y(ep['span'][1])} · {len(all_slides[num_s(ep)])} slides</div>"
        f"<h2><a href='{quote(ep_dir(ep))}/script.html'>{html.escape(ep['title'])}</a></h2><p class='log'>{html.escape(ep['logline'])}</p>"
        + (f"<video controls preload='metadata' src='Videos/{quote(video_name(ep))}'></video>"
           if os.path.exists(os.path.join(HERE, "Videos", video_name(ep))) else "") + "</section>"
        for ep in EPISODES)
    for name in ("index.html", OVERVIEW + ".html"):
        with open(os.path.join(HERE, name), "w") as f:
            f.write(page(SERIES_TITLE, nav, rows))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-video", action="store_true", help="scripts, slides and pages only")
    ap.add_argument("--episode", help="only this episode, e.g. 6")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--edl", help="build from this saved EDL's edits (its episode is the one it names); implies --episode")
    args = ap.parse_args()
    if args.edl:
        try:
            got = edl_file.read(args.edl)
        except (OSError, edl_file.EdlError) as e:
            sys.exit(f"{args.edl}: {e} [{getattr(e, 'code', 'video_editor_edl_invalid')}]")
        if got is None:
            sys.exit(f"{args.edl}: no APK-VIDEO-EDIT block in it [video_editor_edl_invalid]")
        EDL_IN[got["episode"]] = got["edits"]
        args.episode = args.episode or got["num"]
    apply_titles()
    check_paths()
    tidy_stale({ep_dir(ep) for ep in EPISODES})
    for stale in ("shot_list.csv",):
        if os.path.exists(os.path.join(HERE, stale)):
            os.remove(os.path.join(HERE, stale))
    all_slides = {}
    for ep in EPISODES:
        edits = load_edits(ep)
        edit_beats(ep, edits)
        slides = edit_slides(ep, build_slides(ep), edits)
        all_slides[num_s(ep)] = slides
        if args.episode and num_s(ep) != args.episode:
            continue
        d = build_episode(ep, slides)
        lifts = sum(1 for s in slides if s.get("trace"))
        print(f"{ep_dir(ep)}: {len(slides)} slides ({lifts} layer lifts), {vo_words(ep)} VO words")
        import video
        video.use_style(ep["style"])
        if args.no_video:        # the edit decision list still, for the editor
            video.plan_episode(d, slides, [(t, x) for t, x, _ in ep["beats"]])
            edl_file.embed(os.path.join(d, "episode.edl"), edl_file.payload(ep_dir(ep), num_s(ep), edits))
        else:
            final = video.render_episode(d, slides, [(t, x) for t, x, _ in ep["beats"]], ep_dir(ep), jobs=args.jobs)
            os.makedirs(os.path.join(HERE, "Videos"), exist_ok=True)
            link = os.path.join(HERE, "Videos", video_name(ep))
            for old in (link, os.path.join(HERE, "Videos", os.path.basename(final))):   # and the old, unprefixed name
                if os.path.exists(old):
                    os.remove(old)
            os.link(final, link)
            edl_file.embed(os.path.join(d, "episode.edl"), edl_file.payload(ep_dir(ep), num_s(ep), edits))
            build_episode(ep, slides)   # again, so its page carries the video
    build_overview(all_slides)
    import editor
    editor.write_editor_data()          # what 'spript editor.html' shows when opened from the disk
    print(f"Wrote index.html and {OVERVIEW}.md/.html" + ("" if args.no_video else "; videos in Videos/"))
