---
title: "On a call, a plain yes right after Chief's question is the go-ahead, and the room's talk never is"
date: 2026-12-01
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI, after Elevation of Grace''s call: "Chief''s read-back ends in a clear yes or no question. ANY short, clear yes counts as the go-ahead, but only as the caller''s reply directly after that read-back question. Anything beyond a plain yes does NOT act; Chief asks again. FIRST fix the background-speech problem: speech that isn''t the caller''s answer must never approve."'
status: PR open, merge on green with Kevin's confirm; the app's half (sending the confidence, What's New) is its own frontend PR
prs: [kmj-intake-server (this PR), solutionist-studio (the call sends the transcriber's confidence)]
migrations: []
left_undone:
  - "Not proven on a real call yet. Whether gpt-4o-mini-transcribe gives log-probabilities is not documented: the relay asks in a separate update that, if refused, is dropped and logged ('log-probabilities refused upstream'), and the call goes on with no confidence. The first call after deploy says which: Railway logs '[chief spoken yes] go=... confidence=...'."
  - "The confidence floor (0.5, CHIEF_SPOKEN_YES_MIN_CONFIDENCE) is a starting point, not measured: Whisper calls a segment unsure below a mean log-probability of -1 (about 0.37). Tune it from the logged values after a few calls."
  - "Talk in the room still becomes Chief turns: the app sends anything with two or more letters, in any script (ChiefCallMode's noise filter), and the mic stays open while Chief speaks. Now it can never approve anything; Chief still answers it. Not changed here."
  - "Held writes kept by chief_said_again (church writes held over instruction-shaped text) still need the deliberate words; Kevin's rule was about the spoken read-back."
  - "A \"Yes.\" followed by a pause of a second or more and then \"...but make it three\" reaches the server as two turns, and the second only once it is finished (900 ms of silence). The first is a whole yes and runs. A short wait before acting would not catch it; not built."
  - "\"Send it\" said to an offer Chief made in its own words (nothing held) no longer runs at once on a call: the action is read back with its question first. One more exchange in that case."
decisions:
  - "What a yes is (chief_spoken_yes.plain_yes): the whole message is yes-words (yes, yeah, yep, yup, sure, ok, okay, alright, absolutely, that's right, sounds good, do it, go ahead, send it, confirm...), once or repeated, with only filler words around them. A question mark, a but, a name, a time, a change, or a yes that trails off on 'and' is not one."
  - "Right after (chief_holds.next_after_read_back): every turn of a login at a business is counted as it begins; a read-back notes its turn; only the next turn, within 90 seconds of it, can answer it. A line from the room in between means the next yes is read back and asked again before anything runs."
  - "Heard clearly: the relay turns the transcript's log-probabilities into a confidence (exp of the mean); the app sends it with the turn as voice_confidence; under the floor, no yes. No confidence given counts as heard (the fallback transcriber, an old app)."
  - "A plain yes answers only a hold made because the action was asked for on a call. A hold for a flagged person or instruction-shaped text still needs 'go ahead', also as the next turn."
  - "The read-back is ours, not the model's (the held reply is always the deterministic one): 'I'm ready to text Pat “See you Sunday.” Nothing has run yet. Want me to send it?' Several held together are asked once: 'Should I do both?'"
  - "Typed chat is unchanged."
related: [2026-12-01-call-go-ahead-said-twice.md, 2026-11-30-chief-go-ahead-means-the-last-read-back.md, 2026-12-01-chief-goes-on-to-what-was-asked.md, 2026-11-30-chief-call-interrupts.md]
---
## How the room's talk became Chief turns (the listening side, read 2026-12-01)

- The call streams the mic to our relay (`voice_stream.py`, `/ai/voice/stream`), which forwards it to OpenAI's
  realtime transcriber (`gpt-4o-mini-transcribe`, server VAD, 900 ms of silence ends a turn). The relay passed
  back the text only.
- The app (`ChiefCallMode.tsx`) sends any final with two or more letters, in any script, as a turn. `language:
  'en'` is only a hint. There was no confidence anywhere.
- The mic stays open while Chief speaks. One-word finals are dropped while Chief is talking, so a "yeah" said
  over the read-back never arrived; after it ends, anything is a turn.
- On the server a spoken go-ahead was the deliberate words at any time within three minutes of the read-back,
  whoever said them and however many turns later.

## What changed

- `chief_spoken_yes.py` (new): the grammar and the decision, made once per turn before any reply path, and logged
  per call turn without the words.
- `chief_holds.py`: `turn_began`, the read-back's turn, `next_after_read_back`, and `spoken` on a hold.
- `chief_of_staff.py`: `ChatRequest.voice_confidence`; on a call `_TURN_CONFIRMED` / `_TURN_GO_AHEAD` are
  chief_spoken_yes's verdict; the spoken hold's read-back ends on its question (`_ready_to`), several asked once.
- `chief_hold_words.py`: `question()` per verb, `question_for_all()`.
- `voice_stream.py`: asks for log-probabilities in its own update (`VOICE_LOGPROBS=off` stops asking), a refusal
  never reaches the app, a final carries `confidence`, and "ready" is said once.

## Proof

`python scripts/chief_spoken_yes_replay.py` (offline; `__tests__/test_chief_spoken_yes.py` holds every row):

| | case | the caller's words | main | this change |
|---|---|---|---|---|
| recorded | Love City, calls 7 and 8, five read-backs | Go ahead. | runs | runs |
| recorded | Elevation of Grace, 19:42:05 (no read-back before it) | That sounds great. Go ahead and send it out. Isn't it going already? | held | held |
| recorded | Elevation of Grace, 19:42:44 | Go ahead. Go ahead. | runs (since #2214) | runs |
| recorded | Elevation of Grace, three lines from the room | (talk in the room) | held | held |
| built | a plain yes / yeah, twice / sure | Yes. / Yeah, yeah. / Sure. | held | runs |
| built | yes, but a change / yes and also / trails off / a question / no | ... | held | held |
| built | go ahead, after the room spoke first | Go ahead. | runs | held, read back again |
| built | a yes heard unclearly (0.31) | Yeah. | held | held |
| built | a yes 140 s after the read-back | Yes. | held | held |
| built | a flagged person: plain yes / go ahead | Yes. / Go ahead. | held / runs | held / runs |
| built | send it, with no read-back first | Send it. | runs | held, read back first |

Tests: `test_chief_spoken_yes.py` (61, new); the hold, read-back and relay tests (618) with six assertions moved to
the new wording; every test file that drives `chief_chat` (1,152 with the above).

Rollback: revert this PR (and the frontend PR, which only adds a field). No migration. `VOICE_LOGPROBS=off` stops
the log-probability request alone.
