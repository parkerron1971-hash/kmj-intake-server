"""Prayer shared with the prayer team (church_prayer.py; the member page,
website and private-care saves; the Lead tab's Prayer list; the sweep).
Kevin, 2026-10-17: prayer is always connected to the pastoral roles, and the
pastor can name a leader to oversee prayer requests ("create and
Intercessor leader now"). Canvas BKNqVVNiyxfAGAa7UAVWUC, boards 2, 5, 7, 8.

What these hold: a request reaches a member who leads only when the person
chose to share it; words about danger, abuse or a death never do; a leader
sees a first name, the words, and how to reach them only when the person
asked for a call; emails never carry the request's words."""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import timedelta

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import church_follow_up as cfu  # noqa: E402
import church_prayer as cp  # noqa: E402
import church_roles as cr  # noqa: E402
from test_church_roles import CHURCH, db  # noqa: E402,F401  (the fake database fixture)
from test_church_follow_up import BIZ, OTHER_BIZ, PASTOR, DANA, MARCUS, KEISHA, ANDRE, _role  # noqa: E402

WORDS = "Please pray for my mother’s surgery on Tuesday."


@pytest.fixture
def prayer(db):
    """Love City with its library filled, Dana as Intercessor leader and
    Marcus as an intercessor under her."""
    cr.ensure_library(CHURCH)
    db.t["church_leader_roles"] += [_role(DANA, "intercessor_leader"), _role(MARCUS, "intercessors")]
    return db


def _request(db, *, share=True, text=WORDS, call=False, email="ann@example.org", name="Ann Lee", phone="555-0199"):
    sub = {"name": name, "email": email, "phone": phone, "prayer_request": text, "source": "Member page"}
    row = {"business_id": BIZ, "form_id": None, "status": "new", "submission": sub,
           **cp.consent_columns(sub, share=share, wants_call=call)}
    made = db.post("/ministry_care_requests", row)[0]
    return made


@pytest.mark.parametrize("text", ["I want to end my life", "My husband hits me", "My dad passed away last night",
                                  "Please pray, I was abused as a child", "I keep thinking about suicide"])
def test_words_about_danger_abuse_or_a_death_are_always_the_pastors(text):
    assert cp.needs_pastor(text)
    cols = cp.consent_columns({"prayer_request": text}, share=True)
    assert cols == {"prayer_team": False, "wants_call": False, "needs_pastor": True}


def test_an_ordinary_request_is_shared_only_when_the_person_chose_it():
    assert not cp.needs_pastor(WORDS)
    assert cp.consent_columns({"prayer_request": WORDS}, share=True)["prayer_team"] is True
    assert cp.consent_columns({"prayer_request": WORDS}, share=False)["prayer_team"] is False
    assert cp.consent_columns({"prayer_request": WORDS})["prayer_team"] is False, "no answer is not a yes"


def test_a_shared_request_goes_to_the_intercessor_leader_due_in_a_day(prayer):
    row = _request(prayer)
    out = cp.on_new(BIZ, row)
    assert out["leader_contact_id"] == DANA and out["leader_role"] == "intercessor_leader"
    due = cfu._parse(out["leader_due_at"]) - cfu._parse(out["leader_assigned_at"])
    assert due == timedelta(days=1)


@pytest.mark.parametrize("kw", [{"share": False}, {"text": "My dad passed away"}])
def test_a_request_kept_for_the_pastors_or_needing_one_is_handed_to_no_one(prayer, kw):
    row = _request(prayer, **kw)
    assert cp.on_new(BIZ, row) is None
    assert prayer.t["ministry_care_requests"][-1].get("leader_contact_id") is None


def test_with_no_one_leading_prayer_it_waits_with_the_pastor(db):
    cr.ensure_library(CHURCH)
    row = _request(db)
    assert cp.on_new(BIZ, row) is None


def test_two_prayer_leaders_share_the_requests(prayer):
    prayer.t["church_leader_roles"].append(_role(KEISHA, "intercessor_leader"))
    got = [cp.on_new(BIZ, _request(prayer))["leader_contact_id"] for _ in range(4)]
    assert sorted(got) == sorted([DANA, DANA, KEISHA, KEISHA])


def test_a_leader_sees_a_first_name_and_reaches_them_only_when_they_asked_for_a_call(prayer):
    cp.on_new(BIZ, _request(prayer, call=False))
    cp.on_new(BIZ, _request(prayer, call=True, name="Marcus Hill", phone="555-0123"))
    view = cp.leader_prayers(BIZ, DANA)
    by = {p["first"]: p for p in view["requests"]}
    assert set(by) == {"Ann", "Marcus"}
    assert by["Ann"]["text"] == WORDS and by["Ann"]["phone"] == "" and by["Ann"]["email"] == ""
    assert by["Marcus"]["phone"] == "555-0123"
    assert "Lee" not in str(view) and "Hill" not in str(view), "never the last name"
    assert cp.leader_prayers(BIZ, MARCUS)["requests"] == [], "only what's handed to you"


def test_a_role_that_may_not_see_how_to_reach_them_never_does(prayer):
    d = cr.by_key(cr.defs(BIZ))
    cr.update_role(BIZ, d["intercessor_leader"]["id"], {"sees": []})
    cp.on_new(BIZ, _request(prayer, call=True))
    assert cp.leader_prayers(BIZ, DANA)["requests"][0]["phone"] == ""


def test_i_prayed_marks_it_for_the_office_too_and_only_for_their_own(prayer):
    row = cp.on_new(BIZ, _request(prayer))
    cp.prayed(BIZ, {"id": DANA, "name": "Dana Rivers"}, row["id"])
    saved = prayer.t["ministry_care_requests"][-1]
    assert saved["leader_prayed_at"] and saved["prayed_at"]
    with pytest.raises(Exception) as e:
        cp.prayed(BIZ, {"id": MARCUS, "name": "Marcus Taylor"}, row["id"])
    assert e.value.status_code == 404


def test_a_note_says_we_prayed_never_their_words_and_goes_once(prayer, monkeypatch):
    row = cp.on_new(BIZ, _request(prayer))
    sent = []

    async def email(biz, to, name, subject, body, key):
        sent.append((to, subject, body))
        return True
    monkeypatch.setattr(cfu, "_email", email)
    leader = {"id": DANA, "name": "Dana Rivers"}
    assert asyncio.run(cp.send_note(CHURCH, leader, row["id"]))
    assert asyncio.run(cp.send_note(CHURCH, leader, row["id"]))
    assert len(sent) == 1
    to, subject, body = sent[0]
    assert to == "ann@example.org" and subject == "We prayed for you today"
    assert "surgery" not in body and "Love City Church is with you" in body and "Dana" in body
    nomail = cp.on_new(BIZ, _request(prayer, email=""))
    with pytest.raises(Exception) as e:
        asyncio.run(cp.send_note(CHURCH, leader, nomail["id"]))
    assert e.value.status_code == 400


def test_a_request_is_passed_only_to_someone_who_prays_under_you(prayer):
    row = cp.on_new(BIZ, _request(prayer))
    leader = {"id": DANA, "name": "Dana Rivers"}
    assert [t["contact_id"] for t in cp.pass_targets(BIZ, leader)] == [MARCUS]
    with pytest.raises(Exception) as e:
        cp.pass_on(BIZ, leader, row["id"], KEISHA)
    assert e.value.status_code == 400
    out = cp.pass_on(BIZ, leader, row["id"], MARCUS)
    assert out["leader_contact_id"] == MARCUS and out["leader_role"] == "intercessors" and out["leader_told_at"] is None
    assert [p["first"] for p in cp.leader_prayers(BIZ, MARCUS)["requests"]] == ["Ann"]


def test_the_sweep_tells_them_once_then_climbs_their_chain_without_the_words(prayer, monkeypatch):
    sent, alerts = [], []

    async def email(biz, to, name, subject, body, key):
        sent.append((to, subject, body))
        return True

    async def alert(biz_id, title, body, key, person):
        alerts.append((title, body))
        return True
    monkeypatch.setattr(cfu, "_email", email)
    monkeypatch.setattr(cfu, "_office_alert", alert)
    monkeypatch.setattr(cfu, "site_origin", lambda b: "https://lovecityc.com")
    row = cp.on_new(BIZ, _request(prayer))
    asyncio.run(cp.sweep())
    asyncio.run(cp.sweep())
    due = cfu._parse(row["leader_due_at"])
    asyncio.run(cp.sweep(due + timedelta(hours=1)))
    asyncio.run(cp.sweep(due + timedelta(days=1, hours=1)))
    asyncio.run(cp.sweep(due + timedelta(days=3, hours=1)))
    assert [(to, s) for to, s, _ in sent] == [
        ("dana@example.com", "A prayer request is waiting for you"),
        ("dana@example.com", "Ann’s prayer request is due today"),
        ("kevin@example.com", "A prayer request has waited a day"),
        ("kevin@example.com", "A prayer request has waited three days"),
    ]
    assert all("surgery" not in body for _, _, body in sent), "emails never carry the request"
    assert "https://lovecityc.com/my/lead/prayer" in sent[0][2]
    assert [t for t, _ in alerts] == ["A prayer request is waiting", "Hand a prayer request to someone else?"]
    assert prayer.t["ministry_care_requests"][-1]["leader_late_level"] == 3


def test_removing_a_prayer_leaders_last_role_returns_their_requests(prayer):
    row = cp.on_new(BIZ, _request(prayer))
    held = next(r for r in prayer.t["church_leader_roles"] if r["contact_id"] == DANA)
    assert cfu.remove_role(BIZ, held["id"])["prayer_returned"] == 1
    assert prayer.t["ministry_care_requests"][-1]["leader_contact_id"] is None


def test_the_office_sees_who_has_it_and_that_they_prayed(prayer):
    row = cp.on_new(BIZ, _request(prayer))
    cp.prayed(BIZ, {"id": DANA, "name": "Dana Rivers"}, row["id"])
    out = cp.office_fields(prayer.t["ministry_care_requests"], BIZ)[-1]
    assert out["prayer_team"] is True and out["leader"] == {"name": "Dana Rivers", "role_title": "Intercessor leader"}
    assert out["leader_prayed_at"]


# ─── Where requests come from ─────────────────────────────────────────

def test_the_member_page_shares_only_when_they_chose_and_never_for_youth(prayer):
    import member_portal_church as mpc
    me = {"id": KEISHA, "name": "Keisha Morgan", "email": "keisha@example.com", "phone": ""}
    assert mpc.save_prayer(BIZ, me, WORDS, confidential=False, wants_call=True)
    shared = prayer.t["ministry_care_requests"][-1]
    assert shared["prayer_team"] and shared["wants_call"] and shared["leader_contact_id"] == DANA
    assert mpc.save_prayer(BIZ, me, WORDS, confidential=True)
    assert prayer.t["ministry_care_requests"][-1].get("leader_contact_id") is None
    assert mpc.save_prayer(BIZ, me, WORDS, confidential=False, youth=True)
    youth = prayer.t["ministry_care_requests"][-1]
    assert youth["prayer_team"] is False and youth["submission"]["confidential"] == "yes"


def test_the_website_shares_only_on_the_prayer_team_answer(prayer):
    import website_forms
    base = {"name": "Ann Lee", "email": "ann@example.org", "phone": "", "message": WORDS}
    row = website_forms.save_prayer(BIZ, dict(base, fields={"request": WORDS, "follow_up": True,
                                                         "share": "Our prayer team may pray over this with me"}), "r-1")
    assert row["prayer_team"] and row["wants_call"] and prayer.t["ministry_care_requests"][-1]["leader_contact_id"] == DANA
    row = website_forms.save_prayer(BIZ, dict(base, fields={"request": WORDS, "share": "Keep this with the pastors only"}), "r-2")
    assert row["prayer_team"] is False and row["submission"]["confidential"] == "yes"


def test_the_website_form_validator_keeps_the_answer():
    import website_forms
    data = website_forms.validate({"name": "Ann Lee", "email": "ann@example.org", "phone": "", "form": "prayer_request",
                                   "message": WORDS, "fields": {"request": WORDS, "share": "Keep this with the pastors only"}})
    assert data["fields"]["share"] == "Keep this with the pastors only"


# ─── The Lead tab's Prayer list (board 7) and the invitation (board 8) ─

BUSINESS = {"id": BIZ, "name": "Love City Church", "type": "ministry", "settings": {"timezone": "America/Detroit"}}


@pytest.fixture
def shell(monkeypatch):
    import member_portal
    seen = {}

    def fake_shell(biz, site, title, body, **kw):
        seen.update(kw, title=title)
        return body
    monkeypatch.setattr(member_portal, "_shell", fake_shell)
    return seen


def _page(path, me):
    import member_portal_lead as mpl
    from types import SimpleNamespace
    return asyncio.run(mpl.serve(SimpleNamespace(query_params={}), BUSINESS, {}, me, path))


def test_a_prayer_leader_sees_the_requests_handed_to_them_and_nothing_else(prayer, shell):
    cp.on_new(BIZ, _request(prayer, call=True))
    html, status = _page("/my/lead/prayer", {"id": DANA, "name": "Dana Rivers"})
    assert status == 200 and shell["title"] == "Prayer"
    assert "1 request is waiting for prayer." in html and WORDS.replace("’", "&#x27;") not in html
    assert "Please pray for my mother" in html and ">Ann<" in html and "Lee" not in html
    assert 'action="/my/lead/prayer/prayed"' in html and "Call Ann" in html
    assert '<option value="%s">Marcus Taylor</option>' % MARCUS in html, "pass it to an intercessor under you"
    assert "Never their words" in html
    html, _ = _page("/my/lead", {"id": DANA, "name": "Dana Rivers"})
    assert "1 request is waiting" in html, "someone who only leads prayer lands on Prayer"


def test_the_invitation_carries_the_roles_definition_and_who_they_answer_to(prayer, shell):
    cr_defs = cr.by_key(cr.defs(BIZ))
    row = cfu.add_role(BIZ, KEISHA, cr_defs["intercessor_leader"]["id"], by_user="u")
    html, _ = _page("/my/lead", {"id": KEISHA, "name": "Keisha Morgan"})
    assert "Will you be Love City Church’s <em>Intercessor leader</em>?" in html
    assert "Leads Love City Church in prayer" in html and "The Lead Pastor. If something waits a day" in html
    assert "You’ll never see" in html and row["id"] in html


@pytest.fixture
def lead(prayer, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import member_portal_church as mpc
    import member_portal_lead as mpl
    import rate_limit
    who = {"me": {"id": DANA, "name": "Dana Rivers"}}

    async def signed_in(request):
        return {"business": BUSINESS, "site": {}}, who["me"], False
    monkeypatch.setattr(mpc, "_signed_in", signed_in)
    monkeypatch.setattr(rate_limit, "allow_strict", lambda *a: True)
    app = FastAPI()
    app.include_router(mpl.router)
    c = TestClient(app)
    c.who = who
    return c


def test_i_prayed_and_pass_it_on_from_the_lead_tab(lead, prayer):
    one = cp.on_new(BIZ, _request(prayer))
    two = cp.on_new(BIZ, _request(prayer, name="Bea Ray"))
    r = lead.post("/my/lead/prayer/prayed", data={"rid": one["id"]}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/my/lead/prayer?done=prayed"
    assert next(x for x in prayer.t["ministry_care_requests"] if x["id"] == one["id"])["leader_prayed_at"]
    r = lead.post("/my/lead/prayer/pass", data={"rid": two["id"], "to": MARCUS}, follow_redirects=False)
    assert r.headers["location"] == "/my/lead/prayer?done=passed"
    lead.who["me"] = {"id": KEISHA, "name": "Keisha Morgan"}
    r = lead.post("/my/lead/prayer/prayed", data={"rid": two["id"]}, follow_redirects=False)
    assert r.headers["location"] == "/my/lead", "someone who leads nothing can't act at all"



def test_a_prayer_rung_climbs_only_when_the_pastor_was_emailed(prayer, monkeypatch):
    """Review of #1477, item 2."""
    down = {"on": True}

    async def email(biz, to, name, subject, body, key):
        return not (down["on"] and to.startswith("kevin"))

    async def alert(biz_id, title, body, key, person):
        return True
    monkeypatch.setattr(cfu, "_email", email)
    monkeypatch.setattr(cfu, "_office_alert", alert)
    row = cp.on_new(BIZ, _request(prayer))
    due = cfu._parse(row["leader_due_at"])
    asyncio.run(cp.sweep())
    asyncio.run(cp.sweep(due + timedelta(hours=1)))
    asyncio.run(cp.sweep(due + timedelta(days=1, hours=1)))
    saved = prayer.t["ministry_care_requests"][-1]
    assert saved["leader_late_level"] == 1
    down["on"] = False
    asyncio.run(cp.sweep(due + timedelta(days=1, hours=2)))
    assert saved["leader_late_level"] == 2


def test_prayer_hand_offs_go_on_history_without_the_words_or_who_asked(prayer, monkeypatch):
    """History is the audit log, which any seat reads: it says a shared
    request went to a prayer leader and who was told, never the request or
    the person. A request kept for the pastors is handed to no one, so it
    writes nothing."""
    import audit_log
    lines = []
    monkeypatch.setattr(audit_log, "record", lambda biz, **kw: lines.append(kw) or True)

    async def ok(*a, **k):
        return True
    monkeypatch.setattr(cfu, "_email", ok)
    monkeypatch.setattr(cfu, "_office_alert", ok)
    monkeypatch.setattr(cfu, "site_origin", lambda b: "")
    assert cp.on_new(BIZ, _request(prayer, share=False)) is None and lines == []
    row = cp.on_new(BIZ, _request(prayer))
    asyncio.run(cp.sweep())
    due = cfu._parse(row["leader_due_at"])
    for days in (0, 1, 3):
        asyncio.run(cp.sweep(due + timedelta(days=days, hours=1)))
    assert [(x["verb"], x["summary"]) for x in lines] == [
        ("church:prayer_handed", "Handed a shared prayer request to Dana Rivers"),
        ("church:leader_told", "Told Dana Rivers by email: a shared prayer request is theirs to pray over"),
        ("church:prayer_late", "Nudged Dana Rivers by email: a shared prayer request is due today"),
        ("church:prayer_late", "A shared prayer request has waited a day with Dana Rivers. Told Kevin McCloud"),
        ("church:prayer_late", "A shared prayer request has waited three days with Dana Rivers. "
                               "Told Kevin McCloud, and asked the office to hand it on"),
    ]
    assert all(x["actor_type"] == "chief" and x["target_id"] == row["id"] for x in lines)
    assert "Ann" not in repr(lines) and "surgery" not in repr(lines)


# ─── Telling them at once, every way (Kevin, 2026-12-04) ────────────────
# Jenessa's test reached its intercessor by email alone, ten minutes later,
# at midnight. "Make sure NOTIFICATIONS go out when a request is handed to
# someone": an app notice, an email, a text where the church texts; never
# the words; quiet hours respected; the pastor hears when they answer.


@pytest.fixture
def heard(prayer, monkeypatch):
    """Everything that goes out, caught: app notices (member_push.send, once
    a ref, as the real one claims), emails, texts, office alerts, the
    pastor's lines (member_asks.notify) and "Someone prayed for you"."""
    import member_asks
    import member_push
    import sms_routing
    got = {"push": [], "email": [], "text": [], "alert": [], "pastor": [], "asker": [], "claimed": set()}

    def push(biz, kind, *, title, body="", url="/my", contact_ids=None, ref_id=None, tag=None, wait=False, **_):
        if ref_id in got["claimed"]:
            return 0
        got["claimed"].add(ref_id)
        got["push"].append({"kind": kind, "title": title, "body": body, "url": url, "to": list(contact_ids or []),
                            "ref": ref_id, "wait": wait})
        return 1

    async def email(biz, to, name, subject, body, key):
        got["email"].append((to, subject, body))
        return True

    async def text(biz_id, contacts, message, *, event):
        got["text"].append((contacts, message, event))
        return {"ok": True, "sent": len(contacts)}

    async def alert(biz_id, title, body, key, person):
        got["alert"].append((title, body))
        return True
    monkeypatch.setattr(member_push, "send", push)
    monkeypatch.setattr(member_push, "quiet_hour", lambda biz, now=None: got.get("quiet", False))
    monkeypatch.setattr(member_push, "tell_prayed", lambda biz, cid, rid: got["asker"].append((cid, rid)))
    monkeypatch.setattr(member_asks, "notify", lambda *a, **k: got["pastor"].append(a))
    monkeypatch.setattr(sms_routing, "text_people", text)
    monkeypatch.setattr(cfu, "_email", email)
    monkeypatch.setattr(cfu, "_office_alert", alert)
    monkeypatch.setattr(cfu, "site_origin", lambda b: "https://lovecityc.com")
    monkeypatch.setenv("PRAYER_NOTICES", "on")
    monkeypatch.setattr(cp, "tell_soon", lambda biz, rid: got.setdefault("soon", []).append(str(rid)))
    prayer.t["sms_numbers"] = [{"id": "n1", "business_id": BIZ, "status": "active", "phone_number": "+15550001111"}]
    return got


def _saved(db, rid):
    return next(r for r in db.t["ministry_care_requests"] if r["id"] == rid)


def test_handed_out_they_hear_at_once_by_app_email_and_text_without_the_words(prayer, heard):
    import audit_log
    row = cp.on_new(BIZ, _request(prayer))
    assert heard["soon"] == [row["id"]], "a hand-off tells them at once, not at the next sweep"
    stats = asyncio.run(cp.tell_now(BIZ, row["id"]))
    assert stats["told"] == 1
    [push] = heard["push"]
    assert push["to"] == [DANA] and push["url"] == "/my/lead/prayer" and push["kind"] == "prayer"
    assert push["title"] == "A prayer request is waiting for you" and push["wait"] is True
    [(to, subject, body)] = heard["email"]
    assert to == "dana@example.com" and "https://lovecityc.com/my/lead/prayer" in body
    [(people, words, event)] = heard["text"]
    assert people[0]["id"] == DANA and event == "prayer_handed" and "/my/lead/prayer" in words
    for said in (push["title"] + push["body"], body, words):
        assert "surgery" not in said, "never the request's words"
    assert "Ann" not in push["body"] + words, "never who asked on a lock screen or in a text"
    assert _saved(prayer, row["id"])["leader_told_at"]
    # Told once: the sweep and a second try send nothing more.
    asyncio.run(cp.tell_now(BIZ, row["id"]))
    asyncio.run(cp.sweep())
    assert len(heard["email"]) == 1 and len(heard["text"]) == 1 and len(heard["push"]) == 1
    assert audit_log is not None


def test_history_names_every_way_they_were_told(prayer, heard, monkeypatch):
    import audit_log
    lines = []
    monkeypatch.setattr(audit_log, "record", lambda biz, **kw: lines.append(kw) or True)
    row = cp.on_new(BIZ, _request(prayer))
    asyncio.run(cp.tell_now(BIZ, row["id"]))
    assert ("church:leader_told", "Told Dana Rivers by app notice, email and text: a shared prayer request is "
            "theirs to pray over") in [(x["verb"], x["summary"]) for x in lines]


def test_no_text_where_the_church_has_no_number_of_its_own(prayer, heard):
    prayer.t["sms_numbers"] = []
    row = cp.on_new(BIZ, _request(prayer))
    asyncio.run(cp.tell_now(BIZ, row["id"]))
    assert heard["text"] == [] and len(heard["email"]) == 1 and len(heard["push"]) == 1


def test_in_quiet_hours_only_the_app_notice_waits_for_morning_and_the_rest_follows(prayer, heard):
    row = cp.on_new(BIZ, _request(prayer))
    heard["quiet"] = True
    stats = asyncio.run(cp.tell_now(BIZ, row["id"]))
    assert stats["held"] == 1 and stats["told"] == 0
    assert [p["wait"] for p in heard["push"]] == [True], "member_push keeps it for the morning"
    assert heard["email"] == [] and heard["text"] == [] and _saved(prayer, row["id"]).get("leader_told_at") is None
    heard["quiet"] = False
    asyncio.run(cp.sweep())
    assert len(heard["push"]) == 1, "the morning's tell never rings twice"
    assert len(heard["email"]) == 1 and len(heard["text"]) == 1 and _saved(prayer, row["id"])["leader_told_at"]


def test_late_steps_wait_out_quiet_hours(prayer, heard):
    row = cp.on_new(BIZ, _request(prayer))
    asyncio.run(cp.tell_now(BIZ, row["id"]))
    due = cfu._parse(row["leader_due_at"])
    heard["quiet"] = True
    asyncio.run(cp.sweep(due + timedelta(days=1, hours=1)))
    assert _saved(prayer, row["id"])["leader_late_level"] == 0 and len(heard["email"]) == 1
    heard["quiet"] = False
    asyncio.run(cp.sweep(due + timedelta(days=1, hours=1)))
    assert _saved(prayer, row["id"])["leader_late_level"] == 2


def test_the_reminder_rings_the_app_too_once(prayer, heard):
    row = cp.on_new(BIZ, _request(prayer))
    asyncio.run(cp.tell_now(BIZ, row["id"]))
    due = cfu._parse(row["leader_due_at"])
    asyncio.run(cp.sweep(due + timedelta(hours=1)))
    asyncio.run(cp.sweep(due + timedelta(hours=2)))
    nudges = [p for p in heard["push"] if p["title"] == "A prayer request is due today"]
    assert len(nudges) == 1 and nudges[0]["to"] == [DANA] and "Ann" not in nudges[0]["body"]
    assert [s for _, s, _ in heard["email"]] == ["A prayer request is waiting for you", "Ann’s prayer request is due today"]
    assert _saved(prayer, row["id"])["leader_late_level"] == 1


def test_someone_no_way_can_reach_is_the_offices_to_tell(prayer, heard, monkeypatch):
    import member_push
    monkeypatch.setattr(member_push, "send", lambda *a, **k: 0)
    next(c for c in prayer.t["contacts"] if c["id"] == DANA).update(email="", phone="")
    row = cp.on_new(BIZ, _request(prayer))
    asyncio.run(cp.tell_now(BIZ, row["id"]))
    assert [t for t, _ in heard["alert"]] == ["A prayer leader couldn’t be told"]
    assert "surgery" not in heard["alert"][0][1] and _saved(prayer, row["id"])["leader_told_at"]


def test_handed_on_by_the_office_or_passed_on_they_hear_at_once(prayer, heard):
    import private_care
    row = cp.on_new(BIZ, _request(prayer))
    heard["soon"].clear()
    private_care.update_request(BIZ, row["id"], leader_contact_id=MARCUS)
    assert heard["soon"] == [row["id"]] and _saved(prayer, row["id"]).get("leader_told_at") is None
    asyncio.run(cp.tell_now(BIZ, row["id"]))
    assert heard["push"][-1]["to"] == [MARCUS] and heard["email"][-1][0] == "marcus@example.com"
    two = cp.on_new(BIZ, _request(prayer))
    heard["soon"].clear()
    cp.pass_on(BIZ, {"id": DANA, "name": "Dana Rivers"}, two["id"], MARCUS)
    assert heard["soon"] == [two["id"]]


def test_when_they_pray_the_pastor_hears_and_so_does_the_person_who_asked(prayer, heard, monkeypatch):
    import audit_log
    lines = []
    monkeypatch.setattr(audit_log, "record", lambda biz, **kw: lines.append(kw) or True)
    req = _request(prayer)
    req_row = _saved(prayer, req["id"])
    req_row["contact_id"] = KEISHA
    row = cp.on_new(BIZ, req_row)
    cp.prayed(BIZ, {"id": DANA, "name": "Dana Rivers"}, row["id"])
    [(biz, area, title, body, nav, key)] = heard["pastor"]
    assert area == "people_care" and nav == "operate:care" and title == "Dana prayed"
    assert "surgery" not in body and "Ann" not in body
    assert heard["asker"] == [(KEISHA, row["id"])]
    assert ("church:prayer_prayed", "Dana Rivers prayed over a shared prayer request") in \
        [(x["verb"], x["summary"]) for x in lines]
    cp.prayed(BIZ, {"id": DANA, "name": "Dana Rivers"}, row["id"])
    assert len(heard["pastor"]) == 1, "praying twice tells no one twice"
    asyncio.run(cp.send_note({"id": BIZ, "name": "Love City Church"}, {"id": DANA, "name": "Dana Rivers"}, row["id"]))
    assert heard["pastor"][-1][2] == "Dana sent a note" and "surgery" not in heard["pastor"][-1][3]


def test_with_the_notices_off_nothing_new_goes_out(prayer, heard, monkeypatch):
    monkeypatch.setenv("PRAYER_NOTICES", "off")
    row = cp.on_new(BIZ, _request(prayer))
    cp.prayed(BIZ, {"id": DANA, "name": "Dana Rivers"}, row["id"])
    assert heard["pastor"] == [] and heard["asker"] == []


def test_a_member_app_prayer_rings_the_office_without_the_words(prayer, heard):
    import member_portal_church as mpc
    me = {"id": KEISHA, "name": "Keisha Morgan", "email": "keisha@example.com", "phone": ""}
    assert mpc.save_prayer(BIZ, me, WORDS, confidential=False)
    [(biz, area, title, body, nav, key)] = heard["pastor"]
    assert area == "people_care" and title == "A new prayer request" and nav == "operate:care"
    assert "surgery" not in body and "Keisha" not in body and "shared it with the prayer team" in body


def test_the_sweep_reads_when_they_were_told():
    """PostgREST returns only what's selected: without leader_told_at the
    sweep took every late request for an untold one and told it again."""
    assert "leader_told_at" in cp._SEL.split(",")


# ─── Where it went (Kevin, 2026-12-04) ─────────────────────────────────
# "Jenessa tested it. One of the intercessors received the prayer request,
# but we couldn't see WHERE it went (who it was given to)."

CARE_LOGIN = "c0000000-0000-0000-0000-0000000000ca"


@pytest.fixture
def told(prayer, monkeypatch):
    async def ok(*a, **k):
        return True
    monkeypatch.setattr(cfu, "_email", ok)
    monkeypatch.setattr(cfu, "_office_alert", ok)
    monkeypatch.setattr(cfu, "site_origin", lambda b: "")
    prayer.t.setdefault("audit_log", [])
    return prayer


def _listed(rid, caller=None):
    import private_care
    out = private_care.list_requests(BIZ, caller or private_care.CareCaller(OWNER_ID(), True))
    return out, next(r for r in out["requests"] if r["id"] == rid)


def _stored(db, rid):
    return next(r for r in db.t["ministry_care_requests"] if r["id"] == rid)


def OWNER_ID():
    from test_church_follow_up import OWNER
    return OWNER


def test_the_office_sees_who_has_it_since_when_and_how_they_were_told(told):
    row = cp.on_new(BIZ, _request(told))
    asyncio.run(cp.sweep())
    _, r = _listed(row["id"])
    assert r["leader"]["name"] == "Dana Rivers" and r["leader"]["role_title"] == "Intercessor leader"
    assert r["leader_assigned_at"] == row["leader_assigned_at"] and r["leader_told_at"]
    assert [s["step"] for s in r["leader_history"]] == ["handed", "told"]
    assert r["leader_history"][0]["line"] == "Handed a shared prayer request to Dana Rivers"
    assert r["prayer_status"] == "waiting"
    cp.prayed(BIZ, {"id": DANA, "name": "Dana Rivers"}, row["id"])
    _, r = _listed(row["id"])
    assert r["prayer_status"] == "prayed"
    assert "surgery" not in repr(r["leader_history"]) and "Ann" not in repr(r["leader_history"]),         "the history names who had it, never the request or who asked"


def test_the_late_steps_read_as_reminded_then_escalated(told):
    row = cp.on_new(BIZ, _request(told))
    due = cfu._parse(row["leader_due_at"])
    for days in (0, 1):
        asyncio.run(cp.sweep(due + timedelta(days=days, hours=1)))
    _, r = _listed(row["id"])
    assert [s["step"] for s in r["leader_history"]] == ["handed", "told", "reminded", "escalated"]


def test_passed_on_reads_as_passed_on_with_who_passed_it(told):
    row = cp.on_new(BIZ, _request(told))
    cp.pass_on(BIZ, {"id": DANA, "name": "Dana Rivers"}, row["id"], MARCUS)
    _, r = _listed(row["id"])
    assert r["leader"]["name"] == "Marcus Taylor" and r["prayer_status"] == "passed"
    assert r["leader_history"][-1] == {"at": r["leader_history"][-1]["at"], "step": "passed",
                                       "line": "Dana Rivers passed a shared prayer request to Marcus Taylor"}


def test_the_pastor_hands_it_to_another_intercessor_and_history_says_so(told):
    import private_care
    row = cp.on_new(BIZ, _request(told))
    private_care.update_request(BIZ, row["id"], leader_contact_id=MARCUS,
                                caller=private_care.CareCaller(OWNER_ID(), True))
    _, r = _listed(row["id"])
    assert r["leader"]["name"] == "Marcus Taylor" and r["prayer_status"] == "waiting"
    assert r["leader_history"][-1]["step"] == "handed"
    assert r["leader_history"][-1]["line"].endswith("handed a shared prayer request to Marcus Taylor")


def test_a_people_and_care_login_may_hand_a_shared_prayer_on_and_sees_who_prays(told, monkeypatch):
    import private_care
    # This fake reads no nested and(...) inside or=(...): the same rows,
    # in words it can read (the real filter is held in test_care_desk).
    monkeypatch.setattr(private_care, "SHARED", "prayer_team.is.true")
    row = cp.on_new(BIZ, _request(told))
    care = private_care.CareCaller(CARE_LOGIN, False, shared=True)
    out, r = _listed(row["id"], care)
    assert {p["contact_id"] for p in out["prayer_team"]} >= {DANA, MARCUS}, "they can pick who prays next"
    assert r["leader"]["name"] == "Dana Rivers"
    private_care.update_request(BIZ, row["id"], leader_contact_id=MARCUS, caller=care)
    assert _stored(told, row["id"])["leader_contact_id"] == MARCUS
    _, r = _listed(row["id"], care)
    assert r["leader_history"][-1]["line"] == "The office handed a shared prayer request to Marcus Taylor"


def test_a_login_with_only_its_own_requests_hands_nothing_on(told):
    import private_care
    from fastapi import HTTPException
    row = cp.on_new(BIZ, _request(told))
    _stored(told, row["id"])["assigned_to"] = CARE_LOGIN
    with pytest.raises(HTTPException) as e:
        private_care.update_request(BIZ, row["id"], leader_contact_id=MARCUS,
                                    caller=private_care.CareCaller(CARE_LOGIN, False))
    assert e.value.status_code == 403


def test_a_request_kept_with_the_pastors_has_no_prayer_team_story(told):
    import private_care
    from fastapi import HTTPException
    kept = _request(told, share=False)
    cp.on_new(BIZ, kept)
    _, r = _listed(kept["id"])
    assert r["leader_history"] == [] and r["prayer_status"] == ""
    with pytest.raises(HTTPException) as e:
        private_care.update_request(BIZ, kept["id"], leader_contact_id=MARCUS,
                                    caller=private_care.CareCaller(OWNER_ID(), True))
    assert e.value.status_code == 400, "pastor-only stays pastor-only"


def test_the_list_loads_without_history_when_it_cant_be_read(told, monkeypatch):
    row = cp.on_new(BIZ, _request(told))
    monkeypatch.setattr(cp, "history", lambda biz, ids: None)
    _, r = _listed(row["id"])
    assert r["leader"]["name"] == "Dana Rivers" and "leader_history" not in r
