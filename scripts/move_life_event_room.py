"""scripts/move_life_event_room.py — a life event's room, out of Prayer &
care and into Rooms & spaces (Kevin, 2026-12-04).

Before kmj-intake-server#2259, a member who asked for the building through
Plan a life event reached Prayer & care alone: nobody who books the rooms
heard. Love City's wedding ask came that way twice. Kevin: file one as a room
request, keeping the requester and their details, close the duplicate, and
note in each record what moved and why.

This files the room the way a member's own ask does now
(member_asks.ask_room: requested, kind use, the clash check, one per ask,
whoever does the rooms duty told), then:

  - the booking's notes say it came from Prayer & care, and when;
  - the request that stays (the life event itself, with the pastors) keeps
    the room and its time, as a new one does, and a note saying where the
    room went;
  - each duplicate is closed, with a note naming the one that stays;
  - the member hears once that the office has the room request (a member's
    own ask shows "Asked" on screen; a moved one can't).

Reads only unless --apply. Run against production with the service role:

    railway run python scripts/move_life_event_room.py --church <business id> \\
        --keep <request id> --duplicate <request id> --space <room id> \\
        --start 14:00 --end 16:00 --asked-by Kevin [--apply]

Run it again and it changes nothing: each step checks first. Prints ids,
the room and the time: never what the member wrote.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import sb_clients  # noqa: E402

MARK = "Moved from Prayer & care"
CLOSED = "Closed as a duplicate"


def _q(v: Any) -> str:
    return quote(str(v), safe="")


def _one(path: str, what: str) -> Dict[str, Any]:
    rows = sb_clients.sb_get_as_service(path)
    if rows is None:
        raise SystemExit(f"Couldn't read the {what}; nothing was changed. Try again.")
    if not rows:
        raise SystemExit(f"No such {what}; nothing was changed.")
    return rows[0]


def _request(biz: str, rid: str) -> Dict[str, Any]:
    return _one(f"/ministry_care_requests?id=eq.{_q(rid)}&business_id=eq.{_q(biz)}"
                "&select=id,business_id,contact_id,status,submission,created_at&limit=1", f"request {rid}")


def _notes(biz: str, rid: str) -> List[str]:
    rows = sb_clients.sb_get_as_service(
        f"/ministry_care_notes?business_id=eq.{_q(biz)}&request_id=eq.{_q(rid)}&select=body&limit=200")
    if rows is None:
        raise SystemExit("Couldn't read the request's notes; stopped before writing any.")
    return [str(r.get("body") or "") for r in rows]


def _day_said(iso: Any, tz) -> str:
    d = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(tz)
    return f"{d.strftime('%b')} {d.day}"


def move(biz_id: str, keep_id: str, dup_ids: List[str], space_id: str, start: str, end: str,
         asked_by: str, apply: bool = False) -> Dict[str, Any]:
    """The plan (apply=False) or the move. Refuses, before writing anything,
    unless every request is the same member's same life event on the same day."""
    import church_spaces
    import member_asks as ma

    asked_by = " ".join(str(asked_by or "").split())
    if not asked_by:
        raise SystemExit("Say who asked for the move (--asked-by); it goes in each note.")
    biz = _one(f"/businesses?id=eq.{_q(biz_id)}&select=id,name,owner_id,settings&limit=1", "church")
    keep = _request(biz_id, keep_id)
    sub = keep.get("submission") if isinstance(keep.get("submission"), dict) else {}
    if sub.get("kind") != ma.KIND_LIFE or not keep.get("contact_id") or not sub.get("date"):
        raise SystemExit("The request to keep isn't a member's life event with a day; nothing was changed.")
    pick_field = ma.PICK_FIELD[ma.KIND_LIFE]
    dups = [_request(biz_id, d) for d in dup_ids]
    for d in dups:
        ds = d.get("submission") if isinstance(d.get("submission"), dict) else {}
        if (str(d.get("id")) == str(keep["id"]) or str(d.get("contact_id")) != str(keep["contact_id"])
                or ds.get("kind") != sub.get("kind") or ds.get(pick_field) != sub.get(pick_field)
                or ds.get("date") != sub.get("date")):
            raise SystemExit(f"Request {d.get('id')} isn't the same ask (member, life event, day); nothing was changed.")
    person = _one(f"/contacts?id=eq.{_q(keep['contact_id'])}&business_id=eq.{_q(biz_id)}&select=id,name&limit=1",
                  "member")
    rooms = {str(r["id"]): r for r in ma.open_rooms(biz)}
    if str(space_id) not in rooms:
        raise SystemExit("That room isn't one of the church's open rooms (or Rooms & spaces is closed); "
                         "nothing was changed.")
    day = ma._day(sub.get("date"))
    a, b = ma._clock(start), ma._clock(end)
    if not day or not a or not b:
        raise SystemExit("The day or the times don't read; nothing was changed.")
    tz = ma._spaces_tz(biz)
    s, e = ma._at(day, a, tz), ma._at(day, b, tz)
    room = ma._plain(rooms[str(space_id)].get("name"), 80) or "A room"
    when = church_spaces.when_text(s, e, tz)
    today = f"{datetime.now(tz).strftime('%b')} {datetime.now(tz).day}"
    plan: Dict[str, Any] = {"church": biz.get("name"), "member": ma._first(person.get("name")),
                            "room": room, "when": when, "keep": str(keep["id"]),
                            "duplicates": [str(d["id"]) for d in dups],
                            "taken": bool(church_spaces.clashes(biz_id, str(space_id), [(s, e)]))}
    if not apply:
        return plan
    if plan["taken"]:
        raise SystemExit(f"{room} is taken then; nothing was changed. Pick another room or time.")

    # 1. The room, as a member's own ask files it. Its office notice runs
    # here, not on a thread this process would end before it sends.
    later, ma._later = ma._later, (lambda fn: fn())
    try:
        ok, code, _ = ma.ask_room(biz, {"id": str(keep["contact_id"]), "name": person.get("name")},
                                  {"space": str(space_id), "day": day.isoformat(), "start": start, "end": end,
                                   "reason": sub.get(pick_field) or "A life event"})
    finally:
        ma._later = later
    if not ok:
        raise SystemExit(f"The room wasn't filed ({code}); nothing was changed.")
    found = sb_clients.sb_get_as_service(
        f"/church_space_bookings?business_id=eq.{_q(biz_id)}&space_id=eq.{_q(space_id)}"
        f"&contact_id=eq.{_q(keep['contact_id'])}&status=eq.requested"
        f"&start_at=eq.{_q(church_spaces._iso(s))}&end_at=eq.{_q(church_spaces._iso(e))}&select=id,notes&limit=1")
    if not found:
        raise SystemExit("The room request was filed but couldn't be read back; check Rooms & spaces, then run again.")
    booking = found[0]
    plan["booking"] = str(booking["id"])

    # 2. The booking says where it came from: the pick and the days only,
    # never what the member wrote (the rooms side never sees that).
    sent = _day_said(keep.get("created_at"), tz)
    if MARK not in str(booking.get("notes") or ""):
        line = (f"{MARK} on {today}, as {asked_by} asked. Asked on {sent} through Plan a life event "
                f"({sub.get(pick_field)}), which then reached Prayer & care alone. The plans stay with the pastors there.")
        notes = f"{booking.get('notes') or ''}\n{line}".strip()[:church_spaces.NOTES_MAX]
        if sb_clients.sb_patch_as_service(f"/church_space_bookings?id=eq.{_q(booking['id'])}&business_id=eq.{_q(biz_id)}",
                                          {"notes": notes}) is None:
            raise SystemExit("The room request is filed, but its note didn't save. Run again.")

    # 3. The request that stays: the room and its time, as a new one keeps
    # them, and a note.
    owner = str(biz.get("owner_id") or "")
    if not owner:
        raise SystemExit("The church has no owner to write the notes as; the room request is filed.")
    if sub.get("room") != room or sub.get("room_time") != when:
        if sb_clients.sb_patch_as_service(f"/ministry_care_requests?id=eq.{_q(keep['id'])}&business_id=eq.{_q(biz_id)}",
                                          {"submission": {**sub, "room": room, "room_time": when}}) is None:
            raise SystemExit("The room request is filed, but the request didn't take the room. Run again.")
    if not any(n.startswith(MARK) for n in _notes(biz_id, str(keep["id"]))):
        said = (f"{MARK} on {today}, as {asked_by} asked: the room for this ({room}, {when}) is now a request "
                "in Rooms & spaces, where whoever books the rooms says yes or no. It had reached Prayer & care alone.")
        if dups:
            said += " The same ask sent again on " + ", ".join(_day_said(d.get("created_at"), tz) for d in dups) + \
                    " was closed as a duplicate."
        if sb_clients.sb_post_as_service("/ministry_care_notes", {
                "business_id": biz_id, "request_id": str(keep["id"]), "author_id": owner, "body": said}) is None:
            raise SystemExit("The room request is filed, but the note didn't save. Run again.")

    # 4. Each duplicate: a note, then closed.
    plan["closed"] = []
    for d in dups:
        if not any(n.startswith(CLOSED) for n in _notes(biz_id, str(d["id"]))):
            said = (f"{CLOSED} on {today}, as {asked_by} asked: the same ask came first on {sent}, and that one "
                    f"keeps the plans. The room ({room}, {when}) is a request in Rooms & spaces.")
            if sb_clients.sb_post_as_service("/ministry_care_notes", {
                    "business_id": biz_id, "request_id": str(d["id"]), "author_id": owner, "body": said}) is None:
                raise SystemExit(f"The note on {d['id']} didn't save; it wasn't closed. Run again.")
        if d.get("status") != "closed":
            now = datetime.now(timezone.utc).isoformat()
            if sb_clients.sb_patch_as_service(f"/ministry_care_requests?id=eq.{_q(d['id'])}&business_id=eq.{_q(biz_id)}",
                                              {"status": "closed", "status_changed_at": now, "updated_at": now}) is None:
                raise SystemExit(f"{d['id']} didn't close. Run again.")
        plan["closed"].append(str(d["id"]))

    # 5. The member hears once (ref_id): in the church's conversation with
    # them, and on their phone where they let the church's notes ring.
    import member_push
    plan["told_phones"] = member_push.send(
        biz, "announcements", title="Your room request",
        body=f"{biz.get('name') or 'The church'} has your request for {room}, {when}. "
             "The office will say yes, or suggest another time.",
        url="/my", contact_ids=[str(keep["contact_id"])], ref_id=f"room-moved:{booking['id']}")
    return plan


def main(argv: Optional[List[str]] = None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--church", required=True)
    p.add_argument("--keep", required=True, help="the life event request that stays")
    p.add_argument("--duplicate", action="append", default=[], help="the same ask sent again (repeatable)")
    p.add_argument("--space", required=True, help="the room's id")
    p.add_argument("--start", required=True, help="HH:MM, the church's own clock")
    p.add_argument("--end", required=True)
    p.add_argument("--asked-by", required=True, help="who asked for the move, for the notes")
    p.add_argument("--apply", action="store_true", help="write; without it, only read and print the plan")
    a = p.parse_args(argv)
    out = move(a.church, a.keep, a.duplicate, a.space, a.start, a.end, a.asked_by, apply=a.apply)
    print(("Moved" if a.apply else "Plan (nothing written; add --apply)") + ":", flush=True)
    for k, v in out.items():
        print(f"  {k}: {v}", flush=True)


if __name__ == "__main__":
    main()
