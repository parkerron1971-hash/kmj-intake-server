"""No church page or church email promises a trial (Kevin, 2026-11-28).

"Keep the website as is, but remove the Start free / 7-day trial things."
A church has no free days (pricing_config.church_free_week, 2026-11-13) and
no no-card trial (no_card_trial.eligible says "church", 2026-11-16): after
signing up it meets its plan screen, or the sample church first while that
is open to every new church. So nothing a pastor reads may say "Start free",
"free trial", "7-day", "free week" or "days free": not the church section's
pages (church_site), not the FAQ's answer for a church, and not the Talk to
us reply a pastor gets. Business pages, where the trial is real, keep theirs.
"""
from __future__ import annotations

import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import brand_voice  # noqa: E402
import church_site as cs  # noqa: E402
import marketing_pages as mp  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TRIAL_WORDS = re.compile(r"start free|free trial|7-day|free week|days free|\btrial\b", re.I)


@pytest.fixture(autouse=True)
def _dials(monkeypatch):
    # As it is live: the church plans by size, enforcement on, a business
    # trial of 7 days. The founding count can't be read here (no database).
    monkeypatch.setenv("PLAN_CHURCH_OFFERED", "1")
    monkeypatch.delenv("PLAN_CHURCH_FREE_WEEK", raising=False)
    monkeypatch.delenv("CHURCH_FREE_WEEK", raising=False)
    monkeypatch.setattr(mp, "_trial_days", lambda: 7)
    import church_founding
    monkeypatch.setattr(church_founding, "public_state", lambda: None)


def _sample(monkeypatch, on: bool):
    monkeypatch.setattr(cs, "_sample_open", lambda: on)


@pytest.mark.parametrize("no_card", [True, False])
@pytest.mark.parametrize("sample", [True, False])
def test_no_church_page_promises_a_trial(monkeypatch, no_card, sample):
    _sample(monkeypatch, sample)
    monkeypatch.setattr(mp, "_no_card_trial_offered", lambda: no_card)
    for slug in cs.PAGES:
        html = cs.render(slug)
        hit = TRIAL_WORDS.search(html)
        assert hit is None, (slug, html[max(0, hit.start() - 80):hit.end() + 40])
        assert "no card to sign up" not in html.lower(), slug
        assert brand_voice.offenses(html) == [], slug
        # the three doors: Choose a plan and Book a demo everywhere, the sample
        # church a quieter link only while it is open
        assert f">{cs.CHURCH_CTA}</a>" in html and f">{cs.CHURCH_DEMO}</a>" in html, slug
        assert f'href="{cs.ORIGIN}{cs.DEMO_PATH}"' in html, slug
        assert (cs.SAMPLE_PATH in html) is sample, slug


def test_the_doors_name_what_comes_next(monkeypatch):
    # Kevin, 2026-11-28: "Choose a plan" and "Book a demo" as the main pair,
    # "See the sample church" as a quieter link; no one is forced through a demo.
    _sample(monkeypatch, True)
    on = cs._trial_tokens(church=True)
    assert (on["CTA_START"], on["CTA_DEMO"]) == ("Choose a plan", "Book a demo")
    assert on["DEMO_URL"] == "https://mysolutionist.app/book-a-call?type=demo"
    assert "sample church first</a>, no card needed." in on["SAMPLE_LINK"]
    assert on["CTA_STEPS"] == "Choose a plan, then ask for the move"
    _sample(monkeypatch, False)
    off = cs._trial_tokens(church=True)
    assert off["SAMPLE_LINK"] == "" and off["CTA_START"] == "Choose a plan"
    assert "no card" not in str(off).lower()
    # Choose a plan carries intent=plan, which the app reads to go straight to the plans
    assert cs.START_PATH == "/start?for=church&intent=plan"


def test_no_static_start_free_is_left_in_the_church_templates():
    folder = os.path.join(ROOT, "church_site")
    for name in sorted(os.listdir(folder)):
        if name.endswith((".html", ".js")):
            text = open(os.path.join(folder, name), encoding="utf-8").read()
            assert "Start free" not in text, name
    src = open(os.path.join(ROOT, "church_site.py"), encoding="utf-8").read()
    assert '"Start free' not in src.split("def _trial_tokens", 1)[0]   # only the coach branch may say it


def test_the_coach_pages_keep_their_trial(monkeypatch):
    # Coaches and consultants do have the trial: their Start buttons are unchanged.
    monkeypatch.setattr(mp, "_no_card_trial_offered", lambda: True)
    assert cs._trial_tokens(church=False)["CTA_START"] == "Start free, no card"
    monkeypatch.setattr(mp, "_no_card_trial_offered", lambda: False)
    assert cs._trial_tokens(church=False)["CTA_START"] == "Start free"


def test_every_church_page_links_the_faq_in_its_menu_and_footer(monkeypatch):
    _sample(monkeypatch, False)
    for slug in cs.PAGES:
        html = cs.render(slug)
        assert html.count(f'href="{cs.ORIGIN}/faq"') >= 2, slug
        foot = html[html.rindex("<footer"):]
        assert f'href="{cs.ORIGIN}/faq"' in foot, slug
    # the overview's phone menu too
    assert cs.render("").count(f'href="{cs.ORIGIN}/faq"') == 3


# ─── The FAQ ─────────────────────────────────────────────────────────

def _price_answer(html: str) -> str:
    i = html.index("<summary>What about pricing?</summary>")
    return html[i:html.index("</details>", i)]


@pytest.mark.parametrize("sample", [True, False])
def test_the_faq_price_answer_is_by_audience(monkeypatch, sample):
    import pricing_config
    _sample(monkeypatch, sample)
    html = mp.render_faq()
    ans = _price_answer(html)
    business, church = ans.split("<strong>For a church</strong>", 1)
    # the business half keeps its trial, and says it of business plans only
    assert "<strong>For a business</strong>" in business
    assert "Every business plan opens with 7 days free" in business
    assert "Every plan opens with" not in ans
    # the church half: no trial, prices from the dials
    assert TRIAL_WORDS.search(church) is None, church
    assert "A church plan has no free days: your first month starts the day you choose your plan." in church
    prices = pricing_config.church_price_cents()
    for plan, cents in prices.items():
        assert f"${cs._dollars(cents)} a month" in church, plan
    assert f"${cs._dollars(pricing_config.church_offer()['multi_site_from_cents'])} a month" in church
    assert ("look around a sample church" in church) is sample
    assert brand_voice.offenses(html) == []


def test_the_faq_shows_the_founding_price_while_a_place_is_open(monkeypatch):
    import pricing_config
    plans = pricing_config.church_price_cents()
    monkeypatch.setattr(cs, "_founding_offer", lambda: {"left": 3, "spots": 10, "ends": "January 31",
                                                        "prices": {"church_small": 9900}})
    church = _price_answer(mp.render_faq()).split("For a church", 1)[1]
    assert f"$99 a month at the founding price (regular ${cs._dollars(plans['church_small'])})" in church


def test_with_the_free_week_back_the_faq_says_so(monkeypatch):
    monkeypatch.setenv("PLAN_CHURCH_FREE_WEEK", "1")
    church = _price_answer(mp.render_faq()).split("For a church", 1)[1]
    assert "The first 7 days are free once you choose your plan." in church


@pytest.mark.parametrize("sample", [True, False])
def test_the_faq_signup_answer_and_buttons_give_a_church_its_own_door(monkeypatch, sample):
    _sample(monkeypatch, sample)
    html = mp.render_faq()
    i = html.index("<summary>When can I sign up?</summary>")
    signup = html[i:html.index("</details>", i)]
    church = signup[signup.index("A church <a"):]
    assert TRIAL_WORDS.search(church) is None, church
    assert 'href="/start?for=church&amp;intent=plan"' in church
    assert f'href="{cs.DEMO_PATH}"' in church and ">Book a demo</a>" in church
    assert ("sample church" in church) is sample
    ctas = html[html.index('class="faq-ctas'):]
    ctas = ctas[:ctas.index("</div>")]
    assert 'href="/start?for=church&amp;intent=plan">For a church: choose a plan →</a>' in ctas
    assert 'href="/start">Start your free trial →</a>' in ctas       # the business door is unchanged


# ─── The Talk to us reply ────────────────────────────────────────────

def _reply(monkeypatch, role):
    """Run the real /api/leads handler and catch the confirmation it sends
    (no database, no mail: send_via_resend is caught)."""
    import asyncio
    import email_sender
    sent = []

    async def send(**kw):
        sent.append(kw)
    monkeypatch.setattr(email_sender, "send_via_resend", send)
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    req = mp.LeadIntakeRequest(name="Sam Lee", email="sam@church.example", role=role, what_you_do="A church")
    out = asyncio.run(mp.handle_lead_intake(req))
    assert out["ok"] is True
    mail = next(m for m in sent if m.get("to_email") == "sam@church.example")
    return mail["subject"], mail["body"]


@pytest.mark.parametrize("role", ["pastor", "ministry_leader", "Pastor"])
@pytest.mark.parametrize("sample", [True, False])
def test_a_pastor_s_reply_promises_no_trial(monkeypatch, role, sample):
    _sample(monkeypatch, sample)
    subject, body = _reply(monkeypatch, role)
    assert subject == "We got your note"
    hit = TRIAL_WORDS.search(subject + body)
    assert hit is None, body[max(0, hit.start() - 80):hit.end() + 40]
    assert "free" not in body.lower()
    assert 'href="https://mysolutionist.app/start?for=church&amp;intent=plan"' in body
    assert "Choose a plan &rarr;" in body
    assert "https://mysolutionist.app/book-a-call?type=demo" in body and "book a demo" in body
    assert ("sample church" in body) is sample
    assert "Your first month starts the day you choose your plan." in body
    # the template's other lines are untouched: the reply-time sentence (the
    # support desk's) and "Either way, just reply"
    assert "someone from the team will reply" in body
    assert "Either way, just reply to this email." in body


@pytest.mark.parametrize("role", ["coach", "consultant", "practitioner", "other", None, ""])
def test_everyone_else_keeps_the_trial_reply(monkeypatch, role):
    subject, body = _reply(monkeypatch, role)
    assert subject == "We got your note. Your trial is ready whenever you are"
    assert "every plan opens with a 7-day free trial" in body
    assert 'href="https://mysolutionist.app/start"' in body and "Start your free trial" in body


def test_the_church_rewrite_finds_what_it_replaces():
    # The rewrite works on the built body, so the template's trial lines must
    # still look the way it looks for them: if the template changes, this fails
    # instead of a pastor quietly hearing "trial" again.
    src = open(os.path.join(ROOT, "marketing_pages.py"), encoding="utf-8").read()
    tpl = src[src.index('lead_body = f"""'):]
    tpl = tpl[:tpl.index('</body></html>"""')]
    assert mp._LEAD_TRIAL_P.search(tpl) and mp._LEAD_TRIAL_BUTTON.search(tpl)
    assert "lead_subject, lead_body = _lead_reply_for(role, lead_subject, lead_body)" in src


def test_the_page_thank_you_line_says_the_servers_reply_time_and_no_trial_to_a_church():
    page = mp.render_get_started()
    assert "var got = await res.json()" in page
    assert "got.reply_by ? 'by ' + got.reply_by : 'within 24 hours'" in page
    assert "Got it — we'll reply \" + when + \". \"" in page
    assert "your church can sign up right now" in page
    assert "we'll reply within 24 hours. " not in page      # the time is never typed in
