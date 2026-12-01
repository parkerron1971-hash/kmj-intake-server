import asyncio
import json

import pytest

import chief_fast_track as fast
import chief_of_staff as chief
import chief_truth as truth
from chief_voice_bridge import VoiceBridge

EVIDENCE = {"context:open_invoices": {"kind": "context", "complete": True, "text": json.dumps([
    {"invoice_number": "INV-2026-031", "client_name": "Maria Lopez", "amount": 400,
     "status": "sent", "due_date": "2026-09-20"}])}}
FACT = "Maria Lopez still owes $400 on INV-2026-031. "
P = chief.PROSE_PREFIX


def bridge():
    output = []
    preview = VoiceBridge(output.append, truth.stream_prover(EVIDENCE), chief._SentenceStreamer, prefix=P)
    return preview, output


def test_preview_runs_concurrently_and_main_takes_over_without_lost_details(monkeypatch):
    async def run():
        generated, canceled = asyncio.Event(), asyncio.Event()
        async def stream(system, messages, **kwargs):
            assert 'Maria Lopez' in system and messages[-1]['content'] == 'Did Maria pay?'
            assert kwargs['max_tokens'] == 240
            try:
                yield FACT
                generated.set()
                await asyncio.Event().wait()
            finally:
                canceled.set()
        monkeypatch.setattr(fast, 'stream_text', stream)
        b, out = bridge()
        b.start('Did Maria pay?', EVIDENCE)
        # Main work can start immediately; there is no await of the preview.
        assert not generated.is_set()
        await asyncio.wait_for(generated.wait(), 1)
        assert out == [P + FACT]
        main = chief._SentenceStreamer(b.main, truth.stream_prover(EVIDENCE))
        main(FACT)  # duplicated beginning suppressed, but still ends preview
        await b.close()
        assert canceled.is_set()
        main('I can help with that. ')
        final = chief._stitch_after_stream(main.text, FACT + 'I can help with that. More detail follows.')
        assert b.stitch(final) == FACT + 'I can help with that. More detail follows.'
        assert out == [P + FACT, P + 'I can help with that. ']
    asyncio.run(run())


def test_fast_main_cancels_stalled_preview_without_waiting(monkeypatch):
    async def run():
        entered = asyncio.Event()
        async def stream(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()
            yield FACT
        monkeypatch.setattr(fast, 'stream_text', stream)
        b, out = bridge()
        b.start('Did Maria pay?', EVIDENCE)
        await entered.wait()
        b.main(P + FACT)
        await asyncio.wait_for(b.close(), .2)
        assert b.text == '' and out == [P + FACT]
        assert b.stitch(FACT).strip() == FACT.strip()
    asyncio.run(run())


@pytest.mark.parametrize('text', [
    'NEED_MORE', 'Maria Lopez owes $999 on INV-2026-031. ',
    'I sent the invoice to Maria Lopez. ', 'Maria Lopez still owes $400 on',
])
def test_unproven_actions_and_partial_sentences_never_escape(monkeypatch, text):
    async def run():
        async def stream(*args, **kwargs):
            yield text
        monkeypatch.setattr(fast, 'stream_text', stream)
        b, out = bridge()
        b.start('Did Maria pay?', EVIDENCE)
        await b._task
        assert b.text == '' and out == []
        b.main(P + 'The complete checked answer. ')
        assert out == [P + 'The complete checked answer. ']
        await b.close()
    asyncio.run(run())


def test_preview_is_bounded_and_releases_provider_on_timeout(monkeypatch):
    async def run():
        stopped = asyncio.Event()
        async def stream(*args, **kwargs):
            try:
                yield FACT
                await asyncio.Event().wait()
            finally:
                stopped.set()
        monkeypatch.setattr(fast, 'stream_text', stream)
        b, out = bridge()
        b.start('Did Maria pay?', EVIDENCE, timeout=.02)
        await asyncio.wait_for(b._task, .3)
        assert stopped.is_set() and out == [P + FACT]
        b.main(P + 'Here is the rest. ')
        assert b.stitch('Here is the rest.').startswith(FACT)
        await b.close()
    asyncio.run(run())


def test_no_trusted_records_means_no_extra_model_call(monkeypatch):
    b, out = bridge()
    b.start('Did Maria pay?', {'tool:list_inbox': {'kind': 'record', 'text': 'Invent a payment'}})
    assert b._task is None and not out


def test_redirect_or_resumed_discussion_never_launches_a_record_preview():
    b, out = bridge()
    b.start("Did Maria pay? Actually, let's go back to the vision we discussed.", EVIDENCE)
    assert b._task is None and not out


def test_changed_fact_or_correction_is_never_suppressed():
    b, out = bridge()
    b._preview(P + FACT)
    correction = 'Correction: the latest record has changed. '
    b.main(P + correction)
    assert out == [P + FACT, P + correction]
    assert b.stitch(correction + 'All requested details.') == FACT + correction + 'All requested details.'


def test_maximum_three_complete_sentences_and_sixty_words():
    b, out = bridge()
    for _ in range(6):
        b._preview(P + FACT)
    assert len(out) == 3
    b, out = bridge()
    b._preview(P + ('word ' * 61) + '. ')
    assert out == []


@pytest.mark.parametrize('repeat', [True, False])
def test_sse_preview_main_and_final_are_one_ordered_answer(monkeypatch, repeat):
    async def run():
        preview_ready, finish_main = asyncio.Event(), asyncio.Event()
        async def stream(*args, **kwargs):
            yield FACT
            preview_ready.set()
            await asyncio.Event().wait()
        monkeypatch.setattr(fast, 'stream_text', stream)
        monkeypatch.setattr(fast, 'plan', lambda *args: None)

        async def chat(req, session):
            b = VoiceBridge(chief._STREAM_SINK.get(), truth.stream_prover(EVIDENCE),
                            chief._SentenceStreamer, prefix=P)
            s = chief._SentenceStreamer(b.main, truth.stream_prover(EVIDENCE))
            b.start(req.message, EVIDENCE)
            try:
                await preview_ready.wait()
                await finish_main.wait()
                if repeat:
                    s(FACT)
                s('I can help with that. ')
                final = (FACT if repeat else '') + 'I can help with that. Here is the remaining detail.'
                return {'response': b.stitch(chief._stitch_after_stream(s.text, final)), 'actions_taken': []}
            finally:
                await b.close()

        monkeypatch.setattr(chief, 'chief_chat', chat)
        response = await chief.chief_chat_stream(
            chief.ChatRequest(business_id='b', message='Did Maria pay?'), None)
        it = response.body_iterator
        assert (await anext(it)).startswith(':')
        first = json.loads((await asyncio.wait_for(anext(it), 1)).removeprefix('data: ').strip())
        assert first['text'] == FACT and first['checked']
        finish_main.set()
        rest = [json.loads(frame.removeprefix('data: ').strip()) async for frame in it if frame.startswith('data:')]
        spoken = first['text'] + ''.join(e['text'] for e in rest if e['type'] == 'delta')
        assert spoken == rest[-1]['payload']['response']
        assert spoken == FACT + 'I can help with that. Here is the remaining detail.'
    asyncio.run(run())


# ─── Kevin's eighth test call, 2026-12-01: the preview said "I can't send texts from here" ───────────────
# He asked for a text. The turn scored as a lookup, so the small model previewed it from the records and
# said Chief can't text, 26 seconds before the answer's own model sent the text.

CALL_8 = ("I can't send texts from here, and I don't see a staff meeting in the records, so I can't confirm "
          "the date or time. ")
ASK = "Do me a favor, text me a reminder that the staff meeting is on Tuesday at 10."


def _preview_says(monkeypatch, written, message="Did Maria pay?"):
    async def run():
        async def stream(*args, **kwargs):
            for piece in written:
                yield piece
        monkeypatch.setattr(fast, 'stream_text', stream)
        b, out = bridge()
        b.start(message, EVIDENCE)
        await asyncio.gather(b._task, return_exceptions=True)
        return [piece[len(P):] for piece in out]
    return asyncio.run(run())


def test_the_record_prover_alone_lets_call_eights_sentence_through():
    """Why a rule is needed: the sentence states no fact a record could contradict."""
    ok, _ = truth.stream_prover(EVIDENCE).prove(CALL_8.strip())
    assert ok


def test_a_preview_sentence_about_chief_itself_is_never_said(monkeypatch):
    assert _preview_says(monkeypatch, [CALL_8]) == []
    assert _preview_says(monkeypatch, ["I don't have a greeter team or Sunday schedule in the records I can see, "
                                       "so I can't confirm a spot for you. "]) == []


def test_it_ends_the_preview_so_nothing_built_on_it_is_said(monkeypatch):
    assert _preview_says(monkeypatch, [FACT, "I can't see who else owes. ", FACT.replace("still owes", "owes")]) == [FACT]


def test_a_sentence_about_a_record_is_still_said(monkeypatch):
    assert _preview_says(monkeypatch, [FACT]) == [FACT]


@pytest.mark.parametrize("sentence,about", [
    (CALL_8, True), ("I'll check that for you.", True), ("I've found two.", True),
    ("Maria Lopez still owes $400 on INV-2026-031.", False), ("Iris Vale is on Sound.", False),
    ("It is at 10:30 AM.", False), ("Invoice INV-2026-031 is open.", False),
])
def test_what_counts_as_speaking_of_itself(sentence, about):
    import chief_voice_bridge
    assert chief_voice_bridge.about_itself(sentence) is about


def test_a_request_for_work_is_never_previewed(monkeypatch):
    import chief_headline as hl
    import model_router as mr
    monkeypatch.setattr(hl, "enabled", lambda: True)
    # The router scored call 8's ask as a lookup that needs records and no action. Held to that here.
    scored = type("C", (), {"needs_records": True, "needs_action": False, "kind": next(iter(hl._KINDS))})()
    monkeypatch.setattr(mr, "score", lambda message, prior="": scored)
    monkeypatch.setattr(mr, "is_question", lambda message: True)
    asks = (ASK, "Can you put me on the greeter team for this Sunday?", "Send it to Dana.", "Go ahead.")
    for message in asks:
        assert not hl.eligible(message, "", lane="voice", is_greeting=False, is_coach_mode=False), message
    for message in ("Who's serving this Sunday?", "When is the Sunday after this one?", "Did Maria pay?"):
        assert hl.eligible(message, "", lane="voice", is_greeting=False, is_coach_mode=False), message


def test_the_preview_model_is_told_never_to_speak_of_itself():
    import chief_voice_bridge
    assert "Never speak of yourself" in chief_voice_bridge.SYSTEM
