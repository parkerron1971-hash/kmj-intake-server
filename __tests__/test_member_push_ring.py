"""Member notifications ring and buzz every time, go out at high priority, and
carry the church's own status-bar icon (Kevin, 2026-12-10: "i get them but
they don't actually vibrate my phone or ping" and "can we figure out a way
for churches icon appear in notification areas of phone?")."""
import io
import sys
import types

import pytest
from PIL import Image, ImageDraw

import member_app_icon as mic
import member_app_install as mai
import push_notifications as pn

LOGO_URL = "https://x.supabase.co/storage/v1/object/public/business-assets/b1/logo.png"


def _picture(size, clear=True, shape="circle"):
    im = Image.new("RGBA", size, (0, 0, 0, 0) if clear else (40, 40, 40, 255))
    d = ImageDraw.Draw(im)
    w, h = size
    if shape == "circle":
        d.ellipse((w * 0.1, h * 0.1, w * 0.9, h * 0.9), fill=(194, 18, 95, 255))
    else:
        d.rectangle((w * 0.05, h * 0.2, w * 0.95, h * 0.8), fill=(194, 18, 95, 255))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def _biz(logo=True):
    kit = {"logo_url": LOGO_URL} if logo else {}
    return {"id": "b1", "name": "Cedar Street Church", "settings": {"brand_kit": kit, "member_portal": {}}}


@pytest.fixture
def logo(monkeypatch):
    got = {}
    monkeypatch.setattr(mic, "_kept", lambda url, bid, at, hour: got.get(url))
    mic._KEPT.clear()
    return got


def _rgba(png: bytes):
    im = Image.open(io.BytesIO(png))
    assert im.format == "PNG" and im.mode == "RGBA" and im.size == (mic.BADGE_SIZE, mic.BADGE_SIZE)
    return im


def _coverage(im) -> float:
    return sum(1 for a in im.getchannel("A").getdata() if a > 128) / (im.width * im.height)


def _only_white(im) -> bool:
    return all(p[:3] == (255, 255, 255) for p in im.getdata() if p[3] > 200)


def test_every_push_rings_and_buzzes_even_one_replacing_another():
    js = mai.SW_JS
    assert "renotify: true" in js and "silent: false" in js and "vibrate: [180, 90, 180]" in js
    # renotify needs a tag, and every push has one.
    assert "tag: d.tag || 'church'" in js
    assert "badge: '/my/badge-96.png'" in js and "icon: '/my/icon-192.png'" in js


def test_the_badge_is_served_like_the_other_icons(logo):
    assert "/my/badge-96.png" in mai.ASSETS and mai.is_asset("/my/badge-96.png")
    logo[LOGO_URL] = _picture((400, 400))
    resp = mai.serve_asset(_biz(), None, "/my/badge-96.png")
    assert resp.status_code == 200 and resp.media_type == "image/png"
    assert "max-age=86400" in resp.headers["Cache-Control"]
    _rgba(resp.body)


def _initials_badge() -> bytes:
    return mic.badge_png(_biz(logo=False))


def test_a_see_through_mark_becomes_its_white_outline(logo):
    logo[LOGO_URL] = _picture((400, 400))
    png = mic.badge_png(_biz())
    im = _rgba(png)
    assert _only_white(im) and png != _initials_badge()
    # The circle's outline: clear corners, solid middle and solid near its edge.
    assert im.getpixel((0, 0))[3] == 0 and im.getpixel((48, 48))[3] == 255 and im.getpixel((48, 12))[3] == 255


@pytest.mark.parametrize("picture", [
    _picture((400, 400), clear=False),          # no see-through background: a square
    _picture((1200, 200), shape="bar"),         # a wordmark: unreadable at that size
], ids=["opaque-square", "wordmark"])
def test_any_other_logo_gives_the_churchs_initials(logo, picture):
    logo[LOGO_URL] = picture
    assert mic.badge_png(_biz()) == _initials_badge()


def test_the_initials_are_heavy_white_letters_on_nothing(logo):
    im = _rgba(_initials_badge())
    assert _only_white(im) and im.getpixel((0, 0))[3] == 0
    # Heavy enough to read at status-bar size: a good share of the square.
    assert 0.2 < _coverage(im) < 0.7


def test_a_logo_that_cant_be_read_gives_the_initials(logo):
    assert mic.badge_png(_biz()) == _initials_badge()          # the read comes back empty


def test_a_badge_that_cant_be_drawn_is_a_404_not_a_broken_page(logo, monkeypatch):
    monkeypatch.setattr(mic, "badge_png", lambda biz: (_ for _ in ()).throw(RuntimeError("boom")))
    assert mai.serve_asset(_biz(), None, "/my/badge-96.png").status_code == 404


def test_pushes_go_out_at_high_priority(monkeypatch):
    sent = {}

    class Gone(Exception):
        pass

    def webpush(**kw):
        sent.update(kw)

    monkeypatch.setitem(sys.modules, "pywebpush", types.SimpleNamespace(webpush=webpush, WebPushException=Gone))
    ok = pn._send_one({"subscription": {"endpoint": "https://push.example/1", "keys": {}}}, {"title": "Hi"},
                      table="member_push_subscriptions")
    assert ok is True
    assert sent["headers"] == {"Urgency": "high"} and sent["ttl"] == 3600
