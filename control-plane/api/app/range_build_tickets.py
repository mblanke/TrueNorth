# Author: Marc-Andre Blanke
# Created: 2026-11-30T18:00:00Z
"""A failed range build opens a helpdesk ticket (issue #610, owner decision 2026-11-30).

The worker records a build that failed (a role, a domain join, a VM not ready, an accepted
template password, a VM that did not clone: worker/range_alloc.build_outcome) as ``failed``
with its VMs kept. Nobody was told. Here the API, which owns tickets, opens one.

**Seam.** The API side, not the worker: the worker cannot import the API (ADR 0003), and
ticket numbering, the default queue, the activity history and staff notifications live
here. Two callers, both idempotent:

* ``on_provision_settled``: ``range_ops.reconcile`` settled a provision operation (beside
  the certification record and the credentials page). Immediate when anyone reads the range.
* ``sweep``: the API's periodic range-operation pass (``range_ops.service._redispatch_once``).
  Covers a build nobody looked at, and a range that failed after its build settled
  ``ready`` (a later readiness check, worker/setup_reconcile.py).

**One ticket per deployment.** A deployment is the provision ``RangeOperation`` the build ran
under (the certification record's ``deployment_id``); a rebuild is a new one. The ticket is
found again by an activity row (``field = range_build_failed``, ``new_value`` = the
deployment id): activity is append-only and no endpoint edits it, unlike the description or
labels. Seen again with a different failure (``range_build_seen``: a digest of it), the ticket
gets a comment; seen again unchanged, nothing. A later successful build of the range comments
once on its newest open failure ticket and leaves it open (staff close it).

**Who.** Reported by the system identity (range_credentials.service.SYSTEM_ACTOR, not a user
row); its activity and comments carry that id. Staff of the range's tenant get the bell.

**Tenancy.** Everything is read and written in the range's tenant (``rng.tenant_id``): the
queue, the earlier ticket, the class booking, the credentials masked out of the body.

**No secrets.** The worker redacts its errors where it makes them; the range's own passwords
are masked again here (range_credentials.accounts._mask) before anything is written.

**Failure.** A ticket that cannot be written never fails the read or the pass that found it:
a savepoint, a log line with the error's type, and the next pass tries again.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func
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
MAX_ERROR_LINES = 60


# ── Hooks ────────────────────────────────────────────────────────────────────
def on_provision_settled(db: Session, rng: Range, op, outcome: str) -> None:
    """range_ops.reconcile: provision ``op`` reached ``outcome``. Does not commit."""
    if outcome == "failed":
        _guarded(db, rng, op, failed)
    elif outcome == "succeeded":
        _guarded(db, rng, op, succeeded)


def sweep(db: Session, *, now: datetime | None = None, limit: int = SWEEP_LIMIT) -> int:
    """The periodic pass: every range ``failed`` or ``ready`` whose state changed within
    ``SWEEP_WINDOW`` and whose newest operation is a provision gets what the hooks give it.
    Commits. Returns how many ranges it looked at."""
    from .range_ops import RangeOperation

    since = (now or datetime.now(UTC)) - SWEEP_WINDOW
    rows = (
        db.query(Range)
        .filter(
            Range.state.in_([RangeState.failed, RangeState.ready]),
            Range.updated_at >= since,
            Range.tenant_id.isnot(None),
            Range.deleted_at.is_(None),
        )
        .order_by(Range.updated_at.desc())
        .limit(limit)
        .all()
    )
    for rng in rows:
        op = (
            db.query(RangeOperation)
            .filter(RangeOperation.range_id == rng.id, RangeOperation.tenant_id == rng.tenant_id)
            .order_by(RangeOperation.generation.desc())
            .first()
        )
        if op is None or op.action != "provision" or _abandoned(op):
            continue  # a failed destroy, stop or start is not a build failure; an abandon is a person's call
        _guarded(db, rng, op, failed if rng.state == RangeState.failed else succeeded)
        db.commit()
    return len(rows)


def _abandoned(op) -> bool:
    return isinstance(op.error, dict) and op.error.get("code") == "abandoned"


def _guarded(db: Session, rng: Range, op, fn) -> None:
    if rng.tenant_id is None:
        return
    try:
        with db.begin_nested():
            fn(db, rng, op)
    except Exception as exc:  # noqa: BLE001 — never fail the read or the pass; the next pass retries
        logger.warning("range %s: build ticket for deployment %s not written (%s)", rng.id, op.id, type(exc).__name__)


# ── Failure ──────────────────────────────────────────────────────────────────
def failed(db: Session, rng: Range, op) -> Ticket | None:
    """Open the deployment's ticket, or comment on it when the failure changed. Does not commit."""
    from .routers import tickets as tk

    tid = rng.tenant_id
    tk._tenant_lock(db, f"tickets:{tid}")  # one opener per tenant at a time (Postgres): no duplicate
    details = _details(db, rng, op)
    digest = hashlib.sha256(json.dumps([rng.error_message or "", details["lines"]]).encode()).hexdigest()[:32]
    t = _ticket_of(db, tid, rng.id, FAILED_FIELD, str(op.id))
    if t is not None:
        if t.deleted_at is not None or _last(db, t, SEEN_FIELD) == digest:
            return t
        _comment(db, t, "The same deployment was seen failing again:\n\n" + _errors_text(details))
        _log(db, t, SEEN_FIELD, digest)
        return t

    t = Ticket(
        tenant_id=tid,
        reporter_id=SYSTEM_ACTOR,
        type="incident",
        category="range",
        priority="high" if _class_booked(db, rng) else "medium",
        subject=_subject(rng, details)[:500],
        description=_mask(db, rng, _body(rng, op, details)),
        range_id=rng.id,
        queue_id=tk.default_queue_for(db, tid).id,
        status="open",
    )
    t.subject = _mask(db, rng, t.subject)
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
    _log(db, t, FAILED_FIELD, str(op.id))
    _log(db, t, SEEN_FIELD, digest)
    _tell_staff(db, t, "new ticket", "ticket_new")
    logger.info("range %s: deployment %s failed; opened TN-%s in tenant %s", rng.id, op.id, t.number, tid)
    return t


# ── Success ──────────────────────────────────────────────────────────────────
def succeeded(db: Session, rng: Range, op) -> Ticket | None:
    """Comment once on the range's newest open failure ticket that deployment ``op`` built
    it. The ticket stays open. Does not commit."""
    from .routers import tickets as tk

    tid = rng.tenant_id
    t = (
        db.query(Ticket)
        .join(TicketActivity, TicketActivity.ticket_id == Ticket.id)
        .filter(
            Ticket.tenant_id == tid,
            Ticket.range_id == rng.id,
            Ticket.deleted_at.is_(None),
            Ticket.status.notin_(CLOSED),
            TicketActivity.tenant_id == tid,
            TicketActivity.field == FAILED_FIELD,
            TicketActivity.new_value != str(op.id),
        )
        .order_by(Ticket.created_at.desc(), Ticket.number.desc())
        .first()
    )
    if t is None:
        return None
    tk._tenant_lock(db, f"tickets:{tid}")
    if _has(db, t, SUCCEEDED_FIELD, str(op.id)):
        return t
    _comment(
        db,
        t,
        f"A later build of this range succeeded (deployment {op.id}). The range is ready. "
        "This ticket stays open until staff close it.",
    )
    _log(db, t, SUCCEEDED_FIELD, str(op.id))
    return t


# ── What the ticket says ─────────────────────────────────────────────────────
def _output(db: Session, rng: Range, op) -> dict:
    """The output this deployment wrote, else the range's (a build that failed before it wrote
    leaves the previous one: certification.build_output tells them apart)."""
    from .range_certification import service as certification

    record = certification.record_for_deployment(db, rng.tenant_id, op.id)
    if record is not None:
        return certification.build_output(rng, record)
    try:
        out = json.loads(rng.provisioner_output or "{}")
    except (TypeError, ValueError):
        return {}
    return out if isinstance(out, dict) else {}


def _details(db: Session, rng: Range, op) -> dict:
    out = _output(db, rng, op)
    per_vm: dict[str, list[str]] = {}
    not_ready = {str(n) for n in out.get("not_ready") or []}
    for vm in out.get("vms") or []:
        if not isinstance(vm, dict):
            continue
        name = str(vm.get("name") or vm.get("vm_id") or "?")
        lines = per_vm.setdefault(name, [])
        if name in not_ready:
            lines.append("not ready")
        for rid, st in (vm.get("roles") or {}).items():
            if isinstance(st, dict) and st.get("status") not in ("ok", "pending", "running"):
                lines.append(f"role {rid} {st.get('status')} ({st.get('detail') or ''})")
        join = vm.get("ad_join")
        if isinstance(join, dict) and join.get("status") != "ok":
            lines.append(
                f"domain join of {join.get('domain') or 'the range domain'} {join.get('status')}: "
                f"{join.get('detail') or ''}"
            )
        login = vm.get("template_login")
        if isinstance(login, dict) and login.get("status") == "accepted":
            lines.append("the golden template's password still logs in")
    per_vm = {k: v for k, v in per_vm.items() if v}
    lines = [f"VM {vm}: {line}" for vm, items in per_vm.items() for line in items][:MAX_ERROR_LINES]
    return {"per_vm": per_vm, "lines": lines, "timings": out.get("timings") or {}}


def _first_failure(rng: Range, details: dict) -> str:
    if details["lines"]:
        return details["lines"][0]
    return (rng.error_message or "the build failed").split("; ")[0]


def _subject(rng: Range, details: dict) -> str:
    return f"Range build failed: {rng.name or rng.id} ({_first_failure(rng, details)[:300]})"


def _errors_text(details: dict) -> str:
    if not details["per_vm"]:
        return "No per-VM detail was recorded; see the build error above."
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


def _body(rng: Range, op, details: dict) -> str:
    template = _template_name(rng)
    return "\n".join(
        [
            f"The build of range **{rng.name or rng.id}** failed. Its VMs are kept (not rolled back) so they "
            "can be investigated or repaired; the range is not offered to Students while it is failed.",
            "",
            f"- Range: {rng.name or ''} (/ranges/{rng.id})",
            f"- Template: {template}",
            f"- Deployment: {op.id}",
            "",
            "Build error:",
            "",
            (rng.error_message or "(none recorded)")[:4000],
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
    """A class session is booked on the range: a booking that holds it and has not ended, or
    a class's range (seat or shared) not torn down."""
    from .classes.models import ClassRange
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
        .filter(ClassRange.tenant_id == rng.tenant_id, ClassRange.range_id == rng.id, ClassRange.torn_down_at.is_(None))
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
