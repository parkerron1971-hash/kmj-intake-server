"""
giving_sheets.py: the paper count sheet, and reading a photo of one
(Kevin, 2026-11-01).

    "I want to create a way for churches that have sheets they want to fill
    out as hard copy for their records to be able to print out a sheet ...
    and then have a way to take a picture of those sheets and it upload into
    the system and automatically updated based on that person giving ... we
    could store those pictures and the data for future checks and balances
    so we have hard copies digital copies and batches"

The sheet
  GET /giving/{id}/counts/{count}/sheet is a printable page for one service
  count. It has:
    - the church and the service with its date;
    - numbered lines for each gift (name, fund, cash, check amount,
      check #);
    - the cash by bill and coin;
    - the totals;
    - two counters' signatures.
  The funds the church uses are printed as a key, so a hand-written fund
  reads back as one of them.
  ?sheets=N (1 to MAX_SHEETS) prints N pages for the one day, "Sheet 1 of
  N" to "Sheet N of N", the lines carrying on (sheet 2 holds 16 to 30 and
  A7 to A12); the cash counted is on the last (Kevin, 2026-12-09: "if it
  can't fit on one sheet allow for two plus sheets for one sunday").
  GET /giving/{id}/sheets?start=&end= prints every day a service meets
  between two days at once (a month of sheets), each with its N sheets.

The photo
  POST /giving/{id}/counts/{count}/photos takes a photo of a filled-in
  sheet (JPEG, PNG or WebP, up to 8 MB). It's kept for good in the private
  "giving-sheets" bucket and is never public. Claude reads it into rows and
  the sheet's written totals:
    - each name is matched to the church's people (exact, else unique by
      first and last name, else left for the treasurer);
    - the rows and the written totals are checked against each other;
    - a photo of something other than the printed sheet (a hand-written
      list, a notebook page, another form) is still kept and read, with a
      warning in its draft: its lines and totals can't be checked the way
      the printed sheet's can (Kevin, 2026-12-09, after a church's
      hand-made list was read as if it were the sheet). So is a photo with
      more lines than one printed sheet holds.
  The rows become a DRAFT, never gifts. The screen puts them in the count's
  add-gifts grid beside the photo, and the treasurer checks each one
  against the photo before Save. Handwriting misreads (a $170 read as
  $110) are why nothing is recorded straight from a photo. After the save,
  POST .../photos/{photo}/used ties the photo to the gifts it became.

Metering and limits: llm_call.apost (task giving_sheet_read), the spend
guard, a per-church rate limit, and billing_limits.require_units, the same
as reading a PDF bank statement. Model: GIVING_SHEET_MODEL, else Sonnet 5.5.
"""
from __future__ import annotations

import asyncio
import base64
import html
import logging
import os
import re
import uuid
from datetime import date as _date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import HTMLResponse

import sb_clients
from auth_supabase import AuthedUser, require_user
# The same gate, count read and helpers as the counts (by name, so the
# access sweep follows the gate into giving_services).
from giving_services import COMING_DAYS, UUID_RE, _count, _gate, _need, _q, _services, occurrences, zone_of

logger = logging.getLogger("giving_sheets")
router = APIRouter(tags=["giving"])

BUCKET = "giving-sheets"
MAX_PHOTO_BYTES = 8 * 1024 * 1024
TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
SHEET_LINES = 15          # the plate: cash and checks counted at the service
APP_LINES = 6             # gifts by app, copied from the app's activity (Kevin, 2026-11-01)
APP_BOXES = 5             # app checkboxes on a line; more apps: "Other ____" (one page)
MAX_SHEETS = 6            # sheets for one service day, printed together (Kevin, 2026-12-09)
MAX_PAGES = 60            # pages in one print (a month of sheets at once)
PRINT_AHEAD_DAYS = 62     # how far ahead a batch of sheets prints
DEFAULT_APPS = [{"id": "cashapp", "label": "Cash App"}, {"id": "zelle", "label": "Zelle"},
                {"id": "paypal", "label": "PayPal"}, {"id": "venmo", "label": "Venmo"}]
DEFAULT_MODEL = "claude-sonnet-5-5"
READ_MAX_TOKENS = 8000
HTTP_TIMEOUT = httpx.Timeout(connect=10.0, read=180.0, write=60.0, pool=10.0)
DENOMS = [("$100", 10000), ("$50", 5000), ("$20", 2000), ("$10", 1000), ("$5", 500), ("$2", 200), ("$1", 100),
          ("Coins", None)]


def _model() -> str:
    return (os.environ.get("GIVING_SHEET_MODEL") or "").strip() or DEFAULT_MODEL


# ─── The sheet ────────────────────────────────────────────────────────

def _funds(business: Dict[str, Any]) -> List[str]:
    from giving_router import configured_funds, giving_settings
    return configured_funds(giving_settings(business.get("settings")))


def sheet_apps(business: Dict[str, Any]) -> List[Dict[str, str]]:
    """The apps the sheet's app section offers: the church's own ways
    (Settings, Giving) that are apps people send to directly, else the
    usual four. Subsplash isn't one: its gifts arrive on their own."""
    import giving_ways
    from giving_router import giving_settings
    ways = giving_ways.stored_ways(giving_settings(business.get("settings")))
    menu = [m for m in giving_ways.method_menu(ways)
            if m["id"] in ("cashapp", "zelle", "venmo", "paypal") or m["id"].startswith("other:")]
    return menu or list(DEFAULT_APPS)


_SHEET_CSS = """
* { box-sizing: border-box; }
body { font: 12px/1.35 -apple-system, "Segoe UI", Roboto, Arial, sans-serif; color: #111; margin: 0; padding: 16px; background: #fff; }
.bar { display: flex; justify-content: space-between; align-items: flex-end; gap: 12px; border-bottom: 2px solid #111; padding-bottom: 8px; }
h1 { font-size: 18px; margin: 0; }
.sub { font-size: 14px; margin: 2px 0 0; }
.code { font: 11px ui-monospace, Menlo, monospace; color: #444; text-align: right; }
.code strong { font-size: 13px; color: #111; }
.funds { margin: 8px 0; font-size: 11px; color: #333; }
table { width: 100%; border-collapse: collapse; }
th, td { border: 1px solid #555; padding: 0 6px; height: 22px; text-align: left; }
th { font-size: 11px; background: #f2f2f2; }
td.n { width: 28px; text-align: center; color: #666; }
.m { width: 90px; }
.grid { display: grid; grid-template-columns: 1fr 220px; gap: 14px; margin-top: 12px; align-items: start; }
.sign { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-top: 14px; }
.sign div { border-top: 1px solid #111; padding-top: 4px; font-size: 11px; }
.note { font-size: 10px; color: #555; margin-top: 10px; }
.later { font-size: 11px; color: #333; border: 1px dashed #777; padding: 8px; margin: 0; }
h2 { font-size: 13px; margin: 10px 0 2px; }
.why { font-size: 10px; color: #444; margin: 0 0 4px; }
td.apps { font-size: 10px; line-height: 1.25; }
.box { display: inline-block; white-space: nowrap; }
.box { margin-right: 6px; }
.appt th:nth-child(2) { width: 30%; }
.grid th, .grid td { height: 17px; }
.page + .page { break-before: page; page-break-before: always; }
@page { size: letter; margin: 10mm; }
.print { margin: 0 0 12px; padding: 8px 14px; font: inherit; font-size: 14px; cursor: pointer; }
@media screen { .page + .page { margin-top: 28px; padding-top: 20px; border-top: 2px dashed #bbb; } }
@media print { .print { display: none; } body { padding: 0; } }
"""


def _e(s: Any) -> str:
    return html.escape(str(s or ""), quote=True)


def sheet_number(count: Dict[str, Any], sheet: int) -> str:
    """The number printed at the top right of a sheet, the way a check
    carries its own (Kevin, 2026-12-09: "keeps the numbering in the right
    top corner as a way to keep different. like how check numbers have
    it"): the day, the service, the sheet. 261213-5E00-2 is sheet 2 of the
    service 5e00… on 2026-12-13. A count is one service on one day, so a
    sheet printed ahead carries the same number as the one printed from
    its count on the day. Pure."""
    day = re.sub(r"[^0-9]", "", str(count.get("service_date") or ""))[2:8] or "000000"
    key = re.sub(r"[^0-9A-Fa-f]", "", str(count.get("service_id") or count.get("id") or ""))[:4].upper() or "0000"
    return f"{day}-{key}-{sheet}"


def sheet_page(business: Dict[str, Any], count: Dict[str, Any], *, sheet: int = 1, of: int = 1,
               lines: int = SHEET_LINES, app_lines: int = APP_LINES) -> str:
    """One printed page: sheet `sheet` of `of` for one service day. Its
    lines carry on from the sheet before (sheet 2: 16 to 30 and A7 to A12),
    so a line number names one line in the whole count. Pure."""
    e = _e
    name = e(business.get("name") or "Church")
    fund_names = _funds(business)
    funds = " · ".join(e(f) for f in fund_names)
    first = (sheet - 1) * lines
    rows = "".join(
        f'<tr><td class="n">{first + i}</td><td></td><td></td><td class="m"></td><td class="m"></td><td></td></tr>'
        for i in range(1, lines + 1))
    apps = sheet_apps(business)
    shown = apps[:APP_BOXES]
    boxes = " ".join(f'<span class="box">&#9744; {e(a["label"][:24])}</span>' for a in shown)
    if len(apps) > APP_BOXES:
        boxes += ' <span class="box">&#9744; Other ______</span>'
    app_first = (sheet - 1) * app_lines
    app_rows = "".join(
        f'<tr><td class="n">A{app_first + i}</td><td></td><td class="apps">{boxes}</td><td></td><td class="m"></td><td></td></tr>'
        for i in range(1, app_lines + 1))
    denoms = "".join(f'<tr><th>{e(label)}</th><td class="m"></td></tr>' for label, _ in DENOMS)
    day = e(dayLabel_long(str(count.get('service_date'))[:10]))
    code = e(sheet_number(count, sheet))
    one = of == 1
    # The cash is counted once for the whole plate: on the last sheet.
    if sheet == of:
        cash = (f'<table><thead><tr><th colspan="2">{"Cash counted" if one else "Cash counted (the whole plate, every sheet)"}'
                f'</th></tr></thead><tbody>{denoms}<tr><th>Cash total</th><td class="m"></td></tr></tbody></table>')
    else:
        cash = f'<p class="later">The cash counted for the whole plate goes on sheet {of}.</p>'
    more = ("More gifts than lines? Print 2 or more sheets for this service (Print sheets, then how many), "
            "and take one photo of each: every photo goes into the same count." if one else
            f"This service has {of} sheets: take one photo of each sheet. Every photo goes into the same count.")
    return f"""<section class="page">
<div class="bar"><div><h1>{name}</h1>
<p class="sub">{e(count.get('name'))} · {day}</p></div>
<div class="code">Count sheet<br><strong>No. {code}</strong><br>Sheet {sheet} of {of}</div></div>
<p class="funds"><strong>Funds:</strong> {funds}. Write one per line; leave Fund empty for {e(fund_names[0])}.</p>
<h2>In the plate</h2>
<table><thead><tr><th>#</th><th>Name (or "Loose offering")</th><th>Fund</th><th class="m">Cash</th><th class="m">Check</th><th>Check #</th></tr></thead>
<tbody>{rows}</tbody></table>
<h2>Given by app (not in the plate)</h2>
<p class="why">Gifts sent straight to the church's Cash App, Zelle or other app this week: copy them from the app's activity. Tick the app. They aren't counted with the cash.</p>
<table class="appt"><thead><tr><th>#</th><th>Name</th><th>App</th><th>Fund</th><th class="m">Amount</th><th>Note (e.g. last 4)</th></tr></thead>
<tbody>{app_rows}</tbody></table>
<div class="grid">
<table><thead><tr><th colspan="2">{"Totals" if one else "This sheet's totals"}</th></tr></thead><tbody>
<tr><th>Cash (from the lines)</th><td class="m"></td></tr><tr><th>Checks (from the lines)</th><td class="m"></td></tr>
<tr><th>Plate total</th><td class="m"></td></tr>
<tr><th>Apps (from the app lines)</th><td class="m"></td></tr></tbody></table>
{cash}
</div>
<div class="sign"><div>Counted by (print and sign)</div><div>Counted by (print and sign)</div></div>
<p class="note">{more} Online gifts are recorded on their own: don't write them here. Take a clear photo of this sheet from straight above, in good light, and upload it to this service's count.</p>
</section>"""


def sheet_doc(title: str, pages: List[str]) -> str:
    """The printable document: one Print button, the pages one after another
    (each starts a new sheet of paper). Pure."""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>{_SHEET_CSS}</style></head><body>
<button class="print" onclick="window.print()">Print</button>
{"".join(pages)}
</body></html>"""


def sheet_html(business: Dict[str, Any], count: Dict[str, Any], *, sheets: int = 1, lines: int = SHEET_LINES,
               app_lines: int = APP_LINES) -> str:
    """The printable sheets for one service day: `sheets` pages, numbered
    1 of N to N of N. Pure."""
    pages = [sheet_page(business, count, sheet=n, of=sheets, lines=lines, app_lines=app_lines)
             for n in range(1, sheets + 1)]
    title = f"Count sheet: {count.get('name') or 'Service'}, {dayLabel_long(str(count.get('service_date'))[:10])}"
    return sheet_doc(title, pages)


def dayLabel_long(day: str) -> str:
    try:
        d = datetime.fromisoformat(day[:10])
    except ValueError:
        return day
    return f"{d.strftime('%A')}, {d.strftime('%B')} {d.day}, {d.year}"


def _how_many(sheets: Any) -> int:
    """Sheets for one service day: 1 to MAX_SHEETS (15 plate lines each)."""
    try:
        n = int(sheets)
    except (TypeError, ValueError):
        n = 0
    if not 1 <= n <= MAX_SHEETS:
        raise HTTPException(422, f"Print 1 to {MAX_SHEETS} sheets for a service.")
    return n


def _church_name(business_id: str) -> Optional[str]:
    names = sb_clients.sb_get_as_service(f"/businesses?id=eq.{_q(business_id)}&select=name&limit=1") or []
    return (names[0] if names else {}).get("name")


def _sheet_response(page: str) -> HTMLResponse:
    return HTMLResponse(page, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


@router.get("/giving/{business_id}/counts/{count_id}/sheet", response_class=HTMLResponse)
def count_sheet(business_id: str, count_id: str, user: AuthedUser = Depends(require_user), sheets: int = 1):
    biz = _gate(business_id, user)
    n = _how_many(sheets)
    count = _count(business_id, count_id)
    return _sheet_response(sheet_html({**biz, "name": _church_name(business_id)}, count, sheets=n))


# A service that hasn't come yet has no count: a count is made when its day
# comes. The counters still need the paper before Sunday morning (Kevin,
# 2026-11-16, about a church that had just subscribed: the sheet "was in my
# giving area. i didn't see it for their church"). So the same sheet prints
# for any service listed as coming up, under its name and day. It makes no
# count and records nothing; on the day, its photo goes into that day's count
# as any other does.
@router.get("/giving/{business_id}/services/{service_id}/sheet", response_class=HTMLResponse)
def coming_sheet(business_id: str, service_id: str, date: str, user: AuthedUser = Depends(require_user),
                 sheets: int = 1):
    """The printable sheet for one coming day of a service: ?date=YYYY-MM-DD,
    a day this service meets from today through the days listed as coming up."""
    biz = _gate(business_id, user)
    n = _how_many(sheets)
    if not UUID_RE.match(str(service_id or "")):
        raise HTTPException(404, "Service not found")
    try:
        day = _date.fromisoformat(str(date)[:10])
    except ValueError:
        raise HTTPException(422, "The day should read like 2026-11-22.")
    tz = zone_of(biz)
    today = datetime.now(tz).date()
    mine = [s for s in _services(business_id) if str(s.get("id")) == str(service_id)]
    meets = [o for o in occurrences(mine, tz, today, today + timedelta(days=COMING_DAYS)) if o["date"] == day]
    if not meets:
        raise HTTPException(404, "That service isn't coming up on that day.")
    return _sheet_response(sheet_html({**biz, "name": _church_name(business_id)},
                                      {"name": meets[0]["name"], "service_date": day.isoformat(),
                                       "service_id": meets[0]["service_id"]}, sheets=n))


# Printing a month at once (Kevin, 2026-12-09: "allow for printing of
# multiple sheets. like people to print all the entire month of sheets out at
# once"). Every day a service meets between two days, each with its own set
# of sheets, in one document. Paper only, like the coming sheet: no count is
# made and nothing is recorded.
@router.get("/giving/{business_id}/sheets", response_class=HTMLResponse)
def sheets_for_days(business_id: str, start: str, end: str, user: AuthedUser = Depends(require_user),
                    sheets: int = 1, service: Optional[str] = None):
    """?start=YYYY-MM-DD&end=YYYY-MM-DD, from today up to PRINT_AHEAD_DAYS
    ahead; &sheets= for each service day; &service= one service, else all."""
    biz = _gate(business_id, user)
    n = _how_many(sheets)
    try:
        first, last = _date.fromisoformat(str(start)[:10]), _date.fromisoformat(str(end)[:10])
    except ValueError:
        raise HTTPException(422, "The days should read like 2026-12-06.")
    tz = zone_of(biz)
    today = datetime.now(tz).date()
    if last < first:
        raise HTTPException(422, "The last day comes before the first.")
    if first < today:
        raise HTTPException(422, "Sheets print for today and the days ahead.")
    if last > today + timedelta(days=PRINT_AHEAD_DAYS):
        raise HTTPException(422, f"Sheets print up to {PRINT_AHEAD_DAYS} days ahead.")
    mine = _services(business_id)
    if service:
        if not UUID_RE.match(str(service)):
            raise HTTPException(404, "Service not found")
        mine = [s for s in mine if str(s.get("id")) == str(service)]
        if not mine:
            raise HTTPException(404, "Service not found")
    days = occurrences(mine, tz, first, last)
    if not days:
        raise HTTPException(404, "No service meets between those days.")
    if len(days) * n > MAX_PAGES:
        raise HTTPException(422, f"That's {len(days) * n} pages. Print up to {MAX_PAGES} at a time: "
                                 "choose fewer days, or fewer sheets for each service.")
    church = {**biz, "name": _church_name(business_id)}
    pages = [sheet_page(church, {"name": o["name"], "service_date": o["date"].isoformat(),
                                 "service_id": o["service_id"]}, sheet=k, of=n)
             for o in days for k in range(1, n + 1)]
    span = (dayLabel_long(first.isoformat()) if first == last
            else f"{dayLabel_long(first.isoformat())} to {dayLabel_long(last.isoformat())}")
    return _sheet_response(sheet_doc(f"Count sheets: {span}", pages))


# ─── The photo ────────────────────────────────────────────────────────

SHEET_TOOL = {
    "name": "count_sheet",
    "description": "Everything written on the church's count sheet.",
    "input_schema": {
        "type": "object",
        "properties": {
            "lines": {"type": "array", "items": {"type": "object", "properties": {
                "line": {"type": "integer", "description": "The printed line number, if any."},
                "name": {"type": "string", "description": "The giver's name as written, or 'Loose offering'."},
                "fund": {"type": "string", "description": "The fund as written, empty if none."},
                "cash": {"type": "number", "description": "Cash amount in dollars, 0 if none."},
                "check": {"type": "number", "description": "Check amount in dollars, 0 if none."},
                "check_number": {"type": "string"},
                "unsure": {"type": "boolean", "description": "True when any part of this line was hard to read."},
            }, "required": ["name", "cash", "check"]}},
            "app_lines": {"type": "array", "description": "The 'Given by app' section: one per filled line.",
                          "items": {"type": "object", "properties": {
                "line": {"type": "string", "description": "The printed line label, e.g. A1."},
                "name": {"type": "string", "description": "The giver's name as written."},
                "app": {"type": "string", "description": "The app ticked (or written), e.g. Cash App, Zelle; '' if none."},
                "fund": {"type": "string", "description": "The fund as written, empty if none."},
                "amount": {"type": "number", "description": "The amount in dollars."},
                "note": {"type": "string", "description": "The note as written (e.g. last 4)."},
                "unsure": {"type": "boolean", "description": "True when any part of this line was hard to read."},
            }, "required": ["name", "app", "amount"]}},
            "written_apps_total": {"type": "number", "description": "The 'Apps (from the app lines)' box, if filled."},
            "written_cash_total": {"type": "number"},
            "written_checks_total": {"type": "number"},
            "written_total": {"type": "number", "description": "The 'Plate total' box (cash and checks), if filled."},
            "counted_cash_total": {"type": "number", "description": "The 'Cash counted' box total, if filled."},
            "counters": {"type": "array", "items": {"type": "string"}},
            "printed_sheet": {"type": "boolean", "description": (
                "True only when the photo is the church's printed count sheet: the printed words 'Count sheet' at "
                "the top right, and the printed tables 'In the plate' and 'Given by app (not in the plate)' with "
                "numbered lines. False for anything else that lists gifts: a hand-written list, a notebook or "
                "ledger page, a different form, a screenshot.")},
            "sheet_number": {"type": "integer", "description": "N from the printed 'Sheet N of M' at the top right, if shown."},
            "sheet_of": {"type": "integer", "description": "M from the printed 'Sheet N of M' at the top right, if shown."},
            "sheets_in_photo": {"type": "integer", "description": "How many separate sheets or pages the photo shows."},
            "sheet_code": {"type": "string", "description": (
                "The sheet's own number printed at the top right after 'No.', exactly as printed "
                "(e.g. 261213-5E00-2); empty if there is none.")},
            "readable": {"type": "boolean", "description": "False when the picture isn't a list of gifts at all, or can't be read."},
        },
        "required": ["lines", "printed_sheet", "readable"],
    },
}
_READ_SYSTEM = (
    "You read a church's hand-written offering count sheet into the count_sheet tool, exactly as written. "
    "One entry per filled line, in order. Amounts in dollars as numbers. Never guess a name or an amount: "
    "copy what is written, and mark the line unsure when any part is hard to read. A line with only an "
    "amount and no name is a giver whose name wasn't written: name ''. Leave blank lines out. Read the "
    "totals boxes and the counters' printed names when they are filled. The sheet has two sections: "
    "'In the plate' (cash and checks) goes in lines; 'Given by app' (Cash App, Zelle and the like) goes in "
    "app_lines, each with the app that is ticked or written. Say whether the photo is the church's printed "
    "count sheet (printed_sheet) and read its number (No. …) and its 'Sheet N of M' when it shows them. A photo of something else that "
    "lists gifts (a hand-written list, a notebook page, another form) is still read the same way, gifts in the "
    "plate in lines and gifts by app in app_lines, with printed_sheet false. If the picture isn't a list of "
    "gifts at all, or can't be read, set readable false.")

# Said on a draft whose photo can't be checked the way the printed sheet can
# (Kevin, 2026-12-09: a church's own hand-made list was read as if it were
# the sheet). The photo and its rows are kept; the warning says why to look.
NOT_THE_SHEET = ("This isn't the printed count sheet. Its rows are read below, but its lines and totals can't be "
                 "checked the way the printed sheet's are: check every row against the photo before saving. "
                 "Next time, print the count sheet for this service and fill that in.")
TOO_MANY_LINES = ("This photo has more lines than one printed sheet holds. If it shows more than one sheet, take "
                  "one photo of each sheet. Check every row against the photo before saving.")


def other_day(code: str) -> str:
    return (f"This sheet's number (No. {code}) belongs to a different service or day than this count. Check "
            "that you're adding it to the right service before saving.")


def same_sheet(code: str) -> str:
    return (f"A photo of this same sheet (No. {code}) is already in this count. Use the rows of only one of "
            "them, so its gifts aren't recorded twice.")


def _code(raw: Any) -> Optional[str]:
    """A sheet number as read: 261213-5E00-2, any case, spaces dropped."""
    t = re.sub(r"[^0-9A-Z-]", "", str(raw or "").upper().replace("NO.", ""))
    return t if re.fullmatch(r"\d{6}-[0-9A-F]{4}-\d{1,2}", t) else None


def _small_int(v: Any) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 99 else None


def _money_c(v: Any) -> int:
    """Dollars as read → cents. Nothing that isn't a positive number is
    money. A misread huge amount is kept as read (not quietly capped): the
    treasurer sees it, and saving it is refused with a reason."""
    import math
    try:
        n = float(v)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(n) or n <= 0:
        return 0
    return min(round(n * 100), 10_000_000_000)


def _norm(s: Any) -> str:
    return " ".join(re.sub(r"[^a-z ]", " ", str(s or "").lower()).split())


def match_names(lines: List[Dict[str, Any]], contacts: List[Dict[str, Any]]) -> None:
    """contact_id on each line whose name is one person: the whole name
    (any case), else the only person with that first and last name. Two
    people with the name, or none, stays for the treasurer."""
    full: Dict[str, List[str]] = {}
    ends: Dict[str, List[str]] = {}
    for c in contacts:
        n = _norm(c.get("name"))
        if not n:
            continue
        full.setdefault(n, []).append(str(c["id"]))
        parts = n.split()
        if len(parts) >= 2:
            ends.setdefault(f"{parts[0]} {parts[-1]}", []).append(str(c["id"]))
    for ln in lines:
        n = _norm(ln.get("name"))
        ids = full.get(n) or []
        if not ids and len(n.split()) >= 2:
            p = n.split()
            ids = ends.get(f"{p[0]} {p[-1]}") or []
        one = len(set(ids)) == 1
        ln["contact_id"] = ids[0] if one else None
        ln["name_match"] = "one" if one else ("several" if ids else "none")


def _app_of(raw: Any, apps: List[Dict[str, str]]) -> Optional[Dict[str, str]]:
    """The church's app the line names (its label, any case; 'cashapp' for
    'Cash App'), else None."""
    t = re.sub(r"[^a-z0-9]", "", str(raw or "").lower())
    if not t:
        return None
    for a in apps:
        if t in (re.sub(r"[^a-z0-9]", "", a["label"].lower()), re.sub(r"[^a-z0-9]", "", a["id"].lower())):
            return a
    return None


def _other_method(raw: Any) -> Optional[str]:
    """An app the church doesn't list, as an Other app by name."""
    name = " ".join(re.sub(r"[^A-Za-z0-9 .&'-]", " ", str(raw or "")).split())[:40]
    return f"other:{name}" if name else None


def draft_from(got: Dict[str, Any], contacts: List[Dict[str, Any]], funds: List[str],
               apps: Optional[List[Dict[str, str]]] = None,
               count: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The tool's reading → the draft the screen shows. Pure. A line with
    both cash and a check becomes two rows. An app line becomes one row
    whose method is the church's app (its menu id), flagged when the app
    isn't one of the church's. A photo that isn't the printed sheet, holds
    more lines than one, or carries another day's sheet number keeps its
    rows with a warning."""
    apps = apps if apps is not None else list(DEFAULT_APPS)
    rows: List[Dict[str, Any]] = []
    fund_by = {f.lower(): f for f in funds}
    code = _code(got.get("sheet_code"))
    sheet_no = _small_int(got.get("sheet_number")) or (int(code.rsplit("-", 1)[1]) if code else None) or None
    sheet_of = _small_int(got.get("sheet_of"))
    if sheet_no and sheet_of and sheet_of < sheet_no:
        sheet_no = sheet_of = None
    plate_first = ((sheet_no or 1) - 1) * SHEET_LINES      # sheet 2's lines start at 16
    app_first = ((sheet_no or 1) - 1) * APP_LINES          # and its app lines at A7
    for i, ln in enumerate(got.get("lines") or []):
        if not isinstance(ln, dict):
            continue
        name = " ".join(str(ln.get("name") or "").split())[:120]
        loose = _norm(name) in ("loose offering", "loose", "plate", "loose cash")
        fund_raw = " ".join(str(ln.get("fund") or "").split())[:40]
        fund = fund_by.get(fund_raw.lower()) or (fund_raw or funds[0])
        base = {"line": ln.get("line") if isinstance(ln.get("line"), int) else plate_first + i + 1,
                "name": "" if loose else name, "loose": loose, "fund": fund,
                "fund_known": not fund_raw or fund_raw.lower() in fund_by, "unsure": ln.get("unsure") is True}
        cash, check = _money_c(ln.get("cash")), _money_c(ln.get("check"))
        if cash:
            rows.append({**base, "method": "cash", "amount_cents": cash, "check_number": None})
        if check:
            cn = re.sub(r"[^A-Za-z0-9-]", "", str(ln.get("check_number") or ""))[:20] or None
            rows.append({**base, "method": "check", "amount_cents": check, "check_number": cn})
    for i, ln in enumerate(got.get("app_lines") or []):
        if not isinstance(ln, dict):
            continue
        amount = _money_c(ln.get("amount"))
        if not amount:
            continue
        fund_raw = " ".join(str(ln.get("fund") or "").split())[:40]
        app = _app_of(ln.get("app"), apps)
        rows.append({"line": str(ln.get("line") or f"A{app_first + i + 1}")[:6],
                     "name": " ".join(str(ln.get("name") or "").split())[:120], "loose": False,
                     "fund": fund_by.get(fund_raw.lower()) or (fund_raw or funds[0]),
                     "fund_known": not fund_raw or fund_raw.lower() in fund_by,
                     # An app the church doesn't list keeps its name (other:<name>); the screen asks.
                     "unsure": ln.get("unsure") is True,
                     "method": app["id"] if app else (_other_method(ln.get("app")) or "other"),
                     "app": app["label"] if app else " ".join(str(ln.get("app") or "").split())[:40],
                     "app_known": bool(app), "amount_cents": amount, "check_number": None,
                     "note": " ".join(str(ln.get("note") or "").split())[:60] or None})
    match_names([r for r in rows if not r["loose"]], contacts)
    for r in rows:
        r.setdefault("app_known", True)
        if r["loose"]:
            r.update(contact_id=None, name_match="loose")
    cash_sum = sum(r["amount_cents"] for r in rows if r["method"] == "cash")
    check_sum = sum(r["amount_cents"] for r in rows if r["method"] == "check")
    apps_sum = sum(r["amount_cents"] for r in rows if r["method"] not in ("cash", "check"))
    # One sheet of several: its cash counted box is the whole plate's, every
    # sheet's cash, so it isn't checked against this sheet's lines alone.
    several = bool(sheet_of and sheet_of > 1)
    checks = []
    for label, written, ours in (("cash", got.get("written_cash_total"), cash_sum),
                                 ("checks", got.get("written_checks_total"), check_sum),
                                 ("plate total", got.get("written_total"), cash_sum + check_sum),
                                 ("apps", got.get("written_apps_total"), apps_sum),
                                 ("counted cash", None if several else got.get("counted_cash_total"), cash_sum)):
        if written is not None and _money_c(written):
            checks.append({"what": label, "written_cents": _money_c(written), "lines_cents": ours,
                           "agrees": _money_c(written) == ours})
    counters = [" ".join(str(c or "").split())[:60] for c in (got.get("counters") or []) if str(c or "").strip()][:4]
    printed = got.get("printed_sheet") is not False
    plate_lines = sum(1 for ln in (got.get("lines") or []) if isinstance(ln, dict))
    app_count = sum(1 for ln in (got.get("app_lines") or []) if isinstance(ln, dict))
    crowded = (plate_lines > SHEET_LINES or app_count > APP_LINES
               or (_small_int(got.get("sheets_in_photo")) or 1) > 1)
    said = [NOT_THE_SHEET if not printed else (TOO_MANY_LINES if crowded else "")]
    if code and count and not code.startswith(sheet_number(count, 0).rsplit("-", 1)[0] + "-"):
        said.append(other_day(code))
    warning = " ".join(s for s in said if s) or None
    counted_all = _money_c(got.get("counted_cash_total")) if several else 0
    return {"rows": rows, "cash_cents": cash_sum, "checks_cents": check_sum, "apps_cents": apps_sum,
            "checks": checks, "agrees": all(c["agrees"] for c in checks), "counters": counters,
            "unsure": sum(1 for r in rows if r["unsure"] or r["name_match"] in ("several", "none")
                          or not r["fund_known"] or not r["app_known"]),
            "printed_sheet": printed, "sheet": sheet_no, "sheet_of": sheet_of, "sheet_code": code, "warning": warning,
            "counted_cash_all_sheets_cents": counted_all or None}


async def read_photo(business_id: str, raw: bytes, media_type: str) -> Dict[str, Any]:
    """Claude's reading of the sheet (the count_sheet tool's input)."""
    import billing_limits
    import llm_call
    import model_ladder
    import rate_limit
    import spend_guard
    if not llm_call.api_key():
        raise HTTPException(503, "Reading sheet photos isn't set up here. Type the gifts in instead.")
    try:
        capped = await asyncio.to_thread(spend_guard.over_budget, business_id)
    except Exception:  # noqa: BLE001
        capped = False
    if capped:
        raise HTTPException(429, "Reading sheet photos has reached today's limit. Try again tomorrow, or type "
                                 "the gifts in.")
    if not rate_limit.allow("giving_sheet_read", str(business_id)):
        raise HTTPException(429, "That's a lot of sheets in an hour. Wait a little, or type the gifts in.")
    await asyncio.to_thread(billing_limits.require_units, business_id)
    model = _model()
    forced = model_ladder.supports_forced_tool_choice(model)
    system = _READ_SYSTEM if forced else (
        _READ_SYSTEM + " Answer only by calling the count_sheet tool, exactly once; never in plain text.")
    payload = {
        "model": model, "max_tokens": READ_MAX_TOKENS, "system": system, "tools": [SHEET_TOOL],
        "tool_choice": {"type": "tool", "name": "count_sheet"} if forced else {"type": "auto"},
        "messages": [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                         "data": base64.standard_b64encode(raw).decode("ascii")}},
            {"type": "text", "text": "Read this count sheet into the count_sheet tool."}]}],
        **model_ladder.thinking_off_kwargs(model),
    }
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        resp = await llm_call.apost(client, payload, task="giving_sheet_read", business_id=business_id)
    if resp.status_code >= 400:
        print(f"[giving_sheets] read {resp.status_code}: {resp.text[:300]}", flush=True)
        raise HTTPException(502, "The sheet couldn't be read just now. Try again, or type the gifts in.")
    data = resp.json()
    got = next((b.get("input") for b in data.get("content") or []
                if b.get("type") == "tool_use" and b.get("name") == "count_sheet"), None)
    if not isinstance(got, dict):
        print(f"[giving_sheets] read gave no sheet call (stop {data.get('stop_reason')})", flush=True)
        raise HTTPException(502, "The sheet couldn't be read just now. Try again.")
    return got


def sniff(raw: bytes) -> Optional[str]:
    if raw[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _store(path: str, raw: bytes, media_type: str) -> bool:
    import storage_links
    base = os.environ.get("SUPABASE_URL", "").rstrip("/")
    if not base or not storage_links.has_service_key():
        return False
    try:
        r = httpx.post(f"{base}/storage/v1/object/{BUCKET}/{path}", content=raw, timeout=60.0,
                       headers={**storage_links.service_headers(), "Content-Type": media_type,
                                "x-upsert": "false"})
        if r.status_code >= 400:
            print(f"[giving_sheets] store {r.status_code}: {r.text[:200]}", flush=True)
            return False
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[giving_sheets] store failed: {e}", flush=True)
        return False


PHOTO_FIELDS = "id,count_id,path,media_type,status,draft,error,created_by,created_at,used_at,gift_ids"


async def _mark_unread(pid: str, msg: str) -> None:
    """A photo that couldn't be read says why, never sits at 'reading'."""
    out = await asyncio.to_thread(sb_clients.sb_patch_as_service, f"/giving_count_photos?id=eq.{pid}",
                                  {"status": "unread", "error": msg[:300]})
    if not out:
        print(f"[giving_sheets] photo {pid} couldn't be marked unread", flush=True)


def _say_if_photographed_before(business_id: str, count_id: str, pid: str, draft: Dict[str, Any]) -> None:
    """The same sheet (by its number) photographed twice into one count: its
    gifts could go in twice, so the newer draft says so. A failed read of
    the others says nothing (the draft is still right as read)."""
    try:
        others = _need(f"/giving_count_photos?business_id=eq.{_q(business_id)}&count_id=eq.{_q(count_id)}"
                       f"&select=id,draft&limit=50")
    except HTTPException:
        return
    if any(str(r.get("id")) != pid and ((r.get("draft") or {}).get("sheet_code") == draft["sheet_code"])
           for r in others or []):
        draft["warning"] = " ".join(s for s in (draft.get("warning"), same_sheet(draft["sheet_code"])) if s)


@router.post("/giving/{business_id}/counts/{count_id}/photos")
async def upload_photo(business_id: str, count_id: str, photo: UploadFile = File(...),
                       user: AuthedUser = Depends(require_user)):
    """Keep the photo (always, first), then read it into a draft. A photo
    that can't be read is still kept, with what went wrong."""
    biz = await asyncio.to_thread(lambda: _gate(business_id, user, need="work"))
    count = await asyncio.to_thread(lambda: _count(business_id, count_id))
    raw = await photo.read(MAX_PHOTO_BYTES + 1)
    if len(raw) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "That photo is over 8 MB. Take it again a little farther away.")
    media_type = sniff(raw)
    if not media_type:
        raise HTTPException(415, "Upload a JPEG, PNG or WebP photo of the sheet.")
    pid = str(uuid.uuid4())
    path = f"{business_id}/{count_id}/{pid}.{TYPES[media_type]}"
    if not await asyncio.to_thread(_store, path, raw, media_type):
        raise HTTPException(503, "The photo couldn't be saved. Please try again.")
    row = {"id": pid, "business_id": business_id, "count_id": count_id, "path": path,
           "media_type": media_type, "status": "reading", "created_by": str(user.id)}
    if not await asyncio.to_thread(sb_clients.sb_post_as_service, "/giving_count_photos", row):
        raise HTTPException(503, "The photo was saved but couldn't be listed. Please try again.")
    try:
        got = await read_photo(business_id, raw, media_type)
        if got.get("readable") is False:
            raise HTTPException(422, "That doesn't look like a count sheet, or it can't be read. Take the photo "
                                     "again from straight above, in good light.")
        contacts = await asyncio.to_thread(
            _need, f"/contacts?business_id=eq.{_q(business_id)}&select=id,name&limit=10000")
        draft = draft_from(got, contacts, _funds(biz), sheet_apps(biz), count)
        if draft.get("sheet_code"):
            await asyncio.to_thread(_say_if_photographed_before, business_id, count_id, pid, draft)
    except HTTPException as e:
        msg = e.detail.get("message") if isinstance(e.detail, dict) else str(e.detail)
        await _mark_unread(pid, str(msg))
        raise
    except Exception as e:  # noqa: BLE001 — a timeout or a dropped connection: the photo stays, said so
        print(f"[giving_sheets] read failed for photo {pid}: {e}", flush=True)
        await _mark_unread(pid, "The sheet couldn't be read just now. The photo is kept; try reading it again, "
                                "or type the gifts in.")
        raise HTTPException(502, "The sheet couldn't be read just now. The photo is kept. Try again, or type the "
                                 "gifts in.")
    saved = await asyncio.to_thread(sb_clients.sb_patch_as_service, f"/giving_count_photos?id=eq.{pid}",
                                    {"status": "read", "draft": draft})
    if not saved:
        logger.warning(f"[giving_sheets] draft not saved for photo {pid}")
    return {"ok": True, "photo_id": pid, "count_open": count.get("status") == "open", "draft": draft}


@router.get("/giving/{business_id}/counts/{count_id}/photos")
async def list_photos(business_id: str, count_id: str, user: AuthedUser = Depends(require_user)):
    import storage_links
    await asyncio.to_thread(lambda: _gate(business_id, user))
    await asyncio.to_thread(lambda: _count(business_id, count_id))
    rows = await asyncio.to_thread(
        _need, f"/giving_count_photos?business_id=eq.{_q(business_id)}&count_id=eq.{_q(count_id)}"
                  f"&select={PHOTO_FIELDS}&order=created_at.asc&limit=50")
    async with httpx.AsyncClient() as client:
        urls = await asyncio.gather(*(storage_links.signed_url(client, BUCKET, r["path"], ttl=900) for r in rows))
    return {"photos": [{"id": r["id"], "url": u, "status": r.get("status"), "draft": r.get("draft"),
                        "error": r.get("error"), "created_at": r.get("created_at"), "used_at": r.get("used_at"),
                        "gift_ids": r.get("gift_ids") or []} for r, u in zip(rows, urls)]}


@router.post("/giving/{business_id}/counts/{count_id}/photos/{photo_id}/used")
def photo_used(business_id: str, count_id: str, photo_id: str, body: Dict[str, Any],
               user: AuthedUser = Depends(require_user)):
    """Tie the photo to the gifts its draft became (the checks and balances
    trail: the sheet, its photo, the gifts)."""
    _gate(business_id, user, need="work")
    if not UUID_RE.match(photo_id):
        raise HTTPException(404, "Photo not found")
    ids = [str(i) for i in ((body or {}).get("gift_ids") or []) if UUID_RE.match(str(i))][:200]
    keep: List[str] = []
    if ids:
        rows = _need(f"/invoices?business_id=eq.{_q(business_id)}&giving_count_id=eq.{_q(count_id)}"
                        f"&id=in.({','.join(ids)})&select=id&limit=200")
        keep = [r["id"] for r in rows]
    saved = sb_clients.sb_patch_as_service(
        f"/giving_count_photos?id=eq.{_q(photo_id)}&business_id=eq.{_q(business_id)}"
        f"&count_id=eq.{_q(count_id)}",
        {"status": "used", "used_at": datetime.now(timezone.utc).isoformat(), "gift_ids": keep})
    if saved is None:
        raise HTTPException(503, "The photo couldn't be updated. Please try again.")
    if not saved:
        raise HTTPException(404, "Photo not found")
    return {"ok": True, "gift_ids": keep}
