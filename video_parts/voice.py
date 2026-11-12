# video.py, stage 4 of 7: voice: what is said (numbers, years, drawing numbers), voice_chunk and beat_audio.
# Not a module of its own: video.py runs this file in its own namespace, after the stages before it, so it uses
# video.py's imports and settings as they are and everything it defines is video.<name> (see video.py, 'the stages').

# ---------------------------------------------------------------- voice

def spoken(text):
    """What the narrator reads: the script without bracketed archivist notes."""
    return re.sub(r'\s+', ' ', re.sub(r'\[[^\]]*\]', '', text)).strip()


ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
TENS = 'zero ten twenty thirty forty fifty sixty seventy eighty ninety'.split()
YEAR = re.compile(r"(?<![\w.-])(1[1-9]\d\d|20\d\d)(s)?(?![\w-])")


def two_digits(n):
    return ONES[n] if n < 20 else TENS[n // 10] + ('' if n % 10 == 0 else '-' + ONES[n % 10])


def say_year(m):
    """1970 -> nineteen seventy, 1905 -> nineteen oh five, 2005 -> two thousand five, 2014 -> twenty fourteen, 1970s -> nineteen seventies."""
    y = int(m.group(1))
    hi, lo = divmod(y, 100)
    if 2000 <= y < 2010:
        w = 'two thousand' + ('' if lo == 0 else ' ' + ONES[lo])
    elif lo == 0:
        w = two_digits(hi) + ' hundred'
    else:
        w = two_digits(hi) + (' oh ' if lo < 10 else ' ') + two_digits(lo)
    if m.group(2):
        w = w[:-1] + 'ies' if w.endswith('y') else w + 's'
    return w


DRAWING_NO = re.compile(r"(?<![\w.])(\d\d)(\d{4})((?:-\d{1,3})*)(?![\w-])")


def say_part(p):
    """A short number part as it is read off a drawing: 02 -> oh two, 006 -> oh oh six, 12 -> twelve, 123 -> one twenty-three."""
    zeros = len(p) - len(p.lstrip('0'))
    n = int(p) if p.strip('0') else 0
    rest = '' if not n else two_digits(n) if n < 100 else ONES[n // 100] + (' hundred' if n % 100 == 0 else
                                                                          (' oh ' + ONES[n % 10] if n % 100 < 10 else ' ' + two_digits(n % 100)))
    return ' '.join(['oh'] * (zeros if n else len(p)) + ([rest] if rest else []))


def say_drawing(m):
    """A six-digit drawing or job number in two parts: 970922 -> ninety-seven, nine twenty-two; 790236 -> seventy-nine,
    two thirty-six; 820200 -> eighty-two, two hundred; 790236-02-006 -> seventy-nine, two thirty-six, oh two, oh oh six."""
    a, n = int(m.group(1)), int(m.group(2))
    head = two_digits(a) if a >= 10 else 'oh ' + ONES[a]
    hi, lo = divmod(n, 100)
    if n < 10:
        tail = 'oh oh ' + ONES[n]
    elif n < 100:
        tail = 'oh ' + two_digits(n)
    elif lo == 0:
        tail = two_digits(hi) + ' hundred'
    else:
        tail = two_digits(hi) + (' oh ' if lo < 10 else ' ') + two_digits(lo)
    return f'{head}, {tail}' + ''.join(', ' + say_part(p) for p in m.group(3).split('-')[1:])


def said(text):
    """What Piper is given: years spelled the way they are spoken, and drawing numbers in their two parts."""
    text = re.sub(r"(?<![\w.-])(1[1-9]\d\d|20\d\d)[-–](1[1-9]\d\d|20\d\d)(?![\w-])", r"\1 to \2", text)
    return DRAWING_NO.sub(say_drawing, YEAR.sub(say_year, text))


def wav_seconds(path):
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


def voice_id(model):
    """A Piper voice's name, as the voice_synth worker knows it: en_GB-cori-high."""
    return os.path.splitext(os.path.basename(model))[0]


def voice_chunk(text, vo_dir, n):
    """The beat's voice as 22050 Hz mono 16-bit: your recording, else the scratch voice (the voice_synth worker over the
    bus when APK_VOICE_BUS is set, else Piper here), else None (silence). Each piece is cached by what it is made of, so a
    voice made here and one made by the worker from the same voice and words are the same file to the plan."""
    os.makedirs(os.path.join(vo_dir, 'recorded'), exist_ok=True)
    os.makedirs(os.path.join(vo_dir, 'tts'), exist_ok=True)
    rec = os.path.join(vo_dir, 'recorded', f'{n:02d}.wav')
    if os.path.exists(rec):
        out = os.path.join(vo_dir, 'tts', f'{n:02d}-recorded-{key_of(os.path.getmtime(rec))}.wav')
        if not os.path.exists(out):
            run(['ffmpeg', '-v', 'error', '-y', '-i', rec, '-ac', '1', '-ar', str(TTS_RATE), '-sample_fmt', 's16', out])
        return out
    words = said(spoken(text))
    by_bus = voice_bus.enabled()
    if not words or not (by_bus or (os.path.exists(PIPER) and os.path.exists(VOICE))):
        return None
    pace = (LENGTH_SCALE, SENTENCE_SILENCE)
    out = os.path.join(vo_dir, 'tts', f'{n:02d}-piper-{key_of(os.path.basename(VOICE), os.path.basename(READER), words, *pace)}.wav')
    if os.path.exists(out):
        return out
    # narration in the narrator's voice; «quoted documents» in the reader's, with a breath between
    parts = [(t.strip(), i % 2 == 1) for i, t in enumerate(re.split(r'[«»]', words)) if t.strip(' .,')]
    pieces = []
    for k, (t, quoted) in enumerate(parts):
        model = READER if quoted and (by_bus or os.path.exists(READER)) else VOICE
        f = os.path.join(vo_dir, 'tts', f'{n:02d}-part{k}-{key_of(os.path.basename(model), t, *pace)}.wav')
        if not os.path.exists(f) and by_bus:
            voice_bus.speak(t, voice_id(model), LENGTH_SCALE, SENTENCE_SILENCE, f, rate=TTS_RATE)
        elif not os.path.exists(f):
            subprocess.run([PIPER, '-m', model, '-f', f, '--sentence_silence', str(SENTENCE_SILENCE),
                            '--length_scale', str(LENGTH_SCALE)], input=t, text=True,
                           capture_output=True, check=True)
        pieces.append(f)
    with wave.open(out, 'wb') as o:
        o.setnchannels(1); o.setsampwidth(2); o.setframerate(TTS_RATE)
        for f in pieces:
            with wave.open(f) as w:
                o.writeframes(w.readframes(w.getnframes()))
            o.writeframes(b'\0\0' * int(SENTENCE_SILENCE * TTS_RATE))
    return out


def beat_audio(chunks, durations, out):
    """Each beat's voice from LEAD seconds into its shots, silence to the end of them; all beats in one track."""
    with wave.open(out, 'wb') as o:
        o.setnchannels(1); o.setsampwidth(2); o.setframerate(TTS_RATE)
        for chunk, dur in zip(chunks, durations):
            total = int(round(dur * TTS_RATE))
            lead = int(LEAD * TTS_RATE)
            data = b''
            if chunk:
                with wave.open(chunk) as w:
                    data = w.readframes(w.getnframes())
            body = (b'\0\0' * lead + data)[:total * 2]
            o.writeframes(body + b'\0\0' * (total - len(body) // 2))
