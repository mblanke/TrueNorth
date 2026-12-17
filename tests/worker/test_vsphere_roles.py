# Author: Marc-Andre Blanke
# Created: 2026-10-07T21:07:12Z
"""Windows Server roles inside range VMs (worker/provisioners/vsphere_roles.py).

Guest operations are faked at the GuestSession level: what is held here is the sequencing
(features, reboot on 3010, promote only the forest root), the PowerShell actually sent, and
that every failure or skip comes back per role instead of a quiet "ready". The provision
flow around it (credentials through Sysprep, errors on the range) is in
test_vsphere_provision.py, TestWindowsRoles.
"""

from __future__ import annotations

import base64
import dataclasses
import datetime as dt
from types import SimpleNamespace

import pytest
from pyVmomi import vim, vmodl
from worker.provisioners import vsphere_guest as guest
from worker.provisioners import vsphere_infra as infra
from worker.provisioners import vsphere_roles as roles


def _decode(arguments: str) -> str:
    return base64.b64decode(arguments.rsplit(" ", 1)[1]).decode("utf-16-le")


class FakeSession:
    """GuestSession's surface: wait_ready, run, and the clock the reboot wait uses."""

    def __init__(self, codes=(), fail_on: str = ""):
        self.vm = SimpleNamespace(name="dc01", guest=SimpleNamespace(toolsRunningStatus="guestToolsRunning"))
        # Windows passwords, but not "windows" to reboot(): its uptime check is tested on its own.
        self.creds = dataclasses.replace(guest.windows_credentials(), family="fake")
        self.codes = list(codes)
        self.fail_on = fail_on
        self.scripts: list[str] = []
        self.waits = 0
        self._poll = 1
        self._clock = lambda: 0.0
        self._sleep = lambda s: None

    def wait_ready(self, deadline):
        self.waits += 1

    def run(self, cmd, deadline, **kw):
        script = _decode(cmd.arguments)
        self.scripts.append(script)
        if self.fail_on and self.fail_on in script:
            raise RuntimeError(f"guest ops refused for {self.creds.password.reveal()}")
        code = self.codes.pop(0) if self.codes else 0
        return ("ok" if code in cmd.ok_codes else "failed"), code


def _dc(**extra):
    return {"name": "dc01", "roles": ["ad-ds", "dns"], "role_features": ["AD-Domain-Services", "DNS", "GPMC"],
            "ad_domain": "corp.test", **extra}


@pytest.fixture
def reboots():
    calls = []
    return calls, (lambda session, deadline: calls.append(deadline))


def test_features_install_then_the_forest_root_is_promoted(reboots):
    calls, reboot = reboots
    s = FakeSession(codes=[3010, 3010, 15])  # features, forest, DomainRole 5 (PDC) after the reboot
    out = roles.install(s, _dc(ad_forest_root=True), 100, reboot)
    assert out["ad-ds"] == {"status": "ok", "detail": "forest corp.test created"}
    assert out["dns"]["status"] == "ok"
    feature_script, forest_script, verify_script = s.scripts
    assert "Install-WindowsFeature -Name AD-Domain-Services,DNS,GPMC" in feature_script
    assert "Resize-Partition -DriveLetter C" in feature_script
    # #621: the promotion's reboot reads vSphere's UTC hardware clock as UTC, not as Eastern.
    assert feature_script.index("-Name RealTimeIsUniversal -PropertyType DWord -Value 1") < feature_script.index(
        "Install-WindowsFeature")
    assert "Install-ADDSForest -DomainName 'corp.test' -DomainNetbiosName 'CORP'" in forest_script
    assert "Win32_ComputerSystem" in verify_script and "DomainRole" in verify_script
    assert len(calls) == 2


def test_the_forest_is_not_ok_until_the_dc_says_it_is_one(reboots):
    # Exit 3010 and a reboot are not proof: the machine must report DomainRole 4 or 5.
    s = FakeSession(codes=[3010, 3010, 13])  # DomainRole 3: still a member server
    out = roles.install(s, _dc(ad_forest_root=True), 100, reboots[1])
    assert out["ad-ds"]["status"] == "failed" and "DomainRole 3" in out["ad-ds"]["detail"]
    assert out["dns"]["status"] == "ok"


def test_an_extra_dc_is_skipped_not_ok(reboots):
    calls, reboot = reboots
    s = FakeSession()
    out = roles.install(s, _dc(ad_forest_root=False), 100, reboot)
    assert out["ad-ds"]["status"] == "skipped" and "not automated" in out["ad-ds"]["detail"]
    assert out["dns"]["status"] == "ok"
    assert len(s.scripts) == 1 and not calls


def test_failed_feature_install_fails_every_feature_role(reboots):
    out = roles.install(FakeSession(codes=[1]), _dc(ad_forest_root=True), 100, reboots[1])
    assert {v["status"] for v in out.values()} == {"failed"}


def test_forest_failure_is_pinned_on_ad_ds_and_the_password_never_shows(reboots):
    s = FakeSession(fail_on="Install-ADDSForest")
    out = roles.install(s, _dc(ad_forest_root=True), 100, reboots[1])
    assert out["ad-ds"]["status"] == "failed" and "guest ops refused" in out["ad-ds"]["detail"]
    assert s.creds.password.reveal() not in out["ad-ds"]["detail"]
    assert out["dns"]["status"] == "ok"


def test_image_roles_need_no_guest_work_unless_the_image_is_missing():
    s = FakeSession()
    assert roles.install(s, {"roles": ["exchange"], "role_features": []}, 100) == {
        "exchange": {"status": "ok", "detail": "in role image"}}
    assert not s.scripts and not roles.needs_guest({"roles": ["exchange"], "role_features": []})
    missing = roles.initial_status({"roles": ["exchange"], "role_image_missing": "srv2022-exchange2019"})
    assert missing["exchange"]["status"] == "skipped" and "srv2022-exchange2019" in missing["exchange"]["detail"]


def test_errors_name_every_role_that_did_not_end_ok():
    errs = roles.errors("r-dc01", {"ad-ds": {"status": "skipped", "detail": "x"}, "dns": {"status": "ok", "detail": ""}})
    assert errs == ["VM r-dc01: role ad-ds skipped (x)"]


def test_reboot_waits_for_tools_to_drop_then_for_the_login():
    s = FakeSession()
    seen = []

    def reboot_guest():
        seen.append("reboot")

    def sleep(_):  # Tools go down on the first poll after the reboot request
        s.vm.guest.toolsRunningStatus = "guestToolsNotRunning"

    s.vm.RebootGuest = reboot_guest
    s._sleep = sleep
    roles.reboot(s, 100)
    assert seen == ["reboot"] and s.waits == 1


def _win_rebooting(uptimes):
    """A Windows guest whose uptime checks answer ``uptimes`` in turn (seconds; None raises,
    as a command on a guest going down does). The clock moves 5 s per sleep."""
    s = FakeSession()
    s.creds = guest.windows_credentials()
    t = [0.0]
    s._clock = lambda: t[0]

    def sleep(d):
        t[0] += d or 5
        s.vm.guest.toolsRunningStatus = "guestToolsNotRunning"  # the blip as shutdown starts

    s._sleep = sleep
    s._poll = 5
    s.vm.RebootGuest = lambda: None
    answers = list(uptimes)

    def run(cmd, deadline, **kw):
        s.scripts.append(_decode(cmd.arguments))
        up = answers.pop(0) if answers else ("raw", 1)
        if up is None:
            raise RuntimeError("guest going down")
        t[0] += 1
        code = up[1] if isinstance(up, tuple) else roles.UPTIME_BASE + up  # ("raw", code): as is
        return "failed", code

    s.run = run
    return s, t


def test_a_windows_reboot_waits_until_the_guest_itself_has_restarted():
    # Work site 2026-12-17: the old guest still answered 10 s after the request (uptime 1200 s).
    s, t = _win_rebooting([1200, None, 1240, 20])
    roles.reboot(s, 10_000)
    assert len(s.scripts) == 4 and all("Stopwatch" in x for x in s.scripts)
    assert s.waits == 4  # once after Tools dropped, then once before each new check


def test_a_windows_reboot_confirmed_at_once_checks_once():
    s, _ = _win_rebooting([8])
    roles.reboot(s, 10_000)
    assert len(s.scripts) == 1 and s.waits == 1


def test_a_reboot_never_confirmed_gives_up_at_the_confirm_window(caplog):
    caplog.set_level("WARNING")
    s, t = _win_rebooting([5000] * 10_000)
    roles.reboot(s, 10_000)
    assert roles.REBOOT_CONFIRM_WAIT <= t[0] < roles.REBOOT_CONFIRM_WAIT + 70
    assert any("could not confirm the guest restarted" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("code", [0, 1, -1073741510, 99])
def test_a_check_that_fails_as_the_old_guest_goes_down_is_no_answer(code):
    # Not "rebooted": a script error (exit 1) or a killed process is not an uptime.
    s, _ = _win_rebooting([("raw", code), ("raw", code), 20])
    roles.reboot(s, 10_000)
    assert len(s.scripts) == 3


def test_a_guest_not_known_as_windows_is_not_asked_its_uptime():
    s = FakeSession()
    s.vm.RebootGuest = lambda: None
    s._sleep = lambda _: setattr(s.vm.guest, "toolsRunningStatus", "guestToolsNotRunning")
    s.creds = guest.linux_credentials() if hasattr(guest, "linux_credentials") else SimpleNamespace(family="linux")
    roles.reboot(s, 100)
    assert s.scripts == []


def test_netbios_name_is_the_first_label_capped_at_15():
    assert roles.netbios("corp.range.local") == "CORP"
    assert roles.netbios("a-very-long-domain-name.local") == "AVERYLONGDOMAIN"
    assert roles.ps_quote("o'brien") == "o''brien"


def test_disk_grows_only_upward_and_only_for_role_vms():
    def disk(gb):
        return vim.vm.device.VirtualDisk(key=2000, capacityInKB=gb * 1024 * 1024)

    (change,) = infra.disk_grow_changes([disk(40)], 100)
    assert change.operation == "edit" and change.device.capacityInKB == 100 * 1024 * 1024
    assert infra.disk_grow_changes([disk(200)], 100) == []
    assert infra.disk_grow_changes([], 100) == []
    plain = infra.hardware_spec({"cores": 2, "memory_mb": 4096, "disk_gb": 100}, [disk(40)], [])
    assert not any(isinstance(c.device, vim.vm.device.VirtualDisk) for c in plain.deviceChange or [])
    role_vm = infra.hardware_spec({"cores": 2, "memory_mb": 4096, "disk_gb": 100, "roles": ["file"]}, [disk(40)], [])
    assert [c.device.capacityInKB for c in role_vm.deviceChange] == [100 * 1024 * 1024]


# --------------------------------------------------------------------------- #
# Forest promotion that takes the guest login away (seen on hardware 2026-11-30)
# --------------------------------------------------------------------------- #


def _vix_fault():
    return vmodl.fault.SystemError(msg="A general system error occurred: vix error codes = (1, 0)",
                                   reason="vix error codes = (1, 0)")


class PromotingOps:
    """vCenter guest operations for a DC being promoted. Install-ADDSForest converts the
    local SAM: from ``lose_after`` seconds after it starts, every call with the local
    Administrator login fails with vSphere's general system error until the guest reboots.
    A reboot takes ``boot`` seconds (or ``boot[n]`` for the n-th). ``role`` is the Win32_ComputerSystem.DomainRole the
    guest reports after it; the first ``dc_errors`` checks fail in PowerShell (exit 1).
    ``faults``: optional per-listing schedule while the forest runs (an exception factory,
    or None for a normal answer)."""

    def __init__(self, clock, *, role=5, lose_after=90.0, auth_lost=True, faults=None, boot=0.0, dc_errors=0):
        self.processManager = self.authManager = self
        self.clock = clock
        self.role, self.lose_after, self.auth_lost, self.boot = role, lose_after, auth_lost, boot
        self.faults, self.dc_errors = faults, dc_errors
        self.lost_at: float | None = None
        self.forest_started: float | None = None
        self.scripts: list[str] = []
        self.procs: dict[int, SimpleNamespace] = {}
        self.terminated: list[int] = []
        self.reboot_times: list[float] = []
        self.up_at: float | None = None

    @property
    def reboots(self):
        return len(self.reboot_times)

    def lost(self) -> bool:
        return self.lost_at is not None and self.clock[0] >= self.lost_at

    def _check(self):
        if self.lost():
            raise _vix_fault()

    def ValidateCredentialsInGuest(self, vm, auth):  # noqa: N802
        self._check()

    def StartProgramInGuest(self, vm, auth, spec):  # noqa: N802
        self._check()
        script = _decode(spec.arguments)
        self.scripts.append(script)
        pid = len(self.scripts)
        if "Install-ADDSForest" in script:
            self.forest_started = self.clock[0]
            if self.auth_lost:
                self.lost_at = self.clock[0] + self.lose_after
            self.procs[pid] = SimpleNamespace(endTime=None, exitCode=None)  # never seen to end
        elif "Stopwatch" in script:  # the reboot's uptime check: seconds since its last restart
            since = self.reboot_times[-1] if self.reboot_times else -3600.0
            self.procs[pid] = SimpleNamespace(endTime="t", exitCode=roles.UPTIME_BASE + int(self.clock[0] - since))
        elif "DomainRole" in script:
            failing = self.dc_errors > 0
            self.dc_errors -= 1
            self.procs[pid] = SimpleNamespace(endTime="t", exitCode=1 if failing else 10 + self.role)
        else:
            self.procs[pid] = SimpleNamespace(endTime="t", exitCode=3010)
        return pid

    def ListProcessesInGuest(self, vm, auth, pids):  # noqa: N802
        if self.faults is not None and "Install-ADDSForest" in self.scripts[-1]:
            fault = self.faults.pop(0) if self.faults else None
            if fault is not None:
                raise fault()
        self._check()
        return [self.procs[p] for p in pids]

    def TerminateProcessInGuest(self, vm, auth, pid):  # noqa: N802
        self.terminated.append(pid)


def _promoting(tools_down_when_lost=False, ops_not_ready_when_lost=False, **kw):
    clock = [0.0]
    ops = PromotingOps(clock, **kw)
    vm = SimpleNamespace(name="dc01", guest=SimpleNamespace(
        guestOperationsReady=True, toolsRunningStatus="guestToolsRunning",
        customizationInfo=SimpleNamespace(customizationStatus="TOOLSDEPLOYPKG_SUCCEEDED")))

    def tools(up: bool):
        vm.guest.toolsRunningStatus = "guestToolsRunning" if up else "guestToolsNotRunning"
        vm.guest.guestOperationsReady = up

    def reboot_guest():  # the reboot ends the promotion; the login works again once it is up
        if vm.guest.toolsRunningStatus != "guestToolsRunning":  # vCenter refuses it (work site 2026-12-15)
            raise vim.fault.ToolsUnavailable()
        restart()

    def reset_vm():  # a hard reset needs no Tools
        ops.resets += 1
        restart()
        return SimpleNamespace(info=SimpleNamespace(state="success"))

    def restart():
        ops.reboot_times.append(clock[0])
        ops.lost_at = None
        boot = ops.boot[ops.reboots - 1] if isinstance(ops.boot, tuple) else ops.boot
        ops.up_at = clock[0] + boot
        tools(False)

    def sleep(d):
        clock[0] += d
        if ops.up_at is not None and clock[0] >= ops.up_at:
            ops.up_at = None
            tools(True)
        elif ops.up_at is None:
            tools(not (tools_down_when_lost and ops.lost()))
            if ops_not_ready_when_lost and ops.lost():
                vm.guest.guestOperationsReady = False  # Tools still runs (work site 2026-12-14)

    vm.RebootGuest = reboot_guest
    vm.ResetVM_Task = reset_vm
    ops.resets = 0
    s = guest.GuestSession(SimpleNamespace(guestOperationsManager=ops), vm, guest.windows_credentials(),
                           poll=5, clock=lambda: clock[0], sleep=sleep)
    return s, ops, clock


def test_lost_login_during_promotion_reboots_after_the_settle_window_and_verifies_the_dc():
    s, ops, clock = _promoting(role=5, boot=240)
    out = roles.install(s, _dc(ad_forest_root=True), 1800, grace_until=3000)
    assert out["ad-ds"]["status"] == "ok", out["ad-ds"]
    assert out["ad-ds"]["detail"].startswith("forest corp.test created")
    assert out["dns"]["status"] == "ok"
    assert ops.reboots == 2  # after the features (3010), after the promotion
    assert ops.reboot_times[1] - (ops.forest_started + ops.lose_after) >= roles.FOREST_AUTH_LOST_SETTLE
    assert "DomainRole" in ops.scripts[-1]
    assert ops.terminated == []  # the promotion was never killed
    assert clock[0] < 1800


def test_lost_login_while_tools_runs_but_reports_guest_operations_not_ready_still_reboots():
    # Work site 2026-12-14: the streak never counted, the run timed out, the DC was fine.
    s, ops, _ = _promoting(role=5, boot=240, ops_not_ready_when_lost=True)
    out = roles.install(s, _dc(ad_forest_root=True), 1800, grace_until=3000)
    assert out["ad-ds"]["status"] == "ok", out["ad-ds"]
    assert ops.reboots == 2 and ops.terminated == []


def test_each_tools_state_seen_during_a_login_fault_streak_is_logged_once(caplog):
    caplog.set_level("WARNING")
    s, _, _ = _promoting(role=5, boot=240, tools_down_when_lost=True)
    roles.install(s, _dc(ad_forest_root=True), 1800, grace_until=3000)
    lines = [r.getMessage() for r in caplog.records if "guest login refused" in r.getMessage()]
    assert lines and len(lines) == len(set(lines))  # each state once
    assert any("tools guestToolsNotRunning" in x for x in lines) and all("; counted" in x for x in lines)
    caplog.clear()
    s, _, _ = _promoting(role=5, boot=240, ops_not_ready_when_lost=True)
    roles.install(s, _dc(ad_forest_root=True), 1800, grace_until=3000)
    lines = [r.getMessage() for r in caplog.records if "guest login refused" in r.getMessage()]
    assert lines and all("counted" in x and "not counted" not in x for x in lines)
    assert any("guest operations ready False" in x for x in lines)


def test_lost_login_then_a_guest_that_is_no_dc_fails_ad_ds():
    s, ops, _ = _promoting(role=3, boot=60)
    out = roles.install(s, _dc(ad_forest_root=True), 1800)
    assert out["ad-ds"]["status"] == "failed" and "DomainRole 3" in out["ad-ds"]["detail"]
    assert out["dns"]["status"] == "ok"
    assert ops.reboots == 2


def test_a_late_lost_login_gets_its_settle_and_reboot_inside_the_provision_budget():
    # The role deadline (1800) comes before the settle window ends; the budget (3000) has room.
    s, ops, clock = _promoting(role=5, boot=240, lose_after=1200)
    out = roles.install(s, _dc(ad_forest_root=True), 1800, grace_until=3000)
    assert out["ad-ds"]["status"] == "ok", out["ad-ds"]
    assert ops.reboot_times[1] - (ops.forest_started + 1200) >= roles.FOREST_AUTH_LOST_SETTLE
    assert ops.terminated == [] and clock[0] <= 3000


def test_with_no_budget_left_for_the_settle_window_ad_ds_fails_and_the_guest_is_not_rebooted():
    # The budget binds: the full settle window no longer fits. Rebooting early could cut the
    # promotion off half-way, so ad-ds is never ok then, and the guest is left as it is.
    s, ops, clock = _promoting(role=5, boot=120, lose_after=1200)
    out = roles.install(s, _dc(ad_forest_root=True), 1800, grace_until=1800)
    assert out["ad-ds"]["status"] == "failed"
    assert "settle" in out["ad-ds"]["detail"] and "not rebooted" in out["ad-ds"]["detail"]
    assert ops.reboots == 1 and ops.terminated == [] and clock[0] <= 1800


def test_auth_lost_needs_a_streak_of_a_minimum_age_even_when_the_budget_is_spent():
    cmd = roles.powershell("ad-forest", "Install-ADDSForest", frozenset({3010}))
    s, ops, clock = _promoting(lose_after=0.0)
    # auth_lost_by is already behind: three quick faults are still not enough.
    assert s.run(cmd, 1000, auth_lost_after=600, auth_lost_by=0) == ("auth_lost", None)
    assert clock[0] >= guest.AUTH_LOST_MIN_AGE
    assert s.auth_lost_for >= guest.AUTH_LOST_MIN_AGE


def test_a_guest_that_does_not_come_back_says_the_promotion_took_the_login():
    s, ops, _ = _promoting(role=5, boot=(0, 10**6))  # the features' reboot is fine, the DC's is not
    out = roles.install(s, _dc(ad_forest_root=True), 1800)
    assert out["ad-ds"]["status"] == "failed"
    assert "login lost during Install-ADDSForest" in out["ad-ds"]["detail"]


def test_a_plain_hang_with_the_login_intact_still_times_out_without_a_reboot():
    s, ops, _ = _promoting(auth_lost=False)
    out = roles.install(s, _dc(ad_forest_root=True), 1800)
    assert out["ad-ds"] == {"status": "failed", "detail": "Install-ADDSForest timeout (exit None)"}
    assert ops.reboots == 1  # the feature reboot only
    (pid,) = ops.terminated  # the promotion itself, and nothing else
    assert "Install-ADDSForest" in ops.scripts[pid - 1]


def test_faults_broken_up_by_good_listings_are_transient_and_named_in_the_timeout():
    # A login fault every other poll for the whole run: the login still works, so no reboot.
    s, ops, _ = _promoting(auth_lost=False, faults=[_vix_fault, None] * 1000)
    out = roles.install(s, _dc(ad_forest_root=True), 1800)
    assert out["ad-ds"]["status"] == "failed" and "timeout" in out["ad-ds"]["detail"]
    assert "SystemError" in out["ad-ds"]["detail"]
    assert ops.reboots == 1


def test_faults_that_are_not_about_the_login_never_trigger_a_reboot():
    s, ops, _ = _promoting(auth_lost=False, faults=[vim.fault.GuestOperationsUnavailable] * 1000)
    out = roles.install(s, _dc(ad_forest_root=True), 1800)
    assert out["ad-ds"]["status"] == "failed" and "GuestOperationsUnavailable" in out["ad-ds"]["detail"]
    assert ops.reboots == 1


def test_login_faults_while_tools_is_down_but_the_vm_is_on_reboot_and_verify_the_dc():
    # Work site 2026-12-15: the promotion stopped VMware Tools in the guest; the VM stayed on.
    s, ops, _ = _promoting(role=5, boot=240, tools_down_when_lost=True)
    s.vm.runtime = SimpleNamespace(powerState="poweredOn")
    out = roles.install(s, _dc(ad_forest_root=True), 1800, grace_until=3000)
    assert out["ad-ds"]["status"] == "ok", out["ad-ds"]
    assert ops.reboots == 2 and ops.terminated == []
    assert ops.resets == 1  # the guest restart was refused (Tools down), so the VM was reset


def test_a_refused_restart_with_tools_running_is_reported_not_reset():
    s, ops, _ = _promoting(role=5, boot=240)
    first = s.vm.RebootGuest

    def refuse_after_the_promotion():
        if ops.forest_started is None:
            return first()  # the features' restart
        raise RuntimeError("host busy")

    s.vm.RebootGuest = refuse_after_the_promotion
    out = roles.install(s, _dc(ad_forest_root=True), 1800, grace_until=3000)
    assert out["ad-ds"]["status"] == "failed" and "restarting the guest: host busy" in out["ad-ds"]["detail"]
    assert ops.resets == 0


def test_login_faults_while_the_vm_is_off_are_not_counted():
    s, ops, _ = _promoting(lose_after=0.0)
    s.vm.runtime = SimpleNamespace(powerState="poweredOff")
    out = roles.install(s, _dc(ad_forest_root=True), 1800)
    assert out["ad-ds"]["status"] == "failed" and "timeout" in out["ad-ds"]["detail"]
    assert ops.reboots == 1


def test_the_dc_check_is_tried_again_once_when_powershell_fails():
    s, ops, _ = _promoting(role=5, dc_errors=1)
    out = roles.install(s, _dc(ad_forest_root=True), 1800)
    assert out["ad-ds"]["status"] == "ok", out["ad-ds"]
    assert sum("DomainRole" in x for x in ops.scripts) == 2


def test_run_reports_auth_lost_only_when_asked_and_only_after_the_settle_window():
    cmd = roles.powershell("ad-forest", "Install-ADDSForest", frozenset({3010}))
    s, ops, clock = _promoting(lose_after=0.0)
    assert s.run(cmd, 1000, auth_lost_after=300) == ("auth_lost", None)
    assert 300 <= clock[0] < 320 and ops.terminated == []
    s, ops, _ = _promoting(lose_after=0.0)
    assert s.run(cmd, 1000) == ("timeout", None)  # every other caller keeps the old behaviour


def _reboot_clocked(boot_times):
    """A FakeSession whose Tools never drops in sight of the poll; ``boot_times(t)`` is the
    VM's runtime.bootTime at fake time t."""
    s = FakeSession()
    clock = [0.0]
    s._clock = lambda: clock[0]
    s.vm.runtime = SimpleNamespace(bootTime=boot_times(0.0))

    def sleep(d):
        clock[0] += d
        s.vm.runtime.bootTime = boot_times(clock[0])

    s._sleep = sleep
    s.vm.RebootGuest = lambda: None
    return s, clock


def test_reboot_stops_waiting_for_tools_once_the_boot_time_moves():
    s, clock = _reboot_clocked(lambda t: "t1" if t >= 30 else "t0")
    roles.reboot(s, 1000)
    assert 30 <= clock[0] < roles.REBOOT_GRACE and s.waits == 1


def test_a_boot_time_that_never_moves_costs_no_more_than_the_tools_wait():
    # vSphere sets bootTime at power-on; a guest restart may leave it as it was.
    when = dt.datetime(2026, 11, 30, tzinfo=dt.UTC)
    s, clock = _reboot_clocked(lambda t: when)
    roles.reboot(s, 1000)
    assert clock[0] == roles.REBOOT_GRACE and s.waits == 1


def test_reboot_survives_a_tools_state_that_cannot_be_read():
    s = FakeSession()

    class Broken:
        @property
        def toolsRunningStatus(self):  # noqa: N802
            raise RuntimeError("vCenter session dropped")

    s.vm.guest = Broken()
    s.vm.RebootGuest = lambda: None
    roles.reboot(s, 100)
    assert s.waits == 1


def test_the_budget_end_stops_the_wait_whatever_the_streak_age():
    cmd = roles.powershell("ad-forest", "Install-ADDSForest", frozenset({3010}))
    s, ops, clock = _promoting(lose_after=990.0)
    assert s.run(cmd, 1000, auth_lost_after=600, auth_lost_by=0, auth_lost_stop=1000) == ("auth_lost", None)
    assert clock[0] <= 1005 and s.auth_lost_for < guest.AUTH_LOST_MIN_AGE


def test_a_guest_whose_state_cannot_be_read_is_not_taken_as_down():
    s, _, _ = _promoting()

    class Broken:
        @property
        def toolsRunningStatus(self):  # noqa: N802
            raise RuntimeError("vCenter session dropped")

    s.vm.guest = Broken()
    assert s._tools_state() == ("unreadable", None, "unreadable")
    assert s._vm_known_off(s._tools_state()) is False
