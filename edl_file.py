"""The episode's EDL as the one saved file of the edit: CMX 3600 for any NLE, plus the editor's edits in a comment block.

episode.edl is CMX 3600 (video.write_edl: one clip per shot, each dissolving into the next, the voice on A1). CMX cannot
say what the editor needs back — a shot's picture moves (keys), its look, a beat's rewritten text, added shots, the order
you set — so those ride along in comment lines an NLE skips, in this documented, versioned form:

    * APK-VIDEO-EDIT 1 <payload bytes>
    * <base64 of the payload, 76 characters a line>
    * …
    * APK-VIDEO-EDIT-END

The payload is UTF-8 JSON: {"format": "apk-video-edit", "version": 1, "episode": "<episode folder>", "num": "<n>",
"edits": {…edits.json's shape: beats, shots, add, order…}}. The editor page (EDITORS.Video js/edlFile.js) writes and
reads the same block; build_series.py takes its edits from it (load_edits → edits_for: the newest of
<episode>.edl, episode.edl and edits.json, or --edl FILE), and a plan writes episode.edl again with the edits it applied,
so the saved file stays the source.
"""
import base64, json, os, re

FORMAT, VERSION = 'apk-video-edit', 1
BEGIN, END = '* APK-VIDEO-EDIT', '* APK-VIDEO-EDIT-END'
_HEAD = re.compile(r'^\* APK-VIDEO-EDIT (\d+) (\d+)\s*$')


class EdlError(ValueError):
    """The file is not an EDL this editor can read back (problem code video_editor_edl_invalid)."""
    code = 'video_editor_edl_invalid'


def payload(ep_dir_name, num, edits):
    return dict(format=FORMAT, version=VERSION, episode=ep_dir_name, num=str(num), edits=edits or {})


def block(data):
    """The comment lines that carry data."""
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf-8')
    b64 = base64.b64encode(raw).decode('ascii')
    return [f'{BEGIN} {VERSION} {len(raw)}'] + ['* ' + b64[i:i + 76] for i in range(0, len(b64), 76)] + [END]


def strip(text):
    """The EDL without its block (the CMX 3600 part)."""
    out, inside = [], False
    for line in text.split('\n'):
        if _HEAD.match(line):
            inside = True
            continue
        if inside:
            if line.strip() == END:
                inside = False
            continue
        out.append(line)
    while out and out[-1] == '':
        out.pop()
    return '\n'.join(out)


def parse(text):
    """The block's payload, or None when the EDL carries none. Raises EdlError for a block that does not read."""
    lines, start = text.split('\n'), None
    for i, line in enumerate(lines):
        m = _HEAD.match(line)
        if m:
            start, version, size = i, int(m.group(1)), int(m.group(2))
            break
    if start is None:
        return None
    if version > VERSION:
        raise EdlError(f'the EDL was saved by a newer editor (edit block version {version}; this one reads {VERSION})')
    chunks = []
    for line in lines[start + 1:]:
        if line.strip() == END:
            break
        if not line.startswith('* '):
            raise EdlError('the edit block is broken: a line in it is not a comment')
        chunks.append(line[2:].strip())
    else:
        raise EdlError('the edit block has no end line (* APK-VIDEO-EDIT-END): the file was cut short')
    try:
        raw = base64.b64decode(''.join(chunks), validate=True)
    except ValueError as e:
        raise EdlError(f'the edit block is not base64: {e}')
    if len(raw) != size:
        raise EdlError(f'the edit block holds {len(raw)} bytes, its head says {size}: the file was changed or cut short')
    try:
        data = json.loads(raw.decode('utf-8'))
    except ValueError as e:
        raise EdlError(f'the edit block is not JSON: {e}')
    if not isinstance(data, dict) or data.get('format') != FORMAT or not isinstance(data.get('edits'), dict):
        raise EdlError('the edit block is not an apk-video-edit payload')
    return data


def read(path):
    with open(path, encoding='utf-8') as f:
        return parse(f.read())


def embed(path, data):
    """Write data's block into the EDL at path (replacing one it had)."""
    with open(path, encoding='utf-8') as f:
        text = strip(f.read())
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text + '\n\n' + '\n'.join(block(data)) + '\n')


def saved_names(ep_dir):
    """Where the editor saves an episode's EDL: <episode folder name>.edl (the page's default) and episode.edl (the one a
    plan writes, with the edits it applied)."""
    return [os.path.basename(os.path.normpath(ep_dir)) + '.edl', 'episode.edl']


def edits_for(ep_dir):
    """The episode's edits and the file they came from: the newest of the saved EDLs that carry a block and edits.json
    (the standalone editor saves that), else none."""
    cands = [os.path.join(ep_dir, n) for n in saved_names(ep_dir)] + [os.path.join(ep_dir, 'edits.json')]
    for path in sorted((c for c in cands if os.path.exists(c)), key=os.path.getmtime, reverse=True):
        if path.endswith('.json'):
            try:
                with open(path, encoding='utf-8') as f:
                    return json.load(f), path
            except (OSError, ValueError):
                continue
        got = read(path)
        if got is not None:
            return got['edits'], path
    return {}, None
