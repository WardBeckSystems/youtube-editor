"""The scratch voice from the voice_synth worker, over the APK.audio bus: the other way to voice a beat than Piper here.

Selected when APK_VOICE_BUS names the broker (a host, or host:port); video.py's voice_chunk then asks for each piece of
narration instead of running .tts/bin/piper:

    publish  APK.audio/System/Protocols/voice_synth/outgoing/job
             {"job_id", "op": "speak", "text", "voice", "length_scale", "sentence_silence"}
    read     APK.audio/System/Protocols/voice_synth/incoming/result   (the one carrying our job_id)
             {"job_id", "ok", "result": {"url": "/api/files/voice_synth/<job_id>.wav", "seconds", …}, "error"}
    GET      APK_FILE_STORE (default http://Storage-Portal, in-network) + url

The wav is written where the caller asked, as 16-bit mono at the caller's rate (ffmpeg converts it when the voice speaks
at another). Settings: APK_VOICE_BUS, APK_MQTT_USERNAME / APK_MQTT_PASSWORD, APK_FILE_STORE, APK_VOICE_BUS_TIMEOUT
(seconds a piece may take, default 600). Needs paho-mqtt only when it is used.
"""
import json, os, re, shutil, subprocess, threading, urllib.request, uuid, wave

TOKEN = 'voice_synth'
# The wire's own names (contracts/python/apkaudio_contracts/topics.py); spelled here only when that package is absent.
try:
    from apkaudio_contracts.topics import ROOT, DIR_OUTGOING, DIR_INCOMING, LEAF_JOB, LEAF_RESULT
except ImportError:
    ROOT, DIR_OUTGOING, DIR_INCOMING, LEAF_JOB, LEAF_RESULT = 'APK.audio', 'outgoing', 'incoming', 'job', 'result'
FILES = re.compile(r'^/api/files/[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*$')


def topic(direction, leaf, token=TOKEN):
    return f'{ROOT}/System/Protocols/{token}/{direction}/{leaf}'


def enabled():
    return bool(os.environ.get('APK_VOICE_BUS'))


def _broker():
    host, _, port = os.environ['APK_VOICE_BUS'].partition(':')
    return host, int(port or os.environ.get('APK_VOICE_BUS_PORT') or 1883)


def ask(job, timeout=None, client_factory=None):
    """Publish one job to voice_synth and wait for its result document (raises TimeoutError when none comes)."""
    timeout = float(timeout or os.environ.get('APK_VOICE_BUS_TIMEOUT') or 600)
    if client_factory is None:
        import paho.mqtt.client as mqtt
        try:
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id='video-voice-' + uuid.uuid4().hex[:8])
        except AttributeError:          # paho 1.x
            client = mqtt.Client(client_id='video-voice-' + uuid.uuid4().hex[:8])
    else:
        client = client_factory()
    if os.environ.get('APK_MQTT_USERNAME'):
        client.username_pw_set(os.environ['APK_MQTT_USERNAME'], os.environ.get('APK_MQTT_PASSWORD') or None)
    got, done = {}, threading.Event()

    def on_connect(c, *a):
        c.subscribe(topic(DIR_INCOMING, LEAF_RESULT), qos=1)

    def on_subscribe(c, *a):
        c.publish(topic(DIR_OUTGOING, LEAF_JOB), json.dumps(job), qos=1, retain=False)

    def on_message(c, userdata, msg):
        try:
            doc = json.loads(msg.payload or b'{}')
        except ValueError:
            return
        if isinstance(doc, dict) and doc.get('job_id') == job['job_id']:
            got.update(doc)
            done.set()

    client.on_connect, client.on_subscribe, client.on_message = on_connect, on_subscribe, on_message
    client.connect(*_broker(), keepalive=30)
    client.loop_start()
    try:
        if not done.wait(timeout):
            raise TimeoutError(f'voice_synth gave no answer to {job["job_id"]} in {timeout:.0f} s: is Worker-VOICE_SYNTH up?')
        return got
    finally:
        client.loop_stop()
        client.disconnect()


def speak(text, voice, length_scale, sentence_silence, out, rate=22050, ask=ask, fetch=None):
    """Voice text with the worker and write it to out as 16-bit mono at rate. Raises RuntimeError on a refused job."""
    job_id = 'video-' + uuid.uuid4().hex[:16]
    doc = ask(dict(job_id=job_id, op='speak', text=text, voice=voice, length_scale=length_scale,
                   sentence_silence=sentence_silence))
    if not doc.get('ok'):
        raise RuntimeError(f'voice_synth refused the voice for "{text[:60]}": {doc.get("error") or "no reason given"}'
                           + (f' [{doc["problem"]}]' if doc.get('problem') else ''))
    url = (doc.get('result') or {}).get('url') or ''
    if not FILES.match(url):
        raise RuntimeError(f'voice_synth answered with no file-store url ({url!r})')
    base = (os.environ.get('APK_FILE_STORE') or 'http://Storage-Portal').rstrip('/')
    tmp = out + '.part'
    try:
        if fetch:
            fetch(base + url, tmp)
        else:
            with urllib.request.urlopen(base + url, timeout=120) as r, open(tmp, 'wb') as f:
                shutil.copyfileobj(r, f)
        with wave.open(tmp) as w:
            fits = (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, rate)
        if fits:
            os.replace(tmp, out)
        else:
            r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', tmp, '-ac', '1', '-ar', str(rate), '-sample_fmt', 's16',
                                '-f', 'wav', out], capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError('ffmpeg could not convert the voice: ' + r.stderr[-400:])
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return out
