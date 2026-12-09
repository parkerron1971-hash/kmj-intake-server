---
title: When a call opens and Chief's cached brief is cold, it is written before he speaks (built and measured; held, not clearly faster)
date: 2026-12-02
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, through KAI, after his ninth test call: a smart warm-up. When a call opens, check whether the business''s Chief prompt cache is warm; only if it is cold, warm it quietly in the background before he speaks. Never warm a warm cache. Measure the first turn''s time and cost after a deploy, before and after, and that warm calls pay nothing extra.'
status: draft PR, held. It works as asked, but the first answer is not measurably faster. Kevin decides.
prs: [kmj-intake-server (this PR, draft)]
migrations: []
left_undone:
  - "Not merged: under Kevin's rule a piece that is not clearly better is said so and not merged. The numbers are below."
  - "The church's own part and the day's records (about 28,000 tokens on call 9's prompt) are still written by the first turn: they come from reads only a turn makes."
  - "A call that opens cold and ends before he speaks pays for the warm-up (about 34 cents) and nothing reads it."
  - "The measuring turns of scripts/chief_call_live_turn.py run as main turns, so each one becomes the business's keep-warm brief (chief_keep_warm.remember). This PR's own measurement turned that off; the script still does it."
decisions:
  - "Only the first cached part is warmed: the tools and the shared manual above [[CHIEF_GLOBAL_SPLIT]], which is one copy per edition (every church reads the same one). It is built from the code at call open, so a deploy that changed the manual warms the new one; a keep-warm row would still hold the old."
  - "Warm or cold is decided without asking the API: this replica's own record of the same prefix (55 minutes, the same UTC day), else the business's live keep-warm row carrying the same prefix. Asking the API would itself be a paid read."
  - "A turn that comes while its warm-up is still writing waits for it (8 s at most) instead of writing a second copy at the same moment."
  - "CHIEF_CALL_WARMUP = off | owner (default) | on, row in feature_switches.json, intent not_yet."
related: [2026-11-03-chief-keep-warm-holds.md, 2026-11-30-chief-call-context-once.md]
---
Kevin's ninth test call (2026-12-02) was the first call since a deploy. Its first turn wrote 116,135 tokens to the
prompt cache and read none. The model took 5.1 s where the later turns took about 2.5 s, and that turn cost 47
cents. The mic-open prewarm reads records but never calls the model.

## What changed

- `chief_call_warmup.py` (new): `request_for` builds the first cached part of a main call turn from the code
  (the prompt with a blank context, the turn's tool reset and list, its short-manual deferral, model, thinking,
  cache header) and sends it with `max_tokens` 0. `warm` decides warm or cold and sends only when cold. `start`
  runs it in the background, one per business. `settle` makes a main turn wait for a warm-up still writing its
  prefix.
- `chief_of_staff.py`: the mic-open prewarm (which a call makes as it opens) calls `chief_call_warmup.start`;
  `_call_claude` calls `settle` before a main turn is sent (3.8 ms to compute its key).

## Proof

On Love City's real prompt, a first call turn's request captured before sending (nothing sent) and the warm-up's
request have the same tools (157), shared manual, model, thinking and header: the same key. Token counts
(the free counting endpoint): tools and shared manual 86,010; with the church's part 99,476; with the records
114,456; the whole prompt 120,294.

Live, the first turn of call 9 ("Next Tuesday at 10 a.m. about a staff meeting.") with the brief made cold as
after a deploy, four runs without and four with (about $3.85 on the production key):

| | first round read / wrote | turn | warm-up | together | round 1 first token |
|---|---|---|---|---|---|
| without | 0 / 114,400 | 47.5c | - | 47.5c | 3.50 s, 0.58 s |
| with | 85,952 / 28,446 | 13.9c | 34.4c (1.4 to 2.9 s) | 48.3c | 0.58 s, 0.57 s |

A second call opening after it: "warm", nothing sent. The warm-up finishes 1.4 to 2.9 s after the call opens,
inside the hello.

Production's own record (api_usage, 30 days, 1,206 main calls on Sonnet 5.5): a cold brief is not slower at
the same output length. Medians: short replies 2.7 s cold, 2.6 s with the shared part read, 2.3 s warm;
typical replies 3.4 s, 3.2 s, 4.4 s. The 90th percentiles are no worse cold (3.7 and 4.9 s against 5.2 and
10.0 s warm). The cache saves money, not much time. So the warm-up moves the cost to call open and adds
nothing, but buys about 0.1 to 0.2 s on a typical first answer, with one cold stall in my four samples (3.5 s).

Tests: `__tests__/test_chief_call_warmup.py` (13, including a captured real `_call_claude` request for the
full and the short manual), plus the keep-warm, prewarm, cache-watch, request-timing and switch tests.

Chief impact: not needed because nothing a person can do changed.
Guidebook: not needed because nothing a person sees changed.
