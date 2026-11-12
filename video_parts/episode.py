# video.py, stage 7 of 7: the episode: dissolve, render_episode (the shots in parallel, then the stitch).
# Not a module of its own: video.py runs this file in its own namespace, after the stages before it, so it uses
# video.py's imports and settings as they are and everything it defines is video.<name> (see video.py, 'the stages').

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
