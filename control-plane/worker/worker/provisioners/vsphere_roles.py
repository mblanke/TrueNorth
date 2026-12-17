# Author: Marc-Andre Blanke
# Created: 2026-10-07T21:07:12Z
"""TrueNorth Range - Windows Server roles inside range VMs, over VMware guest operations.

render.py gives a Windows Server node whose ``services`` name roles (worker/windows_roles.py)
``roles``, ``role_features`` and, for a domain controller, ``ad_domain`` /
``ad_forest_root``. After the VM is built and customized, the provisioner runs here, through
the same guest-operations session software installs use (vsphere_guest.py), as the built-in
Administrator with the random per-VM password Sysprep set:

1. feature roles: grow C: into any space the role's disk floor added, then one
   ``Install-WindowsFeature`` for every feature of the VM's roles; reboot on 3010;
2. the forest-root DC of each AD domain: ``Install-ADDSForest`` (random DSRM password,
   never stored), then reboot, then a fresh login must find
   ``Win32_ComputerSystem.DomainRole`` 4 or 5 before ``ad-ds`` is ``ok``. Promotion converts
   the local SAM, so the session's login (the local Administrator, now the domain's) can
   stop working for guest operations until the reboot ("vix error codes = (1, 0)"), and the
   exit 3010 is then never seen: a run of login faults lasting ``FOREST_AUTH_LOST_SETTLE``
   is taken as that, and the reboot and the DomainRole check decide. That wait, the reboot
   and the check may run past the role deadline up to ``grace_until`` (the provision
   budget), and the reboot starts at the latest ``FOREST_REBOOT_GRACE`` before it. When the
   budget leaves less than the full settle window, the guest is not rebooted (that could cut
   the promotion off half-way) and ``ad-ds`` fails, saying so. A second DC of the same
   domain is reported ``skipped``: promoting an extra DC is not automated.

Image roles (SQL Server, ...) were built into the role image the VM was cloned from; they
need no guest work here, unless that image is not registered yet (render.py then built the
bare OS and set ``role_image_missing``), which is reported ``skipped``. Exchange, SharePoint
SE and MECM images only stage their product: vsphere_products.py finishes them after this
step, and the provisioner reports them from there.

Every role ends ``ok``, ``failed`` or ``skipped`` with a detail; anything but ``ok`` is an
error on the range (``partial``), never a quiet ``ready``. Blocking pyVmomi: call through a
thread.
"""

from __future__ import annotations

import base64
import logging
import secrets
import time

from .. import windows_roles
from . import vsphere_guest as guest

logger = logging.getLogger(__name__)

POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
EXIT_REBOOT = 3010  # Windows: success, restart required
REBOOT_GRACE = 120  # seconds to see VMware Tools drop after a reboot request
# A Windows guest is taken as restarted only once its own uptime is shorter than the time
# since the reboot request: Tools can blip off as shutdown starts while the old guest still
# takes logins (work site 2026-12-17: a command started 10 s after the request ran on the
# old guest, died with it, and was polled for 28 minutes). The uptime is the boot-relative
# performance counter (not LastBootUpTime, which the clock fix can move), reported as
# UPTIME_BASE + seconds; any other exit (a script failing as the old guest goes down) is no
# answer. Each check waits at most UPTIME_CHECK_WAIT; after REBOOT_CONFIRM_WAIT it gives up
# with a warning and goes on as before.
UPTIME_CHECK_WAIT = 60
UPTIME_SLACK = 30
UPTIME_BASE = 100
REBOOT_CONFIRM_WAIT = 300
UPTIME_SCRIPT = ("$ErrorActionPreference = 'Stop'; "
                 "$s = [Diagnostics.Stopwatch]::GetTimestamp() / [Diagnostics.Stopwatch]::Frequency; "
                 "exit [int](" + str(UPTIME_BASE) + " + [Math]::Min([Math]::Floor($s), 1000000000))")
# Seconds of unbroken login faults during Install-ADDSForest before the promotion is taken
# to own the login and the guest is rebooted. The SAM is converted part-way through the
# promotion, so this also leaves the rest of it time to finish. Not measured on hardware:
# kept long, since rebooting too early costs the DC and too late only costs minutes.
FOREST_AUTH_LOST_SETTLE = 600
FOREST_REBOOT_GRACE = 900  # kept for the reboot after a promotion and the DomainRole check
DC_ROLE_BASE = 10  # the check exits 10 + DomainRole, apart from PowerShell's own 0 and 1
DC_ROLES = frozenset({4, 5})  # backup / primary domain controller

# The hardware clock (vSphere keeps it in UTC) is read as UTC from the next boot on; Windows
# otherwise reads it as local time, and a range in Eastern ran 5 h ahead in UTC (#621). The
# reboot after the features or the forest promotion applies it (vsphere_domain_setup.py).
RTC_UTC = ("New-ItemProperty -Force -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\TimeZoneInformation' "
           "-Name RealTimeIsUniversal -PropertyType DWord -Value 1 | Out-Null")

# Grows C: into any space a larger virtual disk added, then installs the features.
FEATURE_SCRIPT = """$ErrorActionPreference = 'Stop'
""" + RTC_UTC.replace("{", "{{").replace("}", "}}") + """
$max = (Get-PartitionSupportedSize -DriveLetter C).SizeMax
if ((Get-Partition -DriveLetter C).Size -lt $max) {{ Resize-Partition -DriveLetter C -Size $max }}
$r = Install-WindowsFeature -Name {features} -IncludeManagementTools
if (-not $r.Success) {{ exit 1 }}
if ($r.RestartNeeded -eq 'Yes') {{ exit 3010 }}
exit 0
"""

FOREST_SCRIPT = """$ErrorActionPreference = 'Stop'
Import-Module ADDSDeployment
$dsrm = ConvertTo-SecureString '{dsrm}' -AsPlainText -Force
Install-ADDSForest -DomainName '{domain}' -DomainNetbiosName '{netbios}' -SafeModeAdministratorPassword $dsrm `
  -InstallDns -Force -NoRebootOnCompletion | Out-Null
exit 3010
"""

# A DC's first boot can still be starting WMI when the login works: a few tries.
DC_CHECK_SCRIPT = f"""$ErrorActionPreference = 'Stop'
for ($i = 0; $i -lt 6; $i++) {{
  try {{ exit ({DC_ROLE_BASE} + [int](Get-CimInstance Win32_ComputerSystem).DomainRole) }}
  catch {{ Start-Sleep -Seconds 10 }}
}}
exit 1
"""


def encoded(script: str) -> str:
    """PowerShell ``-EncodedCommand`` form: no quoting surprises in the guest command line."""
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def ps_quote(value: str) -> str:
    return value.replace("'", "''")


def netbios(domain: str) -> str:
    label = "".join(c for c in domain.split(".")[0].upper() if c.isalnum())
    return (label or "RANGE")[:15]


def powershell(label: str, script: str, ok_codes: frozenset) -> guest.GuestCommand:
    args = f"-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand {encoded(script)}"
    return guest.GuestCommand(label, POWERSHELL, args, ok_codes)


def feature_roles(vm_def: dict) -> list[str]:
    return [r for r in vm_def.get("roles") or [] if windows_roles.BY_ID[r]["install"]["method"] == "feature"]


def needs_guest(vm_def: dict) -> bool:
    """True when the VM has guest work to do (feature roles), so it needs a known login."""
    return bool(feature_roles(vm_def) and vm_def.get("role_features"))


def initial_status(vm_def: dict) -> dict[str, dict]:
    """Every role's outcome before any guest work: image roles are done (or skipped)."""
    missing = vm_def.get("role_image_missing")
    out: dict[str, dict] = {}
    for rid in vm_def.get("roles") or []:
        if windows_roles.BY_ID[rid]["install"]["method"] == "image":
            out[rid] = ({"status": "skipped", "detail": f"role image {missing} is not in the golden-image registry; "
                                                       "built on the bare OS"} if missing
                        else {"status": "ok", "detail": "in role image"})
        else:
            out[rid] = {"status": "skipped", "detail": "not run"}
    return out


def _boot_time(vm):
    """``vm.runtime.bootTime``, or None when it cannot be read."""
    try:
        return getattr(getattr(vm, "runtime", None), "bootTime", None)
    except Exception:  # noqa: BLE001
        return None


def reboot(session: guest.GuestSession, deadline: float) -> None:
    """Restart the guest OS and wait until guest operations work again. Tools must be seen
    to drop first (or the VM's boot time to change, where vSphere moves it), or wait_ready
    could answer for the guest from before the restart; at most ``REBOOT_GRACE``."""
    vm = session.vm
    before = _boot_time(vm)

    def restarted() -> bool:
        try:
            if str(getattr(vm.guest, "toolsRunningStatus", "")) != "guestToolsRunning":
                return True
        except Exception:  # noqa: BLE001 — Tools state that cannot be read: not up
            return True
        now = _boot_time(vm)
        return before is not None and now is not None and now != before

    vm.RebootGuest()
    requested = session._clock()
    grace = min(deadline, requested + REBOOT_GRACE)
    while session._clock() < grace and not restarted():
        session._sleep(session._poll)
    session.wait_ready(deadline)
    if getattr(getattr(session, "creds", None), "family", "") != "windows":
        return
    confirm_by = min(deadline, requested + REBOOT_CONFIRM_WAIT)
    while True:
        uptime = None
        try:
            _, code = session.run(powershell("uptime", UPTIME_SCRIPT, frozenset()),
                                  min(confirm_by, session._clock() + UPTIME_CHECK_WAIT))
            if code is not None and code >= UPTIME_BASE:
                uptime = code - UPTIME_BASE
        except Exception:  # noqa: BLE001 — the old guest going down mid-check: look again
            pass
        if uptime is not None and uptime <= session._clock() - requested + UPTIME_SLACK:
            return
        if session._clock() >= confirm_by:
            logger.warning("%s: could not confirm the guest restarted (uptime %s s, %d s after the request)",
                           getattr(vm, "name", ""), uptime, int(session._clock() - requested))
            return
        session._sleep(session._poll)
        session.wait_ready(deadline)



def reset(session: guest.GuestSession, deadline: float) -> None:
    """Hard-reset the VM, then wait until guest operations work again. Only after a forest
    promotion that stopped VMware Tools in the guest: vCenter then refuses a guest restart
    ("VMware Tools is not running", work site 2026-12-15) and the guest stays that way."""
    task = session.vm.ResetVM_Task()
    while str(getattr(getattr(task, "info", None), "state", "")) not in ("success", "error"):
        if session._clock() >= deadline:
            raise TimeoutError("the VM reset did not finish before the deadline")
        session._sleep(session._poll)
    if str(task.info.state) == "error":
        raise RuntimeError(getattr(getattr(task.info, "error", None), "msg", None) or "the VM reset failed")
    session.wait_ready(deadline)


def dc_check(session: guest.GuestSession, deadline: float) -> str:
    """After the promotion's reboot: "" when the guest says it is a domain controller
    (DomainRole 4 or 5), else why ``ad-ds`` failed."""
    ok = frozenset(DC_ROLE_BASE + r for r in DC_ROLES)
    for attempt in range(2):  # once more after a fresh login if the check itself did not answer
        result, code = session.run(powershell("dc-check", DC_CHECK_SCRIPT, ok), deadline)
        if result == "ok":
            return ""
        if result == "failed" and code is not None and code >= DC_ROLE_BASE:
            return f"Install-ADDSForest ran but the guest is no domain controller (DomainRole {code - DC_ROLE_BASE})"
        if attempt == 0:
            session.wait_ready(deadline)
    return f"domain controller check {result} (exit {code})"


def _faults(session: guest.GuestSession) -> str:
    """The failed listings of the session's last run, by fault type (never the message)."""
    seen = getattr(session, "listing_faults", None) or {}
    return "; listing faults: " + ", ".join(f"{k} x{n}" for k, n in sorted(seen.items())) if seen else ""


def install(session: guest.GuestSession, vm_def: dict, deadline: float, reboot_fn=reboot, *,
            grace_until: float | None = None) -> dict[str, dict]:
    """Run the VM's role installs. Returns ``{role: {"status", "detail"}}`` for every role.
    ``grace_until``: how far past ``deadline`` a forest promotion already under way may be
    seen through (its settle wait, reboot and DomainRole check); never past the budget."""
    status = initial_status(vm_def)
    feats = feature_roles(vm_def)
    if not feats:
        return status
    creds = session.creds

    def mark(state: str, detail: str, only: list[str] | None = None) -> dict[str, dict]:
        for rid in only or feats:
            status[rid] = {"status": state, "detail": guest.redact(detail, creds)}
        return status

    step = feats  # the roles a failure right now belongs to
    try:
        session.wait_ready(deadline)
        features = ",".join(vm_def.get("role_features") or [])
        result, code = session.run(powershell("roles", FEATURE_SCRIPT.format(features=features),
                                              frozenset({0, EXIT_REBOOT})), deadline)
        if result != "ok":
            return mark("failed", f"Install-WindowsFeature {result} (exit {code})")
        if code == EXIT_REBOOT:
            reboot_fn(session, deadline)
        mark("ok", "installed")
        if "ad-ds" in feats:
            domain = str(vm_def.get("ad_domain") or "range.local")
            if not vm_def.get("ad_forest_root"):
                return mark("skipped", f"AD DS installed; promotion as an extra DC of {domain} is not automated",
                            ["ad-ds"])
            step = ["ad-ds"]
            script = FOREST_SCRIPT.format(dsrm=ps_quote(secrets.token_urlsafe(18) + "aA1!"),
                                          domain=ps_quote(domain), netbios=ps_quote(netbios(domain)))
            limit = max(deadline, grace_until or deadline)
            result, code = session.run(powershell("ad-forest", script, frozenset({EXIT_REBOOT})), deadline,
                                       auth_lost_after=FOREST_AUTH_LOST_SETTLE,
                                       auth_lost_by=limit - FOREST_REBOOT_GRACE, auth_lost_stop=limit)
            if result not in ("ok", "auth_lost"):
                return mark("failed", f"Install-ADDSForest {result} (exit {code}{_faults(session)})", ["ad-ds"])
            if result == "auth_lost" and getattr(session, "auth_lost_for", 0.0) < FOREST_AUTH_LOST_SETTLE:
                return mark("failed", f"guest login lost during Install-ADDSForest (the promotion converts the local "
                                      f"SAM), and the provision budget ran out {int(session.auth_lost_for)}s into the "
                                      f"{FOREST_AUTH_LOST_SETTLE}s settle window: not rebooted, so the promotion is "
                                      f"not cut off; reboot the guest, then check it is a domain controller",
                            ["ad-ds"])
            if result == "auth_lost":
                logger.info("%s: guest login lost during Install-ADDSForest; rebooting to finish the promotion",
                            getattr(session.vm, "name", ""))
                try:
                    try:
                        reboot_fn(session, limit)
                    except Exception:  # noqa: BLE001 — a refused guest restart with Tools down: reset instead
                        if session._tools_state()[0] == "guestToolsRunning":
                            raise
                        logger.warning("%s: guest restart refused with VMware Tools down after Install-ADDSForest; "
                                       "resetting the VM", getattr(session.vm, "name", ""))
                        reset(session, limit)
                except Exception as exc:  # noqa: BLE001 — named for what it is, then reported on ad-ds
                    reason = getattr(exc, "msg", None) or str(exc) or type(exc).__name__
                    return mark("failed", f"guest login lost during Install-ADDSForest (the promotion converts the "
                                          f"local SAM); restarting the guest: {reason}"[:300], ["ad-ds"])
            else:
                reboot_fn(session, limit)
            failure = dc_check(session, limit)
            if failure:
                return mark("failed", failure, ["ad-ds"])
            mark("ok", f"forest {domain} created" + (" (guest login lost during promotion; rebooted)"
                                                    if result == "auth_lost" else ""), ["ad-ds"])
    except Exception as exc:  # noqa: BLE001 — reported per role, never raised past the VM
        logger.warning("role install on %s failed: %s", getattr(session.vm, "name", ""), guest.redact(str(exc), creds))
        return mark("failed", (getattr(exc, "msg", None) or str(exc) or type(exc).__name__)[:300], step)
    return status


# Before a domain join (vsphere_domain_join, vsphere_products): the RTC is read as UTC from the
# next boot on (RTC_UTC), the clock follows the domain hierarchy after the join, and the
# guest's clock is compared with the worker's. A DC is right from its promotion reboot on, so
# a member still reading the RTC as local time would join 5 h off it (Kerberos allows 5
# minutes; #621 review). The flag only takes effect at boot (setting the clock in the same
# boot would write the RTC back as local time), so a clock that is off means a reboot first.
CLOCK_REBOOT = 10
CLOCK_MAX_SKEW = 120  # seconds
# A Windows 11 clone's first-logon commands (WINDOWS_CLIENT_RUN_ONCE, vsphere_infra) delete the
# autologon password a moment after the login works: never reboot before they have.
CLOCK_SCRIPT = (
    "$ErrorActionPreference = 'Stop'\n"
    "$winlogon = 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon'\n"
    "$until = (Get-Date).AddSeconds(180)\n"
    "while ((Get-ItemProperty -Path $winlogon -Name DefaultPassword -ErrorAction SilentlyContinue) "
    "-and (Get-Date) -lt $until) { Start-Sleep -Seconds 5 }\n" + RTC_UTC + "\n"
    "& w32tm.exe /config /syncfromflags:domhier /update | Out-Null\n"
    "$skew = [Math]::Abs([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - __EPOCH__)\n"
    f"if ($skew -gt {CLOCK_MAX_SKEW}) {{ exit {CLOCK_REBOOT} }}\n"
    "exit 0\n"
)


def clock_command(epoch: int) -> guest.GuestCommand:
    return powershell("domain-clock", CLOCK_SCRIPT.replace("__EPOCH__", str(int(epoch))),
                      frozenset({0, CLOCK_REBOOT}))


def host_clock(session) -> float:
    """The UTC time (epoch seconds) of the ESXi host the guest runs on: the clock its hardware
    clock and its DC (VMware Tools time sync) follow. The worker's own clock when the host
    cannot be asked."""
    try:
        stamp = session.vm.runtime.host.configManager.dateTimeSystem.QueryDateTime()
        return float(stamp.timestamp())
    except Exception:  # noqa: BLE001 — no host to ask (a fake, a permission): the worker's clock
        return time.time()


def utc_clock(session: guest.GuestSession, deadline: float, reboot_fn=reboot, now=None) -> str:
    """Run CLOCK_SCRIPT; when the guest's clock is more than CLOCK_MAX_SKEW off its host's
    (``host_clock``), reboot once (the RTC is then read as UTC) and check again. "" when the
    clock is right, else why not. Never raises: the join goes ahead either way and its
    outcome says so."""
    clock = now or (lambda: host_clock(session))
    result, code = "not run", None
    try:
        result, code = session.run(clock_command(int(clock())), deadline)
        if result == "ok" and code == CLOCK_REBOOT:
            reboot_fn(session, deadline)
            try:
                result, code = session.run(clock_command(int(clock())), deadline)
            except Exception:  # noqa: BLE001 — a reboot slower than REBOOT_GRACE: once more
                session.wait_ready(deadline)
                result, code = session.run(clock_command(int(clock())), deadline)
    except Exception as exc:  # noqa: BLE001 — reported in the join's outcome
        return f"its clock could not be checked ({type(exc).__name__})"
    if result == "ok" and code == 0:
        return ""
    if result == "ok":
        return f"its clock is more than {CLOCK_MAX_SKEW}s off its host's after a reboot"
    return f"its clock could not be checked ({result}, exit {code})"


def errors(name: str, status: dict[str, dict]) -> list[str]:
    """The range errors for a VM's role outcomes: every role that did not end ``ok``."""
    return [f"VM {name}: role {rid} {v['status']} ({v['detail']})" for rid, v in status.items() if v["status"] != "ok"]
