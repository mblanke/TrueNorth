# Author: Marc-Andre Blanke
# Created: 2026-11-30T18:00:00Z
"""Issue #610 (owner decision 2026-11-30): a build whose Windows role failed (e.g. ``ad-ds``)
or whose domain join did not end ``ok`` ends ``failed`` with its VMs kept, not ``ready``
with a warning. The VM-not-ready and accepted-template-password cases already fail
(``not_ready``); they are pinned here so they stay that way.

Not blocking, on purpose: a role ``skipped`` by design (an extra DC of a domain, a role
image not built), a product setup (Exchange, SharePoint, MECM: warnings), software, mirror
and noise notes."""

from __future__ import annotations

import pytest

tasks = pytest.importorskip("worker.tasks")
from worker import range_alloc as ra  # noqa: E402
from worker.provisioners import vsphere_roles  # noqa: E402
from worker.provisioners.results import ProvisionResult  # noqa: E402

BUILT = [{"vm_id": "vm-1", "name": "r-dc01"}, {"vm_id": "vm-2", "name": "r-ws01"}]


class _NoDb:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _role_errors(status: str, detail: str) -> list[str]:
    return vsphere_roles.errors("r-dc01", {"ad-ds": {"status": status, "detail": detail}})


def test_a_failed_role_fails_the_build_and_names_it():
    errors = _role_errors("failed", "Install-ADDSForest Failure (exit 1)")
    state, error = ra.build_outcome(ProvisionResult(status="partial", vms=BUILT, errors=errors))
    assert state == "failed"
    assert "r-dc01" in error and "role ad-ds failed" in error


def test_a_domain_join_not_ok_fails_the_build():
    """The shape PR #609 stores: ``vms[].ad_join`` = {status, detail, domain}."""
    vms = [
        BUILT[0],
        {
            **BUILT[1],
            "ad_join": {
                "status": "skipped",
                "domain": "range.local",
                "detail": "domain controller r-dc01 is not ready (ad-ds failed)",
            },
        },
    ]
    state, error = ra.build_outcome(ProvisionResult(status="partial", vms=vms))
    assert state == "failed"
    assert "r-ws01" in error and "domain join of range.local skipped" in error
    joined = [BUILT[0], {**BUILT[1], "ad_join": {"status": "ok", "domain": "range.local", "detail": "joined"}}]
    assert ra.build_outcome(ProvisionResult(status="ok", vms=joined)) == ("ready", None)


def test_a_role_skipped_by_design_and_other_notes_leave_the_range_ready():
    for errors in (
        _role_errors("skipped", "AD DS installed; promotion as an extra DC of x is not automated"),
        ["VM r-ws01: software 7zip failed (exit 1603)"],
        ["mirror tn-x-mon: could not attach"],
    ):
        assert ra.build_outcome(ProvisionResult(status="partial", vms=BUILT, errors=errors)) == ("ready", None)


def test_a_role_failure_is_listed_with_a_not_ready_vm():
    errors = ["VM r-ws01: no address", *_role_errors("failed", "boom")]
    state, error = ra.build_outcome(ProvisionResult(status="partial", vms=BUILT, not_ready=["r-ws01"], errors=errors))
    assert state == "failed" and "not ready" in error and "role ad-ds failed" in error


@pytest.fixture
def task_env(monkeypatch, lease_always_free):
    calls: dict = {"states": [], "discarded": []}

    def state(range_id, new_state, **kw):
        calls["states"].append((new_state, kw))
        return 1

    monkeypatch.setattr(tasks, "_update_range_state", state)
    monkeypatch.setattr(tasks, "_notify_api", lambda *a, **k: None)
    monkeypatch.setattr(tasks, "_db_session", _NoDb)
    monkeypatch.setattr(tasks.db_ops, "range_template_and_backend", lambda db, rid: ("{}", "vsphere_api"))
    monkeypatch.setattr(tasks.range_alloc, "reserve_for_build", lambda *a: {})
    monkeypatch.setattr(tasks, "_last_attempt", lambda task: True)
    monkeypatch.setattr(tasks, "discard_built", lambda *a, **k: calls["discarded"].append(a))
    monkeypatch.setattr(tasks.greyspace, "after_provision", lambda *a, **k: calls.setdefault("greyspace", True))
    return calls


def test_a_build_with_a_failed_role_is_recorded_failed_with_its_vms_kept(task_env, monkeypatch):
    destroyed: list = []

    class Prov:
        async def provision(self, range_id, template, allocations):
            return ProvisionResult(status="partial", vms=BUILT, errors=_role_errors("failed", "exit 1"))

        async def destroy(self, *a, **k):  # pragma: no cover - must never be called
            destroyed.append(a)

    monkeypatch.setattr(tasks, "_get_backend", lambda b, range_id=None, **kw: Prov())
    out = tasks.provision_range.run("r-1")
    assert out["status"] == "failed" and "role ad-ds failed" in out["error"]
    assert "ready" not in [s for s, _ in task_env["states"]]
    state, kw = task_env["states"][-1]
    assert state == "failed" and "role ad-ds failed" in kw["error"]
    assert '"r-dc01"' in kw["output"] and '"r-ws01"' in kw["output"], "the built VMs must be recorded (kept)"
    assert not destroyed and not task_env["discarded"], "a failed role must not roll the build back"
    assert "greyspace" not in task_env, "a failed build is not handed to Greyspace"


def test_a_role_that_could_not_run_at_all_fails_the_build():
    """``skipped`` with no guest login, or with the time budget spent (vsphere_api._install_roles):
    the forest was never made, unlike a skip by design."""
    for detail in ("no guest login for this VM", "the provision time budget (VSPHERE_PROVISION_BUDGET=5400s) is spent"):
        state, error = ra.build_outcome(
            ProvisionResult(status="partial", vms=BUILT, errors=_role_errors("skipped", detail))
        )
        assert state == "failed" and "role ad-ds skipped" in error, detail
