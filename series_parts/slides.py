# build_series.py, stage 2 of 3: the slides: room, build_slides, and your edits (load_edits, edit_beats, edit_slides).
# Not a module of its own: build_series.py runs this file in its own namespace, after the stages before it, so it
# uses build_series.py's imports and settings as they are (see build_series.py, 'the stages').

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
