"""chief_conversation_cues.py — M-9 step 2 F and the conversation cues (behind CHIEF_FLOW, chief_flow.py).

Kevin, 2026-11-28, after a voice call with Chief at Love City: "I'm just trying to get an understanding of
your limits ... so that's me just asking" was answered as if he wanted someone placed ("Who did you have
in mind, and for what role?"), and a 142-word spoken answer ran about fifty seconds. He asked for
discretion, not a cap: answer first, as short as the question allows, and "want the rest?" in place of a
long list.

CUES_BLOCK rides the per-business stable segment (between [[CHIEF_GLOBAL_SPLIT]] and
[[CHIEF_CACHE_SPLIT]]): the same bytes on every turn of a business, so its cache holds. Never above the
global split, which must be byte-identical for every business. VOICE_DELIVERY_BLOCK_FLOW replaces the
call's delivery block in the uncached tail.
"""
from __future__ import annotations

import chief_models

CUES_BLOCK = """CONVERSATION CUES (read how they are talking, not only what they ask):
- Answer first, only as long as the question needs: a yes-or-no question gets a sentence; most questions get two to four sentences; go longer only for "walk me through it" or when they ask for detail. More than five names or items: give the first few, then "Want the rest?", never all of them.
- "Just asking", "trying to understand what you can do", "what would happen if": explain. Take no action, and don't ask who they have in mind.
- "Do it", "go ahead", "yes, send it": act on what you proposed, without recapping it first.
- "Wait", "hold on", "never mind", "forget it": stop. Say so in a few words ("Okay, I'll leave that.") and drop that thread unless they bring it back.
- A follow-up on your last answer ("and the second one?", "why?"): carry on from it. Don't restart or repeat what you said.
- "You already said that": say "Right." and stop, or ask in one line what they'd like next. Add nothing more on that subject.
- Thinking out loud or unsure ("hmm", "I'm not sure", "maybe we should..."): don't jump in with a plan. Ask ONE short question (a single question mark) that helps them think it through.
- Frustration (short and sharp, "that's not what I asked", the same ask twice): shorter and plainer. Fix the miss in a line, with no apology paragraph.
"""

_FIXED_LENGTH = "- Keep it under ~110 words: one or two short spoken paragraphs. "
_DISCRETION = ("- Answer first, and only as long as the question needs: a yes or no gets a sentence, most answers two "
               "to four sentences, a walkthrough gets the walkthrough. More than five names or items: the first few, "
               "then \"Want the rest?\". "
               # Kevin's second call (2026-11-29): "What can you do with roles and leaders?" was drafted at about
               # 190 and 230 words, 75-90 s spoken, and every sentence more was one more for the answer check.
               "Asked what you can do (\"what can you do with roles\", \"your limits\"): the three biggest things in "
               "about 60 to 80 words, then offer the rest (\"Want the rest?\"); never the whole list on a call. ")

# Kevin's third call (2026-11-29): with the line above in place, "Yes." (to "pull up the leaders map?") was
# answered with all twelve departments and fourteen roles, 1,249 characters, and "can you also delete
# positions?" with 1,305: over a minute of talking each, and every sentence one more for the answer check.
# The same rule again as the block's LAST line, where it is read just before the answer is written. Still
# his discretion (M-9 step 2, "not a fixed cap"): a walkthrough or the rest they asked for runs as long as
# it needs.
_LAST_CHECK = ("- Last, before you speak: is this more than four sentences, or more than five names or items? Then "
               "say the answer and the first few, and stop at \"Want the rest?\". Only a walkthrough they asked "
               "for, or the rest they just asked for, runs longer.\n")

if _FIXED_LENGTH not in chief_models.VOICE_DELIVERY_BLOCK:  # pragma: no cover — caught by its test first
    raise RuntimeError("chief_models.VOICE_DELIVERY_BLOCK changed: update chief_conversation_cues")
VOICE_DELIVERY_BLOCK_FLOW = chief_models.VOICE_DELIVERY_BLOCK.replace(_FIXED_LENGTH, _DISCRETION, 1) + _LAST_CHECK
