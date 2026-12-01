# Author: Marc-Andre Blanke
# Created: 2026-11-30T21:30:00Z
"""Issue #610, owner decision 2026-11-30: a Student's lab whose build fails is still torn down
(capacity freed, the Student can retry), and it also opens a helpdesk ticket: in the lab's
tenant, linked to the lab's range and session, errors per VM, no secrets, one per build."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import test_lab_sessions as labs
from app import range_build_tickets as rbt
from app.lab_sessions import service
from app.models import Range, RangeState
from app.models_tickets import Ticket, TicketComment
from test_lab_sessions import act, launch, student, until

lab, worker = labs.lab, labs.worker  # its fixtures, used here by name

ERROR = "1 role or domain-join failure(s): VM lab-dc01: role ad-ds failed (Install-ADDSForest Failure (exit 1))"


def _failed_lab(db, worker, rid):
    s = student(db)
    worker.hold = True
    session, _ = launch(db, s, rid)
    worker.fail_provision.add(str(session.range_id))
    worker.run()
    db.get(Range, session.range_id).error_message = ERROR
    db.commit()
    act(db, service.advance, session)
    return session


def test_a_failed_lab_build_is_torn_down_and_opens_one_ticket(lab, db_session, worker):
    _, rid, _ = lab
    session = _failed_lab(db_session, worker, rid)
    assert session.state == "cleaning" and "could not be built" in session.error
    worker.run()
    until(db_session, session, "destroyed")  # torn down as before: nothing kept
    assert db_session.get(Range, session.range_id).state == RangeState.destroyed
    rbt.sweep(db_session)
    rbt.sweep(db_session)
    db_session.expire_all()
    [t] = db_session.query(Ticket).filter(Ticket.range_id == session.range_id).all()
    assert t.tenant_id == session.tenant_id and t.reporter_id == rbt.SYSTEM_ACTOR
    assert (t.type, t.category, t.priority) == ("incident", "range", "medium")
    assert "Student lab failed to start" in t.subject and "role ad-ds failed" in t.subject
    for part in (
        f"/labs/{session.id}",
        f"/ranges/{session.range_id}",
        "lab-dc01",
        f"lab:{session.id}",
        "torn down",
    ):
        assert part in t.description, part
    assert db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).count() == 0


def test_the_students_retry_is_a_new_build_with_its_own_ticket(lab, db_session, worker):
    _, rid, _ = lab
    first = _failed_lab(db_session, worker, rid)
    worker.run()
    until(db_session, first, "destroyed")
    rbt.sweep(db_session)
    second = _failed_lab(db_session, worker, rid)
    assert second.range_id != first.range_id
    rbt.sweep(db_session)
    db_session.expire_all()
    ranges = {t.range_id for t in db_session.query(Ticket).all()}
    assert ranges == {first.range_id, second.range_id}


def test_a_lab_that_built_opens_no_ticket(lab, db_session, worker):
    _, rid, _ = lab
    session, _ = launch(db_session, student(db_session), rid)
    until(db_session, session, "ready")
    rbt.sweep(db_session)
    assert db_session.query(Ticket).filter(Ticket.range_id == session.range_id).count() == 0
    assert uuid.UUID(str(session.range_id))  # the lab's range exists


def test_a_lab_whose_health_checks_never_pass_gets_a_ticket_keyed_on_its_session(lab, db_session, worker):
    """Built, but its services never answered before the timeout: no build error on the range,
    only the lab's own reason and its failing checks."""
    _, rid, _ = lab
    worker.reachable = False
    session, _ = launch(db_session, student(db_session), rid)
    act(db_session, service.advance, session)
    session.provisioning_at = datetime.now(UTC) - timedelta(hours=2)
    db_session.flush()
    act(db_session, service.advance, session)
    assert "not ready within" in session.error
    rbt.sweep(db_session)
    db_session.expire_all()
    [t] = db_session.query(Ticket).filter(Ticket.range_id == session.range_id).all()
    assert "not ready within" in t.subject
    assert f"lab:{session.id}" in t.description and "check failing (fake network)" in t.description


def test_a_failed_teardown_is_not_reported_as_the_build_failing_again(lab, db_session, worker):
    _, rid, _ = lab
    worker.fail_destroy = True
    session = _failed_lab(db_session, worker, rid)
    rbt.sweep(db_session)
    worker.run()  # the teardown fails: the range is failed again, with the destroy's error
    rng = db_session.get(Range, session.range_id)
    rng.error_message = "destroy timed out"
    db_session.commit()
    rbt.sweep(db_session)
    rbt.sweep(db_session)
    db_session.expire_all()
    [t] = db_session.query(Ticket).filter(Ticket.range_id == session.range_id).all()
    assert "role ad-ds failed" in t.description and "destroy timed out" not in t.description
    assert db_session.query(TicketComment).filter(TicketComment.ticket_id == t.id).count() == 0
