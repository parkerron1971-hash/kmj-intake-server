"""
meta_retired.py: the old straight-to-Facebook path, retired (2026-12-07).

Until now a business could connect a Facebook Page straight to us
(/connect/meta*, a long-lived Page token in social_accounts) and post
to it through POST /publish or Chief's publish_post. That path went
around every approval the marketing desk keeps: no draft, no yes, no
record of who agreed to what. A church's approvals mean nothing while
a second door posts without asking them.

Every post now goes through the accounts connected in Social Media
(social_connections), the same door the desk, Create, clips, designs
and Chief use. This module keeps the old addresses answering, so an old
app, a stale bookmark or Facebook's own redirect gets a plain sentence
instead of a 404, and it never reads a token or a business id.

RETIRED_WORDS is the one sentence every refusal says, here and in
chief_grow_actions.handle_publish_post and image_studio.publish.
"""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

RETIRED_WORDS = ("Posting straight to a Facebook Page has been retired. "
                 "Connect your accounts in Social Media and post from there.")

# The addresses meta_oauth.py served, kept so a test can walk them.
RETIRED_PATHS = (
    ("GET", "/connect/meta"),
    ("GET", "/connect/meta/start"),
    ("GET", "/connect/meta/callback"),
    ("GET", "/connect/meta/pages"),
    ("GET", "/connect/meta/health"),
    ("DELETE", "/connect/meta/disconnect"),
    ("POST", "/publish"),
)

router = APIRouter(tags=["meta-retired"])


def _gone() -> JSONResponse:
    return JSONResponse(status_code=410, content={"detail": RETIRED_WORDS, "retired": True})


# The methods the old routes had, and no more: GET for the connect
# redirect, its callback, the Pages list and the health check; DELETE for
# disconnect; POST for /publish.
@router.get("/connect/meta", include_in_schema=False)
async def meta_connect_retired():
    return _gone()


@router.api_route("/connect/meta/{rest:path}", methods=["GET", "DELETE"], include_in_schema=False)
async def meta_anything_retired(rest: str = ""):
    return _gone()


@router.post("/publish", include_in_schema=False)
async def meta_publish_retired():
    return _gone()
