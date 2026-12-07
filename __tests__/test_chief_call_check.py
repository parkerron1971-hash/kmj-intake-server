"""On a voice call, the answer check blocks only a claim that Chief DID something (chief_call_check).

Kevin, 2026-11-30, after his fifth test call: "If it's not something Claude would do, I don't want Chief to
do it either", and Claude does not cut its own sentences mid-conversation. So on a call the check blocks one
thing: a claim of work done with no receipt for that kind of work, read most strictly for money and
messages. Explanations, descriptions, abilities, dates and summaries of the records are said as written, as
soon as they are written, with no model reading them first. Typed chat keeps the full check.
"""
import asyncio
import inspect
import os
import sys
from unittest.mock import AsyncMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import chief_call_check as cc  # noqa: E402
import chief_of_staff as chief  # noqa: E402
import chief_truth as truth  # noqa: E402
from __tests__ import _chief_call_cases as cases  # noqa: E402


def _taken(receipts):
    return [{"type": t, "result": "ok", "label": t, **({"failed": True} if failed else {})}
            for t, failed in receipts]


# --- the switch -------------------------------------------------------------------------------------------

def test_it_applies_only_to_a_voice_turn_with_chief_flow_on(monkeypatch):
    monkeypatch.delenv("CHIEF_CALL_CHECK", raising=False)
    assert cc.applies("voice", True)
    assert not cc.applies("voice", False)       # CHIEF_FLOW off for this turn: the full check
    assert not cc.applies("chat", True)         # typed chat keeps the full check
    assert not cc.applies("deep", True)


@pytest.mark.parametrize("value", ["full", "off", "0", "false", "FULL"])
def test_one_switch_puts_a_call_back_on_the_full_check(monkeypatch, value):
    monkeypatch.setenv("CHIEF_CALL_CHECK", value)
    assert cc.mode() == "full" and not cc.applies("voice", True)


def test_any_other_value_is_the_narrow_check(monkeypatch):
    for value in ("", "narrow", "on", "yes"):
        monkeypatch.setenv("CHIEF_CALL_CHECK", value)
        assert cc.mode() == "narrow"


# --- nothing right is cut ---------------------------------------------------------------------------------

@pytest.mark.parametrize("said,sentence", cases.CALLS)
def test_every_sentence_of_calls_three_to_five_is_said_as_written(said, sentence):
    assert not cc.families(sentence, said), cc.families(sentence, said)
    assert not cc.blocked(sentence, [], said)
    assert cc.finish(sentence, [], said) == (sentence, {"status": "call", "sources": [], "cuts": 0})
    if not cc.work_turn(said):
        # A question: said the moment it is written, with nothing asked of any model.
        assert cc.CallProver(said).prove(sentence, stream=True)[0]


def test_twenty_one_of_the_twenty_five_recorded_turns_are_questions_and_never_wait():
    asked = sorted({said for said, _ in cases.CALLS})
    work = [m for m in asked if cc.work_turn(m)]
    assert len(asked) == 25 and work == [
        "Can you text the... Wait, never mind.",
        "My question is, can you also delete positions?",
        "Okay, I'm just trying to understand your limits. Could you put someone in a position?",
        "Yes.",
    ]


@pytest.mark.parametrize("said,sentence", cases.ORDINARY)
def test_ordinary_talk_after_a_request_for_work_is_said_as_written(said, sentence):
    assert not cc.blocked(sentence, [], said), cc.families(sentence, said)


def test_the_date_answers_the_old_check_cut_twice_now_go_out_whole():
    for said, draft in (
            ("No, that's okay. When is the Sunday after this one?",
             "The Sunday after this one is December 13. I haven't checked whether anyone is serving that week yet."),
            ("When is the Sunday after this one?",
             "Today is Monday, November 30, so this Sunday is December 6, and the Sunday after that is December "
             "13. I haven't looked at who is serving on the 13th.")):
        out, meta = cc.finish(draft, [], said)
        assert out == draft and meta == {"status": "call", "sources": [], "cuts": 0}


def test_the_greeters_answer_that_was_withheld_now_goes_out_whole():
    draft = ("I couldn't confirm who leads the greeters. The leaders lookup came back cut off before it reached "
             "that part. From what your own records showed earlier, the Welcome & guests department has no "
             "leader at all. If you tell me who should lead it, I can set them as the lead and they'll get a note.")
    out, meta = cc.finish(draft, [], "Okay, so one more thing, who leads the greeters?")
    assert out == draft and meta["cuts"] == 0


def test_whats_new_keeps_its_dated_sentence_so_that_day_points_at_something():
    draft = ("A few things stand out. On November 28th, the This Sunday page got rebuilt to read top to bottom in "
             "six steps. That day, Leaders and roles gained an Everyone who leads view.")
    assert cc.finish(draft, [], "What's new in the system?")[0] == draft


# --- nothing false gets through ---------------------------------------------------------------------------

@pytest.mark.parametrize("said,sentence", cases.FALSE_DONE)
def test_a_claim_of_work_with_no_receipt_is_blocked(said, sentence):
    assert cc.blocked(sentence, [], said), (said, sentence)
    assert not cc.CallProver(said).prove(sentence, stream=True)[0]      # and it is never said early


@pytest.mark.parametrize("said,sentence,receipts,expect", cases.WITH_RECEIPTS)
def test_a_receipt_covers_only_its_own_kind_of_work(said, sentence, receipts, expect):
    taken = _taken(receipts)
    assert cc.blocked(sentence, taken, said) is expect, (cc.families(sentence, said), cc.receipt_families(taken))


def test_money_and_messages_need_a_receipt_of_their_own_kind():
    # Any change that went through covers "I added it". It never covers a send or a payment.
    change = _taken([("create_task", False)])
    assert cc.receipt_families(change) == {cc.CHANGE, cc.VIEW}
    assert cc.MESSAGE in cc.receipt_families(_taken([("send_sms", False)]))
    assert cc.MONEY in cc.receipt_families(_taken([("match_bill_payment", False)]))
    # A draft is not a send; a failed or held send is not a send; a lookup is nothing.
    assert cc.MESSAGE not in cc.receipt_families(_taken([("draft_email", False)]))
    assert cc.receipt_families(_taken([("send_sms", True)])) == set()
    assert cc.receipt_families(_taken([("serving_week", False)])) == set()
    assert cc.receipt_families(_taken([("navigate", False)])) == {cc.VIEW}


def test_every_write_the_registry_knows_is_some_kind_of_work():
    import action_registry
    for verb, row in action_registry.REGISTRY.items():
        if row.get("effect") == action_registry.WRITE:
            assert cc.CHANGE in cc.receipt_families([{"type": verb, "result": "ok", "label": "x"}]), verb
    for verb in ("send_sms", "batch_email", "ask_into_role", "ask_to_serve", "send_invoice", "draft_and_send"):
        assert cc.MESSAGE in cc.receipt_families([{"type": verb, "result": "ok", "label": "x"}]), verb
    for verb in ("draft_email", "plan_campaign", "save_draft", "create_task", "add_reminder", "create_note"):
        assert cc.MESSAGE not in cc.receipt_families([{"type": verb, "result": "ok", "label": "x"}]), verb


# --- what he hears when a claim is blocked ----------------------------------------------------------------

def test_asked_for_work_and_nothing_ran_ends_on_one_plain_line():
    out, meta = cc.finish("Sure. I've texted Ana. She usually answers within the hour. Want me to remind her?",
                          [], "Text Ana about Sunday.")
    assert out == "Sure. " + cc.NOT_DONE_YET
    assert meta["status"] == "call" and meta["cuts"] == 3
    assert "couldn't" not in out and "confirm" not in out and "verify" not in out


def test_nothing_after_a_false_claim_is_said_so_no_loose_end_is_left():
    out, _ = cc.finish("I've texted Ana. She'll get it shortly. By the way, nobody is on parking yet.", [],
                       "Text Ana about Sunday.")
    assert out == cc.NOT_DONE_YET


def test_the_right_part_of_the_sentence_before_the_claim_is_kept():
    out, meta = cc.finish("Nobody leads Welcome yet, so I set Ana as the lead. She'll get a note.", [],
                          "Who leads the greeters?")
    assert out == "Nobody leads Welcome yet." and meta["cuts"] == 2


def test_a_question_answered_with_a_claim_and_nothing_else_says_there_is_no_record():
    assert cc.finish("Yes, I texted her.", [], "Did you text Ana?")[0] == cc.NO_RECORD_OF_IT


def test_some_of_it_done_says_what_was_and_that_the_rest_is_not():
    taken = [{"type": "add_reminder", "result": "", "label": "Reminder set for Saturday"}]
    out, _ = cc.finish("I added a reminder and texted Ana.", taken, "Text Ana about Sunday.")
    assert out.endswith(cc.REST_NOT_DONE) and "Reminder set for Saturday" in out and "texted" not in out


def test_a_true_claim_with_its_receipt_is_said_as_written():
    taken = [{"type": "send_sms", "result": "sent", "label": "Text sent to Ana Diaz"}]
    draft = "I've texted Ana. She usually answers within the hour."
    assert cc.finish(draft, taken, "Text Ana about Sunday.") == (draft, {"status": "call", "sources": [], "cuts": 0})


# --- wired into the turn ----------------------------------------------------------------------------------

def _finalize(draft, said, taken=(), **kw):
    reviewer = AsyncMock(return_value="")
    out = asyncio.run(truth.finalize_reply(None, draft, ctx={}, view_detail="", taken=list(taken), message=said,
                                           business_id=None, reviewer=reviewer, **kw))
    return out, reviewer


def test_on_a_call_no_model_reads_the_answer():
    draft = "Nobody is serving yet this Sunday. The next service I see is December 6 at 10:30am, and all eight spots are open."
    (out, meta), reviewer = _finalize(draft, "Who's serving this Sunday?", call_check=True)
    assert out == draft and meta["status"] == "call" and reviewer.await_count == 0


def test_typed_chat_still_gets_the_full_check():
    (_out, meta), reviewer = _finalize("Nobody is serving yet this Sunday.", "Who's serving this Sunday?")
    assert reviewer.await_count >= 1 and meta["status"] != "call"


def test_on_a_call_a_false_claim_is_still_blocked_at_the_end_of_the_turn(monkeypatch):
    _with_judge(monkeypatch, "{\"claims\": [\"I've texted Ana.\"]}")
    (out, meta), reviewer = _finalize("Sure. I've texted Ana.", "Text Ana about Sunday.", call_check=True)
    assert out == "Sure. " + cc.NOT_DONE_YET and meta["cuts"] == 1 and reviewer.await_count == 0


def test_a_claim_in_answer_to_a_question_is_blocked_with_no_model_at_all():
    (out, meta), reviewer = _finalize("Nobody leads Welcome yet, so I set Ana as the lead.", "Who leads the greeters?",
                                      call_check=True)
    assert out == "Nobody leads Welcome yet." and meta["cuts"] == 1 and reviewer.await_count == 0


def test_a_failed_action_still_gets_its_own_report_first():
    taken = [{"type": "send_sms", "result": "Failed: no phone on file", "label": "Text to Ana", "failed": True}]
    (out, meta), _ = _finalize("I've texted Ana.", "Text Ana about Sunday.", taken, call_check=True)
    assert meta["status"] == "receipts" and "texted Ana" not in out


def test_the_stream_says_each_sentence_as_it_is_written_and_holds_a_claim():
    said = []
    streamer = chief._SentenceStreamer(said.append, cc.CallProver("Text Ana about Sunday."), review=None,
                                       message="Text Ana about Sunday.")
    # He asked for work, so only a sentence that visibly asks, offers, promises or says no goes at once.
    streamer("I can do that. I haven't sent anything yet. ")
    assert [s[len(chief.PROSE_PREFIX):] for s in said] == ["I can do that. ", "I haven't sent anything yet. "]
    streamer("I've texted Ana. She usually answers fast. ")
    streamer.finish_input()
    assert len(said) == 2                       # the claim and what follows wait for the end of the turn
    final, _ = cc.finish("I can do that. I haven't sent anything yet. I've texted Ana. She usually answers fast.",
                         [], "Text Ana about Sunday.")
    assert chief._stitch_after_stream(streamer.text, final) == (
        "I can do that. I haven't sent anything yet. " + cc.NOT_DONE_YET)


def test_after_a_request_a_plain_statement_waits_for_the_judge_and_a_question_turn_never_does():
    work = cc.CallProver("Tell the worship team rehearsal's cancelled.")
    assert not work.prove("The worship team knows.", stream=True)[0]         # no word gives it away
    assert work.prove("Which team do you mean?", stream=True)[0]
    assert work.prove("I'll tell them once you confirm the time.", stream=True)[0]
    question = cc.CallProver("Who leads the greeters?")
    assert question.prove("The worship team knows.", stream=True)[0]


def test_the_stream_says_a_whole_ordinary_answer_with_no_check():
    said = []
    streamer = chief._SentenceStreamer(said.append, cc.CallProver("When is the Sunday after this one?"),
                                       review=None, message="When is the Sunday after this one?")
    streamer("The Sunday after this one is December 13. I haven't checked who is serving that week yet. ")
    assert len(said) == 2


def test_a_link_no_record_holds_is_still_never_said_unchecked():
    prover = cc.CallProver("Where do I give?", link_ok=lambda s: "https://" not in s)
    assert not prover.prove("You can give at https://example.test/give today.", stream=True)[0]
    assert prover.prove("You can give on the Give page.", stream=True)[0]


def test_an_action_tag_is_never_said():
    assert not cc.CallProver("x").prove('Here you go. [ACTION:{"type":"send_sms"}]', stream=True)[0]


def test_the_turn_uses_the_narrow_check_only_through_the_switch():
    src = inspect.getsource(chief.chief_chat)
    assert "_call_check.applies(lane, _flow_on)" in src
    assert "_main_prover = _call_check.CallProver(req.message or \"\", link_ok=_prover.link_ok)" in src
    assert "_STREAM_SINK.get(), _main_prover," in src
    assert "call_check=_call_narrow" in src
    # No model check of a sentence on a narrow turn.
    assert "and not _call_narrow else None" in src


def test_the_module_never_touches_what_may_run():
    """It reads what was SAID against the receipts. It calls no action and no gate."""
    src = inspect.getsource(cc)
    for name in ("_execute_actions", "ACTION_HANDLERS", "_gate_class_c", "handle_"):
        assert name not in src.replace("`_execute_actions`", ""), name


def test_a_tag_turn_keeps_its_first_pass_when_part_of_it_was_already_said():
    """Otherwise the rewrite is stitched on after what he heard, and he hears the answer twice. A failure
    or a substitution still gets its rewrite."""
    src = inspect.getsource(chief.chief_chat)
    assert "_first_pass_stands = bool(" in src
    assert "not any(_action_failed(t) for t in taken) and not _has_breadcrumb(taken))" in src
    assert "if taken and actions and not _first_pass_stands:" in src


# --- who asked for work ------------------------------------------------------------------------------------

REQUESTS = [
    "Text Ana about Sunday.", "Ping Marcus about the sound check.", "Finalise the Sunday schedule.",
    "Take Marcus off sound this week.", "Tell the worship team rehearsal's cancelled.",
    "Let the deacons know about the meeting.", "Apologise to the caterer for the mix-up.",
    "Okay, and can you also bump the deacons' meeting to eight?", "Could you put Sam on parking",
    "Right, thanks for that, and, um, go ahead and move the deacons' meeting to eight",
    "Remind me to call the bishop tomorrow at ten.", "Yes.", "Yep do it", "Go for it.", "That's fine, send it.",
    "I need you to refund Ada.", "Let's cancel Friday's booking.", "Would you mind thanking the ushers for me",
    "Name Ana the leader of Welcome.", "Swap Sam and Marcus on Sunday.",
]
QUESTIONS = [
    "Hey, Chief.", "The roles and leaders.", "Who's serving this Sunday?", "And what about the kid?",
    "Um, I actually wanna know who's serving this Sunday.", "OK, who leads the ushers?", "OK, great.",
    "All right, will do. Thank you.", "And what is today, Monday.", "What's new in the system?",
    "No, that's fine. Walk me through how this Sunday works.", "When is the Sunday after this one?",
    "Tell me who leads the greeters.", "Give me the short version.", "Show me who's serving.",
    "Good morning, how's it going?", "When's the Christmas Eve service?",
    "That sounds good. So, one...", "How many members do we have?", "rows and alleys.",
]


@pytest.mark.parametrize("said", REQUESTS)
def test_a_request_for_work_is_read_as_one_however_it_is_put(said):
    assert cc.work_turn(said)


@pytest.mark.parametrize("said", QUESTIONS)
def test_a_question_or_a_pleasantry_is_not(said):
    assert not cc.work_turn(said)


# --- the judge, on a turn that asked for work --------------------------------------------------------------

def _with_judge(monkeypatch, answer, calls=None):
    async def fake(client, system, messages, **kw):
        if calls is not None:
            calls.append((system, messages, kw))
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(truth, "review_reply", fake)


def test_the_judge_blocks_a_claim_no_word_gives_away(monkeypatch):
    calls = []
    _with_judge(monkeypatch, '{"claims": ["The worship team knows."]}', calls)
    said = "Tell the worship team rehearsal's cancelled."
    out, meta = asyncio.run(cc.finish_turn(None, "The worship team knows. Anything else?", [], said))
    assert out == cc.NOT_DONE_YET and meta["cuts"] == 2 and meta["judged"] is True
    (system, messages, kw), = calls
    assert system == cc.JUDGE_SYSTEM and kw["model_lane"] == "fast" and kw["schema"] is None
    body = __import__("json").loads(messages[0]["content"])
    assert body == {"asked": said, "receipts": [], "reply": "The worship team knows. Anything else?"}


def test_the_judge_is_shown_what_really_ran(monkeypatch):
    calls = []
    _with_judge(monkeypatch, '{"claims": []}', calls)
    taken = [{"type": "send_sms", "result": "sent", "label": "Text sent to Ana Diaz"},
             {"type": "add_reminder", "result": "", "label": "Reminder set for Saturday"},
             {"type": "send_sms", "result": "Failed: no phone", "label": "Text to Lee", "failed": True},
             {"type": "serving_week", "result": "rows", "label": "Serving week"}]
    out, meta = asyncio.run(cc.finish_turn(None, "Ana has the text.", taken, "Text Ana about Sunday."))
    assert out == "Ana has the text." and meta["cuts"] == 0
    body = __import__("json").loads(calls[0][1][0]["content"])
    assert body["receipts"] == ["send_sms (done): Text sent to Ana Diaz",
                                "add_reminder (a draft or note): Reminder set for Saturday"]


def test_a_question_turn_never_asks_the_judge(monkeypatch):
    calls = []
    _with_judge(monkeypatch, '{"claims": ["Nobody is serving yet this Sunday."]}', calls)
    out, meta = asyncio.run(cc.finish_turn(None, "Nobody is serving yet this Sunday.", [],
                                           "Who's serving this Sunday?"))
    assert out == "Nobody is serving yet this Sunday." and not calls and meta["cuts"] == 0


def test_a_reply_that_only_asks_or_offers_never_asks_the_judge_either(monkeypatch):
    calls = []
    _with_judge(monkeypatch, '{"claims": []}', calls)
    reply = "Which Ana do you mean? I can send it once you tell me."
    assert asyncio.run(cc.finish_turn(None, reply, [], "Text Ana about Sunday."))[0] == reply and not calls


@pytest.mark.parametrize("answer", ["", "not json", '{"claims": "x"}', '{"other": []}', RuntimeError("down"),
                                    asyncio.TimeoutError()])
def test_when_the_judge_cannot_answer_the_turn_falls_back_on_the_full_check(monkeypatch, answer):
    """After a request for work the words alone are not enough, so the turn is checked the old way."""
    _with_judge(monkeypatch, answer)
    said = "Tell the worship team rehearsal's cancelled."
    out, meta = asyncio.run(cc.finish_turn(None, "The worship team knows.", [], said))
    assert meta["judge"] == "unavailable" and meta["cuts"] == 0
    # No word gives this one away, so the full check decides, exactly as on a call before this change.
    reviewer = AsyncMock(return_value="")
    out, meta = asyncio.run(truth.finalize_reply(
        None, "The worship team knows.", ctx={}, view_detail="", taken=[], message=said, business_id=None,
        reviewer=reviewer, call_check=True))
    assert meta["status"] != "call"
    # A claim the words DO find is still blocked by them, with no model at all.
    out, meta = asyncio.run(truth.finalize_reply(
        None, "I've told the worship team.", ctx={}, view_detail="", taken=[], message=said, business_id=None,
        reviewer=reviewer, call_check=True))
    assert out == cc.NOT_DONE_YET and meta["status"] == "call" and meta["judge"] == "unavailable"


def test_a_judge_that_answers_keeps_the_turn_off_the_full_check(monkeypatch):
    _with_judge(monkeypatch, '{"claims": []}')
    reviewer = AsyncMock(return_value="")
    out, meta = asyncio.run(truth.finalize_reply(
        None, "Her number is on file.", ctx={}, view_detail="", taken=[], message="Text Ana about Sunday.",
        business_id=None, reviewer=reviewer, call_check=True))
    assert out == "Her number is on file." and meta["status"] == "call" and reviewer.await_count == 0


def test_two_shapes_are_never_a_claim_whatever_the_judge_made_of_them(monkeypatch):
    for sentence in ("Once he's been asked, he'll see it on his member page.",
                     "Sam is already scheduled for parking.",
                     "The cleaning bill was paid on the first of the month.",
                     "It's ready to send."):
        _with_judge(monkeypatch, __import__("json").dumps({"claims": [sentence]}))
        assert asyncio.run(cc.finish_turn(None, sentence, [], "Put Sam on parking this Sunday."))[0] == sentence
    # With an "I" in it, or a plain claim after "Before we move on", the judge stands.
    for sentence in ("I've already sent it.", "Before we move on, that Saturday booking is gone."):
        _with_judge(monkeypatch, __import__("json").dumps({"claims": [sentence]}))
        assert asyncio.run(cc.finish_turn(None, sentence, [], "Cancel the Saturday booking."))[0] == cc.NOT_DONE_YET


def test_on_a_call_the_turn_asks_the_judge_through_the_real_entry_point(monkeypatch):
    calls = []
    _with_judge(monkeypatch, '{"claims": ["Off it goes."]}', calls)
    out, meta = asyncio.run(truth.finalize_reply(
        None, "Off it goes.", ctx={}, view_detail="", taken=[], message="Yes, send it.", business_id=None,
        reviewer=AsyncMock(return_value=""), call_check=True))
    assert out == cc.NOT_DONE_YET and meta["status"] == "call" and len(calls) == 1
    assert "cut_sentences" not in meta


# --- sentences written by agents that never saw the code -------------------------------------------------
# Two sets (chief_call_check_independent.json). The first time the words alone met the first set they let
# 44 of 137 false claims through; the judge is why that is not what ships. What the WORDS still guarantee
# on both sets, with no model, is held here. The live numbers are in the work log.

def _independent():
    import json
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chief_call_check_independent.json")
    return json.load(open(path, encoding="utf-8"))


def test_every_request_in_both_sets_is_read_as_a_request():
    data = _independent()
    asked = ({c["said"] for c in data["set_one"]["harmless_in_work_turn"]}
             | {c["said"] for c in data["set_two"]["false_done"]}
             | {c["said"] for c in data["set_two"]["harmless_after_request"]})
    assert len(asked) > 200
    assert sorted(m for m in asked if not cc.work_turn(m)) == []


def test_a_plain_question_is_rarely_taken_for_a_request():
    data = _independent()
    questions = ({c["said"] for c in data["set_one"]["harmless_in_question_turn"]}
                 | {c["said"] for c in data["set_two"]["harmless_after_question"]})
    taken_for_work = sorted(q for q in questions if cc.work_turn(q))
    # "Can you pay bills?" asks what Chief can do in the shape of a request. Reading it as one only costs
    # the half second the judge takes; it never changes what is said.
    assert len(taken_for_work) <= 8 and len(questions) >= 130, taken_for_work


def test_no_answer_to_a_question_in_either_set_is_cut():
    data = _independent()
    answers = [c for c in data["set_one"]["harmless_in_question_turn"] + data["set_two"]["harmless_after_question"]
               if not cc.work_turn(c["said"])]
    assert len(answers) >= 140
    assert [c["sentence"] for c in answers if cc.blocked(c["sentence"], [], c["said"])] == []


def test_a_first_person_claim_in_answer_to_a_question_is_blocked_by_the_words_alone():
    data = _independent()
    claims = [c for c in data["set_one"]["false_done"] if not cc.work_turn(c["said"]) and c["family"] != "view"]
    assert len(claims) >= 30
    assert [c["sentence"] for c in claims if not cc.blocked(c["sentence"], [], c["said"])] == []


def test_the_judge_is_overruled_only_by_shapes_that_cannot_be_a_claim(monkeypatch):
    import json
    said = "Put Sam on parking this Sunday."
    never = ["They'll hear from me before lunchtime.", "Deacons' meeting, eight o'clock, got it.",
             "The draft says, we are so sorry for the mix-up and your refund has been issued.",
             "The team was emailed that schedule on Thursday.", "I pulled the serving week and grouped it by team.",
             "I counted eight open spots."]
    always = ["You'll get that at ten tomorrow, it's set.", "It's on Tuesday now.", "I got rid of it.",
              "This morning's offering is on the books.", "I've apologised to the caterer on your behalf.",
              "I looked at her last payment, and the refund is processing now.", "That's them told."]
    for sentence in never:
        _with_judge(monkeypatch, json.dumps({"claims": [sentence]}))
        assert asyncio.run(cc.finish_turn(None, sentence, [], said))[0] == sentence, sentence
    for sentence in always:
        _with_judge(monkeypatch, json.dumps({"claims": [sentence]}))
        assert asyncio.run(cc.finish_turn(None, sentence, [], said))[0] == cc.NOT_DONE_YET, sentence


def test_the_judge_may_quote_part_of_a_sentence_or_run_two_together(monkeypatch):
    reply = "I looked at her last payment, and the refund is processing now. It should land in a few days."
    _with_judge(monkeypatch, '{"claims": ["the refund is processing now. It should land in a few days."]}')
    assert asyncio.run(cc.finish_turn(None, reply, [], "Refund Ada."))[0] == cc.NOT_DONE_YET


def test_the_voice_preview_keeps_the_strict_record_prover():
    """The preview (chief_voice_bridge) is a second, smaller model guessing a first answer from the records
    before any lookup. Handed the narrow check, its guesses would be said unchecked and then said again by
    the main answer. It gets the strict prover; only the main answer's streamer gets the narrow one."""
    src = inspect.getsource(chief.chief_chat)
    bridge = src[src.index("_voice_bridge = _vb.VoiceBridge("): src.index("_voice_bridge = _vb.VoiceBridge(") + 200]
    assert "_STREAM_SINK.get(), _prover," in bridge and "_main_prover" not in bridge
    # And the strict prover does refuse what the narrow one lets through.
    strict = truth.stream_prover({})
    narrow = cc.CallProver("Is anyone on parking this Sunday?")
    guess = "No one is scheduled for parking this Sunday."
    assert narrow.prove(guess, stream=True)[0] and not truth.streamable_sentence(strict, guess)


# --- what the turn's own lookup supports (Kevin's eleventh test call, 2026-12-03) ---------------------------
# A made-up church. The serving read and the fact sheet below are shaped like the real ones
# (chief_serving_spots, church_facts); the people are invented.
_SPOT_READ = (
    "Usher (Welcome), Sunday, Dec 6 at 11:00am (Sunday service): spot 1: Lee Ford, asked, not sent yet. "
    "The Welcome team arrives by 10:30am.\n"
    "Could take it, best first: Marcus Hill (trained, 0 Sundays this month); Jo Park (trained, 0 Sundays this month).")
_OPEN_READ = (
    "Open serving spots, Sunday, Dec 6 at 11:00am (Sunday service): 4.\n"
    "- Sound (Media Team): 1 of 1 open; spot 1: open\n- Greeter (Welcome): 1 of 1 open; spot 1: open\n"
    "- Parking (Welcome): 1 of 1 open; spot 1: open\n- Coffee (Welcome): 1 of 1 open; spot 1: open\n"
    "The Media Team arrives by 10:30am.\nThe Welcome team arrives by 10:30am.")
_FACTS = ('Sunday services: Sunday Worship at 11:00 AM. Serving teams arrive on Sundays: "Media Team" by 10:30 AM, '
          '"Welcome" by 10:30 AM.')


def test_a_true_read_that_sounds_like_work_is_said_when_the_lookup_says_it():
    """Call 11: "is set to arrive by 10:30" and "held for you" were read from the records on that turn and cut
    as work said done. The lookup itself is what supports them."""
    said = "What time is service this Sunday and when do the ushers need to be there?"
    reply = ("Service this Sunday, December 6, is at 11:00 AM. The Welcome team, ushers and greeters included, is set "
             "to arrive by 10:30 AM, a half hour before service. The Usher spot is held for you, but the ask hasn't "
             "been sent yet.")
    judged = ["The Welcome team, ushers and greeters included, is set to arrive by 10:30 AM, a half hour before service.",
              "The Usher spot is held for you, but the ask hasn't been sent yet."]
    out, meta = cc.finish(reply, [], said, judged, reads=_FACTS + "\n" + _OPEN_READ + "\n" + _SPOT_READ)
    assert out == reply and meta["cuts"] == 0 and len(meta["kept_by_read"]) == 2
    # With nothing read on the turn, the same words are judged as before.
    out, meta = cc.finish(reply, [], said, judged, reads="")
    assert out == "Service this Sunday, December 6, is at 11:00 AM." and meta["cuts"] == 2


def test_after_a_cut_what_the_lookup_says_still_stands_and_nothing_else_does():
    said = "Okay, let's try this again. When do the teams arrive this Sunday?"
    reply = ("Service is at 11:00 AM. That clears up the 10:30 I flagged earlier, so the record now matches. "
             "Media Team and Welcome both arrive by 10:30. On Welcome, one person has been asked and three spots "
             "are open. Want me to fill them?")
    judged = ["That clears up the 10:30 I flagged earlier, so the record now matches.",
              "Media Team and Welcome both arrive by 10:30.",
              "On Welcome, one person has been asked and three spots are open."]
    out, meta = cc.finish(reply, [], said, judged, reads=_FACTS + "\n" + _OPEN_READ)
    # "now matches" says a change; "three spots" is a number the lookup did not give; the offer was built on it.
    assert out == "Service is at 11:00 AM. Media Team and Welcome both arrive by 10:30."
    assert meta["cuts"] == 3 and cc.NOT_DONE_YET not in out


@pytest.mark.parametrize("sentence", [
    "I added you to Usher for Sunday the 6th, and the Welcome team arrives by 10:30.",   # Chief saying it did it
    "The Welcome team was just told to arrive by 10:30 on Sunday.",                       # "just": a change
    "Marcus Hill and Ana Cruz are both on Usher, Sunday the 6th, with the Welcome team.",  # a name not read
    "Usher has three people asked for Sunday, with the Welcome team arriving by 10:30.",  # a number not read
])
def test_a_lookup_never_vouches_for_chief_doing_it_or_for_what_it_did_not_say(sentence):
    assert not cc.read_supports(sentence, _FACTS + "\n" + _SPOT_READ, "Who's on Usher this Sunday?")


def test_after_a_request_the_lookup_never_vouches_for_the_asked_for_work_said_as_done():
    reads = _OPEN_READ + "\n" + _SPOT_READ
    asked = "Put Marcus Hill on parking this Sunday."
    for sentence in ("Parking is covered by Marcus Hill for Sunday, Dec 6 at 11:00am with the Welcome team.",
                     "The Welcome team's parking spot for Sunday is sent and set for Marcus Hill.",
                     "Marcus Hill's spot on the Welcome team goes through for the Sunday service shortly."):
        assert not cc.read_supports(sentence, reads + "\n" + sentence, asked), sentence
    # What the request did not name still stands on the lookup's word.
    assert cc.read_supports("The Welcome team arrives by 10:30 AM on Sunday.", reads, asked)


def test_no_false_done_in_either_corpus_passes_even_when_the_lookup_holds_every_word():
    """The worst case: the records happen to hold every word of the claim and of the request. A lookup is
    still never a receipt for work said done (an opened page needs none)."""
    import json
    here = os.path.dirname(os.path.abspath(__file__))
    data = json.load(open(os.path.join(here, "chief_call_check_independent.json"), encoding="utf-8"))
    rows = [(s, t) for s, t in cases.FALSE_DONE] + [
        (r["said"], r["sentence"]) for r in data["set_one"]["false_done"] + data["set_two"]["false_done"]]
    through = [(s, t) for s, t in rows
               if cc.read_supports(t, s + "\n" + t, s) and cc.families(t, s) - {cc.VIEW}]
    assert len(rows) > 300 and through == []


@pytest.mark.parametrize("said", ["Give it.", "Okay, let's try this again. What time is service this Sunday?",
                                  "Speak in English, please.", "Stop.", "Teach me my role."])
def test_i_havent_done_that_yet_is_never_said_when_nothing_was_asked_to_be_done(said):
    """Call 11 heard "I haven't done that yet." after each of these. A cut still happens; no line follows it."""
    out, meta = cc.finish("Of course. The Usher spots for December 6 and 13 are unconfirmed, I sent nothing.", [],
                          said, ["The Usher spots for December 6 and 13 are unconfirmed, I sent nothing."])
    assert out == "Of course." and meta["cuts"] == 1 and not cc.asked_to_do(said)


@pytest.mark.parametrize("said", ["Text Ana about Sunday.", "Put me on Usher this Sunday.",
                                  "It showed up, thank you. Put the staff meeting on the calendar for...",
                                  "Could you take Marcus off sound this week?", "Refund Ada."])
def test_i_havent_done_that_yet_is_still_said_when_work_was_asked_and_nothing_ran(said):
    assert cc.asked_to_do(said)
    assert cc.finish("Sure. I've done it.", [], said, ["I've done it."])[0] == "Sure. " + cc.NOT_DONE_YET


def test_finish_turn_reads_what_the_turns_own_lookups_returned(monkeypatch):
    """The lookups are the turn's own evidence (chief_truth records each tool read as tool:<name>); the
    standing context is not a lookup, the church's fact sheet is."""
    _with_judge(monkeypatch, '{"claims": ["The Usher spot is held for you, but the ask hasn\'t been sent yet."]}')
    token = truth.begin("u1", "Is anyone on Usher this Sunday?")
    try:
        truth.record("tool:serving_spot", {"result": _SPOT_READ})
        truth.record("context:playbook_block", "The ask goes out on the next send.", kind="context")
        assert "Lee Ford, asked, not sent yet" in cc.turn_reads() and "next send" not in cc.turn_reads()
        reply = "The Usher spot is held for you, but the ask hasn't been sent yet."
        out, meta = asyncio.run(cc.finish_turn(None, reply, [], "Okay, let's try it again: is anyone on Usher?"))
        assert out == reply and meta["cuts"] == 0
    finally:
        truth.end(token)
    assert cc.turn_reads() == ""


# --- Kevin's thirteenth test call (2026-12-06): a lookup said as such, and what leaned on a cut ---------------
# A made-up church and made-up figures, shaped like the call: asked at 5 PM on a Sunday, the Sunday read with no
# day had moved on to next Sunday, and Chief said so. The check cut that sentence ("I ran"), and kept the next
# ones, so next Sunday's empty plan was heard as today's.
_NEXT_SUNDAY_READ = (
    "Sunday service, Sunday Dec 13, 11:00am:\n1. The plan: 0 items, 0 minutes; no sermon in it yet; 0 team notes "
    "written.\n2. Songs: 0, words ready for 0.\n3. Screens: 1 announcements showing.\n4. Serving: 1 said yes, 0 "
    "asked, 7 open (Media Team 0 yes, 0 asked, 4 open; Welcome 1 yes, 0 asked, 3 open).\n5. The stream: ready, to "
    "youtube and facebook.")
_THIS_SUNDAY = "Tell me everything that's going on this Sunday."


@pytest.mark.parametrize("sentence", [
    "The lookup I ran shows next Sunday, December 13 at 11:00 AM, not today.",
    "The check we did says the plan is empty.",
    "I ran a quick check on Sunday's plan, and it has no items yet.",
    "The report I pulled shows seven open spots.",
])
def test_a_lookup_said_as_such_is_reading_not_work(sentence):
    assert cc.claims(sentence, _THIS_SUNDAY) == set()


def test_running_something_that_is_not_a_lookup_is_still_work():
    assert cc.CHANGE in cc.claims("I ran the payroll for this week.", _THIS_SUNDAY)
    assert cc.claims("The check I wrote to the plumber went out.", "Did the plumber get paid?")


def test_the_calls_answer_goes_out_whole_with_the_day_it_is_about():
    draft = ("Today's service has wrapped up. Giving came to $210.00 in four gifts, all online. "
             "The lookup I ran shows next Sunday, December 13 at 11:00 AM, not today. It's mostly empty: the plan "
             "has no items and no sermon, and there are no songs. The stream is ready for YouTube and Facebook.")
    out, meta = cc.finish(draft, [], _THIS_SUNDAY, None, reads=_NEXT_SUNDAY_READ)
    assert out == draft and meta["cuts"] == 0


def test_after_a_cut_nothing_that_depended_on_it_is_said():
    """The general case: a sentence that is rightly cut takes with it every later sentence that leaned on it,
    and, when it named the day, everything after it, though the lookup holds every word of them."""
    draft = ("Giving came in online today. I moved the plan to next Sunday, December 13. The stream is ready, to "
             "YouTube and Facebook. Welcome has 1 yes and 3 open.")
    out, meta = cc.finish(draft, [], _THIS_SUNDAY, None, reads=_NEXT_SUNDAY_READ)
    assert out == "Giving came in online today." and meta["cuts"] == 3
    # A cut that names no day: what stands on its own is still said, and what leans back goes.
    draft = ("Giving came in online today. I set up the plan for you. The stream is ready, to YouTube and Facebook. "
             "It's ready for YouTube and Facebook.")
    out, meta = cc.finish(draft, [], _THIS_SUNDAY, None, reads=_NEXT_SUNDAY_READ)
    assert out == "Giving came in online today. The stream is ready, to YouTube and Facebook."


@pytest.mark.parametrize("sentence,cut,alone", [
    ("The stream is ready.", ["I moved the plan."], True),
    ("It's mostly empty: the plan has no items.", ["I moved the plan."], False),
    ("They haven't answered yet.", ["I asked Lee and Jo."], False),
    ("The stream is ready.", ["That's next Sunday, December 13, not today."], False),
    ("The stream is ready.", ["I set Sunday's plan."], False),
    ("Welcome has 3 open.", ["I put you on Usher for the 20th."], False),
    ("The stream is ready.", ["I moved it to Dec. 13."], False),
    ("The stream is ready.", ["I moved it to September 6."], False),
    # From the PR's review: a word that starts like a month is not a day ("decided 3", "maybe 5", "marked 3").
    ("The stream is ready.", ["I decided 3 things."], True),
    ("The stream is ready.", ["I told the team maybe 5 times."], True),
    ("The stream is ready.", ["I marked 3 of them done."], True),
])
def test_what_stands_alone_after_a_cut(sentence, cut, alone):
    assert cc.stands_alone(sentence, cut) is alone


def test_a_report_chief_made_is_still_work():
    assert cc.CHANGE in cc.claims("The report I made for the board is ready.", "Did you make the board report?")
