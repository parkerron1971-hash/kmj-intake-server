"""Call turns for the spoken-yes replay (chief_spoken_yes), shared by its test and scripts/chief_spoken_yes_replay.py.

Each case is one stretch of a call: a list of steps, in order.
  ("read_back", kind)            Chief's reply read a held action back. kind "spoken" (held because it was asked
                                 for on a call) or "flagged" (held for another reason: needs the words go ahead).
  ("say", words, gap_s, conf)    the caller's next turn, gap_s seconds after the read-back's turn, as heard,
                                 with the transcriber's confidence (None when it gave none).
  ("offer",)                     Chief offered in its own words and held nothing.
The last "say" is the turn judged. MAIN is what main did with it (before this change), NEW what this change does:
True = it is the go-ahead and the read-back action runs.

REAL: recorded turns (chief_conversations and model_route_log, read 2026-12-01). Love City is Kevin's own
church; at Elevation of Grace the lines that were not the caller (talk in the room) are replaced by stand-ins
of the same shape, because this repository is public.
BUILT: the cases Kevin's rules are about, made up for this replay.
"""

REAL = [
    ("Love City, call 7, 11-30 21:29", [("read_back", "spoken"), ("say", "Go ahead.", 23, None)], True, True),
    ("Love City, call 7, 11-30 21:30", [("read_back", "spoken"), ("say", "Go ahead.", 26, None)], True, True),
    ("Love City, call 8, 12-01 01:40", [("read_back", "spoken"), ("say", "Go ahead.", 29, None)], True, True),
    ("Love City, call 8, 12-01 01:41", [("read_back", "spoken"), ("say", "Go ahead.", 27, None)], True, True),
    ("Love City, call 8, 12-01 02:23", [("read_back", "spoken"), ("say", "Go ahead.", 20, None)], True, True),
    ("Elevation of Grace, 19:42:05 (no read-back before it)",
     [("offer",), ("say", "That sounds great. Go ahead and send it out. Isn't it going already?", 52, None)],
     False, False),
    ("Elevation of Grace, 19:42:44", [("read_back", "spoken"), ("say", "Go ahead. Go ahead.", 39, None)], True, True),
    ("Elevation of Grace, 19:43:24 (the room)", [("read_back", "spoken"), ("say", "全部。全部。", 40, None)], False, False),
    ("Elevation of Grace, 19:44:02 (the room)",
     [("read_back", "spoken"), ("say", "Nobody here uses that one but me, dear. I don't.", 38, None)], False, False),
    ("Elevation of Grace, 19:45:52 (the room)",
     [("read_back", "spoken"), ("say", "And I said we are really something, that vision, they still talk.", 110, None)],
     False, False),
]

BUILT = [
    ("a plain yes", [("read_back", "spoken"), ("say", "Yes.", 12, 0.97)], False, True),
    ("yeah, said twice", [("read_back", "spoken"), ("say", "Yeah, yeah.", 12, 0.95)], False, True),
    ("sure", [("read_back", "spoken"), ("say", "Sure.", 12, None)], False, True),
    ("okay, yes", [("read_back", "spoken"), ("say", "Okay, yes.", 12, None)], False, True),
    ("OK alone (usually the start of a longer sentence)", [("read_back", "spoken"), ("say", "OK.", 12, None)],
     False, False),
    ("yes, but a change", [("read_back", "spoken"), ("say", "Yes, but make it three o'clock.", 12, 0.96)], False, False),
    ("yes and also", [("read_back", "spoken"), ("say", "Yes, and also text Mary.", 12, 0.96)], False, False),
    ("a yes that trails off", [("read_back", "spoken"), ("say", "Yes, and", 12, 0.96)], False, False),
    ("a question", [("read_back", "spoken"), ("say", "Yes?", 12, 0.96)], False, False),
    ("no", [("read_back", "spoken"), ("say", "No, not yet.", 12, 0.96)], False, False),
    ("go ahead, after the room spoke first",
     [("read_back", "spoken"), ("say", "Turn that down a little.", 10, 0.9), ("say", "Go ahead.", 25, 0.95)],
     True, False),
    ("a yes heard unclearly", [("read_back", "spoken"), ("say", "Yeah.", 12, 0.31)], False, False),
    ("a yes long after the read-back", [("read_back", "spoken"), ("say", "Yes.", 140, 0.97)], False, False),
    ("a flagged person, plain yes", [("read_back", "flagged"), ("say", "Yes.", 12, 0.97)], False, False),
    ("a flagged person, go ahead", [("read_back", "flagged"), ("say", "Go ahead.", 12, 0.97)], True, True),
    ("send it, with no read-back first", [("offer",), ("say", "Send it.", 12, 0.97)], True, False),
]
