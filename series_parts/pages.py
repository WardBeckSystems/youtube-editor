# build_series.py, stage 3 of 3: the documents: the episode Markdown (ep_md), its HTML page, the overview (build_overview).
# Not a module of its own: build_series.py runs this file in its own namespace, after the stages before it, so it
# uses build_series.py's imports and settings as they are (see build_series.py, 'the stages').

# ---------------------------------------------------------------- documents

BEAUTY = {"xfade": "Cross-fade: drawing to module", "triple": "Stack-up", "broll": "B-roll (V2, behind the pictures)"}


def media_name(i, s):
    if s["kind"] == "card" or s["kind"] in BEAUTY:     # the beauty shots link their archive files
        return None
    return f"{i:03d} - {safe(s['caption'])[:70]}{os.path.splitext(s['src'])[1].lower()}"


def ep_md(ep, slides, href, level=1):
    h = "#" * level
    a, b = ep["span"]
    vo = vo_words(ep)
    out = [f"{h} Episode {num_s(ep)}: {ep['title']} ({y(a)} – {y(b)})", "",
           f"**Runtime target:** {ep['runtime']} · **Voice-over:** ~{vo} words · **Slides:** {len(slides)}", "",
           f"> {ep['logline']}", "", f"{h}# Timeline", "", "| Year | What happened | Media |", "|---|---|---|"]
    for yr, ev, p in ep["timeline"]:
        out.append(f"| {y(yr)} | {ev} | {f'[{os.path.basename(p)}]({href(p)})' if p else '—'} |")
    out += ["", f"{h}# Script and slides", ""]
    for n, (title, text, _) in enumerate(ep["beats"], 1):
        out += [f"{h}## {num_s(ep)}.{n} {title}", "", f"**VO:** {text}", ""]
        for i, s in enumerate(slides, 1):
            if s["beat"] == n and s["kind"] == "pic":
                rel = P.rel(s["src"])
                out.append(f"- Slide {i}: [{s['caption']}]({href(rel, i, s)})" + (" _(pulled from the archive)_" if s.get("auto") else "") +
                           (" · layer lift" if s.get("trace") else ""))
            elif s["beat"] == n and s["kind"] in BEAUTY:
                parts = " → " if s["kind"] == "xfade" else " · "
                out.append(f"- Slide {i}: **{BEAUTY[s['kind']]}**, {s['caption']}: " +
                           parts.join(f"[{os.path.basename(p)}]({href(P.rel(p))})" for p in s["srcs"]))
        out.append("")
    return out


CSS = """
:root{--bg:#f6f4ef;--fg:#1d1c1a;--mut:#6b675f;--card:#fff;--line:#ddd8cc;--acc:#b0412e;--chip:#efe9dc}
@media (prefers-color-scheme:dark){:root{--bg:#151412;--fg:#ece8df;--mut:#a29d92;--card:#1f1d1a;--line:#36332d;--acc:#e0705a;--chip:#2a2722}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 80px}
header h1{font-size:2.2rem;margin:.2em 0 0;letter-spacing:-.01em}header p{color:var(--mut);margin:.3em 0}
nav{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0 8px}nav a{background:var(--chip);color:var(--fg);text-decoration:none;padding:6px 12px;border-radius:999px;font-size:.9rem}
section.ep{margin-top:48px;border-top:3px solid var(--acc);padding-top:12px}
.ep h2{font-size:1.6rem;margin:.2em 0}.meta{color:var(--mut);font-size:.9rem}.log{font-style:italic;margin:.6em 0 1em}
.tl{list-style:none;padding:0;margin:0 0 24px;border-left:2px solid var(--line)}
.tl li{display:grid;grid-template-columns:84px 1fr 72px;gap:12px;align-items:center;padding:8px 0 8px 14px;position:relative}
.tl li:before{content:"";position:absolute;left:-6px;top:50%;width:10px;height:10px;margin-top:-5px;border-radius:50%;background:var(--acc)}
.tl .yr{font-weight:700;font-variant-numeric:tabular-nums}.tl img{width:72px;height:54px;object-fit:cover;border-radius:4px;border:1px solid var(--line)}
.tl .doc{font-size:.75rem;color:var(--mut);word-break:break-all}
.beat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:14px 0}
.beat h4{margin:0 0 6px}.vo{margin:0 0 10px}.vo b{color:var(--acc)}
.pics{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.pics a{color:var(--fg);text-decoration:none;font-size:.8rem}.pics img{width:100%;height:120px;object-fit:cover;border-radius:6px;border:1px solid var(--line);display:block;margin-bottom:4px}
.pics .doc{display:flex;align-items:center;justify-content:center;height:120px;border:1px dashed var(--line);border-radius:6px;margin-bottom:4px;color:var(--mut)}
.pics .auto img{opacity:.92}.pics .n{color:var(--mut)}
.pics .beauty{grid-column:span 2}.pics .set{display:flex;gap:4px}.pics .set img{flex:1;min-width:0}
.pics .xfade .set img:first-child{filter:grayscale(1) contrast(1.1)}.pics .beauty b{color:var(--acc);font-weight:600}
video{width:100%;border-radius:10px;background:#000;margin:8px 0 18px}
footer{margin-top:60px;color:var(--mut);font-size:.85rem}
@media (max-width:560px){.tl li{grid-template-columns:64px 1fr}.tl li>a{display:none}header h1{font-size:1.7rem}}
@media print{nav{display:none}.beat{break-inside:avoid}}
"""


def ep_html(ep, slides, href, video=None):
    e = html.escape
    a, b = ep["span"]
    parts = [f"<section class='ep' id='ep{num_s(ep)}'><div class='meta'>Episode {num_s(ep)} · {y(a)} – {y(b)} · "
             f"target {e(ep['runtime'])} · VO ~{vo_words(ep)} words · {len(slides)} slides</div><h2>{e(ep['title'])}</h2>"
             f"<p class='log'>{e(ep['logline'])}</p>"]
    if video:
        parts.append(f"<video controls preload='metadata' src='{quote(video)}'></video>")
    parts.append("<h3>Timeline</h3><ul class='tl'>")
    for yr, ev, p in ep["timeline"]:
        media = ("<span></span>" if not p else f"<a href='{href(p)}'><img loading='lazy' src='{href(p)}' alt=''></a>" if is_image(p)
                 else f"<a class='doc' href='{href(p)}'>{e(os.path.basename(p))}</a>")
        parts.append(f"<li><span class='yr'>{y(yr)}</span><span>{e(ev)}</span>{media}</li>")
    parts.append("</ul><h3>Script and slides</h3>")
    for n, (title, text, _) in enumerate(ep["beats"], 1):
        parts.append(f"<div class='beat'><h4>{num_s(ep)}.{n} {e(title)}</h4><p class='vo'><b>VO</b> {e(text)}</p><div class='pics'>")
        for i, s in enumerate(slides, 1):
            if s["beat"] == n and s["kind"] in BEAUTY:
                cells = "".join(f"<img loading='lazy' src='{href(P.rel(p))}' alt=''>" if is_image(p) else "<span class='doc'>PDF</span>"
                                for p in s["srcs"])
                parts.append(f"<a class='beauty {s['kind']}' href='{href(P.rel(s['srcs'][-1]))}'><span class='set'>{cells}</span>"
                             f"<span class='n'>{i}.</span> <b>{e(BEAUTY[s['kind']])}</b> {e(s['caption'])}</a>")
                continue
            if s["beat"] != n or s["kind"] != "pic":
                continue
            rel = P.rel(s["src"])
            h = href(rel, i, s)
            thumb = (f"<img loading='lazy' src='{h}' alt=''>" if is_image(rel) else "<span class='doc'>PDF</span>")
            parts.append(f"<a class='{'auto' if s.get('auto') else ''}' href='{h}'>{thumb}<span class='n'>{i}.</span> {e(s['caption'])}</a>")
        parts.append("</div></div>")
    parts.append("</section>")
    return "".join(parts)


def page(title, nav, body):
    e = html.escape
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)}</title><style>{CSS}</style></head><body><main>"
            f"<header><h1>{e(SERIES_TITLE)}</h1><p>{e(SERIES_SUB)}</p><p>Script and timeline by {e(AUTHOR)} · {e(SITES)}</p></header>"
            f"<nav>{nav}</nav>{body}<footer>{e(FOOTER)}</footer></main></body></html>")


GENERATED = {"script.md", "script.html", "shot_list.csv", "media"}


def tidy_stale(current):
    """Remove episode folders this build no longer makes, but only when nothing in them is yours."""
    for d in os.listdir(HERE):
        full = os.path.join(HERE, d)
        if d.startswith("Episode ") and os.path.isdir(full) and d not in current:
            if set(os.listdir(full)) <= GENERATED:
                shutil.rmtree(full)
            else:
                print(f"left {d}: it holds files this build did not make")


def build_episode(ep, slides):
    d = os.path.join(HERE, ep_dir(ep))
    media = os.path.join(d, "media")
    if os.path.isdir(media):
        shutil.rmtree(media)          # made by this build, named by slide number
    os.makedirs(media)
    names = {}
    for i, s in enumerate(slides, 1):
        name = media_name(i, s)
        if name:
            shutil.copy2(s["src"], os.path.join(media, name))
            names[i] = name

    def href(p, i=None, s=None):
        return "media/" + quote(names[i]) if i in names else "../../" + quote(p)

    with open(os.path.join(d, "script.md"), "w") as f:
        f.write("\n".join(ep_md(ep, slides, href) + ["", f"_{SERIES_TITLE}_ · {AUTHOR} · {SITES}"]))
    nav = "<a href='../index.html'>← Series</a>" + "".join(
        f"<a href='../{quote(ep_dir(o))}/script.html'>{num_s(o)}. {html.escape(o['title'])}</a>" for o in EPISODES)
    video = ep_dir(ep) + ".mp4"
    with open(os.path.join(d, "script.html"), "w") as f:
        f.write(page(f"Episode {num_s(ep)}: {ep['title']}", nav, ep_html(ep, slides, href, video if os.path.exists(os.path.join(d, video)) else None)))
    with open(os.path.join(d, "shot_list.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["slide", "beat", "kind", "caption", "media_file", "archive_file", "layer_lift"])
        for i, s in enumerate(slides, 1):
            w.writerow([i, s["beat"], s["kind"], s.get("caption") or s.get("title"), names.get(i, ""),
                        " | ".join(P.rel(p) for p in s.get("srcs") or [s["src"]]) if s.get("src") else "",
                        "yes" if s.get("trace") else ""])
    return d


def build_overview(all_slides):
    md = [f"# {SERIES_TITLE}", "", f"_{SERIES_SUB}_", "", f"Script and timeline by {AUTHOR} · {SITES}", "", "## Episodes", ""]
    for ep in EPISODES:
        md.append(f"- Episode {num_s(ep)}: [{ep['title']}]({quote(ep_dir(ep))}/script.md) ({y(ep['span'][0])} – {y(ep['span'][1])}) · "
                  f"{len(all_slides[num_s(ep)])} slides · [video](Videos/{quote(video_name(ep))})")
    with open(os.path.join(HERE, OVERVIEW + ".md"), "w") as f:
        f.write("\n".join(md) + "\n")
    nav = "".join(f"<a href='{quote(ep_dir(ep))}/script.html'>{num_s(ep)}. {html.escape(ep['title'])}</a>" for ep in EPISODES)
    rows = "".join(
        f"<section class='ep'><div class='meta'>Episode {num_s(ep)} · {y(ep['span'][0])} – {y(ep['span'][1])} · {len(all_slides[num_s(ep)])} slides</div>"
        f"<h2><a href='{quote(ep_dir(ep))}/script.html'>{html.escape(ep['title'])}</a></h2><p class='log'>{html.escape(ep['logline'])}</p>"
        + (f"<video controls preload='metadata' src='Videos/{quote(video_name(ep))}'></video>"
           if os.path.exists(os.path.join(HERE, "Videos", video_name(ep))) else "") + "</section>"
        for ep in EPISODES)
    for name in ("index.html", OVERVIEW + ".html"):
        with open(os.path.join(HERE, name), "w") as f:
            f.write(page(SERIES_TITLE, nav, rows))
