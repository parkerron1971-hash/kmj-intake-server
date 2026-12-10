"""The install sheet: on a phone's first open of Home, the steps to put the
church's app on the home screen, the right ones for that phone (Kevin,
2026-12-10: "when people sign up for the app, the ability to install on
their phone pops right up for any phone")."""
import re

import member_app_install as mai

KINDS = ("android", "samsung", "firefox", "ios", "ios-chrome", "ios-other", "inapp")


def _sheet(name="Cedar Street Church"):
    return mai.install_sheet(name)


def _how(html, kind):
    m = re.search(rf'<div class="mb-is-how" data-how="{kind}" hidden>(.*?)</div>(?=<div class="mb-is-how"|\s*<div class="mb-is-btns")',
                  html, re.S)
    assert m, kind
    return m.group(1)


def test_one_closed_dialog_with_every_phones_steps_hidden_until_chosen():
    html = _sheet()
    assert html.count('<dialog class="mb-isheet" id="mb-isheet"') == 1 and " open" not in html.split(">")[0]
    for kind in KINDS:
        assert html.count(f'data-how="{kind}" hidden') == 1
    assert "Put Cedar Street Church on your home screen" in html


def test_the_churchs_name_is_escaped():
    assert "Put St. Mary&#x27;s &lt;b&gt; on your home screen" in _sheet("St. Mary's <b>")


def test_each_phone_gets_its_own_steps():
    html = _sheet()
    assert _how(html, "android") == ""                       # one button: the browser's own prompt
    assert "Add page to" in _how(html, "samsung")
    assert "Install" in _how(html, "firefox")
    assert "bottom of the screen" in _how(html, "ios") and "Add to Home Screen" in _how(html, "ios")
    assert "top right" in _how(html, "ios-chrome")
    assert "menu" in _how(html, "ios-other")
    assert "Open in browser" in _how(html, "inapp")


def test_only_an_iphone_is_told_notifications_need_the_installed_app():
    html = _sheet()
    for kind in KINDS:
        told = "notifications come only through the app" in _how(html, kind)
        assert told == kind.startswith("ios"), kind


def test_the_buttons_install_or_close_and_none_is_focused_first():
    html = _sheet()
    assert 'id="mb-isheet-go" hidden>Install the app</button>' in html
    assert 'id="mb-isheet-ok" hidden>Got it</button>' in html
    assert 'id="mb-isheet-no">Not now</button>' in html
    assert 'tabindex="-1" autofocus' in html                # the title, not a button


def test_the_script_opens_it_once_per_phone_only_on_a_phone_and_not_once_installed():
    js = mai.SHEET_JS
    assert "display-mode: standalone" in js and "navigator.standalone===true" in js
    assert "seen(KEY)||seen('mb-install-dismissed')" in js       # nor after the Me card was dismissed
    assert "if(!ios&&!android)return" in js                       # never on a computer
    assert "d.addEventListener('close',keep)" in js               # any way it closes, it stays closed
    assert "beforeinstallprompt" in js and "prompt.prompt()" in js
    assert "appinstalled" in js
    assert f"KEY='{mai.SHEET_KEY}'" in js
    assert js.count("{") == js.count("}")


def test_the_me_card_gives_iphone_chrome_its_own_first_step():
    html = mai.install_card("Cedar Street Church")
    assert "Tap the Share button at the top right." in html and "/CriOS/i" in html
