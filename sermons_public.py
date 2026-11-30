"""
sermons_public.py — the church's public sermon library at <site>/sermons.

Kevin's church plan, "Sermons & Live": a sermon library by series; live
streams come next. The app (SermonsPanel) writes public.sermons and
public.sermon_series (APPLY-2026-09-30-sermons.sql); this module renders
what visitors see, served by public_site.py on the church's own host
(subdomain or custom domain), like /events and /give:

  /sermons          the newest message with its player, then every series
                    and the messages outside a series
  /sermons/<id>     one message: player, scripture, summary, questions for
                    small groups, and the rest of its series
  /sermons/series/<id>   one series: its cover, its words, its messages
                    in order (with sermon pictures on, mission M-13)

With sermon pictures on for the church (sermon_art.for_site hands the
pictures in as `art`; this module still reads nothing), the library leads
with the latest message's picture, series are a shelf of covers, messages
are cards, and a message's or a series' picture is its link preview
(og:image). With `art` None every page is drawn exactly as before.

Published sermons only. A page with nothing published is a branded 404,
never an empty shelf. Video plays inside the page for YouTube, Vimeo,
Loom and Facebook links; anything else becomes a plain "Watch" link. A
YouTube link's own start time (t= or start=) is kept, so the church's team
can paste a link that starts at the sermon (youtube_start).
Audio uses the browser's own player. Everything interpolated is escaped;
every link was stored as https:// (the table refuses anything else).

Pure functions (no I/O) so the whole page is unit-testable.
"""
from __future__ import annotations

import html as _html
import re
from datetime import date
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlparse

UUID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")


def _esc(s: Any) -> str:
    return _html.escape(str(s or ""), quote=True)


def _clean_id(v: str) -> str:
    return "".join(c for c in v if c.isalnum() or c in "_-")


YOUTUBE_HOSTS = ("youtube.com", "youtube-nocookie.com", "youtu.be")


def youtube_id(url: str) -> str:
    """The video id in a YouTube link (watch?v=, youtu.be/, /live/,
    /shorts/, /embed/), or '' when it isn't one. Pure: no read."""
    u = (url or "").strip()
    try:
        p = urlparse(u)
    except ValueError:
        return ""
    if p.scheme != "https":
        return ""
    host = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    path = p.path or ""
    if host in ("youtube.com", "youtube-nocookie.com"):
        if path == "/watch":
            q = dict(x.split("=", 1) for x in p.query.split("&") if "=" in x)
            return _clean_id(q.get("v", ""))
        m = re.match(r"^/(?:live|shorts|embed)/([^/?#]+)", path)
        return _clean_id(m.group(1)) if m else ""
    if host == "youtu.be":
        return _clean_id(path.strip("/").split("/")[0])
    return ""


_START_RE = re.compile(r"^(?:(\d{1,2})h)?(?:(\d{1,4})m)?(?:(\d{1,6})s?)?$")
START_MAX = 86400


def _seconds(v: str) -> int:
    """'95', '95s', '1h22m5s', '82m' → seconds; 0 for anything else."""
    v = (v or "").strip().lower()
    m = _START_RE.match(v) if v else None
    if not m or not any(m.groups()):
        return 0
    h, mins, s = (int(x or 0) for x in m.groups())
    n = h * 3600 + mins * 60 + s
    return n if 0 < n <= START_MAX else 0


def youtube_start(url: str) -> int:
    """The second a YouTube link starts at: its t= or start= (seconds, or
    the 1h22m5s / 82m forms), in the query or after #, on watch, youtu.be,
    live and embed links; 0 when it has none (or isn't a YouTube link).
    Pure: no read."""
    if not youtube_id(url):
        return 0
    try:
        p = urlparse((url or "").strip())
    except ValueError:
        return 0
    for part in (p.query, p.fragment):
        for x in part.split("&"):
            k, _, v = x.partition("=")
            if k in ("t", "start"):
                n = _seconds(v)
                if n:
                    return n
    return 0


def video_embed_src(url: str) -> str:
    """The iframe src for a sermon video link, or '' when the host isn't
    one we can play in the page (the caller then links out). A YouTube
    link's own start time rides along as the embed's start=."""
    u = (url or "").strip()
    try:
        p = urlparse(u)
    except ValueError:
        return ""
    if p.scheme != "https":
        return ""
    # A recording or live stream from our own relay plays in our own
    # player page, which decides per request who may watch it.
    import stream_relay_router
    own = stream_relay_router.watch_session(u)
    if own:
        return stream_relay_router.watch_url(own)
    host = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    path = p.path or ""
    if host in YOUTUBE_HOSTS:
        vid = youtube_id(u)
        at = youtube_start(u)
        return (f"https://www.youtube-nocookie.com/embed/{vid}" + (f"?start={at}" if at else "")) if vid else ""
    if host == "vimeo.com":
        vid = _clean_id(path.strip("/").split("/")[0])
        return f"https://player.vimeo.com/video/{vid}" if vid.isdigit() else ""
    if host == "loom.com" and path.startswith("/share/"):
        vid = _clean_id(path[len("/share/"):].split("/")[0])
        return f"https://www.loom.com/embed/{vid}" if vid else ""
    if host in ("facebook.com", "fb.watch"):
        return ("https://www.facebook.com/plugins/video.php?show_text=false&href="
                + quote(u, safe=""))
    return ""


def player_html(s: Dict[str, Any]) -> str:
    parts = []
    video = (s.get("video_url") or "").strip()
    src = video_embed_src(video)
    # The member app's pages send Referrer-Policy: no-referrer; YouTube's
    # player refuses to play with no referrer at all, so the frame asks
    # for the origin (never the path) on its own.
    if src:
        parts.append(f'<div class="sm-video"><iframe src="{_esc(src)}" title="{_esc(s.get("title"))}" '
                     f'loading="lazy" allowfullscreen referrerpolicy="strict-origin-when-cross-origin" '
                     f'allow="autoplay; fullscreen; picture-in-picture; encrypted-media">'
                     f'</iframe></div>')
    elif video:
        parts.append(f'<p><a class="sm-go" href="{_esc(video)}" target="_blank" rel="noopener">Watch this message</a></p>')
    audio = (s.get("audio_url") or "").strip()
    if audio:
        parts.append(f'<audio class="sm-audio" controls preload="none" src="{_esc(audio)}">'
                     f'<a href="{_esc(audio)}">Listen</a></audio>')
    return "".join(parts)


def day_label(iso: Any) -> str:
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return ""
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def sermons_are_public(sermons: List[Dict[str, Any]]) -> bool:
    return any(s.get("published") for s in sermons)


def _meta(s: Dict[str, Any], series_title: str = "") -> str:
    bits = [day_label(s.get("preached_on")), s.get("speaker") or "", s.get("scripture") or ""]
    if series_title:
        bits.append(series_title)
    return " · ".join(_esc(b) for b in bits if b)


def _row(s: Dict[str, Any], base: str) -> str:
    return (f'<li><a class="sm-row" href="{_esc(base)}/sermons/{_esc(s["id"])}">'
            f'<span class="sm-row-title">{_esc(s.get("title"))}</span>'
            f'<span class="sm-muted">{_meta(s)}</span></a></li>')


def _shell(business: Dict[str, Any], site, title: str, description: str, canonical: str, body: str, *,
           preview: str = "", wide: bool = False) -> str:
    """`preview` is the picture a shared link shows (a whole https address);
    `wide` is the pictured layout's column. Without them: the page as it
    has always been."""
    from public_form_theme import resolve_theme, css_vars as theme_css, font_links
    name = (business.get("name") or "").strip() or "Sermons"
    theme = resolve_theme(business, site)
    logo = theme.get("logo_url") or ""
    logo_html = f'<img class="sm-logo" src="{_esc(logo)}" alt="{_esc(name)} logo">' if logo else ""
    og = (f'<meta property="og:image" content="{_esc(logo)}"><link rel="icon" href="{_esc(logo)}">' if logo else "")
    if preview:
        og = (f'<meta property="og:image" content="{_esc(preview)}">'
              f'<meta name="twitter:card" content="summary_large_image">'
              f'<meta name="twitter:image" content="{_esc(preview)}">'
              + (f'<link rel="icon" href="{_esc(logo)}">' if logo else ""))
    extra_css = f"<style>{PICTURE_CSS}</style>\n" if wide else ""
    shell_class = "sm-shell sm-wide" if wide else "sm-shell"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_esc(title)}</title>
<meta name="description" content="{_esc(description)}">
<link rel="canonical" href="{_esc(canonical)}">
<meta property="og:title" content="{_esc(title)}">
<meta property="og:description" content="{_esc(description)}">
<meta property="og:url" content="{_esc(canonical)}">
<meta property="og:type" content="website">
{og}
{font_links(theme)}
<style>{theme_css(theme)}</style>
<style>
html,body{{margin:0;padding:0;font-family:var(--font-body);color:var(--text-primary);background:var(--surface);min-height:100vh;}}
*{{box-sizing:border-box;}}
.sm-shell{{max-width:760px;margin:0 auto;padding:28px 16px 48px;}}
.sm-header{{text-align:center;margin-bottom:24px;}}
.sm-logo{{max-width:80px;max-height:80px;display:block;margin:0 auto 10px;}}
.sm-name{{font-family:var(--font-heading);font-size:22px;font-weight:700;margin:0;}}
.sm-name a{{color:inherit;text-decoration:none;}}
.sm-kicker{{font-size:13px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--accent);margin:6px 0 0;}}
.sm-h1{{font-family:var(--font-heading);font-size:28px;line-height:1.2;margin:4px 0 6px;text-wrap:balance;}}
.sm-h2{{font-family:var(--font-heading);font-size:20px;margin:30px 0 10px;}}
.sm-muted{{color:var(--text-secondary);font-size:14px;line-height:1.5;}}
.sm-when{{font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);}}
.sm-video{{position:relative;width:100%;aspect-ratio:16/9;border-radius:var(--radius);overflow:hidden;background:#000;margin:14px 0;}}
.sm-video iframe{{position:absolute;inset:0;width:100%;height:100%;border:0;}}
.sm-audio{{width:100%;margin:10px 0;}}
.sm-card{{border:1px solid var(--border);border-radius:var(--radius);padding:18px 16px;margin-bottom:16px;}}
.sm-card>:first-child{{margin-top:0;}}.sm-card>:last-child{{margin-bottom:0;}}
.sm-text{{font-size:16px;line-height:1.65;white-space:pre-line;}}
.sm-list{{list-style:none;margin:0;padding:0;border-top:1px solid var(--border);}}
.sm-row{{display:flex;flex-direction:column;gap:2px;padding:14px 4px;border-bottom:1px solid var(--border);color:inherit;text-decoration:none;min-height:48px;}}
.sm-row:hover .sm-row-title{{text-decoration:underline;}}
.sm-row-title{{font-weight:700;font-size:16px;}}
.sm-series-about{{margin:-4px 0 10px;}}
.sm-go{{display:inline-block;padding:12px 20px;border-radius:var(--radius);background:var(--accent);color:var(--accent-text);font-weight:700;text-decoration:none;min-height:44px;}}
.sm-back{{display:inline-block;margin-bottom:10px;color:var(--text-secondary);font-size:14px;min-height:32px;}}
.sm-empty{{text-align:center;padding:32px 16px;color:var(--text-secondary);border:1px dashed var(--border);border-radius:16px;}}
.sm-footer{{text-align:center;font-size:11px;color:var(--text-muted);margin-top:32px;padding-top:14px;border-top:1px solid var(--border);}}
.sm-footer a{{color:var(--text-muted);text-decoration:none;}}
a:focus-visible,.sm-row:focus-visible{{outline:2px solid var(--focus);outline-offset:3px;}}
</style>
{extra_css}</head>
<body>
<main class="{shell_class}">
  <header class="sm-header">
    {logo_html}
    <p class="sm-name"><a href="/">{_esc(name)}</a></p>
    <p class="sm-kicker">Sermons</p>
  </header>
  {body}
  <footer class="sm-footer">Powered by <a href="https://mysolutionist.app/" target="_blank" rel="noopener">Solutionist</a></footer>
</main>
</body>
</html>"""


def render_library(business: Dict[str, Any], sermons: List[Dict[str, Any]], series: List[Dict[str, Any]],
                   canonical: str, site=None, base: str = "", art: Optional[Dict[str, Any]] = None) -> str:
    """/sermons. `sermons` newest first; only published ones are shown.
    `art` (sermon_art.for_site) draws it with pictures."""
    name = (business.get("name") or "").strip() or "Our church"
    pub = [s for s in sermons if s.get("published")]
    titles = {str(x["id"]): x.get("title") or "" for x in series}
    if not pub:
        body = '<div class="sm-empty">No messages are posted yet. Check back soon.</div>'
        return _shell(business, site, f"Sermons — {name}", f"Messages from {name}.", canonical, body)
    if art is not None:
        return _library_with_pictures(business, pub, series, canonical, site, base, art)
    latest = pub[0]
    body = [
        '<section aria-labelledby="sm-latest">',
        '<p class="sm-when">Latest message</p>',
        f'<h1 class="sm-h1" id="sm-latest"><a href="{_esc(base)}/sermons/{_esc(latest["id"])}" style="color:inherit">{_esc(latest.get("title"))}</a></h1>',
        f'<p class="sm-muted">{_meta(latest, titles.get(str(latest.get("series_id")), ""))}</p>',
        player_html(latest),
        f'<p class="sm-text">{_esc(latest.get("summary"))}</p>' if latest.get("summary") else "",
        '</section>',
    ]
    by_series: Dict[str, List[Dict[str, Any]]] = {}
    loose: List[Dict[str, Any]] = []
    for s in pub:
        sid = str(s.get("series_id") or "")
        (by_series.setdefault(sid, []) if sid in titles else loose).append(s)
    # Series in the order their newest message was preached.
    for sid in sorted(by_series, key=lambda k: str(by_series[k][0].get("preached_on")), reverse=True):
        about = next((x.get("description") for x in series if str(x["id"]) == sid), "") or ""
        body.append(f'<section aria-labelledby="sm-s-{_esc(sid)}"><h2 class="sm-h2" id="sm-s-{_esc(sid)}">{_esc(titles[sid])}</h2>')
        if about:
            body.append(f'<p class="sm-muted sm-series-about">{_esc(about)}</p>')
        body.append('<ul class="sm-list">' + "".join(_row(s, base) for s in by_series[sid]) + '</ul></section>')
    if loose:
        heading = "More messages" if by_series else "All messages"
        body.append(f'<section aria-labelledby="sm-more"><h2 class="sm-h2" id="sm-more">{heading}</h2>'
                    '<ul class="sm-list">' + "".join(_row(s, base) for s in loose) + '</ul></section>')
    return _shell(business, site, f"Sermons — {name}", f"Watch and listen to messages from {name}.", canonical, "".join(body))


def render_sermon(business: Dict[str, Any], sermon: Dict[str, Any], sermons: List[Dict[str, Any]],
                  series: List[Dict[str, Any]], canonical: str, site=None, base: str = "",
                  art: Optional[Dict[str, Any]] = None) -> str:
    """/sermons/<id> — one published message."""
    name = (business.get("name") or "").strip() or "Our church"
    titles = {str(x["id"]): x.get("title") or "" for x in series}
    sid = str(sermon.get("series_id") or "")
    if art is not None:
        return _sermon_with_pictures(business, sermon, sermons, series, canonical, site, base, art)
    body = [
        f'<a class="sm-back" href="{_esc(base)}/sermons">← All sermons</a>',
        f'<p class="sm-when">{_esc(titles.get(sid) or "Message")}</p>',
        f'<h1 class="sm-h1">{_esc(sermon.get("title"))}</h1>',
        f'<p class="sm-muted">{_meta(sermon)}</p>',
        player_html(sermon),
    ]
    if sermon.get("summary"):
        body.append(f'<section class="sm-card" aria-label="About this message"><p class="sm-text">{_esc(sermon["summary"])}</p></section>')
    if sermon.get("questions"):
        body.append('<section class="sm-card" aria-labelledby="sm-q"><h2 class="sm-h2" id="sm-q" style="margin-top:0">'
                    f'For your group this week</h2><p class="sm-text">{_esc(sermon["questions"])}</p></section>')
    if sid in titles:
        others = [s for s in sermons if s.get("published") and str(s.get("series_id")) == sid and s["id"] != sermon["id"]]
        if others:
            body.append(f'<h2 class="sm-h2">More in {_esc(titles[sid])}</h2><ul class="sm-list">'
                        + "".join(_row(s, base) for s in others) + '</ul>')
    desc = (sermon.get("summary") or f"A message from {name}.")[:180]
    return _shell(business, site, f"{sermon.get('title')} — {name}", desc, canonical, "".join(body))


def render_unavailable(business: Dict[str, Any], canonical: str, site=None) -> str:
    name = (business.get("name") or "").strip() or "This church"
    body = (f'<div class="sm-empty">{_esc(name)} hasn\'t posted any messages here yet. '
            f'<br><a href="/">Back to the home page</a></div>')
    return _shell(business, site, f"Sermons — {name}", f"Messages from {name}.", canonical, body)


# ─── with sermon pictures on (mission M-13) ──────────────────────────
#
# The same pages with pictures: sermon_art.for_site worked out each
# message's and each series' picture (the one order every screen follows)
# and hands them in as `art`:
#   {"sermons": {id: {"url", "whole", "has_title", "source"} | None},
#    "series":  {id: … | None}, "current": the current series' id or ""}
# `url` is what the page loads (ours, or a path on this same host);
# `whole` is the https address a link preview needs. None is the church's
# colour with the title set on it, so no card is ever blank.

RECENT_MAX = 8

PICTURE_CSS = """
.sm-shell.sm-wide{max-width:1040px;}
.sm-pic{position:relative;display:block;aspect-ratio:16/9;border-radius:var(--radius);overflow:hidden;background:var(--accent);background:color-mix(in srgb,var(--accent) 55%,#0b0b0e);max-width:100%;}
.sm-pic img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block;}
.sm-pic.sm-wash{display:grid;place-items:center;padding:9%;background:var(--accent);background:linear-gradient(140deg,var(--accent),color-mix(in srgb,var(--accent) 42%,#0b0b0e));}
.sm-pic.sm-wash b{font-family:var(--font-heading);font-weight:600;color:#fff;text-align:center;font-size:clamp(15px,2.3vw,24px);line-height:1.08;text-wrap:balance;overflow-wrap:anywhere;}
.sm-over{position:absolute;inset:auto 0 0 0;padding:34px 14px 12px;background:linear-gradient(transparent,rgba(0,0,0,.74));font-family:var(--font-heading);font-weight:600;color:#fff;font-size:clamp(15px,1.9vw,20px);line-height:1.1;text-wrap:balance;}
.sm-play{position:absolute;left:14px;bottom:14px;width:46px;height:46px;border-radius:50%;background:rgba(255,255,255,.94);display:grid;place-items:center;color:#111;}
.sm-hero{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:30px;align-items:center;margin:6px 0 4px;}
.sm-hero .sm-h1{font-size:36px;line-height:1.08;margin:8px 0;}
.sm-hero .sm-h1 a{color:inherit;text-decoration:none;}
.sm-hero .sm-text{margin:10px 0 0;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;white-space:normal;}
.sm-acts{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0 0;}
.sm-shell.sm-wide{--sm-hair:var(--border);--sm-hair:color-mix(in srgb,var(--text-primary) 14%,transparent);}
.sm-go.sm-alt{background:transparent;color:var(--text-primary);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--text-primary) 30%,transparent);}
.sm-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:22px 18px;list-style:none;margin:0;padding:0;}
.sm-grid.sm-shelf{grid-template-columns:repeat(auto-fill,minmax(200px,1fr));}
.sm-tile{display:grid;gap:8px;align-content:start;color:inherit;text-decoration:none;min-width:0;}
.sm-tile b{font-size:15.5px;line-height:1.3;overflow-wrap:anywhere;}
.sm-tile:hover b{text-decoration:underline;}
.sm-tile .sm-muted{font-size:13px;}
.sm-now{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);}
.sm-band{margin-top:34px;padding-top:26px;border-top:1px solid var(--sm-hair);}
.sm-band .sm-h2{margin-top:0;}
.sm-shero{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:30px;align-items:center;margin:6px 0 4px;}
.sm-shero .sm-h1{font-size:38px;line-height:1.05;}
.sm-parts{list-style:none;margin:0;padding:0;border-top:1px solid var(--sm-hair);}
.sm-part{display:grid;grid-template-columns:34px 132px minmax(0,1fr);gap:16px;align-items:center;padding:12px 4px;border-bottom:1px solid var(--sm-hair);color:inherit;text-decoration:none;min-height:48px;}
.sm-part:hover .sm-row-title{text-decoration:underline;}
.sm-num{font-family:var(--font-heading);font-size:22px;color:var(--text-secondary);text-align:center;}
.sm-when a{color:inherit;}
a.sm-tile:focus-visible,a.sm-part:focus-visible{outline:2px solid var(--focus);outline-offset:3px;}
@media (max-width:720px){
  .sm-hero,.sm-shero{grid-template-columns:1fr;gap:16px;}
  .sm-hero .sm-h1,.sm-shero .sm-h1{font-size:28px;}
  .sm-grid,.sm-grid.sm-shelf{grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 12px;}
  .sm-tile b{font-size:14.5px;}
  .sm-part{grid-template-columns:26px 96px minmax(0,1fr);gap:12px;}
}
"""

_PLAY = ('<span class="sm-play" aria-hidden="true"><svg width="18" height="18" viewBox="0 0 24 24" '
         'fill="currentColor" focusable="false"><path d="M8 5v14l11-7z"/></svg></span>')


def _pic(entry: Optional[Dict[str, Any]], title: Any, *, over: bool = False, play: bool = False,
         eager: bool = False) -> str:
    """One picture, 16:9. No picture: the church's colour with the title on
    it. `over` sets the name on a picture that doesn't carry it (a series'
    plain photo). Decorative: the words beside it say what it is."""
    if not entry or not entry.get("url"):
        return f'<span class="sm-pic sm-wash" aria-hidden="true"><b>{_esc(title)}</b></span>'
    load = 'fetchpriority="high"' if eager else 'loading="lazy"'
    name = f'<span class="sm-over">{_esc(title)}</span>' if over and not entry.get("has_title") else ""
    return (f'<span class="sm-pic" aria-hidden="true"><img src="{_esc(entry["url"])}" alt="" {load} '
            f'decoding="async">{name}{_PLAY if play else ""}</span>')


def _short_day(iso: Any) -> str:
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return ""
    return f"{d.strftime('%b')} {d.day}"


def series_span(msgs: List[Dict[str, Any]]) -> str:
    """'October to November 2026' for a series' messages; '' with none dated."""
    days = []
    for m in msgs:
        try:
            days.append(date.fromisoformat(str(m.get("preached_on"))[:10]))
        except ValueError:
            continue
    if not days:
        return ""
    a, b = min(days), max(days)
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.strftime('%B')} {a.year}"
    if a.year == b.year:
        return f"{a.strftime('%B')} to {b.strftime('%B')} {b.year}"
    return f"{a.strftime('%B')} {a.year} to {b.strftime('%B')} {b.year}"


def series_parts(pub: List[Dict[str, Any]], series_id: Any) -> List[Dict[str, Any]]:
    """A series' published messages, part 1 first (oldest first; the
    library's own order breaks a tie on one day)."""
    mine = [s for s in pub if str(s.get("series_id") or "") == str(series_id)]
    return sorted(reversed(mine), key=lambda s: str(s.get("preached_on") or ""))


def _part_of(pub: List[Dict[str, Any]], sermon: Dict[str, Any]) -> int:
    sid = str(sermon.get("series_id") or "")
    if not sid:
        return 0
    ids = [str(s["id"]) for s in series_parts(pub, sid)]
    return ids.index(str(sermon["id"])) + 1 if str(sermon["id"]) in ids else 0


def _tile(s: Dict[str, Any], base: str, art: Dict[str, Any]) -> str:
    who = " · ".join(_esc(b) for b in (s.get("speaker") or "", _short_day(s.get("preached_on"))) if b)
    return (f'<li><a class="sm-tile" href="{_esc(base)}/sermons/{_esc(s["id"])}">'
            f'{_pic(art["sermons"].get(str(s["id"])), s.get("title"))}'
            f'<b>{_esc(s.get("title"))}</b><span class="sm-muted">{who}</span></a></li>')


def _series_href(base: str, series_id: Any) -> str:
    return f"{_esc(base)}/sermons/series/{_esc(series_id)}"


def _library_with_pictures(business: Dict[str, Any], pub: List[Dict[str, Any]], series: List[Dict[str, Any]],
                           canonical: str, site, base: str, art: Dict[str, Any]) -> str:
    name = (business.get("name") or "").strip() or "Our church"
    titles = {str(x["id"]): x.get("title") or "" for x in series}
    latest = pub[0]
    lsid = str(latest.get("series_id") or "")
    part = _part_of(pub, latest)
    kicker = "Latest message"
    if lsid in titles:
        kicker += f" · {_esc(titles[lsid])}" + (f", part {part}" if part else "")
    href = f'{_esc(base)}/sermons/{_esc(latest["id"])}'
    lart = art["sermons"].get(str(latest["id"]))
    acts = []
    if (latest.get("video_url") or "").strip():
        acts.append(f'<a class="sm-go" href="{href}">Watch</a>')
    if (latest.get("audio_url") or "").strip():
        acts.append(f'<a class="sm-go{" sm-alt" if acts else ""}" href="{href}">Listen</a>')
    if not acts:
        acts.append(f'<a class="sm-go" href="{href}">Read</a>')
    body = [
        '<section class="sm-hero" aria-labelledby="sm-latest">',
        f'<a href="{href}" tabindex="-1" aria-hidden="true">'
        f'{_pic(lart, latest.get("title"), play=bool(lart), eager=True)}</a>',
        f'<div><p class="sm-when">{kicker}</p>',
        f'<h1 class="sm-h1" id="sm-latest"><a href="{href}">{_esc(latest.get("title"))}</a></h1>',
        f'<p class="sm-muted">{_meta(latest)}</p>',
        f'<p class="sm-text">{_esc(latest.get("summary"))}</p>' if latest.get("summary") else "",
        f'<p class="sm-acts">{"".join(acts)}</p></div>',
        '</section>',
    ]
    by_series: Dict[str, List[Dict[str, Any]]] = {}
    for s in pub:
        sid = str(s.get("series_id") or "")
        if sid in titles:
            by_series.setdefault(sid, []).append(s)
    # The current series leads; the rest in the order their newest message was preached.
    order = sorted(by_series, key=lambda k: str(by_series[k][0].get("preached_on")), reverse=True)
    order.sort(key=lambda k: k != art.get("current"))
    if order:
        tiles = []
        for sid in order:
            n = len(by_series[sid])
            now = '<span class="sm-now">Now</span> · ' if sid == art.get("current") else ""
            tiles.append(f'<li><a class="sm-tile" href="{_series_href(base, sid)}">'
                         f'{_pic(art["series"].get(sid), titles[sid], over=True)}'
                         f'<b>{_esc(titles[sid])}</b>'
                         f'<span class="sm-muted">{now}{n} message{"" if n == 1 else "s"}</span></a></li>')
        body.append('<section class="sm-band" aria-labelledby="sm-series">'
                    '<h2 class="sm-h2" id="sm-series">Series</h2>'
                    f'<ul class="sm-grid sm-shelf">{"".join(tiles)}</ul></section>')
    rest = pub[1:]
    recent, older = rest[:RECENT_MAX], rest[RECENT_MAX:]
    if recent:
        body.append('<section class="sm-band" aria-labelledby="sm-recent">'
                    '<h2 class="sm-h2" id="sm-recent">Recent messages</h2>'
                    f'<ul class="sm-grid">{"".join(_tile(s, base, art) for s in recent)}</ul></section>')
    # Every message stays one tap away: an older one in a series is on its
    # series' page; an older one outside any series is listed here.
    loose = [s for s in older if str(s.get("series_id") or "") not in titles]
    if loose:
        body.append('<section class="sm-band" aria-labelledby="sm-more"><h2 class="sm-h2" id="sm-more">More messages</h2>'
                    '<ul class="sm-list">' + "".join(_row(s, base) for s in loose) + '</ul></section>')
    return _shell(business, site, f"Sermons — {name}", f"Watch and listen to messages from {name}.", canonical,
                  "".join(body), preview=(lart or {}).get("whole") or "", wide=True)


def _sermon_with_pictures(business: Dict[str, Any], sermon: Dict[str, Any], sermons: List[Dict[str, Any]],
                          series: List[Dict[str, Any]], canonical: str, site, base: str, art: Dict[str, Any]) -> str:
    """One message, as before (the player leads), with its picture as its
    link preview, its series as a link, and the rest of the series as tiles."""
    name = (business.get("name") or "").strip() or "Our church"
    titles = {str(x["id"]): x.get("title") or "" for x in series}
    pub = [s for s in sermons if s.get("published")]
    sid = str(sermon.get("series_id") or "")
    part = _part_of(pub, sermon)
    if sid in titles:
        kicker = f'<a href="{_series_href(base, sid)}">{_esc(titles[sid])}</a>' + (f" · part {part}" if part else "")
    else:
        kicker = "Message"
    mine = art["sermons"].get(str(sermon["id"]))
    player = player_html(sermon)
    # Nothing to play in the page (audio only, or words only): its picture leads instead.
    lead = player if 'class="sm-video"' in player else (_pic(mine, sermon.get("title"), eager=True) if mine else "") + player
    body = [
        f'<a class="sm-back" href="{_esc(base)}/sermons">← All sermons</a>',
        f'<p class="sm-when">{kicker}</p>',
        f'<h1 class="sm-h1">{_esc(sermon.get("title"))}</h1>',
        f'<p class="sm-muted">{_meta(sermon)}</p>',
        lead,
    ]
    if sermon.get("summary"):
        body.append(f'<section class="sm-card" aria-label="About this message" style="margin-top:14px">'
                    f'<p class="sm-text">{_esc(sermon["summary"])}</p></section>')
    if sermon.get("questions"):
        body.append('<section class="sm-card" aria-labelledby="sm-q"><h2 class="sm-h2" id="sm-q" style="margin-top:0">'
                    f'For your group this week</h2><p class="sm-text">{_esc(sermon["questions"])}</p></section>')
    if sid in titles:
        others = [s for s in pub if str(s.get("series_id")) == sid and s["id"] != sermon["id"]]
        if others:
            body.append(f'<section class="sm-band"><h2 class="sm-h2">More in {_esc(titles[sid])}</h2>'
                        f'<ul class="sm-grid">{"".join(_tile(s, base, art) for s in others[:RECENT_MAX])}</ul></section>')
    desc = (sermon.get("summary") or f"A message from {name}.")[:180]
    return _shell(business, site, f"{sermon.get('title')} — {name}", desc, canonical, "".join(body),
                  preview=(mine or {}).get("whole") or "", wide=True)


def series_is_public(series_id: Any, sermons: List[Dict[str, Any]], series: List[Dict[str, Any]]) -> bool:
    """A series has a page only with at least one published message."""
    return any(str(x.get("id")) == str(series_id) for x in series) and any(
        s.get("published") and str(s.get("series_id") or "") == str(series_id) for s in sermons)


def render_series(business: Dict[str, Any], series_id: Any, sermons: List[Dict[str, Any]],
                  series: List[Dict[str, Any]], canonical: str, site=None, base: str = "",
                  art: Optional[Dict[str, Any]] = None) -> str:
    """/sermons/series/<id>: one series, its cover, its words, and its
    published messages, part 1 first. The caller checks series_is_public;
    only drawn with sermon pictures on."""
    name = (business.get("name") or "").strip() or "Our church"
    art = art or {"sermons": {}, "series": {}, "current": ""}
    row = next(x for x in series if str(x.get("id")) == str(series_id))
    title = row.get("title") or "Series"
    pub = [s for s in sermons if s.get("published")]
    parts = series_parts(pub, series_id)
    cover = art["series"].get(str(series_id))
    span = series_span(parts)
    n = len(parts)
    now = '<span class="sm-now">Now</span> · ' if str(series_id) == art.get("current") else ""
    first = parts[0]
    body = [
        f'<a class="sm-back" href="{_esc(base)}/sermons">← All sermons</a>',
        '<section class="sm-shero">',
        _pic(cover, title, over=True, eager=True),
        f'<div><p class="sm-when">{now}Series{" · " + _esc(span) if span else ""}</p>',
        f'<h1 class="sm-h1">{_esc(title)}</h1>',
        f'<p class="sm-text">{_esc(row.get("description"))}</p>' if row.get("description") else "",
        f'<p class="sm-acts"><a class="sm-go" href="{_esc(base)}/sermons/{_esc(first["id"])}">Start with part 1</a></p></div>',
        '</section>',
        f'<section class="sm-band" aria-labelledby="sm-in"><h2 class="sm-h2" id="sm-in">{n} message{"" if n == 1 else "s"}</h2>',
        '<ol class="sm-parts">',
    ]
    for i, s in enumerate(parts, start=1):
        body.append(f'<li><a class="sm-part" href="{_esc(base)}/sermons/{_esc(s["id"])}">'
                    f'<span class="sm-num" aria-hidden="true">{i}</span>'
                    f'{_pic(art["sermons"].get(str(s["id"])), s.get("title"))}'
                    f'<span><span class="sm-row-title">{_esc(s.get("title"))}</span><br>'
                    f'<span class="sm-muted">{_meta(s)}</span></span></a></li>')
    body.append('</ol></section>')
    desc = (row.get("description") or f"{title}: a series of messages from {name}.")[:180]
    return _shell(business, site, f"{title} — {name}", desc, canonical, "".join(body),
                  preview=(cover or {}).get("whole") or "", wide=True)
