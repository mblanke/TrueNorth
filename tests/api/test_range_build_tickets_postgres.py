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
from app.auth import CurrentUser
from app.models import Range, RangeState, Template, Tenant, User, UserRole
from app.models_tickets import Ticket
from app.range_ops import RangeOperation
from app.routers import tickets as tk
from fastapi import BackgroundTasks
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
        uid = uuid.uuid4()
        db.add(
            User(
                id=uid,
                email="ops@corp.test",
                display_name="Ops",
                role=UserRole.range_ops,
                tenant_id=tenant,
                keycloak_id=f"kc-{uid.hex[:8]}",
            )
        )
        db.commit()
    user = CurrentUser(
        id=str(uid),
        email="ops@corp.test",
        display_name="Ops",
        role=UserRole.range_ops,
        tenant_id=str(tenant),
        keycloak_id=f"kc-{uid.hex[:8]}",
    )
    return {"engine": eng, "tenant": tenant, "range": rng, "op": op, "user": user}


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


def _real_user_ticket(world) -> None:
    """``POST /tickets`` as the router runs it (the real create_ticket), filed on the range."""
    with Session(world["engine"]) as db:
        tk.create_ticket(
            body=tk.TicketIn(subject="My lab is slow", range_id=world["range"]),
            background=BackgroundTasks(),
            db=db,
            user=world["user"],
        )


def _the_pass(world) -> None:
    with Session(world["engine"]) as db:
        rbt.failed(db, db.get(Range, world["range"]), db.get(RangeOperation, world["op"]))
        db.commit()


@pytest.mark.parametrize("first", ["pass", "user"])
def test_a_user_filing_a_ticket_meanwhile_neither_deadlocks_nor_duplicates(world, monkeypatch, first):
    """Both orders: the pass holds its locks while the real create_ticket arrives, and the other
    way round. Both take the queue lock, then the numbering lock; the insert's foreign key on
    the range needs no lock either one holds."""
    real_lock = tk._tenant_lock
    holding = threading.Event()

    def slow_lock(db, key):
        real_lock(db, key)
        if key.startswith("queue:") and threading.current_thread().name == first and not holding.is_set():
            holding.set()
            # Between its two locks: the other side arrives now. Taken in another order, the
            # two would each hold one lock and wait for the other's (checked: it deadlocks).
            time.sleep(HOLD)

    monkeypatch.setattr(tk, "_tenant_lock", slow_lock)
    errors: list[BaseException] = []

    def run(name, fn):
        try:
            if name != first:
                holding.wait(10)
            fn(world)
        except BaseException as exc:  # noqa: BLE001 — surfaced below
            errors.append(exc)

    threads = [
        threading.Thread(target=run, args=("pass", _the_pass), name="pass"),
        threading.Thread(target=run, args=("user", _real_user_ticket), name="user"),
    ]
    for th in threads:
        th.start()
    for th in threads:
        th.join(30)
    assert not any(th.is_alive() for th in threads), "deadlocked"
    assert not errors, errors
    with Session(world["engine"]) as db:
        numbers = sorted(n for (n,) in db.query(Ticket.number).filter(Ticket.tenant_id == world["tenant"]))
        assert numbers == [1, 2]
