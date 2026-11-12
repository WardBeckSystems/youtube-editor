"""Render an episode's slides into slow shots, voice the script, and stitch the episode together.

Shots (one per slide, cached by what they are made of, so only new or changed slides are rendered):
  card   a typed title card on paper, slow push in
  push   / pull   a slow zoom in or out on the picture, drifting toward a focal point
  pan_v  a page taller than the screen: fill the width, travel top to bottom
  pan_h  a strip wider than the screen: fill the height, travel left to right
  lift   a drawing the archive has traced: the scan dims and the traced CAD line work lifts off it, with its shadow
Each shot fades in and out of black, carries a small caption, and has no sound (they are clean b-roll as well).

Voice-over (one chunk per beat): vo/recorded/NN.wav if you recorded it, else a scratch voice: the voice_synth worker
over the bus when APK_VOICE_BUS names a broker (voice_bus.py), else Piper (.tts/),
else silence timed at 150 words a minute. Each beat's shots cut on the words that name them (plan_episode), written out as
an edit decision list (edl.json for editor.py, episode.edl for an NLE); stitched: shots back to back, the voice under them.
"""
import hashlib, json, math, os, re, shutil, subprocess, time, wave
from multiprocessing import Pool

W, H, FPS = 1920, 1080, 30
RENDER_FPS = 200            # moves are rendered at this rate, then blended down to FPS (smooth motion, natural blur)
BLUR = 7                    # render frames blended into each output frame (7/200 s, about a 360-degree shutter at 30)
CW, CH = 3840, 2160          # canvas the moves are cut from (2x, so slow zooms stay smooth)
# the look, the pace and the camera come from the style guide (<project>/style.json; use_style applies an episode's own)
PAPER, INK, ACCENT = '#f3efe4', '#1c1c1c', '#b0412e'
FONT = '/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf'
FONT_R = '/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf'
TITLE_SIZE, CAPTION_SIZE, CARD_DARKEN = 150, 26, 38
FADE = 1.5                   # the episode fades in from black and out to it
HANDLE = 2.0                 # each shot runs this far into the next, and they dissolve slowly one into the other
PAN_RATE, ZOOM_RATE = 0.06, 0.08   # the camera's top speed: 6% of the picture a second across, zoom 0.08 a second
FACE_RATE = 0.3                    # pulling out from the people in a photo: at most this much zoom a second
SPAN = 0.5                         # no move travels more than half the page, or zooms more than this
VERSION = 5                  # bump to render every shot again
import paths as P
import voice_bus
HERE = P.EDITOR       # youtube-editor/: with the voices (.tts) and face models (.models)
ARCHIVE = P.ARCHIVE   # the media library
TTS = os.environ.get('APK_TTS_DIR') or os.path.join(HERE, '.tts')    # Piper and its voices, for a voice made here
PIPER = os.path.join(TTS, 'bin', 'piper')
VOICE = os.path.join(TTS, 'voices', 'en_GB-cori-high.onnx')   # British female (Piper 'Cori', high quality)
READER = os.path.join(TTS, 'voices', 'en_US-ryan-high.onnx')  # «quoted documents», read in a second voice
TTS_RATE = 22050
LENGTH_SCALE, SENTENCE_SILENCE = 1.0, 0.35   # the voice's pace: how drawn out its words are, and the pause between sentences


def use_style(st):
    """Take the look, pace, camera and voices from a style guide (style.load())."""
    global PAPER, INK, ACCENT, FONT, FONT_R, TITLE_SIZE, CAPTION_SIZE, CARD_DARKEN, FADE, HANDLE, PAN_RATE, ZOOM_RATE, FACE_RATE, SPAN
    global ZMAX, ZMIN, PANEL_BG, CUT_MIN_PIC, VOICE, READER, LEAD, TAIL, LENGTH_SCALE, SENTENCE_SILENCE
    use_heuristics(st)
    lk, pc, cam, vc = st.get('look', {}), st.get('pace', {}), st.get('camera', {}), st.get('voice', {})
    PAPER, INK, ACCENT = lk.get('paper', PAPER), lk.get('ink', INK), lk.get('accent', ACCENT)
    FONT, FONT_R = lk.get('font', FONT), lk.get('font_regular', FONT_R)
    TITLE_SIZE, CAPTION_SIZE, CARD_DARKEN = lk.get('title_size', TITLE_SIZE), lk.get('caption_size', CAPTION_SIZE), lk.get('card_darken', CARD_DARKEN)
    PANEL_BG = '0x' + lk.get('panel_ground', '#' + PANEL_BG[2:]).lstrip('#')
    FADE, HANDLE = pc.get('fade', FADE), pc.get('dissolve', HANDLE)
    CUT_MIN_PIC = pc.get('min_shot', CUT_MIN_PIC)
    for k, v in CUT_MIN_BASE.items():          # the other moves' least lengths keep in step with the shortest picture
        CUT_MIN[k] = v * CUT_MIN_PIC / CUT_MIN_PIC_BASE
    CUT_MIN['card'] = pc.get('card', CUT_MIN['card'])
    LEAD, TAIL = pc.get('lead', LEAD), pc.get('tail', TAIL)
    LENGTH_SCALE, SENTENCE_SILENCE = vc.get('length_scale', LENGTH_SCALE), vc.get('sentence_silence', SENTENCE_SILENCE)
    PAN_RATE, ZOOM_RATE, SPAN = cam.get('pan_rate', PAN_RATE), cam.get('zoom_rate', ZOOM_RATE), cam.get('max_span', SPAN)
    FACE_RATE, ZMAX, ZMIN = cam.get('people_rate', FACE_RATE), cam.get('zoom_max', ZMAX), cam.get('zoom_min', ZMIN)
    for name, key in (('VOICE', 'narrator'), ('READER', 'reader')):
        if vc.get(key):
            globals()[name] = os.path.join(TTS, 'voices', vc[key] + '.onnx')


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(' '.join(map(str, cmd[:6])) + ' …\n' + r.stderr[-1500:])
    return r.stdout


def key_of(*parts):
    return hashlib.sha1(json.dumps([VERSION, *parts], default=str).encode()).hexdigest()[:16]


def size_of(path):
    w, h = run(['identify', '-format', '%w %h', path + '[0]']).split()[:2]
    return int(w), int(h)


# ---------------------------------------------------------------- the stages
# The rest of video.py is its stages, one file each in video_parts/, run here in this order in this module's own namespace:
# use_style, use_heuristics and a caller's settings (ops.py's preview sets video.RENDER_FPS) reach every stage as one,
# and every name stays video.<name> (render_shot as the pool's worker, ident, plan_episode, write_edl, render_episode …).
#   pictures   pictures to canvases          shots      moves and shots (render_shot)     people   faces and figures
#   voice      what is said, voice_chunk     plan       cue words, plan_episode           edl      write_edl
#   episode    dissolve, render_episode
_PARTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'video_parts')
for _part in ('pictures', 'shots', 'people', 'voice', 'plan', 'edl', 'episode'):
    _path = os.path.join(_PARTS, _part + '.py')
    with open(_path, encoding='utf-8') as _f:
        exec(compile(_f.read(), _path, 'exec'), globals())
del _part, _path, _f
