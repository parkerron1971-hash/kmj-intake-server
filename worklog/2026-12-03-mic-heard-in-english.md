---
title: The microphone is heard in English unless the app names another language
date: 2026-12-03
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s eleventh test call: the chat''s mic must send the church''s language (English) to the transcriber, so there are no Portuguese or Korean guesses.'
status: PR open, merge on green (Kevin approved)
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "No church or login has a language of its own: when one does, the app can send it and it wins over the default."
decisions:
  - "On the server, not the screen: every microphone that sends to /ai/whisper/transcribe (the chat, the design coach, the session pages) named no language, and one default covers them all with no app release. A language the app names still wins. The call already sends \"en\" (voice_stream)."
  - "TRANSCRIBE_LANGUAGE moves the default; \"auto\" restores the guess."
related: [2026-12-03-chief-call-reads-stand.md]
---
Kevin's eleventh test call (2026-12-03) ended after six turns, and he went on through the chat's microphone.
That microphone sent no language, so the transcriber guessed. "No" came back as "Não", "Yes" as "es", and a
short answer came back as Korean. Chief answered one turn in Portuguese.

## What changed

`whisper_proxy.transcribe_language`: English when the caller names no language (or names nonsense); a named
language is kept. `.env.example` documents `TRANSCRIBE_LANGUAGE`.

## Proof

`__tests__/test_transcribe_language.py`: the route sends `language: en` to the transcriber when the chat names
none; a named language is kept; the default can move or be left to guess. Every test file that imports
`whisper_proxy` passes (203 locally).

Chief impact: not needed because nothing Chief can do changed; what he hears on the chat's microphone is now English.
Guidebook: not needed because no page, verb or how-to changed.

Rollback: revert, or TRANSCRIBE_LANGUAGE=auto. No migration.
