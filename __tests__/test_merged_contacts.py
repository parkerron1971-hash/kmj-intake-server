"""A record merged into another on the roll is kept but hidden, its name still
on it (merged_contacts.py). Every search for a person by name leaves it out,
so one person is never two choices."""
from __future__ import annotations

import re
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent.parent
# By part of a name or the whole of it, on its own or inside an or=(…).
BY_NAME = re.compile(r"[&?(,]name[=.](?:i?like|eq|in|i?match)\b")
GOES_ON = re.compile(r"\s*f?[\"']")
# Asks whether an action is about the person who wrote in. It reads more
# people than the action would, never fewer, so it stays as it is.
NOT_A_SEARCH = {"inbound_hold.py"}


def _searches(text: str) -> List[Tuple[int, str]]:
    """Each /contacts read that looks for a name: (line, the whole path, with
    the strings that carry it on over the next lines)."""
    lines, out = text.splitlines(), []
    for i, line in enumerate(lines):
        if "/contacts?" not in line:
            continue
        path, j = line[line.index("/contacts?"):], i + 1
        while j < len(lines) and GOES_ON.match(lines[j]):
            path += lines[j]
            j += 1
        if BY_NAME.search(path):
            out.append((i + 1, path))
    return out


def test_the_check_sees_every_way_a_name_is_searched():
    found = _searches('''
a = f"/contacts?business_id=eq.{b}&name=eq.{v}&select=id"
c = get(f"/contacts?business_id=eq.{b}"
        f"&or=(name.ilike.*{w}*,email.ilike.*{w}*)&select=id")
d = f"/contacts?business_id=eq.{b}&select=id,name&order=name.asc"
''')
    assert [n for n, _ in found] == [2, 3]


def test_every_search_by_name_leaves_merged_records_out():
    seen, missing = 0, []
    for p in sorted(ROOT.glob("*.py")):
        if p.name in NOT_A_SEARCH:
            continue
        for n, path in _searches(p.read_text(encoding="utf-8")):
            seen += 1
            if "NOT_MERGED" not in path:
                missing.append(f"{p.name}:{n}")
    assert seen > 20, "the pattern still finds the searches"
    assert not missing, f"add {{NOT_MERGED}} (merged_contacts) to: {missing}"


def test_a_gift_and_a_text_to_everyone_leave_them_out():
    assert "{name_filter(words)}{NOT_MERGED}" in (ROOT / "giving_people.py").read_text(encoding="utf-8")
    assert "phone=not.is.null{NOT_MERGED}" in (ROOT / "sms_routing.py").read_text(encoding="utf-8")
