"""Mission Control's email templates (Kevin, 2026-12-10).

Kevin wanted the two emails he sent the first prospect church on 2026-12-09
kept as templates, so any pastor can get the same emails from Mission
Control's compose: "templates of emails that can be sent out through my
mission control ... should be setup in my system right away".

A template is only a starting draft. Compose fills the form with it; Kevin
fills in the [[blanks]], reads it, and presses Send. The server refuses a
subject or body that still holds a [[blank]] (blanks()), so an unfinished
template can never go out with "Hi [[Pastor's name]]," in it.

Templates live in code, not a table: their words are reviewed like the
site's (every claim was checked against the product on 12-09), and the one
part that changes with time, the founding offer, is written from the same
state the church site reads (church_founding.public_state). Once the offer
closes the sentence is left out instead of promising something gone.

An attachment is a file in this repo named by key (ATTACHMENTS). Compose
attaches only those keys, never a path or bytes from the request.
"""
from __future__ import annotations

import base64
import logging
import os
import re
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_HERE = os.path.dirname(os.path.abspath(__file__))

SAMPLE_URL = "https://mysolutionist.app/start?for=church&intent=sample"

# A blank Kevin fills in before sending: [[Pastor's name]].
_BLANK = re.compile(r"\[\[[^\[\]\n]{1,80}\]\]")

ATTACHMENTS: Dict[str, Dict[str, str]] = {
    # The 18-page leave-behind built from the churches deck (2026-12-09):
    # each slide with the detail that is usually said out loud under it.
    # Prices and the founding count inside are dated December 9, 2026.
    "closer_look_pdf": {
        "filename": "Solutionist for Churches - A Closer Look.pdf",
        "path": "outreach/solutionist-for-churches-a-closer-look.pdf",
        "content_type": "application/pdf",
    },
}

MAX_ATTACHMENTS = 3


def blanks(text: str) -> List[str]:
    """The [[blanks]] still in `text`, each once, in order."""
    seen: List[str] = []
    for m in _BLANK.findall(text or ""):
        if m not in seen:
            seen.append(m)
    return seen


def _attachment_path(key: str) -> Optional[str]:
    spec = ATTACHMENTS.get(key)
    return os.path.join(_HERE, spec["path"]) if spec else None


def attachment_info(key: str) -> Optional[Dict[str, Any]]:
    """{key, filename, size_bytes} for a known key whose file is here."""
    path = _attachment_path(key)
    if not path or not os.path.isfile(path):
        return None
    return {"key": key, "filename": ATTACHMENTS[key]["filename"],
            "size_bytes": os.path.getsize(path)}


def attachment_payload(key: str) -> Dict[str, str]:
    """The attachment as Resend takes it: {filename, content (base64),
    content_type}. KeyError for an unknown key, FileNotFoundError when
    the file isn't on this server."""
    if key not in ATTACHMENTS:
        raise KeyError(key)
    spec = ATTACHMENTS[key]
    with open(_attachment_path(key), "rb") as f:
        content = base64.b64encode(f.read()).decode("ascii")
    return {"filename": spec["filename"], "content": content,
            "content_type": spec["content_type"]}


def _founding_sentence() -> str:
    """' The first ten churches keep the founding price ...' while the
    offer is open with a place left; '' once it closes or can't be read,
    so a template never promises an offer that is gone."""
    try:
        import church_founding
        state = church_founding.public_state()
    except Exception as e:  # noqa: BLE001 — unread state promises nothing
        logger.warning("email templates: founding state unreadable: %s", e)
        return ""
    if not state or not state.get("left"):
        return ""
    words = f"The first {_spots_words(state.get('spots'))} churches keep the founding price for as long as they stay"
    ends = church_founding.ends_words() if state.get("ends") else ""
    return f" {words}, and that offer ends {ends}." if ends else f" {words}."


def _spots_words(n: Any) -> str:
    names = {5: "five", 10: "ten", 15: "fifteen", 20: "twenty"}
    try:
        return names.get(int(n), str(int(n)))
    except (TypeError, ValueError):
        return "ten"


SIGN_OFF = "Kevin McCloud\nSolutionist"


def _sample_steps() -> Dict[str, Any]:
    body = f"""Hi [[Pastor's name]],

Here's how to look around Solutionist before you decide. It takes about five minutes to get in, and no card is needed.

1. Open this link: {SAMPLE_URL}
2. Create your account with your email, or sign up with Google. If it asks, check your email and tap the confirm link.
3. Answer a few quick questions about your church.
4. A sample church opens, already set up with made-up people, so you can see how everything works. Nothing you do there is saved or sent.

Here's what to look at first:

- Open People to see the members, then the Follow-up board to see last Sunday's first-time guests and who they've been handed to.
- Ask Chief about the sample church. You get 10 questions, so here are three good ones to start:
  "Who visited for the first time last Sunday, and has anyone followed up?"
  "Draft a welcome text for our first-time guests."
  "What should I know before this Sunday?"
  Chief shows you drafts. In the sample, nothing goes out.

When you're ready, tap "Start your church" at the top and choose the plan for your Sunday size. Your first month is charged that day, and your own church opens fresh, with Chief there to welcome you and walk you through getting set up.{_founding_sentence()}

I'm happy to walk you through it on a call. Just send me a time that works.

{SIGN_OFF}"""
    return {
        "key": "church_sample_steps",
        "name": "How to look around (sample church)",
        "description": "The steps to open a sample church and ask Chief 10 questions. "
                       "Send first, after a call or a text.",
        "subject": "How to look around Solutionist",
        "body": body,
        "attachments": [],
    }


def _closer_look() -> Dict[str, Any]:
    body = f"""Hi [[Pastor's name]],

Here's a closer look at what comes with Solutionist. The attached PDF walks through each part: Sunday planning, guests and follow-up, Chief, kids check-in, giving, groups, the member app, your website, the books, how the move works, and pricing. Each page has a slide and the details behind it.

If you only have a few minutes, start with pages 4, 5 and 7: how a first-time guest becomes part of the church family, what Chief does, and People and Care.

You can also look around a sample church yourself, free and with no card: {SAMPLE_URL}

I'm happy to walk you through it on a call.

{SIGN_OFF}"""
    return {
        "key": "church_closer_look",
        "name": "A closer look (PDF attached)",
        "description": "The 18-page walk-through of everything a church gets, with pricing. "
                       "Send after the first look or a demo.",
        "subject": "A closer look at Solutionist (PDF attached)",
        "body": body,
        "attachments": ["closer_look_pdf"],
    }


_BUILDERS = (_sample_steps, _closer_look)


def templates() -> List[Dict[str, Any]]:
    """Every template, rendered now, its attachments described. An
    attachment whose file is missing on this server is listed with
    missing=True (compose would refuse it) rather than dropped quietly."""
    out = []
    for build in _BUILDERS:
        t = build()
        files = []
        for key in t["attachments"]:
            info = attachment_info(key)
            files.append(info or {"key": key, "filename": ATTACHMENTS.get(key, {}).get("filename", key),
                                  "size_bytes": None, "missing": True})
        t["attachments"] = files
        out.append(t)
    return out
