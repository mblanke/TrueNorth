# Author: Marc-Andre Blanke
# Created: 2026-11-28T02:58:11Z
"""Usage and cost S1: per-Student cost from records that already exist, priced by rate card.

Allocated size x time held x the rate card in force. A lab is exact (provisioned to
destroyed); a class range is charged for its whole life (no power history yet) and a shared
one is split over the roll call; a range no Student owns is its own line, never dropped.
Admins only; a tenant admin sees their own tenant.
"""

from __future__ import annotations

import itertools
import uuid
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from _shared import real_tenant, real_user
from app.auth import get_current_user
from app.classes.models import Class, ClassRange, RollCallEntry
from app.course_releases.models import CourseRelease, CourseReleaseBlob
from app.lab_sessions.models import LabSession
from app.main import app as fastapi_app
from app.models import AuditLog, Course, Range, RangeState, Template, User, UserRole
from app.usage import RateCard
from app.usage.derive import CLASS_SEAT, CLASS_SHARED, LAB, UNATTRIBUTED, derive
from app.usage.rates import Card, RateBook

T0 = datetime(2026, 11, 2, 8, 0, tzinfo=UTC)
H = timedelta(hours=1)
TPL_YAML = (  # 2 VMs: 2+4 vCPU, 4+8 GB RAM, 60+100 GB disk
    "nodes:\n"
    "  - {id: ws, os: kali, specs: {cores: 2, memory_mb: 4096, disk_gb: 60}}\n"
    "  - {id: dc, os: windows, specs: {cores: 4, memory_mb: 8192, disk_gb: 100}}\n"
)


# ── pricing, no database ─────────────────────────────────────────────────────
def _card(at, vcpu=1.0, ram=0.0, disk=0.0, vm=0.0, cur="CAD"):
    return Card(effective_from=at, currency=cur, vcpu=vcpu, ram_gb=ram, disk_gb=disk, vm=vm)


def test_an_interval_crossing_a_price_change_is_split_there():
    book = RateBook.of({None: [_card(T0, vcpu=1.0), _card(T0 + 2 * H, vcpu=3.0)]})
    p = book.price(None, T0, T0 + 4 * H, vcpu=2, ram_gb=0, disk_gb=0, vms=0)
    assert p.vcpu_hours == pytest.approx(8)
    assert p.cost_vcpu == pytest.approx(2 * 2 * 1.0 + 2 * 2 * 3.0)
    assert p.currency == "CAD" and p.unpriced_hours == 0


def test_a_tenant_card_overrides_the_platform_default_from_its_start():
    t = uuid.uuid4()
    book = RateBook.of({None: [_card(T0, vcpu=1.0)], t: [_card(T0 + H, vcpu=5.0)]})
    p = book.price(t, T0, T0 + 3 * H, vcpu=1, ram_gb=0, disk_gb=0, vms=0)
    assert p.cost_vcpu == pytest.approx(1 * 1.0 + 2 * 5.0)
    assert book.price(uuid.uuid4(), T0, T0 + H, vcpu=1, ram_gb=0, disk_gb=0, vms=0).cost_vcpu == pytest.approx(1.0)


def test_time_before_any_card_is_counted_but_not_costed():
    book = RateBook.of({None: [_card(T0 + H, vcpu=1.0)]})
    p = book.price(None, T0, T0 + 2 * H, vcpu=1, ram_gb=0, disk_gb=0, vms=0)
    assert p.vcpu_hours == pytest.approx(2) and p.unpriced_hours == pytest.approx(1)
    assert p.cost_vcpu == pytest.approx(1.0)


def test_every_component_is_priced_and_disk_runs_while_compute_is_off():
    book = RateBook.of({None: [_card(T0, vcpu=0.01, ram=0.002, disk=0.0001, vm=0.05)]})
    p = book.price(None, T0, T0 + 10 * H, vcpu=6, ram_gb=12, disk_gb=160, vms=2)
    assert p.total == pytest.approx(10 * (6 * 0.01 + 12 * 0.002 + 160 * 0.0001 + 2 * 0.05))
    off = book.price(None, T0, T0 + 10 * H, vcpu=6, ram_gb=12, disk_gb=160, vms=2, compute=False)
    assert off.vcpu_hours == 0 and off.disk_gb_hours == pytest.approx(1600)


# ── fixtures ─────────────────────────────────────────────────────────────────
@contextmanager
def acting(who):
    fastapi_app.dependency_overrides[get_current_user] = lambda: who
    try:
        yield who
    finally:
        fastapi_app.dependency_overrides.pop(get_current_user, None)


def _student(db, tenant, name="ann") -> User:
    u = User(
        id=uuid.uuid4(),
        keycloak_id=f"kc-{uuid.uuid4().hex}",
        email=f"{name}-{uuid.uuid4().hex[:6]}@corp.test",
        display_name=name.title(),
        role=UserRole.student,
        tenant_id=tenant,
    )
    db.add(u)
    db.flush()
    return u


def _template(db, tenant, yaml=TPL_YAML) -> Template:
    t = Template(id=uuid.uuid4(), name=f"t-{uuid.uuid4().hex[:6]}", version="1.0", yaml=yaml, tenant_id=tenant)
    db.add(t)
    db.flush()
    return t


def _range(db, tenant, tpl, state=RangeState.running, created=T0) -> Range:
    r = Range(
        id=uuid.uuid4(),
        name=f"r-{uuid.uuid4().hex[:6]}",
        template_id=tpl.id,
        tenant_id=tenant,
        state=state,
        provisioner_backend="mock",
        created_at=created,
    )
    db.add(r)
    db.flush()
    return r


def _release(db, tenant, course) -> CourseRelease:
    sha = uuid.uuid4().hex * 2
    db.add(CourseReleaseBlob(sha256=sha, size=1, data=b"x"))
    db.flush()
    rel = CourseRelease(
        id=uuid.uuid4(),
        tenant_id=tenant,
        course_id=course.id,
        catalogue_code="c",
        arc2_code="a",
        run_id="r",
        slug=f"s-{uuid.uuid4().hex[:6]}",
        title="T",
        version=1,
        release_digest=sha,
        learner_digest=sha,
        platform_digest=sha,
        instructor_digest=sha,
        blob_sha256=sha,
        meta="{}",
    )
    db.add(rel)
    db.flush()
    return rel


@pytest.fixture
def world(db_session):
    db = db_session
    a, b = real_tenant(db, "cost-a"), real_tenant(db, "cost-b")
    course = Course(id=uuid.uuid4(), name="SOC Analyst", tenant_id=a.id)
    db.add(course)
    db.flush()
    rel = _release(db, a.id, course)
    tpl = _template(db, a.id)
    ann, bob, cat = _student(db, a.id, "ann"), _student(db, a.id, "bob"), _student(db, a.id, "cat")
    return {
        "db": db,
        "a": a.id,
        "b": b.id,
        "course": course,
        "rel": rel,
        "tpl": tpl,
        "ann": ann,
        "bob": bob,
        "cat": cat,
    }


# Each lab its own activity. Three random hex digits collided about once in 200 runs of this
# file: two of one Student's labs on the same release then broke uq_lab_session_key.
_ACTIVITY = itertools.count(1)


def _lab(w, user, start, end, state="destroyed", **kw) -> LabSession:
    db = w["db"]
    rng = _range(db, w["a"], w["tpl"], RangeState.destroyed if state == "destroyed" else RangeState.running)
    s = LabSession(
        id=uuid.uuid4(),
        tenant_id=w["a"],
        user_id=user.id,
        release_id=w["rel"].id,
        activity_id=f"mod_{next(_ACTIVITY):06d}",  # unique: (user, release, activity) is a key
        state=state,
        profile_id="p",
        profile_digest="0" * 64,
        backend="mock",
        range_id=rng.id,
        vcpu=4,
        ram_mb=8192,
        disk_gb=80,
        provisioning_at=start,
        ended_at=end,
        state_since=end or start,
        **kw,
    )
    db.add(s)
    db.flush()
    return s


def _class(w, start=T0) -> Class:
    db = w["db"]
    lead = real_user(db, UserRole.instructor, w["a"])
    cls = Class(
        id=uuid.uuid4(),
        tenant_id=w["a"],
        name="C201-26-04",
        course_id=w["course"].id,
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
        lead_instructor_id=uuid.UUID(lead.id),
        status="open",
    )
    db.add(cls)
    db.flush()
    return cls


def _entry(w, cls, user, joined, removed=None, status="signed_in") -> RollCallEntry:
    e = RollCallEntry(
        id=uuid.uuid4(),
        class_id=cls.id,
        tenant_id=w["a"],
        email=user.email if user else f"x-{uuid.uuid4().hex[:6]}@corp.test",
        user_id=user.id if user else None,
        status=status,
        joined_at=joined,
        removed_at=removed,
    )
    w["db"].add(e)
    w["db"].flush()
    return e


def _class_range(w, cls, kind, built, torn=None, entry=None) -> ClassRange:
    rng = _range(w["db"], w["a"], w["tpl"])
    cr = ClassRange(
        id=uuid.uuid4(),
        tenant_id=w["a"],
        class_id=cls.id,
        template_id=w["tpl"].id,
        kind=kind,
        entry_id=entry.id if entry else None,
        seat_key=str(entry.id) if entry else "shared",
        range_id=rng.id,
        builds=1,
        built_at=built,
        torn_down_at=torn,
    )
    w["db"].add(cr)
    w["db"].flush()
    return cr


def _hours(ivs, **match):
    return sum(
        (iv.end - iv.start).total_seconds() / 3600 for iv in ivs if all(getattr(iv, k) == v for k, v in match.items())
    )


# ── derivation ───────────────────────────────────────────────────────────────
def test_a_destroyed_lab_runs_from_provisioning_to_destroyed_and_is_exact(world):
    w = world
    _lab(w, w["ann"], T0, T0 + 3 * H)
    ivs = derive(w["db"], {w["a"]}, T0 - H, T0 + 10 * H, now=T0 + 20 * H)
    labs = [iv for iv in ivs if iv.source == LAB]
    assert len(labs) == 1 and labs[0].user_id == w["ann"].id and labs[0].course_id == w["course"].id
    assert labs[0].end - labs[0].start == 3 * H and labs[0].vcpu == 4 and labs[0].ram_gb == 8
    assert labs[0].vms == 2 and not labs[0].approximate and not labs[0].open
    # its range is the lab's: never counted a second time as unattributed
    assert not [iv for iv in ivs if iv.source == UNATTRIBUTED]


def test_a_live_lab_runs_to_now_and_is_clipped_to_the_period(world):
    w = world
    _lab(w, w["ann"], T0, None, state="active")
    ivs = derive(w["db"], {w["a"]}, T0 + H, T0 + 100 * H, now=T0 + 5 * H)
    (lab,) = [iv for iv in ivs if iv.source == LAB]
    assert lab.start == T0 + H and lab.end == T0 + 5 * H and lab.open


def test_a_lab_that_never_got_machines_costs_nothing(world):
    w = world
    s = _lab(w, w["ann"], None, None, state="failed")
    assert s.provisioning_at is None
    assert not [iv for iv in derive(w["db"], {w["a"]}, T0, T0 + H, now=T0 + H) if iv.source == LAB]


def test_a_seat_range_goes_to_its_student_and_an_unlinked_seat_is_unattributed(world):
    w = world
    cls = _class(w)
    e_ann = _entry(w, cls, w["ann"], T0)
    e_none = _entry(w, cls, None, T0, status="invited")
    _class_range(w, cls, "seat", T0, T0 + 4 * H, e_ann)
    _class_range(w, cls, "seat", T0, T0 + 4 * H, e_none)
    ivs = derive(w["db"], {w["a"]}, T0, T0 + 10 * H, now=T0 + 10 * H)
    assert _hours(ivs, source=CLASS_SEAT, user_id=w["ann"].id) == pytest.approx(4)
    seat = next(iv for iv in ivs if iv.source == CLASS_SEAT)
    assert seat.vcpu == 6 and seat.ram_gb == 12 and seat.disk_gb == 160 and seat.approximate
    assert seat.class_id == cls.id and seat.course_id == w["course"].id
    assert _hours(ivs, source=UNATTRIBUTED, class_id=cls.id) == pytest.approx(4)


def test_a_shared_range_is_split_over_the_roll_call_and_the_parts_add_up(world):
    w = world
    cls = _class(w)
    _entry(w, cls, w["ann"], T0)
    _entry(w, cls, w["bob"], T0 + 2 * H)  # joins after 2 h
    _entry(w, cls, w["cat"], T0, removed=T0 + 6 * H, status="removed")  # leaves at 6 h
    _entry(w, cls, _student(w["db"], w["a"], "dan"), T0, status="pending")  # pending: never on the roll call
    _class_range(w, cls, "shared", T0, T0 + 8 * H)
    ivs = [iv for iv in derive(w["db"], {w["a"]}, T0, T0 + 10 * H, now=T0 + 10 * H) if iv.class_id == cls.id]
    vcpu_h = {
        u: sum(iv.vcpu * (iv.end - iv.start).total_seconds() / 3600 for iv in ivs if iv.user_id == u)
        for u in (w["ann"].id, w["bob"].id, w["cat"].id)
    }
    # 0-2 h: ann, cat (3 vCPU each); 2-6 h: three (2 each); 6-8 h: ann, bob (3 each)
    assert vcpu_h[w["ann"].id] == pytest.approx(2 * 3 + 4 * 2 + 2 * 3)
    assert vcpu_h[w["bob"].id] == pytest.approx(4 * 2 + 2 * 3)
    assert vcpu_h[w["cat"].id] == pytest.approx(2 * 3 + 4 * 2)
    assert sum(vcpu_h.values()) == pytest.approx(6 * 8)  # the whole range, nothing lost
    assert all(iv.source == CLASS_SHARED for iv in ivs)


def test_shared_time_with_nobody_on_the_roll_call_stays_unattributed(world):
    w = world
    cls = _class(w)
    _entry(w, cls, w["ann"], T0 + 3 * H)
    _class_range(w, cls, "shared", T0, T0 + 4 * H)
    ivs = [iv for iv in derive(w["db"], {w["a"]}, T0, T0 + 10 * H, now=T0 + 10 * H) if iv.class_id == cls.id]
    assert _hours(ivs, source=UNATTRIBUTED) == pytest.approx(3)
    assert _hours(ivs, user_id=w["ann"].id) == pytest.approx(1)


def test_a_range_no_student_owns_is_its_own_line(world):
    w = world
    _range(w["db"], w["a"], w["tpl"], RangeState.running, created=T0)
    _range(w["db"], w["a"], w["tpl"], RangeState.created, created=T0)  # never built: nothing
    ivs = derive(w["db"], {w["a"]}, T0, T0 + 5 * H, now=T0 + 5 * H)
    (iv,) = [i for i in ivs if i.source == UNATTRIBUTED]
    assert iv.user_id is None and iv.approximate and iv.open and iv.end - iv.start == 5 * H


def test_another_tenants_usage_is_not_derived(world):
    w = world
    _range(w["db"], w["b"], _template(w["db"], w["b"]), RangeState.running, created=T0)
    assert derive(w["db"], {w["a"]}, T0, T0 + H, now=T0 + H) == []


# ── API ──────────────────────────────────────────────────────────────────────
@pytest.fixture
def priced(world, monkeypatch):
    w = world
    monkeypatch.setenv("PLATFORM_TENANT_ID", str(w["a"]))
    w["db"].add(
        RateCard(
            id=uuid.uuid4(),
            tenant_id=None,
            effective_from=T0 - 24 * H,
            currency="CAD",
            per_vcpu_hour=Decimal("0.01"),
            per_gb_ram_hour=Decimal("0.005"),
            per_gb_disk_hour=Decimal("0.0001"),
            per_vm_hour=Decimal("0"),
        )
    )
    _lab(w, w["ann"], T0, T0 + 10 * H)
    w["db"].commit()
    return w


def _q(**extra):
    return {"from": (T0 - H).isoformat(), "to": (T0 + 24 * H).isoformat(), **extra}


def test_an_admin_sees_cost_per_student(client, priced):
    w = priced
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        resp = client.get("/usage/cost", params=_q())
    assert resp.status_code == 200, resp.text
    body = resp.json()
    (row,) = [r for r in body["rows"] if r["key"] == str(w["ann"].id)]
    assert row["label"] == "Ann" and row["vcpu_hours"] == pytest.approx(40)
    # 10 h x (4 vCPU x 0.01 + 8 GB x 0.005 + 80 GB x 0.0001)
    assert row["cost_total"] == pytest.approx(round(10 * (0.04 + 0.04 + 0.008), 2))
    assert row["currency"] == "CAD" and not row["approximate"]
    assert body["totals"]["cost_total"] == pytest.approx(row["cost_total"])


def test_the_report_rolls_up_per_course_and_exports_csv(client, priced):
    w = priced
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        course = client.get("/usage/cost", params=_q(group_by="course")).json()
        csv = client.get("/usage/cost.csv", params=_q())
    assert course["rows"][0]["label"] == "SOC Analyst"
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert csv.text.splitlines()[0].startswith("key,label,tenant_id,vcpu_hours")
    assert "Ann" in csv.text


@pytest.mark.parametrize("role", [UserRole.instructor, UserRole.observer, UserRole.student, UserRole.range_ops])
def test_only_admins_see_what_a_student_costs(client, priced, role):
    w = priced
    with acting(real_user(w["db"], role, w["a"])):
        assert client.get("/usage/cost", params=_q()).status_code == 403
        assert client.get(f"/usage/cost/students/{w['ann'].id}", params=_q()).status_code == 403
        assert client.get("/usage/rate-cards").status_code == 403


def test_a_tenant_admin_sees_only_their_own_tenant(client, priced):
    w = priced
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        body = client.get("/usage/cost", params=_q()).json()
        assert all(r["tenant_id"] in (None, str(w["b"])) for r in body["rows"])
        assert not [r for r in body["rows"] if r["key"] == str(w["ann"].id)]
        assert client.get("/usage/cost", params=_q(tenant_id=str(w["a"]))).status_code == 403
        assert client.get(f"/usage/cost/students/{w['ann'].id}", params=_q()).status_code == 404


def test_the_platform_admin_sees_every_tenant_and_one_on_request(client, priced):
    w = priced
    _range(w["db"], w["b"], _template(w["db"], w["b"]), RangeState.running, created=T0)
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        tenants = {r["tenant_id"] for r in client.get("/usage/cost", params=_q()).json()["rows"]}
        only_b = client.get("/usage/cost", params=_q(tenant_id=str(w["b"]))).json()["rows"]
    assert {str(w["a"]), str(w["b"])} <= tenants
    assert only_b and all(r["tenant_id"] == str(w["b"]) for r in only_b)


def test_a_students_drill_down_lists_each_interval(client, priced):
    w = priced
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        body = client.get(f"/usage/cost/students/{w['ann'].id}", params=_q()).json()
    (iv,) = body["intervals"]
    assert iv["source"] == "lab" and iv["vcpu_hours"] == pytest.approx(40)
    assert body["totals"]["cost_total"] == iv["cost_total"]
    # Named for the page's drill-down; a lab has no class.
    assert iv["course_name"] == "SOC Analyst" and iv["class_name"] is None


def test_a_rate_card_is_added_audited_and_platform_wide_needs_the_platform_admin(client, priced, clock):
    w = priced
    card = {"effective_from": "2026-12-01T00:00:00-05:00", "per_vcpu_hour": "0.02", "currency": "CAD"}
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        assert client.post("/usage/rate-cards", json={**card, "platform_wide": True}).status_code == 403
        resp = client.post("/usage/rate-cards", json=card)
        assert resp.status_code == 201, resp.text
        assert resp.json()["tenant_id"] == str(w["b"])
        assert resp.json()["effective_from"].startswith("2026-12-01T05:00:00")
        listed = client.get("/usage/rate-cards").json()
    assert {c["tenant_id"] for c in listed} == {None, str(w["b"])}
    assert w["db"].query(AuditLog).filter(AuditLog.resource_type == "rate_card").count() == 1
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        assert client.post("/usage/rate-cards", json={**card, "platform_wide": True}).status_code == 201


def test_a_rate_card_refuses_a_time_with_no_zone_and_a_negative_rate(client, priced):
    w = priced
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        assert client.post("/usage/rate-cards", json={"effective_from": "2026-12-01T00:00:00"}).status_code == 422
        bad = {"effective_from": "2026-12-01T00:00:00Z", "per_vcpu_hour": "-1"}
        assert client.post("/usage/rate-cards", json=bad).status_code == 422


def test_from_must_be_before_to(client, priced):
    with acting(real_user(priced["db"], UserRole.admin, priced["a"])):
        resp = client.get("/usage/cost", params={"from": T0.isoformat(), "to": (T0 - H).isoformat()})
    assert resp.status_code == 422


# ── S2: the range state-event ledger (ADR 0021) ──────────────────────────────
from app.usage import (
    RangeStateEvent,  # noqa: E402
    ledger,  # noqa: E402
)


def _events_of(db, rid):
    return [
        (e.from_state, e.to_state, e.source)
        for e in db.query(RangeStateEvent).filter(RangeStateEvent.range_id == rid).order_by(RangeStateEvent.at).all()
    ]


def test_the_api_records_every_orm_state_change_of_a_range(world):
    w = world
    db = w["db"]
    r = _range(db, w["a"], w["tpl"], RangeState.created)
    db.flush()
    assert _events_of(db, r.id) == []  # created holds nothing: no event
    r.state = RangeState.destroying
    db.flush()
    r.state = RangeState.destroyed
    db.flush()
    assert _events_of(db, r.id)[-2:] == [("created", "destroying", "api"), ("destroying", "destroyed", "api")]
    ev = db.query(RangeStateEvent).filter(RangeStateEvent.range_id == r.id).first()
    assert ev.tenant_id == w["a"] and ev.at is not None


def test_a_range_created_in_a_live_state_records_where_it_started(world):
    w = world
    db = w["db"]
    r = Range(
        name="lab-x",
        template_id=w["tpl"].id,
        tenant_id=w["a"],
        state=RangeState.provisioning,
        provisioner_backend="mock",
    )
    db.add(r)
    db.flush()
    assert _events_of(db, r.id) == [(None, "provisioning", "api")]


def test_setting_the_same_state_again_records_nothing(world):
    w = world
    db = w["db"]
    r = _range(db, w["a"], w["tpl"], RangeState.running)
    n = len(_events_of(db, r.id))
    r.state = RangeState.running
    db.flush()
    assert len(_events_of(db, r.id)) == n


@pytest.mark.parametrize(
    ("state", "before", "settled", "pays"),
    [
        ("running", None, ledger.NOTHING, ledger.COMPUTE),
        ("stopped", None, ledger.NOTHING, ledger.DISK),
        ("destroyed", None, ledger.NOTHING, ledger.NOTHING),
        ("failed", "stopping", ledger.COMPUTE, ledger.COMPUTE),  # a failed stop: the VMs still run
        ("failed", "starting", ledger.DISK, ledger.DISK),  # a failed start: still off
        ("failed", "provisioning", ledger.COMPUTE, ledger.NOTHING),  # a failed build leaves nothing
    ],
)
def test_what_each_state_pays_for(state, before, settled, pays):
    assert ledger.charge(state, before, settled) == pays


def _event(db, rid, tenant, at, frm, to, source="worker"):
    db.add(
        RangeStateEvent(
            id=uuid.uuid4(), tenant_id=tenant, range_id=rid, from_state=frm, to_state=to, at=at, source=source
        )
    )
    db.flush()


def _seat_with_events(w, events, built=T0, torn=T0 + 10 * H):
    cls = _class(w)
    e = _entry(w, cls, w["ann"], T0)
    cr = _class_range(w, cls, "seat", built, torn, e)
    db = w["db"]
    db.query(RangeStateEvent).filter(RangeStateEvent.range_id == cr.range_id).delete()
    for at, frm, to, *src in events:
        _event(db, cr.range_id, w["a"], at, frm, to, *(src or ["worker"]))
    return cr


def _cut(w, cr, period_end=T0 + 20 * H):
    return [
        iv for iv in derive(w["db"], {w["a"]}, T0 - 5 * H, period_end, now=period_end) if iv.range_id == cr.range_id
    ]


def test_a_class_range_pays_compute_only_while_running_and_disk_while_stopped(world):
    w = world
    cr = _seat_with_events(
        w,
        [
            (T0, None, "provisioning"),
            (T0 + H, "provisioning", "ready"),
            (T0 + 3 * H, "ready", "stopping"),
            (T0 + 3 * H + timedelta(minutes=1), "stopping", "stopped"),
            (T0 + 7 * H, "stopped", "starting"),
            (T0 + 7 * H + timedelta(minutes=1), "starting", "running"),
            (T0 + 9 * H, "running", "destroying"),
            (T0 + 10 * H, "destroying", "destroyed"),
        ],
    )
    ivs = _cut(w, cr)
    on = sum((iv.end - iv.start).total_seconds() for iv in ivs if iv.compute) / 3600
    held = sum((iv.end - iv.start).total_seconds() for iv in ivs) / 3600
    off = 4 - 1 / 60  # stopping and starting pay compute: off from 3h01 (stopped) to 7h00 (starting)
    assert on == pytest.approx(10 - off)
    assert held == pytest.approx(10)
    assert all(iv.user_id == w["ann"].id and not iv.approximate for iv in ivs)
    book = RateBook.of({None: [_card(T0 - H, vcpu=1.0, disk=0.01)]})
    from app.usage.report import price

    cost = sum(price(book, iv).total for iv in ivs)
    assert cost == pytest.approx(6 * (10 - off) * 1.0 + 160 * 10 * 0.01)


def test_time_before_the_ledger_is_charged_all_on_and_marked_approximate(world):
    w = world
    cr = _seat_with_events(w, [(T0 + 4 * H, None, "stopped", "reconcile")])
    ivs = sorted(_cut(w, cr), key=lambda i: i.start)
    assert ivs[0].start == T0 and ivs[0].end == T0 + 4 * H and ivs[0].compute and ivs[0].approximate
    assert ivs[1].start == T0 + 4 * H and not ivs[1].compute and not ivs[1].approximate  # known from here on


def test_a_failed_build_pays_nothing_after_it_fails(world):
    w = world
    cr = _seat_with_events(w, [(T0, None, "provisioning"), (T0 + H, "provisioning", "failed")])
    ivs = _cut(w, cr)
    assert sum((iv.end - iv.start).total_seconds() for iv in ivs) / 3600 == pytest.approx(1)


def test_a_stopped_shared_range_splits_its_disk_over_the_roll_call(world):
    w = world
    cls = _class(w)
    _entry(w, cls, w["ann"], T0)
    _entry(w, cls, w["bob"], T0)
    cr = _class_range(w, cls, "shared", T0, T0 + 4 * H)
    db = w["db"]
    db.query(RangeStateEvent).filter(RangeStateEvent.range_id == cr.range_id).delete()
    _event(db, cr.range_id, w["a"], T0, None, "running")
    _event(db, cr.range_id, w["a"], T0 + 2 * H, "running", "stopped")
    ivs = [iv for iv in derive(db, {w["a"]}, T0, T0 + 4 * H, now=T0 + 4 * H) if iv.range_id == cr.range_id]
    vcpu_h = sum(iv.vcpu * (iv.end - iv.start).total_seconds() / 3600 for iv in ivs if iv.compute)
    disk_h = sum(iv.disk_gb * (iv.end - iv.start).total_seconds() / 3600 for iv in ivs)
    assert vcpu_h == pytest.approx(6 * 2) and disk_h == pytest.approx(160 * 4)
    assert {iv.user_id for iv in ivs} == {w["ann"].id, w["bob"].id}


def test_an_unattributed_range_is_cut_by_its_events_too(world):
    w = world
    db = w["db"]
    r = _range(db, w["a"], w["tpl"], RangeState.stopped, created=T0)
    db.query(RangeStateEvent).filter(RangeStateEvent.range_id == r.id).delete()
    _event(db, r.id, w["a"], T0, None, "running")
    _event(db, r.id, w["a"], T0 + H, "running", "stopped")
    ivs = [iv for iv in derive(db, {w["a"]}, T0, T0 + 5 * H, now=T0 + 5 * H) if iv.range_id == r.id]
    assert sum((iv.end - iv.start).total_seconds() for iv in ivs if iv.compute) / 3600 == pytest.approx(1)
    assert sum((iv.end - iv.start).total_seconds() for iv in ivs) / 3600 == pytest.approx(5)
    assert all(iv.source == UNATTRIBUTED and not iv.approximate for iv in ivs)


def test_the_drill_down_says_which_intervals_were_disk_only(client, priced):
    w = priced
    cls = _class(w)
    e = _entry(w, cls, w["bob"], T0)
    cr = _class_range(w, cls, "seat", T0, T0 + 4 * H, e)
    db = w["db"]
    db.query(RangeStateEvent).filter(RangeStateEvent.range_id == cr.range_id).delete()
    _event(db, cr.range_id, w["a"], T0, None, "running")
    _event(db, cr.range_id, w["a"], T0 + H, "running", "stopped")
    db.commit()
    with acting(real_user(db, UserRole.admin, w["a"])):
        body = client.get(f"/usage/cost/students/{w['bob'].id}", params=_q()).json()
    assert sorted(iv["compute"] for iv in body["intervals"]) == [False, True]


def _paid(ivs):
    on = sum((iv.end - iv.start).total_seconds() for iv in ivs if iv.compute) / 3600
    held = sum((iv.end - iv.start).total_seconds() for iv in ivs) / 3600
    return on, held


def test_a_failed_start_leaves_the_vms_off_so_it_pays_disk_only(world):
    w = world
    cr = _seat_with_events(
        w,
        [
            (T0, None, "running"),
            (T0 + 2 * H, "running", "stopped"),
            (T0 + 3 * H, "stopped", "starting"),
            (T0 + 4 * H, "starting", "failed"),
        ],
    )
    on, held = _paid(_cut(w, cr))
    assert on == pytest.approx(2 + 1)  # running 0-2 h, starting 3-4 h; off after the failed start
    assert held == pytest.approx(10)


def test_a_failed_stop_leaves_the_vms_running_so_it_pays_compute(world):
    w = world
    cr = _seat_with_events(
        w, [(T0, None, "running"), (T0 + 2 * H, "running", "stopping"), (T0 + 3 * H, "stopping", "failed")]
    )
    on, held = _paid(_cut(w, cr))
    assert on == pytest.approx(10) and held == pytest.approx(10)


def test_the_time_before_a_reconcile_event_is_the_approximate_part(world):
    w = world
    cr = _seat_with_events(w, [(T0, None, "running"), (T0 + 3 * H, "running", "stopped", "reconcile")])
    ivs = sorted(_cut(w, cr), key=lambda i: i.start)
    assert [(iv.end - iv.start, iv.compute, iv.approximate) for iv in ivs] == [
        (3 * H, True, True),  # the missed stop happened somewhere in here
        (7 * H, False, False),
    ]


def test_an_expired_state_set_to_the_same_value_records_nothing(world):
    w = world
    db = w["db"]
    r = _range(db, w["a"], w["tpl"], RangeState.running)
    db.commit()
    n = len(_events_of(db, r.id))
    db.expire(r, ["state"])
    r.state = RangeState.running
    db.flush()
    assert len(_events_of(db, r.id)) == n
    db.expire(r, ["state"])
    r.state = RangeState.stopping
    db.flush()
    assert _events_of(db, r.id)[-1] == ("running", "stopping", "api")


# ── tenancy and access: each filter has a test that fails without it ─────────
def _other_tenant(w) -> dict:
    """The same builders, pointed at tenant B (they read the tenant from ``w["a"]``)."""
    db = w["db"]
    course = Course(id=uuid.uuid4(), name="Other Course", tenant_id=w["b"])
    db.add(course)
    db.flush()
    return {**w, "a": w["b"], "course": course, "rel": _release(db, w["b"], course), "tpl": _template(db, w["b"])}


def _usage_in_b(w) -> User:
    """A lab, a class seat and a shared class range, all in tenant B. Returns B's Student."""
    wb = _other_tenant(w)
    bea = _student(w["db"], w["b"], "bea")
    _lab(wb, bea, T0, T0 + 2 * H)
    cls = _class(wb)
    entry = _entry(wb, cls, bea, T0)
    _class_range(wb, cls, "seat", T0, T0 + 3 * H, entry=entry)
    _class_range(wb, cls, "shared", T0, T0 + 3 * H)
    return bea


def test_another_tenants_labs_and_class_ranges_are_not_derived(world):
    w = world
    bea = _usage_in_b(w)
    assert derive(w["db"], {w["a"]}, T0, T0 + 5 * H, now=T0 + 5 * H) == []
    theirs = derive(w["db"], {w["b"]}, T0, T0 + 5 * H, now=T0 + 5 * H)
    assert {LAB, CLASS_SEAT, CLASS_SHARED} <= {iv.source for iv in theirs}
    assert {iv.user_id for iv in theirs if iv.source in (LAB, CLASS_SEAT)} == {bea.id}


def test_a_tenant_admin_never_reads_another_tenants_class_ranges(client, priced):
    w = priced
    _usage_in_b(w)
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        mine = client.get("/usage/cost", params=_q()).json()["rows"]
    assert mine and all(r["tenant_id"] in (None, str(w["b"])) for r in mine)
    # tenant A's admin is the platform admin here; a third tenant's admin is not
    c = real_tenant(w["db"], "cost-c")
    with acting(real_user(w["db"], UserRole.admin, c.id)):
        assert client.get("/usage/cost", params=_q()).json()["rows"] == []
        assert client.get("/usage/cost", params=_q(group_by="class")).json()["rows"] == []


@pytest.mark.parametrize("role", [UserRole.instructor, UserRole.observer, UserRole.student, UserRole.range_ops])
def test_only_admins_export_the_csv_or_add_a_rate_card(client, priced, role):
    w = priced
    with acting(real_user(w["db"], role, w["a"])):
        assert client.get("/usage/cost.csv", params=_q()).status_code == 403
        card = {"effective_from": "2026-12-01T00:00:00Z", "per_vcpu_hour": "0.02"}
        assert client.post("/usage/rate-cards", json=card).status_code == 403


def test_the_csv_holds_only_the_admins_own_tenant(client, priced):
    w = priced
    _usage_in_b(w)
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        csv = client.get("/usage/cost.csv", params=_q())
        assert client.get("/usage/cost.csv", params=_q(tenant_id=str(w["a"]))).status_code == 403
    assert csv.status_code == 200
    assert "Bea" in csv.text and "Ann" not in csv.text and str(w["a"]) not in csv.text


def test_a_tenant_admin_does_not_list_another_tenants_rate_cards(client, priced):
    w = priced
    for tenant in (w["a"], w["b"]):
        w["db"].add(RateCard(id=uuid.uuid4(), tenant_id=tenant, effective_from=T0, currency="CAD"))
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        listed = client.get("/usage/rate-cards").json()
    assert {c["tenant_id"] for c in listed} == {None, str(w["b"])}


def test_a_name_that_starts_like_a_formula_is_quoted_in_the_csv(client, priced):
    w = priced
    w["ann"].display_name = "=HYPERLINK(1)"
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        text = client.get("/usage/cost.csv", params=_q()).text
    assert ",'=HYPERLINK(1)," in text and ",=HYPERLINK(1)," not in text


@pytest.mark.parametrize("lead", ["=", "+", "-", "@", "\t", "\r"])
def test_every_formula_lead_character_is_quoted(lead):
    from app.usage.report import _safe

    assert _safe(lead + "x") == "'" + lead + "x" and _safe("x" + lead) == "x" + lead


# ── review findings (#554, #556): each rule has a test that fails without it ─
@pytest.fixture
def clock(monkeypatch):
    """The router's clock, pinned a day after the fixtures' usage."""
    now = T0 + 25 * H
    monkeypatch.setattr("app.usage.router._now", lambda: now)
    return now


def test_only_the_platform_admin_adds_a_card_that_starts_in_the_past(client, priced, clock):
    w = priced
    past = {"effective_from": (clock - 24 * H).isoformat(), "per_vcpu_hour": "0"}
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        resp = client.post("/usage/rate-cards", json=past)
        assert resp.status_code == 403 and "past" in resp.json()["detail"]
        ten_ago = {**past, "effective_from": (clock - timedelta(minutes=10)).isoformat()}
        assert client.post("/usage/rate-cards", json=ten_ago).status_code == 403
        # a browser's clock a little behind the server's is still "now"
        just_now = {**past, "effective_from": (clock - timedelta(minutes=2)).isoformat()}
        assert client.post("/usage/rate-cards", json=just_now).status_code == 201
        later = {**past, "effective_from": (clock + H).isoformat()}
        assert client.post("/usage/rate-cards", json=later).status_code == 201
    mine = w["db"].query(RateCard).filter(RateCard.tenant_id == w["b"]).all()
    assert len(mine) == 2
    with acting(real_user(w["db"], UserRole.admin, w["a"])):  # tenant A is the platform tenant here
        assert client.post("/usage/rate-cards", json={**past, "platform_wide": True}).status_code == 201
        assert client.post("/usage/rate-cards", json=past).status_code == 201


def test_a_small_disk_rate_keeps_its_figure(client, priced, clock):
    w = priced
    card = {"effective_from": (clock + H).isoformat(), "per_gb_disk_hour": "0.0000273973"}  # 0.02 a GB-month
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        resp = client.post("/usage/rate-cards", json=card)
        assert resp.status_code == 201, resp.text
        assert resp.json()["per_gb_disk_hour"] == "0.0000273973"  # written out, never an exponent
        assert float(resp.json()["per_gb_disk_hour"]) * 730 == pytest.approx(0.02, rel=1e-5)
        zero = client.post("/usage/rate-cards", json={"effective_from": (clock + 2 * H).isoformat()})
        assert zero.json()["per_gb_disk_hour"] == "0.0000000000"
        assert all("E" not in c["per_gb_disk_hour"] for c in client.get("/usage/rate-cards").json())
        too_fine = {**card, "per_vcpu_hour": "0.0000001"}
        assert client.post("/usage/rate-cards", json=too_fine).status_code == 422


def test_group_by_tenant_survives_a_range_with_no_tenant(client, priced):
    w = priced
    r = _range(w["db"], w["a"], w["tpl"])
    r.tenant_id = None
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        resp = client.get("/usage/cost", params=_q(group_by="tenant"))
    assert resp.status_code == 200, resp.text
    row = next(x for x in resp.json()["rows"] if x["key"] == "no-tenant:")
    assert row["label"] == "No organisation" and row["tenant_id"] is None


def test_a_seat_whose_range_was_never_built_costs_nothing(world):
    w = world
    db = w["db"]
    cls = _class(w)
    cr = _class_range(w, cls, "seat", T0, entry=_entry(w, cls, w["ann"], T0))
    rng = db.get(Range, cr.range_id)
    rng.state = RangeState.created
    db.flush()
    db.query(RangeStateEvent).filter(RangeStateEvent.range_id == rng.id).delete()
    db.flush()
    assert derive(db, {w["a"]}, T0, T0 + 100 * H, now=T0 + 100 * H) == []
    # once its build starts, it pays from there
    rng.state = RangeState.provisioning
    db.flush()
    db.query(RangeStateEvent).filter(RangeStateEvent.range_id == rng.id).delete()
    _event(db, rng.id, w["a"], T0 + 90 * H, "created", "provisioning")
    ivs = derive(db, {w["a"]}, T0, T0 + 100 * H, now=T0 + 100 * H)
    assert _hours(ivs, user_id=w["ann"].id) == pytest.approx(10)


@pytest.mark.parametrize("yaml", ["name: nothing\n", "nodes: []\n"])
def test_a_range_whose_template_declares_no_size_says_so(client, priced, yaml):
    w = priced
    _range(w["db"], w["a"], _template(w["db"], w["a"], yaml=yaml))
    w["db"].commit()
    ivs = derive(w["db"], {w["a"]}, T0 - H, T0 + 24 * H, now=T0 + 24 * H)
    assert [iv.size_known for iv in ivs if iv.source == UNATTRIBUTED] == [False]
    assert all(iv.size_known for iv in ivs if iv.source == LAB)
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        rows = client.get("/usage/cost", params=_q()).json()["rows"]
        csv_text = client.get("/usage/cost.csv", params=_q()).text
    flagged = {r["key"].split(":")[0]: r["size_unknown"] for r in rows}
    assert flagged == {str(w["ann"].id): False, "unattributed": True}
    assert csv_text.splitlines()[0].endswith(",approximate,size_unknown")
    assert {line.rsplit(",", 1)[1] for line in csv_text.splitlines()[1:]} == {"yes", "no"}


def test_another_tenants_student_and_nobody_get_the_same_answer(client, priced):
    w = priced
    bea = _usage_in_b(w)
    w["db"].commit()
    c = real_tenant(w["db"], "cost-c")
    with acting(real_user(w["db"], UserRole.admin, c.id)):
        foreign = client.get(f"/usage/cost/students/{bea.id}", params=_q())
        nobody = client.get(f"/usage/cost/students/{uuid.uuid4()}", params=_q())
    assert foreign.status_code == nobody.status_code == 404
    assert foreign.json() == nobody.json() == {"detail": "Student not found"}
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        assert client.get(f"/usage/cost/students/{bea.id}", params=_q()).status_code == 200


def test_the_drill_down_names_the_range_the_course_and_the_class(client, priced):
    w = priced
    cls = _class(w)
    cr = _class_range(w, cls, "seat", T0, T0 + 3 * H, entry=_entry(w, cls, w["ann"], T0))
    w["db"].get(Range, cr.range_id).name = "Seat range 7"
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        body = client.get(f"/usage/cost/students/{w['ann'].id}", params=_q()).json()
    seat = next(iv for iv in body["intervals"] if iv["source"] == "class_seat")
    assert (seat["range_name"], seat["course_name"], seat["class_name"]) == (
        "Seat range 7",
        "SOC Analyst",
        "C201-26-04",
    )


def test_names_come_only_from_the_callers_own_tenant(world):
    """The lookups carry their own tenant filter: an id from another tenant that reached
    them (a roll-call entry linked across tenants, say) would still get no name."""
    from app.usage import report
    from app.usage.router import _names

    w = world
    db = w["db"]
    wb = _other_tenant(w)
    bea = _student(db, w["b"], "bea")
    cls_b = _class(wb)
    rng_b = _range(db, w["b"], wb["tpl"])
    shared = Course(id=uuid.uuid4(), name="Shared Course", tenant_id=None)
    db.add(shared)
    db.flush()
    # A Student is named whatever tenant they are in today (one moved since still ran it).
    assert str(bea.id) in report._names(db, report.GroupBy.student, {str(bea.id)}, {w["a"]})
    theirs = {
        report.GroupBy.course: wb["course"].id,
        report.GroupBy.class_: cls_b.id,
        report.GroupBy.tenant: w["b"],
    }
    for by, their_id in theirs.items():
        assert report._names(db, by, {str(their_id)}, {w["a"]}) == {}, by
        assert str(their_id) in report._names(db, by, {str(their_id)}, {w["b"]})
        assert str(their_id) in report._names(db, by, {str(their_id)}, None)
    by_course = report._names(db, report.GroupBy.course, {str(shared.id)}, {w["a"]})
    assert by_course == {str(shared.id): "Shared Course"}

    class Iv:
        range_id, course_id, class_id = rng_b.id, wb["course"].id, cls_b.id

    assert _names(db, [Iv], {w["a"]}) == ({}, {}, {})
    assert [len(d) for d in _names(db, [Iv], {w["b"]})] == [1, 1, 1]


def test_a_lab_started_for_a_class_session_is_that_classes(world):
    from app.classes.models import ClassSession
    from app.scheduler.models import EventState, ScheduledEvent

    w = world
    db = w["db"]
    cls = _class(w)

    def booked(tenant) -> uuid.UUID:
        ev = ScheduledEvent(
            name="session", state=EventState.scheduled, tenant_id=tenant, start_time=T0, end_time=T0 + 3 * H
        )
        db.add(ev)
        db.flush()
        return ev.id

    event_id, other_event = booked(w["a"]), booked(w["b"])
    db.add(ClassSession(id=uuid.uuid4(), class_id=cls.id, event_id=event_id, tenant_id=w["a"]))
    theirs = _class(_other_tenant(w))
    db.add(ClassSession(id=uuid.uuid4(), class_id=theirs.id, event_id=other_event, tenant_id=w["b"]))
    _lab(w, w["ann"], T0, T0 + H, booking_id=event_id)
    _lab(w, w["ann"], T0 + 2 * H, T0 + 3 * H)
    _lab(w, w["ann"], T0 + 4 * H, T0 + 5 * H, booking_id=other_event)  # another tenant's session: no class
    db.flush()
    ivs = sorted(derive(db, {w["a"]}, T0, T0 + 9 * H, now=T0 + 9 * H), key=lambda i: i.start)
    assert [iv.class_id for iv in ivs] == [cls.id, None, None]


@pytest.mark.parametrize("name", [" =1+1", "   @SUM(A1)", "  -2"])
def test_a_formula_behind_leading_spaces_is_quoted_too(name):
    from app.usage.report import _safe

    assert _safe(name) == "'" + name
    assert _safe(" plain name") == " plain name" and _safe("a=b") == "a=b"


def test_a_torn_down_seat_and_a_deleted_range_before_the_period_are_not_loaded(world):
    """The loaders themselves leave them out (the clip would hide them either way)."""
    from app.usage.derive import _Sizes, class_intervals, other_range_intervals

    w = world
    db = w["db"]
    cls = _class(w)
    _class_range(w, cls, "seat", T0, T0 + 2 * H, entry=_entry(w, cls, w["ann"], T0))
    for r in db.query(Range).all():
        r.deleted_at = T0 + 2 * H
    _range(db, w["a"], w["tpl"]).deleted_at = T0 + 2 * H
    db.flush()
    late, end = T0 + 3 * H, T0 + 9 * H
    assert class_intervals(db, {w["a"]}, late, end, end, _Sizes(db)) == []
    assert other_range_intervals(db, {w["a"]}, late, end, end, _Sizes(db)) == []
    assert class_intervals(db, {w["a"]}, T0 + H, end, end, _Sizes(db)) != []
    assert other_range_intervals(db, {w["a"]}, T0 + H, end, end, _Sizes(db)) != []


def test_a_student_with_no_row_but_with_history_is_still_readable(client, priced, monkeypatch):
    """A Student whose row is gone: their usage in the caller's tenant answers, not 404."""
    from app.usage import report
    from app.usage.rates import Priced

    w = priced
    ghost = uuid.uuid4()
    (iv,) = [i for i in derive(w["db"], {w["a"]}, T0 - H, T0 + 24 * H, now=T0 + 24 * H) if i.user_id == w["ann"].id]
    monkeypatch.setattr(report, "student_intervals", lambda *a, **k: [(iv, Priced(), [])])
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        resp = client.get(f"/usage/cost/students/{ghost}", params=_q())
    assert resp.status_code == 200 and len(resp.json()["intervals"]) == 1


# ── the rest of #554: retiring a card, another tenant's card, lower bounds ───
def test_a_return_to_the_default_ends_a_tenants_own_price_from_its_date():
    t = uuid.uuid4()
    back = Card(effective_from=T0 + 2 * H, currency="CAD", vcpu=0, ram_gb=0, disk_gb=0, vm=0, use_default=True)
    book = RateBook.of({None: [_card(T0, vcpu=1.0)], t: [_card(T0, vcpu=5.0), back, _card(T0 + 3 * H, vcpu=7.0)]})
    p = book.price(t, T0, T0 + 4 * H, vcpu=1, ram_gb=0, disk_gb=0, vms=0)
    assert p.cost_vcpu == pytest.approx(2 * 5.0 + 1 * 1.0 + 1 * 7.0)
    assert p.unpriced_hours == 0
    # with no platform default to return to, that time is unpriced, not free
    alone = RateBook.of({t: [_card(T0, vcpu=5.0), back]})
    q = alone.price(t, T0, T0 + 4 * H, vcpu=1, ram_gb=0, disk_gb=0, vms=0)
    assert q.cost_vcpu == pytest.approx(10.0) and q.unpriced_hours == pytest.approx(2)


def test_a_tenant_admin_retires_their_card_and_pays_the_default_again(client, priced, clock):
    w = priced
    _usage_in_b(w)
    w["db"].add(RateCard(id=uuid.uuid4(), tenant_id=w["b"], effective_from=T0 - H, per_vcpu_hour=Decimal("1")))
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        dear = client.get("/usage/cost", params=_q()).json()["totals"]["cost_vcpu"]
        back = {"effective_from": clock.isoformat(), "use_default": True, "per_vcpu_hour": "9"}
        resp = client.post("/usage/rate-cards", json=back)
        assert resp.status_code == 201, resp.text
        assert resp.json()["use_default"] is True and float(resp.json()["per_vcpu_hour"]) == 0
        assert (
            client.post("/usage/rate-cards", json={**back, "effective_from": (clock - 24 * H).isoformat()}).status_code
            == 403
        )
        assert client.get("/usage/cost", params=_q()).json()["totals"]["cost_vcpu"] == dear  # the past keeps its price
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        both = {**back, "platform_wide": True}
        assert client.post("/usage/rate-cards", json=both).status_code == 422
    log = w["db"].query(AuditLog).filter(AuditLog.resource_type == "rate_card").one()
    assert "returns to the platform default" in log.detail and log.tenant_id == w["b"]


def test_only_the_platform_admin_adds_a_card_for_another_tenant(client, priced, clock):
    w = priced
    card = {"effective_from": (clock - 24 * H).isoformat(), "per_vcpu_hour": "0.5", "tenant_id": str(w["b"])}
    c = real_tenant(w["db"], "cost-c")
    with acting(real_user(w["db"], UserRole.admin, c.id)):
        resp = client.post("/usage/rate-cards", json={**card, "effective_from": (clock + H).isoformat()})
        assert resp.status_code == 403 and "another tenant" in resp.json()["detail"]
        # a tenant that does not exist answers the same: the route does not say which ids are real
        nobody = {**card, "tenant_id": str(uuid.uuid4()), "effective_from": (clock + H).isoformat()}
        again = client.post("/usage/rate-cards", json=nobody)
        assert (again.status_code, again.json()) == (resp.status_code, resp.json())
        own = {**card, "tenant_id": str(c.id), "effective_from": (clock + H).isoformat()}
        assert client.post("/usage/rate-cards", json=own).json()["tenant_id"] == str(c.id)
    assert w["db"].query(RateCard).filter(RateCard.tenant_id == w["b"]).count() == 0
    with acting(real_user(w["db"], UserRole.admin, w["a"])):  # the platform tenant here
        resp = client.post("/usage/rate-cards", json=card)  # another tenant's, and in the past
        assert resp.status_code == 201 and resp.json()["tenant_id"] == str(w["b"])
        assert client.post("/usage/rate-cards", json={**card, "tenant_id": str(uuid.uuid4())}).status_code == 404
        assert client.post("/usage/rate-cards", json={**card, "platform_wide": True}).status_code == 422
    log = w["db"].query(AuditLog).filter(AuditLog.resource_type == "rate_card", AuditLog.tenant_id == w["b"]).one()
    assert f"tenant {w['b']}" in log.detail


def test_labs_that_ended_before_the_period_are_not_loaded(world):
    """The loader's filter keeps exactly what its end rule would end after the start."""
    from app.usage.derive import _Sizes, lab_intervals

    w = world
    db = w["db"]
    late, end = T0 + 10 * H, T0 + 20 * H
    gone = _lab(w, w["ann"], T0, T0 + 2 * H)  # destroyed before the period
    held = _lab(w, w["ann"], T0, T0 + 2 * H)  # ended early, but torn down inside it
    held.state_since = T0 + 12 * H
    bare = _lab(w, w["ann"], T0, T0 + 12 * H)  # no state_since: the end falls back to ended_at
    bare.state_since = None
    early = _lab(w, w["ann"], T0, T0 + 2 * H)  # the same, ended before the period
    early.state_since = None
    live = _lab(w, w["ann"], T0, None, state="active")  # still holding machines
    done = _lab(w, w["ann"], T0, T0 + 3 * H, state="not-a-state")  # neither terminal nor holding: ended_at
    odd = _lab(w, w["ann"], T0, None, state="not-a-state")  # no end at all: runs to now
    db.flush()

    def loaded(start):
        return {iv.source_id for iv in lab_intervals(db, {w["a"]}, start, end, end, _Sizes(db))}

    assert loaded(late) == {held.id, live.id, odd.id, bare.id}
    assert loaded(T0 + H) == {gone.id, held.id, live.id, done.id, odd.id, bare.id, early.id}
    # nothing the filter drops would have reached the period
    everything = lab_intervals(db, {w["a"]}, T0 - H, end, end, _Sizes(db))
    assert {iv.source_id for iv in everything if iv.end > late} == loaded(late)


def test_a_stored_return_to_the_default_is_priced_at_the_default(client, priced):
    w = priced
    _usage_in_b(w)  # tenant B: a lab T0..T0+2h (4 vCPU), a seat and a shared range T0..T0+3h
    db = w["db"]
    db.add(RateCard(id=uuid.uuid4(), tenant_id=w["b"], effective_from=T0 - H, per_vcpu_hour=Decimal("1")))
    db.commit()
    with acting(real_user(db, UserRole.admin, w["b"])):
        own_price = client.get("/usage/cost", params=_q()).json()["totals"]
        db.add(RateCard(id=uuid.uuid4(), tenant_id=w["b"], effective_from=T0 + H, use_default=True))
        db.commit()
        after = client.get("/usage/cost", params=_q()).json()["totals"]
    hours = own_price["vcpu_hours"]
    assert own_price["cost_vcpu"] == pytest.approx(hours * 1.0)
    # the first hour at the tenant's 1.00, the rest at the platform default's 0.01: not at zero
    first_hour = 4 + 6 + 6  # the lab's 4 vCPU, the seat's 6 and the shared range's 6
    assert after["cost_vcpu"] == pytest.approx(first_hour * 1.0 + (hours - first_hour) * 0.01, abs=0.01)
    assert after["cost_ram"] > 0 and after["unpriced_hours"] == 0


def test_two_cards_from_the_same_instant_the_later_one_wins():
    t = uuid.uuid4()
    back = Card(effective_from=T0, currency="CAD", vcpu=0, ram_gb=0, disk_gb=0, vm=0, use_default=True)
    book = RateBook.of({None: [_card(T0 - H, vcpu=1.0)], t: [_card(T0, vcpu=5.0), back]})
    assert book.price(t, T0, T0 + H, vcpu=1, ram_gb=0, disk_gb=0, vms=0).cost_vcpu == pytest.approx(1.0)
    book = RateBook.of({None: [_card(T0 - H, vcpu=1.0)], t: [back, _card(T0, vcpu=5.0)]})
    assert book.price(t, T0, T0 + H, vcpu=1, ram_gb=0, disk_gb=0, vms=0).cost_vcpu == pytest.approx(5.0)


def test_one_students_derivation_is_what_the_full_one_gives_them(world):
    w = world
    db = w["db"]
    bob, cyd = _student(db, w["a"], "bob"), _student(db, w["a"], "cyd")
    dee, eve = _student(db, w["a"], "dee"), _student(db, w["a"], "eve")
    _lab(w, w["ann"], T0, T0 + 2 * H)
    _lab(w, bob, T0 + H, T0 + 4 * H)
    cls = _class(w)
    ea, eb = _entry(w, cls, w["ann"], T0), _entry(w, cls, bob, T0 + H, removed=T0 + 3 * H)
    _class_range(w, cls, "seat", T0, T0 + 5 * H, entry=ea)
    _class_range(w, cls, "seat", T0, T0 + 5 * H, entry=eb)
    _class_range(w, cls, "shared", T0, T0 + 6 * H)
    other = _class(w)
    _entry(w, other, cyd, T0)
    _class_range(w, other, "shared", T0, T0 + 2 * H)
    _range(db, w["a"], w["tpl"])  # nobody's
    # the awkward entries: pending (never counts), forfeited part-way, no account yet, and a
    # seat whose range was never built
    _entry(w, cls, dee, T0, status="pending")
    gone = _entry(w, cls, eve, T0, status="forfeited")
    gone.forfeited_at = T0 + 2 * H
    _class_range(w, cls, "seat", T0, T0 + 5 * H, entry=_entry(w, cls, None, T0))
    unbuilt = _class_range(w, cls, "seat", T0, T0 + 5 * H, entry=gone)
    db.get(Range, unbuilt.range_id).state = RangeState.created
    db.flush()
    db.query(RangeStateEvent).filter(RangeStateEvent.range_id == unbuilt.range_id).delete()
    _usage_in_b(w)  # and another tenant's, for the platform administrator's scope
    db.flush()
    for scope in ({w["a"]}, None):
        args = (db, scope, T0 - H, T0 + 9 * H)
        full = derive(*args, now=T0 + 9 * H)
        if scope:
            assert {iv.user_id for iv in full} == {w["ann"].id, bob.id, cyd.id, eve.id, None}
        for u in (w["ann"], bob, cyd, dee, eve):
            mine = derive(*args, now=T0 + 9 * H, user_id=u.id)
            want = [iv for iv in full if iv.user_id == u.id]
            assert set(mine) == set(want) and len(mine) == len(want), u.display_name
            assert bool(mine) == (u is not dee), u.display_name
        assert derive(*args, now=T0 + 9 * H, user_id=uuid.uuid4()) == []


def test_one_students_derivation_reads_only_their_own_labs_and_classes(world, monkeypatch):
    from app.usage import derive as d

    w = world
    db = w["db"]
    bob = _student(db, w["a"], "bob")
    _lab(w, w["ann"], T0, T0 + 2 * H)
    theirs = _lab(w, bob, T0, T0 + 2 * H)
    cls = _class(w)
    _class_range(w, cls, "seat", T0, T0 + 5 * H, entry=_entry(w, cls, w["ann"], T0))
    db.flush()
    seen = {}
    for name in ("lab_intervals", "class_intervals", "other_range_intervals"):
        real = getattr(d, name)

        def spy(*a, _real=real, _name=name, **k):
            out = _real(*a, **k)
            seen[_name] = out
            return out

        monkeypatch.setattr(d, name, spy)
    d.derive(db, {w["a"]}, T0 - H, T0 + 9 * H, now=T0 + 9 * H, user_id=bob.id)
    assert [iv.source_id for iv in seen["lab_intervals"]] == [theirs.id]
    assert seen["class_intervals"] == [] and "other_range_intervals" not in seen


# ── #560: an inactive tenant ────────────────────────────────────────────────
def test_an_inactive_tenant_only_gets_a_price_that_starts_in_the_past(client, priced, clock):
    w = priced
    db = w["db"]
    gone = real_tenant(db, "cost-gone")
    gone.is_active = False
    db.commit()
    minute = timedelta(minutes=1)
    card = {"per_vcpu_hour": "0.5", "tenant_id": str(gone.id)}

    def post(body, start):
        return client.post("/usage/rate-cards", json={**body, "effective_from": start.isoformat()})

    with acting(real_user(db, UserRole.admin, w["a"])):  # the platform tenant here
        # later, now, and inside the clock allowance: none of them corrects history
        for start in (clock + H, clock, clock - 2 * minute):
            resp = post(card, start)
            assert resp.status_code == 409 and "inactive" in resp.json()["detail"], start
        assert db.query(RateCard).filter(RateCard.tenant_id == gone.id).count() == 0
        resp = post(card, clock - H)
        assert resp.status_code == 201 and resp.json()["tenant_id"] == str(gone.id)
        # ending its price is allowed from any date
        assert post({**card, "use_default": True}, clock + H).status_code == 201
        # an active tenant is priced from any date, as before
        assert post({**card, "tenant_id": str(w["b"])}, clock + H).status_code == 201
    # its own admin cannot back-date, so can set no price at all: there is no gap between the two rules
    with acting(real_user(db, UserRole.admin, gone.id)):
        own = {"per_vcpu_hour": "0.5"}
        assert [post(own, at).status_code for at in (clock + H, clock, clock - 2 * minute)] == [409, 409, 409]
        assert [post(own, at).status_code for at in (clock - 6 * minute, clock - H)] == [403, 403]
        assert post({**own, "use_default": True}, clock + H).status_code == 201
    assert db.query(RateCard).filter(RateCard.tenant_id == gone.id, RateCard.use_default.is_(False)).count() == 1
    # and a tenant admin naming it learns nothing: 403 as for any other tenant, before any lookup
    with acting(real_user(db, UserRole.admin, w["b"])):
        resp = post(card, clock + H)
        assert resp.status_code == 403 and "another tenant" in resp.json()["detail"]


def test_the_tenant_list_says_which_organisations_are_inactive(client, priced):
    """#560 page half: the rate-card page leaves inactive organisations out of "Applies to"."""
    w = priced
    db = w["db"]
    gone = real_tenant(db, "cost-gone-list")
    gone.is_active = False
    db.commit()
    with acting(real_user(db, UserRole.admin, w["a"])):  # the platform tenant here
        resp = client.get("/tenants")
    assert resp.status_code == 200
    active = {t["id"]: t["is_active"] for t in resp.json()}
    assert active[str(gone.id)] is False
    assert active[str(w["b"])] is True


# ── #559: a scheduled card cancelled at its own instant, through the database ──
@pytest.mark.parametrize("return_added_later", [True, False])
def test_a_return_at_a_cards_own_instant_wins_only_if_added_later(client, priced, return_added_later):
    w = priced
    _usage_in_b(w)  # tenant B: usage from T0; the platform default prices a vCPU-hour at 0.01
    db = w["db"]
    start = (T0 + H).replace(microsecond=123456)  # the API keeps microseconds
    first, second = T0 - 2 * H, T0 - H
    db.add(
        RateCard(
            id=uuid.uuid4(),
            tenant_id=w["b"],
            effective_from=start,
            per_vcpu_hour=Decimal("1"),
            created_at=first if return_added_later else second,
        )
    )
    db.add(
        RateCard(
            id=uuid.uuid4(),
            tenant_id=w["b"],
            effective_from=start,
            use_default=True,
            created_at=second if return_added_later else first,
        )
    )
    # the wrong way round on purpose: the order must come from created_at, not from insertion
    db.commit()
    with acting(real_user(db, UserRole.admin, w["b"])):
        totals = client.get("/usage/cost", params=_q()).json()["totals"]
        listed = [c["use_default"] for c in client.get("/usage/rate-cards").json() if c["tenant_id"] == str(w["b"])]
    at_default = totals["vcpu_hours"] * 0.01
    if return_added_later:
        assert totals["cost_vcpu"] == pytest.approx(at_default, abs=0.01)  # the card never took effect
    else:
        assert totals["cost_vcpu"] > at_default + 1
    assert listed == [return_added_later, not return_added_later]  # newest first, as the page reads it


# ── #566: the period month by month ──────────────────────────────────────────
def _months(**extra):
    """Three "months" cut at T0+4h and T0+12h: the API cuts wherever the page says."""
    return _q(month_start=[(T0 + 4 * H).isoformat(), (T0 + 12 * H).isoformat()], **extra)


def _card_at(db, at, tenant=None, vcpu="0.03"):
    db.add(
        RateCard(
            id=uuid.uuid4(),
            tenant_id=tenant,
            effective_from=at,
            currency="CAD",
            per_vcpu_hour=Decimal(vcpu),
            per_gb_ram_hour=Decimal("0.005"),
            per_gb_disk_hour=Decimal("0.0001"),
            per_vm_hour=Decimal("0"),
        )
    )


@pytest.fixture
def busy(priced, clock):
    """Tenant A: Ann's lab T0..T0+10h, Bob's T0+2h..T0+20h and a range no Student owns.
    Tenant B: Bea's lab, class seat and shared range, all over by T0+3h."""
    w = priced
    _lab(w, w["bob"], T0 + 2 * H, T0 + 20 * H)
    _range(w["db"], w["a"], w["tpl"], RangeState.running, created=T0)
    w["bea"] = _usage_in_b(w)
    w["db"].commit()
    return w


def _starts(months):
    return [m["period_from"][:19] for m in months]


CUTS = [(T0 - H).isoformat()[:19], (T0 + 4 * H).isoformat()[:19], (T0 + 12 * H).isoformat()[:19]]


def test_the_months_add_up_and_each_equals_its_own_report(client, busy):
    w = busy
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        body = client.get("/usage/cost", params=_months()).json()
        alone = [
            client.get("/usage/cost", params={"from": m["period_from"], "to": m["period_to"]}).json()["totals"]
            for m in body["months"]
        ]
    months = body["months"]
    assert _starts(months) == CUTS
    for m, own in zip(months, alone, strict=True):
        assert m["totals"]["cost_total"] == pytest.approx(own["cost_total"], abs=0.01)
        assert m["totals"]["vcpu_hours"] == pytest.approx(own["vcpu_hours"])
        # the organisations and the unattributed part are a partition of the month
        parts = sum(t["cost_total"] for t in m["tenants"]) + m["unattributed"]["cost_total"]
        assert parts == pytest.approx(m["totals"]["cost_total"], abs=0.02)
    assert sum(m["totals"]["cost_total"] for m in months) == pytest.approx(body["totals"]["cost_total"], abs=0.03)
    assert months[0]["unattributed"]["cost_total"] > 0  # the range no Student owns stays on its own
    assert {t["label"] for t in months[0]["tenants"]} == {"cost-a", "cost-b"}
    # Students: Ann, Bob and Bea; then Ann and Bob; then Bob. The period counts each once.
    assert [m["students"] for m in months] == [3, 2, 1]
    assert body["students"] == 3


def test_a_month_split_by_a_card_change_prices_each_side_and_the_drill_down_names_both(client, busy):
    w = busy
    _card_at(w["db"], T0 + 6 * H)  # the platform default: a vCPU-hour from 0.01 to 0.03
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        body = client.get("/usage/cost", params=_months()).json()
        mid = body["months"][1]
        own = client.get("/usage/cost", params={"from": mid["period_from"], "to": mid["period_to"]}).json()
        drill = client.get(f"/usage/cost/students/{w['ann'].id}", params=_q()).json()
    assert [(c["effective_from"][:19], c["tenant_id"]) for c in body["card_changes"]] == [
        ((T0 + 6 * H).isoformat()[:19], None)
    ]
    # T0+4h to T0+12h, 2 h at 0.01 then the rest at 0.03: Ann (4 vCPU, to T0+10h), Bob
    # (4 vCPU) and the range no Student owns (6 vCPU)
    before, after = (4 + 4 + 6) * 2 * 0.01, (4 * 4 + 4 * 6 + 6 * 6) * 0.03
    assert mid["totals"]["cost_vcpu"] == pytest.approx(before + after, abs=0.01)
    assert mid["totals"]["cost_vcpu"] == pytest.approx(own["totals"]["cost_vcpu"], abs=0.01)
    (iv,) = drill["intervals"]
    assert [c["effective_from"][:19] for c in iv["priced_by"]] == [
        (T0 - 24 * H).isoformat()[:19],
        (T0 + 6 * H).isoformat()[:19],
    ]
    assert all(c["tenant_id"] is None for c in iv["priced_by"])


def test_a_tenant_admin_gets_only_their_own_organisation_and_cards(client, busy):
    w = busy
    _card_at(w["db"], T0 + 5 * H, tenant=w["a"])  # tenant A's own: never shown to B
    _card_at(w["db"], T0 + 6 * H)  # the platform default: B pays it, so B sees it
    _card_at(w["db"], T0 + 7 * H, tenant=w["b"])
    w["db"].add(RateCard(id=uuid.uuid4(), tenant_id=w["b"], effective_from=T0 + 8 * H, use_default=True))
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["b"])):
        body = client.get("/usage/cost", params=_months()).json()
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        only_b = client.get("/usage/cost", params=_months(tenant_id=str(w["b"]))).json()
        every = client.get("/usage/cost", params=_months()).json()
    for seen in (body, only_b):
        assert {t["tenant_id"] for m in seen["months"] for t in m["tenants"]} == {str(w["b"])}
        assert [(c["tenant_id"], c["use_default"]) for c in seen["card_changes"]] == [
            (None, False),
            (str(w["b"]), False),
            (str(w["b"]), True),  # B's return to the default
        ]
        assert seen["students"] == 1  # Bea
    assert [c["tenant_id"] for c in every["card_changes"]] == [str(w["a"]), None, str(w["b"]), str(w["b"])]


@pytest.mark.parametrize(
    "starts",
    [
        [(T0 + 12 * H).isoformat(), (T0 + 4 * H).isoformat()],  # out of order
        [(T0 + 4 * H).isoformat(), (T0 + 4 * H).isoformat()],  # twice
        [(T0 - 2 * H).isoformat()],  # before the period
        [(T0 + 24 * H).isoformat()],  # at its end
        [(T0 + 4 * H).replace(tzinfo=None).isoformat()],  # no zone
        [(T0 + i * H / 4).isoformat() for i in range(1, 26)],  # too many (each one valid)
    ],
)
def test_month_starts_must_be_zoned_in_order_and_inside_the_period(client, priced, starts):
    w = priced
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        assert client.get("/usage/cost", params=_q(month_start=starts)).status_code == 422
        assert client.get("/usage/cost.csv", params=_q(month_start=starts)).status_code == 422


def test_without_month_starts_the_report_is_as_before(client, busy):
    w = busy
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        body = client.get("/usage/cost", params=_q()).json()
    assert body["months"] is None and body["students"] is None and body["card_changes"] == []


def test_the_csv_has_a_month_column_only_when_the_period_spans_months(client, busy):
    w = busy
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        split = client.get("/usage/cost.csv", params=_months()).text.splitlines()
        plain = client.get("/usage/cost.csv", params=_q()).text.splitlines()
    assert split[0].startswith("month,key,label,tenant_id")
    assert plain[0].startswith("key,label")
    bob = [line for line in split if ",Bob," in line]
    assert [line.split(",")[0][:19] for line in bob] == CUTS


def test_segments_cut_only_at_month_starts_inside_the_period():
    from app.usage.report import segments

    cuts = segments(T0, T0 + 10 * H, [T0 - H, T0, T0 + 4 * H, T0 + 10 * H, T0 + 11 * H])
    assert cuts == [(T0, T0 + 4 * H), (T0 + 4 * H, T0 + 10 * H)]


def test_the_cards_that_priced_an_interval_are_each_named_once():
    t = uuid.uuid4()
    base = _card(T0 - H, vcpu=1.0)
    back = Card(effective_from=T0 + 2 * H, currency="CAD", vcpu=0, ram_gb=0, disk_gb=0, vm=0, use_default=True)
    own = Card(effective_from=T0 + H, currency="CAD", vcpu=5, ram_gb=0, disk_gb=0, vm=0, tenant_id=t)
    book = RateBook.of({None: [base], t: [own, back]})
    # the default, the tenant's own, then back on the default: named in that order
    assert book.cards_used(t, T0, T0 + 4 * H) == [base, own, base]
    assert book.cards_used(t, T0, T0 + H) == [base]  # no change inside
    # the platform default changes while the tenant's own card is in force: still one card
    later = _card(T0 + H + H / 2, vcpu=2.0)
    book = RateBook.of({None: [base, later], t: [own, back]})
    assert book.cards_used(t, T0 + H, T0 + 2 * H) == [own]
    assert book.cards_used(t, T0 + 3 * H, T0 + 4 * H) == [later]  # back on the default, which changed
    assert book.cards_used(t, T0, T0) == []


def test_a_shared_class_range_split_over_its_roll_call_crosses_a_month_start(client, priced, clock):
    """A shared range held across a month start: each month equals that month's own report,
    and each Student on the roll call counts in both months."""
    w = priced
    cls = _class(w)
    _entry(w, cls, w["bob"], T0)
    _entry(w, cls, w["cat"], T0)
    _class_range(w, cls, "shared", T0 + H, T0 + 8 * H)
    w["db"].commit()
    with acting(real_user(w["db"], UserRole.admin, w["a"])):
        body = client.get("/usage/cost", params=_months()).json()
        alone = [
            client.get("/usage/cost", params={"from": m["period_from"], "to": m["period_to"]}).json()["totals"]
            for m in body["months"]
        ]
    for m, own in zip(body["months"], alone, strict=True):
        assert m["totals"]["cost_total"] == pytest.approx(own["cost_total"], abs=0.01)
        assert m["totals"]["vcpu_hours"] == pytest.approx(own["vcpu_hours"])
    first, second, _ = body["months"]
    assert first["students"] == 3 and second["students"] == 3  # Ann's lab, Bob and Cat's share
    assert body["students"] == 3
