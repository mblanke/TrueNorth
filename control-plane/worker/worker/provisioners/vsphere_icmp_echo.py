# Author: Marc-Andre Blanke
# Created: 2026-12-01T00:30:00Z
"""TrueNorth Range - range Windows VMs answer ICMPv4 echo (ping) from inside the range.

Site, 2026-11-30 (a repaired small-enterprise range): from the jump host the firewall and
the domain controller answered ping, the three Windows 11 workstations did not. Windows
Firewall drops inbound ICMPv4 echo requests by default on client editions (and on a server
until a role opens it), so a course step such as "ping each host the range documentation
lists" (c105, module 1) failed for a Student as written.

What is opened: one inbound rule of TrueNorth's own (``RULE_NAME``), ICMPv4 type 8 (echo
request) only, on the Domain, Private and Public profiles, from any address. Nothing else:
not the built-in "File and Printer Sharing" group (it also opens SMB and more), no profile
or default-policy change, no outbound rule (Windows Firewall lets the reply to an allowed
request out statefully). From any address, not the range's own CIDRs: the range edge is the
isolation boundary (range certification S4), and a guest rule tied to addresses would break
on a range whose plan changes.

When: once per Windows VM at the end of its build, in the guest-operations login that
verifies its Administrator (vsphere_api ``_verify_accounts``): after its roles, its domain
join (vsphere_domain_join) and its products, so nothing later resets it. Servers have no
autologon, so a Sysprep run-once could not reach them. A VM whose Administrator login is not
verified (Sysprep still running when the build's budget ended, or no declared password)
does not get it here; the reconcile task adds it once a late Sysprep has finished, after one
wait for the login (``reconcile_guest_ips``). A client edition also gets the same rule from
its Sysprep run-once (vsphere_infra ``WINDOWS_CLIENT_RUN_ONCE``, ``netsh``, named by
``DISPLAY_NAME``), so a workstation answers ping even when the later login fails. Rules are
replaced by name and by display name, so there is one, and a run twice is harmless. The
outcome is ``vms[].icmp_echo`` = {status: ok | failed | timeout, detail}; anything but ok is
a range warning, never a range error.
"""

from __future__ import annotations

from . import vsphere_guest as guest
from . import vsphere_roles

RULE_NAME = "TrueNorth-Range-ICMPv4-Echo-In"
DISPLAY_NAME = "TrueNorth range: ICMPv4 echo request (in)"  # also the client run-once's netsh rule name
TIMEOUT = 120.0  # seconds: one PowerShell command (the build)
RECONCILE_TIMEOUT = 60.0  # seconds: login wait and command together (a reconcile run stays bounded)

SCRIPT = f"""$ErrorActionPreference = 'Stop'
$name = '{RULE_NAME}'
$display = '{DISPLAY_NAME}'
Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
Get-NetFirewallRule -DisplayName $display -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -Name $name -DisplayName $display -Direction Inbound -Protocol ICMPv4 -IcmpType 8 -Action Allow -Profile Domain,Private,Public -Enabled True | Out-Null
exit 0
"""


def command() -> guest.GuestCommand:
    """The guest command (PowerShell ``-EncodedCommand``; nothing secret in it)."""
    return vsphere_roles.powershell("icmp_echo", SCRIPT, frozenset({0}))


def allow(session: guest.GuestSession, deadline: float) -> dict:
    """Run ``command`` in a logged-in guest session. Never raises: the outcome to record."""
    try:
        status, code = session.run(command(), deadline)
    except Exception as exc:  # noqa: BLE001 — a warning on the VM, never a build failure
        return {"status": "failed", "detail": f"guest operation failed ({type(exc).__name__})"}
    if status == "ok":
        return {"status": "ok", "detail": f"inbound ICMPv4 echo allowed (rule {RULE_NAME})"}
    if status == "timeout":
        return {"status": "timeout", "detail": "the firewall rule command did not finish in time"}
    return {"status": "failed", "detail": f"the firewall rule command exited {code}"}


def warning(vm_name: str, outcome: dict) -> str | None:
    """The range warning for an outcome that is not ok, else None."""
    if outcome.get("status") == "ok":
        return None
    return f"VM {vm_name}: does not answer ping from inside the range: {outcome.get('detail')}"
