"""No longer on staff (Kevin, 2026-11-28): archive, restore and delete for a
person on Pay staff and for a contractor. Archive keeps every pay record
(employment tax records are kept at least four years); delete is only for
someone added by mistake and never paid. The owner's or an Admin's, through
the money wall. Every name and figure is made up.
"""
from __future__ import annotations

import pathlib
import sys
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import pytest
from fastapi import HTTPException

import contractors_router as cr
import payroll_forms as pf
import payroll_router as pr
from payroll_free_fake import (ACCOUNTANT, ADMIN, CHURCH, MANAGER, OTHER, OWNER, STAFF, STRANGER, VIEWER,
                               PayrollFake, install, people, run, seed, standard_lines, tick, ticks, uid, user)


@pytest.fixture
def db(monkeypatch):
    db = install(monkeypatch, seed(PayrollFake()))
    people(db)
    return db


def status(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except HTTPException as e:
        return e.status_code, e.detail
    return 200, None


def _emp(db, eid=STAFF):
    return next(e for e in db.rows("employees") if e["id"] == eid)


def _new_person(db, biz=CHURCH):
    eid = uid()
    db.rows("employees").append({"id": eid, "business_id": biz, "first_name": "Jo", "last_name": "Tran",
                                 "status": "active", "pay_type": "hourly", "pay_rate": 20.0,
                                 "pay_frequency": "biweekly", "work_state": "OH", "hire_date": "2026-11-01"})
    return eid


def _contractor(db, biz=CHURCH, **extra):
    cid = uid()
    db.rows("contractors").append({"id": cid, "business_id": biz, "name": "Guest Speaker", "onboarding_status": "invited",
                                   "is_1099_eligible": True, "default_category": "operating", **extra})
    return cid


# ─── The doors ─────────────────────────────────────────────────────────

def test_the_new_doors_are_there():
    payroll = {(m, r.path) for r in pr.router.routes for m in getattr(r, "methods", ())}
    for want in (("POST", "/payroll/employees/{employee_id}/archive"), ("POST", "/payroll/employees/{employee_id}/restore"),
                 ("DELETE", "/payroll/employees/{employee_id}")):
        assert want in payroll, want
    contractors = {(m, r.path) for r in cr.router.routes for m in getattr(r, "methods", ())}
    for want in (("POST", "/contractors/{contractor_id}/archive"), ("POST", "/contractors/{contractor_id}/restore"),
                 ("DELETE", "/contractors/{contractor_id}")):
        assert want in contractors, want


# ─── Archive: no longer on staff, every record kept ───────────────────

def test_archive_takes_them_off_staff_and_keeps_every_pay_record(db):
    paid = run(db, "2026-11-15", "paid", lines=standard_lines())
    lines_before = [dict(i) for i in db.rows("pay_run_items")]
    assert status(pr.archive_employee, STAFF, pr.ArchiveBody(last_day="2026-11-20"), user=user(OWNER))[0] == 200
    e = _emp(db)
    assert e["status"] == "terminated" and e["termination_date"] == "2026-11-20"
    assert db.rows("pay_run_items") == lines_before                  # every line, untouched
    assert any(r["id"] == paid["id"] for r in db.rows("pay_runs"))
    # The year's W-2 still carries them.
    w2 = pf.year(pr._owner(CHURCH, user(OWNER)), 2026, today=date(2026, 11, 28))["w2"]
    assert any("Dana" in str(w["employee"]) for w in w2), "their W-2 is still made"


def test_an_archived_person_leaves_new_runs_and_the_not_paid_yet_check(db):
    eid = _new_person(db)
    biz = pr._owner(CHURCH, user(OWNER))
    ready = {r["key"]: r for r in pf.year(biz, 2026, today=date(2026, 11, 28))["readiness"]}
    assert "Jo Tran" in ready["w4s"]["line"]                            # counted while on staff
    pr.archive_employee(eid, pr.ArchiveBody(last_day="2026-11-10"), user=user(OWNER))
    ready = {r["key"]: r for r in pf.year(biz, 2026, today=date(2026, 11, 28))["readiness"]}
    assert "Jo Tran" not in ready["w4s"]["line"]
    out = pr.create_run(pr.RunBody(business_id=CHURCH, period_start="2026-12-01", period_end="2026-12-14",
                                   pay_date="2026-12-15"), user=user(OWNER))
    rid = out["run"]["id"]
    assert eid not in {i["employee_id"] for i in db.rows("pay_run_items") if i["pay_run_id"] == rid}


def test_restore_puts_them_back_on_staff(db):
    pr.archive_employee(STAFF, pr.ArchiveBody(last_day="2026-11-20"), user=user(ADMIN))
    assert status(pr.restore_employee, STAFF, user=user(ADMIN))[0] == 200
    e = _emp(db)
    assert e["status"] == "active" and e["termination_date"] is None


def test_archive_asks_for_a_real_last_day(db):
    _emp(db)["hire_date"] = "2026-03-01"
    later = (date.today() + timedelta(days=30)).isoformat()
    for day, want in (("", "last_day is required"), ("11/20/2026", "YYYY-MM-DD"),
                      ("2026-02-01", "before their first day"), (later, "in the future")):
        code, detail = status(pr.archive_employee, STAFF, pr.ArchiveBody(last_day=day), user=user(OWNER))
        assert code == 400 and want in detail, (day, detail)
    assert _emp(db)["status"] == "active"


# ─── Delete: only someone added by mistake, never paid ────────────────

def test_delete_removes_someone_never_paid(db):
    eid = _new_person(db)
    assert status(pr.delete_employee, eid, user=user(OWNER))[0] == 200
    assert not any(e["id"] == eid for e in db.rows("employees"))


def test_delete_is_refused_once_they_have_been_paid(db):
    run(db, "2026-11-15", "paid", lines=standard_lines())
    code, detail = status(pr.delete_employee, STAFF, user=user(OWNER))
    assert code == 409 and detail == pr.PAID_KEEP
    assert detail == "They’ve been paid, so archive them instead: pay records must be kept."
    assert any(e["id"] == STAFF for e in db.rows("employees"))


def test_delete_is_refused_on_any_pay_run_even_a_draft(db):
    run(db, "2026-12-15", "draft", lines=standard_lines())
    code, detail = status(pr.delete_employee, STAFF, user=user(OWNER))
    assert code == 409 and detail == pr.ON_A_RUN


def test_delete_is_refused_with_a_housing_allowance(db):
    eid = _new_person(db)
    db.rows("minister_housing_allowances").append({"id": uid(), "business_id": CHURCH, "employee_id": eid,
                                                   "minister_name": "Jo Tran", "tax_year": 2026})
    code, detail = status(pr.delete_employee, eid, user=user(OWNER))
    assert code == 409 and detail == pr.HOUSING_KEEP


def test_a_check_that_cannot_be_read_never_deletes(db):
    eid = _new_person(db)
    db.missing.add("pay_run_items")
    code, detail = status(pr.delete_employee, eid, user=user(OWNER))
    assert code == 503 and detail == pr.CHECK_503
    assert any(e["id"] == eid for e in db.rows("employees"))


def test_housing_not_switched_on_is_no_housing_record(db):
    eid = _new_person(db)
    db.missing.add("minister_housing_allowances")
    assert status(pr.delete_employee, eid, user=user(OWNER))[0] == 200


# ─── Who may: the owner or an Admin, never anyone else ────────────────

def test_only_the_owner_or_an_admin_archives_restores_or_deletes(db):
    eid = _new_person(db)
    for who in (MANAGER, VIEWER, ACCOUNTANT, STRANGER):
        assert status(pr.archive_employee, STAFF, pr.ArchiveBody(last_day="2026-11-20"), user=user(who))[0] == 403, who
        assert status(pr.restore_employee, STAFF, user=user(who))[0] == 403, who
        assert status(pr.delete_employee, eid, user=user(who))[0] == 403, who
    assert _emp(db)["status"] == "active" and any(e["id"] == eid for e in db.rows("employees"))
    assert status(pr.delete_employee, eid, user=user(ADMIN))[0] == 200


def test_a_manager_cannot_take_someone_off_staff_through_the_edit_either(db, monkeypatch):
    # A manager the church let into its books (a Work tick) edits people, but
    # taking someone off staff, or back on, stays the owner's or an Admin's.
    ticks(monkeypatch, {MANAGER: tick("work", "manager")})
    code, _ = status(pr.update_employee, STAFF, pr.EmployeePatch(status="terminated"), user=user(MANAGER))
    assert code == 403 and _emp(db)["status"] == "active"
    # A manager's other edits still save, and the same status sent again isn't a change.
    assert status(pr.update_employee, STAFF, pr.EmployeePatch(phone="555-0100", status="active"),
                  user=user(MANAGER))[0] == 200
    assert status(pr.update_employee, STAFF, pr.EmployeePatch(status="terminated"), user=user(ADMIN))[0] == 200


def test_another_churchs_person_is_never_touched(db):
    theirs = _new_person(db, biz=OTHER)
    assert status(pr.delete_employee, theirs, user=user(OWNER))[0] == 403
    assert status(pr.archive_employee, theirs, pr.ArchiveBody(last_day="2026-11-20"), user=user(OWNER))[0] == 403
    assert any(e["id"] == theirs for e in db.rows("employees"))


def test_ids_are_shape_checked(db):
    assert status(pr.delete_employee, "not-a-uuid", user=user(OWNER))[0] == 400
    assert status(cr.delete_contractor, "not-a-uuid", user=user(OWNER))[0] == 400


# ─── Contractors: archive keeps their 1099 history; delete only if never paid ─

def test_archive_a_contractor_keeps_their_bills_and_restore_brings_them_back(db):
    cid = _contractor(db)
    bill = {"id": uid(), "business_id": CHURCH, "contractor_id": cid, "status": "paid", "amount": 600.0,
            "is_1099_eligible": True}
    db.rows("bills").append(bill)
    assert status(cr.archive_contractor, cid, cr.ContractorArchiveBody(last_day="2026-11-01"), user=user(OWNER))[0] == 200
    c = next(x for x in db.rows("contractors") if x["id"] == cid)
    assert c["archived_on"] == "2026-11-01"
    assert db.rows("bills") == [bill]
    assert status(cr.restore_contractor, cid, user=user(ADMIN))[0] == 200
    assert next(x for x in db.rows("contractors") if x["id"] == cid)["archived_on"] is None


def test_a_contractor_archive_with_no_day_is_today(db):
    cid = _contractor(db)
    cr.archive_contractor(cid, cr.ContractorArchiveBody(), user=user(OWNER))
    assert next(x for x in db.rows("contractors") if x["id"] == cid)["archived_on"] == date.today().isoformat()


def test_a_contractor_never_paid_can_be_deleted(db):
    cid = _contractor(db)
    db.rows("bills").append({"id": uid(), "business_id": CHURCH, "contractor_id": cid, "status": "cancelled"})
    assert status(cr.delete_contractor, cid, user=user(OWNER))[0] == 200
    assert not any(x["id"] == cid for x in db.rows("contractors"))


@pytest.mark.parametrize("setup,want", [
    (lambda db, cid: db.rows("bills").append({"id": uid(), "business_id": CHURCH, "contractor_id": cid,
                                              "status": "paid"}), cr.CONTRACTOR_PAID_KEEP),
    (lambda db, cid: db.rows("outbound_transfers").append({"id": uid(), "business_id": CHURCH, "contractor_id": cid,
                                                           "status": "failed"}), cr.CONTRACTOR_PAID_KEEP),
    (lambda db, cid: db.rows("bills").append({"id": uid(), "business_id": CHURCH, "contractor_id": cid,
                                              "status": "pending"}), cr.CONTRACTOR_BILL_NAMES),
    (lambda db, cid: next(x for x in db.rows("contractors") if x["id"] == cid).update(stripe_account_id="acct_x"),
     cr.CONTRACTOR_STRIPE_KEEP),
])
def test_a_contractor_who_was_paid_or_is_named_is_never_deleted(db, setup, want):
    cid = _contractor(db)
    setup(db, cid)
    code, detail = status(cr.delete_contractor, cid, user=user(OWNER))
    assert code == 409 and detail == want
    assert any(x["id"] == cid for x in db.rows("contractors"))


def test_the_paid_contractor_words():
    assert cr.CONTRACTOR_PAID_KEEP == "They’ve been paid, so archive them instead: their 1099 records must be kept."


def test_a_contractor_check_that_cannot_be_read_never_deletes(db):
    cid = _contractor(db)
    db.missing.add("bills")
    assert status(cr.delete_contractor, cid, user=user(OWNER))[0] == 503
    assert any(x["id"] == cid for x in db.rows("contractors"))


def test_only_the_owner_or_an_admin_archives_or_deletes_a_contractor(db):
    cid = _contractor(db)
    for who in (MANAGER, VIEWER, ACCOUNTANT, STRANGER):
        assert status(cr.archive_contractor, cid, cr.ContractorArchiveBody(), user=user(who))[0] == 403, who
        assert status(cr.restore_contractor, cid, user=user(who))[0] == 403, who
        assert status(cr.delete_contractor, cid, user=user(who))[0] == 403, who
    assert any(x["id"] == cid for x in db.rows("contractors"))
    assert "archived_on" not in next(x for x in db.rows("contractors") if x["id"] == cid)


def test_before_the_column_archive_says_it_is_being_switched_on(db, monkeypatch):
    import sb_clients
    cid = _contractor(db)
    monkeypatch.setattr(sb_clients, "sb_patch_as_service", lambda *a, **k: None)
    monkeypatch.setattr(sb_clients, "last_error", lambda: {"status": 400, "code": "PGRST204", "message": "no column"})
    code, detail = status(cr.archive_contractor, cid, cr.ContractorArchiveBody(), user=user(OWNER))
    assert code == 503 and detail == cr.ARCHIVE_NOT_READY
    monkeypatch.setattr(sb_clients, "last_error", lambda: {"status": 500, "code": "XX000", "message": "down"})
    assert status(cr.archive_contractor, cid, cr.ContractorArchiveBody(), user=user(OWNER))[1] != cr.ARCHIVE_NOT_READY


def test_the_migration_is_one_safe_column():
    sql = (ROOT / "supabase" / "APPLY-2026-11-28-contractors-archive.sql").read_text(encoding="utf-8")
    code = "\n".join(ln for ln in sql.splitlines() if not ln.strip().startswith("--"))
    assert "add column if not exists archived_on date" in code
    assert "drop " not in code.lower() and "update " not in code.lower() and "delete " not in code.lower()
    assert "notify pgrst" in code and "lock_timeout" in code
