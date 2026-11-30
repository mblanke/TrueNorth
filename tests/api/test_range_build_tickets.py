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


def _range(client, db, world) -> Range:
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


def _settle(client, rng) -> None:
    """Anyone reading the range's operations settles them (range_ops.reconcile)."""
    resp = client.get(f"/ranges/{rng.id}/operations")
    assert resp.status_code == 200, resp.text


def _tickets(db, rng) -> list[Ticket]:
    db.expire_all()
    return db.query(Ticket).filter(Ticket.range_id == rng.id).all()


def _failed_build(client, db, world, error: str = f"1 role or domain-join failure(s): {ROLE_ERROR}"):
    rng = _range(client, db, world)
    op_id = _provision(client, rng)
    _worker_reports(db, rng, "failed", FAILED_OUTPUT, error)
    return rng, op_id


def test_a_failed_role_build_opens_one_ticket_linked_to_the_range(client, db_session, world):
    rng, op_id = _failed_build(client, db_session, world)
    _settle(client, rng)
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
    _settle(client, rng)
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
    _settle(client, rng)
    op2 = _provision(client, rng)
    _worker_reports(db_session, rng, "ready", GOOD_OUTPUT)
    _settle(client, rng)
    rbt.sweep(db_session)
    _settle(client, rng)
    [t] = _tickets(db_session, rng)
    comments = db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).all()
    assert len(comments) == 1 and op2 in comments[0].body and "succeeded" in comments[0].body
    assert t.status == "open", "a successful rebuild does not close the ticket"


def test_a_clean_build_opens_no_ticket(client, db_session, world):
    rng = _range(client, db_session, world)
    _provision(client, rng)
    _worker_reports(db_session, rng, "ready", GOOD_OUTPUT)
    _settle(client, rng)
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
    _settle(client, rng)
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
    _settle(client, rng)
    _worker_reports(db_session, rng, "failed", GOOD_OUTPUT, "1 VM(s) built but not ready: VM r-dc01: no address")
    rbt.sweep(db_session)
    [t] = _tickets(db_session, rng)
    assert "not ready" in t.subject


def test_a_failed_destroy_opens_no_build_ticket(client, db_session, world):
    rng = _range(client, db_session, world)
    _provision(client, rng)
    _worker_reports(db_session, rng, "ready", GOOD_OUTPUT)
    _settle(client, rng)
    assert client.post(f"/ranges/{rng.id}/destroy").status_code == 202
    _worker_reports(db_session, rng, "failed", None, "destroy timed out")
    _settle(client, rng)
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
    _settle(client, rng)
    [t] = _tickets(db_session, rng)
    assert SECRET not in t.description and SECRET not in t.subject
