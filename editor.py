#!/usr/bin/env python3
"""The episode editor: 'script-editor.html', served with what it needs to save your edits and build the episodes.

Run:  python3 editor.py    then open http://127.0.0.1:8767/editor/script-editor.html (it opens for you)

What each route does is in ops.py (the APK.audio bus worker calls the same functions); this file is only the web server.

Each episode is an edit decision list (Episode …/edl.json, made by build_series.py): its beats with their script, and its
shots with their pictures, moves (keyframes), lengths and the words they cut on. The editor shows it on a timeline and
writes what you change to Episode …/edits.json, which build_series.py applies the next time it runs.
'Re-plan' rebuilds the edit decision list (quick, no video); 'Render' renders the episode. Episode titles go to titles.json;
the episode's folder and video are renamed to match on the next build.

Opened straight from the disk (file://), the page still shows everything from editor_data.js; Save then downloads edits.json
for you to put in the episode's folder.
"""
import json, os, signal, sys, threading, webbrowser
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote, unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ops
import paths as P
TOOLS = P.EDITOR      # youtube-editor/: the editor page, its data and the build
HERE = P.SERIES       # the project: the episodes
ARCHIVE = P.ARCHIVE   # the library, served as the root, so its pictures load by their own paths
PORT = 8767
PAGE = 'script-editor.html'
OLD_PAGE = 'spript editor.html'     # the page's old name: a bookmark to it is sent on to PAGE
# the names the build and older callers know
episodes, editor_data, write_editor_data, render_preview, suggest = (ops.episodes, ops.editor_data, ops.write_editor_data,
                                                                     ops.render_preview, ops.suggest)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ARCHIVE, **k)

    def translate_path(self, path):
        """URLs name files as paths.py does: /<mount>/… in the project, /editor/… in this folder, the rest in the library."""
        for prefix, root in (('/editor/', TOOLS), ('/' + P.SERIES_AS + '/', HERE)):
            if path.startswith(prefix):
                archive, self.directory = self.directory, root
                try:
                    return super().translate_path(path[len(prefix) - 1:])
                finally:
                    self.directory = archive
        return super().translate_path(path)

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def answer(self, fn, *a, **k):
        try:
            self.send_json(fn(*a, **k))
        except ops.OpError as e:
            self.send_json(dict(error=e.message), e.status)
        except (ValueError, TypeError) as e:
            self.send_json(dict(error=str(e)), 400)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if unquote(u.path) == '/editor/' + OLD_PAGE:     # the old name: on to the page as it is called now
            self.send_response(301)
            self.send_header('Location', '/editor/' + quote(PAGE) + ('?' + u.query if u.query else ''))
            self.send_header('Content-Length', '0')
            self.end_headers()
        elif u.path == '/editor/editor_data.js':           # always fresh when served
            body = ops.editor_data().encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/javascript; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == '/api/ping':
            self.answer(ops.ping)
        elif u.path == '/api/job':
            self.answer(ops.job_state)
        elif u.path == '/api/queue':
            self.answer(ops.queue_state)
        elif u.path == '/api/delta':                    # what the last plan changed in the edit decision list
            self.answer(ops.delta, q.get('ep', ''))
        elif u.path == '/api/history':                  # the kept versions
            self.answer(ops.history, q.get('ep', ''))
        elif u.path == '/api/ls':                       # the library's folders and pictures, to pick a picture from
            self.answer(ops.ls, q.get('path', ''))
        else:
            super().do_GET()

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        if u.path == '/api/title':                      # an episode's title (its folder and video follow it on the next build)
            self.answer(ops.title, q.get('ep', ''), body.decode('utf-8', 'replace'))
        elif u.path == '/api/preview':                 # render a shot with the ones either side (waits for it)
            self.answer(lambda: ops.preview(q.get('ep', ''), json.loads(body or b'[]')))
        elif u.path == '/api/suggest':                 # library pictures that match what is said over a shot
            def sug():
                req = json.loads(body or b'{}')
                return ops.suggest(req.get('near', ''), req.get('beat', ''), req.get('query', ''), req.get('exclude') or [], req.get('used') or [])
            self.answer(sug)
        elif u.path == '/api/edits':
            self.answer(lambda: ops.save_edits(q.get('ep', ''), json.loads(body or b'{}'), later=q.get('later') == '1'))
        elif u.path == '/api/queue':                   # {"all": true}: every episode, at the back; {"ep": "2.1"}: that one, next
            self.answer(lambda: ops.queue(**{k: v for k, v in json.loads(body or b'{}').items() if k in ('all', 'ep')}))
        elif u.path == '/api/run':
            self.answer(ops.run, q.get('ep', ''), q.get('mode', 'plan'))
        else:
            self.send_json(dict(error='not found'), 404)


if __name__ == '__main__':
    if '--preview' in sys.argv:
        ops.render_preview(sys.argv[sys.argv.index('--preview') + 1])
        sys.exit()
    ops.write_editor_data()
    ops.start()
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))      # stopped by kill: still put the render back in the queue
    url = f'http://127.0.0.1:{PORT}/editor/{quote(PAGE)}'
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    print(f'Editor at {url}   (Ctrl-C to stop)')
    if '--no-browser' not in sys.argv:
        threading.Timer(.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        ops.stop()
