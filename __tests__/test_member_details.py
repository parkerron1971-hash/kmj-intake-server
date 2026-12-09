"""My details (Kevin, 2026-12-09): "Make sure that people can put there
birthday and other information from the app ... And make sure it updates in
the system from what they put in the app." Every field the office's person
page keeps (church_roll_edit), saved where it reads it. Through the member
app's real routes on test_member_messaging's in-memory church."""
import re
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import member_portal as mp
import member_portal_church as mpc
import __tests__.test_member_messaging as tmm
from __tests__.test_member_messaging import env  # noqa: F401

ANA, TEEN = tmm.ANA, tmm.TEEN
STAMP = "2026-10-01T00:00:00+00:00"


@pytest.fixture(autouse=True)
def church(monkeypatch, env):  # noqa: F811
    monkeypatch.setenv("MEMBER_LUMEN", "on")
    monkeypatch.setenv("MSG_LOOK", "off")
    env.t.setdefault("children", [])
    env.t.setdefault("events", [])
    for c in env.t["contacts"]:
        c.setdefault("updated_at", STAMP)
        c["status"] = c.get("status") or "active"
    return env


def _app(env, who=ANA):  # noqa: F811
    env.who["id"] = who
    app = FastAPI()
    app.include_router(mpc.router)

    @app.get("/my{rest:path}")
    async def _page(rest: str, request: mp.Request):
        return await mp.serve(request, "/my" + rest)
    return TestClient(app, base_url=f"https://{tmm.HOST}")


def _me(env, who=ANA):  # noqa: F811
    return next(c for c in env.t["contacts"] if c["id"] == who)


def _form(html):
    start = html.index('action="/my/details">')
    return html[start:html.index("</form>", start)]


FULL = {"first": "Ana", "last": "Rivers-Cole", "goes_by": "Annie", "birthday": "1988-03-03", "gender": "woman",
        "marital": "married", "anniversary": "2012-06-09", "phone": "(555) 123-4567", "line1": "12 Oak St",
        "line2": "Apt 4", "city": "Dayton", "state": "OH", "postal": "45402", "emergency": "Sam Rivers 555 222 3333"}


def _save(c, data):
    return c.post("/my/details", data=data, headers=tmm.ORIGIN, follow_redirects=False)


# ─── the page ────────────────────────────────────────────────────────

@pytest.mark.parametrize("lumen", ["on", "off"])
def test_the_page_asks_for_everything_the_office_keeps(env, monkeypatch, lumen):  # noqa: F811
    monkeypatch.setenv("MEMBER_LUMEN", lumen)
    form = _form(_app(env).get("/my/details").text)
    for k in ("first", "last", "goes_by", "birthday", "gender", "marital", "anniversary", "phone", "line1", "line2",
              "city", "state", "postal", "emergency"):
        assert f'id="mp-{k}" name="{k}"' in form and f'for="mp-{k}"' in form, k
    assert 'name="birthday" type="date" autocomplete="bday"' in form
    assert "Save my details" in form


def test_the_page_shows_what_the_office_has_on_file(env):  # noqa: F811
    me = _me(env)
    me.update(name="Ana Rivers", birthdate="1988-03-03", phone="555 000 1111",
              metadata={"first_name": "Ana", "last_name": "Rivers", "goes_by": "Annie", "gender": "woman",
                        "marital_status": "married", "anniversary": "2012-06-09", "emergency_contact": "Sam",
                        "address": "12 Oak St, Apt 4, Dayton, OH 45402"})
    form = _form(_app(env).get("/my/details").text)
    for k, v in (("first", "Ana"), ("last", "Rivers"), ("goes_by", "Annie"), ("birthday", "1988-03-03"),
                 ("anniversary", "2012-06-09"), ("emergency", "Sam"), ("line1", "12 Oak St"), ("line2", "Apt 4"),
                 ("city", "Dayton"), ("state", "OH"), ("postal", "45402"), ("phone", "555 000 1111")):
        assert re.search(rf'id="mp-{k}" name="{k}"[^>]*value="{re.escape(v)}"', form), k
    assert '<option value="woman" selected>' in form and '<option value="married" selected>' in form


def test_an_imported_address_in_parts_shows_in_the_fields(env):  # noqa: F811
    _me(env)["metadata"] = {"address": {"line1": "9 Elm St", "city": "Columbus", "state": "GA", "zip": "31904"}}
    form = _form(_app(env).get("/my/details").text)
    assert 'value="9 Elm St"' in form and 'value="Columbus"' in form and 'value="31904"' in form


# ─── saving, and the office reading it ───────────────────────────────

def test_a_save_lands_where_the_office_reads_it(env):  # noqa: F811
    import church_roll as cr
    r = _save(_app(env), FULL)
    assert r.headers["location"] == "/my/details?done=details"
    me = _me(env)
    m = me["metadata"]
    assert me["name"] == "Ana Rivers-Cole" and m["first_name"] == "Ana" and m["last_name"] == "Rivers-Cole"
    assert me["birthdate"] == "1988-03-03" and me["phone"] == "(555) 123-4567"
    assert m["goes_by"] == "Annie" and m["gender"] == "woman" and m["marital_status"] == "married"
    assert m["anniversary"] == "2012-06-09" and m["emergency_contact"] == "Sam Rivers 555 222 3333"
    assert m["address"] == "12 Oak St, Apt 4, Dayton, OH 45402" and "mailing_address" not in m
    assert cr._address(m) == "12 Oak St, Apt 4, Dayton, OH 45402"            # the office's person page
    ev = [e for e in env.t["events"] if e.get("contact_id") == ANA and e.get("event_type") == "contact_edited"]
    assert ev and ev[-1]["data"]["edited_by"] == "member_app"
    assert {"name", "birthday", "address", "gender", "marital", "anniversary", "emergency", "goes_by"} <= set(
        ev[-1]["data"]["changes"])


def test_the_office_page_reads_the_saved_values(env):  # noqa: F811
    import church_roll_edit as cre
    _save(_app(env), FULL)
    got = cre.edit_block({"biz_id": tmm.BIZ, "tz": None, "by_id": {}}, ANA)
    assert (got["first"], got["last"], got["goes_by"]) == ("Ana", "Rivers-Cole", "Annie")
    assert got["birthday"] == "1988-03-03" and got["gender"] == "woman" and got["marital"] == "married"
    assert got["anniversary"] == "2012-06-09" and got["emergency"] == "Sam Rivers 555 222 3333"
    assert got["address"] == "12 Oak St, Apt 4, Dayton, OH 45402" and got["mobile"] == "(555) 123-4567"


def test_an_address_they_didnt_touch_is_never_respelled(env):  # noqa: F811
    office = "9 Oak Rd, Columbus Georgia, 31904"
    _me(env)["metadata"] = {"address": office}
    c = _app(env)
    form = _form(c.get("/my/details").text)
    shown = {k: re.search(rf'name="{k}"[^>]*value="([^"]*)"', form).group(1) for k in mpc.ADDRESS_KEYS}
    _save(c, {**FULL, **shown})
    assert _me(env)["metadata"]["address"] == office


def test_what_an_older_app_kept_moves_where_the_office_reads_it(env):  # noqa: F811
    _me(env)["metadata"] = {"mailing_address": {"line1": "5 Pine Ct", "city": "Dayton", "state": "OH", "postal": "45402"}}
    _save(_app(env), {"phone": "", "line1": "5 Pine Ct", "city": "Dayton", "state": "OH", "postal": "45402"})
    m = _me(env)["metadata"]
    assert m["address"] == "5 Pine Ct, Dayton, OH 45402" and "mailing_address" not in m


def test_an_older_page_saves_its_phone_and_address_and_nothing_else_moves(env):  # noqa: F811
    me = _me(env)
    me.update(birthdate="1988-03-03", metadata={"gender": "woman", "goes_by": "Annie"})
    _save(_app(env), {"phone": "555 123 4567", "line1": "1 Main St", "city": "Dayton", "state": "OH", "postal": "45402"})
    assert me["birthdate"] == "1988-03-03" and me["metadata"]["gender"] == "woman" and me["metadata"]["goes_by"] == "Annie"
    assert me["metadata"]["address"] == "1 Main St, Dayton, OH 45402"


def test_clearing_a_choice_clears_it_but_an_empty_birthday_keeps_the_one_on_file(env):  # noqa: F811
    me = _me(env)
    me.update(birthdate="1988-03-03", metadata={"gender": "woman", "emergency_contact": "Sam"})
    _save(_app(env), {**FULL, "birthday": "", "gender": "", "emergency": ""})
    assert me["birthdate"] == "1988-03-03"
    assert "gender" not in me["metadata"] and "emergency_contact" not in me["metadata"]


# ─── what's refused ──────────────────────────────────────────────────

@pytest.mark.parametrize("data,err", [
    ({"first": "", "last": "Rivers"}, "first_name"),
    ({"birthday": "not a day"}, "birthday"),
    ({"birthday": f"{date.today().year + 1}-01-01"}, "birthday"),
    ({"birthday": f"{date.today().year - 5}-01-01"}, "birthday_young"),
    ({"anniversary": "soon"}, "anniversary"),
])
def test_what_doesnt_save(env, data, err):  # noqa: F811
    before = dict(_me(env))
    r = _save(_app(env), {**FULL, **data})
    assert r.headers["location"] == f"/my/details?err={err}"
    assert _me(env)["name"] == before["name"] and _me(env).get("birthdate") == before.get("birthdate")


def test_a_teens_birthday_is_the_offices(env):  # noqa: F811
    teen = _me(env, TEEN)
    born = teen.get("birthdate")
    assert born                                                    # the fixture's teen has one, under 18
    c = _app(env, TEEN)
    h = c.get("/my/details").text
    assert "To change it, ask the church office." in h and 'name="birthday"' not in _form(h)
    _save(c, {**FULL, "first": "Tia", "last": "Rivers", "birthday": "1990-01-01"})
    assert _me(env, TEEN)["birthdate"] == born


def test_a_child_on_a_family_with_no_birthday_cant_give_one(env):  # noqa: F811
    me = _me(env)
    me["birthdate"] = None
    env.t["children"].append({"business_id": tmm.BIZ, "contact_id": ANA, "id": "k1"})
    c = _app(env)
    assert 'name="birthday"' not in _form(c.get("/my/details").text)
    _save(c, FULL)
    assert _me(env)["birthdate"] is None


def test_the_owners_preview_never_saves(env):  # noqa: F811
    env.who["preview"] = True
    r = _save(_app(env), FULL)
    assert "err=preview" in r.headers["location"] and _me(env).get("birthdate") != "1988-03-03"


def test_address_lines_round_trip():
    for line in ("123 Main St, Apt 4, Columbus, GA 31904", "12 Oak St, Dayton, OH 45402", "5 Pine Ct"):
        assert mpc.address_line(mpc.address_parts({"address": line})) == line
