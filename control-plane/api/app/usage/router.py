# Author: Marc-Andre Blanke
# Created: 2026-11-28T02:58:11Z
"""Usage and cost (showback).

=============================================  ====================================
Endpoint                                       Permission
=============================================  ====================================
GET  /usage/cost                               usage:read
GET  /usage/cost.csv                           usage:read
GET  /usage/cost/students/{user_id}            usage:read
GET  /usage/rate-cards                         usage:read
POST /usage/rate-cards                         usage:admin (+ platform admin: platform-wide,
                                               another tenant's, a start in the past)
=============================================  ====================================

Only admins hold these: Instructors, Observers and Students never see what a Student costs.
A tenant admin sees their own tenant. A platform administrator sees every tenant, or one
with ``tenant_id``. A rate card is never edited: a new price is a new card from a later
``effective_from``, so a report of a past month keeps the price it was run at. Only the
platform administrator can add a card that starts in the past (to price history on a new
install, or to correct it); a tenant admin's card starts now or later. The platform
administrator can also add a card for another tenant. A card is retired by a later one with
``use_default``: from then on the tenant pays the platform default again. An inactive tenant
can only be given a price that starts in the past, to correct its history; its price can
still be ended from any date.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..auth import CurrentUser
from ..classes.models import Class
from ..db import get_db
from ..models import AuditLog, Course, Range, Tenant, User
from ..rbac import Permission, is_platform_admin, require_permission
from ..tenancy import tenant_uuid
from . import report
from .models import RateCard
from .rates import Card, Priced
from .report import GroupBy
from .schemas import (
    CardRef,
    CostReportOut,
    CostRow,
    Figures,
    MonthOut,
    MonthTenant,
    RateCardIn,
    RateCardOut,
    StudentCostOut,
    UsageIntervalOut,
)

router = APIRouter(prefix="/usage", tags=["usage"])

_READ = require_permission(Permission.USAGE_READ)
_ADMIN = require_permission(Permission.USAGE_ADMIN)
MAX_CARDS = 500
# How far behind the server's clock a tenant admin's "now" may be before it is the past.
PAST_SKEW = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(UTC)


def _period(start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    """Default: this calendar month (UTC) to now. Naive times are read as UTC."""
    now = _now()
    end = end if end and end.tzinfo else end.replace(tzinfo=UTC) if end else now
    start = (
        start
        if start and start.tzinfo
        else start.replace(tzinfo=UTC)
        if start
        else now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    )
    if start >= end:
        raise HTTPException(422, "'from' must be before 'to'")
    return start.astimezone(UTC), end.astimezone(UTC)


_MONTH_START = Query(
    None,
    description="Split the period month by month at these instants: the start of each calendar month inside "
    "it, in the caller's time zone. With a zone offset, in order, inside the period; at most "
    f"{report.MAX_MONTHS}.",
)


def _month_starts(starts: list[datetime] | None, start: datetime, end: datetime) -> list[datetime] | None:
    if starts is None:
        return None
    if len(starts) > report.MAX_MONTHS:
        raise HTTPException(422, f"At most {report.MAX_MONTHS} month starts")
    if any(s.tzinfo is None for s in starts):
        raise HTTPException(422, "A month start needs a time zone offset")
    out = [s.astimezone(UTC) for s in starts]
    if any(not start < s < end for s in out) or any(a >= b for a, b in zip(out, out[1:], strict=False)):
        raise HTTPException(422, "Month starts must be in order and inside the period")
    return out


def _scope(db: Session, user: CurrentUser, tenant_id: uuid.UUID | None) -> set[uuid.UUID] | None:
    """The tenants this caller may report on. None: every tenant (platform administrator)."""
    own = tenant_uuid(user)
    if is_platform_admin(user, db):
        return None if tenant_id is None else {tenant_id}
    if tenant_id is not None and tenant_id != own:
        raise HTTPException(403, "Only a platform administrator can report on another tenant")
    return {own}


def _figures(p: Priced) -> dict:
    r = round
    return {
        "vcpu_hours": r(p.vcpu_hours, 4),
        "ram_gb_hours": r(p.ram_gb_hours, 4),
        "disk_gb_hours": r(p.disk_gb_hours, 4),
        "vm_hours": r(p.vm_hours, 4),
        "cost_vcpu": r(p.cost_vcpu, 2),
        "cost_ram": r(p.cost_ram, 2),
        "cost_disk": r(p.cost_disk, 2),
        "cost_vm": r(p.cost_vm, 2),
        "cost_total": r(p.total, 2),
        "currency": p.currency,
        "unpriced_hours": r(p.unpriced_hours, 4),
    }


@router.get("/cost", response_model=CostReportOut, summary="What each Student (course, class, tenant) cost")
def cost_report(
    period_from: datetime | None = Query(None, alias="from", description="Default: the start of this month (UTC)"),
    period_to: datetime | None = Query(None, alias="to", description="Default: now"),
    group_by: GroupBy = Query(GroupBy.student),
    tenant_id: uuid.UUID | None = Query(None, description="Platform administrator: one tenant (default: all)"),
    month_start: list[datetime] | None = _MONTH_START,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(_READ),
) -> CostReportOut:
    start, end = _period(period_from, period_to)
    months = _month_starts(month_start, start, end)
    found = report.build_report(db, _scope(db, user, tenant_id), start, end, group_by, _now(), months)
    rows, total = found.rows, found.total
    return CostReportOut(
        period_from=start,
        period_to=end,
        group_by=group_by.value,
        totals=Figures(**_figures(total)),
        students=len(found.students) if found.months is not None else None,
        months=None if found.months is None else [_month(m, found.tenant_names) for m in found.months],
        card_changes=[_ref(c) for c in found.changes],
        rows=[
            CostRow(
                key=r.key,
                label=r.label,
                tenant_id=r.tenant_id,
                intervals=r.intervals,
                open=r.open,
                approximate=r.approximate,
                size_unknown=r.size_unknown,
                **_figures(r.priced),
            )
            for r in rows
        ],
    )


def _ref(c: Card) -> CardRef:
    return CardRef(effective_from=c.effective_from, tenant_id=c.tenant_id, use_default=c.use_default)


def _month(m: report.Month, names: dict[str, str]) -> MonthOut:
    tenants = [
        MonthTenant(
            tenant_id=t,
            label=names.get(str(t), "(deleted)") if t is not None else "No organisation",
            **_figures(p),
        )
        for t, p in m.tenants.items()
    ]
    return MonthOut(
        period_from=m.start,
        period_to=m.end,
        totals=Figures(**_figures(m.total)),
        tenants=sorted(tenants, key=lambda t: (-t.cost_total, t.label)),
        unattributed=Figures(**_figures(m.unattributed)),
        students=len(m.students),
    )


@router.get("/cost.csv", summary="The cost report as CSV", response_class=Response)
def cost_report_csv(
    period_from: datetime | None = Query(None, alias="from"),
    period_to: datetime | None = Query(None, alias="to"),
    group_by: GroupBy = Query(GroupBy.student),
    tenant_id: uuid.UUID | None = Query(None),
    month_start: list[datetime] | None = _MONTH_START,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(_READ),
) -> Response:
    start, end = _period(period_from, period_to)
    months = _month_starts(month_start, start, end)
    found = report.build_report(db, _scope(db, user, tenant_id), start, end, group_by, _now(), months)
    name = f"usage-cost-{group_by.value}-{start:%Y%m%d}-{end:%Y%m%d}.csv"
    return Response(
        report.to_csv(found.rows, found.months),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get(
    "/cost/students/{user_id}", response_model=StudentCostOut, summary="One Student's usage, interval by interval"
)
def student_cost(
    user_id: uuid.UUID = Path(...),
    period_from: datetime | None = Query(None, alias="from"),
    period_to: datetime | None = Query(None, alias="to"),
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(_READ),
) -> StudentCostOut:
    start, end = _period(period_from, period_to)
    scope = _scope(db, user, None)
    found = report.student_intervals(db, scope, user_id, start, end, _now())
    if scope is not None:
        # tenant-safe: reads the tenant only to compare it with the caller's scope.
        home = db.query(User.tenant_id).filter(User.id == user_id).scalar()
        # Another tenant's Student and an id that is nobody's get the same answer, so the
        # route cannot be used to tell them apart. A deleted Student of this tenant has no
        # row either: their history stays readable while there is any.
        if home not in scope and (home is not None or not found):
            raise HTTPException(404, "Student not found")
    total = Priced()
    items = []
    names = _names(db, [iv for iv, _, _ in found], scope)
    for iv, p, cards in found:
        total.add(p)
        items.append(
            UsageIntervalOut(
                source=iv.source,
                source_id=iv.source_id,
                range_id=iv.range_id,
                course_id=iv.course_id,
                class_id=iv.class_id,
                start=iv.start,
                end=iv.end,
                vcpu=round(iv.vcpu, 4),
                ram_gb=round(iv.ram_gb, 4),
                disk_gb=round(iv.disk_gb, 4),
                vms=round(iv.vms, 4),
                approximate=iv.approximate,
                open=iv.open,
                compute=iv.compute,
                size_unknown=not iv.size_known,
                range_name=names[0].get(iv.range_id),
                course_name=names[1].get(iv.course_id),
                class_name=names[2].get(iv.class_id),
                priced_by=[_ref(c) for c in cards],
                **_figures(p),
            )
        )
    return StudentCostOut(
        user_id=user_id, period_from=start, period_to=end, intervals=items, totals=Figures(**_figures(total))
    )


@router.get(
    "/rate-cards", response_model=list[RateCardOut], summary="Rate cards: the tenant's and the platform default"
)
def list_rate_cards(db: Session = Depends(get_db), user: CurrentUser = Depends(_READ)) -> list[RateCard]:
    q = db.query(RateCard)
    if not is_platform_admin(user, db):
        q = q.filter((RateCard.tenant_id.is_(None)) | (RateCard.tenant_id == tenant_uuid(user)))
    return q.order_by(RateCard.effective_from.desc(), RateCard.created_at.desc()).limit(MAX_CARDS).all()


@router.post("/rate-cards", response_model=RateCardOut, status_code=201, summary="Add a rate card (a new price)")
def create_rate_card(body: RateCardIn, db: Session = Depends(get_db), user: CurrentUser = Depends(_ADMIN)) -> RateCard:
    """A new price from ``effective_from`` on. Platform-wide needs a platform administrator,
    and so does a start in the past: a back-dated card reprices cost already reported.
    Audit-logged."""
    platform = is_platform_admin(user, db)
    if body.platform_wide and not platform:
        raise HTTPException(403, "Only a platform administrator can set the platform default rate card")
    own = tenant_uuid(user)
    if body.tenant_id is not None and body.tenant_id != own and not platform:
        raise HTTPException(403, "Only a platform administrator can add a rate card for another tenant")
    if not platform and body.effective_from < _now() - PAST_SKEW:
        raise HTTPException(403, "Only a platform administrator can add a rate card that starts in the past")
    tenant = None if body.platform_wide else (body.tenant_id or own)
    if tenant is not None:
        # tenant-safe: the caller's own tenant, or the platform administrator, checked above,
        # naming the tenant to price.
        found = db.query(Tenant.id, Tenant.is_active).filter(Tenant.id == tenant).first()
        if found is None and tenant != own:
            raise HTTPException(404, "Tenant not found")
        # The same line between "the past" and "now or later" as the back-dating rule above,
        # so its own admin, who cannot back-date, can set no price at all. Ending a price
        # (use_default) is always allowed.
        fresh = not body.use_default and body.effective_from >= _now() - PAST_SKEW
        if found is not None and found.is_active is False and fresh:
            raise HTTPException(
                409, "This tenant is inactive: a rate card for it can only start in the past, to correct its history"
            )
    zero = body.use_default  # a return to the default carries no rates of its own
    card = RateCard(
        id=uuid.uuid4(),
        tenant_id=tenant,
        effective_from=body.effective_from,
        currency=body.currency,
        per_vcpu_hour=0 if zero else body.per_vcpu_hour,
        per_gb_ram_hour=0 if zero else body.per_gb_ram_hour,
        per_gb_disk_hour=0 if zero else body.per_gb_disk_hour,
        per_vm_hour=0 if zero else body.per_vm_hour,
        notes=body.notes,
        use_default=body.use_default,
        created_by=_user_uuid(user),
    )
    db.add(card)
    db.flush()
    db.add(
        AuditLog(
            user_id=_user_uuid(user),
            # Filed under the tenant it prices, so that tenant's admins see who changed it.
            tenant_id=tenant or own,
            action="create",
            resource_type="rate_card",
            resource_id=str(card.id),
            detail=(
                f"{'platform default' if tenant is None else f'tenant {tenant}'} "
                f"from {body.effective_from.isoformat()} "
                + (
                    "returns to the platform default"
                    if body.use_default
                    else f"{body.currency}: vcpu {body.per_vcpu_hour}/h, ram {body.per_gb_ram_hour}/GB-h, "
                    f"disk {body.per_gb_disk_hour}/GB-h, vm {body.per_vm_hour}/h"
                )
            )[:2000],
        )
    )
    db.commit()
    db.refresh(card)
    return card


def _names(db: Session, intervals: list, scope: set[uuid.UUID] | None) -> tuple[dict, dict, dict]:
    """The range, course and class names the drill-down shows, by id; a deleted one is absent,
    and so is one outside ``scope``."""

    def look(model, ids: set) -> dict:
        ids = {i for i in ids if i is not None}
        if not ids:
            return {}
        found = db.query(model.id, model.name).filter(model.id.in_(ids)).filter(report.in_scope(model, scope))
        return dict(found.all())

    return (
        look(Range, {iv.range_id for iv in intervals}),
        look(Course, {iv.course_id for iv in intervals}),
        look(Class, {iv.class_id for iv in intervals}),
    )


def _user_uuid(user: CurrentUser) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(user.id))
    except (TypeError, ValueError):
        return None
