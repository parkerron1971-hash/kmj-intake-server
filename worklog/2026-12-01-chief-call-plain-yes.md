---
title: "On a call, a plain yes right after Chief's question is the go-ahead, and the room's talk never is"
date: 2026-12-01
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI, after Elevation of Grace''s call: "Chief''s read-back ends in a clear yes or no question. ANY short, clear yes counts as the go-ahead, but only as the caller''s reply directly after that read-back question. Anything beyond a plain yes does NOT act; Chief asks again. FIRST fix the background-speech problem: speech that isn''t the caller''s answer must never approve."'
status: PR open, merge on green with Kevin's confirm; the app's half (sending the confidence and the over-the-reply mark, What's New) is its own frontend PR
prs: [kmj-intake-server (this PR), solutionist-studio (the call sends voice_confidence and voice_over_reply)]
migrations: []
left_undone:
  - "Not proven on a real call yet. Whether gpt-4o-mini-transcribe gives log-probabilities is not documented: the relay asks in a separate update that, if refused, is dropped and logged ('log-probabilities refused upstream'), and the call goes on with no confidence. The first call after deploy says which: Railway logs '[chief spoken yes] go=... why=... confidence=...'."
  - "The confidence floor (0.5, CHIEF_SPOKEN_YES_MIN_CONFIDENCE) is a starting point, not measured: Whisper calls a segment unsure below a mean log-probability of -1 (about 0.37). Tune it from the logged values after a few calls."
  - "Talk in the room still becomes Chief turns: the app sends anything with two or more letters, in any script (ChiefCallMode's noise filter). Now it can never approve anything; Chief still answers it. Not changed here."
  - "Held writes kept by chief_said_again (church writes held over instruction-shaped text) still need the deliberate words; Kevin's rule was about the spoken read-back."
  - "A \"Yes.\" followed by a long pause and then \"...but make it three\": the first is a whole yes and runs if it reaches the action before the rest is transcribed (the rest arrives only once it is finished, 900 ms of silence). If the rest arrives first, the yes turn is stopped and gives its number back."
  - "\"Send it\" said to an offer Chief made in its own words (nothing held) no longer runs at once on a call: the action is read back with its question first. One more exchange in that case."
  - "A yes said over the read-back (cutting Chief off) or while Chief was still thinking is never the answer: the read-back is said again. One more exchange for a caller who answers early."
  - "Counts and holds live in one process, as chief_holds already assumed (kmj-intake-server runs one replica, numReplicas 1, checked 12-01). A second replica would split them, and the next-turn rule would then fail open."
  - "Not under the call rules: the Private Lane wallet's own go-ahead words (chief_lane_wallet) only save a draft for review; on a call they are limited to the newest read-back and nothing more."
  - "Typed chat changes in one corner: a read-back is now one turn's, so two typed held turns inside 30 seconds are two read-backs (a rewritten copy no longer stands in for the older one). #2207's tests pass."
decisions:
  - "What a yes is (chief_spoken_yes.plain_yes): the whole message is yes-words (yes, yeah, yep, yup, sure, absolutely, that's right, do it, go ahead, send it, confirm...), once or repeated, with only filler around them (please, okay, thank you, sir, ma'am...). Not OK, okay, alright or sounds good alone: on these calls they usually start a longer sentence that a pause splits. A question mark, a but, a name, a time, a change, or a yes that trails off on 'and' is not one."
  - "Right after (chief_holds.next_after_read_back): every turn of a login at a business is counted once as it begins (the stream wrapper counts first, chief_chat takes the same count by request id); a read-back notes its turn and counts once that turn's reply is written; only the next turn, within 90 seconds, can answer it. A turn the caller talked over and that changed nothing gives its number back."
  - "One read-back is one turn's holds. On a call a go-ahead releases only the newest read-back, and a plain yes only its holds made for a spoken yes. A yes to the changed text never runs the one it replaced; a yes to Mary never sends Pat's text he said no to."
  - "Heard clearly: the relay turns the transcript's log-probabilities into a confidence (exp of the mean); the app sends it with the turn as voice_confidence when the turn is exactly that sentence; under the floor (or not a number), no yes. No confidence given counts as heard (the fallback transcriber, an older app)."
  - "Said over the reply: the app marks a turn voice_over_reply when it was queued while Chief was thinking or cut Chief off; that is never the answer."
  - "A flagged person or instruction-shaped text is read first in the gate, so on a call those holds say why and need 'go ahead', never a bare yes."
  - "The read-back is ours, not the model's (the held reply is always the deterministic one): 'I'm ready to text Pat “See you Sunday.” Nothing has run yet. Want me to send it?' Everything held on one turn is one sentence and one question ('Should I do all of them?'). The voice prompt and the invoice-by-text preview say the same."
  - "Typed chat is unchanged."
related: [2026-12-01-call-go-ahead-said-twice.md, 2026-11-30-chief-go-ahead-means-the-last-read-back.md, 2026-12-01-chief-goes-on-to-what-was-asked.md, 2026-11-30-chief-call-interrupts.md]
---
## How the room's talk became Chief turns (the listening side, read 2026-12-01)

- The call streams the mic to our relay (`voice_stream.py`, `/ai/voice/stream`), which forwards it to OpenAI's
  realtime transcriber (`gpt-4o-mini-transcribe`, server VAD, 900 ms of silence ends a turn). The relay passed
  back the text only.
- The app (`ChiefCallMode.tsx`) sends any final with two or more letters, in any script, as a turn. `language:
  'en'` is only a hint. There was no confidence anywhere.
- The mic stays open while Chief speaks. One-word finals are dropped while Chief is talking; longer ones cut
  Chief off and become a turn; speech while Chief is thinking is queued and sent after the reply.
- On the server a spoken go-ahead was the deliberate words at any time within three minutes of the read-back,
  whoever said them and however many turns later.

## What changed

- `chief_spoken_yes.py` (new): the grammar and the decision, made once per request before any reply path, the
  release scope for the turn, and one log line per call turn without the words.
- `chief_holds.py`: turn counting (`turn_began`, `turn_withdrawn`, `turn_ended`), one read-back per turn,
  `next_after_read_back`, `spoken` on a hold, and the release scope in `release` / `held_to_run`.
- `chief_of_staff.py`: `ChatRequest.voice_confidence` / `voice_over_reply`; the stream wrapper counts the turn;
  on a call `_TURN_CONFIRMED` / `_TURN_GO_AHEAD` are chief_spoken_yes's verdict; `_gate_class_c` reads the flag
  and taint before the spoken hold; the read-back ends on one question (`_ready_to`); `turn_ended` at the end of
  `chief_chat`.
- `chief_call_turns.py`: a talked-over turn that changed nothing gives its number back.
- `chief_hold_words.py`: `question()` per verb, `question_for_all()`. `chief_models.py`: the voice block says to
  end on one yes-or-no question. `chief_invoice_sms.py`: the preview ends on "Want me to send it?".
- `voice_stream.py`: asks for log-probabilities in its own update (`VOICE_LOGPROBS=off` stops asking), a refusal
  never reaches the app, a final carries `confidence`, and "ready" is said once.

## Review

Two independent review rounds, each given the code and the rules, not my conclusions.

The first found real holes, three confirmed with probes. All are fixed, each with a test in
`test_chief_spoken_yes.py`: a yes to the newest read-back also ran earlier holds the caller had refused or
changed (time-based batches); on a call a flagged person's or tainted hold was saved as a plain spoken hold, so
"Yeah." sent it; a plain yes could release an older hold outside the read-back; turns the fast lane answered were
never counted; "Yes." [pause] "Go ahead." was read back again; "OK" alone counted; a yes said before the
read-back was heard counted; mixed holds asked two questions.

The second confirmed all of those closed and found no way for room talk to approve anything with the app as
built. It found smaller ones, also fixed and tested: a talked-over turn gave its number back whatever it said
(now only a yes or a bare acknowledgment does); a withdrawn turn's cleanup could mark the next turn's read-back
as written; a flagged hold beside a plain one looped (a plain yes now sends the plain one and the flagged one is
read back with its reason); the invoice-by-text preview asked a second question; a re-sent request id reused its
old verdict (now keyed on the words too); an action written first on the yes turn pushed the read-back out of
reach (the reach is now taken when the turn begins); a few real yeses failed ("Let's do it", "Perfect, go
ahead", "Yes, that's fine", an em dash).

## Proof

`python scripts/chief_spoken_yes_replay.py` (offline; `__tests__/test_chief_spoken_yes.py` holds every row):

| | case | the caller's words | main | this change |
|---|---|---|---|---|
| recorded | Love City, calls 7 and 8, five read-backs | Go ahead. | runs | runs |
| recorded | Elevation of Grace, 19:42:05 (no read-back before it) | That sounds great. Go ahead and send it out. Isn't it going already? | held | held |
| recorded | Elevation of Grace, 19:42:44 | Go ahead. Go ahead. | runs (since #2214) | runs |
| recorded | Elevation of Grace, three lines from the room | (talk in the room) | held | held |
| built | a plain yes / yeah, twice / sure / okay, yes | Yes. / Yeah, yeah. / Sure. / Okay, yes. | held | runs |
| built | OK alone | OK. | held | held |
| built | yes, but a change / yes and also / trails off / a question / no | ... | held | held |
| built | go ahead, after the room spoke first | Go ahead. | runs | held, read back again |
| built | a yes heard unclearly (0.31) | Yeah. | held | held |
| built | a yes 140 s after the read-back | Yes. | held | held |
| built | a flagged person: plain yes / go ahead | Yes. / Go ahead. | held / runs | held / runs |
| built | send it, with no read-back first | Send it. | runs | held, read back first |

Tests: `test_chief_spoken_yes.py` (107, new); the hold, read-back, relay, inbound-hold, call-turn and
invoice-by-text tests, and every test file that drives `chief_chat` or mentions a hold or its words: 2,837 run
together, with assertions moved to the new wording in
`test_chief_call_hold_says_and_runs.py`, `test_voice_confirmation.py`, `test_chief_marketing_desk.py`,
`test_chief_invoice_sms.py`, `test_inbound_hold.py`, `test_voice_shows_not_tells.py` and
`test_chief_instructions_finish.py` (the last two found by CI). (`test_chief_turn_timing.py` missed its 300 ms margin
once under that load and passes alone, 12 of 12.)

Rollback: revert this PR (and the frontend PR, which only adds two fields). No migration. `VOICE_LOGPROBS=off`
stops the log-probability request alone.
