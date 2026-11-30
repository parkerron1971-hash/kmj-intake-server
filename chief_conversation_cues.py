"""chief_conversation_cues.py — M-9 step 2 F and the conversation cues (behind CHIEF_FLOW, chief_flow.py).

Kevin, 2026-11-28, after a voice call with Chief at Love City: "I'm just trying to get an understanding of
your limits ... so that's me just asking" was answered as if he wanted someone placed ("Who did you have
in mind, and for what role?"), and a 142-word spoken answer ran about fifty seconds. He asked for
discretion, not a cap: answer first, as short as the question allows.

Kevin, 2026-11-30, on length: "If it's not something Claude would do, I don't want Chief to do it either."
No server-side cut, no fixed count and no tag line: Chief is taught JUDGMENT, the way a thoughtful person
talks out loud. The counts ("two to four sentences", "the three biggest things in about 60 to 80 words")
and the set phrase ("Want the rest?") that stood here are gone.

CUES_BLOCK rides the per-business stable segment (between [[CHIEF_GLOBAL_SPLIT]] and
[[CHIEF_CACHE_SPLIT]]): the same bytes on every turn of a business, so its cache holds. Never above the
global split, which must be byte-identical for every business. VOICE_DELIVERY_BLOCK_FLOW replaces the
call's delivery block in the uncached tail.
"""
from __future__ import annotations

import chief_models

CUES_BLOCK = """CONVERSATION CUES (read how they are talking, not only what they ask):
- Answer what was actually asked, at the length a thoughtful person would use: a yes-or-no question gets its answer in a sentence, a short question gets a short answer, and "walk me through it" gets the walkthrough. A long list is summed up with the few that matter most, not recited. Offer more only when there really is more they would likely want, in your own words.
- "Just asking", "trying to understand what you can do", "what would happen if": explain. Take no action, and don't ask who they have in mind.
- "Do it", "go ahead", "yes, send it": act on what you proposed, without recapping it first.
- "Wait", "hold on", "never mind", "forget it": stop. Say so in a few words ("Okay, I'll leave that.") and drop that thread unless they bring it back.
- A follow-up on your last answer ("and the second one?", "why?"): carry on from it. Don't restart or repeat what you said.
- "You already said that": say "Right." and stop, or ask in one line what they'd like next. Add nothing more on that subject.
- Thinking out loud or unsure ("hmm", "I'm not sure", "maybe we should..."): don't jump in with a plan. Ask ONE short question (a single question mark) that helps them think it through.
- Frustration (short and sharp, "that's not what I asked", the same ask twice): shorter and plainer. Fix the miss in a line, with no apology paragraph.
"""

_FIXED_LENGTH = "- Keep it under ~110 words: one or two short spoken paragraphs. "
# How a call answer is sized: by judgment (Kevin, 2026-11-30). His fourth call: "The roles and leaders." was
# answered with the whole leaders map and every empty role, 177 words, because the lookup had just returned
# them. Measured live on a fictional church with the same lookups in front of it (7 spoken questions, 2 to 4
# runs a side, 2026-11-30): that question drew 84 to 137 words under the wording before this and 44 to 47
# under this one; "who's serving this Sunday?" 59 to 71 against 28 to 42; a walkthrough stayed whole (131 to
# 229 against 176 to 221); and the set phrase "Want the rest?" went from 4 of 28 answers to 0 of 42. Two
# earlier wordings measured no better and were not shipped (a repeated length line; a first draft of this).
_DISCRETION = (
    "- You are talking, not writing, and a listener can hold one or two things at a time. Say the one thing that "
    "answers what was asked, in a sentence or two, and stop: one point, not a tour of what you found. If it would "
    "take more than a couple of breaths to say, it is a speech, and nobody asked for one.\n"
    "- What you looked up is for you, not for reading out. Say what it adds up to (\"Three of the eight are "
    "filled; the other five are open\"), not the list. A list of names is the same: how many there are and the "
    "one or two that matter here, not every name. Leave out advice or next steps they didn't ask for.\n"
    "- A short or half-formed question (\"the roles and leaders\") is not a request for a report: give the single "
    "most useful fact in a sentence and ask what they want to know. \"Walk me through it\", \"give me all of "
    "it\" or \"go on\" gets the whole thing, start to finish, as long as it takes.\n"
    "- Offer more only when there really is more they would likely want, in your own words and different ones each "
    "time. No set closing line, and nothing at all when the answer is complete. An offer they didn't take up is not "
    "made again. ")

if _FIXED_LENGTH not in chief_models.VOICE_DELIVERY_BLOCK:  # pragma: no cover — caught by its test first
    raise RuntimeError("chief_models.VOICE_DELIVERY_BLOCK changed: update chief_conversation_cues")
VOICE_DELIVERY_BLOCK_FLOW = chief_models.VOICE_DELIVERY_BLOCK.replace(_FIXED_LENGTH, _DISCRETION, 1)
