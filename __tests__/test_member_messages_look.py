"""Messages, redesigned (member_messages_look, Kevin 2026-12-09): the inbox
with search, chips and the round +, New message (where the church directory
lives now, everyone listed unless they say no), the redesigned chat (menu,
press and hold, mute), Home's one-time note and My details' one choice.
The member app through its real routes, on test_member_messaging's
in-memory church, with MSG_LOOK on unless a test says otherwise."""
import re

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import member_directory as mdir
import member_messages_look as mml
import member_portal as mp
import __tests__.test_member_messaging as tmm
from __tests__.test_member_messaging import env  # noqa: F401

ANA, BEN, CARL, TEEN = tmm.ANA, tmm.BEN, tmm.CARL, tmm.TEEN
WORSHIP = "00000000-0000-4000-8000-0000000000e9"


def pid(s):
    return f"00000000-0000-4000-8000-0000000000{s}"


KEISHA, DANA, MARIA, OUT, GUEST, GONE, BLOCKED = (pid("f1"), pid("f2"), pid("f3"), pid("f4"), pid("f5"), pid("f6"),
                                                  pid("f7"))
STAMP = "2026-10-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def church(monkeypatch, env):  # noqa: F811
    monkeypatch.setenv("MEMBER_LUMEN", "on")
    monkeypatch.setenv("MSG_LOOK", "on")
    import member_alerts
    import member_portal_threads as mpt
    member_alerts.forget()
    mpt._COUNTS.clear()
    d = env
    d.biz["name"] = "Grace Fellowship"
    d.biz["settings"]["member_portal"] = {"directory": {"on": True}}
    for c in d.t["contacts"]:
        c.update(status="active", updated_at=STAMP)
    for s, name, born, extra in [
        ("f1", "Keisha Brown", "1988-03-03", {}),
        ("f2", "Dana Wells", "1990-04-04", {}),
        ("f3", "Maria Santos", "1984-05-05", {}),
        ("f4", "Olive Out", "1975-06-06", {"metadata": {"directory": {"listed": False}}}),
        ("f5", "Gus Guest", "1981-07-07", {"status": "lead"}),
        ("f6", "Gail Gone", "1969-08-08", {"metadata": {"directory": {"removed": {"reason": "", "at": STAMP}}}}),
        ("f7", "Bo Blocked", "1992-09-09", {}),
    ]:
        d.t["contacts"].append({"id": pid(s), "business_id": tmm.BIZ, "name": name, "birthdate": born,
                                "status": "active", "updated_at": STAMP, **extra})
        d.t["msg_members"].append({"contact_id": pid(s), "business_id": tmm.BIZ, "enabled": True,
                                   "guidelines_at": STAMP})
    d.t["groups"] = [{"id": tmm.GRP, "business_id": tmm.BIZ, "name": "Tuesday Night", "kind": "Small group"},
                     {"id": tmm.YOUTH, "business_id": tmm.BIZ, "name": "Youth", "kind": "Ministry"},
                     {"id": WORSHIP, "business_id": tmm.BIZ, "name": "Worship Team", "kind": "Serving team"}]
    d.t["group_members"].append({"group_id": tmm.GRP, "contact_id": KEISHA, "business_id": tmm.BIZ, "role": "member"})
    d.t["msg_blocks"].append({"blocker_contact_id": BLOCKED, "blocked_contact_id": ANA, "business_id": tmm.BIZ})
    d.t.setdefault("msg_reactions", [])
    d.t.setdefault("children", [])
    monkeypatch.setattr(mdir, "blocked_with", lambda b, me: {
        r["blocked_contact_id"] if r["blocker_contact_id"] == me else r["blocker_contact_id"]
        for r in d.t["msg_blocks"] if me in (r["blocker_contact_id"], r["blocked_contact_id"])})
    return d


def _app(env, who=ANA):  # noqa: F811
    env.who["id"] = who
    app = FastAPI()
    app.include_router(tmm.mpm.router)
    app.include_router(mdir.router)

    @app.get("/my{rest:path}")
    async def _page(rest: str, request: mp.Request):
        return await mp.serve(request, "/my" + rest)
    return TestClient(app, base_url=f"https://{tmm.HOST}")


def _direct(env, a, b):  # noqa: F811
    tmm._start(env, a, b)
    return next(t["id"] for t in env.t["msg_threads"] if t.get("kind") == "direct"
                and {p["contact_id"] for p in env.t["msg_participants"] if p["thread_id"] == t["id"]} == {a, b})


def _visible_rows(html):
    """The inbox rows the server left showing: (kind, name)."""
    out = []
    for m in re.finditer(r'<li (?:class="mx-pinli" )?data-kind="([a-z]+)" data-name="([^"]*)"( hidden)?>', html):
        if not m.group(3):
            out.append((m.group(1), m.group(2)))
    return out


def _people(html):
    """New message's people the server left showing, by name."""
    return [n for n, h in re.findall(r'<li data-name="([^"]*)"( hidden)?><a class="mx-prow"', html) if not h]


# ─── the switch ──────────────────────────────────────────────────────

def test_the_switch_is_on_when_unset_and_only_the_platform_owner_sees_preview(monkeypatch):
    # Every church since 2026-12-09 (Kevin: "turn new message on for everyone").
    monkeypatch.delenv("MSG_LOOK", raising=False)
    assert mml.mode() == "on"
    monkeypatch.setenv("MSG_LOOK", "  ")
    assert mml.mode() == "on"
    monkeypatch.setenv("MSG_LOOK", "nonsense")
    assert mml.mode() == "off"
    import member_lumen as ml
    monkeypatch.setattr(ml, "_platform_church", lambda b: b == "mine")
    monkeypatch.setattr(ml, "is_platform_owner", lambda s: bool(s.get("owner")))
    monkeypatch.setenv("MSG_LOOK", "preview")
    member = {"me": {"id": "x"}}
    assert not mml.visible({"business": {"id": "mine"}, "session": member})
    assert mml.visible({"business": {"id": "mine"}, "session": {**member, "owner": True}})
    assert mml.visible({"business": {"id": "mine"}, "session": {**member, "preview": True}})
    assert not mml.visible({"business": {"id": "other"}, "session": {**member, "owner": True}})
    monkeypatch.setenv("MSG_LOOK", "owner")
    assert mml.visible({"business": {"id": "mine"}, "session": member})
    assert not mml.visible({"business": {"id": "other"}, "session": member})
    monkeypatch.setenv("MSG_LOOK", "on")
    assert mml.visible({"business": {"id": "other"}, "session": None})


def test_switched_off_messages_is_todays_and_new_message_goes_back_to_it(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MSG_LOOK", "off")
    c = _app(env)
    r = c.get("/my/messages")
    assert r.status_code == 200 and "mx-fab" not in r.text and "Start a chat" in r.text
    r = c.get("/my/messages/new", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/my/messages"


# ─── the inbox ───────────────────────────────────────────────────────

def test_the_inbox_has_search_the_chips_requests_and_the_round_plus(env):  # noqa: F811
    tid = _direct(env, ANA, BEN)
    tmm._send(env, ANA, tid, "On it. See you at 7")
    rq = _direct(env, DANA, ANA)
    tmm._send(env, DANA, rq, "Hi Ana!")
    r = _app(env).get("/my/messages")
    assert r.status_code == 200
    h = r.text
    assert 'placeholder="Search your chats"' in h and 'action="/my/messages"' in h
    for label in ("All", "People", "Groups", "Requests"):
        assert f'>{label}' in h
    assert 'aria-current="true">All' in h
    assert "1 person wants to message you" in h and "Dana W." in h
    assert '<a class="mx-fab" href="/my/messages/new" aria-label="New message">' in h
    assert "<em>You:</em> On it. See you at 7" in h
    rows = _visible_rows(h)
    assert ("people", "ben c.") in rows
    assert ("requests", "dana w.") not in rows           # a request waits under Requests
    assert "Start a chat" not in h                         # starting is the + now


def test_search_and_requests_filter_without_the_script(env):  # noqa: F811
    _direct(env, ANA, BEN)
    tmm._send(env, ANA, _direct(env, ANA, KEISHA), "hello")
    rq = _direct(env, DANA, ANA)
    tmm._send(env, DANA, rq, "Hi Ana!")
    c = _app(env)
    h = c.get("/my/messages?q=kei").text
    assert _visible_rows(h) == [("people", "keisha b.")]
    assert '<mark class="mx-hl">Kei</mark>sha B.' in h
    assert 'href="/my/messages/new?q=kei"' in h and "among people at church" in h
    h = c.get("/my/messages?show=requests").text
    assert _visible_rows(h) == [("requests", "dana w.")]
    h = c.get("/my/messages?q=zzz").text
    assert _visible_rows(h) == [] and "No chats match." in h


def test_a_group_wears_its_connect_cover_and_a_person_a_face(env):  # noqa: F811
    _app(env).get(f"/my/messages/group/{tmm.GRP}", follow_redirects=False)
    gt = next(t["id"] for t in env.t["msg_threads"] if t.get("group_id") == tmm.GRP)
    tmm._send(env, KEISHA, gt, "I'll bring plates")
    _direct(env, ANA, BEN)
    h = _app(env).get("/my/messages").text
    assert 'class="cx-crest cx-k-teal mx-cr"' in h        # Tuesday Night, a small group
    assert re.search(r'<span class="mx-face t-[a-z]+" aria-hidden="true">BC</span>', h)


def test_a_chat_that_cant_be_opened_yet_shows_why_and_no_plus(env):  # noqa: F811
    for m in env.t["msg_members"]:
        if m["contact_id"] == ANA:
            m["guidelines_at"] = None
    import member_portal_threads as mpt
    if not mpt.here_open(env.biz):
        r = _app(env).get("/my/messages")
        assert "mx-fab" not in r.text                      # the guidelines page, not the inbox


# ─── New message: the directory ──────────────────────────────────────

def test_new_message_lists_the_church_listed_by_default_and_the_groups(env):  # noqa: F811
    h = _app(env).get("/my/messages/new").text
    names = _people(h)
    assert "ben carter" not in names                      # names are the records' own
    assert "ben cole" in names and "keisha brown" in names and "dana wells" in names and "maria santos" in names
    assert "carl moss" in names and "pam rivers" in names
    for gone in ("olive out", "gus guest", "gail gone", "bo blocked", "tia rivers", "theo hill", "nora lane",
                 "ana rivers"):
        assert gone not in names, gone                    # said no, a guest, taken out, blocked, teens, no birthdate, me
    assert "Everyone at Grace Fellowship" in h
    assert "People outside your groups get a request first." in h
    assert 'href="/my/messages/to/' in h
    assert re.search(r"From your groups</h2><div class=\"mx-rail\">.*Ben</span>", h)
    assert "In Tuesday Night" in h


def test_new_message_search_works_without_the_script(env):  # noqa: F811
    h = _app(env).get("/my/messages/new?q=ma").text
    assert _people(h) == ["maria santos"]
    assert '<mark class="mx-hl">Ma</mark>ria Santos' in h
    h = _app(env).get("/my/messages/new?q=zzz").text
    assert _people(h) == [] and "No one by that name." in h


def test_a_teen_keeps_todays_messages_and_a_church_without_its_directory_shows_only_your_people(env):  # noqa: F811
    c = _app(env, TEEN)                                    # Youth keeps today's look (member_lumen.page)
    assert "mx-fab" not in c.get("/my/messages").text
    assert c.get("/my/messages/new", follow_redirects=False).headers["location"] == "/my/messages"
    assert mdir.findable(env.biz, TEEN)["state"] == "minor"
    env.biz["settings"]["member_portal"] = {"directory": {"on": False}}
    h = _app(env).get("/my/messages/new").text
    assert "Everyone at" not in h and _people(h) == ["ben cole", "keisha brown"]


def test_a_new_message_opens_a_chat_by_the_same_rules(env):  # noqa: F811
    r = _app(env).get(f"/my/messages/to/{MARIA}", follow_redirects=False)
    assert r.status_code == 303 and re.match(r"/my/messages/[0-9a-f-]{36}$", r.headers["location"])
    tid = r.headers["location"].rsplit("/", 1)[1]
    states = {p["contact_id"]: p["state"] for p in env.t["msg_participants"] if p["thread_id"] == tid}
    assert states[MARIA] == "requested"                   # outside her groups: a request first


def test_the_old_directory_page_opens_new_message(env):  # noqa: F811
    r = _app(env).get("/my/directory", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/my/messages/new"


# ─── the conversation ────────────────────────────────────────────────

def test_the_chat_has_its_menu_press_and_hold_and_no_report_under_every_message(env):  # noqa: F811
    tid = _direct(env, ANA, BEN)
    tmm._send(env, ANA, tid, "Are you going?")
    tmm._send(env, BEN, tid, "Can you grab cups?")
    mid = next(m["id"] for m in env.t["msg_messages"] if m["thread_id"] == tid and m["sender_contact_id"] == BEN)
    env.t["msg_reactions"].append({"message_id": mid, "contact_id": ANA, "business_id": tmm.BIZ, "kind": "pray"})
    h = _app(env).get(f"/my/messages/{tid}").text
    assert '<a class="mx-more" href="#mx-menu"' in h
    assert "Mute this chat" in h and "Block Ben C." in h and "They can’t message you, and aren’t told" in h
    assert "In Tuesday Night" in h                        # the group they share, in the bar
    assert h.count('class="mx-act warn"') == 1            # Report: only on Ben's message, inside its picker
    assert "mb-report" not in h
    assert '<details class="mx-d"><summary class="mx-b">Can you grab cups?</summary>' in h
    for label in ("Love", "Praying", "Amen"):
        assert f"<span>{label}</span>" in h
    assert 'class="mx-chipr on"' in h                     # Praying, 1, on Ben's message
    assert '<input type="hidden" name="look" value="mx">' in h


def test_reply_quotes_the_message_and_a_sent_one_comes_back_drawn_the_same(env):  # noqa: F811
    tid = _direct(env, ANA, BEN)
    tmm._send(env, BEN, tid, "Can you grab cups?")
    mid = env.t["msg_messages"][-1]["id"]
    c = _app(env)
    h = c.get(f"/my/messages/{tid}?reply={mid}").text
    assert "Replying to <b>Ben C.</b>: Can you grab cups?" in h
    assert f'<input type="hidden" name="reply_to" value="{mid}">' in h
    r = c.post(f"/my/messages/{tid}/send", data={"body": "On it", "reply_to": mid, "look": "mx",
                                                 "back": f"/my/messages/{tid}"}, headers=tmm.JSON)
    assert r.status_code == 200, r.text
    x = r.json()
    assert x["ok"] and x["html"].startswith('<li class="mx-m mine"')
    assert '<span class="mx-q"><b>Ben C.</b><span>Can you grab cups?</span></span>' in x["html"]
    r = c.post(f"/my/messages/{tid}/send", data={"body": "Plain"}, headers=tmm.JSON)
    assert 'class="mb-msg mb-mine"' in r.json()["html"]   # without look=mx, today's bubble


def test_mute_turns_a_chats_alerts_off_and_back_on(env):  # noqa: F811
    tid = _direct(env, ANA, BEN)
    tmm._send(env, BEN, tid, "hi")
    c = _app(env)
    r = c.post(f"/my/messages/{tid}/mute", data={"muted": "1"}, headers=tmm.ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and "done=muted" in r.headers["location"]
    me = next(p for p in env.t["msg_participants"] if p["thread_id"] == tid and p["contact_id"] == ANA)
    assert me["muted"] is True
    other = next(p for p in env.t["msg_participants"] if p["thread_id"] == tid and p["contact_id"] == BEN)
    assert not other.get("muted")
    assert "Turn alerts back on" in c.get(f"/my/messages/{tid}").text
    assert 'class="mx-mute"' in c.get("/my/messages").text
    r = c.post(f"/my/messages/{tid}/mute", data={"muted": "0"}, headers=tmm.ORIGIN, follow_redirects=False)
    assert "done=unmuted" in r.headers["location"] and me["muted"] is False


def test_mute_refuses_a_chat_they_arent_in(env):  # noqa: F811
    tid = _direct(env, BEN, KEISHA)
    r = _app(env).post(f"/my/messages/{tid}/mute", data={"muted": "1"}, headers=tmm.ORIGIN, follow_redirects=False)
    assert "err=gone_chat" in r.headers["location"]
    assert not any(p.get("muted") for p in env.t["msg_participants"] if p["thread_id"] == tid)


def test_the_owners_preview_never_mutes(env):  # noqa: F811
    tid = _direct(env, ANA, BEN)
    env.who["preview"] = True
    r = _app(env).post(f"/my/messages/{tid}/mute", data={"muted": "1"}, headers=tmm.ORIGIN, follow_redirects=False)
    assert "err=preview" in r.headers["location"]
    assert not any(p.get("muted") for p in env.t["msg_participants"])


# ─── listed by default: the note on Home, My details ─────────────────

def test_prefs_list_by_default_unless_they_said_no_or_were_taken_out():
    assert mdir.prefs({})["listed"] is False
    assert mdir.prefs({}, default=True)["listed"] is True
    assert mdir.prefs({"metadata": {"directory": {"listed": False}}}, default=True)["listed"] is False
    gone = {"metadata": {"directory": {"listed": True, "removed": {"reason": "x"}}}}
    assert mdir.prefs(gone, default=True)["listed"] is False
    assert mdir.prefs({"metadata": {"directory": {"noted": STAMP}}})["noted"] is True


def test_home_tells_a_member_once_and_my_details_offers_the_one_choice(env):  # noqa: F811
    c = _app(env)
    h = c.get("/my").text
    assert "You’re in the church directory" in h and 'action="/my/directory/noted"' in h
    d = c.get("/my/details").text
    assert "Show me in the church directory" in d and 'name="listed" value="yes" checked' in d
    assert "My phone" not in d and "My household" not in d   # those go with the old page
    r = c.post("/my/directory/noted", headers=tmm.ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].split("?")[0] == "/my"
    assert "You’re in the church directory" not in c.get("/my").text
    # Taking themselves out keeps the note answered, and takes them off New message.
    r = c.post("/my/directory/me", data={"back": "/my/details"}, headers=tmm.ORIGIN, follow_redirects=False)
    assert "done=" in r.headers["location"]
    ana = next(x for x in env.t["contacts"] if x["id"] == ANA)
    assert ana["metadata"]["directory"]["listed"] is False and ana["metadata"]["directory"]["noted"]
    assert "ana rivers" not in _people(_app(env, MARIA).get("/my/messages/new").text)
    assert "ana rivers" in _people(_app(env, BEN).get("/my/messages/new").text)   # her group still can


def test_someone_who_said_no_never_sees_the_note(env):  # noqa: F811
    for x in env.t["contacts"]:
        if x["id"] == ANA:
            x["metadata"] = {"directory": {"listed": False}}
    assert "You’re in the church directory" not in _app(env).get("/my").text


def test_switched_off_the_old_directory_rules_stand(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MSG_LOOK", "off")
    c = _app(env)
    assert "You’re in the church directory" not in c.get("/my").text
    d = c.get("/my/details").text
    assert "Show me in the directory" in d and "My phone" in d
    assert c.get("/my/directory", follow_redirects=False).status_code == 200


# ─── the sheet ───────────────────────────────────────────────────────

def test_the_sheet_is_tokens_only_and_joins_the_new_looks():
    import member_lumen_ui as lm
    css = mml.CSS.template
    assert css in lm.css()
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css), "a hex colour"
    assert "rgba(" not in css and "rgb(" not in css
    for line in css.splitlines():
        if "{" in line and not line.strip().startswith(("@", "/*", "from", "to")):
            assert ".lm " in line or line.startswith(("}", "  ", "body.lm.")), line
