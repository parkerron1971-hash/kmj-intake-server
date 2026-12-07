"""church_document_samples.py — samples for a church that has nothing written yet.

Kevin, 2026-12-04 (M-17, question 7): "samples drafted from common church
practice, marked 'not legal advice', pointing to the insurer's or
denomination's resources." A church starts a document from one: it lands as
a draft whose first version is the sample's words with the church's name in
them, for the office to change before it goes in effect. The not-legal-
advice note travels with the sample (the app shows it on any version that
started as one); it isn't written into the church's own policy.

Each sample: its key, title, kind, the office's "In short", what people are
asked to do with it, where else it shows up, whether a team must read it
before serving, how often it's reviewed, and (for a team's document) the
words in a team's name that suggest it is theirs (Children's Church, Youth,
Nursery for the child safety policy). The words use '# ' for headings and
'- ' for a list, which the reader shows as such.

No model drafts these: they're fixed words, the same for every church.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

NOTE = ("Drafted from common church practice. It isn't legal advice: before you adopt it, ask your insurance "
        "company and your denomination (most have model policies and screening resources) or a lawyer in your "
        "state to read it.")
NAME = "[Church name]"

SAMPLES: List[Dict[str, Any]] = [
    {
        "key": "child_safety",
        "title": "Child Safety Policy",
        "kind": "policy",
        "short": ("Who may serve with children and youth, how they're screened, and how every child is kept safe "
                  "from check-in to pick-up."),
        "ask": "read", "must_read": True, "places": ["role_course"], "review_months": 12,
        "teams_like": r"child|kid|nursery|youth|student|toddler|preschool",
        "body": """# Purpose
[Church name] welcomes children and youth and takes seriously its duty to keep them safe. This policy applies to every staff member and volunteer who serves with anyone under 18.

# Who may serve
- Adults who serve with children have attended the church for at least six months.
- Each one has completed an application, a background check and the church's child safety training before serving.
- Background checks are renewed every two years.
- Helpers under 18 serve only alongside two screened adults.

# Two adults
Two screened adults, not related to each other where possible, are present in every room and activity with children. No adult is alone with a child out of sight of others.

# Check-in and pick-up
Every child is checked in and given a matching tag. A child is released only to the adult holding the matching tag. If a tag is lost, a leader confirms who the adult is before the child goes home.

# Restrooms
Young children go to the restroom with two adults or in a group. An adult waits outside, and the door stays open where it can.

# Reporting a concern
Anyone who sees or suspects abuse or neglect tells the children's leader or the pastor right away, and reports it to the authorities as the law requires. No one investigates on their own. The church cooperates fully with the authorities.

# Training and review
Everyone who serves with children repeats the child safety training each year. This policy is reviewed every year.
""",
    },
    {
        "key": "volunteer_screening",
        "title": "Volunteer Screening Policy",
        "kind": "policy",
        "short": "Which roles are screened before someone serves, and the steps: application, references, a background check.",
        "ask": "have", "must_read": False, "places": [], "review_months": 24,
        "body": """# Purpose
[Church name] screens the people it trusts with children, vulnerable adults, money and the church's vehicles. Screening protects the people we serve and the people who serve.

# Roles that are screened
- Anyone who serves with children or youth
- Anyone who visits or cares for vulnerable adults
- Anyone who counts offerings, signs checks or handles the church's money
- Anyone who drives a church vehicle or drives others to church events
- Anyone who stays overnight at a church event

# The steps
- A written application
- Two references who are not family, contacted by the office
- A short conversation with a leader of the ministry
- A background check through a provider your insurer recommends
- The training for the role, before the first time serving

# Waiting period
A new attender waits six months before serving in a screened role.

# Records
Applications and background check results are confidential. They're kept in the office, seen only by the pastor and the person who runs screening, and kept as the Document Retention Policy says.

# When a check raises a concern
The pastor and one other leader review it privately and decide. The person is told the decision; the details stay confidential.

# Renewal
Background checks are renewed every two years, and whenever someone moves into a screened role.
""",
    },
    {
        "key": "building_use",
        "title": "Building Use Policy",
        "kind": "policy",
        "short": "Who may use the building and its rooms, how to ask for a room, and what we ask of every group.",
        "ask": "read", "must_read": False, "places": ["room_requests"], "review_months": 12, "audience": "everyone",
        "body": """# Purpose
The building is given to God's work. This policy keeps it safe, cared for and available to the ministries that need it.

# Who may use it
Ministries of [Church name] use the building first. Members may ask for a room for a church-related gathering. Outside groups rent it under the Facility Rental Agreement.

# Asking for a room
Ask for a room through the church app at least seven days ahead. The office confirms the room, or suggests another time. A room isn't yours until the office confirms it.

# Caring for the building
- Leave every room as you found it: chairs back, trash out, lights off.
- Lock the doors you unlocked.
- No smoking, alcohol or open flames without the office's say-so.
- Tell the office about anything broken or damaged.

# Children
When children are present, the Child Safety Policy applies.

# Keys and the alarm
Keys and alarm codes are given by the office to the leaders who need them, and returned when they step down.

# What comes first
Worship services, funerals and weddings come before other uses. The office may move a booking when one of these needs the room, with as much notice as it can.
""",
    },
    {
        "key": "facility_rental",
        "title": "Facility Rental Agreement",
        "kind": "agreement",
        "short": "The agreement an outside group signs to rent the building: the rooms and times, fees, insurance and care.",
        # A template the office keeps (Kevin, K4): renters sign their own copy by e-signature (M-17 PR 2),
        # so "Sign it" here would ask the office's own logins to sign a renter's contract.
        "ask": "have", "must_read": False, "places": ["rentals"], "review_months": 12,
        "body": """# The parties
This agreement is between [Church name] (the church) and the group or person named below (the renter).

# What is rented
The rooms, the date and the hours written below, including time to set up and clean up. Other rooms are not part of the rental.

# Fees and deposit
The renter pays the rental fee and a refundable deposit before the date. The deposit is returned within 14 days after the building is checked, less the cost of any damage or extra cleaning.

# Insurance
The renter provides a certificate of liability insurance naming the church as additional insured, in the amount the church's insurer asks for, before the date.

# Conduct
The renter follows the Building Use Policy. No smoking, alcohol or illegal activity on church property. The church may end an event that breaks this agreement.

# Cleaning up
The renter leaves the rooms as found and removes everything brought in.

# Cancelling
The renter may cancel up to 14 days ahead for a full refund. The church may cancel when the building is needed for a funeral or an emergency, and refunds everything paid.

# Responsibility
The renter is responsible for its guests and for any damage they cause, and holds the church harmless for claims that come from the renter's event.

# Signatures
Signed by the renter and by the church's representative.
""",
    },
    {
        "key": "financial_controls",
        "title": "Financial Controls Policy",
        "kind": "policy",
        "short": "How offerings are counted, who may spend and approve, and how the books are checked.",
        "ask": "read", "must_read": False, "places": [], "review_months": 12,
        "teams_like": r"\bcount(ing|ers?)?\b|financ|money|treasur|usher",   # never "Accountability"
        "body": """# Purpose
[Church name] is a steward of what people give. These controls protect the gifts and the people who handle them.

# Counting offerings
- Two people who are not related count every offering together, and both sign the count sheet.
- The offering stays in their sight until it is counted and locked away.
- Deposits are made within two business days.

# Spending and approving
- Spending follows the budget the church approved.
- A purchase over $500 needs a second person's approval.
- No one approves their own reimbursement or their own pay.

# Checks and cards
Checks over $1,000 carry two signatures. Church cards are used for church purchases only, with a receipt for every charge.

# Reimbursements
Ask for reimbursement with receipts within 30 days.

# Reports
The treasurer gives the board a report each month: what came in, what went out and what's in the bank.

# Gifts for a purpose
A gift given for a purpose is used for that purpose, or the giver is asked before it is used another way.

# Review
The books are reviewed each year by someone who doesn't keep them.
""",
    },
    {
        "key": "social_media",
        "title": "Social Media and Photo Policy",
        "kind": "policy",
        "short": "What we post, whose permission we ask, and how we protect children and prayer requests online.",
        "ask": "read", "must_read": False, "places": [], "review_months": 12,
        "teams_like": r"media|communicat|social|photo|video|tech",
        "body": """# Purpose
What the church posts tells people who we are. This policy keeps it honest, kind and safe.

# Who posts for the church
Only the people the pastor names post on the church's accounts.

# Photos and video
- We say at services and events when photos are being taken, and honor anyone who asks not to be shown.
- A child's photo is posted only with a parent's permission, and never with the child's full name.
- No photos are taken in restrooms, changing areas or during prayer ministry.

# Messaging young people
Adults don't message a minor privately. Messages go to a group, or a parent is included.

# Prayer requests and private matters
A prayer request, an illness or a family matter is never posted without the person's permission.

# Personal accounts
Staff and volunteers speak for themselves on their own accounts, not for the church, and keep the church's private matters private.

# Mistakes
When something is posted that shouldn't be, it comes down right away and the person affected is told.
""",
    },
    {
        "key": "benevolence",
        "title": "Benevolence Policy",
        "kind": "policy",
        "short": "How the church helps people in need: who decides, how much, and how it stays fair and private.",
        "ask": "have", "must_read": False, "places": [], "review_months": 12,
        "body": """# Purpose
[Church name] helps people in need as an expression of Christ's love, wisely and fairly.

# Who may receive help
Members and attenders first, then neighbors in the community as the fund allows.

# Asking for help
Ask the office or the pastor. Someone will talk with you about what's needed and what other help is available.

# Who decides
The pastor or the benevolence team may give up to $300. More than that needs two leaders to agree.

# How help is given
Where it can, the church pays the bill directly (the landlord, the utility, the pharmacy) rather than giving cash.

# Privacy
Who asked and what was given stay private to the people who decide.

# Gifts to the fund
A gift to the benevolence fund is a gift to the church, used at the church's discretion. It can't be given for a named person.

# Records
The church keeps a record of what was given for its books, as the Document Retention Policy says.
""",
    },
    {
        "key": "volunteer_agreement",
        "title": "Volunteer Agreement",
        "kind": "agreement",
        "short": "What we ask of everyone who serves, and what they can expect from the church in return.",
        "ask": "read", "must_read": False, "places": ["role_course"], "review_months": 12, "all_teams": True,
        "body": """# Welcome
Thank you for serving at [Church name]. This agreement says what we ask of you and what you can expect from us.

# What I agree to
- Follow the church's policies for my team, including the Child Safety Policy when I serve with children.
- Arrive on time, and tell my team leader as early as I can when I can't serve.
- Keep private what I learn about people while serving.
- Treat everyone with respect, and tell a leader about anything unsafe.
- Represent Christ and the church well while serving.

# What the church will give me
- Training for my role, and a leader I can go to.
- The schedule ahead of time, and the tools I need.
- Prayer, encouragement and the freedom to step back when I need to.

# Stepping away
I can step away from serving at any time by telling my team leader. The church can ask me to step away when this agreement isn't kept.

# Saying I've read this
When I say I've read this agreement, I agree to serve by it.
""",
    },
    {
        "key": "document_retention",
        "title": "Document Retention Policy",
        "kind": "policy",
        "short": "How long the church keeps each kind of record, and how records are destroyed.",
        "ask": "have", "must_read": False, "places": [], "review_months": 24,
        "body": """# Purpose
[Church name] keeps the records it needs, for as long as the law and good stewardship ask, and no longer.

# How long we keep them
- Articles, bylaws, board minutes and the IRS's letters: always
- Year-end financial statements and audit reports: always
- Insurance policies and property deeds: always
- Child safety screening records: as long as our insurer asks, often always
- Giving records and giving statements: 7 years
- Bank statements, invoices and receipts: 7 years
- Payroll and employee records: 7 years after the person leaves
- Rental and service agreements: 7 years after they end
- Benevolence records: 7 years

# Destroying records
Paper records are shredded; electronic records are deleted for good. The office keeps a note of what was destroyed and when.

# When something is pending
If the church learns of a lawsuit, an audit or an investigation, nothing related to it is destroyed until it is over.
""",
    },
    {
        "key": "conflict_of_interest",
        "title": "Conflict of Interest Policy",
        "kind": "policy",
        "short": "How leaders say when a decision touches their own interest, and step out of it.",
        "ask": "read", "must_read": False, "places": [], "review_months": 12,
        "body": """# Purpose
Leaders of [Church name] decide for the church's good, not their own. This policy keeps those decisions clean and trusted.

# What a conflict is
A conflict is any decision that could benefit a leader, their family, or a business they own or work for: a contract, a purchase, a hire or a loan.

# Saying so
A leader with a conflict says so before the decision is discussed.

# Stepping out
The leader may answer questions, then leaves the discussion and doesn't vote. The others decide whether the arrangement is fair to the church.

# The record
The minutes say who disclosed a conflict, that they stepped out, and what was decided.

# Each year
Each board member and staff leader reads this policy each year and says they've read it.
""",
    },
    {
        "key": "whistleblower",
        "title": "Whistleblower Policy",
        "kind": "policy",
        "short": "How to raise a concern about wrongdoing safely, and the promise that no one is punished for it.",
        "ask": "have", "must_read": False, "places": [], "review_months": 24,
        "body": """# Purpose
[Church name] wants to hear about wrongdoing so it can be made right. Anyone may raise a concern without fear.

# Raising a concern
Tell the pastor or the board chair. If the concern is about one of them, tell another board member.

# No retaliation
No one who raises a concern in good faith is punished, demoted or pushed out of serving for it, even if the concern turns out to be unfounded.

# Confidentiality
The concern and the person who raised it are kept as private as a fair look into it allows.

# What happens next
The person told looks into the concern with one other leader, acts on what they find, and tells the person who raised it that it was handled.
""",
    },
]

BY_KEY: Dict[str, Dict[str, Any]] = {s["key"]: s for s in SAMPLES}


def words_for(sample: Dict[str, Any], church_name: str) -> str:
    """The sample's words with the church's name in them."""
    name = re.sub(r"\s+", " ", str(church_name or "")).strip() or "Our church"
    return sample["body"].replace(NAME, name).strip() + "\n"


def teams_for(sample: Dict[str, Any], teams: List[Dict[str, Any]]) -> List[str]:
    """The church's teams a sample suggests is theirs: every team for an
    agreement everyone signs, else the teams whose name has the sample's
    words. None when no team fits (the office's then)."""
    if sample.get("all_teams"):
        return [str(t["id"]) for t in teams][:40]
    like = sample.get("teams_like")
    if not like:
        return []
    return [str(t["id"]) for t in teams if re.search(like, str(t.get("name") or ""), re.IGNORECASE)][:40]


def listing() -> List[Dict[str, Any]]:
    return [{"key": s["key"], "title": s["title"], "kind": s["kind"], "short": s["short"], "ask": s["ask"],
             "must_read": s["must_read"], "review_months": s["review_months"]} for s in SAMPLES]


def get(key: Any) -> Optional[Dict[str, Any]]:
    return BY_KEY.get(str(key or ""))
