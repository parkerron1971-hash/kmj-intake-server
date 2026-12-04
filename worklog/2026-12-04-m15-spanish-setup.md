---
title: Bilingual churches, Spanish first, the server's setup switched off (M-15 guidebook PR 8)
date: 2026-12-04
agent: Claude Code (Claude Opus 5.5)
asked: 'KAI, after Kevin''s twelfth call: carry on with the M-15 order, the nightly test church and then the Spanish setup (Kevin 12-02: build the setup so it''s ready; he finds a test church)'
status: in review
prs: [kmj-intake-server (this PR)]
migrations: []
left_undone:
  - "The front-end half: About your church's languages and each service's, a person's language on their record, and the member app's language files (English and Spanish, page by page: home, giving, events, groups, prayer, connect cards, the giving page)"
  - "A person choosing their own language in the member app or on a connect card (comes with the app's language files)"
  - "Texts, emails and posts actually sent as two versions (Chief is told to write one per language today; the send paths don't split by language yet)"
  - "The Spanish chapters themselves (guidebook/church/es), drafted once a test church's bilingual reader can review them"
  - "Before a test church: the voice service's Spanish voices and speech-to-text, and a Bible text the app may show (Reina-Valera 1909 is public domain; 1960 is licensed)"
decisions:
  - "CHURCH_LANGUAGES defaults to off (not owner): nothing changes at Love City either until Kevin finds a Spanish-speaking church; its row is not_yet"
  - "No migration: the church's languages are an ordinary settings key written with business_settings.merge (the app may write it too, as an Admin would), and a person's language is contacts.metadata.language"
  - "Chief already answers in the language it's written to (chief_of_staff's LANGUAGE rule); what it gains is the church's languages in the per-church cached block, and the rule to write a message once per language, each to the people who chose it, both shown for approval"
  - "The guidebook lookup takes language es and reads the Spanish chapter's written parts where a translation exists; pages, verbs and how-tos stay the English chapter's (one source per fact). With no translation it says so, and Chief says it in Spanish"
  - "Neither save route is a Chief verb: the church's languages are an Admin's setup choice, and a person's language is their own or the office's; both are in chief_impact.json's not_for_chief with the reason"
---
# Bilingual churches, Spanish first: the server's setup, switched off (M-15 guidebook PR 8)

**Kevin asked** (the guidebook design §7, 12-02): build the setup so it's ready the day he finds a
Spanish-speaking church.

**Built:**
- `church_languages.py` behind `CHURCH_LANGUAGES` (off): a church's languages and each service's language
  (`settings.languages`), a person's language (`contacts.metadata.language`), `GET/PUT /church/languages`
  (owner, Admin) and `PUT /church/languages/person` (the office).
- Chief: `turn_line()` in the per-church cached block (`chief_prompt.py`), only where the switch is open and
  the church speaks two languages.
- The `guidebook` lookup: `language: "es"` reads the Spanish chapter (`church_guidebook.translations`).
- `feature_switches.json` row, `chief_impact.json` reasons, the account chapter's route, the push list's row.
