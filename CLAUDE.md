# kmj-intake-server — the Solutionist System backend

FastAPI (Python) backend for the Solutionist System. Powers Chief (the
AI chief-of-staff), the composer/site builder, billing, SMS/email, and
all the practitioner-facing data actions.

## Deploy & trunk

- **Trunk = `main`.** Pushing to `main` auto-deploys to **Railway**.
- Live URL: `https://kmj-intake-server-production.up.railway.app` (the
  frontend calls this host).
- **FOOTGUN:** `solutionist-studio/railway/` in the *frontend* repo is a
  dead 2026-05-02 snapshot. This repo is the live backend. Edit Chief
  and every backend behavior **here**, or it doesn't deploy.
- Entry point: `kmj_intake_automation.py` (mounts ~70 routers). The
  `public_site_router` catch-all MUST stay registered last.

## Database (Supabase)

- **Migrations are applied by Kevin, by hand.** New schema changes ship
  as `supabase/APPLY-YYYY-MM-DD-*.sql` (or `__migrations__/YYYY_MM_DD_*`).
  See `docs/MIGRATIONS.md` for the ledger, apply order, and the queries
  that tell you what's live.
- **Server code uses the SERVICE-ROLE key** (`SUPABASE_SERVICE_ROLE_KEY`),
  which bypasses RLS. NEVER use the anon key (`SUPABASE_ANON`) for
  server-side DB access — it ships in the client bundle, and the RLS
  policies are owner-scoped, so anon writes will be blocked. The
  canonical helpers are `sb_clients.sb_*_as_service`.
- Tenant isolation is enforced by RLS **and** by app-layer owner checks.
  See `docs/RLS_MODEL.md` — including the 42P17 recursion rule (a naive
  cross-table policy re-causes a production outage) and the
  permissive-policy trap.

## Security invariants (do not regress)

- **Every write endpoint requires auth + an owner check.** The pattern:
  `user: AuthedUser = Depends(require_user)` + `_require_owner(business_id, user)`
  (service-role read of `businesses.owner_id` vs the JWT user id;
  independent of RLS). Canonical example: `contacts_router.py`.
- **Owner-gated platform surfaces** use `require_owner` (checks the
  verified-JWT email == `PLATFORM_OWNER_EMAIL`). Mission Control, the
  build bridge, and all `/platform/*` are owner-only.
- **Webhooks fail closed** — Stripe (`stripe_billing` + `stripe_proxy`),
  Resend (`email_sender`) verify signatures; a missing secret rejects
  the event.
- **Spend + rate guards:** `spend_guard.py` (daily $ circuit breaker,
  `DAILY_SPEND_CAP_USD`) and `rate_limit.py` (per-caller) sit in front of
  the paid AI endpoints. Both fail OPEN.
- Metering: every paid API call should log via `api_usage_logger`
  (`log_api_usage` / `_sync`), which feeds the spend guard + Costs view.

## Chief (chief_of_staff.py)

- 266 `ACTION_HANDLERS`. Every handler returns `{result, label}`; a
  missing `result` blanks the app (toLowerCase crash) — always return
  both. Actions are emitted by the model as `[ACTION:{"type":...}]` tags —
  except the reviewed class-A verbs in `mcp_server.WRITE_TOOL_SCHEMAS`,
  which are native tool calls inside the turn (`chief_tool_loop`), still
  dispatched through `_execute_actions`. `CHIEF_NATIVE_WRITES=off` reverts
  to tags-only.
- 3-segment prompt cache: `[[CHIEF_GLOBAL_SPLIT]]` (universal, cached once
  globally) → `[[CHIEF_CACHE_SPLIT]]` (per-business stable) → dynamic
  tail. A segment under the model's 1024-token min silently won't cache.
- Model lanes live in `chief_models.py` (`model_for(lane, plan)`); env
  `CHIEF_MODEL_<LANE>` overrides. Deep/insight lanes scale by plan tier.
- **The build bridge** (`handle_queue_build_request`): owner-gated,
  fail-closed. Owner → files a GitHub `@claude` issue; non-owner → a
  support ticket. Practitioners must NEVER see builder/GitHub/Claude Code
  language — Chief mirrors the action-result wording.

## Env

~94 env vars, most fail SOFT (the feature goes quiet, no crash) — which
is harder to debug than a hard failure. See `.env.example` for the full
list with what breaks without each. The load-bearing ones:
`SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_ANON`,
`ANTHROPIC_API_KEY`, `PLATFORM_OWNER_EMAIL`.

## Lanes (every build session)

Kevin runs the company alone, so how much gets built at once is capped
(`docs/OPERATIONS.md`, Mission Control → Build → Plan). **Fix** needs no
slot. A new feature must be one of the two items in **Build**. If it
isn't, ask Kevin or file it in **Try** instead of building it. At most
three build sessions run at a time.

## Switches (every feature behind one)

A feature ships at `owner` (Kevin's own churches, Love City). Kevin tries it,
and on his "push for everyone" a small PR changes the **code default** to
`on`, never a Railway edit: the default is the record, and Railway is only the
rollback lever (`X=owner` or `X=off` on both services). Every three-way
switch has a row in `feature_switches.json` (plain words, intent, the day it
went to owner, the one thing Kevin should try, what it needs), and
`__tests__/test_feature_switches.py` fails a PR that adds a switch without
one. The push PR also brings the What's New entry and any frontend copy of
the switch. Mission Control → Switches lists what's waiting.

## Work log (every session, Claude Code and Codex)

- **Before building**, read `worklog/` in BOTH repos (this one and
  solutionist-studio) for the same or overlapping work, and say what you
  found. Platform Chief and the unfinished-work watcher read it too.
- **At the end of every session that changes code**, add or update one
  `worklog/YYYY-MM-DD-slug.md` in the same PR: what Kevin asked, what you
  built (PRs, migrations), status, decisions, and what you left undone.
  Format: `worklog/README.md`.
- **If you stop before shipping**, still open a draft PR with your log entry
  saying what is unfinished and where. Uncommitted work on one machine is
  invisible to every other session (the 2026-09-30 security audit sat
  uncommitted for days because of exactly this).

## Chief impact (every PR, Claude Code and Codex)

Kevin, 2026-11-28: "Any changes we do in the system, Chief needs to be
aware of, at all times." M-7 and M-8 shipped routes a pastor uses every
week, and Chief had no verb for either.

- **A PR that adds or changes something a user can do teaches Chief** (a
  verb, prompt text, or a church skill) **or says why not.** The PR
  description says which, on its own line: `Chief impact: <verbs/prompt
  updated> | not needed because <reason>`.
- **CI holds the routes to it** (`__tests__/test_chief_impact.py`): every
  write route a signed-in login can call is in `chief_impact.json`, either
  under `verbs` (its Chief verb) or under `not_for_chief` with a reason.
  Today's gaps are listed there and only shrink; a new route never goes in
  them. The report: `python scripts/chief_impact_tool.py report`.
- The check can't see a screen writing straight to Supabase or a new
  choice on an old route. The rule still covers both.
- Chief reads the What's New list every turn (`chief_whats_new.py`), so a
  user-facing change also needs its What's New entry.

## Guidebook (every PR, Claude Code and Codex)

Kevin, 2026-12-02: the Help Center is the guidebook, one book for people and
for Chief (`guidebook/church/*.md`, 26 chapters; `church_guidebook.py`).

- **A user-facing PR updates its chapter in the same PR** (a page, a how-to,
  a verb, a route prefix) and says so on its own line, beside Chief impact:
  `Guidebook: <chapter> (<what changed>) | not needed because <reason>`.
  Move the chapter's `checked:` date when you re-read it.
- **CI holds it** (`__tests__/test_guidebook.py`): every church ability
  (`chief_areas.VERBS`) and every route in `chief_impact.json` is in a
  chapter, or in `guidebook/outside.json` with a reason (that list only
  shrinks). A What's New entry names its chapter (`chapter: 'serving'`); the
  What's New sync reports a name that matches no chapter, and a chapter
  older than the newest entry pointing at it.

## Local test load (every session, Claude Code and Codex)

Kevin's PC runs several sessions at once and is short on memory; CI is
where the whole suite runs (about 6 minutes, 28,000 tests), not the PC.
Locally, run only the tests for what you touched: the test files for the
modules you changed, plus the ones your desk playbook lists. Never the
whole suite, and never `-n auto`: use no `-n` for a few files, at most
`-n 2` for more. For a database check, run only the one you changed
(`node scripts/db_checks.mjs --run __tests__/<name>_db.mjs`). Don't install
or launch Playwright/Chromium locally unless the change is UI, or the test
you changed opens a browser. No background watchers (`gh run watch`, poll
loops, `--watch`): push, then check once with `gh pr checks <n>` when you
need the answer. If you want the full suite's verdict, push and let CI
give it.

## Conventions

- End commit messages with `Co-Authored-By: Claude <model> <noreply@anthropic.com>`,
  where `<model>` is the model that actually wrote the commit — e.g.
  `Claude Fable 5`, `Claude Opus 5`. **Name your own model, never a
  hardcoded one.** More than one agent works this repo at a time, and a
  trailer that always said "Fable 5" attributed every session's work to
  whichever agent happened to be named here first — which makes
  authorship a lie precisely when parallel sessions make it worth
  reading. (Matched to the same change in the frontend repo, FE #719.)
- One PR per change; never stack PRs (Kevin merges fast — after a merge
  link is handed over, the branch is dead; follow-ups get a fresh branch).
  Always `git fetch` + check PR state before branching from / pushing to
  anything.
- `git push` from a workflow context needs the gh credential helper.
- **The Solutionist voice** on anything a visitor reads: plain, specific,
  warm, and it says what got done. `brand_voice.AVOID` is the word list (no
  "trade", no "software", Chief is never an "AI agent" or "AI assistant");
  `__tests__/test_brand_voice.py` holds every public marketing page to it.
  A new public page joins that test's `_pages()`.
