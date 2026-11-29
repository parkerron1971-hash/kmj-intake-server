"""The old "private beta" landing page is gone (Kevin, 2026-11-28).

public_site.MARKETING_HTML was the 2026 summer landing page: "Currently in
private beta", "Email us to get started" with the founder's Gmail as a
mailto, and a practitioner-only hero. Nothing had served it since the root
domain moved to marketing_pages.render_home and then the church overview, so
it was removed rather than restyled. These pins keep it, or a copy, from
coming back.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _src(name):
    return open(os.path.join(ROOT, name), encoding="utf-8").read()


def test_the_old_page_is_gone():
    import public_site
    assert not hasattr(public_site, "MARKETING_HTML")
    src = _src("public_site.py").lower()
    assert "private beta" not in src
    assert "email us to get started" not in src


def test_no_public_page_offers_the_founders_mailbox_as_a_mailto():
    for name in ("public_site.py", "marketing_pages.py", "church_site.py", "coach_site.py", "legal_content.py"):
        assert "mailto:kmjcreativesolution" not in _src(name), name
