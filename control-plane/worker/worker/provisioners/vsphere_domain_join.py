# Author: Marc-Andre Blanke
# Created: 2026-11-30T17:54:43Z
"""TrueNorth Range - plain Windows domain members join the range's forest.

Site, 2026-11-30 (medium-enterprise range): the file server stayed in workgroup RANGE with
the firewall as its DNS server, and the workstations were never joined. Only the product
images (vsphere_products.py) joined a domain. Now every Windows VM render.py gives
``ad_join`` (every Windows node of a template whose DC creates that domain, not the DC,
unless the node says ``ad_join: false``, or the template's firewall does not pass the join's
ports to the DC: ``ad_join_blocked``, recorded by ``record_blocked``) joins it here, unless a
product setup joins it.

Order (vsphere_api.py ``_join_domain_members``): after every VM's Windows Server roles, so the
forest-root DC of the domain has been promoted (and, with the forest-promotion fix, rebooted
and verified); a member whose DC did not end ``ad-ds: ok`` is not joined. Per VM, as its local
Administrator (the Sysprep password, ``_guest``), with the product join's own steps and scripts
(vsphere_products): lock ``C:\\TrueNorth\\deploy`` down to Administrators and SYSTEM, deliver
the DC's Administrator password into it by VMware guest **file transfer**, point the DNS
servers of every up adapter at the DC, wait for its ``_ldap._tcp.dc._msdcs`` record,
``Add-Computer`` (the join reads, then deletes, the password file), reboot. Before the join,
``TIME_SCRIPT``: the hardware clock is read as UTC from that reboot on, and the clock follows
the domain hierarchy (the DC, the domain's reliable time source; vsphere_domain_setup.py);
a failure there is noted in the outcome, never a failed join (#621). Then, in a
separate command after the reboot, check ``Win32_ComputerSystem.PartOfDomain`` for that
domain and the computer's secure channel to the DC. Then the VM's own software.

Outcome: ``vms[].ad_join`` = {status, detail, domain, dc}; ok | failed | skipped. Anything
but ``ok`` is a range error (the build is ``partial``, as for a failed role) and also a
warning, because a range's stored output keeps its warnings, not its errors
(range_alloc.stored_output): the range pages show it.
No secret is on a guest command line, logged or recorded (``vsphere_products.scrub``).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field

from . import vsphere_guest as guest
from . import vsphere_infra as infra
from . import vsphere_products as products
from . import vsphere_roles

logger = logging.getLogger(__name__)

# Seconds, once per forest, that the DC itself is given to answer for its domain (its own DNS
# server, asked in its guest) after its roles end ok: AD DS and DNS can still be starting after
# the promotion reboot. As long as the products' DC_WAIT.
DC_READY_WAIT = int(os.environ.get("VSPHERE_DOMAIN_JOIN_DC_READY_WAIT", "900"))
# Seconds each member then waits for the DC's SRV record. Short: the DC answers by then, so a
# member that gets no answer cannot reach it (a zone the firewall does not open to the DC),
# and a range has many members sharing VSPHERE_CONCURRENCY slots.
DC_WAIT = int(os.environ.get("VSPHERE_DOMAIN_JOIN_DC_WAIT", "120"))

# On the DC, as its Administrator: its own DNS answers for its domain.
DC_READY_SCRIPT = """$domain = '__DOMAIN__'
$until = (Get-Date).AddSeconds(__WAIT__)
while ($true) {
  try { Resolve-DnsName -Type SRV "_ldap._tcp.dc._msdcs.$domain" -Server 127.0.0.1 -DnsOnly -ErrorAction Stop | Out-Null; exit 0 }
  catch { if ((Get-Date) -gt $until) { exit 30 }; Start-Sleep -Seconds 15 }
}
"""
# Before the join (its reboot applies the first line): the RTC is UTC, the clock follows the domain.
TIME_SCRIPT = (vsphere_roles.RTC_UTC + "\n"
               "w32tm /config /syncfromflags:domhier /update | Out-Null\n"
               "exit $LASTEXITCODE\n")
# Seconds one VM's join (join, reboot, check) may take, never past the build's budget.
JOIN_TIMEOUT = float(os.environ.get("VSPHERE_DOMAIN_JOIN_TIMEOUT", "1800"))
# Seconds the check after the reboot waits for the domain and its secure channel.
VERIFY_WAIT = 300
MIN_START = 120  # seconds of budget a join needs; less, and it is skipped (a range error)

VERIFY_CODES = {
    40: "not a member of {domain} after the reboot (Win32_ComputerSystem.PartOfDomain)",
    41: "a member of {domain}, but its secure channel to the domain controller does not work "
    "(Test-ComputerSecureChannel)",
}

# After the reboot: the domain is the one asked for, and the secure channel works (netlogon may
# need a moment after boot, hence the wait).
VERIFY_SCRIPT = """$domain = '__DOMAIN__'
$until = (Get-Date).AddSeconds(__WAIT__)
while ($true) {
  $member = $false
  try { $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop; $member = [bool]($cs.PartOfDomain -and $cs.Domain -ieq $domain) } catch {}
  if ($member) { try { if (Test-ComputerSecureChannel -ErrorAction Stop) { exit 0 } } catch {} }
  if ((Get-Date) -gt $until) { if ($member) { exit 41 }; exit 40 }
  Start-Sleep -Seconds 15
}
"""


@dataclass
class JoinPlan:
    name: str
    domain: str
    netbios: str
    dc_name: str
    dc_ip: str
    local: guest.GuestCredentials = field(repr=False)
    domain_password: guest.Secret = field(repr=False)

    @property
    def domain_user(self) -> str:
        return f"{self.netbios}\\Administrator"

    @property
    def hidden(self) -> tuple:
        return (self.local.password, self.domain_password)


def _forest_roots(vm_defs: list[dict]) -> set[str]:
    return {str(v.get("ad_domain")) for v in vm_defs if "ad-ds" in (v.get("roles") or []) and v.get("ad_forest_root")}


def members(vm_defs: list[dict]) -> list[dict]:
    """The Windows VMs joined here: an ``ad_join`` whose forest root is in the range, not a DC,
    not a staged product image (vsphere_products joins those itself), not ``ad_join_blocked``."""
    roots = _forest_roots(vm_defs)
    return [
        v
        for v in vm_defs
        if v.get("ad_join")
        and str(v["ad_join"]) in roots
        and infra.os_family(v) == "windows"
        and "ad-ds" not in (v.get("roles") or [])
        and not products.needs_setup(v)
        and not v.get("ad_join_blocked")  # the range firewall keeps it from its DC (render.py)
    ]


def record_blocked(vm_defs: list[dict], vms_out: list[dict], warnings: list[str]) -> None:
    """``vms[].ad_join = {status: not_joined, detail}`` and a warning for each VM render.py
    kept out of its domain because the template's firewall does not pass the join's ports
    (``ad_join_blocked``)."""
    why = {str(v.get("name")): str(v["ad_join_blocked"]) for v in vm_defs if v.get("ad_join_blocked")}
    for out in vms_out:
        if out.get("name") in why:
            out["ad_join"] = {"status": "not_joined", "detail": why[out["name"]][:400]}
            warnings.append(f"VM {out['name']}: {why[out['name']]}")


def _first_ip(vm_def: dict) -> str:
    return next((str(n["ip"]) for n in vm_def.get("nics") or [] if n.get("ip")), str(vm_def.get("ip") or ""))


def plan(vm_def: dict, vm_defs: list[dict]) -> JoinPlan:
    """What the join needs, checked before anything runs (vsphere_products.PlanError)."""
    dc = products.find_dc(vm_def, vm_defs)
    dc_ip = _first_ip(dc)
    if not dc_ip:
        raise products.PlanError(f"domain controller {dc['name']} has no static address to use as DNS", "failed")
    local = vm_def.get("_guest")
    if local is None:
        raise products.PlanError("no guest login for this VM", "failed")
    dc_login = dc.get("_guest")
    if dc_login is None:
        raise products.PlanError(
            f"the Administrator password of domain controller {dc['name']} is not known to this build", "failed"
        )
    domain = str(vm_def["ad_join"])
    return JoinPlan(
        name=str(vm_def.get("name") or ""),
        domain=domain,
        netbios=vsphere_roles.netbios(domain),
        dc_name=str(dc["name"]),
        dc_ip=dc_ip,
        local=local,
        domain_password=dc_login.password,
    )


def time_command() -> guest.GuestCommand:
    return products.command("domain-time", TIME_SCRIPT, {0})


def verify_command(p: JoinPlan) -> guest.GuestCommand:
    script = products._fill(VERIFY_SCRIPT, domain=products._q(p.domain), wait=str(VERIFY_WAIT))
    return products.command("domain-verify", script, {0, *VERIFY_CODES})


def dc_ready_command(domain: str) -> guest.GuestCommand:
    script = products._fill(DC_READY_SCRIPT, domain=products._q(domain), wait=str(DC_READY_WAIT))
    return products.command("domain-dc-ready", script, {0, 30})


def dc_ready(
    session_for: Callable[[guest.GuestCredentials], object],
    dc_login: guest.GuestCredentials,
    p: JoinPlan,
    deadline: float,
) -> str:
    """Once per forest, before its members join: the DC's own DNS answers for ``p.domain``.
    "" when it does, else why not (scrubbed). Never raises."""
    try:
        session = session_for(dc_login)
        session.wait_ready(deadline)
        result, code = session.run(dc_ready_command(p.domain), deadline)
    except Exception as exc:  # noqa: BLE001
        return products.scrub(
            f"domain controller {p.dc_name}: guest operations: {products._err(exc)}", dc_login.password, *p.hidden
        )[:400]
    if result == "ok" and code == 0:
        return ""
    return (
        f"domain controller {p.dc_name} did not answer for {p.domain} in its own DNS within "
        f"{DC_READY_WAIT}s of its roles ending ok ({result}, exit {code})"
    )


def outcome(p: JoinPlan | None, status: str, detail: str, domain: str = "") -> dict:
    out = {
        "status": status,
        "detail": products.scrub(detail, *(p.hidden if p else ()))[:400],
        "domain": p.domain if p else domain,
    }
    if p is not None:
        out["dc"] = p.dc_name
    return out


def error(name: str, out: dict) -> str:
    """The range error for a join that did not end ``ok``."""
    return f"VM {name}: domain join of {out.get('domain') or 'the range domain'} {out['status']}: {out['detail']}"


def join(
    session_for: Callable[[guest.GuestCredentials], object],
    p: JoinPlan,
    deadline: float,
    reboot_fn=vsphere_roles.reboot,
) -> dict:
    """Join ``p.domain`` as the local Administrator, reboot, check the membership. Never raises;
    no secret on a command line, in a log line or in the outcome."""
    session = session_for(p.local)
    uploaded = False
    try:
        session.wait_ready(deadline)
        result, code = session.run(products.init_command(), deadline)
        if result != "ok":
            why = products.JOIN_CODES.get(code, f"could not create {products.STATE_DIR} ({result}, exit {code})")
            return outcome(p, "failed", why)
        try:
            result, code = session.run(time_command(), deadline)
        except Exception as exc:  # noqa: BLE001 — the join goes ahead; the outcome says so
            result, code = products._err(exc), None
        clock = "" if result == "ok" else f"; its clock was not set to the domain's ({result}, exit {code})"
        logger.info("domain join: %s joining %s (DC %s)", p.name, p.domain, p.dc_name)
        uploaded = True
        session.upload(products.JOIN_SECRET, p.domain_password.reveal().encode("utf-8"), deadline)
        result, code = session.run(products.join_command(p, wait=DC_WAIT), deadline)
        if result != "ok":
            products._cleanup(session, deadline)  # a killed join's own finally never ran
            return outcome(p, "failed", products.JOIN_CODES.get(code, f"{result} (exit {code})"))
        uploaded = False  # the join read and deleted it in its finally
        if code == vsphere_roles.EXIT_REBOOT:
            reboot_fn(session, deadline)
        try:
            result, code = session.run(verify_command(p), deadline)
        except Exception:  # noqa: BLE001 — a reboot slower than REBOOT_GRACE killed it: once more
            session.wait_ready(deadline)
            result, code = session.run(verify_command(p), deadline)
        if result != "ok" or code != 0:
            return outcome(
                p, "failed", VERIFY_CODES.get(code, f"membership check {result} (exit {code})").format(domain=p.domain)
            )
    except Exception as exc:  # noqa: BLE001 — reported (scrubbed) per VM, never raised past it
        if uploaded:
            products._cleanup(session, deadline)
        return outcome(p, "failed", f"guest operations: {products._err(exc)}")
    return outcome(p, "ok", f"joined {p.domain} (domain controller {p.dc_name}){clock}")
