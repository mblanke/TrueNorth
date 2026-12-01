# Author: Marc-Andre Blanke
# Created: 2026-11-30T18:00:00Z
"""A failed range build opens a helpdesk ticket (issue #610, owner decision 2026-11-30).

The worker records a build that failed (a role, a domain join, a VM not ready, an accepted
template password, a VM that did not clone: worker/range_alloc.build_outcome) as ``failed``
with its VMs kept. Nobody was told. Here the API, which owns tickets, opens one.

**Seam.** The API side, not the worker: the worker cannot import the API (ADR 0003), and
ticket numbering, the default queue, the activity history and staff notifications live
here. One caller, ``sweep``, the API's periodic range-operation pass
(``range_ops.service._redispatch_once``, every RANGE_OP_REDISPATCH_SECONDS, 30 s by default;
0 turns the pass, and so these tickets, off). Not ``range_ops.reconcile``: that runs inside
requests, some holding the range's row lock (``accept``), and a ticket insert under the
tenant's ticket lock waits on that row (its foreign key) while a user filing a ticket holds
the lock: a deadlock. The pass holds no range lock, and takes the queue lock before the
ticket lock, as ``POST /tickets`` does. It also sees a build nobody looked at, and a range
that failed after its build settled ``ready`` (a later readiness check,
worker/setup_reconcile.py).

**One ticket per deployment.** A deployment is the provision ``RangeOperation`` the build ran
under (the certification record's ``deployment_id``); a rebuild is a new one. The ticket is
found again by an activity row (``field = range_build_failed``, ``new_value`` = the
deployment id): activity is append-only and no endpoint edits it, unlike the description or
labels. Seen again with a different failure (``range_build_seen``: a digest of it, not listed
by the API), an open ticket gets a comment; seen again unchanged, nothing.

**A later successful build** comments once on the newest open failure ticket of "the range":
the same range row, or a range of the same tenant with the same name and template. A range
whose failed build kept its VMs must be destroyed, which ends that row; its rebuild (a class
seat built again, a range created again under its name) is a new row. The ticket stays open
(staff close it).

**Who.** Reported by the system identity (range_credentials.service.SYSTEM_ACTOR, not a user
row); its activity and comments carry that id. Staff of the range's tenant get the bell.

**Tenancy.** Everything is read and written in the range's tenant (``rng.tenant_id``): the
queue, the earlier ticket, the class booking, the credentials masked out of the body.

**No secrets.** The worker redacts its errors where it makes them; the range's own passwords
are masked again here (range_credentials.accounts._mask) before anything is written.

**Failure.** A ticket that cannot be written never fails the pass: a savepoint, a log line
with the error's type, and the next pass tries again.

**Student labs** (owner decision 2026-11-30): a lab session that fails before it is ready (its
build failed, it was not ready in time, its health checks never passed, its reset point could
not be taken) is still torn down by lab_sessions (capacity is freed, the Student can retry),
and it also gets one ticket, keyed on the lab session (``lab:<session id>``), written once from
the session's own error: its teardown is never reported as the build failing again. Found from
the lab sessions that ended ``failed`` (``_sweep_labs``). No "later build" comment: the
Student's next lab is a new session.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import Range, RangeState
from .models_tickets import Ticket, TicketActivity, TicketComment
from .range_credentials.service import SYSTEM_ACTOR

logger = logging.getLogger("truenorth.range_build_tickets")

FAILED_FIELD = "range_build_failed"  # new_value: the failed deployment's id
SEEN_FIELD = "range_build_seen"  # new_value: a digest of the failure last written to the ticket
SUCCEEDED_FIELD = "range_build_succeeded"  # new_value: the later deployment that succeeded
SYSTEM_NAME = "TrueNorth (automatic)"
CLOSED = ("resolved", "closed")
SWEEP_WINDOW = timedelta(hours=24)  # ranges whose state changed this recently are looked at
SWEEP_LIMIT = 200
# A range written this close to its ticket's last look is looked at again: its updated_at is the
# writer's transaction start (whole seconds on SQLite), which can precede a look it raced.
SEEN_MARGIN = timedelta(seconds=60)
MAX_ERROR_LINES = 60


# ── The periodic pass ────────────────────────────────────────────────────────
def sweep(db: Session, *, now: datetime | None = None, limit: int = SWEEP_LIMIT) -> int:
    """Open or update the ticket of every range ``failed`` within ``SWEEP_WINDOW`` whose newest
    operation is a provision; then comment on open failure tickets whose range was since built
    ``ready``. Commits after each range. Returns how many ranges it acted on."""
    since = (now or datetime.now(UTC)) - SWEEP_WINDOW
    acted = 0
    failed_ids = [
        rid
        for (rid,) in db.query(Range.id)
        .filter(
            Range.state == RangeState.failed,
            Range.updated_at >= since,
            Range.tenant_id.isnot(None),
            Range.deleted_at.is_(None),
        )
        .order_by(Range.updated_at.desc(), Range.id)
        .all()
    ]
    for start in range(0, len(failed_ids), limit):  # every failed range of the window, a page at a time
        # tenant-safe: a system pass over every tenant; each range's own tenant_id scopes all that follows.
        page = db.query(Range).filter(Range.id.in_(failed_ids[start : start + limit])).all()
        newest = _newest_ops(db, page)
        seen = _last_seen(db, [op.id for op in newest.values()], {r.tenant_id for r in page})
        for rng in page:
            op = newest.get(rng.id)
            if op is None or op.action != "provision" or _abandoned(op):
                continue  # a failed destroy, stop or start is not a build failure; an abandon is a person's call
            last = seen.get(str(op.id))
            if last is not None and rng.updated_at and _aware(last) >= _aware(rng.updated_at) + SEEN_MARGIN:
                continue  # nothing recorded on the range since its ticket was last written
            acted += _guarded(db, rng, op, failed)
            db.commit()
    acted += _sweep_labs(db, since)
    rebuilt = _rebuilt(db, since, limit)
    newest = _newest_ops(db, rebuilt)
    for rng in rebuilt:
        op = newest.get(rng.id)
        if op is not None and op.action == "provision" and op.status != "failed":
            acted += _guarded(db, rng, op, succeeded)
            db.commit()
    return acted


def _sweep_labs(db: Session, since: datetime) -> int:
    """Student labs that failed before they were ever ready (owner decision 2026-11-30): the
    build failed, the lab was not ready in time, or its health checks never passed, or its
    reset point could not be taken. A lab still tears its range down at once (capacity is
    freed and the Student can retry); it also gets one ticket, keyed on the lab session.

    Found from the lab sessions that ended ``failed`` recently (``lab_sessions._fail``; the
    state index narrows it), not from the usage ledger. The ticket is written once, from the
    session's own error (what the build left when the lab gave up): what the teardown does to
    the range afterwards (a destroy that fails) is not this build failing again."""
    from .lab_sessions.models import ENDING, TERMINAL, LabSession

    sessions = (
        db.query(LabSession)
        .filter(
            LabSession.state.in_([*ENDING, *TERMINAL]),  # the lab is over: being torn down, or gone
            LabSession.end_reason == "failed",
            LabSession.ready_at.is_(None),
            LabSession.range_id.isnot(None),
            LabSession.updated_at >= since,
        )
        .order_by(LabSession.updated_at.desc(), LabSession.id)
        .all()
    )
    if not sessions:
        return 0
    tenants = {s.tenant_id for s in sessions}
    done = set(_last_seen(db, [_lab_key(s.id) for s in sessions], tenants)) | _keys_with_ticket(
        db, [_lab_key(s.id) for s in sessions], tenants
    )
    ranges = {
        r.id: r
        # tenant-safe: each lab's own range, checked against the session's tenant below.
        for r in db.query(Range).filter(Range.id.in_([s.range_id for s in sessions if _lab_key(s.id) not in done]))
    }
    acted = 0
    for session in sessions:
        rng = ranges.get(session.range_id)
        if _lab_key(session.id) in done or rng is None or rng.tenant_id != session.tenant_id:
            continue
        acted += _guarded(db, rng, session, lab_failed)
        db.commit()
    return acted


def _keys_with_ticket(db: Session, keys: list[str], tenants: set) -> set[str]:
    if not keys or not tenants:
        return set()
    return {
        v
        for (v,) in db.query(TicketActivity.new_value).filter(
            TicketActivity.tenant_id.in_(tenants),
            TicketActivity.field == FAILED_FIELD,
            TicketActivity.new_value.in_(keys),
        )
    }


def _lab_key(session_id) -> str:
    return f"lab:{session_id}"


def _later(db: Session, rng: Range, op, failed_op, ticket: Ticket) -> bool:
    """``op`` (on ``rng``) is a build after ``failed_op``: on the same range, a higher
    generation; on another row, a range created no earlier than the failed build finished
    (its range entered ``failed`` for that deployment; else the ticket's opening). Not a
    sibling range of the same name created before the failure and still ready."""
    from .usage.models import RangeStateEvent

    if op.range_id == failed_op.range_id:
        return op.generation > failed_op.generation
    q = db.query(func.min(RangeStateEvent.at)).filter(
        RangeStateEvent.range_id == failed_op.range_id,
        RangeStateEvent.tenant_id == failed_op.tenant_id,
        RangeStateEvent.to_state == RangeState.failed.value,
    )
    if failed_op.created_at is not None:
        q = q.filter(RangeStateEvent.at >= failed_op.created_at)
    finished = q.scalar() or failed_op.finished_at or ticket.created_at
    if rng.created_at is None or finished is None:
        return False
    return _aware(rng.created_at) >= _aware(finished).replace(microsecond=0)  # whole seconds on SQLite


def _aware(at: datetime | None) -> datetime | None:
    return at.replace(tzinfo=UTC) if at is not None and at.tzinfo is None else at  # SQLite: naive UTC


def _newest_ops(db: Session, rows: list[Range]) -> dict:
    """Each range's newest operation (highest generation), in one query."""
    from .range_ops import RangeOperation

    if not rows:
        return {}
    ops = (
        db.query(RangeOperation)
        .filter(
            RangeOperation.range_id.in_([r.id for r in rows]),
            RangeOperation.tenant_id.in_({r.tenant_id for r in rows}),
        )
        .order_by(RangeOperation.range_id, RangeOperation.generation)
        .all()
    )
    tenants = {r.id: r.tenant_id for r in rows}
    return {op.range_id: op for op in ops if op.tenant_id == tenants.get(op.range_id)}  # last wins: the newest


def _last_seen(db: Session, keys: list, tenants: set) -> dict[str, datetime]:
    """When the ticket of each failed deployment (by key) was last written (its newest seen row)."""
    if not keys or not tenants:
        return {}
    tickets = dict(
        db.query(TicketActivity.ticket_id, TicketActivity.new_value)
        .filter(
            TicketActivity.tenant_id.in_(tenants),
            TicketActivity.field == FAILED_FIELD,
            TicketActivity.new_value.in_([str(k) for k in keys]),
        )
        .all()
    )
    if not tickets:
        return {}
    rows = (
        db.query(TicketActivity.ticket_id, func.max(TicketActivity.created_at))
        .filter(
            TicketActivity.tenant_id.in_(tenants),
            TicketActivity.ticket_id.in_(list(tickets)),
            TicketActivity.field == SEEN_FIELD,
        )
        .group_by(TicketActivity.ticket_id)
        .all()
    )
    return {tickets[tid]: at for tid, at in rows if at is not None}


def _rebuilt(db: Session, since: datetime, limit: int) -> list[Range]:
    """Ranges ``ready`` within the window that share a lineage (same tenant, and the same row or
    the same name and template) with a range whose failure ticket is still open."""
    open_lineages = (
        db.query(Range.tenant_id, Range.name, Range.template_id)
        .join(Ticket, Ticket.range_id == Range.id)
        .join(TicketActivity, TicketActivity.ticket_id == Ticket.id)
        .filter(
            Ticket.tenant_id == Range.tenant_id,
            Ticket.deleted_at.is_(None),
            Ticket.status.notin_(CLOSED),
            TicketActivity.tenant_id == Ticket.tenant_id,
            TicketActivity.field == FAILED_FIELD,
        )
        .distinct()
        .order_by(Range.tenant_id, Range.name, Range.template_id)
        .limit(limit)
        .all()
    )
    out: list[Range] = []
    for tid, name, template_id in open_lineages:
        out += (
            db.query(Range)
            .filter(
                Range.tenant_id == tid,
                Range.name == name,
                Range.template_id == template_id,
                Range.state == RangeState.ready,
                Range.updated_at >= since,
                Range.deleted_at.is_(None),
            )
            .order_by(Range.created_at, Range.id)
            .all()
        )
    return out


def _abandoned(op) -> bool:
    return isinstance(op.error, dict) and op.error.get("code") == "abandoned"


def _guarded(db: Session, rng: Range, what, fn) -> int:
    if rng.tenant_id is None:
        return 0
    try:
        with db.begin_nested():
            fn(db, rng, what)
        return 1
    except Exception as exc:  # noqa: BLE001 — never fail the pass; the next pass retries
        logger.warning("range %s: build ticket for %s not written (%s)", rng.id, what.id, type(exc).__name__)
        return 0


# ── Failure ──────────────────────────────────────────────────────────────────
def failed(db: Session, rng: Range, op) -> Ticket | None:
    """Open the deployment's ticket, or comment on it when the failure changed. Does not commit."""
    return _failed(db, rng, str(op.id), None)


def lab_failed(db: Session, rng: Range, session) -> Ticket | None:
    """The same for a Student's lab that failed before it was ready (``session``: its
    LabSession), once: no comment after (its teardown is not the build). Does not commit."""
    return _failed(db, rng, _lab_key(session.id), session)


def _failed(db: Session, rng: Range, key: str, lab) -> Ticket | None:
    from .routers import tickets as tk

    tid = rng.tenant_id
    # The lock order of POST /tickets: the queue's, then the numbering's (one opener per tenant
    # at a time on Postgres, so no duplicate). The queue is made now if the tenant has none.
    queue = tk.default_queue_for(db, tid)
    tk._tenant_lock(db, f"tickets:{tid}")
    details = _details(rng, lab)
    digest = hashlib.sha256(json.dumps([rng.error_message or "", details["lines"]]).encode()).hexdigest()[:32]
    t = _ticket_of(db, tid, rng.id, FAILED_FIELD, key)
    if t is not None:
        if t.deleted_at is not None or lab is not None:
            return t  # staff deleted it: not brought back; a lab's failure is written once
        if t.status not in CLOSED and _last(db, t, SEEN_FIELD) != digest:
            what = f" ({details['summary']})" if details["summary"] else ""
            _comment(db, t, f"The same deployment was seen failing again{what}:\n\n" + _errors_text(details))
        _log(db, t, SEEN_FIELD, digest)  # looked at now: the pass skips it until the range changes again
        return t

    t = Ticket(
        tenant_id=tid,
        reporter_id=SYSTEM_ACTOR,
        type="incident",
        category="range",
        priority="high" if _class_booked(db, rng) or _lab_booked(db, lab) else "medium",
        subject=_mask(db, rng, _subject(rng, details, lab))[:500],
        description=_mask(db, rng, _body(rng, key, details, lab)),
        range_id=rng.id,
        queue_id=queue.id,
        status="open",
    )
    for _attempt in range(5):  # the router's numbering, with its unique-constraint backstop
        t.number, t.board_order = tk._allocate_number(db, tid), tk._next_board_order(db, tid)
        try:
            with db.begin_nested():
                db.add(t)
                db.flush()
            break
        except IntegrityError:  # a number taken meanwhile (the lock is Postgres-only)
            continue
    else:
        raise RuntimeError("no ticket number")
    _log(db, t, "created", f"TN-{t.number}")
    _log(db, t, FAILED_FIELD, key)
    _log(db, t, SEEN_FIELD, digest)
    _tell_staff(db, t, "new ticket", "ticket_new")
    logger.info("range %s: deployment %s failed; opened TN-%s in tenant %s", rng.id, key, t.number, tid)
    return t


# ── Success ──────────────────────────────────────────────────────────────────
def succeeded(db: Session, rng: Range, op) -> Ticket | None:
    """Comment once on the range's newest open failure ticket that deployment ``op`` built
    it. The ticket stays open. Does not commit."""
    from .range_ops import RangeOperation
    from .routers import tickets as tk

    tid = rng.tenant_id
    same = Range.id == rng.id
    if rng.name and rng.template_id:  # a rebuild on a new row: same name and template
        same = or_(same, and_(Range.name == rng.name, Range.template_id == rng.template_id))
    candidates = (
        db.query(Ticket, TicketActivity.new_value)
        .join(TicketActivity, TicketActivity.ticket_id == Ticket.id)
        .join(Range, Range.id == Ticket.range_id)
        .filter(
            Ticket.tenant_id == tid,
            Range.tenant_id == tid,
            same,
            Ticket.deleted_at.is_(None),
            Ticket.status.notin_(CLOSED),
            TicketActivity.tenant_id == tid,
            TicketActivity.field == FAILED_FIELD,
            TicketActivity.new_value != str(op.id),
            TicketActivity.new_value.notlike("lab:%"),  # a lab's build is its own (labs are torn down)
        )
        .order_by(Ticket.created_at.desc(), Ticket.number.desc())
        .all()
    )
    t = None
    for ticket, failed_op_id in candidates:
        try:
            failed_op = (
                db.query(RangeOperation)
                .filter(RangeOperation.id == uuid.UUID(failed_op_id), RangeOperation.tenant_id == tid)
                .first()
            )
        except ValueError:
            continue
        if failed_op is not None and _later(db, rng, op, failed_op, ticket):
            t = ticket
            break
    if t is None or _has(db, t, SUCCEEDED_FIELD, str(op.id)):
        return t  # nothing to say, or said already: no lock taken
    tk.default_queue_for(db, tid)  # the lock order of POST /tickets
    tk._tenant_lock(db, f"tickets:{tid}")
    if _has(db, t, SUCCEEDED_FIELD, str(op.id)):  # another pass said it while this one waited
        return t
    _comment(
        db,
        t,
        f"A later build succeeded: range {rng.name or rng.id} (/ranges/{rng.id}), deployment {op.id}, is "
        "ready. This ticket stays open until staff close it.",
    )
    _log(db, t, SUCCEEDED_FIELD, str(op.id))
    return t


# ── What the ticket says ─────────────────────────────────────────────────────
_VM_ITEM = re.compile(r"^VM (?P<vm>[^:]+): (?P<what>.+)$", re.S)
_HEADER = re.compile(r"^(?P<summary>[^:]*?): (?=VM [^:]+: )")


def _output(rng: Range) -> dict:
    try:
        out = json.loads(rng.provisioner_output or "{}")
    except (TypeError, ValueError):
        return {}
    return out if isinstance(out, dict) else {}


_LAB_BUILD = "the lab could not be built: "


def _lab_error(lab) -> tuple[str, str, list[str]]:
    """(summary, the build's own error, failed health checks) of a lab that gave up: its
    session error, recorded when it failed (``lab_sessions._fail``), before any teardown."""
    error = (lab.error or "").strip()
    build = error[len(_LAB_BUILD) :] if error.startswith(_LAB_BUILD) else ""
    try:
        probes = json.loads(lab.probes or "[]")
    except (TypeError, ValueError):
        probes = []
    checks = [
        f"VM {p.get('node')}: {p.get('kind')} check failing ({p.get('detail') or 'no detail'})"
        for p in probes
        if isinstance(p, dict) and not p.get("ok")
    ]
    return error.splitlines()[0][:300] if error else "", build, checks


def _details(rng: Range, lab=None) -> dict:
    """The failure as the worker decided it: its ``error_message`` (worker/range_alloc.
    build_outcome: every blocking item, ``VM <name>: ...``, after a one-line summary) grouped
    per VM, and the stored build timings. A lab's comes from its session (``_lab_error``)."""
    lab_summary, error, checks = _lab_error(lab) if lab is not None else ("", rng.error_message or "", [])
    items = [i.strip() for i in error.split("; ") if i.strip()] + checks
    summary = ""
    if items and (head := _HEADER.match(items[0])):
        summary, items[0] = head["summary"], items[0][head.end() :]
    if lab is not None:
        summary = summary or lab_summary  # a lab not ready in time has no build error, only its own
    per_vm: dict[str, list[str]] = {}
    for item in items[:MAX_ERROR_LINES]:
        m = _VM_ITEM.match(item)
        per_vm.setdefault(m["vm"] if m else "(range)", []).append(m["what"] if m else item)
    lines = [f"VM {vm}: {line}" if vm != "(range)" else line for vm, its in per_vm.items() for line in its]
    timings = _output(rng).get("timings")
    return {
        "summary": summary,
        "per_vm": per_vm,
        "lines": lines,
        "timings": timings if isinstance(timings, dict) else {},
    }


def _first_failure(rng: Range, details: dict) -> str:
    first = details["lines"][0] if details["lines"] else "the build failed"
    return f"{details['summary']}: {first}" if details["summary"] else first


def _subject(rng: Range, details: dict, lab=None) -> str:
    what = "Student lab failed to start" if lab is not None else "Range build failed"
    return f"{what}: {rng.name or rng.id} ({_first_failure(rng, details)})"


def _errors_text(details: dict) -> str:
    if not details["per_vm"]:
        return "No error was recorded."
    return "\n".join(
        f"- {vm}:\n" + "\n".join(f"    - {line}" for line in items) for vm, items in details["per_vm"].items()
    )


def _timings_text(timings: dict) -> str:
    if not isinstance(timings, dict) or "total_seconds" not in timings:
        return "Not recorded."
    phases = sorted((timings.get("phases") or {}).items(), key=lambda kv: kv[1] or 0, reverse=True)
    out = [f"Total: {float(timings['total_seconds']):.0f} s"]
    out += [f"- {name}: {float(sec or 0):.0f} s" for name, sec in phases]
    return "\n".join(out)


def _body(rng: Range, key: str, details: dict, lab=None) -> str:
    template = _template_name(rng)
    if lab is None:
        intro = [
            f"The build of range **{rng.name or rng.id}** failed. Its VMs are kept (not rolled back) so they "
            "can be investigated or repaired; the range is not offered to Students while it is failed.",
            "",
            f"- Range: {rng.name or ''} (/ranges/{rng.id})",
        ]
    else:
        intro = [
            f"A Student's lab (range **{rng.name or rng.id}**) failed before it was ready. As for every lab, "
            "its range is torn down to free its capacity and the Student can start the lab again; these "
            "errors are what the lab recorded when it gave up.",
            "",
            f"- Range: {rng.name or ''} (/ranges/{rng.id})",
            f"- Lab session: /labs/{lab.id}",
        ]
    return "\n".join(
        [
            *intro,
            f"- Template: {template}",
            f"- Deployment: {key}",
            f"- Outcome: {details['summary'] or 'failed'}",
            "",
            "Errors per VM:",
            "",
            _errors_text(details),
            "",
            "Build timings:",
            "",
            _timings_text(details["timings"]),
            "",
            f"Opened by {SYSTEM_NAME}. A rebuild of this range is a new deployment and gets its own ticket.",
        ]
    )


def _template_name(rng: Range) -> str:
    tmpl = getattr(rng, "template", None)
    if tmpl is None:
        return "(unknown)"
    return f"{tmpl.name} {tmpl.version}".strip() if getattr(tmpl, "version", None) else tmpl.name


def _mask(db: Session, rng: Range, text: str) -> str:
    """``text`` with the range's own passwords (current and previous) masked."""
    from .range_credentials.accounts import _mask as mask
    from .range_credentials.models import RangeCredential

    plains: list[str] = []
    for row in db.query(RangeCredential).filter(
        RangeCredential.range_id == rng.id, RangeCredential.tenant_id == rng.tenant_id
    ):
        for value in (row.password, row.previous_password):
            if value and len(value) >= 4:
                plains.append(value)
    return mask(text, sorted(set(plains), key=len, reverse=True))


# ── Priority ─────────────────────────────────────────────────────────────────
def _class_booked(db: Session, rng: Range) -> bool:
    """A class session is booked on the range: a booking that holds it and has not ended, or a
    class's range (seat or shared, not torn down) whose class has such a session booked."""
    from .classes.models import ClassRange, ClassSession
    from .scheduler.lifecycle import HOLDING
    from .scheduler.models import ScheduledEvent

    booked = (
        db.query(ScheduledEvent.id)
        .filter(
            ScheduledEvent.tenant_id == rng.tenant_id,
            ScheduledEvent.range_id == rng.id,
            ScheduledEvent.state.in_(HOLDING),
            ScheduledEvent.end_time > func.now(),
        )
        .first()
    )
    if booked is not None:
        return True
    return (
        db.query(ClassRange.id)
        .join(ClassSession, ClassSession.class_id == ClassRange.class_id)
        .join(ScheduledEvent, ScheduledEvent.id == ClassSession.event_id)
        .filter(
            ClassRange.tenant_id == rng.tenant_id,
            ClassRange.range_id == rng.id,
            ClassRange.torn_down_at.is_(None),
            ClassSession.tenant_id == rng.tenant_id,
            ScheduledEvent.tenant_id == rng.tenant_id,
            ScheduledEvent.state.in_(HOLDING),
            ScheduledEvent.end_time > func.now(),
        )
        .first()
    ) is not None


def _lab_booked(db: Session, lab) -> bool:
    """A Student's lab taken inside a booked class session that has not ended."""
    if lab is None or getattr(lab, "booking_id", None) is None:
        return False
    from .scheduler.lifecycle import HOLDING
    from .scheduler.models import ScheduledEvent

    return (
        db.query(ScheduledEvent.id)
        .filter(
            ScheduledEvent.id == lab.booking_id,
            ScheduledEvent.tenant_id == lab.tenant_id,
            ScheduledEvent.state.in_(HOLDING),
            ScheduledEvent.end_time > func.now(),
        )
        .first()
    ) is not None


# ── Ticket rows ──────────────────────────────────────────────────────────────
def _ticket_of(db: Session, tid, range_id, field: str, value: str) -> Ticket | None:
    return (
        db.query(Ticket)
        .join(TicketActivity, TicketActivity.ticket_id == Ticket.id)
        .filter(
            Ticket.tenant_id == tid,
            Ticket.range_id == range_id,
            TicketActivity.tenant_id == tid,
            TicketActivity.field == field,
            TicketActivity.new_value == value,
        )
        .order_by(Ticket.created_at)
        .first()
    )


def _last(db: Session, t: Ticket, field: str) -> str | None:
    row = (
        db.query(TicketActivity.new_value)
        .filter(
            TicketActivity.tenant_id == t.tenant_id, TicketActivity.ticket_id == t.id, TicketActivity.field == field
        )
        .order_by(TicketActivity.created_at.desc(), TicketActivity.id.desc())
        .first()
    )
    return row[0] if row else None


def _has(db: Session, t: Ticket, field: str, value: str) -> bool:
    return (
        db.query(TicketActivity.id)
        .filter(
            TicketActivity.tenant_id == t.tenant_id,
            TicketActivity.ticket_id == t.id,
            TicketActivity.field == field,
            TicketActivity.new_value == value,
        )
        .first()
    ) is not None


def _log(db: Session, t: Ticket, field: str, new: str) -> None:
    db.add(
        TicketActivity(
            tenant_id=t.tenant_id,
            ticket_id=t.id,
            actor_id=SYSTEM_ACTOR,
            field=field,
            old_value="",
            new_value=new[:500],
            created_at=datetime.now(UTC),
        )
    )
    db.flush()


def _comment(db: Session, t: Ticket, body: str) -> None:
    rng = db.get(Range, t.range_id)  # tenant-safe: the ticket's own range, checked by _mask's filter
    text = _mask(db, rng, body) if rng is not None and rng.tenant_id == t.tenant_id else body
    db.add(TicketComment(tenant_id=t.tenant_id, ticket_id=t.id, author_id=SYSTEM_ACTOR, body=text, is_internal=False))
    t.updated_at = datetime.now(UTC)
    _tell_staff(db, t, "updated by TrueNorth", "ticket_reply", text.splitlines()[0][:200])


def _tell_staff(db: Session, t: Ticket, title: str, kind: str, message: str = "") -> None:
    """The bell for the tenant's staff (no email: this runs outside a request)."""
    from .notifications.inbox import notify, staff_ids

    notify(
        db,
        tenant_id=t.tenant_id,
        user_ids=staff_ids(db, t.tenant_id),
        actor_id=SYSTEM_ACTOR,
        title=f"TN-{t.number}: {title}",
        message=message or t.subject,
        link=f"/support/{t.id}",
        kind=kind,
    )
