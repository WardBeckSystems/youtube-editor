#!/usr/bin/env python3
"""Build a project's videos: per episode a script (Markdown), viewing page (HTML) and shot list (CSV).

Every picture is a path relative to the library's root (see paths.py). The build stops if one is missing.
What is particular to one project (its titles, output names and how its library's file names read) is in its
style.json ("series", "project", "heuristics", "library"); the code holds generic defaults.
Each episode is also an edit decision list (Episode …/edl.json and episode.edl): script, shots, moves and the words they cut on.
Run:   python3 build_series.py                  (--no-video: the pages and the edit decision lists only; --episode 2.1: just that one)
Edit:  python3 editor.py                        ('script-editor.html': your changes go to Episode …/edits.json, applied here)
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


# ---------------------------------------------------------------- the stages
# The rest of the build is its stages, one file each in series_parts/, run here in this order in this script's own
# namespace (one set of settings from style.json for all of them; every name stays where the build had it):
#   pictures   pulling archive material, beauty shots, captions, traces
#   slides     build_slides and your edits (edits.json, or an EDL named with --edl)
#   pages      the episode Markdown and HTML, the overview
_PARTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'series_parts')
for _part in ('pictures', 'slides', 'pages'):
    _path = os.path.join(_PARTS, _part + '.py')
    with open(_path, encoding='utf-8') as _f:
        exec(compile(_f.read(), _path, 'exec'), globals())
del _part, _path, _f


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
    editor.write_editor_data()          # what 'script-editor.html' shows when opened from the disk
    print(f"Wrote index.html and {OVERVIEW}.md/.html" + ("" if args.no_video else "; videos in Videos/"))
