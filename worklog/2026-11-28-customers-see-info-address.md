---
title: "Customers see info@mysolutionist.app, never the owner's Gmail: SMS HELP replies, the platform's outreach Reply-To, and the public address's fallback"
date: 2026-11-28
agent: Claude Code (Claude Opus 5.5)
asked: 'Kevin, 2026-11-28 (through KAI): "Replace kmjcreativesolution@gmail.com with info@mysolutionist.app everywhere a CUSTOMER sees it ... DON''T change identity or security checks: PLATFORM_OWNER_EMAIL ... Before switching, make sure info@ actually reaches people."'
status: in review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "info@ is ROUTED but NOT WATCHED. Checked 2026-11-28: mysolutionist.app's MX is inbound-smtp.us-east-1.amazonaws.com (SES inbound); email_sender files info@ (one of PLATFORM_INBOX_DEFAULT_LOCALS) in platform_emails, read in Mission Control's inbox. Production: 47 messages to info@, the last today, 32 unread. Nothing forwards or pushes them to Kevin, and there is no support-team list yet (W20 is building it). Kevin's call: either watch Mission Control's inbox, or (when W20's list lands) have info@ copy to the team. No SES receipt rule is needed: the route already works."
  - "Carrier registration: the HELP reply's email changes from the Gmail to info@. If the texting campaign's registered sample HELP message names the Gmail, update it on the next campaign edit (cosmetic for the phone companies, not a send blocker)."
  - "Not touched, on purpose. These are IDENTITY checks (who the platform owner is) or private operator mail, not addresses a customer sees: PLATFORM_OWNER_EMAIL and its default in lead_admin.py, platform_console.py, mcp_server.py, site_analytics.py, platform_watchdog.py, chief_of_staff.py (_PLATFORM_OWNER_ID), studio_light_table.py, churchsavvy_billing.py, church_areas.py, church_board.py, church_checks.py, church_duties.py, church_event_signups.py, church_help.py, church_keys.py, church_leader_tasks.py, church_leaders_note.py, church_map.py, church_over.py, church_pledges.py, church_register.py, church_reports.py, church_roll.py, church_roll_edit.py, church_schedule.py, church_serving.py, church_spaces.py, church_week.py, event_volunteers.py, member_asks.py, serve_dates.py; the app's lib/platformAddresses.ts PLATFORM_OWNER_EMAIL (its SUPPORT_EMAIL already says info@). Also kept: platform_addresses.FOUNDER_FALLBACK_EMAIL as the private operator fallback, push_notifications' VAPID_SUBJECT (a contact for the push services, never shown), and the Vercel preview-origin pattern in social_connect_router (an account slug, not an address)."
  - "The old landing page in public_site.py carried the Gmail as mailtos. It was never served, and it's removed in its own PR (remove-old-beta-page)."
decisions:
  - "platform_addresses.public_contact_email() falls back to info@mysolutionist.app (PLATFORM_DOMAIN) instead of the founder mailbox when INBOUND_EMAIL_DOMAIN is unset. Live it already printed info@ (the variable is set on both services); this makes it hold if the variable ever goes. operator_email() keeps the Gmail fallback: it is private."
  - "sms_routing._support_email(): SUPPORT_EMAIL when set, else public_contact_email(). Both HELP replies (a church's own number and the shared one) use it."
  - "platform_chief_actions: the platform's reviewed outreach email to a business owner replies to public_contact_email(), so replies land in Mission Control's inbox beside every other customer mail."
  - "marketing_pages.CONTACT_EMAIL (kept for old importers, printed by nothing) is info@ too."
  - "Pinned by __tests__/test_customer_contact_address.py and test_about_page's fallback test."
related: [2026-11-28-remove-old-beta-page.md, 2026-11-28-church-pages-no-trial-words.md]
---
Overlaps: read `worklog/` in both repos. platform_addresses (2026-08-20/23)
built the one resolver this extends. The site, legal pages, FAQ and the app's
support panel already printed info@ live (checked with curl). W20 (the support
team list) is building who info@ should reach; nothing here routes it to people.
