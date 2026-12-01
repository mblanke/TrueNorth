# Author: Marc-Andre Blanke
# Created: 2026-12-01T18:05:00Z
"""TrueNorth Range - the forest-root DC's domain, once the forest is up (issue #621).

On 2026-12-01 every lab step of the 20 small-enterprise courses ran on a real range. The
domain held only Administrator, Guest and krbtgt, so no Student could sign in to it; account
lockout was off (threshold 0); dc-01 kept no DNS query log; its DNS used root hints the range
cannot reach; and Windows read vSphere's UTC hardware clock as Eastern local time (5 h ahead
in UTC). This module finishes the domain after ``ad-ds`` ended ``ok`` (vsphere_roles: the
promotion, its reboot and the DomainRole check), before the members join, as the DC's
Administrator (``_guest``; the domain's Administrator since the promotion):

1. **domain users**: every other account the template declares on the DC (``_accounts``:
   ``role: user`` -> Domain Users only; ``role: admin`` -> also Domain Admins). One at a time,
   the password delivered by VMware guest **file transfer** into ``C:\\TrueNorth\\deploy``
   (Administrators and SYSTEM only), read and deleted by ``USER_SCRIPT``, never on a command
   line; created (or, on a retried build, reset and enabled), then proven by
   ``PrincipalContext.ValidateCredentials``. Only a proven user is reported
   (``users``) and so marked set (``accounts_applied``, vsphere_api._verify_accounts);
2. **domain settings** (``DOMAIN_SCRIPT``, no secret): the DC is the domain's reliable time
   source (``w32tm /reliable:yes``, and ``LocalClockDispersion`` 0: with the default 10 s,
   systemd-timesyncd and ntpd refuse a DC on its own clock for its root distance; members
   follow the domain hierarchy, vsphere_roles.utc_clock; Linux machines and the firewall use
   the ``time_source`` node); DNS query logging to ``%SystemRoot%\\System32\\dns\\dns.log``
   and the DNS Server Analytical log; when the DC's gateway is a pfSense firewall of the range (which
   answers for the range only), names outside the domain are forwarded to it with root hints
   off; last, account lockout (``LOCKOUT``), written into the Default Domain Policy itself so
   a policy refresh keeps it, then applied. It reaches the members' local accounts too.

The provisioner then turns on VMware Tools' periodic time sync for the DC
(vsphere_api._setup_domains): the DC follows its host's clock and the domain follows the DC.

Outcome: ``vms[].domain_setup`` = {status, detail, domain, users, settings}; ``ok`` when every
user was proven and every setting applied, else ``partial`` / ``failed`` / ``skipped`` (a
warning on the range; an unproven user is also a "not verified" account warning). No secret
in it, in a log line, or on a guest command line.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field

from .. import pfsense_config
from . import vsphere_guest as guest
from . import vsphere_products as products

logger = logging.getLogger(__name__)

# sAMAccountName as New-ADUser takes it here: at most 20 characters, no \ / [ ] : ; | = , + * ? < > " @.
SAM_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,19}$")
USER_SECRET = products.STATE_DIR + "\\user.secret"  # one user's password at a time; deleted by USER_SCRIPT
# Seconds the first step waits for AD Web Services (the AD cmdlets) after the promotion reboot.
AD_WAIT = int(os.environ.get("VSPHERE_DOMAIN_SETUP_AD_WAIT", "600"))
# Seconds the whole setup may take, never past the build's budget.
SETUP_TIMEOUT = float(os.environ.get("VSPHERE_DOMAIN_SETUP_TIMEOUT", "1500"))
MIN_START = 120  # seconds of budget the setup needs; less, and it is skipped
# Account lockout (C557 4.3: with threshold 0 no account ever locks): attempts, minutes locked,
# minutes before the count resets.
LOCKOUT = (5, 15, 15)
# The Default Domain Policy's GUID: the same in every domain.
DEFAULT_DOMAIN_POLICY = "{31B2F340-016D-11D2-945F-00C04FB984F9}"

AD_NOT_READY = 50
USER_CODES = {
    AD_NOT_READY: f"the AD cmdlets did not answer within {AD_WAIT}s",
    51: "could not be created or reset",
    52: "was set but its password does not validate",
    53: "its password was not delivered to the guest",
}

# One domain user; its password is in __SECRET__ (deleted in every case).
USER_SCRIPT = """$ErrorActionPreference = 'Stop'
$f = '__SECRET__'
try {
  if (-not (Test-Path -LiteralPath $f)) { exit 53 }
  $until = (Get-Date).AddSeconds(__WAIT__)
  while ($true) {
    try { $d = Get-ADDomain -ErrorAction Stop; break }
    catch { if ((Get-Date) -gt $until) { exit 50 }; Start-Sleep -Seconds 15 }
  }
  $plain = [IO.File]::ReadAllText($f)
  $pw = ConvertTo-SecureString $plain -AsPlainText -Force
  $name = '__NAME__'
  try {
    $u = $null
    try { $u = Get-ADUser -Identity $name -ErrorAction Stop } catch [Microsoft.ActiveDirectory.Management.ADIdentityNotFoundException] {}
    if ($u) {
      Set-ADAccountPassword -Identity $u -Reset -NewPassword $pw
      Set-ADUser -Identity $u -PasswordNeverExpires $true -ChangePasswordAtLogon $false
      Enable-ADAccount -Identity $u
    } else {
      New-ADUser -Name $name -SamAccountName $name -UserPrincipalName "$name@$($d.DNSRoot)" -AccountPassword $pw `
        -Enabled $true -PasswordNeverExpires $true -ChangePasswordAtLogon $false -Description 'TrueNorth range account'
    }
    if (__ADMIN__) { Add-ADGroupMember -Identity 'Domain Admins' -Members $name }
  } catch { exit 51 }
  Add-Type -AssemblyName System.DirectoryServices.AccountManagement
  $ctx = New-Object System.DirectoryServices.AccountManagement.PrincipalContext('Domain', $d.DNSRoot)
  if ($ctx.ValidateCredentials($name, $plain)) { exit 0 }
  exit 52
} finally {
  Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue
}
"""

# Bits of DOMAIN_SCRIPT's exit code: each setting that failed (0: all applied).
SETTING_BITS = {"time_source": 1, "dns_query_log": 2, "dns_forwarder": 4, "lockout": 8}
# DOMAIN_SCRIPT exits SETTINGS_BASE + the bits, so PowerShell's own 0 and 1 are never read as
# "applied" (review of #621).
SETTINGS_BASE = 100

DOMAIN_SCRIPT = """$ErrorActionPreference = 'Stop'
$until = (Get-Date).AddSeconds(__WAIT__)
while ($true) {
  try { $d = Get-ADDomain -ErrorAction Stop; break }
  catch { if ((Get-Date) -gt $until) { exit 50 }; Start-Sleep -Seconds 15 }
}
$rc = 0
# The domain's reliable time source (the PDC emulator of the forest root, on its own clock).
try {
  Set-ItemProperty -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\W32Time\\Config' -Name LocalClockDispersion -Value 0
  & w32tm.exe /config /reliable:yes /update | Out-Null
  if ($LASTEXITCODE -ne 0) { throw 'w32tm' }
  Restart-Service w32time
} catch { $rc = $rc -bor 1 }
# DNS query logging (debug log file) and the Analytical event log.
try {
  Set-DnsServerDiagnostics -Queries $true -Answers $true -QuestionTransactions $true -ReceivePackets $true `
    -SendPackets $true -UdpPackets $true -TcpPackets $true -EnableLoggingToFile $true `
    -LogFilePath (Join-Path $env:SystemRoot 'System32\\dns\\dns.log') -MaxMBFileSize 500000000
  & wevtutil.exe sl 'Microsoft-Windows-DNSServer/Analytical' /e:true /q:true
  if ($LASTEXITCODE -ne 0) { throw 'wevtutil' }
} catch { $rc = $rc -bor 2 }
# Names outside the domain go to the range firewall, which answers for the range only.
try {
  $gw = '__GATEWAY__'
  if ($gw) { Set-DnsServerForwarder -IPAddress $gw -UseRootHint $false }
} catch { $rc = $rc -bor 4 }
# Account lockout, last: in the Default Domain Policy (a policy refresh re-applies it to the
# domain), its version raised so clients take it, then applied at once.
try {
  $gpo = '__GPO__'
  $dir = Join-Path $env:SystemRoot "SYSVOL\\domain\\Policies\\$gpo"
  $inf = Join-Path $dir 'MACHINE\\Microsoft\\Windows NT\\SecEdit\\GptTmpl.inf'
  $text = [IO.File]::ReadAllText($inf)
  if ($text -notmatch '(?m)^\\[System Access\\]') { $text = $text.TrimEnd() + "`r`n[System Access]`r`n" }
  foreach ($kv in @(@('LockoutBadCount', __COUNT__), @('ResetLockoutCount', __WINDOW__), @('LockoutDuration', __DURATION__))) {
    $line = "$($kv[0]) = $($kv[1])"
    if ($text -match "(?m)^$($kv[0])\\s*=[^\\r\\n]*") { $text = $text -replace "(?m)^$($kv[0])\\s*=[^\\r\\n]*", $line }
    else { $text = $text -replace '(?m)^\\[System Access\\]\\r?\\n', "[System Access]`r`n$line`r`n" }
  }
  [IO.File]::WriteAllText($inf, $text, [Text.Encoding]::Unicode)
  $dn = "CN=$gpo,CN=Policies,CN=System,$($d.DistinguishedName)"
  $v = [int](Get-ADObject -Identity $dn -Properties versionNumber).versionNumber + 1
  $ini = Join-Path $dir 'GPT.INI'
  $gpt = [IO.File]::ReadAllText($ini) -replace '(?m)^Version=\\d+', "Version=$v"
  [IO.File]::WriteAllText($ini, $gpt, [Text.Encoding]::ASCII)
  Set-ADObject -Identity $dn -Replace @{versionNumber = $v}
  Set-ADDefaultDomainPasswordPolicy -Identity $d.DNSRoot -LockoutThreshold __COUNT__ `
    -LockoutDuration (New-TimeSpan -Minutes __DURATION__) -LockoutObservationWindow (New-TimeSpan -Minutes __WINDOW__)
  & gpupdate.exe /target:computer /force | Out-Null
  if ((Get-ADDefaultDomainPasswordPolicy -Identity $d.DNSRoot).LockoutThreshold -ne __COUNT__) { throw 'lockout' }
} catch { $rc = $rc -bor 8 }
exit (__BASE__ + $rc)
"""

CLEANUP_SCRIPT = "Remove-Item -Force -ErrorAction SilentlyContinue '__SECRET__'\nexit 0\n"


def is_forest_root(vm_def: dict) -> bool:
    """The first DC of its domain in the range (render.py ``ad_forest_root``)."""
    return "ad-ds" in (vm_def.get("roles") or []) and bool(vm_def.get("ad_forest_root"))


def domain_accounts(vm_def: dict) -> tuple[list[guest.RangeAccount], list[str]]:
    """The DC's declared accounts this step makes domain users (every one but the built-in
    Administrator, which the promotion already made the domain's), and the names skipped
    because AD would not take them as a sAMAccountName. Nothing for a VM that is not a forest root."""
    if not is_forest_root(vm_def):
        return [], []
    others = [a for a in vm_def.get("_accounts") or [] if a.username.casefold() != guest.WINDOWS_ADMIN]
    return (
        [a for a in others if SAM_NAME.match(a.username)],
        [a.username for a in others if not SAM_NAME.match(a.username)],
    )


@dataclass
class SetupPlan:
    name: str
    domain: str
    gateway: str
    login: guest.GuestCredentials = field(repr=False)
    users: list[guest.RangeAccount] = field(default_factory=list, repr=False)

    @property
    def hidden(self) -> tuple:
        return (self.login.password, *(u.password for u in self.users))


def forwarder(vm_def: dict, vm_defs: list[dict]) -> str:
    """The DC's gateway when a pfSense firewall of the range holds that address (its resolver
    answers for the range only), else "": a VyOS router, say, serves no DNS to the zones."""
    gateway = next((str(n["gateway"]) for n in vm_def.get("nics") or [] if n.get("gateway")), "")
    firewalls = {
        str(n.get("ip"))
        for v in vm_defs
        if pfsense_config.product_of(v) == "pfsense"
        for n in v.get("nics") or []
        if n.get("ip")
    }
    return gateway if gateway and gateway in firewalls else ""


def plan(vm_def: dict, vm_defs: list[dict] | None = None) -> SetupPlan:
    """What the setup needs (vsphere_products.PlanError when it cannot run)."""
    if not is_forest_root(vm_def):
        raise products.PlanError("not the forest-root domain controller of its domain")
    login = vm_def.get("_guest")
    if login is None:
        raise products.PlanError("no guest login for this VM", "failed")
    gateway = forwarder(vm_def, vm_defs if vm_defs is not None else [vm_def])
    return SetupPlan(
        name=str(vm_def.get("name") or ""),
        domain=str(vm_def.get("ad_domain") or "range.local"),
        gateway=gateway,
        login=login,
        users=domain_accounts(vm_def)[0],
    )


def user_command(acct: guest.RangeAccount) -> guest.GuestCommand:
    script = products._fill(
        USER_SCRIPT,
        secret=USER_SECRET,
        wait=str(AD_WAIT),
        name=products._q(acct.username),
        admin="$true" if acct.admin else "$false",
    )
    return products.command(f"domain-user:{acct.username}", script, {0, *USER_CODES})


def domain_command(p: SetupPlan) -> guest.GuestCommand:
    count, duration, window = LOCKOUT
    script = products._fill(
        DOMAIN_SCRIPT,
        wait=str(AD_WAIT),
        gateway=products._q(p.gateway),
        gpo=DEFAULT_DOMAIN_POLICY,
        count=str(count),
        duration=str(duration),
        window=str(window),
        base=str(SETTINGS_BASE),
    )
    return products.command("domain-settings", script, {AD_NOT_READY, *range(SETTINGS_BASE, SETTINGS_BASE + 16)})


def cleanup_command() -> guest.GuestCommand:
    return products.command("domain-user-cleanup", products._fill(CLEANUP_SCRIPT, secret=USER_SECRET), {0})


def outcome(
    p: SetupPlan | None,
    status: str,
    detail: str,
    users: list[str] | None = None,
    settings: dict | None = None,
    domain: str = "",
) -> dict:
    return {
        "status": status,
        "detail": products.scrub(detail, *(p.hidden if p else ()))[:400],
        "domain": p.domain if p else domain,
        "users": list(users or []),
        "settings": dict(settings or {}),
    }


def warning(name: str, out: dict) -> str:
    return f"VM {name}: domain setup of {out.get('domain') or 'the range domain'} {out['status']}: {out['detail']}"


def settings_of(code: int | None) -> dict[str, str]:
    """``{setting: ok | failed}`` from DOMAIN_SCRIPT's exit code."""
    if code is None or not SETTINGS_BASE <= code < SETTINGS_BASE + 16:
        return dict.fromkeys(SETTING_BITS, "failed")
    return {k: "failed" if (code - SETTINGS_BASE) & bit else "ok" for k, bit in SETTING_BITS.items()}


def run(session_for: Callable[[guest.GuestCredentials], object], p: SetupPlan, deadline: float) -> dict:
    """The domain users, then the domain settings (see the module docstring). Never raises; no
    secret on a command line, in a log line or in the outcome."""
    session = session_for(p.login)
    users_ok: list[str] = []
    problems: list[str] = []
    try:
        session.wait_ready(deadline)
        result, code = session.run(products.init_command(), deadline)
        if result != "ok":
            return outcome(
                p,
                "failed",
                products.JOIN_CODES.get(code, f"could not create {products.STATE_DIR} ({result}, exit {code})"),
            )
        for acct in p.users:
            try:
                session.upload(USER_SECRET, acct.password.reveal().encode("utf-8"), deadline)
                result, code = session.run(user_command(acct), deadline)
            except Exception as exc:  # noqa: BLE001 — this user is not set; the others still run
                result, code = products._err(exc), None
            if result == "ok" and code == 0:
                users_ok.append(acct.username)
                continue
            try:  # the script deletes the file; one that was killed or never started did not
                session.run(cleanup_command(), max(deadline, session._clock() + products.CLEANUP_GRACE))
            except Exception:  # noqa: BLE001 — logged; the file stays readable by Administrators only
                logger.warning("domain setup on %s: could not remove a user's password file", p.name)
            problems.append(f"user {acct.username} {USER_CODES.get(code, f'{result} (exit {code})')}")
        result, code = session.run(domain_command(p), deadline)
        settings = settings_of(code if result in ("ok", "failed") else None)
        if not p.gateway and settings["dns_forwarder"] == "ok":
            settings["dns_forwarder"] = "skipped"  # no pfSense gateway to forward to: root hints as they were
        if result != "ok" or code == AD_NOT_READY:
            problems.append(
                f"domain settings {USER_CODES[AD_NOT_READY] if code == AD_NOT_READY else result} (exit {code})"
            )
        elif failed := [k for k, v in settings.items() if v == "failed"]:
            problems.append(f"not applied: {', '.join(failed)}")
    except Exception as exc:  # noqa: BLE001 — reported (scrubbed), never raised past the VM
        return outcome(p, "failed", f"guest operations: {products._err(exc)}", users_ok)
    done = [k for k, v in settings.items() if v == "ok"]
    if not problems:
        return outcome(p, "ok", f"{len(users_ok)} domain user(s); {', '.join(done)}", users_ok, settings)
    status = "partial" if users_ok or done else "failed"
    return outcome(p, status, "; ".join(problems), users_ok, settings)


def skipped(vm_def: dict, why: str) -> dict:
    return outcome(None, "skipped", why, domain=str(vm_def.get("ad_domain") or ""))
