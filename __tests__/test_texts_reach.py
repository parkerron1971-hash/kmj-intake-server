"""A church's texts, through the server (texts_reach.py, M-23 step 3, group 2).

1. Who the texts, the email replies and member messaging open for, read the way the database's rule reads it
   (APPLY-2026-12-09-church-texts-messaging.sql): the owner, an Admin, a login with no area (or none the church
   knows), whoever is over the lanes, and the areas and duties each part names. The lists here are held to the
   SQL's own, so the two can't drift apart.
2. The Texts list and badge: the whole list for a login the texts open for; Worship & media's is their
   volunteers' conversations (people on a Sunday serving team), never a text that became a prayer or care
   request (Kevin, 2026-12-09), and nothing else; everyone else is told whose they are. A business behind no
   church wall is unchanged.
3. Every Texts route that reads or changes one conversation asks the same check before it reads anything.
4. A teen's parent link (POST /messaging/guardians): at a church the owner, an Admin or a safety officer.

The store answers the modules' real PostgREST paths (filters parsed, not matched). Made-up ids only."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote

import pytest
from fastapi import HTTPException

import chief_areas
import texts_reach as ctr
import messaging_router as mr

REAL_STANDING = ctr.standing          # conftest pins it to "no rule in front" for every other test

CHURCH, SHOP, OTHER = ("11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222",
                       "33333333-3333-4333-8333-333333333333")
_n = iter(range(1, 100))
U = {name: f"00000000-0000-4000-8000-{next(_n):012d}" for name in (
    "owner", "admin", "care", "office", "safety", "kids", "media", "teacher", "open", "odd", "texter", "greeter",
    "mailer", "rules", "overseer", "officer", "gone", "viewer", "member", "stranger", "barber", "shop_hand")}
VOL, GUEST, TEEN, PARENT, ELSEWHERE = (f"cccccccc-0000-4000-8000-{n:012d}" for n in range(1, 6))
TEAM_GROUP, BIBLE_STUDY = "aaaaaaaa-0000-4000-8000-000000000001", "aaaaaaaa-0000-4000-8000-000000000002"

# The church's logins: (role, areas, duty rows, safety officer, revoked).
SEATS = {
    "admin": ("admin", ["office"]),
    "care": ("manager", ["people_care"]),
    "office": ("manager", ["messages_safety", "office"]),
    "safety": ("manager", ["messages_safety"]),
    "kids": ("manager", ["kids_youth"]),
    "media": ("manager", ["worship_media"]),
    "teacher": ("manager", ["groups_classes"]),
    "open": ("manager", None),
    "odd": ("manager", ["somewhere_else"]),
    "texter": ("manager", ["worship_media"], ["weekly_text"]),
    "greeter": ("manager", ["website_outreach"], ["first_guests"]),
    "mailer": ("manager", ["website_outreach"], ["church_email"]),
    "rules": ("manager", ["website_outreach"], ["chat_rules"]),
    "overseer": ("manager", ["groups_classes"], ["oversee_lanes"]),
    "officer": ("manager", ["worship_media"], [], True),
    "gone": ("manager", ["people_care"], [], False, True),
    "viewer": ("viewer", ["people_care"]),
    "member": ("member", ["office"]),
}
KEEPS_ALL = {"owner", "admin", "open", "odd", "overseer"}
TEXTS = KEEPS_ALL | {"care", "office", "texter", "greeter", "viewer", "member"}
REPLIES = KEEPS_ALL | {"care", "office", "safety", "mailer", "viewer", "member"}


class Store:
    def __init__(self):
        self.tables = {
            "businesses": [{"id": CHURCH, "owner_id": U["owner"], "type": "church"},
                           {"id": SHOP, "owner_id": U["barber"], "type": "barber"},
                           {"id": OTHER, "owner_id": U["stranger"], "type": "church"}],
            "business_users": [], "church_duty_holders": [], "msg_safety_officers": [], "msg_guardians": [],
            "serve_teams": [{"business_id": CHURCH, "group_id": TEAM_GROUP}],
            "group_members": [{"business_id": CHURCH, "group_id": TEAM_GROUP, "contact_id": VOL},
                              {"business_id": CHURCH, "group_id": BIBLE_STUDY, "contact_id": GUEST}],
            "contacts": [{"id": c, "business_id": CHURCH} for c in (VOL, GUEST, TEEN, PARENT)]
            + [{"id": ELSEWHERE, "business_id": SHOP}],
            "sms_messages": [
                {"id": "m1", "business_id": CHURCH, "contact_id": VOL, "direction": "inbound", "read": False,
                 "created_at": "2026-12-01T10:00:00Z", "message": "made-up"},
                {"id": "m2", "business_id": CHURCH, "contact_id": GUEST, "direction": "inbound", "read": False,
                 "created_at": "2026-12-02T10:00:00Z", "message": "made-up"},
                {"id": "m3", "business_id": CHURCH, "contact_id": VOL, "direction": "outbound", "read": True,
                 "created_at": "2026-12-03T10:00:00Z", "message": "made-up"},
                {"id": "m4", "business_id": CHURCH, "contact_id": None, "direction": "inbound", "read": False,
                 "created_at": "2026-12-04T10:00:00Z", "message": "made-up"},
                {"id": "m5", "business_id": SHOP, "contact_id": ELSEWHERE, "direction": "inbound", "read": False,
                 "created_at": "2026-12-05T10:00:00Z", "message": "made-up"}],
            "sms_bindings": [{"business_id": CHURCH, "customer_phone": "+15550000000", "bound_at": "1"}],
        }
        for name, (role, areas, *rest) in SEATS.items():
            duties, officer, revoked = (list(rest) + [[], False, False][len(rest):])[:3]
            self.tables["business_users"].append({"business_id": CHURCH, "user_id": U[name], "role": role,
                                                  "status": "active", "areas": areas,
                                                  "revoked_at": "2026-12-01" if revoked else None})
            self.tables["church_duty_holders"] += [{"business_id": CHURCH, "user_id": U[name], "duty": d}
                                                   for d in duties]
            if officer:
                self.tables["msg_safety_officers"].append({"business_id": CHURCH, "user_id": U[name]})
        self.tables["business_users"].append({"business_id": SHOP, "user_id": U["shop_hand"], "role": "member",
                                              "status": "active", "areas": ["worship_media"], "revoked_at": None})
        self.writes, self.fail = [], set()

    @staticmethod
    def _split(path):
        table, _, query = path.lstrip("/").partition("?")
        filters, order, limit = [], None, None
        for part in query.split("&") if query else []:
            key, _, val = part.partition("=")
            if key == "order":
                order = val
            if key == "limit":
                limit = int(val)
            if key in ("select", "order", "limit", "on_conflict"):
                continue
            op, _, arg = val.partition(".")
            filters.append((key, op, unquote(arg)))
        return table, filters, order, limit

    @staticmethod
    def _text(v):
        return str(v).lower() if isinstance(v, bool) else str(v)

    @staticmethod
    def _field(row, key):
        col, _, sub = key.partition("->>")
        return (row.get(col) or {}).get(sub) if sub else row.get(col)

    @classmethod
    def _keeps(cls, row, filters):
        for key, op, arg in filters:
            v = cls._field(row, key)
            if op == "eq" and cls._text(v) != arg:
                return False
            if op == "in" and cls._text(v) not in arg.strip("()").split(","):
                return False
            if op == "is" and arg == "null" and v is not None:
                return False
        return True

    def get(self, path, redact=False):
        table, f, order, limit = self._split(path)
        if ("get", table) in self.fail:
            return None
        rows = [dict(r) for r in self.tables.get(table, []) if self._keeps(r, f)]
        select = next((unquote(p[7:]) for p in path.partition("?")[2].split("&") if p.startswith("select=")), "")
        for item in select.split(","):
            alias, _, src = item.partition(":")
            if src:
                for r in rows:
                    r[alias] = self._field(r, src)
        if order:
            for key in reversed(order.split(",")):
                name, _, way = key.partition(".")
                rows.sort(key=lambda r: str(r.get(name)), reverse=way == "desc")
        return rows[:limit] if limit else rows

    def count(self, path):
        if ("count", path.split("?")[0].lstrip("/")) in self.fail:
            return None
        return len(self.get(path))

    def post(self, path, body, prefer=None, redact=False):
        table = path.lstrip("/").split("?")[0]
        if ("post", table) in self.fail:
            return None
        self.tables[table].append(dict(body))
        self.writes.append(("post", table, body))
        return [dict(body)]

    def patch(self, path, body, redact=False):
        table, f, _, _ = self._split(path)
        if ("patch", table) in self.fail:
            return None
        hit = [r for r in self.tables[table] if self._keeps(r, f)]
        for r in hit:
            r.update(body)
        self.writes.append(("patch", table, path))
        return [dict(r) for r in hit]

    def delete(self, path):
        table, f, _, _ = self._split(path)
        if ("delete", table) in self.fail:
            return False
        self.tables[table] = [r for r in self.tables[table] if not self._keeps(r, f)]
        self.writes.append(("delete", table, path))
        return True


@pytest.fixture()
def db(monkeypatch):
    import sb_clients
    s = Store()
    monkeypatch.setattr(sb_clients, "sb_get_as_service", s.get)
    monkeypatch.setattr(sb_clients, "sb_count_as_service", s.count)
    monkeypatch.setattr(sb_clients, "sb_post_as_service", s.post)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", s.patch)
    monkeypatch.setattr(sb_clients, "sb_delete_as_service", s.delete)
    monkeypatch.setattr(ctr, "standing", REAL_STANDING)
    chief_areas.forget()
    return s


def who(name):
    return SimpleNamespace(id=U[name], email=None, role="authenticated")


def refused(fn, *a, **k):
    with pytest.raises(HTTPException) as e:
        fn(*a, **k)
    return e.value.status_code, e.value.detail


# ─── 1. Who the rule lets in ─────────────────────────────────────────

def test_the_texts_and_the_replies_open_for_who_the_database_rule_lets_in(db):
    for name in ["owner", *SEATS]:
        st = ctr.standing(CHURCH, U[name])
        assert ctr.texts_open(st) == (name in TEXTS), name
        assert ctr.replies_open(st) == (name in REPLIES), name


def test_a_business_behind_no_wall_and_its_owner_have_no_rule_in_front(db):
    assert ctr.standing(SHOP, U["shop_hand"]) is None
    assert ctr.standing(SHOP, U["barber"]) is None
    assert ctr.standing(CHURCH, U["owner"]) is None


def test_a_login_with_no_seat_and_a_revoked_one_open_nothing(db):
    for name in ("stranger", "gone"):
        st = ctr.standing(CHURCH, U[name])
        assert not ctr.texts_open(st) and not ctr.replies_open(st), name


def test_a_read_that_fails_is_a_503_never_a_yes(db):
    for table in ("businesses", "business_users", "church_duty_holders"):
        db.fail = {("get", table)}
        assert refused(ctr.standing, CHURCH, U["media"])[0] == 503, table


SQL = (Path(__file__).resolve().parent.parent / "supabase" / "APPLY-2026-12-09-church-texts-messaging.sql").read_text()


def _array(text):
    return tuple(re.findall(r"'+(\w+)'+", text))


def test_the_lists_here_are_the_sql_files_own():
    import church_areas
    known = re.search(r"&& array\[([^\]]*)\]", SQL)
    assert known and _array(known.group(1)) == ctr.KNOWN_AREAS == church_areas.AREA_ORDER
    texts = re.search(r"create policy church_reach_texts on public\.%I as restrictive[\s\S]*?array\[([^\]]*)\],"
                      r"[\s\S]*?array\[([^\]]*)\]", SQL)
    assert texts and _array(texts.group(1)) == ctr.TEXTS_AREAS == chief_areas.TEXTS
    assert _array(texts.group(2)) == ctr.TEXTS_DUTIES
    mail = re.search(r"create policy church_reach_email on public\.email_replies as restrictive[\s\S]*?"
                     r"array\[([^\]]*)\], array\[([^\]]*)\]", SQL)
    assert mail and _array(mail.group(1)) == ctr.REPLIES_AREAS == chief_areas.WITH_PEOPLE
    assert _array(mail.group(2)) == ctr.REPLIES_DUTIES
    msg = re.search(r"church_area_reach\(b_id, array\[([^\]]*)\], array\[([^\]]*)\]\)", SQL)
    assert msg and _array(msg.group(1)) == ctr.MESSAGING_AREAS and _array(msg.group(2)) == ctr.MESSAGING_DUTIES
    assert f"h.duty = 'oversee_lanes'" in SQL and ctr.OVERSEE == "oversee_lanes"


# ─── 2. The Texts list and its badge ─────────────────────────────────

def test_a_login_the_texts_open_for_reads_the_whole_list(db):
    for name in TEXTS:
        got = ctr.texts_list(CHURCH, who(name))
        assert got["view"] == "all", name
        assert [m["id"] for m in got["messages"]] == ["m4", "m3", "m2", "m1"]
        assert got["bindings"] and got["unread"] == 3
        assert ctr.get_texts_unread(CHURCH, user=who(name)) == {"view": "all", "unread": 3}


def test_worship_and_media_read_their_volunteers_conversations_and_nothing_else(db):
    for name in ("media", "officer"):
        got = ctr.texts_list(CHURCH, who(name))
        assert got["view"] == "volunteers"
        assert [m["id"] for m in got["messages"]] == ["m3", "m1"], name
        assert got["bindings"] == [] and got["unread"] == 1
        assert ctr.get_texts_unread(CHURCH, user=who(name)) == {"view": "volunteers", "unread": 1}


def test_no_serving_team_means_an_empty_list_for_worship_and_media(db):
    db.tables["serve_teams"] = []
    got = ctr.texts_list(CHURCH, who("media"))
    assert got == {"view": "volunteers", "messages": [], "bindings": [], "unread": 0}


def test_everyone_else_at_the_church_is_told_whose_the_texts_are(db):
    for name in ("safety", "kids", "teacher", "mailer", "rules", "gone"):
        status, detail = refused(ctr.texts_list, CHURCH, who(name))
        assert status == 403 and "People & care" in detail, name
        assert refused(ctr.get_texts_unread, CHURCH, user=who(name))[0] == 403
    # No seat at all: the seat check first, as every Texts route had it.
    assert refused(ctr.texts_list, CHURCH, who("stranger"))[0] == 404


def test_a_business_behind_no_wall_reads_as_before(db):
    got = ctr.texts_list(SHOP, who("shop_hand"))
    assert got["view"] == "all" and [m["id"] for m in got["messages"]] == ["m5"]
    assert refused(ctr.texts_list, SHOP, who("media"))[0] == 404


def test_the_list_reads_are_pinned_to_the_business(db):
    got = ctr.texts_list(CHURCH, who("owner"))
    assert all(m["business_id"] == CHURCH for m in got["messages"])
    assert refused(ctr.texts_list, "not-an-id", who("owner"))[0] == 400


def test_a_count_that_fails_is_a_503_never_zero(db):
    db.fail = {("count", "sms_messages")}
    assert refused(ctr.texts_list, CHURCH, who("owner"))[0] == 503
    assert refused(ctr.get_texts_unread, CHURCH, user=who("owner"))[0] == 503
    db.fail = {("get", "sms_messages")}
    assert refused(ctr.get_texts_unread, CHURCH, user=who("media"))[0] == 503


# Kevin, 2026-12-09: Worship & media see their volunteers' conversations, but a text that became a prayer or care
# request is hidden from them. "Add to prayer" (text_room.add_prayer) keeps the text's id on the request.
PRAYER = {"id": "r1", "business_id": CHURCH, "submission": {"sms_message_id": "m1", "prayer_request": "made-up"}}


def test_a_text_that_became_a_prayer_or_care_request_is_hidden_from_worship_and_media(db):
    # Another church's request naming a text here hides nothing.
    db.tables["ministry_care_requests"] = [PRAYER, {"id": "r2", "business_id": OTHER,
                                                    "submission": {"sms_message_id": "m3"}}]
    for name in ("media", "officer"):
        got = ctr.texts_list(CHURCH, who(name))
        assert [m["id"] for m in got["messages"]] == ["m3"] and got["unread"] == 0, name
        assert ctr.get_texts_unread(CHURCH, user=who(name)) == {"view": "volunteers", "unread": 0}
    # People & care and the Office read it as before, unread.
    got = ctr.texts_list(CHURCH, who("care"))
    assert [m["id"] for m in got["messages"]] == ["m4", "m3", "m2", "m1"] and got["unread"] == 3
    assert ctr.shown(CHURCH, "all", [{"id": "m1"}]) == [{"id": "m1"}]


def test_a_failed_read_of_the_requests_shows_no_text_at_all(db):
    db.fail = {("get", "ministry_care_requests")}
    assert refused(ctr.texts_list, CHURCH, who("media"))[0] == 503
    assert refused(ctr.get_texts_unread, CHURCH, user=who("media"))[0] == 503
    assert ctr.texts_list(CHURCH, who("care"))["view"] == "all"      # never asked for the whole list


def test_the_conversation_and_marking_it_read_leave_the_prayer_text_out(db, monkeypatch):
    import sms_service

    async def get(client, path):
        return db.get(path)

    async def patch(client, path, body):
        return db.patch(path, body)

    monkeypatch.setattr(sms_service, "_sb_get", get)
    monkeypatch.setattr(sms_service, "_sb_patch_rows", patch)
    db.tables["ministry_care_requests"] = [PRAYER]
    talk = lambda name: [m["id"] for m in asyncio.run(sms_service.get_conversation(CHURCH, VOL, user=who(name)))["messages"]]
    mark = lambda name: asyncio.run(sms_service.mark_read(sms_service.MarkReadRequest(business_id=CHURCH, contact_id=VOL),
                                                          user=who(name)))
    assert talk("media") == ["m3"] and talk("care") == ["m1", "m3"]
    # Opening it doesn't mark the prayer text read: it stays on People & care's list.
    assert mark("media") == {"ok": True, "marked": 0}
    assert next(m for m in db.tables["sms_messages"] if m["id"] == "m1")["read"] is False
    db.tables["ministry_care_requests"] = []
    assert talk("media") == ["m1", "m3"]
    assert mark("media") == {"ok": True, "marked": 1}
    assert [m["id"] for m in db.tables["sms_messages"] if m["read"] is False] == ["m2", "m4", "m5"]


def test_a_draft_for_worship_and_media_never_reads_the_prayer_text(db, monkeypatch):
    import billing_limits
    import rate_limit
    import spend_guard
    import text_room
    seen = {}

    async def aget(client, path):
        return db.get(path)

    def prompt(business, **kw):
        seen["texts"] = [t["id"] for t in kw["texts"]]
        raise HTTPException(418, "drafted")

    monkeypatch.setattr(rate_limit, "allow", lambda *a, **k: True)
    monkeypatch.setattr(billing_limits, "require_units", lambda *a, **k: None)
    monkeypatch.setattr(spend_guard, "over_budget", lambda *a, **k: False)
    monkeypatch.setattr(text_room, "_business", lambda biz: {"type": "church", "name": "Made Up"})
    monkeypatch.setattr(text_room, "_is_church", lambda business: False)
    monkeypatch.setattr(text_room, "_aget", aget)
    monkeypatch.setattr(text_room, "public_facts", lambda biz, business: [])
    monkeypatch.setattr(text_room, "draft_prompt", prompt)
    db.tables["contacts"][0]["name"] = "Made Up"
    db.tables["ministry_care_requests"] = [PRAYER]
    for name, texts in (("media", ["m3"]), ("care", ["m1", "m3"])):
        _stops(lambda: text_room.draft_reply(text_room.DraftIn(business_id=CHURCH, contact_id=VOL), user=who(name)))
        assert seen["texts"] == texts, name


def test_require_lets_worship_and_media_into_a_volunteers_conversation_only(db):
    assert ctr.require(CHURCH, who("media"), contact_id=VOL) == "volunteers"
    for kwargs in ({"contact_id": GUEST}, {}, {"contact_id": VOL, "whole": True}):
        status, detail = refused(ctr.require, CHURCH, who("media"), **kwargs)
        assert status == 403 and "volunteers" in detail, kwargs
    assert ctr.require(CHURCH, who("care"), whole=True) == "all"
    # The seat level is the route's own check, first: a viewer seat doesn't change a text.
    assert ctr.view(CHURCH, who("viewer")) == "all"
    assert refused(ctr.view, CHURCH, who("viewer"), "member")[0] == 404


# ─── 3. Every Texts route asks the same check first ──────────────────

class Asked(Exception):
    pass


@pytest.fixture()
def asked(monkeypatch, db):
    calls = []

    def stop(business_id, user, **kw):
        calls.append({"business_id": str(business_id), **kw})
        raise HTTPException(418, "asked")

    def stop_view(business_id, user):
        calls.append({"business_id": str(business_id), "view": True})
        raise HTTPException(418, "asked")

    monkeypatch.setattr(ctr, "require", stop)
    monkeypatch.setattr(ctr, "texts_view", stop_view)
    return calls


def _stops(call):
    with pytest.raises(HTTPException) as e:
        out = call()
        if asyncio.iscoroutine(out):
            asyncio.run(out)
    assert e.value.status_code == 418


def test_each_texts_route_asks_the_texts_check_after_its_seat_check_and_before_it_reads(asked, db):
    import new_here
    import sms_service
    import text_room
    _stops(lambda: sms_service.get_conversation(CHURCH, VOL, user=who("media")))
    _stops(lambda: sms_service.mark_read(sms_service.MarkReadRequest(business_id=CHURCH, contact_id=VOL),
                                         user=who("media")))
    _stops(lambda: text_room.person(business_id=CHURCH, contact_id=VOL, phone="", user=who("media")))
    _stops(lambda: text_room.draft_reply(text_room.DraftIn(business_id=CHURCH, contact_id=VOL), user=who("media")))
    _stops(lambda: text_room.save_guest(text_room.GuestIn(business_id=CHURCH, name="A", phone="5550000000"),
                                        user=who("media")))
    _stops(lambda: text_room.add_prayer(text_room.PrayerIn(business_id=CHURCH, message_id="m1"), user=who("media")))
    _stops(lambda: text_room.prayer_marks(business_id=CHURCH, ids="", user=who("media")))
    _stops(lambda: new_here.get_new_here(CHURCH, user=who("media")))
    assert [(c.get("contact_id"), c.get("whole"), c.get("view")) for c in asked] == [
        (VOL, None, None), (VOL, None, None), (VOL, None, None), (VOL, None, None),
        (None, True, None), (None, True, None), (None, None, True), (None, True, None)]
    # A login with no seat is stopped by the seat check, before the texts' own.
    asked.clear()
    with pytest.raises(HTTPException) as e:
        asyncio.run(sms_service.get_conversation(CHURCH, VOL, user=who("stranger")))
    assert e.value.status_code == 404 and asked == []
    assert all(c["business_id"] == CHURCH for c in asked)
    assert db.writes == []


# ─── 4. A teen's parent link ─────────────────────────────────────────

def _link(name, linked=True, teen=TEEN, parent=PARENT, biz=CHURCH):
    return mr.set_guardian(mr.GuardianIn(business_id=biz, teen_contact_id=teen, guardian_contact_id=parent,
                                         linked=linked), user=who(name))


def test_the_owner_an_admin_and_a_safety_officer_link_and_unlink_a_parent(db):
    for name in ("owner", "admin", "officer"):
        assert _link(name)["linked"] is True
        assert [(g["teen_contact_id"], g["guardian_contact_id"], g["created_by"])
                for g in db.tables["msg_guardians"]] == [(TEEN, PARENT, U[name])]
        _link(name)                                  # twice is still one link
        assert len(db.tables["msg_guardians"]) == 1
        assert _link(name, linked=False)["linked"] is False
        assert db.tables["msg_guardians"] == []


def test_any_other_church_login_is_told_who_links_parents_and_nothing_changes(db):
    for name in ("safety", "office", "kids", "rules", "overseer", "open", "member", "gone"):
        status, detail = refused(_link, name)
        assert (status, detail) == (403, mr.PARENT_LINKS), name
    assert db.writes == []


def test_a_parent_link_is_kept_to_this_churchs_people(db):
    assert refused(_link, "owner", parent=ELSEWHERE)[0] == 404
    assert refused(_link, "owner", parent=TEEN)[0] == 400
    assert refused(_link, "owner", teen="not-a-person")[0] == 400
    assert db.writes == []


def test_the_settings_say_whether_this_login_links_parents(db, monkeypatch):
    monkeypatch.setattr(mr, "officers", lambda biz: [r["user_id"] for r in db.tables["msg_safety_officers"]])
    assert mr.links_parents(CHURCH, who("owner")) and mr.links_parents(CHURCH, who("officer"))
    assert not mr.links_parents(CHURCH, who("safety"))
    db.fail = {("get", "church_duty_holders")}
    import messaging_everyone
    monkeypatch.setattr(messaging_everyone, "on", lambda row: False)
    monkeypatch.setattr(messaging_everyone, "counts_cached", lambda biz: None)
    assert mr.get_settings(business_id=CHURCH, user=who("officer"))["you_link_parents"] is False


def test_at_a_business_behind_no_wall_a_manager_and_up_link_as_before(db):
    db.tables["contacts"] += [{"id": TEEN.replace("cccc", "dddd"), "business_id": SHOP},
                              {"id": PARENT.replace("cccc", "dddd"), "business_id": SHOP}]
    teen, parent = TEEN.replace("cccc", "dddd"), PARENT.replace("cccc", "dddd")
    assert _link("barber", teen=teen, parent=parent, biz=SHOP)["linked"] is True
    assert refused(_link, "shop_hand", teen=teen, parent=parent, biz=SHOP)[0] == 403
