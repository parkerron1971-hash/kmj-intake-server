"""A cover for a series, a picture for a sermon (sermon_pictures.py,
chief_sermon_pictures.py; mission M-13, Kevin 2026-11-30: "This mock is
good. Let's build it.").

Pins:
  * the switch: off answers {"on": false} and 404s every write; owner is the
    platform owner's own churches; before the SQL file is applied it is off
  * who may: a writing seat and the team's Media part place pictures; a
    viewer seat and the booth read; a stranger gets the 404 a church that
    isn't there gets; the sample church is refused
  * one picture, two shapes: wide is 16:9 JPEG at most 1600 across, square
    is 1:1 WebP; a wrong box is trimmed to the shape, never stretched; the
    camera and location data are gone; a picture too small or not a picture
    is refused in words
  * an upload is checked before anything is kept (a no keeps nothing, a
    check that can't run keeps nothing) and joins the library; a library
    photo and the video's own picture aren't sent to the check
  * only a photo in the church's own library can be picked, and only our
    own storage is ever read or written
  * removing clears all three columns; one current series a church
  * the listing shows only addresses in the church's own folder
  * Chief: the three verbs are registered, dispatched, taught and in the
    ledger; they hold to the signed-in person's seat; they pick exactly the
    series, message and photo named and ask when two match
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import sb_clients  # noqa: E402
import sermon_pictures as sp  # noqa: E402
from auth_supabase import require_user  # noqa: E402
from test_church_roles import FakeDB  # noqa: E402

BIZ = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
SAMPLE = "33333333-3333-4333-8333-333333333333"
IDS = {n: f"00000000-0000-4000-8000-{i:012d}" for i, n in
       enumerate(("owner", "manager", "member", "viewer", "mo", "sam", "stranger", "other_owner"), start=1)}
SERIES = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SERIES2 = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
SERMON = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
PLAIN = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
THEIRS = "99999999-9999-4999-8999-999999999999"
BASE = "https://proj.supabase.co"
FOLDER = f"{BASE}/storage/v1/object/public/business-assets/brand/{BIZ}"
CANDLE = f"{FOLDER}/advent-candle.webp"
CHOIR = f"{FOLDER}/choir-sunday.webp"


def picture(w=2400, h=1600, fmt="JPEG", exif=None, colour=(120, 60, 30)) -> bytes:
    im = Image.new("RGB", (w, h), colour)
    for x in range(0, w, 40):
        im.putpixel((x, h // 2), (255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, fmt, **({"exif": exif} if exif else {}))
    return buf.getvalue()


def _size(raw: bytes):
    with Image.open(io.BytesIO(raw)) as im:
        return im.format, im.size


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB(
        businesses=[
            {"id": BIZ, "name": "Grace Grove Fellowship", "type": "church", "owner_id": IDS["owner"], "is_active": True,
             "is_sample": False,
             "settings": {"media_library": {"gallery": [
                 {"id": "g1", "url": CANDLE, "alt": "Advent candle", "caption": "", "sort_order": 1},
                 {"id": "g2", "url": CHOIR, "alt": "The choir", "caption": "", "sort_order": 2},
                 {"id": "g3", "url": "https://elsewhere.example/tracker.png", "alt": "candle", "sort_order": 3}]}}},
            {"id": OTHER, "name": "Other Church", "owner_id": IDS["other_owner"], "is_active": True, "settings": {}},
            {"id": SAMPLE, "name": "Grace Street Fellowship", "owner_id": IDS["owner"], "is_active": True,
             "is_sample": True, "settings": {}}],
        business_users=[{"business_id": BIZ, "user_id": IDS[n], "role": n, "status": "active"}
                        for n in ("manager", "member", "viewer")],
        worship_team=[{"business_id": BIZ, "user_id": IDS["mo"], "roles": ["media"], "status": "active"},
                      {"business_id": BIZ, "user_id": IDS["sam"], "roles": ["booth"], "status": "active"}],
        sermon_series=[
            {"id": SERIES, "business_id": BIZ, "title": "Light Has Come", "cover_url": "", "cover_square_url": "",
             "cover_has_title": True, "is_current": False},
            {"id": SERIES2, "business_id": BIZ, "title": "Grace Upon Grace", "cover_url": f"{FOLDER}/grace-wide.jpg",
             "cover_square_url": f"{FOLDER}/grace-square.webp", "cover_has_title": True, "is_current": True},
            {"id": "88888888-8888-4888-8888-888888888888", "business_id": OTHER, "title": "Their series",
             "cover_url": "", "cover_square_url": "", "cover_has_title": True, "is_current": False}],
        sermons=[
            {"id": SERMON, "business_id": BIZ, "series_id": SERIES2, "title": "Peace With God", "published": True,
             "preached_on": "2026-11-22", "video_url": "https://youtu.be/abcdefghijk",
             "picture_url": "", "picture_square_url": "", "picture_has_title": True},
            {"id": PLAIN, "business_id": BIZ, "series_id": None, "title": "Vision Night", "published": True,
             "preached_on": "2026-10-28", "video_url": "",
             "picture_url": "https://elsewhere.example/forged.png", "picture_square_url": "", "picture_has_title": True},
            {"id": THEIRS, "business_id": OTHER, "series_id": None, "title": "Theirs", "published": True,
             "preached_on": "2026-10-18", "video_url": "", "picture_url": "", "picture_square_url": "",
             "picture_has_title": True}],
        business_sites=[],
    )
    for verb in ("get", "post", "patch", "delete"):
        monkeypatch.setattr(sb_clients, f"sb_{verb}_as_service", getattr(fake, verb))
    monkeypatch.setattr(sb_clients, "sb_url", lambda: BASE)
    monkeypatch.setenv("WORSHIP_SONGS", "on")
    monkeypatch.setenv("SERMON_PICTURES", "on")
    monkeypatch.setattr(sp, "_READY", {})
    monkeypatch.setattr(sp, "_site", lambda business_id: None)
    monkeypatch.setattr("rate_limit.allow_strict", lambda *a, **k: True)
    seen = SimpleNamespace(stored=[], screened=[], merged=[], verdict="ok", fetched=[])

    def upload(key, raw, ctype):
        seen.stored.append((key, raw, ctype))
        return f"{BASE}/storage/v1/object/public/business-assets/{key}", None

    async def screen(business_id, webp, **kw):
        seen.screened.append((business_id, kw.get("task")))
        if seen.verdict == "down":
            import member_photos
            raise member_photos.ScreenUnavailable("down")
        return seen.verdict

    def merge(business_id, set=None, drop=(), under=()):
        seen.merged.append((business_id, set, list(under)))
        return {}

    def picture_bytes(url, business_id):
        seen.fetched.append(url)
        return picture(1800, 1200)
    monkeypatch.setattr("brand_engine._storage_upload", upload)
    monkeypatch.setattr("member_photos.screen", screen)
    monkeypatch.setattr("business_settings.merge", merge)
    monkeypatch.setattr("member_lumen_share.picture_bytes", picture_bytes)
    fake.seen = seen
    return fake


@pytest.fixture
def api(db):
    app = FastAPI()
    app.include_router(sp.router)
    who = {"id": IDS["owner"]}
    app.dependency_overrides[require_user] = lambda: SimpleNamespace(id=who["id"], email="someone@gracegrove.org")
    client = TestClient(app)

    def as_(name):
        who["id"] = IDS[name]
        return client
    return db, as_


def _post(client, biz=BIZ, photo=None, **data):
    files = {"photo": ("cover.jpg", photo, "image/jpeg")} if photo is not None else None
    return client.post(f"/sermons/{biz}/picture", data=data, files=files)


def _church(db, biz=BIZ):
    return next(b for b in db.t["businesses"] if b["id"] == biz)


def _series(db, sid=SERIES):
    return next(s for s in db.t["sermon_series"] if s["id"] == sid)


def _sermon(db, sid=SERMON):
    return next(s for s in db.t["sermons"] if s["id"] == sid)


# ─── the switch ──────────────────────────────────────────────────────


def test_switched_off_nothing_answers(api, monkeypatch):
    db, as_ = api
    monkeypatch.setenv("SERMON_PICTURES", "off")
    assert as_("owner").get(f"/sermons/{BIZ}/pictures").json() == {"on": False}
    assert _post(as_("owner"), kind="series", id=SERIES, photo=picture()).status_code == 404
    assert as_("owner").post(f"/sermons/{BIZ}/picture/remove", json={"kind": "series", "id": SERIES2}).status_code == 404
    assert as_("owner").put(f"/sermons/{BIZ}/series/{SERIES}/current", json={"on": True}).status_code == 404
    assert not db.seen.stored and not db.writes


def test_owner_mode_is_the_platform_owners_own_churches(api, monkeypatch):
    db, as_ = api
    monkeypatch.setenv("SERMON_PICTURES", "owner")
    monkeypatch.setattr("member_asks.platform_church", lambda business_id: False)
    assert as_("owner").get(f"/sermons/{BIZ}/pictures").json() == {"on": False}
    monkeypatch.setattr("member_asks.platform_church", lambda business_id: str(business_id) == BIZ)
    assert as_("owner").get(f"/sermons/{BIZ}/pictures").json()["on"] is True
    monkeypatch.delenv("SERMON_PICTURES")
    assert sp.mode() == "on"                 # every church since 2026-12-01
    monkeypatch.setenv("SERMON_PICTURES", "everyone")
    assert sp.mode() == "off"


def test_before_the_sql_file_is_applied_it_is_off(api, monkeypatch):
    db, as_ = api
    real = sb_clients.sb_get_as_service
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, **k: None if "select=cover_url" in path or "select=picture_url" in path else real(path, **k))
    assert as_("owner").get(f"/sermons/{BIZ}/pictures").json() == {"on": False}
    assert _post(as_("owner"), kind="series", id=SERIES, photo=picture()).status_code == 404
    assert not db.seen.stored


# ─── who may ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("who,can", [("owner", True), ("manager", True), ("member", True), ("mo", True),
                                     ("viewer", False), ("sam", False)])
def test_who_places_pictures_and_who_reads(api, who, can):
    db, as_ = api
    got = as_(who).get(f"/sermons/{BIZ}/pictures")
    assert got.status_code == 200 and got.json()["can"] is can
    assert bool(got.json()["library"]) is can, "the photos to pick from go only to someone who can pick"
    r = _post(as_(who), kind="series", id=SERIES, photo=picture())
    assert r.status_code == (200 if can else 403), r.text
    if not can:
        assert r.json()["detail"] == sp.READ_ONLY and not db.seen.stored
        assert as_(who).post(f"/sermons/{BIZ}/picture/remove", json={"kind": "series", "id": SERIES2}).status_code == 403
        assert as_(who).put(f"/sermons/{BIZ}/series/{SERIES}/current", json={"on": True}).status_code == 403
        assert _series(db, SERIES2)["cover_url"] and _series(db, SERIES2)["is_current"] is True


def test_a_stranger_gets_the_404_of_a_church_that_isnt_there(api):
    db, as_ = api
    for biz in (BIZ, OTHER, "not-a-church", "44444444-4444-4444-8444-444444444444"):
        assert as_("stranger").get(f"/sermons/{biz}/pictures").status_code == 404
    assert _post(as_("stranger"), kind="series", id=SERIES, photo=picture()).status_code == 404
    assert as_("mo").get(f"/sermons/{OTHER}/pictures").status_code == 404, "a team part opens its own church only"
    assert not db.seen.stored


def test_the_sample_church_is_refused(api):
    db, as_ = api
    assert as_("owner").get(f"/sermons/{SAMPLE}/pictures").json()["can"] is False
    db.t["sermon_series"].append({"id": "77777777-7777-4777-8777-777777777777", "business_id": SAMPLE, "title": "Sample"})
    r = _post(as_("owner"), biz=SAMPLE, kind="series", id="77777777-7777-4777-8777-777777777777", photo=picture())
    assert r.status_code == 409 and r.json()["detail"] == sp.SAMPLE and not db.seen.stored


def test_one_church_never_reaches_anothers_series_or_sermon(api):
    db, as_ = api
    assert _post(as_("owner"), kind="sermon", id=THEIRS, photo=picture()).status_code == 404
    assert _post(as_("owner"), kind="series", id="88888888-8888-4888-8888-888888888888", photo=picture()).status_code == 404
    assert _post(as_("owner"), kind="song", id=SERIES, photo=picture()).status_code == 400
    assert not db.seen.stored


# ─── one picture, two shapes ─────────────────────────────────────────


def test_wide_is_16_by_9_jpeg_and_square_is_webp():
    cut = sp.prepare(picture(2400, 1600))
    assert _size(cut["wide"]) == ("JPEG", (1600, 900))
    assert _size(cut["square"]) == ("WEBP", (1080, 1080))
    assert _size(cut["check"])[0] == "WEBP" and max(_size(cut["check"])[1]) == 1024


def test_a_smaller_picture_is_cut_not_blown_up():
    cut = sp.prepare(picture(1280, 720))
    assert _size(cut["wide"]) == ("JPEG", (1280, 720))
    assert _size(cut["square"]) == ("WEBP", (720, 720))


def test_the_pages_box_is_trimmed_to_the_shape_never_stretched():
    # A tall box sent for the wide shape: the widest 16:9 inside it, around its own middle.
    assert sp._region((2000, 2000), (0.0, 0.0, 0.5, 1.0), sp.WIDE) == (0, 719, 1000, 1281)
    assert sp._region((2000, 1000), None, sp.SQUARE) == (500, 0, 1500, 1000)
    assert sp._region((2000, 1000), (0.5, 0.0, 0.5, 0.5), sp.SQUARE) == (1250, 0, 1750, 500)


@pytest.mark.parametrize("raw", ["", "1,2,3", "a,b,c,d", "nan,0,1,1", "0,0,0,0", "0.99,0.99,1,1", "inf,0,1,1"])
def test_a_box_that_makes_no_sense_means_the_middle(raw):
    assert sp.box(raw) is None


def test_a_box_is_held_inside_the_picture():
    assert sp.box("-1,0.25,5,0.5") == (0.0, 0.25, 1.0, 0.5)


def test_camera_and_location_data_are_gone_and_the_picture_is_upright():
    exif = Image.Exif()
    exif[0x0112] = 6             # the camera was on its side
    exif[0x010F] = "A camera"
    exif[0x8825] = {2: (33.0, 44.0, 55.0)}  # where it was
    cut = sp.prepare(picture(1600, 2400, exif=exif.tobytes()))
    with Image.open(io.BytesIO(cut["wide"])) as im:
        assert im.size == (1600, 900), "turned upright (2400 across) before the cut"
        assert not dict(im.getexif())


@pytest.mark.parametrize("raw,why", [(b"", "bad"), (b"not a picture at all", "bad"), (b"GIF89a" + b"\0" * 40, "bad")])
def test_not_a_picture_is_said_in_words(raw, why):
    with pytest.raises(sp.PictureError) as e:
        sp.prepare(raw)
    assert e.value.key == why


def test_too_small_is_said_in_words():
    with pytest.raises(sp.PictureError) as e:
        sp.prepare(picture(500, 400))
    assert e.value.key == "small" and "at least 640" in sp.ERRORS["small"]


def test_a_gif_is_not_taken():
    with pytest.raises(sp.PictureError):
        sp.prepare(picture(1600, 900, fmt="GIF"))


# ─── placing one ─────────────────────────────────────────────────────


def test_an_upload_is_checked_kept_twice_and_joins_the_library(api):
    db, as_ = api
    r = _post(as_("mo"), kind="series", id=SERIES, photo=picture(), wide="0,0.1,1,0.8", square="0.2,0,0.6,1")
    assert r.status_code == 200 and r.json()["message"] == sp.DONE["series"]
    assert db.seen.screened == [(BIZ, "sermon_picture_screen")]
    (wide_key, wide_raw, wide_type), (sq_key, sq_raw, sq_type) = db.seen.stored
    assert wide_key.startswith(f"brand/{BIZ}/sermon-cover-") and wide_key.endswith("-wide.jpg") and wide_type == "image/jpeg"
    assert sq_key.startswith(f"brand/{BIZ}/sermon-cover-") and sq_key.endswith("-square.webp") and sq_type == "image/webp"
    assert _size(wide_raw)[1] == (1600, 900) and _size(sq_raw)[1][0] == _size(sq_raw)[1][1]
    row = _series(db)
    assert row["cover_url"].endswith("-wide.jpg") and row["cover_square_url"].endswith("-square.webp")
    assert sp.ours(row["cover_url"], BIZ) and sp.ours(row["cover_square_url"], BIZ)
    assert row["cover_has_title"] is True, "an upload is taken as finished artwork"
    (biz, put, under), = db.seen.merged
    assert biz == BIZ and under == ["media_library"]
    added = put["gallery"][-1]
    assert added["url"] == row["cover_url"] and added["show_on_website"] is False and added["caption"] == "Series cover"
    assert added["alt"] == "Light Has Come" and len(put["gallery"]) == 4, "the photos already there are kept"


def test_placing_a_picture_never_moves_the_rows_updated_at(api, monkeypatch):
    """The office's page saves a message only where updated_at is what it
    opened with. Picture first, then publish, is the design's own order: a
    picture write that stamped updated_at made that save match nothing and
    lose what was typed (the M-13 cross-review's must-fix 1)."""
    db, as_ = api
    monkeypatch.setattr("member_yt_pictures.get", lambda vid, wide: picture(1280, 720))
    opened = "2026-11-29T18:00:00+00:00"
    for row in db.t["sermons"] + db.t["sermon_series"]:
        row["updated_at"] = opened
    assert _post(as_("owner"), kind="sermon", id=SERMON, photo=picture()).status_code == 200
    assert _post(as_("owner"), kind="sermon", id=SERMON, pick="video").status_code == 200
    assert as_("owner").post(f"/sermons/{BIZ}/picture/remove", json={"kind": "sermon", "id": SERMON}).status_code == 200
    assert _post(as_("owner"), kind="series", id=SERIES, pick=CANDLE).status_code == 200
    assert as_("owner").put(f"/sermons/{BIZ}/series/{SERIES}/current", json={"on": True}).status_code == 200
    assert _sermon(db)["updated_at"] == opened and _series(db)["updated_at"] == opened
    assert all("updated_at" not in body for verb, table, body in db.writes if verb == "PATCH")
    # ... so the page's own guarded save still finds the row it opened.
    saved = db.patch(f"/sermons?id=eq.{SERMON}&business_id=eq.{BIZ}&updated_at=eq.{opened}", {"summary": "Typed after the picture."})
    assert len(saved) == 1 and _sermon(db)["summary"] == "Typed after the picture."


def test_a_probe_answers_only_whether_it_is_on_and_reads_no_library(api, monkeypatch):
    db, as_ = api
    assert as_("owner").get(f"/sermons/{BIZ}/pictures?probe=1").json() == {"on": True, "can": True}   # the columns answer once
    asked = []
    real = sb_clients.sb_get_as_service
    monkeypatch.setattr(sb_clients, "sb_get_as_service", lambda path, **k: asked.append(path) or real(path, **k))
    assert as_("owner").get(f"/sermons/{BIZ}/pictures?probe=1").json() == {"on": True, "can": True}
    assert as_("viewer").get(f"/sermons/{BIZ}/pictures?probe=1").json() == {"on": True, "can": False}
    assert not any(p.startswith(("/sermons?", "/sermon_series?", "/business_sites")) for p in asked), asked
    assert as_("stranger").get(f"/sermons/{BIZ}/pictures?probe=1").status_code == 404
    monkeypatch.setenv("SERMON_PICTURES", "off")
    assert as_("owner").get(f"/sermons/{BIZ}/pictures?probe=1").json() == {"on": False}


def test_every_messages_video_picture_is_listed_however_many_there_are(api, monkeypatch):
    db, as_ = api
    monkeypatch.setattr("member_yt_pictures.picture_url", lambda url, wide=False: "/my/yt/x-w.jpg?k=s" if "youtu" in str(url or "") else "")
    for i in range(130):
        db.t["sermons"].append({"id": f"eeeeeeee-eeee-4eee-8eee-{i:012d}", "business_id": BIZ, "series_id": None, "title": f"Week {i}",
                                "published": True, "preached_on": "2025-01-05", "video_url": "https://youtu.be/abcdefghijk",
                                "picture_url": "", "picture_square_url": "", "picture_has_title": True})
    got = as_("owner").get(f"/sermons/{BIZ}/pictures").json()["sermons"]
    assert sum(1 for p in got.values() if p["video"]) == 131


def test_a_team_part_is_held_to_the_same_plan_check_as_the_teams_own_sermons(api, monkeypatch):
    from fastapi import HTTPException
    db, as_ = api
    asked = []

    def need(biz_id, part, user=None):
        asked.append((biz_id, part))
        raise HTTPException(402, {"code": "churchsavvy_plan", "part": part})
    monkeypatch.setattr("churchsavvy_billing.require_part", need)
    assert _post(as_("mo"), kind="series", id=SERIES, photo=picture()).status_code == 402
    assert asked == [(BIZ, "screens")] and not db.seen.stored
    # a seat is the office's, never asked for a ChurchSavvy plan
    assert _post(as_("member"), kind="series", id=SERIES, photo=picture()).status_code == 200


def test_the_too_small_words_match_the_number_checked():
    assert str(sp.MIN_WIDE) in sp.ERRORS["small"]
    assert sp.prepare(picture(sp.MIN_WIDE, 360))["wide"]
    with pytest.raises(sp.PictureError):
        sp.prepare(picture(sp.MIN_WIDE - 2, 360))


def test_the_page_can_say_a_plain_photo_was_uploaded(api):
    db, as_ = api
    assert _post(as_("owner"), kind="sermon", id=SERMON, photo=picture(), has_title="false").status_code == 200
    row = _sermon(db)
    assert row["picture_url"].endswith("-wide.jpg") and "/sermon-picture-" in row["picture_url"]
    assert row["picture_has_title"] is False


@pytest.mark.parametrize("verdict,status,line", [("no", 400, "no"), ("down", 503, "busy")])
def test_a_picture_that_fails_the_check_keeps_nothing(api, verdict, status, line):
    db, as_ = api
    db.seen.verdict = verdict
    r = _post(as_("owner"), kind="series", id=SERIES, photo=picture())
    assert r.status_code == status and r.json()["detail"] == sp.ERRORS[line]
    assert not db.seen.stored and not db.seen.merged and _series(db)["cover_url"] == ""


def test_a_library_photo_is_picked_without_the_check_and_gets_the_name_set_over_it(api):
    db, as_ = api
    r = _post(as_("member"), kind="series", id=SERIES, pick=CANDLE)
    assert r.status_code == 200, r.text
    assert db.seen.fetched == [CANDLE] and not db.seen.screened and not db.seen.merged
    row = _series(db)
    assert row["cover_url"].endswith("-wide.jpg") and row["cover_has_title"] is False


@pytest.mark.parametrize("pick", ["https://elsewhere.example/tracker.png", "https://evil.example/x.png",
                                  f"{BASE}/storage/v1/object/public/business-assets/brand/{OTHER}/theirs.webp",
                                  "http://169.254.169.254/latest/meta-data", "file:///etc/passwd"])
def test_only_a_photo_in_the_churchs_own_library_can_be_picked(api, pick):
    db, as_ = api
    r = _post(as_("owner"), kind="series", id=SERIES, pick=pick)
    assert r.status_code == 400 and r.json()["detail"] == sp.ERRORS["pick"]
    assert not db.seen.fetched and not db.seen.stored


def test_nothing_chosen_is_said_in_words(api):
    db, as_ = api
    r = _post(as_("owner"), kind="series", id=SERIES)
    assert r.status_code == 400 and r.json()["detail"] == sp.ERRORS["pick"]


def test_the_videos_own_picture_goes_on_its_message_only(api, monkeypatch):
    db, as_ = api
    asked = []
    monkeypatch.setattr("member_yt_pictures.get", lambda vid, wide: asked.append((vid, wide)) or picture(1280, 720))
    assert _post(as_("owner"), kind="sermon", id=SERMON, pick="video").status_code == 200
    assert asked == [("abcdefghijk", True)] and not db.seen.screened
    assert _sermon(db)["picture_url"].endswith("-wide.jpg") and _sermon(db)["picture_has_title"] is False
    # a series has no video; a message with no YouTube link has none to take
    assert _post(as_("owner"), kind="series", id=SERIES, pick="video").json()["detail"] == sp.ERRORS["pick"]
    r = _post(as_("owner"), kind="sermon", id=PLAIN, pick="video")
    assert r.status_code == 400 and r.json()["detail"] == sp.ERRORS["video"]


def test_youtube_not_answering_is_try_again_and_no_picture_is_plain(api, monkeypatch):
    db, as_ = api
    monkeypatch.setattr("member_yt_pictures.get", lambda vid, wide: None)
    assert _post(as_("owner"), kind="sermon", id=SERMON, pick="video").status_code == 503
    monkeypatch.setattr("member_yt_pictures.get", lambda vid, wide: b"")
    assert _post(as_("owner"), kind="sermon", id=SERMON, pick="video").json()["detail"] == sp.ERRORS["video"]
    assert not db.seen.stored


def test_too_many_at_once_waits(api, monkeypatch):
    db, as_ = api
    monkeypatch.setattr("rate_limit.allow_strict", lambda bucket, key, **k: False)
    r = _post(as_("owner"), kind="series", id=SERIES, photo=picture())
    assert r.status_code == 429 and not db.seen.stored


def test_a_file_over_twelve_megabytes_is_refused_before_it_is_opened(api, monkeypatch):
    db, as_ = api
    monkeypatch.setattr(sp, "MAX_BYTES", 1000)
    r = _post(as_("owner"), kind="series", id=SERIES, photo=picture())
    assert r.status_code == 400 and r.json()["detail"] == sp.ERRORS["bad"] and not db.seen.screened


def test_a_storage_failure_saves_nothing(api, monkeypatch):
    db, as_ = api
    monkeypatch.setattr("brand_engine._storage_upload", lambda key, raw, ctype: (None, "down"))
    assert _post(as_("owner"), kind="series", id=SERIES, photo=picture()).status_code == 503
    assert _series(db)["cover_url"] == ""


# ─── taking one off, and the current series ──────────────────────────


def test_removing_a_cover_clears_all_three(api):
    db, as_ = api
    _series(db, SERIES2)["cover_has_title"] = False
    r = as_("mo").post(f"/sermons/{BIZ}/picture/remove", json={"kind": "series", "id": SERIES2})
    assert r.status_code == 200 and r.json()["message"] == sp.GONE["series"]
    row = _series(db, SERIES2)
    assert (row["cover_url"], row["cover_square_url"], row["cover_has_title"]) == ("", "", True)
    assert row["is_current"] is True, "taking the cover off doesn't unmark the series"


def test_one_current_series_a_church(api):
    db, as_ = api
    r = as_("owner").put(f"/sermons/{BIZ}/series/{SERIES}/current", json={"on": True})
    assert r.status_code == 200 and "Light Has Come is your current series" in r.json()["message"]
    assert _series(db)["is_current"] is True and _series(db, SERIES2)["is_current"] is False
    assert as_("owner").put(f"/sermons/{BIZ}/series/{SERIES}/current", json={"on": False}).status_code == 200
    assert not any(s["is_current"] for s in db.t["sermon_series"] if s["business_id"] == BIZ)
    assert as_("owner").put(f"/sermons/{BIZ}/series/{SERIES}/current", json={"on": "yes"}).status_code == 400
    assert as_("owner").put(f"/sermons/{BIZ}/series/{THEIRS}/current", json={"on": True}).status_code == 404


# ─── what is where ───────────────────────────────────────────────────


def test_the_listing_shows_only_addresses_in_the_churchs_own_folder(api):
    db, as_ = api
    got = as_("owner").get(f"/sermons/{BIZ}/pictures").json()
    assert got["series"][SERIES2] == {"wide": f"{FOLDER}/grace-wide.jpg", "square": f"{FOLDER}/grace-square.webp",
                                      "has_title": True, "current": True, "site": "", "named": ""}
    assert got["series"][SERIES]["wide"] == "" and got["series"][SERIES]["current"] is False
    assert got["sermons"][PLAIN]["wide"] == "", "an address outside our storage is never drawn"
    assert got["sermons"][SERMON]["video"].startswith("/my/yt/abcdefghijk-w.jpg") or got["sermons"][SERMON]["video"] == ""
    assert got["library"] == [CANDLE, CHOIR], "the gallery's outside address isn't offered"
    assert THEIRS not in got["sermons"] and got["church"] == ""


def test_a_failed_read_is_a_503_never_an_empty_library(api, monkeypatch):
    db, as_ = api
    assert as_("owner").get(f"/sermons/{BIZ}/pictures").status_code == 200  # the columns answered once
    real = sb_clients.sb_get_as_service
    monkeypatch.setattr(sb_clients, "sb_get_as_service",
                        lambda path, **k: None if path.startswith("/sermons?business_id") else real(path, **k))
    assert as_("owner").get(f"/sermons/{BIZ}/pictures").status_code == 503


# ─── Chief ───────────────────────────────────────────────────────────


def _chief(db, verb, action, who="owner", biz=BIZ):
    import chief_of_staff
    import chief_sermon_pictures as csp
    token = chief_of_staff._TURN_USER_ID.set(IDS[who] if who else None)
    try:
        return asyncio.run(getattr(csp, f"handle_{verb}")(None, {"id": biz}, action))
    finally:
        chief_of_staff._TURN_USER_ID.reset(token)


def test_the_three_verbs_are_registered_dispatched_taught_and_in_the_ledger():
    import json
    import action_registry
    import chief_areas
    import chief_of_staff
    import chief_prompt
    src = open(chief_prompt.__file__, encoding="utf-8").read()
    for verb in ("set_series_cover", "set_sermon_picture", "set_current_series"):
        assert verb in chief_of_staff.ACTION_HANDLERS, verb
        assert action_registry.effect(verb) == action_registry.WRITE, verb
        assert action_registry.reversibility(verb) == "A", verb
        assert f'"type":"{verb}"' in src, verb
    ledger = json.load(open(os.path.join(ROOT, "chief_impact.json"), encoding="utf-8"))["verbs"]
    assert ledger["POST /sermons/{business_id}/picture"] == "set_sermon_picture"
    assert ledger["POST /sermons/{business_id}/picture/remove"] == "set_sermon_picture"
    assert ledger["PUT /sermons/{business_id}/series/{series_id}/current"] == "set_current_series"
    assert "thumbnail" not in src.split("set_series_cover")[1][:1500].replace('never "thumbnail"', "")


def test_whats_new_waits_on_the_same_switch(monkeypatch):
    """The app's two entries (sermon pictures, the Library) name these keys:
    a church is told only where the switch is on for it."""
    import platform_updates as PU
    for key in ("sermon_pictures", "church_library"):
        assert PU.SWITCHES[key] == "sermon_pictures"
        monkeypatch.setenv("SERMON_PICTURES", "off")
        assert PU.switch_mode(key) == "off" and PU.switch_on(key, BIZ) is False
        monkeypatch.setenv("SERMON_PICTURES", "on")
        assert PU.switch_mode(key) == "on" and PU.switch_on(key, BIZ) is True
        monkeypatch.setenv("SERMON_PICTURES", "owner")
        monkeypatch.setattr("member_asks.platform_church", lambda b: str(b) == BIZ)
        assert PU.switch_on(key, BIZ) is True and PU.switch_on(key, OTHER) is False


def test_chief_sets_a_cover_from_the_library_photo_named(db):
    out = _chief(db, "set_series_cover", {"series": "light has come", "photo": "the candle photo from our library"})
    assert not out.get("failed"), out
    assert out["label"] == "🖼 Cover set for Light Has Come" and "has its cover" in out["result"]
    assert db.seen.fetched == [CANDLE] and not db.seen.screened
    assert _series(db)["cover_url"].endswith("-wide.jpg") and _series(db)["cover_has_title"] is False
    assert "Still showing your church colour only: 'Vision Night'." in out["result"]


def test_chief_asks_when_two_match_and_says_when_none_does(db):
    db.t["businesses"][0]["settings"]["media_library"]["gallery"].append(
        {"id": "g4", "url": f"{FOLDER}/candle-two.webp", "alt": "Another candle", "sort_order": 4})
    out = _chief(db, "set_series_cover", {"series": "Light Has Come", "photo": "candle"})
    assert out["failed"] and "2 photos in your library match" in out["result"] and not db.seen.stored
    out = _chief(db, "set_series_cover", {"series": "Light Has Come", "photo": "a giraffe"})
    assert out["failed"] and "couldn't find a photo" in out["result"] and "upload it in Media → Sermons" in out["result"]
    out = _chief(db, "set_series_cover", {"series": "Romans", "photo": "choir"})
    assert out["failed"] and "couldn't find one called 'Romans'" in out["result"]
    out = _chief(db, "set_series_cover", {"series": "Light Has Come"})
    assert out["failed"] and "which photo" in out["result"]


def test_chief_takes_a_cover_off(db):
    out = _chief(db, "set_series_cover", {"series": "Grace Upon Grace", "remove": True})
    assert not out.get("failed") and _series(db, SERIES2)["cover_url"] == ""


def test_chief_gives_a_message_its_videos_picture_or_its_series_cover_back(db, monkeypatch):
    monkeypatch.setattr("member_yt_pictures.get", lambda vid, wide: picture(1280, 720))
    out = _chief(db, "set_sermon_picture", {"sermon": "latest", "from": "video"})
    assert not out.get("failed") and out["label"] == "🖼 Picture set for Peace With God"
    assert _sermon(db)["picture_url"].endswith("-wide.jpg")
    out = _chief(db, "set_sermon_picture", {"sermon": "Peace With God", "from": "series"})
    assert not out.get("failed") and _sermon(db)["picture_url"] == "" and "wears its series cover" in out["result"]
    out = _chief(db, "set_sermon_picture", {"sermon": "Vision Night", "from": "video"})
    assert out["failed"] and "no YouTube video" in out["result"]
    out = _chief(db, "set_sermon_picture", {"sermon": "Peace With God"})
    assert out["failed"] and "which picture" in out["result"]


def test_chief_marks_the_current_series(db):
    out = _chief(db, "set_current_series", {"series": "Light Has Come"})
    assert not out.get("failed") and out["label"] == "📌 Current series: Light Has Come"
    assert _series(db)["is_current"] is True and _series(db, SERIES2)["is_current"] is False
    out = _chief(db, "set_current_series", {"series": "Light Has Come", "on": False})
    assert _series(db)["is_current"] is False and "no longer" in out["result"]


@pytest.mark.parametrize("who,line", [("viewer", "Someone who can edit them"), ("stranger", "Someone who can edit them"),
                                      (None, "signed in and asking me yourself")])
def test_chief_holds_to_the_seat_of_whoever_is_asking(db, who, line):
    for verb, action in (("set_series_cover", {"series": "Light Has Come", "photo": "candle"}),
                         ("set_sermon_picture", {"sermon": "latest", "from": "series"}),
                         ("set_current_series", {"series": "Light Has Come"})):
        out = _chief(db, verb, action, who=who)
        assert out["failed"] and line in out["result"], (verb, out)
        assert set(out) >= {"result", "label"}
    assert not db.seen.stored and not db.writes


def test_chief_is_off_with_the_switch_and_in_the_sample_church(db, monkeypatch):
    out = _chief(db, "set_series_cover", {"series": "x", "photo": "y"}, biz=SAMPLE)
    assert out["failed"] and out["result"].endswith(sp.SAMPLE)
    monkeypatch.setenv("SERMON_PICTURES", "off")
    out = _chief(db, "set_series_cover", {"series": "Light Has Come", "photo": "candle"})
    assert out["failed"] and "aren't switched on" in out["result"] and not db.seen.stored
