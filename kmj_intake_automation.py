# kmj_intake_automation.py
# KMJ Creative Solutions — 24/7 Intake Automation Backend
#
# Handles:
#   1. Netlify form webhook → auto-qualify lead → notify Kevin
#   2. Scheduled follow-up sequences (runs every hour)
#   3. Testimonial requests (30 days post-delivery)
#
# Deploy to: Railway / Render / your existing FastAPI server
#
# Install: pip install fastapi uvicorn anthropic python-dotenv apscheduler httpx

import os
import llm_call
import rate_limit
import json
import httpx
import asyncio
from datetime import datetime, timedelta
from typing import Any, Optional
from fastapi import FastAPI, Request, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from anthropic import Anthropic
from ai_proxy import router as ai_proxy_router
from intake_endpoint import router as intake_router
from nurture_agent import router as nurture_router
from session_agent import router as session_router
from contract_agent import router as contract_router
from payment_agent import router as payment_router
from growth_engine import router as growth_router
from module_agent import router as module_router
from chief_of_staff import router as chief_router
from chief_listening import router as chief_listening_router
from notification_engine import router as notification_router
from whisper_proxy import router as whisper_router
from voice_stream import router as voice_stream_router
from speech_stream import router as speech_stream_router
from public_site import router as public_site_router
from email_sender import router as email_router
# The old straight-to-Facebook path (meta_oauth) is retired; its addresses
# answer 410 with one plain sentence (meta_retired.py, 2026-12-07).
from meta_retired import router as meta_retired_router
from google_oauth import router as google_router
from stripe_proxy import router as stripe_router
from sms_service import router as sms_router
from foundation_router import router as foundation_router
from business_profile_router import router as business_profile_router
from practitioner_profile_router import router as practitioner_profile_router
from brand_engine_router import router as brand_engine_router
from voice_depth_router import router as voice_depth_router
from strategy_router import router as strategy_router
# Access-Enforcement 25a (Fork 25) — locked restricted-module entries (e.g. Giving)
from restricted_modules import router as restricted_router
from workflow_router import router as workflow_router
from growth_objective_router import router as growth_objective_router
from growth_intelligence_router import router as growth_intelligence_router
from module_spec_router import router as module_spec_router
from module_check_router import router as module_check_router
# Phase C.1 — Bookings archetype: customer-facing widget endpoints +
# contact-related-entries surfacing for ContactDetail.
from booking_widget_router import router as booking_widget_router
from contacts_router import router as contacts_router
# Phase C.1.2 — canonical pricing layer
from offerings_router import router as offerings_router
# Phase D.1.1 — availability + slot computation (customer-facing anon)
from availability_router import router as availability_router
# Phase D.2.1 — hosted booking page (practitioner-side config + URL resolver)
from booking_page_router import router as booking_page_router
# Phase VABI v1 — vertical-intelligence read endpoint for the frontend
from vertical_intelligence_router import router as vertical_intelligence_router
# Phase VABI v1.5 — per-business terminology + intelligence overrides
from terminology_overrides_router import router as terminology_overrides_router
from workspace_composer_router import router as workspace_composer_router
# Phase D.4 PR 1 — Stripe Connect OAuth + webhook receiver
from stripe_connect_router import router as stripe_connect_router
# Phase D.4 PR 2 — Charges / Payouts / Customers read proxy
from stripe_data_proxy import router as stripe_data_proxy_router
# Phase D.4 PR 3 — Booking pre-pay + refund endpoints (PR 3a removed
# the PR 3 invoices CRUD; the pre-existing OPERATE → Invoices surface
# is the canonical invoicing system).
from stripe_payments_router import router as stripe_payments_router
# Phase F.2 v1 — Plaid bookkeeping + reconciliation
from plaid_router import router as plaid_router
# Phase C.1.3 — Chief proactive-suggestion lifecycle
from chief_suggestions_router import router as chief_suggestions_router
# Pass 4.0a — Director Agent foundations
from agents.sparse_input_enrichment_router import router as sparse_enrichment_router
# Pass 4.0b — Director Agent: Critique loop
from agents.director_agent.router import router as director_router
# Pass 4.0b.5 — Slot system (image retrieval + management)
from agents.slot_system.router import router as slot_router
# Pass 4.0d PART 1 — Site content overrides (render-time text/color/slot)
from agents.override_system.router import router as override_router
# Pass 4.0d PART 2 — Chief unification (intent classifier + dispatcher)
from agents.chief_executive.router import router as chief_executive_router
# Pass 4.0g — Multi-module composition (Cathedral + Studio Brut + Module Router)
from agents.composer.router import router as composer_router

# Two route families carry a bearer credential as a URL path segment
# (auditor read links, store downloads), so the access log was recording
# working credentials. Installed at IMPORT time rather than under
# __main__: Railway starts uvicorn from the CLI, where __main__ never
# runs but this module is always imported.
from access_log_redaction import install as _install_log_redaction, scrub_sentry_event
_install_log_redaction()

# Arc 29 — error tracking. Env-gated: no-op until SENTRY_DSN is set on
# Railway, then every unhandled exception + slow request is captured.
# Optional dependency (sentry-sdk in requirements); import guarded so a
# missing package never blocks boot.
if os.environ.get("SENTRY_DSN"):
    try:
        import sentry_sdk
        sentry_sdk.init(
            dsn=os.environ["SENTRY_DSN"],
            traces_sample_rate=float(os.environ.get("SENTRY_TRACES_RATE", "0.0")),
            environment=os.environ.get("RAILWAY_ENVIRONMENT", "production"),
            send_default_pii=False,  # never ship customer PII to Sentry
            # send_default_pii=False withholds headers and cookies but NOT
            # the request URL, and for those two routes the URL is the
            # credential. Without this, switching error tracking on would
            # ship live audit links to a third party.
            before_send=scrub_sentry_event,
            before_send_transaction=scrub_sentry_event,
        )
        print("   Sentry error tracking: ON")
    except Exception as _e:
        print(f"   [warn] Sentry init failed: {_e}")

# FastAPI serves /docs, /redoc and /openapi.json by default, and nothing
# here ever turned them off — so the most complete, machine-readable map
# of this platform (every path, parameter and response shape across ~650
# routes) was published unauthenticated to anyone who asked. It was also,
# by some distance, the most agent-legible artifact we had, which is the
# part worth sitting with: an interface for machines shipped by accident
# rather than by design.
#
# Off by default now; ENABLE_API_DOCS=1 restores them for local work.
# When there IS a public API it should be a deliberate, versioned
# document describing the routes we mean to support — not a mirror of
# every internal handler that happens to exist.
def api_docs_enabled() -> bool:
    """Exactly "1" opts in. A separate function so the rule can be tested
    without reimporting this module — reloading it re-registers ~100
    routers and 20 scheduler jobs, which is a heavy and side-effecting
    way to check a string comparison."""
    return (os.environ.get("ENABLE_API_DOCS") or "").strip() == "1"


_docs = api_docs_enabled()
app = FastAPI(
    title="KMJ Intake Automation",
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)
# CORS — env-driven. Default stays "*" DELIBERATELY: auth is bearer-token
# (no cookies → no CSRF surface) and the public embeds (booking widget,
# intake forms) are fetched from arbitrary practitioner-site origins, so a
# hard allowlist would break them. To restrict the app-facing API anyway,
# set CORS_ALLOWED_ORIGINS to a comma-separated origin list on Railway —
# but keep in mind that also fences the public embeds.
_cors_origins = [
    o.strip() for o in os.environ.get("CORS_ALLOWED_ORIGINS", "*").split(",") if o.strip()
] or ["*"]
# The sample church's write guard (sample_church_guard.py, BE-3): a write
# that names a sample church is answered 409 sample_church before any route
# runs. Added BEFORE CORSMiddleware so it sits INSIDE it: the 409 carries
# the CORS headers the app needs to read it, and a preflight never reaches
# it. Pure ASGI; it never wraps a response it lets through.
from sample_church_guard import SampleChurchGuard
app.add_middleware(SampleChurchGuard)
# Is this request from the Android app (android_app.py)? Its WebView's user
# agent carries SolutionistAndroid/; Chief then never sells our plans or
# add-ons in its replies (Google Play's payments policy). Pure ASGI: it only
# sets a ContextVar for the request and clears it after, so where it sits
# in the stack doesn't matter; every route and the tasks they start see it.
from android_app import AndroidAppMarker
app.add_middleware(AndroidAppMarker)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=False,  # bearer tokens only — never cookie auth
    # Response headers the app reads cross-origin. X-TTS-Cache says a phrase
    # came from the speech proxy's memory (the call counts those hits).
    expose_headers=["X-TTS-Cache"],
)
# Compression (2026-08-02, performance pass). Composed sites are single
# documents with CSS + JS + JSON-LD inlined — routinely 100-250KB, and
# every byte was shipping uncompressed to every visitor on every view
# (the serve path is deliberately no-store, so nothing amortized it).
# HTML/CSS/JS compress ~6-8x. minimum_size skips payloads where the
# gzip header would cost more than it saves.
from fastapi.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=1024)
# Chief's chat stream must NOT ride through gzip — Starlette compresses
# a streaming body through one zlib stream that only drains on close,
# so every SSE delta arrived in a single burst at turn end (measured
# live, 2026-08-25). Added AFTER GZipMiddleware so it sits OUTSIDE it
# and strips Accept-Encoding before gzip decides. See sse_middleware.py.
from sse_middleware import NoGzipForStreams
app.add_middleware(NoGzipForStreams)
# The member app's stopwatch (member_stopwatch.py): a Server-Timing header
# and one log line on every /my request. Outside gzip, so the time includes
# compressing the page; inside the custom-domain cache rule, which stays
# outermost.
from member_stopwatch import MemberStopwatch
app.add_middleware(MemberStopwatch)
# A custom domain's pages are never stored by Cloudflare: the SaaS Worker
# fetches the Railway URL, so every custom domain shared one cache entry per
# path (churchsavvy.app's home showed on lovecityc.com, 2026-10-25). See
# custom_domain_cache.py. Outermost, so it sees the final headers.
from custom_domain_cache import NoSharedCacheForCustomDomains
app.add_middleware(NoSharedCacheForCustomDomains)
# Guarantee CORS headers on ALL error responses (500/404/422/unhandled) — an
# unhandled exception escapes CORSMiddleware otherwise, masking every error as
# a browser CORS block. See cors_error_handlers.py.
import cors_error_handlers
cors_error_handlers.install(app)
app.include_router(ai_proxy_router)
# Watchdog arc (2026-07-11) — client-error intake + error ring buffer.
try:
    from platform_watchdog import telemetry_router, attach_error_buffer
    app.include_router(telemetry_router)
    attach_error_buffer()
except Exception as _e:
    print(f"   [warn] telemetry router not mounted: {_e}")
app.include_router(intake_router)
# First-party anonymous site analytics (POST /api/track is public;
# GET /admin/traffic is platform-owner only). See site_analytics.py.
try:
    from site_analytics import router as site_analytics_router
    app.include_router(site_analytics_router)
except Exception as _e:  # never block boot on an analytics import
    logging.getLogger(__name__).warning(f"site_analytics not loaded: {_e}")
# The agent-facing MCP surface (Stage 1, 2026-07-28): read-only, and
# owner-only until Build 3's scoped tokens land. POST /mcp speaks JSON-RPC
# 2.0; the tool list is DERIVED from action_registry.may_expose_to_agent,
# so it cannot drift from the classification. Kill switch: MCP_ENABLED=off.
# Mounted inside a try/except like the analytics router above — an
# experimental surface must never be able to stop the service booting.
try:
    from mcp_server import router as mcp_router
    app.include_router(mcp_router)
except Exception as _e:
    logging.getLogger(__name__).warning(f"mcp_server not loaded: {_e}")
# OAuth 2.1 in front of that surface (2026-07-29). Exists so the connector
# can be added on claude.ai — which is the ONLY way a phone can reach it,
# since iOS/Android cannot run a local MCP server. Serves /.well-known
# discovery, RFC 7591 registration, a consent screen, and /oauth/token.
# The access token it issues is an ordinary mcp_tokens credential, so
# mcp_server's auth path is unchanged and revocation still works from
# Mission Control. Same try/except: an auth surface that fails to import
# must not stop the service booting.
try:
    from mcp_oauth import router as mcp_oauth_router
    app.include_router(mcp_oauth_router)
except Exception as _e:
    logging.getLogger(__name__).warning(f"mcp_oauth not loaded: {_e}")
app.include_router(nurture_router)
app.include_router(session_router)
app.include_router(contract_router)
app.include_router(payment_router)
app.include_router(growth_router)
app.include_router(module_router)
app.include_router(chief_router)
app.include_router(chief_listening_router)
from chief_jobs import router as chief_jobs_router  # Feature 2 — queued desk jobs
app.include_router(chief_jobs_router)
from chief_errands import router as chief_errands_router
app.include_router(chief_errands_router)
from card_connections import router as card_connections_router
app.include_router(card_connections_router)
from link_wallet import router as link_wallet_router
app.include_router(link_wallet_router)
import lane_purchases  # Register purchase routes before mounting the shared Lane router.
from lane_wallet import router as lane_wallet_router
app.include_router(lane_wallet_router)
from agentcard_wallet import router as agentcard_wallet_router
app.include_router(agentcard_wallet_router)
from connected_ai import router as connected_ai_router
app.include_router(connected_ai_router)
# The standing agent's switch (2026-09-04): GET/POST /agents/chief/agent.
from chief_agent import router as chief_agent_router
app.include_router(chief_agent_router)
# Assignments (2026-09-04): the outcomes the standing agent works over days.
from chief_assignments import router as chief_assignments_router
app.include_router(chief_assignments_router)
from chief_responsibilities import router as chief_responsibilities_router
app.include_router(chief_responsibilities_router)
# Cases (2026-10-05): problems Chief diagnosed, with a forecast it checks.
from chief_cases import router as chief_cases_router
app.include_router(chief_cases_router)
from agent_coordination import router as agent_coordination_router
app.include_router(agent_coordination_router)
# Outcomes (2026-09-04): what came of Chief's moves, per business.
from outcome_ledger import router as outcome_ledger_router
app.include_router(outcome_ledger_router)
# Chief's week (2026-09-04): the report the Home card and Monday read.
from chief_week import router as chief_week_router
# Standing permissions (2026-09-04): what Chief may send on its own.
from standing_permissions import router as standing_router
app.include_router(standing_router)
app.include_router(chief_week_router)
app.include_router(notification_router)
app.include_router(whisper_router)
app.include_router(voice_stream_router)
app.include_router(speech_stream_router)
app.include_router(email_router)
app.include_router(meta_retired_router)
app.include_router(google_router)
app.include_router(stripe_router)
app.include_router(sms_router)
# Twilio SMS rail (2026-07-04) — outbound send + signed inbound webhook.
# Coexists with the Telnyx sms_service until routing picks a lane.
from twilio_sms import router as twilio_sms_router
app.include_router(twilio_sms_router)
# SMS routing brain (Kevin's one-number architecture): binding-first
# routing, practitioner keywords, opt-out ledger, scoped broadcast.
from sms_routing import router as sms_routing_router
from consent_router import router as consent_router
app.include_router(sms_routing_router)
app.include_router(consent_router)
# Dedicated numbers (2026-09-02): a practitioner's own line, bought on
# the platform account, attached to the one Messaging Service.
from sms_numbers_router import router as sms_numbers_router
app.include_router(sms_numbers_router)
# The Text room's people pieces (2026-10-30): save a guest (and a church's
# welcome follow-up), the prayer list, saved replies.
from text_room import router as text_room_router
app.include_router(text_room_router)
# The Texts list and its badge (/sms/list, /sms/unread; church_texts_reach.py): what each login's texts are,
# through the server, so Worship & media see their volunteers' conversations (M-23 step 3, group 2).
from church_texts_reach import router as church_texts_reach_router
app.include_router(church_texts_reach_router)

# A business connects its social accounts through Post for Me (part 1 of
# practitioner posting; pilot until the Booked / Boss plans are on sale).
from social_connect_router import router as social_connect_router
app.include_router(social_connect_router)
from square_connect_router import router as square_connect_router
app.include_router(square_connect_router)
# Part 2: post to those accounts (the click is the approval).
from social_publish_router import router as social_publish_router
app.include_router(social_publish_router)
app.include_router(brand_engine_router)
app.include_router(voice_depth_router)
# THE OBSERVATORY — research a card (docs/STRATEGY_ROOM.md phase 3c)
app.include_router(strategy_router)
app.include_router(restricted_router)
app.include_router(workflow_router)
app.include_router(growth_objective_router)
# The Light Table (2026-11-09): the Studio's brief -> the Director's flyer.
# Registered BEFORE image_studio: its GET /ai/images/{business_id}/{image_id}
# would otherwise catch GET /ai/images/studio/{business_id} and refuse
# "studio" as a business id (422), so the app never opened the Light Table.
from studio_light_table import router as studio_light_table_router
app.include_router(studio_light_table_router)
from image_studio import router as image_studio_router
app.include_router(image_studio_router)
app.include_router(growth_intelligence_router)
from academy_live_router import router as academy_live_router
app.include_router(academy_live_router)
from academy_slides_router import router as academy_slides_router
app.include_router(academy_slides_router)
# Sunday screens (ChurchSavvy step 2): the church song library, words in
# any form, a church's own Proclaim files, and Scripture on the spot.
# WORSHIP_SONGS=off|owner|on (default owner) until a Thursday release.
from worship_router import router as worship_router
app.include_router(worship_router)
from worship_show_router import router as worship_show_router
app.include_router(worship_show_router)
# A Sunday the pastor opens for live changes, and whose each plan item is (M-7).
from sunday_live import router as sunday_live_router
app.include_router(sunday_live_router)
from worship_media_router import router as worship_media_router
app.include_router(worship_media_router)
# The announcements board: made once, shown where they belong, gone when over.
from worship_announce_router import router as worship_announce_router
app.include_router(worship_announce_router)
# Ministries send their own announcements by a link (round 5, board 20).
from worship_ministries import router as worship_ministries_router
app.include_router(worship_ministries_router)
# "Bring in from the calendar" onto the announcements board (round 5, board 18).
from worship_announce_import import router as worship_announce_import_router
app.include_router(worship_announce_import_router)
# Who does what in a church's ChurchSavvy: planner, worship leader, booth, admin.
from worship_team import router as worship_team_router
app.include_router(worship_team_router)
# The one Sunday hub (M-7): who holds which Sunday role, "This Sunday" or
# "Next service". SUNDAY_HUB=off|owner|on (default off) until the one launch.
from sunday_hub import router as sunday_hub_router
app.include_router(sunday_hub_router)
from sunday_summary import router as sunday_summary_router
app.include_router(sunday_summary_router)
# The map: every part of a church's system in one area, and who reaches it.
from church_areas import router as church_areas_router
app.include_router(church_areas_router)
# Church mail in the Email room (Kevin, 2026-11-13: "this is good build it").
from church_mail_room import router as church_mail_room_router
app.include_router(church_mail_room_router)
from church_keys import router as church_keys_router
app.include_router(church_keys_router)
# What each office login does, one duty at a time (2026-11-01; CHURCH_DUTIES
# off | owner | on).
from church_duties import router as church_duties_router
app.include_router(church_duties_router)
from church_covenant import router as church_covenant_router
app.include_router(church_covenant_router)
# The Giving door's office pages: recurring gifts, pledges and campaigns
# (2026-10-27; CHURCH_PLEDGES off | owner | on).
from church_pledges import router as church_pledges_router
app.include_router(church_pledges_router)
# Rooms & spaces, with Rentals: booking the building (2026-10-27).
from church_spaces import router as church_spaces_router
app.include_router(church_spaces_router)
# Serving hours and background checks, the Sunday door (2026-10-27;
# CHURCH_SERVING off | owner | on).
from church_serving import router as church_serving_router
app.include_router(church_serving_router)
# Help requests (benevolence): a fund, a limit, a keeper's yes, a record
# (2026-10-27; CHURCH_HELP off | owner | on).
from church_help import router as church_help_router
app.include_router(church_help_router)
# Check requests: money going out, a receipt, a limit and a keeper's yes
# (2026-10-27; CHURCH_CHECKS off | owner | on).
from church_checks import router as church_checks_router
app.include_router(church_checks_router)
# The Move-in room: what a new church hands in, and the platform owner's look at it.
from church_move_in import router as church_move_in_router, platform_router as church_move_in_platform_router
app.include_router(church_move_in_router)
app.include_router(church_move_in_platform_router)
# The church register: baptisms, dedications, weddings, funerals and
# membership, with certificates (2026-10-27; CHURCH_REGISTER off | owner | on).
from church_register import router as church_register_router
app.include_router(church_register_router)
# Board & minutes: boards, meetings, attendance and quorum, minutes, the
# decisions log (2026-10-27; CHURCH_BOARD off | owner | on).
from church_board import router as church_board_router
app.include_router(church_board_router)
# Church documents: the bylaws, policies, agreements and board papers, each
# with who sees it, its versions and who has read it (2026-12-05, M-17;
# CHURCH_DOCUMENTS off | owner | on).
from church_documents import router as church_documents_router
app.include_router(church_documents_router)
# Reach, redesigned (M-18 step 3): the one switch, REACH_SOCIAL, and the
# app's question "is the new Reach on here?" (reach_social.py).
from reach_social import router as reach_social_router
app.include_router(reach_social_router)
# A minister's housing allowance: the designation, allowance paid, housing
# costs and the year-end figures, the owner's alone (2026-10-30;
# HOUSING_ALLOWANCE off | owner | on).
from housing_allowance import router as housing_allowance_router
app.include_router(housing_allowance_router)
from funds import router as funds_router
app.include_router(funds_router)
from bank_statements import router as bank_statements_router
app.include_router(bank_statements_router)
from giving_deposits import router as giving_deposits_router
app.include_router(giving_deposits_router)
from expense_categories import router as expense_categories_router
app.include_router(expense_categories_router)
# The Reports pack: the year's numbers a church is asked for, from tables the
# app already keeps (2026-10-27; CHURCH_REPORTS off | owner | on).
from church_reports import router as church_reports_router
app.include_router(church_reports_router)
# The monthly report: the Executive Pastor gathers the month from the admin
# lanes, with nothing about money, and sends it to the pastor (2026-11-02;
# CHURCH_MONTHLY_REPORT off | owner | on).
from church_monthly_report import router as church_monthly_report_router
app.include_router(church_monthly_report_router)
# The Monday leaders note: this week, what's needed and one win, emailed to
# the All group leaders room once a week (2026-10-27; CHURCH_LEADERS_NOTE
# off | owner | on).
from church_leaders_note import router as church_leaders_note_router
app.include_router(church_leaders_note_router)
# My week: a church login's first page (Who sees what, 2026-10-26).
from church_my_week import router as church_my_week_router
app.include_router(church_my_week_router)
# The Executive Pastor's team page (/church/my-week/team): each Manager login's
# week in counts, for whoever is over the lanes (2026-11-02; CHURCH_TEAM_ROLLUP).
from church_team_week import router as church_team_week_router
app.include_router(church_team_week_router)
from church_guide_answers import router as church_guide_answers_router  # the guided questions' answers (M-15)
app.include_router(church_guide_answers_router)
from church_languages import router as church_languages_router  # bilingual churches, switched off (M-15 PR 8)
app.include_router(church_languages_router)
from church_help_center import router as church_help_center_router  # the Help Center reads the guidebook (M-15)
app.include_router(church_help_center_router)
from church_role_courses import router as church_role_courses_router  # a course from each role's playbook (M-15)
app.include_router(church_role_courses_router)
# Church assignments (/church/assignments*, /church/duty-days): whoever is over
# people starts them, hands them work and sees it move; each login picks the
# days its weekly jobs fall on (2026-11-12; CHURCH_ASSIGNMENTS off | owner | on).
from church_assignments import router as church_assignments_router
app.include_router(church_assignments_router)
from church_handovers import router as church_handovers_router
app.include_router(church_handovers_router)
# The leaders schedule (/church/schedule/*): who is on it, asking to be away,
# and the yes (2026-11-18; CHURCH_SCHEDULE off | owner | on, owner when unset;
# 404 until supabase/APPLY-2026-11-19-church-schedule.sql is applied).
from church_schedule import router as church_schedule_router
app.include_router(church_schedule_router)
# Step 2, the limit on how many can be away at once (/church/schedule/limits,
# days, protected-days, volunteers; church_schedule_limits.py). The same
# switch; 404 until supabase/APPLY-2026-11-20-church-schedule-limits.sql too.
from church_schedule_limits import router as church_schedule_limits_router
app.include_router(church_schedule_limits_router)
# Things that repeat (/church/schedule/commitments; church_schedule_repeats.py,
# S1-7): "I work every other Saturday", said once. The same switch; step 1's
# tables (church_away_commitments is in that file).
from church_schedule_repeats import router as church_schedule_repeats_router
app.include_router(church_schedule_repeats_router)
# A login's own timed events, for the calendar and Church Home (own_events.py; GET /own-events/mine, its own rows
# only, 404 while OWN_EVENTS is off there). BEFORE public_site_router.
from own_events import router as own_events_router
app.include_router(own_events_router)
# Someone over teachers runs the church's classes as the owner does (academy_lead.py; /academy-lead/{business_id}/...;
# M-21 step 2; 404 where CLASS_LEADS is off). BEFORE public_site_router.
from academy_lead import router as academy_lead_router
app.include_router(academy_lead_router)
# A grant's budget lines (/grant-budget/{business_id}/...; grant_budget_router.py): the grant page's reads and
# writes, through the server's money wall instead of the login's own token (M-23 step 3). BEFORE public_site_router.
from grant_budget_router import router as grant_budget_router
app.include_router(grant_budget_router)
# The week (/church/week, /church/week/status; church_week.py): every
# department's volunteers for one week, with hours, read only, for whoever
# keeps Who serves when (2026-11-19; CHURCH_WEEK off | owner | on, owner when unset).
from church_week import router as church_week_router
app.include_router(church_week_router)
from church_job_descriptions import router as church_job_descriptions_router
app.include_router(church_job_descriptions_router)
# One sheet per person (church_sheet.py): a login's job, areas, duties and what
# Chief knows, read and set in one place, and the church's own jobs. AFTER the
# job descriptions' router: its fixed /church/jobs/person, /whose and /draft
# must match before this one's /church/jobs/{key}.
from church_sheet import router as church_sheet_router
app.include_router(church_sheet_router)
# The standard start (church_structure.py): a church's structure draft, from
# Chief's five questions or the planning course. A proposal to review; it
# grants nothing.
from church_structure import router as church_structure_router
app.include_router(church_structure_router)
# Giving as its own tick (church_money_ticks.py): the requests waiting for
# the owner, and marking alerts read. CHURCH_MONEY_TICKS=off (the default)
# answers 404 on the requests and changes nothing anywhere.
from church_money_ticks import router as church_money_ticks_router
app.include_router(church_money_ticks_router)
# Sermons from ChurchSavvy, for the team's Media part (no seat needed).
from worship_sermons import router as worship_sermons_router
app.include_router(worship_sermons_router)
# A cover for a series, a picture for a sermon (mission M-13): /sermons/{business_id}/pictures and the
# three writes, for a signed-in login. SERMON_PICTURES=off|owner|on (default owner). BEFORE
# public_site_router, whose /sermons pages are served by host, never under a business id.
from sermon_pictures import router as sermon_pictures_router
app.include_router(sermon_pictures_router)
# ChurchSavvy Planning: Sunday teams and who serves when.
# SUNDAY_PLANNING=off|owner|on (default owner) until Kevin turns it on.
from sunday_planning import router as sunday_planning_router
app.include_router(sunday_planning_router)
# An event's volunteers (/church/event-volunteers/*; event_volunteers.py,
# docs/EVENT_VOLUNTEERS.md): an event in Services & Events asks the serving
# teams for its own numbers, and whoever schedules them says yes on Who serves
# when. EVENT_VOLUNTEERS=off|owner|on (default owner). BEFORE public_site_router.
from event_volunteers import router as event_volunteers_router
app.include_router(event_volunteers_router)
# An event's sign-up link (/church/event-links/*, POST /public/event-link;
# the page itself is public_site's /e/<code>; event_signup_links.py,
# docs/EVENT_SIGNUP_LINKS.md). EVENT_SIGNUP_LINKS=off|owner|on (default on).
# BEFORE public_site_router.
from event_signup_links import router as event_signup_links_router
app.include_router(event_signup_links_router)
# Its order of service: when each item starts, and a note for each team.
from sunday_order import router as sunday_order_router
app.include_router(sunday_order_router)
# Answering an ask from its email, with no sign-in: Yes, Can't, their Sunday,
# "Stop these emails" (the link names one church and one person).
from serve_links import router as serve_links_router
app.include_router(serve_links_router)
# What a church on ChurchSavvy alone has paid for: its plan, and changing it.
# CHURCHSAVVY_BILLING=off|owner|on (default off) until Kevin opens it.
from churchsavvy_billing import router as churchsavvy_billing_router
app.include_router(churchsavvy_billing_router)
# Joining a free class from its public page (POST <class page>/join).
from academy_join import router as academy_join_router
app.include_router(academy_join_router)
# A class on the student's own calendar (GET /academy-calendar/<class link>.ics).
from academy_calendar import router as academy_calendar_router
app.include_router(academy_calendar_router)
from academy_work import router as academy_work_router
app.include_router(academy_work_router)
# The teacher hears when a student turns work in (academy_tell_teacher.py).
from academy_tell_teacher import router as academy_tell_teacher_router
app.include_router(academy_tell_teacher_router)
app.include_router(module_spec_router)
app.include_router(module_check_router)
# Phase C.1 — Bookings archetype
app.include_router(booking_widget_router)
app.include_router(contacts_router)
app.include_router(offerings_router)
# Phase D.1.1 — availability + slot computation (customer-facing anon)
app.include_router(availability_router)
# The practitioner's other calendar (private iCal feed) → busy times that
# block slots. Owner-gated; /availability/{biz}/calendar-feeds + busy-blocks.
from calendar_feeds_router import router as calendar_feeds_router
app.include_router(calendar_feeds_router)
import booking_series; app.include_router(booking_series.router)  # weekly series (operator-side, authed) — one line by design
# Phase D.2.1 — hosted booking page (practitioner-side config + URL resolver).
# Registered BEFORE public_site_router so its /booking-page/... routes
# match before the public_site `/{path:path}` catch-all.
app.include_router(booking_page_router)
# ChurchSavvy's own website: its logo files (/churchsavvy-assets/...) and the
# pages before churchsavvy.app is ours (/churchsavvy/site/...). BEFORE
# public_site_router; churchsavvy.app itself is answered by public_site's
# host rule (churchsavvy_site.respond).
from churchsavvy_site import router as churchsavvy_site_router
app.include_router(churchsavvy_site_router)
# Online giving (ministry/nonprofit) — owner config (/giving/...) + the
# anonymous checkout (/public/giving/...). Same discipline: BEFORE
# public_site_router so nothing falls into the subdomain catch-all.
from giving_router import router as giving_router
app.include_router(giving_router)
# Giving recorded by service (/giving/{id}/services, /counts, ...): the
# schedule, each service day's count, online gifts placed in it.
from giving_services import router as giving_services_router
app.include_router(giving_services_router)
# The paper count sheet and its photo, read into a draft (giving_sheets.py).
from giving_sheets import router as giving_sheets_router
app.include_router(giving_sheets_router)
# Year-end giving statements by email (finance seats, explicit confirm).
from giving_statement_mail import router as giving_statement_mail_router
app.include_router(giving_statement_mail_router)
# Public event RSVP (event_roster modules) — owner config
# (/events-public/...) + the anonymous signup (/public/events/...).
# Same discipline: BEFORE public_site_router so nothing falls into the
# subdomain catch-all.
from events_rsvp_router import router as events_rsvp_router
app.include_router(events_rsvp_router)
# Paid sign-ups for church events, with a waitlist (2026-10-27;
# CHURCH_PAID_SIGNUPS off | owner | on): the office routes, the public
# page's sign-up, offer and receipt, and the member app's form.
from church_event_signups import router as church_event_signups_router
app.include_router(church_event_signups_router)
# A member's own page at <church site>/my — the POSTs (/my/code, /my/verify,
# …) and the owner switch (/member-portal/...). BEFORE public_site_router.
from member_portal import router as member_portal_router
app.include_router(member_portal_router)
# The phone's page timing (POST /my/timing, member_stopwatch.py).
from member_stopwatch import router as member_stopwatch_router
app.include_router(member_stopwatch_router)
from member_portal_church import router as member_portal_church_router
app.include_router(member_portal_church_router)
# The member directory (member_directory.py): a member's own yes and what
# shows (POST /my/directory/me; GET /my/directory is member_portal.serve's),
# and the office's switch, list and take-out (/member-portal/{biz}/directory).
from member_directory import router as member_directory_router
app.include_router(member_directory_router)
# Ask the church (member_asks.py): a member's room, help, visit, life event
# and pledge asks, and the office's choices. Before the site catch-all.
from member_asks import router as member_asks_router
app.include_router(member_asks_router)
# I'm new here (member_im_new.py): POST /my/new (GET is member_portal.serve's),
# behind MEMBER_LUMEN and MEMBER_IM_NEW. Before the site catch-all.
from member_im_new import router as member_im_new_router
app.include_router(member_im_new_router)
# Church threads (church_threads.py, CHURCH_THREADS off | owner | on): the
# office's side of From your church (/church-threads/...), and the member's
# message to the office (POST /my/inbox/church/send; the pages are
# member_portal.serve's). Before the site catch-all.
from church_threads import router as church_threads_router
app.include_router(church_threads_router)
from member_portal_threads import router as member_portal_threads_router
app.include_router(member_portal_threads_router)
# A group's own page in the member app: its Board, who's in it, asking to
# join (GET /my/groups/<id> is member_portal.serve's).
from member_portal_groups import router as member_portal_groups_router
app.include_router(member_portal_groups_router)
# The church's news in the member app: reactions and comments (GET /my/news
# is member_portal.serve's).
from member_portal_news import router as member_portal_news_router
app.include_router(member_portal_news_router)
# Celebrations in the member app: Home's question, Me's choices, a couple's yes.
from member_portal_celebrations import router as member_portal_celebrations_router
app.include_router(member_portal_celebrations_router)
# The office's celebrations: this week's, milestones, Sunday's post, stopping.
from celebrations import router as celebrations_router
app.include_router(celebrations_router)
# Share good news: a member sends it (GET /my/news/share is member_portal.serve's).
from member_portal_share import router as member_portal_share_router
# My serving in the member app (ChurchSavvy Planning): answer an ask, a sub, away days.
from member_portal_serving import router as member_portal_serving_router
app.include_router(member_portal_serving_router)
# Get paid back, under Serve: a volunteer's receipt (GET /my/paid-back is member_portal.serve's).
from member_portal_checks import router as member_portal_checks_router
app.include_router(member_portal_checks_router)
from member_portal_board import router as member_portal_board_router
app.include_router(member_portal_board_router)
app.include_router(member_portal_share_router)
# Posting to News from a phone, and Sign me up from a post (GET /my/news/write
# is member_portal.serve's).
from member_portal_write import router as member_portal_write_router
app.include_router(member_portal_write_router)
# Classes in the church member app: one-tap join (GET /my/classes is member_portal.serve's).
from member_portal_classes import router as member_classes_router
app.include_router(member_classes_router)
# The Lead tab's actions (member_portal_lead.py): a leader answers an
# invitation, logs a conversation, marks a step, hands someone back.
from member_portal_lead import router as member_portal_lead_router
app.include_router(member_portal_lead_router)
# A member-app leader's role and their team's guided questions (member_portal_playbook, M-15).
from member_portal_playbook import router as member_portal_playbook_router
app.include_router(member_portal_playbook_router)
# The church's documents in the members app: the tick (member_portal_documents, M-17).
from member_portal_documents import router as member_portal_documents_router
app.include_router(member_portal_documents_router)
# A Sunday team's leader schedules their team (Lead → Sundays; ChurchSavvy Planning).
from member_portal_leading import router as member_portal_leading_router
app.include_router(member_portal_leading_router)
# A leader's assignments on the Lead tab (member_portal_assign.py): done,
# stuck, send up, give, start, and Got it on what the office sent.
from member_portal_assign import router as member_portal_assign_router
app.include_router(member_portal_assign_router)
# Dates on the Lead tab (member_portal_dates.py): someone on the leaders
# schedule asks for time off, says "I can't make it", takes one back, and
# says yes or not this one to what went to them. BEFORE public_site_router.
from member_portal_dates import router as member_portal_dates_router
app.include_router(member_portal_dates_router)
# The Safety room on a pastoral leader's Lead tab (member_portal_safety.py):
# safety officers picked from the church's Pastors and Elders.
from member_portal_safety import router as member_portal_safety_router
app.include_router(member_portal_safety_router)
# Sunday check-in (member_portal_checkin.py): POST /my/here, a member
# counts their family "at church" or "watching online". BEFORE public_site.
from member_portal_checkin import router as member_portal_checkin_router
app.include_router(member_portal_checkin_router)
# Members' profile photos (member_photos.py): POST /my/photo and the
# staff view. BEFORE public_site_router.
from member_photos import router as member_photos_router
app.include_router(member_photos_router)
# The member warning (member_warning.py, 2026-11-27): a church's own "the pastor
# will never ask you for gift cards" note and its Give-page line. Off by default.
# BEFORE public_site_router.
from member_warning import router as member_warning_router
app.include_router(member_warning_router)

# What's New from the database (platform_updates.py, 2026-11-27): the weekly
# card and the Updates list for each login, seen-state per login, and the
# platform owner's queue. Tables: supabase/APPLY-2026-11-27-whats-new.sql.
from platform_updates import router as platform_updates_router
app.include_router(platform_updates_router)
# A member's Look in the new look (member_lumen_look.py): POST /my/look,
# Light, Dark or Same as my phone. BEFORE public_site_router.
from member_lumen_look import router as member_lumen_look_router
app.include_router(member_lumen_look_router)
# Watch in the new look (member_lumen_watch.py): POST /my/sermons/progress
# and /my/sermons/save (where a member is in a message, and Save), and the
# church's weekly service for the calendar (GET /my/sermons/live.ics, public).
# BEFORE public_site_router.
from member_lumen_watch import router as member_lumen_watch_router
app.include_router(member_lumen_watch_router)
# A message's own video picture in the new look (member_yt_pictures.py):
# GET /my/yt/<id>.jpg, fetched by the server from YouTube's picture host,
# signed, kept. Before the site catch-all.
from member_yt_pictures import router as member_yt_pictures_router
app.include_router(member_yt_pictures_router)
# The app's own pictures (member_app_pictures.py): POST /my/pictures, for
# the owner (from a preview) and the people the owner named. BEFORE
# public_site_router.
from member_app_pictures import router as member_app_pictures_router
app.include_router(member_app_pictures_router)
# The same pictures from the office (member_pictures_office.py): Settings →
# Member page → Pictures, GET/POST /member-portal/{biz}/pictures, for the
# same people, through the same save.
from member_pictures_office import router as member_pictures_office_router
app.include_router(member_pictures_office_router)
# Meet the pastor (member_pastor.py): POST /my/pastor/note, the pastor's
# welcome note, for the same people as the pictures. BEFORE public_site_router.
from member_pastor import router as member_pastor_router
app.include_router(member_pastor_router)
# Members post (member_posts.py): POST /my/post (in their own groups, or to
# the whole church through a pastor), /my/post/remove, /my/post/switch.
# BEFORE public_site_router.
from member_posts import router as member_posts_router
app.include_router(member_posts_router)
# A pastor's or a leader's own moment (member_moments: /my/moment, its marks
# and taking it down; the composer is member_portal's GET /my/moment/new).
from member_moments import router as member_moments_router
app.include_router(member_moments_router)
# Share in the new look (member_lumen_share.py): the sheet's script
# (GET /my/share.<hash>.js) and a story picture of the church's own content
# (GET /my/story/<kind>/<id>.png). BEFORE public_site_router.
from member_lumen_share import router as member_lumen_share_router
app.include_router(member_lumen_share_router)
# A member's own highlights, notes and bookmarks in the Bible
# (member_bible_marks.py): POST /my/bible/mark. BEFORE public_site_router.
from member_bible_marks import router as member_bible_marks_router
app.include_router(member_bible_marks_router)
# Plans & devotionals (member_portal_devotionals.py): a member starts a plan,
# keeps their devotional day, and Listens to it (devotional_voice.py).
# BEFORE public_site_router. The church writes them in Solutionist
# (devotionals.py, /church/devotionals).
from member_portal_devotionals import router as member_portal_devotionals_router
app.include_router(member_portal_devotionals_router)
from devotional_voice import router as devotional_voice_router
app.include_router(devotional_voice_router)
# Read a plan with your group, and a reminder at your hour (member_plan_prefs.py).
from member_plan_prefs import router as member_plan_prefs_router
app.include_router(member_plan_prefs_router)
from devotionals import router as devotionals_router
app.include_router(devotionals_router)
# The devotional a day at a time, before sign-in (devotional_daily.py):
# /daily on the church's own address and its text sign-up. BEFORE
# public_site_router; it answers only on a church's address.
from devotional_daily import router as devotional_daily_router
app.include_router(devotional_daily_router)
# New here (new_here.py): a guest texts the church's word; the card and the
# office's room. The card's pages are served by public_site after a
# church's own pages; this router holds the card's POST and /new-here/*.
from new_here import router as new_here_router
app.include_router(new_here_router)
# The church's guest card (guest_card.py): which card a guest lands on when
# they scan the bulletin's "New here?" code; the first-time guests' choice.
from guest_card import router as guest_card_router
app.include_router(guest_card_router)
# The Guests room (church_guests.py): People › Guests, This week and the
# Scorecard. Read-only; behind GUEST_PATH (guest_path.switched_on).
from church_guests import router as church_guests_router
app.include_router(church_guests_router)
# Chief's call brief for one guest (guest_brief.py, the Welcome Path step 3):
# GET /church/guests/{biz}/brief/{follow_up_id}; behind GUEST_PATH.
from guest_brief import router as guest_brief_router
app.include_router(guest_brief_router)
# A church's own texting hours, quiet hours and alert limit (texting_hours.py).
from texting_hours import router as texting_hours_router
app.include_router(texting_hours_router)
# Church, Youth and Kids spaces (member_spaces.py): leaders' posts and the
# office's leader approvals. BEFORE public_site_router.
from member_spaces import router as member_spaces_router
app.include_router(member_spaces_router)
# The Kids space: a leader's pickup check and release, and lessons.
from member_spaces_kids import router as member_spaces_kids_router
app.include_router(member_spaces_kids_router)
# Notifications on members' phones: /my/push/*, /my/notifications and the
# staff announcement (member_push.py). BEFORE public_site_router.
from member_push import router as member_push_router
app.include_router(member_push_router)
# A giver changes, pauses or stops their own recurring gift (POST /my/gifts).
from member_portal_gifts import router as member_portal_gifts_router
app.include_router(member_portal_gifts_router)
# The church's Bible reading plan: staff choose it (/church/reading-plans),
# members tick their days (POST /my/reading).
from reading_plans import router as reading_plans_router
app.include_router(reading_plans_router)
from member_portal_reading import router as member_portal_reading_router
app.include_router(member_portal_reading_router)
# Families and children (households, children, pickups, care notes) —
# server-only tables, seat-checked here. Kevin, 2026-09-29.
from kids_router import router as kids_router
app.include_router(kids_router)
# Children's check-in and pickup (codes, texts, release) — Kevin, 2026-09-29.
from kids_checkin import router as kids_checkin_router
app.include_router(kids_checkin_router)
# Check-in stations: a PIN-locked tablet and a family self check-in kiosk.
from kids_station import router as kids_station_router
app.include_router(kids_station_router)
# The church office's read-only people questions (first-time guests nobody
# has reached yet). Shared with Chief through church_reads. BEFORE
# public_site_router.
from church_router import router as church_router
app.include_router(church_router)
# Who calls our guests (guest_calls.py): the church's own way of handing a
# first-time guest's welcome call, behind GUEST_PATH.
from guest_calls import router as guest_calls_router
app.include_router(guest_calls_router)
# The leaders map's office routes (/church/map; CHURCH_MAP). BEFORE
# public_site_router.
from church_map_router import router as church_map_router
app.include_router(church_map_router)
# The roll: a church's People page in one read (people, their last 8
# Sundays, families, groups, serving, This week). Read-only; CHURCH_ROLL.
# Changing it (edit in place, add people, Tidy up, merge): church_roll_edit, CHURCH_ROLL_EDIT.
from church_roll import router as church_roll_router
app.include_router(church_roll_router)
from church_roll_edit import router as church_roll_edit_router
app.include_router(church_roll_edit_router)
# Live: the team runs a live service and moderates its chat (live_router);
# members watch, chat and say "I'm here" in the member app. Kevin, 2026-09-30.
from live_router import router as live_router
app.include_router(live_router)
from member_portal_live import router as member_portal_live_router
app.include_router(member_portal_live_router)
# Our own stream relay: the church streams once to our server, which passes
# copies to YouTube/Facebook and records to R2 (Kevin, 2026-10-16).
from stream_relay_router import router as stream_relay_router
app.include_router(stream_relay_router)
# A church plan's storage: how much is used, deleting a recording
# (church_storage_router; CHURCH_STORAGE, off until a Thursday).
from church_storage_router import router as church_storage_router
app.include_router(church_storage_router)
# Live group meetings (video) — a group's approved leaders host from the
# member app. Kevin, 2026-09-29.
from member_portal_group_live import router as member_portal_group_live_router
app.include_router(member_portal_group_live_router)
# Staff drop-in to a group's live meeting (team side).
from group_live_router import router as group_live_router
app.include_router(group_live_router)
# Member messaging: group chats + direct messages, screened, with the
# safety officers' room (Kevin, 2026-10-02).
from member_portal_messaging import router as member_portal_messaging_router
app.include_router(member_portal_messaging_router)
from messaging_router import router as messaging_router
app.include_router(messaging_router)
# The office's Groups page: how each group is doing, a word to every group,
# a nudge to a leader (church_groups_office).
from church_groups_office import router as church_groups_office_router
app.include_router(church_groups_office_router)
# The office's News & celebrations page: posting, how each post did, held
# comments, who posts to the whole church (church_news).
from church_news import router as church_news_router
app.include_router(church_news_router)
# What members share: the owner or an admin posts it, or saves it for later (news_share).
from news_share import router as news_share_router
app.include_router(news_share_router)
# Phase D.4 PR 1 — Stripe Connect OAuth + webhook receiver. Same
# discipline: BEFORE public_site_router so /payments/* doesn't fall
# into the subdomain catch-all.
app.include_router(stripe_connect_router)
# Step-up: /auth/step-up. The ledger keeps its own /audit/unlock —
# that route's pre-check is "may you READ this ledger", which is the
# right question there and the wrong one for a deletion gate.
import ledger_unlock as _ledger_unlock
app.include_router(_ledger_unlock.router)
# Phase D.4 PR 2 — Charges / Payouts / Customers data tabs proxy.
# Shares the /payments prefix with stripe_connect_router; FastAPI
# merges them cleanly because the routes don't collide.
app.include_router(stripe_data_proxy_router)
# Phase D.4 PR 3 — booking pre-pay (anon) + refund + invoices CRUD.
# All under /payments/* prefix; FastAPI merges with the other
# /payments routers cleanly.
app.include_router(stripe_payments_router)
# A church's Payments page, the new Overview (payments_overview.py):
# GET /payments/overview, /payments/feed and /payments/feed.csv. Read-only,
# behind PAYMENTS_OVERVIEW (off | owner | on, owner when unset). BEFORE
# public_site_router.
from payments_overview import router as payments_overview_router
app.include_router(payments_overview_router)
# The invoice drawer's Void button — POST /invoices/{id}/void, the same
# path as Chief's void_invoice (pay-link cleanup included).
from chief_invoice_actions import router as invoice_lifecycle_router
app.include_router(invoice_lifecycle_router)
# Phase F.2 v1 — Plaid Link, sync, webhook, summary, categorize rules
app.include_router(plaid_router)
# Phase G — Chief Bookkeeping Intelligence (proposals + learning signals)
from chief_bookkeeping_router import router as chief_bookkeeping_router
app.include_router(chief_bookkeeping_router)
# Phase H.3a — Reports suite (P&L, AR Aging, Cash Flow, Balance Sheet)
from reports_router import router as reports_router
app.include_router(reports_router)
# S11 close-out — approve/dismiss agent_queue drafts through the action
# layer (manager+ seats, audit_log rows) instead of client-side PATCHes
from approvals_router import router as approvals_router
app.include_router(approvals_router)
# Balance surface (2026-07-31) — the drawdown ledger's HTTP layer
from customer_balances_router import router as customer_balances_router
app.include_router(customer_balances_router)
# The Business Track (2026-08-04) — the established-business intake.
# Serves the day-one plug-in list from the same catalog the Business
# Coach recommends out of, so the conversation and the BUILD checklist
# can never disagree about what to switch on next.
from business_track_router import router as business_track_router
app.include_router(business_track_router)
# Wave C (2026-09-02): the room card behind "What is this room?" — no model call.
from room_card_router import router as room_card_router
app.include_router(room_card_router)
# Bring an existing client list in. /contacts had CSV export and no
# import; for a business that arrives with people, that was the first
# wall they hit.
from contacts_import_router import router as contacts_import_router
app.include_router(contacts_import_router)
# Structure Import, Stage 0 (2026-09-01). A business that arrives already
# running hands over its spreadsheet exports; the rubric proposes what
# each sheet IS (their people → contacts, their jobs → a pipeline module)
# and the run builds it. Kills "I'd have to rebuild everything".
from structure_import_router import router as structure_import_router
app.include_router(structure_import_router)
# Phase H.1 — Accounts Payable (bills + recurring bills)
from bills_router import router as bills_router
app.include_router(bills_router)
# Bills step 2: a bill matched to the bank payment that paid it.
from bill_payments import router as bill_payments_router
app.include_router(bill_payments_router)
# THE SOURCING DESK stage 0 — a vendor as an entity instead of two free-text
# columns on a product. offerings.supplier_name/email stay as a cache of the
# primary link, and suppliers_router is the only thing that maintains them.
from suppliers_router import router as suppliers_router
app.include_router(suppliers_router)
# THE SOURCING DESK stage 1 - find vendors on the live web. Metered as an
# AI action on every tier, plus a per-business daily circuit breaker.
from sourcing_router import router as sourcing_router
app.include_router(sourcing_router)
# THE GRANTS ARC, lane 1 - federal opportunities from Grants.gov. NOT
# metered and not tier-gated: the API asks for no key, so there is
# nothing to bill, and charging for a free search would teach a
# practitioner that looking is expensive. Guarded by a rate limit only.
from grants_router import router as grants_router
app.include_router(grants_router)
# Phase I.1 — Double-entry General Ledger (backfill + verify)
from gl_router import router as gl_router
app.include_router(gl_router)
# Rails Arc 1 — the QuickBooks bridge (mapping layer + OAuth + journal push)
from quickbooks_router import router as quickbooks_router
from quickbooks_router import connect_router as quickbooks_connect_router
app.include_router(quickbooks_router)
app.include_router(quickbooks_connect_router)
# Rails Arc 4 — the unified audit log (append-only; reads owner-gated)
from audit_log import router as audit_router
app.include_router(audit_router)
# Rails demand-driven — e-sign via DocuSeal (proposal → signature → payment)
from docuseal_router import router as docuseal_router
app.include_router(docuseal_router)
# Rails demand-driven — receipt capture (Chief reads the photo)
from receipts_router import router as receipts_router
app.include_router(receipts_router)
# Document Intelligence — stored files finally get read (summarize / dates / ask / compare)
from doc_intelligence_router import router as docintel_router
app.include_router(docintel_router)
# Conflict-of-interest check — deterministic sweep; the check itself is the record
from conflicts_router import router as conflicts_router
app.include_router(conflicts_router)
# Document templates — nine data-aware documents into the approve → PDF → e-sign chain
from doc_templates_router import router as doctemplates_router
app.include_router(doctemplates_router)
# Rails demand-driven — payroll interest capture (Gusto, demand-gated)
from payroll_router import router as payroll_router
app.include_router(payroll_router)
# Session exit ramp (8/01) — strategy session end → setup plan
from setup_plan import router as setup_plan_router
app.include_router(setup_plan_router)
# Phase I.3 — Period closing
from accounting_periods_router import router as accounting_periods_router
app.include_router(accounting_periods_router)
# The Bookkeeping room's front page: where the books stand, in one read
from bookkeeping_overview import router as bookkeeping_overview_router
app.include_router(bookkeeping_overview_router)
# Close the month: one checklist per month (sync, money in, categories, statement, look, lock)
from bookkeeping_close import router as bookkeeping_close_router
app.include_router(bookkeeping_close_router)
# Phase I.3 PR2 — soft-lock audit trail
from period_overrides_router import router as period_overrides_router
app.include_router(period_overrides_router)
# Phase I.3 PR3 — accountant collaborators
from business_collaborators_router import router as business_collaborators_router
app.include_router(business_collaborators_router)
from business_users_router import router as business_users_router
app.include_router(business_users_router)
from entity_groups_router import router as entity_groups_router
app.include_router(entity_groups_router)
from launch_access import router as launch_access_router
app.include_router(launch_access_router)
# Approving a post, and scheduling what was approved — the door that
# satisfies the unattended gate in post_approval.py.
from content_approval import router as content_approval_router
app.include_router(content_approval_router)
from platform_marketing import router as platform_marketing_router
app.include_router(platform_marketing_router)
from platform_marketing_campaigns import router as platform_marketing_campaigns_router
app.include_router(platform_marketing_campaigns_router)
# The Monday plan: signals -> diagnosis -> plays -> a week of drafts for review.
from marketing_engine import router as marketing_engine_router
app.include_router(marketing_engine_router)
# Mission Control's Marketing desk on the marketing suite (B15): Solutionist's
# own business on the desk every business uses, behind MC_MARKETING_SUITE
# (off: the Buffer desk above, unchanged), and the Buffer drain report.
from platform_marketing_suite import router as platform_marketing_suite_router
app.include_router(platform_marketing_suite_router)
# Arc 25 - practitioner referral loop (codes + attribution + rewards)
from referrals import router as referrals_router
app.include_router(referrals_router)
# Arc 26 - module composer (brand DNA -> deterministic section modules)
from site_composer import router as site_composer_router
app.include_router(site_composer_router)
# Arc 27 - e-commerce store (catalog page + multi-item Stripe checkout + orders)
from store_router import router as store_router
app.include_router(store_router)
# SCAN THE SHELF (2026-08-20) - identify a product from its barcode or a
# photo of its label. Read-only proposals + the barcode learning loop;
# registered after store_router because it imports its inventory helper.
from inventory_scan import router as inventory_scan_router
app.include_router(inventory_scan_router)
# SCAN THE SHELF rung two (2026-08-20) - the count session: one submit
# closes a stocktake, sets every counted product to what is on the shelf
# and answers with the variance.
from inventory_count import router as inventory_count_router
app.include_router(inventory_count_router)
# SCAN THE SHELF rung three (2026-08-20) - receiving: the tally that books
# in a delivery and closes the purchase order the reorder brain opened.
from inventory_receive import router as inventory_receive_router
app.include_router(inventory_receive_router)
# THE TILL (2026-08-20) - a counter sale IS an order (source='counter'),
# so it inherits the GL mapping, refunds, reports and audit triggers.
from counter_sale import router as counter_sale_router
app.include_router(counter_sale_router)
# Digital delivery (2026-07-31) - hosted product files + validated downloads
from store_files import router as store_files_router
app.include_router(store_files_router)
# Site Concierge (2026-08-01) - customer-facing website chat (NOT Chief):
# public widget/message/lead endpoints + operator settings/conversations.
# Registered BEFORE public_site_router so /public/concierge/* and
# /concierge/* never fall into the subdomain catch-all.
from site_concierge import router as site_concierge_router
app.include_router(site_concierge_router)
from rules_router import router as rules_router, proposals_router as chief_proposals_router
app.include_router(rules_router)
# Chief-in-your-pocket (2026-06-12) - Web Push (subscribe/test + senders)
from push_notifications import router as push_router
app.include_router(push_router)
app.include_router(chief_proposals_router)
# Phase F.1 — Stripe outbound contractor payments
from contractors_router import router as contractors_router
app.include_router(contractors_router)
# Phase VABI v1 — public read endpoint for vertical intelligence
app.include_router(vertical_intelligence_router)
# Phase VABI v1.5 — per-business overrides CRUD + Chief-driven generation
app.include_router(terminology_overrides_router)
# Workspace composer phase one — the registry, the five presets, the
# classifier and the override. See docs/WORKSPACE_COMPOSER_SPEC.md.
app.include_router(workspace_composer_router)
app.include_router(chief_suggestions_router)
app.include_router(business_profile_router)
from business_learning_router import router as business_learning_router
app.include_router(business_learning_router)
from brain_router import router as brain_router  # Layer Two: What Chief knows (2026-10-11)
app.include_router(brain_router)
from program_outcomes_router import router as program_outcomes_router
app.include_router(program_outcomes_router)
from financial_policy_router import router as financial_policy_router
app.include_router(financial_policy_router)
from media_library_router import router as media_library_router
app.include_router(media_library_router)
from clip_covers import router as clip_covers_router
app.include_router(clip_covers_router)
# Post an approved clip with its cover to the connected accounts (owner only).
from clip_posting import router as clip_posting_router
app.include_router(clip_posting_router)
# The marketing desk for one business (/marketing/{business_id}/*): members
# read, the owner writes. Nothing here sends (marketing suite B4).
from business_marketing import router as business_marketing_router
app.include_router(business_marketing_router)
# The weekly suggestion (marketing suite B8): the owner queues one
# (POST /marketing/{business_id}/engine/run; the worker writes it) and reads
# what Chief would write about (GET /marketing/{business_id}/preview).
from business_marketing_planner import router as business_marketing_planner_router
app.include_router(business_marketing_planner_router)
from video_studio_router import router as video_studio_router
app.include_router(video_studio_router)
app.include_router(practitioner_profile_router)
app.include_router(foundation_router)
# Pass 4.0a — Director Agent foundations
app.include_router(sparse_enrichment_router)
# Pass 4.0b — Director Agent: Critique loop
app.include_router(director_router)
# Pass 4.0b.5 — Slot system (image retrieval + management)
app.include_router(slot_router)
# Pass 4.0d PART 1 — Site content overrides (/chief/override*)
app.include_router(override_router)
# Pass 4.0d PART 2 — Chief unification (/chief/message, /chief/_diag/classify)
app.include_router(chief_executive_router)
# Pass 4.0g — Composer (/composer/_diag/*, /composer/_spike/*).
# Wired during the Pass 4.0g final merge to bring the multi-module
# pipeline into production. Endpoints are read-only diagnostics: route
# decision, hero composition, end-to-end pipeline, multi-module
# comparison page. Composer/router.py docstring previously flagged
# this wiring as "forward compatibility with the Pass 4.0g production
# wiring" — this is that wiring moment.
app.include_router(composer_router)
# Phase 4 of AUTH_PLAN — marketing-lead → user invite workflow.
# Owner-only triage panel (Settings → Leads) calls these endpoints.
from lead_admin import router as lead_admin_router, diag_router as lead_admin_diag_router
app.include_router(lead_admin_router)
app.include_router(lead_admin_diag_router)
# Mission Control / Platform Console — owner-only operator endpoints.
# Lives at /platform/* and powers the Mission Control module in the
# Tauri app.
from platform_console import router as platform_console_router
app.include_router(platform_console_router)
# Money → Scoreboard (2026-11-30): revenue, churches gained/lost and why, first wins, support. Owner-only.
from platform_scoreboard import router as platform_scoreboard_router
app.include_router(platform_scoreboard_router)
# Mission Control → Today (2026-10-01 redesign): the ranked, deduplicated
# "needs you" queue + pulse + overnight in one owner-only read.
from platform_today import router as platform_today_router
app.include_router(platform_today_router)
# Mission Control → Switches (2026-12-02): every three-way switch, and the
# owner's Push for every church (feature_switches.json, platform_switches.py).
from platform_switches import router as platform_switches_router
app.include_router(platform_switches_router)
# Money → Taxes (2026-11-30): the sales-tax check and the estimated-tax dates. Owner-only.
from platform_money_taxes import router as platform_money_taxes_router
app.include_router(platform_money_taxes_router)
# Mission Control → Money (2026-11-14): bills, when they're due, live usage,
# income and the tax / reserve / pay split. Owner-only.
from platform_money import router as platform_money_router
app.include_router(platform_money_router)
# Money → The split (2026-11-30): five accounts, the 10th / 25th move
# checklist from what Stripe paid out, and the pay goal. Owner-only.
from platform_money_accounts import router as platform_money_accounts_router
app.include_router(platform_money_accounts_router)
# Mission Control → Systems → Database (2026-11-18): the weekly database
# health check and when to move the database up a size. Owner-only.
from db_health import router as db_health_router
app.include_router(db_health_router)
# Money → Cost to serve (2026-11-30): AI + texts per church and business, the owner's own apart. Owner-only.
from platform_money_serve import router as platform_money_serve_router
app.include_router(platform_money_serve_router)
from platform_chief_authority import router as platform_chief_authority_router
app.include_router(platform_chief_authority_router)
# Chief's two-track reply: first-token SLO + routing mix (2026-09-25). Owner-only.
from chief_fast_track import router as chief_routing_router
app.include_router(chief_routing_router)
# The rail's practice record: records-only answers vs Chief's, per shelf (2026-10-16). Owner-only.
from chief_rail import router as chief_rail_router
app.include_router(chief_rail_router)
# Time to first audio on a call: the app's per-turn report + the owner's stats (2026-09-25).
from voice_metrics import router as voice_metrics_router
app.include_router(voice_metrics_router)
# What BILLING_ENFORCE=on would do today, without flipping it (2026-09-04). Owner-only.
from billing_rehearsal import router as billing_rehearsal_router
app.include_router(billing_rehearsal_router)
# The care month (care_month.py): a month on us for a church in a hard season.
from care_month import router as care_month_router, platform_router as care_month_platform_router
app.include_router(care_month_router)
app.include_router(care_month_platform_router)
# Dev Bridge (2026-08-19) — Mission Control's Dev Desk dispatches dev
# tasks: the cloud lane fires @claude build issues, the local lane is
# polled by Solution Space on Kevin's machine. /platform/dev-desk/*
# (owner JWT) + /dev-bridge/* (device token / per-task report key).
from dev_bridge import router as dev_bridge_router
app.include_router(dev_bridge_router)
# KAI on the phone (2026-10-14): Solution Space's orchestrator mirrors its
# conversation to the Dev Desk and takes Kevin's words, spoken or typed,
# and his answers to approvals back. /platform/dev-desk/kai* (owner JWT)
# + /dev-bridge/kai/* (device token).
from dev_kai import router as dev_kai_router
app.include_router(dev_kai_router)
# The ops desk (2026-10-15): Kevin's lanes, week, phone calendar, scorecard
# and KAI's line. /ops/calendar/{token}.ics is public; it must stay above
# the public_site_router catch-all.
from ops_desk import router as ops_desk_router
app.include_router(ops_desk_router)
from chief_local_work import router as chief_local_work_router
app.include_router(chief_local_work_router)
from creative_director import router as creative_director_router, business_router as creative_director_business_router
app.include_router(creative_director_router)
app.include_router(creative_director_business_router)
# The fix queue (2026-09-02) — support tickets ranked, dispatched into dev
# tasks, walked back when the fix ships, and answered by email.
# /platform/support/* (owner JWT) + /dev-bridge/tickets* (device token, so
# the ticket area in Solution Space renders without Kevin's JWT).
from support_router import router as support_queue_router
app.include_router(support_queue_router)
# Book a call with the support team: each person's hours and the call
# types, owner-only (support_calls.py).
from support_calls import router as support_calls_router
app.include_router(support_calls_router)
# Phase 5b of BILLING_PLAN — Stripe subscription billing.
# /billing/checkout (authed), /billing/portal (authed),
# /billing/webhook (Stripe signature-verified), /billing/status (open).
from stripe_billing import router as stripe_billing_router
app.include_router(stripe_billing_router)
# The cancel flow (plan_cancel.py): why, a pause or a smaller plan first,
# then cancel at the period end; and Mission Control's list of reasons.
from plan_cancel import router as plan_cancel_router, platform_router as plan_cancel_platform_router
app.include_router(plan_cancel_router)
app.include_router(plan_cancel_platform_router)
# Church plans' extras (2026-11-03): one more office login, and the move.
from church_billing import router as church_billing_router
app.include_router(church_billing_router)
# The sample church's Chief (sample_chief.py, BE-4): GET
# /sample-church/questions (the sample's owner). Its chat turns come
# through /agents/chief/chat and /stream, which hand a sample over first.
from sample_chief import router as sample_chief_router
app.include_router(sample_chief_router)
# "Report" on a Chief reply (chief_reply_report.py, 2026-11-19): POST
# /agents/chief/reply-report files a support ticket Mission Control reads.
from chief_reply_report import router as chief_reply_report_router
app.include_router(chief_reply_report_router)
from stripe_discounts import router as stripe_discounts_router
app.include_router(stripe_discounts_router)
# Campaigns Phase 1 (2026-07-21) — Chief-drafted marketing sequences
# over the existing email/SMS rails. /campaigns/* (all JWT-authed,
# ownership verified); the send sweep registers in startup() below.
from campaigns_router import router as campaigns_api_router
app.include_router(campaigns_api_router)
# Outreach that runs by itself (2026-10-09, the Reach plan's step 2):
# the owner's switches for the review ask, win-back, rebook and birthday
# notes. /journeys/* (business_access); the sweep registers in startup().
from journeys_router import router as journeys_api_router
app.include_router(journeys_api_router)
# Offers (2026-10-10, the Reach plan's step 3): a code, a link and a QR code
# in one. /offers/* (business_access; /offers/public/* is the booking page's
# read of an offer's words). Refer a friend (2026-10-11) adds
# /offers/{biz}/referral* (owner); its thank-you sweep registers in startup().
# Texting under each business's own name (2026-10-11, ISV step 1):
# /texting/registration/{biz} (owner); the pages are served by public_site.
from texting_registration import router as texting_registration_api_router
app.include_router(texting_registration_api_router)
from refer_a_friend import router as referral_api_router
app.include_router(referral_api_router)
from offers import router as offers_api_router
app.include_router(offers_api_router)
# S6 per-business email identity — /email-domain/* (owner-only). Domain
# lifecycle against Resend; sends resolve the custom from in email_sender.
from email_domains_router import router as email_domains_api_router
app.include_router(email_domains_api_router)
# Hardening pass 1 — data export + account/business deletion (GDPR
# portability + erasure). /account/export, DELETE /account/business/{id},
# DELETE /account. All JWT-authed, ownership verified server-side.
from account_lifecycle import router as account_lifecycle_router
app.include_router(account_lifecycle_router)
# Arc 29 fix — health routes MUST register before public_site, whose
# `/{path:path}` catch-all otherwise swallows /health* and returns its
# own "Not found" (the bug Kevin hit). Same discipline as booking/
# payments above. Handler bodies reference module globals (scheduler,
# BUSINESS_NAME, …) resolved at request time, so defining them here —
# above where those globals are assigned — is safe.
from fastapi import APIRouter as _APIRouter
from fastapi.responses import JSONResponse as _JSONResponse
_health_router = _APIRouter()


@_health_router.get("/health")
async def health():
    """Liveness: cheap, always 200 if the process is up."""
    return {
        "status": "running",
        "business": BUSINESS_NAME,
        "owner": OWNER_NAME,
        "active_projects": len(COMPLETED_PROJECTS),
        "scheduler": scheduler.running,
        "next_followup_check": str(scheduler.get_job("followup_check").next_run_time)
                               if scheduler.get_job("followup_check") else None,
        # Which commit this process is running. Railway sets it on every
        # GitHub-triggered deploy. The deploy check (.github/workflows/
        # deploy-check.yml) compares it with each merge, because "merged"
        # has twice not meant "live": an unpaid Railway bill silently
        # skipped deploys while every health check stayed green.
        "version": os.environ.get("RAILWAY_GIT_COMMIT_SHA") or None,
    }


@_health_router.get("/health/ready")
async def health_ready():
    """Arc 29 — readiness probe: reaches dependencies + reports leader
    role and which optional integrations are configured. 503 when a hard
    dependency (Supabase) is unreachable so an uptime monitor can react."""
    import scheduler_lock
    checks: dict = {}
    supabase_ok = False
    try:
        import sb_clients
        r = sb_clients.sb_get_as_service("/businesses?select=id&limit=1")
        supabase_ok = r is not None
    except Exception as e:
        checks["supabase_error"] = str(e)[:200]
    checks["supabase"] = supabase_ok
    checks["role"] = process_role()
    checks["scheduler_running"] = scheduler.running
    checks["is_scheduler_leader"] = scheduler_lock.is_leader()

    # THE CHECK THE SPLIT CREATES A NEED FOR.
    #
    # A web replica reporting scheduler_running=false is correct and
    # says nothing about whether anything is scheduled. The lease does:
    # whichever process runs the scheduler refreshes it every RENEW_SEC,
    # so a lease older than a couple of ttls means NO replica anywhere is
    # running jobs — the silent failure this whole change makes possible.
    #
    # Reported, not folded into `ready`. A stale lease means the
    # scheduled work has stopped, not that this replica cannot serve
    # requests, and 503ing the web tier for it would turn a background
    # outage into a front-door one.
    try:
        checks["scheduler_lease_fresh"] = scheduler_lock.lease_is_fresh()
    except Exception as e:
        checks["scheduler_lease_fresh"] = None
        checks["scheduler_lease_error"] = str(e)[:120]
    checks["integrations"] = {
        "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")),
        "openai": bool(os.environ.get("OPENAI_API_KEY")),
        "stripe": bool(os.environ.get("STRIPE_SECRET_KEY")),
        "stripe_webhook": bool(os.environ.get("STRIPE_SIGNING_SECRET")
                               or os.environ.get("STRIPE_WEBHOOK_SECRET")),
        "resend": bool(os.environ.get("RESEND_API_KEY")),
        "resend_webhook_verified": bool(os.environ.get("RESEND_WEBHOOK_SECRET")),
        "plaid": bool(os.environ.get("PLAID_CLIENT_ID")),
        "push_vapid": bool(os.environ.get("VAPID_PRIVATE_KEY")),
        "sentry": bool(os.environ.get("SENTRY_DSN")),
        "billing_enforce": (os.environ.get("BILLING_ENFORCE") or "on").strip().lower()
                           not in ("off", "0", "false", "no"),
    }
    # A WEB REPLICA HAS NO SCHEDULER, AND THAT IS NOT AN OUTAGE.
    #
    # This line predates the role split and read `supabase_ok and
    # scheduler.running`, which was right when every process ran the
    # scheduler and became a trap the moment one could decline to. Set
    # PROCESS_ROLE=web and scheduler.running is false BY DESIGN — so
    # readiness would 503, Railway's healthcheck would fail, and the
    # entire web tier would never come up. The change meant to stop the
    # jobs running twenty times would instead have taken the front door
    # down.
    #
    # What this probe actually asks is whether the process is doing the
    # job it was configured to do. A web replica is ready without a
    # scheduler; a worker is not.
    scheduler_ok = scheduler.running or not runs_scheduled_jobs()
    ready = supabase_ok and scheduler_ok
    return _JSONResponse(status_code=200 if ready else 503,
                         content={"ready": ready, **checks})


app.include_router(_health_router)

# Auditor ledger links. MUST be above public_site_router: /public/audit/
# would otherwise be swallowed by its `/{path:path}` catch-all.
from auditor_portal import router as auditor_portal_router
app.include_router(auditor_portal_router)
from document_ledger import router as document_ledger_router  # public document checks (2026-10-11)
app.include_router(document_ledger_router)

# The agent-readable site API (2026-09-04): /public/agent/{slug}/… —
# services, per-date availability, and booking for a customer's agent.
# Same reason it sits here: the catch-all below would swallow it.
from agent_site import router as agent_site_router
app.include_router(agent_site_router)

# Needs a look (inbound_hold.py, 2026-11-27): the office's queue of cards held
# before anything ran, and Real person / Not a guest / Scam; the platform
# owner's shared list. INBOUND_SAFETY=off|watch|owner|on|<ids> (default off).
from inbound_hold import router as inbound_hold_router
app.include_router(inbound_hold_router)

# public_site_router MUST remain LAST — it defines `/` and `/{path:path}`
# catch-alls that would otherwise shadow every specific API route.
app.include_router(public_site_router)

# Lazy Anthropic client (beta-readiness audit 2026-07-13). This was the
# ONLY module-level API client in the repo — constructing it at import
# meant a missing/rotated ANTHROPIC_API_KEY took the ENTIRE backend down
# on boot (all ~60 routers, auth, booking, everything), not just the AI
# features. Now it's built on first use, so a key problem degrades the
# three legacy intake endpoints below and nothing else.
_anthropic_client: Optional["Anthropic"] = None


def client_messages_create(**kwargs):
    """Lazy accessor mirroring the old `client.messages.create(...)`
    call sites. Raises a clear error (caught by each endpoint) instead
    of failing at import."""
    global _anthropic_client
    if _anthropic_client is None:
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY not configured")
        _anthropic_client = llm_call.sdk_client(key=key)
    return _anthropic_client.messages.create(**kwargs)


# claude-sonnet-4-20250514 was retired on 2026-06-15; until 2026-10-07
# every call below returned a 404, so lead qualification, the follow-up
# emails and the Pulse briefing all failed. In a blind side-by-side graded
# by Opus 5.5, Haiku 5.5 beat Sonnet 5.5 on 3 of 4 lead and follow-up
# drafts with fewer invented details; the Pulse briefing (web research,
# money arithmetic) is better on Sonnet 5.5. Both roll back by env var.
KMJ_LEAD_MODEL = os.getenv("KMJ_LEAD_MODEL") or "claude-haiku-5-5"
PULSE_MODEL = os.getenv("PULSE_MODEL") or "claude-sonnet-5-5"


def _reply_text(response) -> str:
    """The reply's text blocks, never a thinking block read by position.
    A declined request raises, which every caller already catches."""
    if getattr(response, "stop_reason", None) == "refusal":
        raise ValueError("The model declined this request")
    return "".join(getattr(b, "text", "") for b in (response.content or [])
                   if getattr(b, "type", None) == "text")


def _thinking_off(model: str) -> dict:
    import model_ladder
    return model_ladder.thinking_off_kwargs(model)


OWNER_EMAIL = os.getenv("OWNER_EMAIL", "kevin@kmjcreative.com")
OWNER_NAME = os.getenv("OWNER_NAME", "Kevin McCloud Jr.")
BUSINESS_NAME = os.getenv("BUSINESS_NAME", "KMJ Creative Solutions")

# In production: replace with Supabase/DB
PENDING_FOLLOWUPS: list[dict] = []
COMPLETED_PROJECTS: list[dict] = []

# ─────────────────────────────────────────────────────────────
# SOLUTION TYPES (mirrors agentService.ts)
# ─────────────────────────────────────────────────────────────

PACKAGES = """
DONE-IN-A-DAY ($800, 1 day): Fast-track for churches/ministries/simple businesses.
THE CONNECT ($750–$1,000, 5–7 days): Connect tools, one automation, brand pass.
THE LAUNCHPAD ($1,500–$2,500, 10–14 days): Full brand, multi-page site, email automation.
THE FULL SOLUTION ($3,500–$6,000, 3–4 weeks): Everything + AI agent, full automation, 90-day support.
"""

# ─────────────────────────────────────────────────────────────
# AUTO-QUALIFY — runs when a form submission comes in
# ─────────────────────────────────────────────────────────────

async def auto_qualify_lead(submission: dict[str, str]) -> dict[str, Any]:
    """Call Claude to qualify a lead and draft a response email."""
    
    submission_text = "\n".join(f"{k}: {v}" for k, v in submission.items())
    
    system = f"""You are the 24/7 Intake Agent for {BUSINESS_NAME}, run by {OWNER_NAME}.
A new lead just submitted a contact form. Qualify them and draft a ready-to-send response.
{OWNER_NAME} will review this before sending. Write in his voice: warm, confident, never corporate.

{PACKAGES}

RESPOND ONLY IN VALID JSON:
{{
  "readinessScore": 8,
  "readinessLabel": "Ready | Almost Ready | Needs Nurturing",
  "recommendedSolution": "WEB_PRESENCE | BRAND_KIT | MARKETING_ENGINE | MINISTRY_PACKAGE | BUSINESS_SYSTEM",
  "recommendedPackage": "DONE-IN-A-DAY | THE CONNECT | THE LAUNCHPAD | THE FULL SOLUTION",
  "estimatedValue": "$X,XXX",
  "responseSubject": "email subject line",
  "responseBody": "complete ready-to-send response email from Kevin — warm, specific, clear next step",
  "internalNotes": "what Kevin should know before following up — read on them, red flags, budget signals",
  "urgencySignals": ["signals this lead has time pressure"],
  "nextAction": "Kevin's single most important next action"
}}"""

    response = client_messages_create(
        model=KMJ_LEAD_MODEL,
        max_tokens=2000,
        system=system,
        messages=[{"role": "user", "content": f"New form submission:\n{submission_text}"}],
        **_thinking_off(KMJ_LEAD_MODEL),
    )
    
    raw = _reply_text(response).replace("```json", "").replace("```", "").strip()
    return json.loads(raw)


async def notify_kevin(submission: dict, qualify_result: dict):
    """Send Kevin a notification with the qualified lead and draft response."""
    
    score = qualify_result.get("readinessScore", 0)
    label = qualify_result.get("readinessLabel", "Unknown")
    package = qualify_result.get("recommendedPackage", "")
    value = qualify_result.get("estimatedValue", "")
    next_action = qualify_result.get("nextAction", "")
    
    # Score emoji
    score_emoji = "🔥" if score >= 8 else "⚡" if score >= 6 else "🌱"
    
    # Notification payload — send to your email/SMS/Slack
    notification = {
        "type": "new_lead",
        "timestamp": datetime.now().isoformat(),
        "subject": f"{score_emoji} New Lead [{label}] — {submission.get('name', 'Unknown')} | {value}",
        "headline": f"{score_emoji} {label} ({score}/10) — {package} | {value}",
        "client_name": submission.get("name", "Unknown"),
        "client_email": submission.get("email", ""),
        "next_action": next_action,
        "internal_notes": qualify_result.get("internalNotes", ""),
        "urgency_signals": qualify_result.get("urgencySignals", []),
        "draft_email": {
            "subject": qualify_result.get("responseSubject", ""),
            "body": qualify_result.get("responseBody", ""),
        },
        "raw_submission": submission,
    }
    
    print(f"\n{'='*60}")
    print(f"NEW LEAD: {notification['subject']}")
    print(f"Next action: {next_action}")
    print(f"{'='*60}\n")
    
    # ── Write to file for the Solutionist Studio to pick up ──
    # The studio polls this directory for new lead notifications
    os.makedirs("./leads", exist_ok=True)
    filename = f"./leads/{datetime.now().strftime('%Y%m%d_%H%M%S')}_{submission.get('name', 'lead').replace(' ', '_')}.json"
    with open(filename, "w") as f:
        json.dump(notification, f, indent=2)
    
    # ── Optionally: POST to Supabase for the studio to read ──
    #
    # SERVICE ROLE, not the anon key. This wrote with SUPABASE_ANON_KEY
    # until 2026-09-01, which is the exact pattern docs/RLS_MODEL.md Rule 1
    # forbids: "Any server path using the anon key on a tenant-scoped table
    # breaks the moment its permissive policy is removed — this is exactly
    # what bit us." It was also the reason `leads` could not have RLS
    # switched on: enabling it would have silently killed this insert,
    # because the anon role would no longer pass any policy.
    #
    # Two smaller things this fixes on the way past. SUPABASE_ANON_KEY is
    # not a variable this project sets — .env.example documents
    # SUPABASE_ANON, and 42 call sites use that name against 4 that reach
    # for this one. So on any environment following .env.example, the
    # `if` below was simply false and every lead silently skipped the
    # write with no error, no log, and no row. And a failed write only
    # ever printed inside the except, so a 401 from a revoked grant would
    # have looked identical to success from the outside.
    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if not supabase_key:
        print("Supabase write skipped: SUPABASE_SERVICE_ROLE_KEY not set")
    if supabase_url and supabase_key:
        try:
            async with httpx.AsyncClient() as http:
                await http.post(
                    f"{supabase_url}/rest/v1/leads",
                    headers={
                        "apikey": supabase_key,
                        "Authorization": f"Bearer {supabase_key}",
                        "Content-Type": "application/json",
                        "Prefer": "return=minimal"
                    },
                    json={
                        "client_name": notification.get("client_name"),
                        "client_email": notification.get("client_email"),
                        "organization": submission.get("organization", ""),
                        "business_type": submission.get("business_type", ""),
                        "readiness_score": qualify_result.get("readinessScore", 0),
                        "draft_email": qualify_result.get("responseBody", ""),
                        "internal_notes": qualify_result.get("internalNotes", ""),
                        "urgency": qualify_result.get("urgencySignals", [""]),
                        "status": "pending",
                        "raw_answers": submission
                    }
                )
        except Exception as e:
            print(f"Supabase write failed: {e}")
    
    return notification


# ─────────────────────────────────────────────────────────────
# ROUTES
# ─────────────────────────────────────────────────────────────

@app.post("/webhook/netlify-form")
async def netlify_form_webhook(request: Request, background_tasks: BackgroundTasks):
    """
    Netlify sends form submissions here automatically.
    Set this URL in Netlify: Site Settings → Forms → Notifications → Webhook
    """
    try:
        body = await request.json()
    except Exception:
        form_data = await request.form()
        body = dict(form_data)
    
    # Netlify wraps form data in a 'data' key
    submission = body.get("data", body)
    
    if not submission:
        raise HTTPException(status_code=400, detail="No form data received")
    
    # Normalize field names from preflight form
    if 'client_name' in submission and 'name' not in submission:
        submission['name'] = submission['client_name']
    if 'email' not in submission and 'client_email' in submission:
        submission['email'] = submission['client_email']

    print(f"📬 New form submission: {submission.get('name', submission.get('client_name', 'Unknown'))}")
    
    # Run qualification in background — don't make Netlify wait
    background_tasks.add_task(process_lead, dict(submission))
    
    return {"status": "received", "message": "Lead processing started"}


async def process_lead(submission: dict):
    """Background task: qualify + notify."""
    try:
        qualify_result = await auto_qualify_lead(submission)
        await notify_kevin(submission, qualify_result)
        print(f"✅ Lead processed: {submission.get('name', 'Unknown')} — {qualify_result.get('readinessLabel')}")
    except Exception as e:
        print(f"❌ Lead processing failed: {e}")


@app.post("/webhook/manual-lead")
async def manual_lead(request: Request, background_tasks: BackgroundTasks):
    """
    Manually submit a lead for qualification.
    Use from Solutionist Studio when you get a walk-in or phone inquiry.
    """
    submission = await request.json()
    background_tasks.add_task(process_lead, submission)
    return {"status": "queued"}


@app.get("/leads/pending")
async def get_pending_leads():
    """Return unreviewed leads for the studio to display."""
    leads = []
    leads_dir = "./leads"
    if os.path.exists(leads_dir):
        for f in sorted(os.listdir(leads_dir), reverse=True)[:20]:
            if f.endswith(".json"):
                with open(os.path.join(leads_dir, f)) as fp:
                    leads.append(json.load(fp))
    return {"leads": leads}


@app.post("/projects/complete")
async def mark_project_complete(request: Request):
    """
    Call this when a project is delivered.
    Schedules automatic follow-up sequence.
    """
    data = await request.json()
    project = {
        "id": data.get("projectId"),
        "clientName": data.get("clientName"),
        "clientEmail": data.get("clientEmail"),
        "packageDelivered": data.get("packageDelivered"),
        "completedAt": datetime.now().isoformat(),
        "followups": [
            {"day": 3,  "type": "Check-in",            "sent": False},
            {"day": 7,  "type": "Feedback Request",     "sent": False},
            {"day": 30, "type": "Testimonial Request",  "sent": False},
            {"day": 60, "type": "Upsell",               "sent": False},
        ]
    }
    COMPLETED_PROJECTS.append(project)
    print(f"📋 Project marked complete: {data.get('clientName')} — follow-up sequence scheduled")
    return {"status": "scheduled", "followups": len(project["followups"])}


# ─────────────────────────────────────────────────────────────
# SCHEDULER — runs every hour, checks for due follow-ups
# ─────────────────────────────────────────────────────────────

async def generate_followup_email(project: dict, followup_type: str) -> dict:
    """Generate a follow-up email for a specific touch."""
    
    system = f"""You are writing a follow-up email on behalf of {OWNER_NAME} at {BUSINESS_NAME}.
Write in his voice — warm, genuine, never salesy or corporate.
This is a {followup_type} email. Keep it short (3-5 sentences max).
RESPOND ONLY IN VALID JSON: {{"subject": "...", "body": "full email text"}}"""

    msg = f"""Client: {project['clientName']}
Package delivered: {project['packageDelivered']}
Days since delivery: {followup_type}
Type: {followup_type}"""

    response = client_messages_create(
        model=KMJ_LEAD_MODEL,
        max_tokens=500,
        system=system,
        messages=[{"role": "user", "content": msg}],
        **_thinking_off(KMJ_LEAD_MODEL),
    )
    raw = _reply_text(response).replace("```json", "").replace("```", "").strip()
    return json.loads(raw)


async def check_followup_sequences():
    """Runs every hour. Finds due follow-ups and generates emails."""
    now = datetime.now()
    due_count = 0
    
    for project in COMPLETED_PROJECTS:
        completed_at = datetime.fromisoformat(project["completedAt"])
        
        for followup in project["followups"]:
            if followup["sent"]:
                continue
            
            due_date = completed_at + timedelta(days=followup["day"])
            if now >= due_date:
                print(f"⏰ Follow-up due: {followup['type']} for {project['clientName']}")
                
                try:
                    email = await generate_followup_email(project, followup["type"])
                    
                    # Write to leads dir for studio to pick up
                    os.makedirs("./followups", exist_ok=True)
                    filename = f"./followups/{now.strftime('%Y%m%d_%H%M%S')}_{project['clientName'].replace(' ', '_')}_{followup['type'].replace(' ', '_')}.json"
                    with open(filename, "w") as f:
                        json.dump({
                            "type": "followup",
                            "followupType": followup["type"],
                            "client": project,
                            "email": email,
                            "dueAt": due_date.isoformat(),
                            "generatedAt": now.isoformat(),
                        }, f, indent=2)
                    
                    followup["sent"] = True
                    due_count += 1
                    print(f"✅ Follow-up email drafted: {followup['type']} for {project['clientName']}")
                    
                except Exception as e:
                    print(f"❌ Follow-up generation failed: {e}")
    
    if due_count > 0:
        print(f"📬 {due_count} follow-up(s) ready for review")


# ─────────────────────────────────────────────────────────────
# STARTUP / SHUTDOWN
# ─────────────────────────────────────────────────────────────

scheduler = AsyncIOScheduler()


# ─── Process role ────────────────────────────────────────────────────
#
# One image, one start command, two jobs. PROCESS_ROLE decides whether
# this replica RUNS the scheduled work:
#
#   all     (default) web + scheduler in one process. Exactly today's
#           behaviour, so an unset variable changes nothing.
#   web     serves HTTP, runs NO scheduled jobs.
#   worker  runs the jobs. Still serves HTTP, deliberately — Railway
#           health-checks a port, and giving the worker the same app
#           means one image, one command, and /health tells you which
#           role you are looking at instead of you having to guess.
#
# WHY THIS IS THE WHOLE CHANGE. Leader election already exists (Arc 29):
# renew_tick refreshes a lease and every other job is .gate()d to the
# single leader, so extra replicas were already safe. What was NOT
# possible was a replica that deliberately runs no jobs. Registering a
# job and never calling scheduler.start() achieves exactly that, which
# is why this is a one-branch change rather than a second entrypoint.
#
# THE FAILURE MODE THAT MATTERS is not double-execution — the lease
# handles that. It is NOBODY running the scheduler: set every service to
# `web`, forget the worker, and the jobs stop with every health check
# still green. That is why the default is `all`, why the role is printed
# loudly at boot, and why /health/ready now reports whether the lease is
# actually being refreshed by SOMEONE.
def process_role() -> str:
    r = (os.environ.get("PROCESS_ROLE") or "all").strip().lower()
    return r if r in ("all", "web", "worker") else "all"


def runs_scheduled_jobs() -> bool:
    return process_role() in ("all", "worker")

# Jobs whose interval is at least this long get an explicit first run.
# Below it, the job fires soon enough after boot that the deploy clock
# does not matter.
STAGGER_THRESHOLD_MINUTES = int(os.environ.get("SCHEDULER_STAGGER_THRESHOLD_MIN", "60"))
STAGGER_SLOT_MINUTES = int(os.environ.get("SCHEDULER_STAGGER_SLOT_MIN", "2"))


def stagger_long_interval_first_runs(sched, *, now=None) -> list:
    """Give every long-interval job a first run shortly after boot.

    APScheduler schedules an interval job's FIRST run at now + interval,
    and that clock restarts with the process. On a repo that deploys
    several times a day, a 24-hour job is reset before it ever fires —
    it exists, it is registered, it is visible in the job list, and it
    never runs once. `stripe_usage_report` is on that list, which means
    metered usage was not reaching Stripe.

    Two jobs already passed next_run_time by hand. The problem with
    fixing this at the call site is that it has to be remembered twenty
    times and then again for the twenty-first job, silently, by whoever
    adds it. Doing it here means a new job is covered by existing code.

    Deliberate first runs are left alone: a job whose next_run_time is
    already meaningfully sooner than now + interval was set on purpose,
    and this must not overwrite that reasoning. Runs are staggered so a
    boot does not fire everything at once.

    Returns the ids it moved, for logging and for tests.
    """
    from datetime import datetime as _d, timedelta as _t, timezone as _z
    try:
        from apscheduler.triggers.interval import IntervalTrigger
    except Exception:
        return []

    now = now or _d.now(_z.utc)
    threshold = _t(minutes=STAGGER_THRESHOLD_MINUTES)
    moved, slot = [], 0
    for job in sched.get_jobs():
        trigger = getattr(job, "trigger", None)
        if not isinstance(trigger, IntervalTrigger):
            continue  # cron jobs already have a real wall-clock time
        interval = getattr(trigger, "interval", None)
        if interval is None or interval < threshold:
            continue
        scheduled = getattr(job, "next_run_time", None)
        if scheduled is not None and scheduled < (now + interval) - _t(seconds=30):
            continue  # someone chose this; leave it
        slot += 1
        try:
            job.modify(next_run_time=now + _t(minutes=STAGGER_SLOT_MINUTES * slot))
            moved.append(job.id)
        except Exception as e:
            print(f"   [warn] could not set first run for {job.id}: {e}")
    return moved


@app.on_event("startup")
async def startup():
    # Re-arm the URL-credential redaction. The import-time install above
    # is the one that matters under the uvicorn CLI (logging is
    # configured before the app module is imported), but uvicorn applies
    # its logging dictConfig to the `uvicorn.access` logger, and
    # dictConfig REPLACES a logger's filter list. If the two ever run in
    # the other order the filter would be silently dropped — and a
    # security control whose failure mode is silence gets a second,
    # order-independent install. It is idempotent.
    _install_log_redaction()

    # Arc 29 — leader election. renew_tick runs on EVERY replica and
    # refreshes the lease; all other jobs are wrapped with .gate() so
    # they execute on the single leader only. Single-replica deploys are
    # unaffected (the lock fail-safes to leader). try_acquire() once now
    # so the first job interval already knows its role.
    import scheduler_lock
    try:
        scheduler_lock.try_acquire()
    except Exception as _e:
        print(f"   [warn] initial lease acquire failed (defaulting leader): {_e}")

    # Chief jobs orphaned by THIS restart (2026-09-04): rows still
    # queued/running belong to a process that no longer exists. Mark
    # them failed with the retryable reason now, on the leader, rather
    # than leaving the practitioner's "working on it" chip spinning
    # until somebody happens to enqueue the same kind again. Never
    # retried automatically — every kind is a paid build.
    try:
        if scheduler_lock.is_leader():
            import chief_jobs as _chief_jobs
            _swept = _chief_jobs.sweep_orphans("boot")
            if _swept:
                print(f"   [jobs] {_swept} orphaned job(s) marked failed, retryable")
    except Exception as _e:
        print(f"   [warn] chief_jobs boot sweep failed: {_e}")

    # Action Ledger: publish the controlled vocabulary. Idempotent upsert
    # from action_registry + the event catalog, so a verb added in code is
    # registered by the next boot and its rows stop being stamped
    # verb_registered=false. Never fatal — the ledger records an
    # unfamiliar verb rather than losing the action.
    try:
        import audit_log as _al
        print(f"   [ledger] vocabulary synced: {_al.sync_action_types()} verbs")
    except Exception as _e:
        print(f"   [warn] ledger vocabulary sync failed: {_e}")

    # Hand-built sites (sites/<dir>/build.py) install themselves from the
    # repo on boot, hash-gated so an unchanged deploy writes nothing.
    # Background thread; never blocks or fails startup (site_sync.py).
    try:
        import site_sync as _site_sync
        _site_sync.sync_all_async()
    except Exception as _e:
        print(f"   [warn] site sync did not start: {_e}")

    scheduler.add_job(scheduler_lock.renew_tick, "interval",
                      seconds=scheduler_lock.RENEW_SEC, id="scheduler_lease_renew")
    g = scheduler_lock.gate
    # M-3 a1: watches and desktop-offline checks follow in a2.
    from dev_alerts import dev_alert_digest_tick
    from dev_relay import dev_relay_purge
    scheduler.add_job(g("dev_alert_digest_tick", dev_alert_digest_tick), "interval",
                      minutes=5, id="dev_alert_digest_tick")
    scheduler.add_job(g("dev_relay_purge", dev_relay_purge), "interval",
                      hours=1, id="dev_relay_purge")
    scheduler.add_job(g("followup_check", check_followup_sequences),
                      "interval", hours=1, id="followup_check")
    # LGS Phase 3: drain the workflow_runs queue (Fork 7 — in-process cron, not a
    # frontend heartbeat). Internal workflows only for now; reactive/webhook paths
    # stay gated behind Stripe signature verification (Fork 21) + the connector slice.
    try:
        import workflow_engine
        scheduler.add_job(g("workflow_drain", workflow_engine.drain_tick), "interval", minutes=5, id="workflow_drain")
    except Exception as e:
        print(f"   [warn] workflow drain job not scheduled: {e}")
    # Automation Center (2026-07-03): Autopilot on a clock. The sweep was
    # chat-request-driven, so Full Auto did nothing while the practitioner
    # was away. Kill switch: AUTOPILOT_SWEEP=off.
    try:
        from chief_of_staff import autopilot_sweep_tick
        scheduler.add_job(g("autopilot_sweep", autopilot_sweep_tick),
                          "interval", minutes=10, id="autopilot_sweep")
    except Exception as e:
        print(f"   [warn] autopilot sweep job not scheduled: {e}")
    # Chief's keep-warm pings (chief_keep_warm.py, 2026-11-03). The web
    # writes each business's cached brief to chief_keep_warm after a main
    # Chief call; this pings it when the copy is ~50 minutes old. They were
    # tasks in the web process, which every deploy restarted (a median of
    # 26 minutes apart), so the first ping almost never came. Every 2
    # minutes, so a deploy of this worker skips a tick, not the copy.
    try:
        import chief_keep_warm as _keep_warm
        scheduler.add_job(g("chief_keep_warm", _keep_warm.tick), "interval",
                          minutes=_keep_warm.TICK_MIN, id="chief_keep_warm", max_instances=1)
    except Exception as e:
        print(f"   [warn] chief keep-warm job not scheduled: {e}")
    # Phase I.2 — GL live sync: drain the gl_sync_queue (no LISTEN/NOTIFY —
    # PostgREST only) + periodic divergence reconciliation. Env kill-switch:
    # GL_SYNC_POLLER=off disables both jobs without a code change.
    try:
        import os as _os
        if (_os.environ.get("GL_SYNC_POLLER") or "on").lower() != "off":
            import gl_engine as _gl
            scheduler.add_job(g("gl_drain", _gl.drain_tick), "interval", minutes=1, id="gl_drain")
            # Arc 19 — daily metered-usage report to Stripe (no-ops unless
            # BILLING_ENFORCE=on + Stripe configured).
            import usage_metering as _um
            scheduler.add_job(g("stripe_usage_report", _um.stripe_report_tick), "interval", hours=24,
                              id="stripe_usage_report")
            # Arc 20B — invoice_overdue rule trigger (daily; exactly-once
            # per invoice via the due_date == today-N window).
            import rules_engine as _rules
            scheduler.add_job(g("rules_overdue_tick", _rules.overdue_tick), "interval", hours=24,
                              id="rules_overdue_tick")
            # Chief-in-your-pocket - morning brief push, 13:00 UTC daily
            # (per-business timezones are a follow-on).
            import push_notifications as _push
            scheduler.add_job(g("push_morning_brief", _push.morning_brief_tick), "cron", hour=13, minute=0,
                              id="push_morning_brief")
            scheduler.add_job(g("gl_divergence", _gl.divergence_tick), "interval", minutes=15, id="gl_divergence")
            # Email Connect — pull recent INBOX mail from connected Google
            # mailboxes. 10 minutes because "did anyone email me?" is a
            # question people ask about the last hour, not the last day;
            # the per-run cap is what keeps a busy mailbox bounded, not a
            # long interval. Below the stagger threshold on purpose: it
            # fires soon enough after a deploy that the reset clock
            # APScheduler applies to interval jobs does not matter.
            import gmail_sync as _gmail
            scheduler.add_job(g("gmail_sync", _gmail.sync_tick), "interval",
                              minutes=10, id="gmail_sync")
            # Hermes (2026-07-04) — the comms watcher: hourly deterministic
            # pass over the SMS/email rails; findings → platform_changelog
            # → Business Chief snapshot. One brain, many senses.
            import hermes_agent as _hermes
            scheduler.add_job(g("hermes_tick", _hermes.hermes_tick), "interval", hours=1,
                              id="hermes_tick")
            # Money auditor (agent ops Wave 2) — the daily read of the billing
            # rails, same sense pattern as Hermes. 10:00 UTC = 6 AM Eastern.
            # Support desk (agent ops Wave 3): draft replies for tickets
            # waiting on an answer. Drafts only; a person sends.
            import support_drafts as _support_drafts
            scheduler.add_job(g("support_drafts", _support_drafts.drafts_tick), "interval",
                              minutes=5, id="support_drafts", max_instances=1)
            # A new ticket is heard (M-10): within a minute, the church gets
            # "We got this, you'll hear by <time>", the support team gets an
            # email, and the owner's phone for urgent, money or account ones.
            import support_heard as _support_heard
            scheduler.add_job(g("support_heard", _support_heard.heard_tick), "interval",
                              minutes=1, id="support_heard", max_instances=1)
            # Chief quality & cost (agent ops Wave 3) — the nightly sense over
            # model_route_log and api_usage. 07:00 UTC = 3 AM Eastern.
            import chief_quality as _chief_quality
            scheduler.add_job(g("chief_quality", _chief_quality.quality_tick), "cron",
                              hour=7, minute=0, id="chief_quality")
            # The guidebook's nightly test church and the Monday misses list
            # (guidebook_nightly.py, M-15): 06:30 UTC nightly, 13:00 UTC Mondays.
            import guidebook_nightly as _guidebook_nightly
            scheduler.add_job(g("guidebook_nightly", _guidebook_nightly.night_tick), "cron",
                              hour=6, minute=30, id="guidebook_nightly")
            scheduler.add_job(g("guidebook_misses", _guidebook_nightly.misses_tick), "cron",
                              day_of_week="mon", hour=13, minute=0, id="guidebook_misses")
            # Customer health (agent ops, Agent 9) — 14:00 UTC = 10 AM Eastern.
            import customer_health as _customer_health
            scheduler.add_job(g("customer_health", _customer_health.health_tick), "cron",
                              hour=14, minute=0, id="customer_health")
            # Unfinished-work watcher — 13:00 UTC = 9 AM Eastern.
            import unfinished_work as _unfinished
            scheduler.add_job(g("unfinished_work", _unfinished.watch_tick), "cron",
                              hour=13, minute=0, id="unfinished_work")
            # Scope keeper (ops desk) — 10:30 UTC, before KAI's morning prep
            # and Kevin's 7:30 queue, so Today and the brief read it fresh.
            import ops_desk as _ops_desk
            scheduler.add_job(g("scope_keeper", _ops_desk.keeper_tick), "cron",
                              hour=10, minute=30, id="scope_keeper")
            # The Monday switches reminder (platform_switches.py): what has been
            # Love City only for over a week, one Today card. 12:30 UTC Monday,
            # before Kevin's morning queue.
            import platform_switches as _platform_switches
            scheduler.add_job(g("switches_reminder", _platform_switches.switches_tick), "cron",
                              day_of_week="mon", hour=12, minute=30, id="switches_reminder")
            import money_auditor as _money
            scheduler.add_job(g("money_auditor", _money.audit_tick), "cron",
                              hour=10, minute=0, id="money_auditor")
            # A church plan's texts (church_texts.py): last month's extra texts
            # onto the next bill, once, and the 80% / 100% heads-up. Daily, so a
            # church that failed on the 1st is tried again on the 2nd. Never
            # stops a text. CHURCH_TEXT_BILLING=off stops the bill only.
            import church_texts as _church_texts
            scheduler.add_job(g("church_texts", _church_texts.bill_tick), "cron",
                              hour=9, minute=15, id="church_texts")
            # Member messages are kept a year (each church can change it).
            # A course from each role's playbook for whoever was just given the
            # role, and trained when a serving place's course is finished
            # (church_role_courses, M-15). CHURCH_ROLE_COURSES=off stops it.
            import church_role_courses as _role_courses
            scheduler.add_job(g("role_courses", _role_courses.sweep_tick), "interval",
                              minutes=30, id="role_courses")
            import member_portal_messaging as _msgs
            scheduler.add_job(g("msg_retention", _msgs.retention_tick), "cron",
                              hour=8, minute=30, id="msg_retention")
            # The rail's practice rows (chief_rail) are kept 90 days.
            import chief_rail as _rail
            scheduler.add_job(g("rail_practice_retention", _rail.prune_tick), "cron",
                              hour=8, minute=45, id="rail_practice_retention")
            # Members' notifications that come from a clock, not a click: a
            # new sermon, and tomorrow's events (member_push.sweep_tick).
            import member_push as _member_push
            scheduler.add_job(g("member_push_sweep", _member_push.sweep_tick), "interval",
                              minutes=15, id="member_push_sweep")
            # Every adult with a birthday on record can message, where a
            # church has that switch on: birthdays added since the last pass
            # (messaging_everyone.sweep_tick).
            import messaging_everyone as _msg_everyone
            scheduler.add_job(g("messaging_everyone_sweep", _msg_everyone.sweep_tick), "interval",
                              minutes=15, id="messaging_everyone_sweep")
            # A church stream the relay stopped reporting is closed, never left
            # "live" in the member app or reused next Sunday (stream_relay_router).
            import stream_relay_router as _stream_relay
            scheduler.add_job(g("stream_relay_sweep", _stream_relay.sweep_stale), "interval",
                              minutes=10, id="stream_relay_sweep")
            # A church plan's storage (church_storage.py): the warnings for a
            # recording made while full, the removal after 14 days, the 80%
            # heads-up. Daily; nothing at all while CHURCH_STORAGE is off.
            import church_storage as _church_storage
            scheduler.add_job(g("church_storage", _church_storage.storage_tick), "cron",
                              hour=9, minute=40, id="church_storage")
            # Each recording's smaller copy, which is also its download, and
            # the full-quality recording's removal 14 days after the service
            # (recording_copy.py). Made by the clip service, one at a time,
            # never ahead of a clip run. Nothing while
            # CHURCH_STORAGE_SMALL_COPY is off.
            import recording_copy as _recording_copy
            scheduler.add_job(g("recording_copy", _recording_copy.copy_tick), "interval",
                              minutes=2, id="recording_copy", max_instances=1)
            # App-granted trials end on their own, like Stripe trials do.
            import trial_expiry as _trial_expiry
            scheduler.add_job(g("trial_expiry", _trial_expiry.expire_tick), "interval",
                              hours=1, id="trial_expiry")
            # Email domain drift (setup room, Phase 1) — hourly re-check of
            # every VERIFIED sending domain. Without it a DNS record that
            # vanishes flips sends back to the platform address in
            # silence; the operator's "Verified" badge stays green and
            # nobody is told. Only changes are written.
            import email_domain_monitor as _edm
            scheduler.add_job(g("email_domain_monitor", _edm.monitor_tick), "interval",
                              hours=1, id="email_domain_monitor")
    except Exception as e:
        print(f"   [warn] GL sync jobs not scheduled: {e}")
    # The weekly database health check (db_health.py, Mission Control →
    # Systems → Database): Sunday-morning readings every 15 minutes, a
    # Wednesday baseline, and Monday 8 AM Eastern's verdict. The job runs
    # every 5 minutes and decides in code whether a reading or the report
    # is due, so a deploy at the wrong moment loses at most 5 minutes; each
    # 15-minute slot is claimed by its row, so it is read once.
    # DB_HEALTH_CHECK=off stops it.
    try:
        import db_health as _db_health
        scheduler.add_job(g("db_health", _db_health.tick), "cron", minute="*/5",
                          id="db_health", max_instances=1)
    except Exception as e:
        print(f"   [warn] database health check not scheduled: {e}")
    # The backup watch (backup_watch.py): hourly, asks GitHub whether the
    # nightly backup and the weekly restore drill ran, and tells the owner
    # when one failed or went missing. The jobs themselves run on GitHub;
    # the watch is here so that a job that never started is still noticed.
    # BACKUP_WATCH=off stops it.
    try:
        import backup_watch as _backup_watch
        scheduler.add_job(g("backup_watch", _backup_watch.tick), "cron", minute=25,
                          id="backup_watch", max_instances=1)
    except Exception as e:
        print(f"   [warn] backup watch not scheduled: {e}")
    # Requests for giving access (church_money_ticks.py): hourly, mark the
    # ones that ran out (seven days) and remind each owner once, 48 hours
    # in. CHURCH_MONEY_TICKS=off: the job reads nothing.
    try:
        import church_money_ticks as _money_ticks
        scheduler.add_job(g("church_money_asks", _money_ticks.tick), "interval", hours=1,
                          id="church_money_asks", max_instances=1)
    except Exception as e:
        print(f"   [warn] giving requests sweep not scheduled: {e}")
    # Payroll reminders (payroll_reminders.py, Payroll the free version):
    # hourly, three days before an approve-by day, a tax deposit or a form
    # date that is still open, one alert to whoever works payroll; the day
    # before, one to the owner. Each is claimed in payroll_reminders_sent
    # first, so nobody hears it twice. PAYROLL_REMINDERS=off: reads nothing.
    try:
        import payroll_reminders as _payroll_reminders
        scheduler.add_job(g("payroll_reminders", _payroll_reminders.tick), "interval", hours=1,
                          id="payroll_reminders", max_instances=1)
    except Exception as e:
        print(f"   [warn] payroll reminders not scheduled: {e}")
    # A2P automated alerts (2026-07-07, campaign approved) — hourly
    # appointment-reminder sweep over sessions 22-26h out. Quiet hours,
    # consent rule, event-based dedupe + per-business toggle all live in
    # sms_alerts. Kill switch: SMS_ALERTS_ENABLED=0.
    try:
        import sms_alerts as _sms_alerts
        scheduler.add_job(g("sms_reminder_sweep", _sms_alerts.reminder_sweep),
                          "interval", hours=1, id="sms_reminder_sweep")
    except Exception as e:
        print(f"   [warn] sms reminder sweep not scheduled: {e}")
    # Dedicated numbers (2026-09-02) — hourly: hand back lines whose
    # release grace window has passed (SMS_NUMBER_RELEASE_GRACE_DAYS).
    try:
        import sms_numbers_router as _sms_numbers
        scheduler.add_job(g("sms_number_release_sweep", _sms_numbers.release_sweep),
                          "interval", hours=1, id="sms_number_release_sweep")
    except Exception as e:
        print(f"   [warn] sms number release sweep not scheduled: {e}")
    # THE LEAD ARC PR 2 (2026-08-14) — the notification engine, which
    # until now was imported as a ROUTER ONLY.
    #
    # `check_urgent`, `morning_brief`, `midday_ping` and
    # `evening_summary` existed, were reachable over HTTP, and nothing
    # in the codebase ever called them: not a scheduled job, not the
    # frontend. Meanwhile NotificationCenter.tsx shipped a settings
    # toggle for each of the four. Switches for alarms that did not
    # fire — and the hot-lead alert is one of them, so a lead could
    # arrive scored 90 and the system stayed silent.
    #
    # Cadence: the urgent check runs at URGENT_LOOKBACK_MINUTES so a
    # trigger cannot age out of the window between passes; it is cheap
    # because check_urgent_for_all pre-filters platform-wide before
    # touching any tenant. The three briefs are cron in UTC — 13:00 is
    # 9am ET / 6am PT, the same compromise push_notifications already
    # makes, and businesses do not store a timezone yet (Arc note in
    # push_notifications). Per-business local time is the follow-on.
    #
    # Kill switch: NOTIF_JOBS=off.
    if (os.environ.get("NOTIF_JOBS") or "on").strip().lower() != "off":
        try:
            import notification_engine as _notif
            scheduler.add_job(g("notif_urgent_check", _notif.check_urgent_for_all),
                              "interval", minutes=_notif.URGENT_LOOKBACK_MINUTES,
                              id="notif_urgent_check")
            scheduler.add_job(g("notif_morning_brief", _notif.generate_morning_brief_for_all),
                              "cron", hour=13, minute=5, id="notif_morning_brief")
            # The setup brief on a launching business's own clock
            # (setup_brief.py). Hourly at :35, never :05, so it can't
            # race the morning tick into writing two briefs.
            scheduler.add_job(g("notif_setup_brief", _notif.setup_brief_local_morning_tick),
                              "cron", minute=35, id="notif_setup_brief")
            scheduler.add_job(g("notif_midday_ping", _notif.generate_midday_ping_for_all),
                              "cron", hour=17, minute=5, id="notif_midday_ping")
            scheduler.add_job(g("notif_evening_summary", _notif.generate_evening_summary_for_all),
                              "cron", hour=23, minute=5, id="notif_evening_summary")
            # THE LEAD ARC PR 5 — the lead nobody answered. Hourly, but
            # it raises at most ONE alert per business per DAY and only
            # inside waking hours. The frequency is so the first alert
            # lands soon after the threshold is crossed, not so the
            # practitioner gets reminded twelve times.
            scheduler.add_job(g("notif_unanswered_leads", _notif.unanswered_lead_sweep),
                              "interval", hours=1, id="notif_unanswered_leads")
        except Exception as e:
            print(f"   [warn] notification engine jobs not scheduled: {e}")
    # Leaders & follow-up (2026-10-17): a church's card handed to a leader
    # is told to them, and a late step climbs the ladder (nudge, pastors,
    # "hand them on?"). Every 10 minutes so a new card reaches its leader
    # soon; each message is sent once (church_follow_up.sweep).
    try:
        import church_follow_up as _cfu
        scheduler.add_job(g("church_follow_up_sweep", _cfu.sweep), "interval", minutes=10,
                          id="church_follow_up_sweep")
    except Exception as e:
        print(f"   [warn] church follow-up sweep not scheduled: {e}")
    # A Welcome Path guest's reply waiting on a person (guest_replies.py,
    # 2026-11-20): one the quiet hours held is told, a day later the caller
    # is reminded once, three days later the office's alert once. A hold
    # never ends by itself. GUEST_PATH=off: reads nothing.
    try:
        import guest_replies as _guest_replies
        scheduler.add_job(g("guest_replies_sweep", _guest_replies.sweep), "interval", minutes=10,
                          id="guest_replies_sweep", max_instances=1)
    except Exception as e:
        print(f"   [warn] guest replies sweep not scheduled: {e}")
    # The Welcome Path after week one (2026-11-20): the two roads' texts
    # (came back, not yet, the church's next step, the door is open), the
    # held texts once a reply is answered, and Saturday's heads-up to the
    # greeters and the kids desk. Each send claimed first and read again
    # (guest_path_weeks.sweep_tick); GUEST_PATH=off sends nothing.
    try:
        import guest_path_weeks as _gpw
        scheduler.add_job(g("guest_path_weeks_sweep", _gpw.sweep_tick), "interval", minutes=15,
                          id="guest_path_weeks_sweep")
    except Exception as e:
        print(f"   [warn] guest path weeks sweep not scheduled: {e}")
    # Prayer & care handed to an office login (2026-11-18, Kevin: "build the
    # heads-up and due time for logins"): the login hears once, two minutes
    # after the hand-off; when it's due they're reminded, a day late whoever
    # handed it hears, three days late the office is asked to hand it on.
    # Never the request's words (care_handoff.sweep_tick; CARE_HEADS_UP=off
    # sends nothing). Before APPLY-2026-11-18-care-login-due.sql it reads
    # nothing it can use and does nothing.
    try:
        import care_handoff as _care_handoff
        scheduler.add_job(g("care_handoff_sweep", _care_handoff.sweep_tick), "interval", minutes=5,
                          id="care_handoff_sweep")
    except Exception as e:
        print(f"   [warn] care hand-off sweep not scheduled: {e}")
    # Sunday check-in (2026-10-17): from two days before, each church's
    # coming service has its occasion in Services & Events, so the Kids
    # kiosk and Attendance find it on Sunday morning (church_checkin.sweep).
    try:
        import church_checkin as _cck
        scheduler.add_job(g("church_checkin_sweep", _cck.sweep), "interval", hours=1,
                          id="church_checkin_sweep")
    except Exception as e:
        print(f"   [warn] church check-in sweep not scheduled: {e}")
    # Shepherding, round 2 (2026-10-18): a care need reaches the family's
    # shepherd within the hour; on Monday morning (the church's clock)
    # drifting families, the chain a week with no reach climbs, birthdays
    # and the Lead Pastor's brief. Each email once (church_shepherd_signals).
    try:
        import church_shepherd_signals as _css
        scheduler.add_job(g("church_shepherd_sweep", _css.sweep), "interval", hours=1,
                          id="church_shepherd_sweep")
    except Exception as e:
        print(f"   [warn] church shepherding sweep not scheduled: {e}")
    # My tasks for leaders (2026-10-27): a task the office handed to a leader
    # is emailed to them within the hour, and one past due goes up once, in
    # the church's morning, to whoever the leader answers to. Each claimed
    # before it's sent, so it's sent once (church_leader_tasks.sweep_tick).
    # CHURCH_LEADER_TASKS is read here, on the worker, too.
    try:
        import church_leader_tasks as _clt
        scheduler.add_job(g("church_leader_tasks_sweep", _clt.sweep_tick), "interval", hours=1,
                          id="church_leader_tasks_sweep")
    except Exception as e:
        print(f"   [warn] leader tasks sweep not scheduled: {e}")
    # A task handed to an office login reaches them (2026-11-01): told once
    # by email and push; past due, it goes up once, in the church's morning,
    # to whoever handed it and the Executive Pastor (church_office_tasks).
    try:
        import church_office_tasks as _cot
        scheduler.add_job(g("church_office_tasks_sweep", _cot.sweep_tick), "interval", hours=1,
                          id="church_office_tasks_sweep")
    except Exception as e:
        print(f"   [warn] office tasks sweep not scheduled: {e}")
    # The Executive Pastor's Monday roll-up (2026-11-02): in each church's
    # Monday morning, its own clock, one email and a push to each Manager over
    # the lanes, with who's late on what and what's due this week. Claimed once
    # per church per ISO week (church_team_week; CHURCH_TEAM_ROLLUP, read here
    # on the worker too).
    try:
        import church_team_week as _ctw
        scheduler.add_job(g("church_team_rollup", _ctw.rollup_tick), "interval", hours=1,
                          id="church_team_rollup")
    except Exception as e:
        print(f"   [warn] team roll-up not scheduled: {e}")
    # Church assignments (2026-11-12): a stuck item sent up is told once to
    # whoever it went to, and an open item whose check now passes is ticked
    # off (church_assignments.sweep_tick; CHURCH_ASSIGNMENTS, read here on the
    # worker too).
    try:
        import church_assignments as _cas
        scheduler.add_job(g("church_assignments_sweep", _cas.sweep_tick), "interval", hours=1,
                          id="church_assignments_sweep")
    except Exception as e:
        print(f"   [warn] assignments sweep not scheduled: {e}")
    # From the office (2026-11-12): what the office sent a leader is told by
    # one email a person a sweep (church_handovers.sweep_tick;
    # CHURCH_ASSIGNMENTS, read here on the worker too).
    try:
        import church_handovers as _cho
        scheduler.add_job(g("church_handovers_sweep", _cho.sweep_tick), "interval", hours=1,
                          id="church_handovers_sweep")
    except Exception as e:
        print(f"   [warn] hand-overs sweep not scheduled: {e}")
    # The office's missing tells (2026-11-21, Love City's connection map): a
    # closed count, a pay-back request, a room request and its answer, a
    # leader's yes, a sermon draft, Sunday's missing count, an event with no
    # flyer, each told once to whoever does that job (church_tells.sweep_tick;
    # CHURCH_TELLS, read here on the worker too).
    try:
        import church_tells as _ctl
        scheduler.add_job(g("church_tells_sweep", _ctl.sweep_tick), "interval", minutes=30,
                          id="church_tells_sweep")
    except Exception as e:
        print(f"   [warn] church tells sweep not scheduled: {e}")
    # The leaders schedule (2026-11-18): an ask to be away, and its answer,
    # are told once; one nudge after three days; a waiting ask follows whoever
    # is over the asker now; a private reason is cleared 90 days after the
    # last day (church_schedule_tell.sweep_tick; CHURCH_SCHEDULE, read here on
    # the worker too). Nothing is read while the switch is off, and before
    # supabase/APPLY-2026-11-19-church-schedule.sql only whether its tables
    # are there.
    try:
        import church_schedule_tell as _cst
        scheduler.add_job(g("church_schedule_sweep", _cst.sweep_tick), "interval", hours=1,
                          id="church_schedule_sweep")
    except Exception as e:
        print(f"   [warn] leaders schedule sweep not scheduled: {e}")
    # ChurchSavvy's countdown that starts by itself (2026-11-14, Kevin: "a pre
    # service clock starts it that a person can set"): every minute, each
    # church's countdown times that have come go up on its screens, once a day,
    # never over a booth that is running something (worship_count_auto).
    try:
        import worship_count_auto as _wca
        scheduler.add_job(g("worship_count_auto", _wca.sweep_tick), "interval", minutes=1,
                          id="worship_count_auto")
    except Exception as e:
        print(f"   [warn] ChurchSavvy countdown times not scheduled: {e}")
    # Church mail (2026-11-14, Kevin on the mock: "I love the design. lets
    # build it"): new-mail alerts that waited out a church's quiet hours (or
    # missed the at-once send), every 2 minutes; Trash older than 30 days,
    # every 6 hours (church_mail_alerts).
    try:
        import church_mail_alerts as _cma
        scheduler.add_job(g("church_mail_alert_sweep", _cma.sweep), "interval", minutes=2,
                          id="church_mail_alert_sweep")
        scheduler.add_job(g("church_mail_trash_sweep", _cma.trash_sweep), "interval", hours=6,
                          id="church_mail_trash_sweep")
    except Exception as e:
        print(f"   [warn] church mail sweeps not scheduled: {e}")
    # Homework files nothing points at any more (a deleted homework, student
    # or class; an attach that never landed) leave the private bucket once a
    # day (academy_work.sweep_tick).
    try:
        import academy_work as _academy_work
        scheduler.add_job(g("academy_work_sweep", _academy_work.sweep_tick), "cron",
                          hour=9, minute=15, id="academy_work_sweep")
    except Exception as e:
        print(f"   [warn] homework file sweep not scheduled: {e}")
    # A church group's news by email: a leader's post an hour old, to the
    # members who asked and haven't opened it (group_email.sweep_tick).
    try:
        import group_email as _group_email
        scheduler.add_job(g("group_email_followup", _group_email.sweep_tick), "interval",
                          minutes=15, id="group_email_followup")
    except Exception as e:
        print(f"   [warn] group email follow-up not scheduled: {e}")
    # A Board post scheduled for later goes out at its time (group_post_later).
    try:
        import group_post_later as _group_post_later
        scheduler.add_job(g("group_post_later", _group_post_later.sweep_tick), "interval",
                          minutes=5, id="group_post_later")
    except Exception as e:
        print(f"   [warn] scheduled group posts not scheduled: {e}")
    # This week's study: each group's draft questions from Sunday's message,
    # for its leaders to post (group_study.sweep_tick; once per group per
    # message).
    try:
        import group_study as _group_study
        scheduler.add_job(g("group_study_drafts", _group_study.sweep_tick), "interval",
                          minutes=30, id="group_study_drafts")
    except Exception as e:
        print(f"   [warn] group study drafts not scheduled: {e}")
    # Event sign-ups: holds and waitlist offers that ran out give their
    # places back, and the waitlist moves (church_event_signups.sweep_tick).
    try:
        import church_event_signups as _event_signups
        scheduler.add_job(g("event_signups_sweep", _event_signups.sweep_tick), "interval",
                          minutes=5, id="event_signups_sweep")
    except Exception as e:
        print(f"   [warn] event sign-ups sweep not scheduled: {e}")
    # Celebrations: once a church's clock passes 7 AM, today's birthdays and
    # anniversaries (only people who said yes) go up on its News
    # (celebrations.sweep_tick; one post per person per day).
    try:
        import celebrations as _celebrations
        scheduler.add_job(g("celebrations_today", _celebrations.sweep_tick), "interval",
                          minutes=30, id="celebrations_today")
    except Exception as e:
        print(f"   [warn] celebrations not scheduled: {e}")
    # News alerts: a post rings when it goes up (a scheduled one when its time
    # comes), the 9 AM note about birthdays in your groups, Saturday's email
    # (news_alerts.sweep_tick; each once).
    try:
        import news_alerts as _news_alerts
        scheduler.add_job(g("news_alerts", _news_alerts.sweep_tick), "interval",
                          minutes=15, id="news_alerts")
    except Exception as e:
        print(f"   [warn] news alerts not scheduled: {e}")
    # News reaching the rest: an important post texted to the people without
    # the app who said yes, emailed to the others; one held through quiet
    # hours or scheduled goes when its time comes (news_reach.sweep_tick; once).
    try:
        import news_reach as _news_reach
        scheduler.add_job(g("news_reach", _news_reach.sweep_tick), "interval",
                          minutes=15, id="news_reach")
    except Exception as e:
        print(f"   [warn] news reach not scheduled: {e}")
    # ChurchSavvy Planning: asks, a nudge, covers and the reminders before a
    # Sunday reach people (sunday_serving_alerts.sweep_tick; each once, never
    # in quiet hours; churches that switched Serving on).
    # ChurchSavvy's ministries: Wednesday's "anything for Sunday?" to each
    # leader who wants it (worship_ministries.sweep_tick; once a week).
    try:
        import worship_ministries as _ministries
        scheduler.add_job(g("ministry_reminders", _ministries.sweep_tick), "interval",
                          minutes=30, id="ministry_reminders")
    except Exception as e:
        print(f"   [warn] ministry reminders not scheduled: {e}")
    try:
        import sunday_serving_alerts as _serving_alerts
        scheduler.add_job(g("serving_alerts", _serving_alerts.sweep_tick), "interval",
                          minutes=15, id="serving_alerts")
    except Exception as e:
        print(f"   [warn] serving alerts not scheduled: {e}")
    # An event's volunteers (2026-11-21): an ask for the serving teams, and its
    # answer, told once each from the ask's own ledger when the write couldn't
    # (quiet hours, a send that failed) (event_volunteers.sweep_tick;
    # EVENT_VOLUNTEERS, read here on the worker too). Nothing is read while the
    # switch is off, and before supabase/APPLY-2026-11-21-event-volunteers.sql
    # only whether its column and table are there.
    try:
        import event_volunteers as _event_volunteers
        scheduler.add_job(g("event_volunteers_sweep", _event_volunteers.sweep_tick), "interval",
                          minutes=15, id="event_volunteers_sweep")
    except Exception as e:
        print(f"   [warn] event volunteers sweep not scheduled: {e}")
    # Class-night reminders: a few hours before each live class, its students
    # by email and a church's member app by its "Class nights" notification
    # (academy_reminders.sweep_tick; each night once).
    try:
        import academy_reminders as _academy_reminders
        scheduler.add_job(g("academy_class_reminders", _academy_reminders.sweep_tick), "interval",
                          minutes=15, id="academy_class_reminders")
    except Exception as e:
        print(f"   [warn] class reminders not scheduled: {e}")
    # Class nights after they end: a church's night counted in its
    # attendance as its own occasion, and the slides to who missed it when
    # the teacher asked (academy_class_nights.sweep_tick; each night once).
    try:
        import academy_class_nights as _academy_class_nights
        scheduler.add_job(g("academy_class_nights", _academy_class_nights.sweep_tick), "interval",
                          minutes=10, id="academy_class_nights")
    except Exception as e:
        print(f"   [warn] class nights not scheduled: {e}")
    # THE LEAD ARC PR 4 (2026-08-14) — the first-response clock.
    #
    # Nothing measured how long a lead waited before anyone answered.
    # This derives it from the records the outbound paths already leave
    # — an outbound SMS, an agent_queue row marked sent, a spine event,
    # a session, a status moved off 'lead' — rather than stamping it at
    # six send sites, one of which is the FRONTEND. A missed call site
    # would read as a lead nobody ever answered, and a false alarm is
    # the fastest way to teach someone to ignore a real one.
    #
    # Every 15 minutes: fresh enough for an alarm measured in hours, and
    # unanswered leads are re-scanned every pass on purpose, because a
    # response can still arrive. Kill switch: LEAD_RESPONSE_JOB=off.
    if (os.environ.get("LEAD_RESPONSE_JOB") or "on").strip().lower() != "off":
        try:
            import lead_response as _lead_response
            scheduler.add_job(g("lead_response_reconcile",
                                _lead_response.reconcile_tick),
                              "interval", minutes=15,
                              id="lead_response_reconcile")
        except Exception as e:
            print(f"   [warn] lead response reconcile not scheduled: {e}")
    # THE REORDER BRAIN (2026-08-18) — stock at/below its per-offering
    # reorder point raises ONE Chief notification per business whose tap
    # drafts the purchase order. Hourly so the alert lands soon after the
    # crossing, but a 72h dedup + the reorder_pending_at stamp mean a
    # standing condition never nags. Waking-hours guard inside.
    # Kill switch: REORDER_SWEEP=off.
    if (os.environ.get("REORDER_SWEEP") or "on").strip().lower() != "off":
        try:
            import reorder_engine as _reorder
            scheduler.add_job(g("reorder_sweep",
                                _reorder.low_stock_reorder_sweep),
                              "interval", hours=1, id="reorder_sweep")
        except Exception as e:
            print(f"   [warn] reorder sweep not scheduled: {e}")
    # Chief Layers arc (2026-07-09) — the weekly longitudinal insight
    # engine (Opus lane; eligibility + cadence + per-tick cap inside).
    # Kill switch: CHIEF_INSIGHTS=off.
    try:
        import chief_insights as _chief_insights
        scheduler.add_job(g("chief_insights", _chief_insights.insights_tick),
                          "interval", hours=6, id="chief_insights")
    except Exception as e:
        print(f"   [warn] chief insights job not scheduled: {e}")
    # Feed 2 (LAYER_TWO_ARCHITECTURE §6, 2026-07-27) — the cross-account
    # distillation job: what businesses in a vertical teach Chief becomes
    # knowledge the next business in that vertical starts with. Daily, one
    # vertical per run (spend stays flat as verticals multiply). The
    # k-anonymity floor and the per-business contribution toggle live
    # inside vertical_distill. Kill switch: FEED2=off.
    try:
        import vertical_distill as _vdistill
        scheduler.add_job(g("feed2_distill", _vdistill.tick),
                          "interval", hours=24, id="feed2_distill")
    except Exception as e:
        print(f"   [warn] feed2 distillation job not scheduled: {e}")
    # Feed 1 and Feed 1b → rows. Both project Python source-of-truth into
    # vertical_knowledge; both are diff-first, so the steady state is one
    # cheap read per vertical and no embeddings.
    #
    # CRON, NOT INTERVAL — and that is the whole point of this block.
    #
    # An interval job's first run is now+interval and the clock restarts
    # with the process. stagger_long_interval_first_runs() exists to fix
    # exactly that, and it does: it hands every long-interval job an
    # explicit next_run_time at boot. But the slots are
    # STAGGER_SLOT_MINUTES apart and CUMULATIVE, so a job late in the
    # registration order gets ~20-25 minutes, not two. On 2026-08-31 the
    # worker armed twelve jobs; vertical_curate was eleventh, came due at
    # 11:16:32, and a merge redeployed the worker at 11:16:09 — twenty
    # three seconds early. Its sibling vertical_seed, one slot and two
    # minutes ahead, fired and wrote its rows. The stagger did not fail;
    # it shrank the starvation window from 168h to ~24min, which is still
    # shorter than the gap between merges on a busy afternoon.
    #
    # A cron trigger has a real wall-clock time, so a redeploy does not
    # reset it — and stagger_long_interval_first_runs deliberately skips
    # cron jobs for that reason. DAILY rather than weekly because the job
    # is nearly free when there is nothing new, and because a weekly
    # cadence means an edit to a profile or playbook can sit a week before
    # it reaches Chief. Offset by ten minutes so the two never contend.
    #
    # Kill switch (both): VERTICAL_KNOWLEDGE=off.
    try:
        import vertical_knowledge as _vk
        scheduler.add_job(g("vertical_seed", _vk.seed_tick),
                          "cron", hour=4, minute=10, id="vertical_seed")
    except Exception as e:
        print(f"   [warn] vertical seed job not scheduled: {e}")
    # Feed 1b differs from the seeder in one way that matters: these rows
    # are RETRIEVED. build_vertical_learned_block reads curated + learned,
    # so this tick is the step that makes an edit to vertical_playbook
    # actually reach Chief — which is why it is the one that must not be
    # starved.
    try:
        import vertical_playbook as _vpb
        scheduler.add_job(g("vertical_curate", _vpb.curate_tick),
                          "cron", hour=4, minute=20, id="vertical_curate")
    except Exception as e:
        print(f"   [warn] vertical curate job not scheduled: {e}")
    # One calendar (2026-07-10) — mirror bookings into sessions so the
    # calendar, Chief's context, and SMS reminders all see them.
    # Kill switch: BOOKING_SESSION_SYNC=off.
    try:
        from booking_widget_router import booking_session_sync_tick as _bsync
        scheduler.add_job(g("booking_session_sync", _bsync),
                          "interval", minutes=10, id="booking_session_sync")
    except Exception as e:
        print(f"   [warn] booking-session sync not scheduled: {e}")
    # Square trial copies stay separate from native bookings, sessions and reminders.
    try:
        import square_booking_sync as _square_sync
        scheduler.add_job(g('square_booking_sync', _square_sync.sync_due_tick),
                          'interval', minutes=1, id='square_booking_sync', max_instances=1)
    except Exception:
        print('   [warn] Square booking sync not scheduled')
    # Outside calendars (2026-09-26): re-read every connected private
    # calendar feed so its busy times keep blocking slots. The tick looks
    # every 5 minutes; each feed is due 15 minutes after its last sync
    # (longer after failures). Leader-gated here, and each feed is also
    # claimed row-by-row, so a "Sync now" on another replica never
    # interleaves. Kill switch: CALENDAR_FEEDS_SYNC=off.
    try:
        import outside_calendar as _outside_calendar
        scheduler.add_job(g("calendar_feed_sync", _outside_calendar.sync_due_tick),
                          "interval", minutes=5, id="calendar_feed_sync", max_instances=1)
    except Exception as e:
        print(f"   [warn] calendar feed sync not scheduled: {e}")
    # Owner-only marketing: local schedules, exact content approval, Buffer delivery.
    try:
        import platform_marketing as _marketing
        scheduler.add_job(g("platform_marketing_due", _marketing.due_tick),
                          "interval", minutes=1, id="platform_marketing_due", max_instances=1)
        from platform_marketing_campaigns import metrics_tick
        scheduler.add_job(g("platform_marketing_metrics", metrics_tick),
                          "interval", hours=1, id="platform_marketing_metrics", max_instances=1)
        scheduler.add_job(g("platform_marketing_status", _marketing.reconcile_tick),
                          "interval", minutes=10, id="platform_marketing_status", max_instances=1)
        # Plans the week on Monday morning (ET); drafts only. MARKETING_ENGINE=off stops it.
        from marketing_engine import engine_tick
        scheduler.add_job(g("platform_marketing_engine", engine_tick),
                          "interval", hours=1, id="platform_marketing_engine", max_instances=1)
    except Exception as e:
        print(f"   [warn] platform marketing not scheduled: {e}")
    # The marketing desk for every business (marketing suite B5): send due
    # approved posts through Post for Me every minute; watch how each went
    # every 5 minutes and tell the owner once per problem. Both do nothing
    # while MARKETING_DESK_PUBLISHING=off (on when unset since 2026-10-08).
    try:
        import business_marketing_dispatch as _business_marketing
        scheduler.add_job(g("business_marketing_due", _business_marketing.due_tick),
                          "interval", minutes=1, id="business_marketing_due", max_instances=1)
        scheduler.add_job(g("business_marketing_delivery", _business_marketing.delivery_tick),
                          "interval", minutes=5, id="business_marketing_delivery", max_instances=1)
    except Exception as e:
        print(f"   [warn] business marketing sending not scheduled: {e}")
    # The weekly suggestion and the weekly plan for every business (marketing
    # suite B8, B9): hourly, write one suggested post, or a five-post week
    # (drafts), for each business that is due, on its own clock; every
    # minute, write the ones owners asked for; every 2 minutes, put each
    # finished flyer on its week's post and tell the owner once the week has
    # settled; every 15 minutes, pull an open-chairs post (Boss, B11) whose
    # chairs booked before it went out. All cover every business unless
    # MARKETING_DESK is "off" or a list of ids (open to all since 2026-10-08).
    try:
        import business_marketing_planner as _marketing_planner
        scheduler.add_job(g("business_marketing_suggest", _marketing_planner.marketing_tick),
                          "interval", hours=1, id="business_marketing_suggest", max_instances=1)
        scheduler.add_job(g("business_marketing_requests", _marketing_planner.manual_tick),
                          "interval", minutes=1, id="business_marketing_requests", max_instances=1)
        scheduler.add_job(g("business_marketing_designs", _marketing_planner.marketing_design_tick),
                          "interval", minutes=2, id="business_marketing_designs", max_instances=1)
        scheduler.add_job(g("business_marketing_openings_watch", _marketing_planner.openings_watch_tick),
                          "interval", minutes=15, id="business_marketing_openings_watch", max_instances=1)
    except Exception as e:
        print(f"   [warn] business marketing suggestions not scheduled: {e}")
    # "Schedule anything" (2026-07-10) — Chief's deferred actions:
    # every minute, execute due chief_scheduled_actions rows through
    # the same ACTION_HANDLERS registry. Kill switch: CHIEF_SCHEDULER=off.
    try:
        import chief_scheduler as _chief_sched
        scheduler.add_job(g("chief_scheduled", _chief_sched.due_tick),
                          "interval", minutes=1, id="chief_scheduled")
    except Exception as e:
        print(f"   [warn] chief scheduled-actions job not scheduled: {e}")
    try:
        import media_library as _media_library
        scheduler.add_job(g("media_library", _media_library.tick),
                          "interval", seconds=30, id="media_library", max_instances=1)
    except Exception as e:
        print(f"   [warn] media processing not scheduled: {e}")
    # Find my best clips (2026-10-05): follow one run on the clip service;
    # a run outlives an API restart (the next claim resumes it). The sweep
    # applies the storage rules (recordings 7 days after their clips,
    # skipped clips after 30). Switch: CLIP_FINDER (on unless =off).
    try:
        import clip_finder as _clip_finder
        scheduler.add_job(g("clip_finder", _clip_finder.tick),
                          "interval", seconds=15, id="clip_finder", max_instances=1)
        scheduler.add_job(g("clip_finder_sweep", _clip_finder.sweep_tick),
                          "interval", hours=6, id="clip_finder_sweep", max_instances=1)
        # Covers designed along with the clips (2026-10-06): a run that asked
        # for them gets its best clips covered once it completes.
        import clip_covers as _clip_covers
        scheduler.add_job(g("clip_covers", _clip_covers.cover_tick),
                          "interval", seconds=30, id="clip_covers", max_instances=1)
    except Exception as e:
        print(f"   [warn] clip finder not scheduled: {e}")
    try:
        import video_studio_worker as _video_studio_worker
        scheduler.add_job(_video_studio_worker.tick, 'interval', seconds=8, id='video_studio', max_instances=1)
    except Exception as e:
        print(f'   [warn] video studio processing not scheduled: {e}')
    # Chief jobs recovery (2026-09-04): the boot sweep's twin, for the
    # deploy that happens on another replica or mid-build. Reads the
    # heartbeat; marks dead rows failed-retryable; never retries.
    try:
        import chief_jobs as _chief_jobs_mod
        scheduler.add_job(g("chief_jobs_recover", _chief_jobs_mod.recover_tick),
                          "interval", minutes=5, id="chief_jobs_recover")
    except Exception as e:
        print(f"   [warn] chief jobs recovery tick not scheduled: {e}")
    # The standing agent (2026-09-04): every two minutes, for businesses
    # that opted in, act on the events that arrived since the last look
    # — through the same tools and the same door as a chat turn, marked
    # unattended. Leads and bookings do not wait for this: event_spine
    # nudges the agent within a minute (chief_agent.FAST_EVENT_TYPES);
    # this sweep is the net under that. Quiet ticks cost one indexed
    # read. Kill switch: CHIEF_AGENT=off.
    try:
        import chief_agent as _chief_agent
        scheduler.add_job(g("chief_agent", _chief_agent.agent_tick),
                          "interval", minutes=2, id="chief_agent")
    except Exception as e:
        print(f"   [warn] chief agent tick not scheduled: {e}")
    # Assignments (2026-09-04): every fifteen minutes, measure each
    # open assignment with a plain read and think — a model turn —
    # only on the ones where progress moved or hours have passed.
    # Same switch as the standing agent. Kill switch: CHIEF_ASSIGNMENTS=off.
    try:
        import chief_assignments as _chief_assignments
        scheduler.add_job(g("chief_assignments", _chief_assignments.assignments_tick),
                          "interval", minutes=15, id="chief_assignments")
    except Exception as e:
        print(f"   [warn] chief assignments tick not scheduled: {e}")
    # Cases (2026-10-05): every six hours, check the cases whose day has
    # come with a plain read (no model) and tell the owner once what the
    # records show against the forecast. Kill switch: CHIEF_CASES=off.
    try:
        import chief_cases as _chief_cases
        scheduler.add_job(g("chief_cases", _chief_cases.cases_tick),
                          "interval", hours=6, id="chief_cases")
    except Exception as e:
        print(f"   [warn] chief cases tick not scheduled: {e}")
    # Proposals with a life (2026-09-04): hourly, expire the drafts
    # nobody approved in time (any hour) and remind about the ones
    # waiting (waking hours, once per proposal, once per business per
    # twelve hours). Fail-soft until the agent_queue columns exist.
    try:
        import proposal_life as _proposal_life
        scheduler.add_job(g("proposal_life", _proposal_life.proposals_tick),
                          "interval", hours=1, id="proposal_life")
    except Exception as e:
        print(f"   [warn] proposal life tick not scheduled: {e}")
    # The outcome ledger (2026-09-04): every six hours, fill in what
    # came of Chief's moves with plain reads, and tell a practitioner
    # once when a proposal verb retires. Kill switch: OUTCOME_LEDGER=off.
    try:
        import outcome_ledger as _outcome_ledger
        scheduler.add_job(g("outcome_ledger", _outcome_ledger.outcomes_tick),
                          "interval", hours=6, id="outcome_ledger")
    except Exception as e:
        print(f"   [warn] outcome ledger tick not scheduled: {e}")
    # The nightly brain pass (Layer Two, 2026-10-11): for each business with
    # activity since its last pass, one capped Haiku call writes the digest
    # and up to two rule proposals for the owner's queue. Read and propose
    # only. Kill switch: CHIEF_BRAIN_PASS=off.
    try:
        import chief_brain_pass as _brain_pass
        scheduler.add_job(g("brain_pass", _brain_pass.nightly_tick),
                          "cron", hour=7, minute=40, id="brain_pass", max_instances=1)
    except Exception as e:
        print(f"   [warn] brain pass not scheduled: {e}")
    # Chief's week (2026-09-04): Monday, after the morning brief — what
    # Chief did on its own, what came of it, what is waiting. Counted
    # from the ledger; no model. Kill switch: CHIEF_WEEK=off.
    try:
        import chief_week as _chief_week
        scheduler.add_job(g("chief_week", _chief_week.weekly_tick),
                          "cron", day_of_week="mon", hour=13, minute=30, id="chief_week")
    except Exception as e:
        print(f"   [warn] chief week job not scheduled: {e}")
    # Standing permissions (2026-09-04): every minute, release the
    # proposals whose two-minute window closed without a Stop — through
    # the same door an approval uses, on surface "standing". Kill
    # switch: STANDING_PERMISSIONS=off (nothing files with a release
    # time either; every proposal waits for a tap).
    try:
        import standing_permissions as _standing
        scheduler.add_job(g("standing_release", _standing.release_tick),
                          "interval", minutes=1, id="standing_release")
    except Exception as e:
        print(f"   [warn] standing release tick not scheduled: {e}")
    # Shared rate windows (2026-09-04): drop rows nobody touched for as
    # long as the longest limit (at least a day), and re-arm the shared path so a migration applied after boot
    # is picked up without a restart.
    try:
        import rate_limit as _rl
        async def _rate_purge_tick():
            import asyncio as _aio
            n = await _aio.to_thread(_rl.purge_shared)
            if n:
                print(f"   [rate_limit] purged {n} idle window(s)")
        scheduler.add_job(g("rate_windows_purge", _rate_purge_tick),
                          "interval", hours=1, id="rate_windows_purge")
    except Exception as e:
        print(f"   [warn] rate window purge not scheduled: {e}")
    # Campaigns Phase 1 (2026-07-21) — execute due campaign touches
    # through the shared email/SMS rails (suppression + consent + quiet
    # hours inside). Kill switch: CAMPAIGNS=off.
    try:
        import campaigns_router as _campaigns
        scheduler.add_job(g("campaigns_tick", _campaigns.campaigns_tick),
                          "interval", minutes=1, id="campaigns_tick")
    except Exception as e:
        print(f"   [warn] campaigns sweep not scheduled: {e}")
    # Outreach journeys (2026-10-09): the review ask, win-back, rebook and
    # birthday notes a business switched on, by email (texts only with
    # marketing consent and JOURNEY_TEXTS=on). Kill switch: JOURNEYS=off.
    try:
        import outreach_journeys as _journeys
        scheduler.add_job(g("journeys_tick", _journeys.journeys_tick),
                          "interval", minutes=30, id="journeys_tick")
    except Exception as e:
        print(f"   [warn] journeys sweep not scheduled: {e}")
    # Refer a friend (2026-10-11): a regular's thank-you code once the
    # friend's visit is paid, sent in daytime. Kill switch: REFER_A_FRIEND=off.
    try:
        import refer_a_friend as _referral
        scheduler.add_job(g("referral_tick", _referral.rewards_tick),
                          "interval", minutes=15, id="referral_tick")
    except Exception as e:
        print(f"   [warn] referral sweep not scheduled: {e}")
    # Texting under each business's own name (ISV step 3, 2026-10-11): each
    # registration on its way to Twilio, moved along and the owner told.
    try:
        import texting_registration as _texting_reg
        # A run that starts late still runs (APScheduler's default grace is one
        # second, and sixteen 15-minute jobs fire at the same instant): on
        # 2026-12-01 a church's campaign sat unsent for hours with no sign
        # of a run. Each run now says what it did (texting sweep: ... lines).
        scheduler.add_job(g("texting_registration_sweep", _texting_reg.sweep_tick),
                          "interval", minutes=15, id="texting_registration_sweep",
                          misfire_grace_time=600, coalesce=True, max_instances=1)
        # A church a week past getting its number with no registration sent:
        # its owner told once (2026-11-22; TEXTING_REGISTRATION_REMINDER=off).
        scheduler.add_job(g("texting_registration_reminder", _texting_reg.remind_tick),
                          "interval", hours=1, id="texting_registration_reminder")
    except Exception as e:
        print(f"   [warn] texting registration sweep not scheduled: {e}")
    # Chief Layers arc — trusted-autonomy sweep: executes pending
    # proposals ONLY in categories the practitioner explicitly granted
    # after graduation (Trust Track). Kill switch: TRUSTED_AUTONOMY=off.
    # Watchdog arc (2026-07-11) — the system watches itself hourly:
    # services, DB latency, webhook backlog, ticket/build load, error
    # pressure; criticals push to the platform owner's phone (deduped).
    # Kill switch: PLATFORM_WATCHDOG=off.
    try:
        import platform_watchdog as _watchdog
        scheduler.add_job(g("platform_watchdog", _watchdog.watchdog_tick),
                          "interval", hours=1, id="platform_watchdog")
    except Exception as e:
        print(f"   [warn] platform watchdog not scheduled: {e}")
    # Prepaid balances (prepaid_watch.py): Twilio's balance and this month's
    # Anthropic spend against a budget, every three hours on the clock (a
    # cron, so a deploy never resets the wait). Kevin is told on his phone
    # and by email before either runs dry. PREPAID_WATCH=off stops it.
    try:
        import prepaid_watch as _prepaid
        scheduler.add_job(g("prepaid_watch", _prepaid.tick),
                          "cron", hour="*/3", minute=35, id="prepaid_watch")
    except Exception as e:
        print(f"   [warn] prepaid watch not scheduled: {e}")
    try:
        from rules_router import trusted_sweep_tick as _trusted_tick
        scheduler.add_job(g("trusted_proposals", _trusted_tick),
                          "interval", minutes=10, id="trusted_proposals")
    except Exception as e:
        print(f"   [warn] trusted autonomy sweep not scheduled: {e}")
    # Balance surface (2026-07-31) — nightly drawdown sweep: yesterday's
    # completed sessions each consume one prepaid session (idempotent via
    # ledger session_id) + expiry warnings. Kill switch: BALANCE_SWEEP=off.
    try:
        import balance_sweep as _bsweep
        scheduler.add_job(g("balance_sweep", _bsweep.sweep_tick),
                          "cron", hour=9, minute=15, id="balance_sweep")
    except Exception as e:
        print(f"   [warn] balance sweep not scheduled: {e}")
    # Action Ledger Stage 5 (2026-08-07) — anchor every tenant that has
    # unanchored rows, to every configured provider. Two networks protect
    # against one failing; they do nothing about the likeliest failure,
    # which was nobody anchoring at all. A gap cannot be repaired later —
    # you cannot anchor last month at last month's timestamp — so this
    # bounds how long a record can sit unprovable.
    # Kill switch: LEDGER_ANCHOR_SCHEDULE=off. Cadence:
    # LEDGER_ANCHOR_INTERVAL_HOURS (default 6).
    try:
        import anchor_scheduler as _anchor_sched
        import ledger_anchor as _la
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        scheduler.add_job(g("ledger_anchor_sweep", _anchor_sched.sweep_tick),
                          "interval", hours=_la.schedule_interval_hours(),
                          id="ledger_anchor_sweep",
                          # AN INTERVAL JOB'S FIRST RUN IS now + interval,
                          # and the timer restarts with the process. On a
                          # repo that deploys several times a day, a 6h
                          # interval would be reset before it ever fired —
                          # the sweep would exist and never run once. An
                          # explicit first run a few minutes after boot is
                          # what makes the schedule real. Late enough to
                          # stay out of the boot storm; a no-op anyway when
                          # there is nothing new to anchor, so a redeploy
                          # loop costs two queries a time.
                          next_run_time=_dt.now(_tz.utc) + _td(minutes=3))
        # The Bitcoin upgrade tick — a SEPARATE clock on purpose. The
        # sweep is driven by new ledger activity; this is driven by
        # Bitcoin block times and has work to do even when nothing at
        # all is happening on the platform. Folding it into the sweep
        # would leave a quiet practice's proofs `submitted` forever,
        # which is the exact bug it exists to fix.
        scheduler.add_job(g("ledger_anchor_upgrade", _anchor_sched.upgrade_tick),
                          "interval", hours=1, id="ledger_anchor_upgrade",
                          next_run_time=_dt.now(_tz.utc) + _td(minutes=5))
    except Exception as e:
        print(f"   [warn] ledger anchor sweep not scheduled: {e}")
    # Lifecycle emails: hourly eligibility checks plus welcome recovery tell a
    # practitioner their trial ends soon / has ended. Once per business
    # per email, stamped in businesses.settings; quiet while enforcement
    # is off. Hourly checks allow safe retries inside Resend's 24h key window.
    # Kill switch: LIFECYCLE_EMAILS=off.
    try:
        import lifecycle_emails as _lifecycle
        scheduler.add_job(g("lifecycle_emails", _lifecycle.sweep_tick),
                          "cron", minute=30, id="lifecycle_emails")
        scheduler.add_job(g("welcome_retry", _lifecycle.welcome_retry_tick),
                          "interval", minutes=15, id="welcome_retry")
        # One kind note a month after a church chose to leave
        # (church_win_back.py). Daily at 15:10 server time (UTC on Railway);
        # once per church. WIN_BACK_EMAIL=on turns it on (default off).
        import church_win_back as _win_back
        scheduler.add_job(g("church_win_back", _win_back.tick),
                          "cron", hour=15, minute=10, id="church_win_back")
        scheduler.add_job(g("signup_reminders", _lifecycle.signup_reminders_tick),
                          "cron", minute=5, id="signup_reminders")
        # The week (2026-09-02): day-three and day-seven beats, once each.
        scheduler.add_job(g("week_beats", _lifecycle.week_beats_tick),
                          "cron", minute=45, id="week_beats")
        # The sample church's one note on day 3 (BE-5): a church still looking
        # around its sample, once. Reads nothing while CHURCH_SAMPLE lets
        # nobody in; never reads a sample row.
        scheduler.add_job(g("sample_follow_up", _lifecycle.sample_follow_up_tick),
                          "cron", minute=50, id="sample_follow_up")
        # A failed card (card_failed.py): the first email if a webhook was
        # missed, and the one reminder before the plan pauses. Hourly;
        # once per invoice each. CARD_FAILED_NOTICE=off stops it.
        import card_failed as _card_failed
        scheduler.add_job(g("card_failed_reminders", _card_failed.reminder_tick),
                          "cron", minute=20, id="card_failed_reminders")
        # A yearly or three-monthly plan about to renew (renewal_reminder.py):
        # one email with the day, the amount and where to change or cancel,
        # about 14 days ahead (yearly) or 7 (every three months). Daily at
        # 14:40 server time (UTC on Railway); once per renewal.
        # RENEWAL_REMINDER=off stops it.
        import renewal_reminder as _renewal
        scheduler.add_job(g("renewal_reminders", _renewal.tick),
                          "cron", hour=14, minute=40, id="renewal_reminders")
    except Exception as e:
        print(f"   [warn] lifecycle email sweep not scheduled: {e}")

    # The devotional by text (devotional_daily.py): tomorrow's day, once a
    # person, from 7:30 to 8 PM Eastern. On the clock, every 5 minutes of
    # that half hour, not "every 10 minutes since the worker last booted":
    # 2026-10-28 nobody got Day 4 although the worker was up the whole
    # window. A run that starts late (a busy loop) still runs for 4
    # minutes; the claim keeps a person to one text however many run.
    try:
        import devotional_daily as _devotional_daily
        scheduler.add_job(g("devotional_daily_texts", _devotional_daily.sweep_tick),
                          "cron", **_devotional_daily.SWEEP_CRON,
                          misfire_grace_time=240, coalesce=True, id="devotional_daily_texts")
        # A day whose evening text didn't go, at 9 the next morning.
        scheduler.add_job(g("devotional_daily_morning", _devotional_daily.morning_tick),
                          "cron", **_devotional_daily.MORNING_CRON,
                          misfire_grace_time=240, coalesce=True, id="devotional_daily_morning")
    except Exception as e:
        print(f"   [warn] devotional evening texts not scheduled: {e}")

    # Plan reminders (member_plan_prefs.py): a member's own reminder for a
    # plan, at the quarter hour they picked on the church's clock, once a day,
    # never in quiet hours. On the clock, every quarter hour; PLAN_REMINDERS=off stops it.
    try:
        import member_plan_prefs as _plan_prefs
        scheduler.add_job(g("plan_reminders", _plan_prefs.remind_tick), "cron", minute="0,15,30,45",
                          misfire_grace_time=240, coalesce=True, id="plan_reminders")
    except Exception as e:
        print(f"   [warn] plan reminders not scheduled: {e}")

    # What's New: the old whatsNew.ts keeps flowing into platform_updates
    # (whats_new_ledger.py) until PRs put their updates in their descriptions.
    # Adds what's missing, never overwrites. WHATS_NEW_LEDGER_SYNC=off stops it.
    try:
        import whats_new_ledger as _wn_ledger
        scheduler.add_job(g("whats_new_ledger", _wn_ledger.sync_tick), "cron", minute="7,22,37,52",
                          misfire_grace_time=600, coalesce=True, id="whats_new_ledger")
    except Exception as e:
        print(f"   [warn] What's New ledger sync not scheduled: {e}")

    # The sample church's daily cleanup (sample_church.py, BE-3): deletes the
    # samples whose home now pays or is gone, the ones a deploy left
    # "ending", and the ones idle 60 days. Counts only in the log.
    # Kill switch: SAMPLE_CHURCH_CLEANUP=off.
    try:
        import sample_church as _sample_church
        scheduler.add_job(g("sample_church_cleanup", _sample_church.cleanup_tick),
                          "cron", hour=8, minute=20, coalesce=True,
                          misfire_grace_time=3600, id="sample_church_cleanup")
    except Exception as e:
        print(f"   [warn] sample church cleanup not scheduled: {e}")

    _staggered = stagger_long_interval_first_runs(scheduler)
    if _staggered:
        print(f"   [scheduler] first run armed for {len(_staggered)} long-interval "
              f"job(s): {', '.join(_staggered)}")
    if runs_scheduled_jobs():
        scheduler.start()
    else:
        # Jobs are registered above and simply never fire: an APScheduler
        # that was not started runs nothing. Cheaper and far less
        # error-prone than maintaining a second list of what a web
        # replica may schedule, which would drift the first time somebody
        # adds a job.
        print(f"   [role] {process_role()} — scheduler NOT started; a worker "
              f"replica must be running or NOTHING is scheduled")
    print(f"🚀 KMJ Intake Automation running  [role={process_role()}]")
    print(f"   Owner: {OWNER_NAME} | {BUSINESS_NAME}")
    print(f"   Scheduler: follow-ups hourly + workflow drain every 5 min")
    print(f"   Webhook: POST /webhook/netlify-form")


@app.on_event("shutdown")
async def shutdown():
    # .shutdown() raises SchedulerNotRunningError on a web replica, which
    # would turn every graceful stop into a noisy failed shutdown.
    if scheduler.running:
        scheduler.shutdown()



# ─────────────────────────────────────────────────────────────
# STRATEGIC PULSE — live web research briefing
# ─────────────────────────────────────────────────────────────

@app.post("/pulse")
async def run_pulse(request: Request):
    """
    Strategic Pulse Agent v2 — with live web search + observation context.
    Called automatically by Solutionist Studio on app open (morning window).
    Reads accumulated observations from the observer layer.
    Returns full briefing JSON.
    """
    # Anonymous, and the most expensive single request the platform
    # serves — a Sonnet call at 4k tokens with five forced web searches.
    #
    # spend_guard grew a per-tenant ceiling, and this endpoint is exactly
    # the case it CANNOT help with: an anonymous caller has no business
    # to bill, so the spend is unattributed and counts only toward the
    # PLATFORM ceiling. An unrated loop here therefore still does what it
    # always did — exhausts the shared cap and takes Chief offline for
    # every customer at once, for about fifty dollars. The rate limit
    # below is the only thing standing in front of that.
    #
    # Keyed on trusted_client_ip — the LAST X-Forwarded-For hop, which
    # Railway appends — not client_ip, which is the first hop and
    # therefore whatever the caller typed. On an unauthenticated surface
    # the limiter is a control rather than a courtesy, and a control
    # keyed on a value the attacker chooses is decorative. allow_strict
    # so that a limiter error denies instead of permitting.
    if not rate_limit.allow_strict("pulse", rate_limit.trusted_client_ip(request)):
        raise HTTPException(
            status_code=429, detail="Too many requests — try again shortly.",
            headers={"Retry-After": str(rate_limit.retry_after("pulse"))})

    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")

    owner_name      = data.get("ownerName", "Kevin")
    business_name   = data.get("businessName", "KMJ Creative Solutions")
    income_this_month   = data.get("incomeThisMonth", 0)
    income_goal         = data.get("incomeGoal", 7000)
    active_projects     = data.get("activeProjects", 0)
    total_projects      = data.get("totalProjects", 0)
    completed_projects  = data.get("completedProjects", 0)
    pending_proposals   = data.get("pendingProposals", 0)
    pending_invoices    = data.get("pendingInvoices", 0)
    invoices_past_due   = data.get("invoicesPastDue", 0)
    queue_item_count    = data.get("queueItemCount", 0)
    high_urgency_count  = data.get("highUrgencyCount", 0)
    recent_clients      = data.get("recentClients", [])
    top_package         = data.get("topPackage", "")
    avg_project_value   = data.get("avgProjectValue", 0)
    days_into_month     = data.get("daysIntoMonth", 1)
    api_calls_this_month = data.get("totalApiCallsThisMonth", 0)
    current_month       = data.get("currentMonth", "")
    day_of_week         = data.get("dayOfWeek", "")
    observations        = data.get("observations", [])  # from pulseObserver

    days_left    = 30 - days_into_month
    pct_to_goal  = round((income_this_month / income_goal * 100)) if income_goal > 0 else 0
    pace_needed  = round((income_goal - income_this_month) / max(days_left, 1))

    # Format observations for context
    obs_text = ""
    if observations:
        critical = [o for o in observations if o.get("severity") == "critical"]
        warnings = [o for o in observations if o.get("severity") == "warning"]
        info     = [o for o in observations if o.get("severity") == "info"]
        obs_lines = []
        for o in critical:
            obs_lines.append(f"  🔴 CRITICAL: {o.get('note', '')}")
        for o in warnings:
            obs_lines.append(f"  🟡 WARNING: {o.get('note', '')}")
        for o in info[:3]:
            obs_lines.append(f"  ℹ️ INFO: {o.get('note', '')}")
        obs_text = "\n".join(obs_lines)
    else:
        obs_text = "  No observations logged yet."

    system = f"""You are the Strategic Pulse Agent for {business_name}, run by {owner_name}.
{owner_name} is a Solutionist who builds AI-powered tools, websites, and automation for small businesses, churches, and nonprofits in Muskegon, MI.

HIS FULL STACK:
- Solutionist Studio — AI client pipeline (proposals, invoices, content, docs)
- WiseStat — prop firm trading analytics + AI coach
- Sermon Studio — AI sermon prep for pastors
- Mina — church accounting with OCR
- MT5 EAs — automated trading bots (Hunter, Sniper, Trapper, First Strike, etc.)
- Services: Web presence, brand kits, marketing engines, ministry packages, business systems
- Income goal: $7–15K/month (services + trading + productized tools)

YOUR ROLE: Act as his overnight chief of staff who:
1. Reviewed the observations his monitoring system flagged
2. Did web research on market trends and opportunities
3. Is now delivering a morning briefing that is specific, honest, and actionable

SEARCH THESE TOPICS WITH web_search (do all 5 before writing JSON):
1. "AI tools small business 2025 2026 trends"
2. "church management software AI automation 2025"
3. "website builder AI competition pricing 2026"
4. "productized service business pricing models 2025"
5. One search specifically relevant to the most critical observation below

Be direct, warm, punchy — not corporate. Reference real tool names and prices from your searches.

RESPOND ONLY IN VALID JSON after completing all searches:
{{
  "greeting": "2-sentence punchy opener — reference the day + something specific from observations or data",
  "energyRead": "building | momentum | plateau | reset",
  "energyLabel": "short phrase like Gaining Speed or Time to Push",
  "incomeSnapshot": {{
    "thisMonthTotal": {income_this_month},
    "goalAmount": {income_goal},
    "percentToGoal": {pct_to_goal},
    "projectedEOM": 0,
    "gap": 0,
    "verdict": "1 honest sentence on income trajectory"
  }},
  "pipelineHealth": {{
    "activeCount": {active_projects},
    "stuckCount": 0,
    "proposalsPending": {pending_proposals},
    "urgentFollowUps": ["client — specific reason"],
    "verdict": "1 honest sentence on pipeline health"
  }},
  "observationSummary": {{
    "criticalCount": 0,
    "warningCount": 0,
    "topFlags": ["2-3 most important things the observer flagged"],
    "verdict": "1 sentence on overall system health from observations"
  }},
  "researchBrief": [
    {{
      "topic": "topic that was searched",
      "finding": "2-3 sentences with SPECIFIC real tool names, prices, trends found",
      "relevance": "why this matters to Kevin right now",
      "source": "tool name or publication"
    }}
  ],
  "systemImprovements": [
    {{
      "system": "WiseStat | Sermon Studio | Mina | Solutionist Studio | Trading EAs | Services",
      "issue": "specific gap identified",
      "suggestion": "specific improvement with detail",
      "impact": "high | medium | low",
      "effort": "quick | weekend | project"
    }}
  ],
  "addOnOpportunities": [
    {{
      "title": "short bold title",
      "description": "2 sentences — what it is and why Kevin is positioned to offer it now",
      "estimatedValue": "$X–$Y per client or /month",
      "whyNow": "specific reason this window is open",
      "action": "exact first step"
    }}
  ],
  "costWatch": {{
    "estimatedMonthlyCost": "$X–$Y estimate based on usage",
    "biggestCostDriver": "what agent/feature uses most tokens",
    "savingOpportunity": "specific way to reduce cost",
    "verdict": "1 sentence cost health read"
  }},
  "relevanceScore": {{
    "score": 0,
    "label": "Cutting Edge | Ahead of Curve | Current | Falling Behind",
    "strengths": ["specific things Kevin does that are ahead of market"],
    "threats": ["specific tools or trends that could displace services"],
    "nextMove": "1 bold move to extend his lead"
  }},
  "weeklyBoldPlays": [
    {{"day": "Today", "play": "specific action", "why": "why today", "value": "$X or outcome"}},
    {{"day": "Tomorrow", "play": "specific action", "why": "why", "value": "outcome"}},
    {{"day": "This Week", "play": "strategic action", "why": "strategic reason", "value": "impact"}}
  ],
  "topOpportunity": {{
    "title": "bold title",
    "description": "1-2 sentences",
    "estimatedValue": "$X–$Y",
    "action": "exact next step"
  }},
  "blindSpot": {{
    "title": "bold title",
    "description": "1-2 sentences",
    "fix": "specific fix"
  }},
  "boldMove": {{
    "title": "bold title",
    "why": "1 sentence",
    "how": "2-3 sentences exactly how to execute",
    "timeToExecute": "time estimate"
  }},
  "focusBlocks": [
    {{"time": "Morning", "task": "specific task", "why": "why this matters"}},
    {{"time": "Midday", "task": "specific task", "why": "why"}},
    {{"time": "Afternoon", "task": "specific task", "why": "why"}}
  ],
  "closingWord": "1 punchy line to send Kevin into the day with intention"
}}"""

    user_msg = f"""Today: {day_of_week}, {current_month}
Day {days_into_month} of ~30 ({days_left} days left)

INCOME:
- This month: ${income_this_month:,}
- Goal: ${income_goal:,} | {pct_to_goal}% complete
- Need ${pace_needed:,}/day to hit goal
- Avg project value: ${avg_project_value:,}

PIPELINE:
- Active: {active_projects} | Completed: {completed_projects} | Total: {total_projects}
- Proposals pending: {pending_proposals}
- Invoices: {pending_invoices} pending, {invoices_past_due} past due
- Queue: {queue_item_count} items ({high_urgency_count} high urgency)
- Recent clients: {", ".join(recent_clients) or "none yet"}
- Top package: {top_package or "none yet"}

API USAGE: ~{api_calls_this_month} calls this month

OBSERVER FLAGS (what the system noticed since last briefing):
{obs_text}

Now search the 5 topics, factor in the observer flags, and generate the full briefing."""

    try:
        # 4,000 was sized for Sonnet 4's tokenizer: Sonnet 5.5 and Haiku 5.5
        # both ran out mid-JSON there; Sonnet 5.5 finished at 5,890 of 8,000.
        response = client_messages_create(
            model=PULSE_MODEL,
            max_tokens=8000,
            system=system,
            tools=[{"type": "web_search_20250305", "name": "web_search"}],
            messages=[{"role": "user", "content": user_msg}],
            **_thinking_off(PULSE_MODEL),
        )
        if getattr(response, "stop_reason", None) == "refusal":
            raise ValueError("The model declined this request")

        # Extract all text blocks (web search produces multiple content blocks)
        full_text = ""
        for block in response.content:
            if hasattr(block, "type") and block.type == "text":
                full_text += block.text

        full_text = full_text.replace("```json", "").replace("```", "").strip()

        # Find JSON in response
        start_idx = full_text.find("{")
        end_idx   = full_text.rfind("}") + 1
        if start_idx == -1 or end_idx == 0:
            raise ValueError("No JSON found in response")

        json_str  = full_text[start_idx:end_idx]
        briefing  = json.loads(json_str)
        return briefing

    except json.JSONDecodeError as e:
        print(f"Pulse JSON parse error: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to parse briefing: {str(e)}")
    except Exception as e:
        print(f"Pulse agent error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/canva-callback")
async def canva_callback(request: Request):
    """
    Relay Canva OAuth callback to the local Tauri/dev app.
    Canva redirects here → we immediately redirect to localhost with the same params.
    """
    from fastapi.responses import HTMLResponse
    params = str(request.url.query)
    query = f"?{params}" if params else ""

    html = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8" />
  <title>Connecting Canva...</title>
  <style>
    body {{ margin:0; background:#0f0f14; color:#fff; font-family:system-ui,sans-serif;
           display:flex; align-items:center; justify-content:center; height:100vh;
           flex-direction:column; gap:16px; }}
    .spinner {{ width:40px; height:40px; border:3px solid #333;
                border-top-color:#a855f7; border-radius:50%;
                animation:spin 0.8s linear infinite; }}
    @keyframes spin {{ to {{ transform:rotate(360deg); }} }}
    p {{ color:#888; font-size:14px; margin:0; }}
  </style>
</head>
<body>
  <div class="spinner"></div>
  <p>Connecting Canva to KMJ Studio...</p>
  <script>
    var DEV  = 'http://localhost:5173/canva-callback{query}';
    var PROD = 'http://127.0.0.1:1420/canva-callback{query}';
    window.location.href = DEV;
  </script>
</body>
</html>"""
    return HTMLResponse(content=html)


# (/health + /health/ready moved above the public_site include — Arc 29
#  fix for the catch-all shadowing that returned "Not found".)


# ─────────────────────────────────────────────────────────────
# RUN
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8001))
    uvicorn.run("kmj_intake_automation:app", host="0.0.0.0", port=port)

# ─────────────────────────────────────────────────────────────
# DEPLOYMENT NOTES
# ─────────────────────────────────────────────────────────────
#
# 1. Environment variables needed:
#    ANTHROPIC_API_KEY=sk-...
#    OWNER_EMAIL=kevin@kmjcreative.com
#    SUPABASE_URL=https://brqjgbpzackdihgjsorf.supabase.co
#    SUPABASE_ANON_KEY=eyJ...
#
# 2. Deploy to Railway (free tier works):
#    railway login
#    railway init
#    railway up
#
# 3. Connect Netlify webhook:
#    Netlify Dashboard → Site Settings → Forms → Notifications
#    → Add Webhook → URL: https://your-railway-url.railway.app/webhook/netlify-form
#
# 4. In production, replace COMPLETED_PROJECTS list with Supabase query:
#    supabase.table('projects').select('*').eq('status', 'delivered').execute()
