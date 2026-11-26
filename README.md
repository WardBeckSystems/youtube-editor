# youtube-editor: a project's video editor and build

The tools that make a narrated picture-documentary series: a **project** (a folder with a `style.json` and one folder per
episode: its script, edit decision list and your edits) is cut from a **media library** (the picture archive the
episodes show). They were written for the "Unmistakably Ward-Beck" series (project `YOU_TUBE`, library `2026/`); what is
particular to one project now lives in its `style.json`, and the code holds generic defaults.

| File | What |
|---|---|
| `ops.py` | Everything the editor can be asked to do, once: list and load episodes, browse the library, suggest pictures, save edits, plan, render, preview. `editor.py` and the APK.audio bus worker (EDITORS.Video) both call it |
| `editor.py` | The standalone web server over `ops.py`: `python3 editor.py` opens `script-editor.html` at http://127.0.0.1:8767/editor/ |
| `script-editor.html` | The episode editor: the timeline, the shots, their pictures and moves; saves to `Episode …/edits.json`. Its look is `script-editor.css`; its code `script-editor.js` (state, loading, clock), then `script-editor-viewer.js`, `-timeline.js`, `-inspector.js`, `-saving.js` and `-wiring.js`, loaded in that order. The old name `spript editor.html` redirects |
| `build_series.py` | Builds the project: script, viewing page, shot list and edit decision list; `--no-video` plans only, `--episode 2.1` one episode, `--edl FILE` from a saved EDL. Its stages are in `series_parts/` (`pictures`, `slides`, `pages`), run in its own namespace |
| `video.py` | Renders the shots, voices the script and stitches the episode. Its stages are in `video_parts/` (`pictures`, `shots`, `people`, `voice`, `plan`, `edl`, `episode`), run in its own namespace so every name stays `video.<name>` |
| `voice_bus.py` | The scratch voice from the voice_synth worker over the APK.audio bus, when `APK_VOICE_BUS` is set |
| `edl_file.py` | The saved file of an edit: the episode's CMX 3600 EDL with the edits in a versioned `* APK-VIDEO-EDIT` comment block; the build reads its edits from the newest saved EDL (or `--edl FILE`) |
| `edl_history.py` | The kept versions of each edit decision list (and of the saved EDL), and what changed between them |
| `style.py` | Reads the project's style guide, `<project>/style.json` |
| `paths.py` | Where the project, the library and the editor's own state are |

## Where things are

| Setting | What | When unset |
|---|---|---|
| `APK_VIDEO_PROJECT` | the project folder | `WBS_SERIES`, else `..` when this is checked out inside it, else `../YOU_TUBE` beside it |
| `APK_VIDEO_LIBRARY` | the media library | `WBS_ARCHIVE`, else `2026/` beside the project |
| `APK_VIDEO_STATE` | logs, render queue, picture-look cache, `editor_data.js` | this folder |
| `APK_VOICE_BUS` | the broker (`host` or `host:port`) to ask voice_synth for the scratch voice | Piper in `.tts/` |
| `APK_FILE_STORE` | where voice_synth's wav is read from | `http://Storage-Portal` |
| `APK_TTS_DIR` | Piper and its voices | `.tts/` |
| `APK_VIDEO_MODELS` | OpenCV's face cascades | `.models/`, else OpenCV's own |

So the Ward-Beck checkout works with no settings: this repository is the submodule `youtube-editor/` of the series
(WardBeckSystems/YOU_TUBE), which is the submodule `YOU_TUBE/` of WBSps.ca beside `2026/`. The older layout, the three
folders side by side, still works, as do `WBS_SERIES` / `WBS_ARCHIVE`.

Episodes name every file by one path, as if the project sat inside the library under its mount name: `Products/…` is a
library picture and `YOU_TUBE/Episode 1 - …/video/voice.wav` is in the project.

## The project's style.json

Beside the look, pace, camera, mix and voice:

| Section | Keys |
|---|---|
| `series` | `title`, `subtitle`, `author`, `sites`, `video_prefix` (the videos' file names), `closing_sub` (the last card), `footer` (the pages'), `overview_name` (`<name>.md` / `.html`); `{sites}`, `{title}`, `{author}` fill in |
| `project` | `mount` (the project's name among library paths; default: its folder's name), `strip_prefixes` (taken off older names first) |
| `library` | `drawings_db` (a SQLite title-block catalogue saying which files are drawings), `people` (the initials on drawings) |
| `heuristics` | how the library's file names read: `year_epoch`, `product_folders`, `code_variant`, `score`, `doc_name`, `drawn`, `drawing`, `not_photo_name`, `page_name`, `private`, `code_folder`, `console`, and the `_extra` word lists `generic_names_extra`, `caption_skip_extra`, `not_names_extra`, `stop_caps_extra`, `suggest_stop_extra` |

Every key is optional. `YOU_TUBE/style.json` carries the Ward-Beck values, and its build is byte-identical to the one
before they moved there.

## Not in git

The voices and the TTS program (`.tts/`, about 430 MB), the face models (`.models/`), the picture-look cache, the render
queue and the logs stay on this disk. The rendered video and the pictures stay offline too, in the project and the
library.

Needs: Python 3, ffmpeg, ImageMagick, OpenCV (`python3-opencv`), and Piper in `.tts/bin/piper` with its voices in
`.tts/voices/` (or the voice_synth worker, with `paho-mqtt`).

## The saved EDL

`Episode …/episode.edl` (written by every plan) and `Episode …/<episode>.edl` (saved by the EDITORS.Video page) are
CMX 3600 with the edits in a comment block NLEs skip:

    * APK-VIDEO-EDIT 1 <payload bytes>
    * <base64 of {"format": "apk-video-edit", "version": 1, "episode", "num", "edits": {…edits.json…}}, 76 a line>
    * APK-VIDEO-EDIT-END

The build takes an episode's edits from the newest of `<episode>.edl`, `episode.edl` and `edits.json` that reads, and
writes the edits it applied back into `episode.edl`, so the saved file stays the one source of the edit. Since this
block, `episode.edl` ends with it (the rest of the build's output is unchanged).

<!-- wiki:smoke -->
**Smoke test** — ✅ PASS 1/1 since 2026-11-12 00:15 EST — [results](Documentation/%F0%9F%A7%A9Manual%20and%20Artifacts/SMOKE.md)
<!-- /wiki:smoke -->
