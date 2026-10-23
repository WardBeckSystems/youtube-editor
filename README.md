# youtube-editor: the Ward-Beck series editor and build

The tools that make the "Unmistakably Ward-Beck" YouTube series from the WBSps.ca archive. The episodes themselves (scripts,
edit decision lists, your edits) are in their own repository, `YOU_TUBE`; the pictures are the archive's, in `2026/`.

| File | What |
|---|---|
| `editor.py` | The editor's server: `python3 editor.py` opens `spript editor.html` at http://127.0.0.1:8767/editor/ |
| `spript editor.html` | The episode editor: the timeline, the shots, their pictures and moves; saves to `Episode …/edits.json` |
| `build_series.py` | Builds the series: script, viewing page, shot list and edit decision list; `--no-video` plans only, `--episode 2.1` one episode |
| `video.py` | Renders the shots, voices the script (Piper) and stitches the episode |
| `edl_history.py` | The kept versions of each edit decision list, and what changed between them |
| `style.py` | Reads the series' style guide, `YOU_TUBE/style.json` |
| `paths.py` | Where the series and the archive are |

## Where things are

By default the three folders sit side by side:

    WBSps.ca/youtube-editor   this repository
    WBSps.ca/YOU_TUBE         the series: an episode per folder
    WBSps.ca/2026             the archive

Set `WBS_SERIES` or `WBS_ARCHIVE` to use other places. Episodes name every file as if the series sat inside the archive at
`YOU_TUBE/`, so `Products/…` is an archive picture and `YOU_TUBE/Episode 1 - …/video/voice.wav` is in the series; the
editor's server serves the same names.

## Not in git

The voices and the TTS program (`.tts/`, about 430 MB), the face models (`.models/`), the picture-look cache, the render
queue and the logs stay on this disk. The rendered video and the pictures stay offline too, in `YOU_TUBE` and `2026`.

Needs: Python 3, ffmpeg, ImageMagick, OpenCV (`python3-opencv`), Piper in `.tts/bin/piper` with its voices in `.tts/voices/`.
