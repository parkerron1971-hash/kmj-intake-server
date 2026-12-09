# __tests__/test_chief_text_me.py
#
# "Text me a reminder that the staff meeting is Tuesday at 10" (Kevin's seventh test call, 2026-11-30).
# Chief had no way to address the person speaking, so it asked for a number it should never need.
#
#   * "to":"me" goes to the signed-in person's own record at the church, and only inside that church.
#   * nobody signed in, not a church, a login the church can't place, a record with no mobile: each is
#     said in words the person can act on, and nothing is sent.
#   * a scheduled "text me" is settled into that record when it is scheduled.
#   * a name or a number beside "me" is not "me".

from __future__ import annotations

import asyncio

import pytest

import chief_of_staff as cos
import chief_strategy_actions as csa
import chief_text_me as me

CHURCH = {"id": "b1", "name": "Grace Hill Church", "type": "church", "owner_id": "u-owner"}
SHOP = {"id": "b2", "name": "Bloom Studio", "type": "salon", "owner_id": "u-owner"}
PASTOR = {"id": "c-pastor", "name": "Dana Whitfield", "phone": "5555550142", "business_id": "b1"}
NO_PHONE = {"id": "c-admin", "name": "Lee Park", "phone": "", "business_id": "b1"}


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def world(monkeypatch):
    state = {"contacts": [PASTOR, NO_PHONE], "sent": [], "paths": [], "scheduled": [],
             "login_person": {"u-owner": "c-pastor", "u-admin": "c-admin"}, "church_fails": False}

    async def _sb(client, method, path, body=None):
        state["paths"].append(path)
        if path.startswith("/contacts?id=eq."):
            cid = path.split("id=eq.")[1].split("&")[0]
            biz = path.split("business_id=eq.")[1].split("&")[0] if "business_id=eq." in path else None
            return [c for c in state["contacts"] if c["id"] == cid and (biz is None or c["business_id"] == biz)]
        return []

    async def send_sms_core(client, *, business_id, to, message, contact_id=None, sent_by=None):
        state["sent"].append({"to": to, "contact_id": contact_id, "message": message, "business_id": business_id})
        return {"id": "m1", "telnyx_id": "SM1"}

    class Church:
        def __init__(self, biz):
            if state["church_fails"]:
                raise RuntimeError("unread")
            self.login_person = dict(state["login_person"])

    import church_over
    import sb_clients
    import sms_service
    monkeypatch.setattr(cos, "_sb", _sb)
    monkeypatch.setattr(sms_service, "send_sms_core", send_sms_core)
    monkeypatch.setattr(church_over, "Church", Church)
    monkeypatch.setattr(sb_clients, "sb_post_as_service",
                        lambda path, body: state["scheduled"].append(body) or [dict(body, id="s1")])
    token = cos._TURN_USER_ID.set("u-owner")
    yield state
    cos._TURN_USER_ID.reset(token)


@pytest.mark.parametrize("action", [
    {"to": "me"}, {"to": "Me"}, {"contact_name": "me"}, {"name": "myself"}, {"to": "my phone"},
    {"to": "me", "contact_name": "me"},
])
def test_me_is_the_person_speaking(action):
    assert me.asked(dict(action, type="send_sms", message="hi"))


@pytest.mark.parametrize("action", [
    {"to": "+15555550100"}, {"contact_name": "Dana Whitfield"}, {"contact_id": "c-pastor", "to": "me"},
    {"to": "me", "contact_name": "Dana Whitfield"}, {}, {"contact_name": "Meg"},
])
def test_a_name_a_number_or_a_record_is_not_me(action):
    assert not me.asked(dict(action, type="send_sms", message="hi"))


def test_text_me_goes_to_the_speakers_own_record(world):
    res = _run(cos.handle_send_sms(None, CHURCH, {"to": "me", "message": "Staff meeting is Tuesday at 10."}))
    assert res["result"] == "sent", res
    assert world["sent"] == [{"to": "5555550142", "contact_id": "c-pastor", "business_id": "b1",
                              "message": "Staff meeting is Tuesday at 10."}]
    assert res["label"] == "💬 Text sent to Dana Whitfield", "the receipt names whose record it went to"
    # ... for the history; what is said to the person who asked is "you" (Kevin's tenth test call).
    assert res["to_me"] is True and res["say"] == "Text sent to you."
    read = [p for p in world["paths"] if p.startswith("/contacts?id=eq.")]
    assert read and all("business_id=eq.b1" in p for p in read), "the record is read inside this church only"


def test_another_logins_text_me_goes_to_their_own_record_not_the_owners(world):
    world["contacts"] = [PASTOR, dict(NO_PHONE, phone="5555550177")]
    token = cos._TURN_USER_ID.set("u-admin")
    try:
        res = _run(cos.handle_send_sms(None, CHURCH, {"to": "me", "message": "hi"}))
    finally:
        cos._TURN_USER_ID.reset(token)
    assert res["result"] == "sent" and world["sent"][0]["contact_id"] == "c-admin"
    assert world["sent"][0]["to"] == "5555550177"


def test_a_record_with_no_mobile_says_so_and_sends_nothing(world):
    token = cos._TURN_USER_ID.set("u-admin")
    try:
        res = _run(cos.handle_send_sms(None, CHURCH, {"to": "me", "message": "hi"}))
    finally:
        cos._TURN_USER_ID.reset(token)
    assert res.get("failed") is True and res["result"].endswith(me.NO_NUMBER), res
    assert world["sent"] == []


def test_a_record_in_another_church_is_never_texted(world):
    world["contacts"] = [dict(PASTOR, business_id="b-other")]
    res = _run(cos.handle_send_sms(None, CHURCH, {"to": "me", "message": "hi"}))
    assert res.get("failed") is True and world["sent"] == []


@pytest.mark.parametrize("uid,biz,fails,why", [
    ("", CHURCH, False, me.NOBODY),
    ("u-owner", SHOP, False, me.NOT_A_CHURCH),
    ("u-stranger", CHURCH, False, me.NOT_KNOWN),
    ("u-owner", CHURCH, True, me.UNREAD),
])
def test_each_reason_it_cannot_is_said_and_nothing_is_sent(world, uid, biz, fails, why):
    world["church_fails"] = fails
    token = cos._TURN_USER_ID.set(uid)
    try:
        res = _run(cos.handle_send_sms(None, biz, {"to": "me", "message": "hi"}))
    finally:
        cos._TURN_USER_ID.reset(token)
    assert res.get("failed") is True and res["result"].endswith(why), res
    assert world["sent"] == []


def test_a_scheduled_text_me_is_settled_into_the_askers_record_when_scheduled(world):
    res = _run(csa.handle_schedule_action(None, CHURCH, {
        "in_minutes": 60, "label": "Text me the staff meeting",
        "action": {"type": "send_sms", "to": "me", "message": "Staff meeting at 10."}}))
    assert not res.get("failed"), res
    stored = world["scheduled"][0]["action"]
    # The server keeps who asked (M-23); the scheduler takes it off before the verb runs.
    assert stored.get("_asked_by")
    inner = {k: v for k, v in stored.items() if k != "_asked_by"}
    assert inner == {"type": "send_sms", "message": "Staff meeting at 10.", "contact_id": "c-pastor", "_to_me": True}
    # ... and the later run, with nobody signed in, still reaches that record and no other.
    token = cos._TURN_USER_ID.set("")
    try:
        ran = _run(cos.handle_send_sms(None, CHURCH, inner))
    finally:
        cos._TURN_USER_ID.reset(token)
    assert ran["result"] == "sent" and world["sent"][0]["contact_id"] == "c-pastor"


def test_a_scheduled_text_me_with_nobody_to_text_schedules_nothing(world):
    token = cos._TURN_USER_ID.set("u-stranger")
    try:
        res = _run(csa.handle_schedule_action(None, CHURCH, {
            "in_minutes": 60, "action": {"type": "send_sms", "to": "me", "message": "hi"}}))
    finally:
        cos._TURN_USER_ID.reset(token)
    # Someone other than the owner doesn't set a text for later (M-23: it can't be undone), whoever "me" is.
    assert res.get("failed") is True and "nothing was scheduled" in res["result"].lower()
    assert world["scheduled"] == []


def test_a_text_to_a_named_person_is_untouched(world):
    world["contacts"] = [PASTOR]

    async def _sb(client, method, path, body=None):
        if "name=ilike" in path:
            return [PASTOR]
        return [PASTOR] if path.startswith("/contacts?id=eq.c-pastor") else []
    import pytest as _p
    mp = _p.MonkeyPatch()
    mp.setattr(cos, "_sb", _sb)
    try:
        res = _run(cos.handle_send_sms(None, CHURCH, {"contact_name": "Dana Whitfield", "message": "hi"}))
    finally:
        mp.undo()
    assert res["result"] == "sent" and world["sent"][0]["contact_id"] == "c-pastor"
    assert "say" not in res and not res["to_me"], "a text to a named person is said with their name"


def test_chief_is_told_text_me_needs_no_number():
    import chief_prompt
    import inspect
    src = inspect.getsource(chief_prompt)
    assert '"type":"send_sms","to":"me"' in src
    assert "You never need their number and never ask for it" in src


# ─── Kevin's tenth test call, 2026-12-03: "Text sent to Pastor KMJ.", said to Pastor KMJ ────────────────────
# He heard his own name in the third person, and the reply written after the text took "Pastor KMJ" for
# someone else: "the text was sent to Pastor KMJ, not to your own phone as my earlier draft said".

CALL_10_TEXT = {"type": "send_sms", "result": "sent", "label": "💬 Text sent to Pastor KMJ", "to_me": True,
                "say": "Text sent to you.", "contact_id": "c-pastor", "preview": "Reminder, staff meeting is Tuesday."}


def test_a_text_to_the_speaker_is_spoken_as_you():
    import chief_receipts
    import chief_truth
    assert chief_receipts.receipt_text(CALL_10_TEXT) == "Text sent to you."
    assert chief_truth._receipts_said(chief_receipts.receipt_lines([CALL_10_TEXT])).strip() == "Text sent to you."


def test_the_reply_written_after_the_text_is_told_the_person_is_you():
    block = cos._format_action_results_for_reply([CALL_10_TEXT])
    assert "send_sms: Text sent to you." in block and "Pastor KMJ" not in block
    assert 'that person is the one you are talking with: say "you", never their name' in block
    other = dict(CALL_10_TEXT, to_me=False, label="💬 Text sent to Dana Whitfield")
    assert "talking with" not in cos._format_action_results_for_reply([other])


def test_the_call_check_hears_the_receipt_as_you():
    import chief_call_check as check
    said, _ = check.finish("Done. Off it goes.", [CALL_10_TEXT], "Yes.", ["Done.", "Off it goes."])
    assert said.startswith("Text sent to you.")


# --- Kevin's twelfth test call, 2026-12-04: "...before it goes out to anyone else." --------------------------
# "Text me a reminder that the staff meeting is Tuesday at 10." went to him alone, and the reply written after it
# ended "Check that it reads the way you want before it goes out to anyone else." Nothing else was to go out.

def test_a_text_to_yourself_is_told_to_have_gone_to_you_alone():
    block = cos._format_action_results_for_reply([CALL_10_TEXT])
    assert "it went to them alone, as they asked, and nothing more goes out: it is not a draft or a test" in block
    assert "Don't bring up anyone else" in block
    other = dict(CALL_10_TEXT, to_me=False, label="Text sent to Dana Whitfield")
    assert "went to them alone" not in cos._format_action_results_for_reply([other])
    task = dict(CALL_10_TEXT, type="create_task", label="Task added for you")
    assert "went to them alone" not in cos._format_action_results_for_reply([task])


def test_the_rewrite_never_invents_another_recipient_or_a_next_send():
    rule = " ".join(cos._POST_ACTION_REPLY_SYSTEM.split())
    assert "8. WHO GOT IT: name only the people the results show it went to." in rule
    assert "that what ran was a draft, a test or a proof, or that another send is coming, unless a result" in rule
