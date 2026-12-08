"""Writes church_findway_reach.json: what the Reach redesign (REACH_SOCIAL, M-18) changes on a church's map.

The app draws the new Reach where the server's REACH_SOCIAL switch is open, and its map export
(solutionist-studio scripts/export-church-map.mjs) writes the menu with every switch off. So the map is
exported twice, from the same app commit: once as it is, and once with the switch noted on (lib/reachSocialFlag
noteReachSocial(true), the doors from churchDoors.doorSpecs(), and Social media's own name for its row, which the
sidebar gives it). This keeps only what differs:

    doors ... each door whose layout differs, as the switch draws it: [{caption, pages: [keys]}]
    pages ... each page whose name, words, card or answers differ, or that moved, as the switch draws it

and checks that laying it over the "off" export (church_findway.apply_reach, the server's own code) gives the
"on" export exactly. The server lays it over its own church_findway.json, only for a login and church where the
switch is open (church_findway.REACH).

    python scripts/reach_social_map.py OFF.json ON.json church_findway_reach.json [app commit]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import church_findway  # noqa: E402


def _layout(door):
    return [{"caption": g.get("caption") or "", "pages": [p["key"] for p in g.get("pages") or []]}
            for g in door.get("groups") or []]


def _places(m):
    return {p["key"]: (d["id"], gi) for d in m["doors"] for gi, g in enumerate(d["groups"]) for p in g["pages"]}


def change(off, on, made_from=""):
    on_doors = {d["id"]: d for d in on["doors"]}
    assert [d["id"] for d in off["doors"]] == list(on_doors), "the switch adds or removes a door"
    doors = {d["id"]: _layout(on_doors[d["id"]]) for d in off["doors"] if _layout(d) != _layout(on_doors[d["id"]])}
    off_pages = {p["key"]: p for d in off["doors"] for g in d["groups"] for p in g["pages"]}
    off_at, on_at = _places(off), _places(on)
    pages = {}
    for d in on["doors"]:
        for g in d["groups"]:
            for p in g["pages"]:
                if off_pages.get(p["key"]) != p or off_at.get(p["key"]) != on_at[p["key"]]:
                    pages[p["key"]] = p
    out = {
        "_": ("What REACH_SOCIAL changes on a church's map (M-18), from the app's export with the switch off and "
              "on. Written by scripts/reach_social_map.py; never edit it by hand. church_findway lays it over "
              "church_findway.json for a login and church where the switch is open."),
        "made_from": made_from,
        "doors": doors,
        "pages": dict(sorted(pages.items())),
    }
    assert church_findway.apply_reach(off, out) == on, "laying the change over the off export doesn't give the on export"
    return out


def main(argv):
    off = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    on = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
    out = change(off, on, argv[4] if len(argv) > 4 else "")
    Path(argv[3]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {argv[3]}: {len(out['doors'])} doors laid out again, {len(out['pages'])} pages changed")


if __name__ == "__main__":
    main(sys.argv)
