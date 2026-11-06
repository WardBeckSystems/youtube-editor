"""The edit decision list's history: each time an episode's edl.json is written over, the old one (with its episode.edl) is
kept in Episode …/history/<time>/, with what changed (delta.json, and delta.md to read). edl_delta.json in the episode's
folder is always the latest change, for the editor's Changes panel. Your edits.json is kept the same way before a save.
"""
import json, os, shutil, time

SKIP = {'rendered', 'shot'}             # what rendering changes, not the edit
FIELDS = ('kind', 'beat', 'src', 'srcs', 'move', 'dur', 'caption', 'layout', 'keys', 'cue')


def mmss(t):
    t = t or 0
    return f'{int(t // 60)}:{t % 60:04.1f}'


def stamp():
    return time.strftime('%Y%m%d-%H%M%S')


def _clean(items):
    return [{k: v for k, v in it.items() if k not in SKIP} for it in items or []]


def _short(v):
    if isinstance(v, list):
        return ' | '.join(os.path.basename(str(x)) for x in v) if all(isinstance(x, str) for x in v) else f'{len(v)} keys'
    if isinstance(v, float):
        return f'{v:.2f}'
    return '' if v is None else os.path.basename(v) if isinstance(v, str) and '/' in v else str(v)


def _label(e):
    return (e.get('caption') or e.get('title') or os.path.basename(e.get('src') or '') or e.get('id') or '')[:80]


def _by_id(items):
    out = {}
    for it in items:
        k = it.get('id') or json.dumps(it.get('srcs') or it.get('src'))
        while k in out:                  # the same picture twice: keep both apart
            k += '+'
        out[k] = it
    return out


def _changes(a, b):
    ch = {}
    for f in FIELDS:
        x, y = a.get(f), b.get(f)
        if f == 'dur':
            if abs((x or 0) - (y or 0)) >= .05:
                ch[f] = [round(x or 0, 2), round(y or 0, 2)]
        elif x != y:
            ch[f] = [x, y] if f != 'keys' else [len(x or []), len(y or [])]
    return ch


def delta(old, new):
    """What changed from one edit decision list to the next, or None when nothing that matters did."""
    oe, ne = _by_id(_clean(old.get('events'))), _by_id(_clean(new.get('events')))
    d = dict(duration=[old.get('duration'), new.get('duration')],
             added=[dict(id=k, n=e.get('n'), beat=e.get('beat'), kind=e.get('kind'), label=_label(e), start=e.get('start')) for k, e in ne.items() if k not in oe],
             removed=[dict(id=k, n=e.get('n'), beat=e.get('beat'), kind=e.get('kind'), label=_label(e)) for k, e in oe.items() if k not in ne],
             changed=[], moved=[], beats=[], broll=dict(added=[], removed=[], changed=[]))
    for k in oe.keys() & ne.keys():
        ch = _changes(oe[k], ne[k])
        if ch:
            d['changed'].append(dict(id=k, n=ne[k].get('n'), label=_label(ne[k]), fields=ch))
    # moved: shots both lists have, in a different order among themselves
    po = [k for k in oe if k in ne]
    pn = [k for k in ne if k in oe]
    rank = {k: i for i, k in enumerate(po)}
    for i, k in enumerate(pn):
        if rank[k] != i and not (i and rank[pn[i - 1]] == rank[k] - 1):     # it moved, not just carried along
            d['moved'].append(dict(id=k, label=_label(ne[k]), was=rank[k] + 1, now=i + 1))
    d['changed'].sort(key=lambda c: c.get('n') or 0)
    ob = {b.get('n'): b for b in old.get('beats') or []}
    for b in new.get('beats') or []:
        a = ob.get(b.get('n'))
        if a is None or a.get('title') != b.get('title') or a.get('text') != b.get('text'):
            d['beats'].append(dict(n=b.get('n'), title=b.get('title'), was=(a or {}).get('text'), now=b.get('text')))
    orl, nrl = _by_id(_clean(old.get('broll'))), _by_id(_clean(new.get('broll')))
    for k, it in nrl.items():
        if k not in orl:
            d['broll']['added'].append(dict(id=k, beat=it.get('beat'), start=it.get('start'), label=_label(it)))
        else:
            ch = {f: [orl[k].get(f), it.get(f)] for f in ('srcs', 'layout', 'caption', 'beat') if orl[k].get(f) != it.get(f)}
            for f in ('start', 'dur'):
                if abs((orl[k].get(f) or 0) - (it.get(f) or 0)) >= .05:
                    ch[f] = [orl[k].get(f), it.get(f)]
            if ch:
                d['broll']['changed'].append(dict(id=k, label=_label(it), fields=ch))
    d['broll']['removed'] = [dict(id=k, beat=it.get('beat'), label=_label(it)) for k, it in orl.items() if k not in nrl]
    dur_moved = abs((old.get('duration') or 0) - (new.get('duration') or 0)) >= .05
    if not (dur_moved or d['added'] or d['removed'] or d['changed'] or d['moved'] or d['beats'] or any(d['broll'].values())):
        return None
    d['summary'] = (f"{mmss(old.get('duration'))} → {mmss(new.get('duration'))}; {len(d['added'])} added, {len(d['removed'])} removed, "
                    f"{len(d['changed'])} changed, {len(d['moved'])} moved, {len(d['beats'])} chapters rewritten, "
                    f"V2 {sum(len(v) for v in d['broll'].values())} changes")
    return d


def to_md(d, title=''):
    out = [f'# Changes{" — " + title if title else ""}', '', f"{d.get('at', '')}  ", d['summary'], '']
    if d['added']:
        out += ['## Added'] + [f"- {e['label']} (chapter {e['beat']}, {e['kind']}, at {mmss(e.get('start'))})" for e in d['added']] + ['']
    if d['removed']:
        out += ['## Removed'] + [f"- {e['label']} (chapter {e['beat']}, {e['kind']})" for e in d['removed']] + ['']
    if d['changed']:
        out += ['## Changed']
        for c in d['changed']:
            out.append(f"- {c['n']}. {c['label']}: " + '; '.join(f'{f} {_short(a)} → {_short(b)}' for f, (a, b) in c['fields'].items()))
        out.append('')
    if d['moved']:
        out += ['## Moved'] + [f"- {m['label']}: {m['was']} → {m['now']}" for m in d['moved']] + ['']
    if d['beats']:
        out += ['## Chapters rewritten'] + [f"- {b['n']}. {b['title']}" for b in d['beats']] + ['']
    br = d['broll']
    if any(br.values()):
        out += ['## V2 b-roll']
        out += [f"- added: {e['label']} (chapter {e['beat']}, at {mmss(e.get('start'))})" for e in br['added']]
        out += [f"- removed: {e['label']}" for e in br['removed']]
        out += [f"- changed: {c['label']}: " + '; '.join(f'{f} {_short(a)} → {_short(b)}' for f, (a, b) in c['fields'].items()) for c in br['changed']]
        out.append('')
    return '\n'.join(out)


def archive_and_delta(ep_dir, new_edl):
    """Before edl.json is written over: keep the old one (and episode.edl) in history/<time>/ with what changed. Returns the
    delta, or None when nothing that matters changed (nothing is kept then)."""
    path = os.path.join(ep_dir, 'edl.json')
    try:
        old = json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return None
    d = delta(old, new_edl)
    if d is None:
        return None
    ts = stamp()
    d['at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    d['stamp'] = ts
    hist = os.path.join(ep_dir, 'history', ts)
    os.makedirs(hist, exist_ok=True)
    for f in ('edl.json', 'episode.edl'):
        if os.path.exists(os.path.join(ep_dir, f)):
            shutil.copy2(os.path.join(ep_dir, f), os.path.join(hist, f))
    with open(os.path.join(hist, 'delta.json'), 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    with open(os.path.join(hist, 'delta.md'), 'w', encoding='utf-8') as f:
        f.write(to_md(d, os.path.basename(ep_dir)))
    with open(os.path.join(ep_dir, 'edl_delta.json'), 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    return d


def archive_edits(ep_dir, names=('edits.json', 'episode.edl')):
    """Before your edits are written over — edits.json, or the saved EDL (episode.edl, whose edit block is the source
    when it is the newer; edl_file.py) — keep the old ones in history/<time>/. The editor page does the same through its
    folder handle before it writes episode.edl (EDITORS.Video js/localProject.js saveEdl)."""
    have = [n for n in names if os.path.exists(os.path.join(ep_dir, n))]
    if not have:
        return
    hist = os.path.join(ep_dir, 'history', stamp())
    os.makedirs(hist, exist_ok=True)
    for n in have:
        shutil.copy2(os.path.join(ep_dir, n), os.path.join(hist, n))


def history(ep_dir, limit=40):
    """The kept versions, newest first: [{stamp, files, summary}]."""
    root = os.path.join(ep_dir, 'history')
    out = []
    for ts in sorted(os.listdir(root), reverse=True)[:limit] if os.path.isdir(root) else []:
        full = os.path.join(root, ts)
        if not os.path.isdir(full):
            continue
        try:
            dl = json.load(open(os.path.join(full, 'delta.json'), encoding='utf-8'))
        except (OSError, ValueError):
            dl = None
        out.append(dict(stamp=ts, files=sorted(os.listdir(full)), summary=(dl or {}).get('summary', ''), delta=dl))
    return out
