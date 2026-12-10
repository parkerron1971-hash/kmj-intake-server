"""
member_app_install.py — the member page installs like an app.

Subsplash's LCC app is in the app stores. Ours is the member page at
<church site>/my, and until now a phone could only bookmark it. This makes
it installable (a home-screen icon that opens in its own window, no
browser bar):

    /my/manifest.webmanifest   name, colours, icons, start /my, scope /my
    /my/icon-<size>.png        the church's initials on its own colour, or
                               the icon it chose (member_app_icon)
    /my/startup-<w>x<h>.png    an iPhone/iPad opening screen, once a church
                               has chosen its icon (member_app_icon)
    /my/opening-mark.png       the in-app opening screen's middle (the same)
    /my/badge-96.png           the status bar's icon: the church's logo
                               outline or initials, white on nothing
                               (member_app_icon.badge_png)
    /my/sw.js                  a small service worker scoped to /my: pages
                               always come from the network; with no
                               connection, a plain "you're offline" page

and an "Install the app" card on Me: one tap where the browser offers
an install prompt (Android, desktop Chrome/Edge), the three steps on an
iPhone (Share, then Add to Home Screen). Hidden once installed or
dismissed. On a phone's first open of Home, the install sheet pops up
with the steps for that phone (install_sheet, 2026-12-10).

Notifications: Kevin said yes to open decision 1 (2026-10-14). The
service worker shows a push and opens its /my link on a tap; who gets
what, and the church's and member's switches, live in member_push.py.
Store apps (Capacitor) are wave 3.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
from functools import lru_cache
from typing import Any, Dict, Optional, Tuple

from fastapi.responses import Response

logger = logging.getLogger("member_app_install")

ICON_SIZES = (180, 192, 512)
ASSETS = ("/my/manifest.webmanifest", "/my/sw.js", "/my/opening-mark.png", "/my/badge-96.png") + tuple(
    f"/my/icon-{s}.png" for s in ICON_SIZES)


def is_asset(path: str) -> bool:
    """One of ASSETS, or an opening screen's address (member_app_icon)."""
    import member_app_icon as mic
    return path in ASSETS or mic.startup_size(path) is not None

_CACHE_A_DAY = {"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"}


def _colours(biz: Dict[str, Any], site: Optional[Dict[str, Any]]) -> Tuple[Dict[str, str], Dict[str, Any]]:
    import member_app_ui as ui
    from public_form_theme import resolve_theme
    theme = resolve_theme(biz, site)
    return ui.palette(biz, theme), theme


def short_name(name: str) -> str:
    """What fits under a home-screen icon (about 12 characters): the
    name if it fits, else as many of its first words as fit, else its
    initials ("Love City Church" -> "Love City")."""
    name = " ".join((name or "").split()) or "Church"
    if len(name) <= 12:
        return name
    out = ""
    for word in name.split(" "):
        if len(out) + len(word) + (1 if out else 0) > 12:
            break
        out = f"{out} {word}".strip()
    if out and out.lower() not in ("the", "st.", "st"):
        return out
    import member_app_ui as ui
    return ui.initials(name)


def manifest(biz: Dict[str, Any], site: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    import member_app_icon as mic
    pal, _ = _colours(biz, site)
    name = " ".join((biz.get("name") or "").split()) or "Your church"
    out = {
        "name": name,
        "short_name": short_name(name),
        "description": f"Your page at {name}: messages, groups, sermons, giving and what's coming up.",
        "id": "/my",
        "start_url": "/my",
        "scope": "/my",
        "display": "standalone",
        "background_color": pal["ground"],
        "theme_color": pal["ground"],
        "icons": [{"src": f"/my/icon-{s}.png", "sizes": f"{s}x{s}", "type": "image/png",
                   "purpose": "any maskable" if s == 512 else "any"} for s in (192, 512)],
    }
    # The church's own icon, background and name under the icon, once it chose them.
    out.update(mic.manifest_overrides(biz, pal))
    return out


@lru_cache(maxsize=256)
def _icon(size: int, initials: str, ground: str, accent: str, on_accent: str) -> bytes:
    """A square icon: the church's initials on its accent colour, inside
    the maskable safe zone (the middle 80%), so a round launcher mask
    never cuts a letter."""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (size, size), accent)
    draw = ImageDraw.Draw(img)
    text = (initials or "C")[:3]
    font = ImageFont.load_default(size=int(size * (0.40 if len(text) < 3 else 0.30)))
    box = draw.textbbox((0, 0), text, font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    draw.text(((size - w) / 2 - box[0], (size - h) / 2 - box[1]), text, font=font, fill=on_accent)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def icon_png(biz: Dict[str, Any], site: Optional[Dict[str, Any]], size: int) -> bytes:
    import member_app_icon as mic
    import member_app_ui as ui
    pal, _ = _colours(biz, site)
    try:
        own = mic.icon_png(biz, pal, size)
    except Exception:  # noqa: BLE001 — a picture that can't be drawn leaves today's icon
        logger.info("the church's icon couldn't be drawn", exc_info=True)
        own = None
    if own:
        return own
    return _icon(int(size), ui.initials(biz.get("name") or "Church"),
                 pal["ground"], pal["accent"], pal["on_accent"])


# Network-first for every request it handles; the only thing it keeps on
# disk is the offline page. Member pages are personal and change by the
# minute, so nothing else is cached. A push shows title + body and opens its
# /my link (member_push.py chooses the words; nothing private reaches a lock
# screen).
#
# Every push rings (2026-12-10, Kevin: "i get them but they don't actually
# vibrate my phone or ping"). A notification with the tag of one still in
# the tray replaced it without a sound or a buzz, and every chat keeps one
# tag (member_push: chat-<thread>), so only the first of a conversation
# rang. renotify makes each one alert; vibrate buzzes on Android (an iPhone
# rings with its own sound and ignores it). The badge is the church's own
# status-bar icon (member_app_icon.badge_png), not the full-colour square.
#
# The next tab, early (2026-11-18, member_app_ui.EARLY_JS): on Safari and
# Firefox, a touch or hover on the tab bar asks this worker for that tab,
# and the answer waits here, in memory only, for the tap that follows: used
# once, for at most EARLY_MS, and only for the same address. Any request
# that isn't a GET (a form, sign-out, a message sent) and any other page
# opened drops whatever is waiting, so a page after a change is always
# fresh. Nothing about it touches the HTTP cache: every member page stays
# no-store. Chrome loads early by itself (speculation rules) and never asks.
SW_JS = """// The member app's service worker (member_app_install.py).
const OFFLINE = '/my/offline';
const CACHE = 'member-offline-v1';
const EARLY_MS = 10000;
const early = new Map();
function mine(url) {
  try {
    const u = new URL(url);
    return u.origin === self.location.origin && !u.search && !u.hash &&
      (u.pathname === '/my' || u.pathname.indexOf('/my/') === 0) ? u.href : '';
  } catch (err) { return ''; }
}
self.addEventListener('message', (e) => {
  const d = e.data || {};
  if (d.t !== 'early') return;
  const url = mine(d.url);
  if (!url || early.has(url)) return;
  const res = fetch(url, {credentials: 'same-origin', redirect: 'manual',
                          headers: {'X-Member-Prefetch': '1'}}).catch(() => null);
  early.set(url, {at: Date.now(), res: res});
  e.waitUntil(res);
});
self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.add(new Request(OFFLINE, {cache: 'reload'}))));
  self.skipWaiting();
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(
    keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  if (e.request.method !== 'GET') early.clear();
  if (e.request.mode !== 'navigate') return;
  // A page in a frame (the mini player's, member_mini.py) is left to the
  // browser, so it goes out with the frame's own headers (a page asked for
  // from here, or kept early, would arrive without them and be refused).
  if (e.request.destination === 'iframe') return;
  const got = e.request.method === 'GET' ? early.get(e.request.url) : null;
  early.clear();
  const net = () => fetch(e.request).catch(() => caches.match(OFFLINE));
  if (!got || Date.now() - got.at > EARLY_MS) { e.respondWith(net()); return; }
  // Only a plain 200 from this site; a redirect (signed out) or an error
  // asks again the usual way.
  e.respondWith(got.res.then((r) => (r && r.ok && r.type === 'basic' && !r.redirected) ? r : net(), net));
});
self.addEventListener('push', (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = {}; }
  // Only this app's own pages: /my, /my/..., /my?..., /my#...
  const ok = typeof d.url === 'string' && d.url.indexOf('/my') === 0 &&
    (d.url.length === 3 || '/?#'.indexOf(d.url.charAt(3)) !== -1);
  const url = ok ? d.url : '/my';
  e.waitUntil(self.registration.showNotification(d.title || 'Your church', {
    body: d.body || '', icon: '/my/icon-192.png', badge: '/my/badge-96.png',
    tag: d.tag || 'church', renotify: true, silent: false, vibrate: [180, 90, 180],
    timestamp: Date.now(), data: {url}}));
});
self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || '/my';
  e.waitUntil(self.clients.matchAll({type: 'window', includeUncontrolled: true}).then((wins) => {
    for (const w of wins) {
      if (new URL(w.url).pathname.startsWith('/my') && 'focus' in w) { w.navigate(url); return w.focus(); }
    }
    return self.clients.openWindow(url);
  }));
});
"""


def serve_asset(biz: Dict[str, Any], site: Optional[Dict[str, Any]], path: str) -> Optional[Response]:
    """The response for one of ASSETS, or None if `path` isn't one."""
    if path == "/my/manifest.webmanifest":
        return Response(json.dumps(manifest(biz, site)), media_type="application/manifest+json",
                        headers=_CACHE_A_DAY)
    if path == "/my/sw.js":
        # Scope /my (not just /my/), and always re-checked so a fix ships.
        return Response(SW_JS, media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/my",
                                 "X-Content-Type-Options": "nosniff"})
    import member_app_icon as mic
    # A stand-in (a picture of the church's couldn't be read just now) is
    # never kept by a phone for a day.
    keep = _CACHE_A_DAY if mic.complete(biz) else {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if path == "/my/badge-96.png":
        try:
            return Response(mic.badge_png(biz), media_type="image/png", headers=keep)
        except Exception:  # noqa: BLE001 — the phone shows its own small icon instead
            logger.info("the status-bar icon couldn't be drawn", exc_info=True)
            return Response(status_code=404)
    for s in ICON_SIZES:
        if path == f"/my/icon-{s}.png":
            return Response(icon_png(biz, site, s), media_type="image/png", headers=keep)
    size = mic.startup_size(path)
    if size or path == "/my/opening-mark.png":
        pal, _ = _colours(biz, site)
        try:
            got = mic.startup_png(biz, pal, *size) if size else mic.mark_png(biz, pal)
        except Exception:  # noqa: BLE001
            logger.info("an opening screen couldn't be drawn", exc_info=True)
            got = None
        if not got:
            return Response(status_code=404, headers={"Cache-Control": "no-store"})
        tag = '"' + hashlib.sha256(got).hexdigest()[:20] + '"'
        return Response(got, media_type="image/png", headers={**keep, "ETag": tag})
    return None


def serve_sheet(path: str) -> Optional[Response]:
    """One of the member app's shared stylesheets (member_app_ui.head), or
    None if `path` isn't one's address. The same file for every church and
    every host, so a browser and Cloudflare keep it a year and never ask
    again: its hash is in its address. An address with another hash (a
    page from just before or after a deploy, while the replicas differ)
    still gets today's file, so the page keeps its look, but nobody keeps
    that answer."""
    import member_app_ui as ui
    m = ui.SHEET_PATH_RE.match(path or "")
    if not m:
        return None
    text, digest, _ = ui.sheet(m.group(1))
    keep = "public, max-age=31536000, immutable" if m.group(2) == digest else "no-store"
    return Response(text, media_type="text/css; charset=utf-8",
                    headers={"Cache-Control": keep, "X-Content-Type-Options": "nosniff"})


def head_tags(biz: Dict[str, Any], theme: Optional[Dict[str, Any]] = None) -> str:
    """What every member page's <head> adds so the browser can install it.
    Once the church has chosen its icon (member_app_icon): its address
    carries the choice, the iPhone opening screens are linked, and the
    in-app opening screen comes along. The name under the icon is the
    church's when it typed one."""
    from html import escape
    import member_app_icon as mic
    c = mic.choice(biz)
    short = escape(mic.short(biz) or short_name(biz.get("name") or ""), quote=True)
    touch, extra = "/my/icon-180.png", ""
    if c:
        import member_app_ui as ui
        pal = ui.palette(biz, theme or {})
        touch = f"/my/icon-180.png?v={mic.tag(biz, c, pal)}"
        extra = mic.head_tags(biz, pal)
    return ('<link rel="manifest" href="/my/manifest.webmanifest">'
            f'<link rel="apple-touch-icon" href="{touch}">'
            '<meta name="mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'
            f'<meta name="apple-mobile-web-app-title" content="{short}">' + extra)


REGISTER_JS = ("<script>if('serviceWorker' in navigator){window.addEventListener('load',function(){"
               "navigator.serviceWorker.register('/my/sw.js',{scope:'/my'}).catch(function(){});});}</script>")


def install_card(church_name: str) -> str:
    """Home's "Install the app" card. Starts hidden; the script shows it
    only where it can help: the browser offered an install prompt, or it's
    an iPhone/iPad in Safari not already opened from the home screen."""
    from html import escape
    name = escape(church_name or "the church", quote=True)
    return f"""
<section class="mp-card mb-install" id="mb-install" hidden aria-labelledby="mb-install-h">
  <h2 id="mb-install-h" class="mp-sect" style="margin-top:0">Put {name} on your home screen</h2>
  <p class="mp-muted">Open it like an app, one tap from your home screen.</p>
  <button class="mp-go" type="button" id="mb-install-go" hidden>Install the app</button>
  <ol class="mp-muted" id="mb-install-ios" hidden style="margin:8px 0 0 18px;line-height:1.6">
    <li id="mb-install-ios1">Tap the Share button at the bottom of Safari (no Share button? tap &bull;&bull;&bull; first).</li>
    <li>Scroll down and tap <strong>Add to Home Screen</strong>.</li>
    <li>Tap <strong>Add</strong>.</li>
  </ol>
  <button class="mp-link" type="button" id="mb-install-no">Not now</button>
</section>
<script>(function(){{
  var card=document.getElementById('mb-install'); if(!card) return;
  var standalone=window.matchMedia('(display-mode: standalone)').matches||window.navigator.standalone===true;
  var dismissed=false; try{{dismissed=localStorage.getItem('mb-install-dismissed')==='1';}}catch(e){{}}
  if(standalone||dismissed) return;
  var ios=/iphone|ipad|ipod/i.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
  var go=document.getElementById('mb-install-go'), steps=document.getElementById('mb-install-ios');
  document.getElementById('mb-install-no').addEventListener('click',function(){{
    card.hidden=true; try{{localStorage.setItem('mb-install-dismissed','1');}}catch(e){{}}
  }});
  // Chrome and the other iPhone browsers keep Share elsewhere (2026-12-10).
  if(ios){{ var ua=navigator.userAgent, s1=document.getElementById('mb-install-ios1');
    if(/CriOS/i.test(ua))s1.textContent='Tap the Share button at the top right.';
    else if(/FxiOS|EdgiOS|OPiOS|DuckDuckGo/i.test(ua))s1.textContent='Tap the browser’s menu, then Share.';
    steps.hidden=false; card.hidden=false; return; }}
  var prompt=null;
  window.addEventListener('beforeinstallprompt',function(e){{
    e.preventDefault(); prompt=e; go.hidden=false; card.hidden=false;
  }});
  go.addEventListener('click',function(){{
    if(!prompt) return; prompt.prompt();
    prompt.userChoice.then(function(){{ card.hidden=true; prompt=null; }});
  }});
  window.addEventListener('appinstalled',function(){{ card.hidden=true; }});
}})();</script>"""


# ── The install sheet (2026-12-10) ─────────────────────────────────────
# Kevin: "can we get where when people sign up for the app, the ability to
# install on their phone pops right up for any phone." The card above lives
# on Me, where a new member never looks. This sheet opens over Home the first
# time a phone opens it (a new member's first visit, and once for everyone
# else), only on a phone, never once the app is on the home screen, and
# never again on that phone after it closes (or after the Me card was
# dismissed). What it says depends on the phone:
#   android   the browser offered its install prompt: one button opens it
#   samsung   Samsung Internet without the prompt: its menu, Add page to
#   firefox   Firefox on Android: its menu, Install
#   ios       Safari on an iPhone or iPad: Share at the bottom, Add to Home Screen
#   ios-chrome  Chrome on an iPhone: Share at the top right
#   ios-other   any other iPhone browser: its menu, Share, Add to Home Screen
#   inapp     a page opened inside Facebook, Instagram and the like, which
#             can't install: open it in the browser first
# Chrome on Android that never offers the prompt (most often: the app is
# already installed) shows nothing. A browser can only open its own install
# prompt from a tap, so "pops right up" is this sheet with that one button.
# An iPhone can only get notifications from the installed app, so its steps
# end by saying so.
SHEET_KEY = "mb-install-sheet"
SHEET_WAIT_MS = 4000          # how long Android may take to offer its prompt
SHEET_DELAY_MS = 900          # let Home draw first


def install_sheet(church_name: str) -> str:
    """The sheet, its style and its script, for the new look's Home."""
    from html import escape
    import member_app_ui as ui
    name = escape(church_name or "the church", quote=True)
    share = ui.icon("share", 18)
    notify = ('<p class="mb-is-note">On an iPhone, notifications come only through the app on your home screen: '
              'open it from there, tap your picture at the top, and turn them on.</p>')

    def steps(kind: str, items) -> str:
        lis = "".join(f"<li><span>{i}</span></li>" for i in items)
        return f'<div class="mb-is-how" data-how="{kind}" hidden><ol class="mb-is-steps">{lis}</ol>' \
               f'{notify if kind.startswith("ios") else ""}</div>'

    hows = "".join([
        f'<div class="mb-is-how" data-how="android" hidden></div>',
        steps("samsung", ["Tap the menu <b>&#8801;</b> at the bottom.", "Tap <b>Add page to</b>, then <b>Home screen</b>."]),
        steps("firefox", ["Tap the menu <b>&#8942;</b> at the top right.", "Tap <b>Install</b>."]),
        # iOS 26 keeps Safari's Share behind ••• in its default layout.
        steps("ios", [f"Tap Share {share} at the bottom of the screen. No Share button? Tap <b>&bull;&bull;&bull;</b> first.",
                      "Scroll down and tap <b>Add to Home Screen</b>.", "Tap <b>Add</b>."]),
        steps("ios-chrome", [f"Tap Share {share} at the top right.", "Tap <b>Add to Home Screen</b>.", "Tap <b>Add</b>."]),
        steps("ios-other", ["Tap the browser&rsquo;s menu.", f"Tap Share {share}, then <b>Add to Home Screen</b>.",
                            "Tap <b>Add</b>."]),
        steps("inapp", ["This page is open inside another app. Tap <b>&#8943;</b> or <b>&#8942;</b> at the top.",
                        "Choose <b>Open in browser</b> (or Open in Safari), then come back to this page."]),
    ])
    return f"""
<dialog class="mb-isheet" id="mb-isheet" aria-labelledby="mb-isheet-t">
  <div class="mb-is-in">
    <div class="mb-is-head"><img src="/my/icon-192.png" alt="" width="56" height="56">
      <h2 id="mb-isheet-t" tabindex="-1" autofocus>Put {name} on your home screen</h2></div>
    <p class="mb-is-lede">It opens like an app, one tap away, and your phone pings when someone messages you.</p>
    {hows}
    <div class="mb-is-btns">
      <button class="lm-btn block" type="button" id="mb-isheet-go" hidden>Install the app</button>
      <button class="lm-btn block" type="button" id="mb-isheet-ok" hidden>Got it</button>
      <button class="lm-btn ghost block" type="button" id="mb-isheet-no">Not now</button>
    </div>
  </div>
</dialog>
<style>{SHEET_CSS}</style>
<script>{SHEET_JS}</script>"""


SHEET_CSS = """
.lm .mb-isheet{width:min(100vw,460px);max-width:100vw;max-height:92vh;margin:auto auto 0;padding:0;border:0;
  border-radius:24px 24px 0 0;background:var(--bg);color:var(--fg);overflow:auto;}
.lm .mb-isheet::backdrop{background:color-mix(in srgb,black 58%,transparent);}
@media (min-width:700px){.lm .mb-isheet{margin:auto;border-radius:24px;}}
.lm .mb-is-in{padding:22px 22px calc(18px + env(safe-area-inset-bottom,0px));}
.lm .mb-is-head{display:flex;align-items:center;gap:14px;}
.lm .mb-is-head img{flex:none;width:56px;height:56px;border-radius:14px;
  box-shadow:0 2px 10px color-mix(in srgb,black 22%,transparent);}
.lm .mb-is-head h2{margin:0;outline:none;font:400 22px/1.2 var(--mb-serif);color:var(--fg);text-wrap:balance;}
.lm .mb-is-lede{margin:12px 0 0;font:500 14.5px/1.45 var(--mb-ui);color:var(--fg2);}
.lm .mb-is-how[hidden]{display:none;}
.lm .mb-is-steps{margin:16px 0 0;padding:0;list-style:none;counter-reset:mbis;display:grid;gap:12px;}
.lm .mb-is-steps li{counter-increment:mbis;display:flex;align-items:flex-start;gap:12px;
  font:500 15px/1.45 var(--mb-ui);color:var(--fg);}
.lm .mb-is-steps li::before{content:counter(mbis);flex:none;width:28px;height:28px;margin-top:-3px;border-radius:50%;
  display:grid;place-items:center;background:var(--s1);color:var(--fg);font:700 13px/1 var(--mb-ui);}
.lm .mb-is-steps svg{display:inline-block;vertical-align:-4px;margin:0 2px;color:var(--acc);}
.lm .mb-is-note{margin:14px 0 0;font:500 13.5px/1.45 var(--mb-ui);color:var(--fg2);}
.lm .mb-is-btns{display:flex;flex-direction:column;gap:8px;margin-top:20px;}
.lm .mb-is-btns .lm-btn[hidden]{display:none;}
"""

SHEET_JS = ("(function(){var d=document.getElementById('mb-isheet');if(!d||!d.showModal)return;"
            "var KEY='" + SHEET_KEY + "',ls=window.localStorage;"
            "function seen(k){try{return ls.getItem(k)==='1';}catch(e){return true;}}"
            "function keep(){try{ls.setItem(KEY,'1');}catch(e){}}"
            "if(window.matchMedia('(display-mode: standalone)').matches||navigator.standalone===true)return;"
            "if(seen(KEY)||seen('mb-install-dismissed'))return;"
            "var ua=navigator.userAgent||'';"
            "var ios=/iphone|ipad|ipod/i.test(ua)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);"
            "var android=/android/i.test(ua);if(!ios&&!android)return;"
            "var inapp=/FBAN|FBAV|FB_IAB|Instagram|Line\\/|Snapchat|TikTok|musical_ly|; wv\\)|GSA\\//i.test(ua);"
            "var go=document.getElementById('mb-isheet-go'),ok=document.getElementById('mb-isheet-ok'),"
            "no=document.getElementById('mb-isheet-no'),prompt=null,shown=false;"
            "function open(how){if(shown)return;shown=true;"
            "var hs=d.querySelectorAll('.mb-is-how');for(var i=0;i<hs.length;i++)hs[i].hidden=hs[i].getAttribute('data-how')!==how;"
            "if(how==='android'){go.hidden=false;}else{ok.hidden=false;no.hidden=true;}"
            "setTimeout(function(){try{d.showModal();}catch(e){}}," + str(SHEET_DELAY_MS) + ");}"
            "d.addEventListener('close',keep);"
            "d.addEventListener('click',function(e){if(e.target===d)d.close();});"
            "no.addEventListener('click',function(){d.close();});ok.addEventListener('click',function(){d.close();});"
            "go.addEventListener('click',function(){if(!prompt){d.close();return;}prompt.prompt();"
            "prompt.userChoice.then(function(){d.close();prompt=null;},function(){d.close();});});"
            "window.addEventListener('appinstalled',function(){keep();try{d.close();}catch(e){}});"
            "if(inapp){open('inapp');return;}"
            "if(ios){open(/CriOS/i.test(ua)?'ios-chrome':/FxiOS|EdgiOS|OPiOS|DuckDuckGo/i.test(ua)?'ios-other':'ios');return;}"
            "window.addEventListener('beforeinstallprompt',function(e){e.preventDefault();prompt=e;open('android');});"
            "setTimeout(function(){if(prompt||shown)return;"
            "if(/SamsungBrowser/i.test(ua))open('samsung');else if(/Firefox\\//i.test(ua))open('firefox');}," + str(SHEET_WAIT_MS) + ");"
            "})();")


def render_offline(biz: Dict[str, Any], site: Optional[Dict[str, Any]]) -> str:
    from member_portal import _shell
    # The whole look inline: with no connection, the stylesheet file may
    # not be there to fetch (member_app_ui.head).
    return _shell(biz, site, "Offline", inline_css=True, body="""
<div class="mp-card"><h1>You're offline</h1>
<p class="mp-muted">This page needs a connection. Check your signal or Wi-Fi, then try again.</p>
<button class="mp-go" type="button" onclick="location.reload()">Try again</button></div>""")
