"""A PDF's words, shaped for reading (church_documents.reflow).

A PDF hands back its words a printed line at a time, with no mark on a heading and no blank line between
paragraphs. The office's reader ran them into one wall of text and the members app made every printed line its own
paragraph (Kevin, 2026-12-06: the bylaws "looks mashed together"). These pin the shape reflow rebuilds and every
place that shows a PDF's words: the office's reader, the members app, search, and the page sent to sign.

Every word here is made up: Cedar Hill Fellowship is no real church.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import church_documents as cd  # noqa: E402
import church_documents_sign as cds  # noqa: E402
import member_portal_documents as mpd  # noqa: E402

PAGE_1 = [
    "CONSTITUTION AND BYLAWS",
    "Preamble",
    "These bylaws are written so that the members of Cedar Hill Fellowship may order their common",
    "life with care, settle their business in the open, and keep faith with the purpose for which the",
    "church was founded.",
    "I. Name",
    "The name of this body shall be Cedar Hill Fellowship, an assembly gathered for worship and service.",
    "II. Purpose",
    "The church exists to:",
    "1. Gather for worship every Lord's Day",
    "2. Teach the Scriptures to every age group",
    "3. Serve the neighborhood through practical acts of mercy and generosity toward those in need, the",
    "widow and the orphan first among them",
    "A. Membership:",
    "A member is a person who has professed faith, been baptized, and completed the membership class",
    "offered by the elders each season. Members keep a long-",
    "term commitment to attend the annual meeting and to take part in the life of the church as they",
    "are able, giving of their time and their gifts, and sharing in the work of the congregation with",
]
PAGE_2 = [
    "resources given in a spirit of joy.",
    "B. Officers:",
    "The officers are a moderator, a clerk and a treasurer, each chosen at the annual meeting.",
    "H. Deacons:",
    "Deacons care for the practical needs of the congregation.",
    "I. Trustees:",
    "Trustees hold the property in trust for the members.",
    "III. Meetings",
    "The annual meeting is held in the spring. The clerk gives the Board�s notice two weeks ahead:",
    " the day and the hour",
    " the matters to be decided",
    "A quorum is one fifth of the members, present in person.",
]
RAW = "\n".join(PAGE_1) + "\f" + "\n".join(PAGE_2)


def _blocks(text):
    return [[b for b in page.split("\n\n")] for page in text.split("\f")]


def test_a_pdfs_printed_lines_come_back_as_paragraphs_headings_and_items():
    page_1, page_2 = _blocks(cd.reflow(RAW))
    assert page_1 == [
        "# CONSTITUTION AND BYLAWS",
        "## Preamble",
        "These bylaws are written so that the members of Cedar Hill Fellowship may order their common life with "
        "care, settle their business in the open, and keep faith with the purpose for which the church was founded.",
        "# I. Name",
        "The name of this body shall be Cedar Hill Fellowship, an assembly gathered for worship and service.",
        "# II. Purpose",
        "The church exists to:",
        "1. Gather for worship every Lord's Day",
        "2. Teach the Scriptures to every age group",
        "3. Serve the neighborhood through practical acts of mercy and generosity toward those in need, the widow "
        "and the orphan first among them",
        "## A. Membership:",
        # the wrapped 'long-' / 'term' keeps its hyphen, and the paragraph cut by the page is whole on its first page
        "A member is a person who has professed faith, been baptized, and completed the membership class offered by "
        "the elders each season. Members keep a long-term commitment to attend the annual meeting and to take part "
        "in the life of the church as they are able, giving of their time and their gifts, and sharing in the work "
        "of the congregation with resources given in a spirit of joy.",
    ]
    assert page_2 == [
        "## B. Officers:",
        "The officers are a moderator, a clerk and a treasurer, each chosen at the annual meeting.",
        "## H. Deacons:",
        "Deacons care for the practical needs of the congregation.",
        "## I. Trustees:",                      # the letter after H, not the roman one: it stays inside its part
        "Trustees hold the property in trust for the members.",
        "# III. Meetings",
        "The annual meeting is held in the spring. The clerk gives the Board’s notice two weeks ahead:",
        "- the day and the hour\n- the matters to be decided",      # Symbol-font bullets, one list
        "A quorum is one fifth of the members, present in person.",
    ]


def test_reflow_keeps_every_word_and_every_page():
    shaped = cd.reflow(RAW)
    assert shaped.count("\f") == RAW.count("\f")
    marks = {"#", "##", "-", ""}
    words = lambda t: [w for w in t.replace("long- term", "long-term").replace("�", "’").split()
                       if w not in marks]
    assert words(shaped) == words(RAW.replace("long-\nterm", "long-term"))


def test_a_page_that_ends_on_a_finished_sentence_breaks_where_it_did():
    raw = ("The clerk keeps the minutes of every meeting and reads them aloud at the next one for approval.\n"
           "The treasurer reports at each meeting on what was given and what was spent since the last one.\n"
           "The moderator keeps order and calls each matter in turn, giving every member a fair hearing.\n"
           "Each officer serves a term of two years and may be chosen again for one term after that one.\n"
           "No officer may hold two offices at once, except where the members have voted to allow it.\f"
           "The members may remove an officer by a two-thirds vote at a meeting called for that purpose.")
    first, second = _blocks(cd.reflow(raw))
    assert first[-1].endswith("voted to allow it.") and second == [
        "The members may remove an officer by a two-thirds vote at a meeting called for that purpose."]


def test_only_a_pdfs_words_are_reshaped_and_its_outline_is_their_headings():
    typed = "# Purpose\nKeep every child safe.\n1. Two adults"
    assert cd.reading_of(typed, "typed", ["Purpose"]) == (typed, ["Purpose"], "typed")
    word = "# Purpose\n\n- Two adults"
    assert cd.reading_of(word, "docx", ["Purpose"]) == (word, ["Purpose"], "docx")
    shaped, outline, how = cd.reading_of(RAW, "pdf", ["(old outline)"])
    assert shaped == cd.reflow(RAW) and how == "typed"
    assert outline == ["CONSTITUTION AND BYLAWS", "I. Name", "II. Purpose", "III. Meetings"]      # the parts
    _, flat, _ = cd.reading_of("POLICY\nTwo adults are in every room at every service.\n", "pdf")
    assert flat == ["POLICY"]                   # no headings inside a part: the outline is every heading
    assert cd.reading_of("  ", "pdf", ["Kept"]) == ("  ", ["Kept"], "pdf")       # a scan: nothing to shape


def test_the_members_app_shows_parts_sub_heads_and_hanging_numbers():
    shaped, _, how = cd.reading_of(RAW, "pdf")
    html, jumps = mpd.words_html(shaped, how)
    assert '<h2 id="p-constitution-and-bylaws">CONSTITUTION AND BYLAWS</h2>' in html
    assert '<h3 id="p-a-membership">A. Membership:</h3>' in html and '<h3 id="p-i-trustees">' in html
    assert '<p class="cdm-item">1. Gather for worship every Lord&#x27;s Day</p>' in html \
        or '<p class="cdm-item">1. Gather for worship every Lord&#39;s Day</p>' in html
    assert "<h2" not in html.split("1. Gather")[0].split("II. Purpose")[1]       # an item is never a heading
    assert "<ul><li>the day and the hour</li><li>the matters to be decided</li></ul>" in html
    assert [h for _, h in jumps] == ["CONSTITUTION AND BYLAWS", "I. Name", "II. Purpose", "III. Meetings"]
    # a typed document with no sub-heads keeps every heading in its jumps, as before
    _, typed_jumps = mpd.words_html("# Purpose\nKeep every child safe.\n# Two adults\nIn every room.", "typed")
    assert [h for _, h in typed_jumps] == ["Purpose", "Two adults"]
    # a lettered item under a numbered one sits a step in
    nested, _ = mpd.words_html("3. The moderator's duties:\n\na. Keep order at every meeting.\n\n(ii) Call each matter.",
                               "typed")
    assert nested.startswith('<p class="cdm-item">3. ')
    assert '<p class="cdm-item cdm-sub">a. Keep order' in nested and '<p class="cdm-item cdm-sub">(ii) Call' in nested


def test_search_quotes_a_pdf_under_the_heading_the_reader_shows():
    rows = [{"document_id": "d1", "n": 1, "body": RAW, "source": "pdf"}]
    docs = {"d1": {"title": "Constitution and Bylaws", "kind": "governing"}}
    hit = cd._passages(rows, {"d1": 1}, docs, {}, ["worship", "every"])[0]
    # read line by line, '1. Gather for worship every Lord's Day' looked like a heading; reflowed, it's a line of
    # II. Purpose, and the members app's link lands on that heading's anchor
    assert hit["section"] == "II. Purpose" and hit["snippet"].startswith("1. Gather for worship")
    assert mpd.part_id(hit["section"]) in mpd.words_html(*cd.reading_of(RAW, "pdf")[::2])[0]
    quorum = cd._passages(rows, {"d1": 1}, docs, {}, ["quorum"])[0]
    assert quorum["section"] == "III. Meetings"


def test_the_page_sent_to_sign_without_its_file_reads_like_the_reader():
    current = {"n": 1, "source": "pdf", "effective_on": None, "pages": 2}
    kind, out = cds.payload("Cedar Hill Fellowship", {"title": "Constitution and Bylaws"}, current, RAW, None,
                            {"name": "Pat Example"}, "pat@example.test", emailed=False, redirect=None)
    html = out["documents"][0]["html"]
    assert kind == "html" and "<h2>I. Trustees:</h2>" in html and "<h2>CONSTITUTION AND BYLAWS</h2>" in html
    assert "<p>1. Gather for worship every Lord&#x27;s Day</p>" in html \
        or "<p>1. Gather for worship every Lord&#39;s Day</p>" in html
    assert "<p>These bylaws are written so that the members of Cedar Hill Fellowship may order their common " \
           "life with care" in html
