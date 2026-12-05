---
title: A call hears one-word answers in English
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s twelfth test call: the call transcriber keeps one-word answers in English. Force the language on the call''s transcriber, bias toward yes and no, and map "Não", "PS" and the like to English when the church''s language is English. A small proven PR merged after green (Kevin confirms).'
status: PR open, merge on green (Kevin confirms)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "Only English has a prompt (PROMPTS). A church heard in another language gets its language set, no prompt and no put-back."
decisions:
  - "The app already names English in the call's hello, and a one-word \"No\" still came back \"Não.\" three times on call 12, and \"Yes\" as \"PS\". Setting the language alone doesn't hold a one-word answer."
  - "Three layers. (1) The language is always set: what the app names, else the churches' default (whisper_proxy.transcribe_language). (2) In English the transcriber gets a short prompt naming the short answers. (3) A known one-word mishearing that still comes back is put back into English."
  - "The prompt leaves out \"okay\": with it in, \"No, thank you\" came back \"Okay.\". A word in the prompt can be heard where it wasn't said."
  - "A yes put back is a guess. It carries confidence 0.3 at most, under the spoken-yes floor (0.5), so it never approves a read-back on its own (Kevin, 2026-12-01): Chief asks again. A no put back changes nothing, since a no runs nothing."
  - "The call's transcriber moves from gpt-4o-mini-transcribe to gpt-4o-transcribe. With the same prompt the small model still got 3 to 10 of 64 wrong (\"I know.\" for \"Ah, no.\", which can't safely be put back). Cost: 0.6 cents a minute of call audio instead of 0.3, about 1.5 cents more for a five-minute call. Rollback: VOICE_RT_MODEL=gpt-4o-mini-transcribe; VOICE_TRANSCRIBE_PROMPT=off drops the prompt."
related: [2026-12-03-mic-heard-in-english.md]
---
On Kevin's twelfth test call (2026-12-04), a one-word "No" came back as "Não." three times and "Yes" as "PS",
though the app names English.

## What changed

- `voice_stream.session_language`: always sets the call's language.
- `voice_stream.prompt_for` and `PROMPTS["en"]`: "English. Short replies are common: yes, yeah, no, ah no, nope,
  stop."
- `voice_stream.english_answer`: whole one-word mishearings only ("Não." → "No.", "Áno." → "Ah, no.", "停止" →
  "Stop.", "PS"/"Ja." → "Yes." as a guess). Only on a call heard in English; a word inside a longer sentence is
  left alone. The call's end log line counts `put_back=`.
- `voice_stream.rt_model`: gpt-4o-transcribe, priced per model (`RT_CENTS`); `api_usage_logger` lists it.
- `.env.example`: VOICE_RT_MODEL, VOICE_TRANSCRIBE_PROMPT.

## Proof

Synthetic spoken answers (yes, yeah, no, nope, ah no, stop, yes please, no thank you; four voices, quiet and with
noise: 64 clips a round) were streamed through the call's own session on the production key. Each run cost a few
cents.

| | wrong, of 64 | a no or stop heard as a yes |
|---|---|---|
| main (small model, English, no prompt), four rounds | 11 to 14 | 0 |
| small model + prompt, four rounds | 3 to 10 | 0 |
| larger model + prompt, four rounds | 0 to 2 ("No." as "Nope.") | 0 |
| this branch's own code, one round | 0 | 0 |

Confidence was given on every clip, so the spoken-yes floor still works. The median time from end of speech to
the final was about 190 ms on this branch; the slowest was 626 ms.

Tests: `__tests__/test_voice_stream.py`, `test_transcribe_language.py`, `test_feature_switches.py` (78 pass).

Chief impact: not needed because no verb or prompt changed; Chief hears a call's short answers in English, and a yes put back never approves on its own.
Guidebook: not needed because no page, verb or how-to changed.
