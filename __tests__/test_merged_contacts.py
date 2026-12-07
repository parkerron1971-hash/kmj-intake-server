"""A record merged into another on the roll is kept but hidden, its name still
on it (merged_contacts.py). Every search for a person by name leaves it out,
so one person is never two choices."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEARCH = re.compile(r"/contacts\?[^\n]*name=ilike[^\n]*")
# Asks whether an action is about the person who wrote in. It reads more
# people than the action would, never fewer, so it stays as it is.
NOT_A_SEARCH = {"inbound_hold.py"}


def test_every_search_by_name_leaves_merged_records_out():
    seen, missing = 0, []
    for p in sorted(ROOT.glob("*.py")):
        if p.name in NOT_A_SEARCH:
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if SEARCH.search(line):
                seen += 1
                if "NOT_MERGED" not in line:
                    missing.append(f"{p.name}:{n}")
    assert seen > 15, "the pattern still finds the searches"
    assert not missing, f"add {{NOT_MERGED}} (merged_contacts) to: {missing}"


def test_a_gift_and_a_text_to_everyone_leave_them_out():
    assert "{name_filter(words)}{NOT_MERGED}" in (ROOT / "giving_people.py").read_text(encoding="utf-8")
    assert "phone=not.is.null{NOT_MERGED}" in (ROOT / "sms_routing.py").read_text(encoding="utf-8")
