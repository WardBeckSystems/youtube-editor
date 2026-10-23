"""Where the editor finds its work. The editor (this folder), the series (an episode per folder) and the archive (the
pictures the episodes show) are three folders, by default side by side: WBSps.ca/youtube-editor, WBSps.ca/YOU_TUBE and
WBSps.ca/2026. Set WBS_SERIES or WBS_ARCHIVE to put either somewhere else.

Episodes name every file by one path, as if the series sat inside the archive at YOU_TUBE/: 'Products/…' is a picture in
the archive, 'YOU_TUBE/Episode 1 - …/video/voice.wav' is in the series. rel() and full() turn those names into files and
back; the editor's web server serves the same names."""
import os

EDITOR = os.path.dirname(os.path.abspath(__file__))
SERIES = os.path.abspath(os.environ.get('WBS_SERIES') or os.path.join(EDITOR, '..', 'YOU_TUBE'))
ARCHIVE = os.path.abspath(os.environ.get('WBS_ARCHIVE') or os.path.join(EDITOR, '..', '2026'))
SERIES_AS = 'YOU_TUBE'       # the series' name among the archive's paths
LOGS = os.path.join(EDITOR, 'logs')
os.makedirs(LOGS, exist_ok=True)


def full(*parts):
    """The file a path names: a series path, else one in the archive."""
    rel = os.path.join(*parts) if parts else ''
    if rel.startswith('2026/'):          # names written while the series was reached through a link inside 2026/
        rel = rel[5:]
    if rel == SERIES_AS or rel.startswith(SERIES_AS + '/'):
        return os.path.join(SERIES, rel[len(SERIES_AS) + 1:])
    return os.path.join(ARCHIVE, rel)


def rel(path):
    """The name of a file: YOU_TUBE/… in the series, else its path in the archive."""
    path = os.path.abspath(path)
    if path == SERIES or path.startswith(SERIES + os.sep):
        return os.path.join(SERIES_AS, os.path.relpath(path, SERIES)).replace(os.sep, '/')
    return os.path.relpath(path, ARCHIVE).replace(os.sep, '/')
