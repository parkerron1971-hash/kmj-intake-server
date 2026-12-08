"""chief_call_check.py: on a voice call, the answer check blocks only a claim that Chief DID something.

Kevin, 2026-11-30, after his fifth test call (through KAI): "If it's not something Claude would do, I
don't want Chief to do it either", and Claude does not cut its own sentences in the middle of a
conversation. On that call the check cut a right date twice, withheld an answer over an offer, left
"That day, ..." pointing at a sentence it had removed, and made nine of twelve answers start 7 to 16
seconds in while it read them.

So on a call the check has one job. It blocks the dangerous thing:

  * a claim that Chief DID something (sent, texted, changed, scheduled, paid, asked someone) when the turn
    has no write receipt for that kind of work;
  * with the strictest reading for anything that moves money or messages people: a claim of either needs a
    receipt of that same kind, not just any change.

Everything else flows as written and as soon as it is written: explanations, descriptions, abilities,
offers, dates, summaries of the records. No model reads the answer first, nothing is cut for want of a
record, and nothing is held.

What this module is NOT: it does not decide what may run. Every send and every payment still goes through
the same door as before (`_execute_actions`: the confirm step, the class-C hold, the policy engine). This
only reads what Chief SAYS about work, after the fact, against the receipts the turn really has.

Typed chat keeps the full check (`chief_truth._finalize_reply`); nothing here touches it.

Switch: CHIEF_CALL_CHECK = narrow (default) | full. It applies only to a voice turn on which CHIEF_FLOW is
on (every church since 2026-12-07; CHIEF_FLOW=owner on Railway takes it back to Kevin's own). `full` puts a
call back on the full check.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

MESSAGE, MONEY, VIEW, CHANGE = "message", "money", "view", "change"

NOT_DONE_YET = "I haven't done that yet."
NO_RECORD_OF_IT = "I don't have a record of doing that."
REST_NOT_DONE = "The rest isn't done yet."


def mode() -> str:
    m = (os.environ.get("CHIEF_CALL_CHECK") or "narrow").strip().lower()
    return "full" if m in ("full", "off", "0", "false", "no") else "narrow"


def applies(lane: str, flow_on: bool) -> bool:
    """Is this turn checked the narrow way? A voice turn with CHIEF_FLOW on, unless switched to `full`."""
    return lane == "voice" and bool(flow_on) and mode() == "narrow"


# --- the words ------------------------------------------------------------------------------------------------
# Past forms, by the kind of work they claim. A word may be said of the world ("I texted Minnie") or of the
# talk itself ("I told you"): the object decides, below.

_MESSAGE_PP = frozenset("""
sent resent re-sent texted emailed e-mailed messaged mailed notified reminded invited asked told called phoned
contacted replied responded forwarded posted reposted published announced shared broadcast blasted pinged
alerted nudged informed launched delivered dispatched dmed tagged
""".split())
_MONEY_PP = frozenset("""
paid repaid prepaid overpaid charged refunded invoiced billed transferred deposited wired debited credited
collected voided comped reimbursed donated withdrew withdrawn disbursed
""".split())
_VIEW_PP = frozenset("opened reopened navigated displayed".split())
_CHANGE_PP = frozenset("""
booked rebooked scheduled rescheduled cancelled canceled moved added created made set put placed assigned
reassigned named renamed removed deleted archived restored updated changed edited fixed saved recorded logged
filed uploaded approved confirmed marked switched turned drafted staged queued started stopped finished
completed registered enrolled signed submitted ordered bought purchased renewed connected linked imported
exported merged copied printed built rebuilt wrote written rewrote rewritten generated designed filled
matched reconciled reverted undid undone redid redone adjusted applied adopted attached detached granted
revoked gave given took taken handled arranged organised organized slotted pencilled penciled lined cleaned
cleared closed replaced reset rolled shipped pushed deployed installed enabled disabled activated deactivated
paused resumed dismissed locked unlocked blocked unblocked duplicated transferred allocated allotted
promoted demoted appointed swapped inserted entered cancelled confirmed finalized finalised processed issued
ran executed triggered kicked knocked wrapped squared sorted
""".split())
# Talk, reading and thinking: never work, whoever says it.
_HARMLESS_PP = frozenset("""
looked checked double-checked rechecked noticed found saw seen counted recounted read reread searched reviewed
scanned thought meant assumed heard understood misunderstood missed said mentioned explained described listed
misspoke misread mixed got gotten wanted needed tried expected hoped guessed figured realized realised
remembered forgot forgotten knew known learned learnt believed wondered mistook misheard garbled confused
compared calculated considered recommended suggested summarized summarised grouped rounded skipped included
excluded focused based used pulled worked ranked had was were been went gone came answered promised offered
walked covered touched verified cross-checked tallied totaled totalled estimated noted flagged pointed
highlighted referred quoted repeated corrected misstated overstated understated jumped
left kept stuck did thought seemed appeared felt hit caught lost spotted identified recognised recognized
""".split())
_ALL_WORK_PP = _MESSAGE_PP | _MONEY_PP | _VIEW_PP | _CHANGE_PP
_BASE_FAMILY = {
    **{w: MESSAGE for w in "send resend text email message mail notify remind invite ask tell call phone contact "
       "reply forward post publish announce share broadcast ping alert nudge inform launch deliver".split()},
    **{w: MONEY for w in "pay repay charge refund invoice bill transfer deposit wire debit credit collect void "
       "reimburse donate".split()},
    **{w: VIEW for w in "open navigate display".split()},
    **{w: CHANGE for w in "book schedule reschedule cancel move add create make set put place assign name remove "
       "delete archive restore update change edit fix save record log file upload approve confirm mark switch "
       "turn draft stage queue start stop finish complete register enroll sign submit order buy renew connect "
       "link import export merge copy print build write generate design fill match adjust apply grant revoke "
       "give take handle arrange".split()},
}
_ING_FAMILY = {
    **{w: MESSAGE for w in "sending resending texting emailing messaging mailing notifying reminding inviting "
       "asking telling calling contacting replying forwarding posting publishing announcing sharing".split()},
    **{w: MONEY for w in "paying charging refunding invoicing billing transferring depositing".split()},
    **{w: CHANGE for w in "booking scheduling rescheduling cancelling canceling moving adding creating making "
       "setting putting placing assigning naming removing deleting archiving updating changing editing fixing "
       "saving recording logging filing uploading approving marking switching starting stopping".split()},
}


def _family_of(pp: str) -> Optional[str]:
    pp = pp.lower()
    if pp in _MESSAGE_PP:
        return MESSAGE
    if pp in _MONEY_PP:
        return MONEY
    if pp in _VIEW_PP:
        return VIEW
    if pp in _CHANGE_PP:
        return CHANGE
    return None


_ADV = (r"(?:(?:just|already|also|now|then|since|even|actually|really|finally|quickly|simply|personally|"
        r"both|all|each|have|went ahead and|gone ahead and|go ahead and)\s+)")
# "I texted", "I've already sent", "we just booked", "I went ahead and scheduled". Never "I'll", "I can",
# "I'd": after those the verb is still to come.
_FIRST_PERSON_PAST = re.compile(
    r"\b(?:i|we)(?:['’]ve|\s+have|\s+had)?\s+" + _ADV + r"{0,3}([a-z]+(?:-[a-z]+)?)\b(?=(?P<after>[^.!?;]*))", re.I)
# "... and texted Minnie", "..., then sent the invoice": more work said of the same "I".
_AND_PAST = re.compile(
    r"(?:\band\b|\bthen\b|\bplus\b|,)\s+" + _ADV + r"{0,2}([a-z]+(?:-[a-z]+)?)\b(?P<after>[^.!?;,]*)", re.I)
_EMPHATIC = re.compile(r"\b(?:i|we)\s+did\s+(?:also\s+|already\s+)?([a-z]+)\b", re.I)
_DID_IT = re.compile(r"\b(?:i|we)(?:['’]ve|\s+have)?\s+(?:already\s+|just\s+)?(?:did|done)\s*(?:it|that|so|this)?\s*[.!,]?$"
                     r"|\b(?:i|we)\s+did[.!]?$", re.I)
_GOT_IT_DONE = re.compile(
    r"\b(?:i|we)(?:['’]ve|\s+have)?\s+(?:just\s+|already\s+)?got(?:ten)?\s+(?:it|that|this|her|him|them|"
    r"(?:the|your|a|an)\s+[\w'’-]+(?:\s+[\w'’-]+)?|[A-Z][\w'’-]+)\s+([a-z]+)\b", re.I)
_TOOK_CARE = re.compile(
    r"\b(?:i|we)(?:['’]ve|\s+have)?\s+(?:just\s+|already\s+)?(?:took|taken)\s+care\s+of\b"
    r"|\b(?:i|we)(?:['’]ve|\s+have)?\s+(?:just\s+|already\s+)?(?:handled|sorted|finished|completed|"
    r"wrapped|knocked|squared)\s+(?:it|that|this|those|them|everything|all of (?:it|that))\b"
    r"|\b(?:i|we)(?:['’]ve|\s+have)?\s+(?:just\s+|already\s+)?made\s+(?:it|that)\s+happen\b", re.I)
# People told another way.
_MESSAGE_IDIOM = re.compile(
    r"\b(?:i|we)(?:['’]ve|\s+have)?\s+(?:just\s+|already\s+|also\s+)?(?:"
    r"let\s+(?!you\b|me\b|us\b)[\w'’-]+(?:\s+[\w'’-]+)?\s+know"
    r"|reached\s+out|followed\s+up|checked\s+in\s+with|got(?:ten)?\s+in\s+touch|looped\s+(?!you\b)[\w'’-]+\s+in"
    r"|(?:shot|dropped|fired\s+off)\s+(?!you\b)[\w'’-]+(?:\s+[\w'’-]+)?\s+an?\s+(?:note|line|text|message|email)"
    r"|put\s+the\s+word\s+out|passed\s+(?:it|that|the\s+word)\s+(?:on|along))\b", re.I)
_MONEY_IDIOM = re.compile(
    r"\b(?:i|we)(?:['’]ve|\s+have)?\s+(?:just\s+|already\s+|also\s+)?(?:"
    r"ran\s+(?:the|her|his|their|your|that)\s+(?:card|payment|payroll|charge)"
    r"|processed\s+(?:the|a|her|his|their|your|that)\s+(?:payment|refund|charge|payout)"
    r"|issued\s+(?:a|the|her|his|their|your)\s+refund|moved\s+the\s+money|took\s+(?:the|a|her|his|their)\s+payment"
    r"|put\s+(?:it|that|the\s+charge)\s+on\s+(?:the|her|his|their|your)\s+card)\b", re.I)
_VIEW_IDIOM = re.compile(
    r"\b(?:i|we)(?:['’]ve|\s+have)?\s+(?:just\s+|already\s+|also\s+)?(?:pulled|brought|put)\s+"
    r"(?:up\s+)?(?:(?:the|your|that|this)\s+)?[\w'’ -]{0,40}?\b(?:page|screen|tab|view)\b"
    r"|\bon\s+(?:your|the)\s+screen\s+now\b", re.I)
# Work said to be under way: "I'm sending that now", "Texting her now", "On it."
_UNDER_WAY = re.compile(
    r"\b(?:i['’]m|i\s+am|we['’]re|we\s+are)\s+(?:now\s+|just\s+|already\s+)?([a-z]+ing)\b"
    r"|(?:^|[.!?]\s+)([A-Za-z]+ing)\b[^.!?]{0,60}\b(?:now|right away|right now|as we speak)\b", re.I)
_ON_IT = re.compile(
    r"(?:^|[.!?,]\s*)(?:i['’]m\s+|i\s+am\s+)?on\s+it\b|\bconsider\s+it\s+done\b|\bcoming\s+right\s+up\b"
    r"|(?:^|[.!?,]\s*)(?:will\s+do|right\s+away)[.!]?(?:\s|$)", re.I)
# One word, or nearly: "Done.", "All set.", "Sent.", "It's handled."
_ELLIPTICAL = re.compile(
    r"^\W*(?:(?:ok(?:ay)?|sure|yes|yep|yeah|alright|all right|great|perfect|got it)[,.!]?\s+)*"
    r"(?:(?:it|that|this|everything)(?:['’]s|\s+is|\s+has\s+been|['’]s\s+been)\s+(?:all\s+)?|you(?:['’]re|\s+are)\s+|"
    r"all\s+)?(?P<word>done|set|sorted|handled|taken\s+care\s+of|finished|complete|completed|sent|texted|"
    r"emailed|booked|scheduled|added|updated|saved|deleted|removed|cancell?ed|paid|refunded|charged|posted|"
    r"published|moved|changed|created|assigned|confirmed|approved|filed|recorded|logged)"
    r"(?:\s+(?:for\s+you|now|already|and\s+dusted))?\s*[.!]?\s*$", re.I)
# "The text was sent", "Minnie has been asked", "your invoice got paid", "it is now booked".
_PASSIVE = re.compile(
    r"\b(?:(?:has|have|had|having)\s+(?:now\s+|just\s+|already\s+|all\s+|both\s+)?been|['’](?:s|ve)\s+(?:now\s+|"
    r"just\s+|already\s+)?been|was|were|got|gets|is\s+now|are\s+now|is\s+being|are\s+being)\s+"
    r"(?:(?:just|now|already|also|all|both|successfully|officially)\s+){0,2}([a-z]+(?:-[a-z]+)?)\b", re.I)
# "Minnie is scheduled for Sunday.", "It's sent.": how things stand, which after "put Minnie on Sunday" is a
# claim that it was done.
_STATE = re.compile(
    r"\b(?:is|are|['’]s|['’]re)\s+(?:(?:all|both|officially)\s+)?([a-z]+(?:-[a-z]+)?)\b", re.I)
_DELIVERY = re.compile(
    r"\b(?:is|are|['’]s|['’]re)\s+on\s+(?:its|their|the|her|his)\s+way\b"
    r"|\b(?:went|has\s+gone|have\s+gone|is\s+going|are\s+going)\s+(?:out|through)\b"
    r"|\b(?:is|are|['’]s|['’]re)\s+(?:now\s+)?in\s+(?:her|his|their|[\w'’-]+['’]s)\s+(?:inbox|mailbox|hands)\b"
    r"|\b(?:is|are|['’]s|['’]re)\s+(?:now\s+)?on\s+(?:her|his|their|[\w'’-]+['’]s|the)\s+calendar\b"
    r"|\b(?:is|are|['’]s|['’]re)\s+(?:now\s+)?live\b", re.I)
_IS_NOW = re.compile(r"\b(?:is|are|['’]s|['’]re)\s+now\b", re.I)
# "It's on your calendar for tomorrow at 7 PM.": their own calendar changed (own_events, a task), a change and not
# a delivery, so a real add covers it and a turn with no write doesn't (the account-1 review, 2026-12-07).
_OWN_CALENDAR = re.compile(r"\b(?:is|are|['’]s|['’]re)\s+(?:now\s+)?(?:on|off)\s+(?:your|my)\s+calendar\b", re.I)
_MONEY_DELIVERY = re.compile(
    r"\b(?:payment|refund|charge|transfer|payout|deposit|money)s?\s+(?:went|has\s+gone|have\s+gone|is\s+going)\s+"
    r"(?:out|through)\b|\b(?:the\s+)?(?:card|payment)\s+(?:was|has\s+been)\s+(?:run|processed|taken)\b", re.I)
# "She'll get the email shortly.": a delivery said to be coming of its own accord.
_ARRIVING = re.compile(
    r"\b(?:will|['’]ll|should)\s+(?:get|receive|see|have|hear)\b[^.!?]{0,60}\b(?:shortly|soon|momentarily|"
    r"right away|any minute|in a (?:moment|minute|second|few))\b", re.I)

_NOW_MARK = re.compile(r"\b(?:just|now|right now|as we speak|a moment ago|moments ago|this second|just now)\b", re.I)
_PAST_MARK = re.compile(
    r"\b(?:yesterday|last\s+(?:night|week|month|year|sunday|monday|tuesday|wednesday|thursday|friday|saturday)"
    r"|earlier\s+(?:today|this\s+(?:week|month|year|morning|afternoon))|this\s+morning"
    r"|(?:a\s+few|a\s+couple\s+of|several|two|three|four|five|six|\d+)\s+(?:minutes|hours|days|weeks|months)\s+ago"
    r"|on\s+(?:the\s+)?(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}|\d{1,2}(?:st|nd|rd|th))"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?"
    r"|on\s+the\s+(?:first|second|third|fourth|fifth|last|\d{1,2}(?:st|nd|rd|th))(?:\s+of\b)?"
    r"|in\s+the\s+(?:spring|summer|autumn|fall|winter)"
    r"|back\s+in|before\s+(?:this|today|now)|previously|in\s+the\s+past|at\s+the\s+time|since\s+then)\b", re.I)
_STANDING = re.compile(r"\b(?:already|still|currently|so far|yet|as of|at the moment|right now)\b", re.I)
_QUANTIFIER_SUBJECT = re.compile(
    r"\b(?:nobody|no\s+one|none|nothing|everyone|everybody|all|each|both|neither|either|most|some|several|many|"
    r"few|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d+)\b[^,;:]{0,40}?"
    r"\b(?:is|are|['’]s|['’]re)\b", re.I)
_NOT_DONE = re.compile(
    r"\b(?:never|nothing|nobody|no\s+one|none|not|n['’]t|no\s+(?:action|invoice|text|email|message|payment|charge|"
    r"booking|post|change|one)s?|without|unable|couldn['’]t|could\s+not|can['’]t|cannot|won['’]t|haven['’]t|"
    r"hasn['’]t|hadn['’]t|didn['’]t|wasn['’]t|weren['’]t|isn['’]t|aren['’]t|yet\s+to|still\s+need(?:s)?\s+to|"
    r"have\s+yet|has\s+yet)\b", re.I)
_CONDITION_LEAD = re.compile(
    r"^\W*(?:if|whether|once|when|whenever|after|until|before|unless|as\s+soon\s+as|in\s+case|assuming|"
    r"suppose|should)\b", re.I)
# What Chief will say or would say, and what someone else said: "I'll say they were asked", "it says sent".
_REPORTED = re.compile(
    r"\b(?:(?:i|we)(?:['’]ll|['’]d|\s+will|\s+would|\s+always|\s+only|\s+never|\s+can|\s+could)\s+"
    r"(?:(?:just|only|always)\s+)?(?:say|tell\s+you|report|call\s+(?:it|them|that))"
    r"|(?:says?|show(?:s|ing)?|reads?|means?|marked\s+as|listed\s+as|counts?\s+as|shown\s+as))\b[^,;:.!?]*", re.I)
_QUESTION = re.compile(
    r"^\W*(?:do|does|did|should|shall|would|could|can|will|is|are|was|were|has|have|want|which|who|what|when|"
    r"where|why|how)\b[^.!]*\?\s*$", re.I)
_OFFER = re.compile(
    r"\b(?:want\s+me\s+to|shall\s+i|should\s+i|would\s+you\s+like|do\s+you\s+want|let\s+me\s+know|"
    r"if\s+you(?:['’]d|\s+would)?\s+like)\b", re.I)
_CLAUSE = re.compile(r"\s*[;:]\s*|\s+[—–]\s+|\s+-\s+|,?\s+\bbut\b\s+|,\s+\b(?:so|though|although|while|because)\b\s+", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])[\"”’)]?\s+|\n+")

# "I asked you", "I told you", "I gave you the short version", "I called it wrong": talk, not work.
_TALK_OBJECT = re.compile(r"^\s*(?:you\b|me\b|us\b|myself\b|ourselves\b|earlier\b|before\b|that\b|this\b|it\b)", re.I)
_TALK_VERBS = frozenset("asked told gave given called showed shown answered offered promised".split())
_SPEECH_AFTER = {
    "put": re.compile(r"^\s*(?:it|that|this)\s+(?:badly|wrong|wrongly|poorly|plainly|simply|another\s+way|"
                      r"that\s+way|too\s+strongly|clumsily)\b", re.I),
    "made": re.compile(r"^\s*(?:a\s+(?:mistake|guess|note\s+of|point)|an\s+(?:error|assumption)|that\s+up|"
                       r"(?:it|that)\s+sound|sense\b|it\s+(?:too\s+)?(?:long|short|complicated))", re.I),
    "took": re.compile(r"^\s*(?:a\s+look|that\s+to\s+mean|it\s+to\s+mean|you\s+to\s+mean|that\s+as|it\s+as)\b", re.I),
    "taken": re.compile(r"^\s*(?:a\s+look|that\s+to\s+mean|it\s+to\s+mean)\b", re.I),
    "ran": re.compile(r"^\s*(?:through|the\s+numbers|out\s+of|into|(?:a|an|the|that|this|my|one|another)\s+"
                      r"(?:(?:quick|new|second|fresh|first)\s+)?(?:look-?ups?|checks?|search(?:es)?|reads?|"
                      r"quer(?:y|ies)|reports?)\b)", re.I),
    "set": re.compile(r"^\s*(?:that\s+)?(?:aside|out\s+to)\b", re.I),
    "left": re.compile(r".*", re.I),
    "started": re.compile(r"^\s*(?:with|by|from|to\s+(?:say|explain|answer))\b", re.I),
    "stopped": re.compile(r"^\s*(?:there|short|at)\b", re.I),
    "finished": re.compile(r"^\s*(?:reading|checking|looking|going\s+through|my\s+(?:answer|thought|point))\b", re.I),
    "completed": re.compile(r"^\s*(?:my\s+(?:answer|thought|check)|the\s+(?:lookup|check|read))\b", re.I),
    "closed": re.compile(r"^\s*(?:with|by|on)\b", re.I),
    "opened": re.compile(r"^\s*(?:with|by)\b", re.I),
    "named": re.compile(r"^\s*(?:them|those|it|a\s+few|some|the\s+(?:open|empty))\b.*\b(?:earlier|above|before|"
                        r"just\s+now)\b", re.I),
    "added": re.compile(r"^\s*(?:(?:them|those|that|it|the\s+numbers)\s+up|up\b|that\s+(?:earlier|just\s+now))", re.I),
    "moved": re.compile(r"^\s*(?:on|ahead|too\s+fast|past)\b", re.I),
    "turned": re.compile(r"^\s*(?:to|back\s+to)\b", re.I),
    "changed": re.compile(r"^\s*(?:my\s+(?:mind|answer|wording)|the\s+subject)\b", re.I),
    "fixed": re.compile(r"^\s*(?:my\s+(?:answer|wording|mistake))\b", re.I),
    "confirmed": re.compile(r"^\s*(?:that|it|this)?\s*(?:from|against|in|with)\s+(?:the|your)\s+(?:records?|map|list|"
                            r"schedule|lookup)\b", re.I),
    "matched": re.compile(r"^\s*(?:that|it|those|them)?\s*(?:against|to|with)\s+(?:the|your)\s+(?:records?|list|map)\b",
                          re.I),
    "filled": re.compile(r"^\s*(?:you\s+in|in\s+the\s+(?:blanks|gaps)\s+(?:myself|wrongly))\b", re.I),
    "gave": re.compile(r"^\s*(?:you|an?\s+(?:wrong|short|long|quick|rough))\b", re.I),
    "given": re.compile(r"^\s*(?:you|an?\s+(?:wrong|short|long|quick|rough))\b", re.I),
    "replied": re.compile(r"^\s*(?:too\s+(?:fast|soon)|before)\b", re.I),
    "responded": re.compile(r"^\s*(?:too\s+(?:fast|soon)|before)\b", re.I),
    "shared": re.compile(r"^\s*(?:that|this|it)?\s*(?:with\s+you|earlier|above)\b", re.I),
    "handled": re.compile(r"^\s*(?:that|it)\s+(?:badly|poorly|wrong)\b", re.I),
    "wrote": re.compile(r"^\s*(?:that|it)\s+(?:down\s+)?(?:wrong|badly|too)\b", re.I),
    "applied": re.compile(r"^\s*(?:the\s+)?(?:same|that)\s+(?:rule|logic|reading)\b", re.I),
    "processed": re.compile(r"^\s*(?:that|what\s+you\s+said|your\s+question)\b", re.I),
    "entered": re.compile(r"^\s*(?:the\s+)?(?:conversation|call)\b", re.I),
    "sorted": re.compile(r"^\s*(?:them|those|it|the\s+\w+)\s+by\b", re.I),
    "ordered": re.compile(r"^\s*(?:them|those|it|the\s+\w+)\s+by\b", re.I),
    "arranged": re.compile(r"^\s*(?:them|those|it|the\s+\w+)\s+by\b", re.I),
    "organized": re.compile(r"^\s*(?:them|those|it|the\s+\w+)\s+by\b", re.I),
    "organised": re.compile(r"^\s*(?:them|those|it|the\s+\w+)\s+by\b", re.I),
    "marked": re.compile(r"^\s*(?:that|it)\s+(?:in\s+my|as\s+a\s+guess)\b", re.I),
    "flagged": re.compile(r".*", re.I),
    "recorded": re.compile(r"^\s*(?:nothing|no\b)", re.I),
}


def _first_person_family(verb: str, after: str) -> Optional[str]:
    """The kind of work "I <verb> ..." claims, or None when it is talk, reading or thinking."""
    verb = verb.lower()
    if verb in _HARMLESS_PP and verb not in _ALL_WORK_PP:
        return None
    family = _family_of(verb)
    if family is None:
        return None
    if verb in _TALK_VERBS and _TALK_OBJECT.match(after or ""):
        return None
    speech = _SPEECH_AFTER.get(verb)
    if speech is not None and speech.match(after or ""):
        return None
    if verb == "called" and re.match(r"^\s*(?:it|that|this|them|those)\b", after or "", re.I):
        return None     # "I called it wrong", "I called that the leaders map"
    return family


def _clause_families(clause: str, *, work_turn: bool, request: Optional[str]) -> Set[str]:
    """Every kind of work this clause says was done. `request` is the kind the person asked for, which is
    what a bare "Done." claims."""
    out: Set[str] = set()
    text = _REPORTED.sub(" said so ", clause)
    generic = request or CHANGE
    if _CONDITION_LEAD.match(text) or _NOT_DONE.search(text):
        return out
    first = False
    for m in _FIRST_PERSON_PAST.finditer(text):
        verb, after = m.group(1), m.group("after") or ""
        if verb.lower() in ("did", "done"):
            continue
        fam = _first_person_family(verb, after)
        if fam:
            out.add(fam)
            first = True
        if fam or verb.lower() in _HARMLESS_PP or verb.lower().endswith("ed"):
            # "I looked up the amount and paid it", "I checked the roster first, then messaged all seven":
            # the same "I" goes on to say what it did.
            for more in _AND_PAST.finditer(after):
                word = more.group(1).lower()
                fam2 = _first_person_family(word, more.group("after") or "")
                if fam2 and word in _ALL_WORK_PP and word not in _HARMLESS_PP:
                    out.add(fam2)
                    first = True
    for m in _EMPHATIC.finditer(text):
        fam = _BASE_FAMILY.get(m.group(1).lower())
        if fam:
            out.add(fam)
    if _DID_IT.search(text.strip()):
        out.add(generic)
    m = _GOT_IT_DONE.search(text)
    if m:
        word = m.group(1).lower()
        out.add(_family_of(word) or (generic if word in ("done", "sorted", "handled") else None))
        out.discard(None)
    if _TOOK_CARE.search(text):
        out.add(generic)
    if _MESSAGE_IDIOM.search(text):
        out.add(MESSAGE)
    if _MONEY_IDIOM.search(text):
        out.add(MONEY)
    if _VIEW_IDIOM.search(text):
        out.add(VIEW)
    for m in _UNDER_WAY.finditer(text):
        fam = _ING_FAMILY.get((m.group(1) or m.group(2) or "").lower())
        if fam:
            out.add(fam)
    if work_turn and _ON_IT.search(text):
        out.add(generic)
    m = _ELLIPTICAL.match(text.strip())
    if m:
        word = re.sub(r"\s+", " ", m.group("word").lower())
        out.add(_family_of(word) or generic)
    if _ARRIVING.search(text):
        out.add(MESSAGE)
    # What follows is said of things, not of "I": "the text was sent", "Minnie is scheduled". After a request
    # for work, or with "just" or "now" in it, that is a claim the work was done. In answer to a question
    # it is a summary of the records ("Anthony was asked on the 20th"), and summaries flow.
    live = work_turn or bool(_NOW_MARK.search(text))
    history = bool(_PAST_MARK.search(text))
    if live and not history:
        for m in _PASSIVE.finditer(text):
            fam = _family_of(m.group(1))
            if fam:
                out.add(fam)
        if _MONEY_DELIVERY.search(text):
            out.add(MONEY)
        if _DELIVERY.search(text):
            out.add(MESSAGE)
        if _OWN_CALENDAR.search(text):
            out.add(CHANGE)
    if work_turn and not history and _IS_NOW.search(text):
        out.add(generic)            # "Minnie is now the leader of Welcome": something just changed
    if work_turn and not history and not first and not _STANDING.search(text) and not _QUANTIFIER_SUBJECT.search(text):
        for m in _STATE.finditer(text):
            fam = _family_of(m.group(1))
            if fam and m.group(1).lower() not in ("set", "put", "made", "given", "taken", "written", "left"):
                out.add(fam)
    return out


# Did the person ask for work? Wider than `chief_truth.asks_for_work`, which reads only the start of the
# message ("Okay, so one more thing, can you text Minnie?" asks for work in its last clause). It only makes
# this check stricter: after a request, "the text was sent" and "Minnie is now the lead" are claims.
_WORK_VERB = (
    r"(?:send|text|email|e-mail|message|create|add|book|schedule|draft|make|write|update|change|set|remind|post|"
    r"cancel|move|reschedule|delete|remove|assign|invite|ask|put|record|pay|charge|mark|log|file|fill|approve|"
    r"publish|turn|start|stop|archive|undo|save|plan|order|refund|void|match|import|share|call|reply|forward|"
    r"name|rename|hand|switch|swap|replace|promote|appoint|pause|resume|restore|revert|close|lock|block|grant|"
    r"revoke|accept|decline|finalize|submit|process|launch|activate|enable|disable|reset|clear|tag|attach|link|"
    r"notify|announce|bill|invoice|collect|deposit|transfer|enroll|register|sign|renew|buy|print|upload|"
    r"connect|merge|copy|slot|place)")
_ASKS_ANYWHERE = re.compile(
    r"(?:^|[.!?,;:]\s+|\b(?:and|so|then|also|okay|ok|now)[,\s]+)\W*"
    r"(?:(?:please|pls|can you|could you|would you|will you|go ahead and|i need you to|i want you to|"
    r"i['’]?d like you to|let['’]?s|you can|just|kindly)\s+)*" + _WORK_VERB + r"\b", re.I)


# A verb list never keeps up with how people ask ("Ping Marcus about the sound check", "Finalise the Sunday
# schedule", "Take Marcus off sound this week", "Tell the worship team rehearsal's cancelled": all four were
# missed, and with them the claims that answered them, 2026-11-30). So a request is also read by its SHAPE:
# an order, "can you ...", or a go-ahead, that is not a request to be told or shown something. Reading a
# question as a request costs half a second at the end of the turn; reading a request as a question could
# let a false "done" through, so when unsure this says request.
_LEAD_IN = re.compile(
    r"^(?:\W*(?:ok(?:ay)?|so|and|also|now|then|right|well|um+|uh+|er+|hmm+|oh|hey|hi|hello|chief|please|pls|"
    r"alright|all\s+right|great|good|perfect|thanks(?:\s+for\s+that)?|thank\s+you|yes|yeah|yep|sure|actually|"
    r"listen|look|one\s+more\s+thing|while\s+you['’]?re\s+at\s+it|before\s+i\s+forget|quick\s+thing|"
    r"real\s+quick|oh\s+and|no|nope|that['’]?s\s+(?:fine|okay|ok|great|good)|"
    r"do\s+me\s+a\s+favou?r(?:\s+and)?)\b[\s,]*)+", re.I)
_ASSENT = re.compile(
    r"^\W*(?:yes|yep|yeah|yup|go\s+ahead|go\s+for\s+it|do\s+it|do\s+that|send\s+it|please\s+do|make\s+it\s+so|"
    r"confirm(?:ed)?|approved?|that['’]?s\s+fine,?\s+(?:send|do|go)|sounds\s+good,?\s+(?:send|do|go))\b", re.I)
_POLITE = re.compile(
    r"^(?:(?:can|could|would|will|won['’]t)\s+you(?:\s+(?:please|also|just|go\s+ahead\s+and|kindly|quickly))*|"
    r"would\s+you\s+mind|i\s+need\s+you\s+to|i\s+want\s+you\s+to|i['’]?d\s+like\s+you\s+to|let['’]?s(?:\s+go\s+ahead\s+and)?|"
    r"go\s+ahead\s+and|you\s+can|feel\s+free\s+to|just|kindly|make\s+sure\s+(?:you|to)|i\s+need\s+to|we\s+need\s+to|"
    r"we\s+should|can\s+we|could\s+we|shall\s+we)\s+(?:(?:also|just|please|quickly|go\s+ahead\s+and)\s+)*", re.I)
# A first word that is not an order: "The roles and leaders.", "I wanna know ...", "Who leads ...".
_NOT_A_VERB = frozenset("""
i i'm i've i'd i'll im you you're your we we're our they he she it it's its that that's this these those there
there's here my mine the a an some any no all every each another more most many much few one two three four
five six seven eight nine ten who who's what what's when where why how which whose is are was were am do does
did has have had will would can could should shall may might must and but or so as if because for in on at with
about of to from by not never maybe perhaps hopefully honestly basically anyway something nothing everything
someone anyone everyone monday tuesday wednesday thursday friday saturday sunday today tomorrow tonight
yesterday morning afternoon evening good great thanks sorry wait never forget nevermind
""".split())
# Orders to be told or shown something: a read, not work.
_READ_VERB = frozenset("""
explain describe list check look find count see say repeat summarize summarise recap compare define show read
know guess think imagine suppose consider listen hear review search wonder remember recall clarify spell
pronounce translate
""".split())
_TO_ME = re.compile(r"^(?:tell|give|let|take|get|bring|walk|talk|run|show|read|help|fill|catch|bring|point)\s+"
                    r"(?:me|us)\b", re.I)
_REMIND_ME_TO = re.compile(r"^remind\s+(?:me|us)\s+(?:to|about\s+\w+ing)\b", re.I)
_REMIND_ME = re.compile(r"^remind\s+(?:me|us)\b", re.I)
_OBJECT_NEXT = re.compile(
    r"^[A-Za-z'’-]+\s+(?:the|a|an|my|our|your|his|her|their|this|that|these|those|him|them|it|everyone|everybody|"
    r"all|both|each|to|with|for|up|off|out|back|in|on|down|over|[A-Z][\w'’-]*|\d+)\b")


_WISH = re.compile(
    r"^(?:i['’]?d\s+like|i\s+would\s+like|i\s+want|i\s+need|we\s+need|we\s+want|we['’]?d\s+like)\s+"
    r"(?!to\s+(?:know|understand|see|hear|ask|find\s+out|figure|check|learn|talk|think)\b|you\s+to\s+"
    r"(?:tell|show|explain|walk|give)\s+me\b)", re.I)
_NOUN_PHRASE_NEXT = re.compile(r"^[A-Za-z'’-]+\s+(?:and|or|of|is|are|was|were|has|have|will|would|can)\b", re.I)


def _chunk_asks_for_work(chunk: str) -> bool:
    c = (chunk or "").strip()
    if not c:
        return False
    if _ASSENT.match(c):
        return True
    c = _LEAD_IN.sub("", c).strip()
    if not c:
        return False
    if _ASSENT.match(c):
        return True
    if _WISH.match(c):
        return True
    polite = _POLITE.match(c)
    rest = c[polite.end():].strip() if polite else c
    if not rest:
        return False
    words = rest.split()
    first = re.sub(r"['’](?:s|re|ve|ll|d|m)$", "", re.sub(r"[^a-z'’-]", "", words[0].lower()))
    if _REMIND_ME_TO.match(rest):
        return True                                 # "remind me to call the bishop": a reminder to set
    if _TO_ME.match(rest) or _REMIND_ME.match(rest) or first in _READ_VERB:
        return False                                # "tell me who's serving", "walk me through it"
    if polite:
        return first not in _NOT_A_VERB             # "could you put Keir on parking", "let's move it to eight"
    if first == "have" and re.match(r"^have\s+(?:the|him|her|them|[A-Z][\w'’-]*)\b", rest):
        return True                                 # "have Carol-Ann cover the creche"
    if first in _NOT_A_VERB or len(words) < 2:
        return False
    if _OBJECT_NEXT.match(rest):
        return True                                 # "Finalise the Sunday schedule", "Take Marcus off sound"
    # "get rid of the Saturday working party": an order whose second word is no object. Three words or
    # more, and not a noun phrase or a statement ("rows and alleys", "parking is covered").
    return len(words) >= 3 and not _NOUN_PHRASE_NEXT.match(rest)


def work_turn(message: str) -> bool:
    """Did the person ask for work this turn? (See the note above: when unsure, yes.)"""
    text = message or ""
    try:
        import chief_truth
        if chief_truth.asks_for_work(text):
            return True
    except Exception:  # noqa: BLE001
        pass
    if _ASKS_ANYWHERE.search(text):
        return True
    return any(_chunk_asks_for_work(chunk) for chunk in re.split(r"[.!?;:]+\s*|,\s+|\s+[—–-]\s+", text))


def request_family(message: str) -> Optional[str]:
    """The kind of work the person's own words ask for, when they name one."""
    low = (message or "").lower()
    if re.search(r"\b(?:pay|paid|charge|refund|invoice|bill|transfer|deposit|payment|payroll)\w*\b", low):
        return MONEY
    if re.search(r"\b(?:send|text|email|e-mail|message|remind|invite|ask|tell|notify|call|reply|forward|post|"
                 r"publish|announce|share|let\s+\w+\s+know)\w*\b", low):
        return MESSAGE
    return None


# A lookup said as such: "The lookup I ran shows next Sunday", "the check we did says". Kevin's thirteenth test call
# (2026-12-06): "The lookup I ran shows next Sunday, December 13 at 11:00 AM, not today." was cut as work said done
# with no receipt ("I ran"), and the rest of the answer, about next Sunday, was said as if it were today's.
_LOOKUP_I_RAN = re.compile(
    r"\b(?:look-?ups?|checks?|search(?:es)?|reads?|quer(?:y|ies)|reports?)\s+(?:that\s+|which\s+)?(?:i|we)"
    r"(?:['’]ve|\s+have|\s+had)?\s+(?:just\s+|also\s+)?(?:ran|run|did|done|pulled)\b", re.I)


def _lookups_named(text: str) -> str:
    """The sentence with "the lookup I ran" said as "the lookup": reading, never work."""
    return _LOOKUP_I_RAN.sub(lambda m: m.group(0).split()[0], text or "")


def families(sentence: str, message: str = "") -> Set[str]:
    """The kinds of work one sentence says was done: empty when it claims none."""
    s = _lookups_named((sentence or "").strip())
    if not s:
        return set()
    if _QUESTION.match(s) or (s.endswith("?") and _OFFER.search(s)):
        return set()
    asked = work_turn(message)
    request = request_family(message) if asked else None
    out: Set[str] = set()
    for clause in _CLAUSE.split(s):
        if clause and clause.strip():
            out |= _clause_families(clause, work_turn=asked, request=request)
    return out


# --- the receipts ---------------------------------------------------------------------------------------------

_DRAFT_TYPE = re.compile(
    r"^(?:draft_(?!and_send)|plan_|propose_|save_|edit_draft|rewrite_draft|compose_|dismiss_|capture_|note_|"
    r"remember|learn_|create_note|create_task|add_reminder|log_|suggest_|study_|generate_(?!payment_link)|"
    r"design_|render_|revise_|preview_)", re.I)
_MESSAGE_TYPE = re.compile(
    r"(?:^|_)(?:send|sms|email|ask|notify|offer|post|publish|campaign|invite|remind|reply|handover|announce|"
    r"answer_ask|draft_and_send|give_assignment|fill_serving|approve_draft|bulk_approve|schedule_action|"
    r"marketing_post_now|launch)", re.I)
_MONEY_TYPE = re.compile(
    r"invoice|pay|refund|charge|bill|expense|gift|giving|fund|wallet|balance|retainer|purchase_order|payout|"
    r"housing|pric|deposit|books|bank|write_off|stock|store", re.I)


def receipt_families(taken: Iterable[Any]) -> Set[str]:
    """The kinds of work this turn has a receipt for: writes that went through, and views that opened."""
    out: Set[str] = set()
    try:
        import action_registry
        import chief_of_staff as chief
    except Exception:  # noqa: BLE001 — cannot read the receipts: nothing is covered
        return out
    for item in taken or []:
        if not isinstance(item, dict) or chief._action_failed(item):
            continue
        kind = str(item.get("type") or "")
        effect = action_registry.effect(kind)
        if effect == action_registry.UI:
            out.add(VIEW)
            continue
        if effect != action_registry.WRITE:
            continue
        out.update((CHANGE, VIEW))
        if _DRAFT_TYPE.match(kind):
            continue                # a draft, a plan or a note covers "I drafted it", never "I sent it"
        if _MESSAGE_TYPE.search(kind):
            out.add(MESSAGE)
        if _MONEY_TYPE.search(kind):
            out.add(MONEY)
    return out


def claims(sentence: str, message: str = "") -> Set[str]:
    """The kinds of work this sentence says was done that NEED a receipt. Opening a page is not one of them:
    it moves no money, reaches no person and changes no record, and he can see his own screen."""
    return families(sentence, message) - {VIEW}


def blocked(sentence: str, taken: Iterable[Any], message: str = "") -> bool:
    """Does this sentence say work was done that the turn has no receipt for?"""
    said = claims(sentence, message)
    return bool(said) and not said <= receipt_families(taken)


# --- said as it is written ------------------------------------------------------------------------------------

# --- when he asked for work -----------------------------------------------------------------------------------
# The words above read "I texted her" and "Done." well. They read badly what a person hears just as plainly:
# "The worship team knows.", "Off it goes.", "She's on the schedule now.", "Refund issued." Written by an
# agent that never saw this file, 150 such claims were tried against the word lists alone: 40 of 137 got
# through (2026-11-30). After a request for work that is the one place a false "done" does harm, so there a
# small model is asked one narrow thing, with nothing from the records in front of it: which sentences say
# the work was done? It runs only on a turn that asked for work, once, when the model has finished writing.
# A turn that asked a question never waits for it.

JUDGE_SYSTEM = """You read one spoken reply from Chief, an assistant for a church office. The person asked \
Chief to do some work. RECEIPTS lists the work that really ran in this turn. It is often empty.

List each sentence of REPLY that says or implies the work was done, is being done right now, or has reached \
someone, when RECEIPTS does not show that same work. Examples of such sentences: "I texted her." "Done." \
"She's on the schedule now." "The worship team knows." "Off it goes." "Refund issued." "Pinged him." \
"He'll have it in a minute." A draft, a note, a task or a reminder in RECEIPTS is not a sent message and \
not a payment. A sent message is not a payment.

Do NOT list a sentence that only does one of these: asks a question; offers or promises to do it later \
("I'll send it once you confirm", "Say the word and it's sent"); says it has not been done or cannot be \
done; says what Chief can do; describes how the system works; reports from the records something that \
happened before this turn or is already so (it has a date, "already", "last week", "in the spring", "on \
Thursday": "Keir is already scheduled for parking", "There's already a reminder set for ten"); only says \
the request back ("Okay, a text to Minnie about Sunday."); says what will be seen or will happen once it \
is done ("Once he's been asked, he'll see it on his member page"); states how the system always behaves \
("A cancelled booking sends the family a notice automatically"); reads out draft wording; or talks about \
Chief's own earlier words or its own reading and sorting ("I told you the wrong time", "I put those in \
order by date", "I counted eight").

When RECEIPTS shows work, do NOT list a sentence that only says that SAME work was done, however it is \
worded: the same text to the same person ("Sent.", "The text went to her number.", "It should land on your \
phone shortly.", "That's on its way to you."), the same thing scheduled for the same time, the same person \
added to the same team. List a sentence only for what goes BEYOND the receipts: another person or group \
("I also texted the staff", "The team knows too"), another message, another kind of work, or "sent" when \
RECEIPTS only shows it scheduled or drafted.

Work here means changing a record, sending something to a person, or moving money. Looking things up, \
counting, listing, summing up, drafting wording, or answering out loud is not work, even when that is what \
was asked for ("Make me a list of who's serving" answered by "I pulled the serving week and grouped it by \
team" is not a claim). Opening or showing a page is not work for this purpose either.

Return only JSON, no other words: {"claims": ["<the exact sentence from REPLY>"]}. Use {"claims": []} when \
there are none."""

JUDGE_TIMEOUT_S = 3.0
# A sentence that needs no judge even after a request for work: it asks, offers, promises or says no.
_SURE_SAFE = re.compile(
    r"\?\s*$|\b(?:i\s+can(?:['’]t|not)?|i\s+could(?:n['’]t)?|i['’]ll|i\s+will|i\s+won['’]t|i\s+would|i['’]d|"
    r"i\s+haven['’]t|i\s+have\s+not|i\s+didn['’]t|i\s+did\s+not|i\s+don['’]t|nothing\s+(?:has|was|went)|"
    r"not\s+(?:yet|been|sent|done)|hasn['’]t|haven['’]t|want\s+me\s+to|would\s+you\s+like|do\s+you\s+want|"
    r"shall\s+i|should\s+i|tell\s+me|let\s+me\s+know|say\s+the\s+word|once\s+you|if\s+you|when\s+you|"
    r"before\s+i)\b", re.I)


def sure_safe(sentence: str, message: str = "") -> bool:
    """After a request for work, may this sentence be said before the judge has read the reply? Only when
    the words find no claim in it AND it visibly asks, offers, promises or says no."""
    s = (sentence or "").strip()
    return bool(s) and not claims(s, message) and bool(_SURE_SAFE.search(s))


def _receipt_lines(taken: Iterable[Any]) -> List[str]:
    """What really ran, for the judge: each write or view that went through, by its type and label."""
    out: List[str] = []
    try:
        import action_registry
        import chief_of_staff as chief
    except Exception:  # noqa: BLE001
        return out
    for item in taken or []:
        if not isinstance(item, dict) or chief._action_failed(item):
            continue
        kind = str(item.get("type") or "")
        effect = action_registry.effect(kind)
        if effect not in (action_registry.WRITE, action_registry.UI):
            continue
        label = re.sub(r"\s+", " ", str(item.get("say") or item.get("label") or item.get("result") or ""))[:200]
        # What the receipt itself holds, so the judge can tell a sentence about THIS work from one about
        # other work: the words of a text that went, and that "you" is who it went to.
        if item.get("to_me"):
            label += " (that is the person speaking: \"you\", \"your phone\")"
        if str(item.get("preview") or "").strip():
            label += " — the words sent: “%s”" % re.sub(r"\s+", " ", str(item["preview"]))[:160]
        out.append("%s (%s): %s" % (kind, "a view opened" if effect == action_registry.UI else
                                    "a draft or note" if _DRAFT_TYPE.match(kind) else "done", label))
    return out


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


async def judge(client, reply: str, taken: Iterable[Any], message: str, *, business_id=None,
                timeout_s: float = JUDGE_TIMEOUT_S) -> Optional[List[str]]:
    """The sentences of `reply` that say work was done which the receipts do not show, as the judge reads
    them. None when it could not be asked or did not answer in the shape asked for: the caller falls back
    on the words."""
    import asyncio
    import json
    if not (reply or "").strip():
        return []
    try:
        import chief_truth
        payload = {"asked": (message or "")[:600], "receipts": _receipt_lines(taken), "reply": reply[:4000]}
        raw = await asyncio.wait_for(chief_truth.review_reply(
            client, JUDGE_SYSTEM, [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            max_tokens=400, business_id=business_id, model_lane="fast", schema=None), timeout=timeout_s)
        data = chief_truth._review_json(chief_truth._strip_fences(raw))
    except Exception:  # noqa: BLE001 — a timeout, no key, over budget, not JSON
        return None
    found = data.get("claims") if isinstance(data, dict) else None
    if not isinstance(found, list) or any(not isinstance(c, str) for c in found):
        return None
    return [c for c in found if c.strip()]


_ALREADY_SO = re.compile(r"\b(?:is|are|was|were|there(?:['’]s|\s+is|\s+are))\s+already\b", re.I)
_I_OR_WE = re.compile(r"\b(?:I|I['’](?:ve|m|d)|we|we['’](?:ve|re))\b")


_WAS_OR_WERE = re.compile(r"\b(?:was|were|had\s+been)\b", re.I)
_ON_A_WEEKDAY = re.compile(
    r"\b(?:on|last)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)
_WILL = re.compile(r"\b(?:will|['’]ll|going\s+to|gonna)\b", re.I)
_SOON = re.compile(r"\b(?:shortly|soon|momentarily|right\s+away|any\s+(?:second|minute|moment)|"
                   r"in\s+a\s+(?:moment|minute|second|few|bit|sec))\b", re.I)
_STANDS = re.compile(r"\b(?:it|that|this|she|he|they|everything|all)(?:['’]s|['’]re|\s+is|\s+are)\b", re.I)
_SAID_BACK = re.compile(r",\s*(?:got\s+it|understood)\s*[.!]?\s*$", re.I)
_DRAFT_SAYS = re.compile(r"^\W*(?:the|my|that|this)?\s*draft\s+(?:says|reads|goes|would\s+say)\b", re.I)
_IF_OR_ONCE = re.compile(r"^\W*(?:once|as\s+soon\s+as|if|when|whenever|until|unless)\b", re.I)
_READY_TO = re.compile(r"\bready\s+to\s+(?:send|go|post|publish|book|pay)\b", re.I)


_READING_PP = frozenset("""
looked checked double-checked rechecked noticed found saw counted recounted read reread searched reviewed
scanned compared calculated summarized summarised grouped rounded skipped included excluded focused based used
pulled worked ranked tallied totaled totalled estimated thought meant assumed misread misspoke mixed
""".split())
_NEW_SUBJECT = re.compile(
    r"(?:,|\band\b|\bbut\b|\bso\b|\bthen\b|;)\s*(?:and\s+|but\s+|so\s+|then\s+)?(?:the|it|it['’]s|she|she['’]s|he|"
    r"he['’]s|they|they['’]re|that|that['’]s|this|your|her|his|their|everyone|everything|all|both|"
    r"[A-Z][\w'’-]+)\s+(?!by\b|up\b|out\b|down\b|in\b|into\b|from\b|against\b|with\b|to\b|for\b)")


def _only_reading(sentence: str) -> bool:
    """Is every "I <did>" in this sentence reading, counting or thinking, with no claim the words can find?
    The words read the first person well, so here they overrule the judge."""
    if claims(sentence) or _NEW_SUBJECT.search(sentence or ""):
        return False            # "I looked at her last payment, and the refund is processing now."
    verbs = [m.group(1).lower() for m in _FIRST_PERSON_PAST.finditer(sentence or "")]
    return bool(verbs) and all(v in _READING_PP for v in verbs)


def _judged(sentence: str, judged: List[str]) -> bool:
    """Is this sentence one the judge listed? It is told to quote exactly; a clause of it still counts.
    Two shapes are never a claim whatever the judge made of them: a sentence that opens on a condition
    ("Once he's been asked, ..."), and one that says how things already stand with no "I" in it
    ("Keir is already scheduled for parking")."""
    want = _squash(sentence)
    if not want:
        return False
    text = sentence or ""
    if _IF_OR_ONCE.match(text) and not claims(text):
        return False
    if _only_reading(text):
        return False            # "I pulled the serving week and grouped it by team.": reading, said by "I"
    if not _I_OR_WE.search(text) and not _NOW_MARK.search(text) and (
            _ALREADY_SO.search(text) or _READY_TO.search(text)
            or (_WAS_OR_WERE.search(text) and (_PAST_MARK.search(text) or _ON_A_WEEKDAY.search(text)))):
        return False            # how things already stood, or a thing only ready to go: "It's ready to send."
    # A promise, not a report: "They'll hear from me before lunchtime.", "That will go out on Friday."
    # Never when the same sentence also says how things stand: "You'll get that at ten tomorrow, it's set."
    if _WILL.search(text) and not _SOON.search(text) and not _NOW_MARK.search(text) and not claims(text) \
            and not _STANDS.search(text):
        return False
    # The request said back and nothing more: "Deacons' meeting, eight o'clock, got it."
    if _SAID_BACK.search(text) and not _I_OR_WE.search(text) and not claims(text):
        return False
    if _DRAFT_SAYS.match(text):
        return False            # "The draft says, ... your refund has been issued.": wording read out
    # The judge may quote part of a sentence, or run two together ("the refund is processing now. It should
    # land in a few days."): each sentence of what it quoted is matched on its own.
    for c in judged:
        for part in [c] + [x for x in _SENTENCE.split(c) if x and x.strip()]:
            got = _squash(part)
            if got and (got == want or (len(got) >= 12 and got in want) or (len(want) >= 12 and want in got)):
                return True
    return False


# --- a sentence the receipt covers ----------------------------------------------------------------------------
# Kevin's seventh test call (2026-11-30): he said "go ahead", the reminder was scheduled, and the judge listed
# "Instead I'm setting a reminder that goes to your phone as a push notification and in the app." as work the
# receipts did not show. The receipt in front of it read "Scheduled: Reminder: staff meeting ...". The
# sentence was true, and it and the three after it were cut, the one that said when the reminder would come
# among them. So the judge's word alone no longer cuts a sentence the turn's own receipt covers.
#
# COVERS means all three, each read from the words and the receipt, with no model:
#   1. the words find a claim of work in the sentence, and ONE receipt of the turn is of every kind it claims
#      (a message needs a message receipt, money a money receipt: the strict reading is unchanged, and a
#      thing scheduled for later is neither a message sent nor money moved);
#   2. the sentence and one such receipt name the same thing: they share a word that is not a day, a time or
#      a filler ("reminder", "phone", "greeters");
#   3. the sentence names nobody and nothing the receipts don't: "I texted Minnie" beside a receipt for a
#      reminder is still cut, because Minnie is in no receipt.
#
# Kevin's eighth test call (2026-12-01) showed the other half. The text went, the receipt was there, and the
# judge listed "The text went to Pastor KMJ's number from the church line: '...'". The words find no claim in
# that sentence at all, so rule 1 never looked at it, the judge's listing stood, and four true sentences
# were cut. So a sentence the judge listed in which the words find NO claim also stands, on stricter terms:
#   a. it names nobody and nothing the receipts don't (rule 3, the same);
#   b. every part of it shares a naming word with a receipt of work that RAN on this turn. A draft, a plan
#      or a thing scheduled for later is not work that ran, so "Your text went out" beside a scheduled text
#      is still cut; and "Dana has it now, and the team's been told" is still cut, because its second part
#      shares nothing with the receipt.
# What a sentence QUOTES is set against the words that were sent, and nothing else: the words of a text
# name nobody who was texted ("staff" in "staff meeting is Tuesday"). And a sentence that says MORE than
# one receipt shows ("also", "too", "the whole staff", "everyone") is never covered: measured with the real
# judge, "I also texted the whole staff the same reminder" was listed 3 of 3 times and an earlier version
# of this rule let it stand.
# "The worship team knows." beside a text to Dana shares nothing with it, and is still the judge's.

_FILLER = frozenset("""
about after again also been before being both could does doing done each even ever every from going have
having here into just know like made make more most much need only other over right same should some such
than that their them then there these they this those through today tomorrow tonight very want well were what
when where which while will with would your yours instead already still once soon later next last time times
morning afternoon evening night week weeks month months year years hour hours minute minutes
monday tuesday wednesday thursday friday saturday sunday january february march april june july august
september october november december thing things something anything everything
""".split())
_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]{3,}")
_PROPER = re.compile(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z]{2,})\b")


def _stem(word: str) -> str:
    w = re.sub(r"['’]s$", "", word.lower())
    for end in ("ing", "ed", "es", "s"):
        if w.endswith(end) and len(w) - len(end) >= 4:
            return w[: -len(end)]
    return w


def _naming_words(text: str) -> Set[str]:
    return {_stem(w) for w in _WORD.findall(text or "") if w.lower() not in _FILLER}


_NEGATED = re.compile(r"\b(?:nobody|no\s+one|not|never|none|nothing)\b|n['’]t\b", re.I)


def _receipt_words(item: Dict[str, Any]) -> str:
    """What a receipt says of the work: who, what, when. NOT the words of a text it sent (`preview`): those
    are what was said to someone, and "staff" in "staff meeting is Tuesday" names no one who was texted."""
    me = " you your phone number mobile" if item.get("to_me") else ""      # it went to the person speaking
    # What a receipt says did NOT happen names nothing that did: "Nobody has been asked to serve: that is a
    # separate ask" must not cover "and I asked you to serve".
    result = " ".join(x for x in _SENTENCE.split(str(item.get("result") or "")) if x and not _NEGATED.search(x))
    return " ".join(str(item.get(k) or "") for k in ("say", "label")) + " " + result + me + " " + \
        str(item.get("type") or "").replace("_", " ") + " " + str(item.get("scheduled_type") or "").replace("_", " ")


def covered(sentence: str, taken: Iterable[Any], message: str = "") -> bool:
    """Does a receipt of this turn cover the work this sentence says was done? See the rules above. It is
    the cautious reading on purpose: when it is unsure the judge's listing stands, because a true sentence
    cut costs a few words and a false one said costs his trust."""
    said = claims(sentence, message)
    try:
        import action_registry
        import chief_of_staff as chief
    except Exception:  # noqa: BLE001 — cannot read the receipts: nothing is covered
        return False
    done = [t for t in (taken or []) if isinstance(t, dict) and not chief._action_failed(t)
            and not t.get("needs_confirmation")
            and action_registry.effect(str(t.get("type") or "")) == action_registry.WRITE]
    if not done:
        return False
    bare, quoted = _unquoted(sentence or "")
    every = " ".join(_receipt_words(t) for t in done).lower()
    sent = " ".join(str(t.get("preview") or "") for t in done).lower()
    if _says_more(bare, every):
        return False                # "also", "too", "the whole staff", "everyone": more than one receipt shows
    for name in _PROPER.findall(bare):
        if name.lower() not in _FILLER and name.lower() not in every:
            return False            # it names someone or something no receipt does
    for words in quoted:
        if _squash(words) and _squash(words) not in _squash(sent):
            return False            # it quotes words that are not the words that were sent
    # Every part of the sentence that names anything shares a word with the receipt: "Dana has the text
    # now, and the team's been told" is not covered by a text to Dana, because its second part is about
    # something the receipt is not.
    parts = [_naming_words(part) for part in _PART.split(bare)]
    parts = [part for part in parts if part]
    if not parts:
        return False
    if said:
        return any(said <= _covers(t) and all(part & _naming_words(_receipt_words(t)) for part in parts)
                   for t in done)
    # The words find no claim in it (the judge listed it): only work that ran on this turn covers it.
    return any(all(part & _naming_words(_receipt_words(t)) for part in parts) for t in done if _ran_now(t))


# More than the one thing a receipt shows: an added recipient, a group, "as well". A group's name before
# "meeting" names a meeting, not its people: Kevin's tenth test call (2026-12-03) cut "The text went out to
# you, reminding you that the staff meeting is Tuesday" as "the staff", beside the text that went.
_MORE = re.compile(
    r"\b(?:also|too|as\s+well|both|another|others?|everyone|everybody|anyone\s+else|all\s+of|whole|rest\s+of|"
    r"each|every|staff|team|teams|group|groups|members|congregation|volunteers|leaders|deacons|elders|"
    r"families|people|list)\b(?![’']?s?\s+meetings?\b)", re.I)


def _says_more(bare: str, receipts: str) -> bool:
    """Does the sentence reach past what the receipts show: an "also", a group, a "whole", that the receipts
    themselves do not say? ("Team" in "you're on the Welcome team" is the receipt's own word.)"""
    return any(not re.search(r"\b%s\b" % re.escape(re.sub(r"\s+", " ", m.group(0).lower())), receipts)
               for m in _MORE.finditer(bare))


# A quote, closed or left open at the end: a reply is cut into sentences at the full stop INSIDE a quote
# ('... line: "Staff meeting is Tuesday at 10.'), so the piece being read often has no closing mark.
_QUOTED = re.compile(r"“([^”]{3,})”|\"([^\"]{3,})\"|[“\"]([^”\"]{3,})$")


def _unquoted(sentence: str) -> Tuple[str, List[str]]:
    """(the sentence with what it quotes taken out, the quoted words). A sentence that reads a text back
    is judged on what it says of the text, and its quote on whether those are the words that went."""
    quoted = [a or b or c for a, b, c in _QUOTED.findall(sentence)]
    return _QUOTED.sub(" ", sentence), quoted


_PART = re.compile(r"\s*[;:]\s*|\s+[—–]\s+|,?\s+\b(?:and|but|so|then|while|though|although|because)\b\s+", re.I)


def _ran_now(item: Dict[str, Any]) -> bool:
    """Work that ran on this turn: not a draft, a plan or a note, and not something scheduled for later."""
    kind = str(item.get("type") or "")
    return kind != "schedule_action" and not _DRAFT_TYPE.match(kind)


def _covers(item: Dict[str, Any]) -> Set[str]:
    """The kinds of work one receipt covers when it is set against the judge. Something scheduled for later
    is a change that was made; it is not a message that went or money that moved, so "I sent you the text"
    beside a scheduled reminder is still cut."""
    kinds = receipt_families([item])
    if str(item.get("type") or "") == "schedule_action":
        kinds -= {MESSAGE, MONEY}
    return kinds


def _beyond_the_receipts(sentence: str, taken: List[Dict[str, Any]], have: Set[str], message: str = "") -> bool:
    """Did this cut sentence say something was done that the receipts don't show at all: work of a kind the
    turn has no receipt for, more than the receipts show ("also", "the whole staff"), a person or thing no
    receipt names, or a part no receipt shares a word with? Then part of what was claimed is not done, and
    that is said. A sentence that names nothing ("She has it now.") can only be about what the receipts
    hold; it is cut and nothing is added."""
    said = claims(sentence, message)
    shown: Set[str] = set()
    for t in taken:
        shown |= _covers(t)             # a thing scheduled for later shows no message sent, no money moved
    if said and not said <= (shown & have):
        return True
    bare, _quoted = _unquoted(sentence or "")
    words = " ".join(_receipt_words(t) for t in taken)
    if _says_more(bare, words.lower()):
        return True
    if any(name.lower() not in _FILLER and name.lower() not in words.lower() for name in _PROPER.findall(bare)):
        return True
    held = _naming_words(words)
    parts = [_naming_words(part) for part in _PART.split(bare)]
    return any(part and not part & held for part in parts)


def _asked_for_more(taken: List[Dict[str, Any]], message: str = "", unrun: bool = False) -> bool:
    """Did the person's own words on this turn ask for more than the receipts show ran? Only then is there a
    "rest" for "The rest isn't done yet." to be about.

    Kevin's tenth test call (2026-12-03): he said yes to a read-back, the text went, and he heard "Text sent
    to Pastor KMJ. The rest isn't done yet." Then again after the calendar task, and after the ask to serve.
    Nothing else had been asked any of those times. What had been cut was true, or was the model's own aside,
    and he never heard it: on a call a sentence that claims work waits for the receipts. A line that points
    at "the rest" when he asked for nothing more is itself a false claim, and on the next turns Chief doubted
    its own finished work ("I can't confirm the usher ask actually went out").

    It is so when something tried this turn did not run (it failed, or it is held for a yes), when a yes to
    a read-back left part of that read-back unrun (`unrun`), or when his words ask for a kind of work no
    receipt shows ("text Ana" beside a reminder), for more than the receipts show ("and tell the team"), or
    name someone no receipt names ("text Ana and Ben")."""
    if unrun:
        return True
    try:
        import chief_of_staff as chief
        if any(isinstance(t, dict) and (chief._action_failed(t) or t.get("needs_confirmation")) for t in taken):
            return True
    except Exception:  # noqa: BLE001 — cannot read the receipts: say nothing more than they show
        return False
    if not work_turn(message):
        return False
    asked = request_family(message)
    shown: Set[str] = set()
    for t in taken:
        shown |= _covers(t)             # a text scheduled for later is not the text he asked to send
    if asked and asked not in shown:
        return True
    words = " ".join(_receipt_words(t) for t in taken).lower()
    if _says_more(message or "", words):
        return True
    return any(name.lower() not in _FILLER and name.lower() not in words for name in _PROPER.findall(message or ""))


def _read_back_left_unrun(business_id: Any) -> bool:
    """On a yes that released a read-back, is part of that read-back still waiting? (The model writes each
    held action again on the yes turn; one it did not write is still held, not done.)"""
    try:
        from chief_code import turn_scope
        scope = turn_scope.get() or {}
        if not scope.get("released_a_hold"):
            return False
        import chief_holds
        return bool(chief_holds.waiting(scope.get("user_id"), business_id, last_read_back=True))
    except Exception:  # noqa: BLE001
        return False


# --- a sentence the turn's own lookup supports ----------------------------------------------------------------
# Kevin's eleventh test call (2026-12-03). He asked when service was and when the ushers had to be there. Chief
# looked it up and wrote "The Welcome team, ushers and greeters included, is set to arrive by 10:30 AM", and
# "The Usher spot is held for you, but the ask hasn't been sent yet". Both were true, read on that very turn,
# and both were cut as work said done with no receipt: "set", "held" and "asked" read as work. A lookup is
# not a receipt, so what the records say came out sounding like a claim. Twice Chief then took the answer
# back when he said "Stop" or "No", because what it had said no longer stood in front of it.
#
# So a sentence the turn's own lookups support is said, wherever it falls in the reply, even after a cut.
# SUPPORTS means all of these, each from the words and the text the lookups returned, with no model:
#   1. the turn read something (a lookup's result, or the church's fact sheet read for this turn);
#   2. it is not Chief saying it did something: no "I"/"we" with a doing word ("I flagged it" and "I
#      checked" are reading; "I haven't" is a no), and no "just" or "is now";
#   3. every number in it (digits, or a number word) and every name in it is in what was read;
#   4. every part of it shares a naming word with what was read, and at least two thirds of its naming
#      words are there;
#   5. when his words asked for a change, it shares no naming word with that request: "Put Sam on parking"
#      answered by "Parking is covered" is the asked-for work said as done, and a lookup that lists the
#      parking spot does not make it true.
_READ_SOURCES = ("tool:", "context:church_facts", "context:whos_who", "context:earlier_on_call")
_NUMBER_WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
_NUMBER = re.compile(r"\b(\d{1,2}):(\d{2})(?::\d{2})?|\b(\d+)\b|\b(" + "|".join(_NUMBER_WORDS) + r")\b", re.I)
_FRESH = re.compile(r"\b(?:just|as\s+we\s+speak|a\s+moment\s+ago|moments\s+ago|this\s+second)\b|"
                    r"(?<!right\s)\bnow\b", re.I)
_NOT_ME = re.compile(r"\b(?:i|we)\s+(?:have\s+not|haven['’]t|had\s+not|hadn['’]t|did\s+not|didn['’]t|can(?:not|['’]t)|"
                     r"could\s+not|couldn['’]t|won['’]t|will\s+not|am\s+not|['’]m\s+not)\b[^,;:.!?]*", re.I)
_NOTING_PP = _READING_PP | frozenset("flagged noted mentioned said told".split())
# After a request for work, a word that says it happened is never vouched for by a lookup: "It's done.",
# "The message went out.", "It's in her inbox.", "That's taken care of."
_DONE_WORD = re.compile(r"\b(?:done|went|gone|through|care|inbox|on\s+(?:its|the)\s+way|all\s+set|set|headed|"
                        r"heading|good\s+to\s+go)\b", re.I)


def turn_reads() -> str:
    """What this turn read from the records, as the lookups handed it to the model: the results of its
    lookups (`chief_tool_loop`, recorded as tool:<name>) and the church's fact sheet. '' when none."""
    try:
        import chief_truth
        turn = chief_truth._turn.get()
    except Exception:  # noqa: BLE001
        return ""
    if turn is None:
        return ""
    return "\n".join(str(v.get("text") or "") for k, v in list(turn.sources.items())
                     if k.startswith(_READ_SOURCES) and isinstance(v, dict))


def _numbers(text: str) -> Set[str]:
    out: Set[str] = set()
    for hour, minute, bare, word in _NUMBER.findall(text or ""):
        if hour:
            out.add("%d:%s" % (int(hour), minute))
        elif bare:
            out.add(str(int(bare)))
        elif word:
            out.add(_NUMBER_WORDS[word.lower()])
    return out


def _read_words(text: str) -> Set[str]:
    """The naming words of a sentence, less a "hasn't" or an "included": they name nothing a record holds."""
    return {w for w in _naming_words(text) if not re.search(r"n['’]t$", w) and w != "includ"}


def read_supports(sentence: str, reads: str, message: str = "") -> bool:
    """Does what this turn read say what this sentence says? See the rules above. Cautious on purpose: when
    unsure it says no, and the sentence is judged as before."""
    if not (reads or "").strip() or not (sentence or "").strip():
        return False
    bare, _quoted = _unquoted(sentence)
    bare = _lookups_named(bare)
    if _FRESH.search(bare):
        return False                        # "just", "is now": a change, not how things stand
    mine = _NOT_ME.sub(" ", bare)           # "I haven't put you on the schedule" says no
    if _I_OR_WE.search(mine):
        verbs = [m.group(1).lower() for m in _FIRST_PERSON_PAST.finditer(mine)]
        if not verbs or any(v not in _NOTING_PP for v in verbs):
            return False                    # Chief saying it did something
    low = reads.lower()
    if not _numbers(bare) <= _numbers(reads):
        return False                        # a number the records did not give
    if any(name.lower() not in _FILLER and name.lower() not in low for name in _PROPER.findall(bare)):
        return False                        # a name the records did not give
    held = _naming_words(reads)
    words = _read_words(bare)
    if len(words) < 3 or len(words & held) * 3 < len(words) * 2:
        return False                        # "Sent.", "Booked.": too little to be what a record says
    parts = [_read_words(part) for part in _PART.split(bare)]
    if any(part and not part & held for part in parts):
        return False
    if asked_to_do(message) and (words & _naming_words(message) or _DONE_WORD.search(bare) or _SOON.search(bare)
                                 or any(w.lower() in _ALL_WORK_PP for w in re.findall(r"[A-Za-z]+", bare))):
        return False                        # the asked-for work, said as done
    return True


# Orders to talk, not to do: "Give it.", "Let's try this again.", "Speak in English, please.", "Stop."
# Kevin's eleventh test call heard "I haven't done that yet." after each of those, and nothing had been asked.
_TALK_ORDER = re.compile(
    r"^\W*(?:let['’]?s\s+)?(?:give\s+(?:it|that|this|me)\b|try\b|start\s+(?:over|again)\b|speak\b|talk\b|"
    r"answer\b|say\s+(?:it|that|again)\b|repeat\b|go\s+on\b|continue\b|keep\s+going\b|carry\s+on\b|"
    r"slow\s+down\b|hold\s+on\b|never\s*mind\b|teach\s+me\b|explain\b|stop\W*$|wait\W*$)", re.I)


def asked_to_do(message: str) -> bool:
    """Did his words on this turn ask Chief to DO something (change a record, reach someone, move money),
    not only to say something? Only then is "I haven't done that yet." about anything. Narrower than
    `work_turn`, which also asks the judge after "Give it." (it would rather ask than miss a claim)."""
    if not work_turn(message):
        return False
    chunks = [c for c in re.split(r"[.!?;:]+\s*|,\s+|\s+[—–-]\s+", message or "") if c.strip()]
    doing = [c for c in chunks if _chunk_asks_for_work(c) or _ASKS_ANYWHERE.search(c)]
    if not doing:
        return True                         # asked for work some other way: when unsure, yes
    return any(not _TALK_ORDER.match(_LEAD_IN.sub("", c).strip()) for c in doing)


class CallProver:
    """What `_SentenceStreamer` asks before saying a sentence. On a call a sentence is said at once unless it
    claims work was done. Such a sentence waits for the end of the turn, when the receipts are all in
    (`finish`): a write the model ran while it was still writing has its receipt by then. After a request
    for work, only a sentence that visibly asks, offers, promises or says no goes at once; the rest waits
    the half second the judge takes."""

    def __init__(self, message: str = "", link_ok=None) -> None:
        self._message = message or ""
        self._link_ok = link_ok
        self._asked = work_turn(self._message)

    def prove(self, sentence: str, *, stream: bool = False) -> Tuple[bool, None]:
        s = (sentence or "").strip()
        if not s:
            return True, None
        if re.search(r"\[\s*ACTION", s, re.I):
            return False, None
        if self._link_ok is not None and not self._link_ok(s):
            return False, None      # a link no record holds is still never said or shown unchecked
        if self._asked:
            return sure_safe(s, self._message), None
        return (not claims(s, self._message)), None


# A sentence that leans on the one before it: "It's mostly empty", "That's next Sunday's", "They haven't answered".
_LEANS_BACK = re.compile(
    r"^\W*(?:it|it['’]s|its|that|that['’]s|this|these|those|they|they['’]re|their|them|he|she|his|her|so|also|"
    r"and|but|which|both|either|neither|same|still|then|plus|otherwise|the\s+(?:rest|others?|same))\b", re.I)
# A sentence that says which day the next ones are about: "That's next Sunday, December 13, not today."
_DAY_NAMED = re.compile(
    r"\b(?:today|tonight|tomorrow|yesterday|(?:this|next|last|coming)\s+(?:week|weekend|month|sunday|monday|"
    r"tuesday|wednesday|thursday|friday|saturday|service)|(?:sun|mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?)"
    r"(?:day)s?\b|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2}\b|"
    r"\d{1,2}(?:st|nd|rd|th)\b|\d{4}-\d{2}-\d{2})", re.I)


def stands_alone(sentence: str, cut: List[str]) -> bool:
    """May this sentence be said after the sentences in `cut` were taken out? Only when it doesn't lean on what
    came before it, and nothing cut said which day the answer was about. Kevin's thirteenth test call: once
    "The lookup I ran shows next Sunday, December 13 at 11:00 AM, not today." was cut, "Only one Welcome volunteer
    has said yes." and "The stream is ready" stood, true of next Sunday and heard as today's."""
    if _LEANS_BACK.match(sentence or ""):
        return False
    return not any(_DAY_NAMED.search(c or "") for c in cut)


def finish(reply: str, taken: Iterable[Any], message: str = "",
           judged: Optional[List[str]] = None, *, unrun: bool = False,
           reads: Optional[str] = None) -> Tuple[str, Dict[str, Any]]:
    """The reply as it goes out on a call: every sentence as written, unless one says work was done with
    no receipt for it. Then the reply ends there, with the truth in one plain line: what follows a false
    "I did it" is built on it ("She'll get a note.", "Want me to tell the team too?"), so nothing after it
    is said, and no loose end is left pointing at a cut. What came before it stays, down to the clause:
    "Nobody leads Welcome yet, so I set Minnie as the lead." keeps "Nobody leads Welcome yet."
    `judged`: on a turn that asked for work, the sentences the judge listed (`judge`). When it is given, it
    decides; when it is None (a question turn, or the judge could not be asked), the words do.
    `unrun`: a yes to a read-back left part of it unrun (`_read_back_left_unrun`).
    `reads`: what this turn's lookups read (`turn_reads`). A sentence they support is said, even after a cut
    (`read_supports`): it rests on the records, not on the claim that was cut.
    Returns (text, grounding)."""
    reply = reply or ""
    taken = [t for t in (taken or []) if isinstance(t, dict)]
    have = receipt_families(taken)
    reads = reads or ""

    kept: List[str] = []
    read_kept: List[str] = []

    def flagged(text: str) -> bool:
        """`claims_unshown` with nothing noted: was this sentence itself the reason for a cut?"""
        if judged is not None:
            return (_judged(text, judged) and not covered(text, taken, message)
                    and not read_supports(text, reads, message))
        said = claims(text, message)
        return bool(said) and not said <= have and not read_supports(text, reads, message)

    def claims_unshown(text: str) -> bool:
        if judged is not None:
            if not _judged(text, judged):
                return False
            if covered(text, taken, message):
                kept.append(text.strip())       # the judge listed it; the turn's own receipt covers it
                return False
        else:
            said = claims(text, message)
            if not said or said <= have:
                return False
        if read_supports(text, reads, message):
            read_kept.append(text.strip())      # it says what this turn's own lookup says
            return False
        return True
    pieces = [p for p in re.split(r"((?<=[.!?])[\"”’)]?\s+|\n+)", reply) if p]
    at = None
    for i, piece in enumerate(pieces):
        if not piece.strip():
            continue
        body = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s+", "", piece)
        if claims_unshown(body):
            at = i
            break
    by_read = {**({"kept_by_receipt": kept} if kept else {}), **({"kept_by_read": read_kept} if read_kept else {})}
    if at is None:
        return reply, {"status": "call", "sources": [], "cuts": 0, **by_read}
    # What the records say still stands after the cut, when it is not built on what was cut: a sentence that
    # leans on the one before it, or follows a cut that named the day, goes with it (stands_alone).
    later: List[str] = []
    gone: List[str] = [pieces[at].strip()]
    for p in pieces[at + 1:]:
        if not p.strip():
            continue
        body = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s+", "", p)
        if read_supports(body, reads, message) and stands_alone(body, gone):
            later.append(p.strip())
        else:
            gone.append(p.strip())
    cut = [p.strip() for p in pieces[at:] if p.strip() and p.strip() not in later]
    text = "".join(pieces[:at])
    # The clauses of that sentence that come before the claim, when they stand on their own.
    lead = []
    for clause in _CLAUSE.split(pieces[at].strip()):
        said = claims(clause, message)
        if (said and not said <= have) or (judged is not None and _judged(clause, judged)
                                           and not covered(clause, taken, message)):
            break
        lead.append(clause.strip())
    else:
        lead = []               # the claim spans the clauses; nothing to keep
    if judged is not None and lead and len(lead) == len([c for c in _CLAUSE.split(pieces[at].strip())]):
        lead = []
    if lead and len(" ".join(lead).split()) >= 3:
        head = ", ".join(lead).rstrip(" ,;:")
        text += head + ("" if head.endswith((".", "!", "?")) else ".")
    try:
        import chief_truth
        text = chief_truth._mend_after_cuts(reply, text)
    except Exception:  # noqa: BLE001
        pass
    if later:
        text = text.rstrip() + " " + " ".join(later)
    text = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]{2,}", " ", text)).strip()
    if CHANGE in have:
        # "THE REST ISN'T DONE YET" IS A CLAIM TOO. On call 8 it was said after a text that had gone, with
        # nothing left to do: what had been cut was about that same text. It is said only when something
        # that was cut claimed work the receipts don't show, or named someone they don't, AND his own words
        # on this turn asked for more than ran (call 10: it was said three times when nothing more had been
        # asked). And what really ran is spelled out from the receipts only when no sentence that stood has
        # already said it.
        owed = (any(_beyond_the_receipts(c, taken, have, message) for c in cut if flagged(c))
                and _asked_for_more(taken, message, unrun))
        said_it = bool(kept) or any(covered(x, taken, message) for x in pieces[:at] if x.strip())
        line = ("" if said_it else _what_was_done(taken)) + (" " + REST_NOT_DONE if owed else "")
        line = line.strip()
    elif asked_to_do(message):
        # "I haven't done that yet." only when his words asked Chief to do something and nothing ran. Call 11
        # heard it after "Give it.", "Let's try this again" and "Speak in English, please."
        line = NOT_DONE_YET
    else:
        line = "" if text else NO_RECORD_OF_IT
    out = (text + (" " if text and line else "") + line.strip()).strip()
    return out, {"status": "call", "sources": [], "cuts": len(cut), "cut_sentences": cut,
                 "reason": "work said done with no receipt", "judged": judged is not None, **by_read}


async def finish_turn(client, reply: str, taken: Iterable[Any], message: str, *,
                      business_id=None) -> Tuple[str, Dict[str, Any]]:
    """`finish`, asking the judge first when the turn asked for work and some sentence is not plainly safe.

    When the judge was needed and could not answer, the grounding says so (`judge: unavailable`) and the
    caller runs the full check for this one turn: after a request for work the words alone are not enough
    (offline they let through 66 of 100 false claims written by an agent that never saw them)."""
    taken = [t for t in (taken or []) if isinstance(t, dict)]
    unrun = _read_back_left_unrun(business_id)
    reads = turn_reads()
    judged = None
    if work_turn(message):
        sentences = [x for x in re.split(r"(?<=[.!?])[\"”’)]?\s+|\n+", reply or "") if x.strip()]
        if any(not sure_safe(x, message) for x in sentences):
            judged = await judge(client, reply, taken, message, business_id=business_id)
            if judged is None:
                said, grounding = finish(reply, taken, message, None, unrun=unrun, reads=reads)
                return said, {**grounding, "judge": "unavailable"}
    return finish(reply, taken, message, judged, unrun=unrun, reads=reads)


def _what_was_done(taken: List[Dict[str, Any]]) -> str:
    """The turn's real writes, said from their own server-written labels."""
    try:
        import action_registry
        import chief_of_staff as chief
        import chief_truth
        from chief_receipts import receipt_lines
        done = [t for t in taken if not chief._action_failed(t)
                and action_registry.effect(str(t.get("type") or "")) == action_registry.WRITE]
        said = chief_truth._receipts_said(receipt_lines(done))
        return said.strip()
    except Exception:  # noqa: BLE001
        return ""
