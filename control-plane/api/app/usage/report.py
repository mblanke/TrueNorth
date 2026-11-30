# Author: Marc-Andre Blanke
# Created: 2026-11-28T02:58:11Z
"""The cost report: intervals priced and summed per Student, course, class or tenant."""

from __future__ import annotations

import csv
import io
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum

from sqlalchemy import true
from sqlalchemy.orm import Session

from ..classes.models import Class
from ..models import Course, Tenant, User
from .derive import LAB, UNATTRIBUTED, Interval, derive
from .rates import Card, Priced, RateBook

MAX_MONTHS = 24  # month starts one report may split at


class GroupBy(str, Enum):
    student = "student"
    course = "course"
    class_ = "class"
    tenant = "tenant"


@dataclass
class Row:
    key: str
    label: str
    tenant_id: uuid.UUID | None
    priced: Priced = field(default_factory=Priced)
    intervals: int = 0
    open: int = 0
    approximate: bool = False
    size_unknown: bool = False  # a range whose template declares no size: counted at zero


def _key(iv: Interval, by: GroupBy) -> tuple[str, str | None]:
    """(row key, id to name it by); unattributed and self-serve get keys of their own."""
    if by is GroupBy.tenant:
        if iv.tenant_id is None:  # a legacy range with no tenant: a line of its own
            return "no-tenant:", None
        return str(iv.tenant_id), str(iv.tenant_id)
    if by is GroupBy.student:
        if iv.user_id is None:
            return f"unattributed:{iv.tenant_id}", None
        return str(iv.user_id), str(iv.user_id)
    if by is GroupBy.course:
        if iv.course_id is None:
            return f"no-course:{iv.tenant_id}", None
        return str(iv.course_id), str(iv.course_id)
    if iv.class_id is None:
        kind = "self-serve" if iv.source == LAB else "no-class"
        return f"{kind}:{iv.tenant_id}", None
    return str(iv.class_id), str(iv.class_id)


def in_scope(model, tenant_ids: set[uuid.UUID] | None):
    """The predicate that keeps a name lookup inside ``tenant_ids`` (None: every tenant).
    A course with no tenant is shared by all of them. A Student is named whatever tenant
    they belong to today: the ids come from this scope's own usage, and a Student moved to
    another tenant since is still the one who ran it."""
    if tenant_ids is None or model is User:
        return true()
    scope = list(tenant_ids)
    if model is Tenant:
        return Tenant.id.in_(scope)
    if model is Course:
        return Course.tenant_id.in_(scope) | Course.tenant_id.is_(None)
    return model.tenant_id.in_(scope)


def _names(db: Session, by: GroupBy, ids: set[str], tenant_ids: set[uuid.UUID] | None) -> dict[str, str]:
    uids = [uuid.UUID(i) for i in ids]
    if not uids:
        return {}
    model, col = {
        GroupBy.student: (User, User.display_name),
        GroupBy.course: (Course, Course.name),
        GroupBy.class_: (Class, Class.name),
        GroupBy.tenant: (Tenant, Tenant.name),
    }[by]
    found = db.query(model.id, col).filter(model.id.in_(uids)).filter(in_scope(model, tenant_ids)).all()
    return {str(i): n for i, n in found}


def _fallback_label(key: str, by: GroupBy) -> str:
    if key.startswith("unattributed:"):
        return "Unattributed (no Student)"
    if key.startswith("no-course:"):
        return "No course"
    if key.startswith("self-serve:"):
        return "Self-serve labs"
    if key.startswith("no-class:"):
        return "No class"
    if key.startswith("no-tenant:"):
        return "No organisation"
    return "Deleted Student" if by is GroupBy.student else "(deleted)"


def price(book: RateBook, iv: Interval) -> Priced:
    return book.price(
        iv.tenant_id,
        iv.start,
        iv.end,
        vcpu=iv.vcpu,
        ram_gb=iv.ram_gb,
        disk_gb=iv.disk_gb,
        vms=iv.vms,
        compute=iv.compute,
    )


def _group(priced: list[tuple[Interval, Priced]], by: GroupBy) -> tuple[dict[str, Row], set[str], Priced]:
    rows: dict[str, Row] = {}
    name_ids: set[str] = set()
    total = Priced()
    for iv, p in priced:
        key, name_id = _key(iv, by)
        row = rows.setdefault(key, Row(key=key, label="", tenant_id=iv.tenant_id))
        row.priced.add(p)
        total.add(p)
        row.intervals += 1
        row.open += int(iv.open)
        row.approximate = row.approximate or iv.approximate
        row.size_unknown = row.size_unknown or not iv.size_known
        if name_id:
            name_ids.add(name_id)
    return rows, name_ids, total


def _ordered(rows: dict[str, Row], names: dict[str, str], by: GroupBy) -> list[Row]:
    for row in rows.values():
        row.label = names.get(row.key) or _fallback_label(row.key, by)
    return sorted(rows.values(), key=lambda r: (-r.priced.total, -r.priced.vcpu_hours, r.label))


def build(
    db: Session,
    tenant_ids: set[uuid.UUID] | None,
    start: datetime,
    end: datetime,
    by: GroupBy,
    now: datetime | None = None,
) -> tuple[list[Row], Priced]:
    found = build_report(db, tenant_ids, start, end, by, now)
    return found.rows, found.total


@dataclass
class Month:
    """One calendar month of a report: each organisation's cost with a Student behind it,
    and the unattributed cost on its own, so the two add up to the month's total."""

    start: datetime
    end: datetime
    total: Priced = field(default_factory=Priced)
    tenants: dict[uuid.UUID | None, Priced] = field(default_factory=dict)
    unattributed: Priced = field(default_factory=Priced)
    students: set[uuid.UUID] = field(default_factory=set)
    rows: list[Row] = field(default_factory=list)


@dataclass
class Report:
    rows: list[Row]
    total: Priced
    students: set[uuid.UUID] = field(default_factory=set)
    months: list[Month] | None = None
    changes: list[Card] = field(default_factory=list)
    tenant_names: dict[str, str] = field(default_factory=dict)


def segments(start: datetime, end: datetime, month_starts: list[datetime]) -> list[tuple[datetime, datetime]]:
    """``[start, end)`` cut at each month start inside it (the caller's calendar months)."""
    points = [start, *[m for m in month_starts if start < m < end], end]
    return list(zip(points, points[1:], strict=False))


def build_report(
    db: Session,
    tenant_ids: set[uuid.UUID] | None,
    start: datetime,
    end: datetime,
    by: GroupBy,
    now: datetime | None = None,
    month_starts: list[datetime] | None = None,
) -> Report:
    """The report; with ``month_starts`` also split month by month. The usage is derived
    once: each interval is cut at the month starts and each piece priced on its own, so a
    month equals the report of that month alone."""
    intervals = derive(db, tenant_ids, start, end, now)
    book = RateBook(db, tenant_ids)
    rows, name_ids, total = _group([(iv, price(book, iv)) for iv in intervals], by)
    students = {iv.user_id for iv in intervals if iv.user_id is not None}
    out = Report(rows=[], total=total, students=students)
    if month_starts is not None:
        out.months = []
        out.changes = book.changes(start, end)
        for a, b in segments(start, end, month_starts):
            month = Month(start=a, end=b)
            pieces = [(part, price(book, part)) for iv in intervals if (part := _clip(iv, a, b)) is not None]
            for iv, p in pieces:
                month.total.add(p)
                if iv.user_id is None:
                    month.unattributed.add(p)
                else:
                    month.tenants.setdefault(iv.tenant_id, Priced()).add(p)
                    month.students.add(iv.user_id)
            month_rows, month_ids, _ = _group(pieces, by)
            name_ids |= month_ids
            month.rows = list(month_rows.values())
            out.months.append(month)
        tenant_ids_seen = {str(t) for m in out.months for t in m.tenants if t is not None}
        out.tenant_names = _names(db, GroupBy.tenant, tenant_ids_seen, tenant_ids)
    names = _names(db, by, name_ids, tenant_ids)
    out.rows = _ordered(rows, names, by)
    for month in out.months or []:
        month.rows = _ordered({r.key: r for r in month.rows}, names, by)
    return out


def _clip(iv: Interval, start: datetime, end: datetime) -> Interval | None:
    a, b = max(iv.start, start), min(iv.end, end)
    return replace(iv, start=a, end=b) if b > a else None


def student_intervals(
    db: Session,
    tenant_ids: set[uuid.UUID] | None,
    user_id: uuid.UUID,
    start: datetime,
    end: datetime,
    now: datetime | None = None,
) -> list[tuple[Interval, Priced, list[Card]]]:
    """Each interval with its cost and the rate cards that priced it."""
    book = RateBook(db, tenant_ids)
    found = derive(db, tenant_ids, start, end, now, user_id=user_id)
    return [
        (iv, price(book, iv), book.cards_used(iv.tenant_id, iv.start, iv.end))
        for iv in sorted(found, key=lambda i: i.start)
    ]


CSV_COLUMNS = (
    "key",
    "label",
    "tenant_id",
    "vcpu_hours",
    "ram_gb_hours",
    "disk_gb_hours",
    "vm_hours",
    "cost_vcpu",
    "cost_ram",
    "cost_disk",
    "cost_vm",
    "cost_total",
    "currency",
    "unpriced_hours",
    "intervals",
    "open",
    "approximate",
    "size_unknown",
)


def to_csv(rows: list[Row], months: list[Month] | None = None) -> str:
    """One line per row; over more than one month, one line per row per month, with the
    month's start first."""
    buf = io.StringIO()
    w = csv.writer(buf)
    if months is not None and len(months) > 1:
        w.writerow(("month", *CSV_COLUMNS))
        for m in months:
            for r in m.rows:
                w.writerow([m.start.isoformat(), *_line(r)])
        return buf.getvalue()
    w.writerow(CSV_COLUMNS)
    for r in rows:
        w.writerow(_line(r))
    return buf.getvalue()


def _line(r: Row) -> list:
    p = r.priced
    return [
        r.key,
        _safe(r.label),
        r.tenant_id or "",
        f"{p.vcpu_hours:.2f}",
        f"{p.ram_gb_hours:.2f}",
        f"{p.disk_gb_hours:.2f}",
        f"{p.vm_hours:.2f}",
        f"{p.cost_vcpu:.2f}",
        f"{p.cost_ram:.2f}",
        f"{p.cost_disk:.2f}",
        f"{p.cost_vm:.2f}",
        f"{p.total:.2f}",
        p.currency,
        f"{p.unpriced_hours:.2f}",
        r.intervals,
        r.open,
        "yes" if r.approximate else "no",
        "yes" if r.size_unknown else "no",
    ]


def _safe(text: str) -> str:
    """No spreadsheet formula injection from a name a person typed. Some spreadsheets skip
    leading spaces before they look for a formula, so those are skipped here too."""
    return "'" + text if text[:1] in ("\t", "\r") or text.lstrip()[:1] in ("=", "+", "-", "@") else text


__all__ = [
    "GroupBy",
    "MAX_MONTHS",
    "Month",
    "Report",
    "Row",
    "UNATTRIBUTED",
    "build",
    "build_report",
    "in_scope",
    "segments",
    "student_intervals",
    "to_csv",
    "CSV_COLUMNS",
]
