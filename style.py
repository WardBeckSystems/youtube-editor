"""The series' style guide (YOU_TUBE/style.json): the settings every episode shares, with an episode's own STYLE on top."""
import json, os

import paths

PATH = os.path.join(paths.SERIES, 'style.json')


def merged(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = merged(base.get(k, {}), v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def load(over=None):
    """The style guide, with an episode's overrides (its episode.py STYLE) merged in."""
    with open(PATH, encoding='utf-8') as f:
        return merged(json.load(f), over)


def mix(st):
    """The picture mix as shares that add up to 1."""
    m = {k: max(0.0, float(v)) for k, v in st.get('mix', {}).items() if not k.startswith('_')}
    total = sum(m.values()) or 1
    return {k: v / total for k, v in m.items()}
