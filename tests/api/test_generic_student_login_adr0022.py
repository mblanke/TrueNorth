# Author: Marc-Andre Blanke
# Created: 2026-12-12T15:00:00Z
"""ADR 0022: one generic Student login for exercise ranges.

* with ``RANGE_STUDENT_PASSWORD`` set, every declared Student-visible generated account gets
  it, under the template's own account name; staff, implicit and scenario accounts do not;
* unset, unusable, or refused by Windows for an account's name: a per-range password, as
  before;
* it is never rotated: a rebuild puts it back over a change a Student recorded, a restore
  puts back what the snapshot recorded, an admin rotation is refused;
* a Student records a password they changed in the range (audited, never the password);
  staff accounts cannot be recorded;
* the staff wiki page shows the generic login while an account has it, never a staff one.
"""

from __future__ import annotations

import json
import uuid

import pytest
import test_range_credentials as _cred_tests
from _shared import act_as
from app.models import AuditLog, Range, RangeSnapshot, RangeState
from app.models_wiki import WikiPage
from app.range_credentials import RangeCredential, student_login
from app.range_credentials import accounts as account_rules
from app.range_ops import RangeOperation
from test_range_credentials import (
    ALL_ACCOUNTS,
    DC_PW,
    _accounts,
    _apply,
    _create_range,
    _creds,
    _on_the_course,
    _reveal,
    _row,
)

world, background_session = _cred_tests.world, _cred_tests.background_session  # the fixtures

GENERIC = "Range-Login.2026"
STAFF = ALL_ACCOUNTS - {("web01", "analyst"), ("dc01", "jsmith")}


@pytest.fixture
def generic(monkeypatch):
    monkeypatch.setenv(student_login.ENV, GENERIC)
    return GENERIC


def _record(client, rng, row, password="Changed-By-Me.9"):
    return client.post(f"/ranges/{rng.id}/credentials/{row.id}/record", json={"password": password})


def _page(db, rng) -> str:
    db.expire_all()
    return (
        db.query(WikiPage).filter(WikiPage.tags.contains(f"range:{rng.id}"), WikiPage.deleted_at.is_(None)).one().body
    )


# ── The setting ─────────────────────────────────────────────────────────
class TestSetting:
    @pytest.mark.parametrize("value", ["", "   ", "Short-1a", "Has space in it 1", "Quote'in-it-12", "x" * 129])
    def test_unset_or_unusable_means_no_generic_login(self, monkeypatch, value):
        monkeypatch.setenv(student_login.ENV, value)
        assert student_login.password() is None

    def test_only_declared_student_visible_generated_accounts_take_it(self, generic):
        spec = account_rules.AccountSpec(
            machine="m", username="student", password=None, generate=True, student_visible=True, role="user", notes=""
        )
        assert student_login.for_account(spec) == GENERIC
        for other in (
            dict(student_visible=False),
            dict(scenario=True, generate=False, password="x"),
            dict(source="implicit"),
            dict(generate=False, password="Typed-1a.x"),
        ):
            changed = account_rules.AccountSpec(**{**spec.__dict__, **other})
            assert student_login.for_account(changed) is None, other

    def test_a_password_windows_refuses_for_the_name_is_not_used(self, monkeypatch):
        monkeypatch.setenv(student_login.ENV, "Analyst-Login.2026")  # contains the account name
        spec = account_rules.AccountSpec(
            machine="m", username="analyst", password=None, generate=True, student_visible=True, role="user", notes=""
        )
        assert student_login.for_account(spec) is None


# ── Build ───────────────────────────────────────────────────────────────
class TestBuild:
    def test_student_accounts_get_the_generic_login_and_staff_keep_their_own(self, client, db_session, world, generic):
        rng = _create_range(client, db_session, world)
        analyst = _row(db_session, rng, "web01", "analyst")
        assert (analyst.password, analyst.generated) == (GENERIC, False)
        assert _row(db_session, rng, "dc01", "jsmith").password == DC_PW  # scenario: as authored
        for machine, username in STAFF:
            staff = _row(db_session, rng, machine, username)
            assert staff.generated and staff.password != GENERIC
        act_as(world["instructor"])
        listed = _accounts(_creds(client, rng))
        assert {k for k, a in listed.items() if a["generic"]} == {("web01", "analyst")}

    def test_without_the_setting_students_get_a_per_range_password(self, client, db_session, world, monkeypatch):
        monkeypatch.delenv(student_login.ENV, raising=False)
        rng = _create_range(client, db_session, world)
        analyst = _row(db_session, rng, "web01", "analyst")
        assert analyst.generated and analyst.password != GENERIC

    def test_a_rebuild_puts_the_generic_login_back(self, client, db_session, world, generic):
        rng = _create_range(client, db_session, world)
        _apply(db_session, rng)
        act_as(world["instructor"])
        assert _record(client, rng, _row(db_session, rng, "web01", "analyst")).status_code == 200
        assert client.post(f"/ranges/{rng.id}/provision").status_code == 202
        rng = db_session.get(Range, rng.id)
        rng.state, rng.provisioner_output = RangeState.failed, None
        db_session.query(RangeOperation).filter_by(range_id=rng.id).update({"status": "succeeded"})
        db_session.commit()
        assert client.post(f"/ranges/{rng.id}/provision").status_code == 202
        db_session.expire_all()
        analyst = _row(db_session, rng, "web01", "analyst")
        assert analyst.password == GENERIC and analyst.rotated_at is None  # not rotated: put back


# ── Record a change ─────────────────────────────────────────────────────
class TestRecord:
    def test_a_student_records_a_change_and_staff_can_reveal_it(self, client, db_session, world, generic):
        rng = _create_range(client, db_session, world)
        ex = _on_the_course(db_session, rng, world["student"])
        _apply(db_session, rng)
        row = _row(db_session, rng, "web01", "analyst")
        act_as(world["student"])
        resp = _record(client, rng, row, "Mine-Now.123")
        assert resp.status_code == 200, resp.text
        assert resp.json()["generic"] is True
        assert _reveal(client, rng, row.id).json()["password"] == "Mine-Now.123"
        act_as(world["instructor"])
        assert _reveal(client, rng, row.id).json()["password"] == "Mine-Now.123"
        audit = db_session.query(AuditLog).filter_by(action="range_credential_record").one()
        detail = json.loads(audit.detail)
        assert detail["username"] == "analyst" and detail["exercise_id"] == str(ex.id)
        assert "Mine-Now.123" not in audit.detail
        body = _page(db_session, rng)
        assert "not the site's current Student password" in body and "Mine-Now.123" not in body

    def test_only_the_generic_login_can_be_recorded(self, client, db_session, world, generic):
        rng = _create_range(client, db_session, world)
        _apply(db_session, rng)
        act_as(world["instructor"])
        for machine, username in (("web01", "ubuntu"), ("dc01", "jsmith")):  # staff, scenario
            assert _record(client, rng, _row(db_session, rng, machine, username)).status_code == 409

    def test_a_per_range_student_password_cannot_be_recorded(self, client, db_session, world, monkeypatch):
        monkeypatch.delenv(student_login.ENV, raising=False)
        rng = _create_range(client, db_session, world)
        _apply(db_session, rng)
        act_as(world["instructor"])
        assert _record(client, rng, _row(db_session, rng, "web01", "analyst")).status_code == 409

    def test_a_lab_sessions_handed_over_staff_login_cannot_be_recorded(self, client, db_session, world, generic):
        """A lab session hands its Student the implicit logins TrueNorth itself uses."""
        rng = _create_range(client, db_session, world)
        _apply(db_session, rng)
        admin = _row(db_session, rng, "dc01", "Administrator")
        admin.student_visible, admin.source = True, "implicit"  # what a lab range's row looks like
        db_session.commit()
        act_as(world["instructor"])
        assert _record(client, rng, admin).status_code == 409

    def test_who_may_record(self, client, db_session, world, generic):
        rng = _create_range(client, db_session, world)
        _apply(db_session, rng)
        row = _row(db_session, rng, "web01", "analyst")
        act_as(world["observer"])
        assert _record(client, rng, row).status_code == 403
        act_as(world["student"])  # takes no part in the range
        assert _record(client, rng, row).status_code == 404
        act_as(world["foreign_instructor"])
        assert _record(client, rng, row).status_code == 404
        assert _row(db_session, rng, "web01", "analyst").password == GENERIC

    def test_an_account_not_set_yet_or_a_multiline_password_is_refused(self, client, db_session, world, generic):
        rng = _create_range(client, db_session, world)
        row = _row(db_session, rng, "web01", "analyst")
        act_as(world["instructor"])
        assert _record(client, rng, row).status_code == 409  # not built yet
        _apply(db_session, rng)
        assert _record(client, rng, row, "two\nlines").status_code == 422


# ── Never rotated ───────────────────────────────────────────────────────
class TestNotRotated:
    def _ready(self, client, db, world) -> Range:
        rng = _create_range(client, db, world)
        rng.state, rng.provisioner_backend = RangeState.ready, "vsphere_api"
        rng.provisioner_output = json.dumps(
            {"vms": [{"vm_id": "vm-1", "name": "web01", "node_id": "web01", "family": "linux"}]}
        )
        db.commit()
        _apply(db, rng)
        return rng

    def test_an_admin_rotation_is_refused(self, client, db_session, world, generic):
        rng = self._ready(client, db_session, world)
        act_as(world["admin"])
        resp = client.post(
            f"/ranges/{rng.id}/credentials/{_row(db_session, rng, 'web01', 'analyst').id}/rotate",
            json={"reason": "testing"},
        )
        assert resp.status_code == 409 and "generic Student login" in resp.json()["detail"]

    def test_a_restore_puts_back_what_the_snapshot_recorded(self, client, db_session, world, generic, monkeypatch):
        from app.routers import ranges as ranges_router

        monkeypatch.setattr(ranges_router, "_dispatch_task", lambda *a: "t")
        rng = self._ready(client, db_session, world)
        act_as(world["instructor"])
        snap = client.post(f"/ranges/{rng.id}/snapshots", json={"name": "base"})
        assert snap.status_code == 202, snap.text
        db_session.get(RangeSnapshot, uuid.UUID(snap.json()["id"])).snapshot_state = "ready"
        db_session.commit()
        assert _record(client, rng, _row(db_session, rng, "web01", "analyst")).status_code == 200
        resp = client.post(f"/ranges/{rng.id}/snapshots/{snap.json()['id']}/restore")
        assert resp.status_code == 202, resp.text
        db_session.expire_all()
        analyst = _row(db_session, rng, "web01", "analyst")
        # Pending under the restore's operation until the worker sees the revert ran.
        assert (analyst.password, analyst.applied, analyst.pending) == (GENERIC, False, True)
        assert analyst.previous_password == "Changed-By-Me.9"
        assert analyst.pending_operation == f"restore:{snap.json()['id']}"
        assert (
            "restored_from_snapshot"
            in db_session.query(AuditLog).filter_by(action="range_credential_rotate").one().detail
        )

    def test_a_restore_that_was_not_sent_keeps_the_recorded_change(
        self, client, db_session, world, generic, monkeypatch
    ):
        from app.routers import ranges as ranges_router

        rng = self._ready(client, db_session, world)
        snap = RangeSnapshot(
            range_id=rng.id, name="s", tenant_id=rng.tenant_id, snapshot_state="ready", range_state_at_snapshot="ready"
        )
        db_session.add(snap)
        db_session.flush()
        from app.range_credentials import service as cred_service

        cred_service.on_snapshot(db_session, rng, snap)
        db_session.commit()
        act_as(world["instructor"])
        assert _record(client, rng, _row(db_session, rng, "web01", "analyst"), "Kept-Change.77").status_code == 200
        monkeypatch.setattr(ranges_router, "_dispatch_task", lambda *a: None)  # the broker is down
        assert client.post(f"/ranges/{rng.id}/snapshots/{snap.id}/restore").status_code == 503
        assert _row(db_session, rng, "web01", "analyst").password == "Kept-Change.77"


# ── The wiki page ───────────────────────────────────────────────────────
def test_the_wiki_page_shows_the_generic_login_and_no_staff_password(client, db_session, world, generic):
    rng = _create_range(client, db_session, world)
    body = _page(db_session, rng)
    assert f"generic Student login: `{GENERIC}`" in body
    for machine, username in STAFF:
        assert _row(db_session, rng, machine, username).password not in body
    rows = db_session.query(RangeCredential).filter(RangeCredential.range_id == rng.id).count()
    assert rows == len(ALL_ACCOUNTS)
