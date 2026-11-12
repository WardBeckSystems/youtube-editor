# video.py, stage 6 of 7: write_edl: edl.json for the editor and episode.edl (CMX 3600) for an NLE.
# Not a module of its own: video.py runs this file in its own namespace, after the stages before it, so it uses
# video.py's imports and settings as they are and everything it defines is video.<name> (see video.py, 'the stages').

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
