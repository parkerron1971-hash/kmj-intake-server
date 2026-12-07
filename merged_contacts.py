"""merged_contacts.py: the records the roll merged into another.

Two records for one person, merged on the roll (church_roll_edit.merge),
become one. The other is kept but hidden: status inactive and
metadata.merged_into, its name still on it. A read that finds a person by name, or that
everyone is written to from, leaves it out. Otherwise "text Bradley" has two
Bradleys to choose from, and one person is texted twice."""
from __future__ import annotations

# Added to a /contacts read.
NOT_MERGED = "&metadata->>merged_into=is.null"
