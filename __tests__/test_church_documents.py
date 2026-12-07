"""Church documents (church_documents.py). Kevin 2026-12-04 on the Church
documents design (M-17): "build it": the bylaws, the policies, what the
church signed and the board's papers, each knowing who sees it, which
version is in effect and who has read it.

Pins:
  * who adds and changes them: the owner, admins and a Manager whose areas
    include the Office (every Manager while Who sees what is off); a Manager
    in another area, a Member-level login and a viewer read only (K7)
  * who sees what: a login that doesn't manage sees what's in effect, never
    a draft or a retired one, a board's drafts included (K3), and only the
    version in effect and older ones (K2); a board's papers only its members
    and whoever sees every board (church_board's own wall); another
    church's documents, teams, boards and decisions are unreachable
  * at owner, every login at the platform owner's own churches (K1)
  * counts and Needs you hold past the database's 1,000-row limit (M2)
  * a version: typed words take their contents from '# ' headings only; a
    Word file's headings come from its styles; a PDF's words are read page
    by page and a scan says so; anything else, an old .doc, a Word file
    with a DOCTYPE, and a file over 25 MB are refused in words
  * the version in effect is the newest whose day has come: a new version
    is a draft until it's put in effect (K6), a version that starts later
    shows as coming, and neither asks anybody anything until then
  * a read: once per login per version (twice keeps the first); a new
    version in effect asks again; a team's document lists its people who
    haven't read it, and a must-read one is urgent in Needs you
  * must read before serving only for a team's document
  * a review: putting a document in effect with "every N months" sets the
    review day; "Reviewed, no changes" moves it on N months
  * search finds the passage and the heading it's under, only in the
    version in effect of documents the login may see
  * a draft nobody has read deletes with its files; anything that's been in
    effect is retired, not deleted
  * a file's links are signed only for this document's own paths
  * the switch, the tables before their migration, and a business that
    isn't a church: status false or ready false, routes 404/503, nothing 500
  * a church that leaves takes its documents, versions, reads and files
"""
from __future__ import annotations

import fnmatch
import io
import os
import sys
import zipfile
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (ROOT, HERE):
    if p not in sys.path:
        sys.path.insert(0, p)

import church_areas  # noqa: E402
import church_documents as cd  # noqa: E402
import sb_clients  # noqa: E402
import storage_links  # noqa: E402
from auth_supabase import AuthedUser, require_user  # noqa: E402
from test_church_roles import FakeDB, _cmp  # noqa: E402

BIZ = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
NAMES = ("owner", "admin", "office", "care", "watcher", "deacon", "other_owner")
PEOPLE = {n: AuthedUser(id=f"00000000-0000-4000-8000-{i:012d}", email=f"{n}@lovecity.org", role="authenticated")
          for i, n in enumerate(NAMES, start=1)}
ID = {n: u.id for n, u in PEOPLE.items()}
T0 = datetime(2026, 12, 5, 16, 0, 0, tzinfo=timezone.utc)

KIDS = "aaaaaaaa-0000-4000-8000-000000000001"       # Children's Church, a team
GREETERS = "aaaaaaaa-0000-4000-8000-000000000002"   # Greeters, a team
THEIR_TEAM = "aaaaaaaa-0000-4000-8000-000000000003"
DEACONS = "bbbbbbbb-0000-4000-8000-000000000001"     # a board; the deacon login sits on it
THEIR_BOARD = "bbbbbbbb-0000-4000-8000-000000000002"
VOTE = "dddddddd-0000-4000-8000-000000000001"        # a decision of the Deacons
THEIR_VOTE = "dddddddd-0000-4000-8000-000000000002"
ANA, BEN, CARA, THEIRS = (f"cccccccc-0000-4000-8000-00000000000{i}" for i in range(1, 5))


def _ilike(row, col, val):
    v = row.get(col)
    if v is None:
        return False
    want = val.lower()
    return fnmatch.fnmatchcase(str(v).lower(), want) if "*" in want else str(v).lower() == want


def _no_limit(path):
    table, _, qs = path.partition("?")
    parts = [x for x in qs.split("&") if x and not x.startswith(("limit=", "order="))]
    return table + ("?" + "&".join(parts) if parts else "")


class DocsDB(FakeDB):
    """The three tables' defaults, a read once per person per version, ilike
    wildcards, and the tables missing before the migration. A read keeps its
    `order` and gets at most MAX_ROWS rows whatever its limit, as PostgREST
    does (the project's max-rows, as church_three's fake); count() is the
    database's count=exact, which has no limit (the M-17 review's M2)."""

    MAX_ROWS = 1000

    DEFAULTS = {
        "church_documents": {"short": "", "audience": "staff", "audience_teams": [], "audience_board": None,
                             "ask": "have", "places": [], "must_read": False, "chief_answers": True,
                             "review_months": None, "review_by": None, "reviewer": "", "status": "draft",
                             "sample_key": None, "updated_at": "2026-12-05T16:00:00+00:00"},
        "church_document_versions": {"file_path": None, "file_name": "", "mime": "", "size_bytes": 0, "pages": None,
                                     "body": "", "outline": [], "source": "typed", "scanned": False,
                                     "what_changed": "", "effective_on": None, "adopted_decision": None},
        "church_document_reads": {"contact_id": None, "user_id": None, "name": "", "how": "tick",
                                  "at": "2026-12-05T16:00:00+00:00"},
    }

    def _match(self, row, filters):
        plain = []
        for f in filters:
            if f[0] != "or" and f[1] == "ilike":
                if not _ilike(row, f[0], f[2]):
                    return False
            elif f[0] != "or" and f[1] == "like":           # case-sensitive, * is the wildcard
                if row.get(f[0]) is None or not fnmatch.fnmatchcase(str(row[f[0]]), f[2]):
                    return False
            else:
                plain.append(f)
        return super()._match(row, plain)

    def _gone(self, path):
        return self.missing and path.lstrip("/").split("?")[0].startswith("church_document")

    def get(self, path, **kw):
        if self._gone(path):
            return None
        rows = super().get(_no_limit(path), **kw)
        qs = dict(x.partition("=")[::2] for x in path.partition("?")[2].split("&") if x)
        for part in reversed([o for o in (qs.get("order") or "").split(",") if o]):
            col, _, way = part.partition(".")
            rows.sort(key=lambda r: (r.get(col) is None, r.get(col) if r.get(col) is not None else ""),
                      reverse=way.startswith("desc"))
        return rows[:min(int(qs.get("limit") or self.MAX_ROWS), self.MAX_ROWS)]

    def count(self, path):
        if self._gone(path):
            return None
        return len(super().get(_no_limit(path)))

    def post(self, path, body, prefer=None, **kw):
        if self._gone(path):
            return None
        table = path.lstrip("/").split("?")[0]
        rows = [{**self.DEFAULTS.get(table, {}), **r} for r in (body if isinstance(body, list) else [body])]
        if table == "church_document_reads":
            have = self.t.setdefault(table, [])
            fresh = []
            for r in rows:
                same = [h for h in have if h["document_id"] == r["document_id"] and h["version_n"] == r["version_n"]
                        and ((r["user_id"] and h["user_id"] == r["user_id"])
                             or (r["contact_id"] and h["contact_id"] == r["contact_id"]))]
                if same and "merge-duplicates" in (prefer or ""):
                    same[0].update(r)                          # an e-signature over a tick
                    continue
                if same and "ignore-duplicates" not in (prefer or ""):
                    return None
                if not same:
                    fresh.append(r)
            rows = fresh
        return super().post(path, rows, prefer=prefer, **kw) if rows else []

    def patch(self, path, body, **kw):
        return None if self._gone(path) else super().patch(path, body, **kw)

    def delete(self, path, **kw):
        table, filters, _ = self._parse(path)
        if table == "church_documents":
            gone = {r["id"] for r in self.t.get(table, []) if self._match(r, filters)}
            for child in ("church_document_versions", "church_document_reads"):
                self.t[child] = [r for r in self.t.get(child, []) if r["document_id"] not in gone]
        return super().delete(path, **kw)


@pytest.fixture
def db(monkeypatch):
    # The office login is a Manager whose areas include the Office; the care
    # login a Manager in People & Care (no Office, no meetings duty); the
    # deacon a member-role login on the Deacons board.
    seats = (("admin", "admin", None, "Ruth Admin"), ("office", "manager", None, "Olivia Office"),
             ("care", "manager", "people_care", "Carl Care"), ("watcher", "viewer", None, "Wes Watcher"),
             ("deacon", "member", None, "Darnell Deacon"))
    fake = DocsDB(
        businesses=[{"id": BIZ, "name": "Love City Church", "type": "ministry", "owner_id": ID["owner"],
                     "settings": {"practitioner_name": "Pastor Kevin"}},
                    {"id": OTHER, "name": "Grace Chapel", "type": "ministry", "owner_id": ID["other_owner"],
                     "settings": {}}],
        business_users=[{"business_id": BIZ, "user_id": ID[n], "role": r, "status": "active", "lane": lane,
                         "name": name, "invited_email": f"{n}@lovecity.org"} for n, r, lane, name in seats],
        contacts=[{"id": ANA, "business_id": BIZ, "name": "Ana Rivera"},
                  {"id": BEN, "business_id": BIZ, "name": "Ben Okafor"},
                  {"id": CARA, "business_id": BIZ, "name": "Cara Diaz"},
                  {"id": THEIRS, "business_id": OTHER, "name": "Grace Member"}],
        groups=[{"id": KIDS, "business_id": BIZ, "name": "Children's Church", "kind": "team", "active": True},
                {"id": GREETERS, "business_id": BIZ, "name": "Greeters", "kind": "team", "active": True},
                {"id": THEIR_TEAM, "business_id": OTHER, "name": "Their team", "kind": "team", "active": True}],
        group_members=[{"business_id": BIZ, "group_id": KIDS, "contact_id": ANA, "role": "leader"},
                       {"business_id": BIZ, "group_id": KIDS, "contact_id": BEN, "role": "member"},
                       {"business_id": BIZ, "group_id": KIDS, "contact_id": CARA, "role": "member"},
                       {"business_id": BIZ, "group_id": GREETERS, "contact_id": CARA, "role": "member"}],
        church_boards=[{"id": DEACONS, "business_id": BIZ, "name": "Deacons", "archived": False, "sort": 0},
                       {"id": THEIR_BOARD, "business_id": OTHER, "name": "Their board", "archived": False, "sort": 0}],
        church_board_members=[{"business_id": BIZ, "board_id": DEACONS, "user_id": ID["deacon"], "contact_id": None,
                               "name": "Darnell Deacon", "active": True}],
        church_board_decisions=[{"id": VOTE, "business_id": BIZ, "board_id": DEACONS, "motion": "Adopt the bylaws.",
                                 "votes_for": 7, "votes_against": 0, "votes_abstain": 0, "result": "carried",
                                 "decided_on": "2026-11-12"},
                                {"id": THEIR_VOTE, "business_id": OTHER, "board_id": THEIR_BOARD, "motion": "Theirs",
                                 "votes_for": 1, "votes_against": 0, "votes_abstain": 0, "result": "carried",
                                 "decided_on": "2026-11-12"}],
        church_documents=[], church_document_versions=[], church_document_reads=[],
    )
    fake.missing = False
    for name in ("get", "post", "patch", "delete", "count"):
        monkeypatch.setattr(sb_clients, f"sb_{name}_as_service", getattr(fake, name))
    monkeypatch.setenv("CHURCH_DOCUMENTS", "on")
    monkeypatch.setenv("CHURCH_AREAS", "on")
    monkeypatch.setenv("PLATFORM_OWNER_EMAIL", "owner@lovecity.org")
    import member_asks
    monkeypatch.setattr(member_asks, "platform_church", lambda b: False)   # Love City isn't the platform's here
    areas = {ID["office"]: ["office", "messages_safety"], ID["care"]: ["people_care"],
             ID["watcher"]: ["people_care"], ID["deacon"]: ["people_care"]}
    monkeypatch.setattr(church_areas, "my_areas", lambda biz, uid, role: {"areas": areas.get(uid)})
    fake.now = T0
    monkeypatch.setattr(cd, "_now", lambda: fake.now)
    monkeypatch.setattr(cd, "_tz", lambda biz: ZoneInfo("America/New_York"))
    fake.files, fake.dropped = {}, []

    def put(path, data, media):
        fake.files[path] = (data, media)
        return True, 200, ""
    monkeypatch.setattr(cd, "storage_put", put)
    monkeypatch.setattr(cd, "storage_drop", lambda path: fake.dropped.append(path))
    monkeypatch.setattr(storage_links, "has_service_key", lambda: True)
    monkeypatch.setattr(storage_links, "signed_url_sync",
                        lambda bucket, path, ttl=0, download_as=None: f"https://signed/{bucket}/{path}?dl={download_as or ''}")
    return fake


def client(name) -> TestClient:
    app = FastAPI()
    app.include_router(cd.router)
    app.dependency_overrides[require_user] = lambda: PEOPLE[name]
    return TestClient(app)


def ok(resp):
    assert resp.status_code == 200, resp.text
    return resp.json()


def _new(who="owner", **kw):
    body = {"business_id": BIZ, "kind": "policy", "title": "Child Safety Policy", **kw}
    return client(who).post("/church/documents", json=body)


def _typed(doc_id, words, who="owner", **kw):
    return client(who).post(f"/church/documents/{doc_id}/versions", data={"business_id": BIZ, "body": words, **kw})


def _file(doc_id, name, raw, who="owner", **kw):
    return client(who).post(f"/church/documents/{doc_id}/versions", data={"business_id": BIZ, **kw},
                            files={"file": (name, raw, "application/octet-stream")})


def _patch(doc_id, who="owner", **kw):
    return client(who).patch(f"/church/documents/{doc_id}", json={"business_id": BIZ, **kw})


def _detail(doc_id, who="owner", **params):
    return client(who).get(f"/church/documents/{doc_id}", params={"business_id": BIZ, **params})


def _library(who="owner"):
    return ok(client(who).get("/church/documents", params={"business_id": BIZ}))


def _live(who="owner", words="# Purpose\nKeep every child safe.\n# Two adults\nTwo screened adults in every room.",
          **kw):
    """A document with one typed version, in effect."""
    doc = ok(_new(who, **kw))["id"]
    ok(_typed(doc, words, who))
    ok(_patch(doc, who, status="in_effect"))
    return doc


def _pdf(lines):
    """A one-page PDF whose words are these lines (none: a scan's blank page)."""
    text = " ".join(f"({ln}) Tj 0 -16 Td" for ln in lines)
    content = f"BT /F1 12 Tf 72 720 Td {text} ET" if lines else ""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def _docx(paras, head=""):
    """A Word file: (style, words) paragraphs."""
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    parts = []
    for style, words in paras:
        ppr = '<w:pPr><w:pStyle w:val="' + style + '"/></w:pPr>' if style else ""
        parts.append("<w:p>" + ppr + "<w:r><w:t>" + words + "</w:t></w:r></w:p>")
    xml = head + '<w:document xmlns:w="' + ns + '"><w:body>' + "".join(parts) + "</w:body></w:document>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


# ─── Who adds and changes them ────────────────────────────────────────

def test_the_owner_admins_and_the_office_add_documents_and_no_one_else(db):
    for who in ("owner", "admin", "office"):
        assert _new(who).status_code == 200, who
    for who in ("care", "watcher", "deacon"):
        r = _new(who)
        assert r.status_code == 403, who
        assert "Manager with the Office area" in r.json()["detail"]
    assert ok(client("care").get("/church/documents/status", params={"business_id": BIZ})) == \
        {"enabled": True, "ready": True, "manage": False}
    assert ok(client("office").get("/church/documents/status", params={"business_id": BIZ}))["manage"] is True


def test_while_who_sees_what_is_off_every_manager_manages_and_no_one_below(db, monkeypatch):
    monkeypatch.setenv("CHURCH_AREAS", "off")
    assert _new("care").status_code == 200
    assert _new("deacon").status_code == 403                               # a Member-level login (K7)
    assert _new("watcher").status_code == 403


def test_a_document_needs_a_title_a_kind_and_an_audience_of_its_own_church(db):
    assert _new(title="  ").status_code == 400
    assert _new(kind="memo").status_code == 400
    assert client("owner").post("/church/documents", json={"business_id": BIZ, "title": "No kind"}).status_code == 400
    assert _new(audience="teams").status_code == 400                       # teams need teams
    assert _new(audience="teams", audience_teams=[THEIR_TEAM]).status_code == 400
    assert _new(audience="board").status_code == 400                       # a board needs its board
    assert _new(audience="board", audience_board=THEIR_BOARD).status_code == 400
    assert _new(audience="world").status_code == 400
    d = ok(_new(audience="teams", audience_teams=[KIDS, KIDS], must_read=True))["document"]
    assert d["audience_teams"] == [KIDS] and d["must_read"] is True and d["status"] == "draft"
    assert d["audience_words"] == "Children's Church"


def test_must_read_before_serving_is_only_for_a_teams_document(db):
    d = ok(_new(audience="everyone", must_read=True))["document"]
    assert d["must_read"] is False
    doc = ok(_new(audience="teams", audience_teams=[KIDS], must_read=True))["id"]
    assert ok(_patch(doc, audience="staff"))["document"]["must_read"] is False


def test_only_that_boards_members_and_the_bosses_file_its_papers(db, monkeypatch):
    monkeypatch.setenv("CHURCH_AREAS", "off")      # the care Manager manages, but sits on no board
    next(u for u in db.t["business_users"] if u["user_id"] == ID["deacon"])["role"] = "manager"
    r = _new("care", kind="board", title="Deacons' minutes", audience="board", audience_board=DEACONS)
    assert r.status_code == 403
    assert _new("deacon", kind="board", title="Deacons' minutes", audience="board",
                audience_board=DEACONS).status_code == 200
    assert _new("owner", kind="board", title="Board papers", audience="teams",
                audience_teams=[KIDS]).status_code == 400


# ─── Who sees what ────────────────────────────────────────────────────

def test_a_login_that_doesnt_manage_sees_only_whats_in_effect(db):
    draft = ok(_new(title="Draft policy"))["id"]
    live = _live(title="Building Use Policy", audience="staff")
    gone = _live(title="Old Policy")
    ok(_patch(gone, status="retired"))
    seen = {d["title"] for d in _library("care")["documents"]}
    assert seen == {"Building Use Policy"}
    assert _detail(draft, "care").status_code == 404
    assert _detail(gone, "care").status_code == 404
    assert ok(_detail(live, "care"))["reading"]["body"].startswith("# Purpose")
    assert {d["title"] for d in _library("office")["documents"]} == {"Draft policy", "Building Use Policy", "Old Policy"}


def test_a_boards_papers_are_its_members_and_the_bosses(db):
    # The office Manager keeps the meetings (church_duties: the meetings duty
    # goes by the Office area when no lane names it), so it sees every board,
    # as Board & minutes does; the care Manager and the viewer don't.
    doc = _live(kind="board", title="Deacons' minutes, November", audience="board", audience_board=DEACONS)
    for who in ("owner", "admin", "office", "deacon"):
        assert _detail(doc, who).status_code == 200, who
        assert any(d["id"] == doc for d in _library(who)["documents"]), who
    for who in ("care", "watcher"):
        assert _detail(doc, who).status_code == 404, who
        assert not any(d["id"] == doc for d in _library(who)["documents"]), who
    hits = ok(client("care").get("/church/documents/search", params={"business_id": BIZ, "q": "adults"}))["hits"]
    assert hits == []


def test_another_churchs_documents_are_unreachable(db):
    doc = _live()
    db.t["church_documents"][0]["business_id"] = OTHER
    for c in db.t["church_document_versions"]:
        c["business_id"] = OTHER
    assert _detail(doc).status_code == 404
    assert _library()["documents"] == []
    assert _patch(doc, title="Mine now").status_code == 404
    assert client("owner").post(f"/church/documents/{doc}/read", json={"business_id": BIZ}).status_code == 404
    # And a login of one church can't open another's library at all.
    assert client("other_owner").get("/church/documents", params={"business_id": BIZ}).status_code in (403, 404)


# ─── Versions ─────────────────────────────────────────────────────────

def test_typed_words_take_their_contents_from_hash_headings_only(db):
    doc = ok(_new())["id"]
    got = ok(_typed(doc, "# Purpose\nWe keep children safe.\n1. Two adults in every room\nARTICLE ONE\n# Check-in\n"
                         "Every child is checked in."))
    assert got["reading"]["outline"] == ["Purpose", "Check-in"]
    assert got["reading"]["n"] == 1 and got["reading"]["source"] == "typed"
    assert _typed(doc, "   ").status_code == 400


def test_a_word_files_headings_come_from_its_styles(db):
    doc = ok(_new(title="Bylaws", kind="governing"))["id"]
    raw = _docx([("Title", "Bylaws of the Church"), ("Heading1", "Article IV. Members' meetings"),
                 ("", "A quorum is 15% of the active members."), ("ListParagraph", "Notice is given 14 days ahead.")])
    got = ok(_file(doc, "Bylaws v4.docx", raw, what_changed="A quorum is now 15%."))
    r = got["reading"]
    assert r["source"] == "docx" and r["outline"] == ["Bylaws of the Church", "Article IV. Members' meetings"]
    assert "- Notice is given 14 days ahead." in r["body"]
    assert r["file"]["name"] == "Bylaws v4.docx" and r["file"]["view_url"].startswith("https://signed/church-documents/")
    path = db.t["church_document_versions"][0]["file_path"]
    assert path.startswith(f"{BIZ}/{doc}/1-") and path.endswith(".docx") and path in db.files
    assert got["versions"][0]["what_changed"] == "A quorum is now 15%."


def test_a_pdfs_words_are_read_and_a_scan_says_so(db):
    doc = ok(_new())["id"]
    lines = ["CHILD SAFETY POLICY", "Two screened adults are present in every classroom at all times.",
             "Children are released only to the adult holding the matching tag."] * 2
    r = ok(_file(doc, "child-safety.pdf", _pdf(lines)))["reading"]
    assert r["source"] == "pdf" and r["pages"] == 1 and r["scanned"] is False
    assert "Two screened adults" in r["body"] and "CHILD SAFETY POLICY" in r["outline"]
    scan = ok(_file(doc, "scan.pdf", _pdf([])))["reading"]
    assert scan["scanned"] is True and "scan" in scan["scanned_words"] and scan["n"] == 2


def test_a_pdf_reads_in_paragraphs_and_headings_not_printed_lines(db, monkeypatch):
    """Kevin, 2026-12-06: the bylaws "looks mashed together". The office's reader gets a PDF's words shaped
    (cd.reflow): a wrapped sentence joined, its parts and sub-heads marked; the record keeps the words as read."""
    doc = ok(_new(kind="governing", title="Constitution and Bylaws"))["id"]
    lines = ["BYLAWS", "I. Membership",
             "A member is a person who has professed faith, been baptized, and completed the membership",
             "class the elders offer each season, and who keeps the covenant of this church.",
             "A. Voting:", "Every member aged eighteen or over may vote at a meeting of the members."]
    writes = []
    real_patch = sb_clients.sb_patch_as_service
    monkeypatch.setattr(sb_clients, "sb_patch_as_service",
                        lambda path, body, *a, **kw: (writes.append(body), real_patch(path, body, *a, **kw))[1])
    r = ok(_file(doc, "bylaws.pdf", _pdf(lines)))["reading"]
    assert not [w for w in writes if "outline" in w]          # kept right at the upload: nothing to mend after
    assert r["source"] == "pdf"
    assert r["body"].split("\n\n") == [
        "# BYLAWS", "# I. Membership",
        "A member is a person who has professed faith, been baptized, and completed the membership class the "
        "elders offer each season, and who keeps the covenant of this church.",
        "## A. Voting:", "Every member aged eighteen or over may vote at a meeting of the members."]
    assert r["outline"] == ["BYLAWS", "I. Membership"]
    kept = db.t["church_document_versions"][-1]
    assert "#" not in kept["body"] and "the membership\nclass the elders" in kept["body"]
    assert kept["outline"] == ["BYLAWS", "I. Membership"]          # the library's Contents too
    # A PDF kept before the reflow holds the headings read line by line: the first open keeps the reflowed ones.
    kept["outline"] = ["BYLAWS", "class the elders offer"]
    ok(_patch(doc, status="in_effect"))
    assert ok(_detail(doc))["document"]["version"]["outline"] == ["BYLAWS", "I. Membership"]
    assert kept["outline"] == ["BYLAWS", "I. Membership"]
    shelf = next(cd_ for cd_ in _library()["documents"] if cd_["id"] == doc)
    assert shelf["version"]["outline"] == ["BYLAWS", "I. Membership"]


def test_anything_but_a_pdf_or_a_word_file_is_refused_in_words(db, monkeypatch):
    doc = ok(_new())["id"]
    r = _file(doc, "policy.doc", b"\xd0\xcf\x11\xe0 old word")
    assert r.status_code == 400 and ".docx" in r.json()["detail"]
    assert _file(doc, "notes.txt", b"just words").status_code == 400
    assert _file(doc, "empty.pdf", b"").status_code == 400
    evil = _docx([("", "x")], head='<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaa">]>')
    assert _file(doc, "evil.docx", evil).status_code == 400
    assert _file(doc, "broken.pdf", b"%PDF-1.4 not really").status_code == 400
    monkeypatch.setattr(cd, "FILE_MAX", 1000)
    r = _file(doc, "big.pdf", _pdf(["x" * 50] * 30))
    assert r.status_code == 413
    assert db.files == {} and db.t["church_document_versions"] == []


def test_the_version_in_effect_is_the_newest_whose_day_has_come(db):
    doc = _live(title="Bylaws", kind="governing", audience="everyone", ask="read")
    ok(_typed(doc, "# Article IV\nA quorum is 15%.", what_changed="A quorum is now 15%."))
    got = ok(_put(doc, 2, effective_on="2027-01-01"))
    c = got["document"]
    assert c["version"]["n"] == 1 and c["coming"]["n"] == 2 and c["coming"]["effective_words"] == "January 1, 2027"
    assert [v["n"] for v in got["versions"]] == [2, 1]
    assert [v["current"] for v in got["versions"]] == [False, True] and got["versions"][0]["coming"] is True
    assert ok(_detail(doc))["reading"]["n"] == 1                       # the one in effect opens first
    assert ok(_detail(doc, n="2"))["reading"]["body"].startswith("# Article IV")
    assert _detail(doc, n="9").status_code == 404
    db.now = datetime(2027, 1, 1, 15, 0, tzinfo=timezone.utc)          # 10 am in New York
    assert ok(_detail(doc))["document"]["version"]["n"] == 2


def test_a_version_records_the_board_decision_that_adopted_it_only_its_own_churchs(db):
    doc = _live(title="Bylaws", kind="governing")
    assert client("owner").patch(f"/church/documents/{doc}/versions/1",
                                 json={"business_id": BIZ, "adopted_decision": THEIR_VOTE}).status_code == 400
    got = ok(client("owner").patch(f"/church/documents/{doc}/versions/1",
                                   json={"business_id": BIZ, "adopted_decision": VOTE, "effective_on": "2026-11-12"}))
    assert got["versions"][0]["adopted"]["words"] == "Deacons · 7 to 0 · November 12, 2026"
    hist = _library()["history"]
    assert hist[0]["title"] == "Bylaws adopted" and hist[0]["sub"].startswith("Deacons")


def test_nothing_goes_in_effect_without_its_words(db):
    doc = ok(_new())["id"]
    r = _patch(doc, status="in_effect")
    assert r.status_code == 400 and "file or the words" in r.json()["detail"]


# ─── Reads ────────────────────────────────────────────────────────────

def test_a_read_is_once_per_login_per_version_and_a_new_version_asks_again(db):
    doc = _live(ask="read", audience="staff")
    first = ok(client("care").post(f"/church/documents/{doc}/read", json={"business_id": BIZ}))
    assert first["me"]["read_at"]
    db.now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    again = ok(client("care").post(f"/church/documents/{doc}/read", json={"business_id": BIZ}))
    assert again["me"]["read_at"] == first["me"]["read_at"]
    rows = db.t["church_document_reads"]
    assert len(rows) == 1 and rows[0]["name"] == "Carl Care" and rows[0]["version_n"] == 1 and rows[0]["how"] == "tick"
    st = ok(_detail(doc))["reads"]
    assert st["read"] == 1 and st["of"] == 6                               # the owner and five logins
    assert "Carl Care" in [p["name"] for p in st["done"]] and "Carl Care" not in [p["name"] for p in st["waiting"]]
    ok(_typed(doc, "# Purpose\nNew words."))
    assert ok(_detail(doc))["reads"]["read"] == 1                          # a draft asks no one yet (K6)
    ok(_put(doc, 2))
    assert ok(_detail(doc))["reads"]["read"] == 0
    assert ok(_detail(doc, "care"))["me"]["read_at"] is None


def test_a_login_is_asked_only_where_its_yes_counts(db):
    team = _live(title="Child Safety Policy", audience="teams", audience_teams=[KIDS], ask="read")
    assert ok(_detail(team))["me"]["may_read"] is False                    # the team says so in the members app
    r = client("owner").post(f"/church/documents/{team}/read", json={"business_id": BIZ})
    assert r.status_code == 400 and "members app" in r.json()["detail"]
    assert db.t["church_document_reads"] == []
    board = _live(title="Deacons' Covenant", kind="board", audience="board", audience_board=DEACONS, ask="sign")
    assert ok(_detail(board, "deacon"))["me"]["may_read"] is True           # on the board
    assert ok(_detail(board))["me"]["may_read"] is False                   # sees every board, sits on none
    staff = _live(title="Social Media Policy", audience="staff", ask="read")
    assert ok(_detail(staff, "watcher"))["me"]["may_read"] is True
    have = _live(title="Statement of Faith", kind="governing", audience="everyone", ask="have")
    assert ok(_detail(have))["me"]["may_read"] is False


def test_a_draft_has_nothing_to_read(db):
    doc = ok(_new())["id"]
    ok(_typed(doc, "# Words"))
    assert client("owner").post(f"/church/documents/{doc}/read", json={"business_id": BIZ}).status_code == 400


def test_a_teams_document_lists_who_hasnt_read_it_and_a_must_read_is_urgent(db):
    doc = _live(title="Child Safety Policy", audience="teams", audience_teams=[KIDS], ask="read", must_read=True)
    db.t["church_document_reads"].append({"id": "r1", "business_id": BIZ, "document_id": doc, "version_n": 1,
                                          "contact_id": ANA, "user_id": None, "name": "Ana Rivera", "how": "tick",
                                          "at": "2026-12-05T15:00:00+00:00"})
    st = ok(_detail(doc))["reads"]
    assert (st["read"], st["of"]) == (1, 3)
    assert [p["name"] for p in st["waiting"]] == ["Ben Okafor", "Cara Diaz"]
    lib = _library()
    need = next(n for n in lib["needs"] if n["kind"] == "read")
    assert need["line"] == "2 people haven’t read the Child Safety Policy." and need["urgent"] is True
    assert lib["documents"][0]["reads"] == {"asked": True, "n": 1, "read": 1, "of": 3}
    assert _library("care")["needs"] == []                                 # Needs you is the office's
    assert "waiting" not in ok(_detail(doc, "care"))["reads"]              # names are the office's


def test_a_document_to_sign_says_who_hasnt_signed(db):
    _live(title="Volunteer Agreement", kind="agreement", audience="teams", audience_teams=[KIDS], ask="sign")
    need = next(n for n in _library()["needs"] if n["kind"] == "read")
    assert need["line"] == "3 people haven’t signed the Volunteer Agreement."


def test_everyone_at_church_is_counted_not_chased(db):
    doc = _live(title="Statement of Faith", kind="governing", audience="everyone", ask="read")
    st = ok(_detail(doc))["reads"]
    assert st["of"] is None and st["waiting"] == []
    assert not [n for n in _library()["needs"] if n["kind"] == "read"]


# ─── Reviews ──────────────────────────────────────────────────────────

def test_a_review_day_is_set_when_it_goes_in_effect_and_moves_on_when_reviewed(db):
    doc = ok(_new(review_months=12, reviewer="Pastor & Deacons"))["id"]
    ok(_typed(doc, "# Words"))
    c = ok(_patch(doc, status="in_effect"))["document"]
    assert c["review"]["by"] == "2027-12-05" and c["review"]["every"] == "every year" and c["review"]["months"] == 12
    db.now = datetime(2027, 11, 1, 16, tzinfo=timezone.utc)
    need = next(n for n in _library()["needs"] if n["kind"] == "review")
    assert need["line"] == "Child Safety Policy is due for its review by December 5, 2027."
    assert need["sub"] == "Pastor & Deacons"
    c = ok(client("owner").post(f"/church/documents/{doc}/reviewed", json={"business_id": BIZ}))["document"]
    assert c["review"]["by"] == "2028-11-01"
    assert not [n for n in _library()["needs"] if n["kind"] == "review"]
    assert client("care").post(f"/church/documents/{doc}/reviewed", json={"business_id": BIZ}).status_code == 403
    assert ok(_patch(doc, review_months=0))["document"]["review"]["every"] == ""
    assert _patch(doc, review_months=500).status_code == 400
    assert _patch(doc, review_by="someday").status_code == 400


def test_review_words_a_draft_and_an_overdue_next_step_read_plainly(db):
    assert [cd._every(m) for m in (12, 24, 36, 18, None)] == [
        "every year", "every two years", "every three years", "every 18 months", ""]
    draft = ok(_new(title="Facility Rental Agreement", kind="agreement"))["id"]
    assert next(c for c in _library()["documents"] if c["id"] == draft)["meta"] == "A draft, no file yet"
    ok(_typed(draft, "# Terms"))
    assert next(c for c in _library()["documents"] if c["id"] == draft)["meta"] == "Version 1 · a draft"
    doc = _live(title="Social Media Policy", kind="policy", review_months=12, reviewer="The office")
    db.now = datetime(2028, 1, 5, 16, tzinfo=timezone.utc)                # its review was due 2027-12-05
    step = _library()["history"][-1]
    assert (step["year"], step["doc_id"]) == ("Next", doc)
    assert step["sub"] == "The office · was due December 5, 2027"


# ─── Search ───────────────────────────────────────────────────────────

def test_a_search_passage_is_plain_words_from_its_own_part(db):
    _live(title="Child Safety Policy", audience="staff",
          words="# Who it applies to\n- Every volunteer\n- Anyone who drives a child\n# The two-adult rule\n"
                "Two screened adults are in every room.\nDoors stay open.\n# Check-in\nEvery child gets a tag.")
    hit = ok(client("owner").get("/church/documents/search", params={"business_id": BIZ, "q": "two adults"}))["hits"][0]
    assert hit["section"] == "The two-adult rule"
    assert hit["snippet"] == "Two screened adults are in every room. Doors stay open."    # short: the next line joins
    hit = ok(client("owner").get("/church/documents/search", params={"business_id": BIZ, "q": "drives"}))["hits"][0]
    assert hit["snippet"] == "Anyone who drives a child"                              # no dash, no next part
    assert hit["section"] == "Who it applies to"


def test_search_finds_the_passage_and_its_heading_in_the_version_in_effect(db):
    doc = _live(title="Child Safety Policy", audience="staff",
                words="# Purpose\nWe keep children safe.\n# Two adults\nTwo screened adults stay in every classroom.")
    ok(_typed(doc, "# Two adults\nThree adults in every classroom.", effective_on="2027-06-01"))
    _live(title="Building Use Policy", audience="staff", words="# Rooms\nBook rooms a week ahead.")
    draft = ok(_new(title="Hidden draft"))["id"]
    ok(_typed(draft, "# Two adults\nscreened adults in drafts"))
    hits = ok(client("care").get("/church/documents/search",
                                 params={"business_id": BIZ, "q": "how many screened adults?"}))["hits"]
    assert [h["title"] for h in hits] == ["Child Safety Policy"]
    assert hits[0]["section"] == "Two adults" and "screened adults" in hits[0]["snippet"] and hits[0]["n"] == 1
    office = ok(client("office").get("/church/documents/search", params={"business_id": BIZ, "q": "screened"}))["hits"]
    assert {h["title"] for h in office} == {"Child Safety Policy"}         # a draft has no version in effect
    assert ok(client("care").get("/church/documents/search", params={"business_id": BIZ, "q": "  "}))["hits"] == []


def test_older_versions_with_the_same_words_never_crowd_out_the_one_in_effect(db):
    doc = _live(title="Bylaws", audience="staff", words="# Quorum\nA quorum is ten members (version 1).")
    db.t["church_document_versions"][0]["effective_on"] = "2026-01-01"
    for n in range(2, 252):                                          # more that match than one page of 200 holds
        db.t["church_document_versions"].append({
            "business_id": BIZ, "document_id": doc, "n": n, "body": f"# Quorum\nA quorum is {n} members.",
            "outline": ["Quorum"], "source": "typed", "effective_on": "2026-11-01" if n == 251 else "2026-01-01"})
    hits = cd.search(cd._access(BIZ, PEOPLE["owner"]), "quorum")["hits"]
    assert [(h["title"], h["n"]) for h in hits] == [("Bylaws", 251)] and "251 members" in hits[0]["snippet"]


def test_outside_the_office_a_document_with_nothing_in_effect_yet_isnt_found_by_its_summary(db):
    doc = ok(_new(title="Safe Sanctuary Policy", audience="everyone", ask="read", short="Who watches the doors."))["id"]
    ok(_typed(doc, "# Doors\nWho watches the doors."))
    ok(_patch(doc, status="in_effect", effective_on="2027-03-01"))   # only a coming version
    assert [h["title"] for h in cd.search(cd._access(BIZ, PEOPLE["owner"]), "doors")["hits"]] == ["Safe Sanctuary Policy"]
    assert cd.search(cd._access(BIZ, PEOPLE["deacon"]), "doors")["hits"] == []          # the review's N2
    assert cd.search({"biz": cd._access(BIZ, PEOPLE["owner"])["biz"]}, "sanctuary", sees=lambda d: True)["hits"] == []


def test_chief_searches_only_documents_that_let_it_answer(db):
    _live(title="Child Safety Policy", audience="staff", chief_answers=False)
    me = cd._access(BIZ, PEOPLE["owner"])
    assert cd.search(me, "screened adults", chief=True)["hits"] == []
    assert len(cd.search(me, "screened adults")["hits"]) == 1


# ─── Deleting and retiring ────────────────────────────────────────────

def test_a_draft_nobody_read_deletes_with_its_files_and_anything_in_effect_is_retired(db):
    doc = ok(_new())["id"]
    ok(_file(doc, "child-safety.pdf", _pdf(["CHILD SAFETY", "Two adults in every room at all times, always."] * 3)))
    path = db.t["church_document_versions"][0]["file_path"]
    assert client("care").delete(f"/church/documents/{doc}", params={"business_id": BIZ}).status_code == 403
    assert ok(client("owner").delete(f"/church/documents/{doc}", params={"business_id": BIZ}))["deleted"] == doc
    assert db.t["church_documents"] == [] and db.t["church_document_versions"] == [] and db.dropped == [path]
    live = _live()
    r = client("owner").delete(f"/church/documents/{live}", params={"business_id": BIZ})
    assert r.status_code == 400 and "retired" in r.json()["detail"]
    assert ok(_patch(live, status="retired"))["document"]["status"] == "retired"


def test_a_files_link_is_signed_only_for_this_documents_own_paths(db):
    doc = ok(_new())["id"]
    ok(_file(doc, "p.pdf", _pdf(["CHILD SAFETY", "Two adults in every room at all times, always."] * 3)))
    row = db.t["church_document_versions"][0]
    assert cd.file_key(BIZ, doc, row["file_path"])
    assert not cd.file_key(BIZ, doc, f"{OTHER}/{doc}/1-{'a' * 32}.pdf")
    assert not cd.file_key(BIZ, doc, f"{BIZ}/{doc}/../other/1-{'a' * 32}.pdf")
    row["file_path"] = f"{OTHER}/{doc}/1-{'a' * 32}.pdf"
    assert ok(_detail(doc))["reading"]["file"] is None


# ─── The switch, the migration, and churches only ─────────────────────

def test_the_switch(db, monkeypatch):
    monkeypatch.setenv("CHURCH_DOCUMENTS", "owner")
    assert ok(client("owner").get("/church/documents/status", params={"business_id": BIZ}))["enabled"] is True
    assert ok(client("admin").get("/church/documents/status", params={"business_id": BIZ}))["enabled"] is False
    assert client("admin").get("/church/documents", params={"business_id": BIZ}).status_code == 404
    monkeypatch.setenv("CHURCH_DOCUMENTS", "sideways")
    assert cd.mode() == "off"
    monkeypatch.setenv("CHURCH_DOCUMENTS", "off")
    assert client("owner").get("/church/documents", params={"business_id": BIZ}).status_code == 404
    monkeypatch.delenv("CHURCH_DOCUMENTS")
    assert cd.mode() == "on"                                               # pushed for every church at once
    assert ok(client("admin").get("/church/documents/status", params={"business_id": BIZ}))["enabled"] is True


def test_before_the_migration_nothing_answers_500(db):
    db.missing = True
    assert ok(client("owner").get("/church/documents/status", params={"business_id": BIZ})) == \
        {"enabled": True, "ready": False, "manage": True}
    for r in (client("owner").get("/church/documents", params={"business_id": BIZ}),
              _new(),
              client("owner").get("/church/documents/search", params={"business_id": BIZ, "q": "quorum"})):
        assert r.status_code == 503, r.text


def test_a_business_that_isnt_a_church_has_no_documents_here(db):
    db.t["businesses"][0]["type"] = "salon"
    assert ok(client("owner").get("/church/documents/status", params={"business_id": BIZ}))["enabled"] is False
    assert client("owner").get("/church/documents", params={"business_id": BIZ}).status_code == 404


# ─── Samples ──────────────────────────────────────────────────────────

def test_a_sample_starts_a_draft_with_the_churchs_name_and_the_teams_it_fits(db):
    import church_document_samples as cds
    listing = ok(client("office").get("/church/documents/samples", params={"business_id": BIZ}))
    assert "isn't legal advice" in listing["note"] and "insurance" in listing["note"]
    assert {s["key"] for s in listing["samples"]} == set(cds.BY_KEY) and all(s["started"] is None for s in listing["samples"])
    got = ok(client("office").post("/church/documents/from-sample", json={"business_id": BIZ, "key": "child_safety"}))
    d, r = got["document"], got["reading"]
    assert got["id"] == d["id"] and d["status"] == "draft" and d["sample_key"] == "child_safety"
    assert d["audience"] == "teams" and d["audience_teams"] == [KIDS] and d["must_read"] is True
    assert r["source"] == "sample" and r["sample_note"] == cds.NOTE
    assert "Love City Church welcomes children" in r["body"] and "[Church name]" not in r["body"]
    assert r["outline"][:2] == ["Purpose", "Who may serve"]
    again = ok(client("office").get("/church/documents/samples", params={"business_id": BIZ}))
    assert next(s for s in again["samples"] if s["key"] == "child_safety")["started"] == d["id"]
    # No team fits the media words: the office's until it picks.
    media = ok(client("office").post("/church/documents/from-sample",
                                     json={"business_id": BIZ, "key": "social_media"}))["document"]
    assert media["audience"] == "staff" and media["must_read"] is False
    # An agreement everyone who serves reads goes to every team.
    vol = ok(client("office").post("/church/documents/from-sample",
                                   json={"business_id": BIZ, "key": "volunteer_agreement"}))["document"]
    assert sorted(vol["audience_teams"]) == sorted([KIDS, GREETERS]) and vol["ask"] == "read"
    assert client("office").post("/church/documents/from-sample",
                                 json={"business_id": BIZ, "key": "nope"}).status_code == 404
    assert client("care").get("/church/documents/samples", params={"business_id": BIZ}).status_code == 403
    assert client("care").post("/church/documents/from-sample",
                               json={"business_id": BIZ, "key": "benevolence"}).status_code == 403


def test_every_sample_is_whole():
    import church_document_samples as cds
    for s in cds.SAMPLES:
        assert s["kind"] in cd.KINDS and s["ask"] in cd.ASKS and set(s["places"]) <= set(cd.PLACES), s["key"]
        assert 1 <= len(s["title"]) <= cd.TITLE_MAX and len(s["short"]) <= cd.SHORT_MAX, s["key"]
        heads = cd.outline_of(s["body"], marked=True)
        assert len(heads) >= 3, s["key"]
        assert "{" not in s["body"] and "[" not in s["body"].replace(cds.NAME, ""), s["key"]
        assert not s["must_read"] or s.get("teams_like"), s["key"]   # must-read only for a team's document


# ─── The M-17 review and Kevin's answers (K1-K7) ──────────────────────

def _put(doc, n, who="owner", **kw):
    """"Put it in effect" on a version (a new version is a draft until then)."""
    return client(who).patch(f"/church/documents/{doc}/versions/{n}",
                             json={"business_id": BIZ, "put_in_effect": True, **kw})


def _crowd(db, k, team=None):
    """k people on the roll (on `team` when given); their ids."""
    ids = [f"eeeeeeee-0000-4000-8000-{i:012d}" for i in range(1, k + 1)]
    db.t["contacts"] += [{"id": c, "business_id": BIZ, "name": f"Person {i:04d}"} for i, c in enumerate(ids, 1)]
    if team:
        db.t["group_members"] += [{"business_id": BIZ, "group_id": team, "contact_id": c, "role": "member"}
                                  for c in ids]
    return ids


def _reads(db, doc, n, people):
    db.t["church_document_reads"] += [
        {"id": f"ffffffff-{n:04d}-4000-8000-{i:012d}", "business_id": BIZ, "document_id": doc, "version_n": n,
         "contact_id": c, "user_id": None, "name": f"Person {i:04d}", "how": "tick",
         "at": f"2026-12-0{1 + i % 5}T15:00:00+00:00"} for i, c in enumerate(people, 1)]


def test_counts_and_needs_hold_past_the_thousand_row_limit(db):
    # M2: every read and every team place is read, page by page; a short read
    # would call people who read it "still to read".
    team = _live(title="Child Safety Policy", audience="teams", audience_teams=[KIDS], ask="read", must_read=True)
    crowd = _crowd(db, 1200, KIDS)
    _reads(db, team, 1, crowd)
    st = ok(_detail(team))["reads"]
    assert (st["read"], st["of"]) == (1200, 1203)
    assert [p["name"] for p in st["waiting"]] == ["Ana Rivera", "Ben Okafor", "Cara Diaz"]
    need = next(x for x in _library()["needs"] if x["kind"] == "read")
    assert need["line"] == "3 people haven’t read the Child Safety Policy."
    faith = _live(title="Statement of Faith", kind="governing", audience="everyone", ask="read")
    _reads(db, faith, 1, crowd)
    assert ok(_detail(faith))["reads"]["read"] == 1200
    card = next(c for c in _library()["documents"] if c["id"] == faith)
    assert card["reads"] == {"asked": True, "n": 1, "read": 1200, "of": None}
    assert _library()["tiles"]["reads_year"] == 2400


def test_a_new_versions_reads_start_again_however_many_read_the_last(db, monkeypatch):
    doc = _live(title="Child Safety Policy", audience="teams", audience_teams=[KIDS], ask="read")
    crowd = _crowd(db, 1100, KIDS)
    _reads(db, doc, 1, crowd)
    ok(_typed(doc, "# Purpose\nNew words."))
    ok(_put(doc, 2))
    st = ok(_detail(doc))["reads"]
    assert (st["n"], st["read"], st["of"]) == (2, 0, 1103) and len(st["waiting"]) == 1103
    # And a read that fails partway is a 503, never a short list.
    real = sb_clients.sb_get_as_service

    def flaky(path, **kw):
        if path.startswith("/group_members") and "contact_id=gt." in path:
            return None                                                    # the second page fails
        return real(path, **kw)
    monkeypatch.setattr(sb_clients, "sb_get_as_service", flaky)
    assert _detail(doc).status_code == 503


def test_at_owner_every_login_at_the_platform_owners_churches_has_it(db, monkeypatch):
    # K1: the walls can be tried as the office, a viewer and a board member.
    import member_asks
    monkeypatch.setenv("CHURCH_DOCUMENTS", "owner")
    monkeypatch.setattr(member_asks, "platform_church", lambda b: str(b) == BIZ)
    for who in ("owner", "admin", "care", "watcher", "deacon"):
        assert ok(client(who).get("/church/documents/status", params={"business_id": BIZ}))["enabled"] is True, who
    assert ok(client("watcher").get("/church/documents/status", params={"business_id": BIZ}))["manage"] is False
    other = client("other_owner").get("/church/documents/status", params={"business_id": OTHER})
    assert ok(other)["enabled"] is False                                   # every other church stays closed
    monkeypatch.setattr(member_asks, "platform_church", lambda b: False)
    assert ok(client("care").get("/church/documents/status", params={"business_id": BIZ}))["enabled"] is False
    assert ok(client("owner").get("/church/documents/status", params={"business_id": BIZ}))["enabled"] is True


def test_outside_the_office_only_the_version_in_effect_and_older_ones(db):
    # K2 / M1: never a version that hasn't started, nor a draft, by number or
    # by the list; the history has no step still to come.
    doc = _live(title="Bylaws", kind="governing", audience="staff", ask="read")
    ok(client("owner").patch(f"/church/documents/{doc}/versions/1", json={"business_id": BIZ, "effective_on": "2025-01-01"}))
    ok(_typed(doc, "# Article IV\nA quorum is 10%."))
    ok(_put(doc, 2, effective_on="2026-06-01"))
    ok(_typed(doc, "# Article IV\nA quorum is 15%."))
    ok(_put(doc, 3, effective_on="2027-03-01"))
    ok(_typed(doc, "# Article IV\nA quorum is 20%."))                     # version 4, a draft
    mine = ok(_detail(doc, "care"))
    assert mine["reading"]["n"] == 2 and [v["n"] for v in mine["versions"]] == [2, 1]
    assert mine["document"]["coming"] is None and mine["document"]["versions"] == 2 and mine["draft"] is None
    assert ok(_detail(doc, "care", n="1"))["reading"]["body"].startswith("# Purpose")
    for n in ("3", "4"):
        assert _detail(doc, "care", n=n).status_code == 404, n
    assert not any(h.get("n") == 3 for h in _library("care")["history"])
    office = ok(_detail(doc, "office"))
    assert [v["n"] for v in office["versions"]] == [4, 3, 2, 1] and office["document"]["coming"]["n"] == 3
    assert office["draft"]["n"] == 4 and office["versions"][0]["draft"] is True
    assert ok(_detail(doc, "office", n="4"))["reading"]["draft"] is True
    assert any(h.get("n") == 3 and h["next"] for h in _library("office")["history"])
    # In effect, but only from a later day: nothing to read until then.
    later = ok(_new(title="Social Media Policy", audience="staff"))["id"]
    ok(_typed(later, "# Posting\nAsk first."))
    ok(_patch(later, status="in_effect", effective_on="2027-03-01"))
    theirs = ok(_detail(later, "care"))
    assert theirs["reading"] is None and theirs["versions"] == [] and theirs["until"] == "March 1, 2027"
    assert next(c for c in _library("care")["documents"] if c["id"] == later)["meta"] == "Takes effect March 1, 2027"
    assert _detail(later, "care", n="1").status_code == 404
    assert ok(_detail(later, "office"))["reading"]["n"] == 1


def test_a_boards_drafts_are_the_offices(db):
    # K3: a board member outside the office sees the board's papers once in
    # effect, never its drafts.
    draft = ok(_new("owner", kind="board", title="Deacons' covenant, draft", audience="board", audience_board=DEACONS))["id"]
    ok(_typed(draft, "# Words"))
    assert _detail(draft, "deacon").status_code == 404
    assert not any(d["id"] == draft for d in _library("deacon")["documents"])
    assert _detail(draft, "office").status_code == 200
    ok(_patch(draft, status="in_effect"))
    assert _detail(draft, "deacon").status_code == 200


def test_a_new_version_is_a_draft_until_its_put_in_effect(db):
    # K6: nobody is asked again until the office presses "Put it in effect".
    doc = _live(ask="read", audience="staff")
    ok(client("care").post(f"/church/documents/{doc}/read", json={"business_id": BIZ}))
    got = ok(_typed(doc, "# Purpose\nNew words.", effective_on="2026-12-05"))   # an older app's day is ignored
    assert got["document"]["version"]["n"] == 1 and got["draft"]["n"] == 2 and got["reads"]["read"] == 1
    assert ok(_detail(doc, "care"))["me"]["read_at"] and _detail(doc, "care", n="2").status_code == 404
    assert _put(doc, 2, "care").status_code == 403
    got = ok(_put(doc, 2))
    assert got["document"]["version"]["n"] == 2 and got["draft"] is None and got["reads"]["read"] == 0
    assert got["versions"][0]["effective_on"] == "2026-12-05"
    r = client("owner").patch(f"/church/documents/{doc}/versions/2", json={"business_id": BIZ, "effective_on": None})
    assert r.status_code == 400 and "keeps one" in r.json()["detail"]


def test_a_drafts_version_takes_the_day_it_goes_in_effect(db):
    # N1: written in December, in effect in January, reads "in effect January".
    doc = ok(_new())["id"]
    assert ok(_typed(doc, "# Words"))["versions"][0]["effective_on"] is None
    db.now = datetime(2027, 1, 20, 16, tzinfo=timezone.utc)
    got = ok(_patch(doc, status="in_effect"))
    assert got["versions"][0]["effective_on"] == "2027-01-20" and got["document"]["version"]["n"] == 1


def test_a_member_level_login_reads_but_never_manages(db, monkeypatch):
    # K7: Manager and up, with the Office area; a Member-level login that
    # nothing places yet (the whole church) still only reads.
    monkeypatch.setattr(church_areas, "my_areas", lambda biz, uid, role: {"areas": None})
    assert ok(client("deacon").get("/church/documents/status", params={"business_id": BIZ}))["manage"] is False
    assert _new("deacon").status_code == 403
    assert ok(client("care").get("/church/documents/status", params={"business_id": BIZ}))["manage"] is True


def test_an_archived_team_never_locks_a_documents_settings(db):
    # S3: the team stays on the document until the office unticks it; only a
    # new team that isn't this church's is refused.
    doc = ok(_new(audience="teams", audience_teams=[KIDS, GREETERS]))["id"]
    next(g for g in db.t["groups"] if g["id"] == KIDS)["active"] = False
    got = ok(_patch(doc, title="Child Safety Policy, 2027", audience="teams", audience_teams=[KIDS, GREETERS]))
    assert got["document"]["title"] == "Child Safety Policy, 2027"
    assert got["audience"]["archived"] == [{"id": KIDS, "name": "Children's Church"}]
    assert ok(_patch(doc, audience_teams=[GREETERS]))["document"]["audience_teams"] == [GREETERS]
    assert _patch(doc, audience_teams=[GREETERS, KIDS]).status_code == 400      # gone now: a new pick
    assert _patch(doc, audience_teams=[THEIR_TEAM]).status_code == 400
    assert _new(title="New", audience="teams", audience_teams=[KIDS]).status_code == 400


def test_a_document_that_left_draft_never_goes_back(db):
    # S4: "retired, never deleted" has no back door.
    doc = _live(title="Bylaws", kind="governing", ask="have")
    r = _patch(doc, status="draft")
    assert r.status_code == 400 and "retire" in r.json()["detail"]
    assert client("owner").delete(f"/church/documents/{doc}", params={"business_id": BIZ}).status_code == 400
    ok(_patch(doc, status="retired"))
    assert _patch(doc, status="draft").status_code == 400


def test_an_empty_audience_takes_the_offices(db):
    # N5: the default never loses to an empty one in the body.
    assert ok(_new(audience=""))["document"]["audience"] == "staff"


def test_the_samples_follow_kevins_answers():
    # K4: the rental agreement is the office's template until renters
    # e-sign; N9: "count" teams are counting teams, never "Accountability".
    import church_document_samples as cds
    assert cds.get("facility_rental")["ask"] == "have"
    teams = [{"id": "a", "name": "Counting Team"}, {"id": "b", "name": "Accountability Partners"},
             {"id": "c", "name": "Ushers"}, {"id": "d", "name": "Counters"}]
    assert cds.teams_for(cds.get("financial_controls"), teams) == ["a", "c", "d"]


def test_a_church_that_leaves_takes_its_documents_and_their_files():
    import account_lifecycle as al
    order = al.BUSINESS_CHILD_TABLES
    for t in ("church_document_reads", "church_document_versions", "church_documents"):
        assert t in order and t in al._IMPORT_SKIP
    assert order.index("church_document_reads") < order.index("church_document_versions") < \
        order.index("church_documents") < order.index("church_board_decisions")
    assert "church-documents" in al.STORAGE_BUCKETS
