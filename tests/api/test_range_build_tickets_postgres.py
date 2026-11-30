# Author: Marc-Andre Blanke
# Created: 2026-11-30T20:30:00Z
"""Issue #610 on PostgreSQL: every API process runs the periodic pass, so two passes can
reach the same failed deployment at the same moment. SQLite serialises writers, so a race
there proves nothing; these run only with TEST_POSTGRES_ADMIN_URL (``postgres_engine``).

The first pass holds the tenant's ticket lock, after its insert and before its commit, longer
than the second takes to arrive: without the lock both would open a ticket. A user filing a
ticket in the same tenant meanwhile takes the same locks in the same order (queue, then
numbering), so neither side deadlocks."""

from __future__ import annotations

import json
import threading
import time
import uuid

import pytest
from app import range_build_tickets as rbt
from app.models import Range, RangeState, Template, Tenant
from app.models_tickets import Ticket
from app.range_ops import RangeOperation
from app.routers import tickets as tk
from sqlalchemy.orm import Session

pytestmark = pytest.mark.slow

HOLD = 1.5  # seconds the first pass holds its ticket before committing


@pytest.fixture
def world(postgres_engine):
    eng = postgres_engine
    tenant, tmpl, rng, op = (uuid.uuid4() for _ in range(4))
    with Session(eng) as db:
        db.add(Tenant(id=tenant, name="T", slug=f"t-{tenant.hex[:6]}"))
        db.flush()
        db.add(Template(id=tmpl, name="ad-lab", yaml="name: ad-lab\n", tenant_id=tenant))
        db.flush()
        db.add(
            Range(
                id=rng,
                name="AD Range",
                template_id=tmpl,
                tenant_id=tenant,
                state=RangeState.failed,
                error_message="1 role or domain-join failure(s): VM r-dc01: role ad-ds failed (exit 1)",
                provisioner_output=json.dumps({"vms": [{"name": "r-dc01", "vm_id": "vm-1"}]}),
            )
        )
        db.flush()
        db.add(
            RangeOperation(
                id=op,
                tenant_id=tenant,
                range_id=rng,
                action="provision",
                generation=1,
                request_hash="x",
                status="failed",
            )
        )
        db.commit()
    return {"engine": eng, "tenant": tenant, "range": rng, "op": op}


def test_two_passes_open_one_ticket_for_one_deployment(world, monkeypatch):
    real_log = rbt._log
    first_in = threading.Event()

    def slow_log(db, t, field, new):
        real_log(db, t, field, new)
        if field == rbt.SEEN_FIELD and not first_in.is_set():
            first_in.set()
            time.sleep(HOLD)  # the second pass arrives while this one holds the ticket lock

    monkeypatch.setattr(rbt, "_log", slow_log)
    errors: list[BaseException] = []

    def one_pass(wait: bool) -> None:
        try:
            if wait:
                first_in.wait(10)
            with Session(world["engine"]) as db:
                rng = db.get(Range, world["range"])
                op = db.get(RangeOperation, world["op"])
                rbt.failed(db, rng, op)
                db.commit()
        except BaseException as exc:  # noqa: BLE001 — surfaced below
            errors.append(exc)

    threads = [threading.Thread(target=one_pass, args=(w,)) for w in (False, True)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(30)
    assert not errors, errors
    with Session(world["engine"]) as db:
        assert db.query(Ticket).filter(Ticket.range_id == world["range"]).count() == 1


def test_a_user_filing_a_ticket_meanwhile_does_not_deadlock(world, monkeypatch):
    """The pass and ``POST /tickets`` take the queue lock, then the numbering lock."""
    real_log = rbt._log
    first_in = threading.Event()

    def slow_log(db, t, field, new):
        real_log(db, t, field, new)
        if field == rbt.SEEN_FIELD and not first_in.is_set():
            first_in.set()
            time.sleep(HOLD)

    monkeypatch.setattr(rbt, "_log", slow_log)
    errors: list[BaseException] = []

    def the_pass() -> None:
        try:
            with Session(world["engine"]) as db:
                rbt.failed(db, db.get(Range, world["range"]), db.get(RangeOperation, world["op"]))
                db.commit()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    def a_user() -> None:
        try:
            first_in.wait(10)
            with Session(world["engine"]) as db:  # what create_ticket does before its insert
                queue = tk.default_queue_for(db, world["tenant"])
                tk._tenant_lock(db, f"tickets:{world['tenant']}")
                db.add(
                    Ticket(
                        tenant_id=world["tenant"],
                        number=tk._allocate_number(db, world["tenant"]),
                        board_order=1.0,
                        subject="My lab is slow",
                        reporter_id=uuid.uuid4(),
                        queue_id=queue.id,
                        range_id=world["range"],
                    )
                )
                db.commit()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=the_pass), threading.Thread(target=a_user)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(30)
    assert not errors, errors
    with Session(world["engine"]) as db:
        numbers = sorted(n for (n,) in db.query(Ticket.number).filter(Ticket.tenant_id == world["tenant"]))
        assert numbers == [1, 2]
