"""Where the editor finds its work: a PROJECT and a media LIBRARY.

The project is a folder with a style.json and one folder per episode (a video); the library is the picture archive the
episodes show. Set them with APK_VIDEO_PROJECT and APK_VIDEO_LIBRARY. WBS_SERIES and WBS_ARCHIVE are read when those are
not set, and with neither the editor looks where it is checked out: inside the project (the series repository carries it
as the submodule YOU_TUBE/youtube-editor, so the project is .. and the library ../../2026), else beside it as ../YOU_TUBE
and ../2026 (the layout the editor grew up in), so a checkout that worked before still does.

Episodes name every file by one path, as if the project sat inside the library under its MOUNT name (style.json
"project": {"mount": …}, else the project folder's own name): 'Products/…' is a picture in the library,
'YOU_TUBE/Episode 1 - …/video/voice.wav' is in the project. rel() and full() turn those names into files and back; the
editor's web server and the bus worker serve the same names. Names written under an older layout keep working: the
prefixes in style.json "project": {"strip_prefixes": […]} are taken off before a name is looked up.

STATE (APK_VIDEO_STATE, else this folder) holds what the editor keeps between runs: the logs, the render queue, the
picture-look cache and editor_data.js."""
import json, os

EDITOR = os.path.dirname(os.path.abspath(__file__))


def _env(*names):
    return next((os.environ[n] for n in names if os.environ.get(n)), None)


_INSIDE = os.path.isfile(os.path.join(EDITOR, '..', 'style.json'))   # checked out inside the project (a submodule)
_HOME = os.path.join(EDITOR, '..') if _INSIDE else os.path.join(EDITOR, '..', 'YOU_TUBE')
PROJECT = os.path.abspath(_env('APK_VIDEO_PROJECT', 'WBS_SERIES') or _HOME)
LIBRARY = os.path.abspath(_env('APK_VIDEO_LIBRARY', 'WBS_ARCHIVE') or os.path.join(_HOME, '..', '2026'))
STATE = os.path.abspath(_env('APK_VIDEO_STATE') or EDITOR)
SERIES, ARCHIVE = PROJECT, LIBRARY        # the names the build and the editor were written with


def _project_settings():
    """style.json's "project" section: how the project is named among the library's paths."""
    try:
        with open(os.path.join(PROJECT, 'style.json'), encoding='utf-8') as f:
            got = json.load(f).get('project') or {}
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


_SETTINGS = _project_settings()
SERIES_AS = str(_SETTINGS.get('mount') or os.path.basename(PROJECT))   # the project's name among the library's paths
STRIP = tuple(p for p in _SETTINGS.get('strip_prefixes') or () if isinstance(p, str) and p)
LOGS = os.path.join(STATE, 'logs')
os.makedirs(LOGS, exist_ok=True)


def full(*parts):
    """The file a path names: a project path, else one in the library."""
    rel = os.path.join(*parts) if parts else ''
    for prefix in STRIP:                 # names written under an older layout (style.json project.strip_prefixes)
        if rel.startswith(prefix):
            rel = rel[len(prefix):]
            break
    if rel == SERIES_AS or rel.startswith(SERIES_AS + '/'):
        return os.path.join(PROJECT, rel[len(SERIES_AS) + 1:])
    return os.path.join(LIBRARY, rel)


def rel(path):
    """The name of a file: <mount>/… in the project, else its path in the library."""
    path = os.path.abspath(path)
    if path == PROJECT or path.startswith(PROJECT + os.sep):
        return os.path.join(SERIES_AS, os.path.relpath(path, PROJECT)).replace(os.sep, '/')
    return os.path.relpath(path, LIBRARY).replace(os.sep, '/')
