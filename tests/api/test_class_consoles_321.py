# Author: Marc-Andre Blanke
# Created: 2026-10-28T01:18:22Z
"""Consoles on class ranges and the observers' live view (ADR 0014 §19-20; #313, #321).

``app/classes/consoles.py`` and ``console_router.py``. The rules under test:

- **A Student's console** (``/classes/attending/ranges/{id}/consoles``): their own seat, or
  the shared range during a collective session under way, by the credentials' own rule
  (``ranges.student_participation``); never another Student's seat, another class's shared
  range (a team or class they are not on), another tenant's range, a class they were taken
  off; only the machines they are handed accounts on; only while a session of the class
  using that range is live or within its provisioning lead.
- **The live view** (``/classes/{id}/sessions/{event_id}/live``): the class's lead,
  assistants, observers (its observer list) and admins only; another tenant's class, or an
  observer not on this class's list, is 404; a Student is 403. Consoles from it during the
  session window only, on a range of that session; an observer's is view-only where the
  hypervisor enforces it, else marked observed.
- **Every ticket is audited**: who, which VM, why (student, observer, staff).
- **A Student's console is attendance evidence**, as opening the accounts is.
- **Live Class** (``/ops/exercises/{id}/class``): a class session's exercise only to observers
  on that class's staff.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from _shared import act_as, real_exercise, real_tenant, real_user
from app.auth import CurrentUser
from app.classes.models import Class, ClassRange, ClassSession, ClassStaff, RollCallEntry
from app.console_backends import MockConsole
from app.console_relay.models import ConsoleGrant
from app.models import AuditLog, Course, Range, RangeState, Template, User, UserRole
from app.range_credentials.models import RangeCredential
from app.scheduler.models import EventState, ScheduledEvent

NOW = datetime.now(UTC).replace(microsecond=0)
AUDIT = "range_console_open"


def _student(db, tenant_id, name: str) -> CurrentUser:
    uid = uuid.uuid4()
    email = f"{name}@corp.test"
    db.add(User(id=uid, keycloak_id=f"kc-{uid}", email=email, display_name=name.title(), role=UserRole.student,
                tenant_id=tenant_id, source="ad"))
    db.flush()
    return CurrentUser(id=str(uid), email=email, display_name=name.title(), role=UserRole.student,
                       tenant_id=str(tenant_id), keycloak_id=f"kc-{uid}")


def _class(db, tenant_id, course, lead, name="C201-26-03") -> Class:
    c = Class(tenant_id=tenant_id, name=name, course_id=course.id, lead_instructor_id=uuid.UUID(lead.id),
              start_date=(NOW - timedelta(days=1)).date(), end_date=(NOW + timedelta(days=4)).date(), status="open")
    db.add(c)
    db.flush()
    return c


def _entry(db, cls, who: CurrentUser, status="signed_in") -> RollCallEntry:
    e = RollCallEntry(class_id=cls.id, tenant_id=cls.tenant_id, email=who.email, user_id=uuid.UUID(who.id),
                      status=status, signed_in_at=NOW)
    db.add(e)
    db.flush()
    return e


def _session(db, cls, template, start, hours=3, mode="individual", state=EventState.active, range_id=None,
             exercise_id=None) -> ScheduledEvent:
    evt = ScheduledEvent(name="Lab day", state=state, tenant_id=cls.tenant_id, template_id=template.id,
                         start_time=start, end_time=start + timedelta(hours=hours), range_id=range_id,
                         exercise_id=exercise_id)
    db.add(evt)
    db.flush()
    db.add(ClassSession(class_id=cls.id, event_id=evt.id, tenant_id=cls.tenant_id, range_mode=mode))
    db.flush()
    return evt


def _range(db, cls, template, entry=None, state=RangeState.ready) -> ClassRange:
    rid = uuid.uuid4()
    vms = [{"vm_id": f"vm-{rid.hex[:6]}-1", "name": f"{str(rid)[:8]}-ws1", "node_id": "ws1", "status": "running"},
           {"vm_id": f"vm-{rid.hex[:6]}-2", "name": f"{str(rid)[:8]}-dc", "node_id": "dc", "status": "running"}]
    rng = Range(id=rid, name=f"{cls.name} range", template_id=template.id, tenant_id=cls.tenant_id, state=state,
                provisioner_backend="mock", provisioner_output=json.dumps({"vms": vms}))
    db.add(rng)
    db.flush()
    # The Student is handed an account on ws1 only; dc is staff-only.
    db.add_all([
        RangeCredential(tenant_id=cls.tenant_id, range_id=rid, machine="ws1", username="analyst",
                        sealed_password="x", student_visible=True, applied=True),
        RangeCredential(tenant_id=cls.tenant_id, range_id=rid, machine="dc", username="Administrator",
                        sealed_password="x", student_visible=False, applied=True, role="admin"),
    ])
    row = ClassRange(tenant_id=cls.tenant_id, class_id=cls.id, template_id=template.id,
                     kind="seat" if entry else "shared", entry_id=entry.id if entry else None,
                     seat_key=str(entry.id) if entry else "shared", range_id=rng.id, builds=1, built_at=NOW)
    db.add(row)
    db.flush()
    return row


def _staff(db, cls, who: CurrentUser, role: str) -> None:
    db.add(ClassStaff(class_id=cls.id, user_id=uuid.UUID(who.id), role=role))
    db.flush()


@pytest.fixture(autouse=True)
def _mock_console(monkeypatch):
    # Observer consoles are off by default; most tests exercise them on (the setting).
    monkeypatch.setenv("CLASS_OBSERVER_CONSOLES", "on")
    MockConsole.supports_view_only = True  # an observer's console needs an adapter that enforces it (S4, #369)
    yield
    MockConsole.supports_view_only = False


@pytest.fixture
def world(db_session):
    db = db_session
    a, b = real_tenant(db, "cons-a"), real_tenant(db, "cons-b")
    course = Course(id=uuid.uuid4(), name="SOC Analyst", tenant_id=a.id, is_published=True)
    b_course = Course(id=uuid.uuid4(), name="B course", tenant_id=b.id, is_published=True)
    tpl = Template(id=uuid.uuid4(), name="Analyst seat", yaml="nodes: []\n", tenant_id=a.id)
    b_tpl = Template(id=uuid.uuid4(), name="B seat", yaml="nodes: []\n", tenant_id=b.id)
    db.add_all([course, b_course, tpl, b_tpl])
    db.flush()
    lead = real_user(db, UserRole.instructor, a.id)
    w = {
        "a": a, "b": b, "course": course, "b_course": b_course, "tpl": tpl, "b_tpl": b_tpl, "lead": lead,
        "observer": real_user(db, UserRole.observer, a.id),
        "other_observer": real_user(db, UserRole.observer, a.id),
        "b_observer": real_user(db, UserRole.observer, b.id),
        "b_lead": real_user(db, UserRole.instructor, b.id),
        "admin": real_user(db, UserRole.admin, a.id),
        "ann": _student(db, a.id, "ann"),
        "bob": _student(db, a.id, "bob"),
        "cid": _student(db, a.id, "cid"),  # on another class only
    }
    cls = _class(db, a.id, course, lead)
    _staff(db, cls, w["observer"], "observer")
    w["cls"] = cls
    w["ann_entry"] = _entry(db, cls, w["ann"])
    w["bob_entry"] = _entry(db, cls, w["bob"])
    other = _class(db, a.id, course, lead, name="C201-26-04")
    w["other"] = other
    w["cid_entry"] = _entry(db, other, w["cid"])
    db.commit()
    return w


def _individual(db, w, start=None):
    """A live individual session with Ann's and Bob's seats."""
    evt = _session(db, w["cls"], w["tpl"], start or NOW - timedelta(hours=1))
    ann = _range(db, w["cls"], w["tpl"], w["ann_entry"])
    bob = _range(db, w["cls"], w["tpl"], w["bob_entry"])
    db.commit()
    return evt, ann, bob


def _vm(range_id, node: str) -> str:
    """The VM name the fixture records for a node (``<range8>-<node>``)."""
    return f"{str(range_id)[:8]}-{node}"


def _console(client, who, range_id, node="ws1"):
    act_as(who)
    return client.post(f"/classes/attending/ranges/{range_id}/consoles/{_vm(range_id, node)}")


def _audits(db, action=AUDIT):
    return [json.loads(r.detail) | {"_user": str(r.user_id)}
            for r in db.query(AuditLog).filter(AuditLog.action == action).all()]


# ── A Student's console (#313) ───────────────────────────────────────────────


def test_a_student_opens_a_console_on_their_own_seat_during_the_session(client, world, db_session):
    _, ann, _ = _individual(db_session, world)
    r = _console(client, world["ann"], ann.range_id)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kind"] == "rfb-ws" and "/ws/console/" in body["url"] and body["machine"] == "ws1"
    assert body["vm"] == _vm(ann.range_id, "ws1")
    assert body["observed"] is False and body["view_only"] is False


def test_a_student_never_gets_another_students_seat(client, world, db_session):
    _, _, bob = _individual(db_session, world)
    assert _console(client, world["ann"], bob.range_id).status_code == 404
    act_as(world["ann"])
    assert client.get(f"/classes/attending/ranges/{bob.range_id}/consoles").status_code == 404
    assert _audits(db_session) == []


def test_a_student_gets_only_the_machines_they_are_handed_accounts_on(client, world, db_session):
    _, ann, _ = _individual(db_session, world)
    act_as(world["ann"])
    listed = client.get(f"/classes/attending/ranges/{ann.range_id}/consoles")
    assert listed.status_code == 200, listed.text
    assert [m["machine"] for m in listed.json()["machines"]] == ["ws1"] and listed.json()["open"] is True
    assert _console(client, world["ann"], ann.range_id, "dc").status_code == 404


def test_no_console_outside_the_session_window(client, world, db_session):
    db = db_session
    _session(db, world["cls"], world["tpl"], NOW + timedelta(days=1))  # tomorrow
    ann = _range(db, world["cls"], world["tpl"], world["ann_entry"])
    db.commit()
    act_as(world["ann"])
    assert client.get(f"/classes/attending/ranges/{ann.range_id}/consoles").json()["open"] is False
    assert _console(client, world["ann"], ann.range_id).status_code == 403
    assert _audits(db) == []


def test_a_session_that_has_ended_opens_no_console(client, world, db_session):
    db = db_session
    _session(db, world["cls"], world["tpl"], NOW - timedelta(hours=5), hours=2, state=EventState.completed)
    ann = _range(db, world["cls"], world["tpl"], world["ann_entry"])
    db.commit()
    assert _console(client, world["ann"], ann.range_id).status_code == 403


def test_the_console_opens_within_the_provisioning_lead(client, world, db_session):
    db = db_session
    _session(db, world["cls"], world["tpl"], NOW + timedelta(minutes=10), state=EventState.scheduled)
    ann = _range(db, world["cls"], world["tpl"], world["ann_entry"])
    db.commit()
    assert _console(client, world["ann"], ann.range_id).status_code == 200


def test_an_unapproved_session_opens_no_console(client, world, db_session):
    db = db_session
    _session(db, world["cls"], world["tpl"], NOW - timedelta(hours=1), state=EventState.pending_approval)
    ann = _range(db, world["cls"], world["tpl"], world["ann_entry"])
    db.commit()
    assert _console(client, world["ann"], ann.range_id).status_code == 403


def test_a_student_taken_off_the_roll_call_gets_no_console(client, world, db_session):
    _, ann, _ = _individual(db_session, world)
    world["ann_entry"].status = "removed"
    db_session.commit()
    assert _console(client, world["ann"], ann.range_id).status_code == 404


def test_a_powered_off_seat_opens_no_console(client, world, db_session):
    _, ann, _ = _individual(db_session, world)
    db_session.get(Range, ann.range_id).state = RangeState.stopped
    db_session.commit()
    assert _console(client, world["ann"], ann.range_id).status_code == 409


def test_the_shared_range_during_a_collective_session_and_never_for_a_student_of_another_class(
        client, world, db_session):
    db = db_session
    shared = _range(db, world["cls"], world["tpl"])
    _session(db, world["cls"], world["tpl"], NOW - timedelta(hours=1), mode="collective", range_id=shared.range_id)
    db.commit()
    assert _console(client, world["ann"], shared.range_id).status_code == 200
    assert _console(client, world["bob"], shared.range_id).status_code == 200
    # Cid is on another class: not this class's team, not its range.
    assert _console(client, world["cid"], shared.range_id).status_code == 404
    assert _console(client, world["ann"], shared.range_id, "dc").status_code == 404


def test_the_shared_range_opens_no_console_before_its_session_is_under_way(client, world, db_session):
    db = db_session
    shared = _range(db, world["cls"], world["tpl"])
    _session(db, world["cls"], world["tpl"], NOW + timedelta(minutes=10), mode="collective",
             state=EventState.scheduled, range_id=shared.range_id)
    db.commit()
    assert _console(client, world["ann"], shared.range_id).status_code == 404  # as its credentials


def test_another_tenants_range_is_not_found(client, world, db_session):
    db = db_session
    b_cls = _class(db, world["b"].id, world["b_course"], world["b_lead"], name="B-CLASS")
    # A forged entry naming Ann's id in tenant B.
    db.add(RollCallEntry(class_id=b_cls.id, tenant_id=world["b"].id, email="ann@corp.test",
                         user_id=uuid.UUID(world["ann"].id), status="signed_in"))
    db.flush()
    _session(db, b_cls, world["b_tpl"], NOW - timedelta(hours=1))
    b_entry = db.query(RollCallEntry).filter(RollCallEntry.class_id == b_cls.id).one()
    b_seat = _range(db, b_cls, world["b_tpl"], b_entry)
    db.commit()
    assert _console(client, world["ann"], b_seat.range_id).status_code == 404


@pytest.mark.parametrize("role", ["observer", "lead"])
def test_staff_and_observers_do_not_use_the_student_endpoint(client, world, db_session, role):
    _, ann, _ = _individual(db_session, world)
    assert _console(client, world[role], ann.range_id).status_code in (403, 404)


def test_every_student_ticket_is_audited_and_counts_as_attendance(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    assert _console(client, world["ann"], ann.range_id).status_code == 200
    rows = _audits(db_session)
    assert len(rows) == 1
    row = rows[0]
    assert row["_user"] == world["ann"].id and row["as"] == "student"
    assert row["machine"] == "ws1" and row["vm_id"].endswith("-1") and row["range_id"] == str(ann.range_id)
    assert row["class_id"] == str(world["cls"].id) and row["event_id"] == str(evt.id)
    assert row["class_seat_id"] == str(ann.id)
    assert "url" not in row and "ticket" not in json.dumps(row)
    opens = db_session.query(AuditLog).filter(AuditLog.action == "class_range_open").all()
    assert len(opens) == 1 and opens[0].user_id == uuid.UUID(world["ann"].id)
    assert opens[0].resource_id == str(ann.range_id)


def test_the_attendance_clock_counts_a_console_as_present(client, world, db_session):
    from app.classes import attendance

    db = db_session
    evt, ann, _ = _individual(db, world)
    assert _console(client, world["ann"], ann.range_id).status_code == 200
    verdicts = attendance.evaluate(db, world["cls"], evt, [world["ann_entry"], world["bob_entry"]])
    assert verdicts[world["ann_entry"].id][0] == "present"
    assert verdicts[world["bob_entry"].id][0] == "absent"


# ── The live view (ADR 0014 §19) ─────────────────────────────────────────────


def _live(client, who, cls, evt):
    act_as(who)
    return client.get(f"/classes/{cls.id}/sessions/{evt.id}/live")


def _watch(client, who, cls, evt, range_id, node="ws1"):
    act_as(who)
    return client.post(f"/classes/{cls.id}/sessions/{evt.id}/live/console",
                       json={"range_id": str(range_id), "vm": _vm(range_id, node)})


def test_an_observer_of_the_class_sees_every_students_machines(client, world, db_session):
    evt, ann, bob = _individual(db_session, world)
    r = _live(client, world["observer"], world["cls"], evt)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["role"] == "observer" and body["live"] is True and body["consoles_open"] is True
    seats = {s["display_name"]: s["range"]["range_id"] for s in body["students"]}
    assert seats == {"Ann": str(ann.range_id), "Bob": str(bob.range_id)}
    machines = {m["machine"]: m["student_machine"] for m in body["students"][0]["range"]["machines"]}
    assert machines == {"ws1": True, "dc": False}
    assert "password" not in r.text and "Administrator" not in r.text


def test_an_observer_not_on_the_class_and_another_tenants_get_404(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    for who in ("other_observer", "b_observer", "b_lead"):
        assert _live(client, world[who], world["cls"], evt).status_code == 404, who
        assert _watch(client, world[who], world["cls"], evt, ann.range_id).status_code == 404, who
    assert _audits(db_session) == []


def test_a_student_gets_no_live_view(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    assert _live(client, world["ann"], world["cls"], evt).status_code == 403
    assert _watch(client, world["ann"], world["cls"], evt, ann.range_id).status_code == 403


def test_an_observers_console_is_view_only_and_audited(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    r = _watch(client, world["observer"], world["cls"], evt, ann.range_id)
    assert r.status_code == 200, r.text
    assert r.json()["observed"] is False and r.json()["view_only"] is True
    (row,) = _audits(db_session)
    assert row["as"] == "observer" and row["_user"] == world["observer"].id and row["machine"] == "ws1"
    assert row["event_id"] == str(evt.id) and row["class_role"] == "observer"
    # An observer's console is never anyone's attendance.
    assert db_session.query(AuditLog).filter(AuditLog.action == "class_range_open").count() == 0


def test_no_observer_grant_where_the_adapter_cannot_enforce_view_only(client, world, db_session):
    """An adapter whose stream cannot be held view-only (the relay's allowlist, S4 #369, runs
    only for one that says it can) gets no observer console: refused, as when consoles are
    off, and no grant is made. The live view says so (consoles_open false)."""
    MockConsole.supports_view_only = False
    evt, ann, _ = _individual(db_session, world)
    r = _watch(client, world["observer"], world["cls"], evt, ann.range_id)
    assert r.status_code == 403 and "view-only" in r.json()["detail"]
    assert _grants(db_session) == [] and _audits(db_session) == []
    body = _live(client, world["observer"], world["cls"], evt).json()
    assert body["consoles_open"] is False and body["consoles_for_you"] is False
    assert _watch(client, world["lead"], world["cls"], evt, ann.range_id).status_code == 200  # staff keep consoles
    assert _live(client, world["lead"], world["cls"], evt).json()["consoles_open"] is True


def test_observers_get_the_status_grid_but_no_console_by_default(client, world, db_session, monkeypatch):
    monkeypatch.delenv("CLASS_OBSERVER_CONSOLES", raising=False)
    evt, ann, _ = _individual(db_session, world)
    body = _live(client, world["observer"], world["cls"], evt).json()
    assert len(body["students"]) == 2 and body["consoles_open"] is False
    assert _watch(client, world["observer"], world["cls"], evt, ann.range_id).status_code == 403
    assert _audits(db_session) == []
    # Staff keep theirs, and say so.
    assert _live(client, world["lead"], world["cls"], evt).json()["consoles_open"] is True
    assert _watch(client, world["lead"], world["cls"], evt, ann.range_id).status_code == 200
    assert _watch(client, world["admin"], world["cls"], evt, ann.range_id, "dc").status_code == 200
    # A demoted assistant who is now a platform observer is an observer here too.
    _staff(db_session, world["cls"], world["other_observer"], "assistant")
    db_session.commit()
    assert _watch(client, world["other_observer"], world["cls"], evt, ann.range_id).status_code == 403


def test_an_observer_watches_only_the_students_machines(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    assert _watch(client, world["observer"], world["cls"], evt, ann.range_id, "dc").status_code == 403
    assert _watch(client, world["lead"], world["cls"], evt, ann.range_id, "dc").status_code == 200


def test_a_platform_observer_on_the_staff_list_as_an_assistant_still_watches_as_an_observer(
        client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    # An assistant later made a platform observer: the staff row still says assistant.
    _staff(db_session, world["cls"], world["other_observer"], "assistant")
    db_session.commit()
    assert _live(client, world["other_observer"], world["cls"], evt).json()["role"] == "observer"
    r = _watch(client, world["other_observer"], world["cls"], evt, ann.range_id)
    assert r.status_code == 200 and r.json()["view_only"] is True
    assert _watch(client, world["other_observer"], world["cls"], evt, ann.range_id, "dc").status_code == 403
    (row,) = _audits(db_session)
    assert row["as"] == "observer"


def test_an_observers_console_is_view_only_where_the_hypervisor_enforces_it(client, world, db_session):
    MockConsole.supports_view_only = True
    evt, ann, _ = _individual(db_session, world)
    assert _live(client, world["observer"], world["cls"], evt).json()["view_only_consoles"] is True
    r = _watch(client, world["observer"], world["cls"], evt, ann.range_id)
    assert r.status_code == 200 and r.json()["view_only"] is True and r.json()["observed"] is False
    # The lead's is a normal console.
    r = _watch(client, world["lead"], world["cls"], evt, ann.range_id)
    assert r.json()["view_only"] is False and r.json()["observed"] is False


@pytest.mark.parametrize("who", ["lead", "admin"])
def test_the_lead_and_admins_open_consoles_as_staff(client, world, db_session, who):
    evt, ann, _ = _individual(db_session, world)
    assert _watch(client, world[who], world["cls"], evt, ann.range_id).status_code == 200
    (row,) = _audits(db_session)
    assert row["as"] == "staff" and row["_user"] == world[who].id


def test_staff_consoles_only_during_the_window_and_only_on_the_sessions_ranges(client, world, db_session):
    db = db_session
    later = _session(db, world["cls"], world["tpl"], NOW + timedelta(days=1), state=EventState.scheduled)
    ann = _range(db, world["cls"], world["tpl"], world["ann_entry"])
    other_shared = _range(db, world["other"], world["tpl"])
    db.commit()
    assert _watch(client, world["lead"], world["cls"], later, ann.range_id).status_code == 403
    live = _session(db, world["cls"], world["tpl"], NOW - timedelta(hours=1))
    db.commit()
    assert _watch(client, world["lead"], world["cls"], live, other_shared.range_id).status_code == 404
    assert _watch(client, world["lead"], world["cls"], live, ann.range_id, "nope").status_code == 404
    assert _audits(db) == []


def test_a_collective_sessions_live_view_shows_the_shared_range_and_teams(client, world, db_session):
    db = db_session
    shared = _range(db, world["cls"], world["tpl"])
    evt = _session(db, world["cls"], world["tpl"], NOW - timedelta(hours=1), mode="collective",
                   range_id=shared.range_id)
    db.commit()
    assert _console(client, world["ann"], shared.range_id).status_code == 200
    body = _live(client, world["observer"], world["cls"], evt).json()
    assert body["shared_range"]["range_id"] == str(shared.range_id)
    seen = {s["display_name"]: s["last_seen_at"] for s in body["students"]}
    assert seen["Ann"] is not None and seen["Bob"] is None
    assert _watch(client, world["observer"], world["cls"], evt, shared.range_id).status_code == 200


def test_several_vms_of_one_node_each_open_their_own_console(client, world, db_session):
    db = db_session
    shared = _range(db, world["cls"], world["tpl"])
    rng = db.get(Range, shared.range_id)
    r8 = str(rng.id)[:8]
    # A template node with count 2: both VMs carry node_id "ws1".
    rng.provisioner_output = json.dumps({"vms": [
        {"vm_id": "vm-a", "name": f"{r8}-ws1-0", "node_id": "ws1"},
        {"vm_id": "vm-b", "name": f"{r8}-ws1-1", "node_id": "ws1"},
    ]})
    _session(db, world["cls"], world["tpl"], NOW - timedelta(hours=1), mode="collective", range_id=rng.id)
    db.commit()
    act_as(world["ann"])
    listed = client.get(f"/classes/attending/ranges/{rng.id}/consoles").json()["machines"]
    assert [m["name"] for m in listed] == [f"{r8}-ws1-0", f"{r8}-ws1-1"]
    r = client.post(f"/classes/attending/ranges/{rng.id}/consoles/{r8}-ws1-1")
    assert r.status_code == 200 and "/ws/console/" in r.json()["url"]
    (row,) = _audits(db)
    assert db.query(ConsoleGrant).one().vm_id == "vm-b"
    assert row["vm_id"] == "vm-b"


def test_a_collective_session_on_an_exercises_own_range(client, world, db_session):
    """No class range row: the session books an exercise's range. The Student reaches it
    while the session is under way (as their credentials do), and it counts as attendance."""
    db = db_session
    ex = real_exercise(db, world["a"].id)
    rng = db.get(Range, ex.range_id)
    r8 = str(rng.id)[:8]
    rng.state, rng.provisioner_backend = RangeState.ready, "mock"
    rng.provisioner_output = json.dumps({"vms": [{"vm_id": "vm-x", "name": f"{r8}-ws1", "node_id": "ws1"}]})
    db.add(RangeCredential(tenant_id=rng.tenant_id, range_id=rng.id, machine="ws1", username="analyst",
                           sealed_password="x", student_visible=True, applied=True))
    _session(db, world["cls"], world["tpl"], NOW - timedelta(hours=1), mode="collective", range_id=rng.id,
             exercise_id=ex.id)
    db.commit()
    assert _console(client, world["ann"], rng.id).status_code == 200
    assert _console(client, world["cid"], rng.id).status_code == 404  # another class's Student
    (row,) = _audits(db)
    assert row["class_id"] == str(world["cls"].id) and row["booked_range"] == "exercise"
    assert db.query(AuditLog).filter(AuditLog.action == "class_range_open").count() == 1


# ── Live Class follows the class's observer list ─────────────────────────────


def test_live_class_of_a_class_exercise_only_for_its_observers(client, world, db_session):
    db = db_session
    ex = real_exercise(db, world["a"].id)
    _session(db, world["cls"], world["tpl"], NOW - timedelta(hours=1), mode="collective", exercise_id=ex.id)
    db.commit()
    act_as(world["observer"])
    assert client.get(f"/ops/exercises/{ex.id}/class").status_code == 200
    act_as(world["other_observer"])
    assert client.get(f"/ops/exercises/{ex.id}/class").status_code == 404
    act_as(world["lead"])  # instructors keep their rule
    assert client.get(f"/ops/exercises/{ex.id}/class").status_code == 200


def test_live_class_of_an_exercise_with_no_class_keeps_the_tenant_rule(client, world, db_session):
    ex = real_exercise(db_session, world["a"].id)
    db_session.commit()
    act_as(world["other_observer"])
    assert client.get(f"/ops/exercises/{ex.id}/class").status_code == 200
    act_as(world["b_observer"])
    assert client.get(f"/ops/exercises/{ex.id}/class").status_code == 404


# ── The console is a grant on TrueNorth's relay (#366) ───────────────────────


def _grants(db):
    return db.query(ConsoleGrant).all()


def test_a_students_console_is_a_grant_for_them_alone_on_the_relay(client, world, db_session):
    evt, ann, bob = _individual(db_session, world)
    r = _console(client, world["ann"], ann.range_id)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kind"] == "rfb-ws" and body["expires_in"] == 300 and body["view_only"] is False
    assert body["url"].startswith("wss://") and "/ws/console/" in body["url"]
    assert "ticket" not in body["url"] and "mock" not in body["url"]  # never the hypervisor's address
    (grant,) = _grants(db_session)
    assert str(grant.user_id) == world["ann"].id and grant.tenant_id == world["a"].id
    assert grant.range_id == ann.range_id and grant.vm_name == _vm(ann.range_id, "ws1")
    assert grant.view_only is False and grant.observed is False
    # The URL names the grant by a token, not by the row; only the token's hash is stored.
    assert grant.token_hash not in body["url"] and str(grant.id) not in body["url"]


def test_no_grant_is_made_for_a_seat_that_is_not_theirs_or_a_machine_that_is_not_for_students(
        client, world, db_session):
    evt, ann, bob = _individual(db_session, world)
    assert _console(client, world["ann"], bob.range_id).status_code == 404  # Bob's seat
    assert _console(client, world["ann"], ann.range_id, "dc").status_code == 404  # staff-only machine
    assert _console(client, world["cid"], ann.range_id).status_code == 404  # another class's Student
    assert _grants(db_session) == []


def test_the_leads_grant_is_a_normal_one_and_an_observers_is_view_only(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    assert _watch(client, world["lead"], world["cls"], evt, ann.range_id, "dc").status_code == 200
    assert _watch(client, world["observer"], world["cls"], evt, ann.range_id).status_code == 200
    by_user = {str(g.user_id): g for g in _grants(db_session)}
    assert by_user[world["lead"].id].view_only is False and by_user[world["lead"].id].vm_name.endswith("-dc")
    assert by_user[world["observer"].id].view_only is True and by_user[world["observer"].id].audience == "observer"


def test_no_grant_for_observers_when_observer_consoles_are_off_or_for_other_tenants(
        client, world, db_session, monkeypatch):
    evt, ann, _ = _individual(db_session, world)
    for who in ("b_lead", "b_observer", "other_observer", "ann"):
        assert _watch(client, world[who], world["cls"], evt, ann.range_id).status_code in (403, 404), who
    monkeypatch.delenv("CLASS_OBSERVER_CONSOLES", raising=False)
    assert _watch(client, world["observer"], world["cls"], evt, ann.range_id).status_code == 403
    assert _grants(db_session) == []


def test_an_adapter_that_cannot_give_a_console_leaves_no_grant(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    db_session.get(Range, ann.range_id).provisioner_backend = "no-such-backend"
    db_session.commit()
    assert _console(client, world["ann"], ann.range_id).status_code == 502
    assert _grants(db_session) == []


# ── A grant is asked again: at connect and while the socket is open (policy.py) ──


def _grant_of(db, who):
    return db.query(ConsoleGrant).filter(ConsoleGrant.user_id == uuid.UUID(who.id)).order_by(
        ConsoleGrant.created_at.desc()).first()


def _still(db, who):
    """The relay's question, as it asks it: the grant's holder, as they are now."""
    from app.console_relay import policy

    db.expire_all()
    return policy.check(db, _grant_of(db, who), who)


def test_policy_a_students_grant_holds_while_their_session_roll_call_and_seat_do(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    assert _console(client, world["ann"], ann.range_id).status_code == 200
    ok = _still(db_session, world["ann"])
    assert ok.ok and abs(ok.until - evt.end_time.replace(tzinfo=UTC).timestamp()) < 1  # the window caps it

    entry = db_session.get(RollCallEntry, world["ann_entry"].id)
    for off in ("removed", "forfeited", "pending"):  # taken off the roll call, or the seat forfeited
        entry.status = off
        db_session.commit()
        assert not _still(db_session, world["ann"]).ok, off
    entry.status = "signed_in"
    db_session.commit()
    assert _still(db_session, world["ann"]).ok

    evt.end_time = NOW - timedelta(minutes=1)  # the session window closed
    db_session.commit()
    assert not _still(db_session, world["ann"]).ok
    evt.end_time = NOW + timedelta(hours=1)
    db_session.get(User, uuid.UUID(world["ann"].id)).is_active = False  # disabled
    db_session.commit()
    assert not _still(db_session, world["ann"]).ok


def test_policy_a_range_that_stopped_or_is_gone_is_4404(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    assert _console(client, world["ann"], ann.range_id).status_code == 200
    rng = db_session.get(Range, ann.range_id)
    rng.state = RangeState.stopped
    db_session.commit()
    v = _still(db_session, world["ann"])
    assert (v.ok, v.code) == (False, 4404)
    rng.state, rng.deleted_at = RangeState.ready, datetime.now(UTC)
    db_session.commit()
    assert _still(db_session, world["ann"]).code == 4404


def test_policy_an_observers_grant_ends_with_the_setting_the_list_and_the_role(
        client, world, db_session, monkeypatch):
    evt, ann, _ = _individual(db_session, world)
    assert _watch(client, world["observer"], world["cls"], evt, ann.range_id).status_code == 200
    assert _still(db_session, world["observer"]).ok
    monkeypatch.delenv("CLASS_OBSERVER_CONSOLES")  # switched off while they watch
    assert not _still(db_session, world["observer"]).ok
    monkeypatch.setenv("CLASS_OBSERVER_CONSOLES", "on")
    assert _still(db_session, world["observer"]).ok
    db_session.query(ClassStaff).filter(ClassStaff.user_id == uuid.UUID(world["observer"].id)).delete()
    db_session.commit()  # taken off the class's observer list
    assert not _still(db_session, world["observer"]).ok


def test_policy_a_leads_grant_ends_with_their_role_and_the_class(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    assert _watch(client, world["lead"], world["cls"], evt, ann.range_id, "dc").status_code == 200
    assert _still(db_session, world["lead"]).ok
    lead = db_session.get(User, uuid.UUID(world["lead"].id))
    lead.role = UserRole.student  # demoted: no longer staff of the class
    db_session.commit()
    assert not _still(db_session, world["lead"]).ok
    lead.role = UserRole.instructor
    db_session.commit()
    world["cls"].status = "closed"
    db_session.commit()
    assert not _still(db_session, world["lead"]).ok


def test_a_student_with_a_grant_is_cut_off_at_the_end_of_their_session_over_the_socket(
        client, world, db_session, monkeypatch):
    """End to end with the real policy: the relay opens, then the window closes under it."""
    import time

    from app import auth
    from app.console_backends.mock import RFB_GREETING
    from app.console_relay import service
    from fastapi import HTTPException
    from starlette.websockets import WebSocketDisconnect

    class Backend:
        async def validate_token(self, token):
            if token.startswith("good-"):
                return {"sub": token[5:], "email": "x@example.test", "amr": ["pwd", "otp"]}
            raise HTTPException(401, "bad token")

    evt, ann, bob = _individual(db_session, world)
    url = _console(client, world["ann"], ann.range_id).json()["url"]
    token = url.rsplit("/", 1)[1]
    monkeypatch.setattr(auth, "AUTH_DISABLED", False)
    monkeypatch.setattr(auth, "get_auth_backend", lambda: Backend())
    monkeypatch.setattr(service, "RENEW_SECONDS", 0.1)
    kc = world["ann"].keycloak_id

    # The relay's threads and this test share one SQLite session (#477), and a Session is not
    # thread-safe: a renewal overlapping the test's own commit raised IllegalStateChangeError and
    # closed the socket without a reason. Production gives each step a session of its own, so
    # only the test needs this: every use of the shared session takes the same lock.
    import threading

    from app.db import get_db
    from app.main import app as fastapi_app

    db_lock = threading.RLock()

    def locked_db():
        with db_lock:
            yield db_session

    fastapi_app.dependency_overrides[get_db] = locked_db  # the client fixture clears it

    def connect(who_kc):
        return client.websocket_connect(f"/ws/console/{token}", subprotocols=["bearer", f"good-{who_kc}"])

    with connect(kc) as ws:
        assert ws.receive_bytes() == RFB_GREETING
    # Bob cannot open Ann's grant, nor can staff of the tenant.
    for other in ("bob", "lead"):
        with pytest.raises(WebSocketDisconnect) as e, connect(world[other].keycloak_id):
            pass
        assert e.value.code == 1008
    deadline = time.monotonic() + 3  # the relay gives the grant back after the browser has gone
    # A grant the session cannot see for a moment (the relay thread and the test share one
    # SQLite connection, #477) is "not yet", not "gone": keep waiting, never read .live_by of None.
    while time.monotonic() < deadline:
        with db_lock:
            held = _grant_of(db_session, world["ann"])
            if held is not None and held.live_by is None:
                break
            db_session.expire_all()
        time.sleep(0.02)
    with pytest.raises(WebSocketDisconnect) as e, connect(kc) as ws:
        assert ws.receive_bytes() == RFB_GREETING
        with db_lock:
            evt.end_time = NOW - timedelta(minutes=1)
            db_session.commit()
        ws.receive_bytes()
    assert e.value.code == 1008 and "session" in e.value.reason
    # And at connect, once the window is over, the grant opens nothing.
    with pytest.raises(WebSocketDisconnect) as e, connect(kc) as ws:
        ws.receive_bytes()
    assert e.value.code == 1008


# ── The real policy through the relay: revocation, stale state, no held connection ──


@pytest.fixture
def relay_auth(monkeypatch):
    from app import auth
    from app.console_relay import service
    from fastapi import HTTPException

    class Backend:
        async def validate_token(self, token):
            if token.startswith("good-"):
                return {"sub": token[5:], "email": "x@example.test", "amr": ["pwd", "otp"]}
            if token.startswith("exp"):  # 'exp<seconds>-<kc>': valid for that long, then its exp has passed
                secs, kc = token[3:].split("-", 1)
                return {"sub": kc, "email": "x@example.test", "amr": ["pwd", "otp"], "exp": int(time.time()) + int(secs)}
            raise HTTPException(401, "bad token")

    monkeypatch.setattr(auth, "AUTH_DISABLED", False)
    monkeypatch.setattr(auth, "get_auth_backend", lambda: Backend())
    monkeypatch.setattr(service, "RENEW_SECONDS", 0.8)


def _revoke_user(db, w, evt, ann):
    db.get(User, uuid.UUID(w["ann"].id)).is_active = False


def _revoke_seat(db, w, evt, ann):
    db.get(RollCallEntry, w["ann_entry"].id).status = "forfeited"


def _revoke_range(db, w, evt, ann):
    db.get(Range, ann.range_id).state = RangeState.stopped


def _revoke_window(db, w, evt, ann):
    evt.end_time = NOW - timedelta(minutes=1)


def _revoke_class(db, w, evt, ann):
    w["cls"].status = "closed"


@pytest.mark.parametrize("who,revoke,code", [
    ("ann", _revoke_user, 1008), ("ann", _revoke_seat, 1008), ("ann", _revoke_window, 1008),
    ("ann", _revoke_range, 4404), ("lead", _revoke_class, 1008),
])
def test_a_revocation_cuts_the_socket_through_the_real_policy_on_production_style_sessions(
        client, world, db_session, relay_auth, who, revoke, code):
    """No policy mock; every step of the relay gets a fresh session built as production's is
    (expire_on_commit=False, closed after use), so a stale identity map would let the socket live.
    Between renewals the relay holds no session and no open transaction."""
    import time

    from app.console_backends.mock import RFB_GREETING
    from app.db import get_db
    from app.main import app as fastapi_app
    from sqlalchemy.orm import sessionmaker
    from starlette.websockets import WebSocketDisconnect

    evt, ann, _ = _individual(db_session, world)
    if who == "ann":
        url = _console(client, world["ann"], ann.range_id).json()["url"]
    else:
        url = _watch(client, world["lead"], world["cls"], evt, ann.range_id, "dc").json()["url"]
    token = url.rsplit("/", 1)[1]
    opened, closed = [], []

    def production_style_db():
        s = sessionmaker(bind=db_session.get_bind(), expire_on_commit=False, autoflush=False)()
        opened.append(s)
        try:
            yield s
        finally:
            s.close()
            closed.append(s)

    fastapi_app.dependency_overrides[get_db] = production_style_db
    with pytest.raises(WebSocketDisconnect) as e, client.websocket_connect(
            f"/ws/console/{token}", subprotocols=["bearer", f"good-{world[who].keycloak_id}"]) as ws:
        assert ws.receive_bytes() == RFB_GREETING
        time.sleep(0.3)  # the relay is now sleeping until its first renewal
        assert opened and len(closed) == len(opened), "a session is still open while the relay sleeps"
        assert not any(s.in_transaction() for s in opened)
        revoke(db_session, world, evt, ann)
        db_session.commit()
        ws.receive_bytes()
    assert e.value.code == code, e.value.reason


def test_a_revocation_still_cuts_a_console_after_its_sign_in_token_expired(client, world, db_session, relay_auth):
    """The token is checked at connect only; the real policy re-reads the account at every
    renewal, so a disabled user is cut off even though the token's exp is long past."""
    from app.console_backends.mock import RFB_GREETING
    from starlette.websockets import WebSocketDisconnect

    evt, ann, _ = _individual(db_session, world)
    url = _console(client, world["ann"], ann.range_id).json()["url"]
    token = url.rsplit("/", 1)[1]
    with pytest.raises(WebSocketDisconnect) as e, client.websocket_connect(
            f"/ws/console/{token}", subprotocols=["bearer", f"exp1-{world['ann'].keycloak_id}"]) as ws:
        assert ws.receive_bytes() == RFB_GREETING
        time.sleep(1.5)  # past the token's exp: the console is still open (a pre-fix relay closed 1001 here)
        db_session.get(User, uuid.UUID(world["ann"].id)).is_active = False
        db_session.commit()
        ws.receive_bytes()
    assert e.value.code == 1008, e.value.reason


def test_a_grant_is_bound_to_the_session_it_was_issued_for(client, world, db_session):
    from app.console_relay import policy

    evt, ann, _ = _individual(db_session, world)
    assert _console(client, world["ann"], ann.range_id).status_code == 200
    grant = _grant_of(db_session, world["ann"])
    assert policy.check(db_session, grant, world["ann"]).ok
    grant.event_id = uuid.uuid4()  # another session's window is open, not the one it was made for
    db_session.commit()
    assert not policy.check(db_session, grant, world["ann"]).ok


def test_a_real_observer_session_cannot_type_into_a_students_machine(client, world, db_session, monkeypatch):
    """End to end (S4, #369): the observer is issued a view-only console through the live
    view, opens the socket as themself under the real policy, and everything but view
    messages is dropped by the relay before it reaches the (echoing) hypervisor stub."""
    from app import auth
    from app.console_backends.mock import RFB_GREETING, RFB_SECURITY_OK, RFB_SECURITY_TYPES, RFB_SERVER_INIT
    from app.console_relay import service
    from fastapi import HTTPException

    class Backend:
        async def validate_token(self, token):
            if token.startswith("good-"):
                return {"sub": token[5:], "email": "x@example.test", "amr": ["pwd", "otp"]}
            raise HTTPException(401, "bad token")

    evt, ann, _ = _individual(db_session, world)
    r = _watch(client, world["observer"], world["cls"], evt, ann.range_id)
    assert r.status_code == 200 and r.json()["view_only"] is True
    token = r.json()["url"].rsplit("/", 1)[1]
    monkeypatch.setattr(auth, "AUTH_DISABLED", False)
    monkeypatch.setattr(auth, "get_auth_backend", lambda: Backend())
    monkeypatch.setattr(service, "RENEW_SECONDS", 0.1)
    version, fbur = b"RFB 003.008\n", bytes([3, 1, 0, 0, 0, 0, 2, 128, 1, 224])
    key, pointer = bytes([4, 1, 0, 0, 0, 0, 0xFF, 0x0D]), bytes([5, 1, 0, 10, 0, 20])
    with client.websocket_connect(f"/ws/console/{token}",
                                  subprotocols=["bearer", f"good-{world['observer'].keycloak_id}"]) as ws:
        assert ws.receive_bytes() == RFB_GREETING
        # The stub's server side answers each step: security types, SecurityResult 0, ServerInit.
        for step, answered in ((version, RFB_SECURITY_TYPES), (b"\x01", RFB_SECURITY_OK), (b"\x00", RFB_SERVER_INIT)):
            ws.send_bytes(step)
            assert ws.receive_bytes() == answered
        ws.send_bytes(key + pointer + bytes([6, 0, 0, 0, 0, 0, 0, 3]) + b"abc" + fbur)
        assert ws.receive_bytes() == fbur


# ── A domain account opens the domain's workstations, not its DC (#621) ──────────────────
def _domain_range(db, ann_range_id, *, joined="ok", users=("student",)) -> Range:
    """ann's seat rebuilt as a domain: dc carries a Student-visible domain user the build proved
    (``domain_setup.users``); ws1 joined that domain (``ad_join``)."""
    rng = db.get(Range, ann_range_id)
    r8 = str(rng.id)[:8]
    rng.provisioner_output = json.dumps({"vms": [
        {"vm_id": "vm-ws1", "name": f"{r8}-ws1", "node_id": "ws1", "status": "running",
         "ad_join": {"status": joined, "domain": "range.local", "dc": f"{r8}-dc", "client": True}},
        {"vm_id": "vm-dc", "name": f"{r8}-dc", "node_id": "dc", "status": "running",
         "domain_setup": {"status": "ok", "domain": "range.local", "users": list(users)}}]})
    db.query(RangeCredential).filter(RangeCredential.range_id == rng.id, RangeCredential.machine == "ws1").delete()
    db.add(RangeCredential(tenant_id=rng.tenant_id, range_id=rng.id, machine="dc", username="student",
                           sealed_password="x", student_visible=True, applied=True))
    db.flush()
    return rng


def test_a_domain_account_opens_the_domains_workstations_not_the_dc(client, world, db_session):
    _, ann, _ = _individual(db_session, world)
    _domain_range(db_session, ann.range_id)
    act_as(world["ann"])
    listed = client.get(f"/classes/attending/ranges/{ann.range_id}/consoles")
    assert listed.status_code == 200, listed.text
    assert [m["machine"] for m in listed.json()["machines"]] == ["ws1"]
    assert _console(client, world["ann"], ann.range_id, "dc").status_code == 404
    assert _console(client, world["ann"], ann.range_id, "ws1").status_code == 200


def test_a_domain_account_whose_workstation_did_not_join_opens_nothing(client, world, db_session):
    _, ann, _ = _individual(db_session, world)
    _domain_range(db_session, ann.range_id, joined="failed")
    assert _console(client, world["ann"], ann.range_id, "dc").status_code == 404
    assert _console(client, world["ann"], ann.range_id, "ws1").status_code == 404


def test_an_observer_watches_the_domain_workstations_too(client, world, db_session):
    evt, ann, _ = _individual(db_session, world)
    _domain_range(db_session, ann.range_id)
    r = _live(client, world["observer"], world["cls"], evt)
    seat = next(s for s in r.json()["students"] if s["range"]["range_id"] == str(ann.range_id))
    assert {m["machine"]: m["student_machine"] for m in seat["range"]["machines"]} == {"ws1": True, "dc": False}


def test_account_machines_rules():
    """Pure: unproven users stay on their machine (as before); a failed join, another domain and
    the lab session's own Administrator on the DC are each kept where they belong."""
    from types import SimpleNamespace

    from app.classes.consoles import account_machines

    rid = uuid.uuid4()
    r8 = str(rid)[:8]

    def rng(*vms):
        return SimpleNamespace(id=rid, provisioner_output=json.dumps({"vms": list(vms)}))

    def vm(node, **kw):
        return {"name": f"{r8}-{node}", "node_id": node, **kw}

    dc = vm("dc", domain_setup={"status": "partial", "domain": "a.local", "users": ["student", "helpdesk"]})
    dc_b = vm("dcb", domain_setup={"status": "ok", "domain": "b.local", "users": ["student"]})
    ws1 = vm("ws1", ad_join={"status": "ok", "domain": "a.local", "client": True})
    ws2 = vm("ws2", ad_join={"status": "failed", "domain": "a.local", "client": True})
    fs1 = vm("fs1", ad_join={"status": "ok", "domain": "a.local", "client": False})  # a member server
    ws3 = vm("ws3", ad_join={"status": "ok", "domain": "b.local", "client": True})
    r = rng(dc, dc_b, ws1, ws2, fs1, ws3)
    assert account_machines(r, [("dc", "student", "user")]) == {"ws1"}
    assert account_machines(r, [("dc", "student2", "user")]) == {"dc"}  # not proven: as before
    assert account_machines(r, [("dc", "helpdesk", "admin")]) == {"dc"}  # a domain admin keeps the DC
    assert account_machines(r, [("dc", "student", "user"), ("dc", "Administrator", "admin")]) == {"ws1", "dc"}
    assert account_machines(r, [("dcb", "student", "user")]) == {"ws3"}
    assert account_machines(rng(), [("dc", "student", "user")]) == {"dc"}  # not built yet
    assert account_machines(SimpleNamespace(id=rid, provisioner_output="{oops"), [("x", "y", "user")]) == {"x"}
    # Odd output never raises and never widens: users not a list, a substring, a domain not a string.
    odd = rng(vm("dc", domain_setup={"domain": "a.local", "users": 5}), ws1)
    assert account_machines(odd, [("dc", "student", "user")]) == {"dc"}
    odd = rng(vm("dc", domain_setup={"domain": "a.local", "users": "student"}), ws1)
    assert account_machines(odd, [("dc", "stud", "user")]) == {"dc"}
    odd = rng(vm("dc", domain_setup={"domain": ["a.local"], "users": ["student"]}), ws1)
    assert account_machines(odd, [("dc", "student", "user")]) == {"dc"}
