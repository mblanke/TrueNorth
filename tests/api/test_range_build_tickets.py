# Author: Marc-Andre Blanke
# Created: 2026-11-30T18:00:00Z
"""Issue #610: a failed range build opens one helpdesk ticket in the range's tenant.

* the ticket: incident, category ``range``, linked to the range, reported by the system
  identity (and recorded so in its activity), subject naming the range and the first
  failure, body with every error per VM, the timings, the deployment id and the range's
  link; no password (the range's own credentials are masked);
* one ticket per deployment (the range operation the build ran under): seen again with a
  new failure, a comment; seen again unchanged, nothing;
* a later successful build comments once on the newest open failure ticket (not closed);
* a clean build opens nothing; nor does a failed destroy;
* priority high when a class session is booked on the range, else medium;
* tenancy: the ticket, its queue and its notifications are the range's tenant's only;
* it opens when nobody reads the range (``sweep``, the API's periodic pass) and when the
  range fails after the build settled (a later readiness check, worker/setup_reconcile.py).
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from _shared import act_as, real_tenant, real_user
from app import range_build_tickets as rbt
from app.models import Range, RangeState, Template, UserRole
from app.models_tickets import SupportQueue, Ticket, TicketActivity, TicketComment
from app.notifications.models import UserNotification
from app.range_credentials.models import RangeCredential
from app.scheduler.models import EventState, ScheduledEvent

TEMPLATE_YAML = """
name: ad-lab
network:
  vlans:
    - {id: 100, name: lan, cidr: 10.80.0.0/24}
nodes:
  - {id: dc01, name: DC, os: windows-server-2022, vlan: lan, ip: 10.80.0.10}
  - {id: ws01, name: WS, os: windows-11, vlan: lan, ip: 10.80.0.20}
"""
SECRET = "Pa55-w0rd-not-for-tickets"
ROLE_ERROR = "VM r-dc01: role ad-ds failed (Install-ADDSForest Failure (exit 1))"
JOIN_ERROR = "VM r-ws01: domain join of range.local skipped: domain controller r-dc01 is not ready"
FAILED_OUTPUT = {
    "provider": "vsphere_api",
    "vms": [
        {
            "name": "r-dc01",
            "vm_id": "vm-1",
            "roles": {"ad-ds": {"status": "failed", "detail": "Install-ADDSForest Failure (exit 1)"}},
        },
        {
            "name": "r-ws01",
            "vm_id": "vm-2",
            "ad_join": {
                "status": "skipped",
                "domain": "range.local",
                "detail": "domain controller r-dc01 is not ready",
            },
        },
    ],
    "networks": [],
    "timings": {"total_seconds": 1834.2, "phases": {"prepare": 12.0, "vms": 610.5, "roles": 1200.1}},
}
GOOD_OUTPUT = {
    "provider": "vsphere_api",
    "vms": [{"name": "r-dc01", "vm_id": "vm-1", "roles": {"ad-ds": {"status": "ok", "detail": "promoted"}}}],
    "networks": [],
    "timings": {"total_seconds": 900.0},
}


@pytest.fixture
def world(db_session):
    a, b = real_tenant(db_session, "tick-a"), real_tenant(db_session, "tick-b")
    w = {"a": a, "b": b}
    w["instructor"] = real_user(db_session, UserRole.instructor, a.id)
    w["range_ops"] = real_user(db_session, UserRole.range_ops, a.id)
    w["student"] = real_user(db_session, UserRole.student, a.id)
    w["foreign"] = real_user(db_session, UserRole.instructor, b.id)
    # Tenant b already has a default queue: the ticket must never land in it.
    db_session.add(SupportQueue(tenant_id=b.id, name="B support", slug="support", is_default=True))
    db_session.commit()
    return w


def _range(client, db, world, tmpl: Template | None = None) -> Range:
    if tmpl is None:
        tmpl = Template(id=uuid.uuid4(), name="ad-lab", version="2.0", yaml=TEMPLATE_YAML, tenant_id=world["a"].id)
        db.add(tmpl)
        db.flush()
    act_as(world["instructor"])
    resp = client.post("/ranges", json={"name": "AD Range", "template_id": str(tmpl.id)})
    assert resp.status_code == 201, resp.text
    return db.get(Range, uuid.UUID(resp.json()["id"]))


def _provision(client, rng) -> str:
    resp = client.post(f"/ranges/{rng.id}/provision")
    assert resp.status_code == 202, resp.text
    return resp.headers["Operation-Id"]


def _worker_reports(db, rng, state: str, output: dict | None = None, error: str | None = None) -> None:
    rng = db.get(Range, rng.id)
    rng.state, rng.error_message = RangeState(state), error
    if output is not None:
        rng.provisioner_output = json.dumps(output)
    db.commit()


def _pass(client, db_session, rng) -> None:
    """Someone reads the range's operations (range_ops.reconcile settles them, and opens no
    ticket), then the API's periodic pass runs."""
    resp = client.get(f"/ranges/{rng.id}/operations")
    assert resp.status_code == 200, resp.text
    rbt.sweep(db_session)


def _tickets(db, rng) -> list[Ticket]:
    db.expire_all()
    return db.query(Ticket).filter(Ticket.range_id == rng.id).all()


def _failed_build(client, db, world, error: str = f"2 role or domain-join failure(s): {ROLE_ERROR}; {JOIN_ERROR}"):
    rng = _range(client, db, world)
    op_id = _provision(client, rng)
    _worker_reports(db, rng, "failed", FAILED_OUTPUT, error)
    return rng, op_id


def test_a_failed_role_build_opens_one_ticket_linked_to_the_range(client, db_session, world):
    rng, op_id = _failed_build(client, db_session, world)
    _pass(client, db_session, rng)
    [t] = _tickets(db_session, rng)
    assert t.tenant_id == world["a"].id and t.range_id == rng.id
    assert (t.type, t.category, t.status, t.priority) == ("incident", "range", "open", "medium")
    assert t.reporter_id == rbt.SYSTEM_ACTOR
    assert "AD Range" in t.subject and "role ad-ds failed" in t.subject
    for part in (
        op_id,
        f"/ranges/{rng.id}",
        "ad-lab",
        "r-dc01",
        "r-ws01",
        "role ad-ds failed",
        "domain join of range.local skipped",
        "1834",
        "roles",
    ):
        assert part in t.description, part
    acts = db_session.query(TicketActivity).filter(TicketActivity.ticket_id == t.id).all()
    assert acts and all(a.actor_id == rbt.SYSTEM_ACTOR for a in acts)
    assert any(a.field == "created" for a in acts)
    # The range stays failed with its VMs on record: nothing here rolls it back.
    db_session.expire_all()
    rng = db_session.get(Range, rng.id)
    assert rng.state == RangeState.failed and "vm-1" in rng.provisioner_output
    # Staff of the range's tenant hear of it; nobody in another tenant does.
    told = {n.user_id for n in db_session.query(UserNotification).all()}
    assert uuid.UUID(world["range_ops"].id) in told
    assert uuid.UUID(world["foreign"].id) not in told and uuid.UUID(world["student"].id) not in told


def test_the_same_deployment_seen_again_comments_instead_of_opening_another(client, db_session, world):
    rng, _ = _failed_build(client, db_session, world)
    _pass(client, db_session, rng)
    rbt.sweep(db_session)
    rbt.sweep(db_session)
    [t] = _tickets(db_session, rng)
    assert db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).count() == 0
    # The same deployment fails again with something new (a later readiness check).
    _worker_reports(db_session, rng, "failed", FAILED_OUTPUT, "1 VM(s) built but not ready: VM r-ws01: no address")
    rbt.sweep(db_session)
    rbt.sweep(db_session)
    [t] = _tickets(db_session, rng)
    [c] = db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).all()
    assert c.author_id == rbt.SYSTEM_ACTOR and "not ready" in c.body and not c.is_internal


def test_a_later_successful_build_comments_once_on_the_open_failure_ticket(client, db_session, world):
    """A failed build with no VM on record can be built again in place (one with VMs is
    destroyed first, which ends the range: its rebuild is another range)."""
    rng = _range(client, db_session, world)
    _provision(client, rng)
    _worker_reports(
        db_session,
        rng,
        "failed",
        {"provider": "vsphere_api", "vms": [], "networks": []},
        "Build incomplete (0 VM(s) built): VM r-dc01: Cannot create clone: datastore is full",
    )
    _pass(client, db_session, rng)
    op2 = _provision(client, rng)
    _worker_reports(db_session, rng, "ready", GOOD_OUTPUT)
    _pass(client, db_session, rng)
    rbt.sweep(db_session)
    _pass(client, db_session, rng)
    [t] = _tickets(db_session, rng)
    comments = db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).all()
    assert len(comments) == 1 and op2 in comments[0].body and "succeeded" in comments[0].body
    assert t.status == "open", "a successful rebuild does not close the ticket"


def test_a_clean_build_opens_no_ticket(client, db_session, world):
    rng = _range(client, db_session, world)
    _provision(client, rng)
    _worker_reports(db_session, rng, "ready", GOOD_OUTPUT)
    _pass(client, db_session, rng)
    rbt.sweep(db_session)
    assert _tickets(db_session, rng) == []


def test_a_booked_class_session_makes_it_high_priority(client, db_session, world):
    rng = _range(client, db_session, world)
    now = datetime.now(UTC)
    db_session.add(
        ScheduledEvent(
            name="Class",
            tenant_id=world["a"].id,
            range_id=rng.id,
            state=EventState.scheduled,
            start_time=now + timedelta(hours=2),
            end_time=now + timedelta(hours=5),
        )
    )
    db_session.commit()
    _provision(client, rng)
    _worker_reports(db_session, rng, "failed", FAILED_OUTPUT, ROLE_ERROR)
    _pass(client, db_session, rng)
    [t] = _tickets(db_session, rng)
    assert t.priority == "high"


def test_the_ticket_is_in_the_ranges_tenant_only(client, db_session, world):
    rng, _ = _failed_build(client, db_session, world)
    rbt.sweep(db_session)  # nobody read the range: the periodic pass opens it
    [t] = _tickets(db_session, rng)
    queue = db_session.get(SupportQueue, t.queue_id)
    assert queue.tenant_id == world["a"].id
    act_as(world["foreign"])
    assert client.get("/tickets").json() == []
    assert client.get(f"/tickets/{t.id}").status_code == 404
    act_as(world["range_ops"])
    assert [x["id"] for x in client.get("/tickets").json()] == [str(t.id)]
    assert client.get(f"/tickets/{t.id}").json()["reporter_name"] == rbt.SYSTEM_NAME
    acts = client.get(f"/tickets/{t.id}/activity").json()
    assert acts and {a["actor_name"] for a in acts} == {rbt.SYSTEM_NAME}


def test_a_range_that_fails_after_its_build_settled_ready_gets_a_ticket(client, db_session, world):
    rng = _range(client, db_session, world)
    _provision(client, rng)
    _worker_reports(db_session, rng, "ready", GOOD_OUTPUT)
    _pass(client, db_session, rng)
    _worker_reports(db_session, rng, "failed", GOOD_OUTPUT, "1 VM(s) built but not ready: VM r-dc01: no address")
    rbt.sweep(db_session)
    [t] = _tickets(db_session, rng)
    assert "not ready" in t.subject


def test_a_failed_destroy_opens_no_build_ticket(client, db_session, world):
    rng = _range(client, db_session, world)
    _provision(client, rng)
    _worker_reports(db_session, rng, "ready", GOOD_OUTPUT)
    _pass(client, db_session, rng)
    assert client.post(f"/ranges/{rng.id}/destroy").status_code == 202
    _worker_reports(db_session, rng, "failed", None, "destroy timed out")
    _pass(client, db_session, rng)
    rbt.sweep(db_session)
    assert _tickets(db_session, rng) == []


def test_the_ticket_never_carries_a_range_password(client, db_session, world):
    rng = _range(client, db_session, world)
    _provision(client, rng)  # its credentials are synced here; this one is added after
    cred = RangeCredential(tenant_id=world["a"].id, range_id=rng.id, machine="dc01", username="tn-ticket-test")
    cred.password = SECRET
    db_session.add(cred)
    db_session.commit()
    leaky = {
        **FAILED_OUTPUT,
        "vms": [
            {
                **FAILED_OUTPUT["vms"][0],
                "roles": {"ad-ds": {"status": "failed", "detail": f"logon as Administrator/{SECRET} refused"}},
            }
        ],
    }
    _worker_reports(db_session, rng, "failed", leaky, f"VM r-dc01: role ad-ds failed (password {SECRET})")
    _pass(client, db_session, rng)
    [t] = _tickets(db_session, rng)
    assert SECRET not in t.description and SECRET not in t.subject


def test_a_rebuild_on_a_new_range_of_the_same_name_and_template_comments_on_the_old_ticket(client, db_session, world):
    """A failed build that kept its VMs is destroyed, which ends that range row; a class seat
    (or a person) builds it again as a new range with the same name and template."""
    rng, _ = _failed_build(client, db_session, world)
    _pass(client, db_session, rng)
    [t] = _tickets(db_session, rng)
    assert client.post(f"/ranges/{rng.id}/destroy").status_code == 202
    _worker_reports(db_session, rng, "destroyed")
    _pass(client, db_session, rng)
    again = _range(client, db_session, world, tmpl=db_session.get(Range, rng.id).template)
    op2 = _provision(client, again)
    _worker_reports(db_session, again, "ready", GOOD_OUTPUT)
    _pass(client, db_session, again)
    _pass(client, db_session, again)
    [c] = db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).all()
    assert op2 in c.body and str(again.id) in c.body
    assert _tickets(db_session, again) == []
    # Another range of the same template but another name is not "the range".
    other = _range(client, db_session, world, tmpl=db_session.get(Range, rng.id).template)
    db_session.get(Range, other.id).name = "Another Range"
    db_session.commit()
    _provision(client, other)
    _worker_reports(db_session, other, "ready", GOOD_OUTPUT)
    _pass(client, db_session, other)
    assert db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).count() == 1


def test_a_read_alone_opens_no_ticket(client, db_session, world):
    """Tickets are opened by the periodic pass only, never inside a request (lock order)."""
    rng, _ = _failed_build(client, db_session, world)
    assert client.get(f"/ranges/{rng.id}/operations").status_code == 200
    assert _tickets(db_session, rng) == []


def test_a_closed_ticket_gets_no_comment_when_the_deployment_is_seen_again(client, db_session, world):
    rng, _ = _failed_build(client, db_session, world)
    _pass(client, db_session, rng)
    [t] = _tickets(db_session, rng)
    t.status = "closed"
    db_session.commit()
    _worker_reports(db_session, rng, "failed", FAILED_OUTPUT, "1 VM(s) built but not ready: VM r-ws01: no address")
    rbt.sweep(db_session)
    assert db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).count() == 0
    assert len(_tickets(db_session, rng)) == 1


def test_more_failed_ranges_than_a_page_all_get_a_ticket(client, db_session, world):
    """The pass pages through every failed range of its window, not just the newest page."""
    failed = []
    for i in range(5):
        rng, _ = _failed_build(client, db_session, world)
        db_session.get(Range, rng.id).name = f"AD Range {i}"
        failed.append(rng)
    db_session.commit()
    rbt.sweep(db_session, limit=2)
    assert all(len(_tickets(db_session, rng)) == 1 for rng in failed)


def test_an_older_ready_sibling_of_the_same_name_is_not_a_later_build(client, db_session, world):
    """Two ranges named alike from one template: the one built and ready before the other
    failed does not tell the failure ticket "a later build succeeded"."""
    from app.range_ops import RangeOperation

    sibling = _range(client, db_session, world)
    tmpl = db_session.get(Range, sibling.id).template
    sib_op = _provision(client, sibling)
    _worker_reports(db_session, sibling, "ready", GOOD_OUTPUT)
    db_session.get(RangeOperation, uuid.UUID(sib_op)).created_at = datetime.now(UTC) - timedelta(hours=1)
    db_session.commit()
    rng = _range(client, db_session, world, tmpl=tmpl)
    _provision(client, rng)
    _worker_reports(db_session, rng, "failed", FAILED_OUTPUT, ROLE_ERROR)
    _pass(client, db_session, rng)
    _pass(client, db_session, sibling)
    [t] = _tickets(db_session, rng)
    assert db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).count() == 0


def _class_range(db, world, rng, *, booked: bool) -> None:
    from app.classes.models import Class, ClassRange, ClassSession
    from app.models import Course

    course = Course(id=uuid.uuid4(), name="AD course", tenant_id=world["a"].id)
    db.add(course)
    db.flush()
    today = datetime.now(UTC).date()
    cls = Class(
        tenant_id=world["a"].id,
        name="Class",
        course_id=course.id,
        start_date=today,
        end_date=today + timedelta(days=5),
        lead_instructor_id=uuid.UUID(world["instructor"].id),
    )
    db.add(cls)
    db.flush()
    db.add(
        ClassRange(
            tenant_id=world["a"].id,
            class_id=cls.id,
            template_id=rng.template_id,
            kind="shared",
            seat_key="shared",
            range_id=rng.id,
        )
    )
    if booked:
        now = datetime.now(UTC)
        evt = ScheduledEvent(
            name="Session",
            tenant_id=world["a"].id,
            state=EventState.scheduled,
            start_time=now + timedelta(days=1),
            end_time=now + timedelta(days=1, hours=3),
        )
        db.add(evt)
        db.flush()
        db.add(ClassSession(class_id=cls.id, event_id=evt.id, tenant_id=world["a"].id, range_mode="collective"))
    db.commit()


@pytest.mark.parametrize("booked, priority", [(True, "high"), (False, "medium")])
def test_a_class_range_is_high_priority_only_with_a_session_booked(client, db_session, world, booked, priority):
    rng = _range(client, db_session, world)
    _class_range(db_session, world, rng, booked=booked)
    _provision(client, rng)
    _worker_reports(db_session, rng, "failed", FAILED_OUTPUT, ROLE_ERROR)
    _pass(client, db_session, rng)
    [t] = _tickets(db_session, rng)
    assert t.priority == priority
