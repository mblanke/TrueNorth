# Author: Marc-Andre Blanke
# Created: 2026-10-07T14:21:59Z
"""TrueNorth Range - deploy-time software installs inside range VMs, over VMware guest operations.

Ranges have no route from the worker (VLAN-isolated, no egress), so nothing here uses
the network into the range. The worker asks vCenter to start a process inside the guest
(``guestOperationsManager.processManager.StartProgramInGuest``) and polls its exit code
(``ListProcessesInGuest``). The guest then fetches packages from the depot, which it can
reach only through the range pfSense's WAN uplink.

Guest credentials never leave the worker process:
- Windows: the Administrator password that Sysprep customization sets
  (vsphere_infra.windows_customization): the range's own Administrator account (declared,
  or the implicit staff login the API adds; ADR 0013 §3), else random per VM. Never the
  template password or a site-wide default. Handed from the customization step to the
  install step inside the same provision call.
- Linux: an ephemeral ``tn-install`` user with a random password, created by cloud-init
  from the guestinfo userdata, locked and deleted by the last install command, expiring
  on its own after two days if that command never runs. The provisioner rewrites the
  guestinfo userdata without it once the install is over.
Passwords are held in ``Secret`` (its repr is redacted), are never logged, and are
scrubbed from any error text that is recorded.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import logging
import os
import re
import secrets
import shlex
import time
from collections.abc import Callable
from dataclasses import dataclass, field

try:
    from pyVmomi import vim, vmodl
except ImportError:  # the provisioner reports the missing SDK when it is used
    vim = vmodl = None  # type: ignore[assignment]

try:
    import httpx
except ImportError:  # only the file transfer needs it
    httpx = None  # type: ignore[assignment]

from ..software_catalogue import InstallSpec
from .sha512_crypt import sha512_crypt

logger = logging.getLogger(__name__)


class _NoTransferUrls(logging.Filter):
    """httpx logs every request URL at INFO ("HTTP Request: PUT https://..."). A guest
    file-transfer URL carries a one-time ticket for writing into the guest: keep it out of the
    worker's logs. Other httpx log lines are left alone."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            text = record.getMessage()
        except Exception:  # noqa: BLE001
            return True
        return "/guestFile" not in text


for _name in ("httpx", "httpcore"):
    if not any(isinstance(f, _NoTransferUrls) for f in logging.getLogger(_name).filters):
        logging.getLogger(_name).addFilter(_NoTransferUrls())


def _https_put(url: str, data: bytes) -> None:
    """PUT ``data`` to a guest file-transfer URL. TLS is not verified: the URL is an ESXi
    host's, on the management network, named in a token vCenter just issued (as the rest of
    the vSphere adapter: VSPHERE_VERIFY_SSL defaults off). The URL is never logged (above)."""
    if httpx is None:
        raise RuntimeError("httpx is required for guest file transfer")
    verify = __import__("os").environ.get("VSPHERE_VERIFY_SSL", "false").lower() == "true"
    with httpx.Client(verify=verify, timeout=300.0) as client:
        client.put(url, content=data).raise_for_status()

CHOCO_EXE = r"C:\ProgramData\chocolatey\bin\choco.exe"
# 1641 / 3010: installed, reboot initiated / required. The range keeps running either way.
CHOCO_OK = frozenset({0, 1641, 3010})
INSTALL_USER = "tn-install"
INSTALL_LOG = "/var/log/tn-software-install.log"
CLEANUP_GRACE = 120  # seconds the Linux clean-up gets even when the install ran out of time


class Secret:
    """A password that does not print itself."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret('***')"

    __str__ = __repr__

    def __reduce__(self):  # never pickled into a result backend or a broker message
        raise TypeError("Secret cannot be serialised")


@dataclass(frozen=True)
class GuestCredentials:
    family: str  # windows | linux
    username: str
    password: Secret = field(repr=False)


@dataclass(frozen=True)
class RangeAccount:
    """An account the range declares on a VM (ADR 0012; worker/range_accounts.py)."""

    username: str
    password: Secret = field(repr=False)
    admin: bool = False
    groups: tuple[str, ...] = ()  # Linux supplementary groups (the template's ``groups``)
    student_visible: bool = False  # a Student's login (ADR 0022): only these are ever made lockable


WINDOWS_ADMIN = "administrator"
# What cloud-init (useradd) accepts as a Linux login name.
POSIX_USERNAME = re.compile(r"^[a-z_][a-z0-9_.-]{0,31}$")
# A group name groupadd accepts, and the groups no role: user account is put in (root in all
# but name). The API refuses both in a template (app/range_credentials/accounts.py); the
# worker drops them again rather than trust the stored template.
POSIX_GROUP = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")
PRIVILEGED_GROUPS = frozenset({"root", "sudo", "wheel", "admin", "docker", "lxd", "incus", "incus-admin", "disk",
                               "shadow", "kmem", "libvirt", "kvm", "sys", "staff"})


def windows_credentials(password: str | None = None) -> GuestCredentials:
    """The built-in Administrator: ``password``, else a random one that meets Windows complexity rules."""
    return GuestCredentials("windows", "Administrator", Secret(password or secrets.token_urlsafe(18) + "!9a"))


def admin_password(vm_def: dict) -> str | None:
    """The Administrator password a Windows VM is given: its ``Administrator`` account
    (``_accounts``: declared, or the implicit staff login the API adds), else None (random).
    Never the template password or a site-wide default (ADR 0013 §3). Read where it is
    used; never stored in the VM's plan."""
    for acct in vm_def.get("_accounts") or []:
        if acct.username.casefold() == WINDOWS_ADMIN:
            return acct.password.reveal()
    return None


# Images' default (cloud-init "default") users. Their image already gives them passwordless
# sudo (cloud-init's default user, or the Packer build user's sudoers file), which scripts
# rely on: a declared admin account of one of these names gets its password and no new
# sudo rule, since a password-required rule could override the image's (sudo: last match).
IMAGE_DEFAULT_USERS = frozenset({"ubuntu", "debian", "kali", "cloud-user", "ec2-user", "centos", "fedora",
                                 "rocky", "almalinux", "admin"})
BUILD_USER_ENV = "TN_TEMPLATE_LINUX_USER"  # the golden Linux templates' build user (infra/vsphere/packer)


def build_user() -> str:
    """The Linux build user every golden Linux template carries (a name, never a password)."""
    return os.environ.get(BUILD_USER_ENV, "").strip() or "ubuntu"


def image_users() -> frozenset[str]:
    """``IMAGE_DEFAULT_USERS`` and the configured build user: logins whose sudo the image gives."""
    return IMAGE_DEFAULT_USERS | {build_user()}


def account_groups(acct: RangeAccount) -> list[str]:
    """The supplementary groups ``acct`` gets: valid names only, and no ``PRIVILEGED_GROUPS``
    for an account that is not an admin."""
    return [g for g in dict.fromkeys(acct.groups or ())
            if POSIX_GROUP.match(str(g)) and (acct.admin or g not in PRIVILEGED_GROUPS)]


def account_users(accounts: list[RangeAccount]) -> tuple[list[dict], list[str]]:
    """cloud-config ``users`` entries for a Linux VM's accounts, and the names skipped
    because Linux does not accept them. Persistent (unlike the install user); an admin gets
    sudo with its password, except an image's own user (``image_users``: the image default
    users and the build user), which keeps the sudo its image gives it. Always a
    SHA-512-crypt hash, never plain text. For a user the image already has (the build user)
    cloud-init sets the password and does not create it again: that is how the build user's
    template password is replaced at deploy (ADR 0013 §3). ``groups`` (``account_groups``):
    cloud-init adds the account to each, creating a group the image does not have yet (the
    ``wireshark`` group, before tshark is installed; the ``capture_group`` step keeps it)."""
    users, skipped = [], []
    own = image_users()
    for acct in accounts:
        if not POSIX_USERNAME.match(acct.username):
            skipped.append(acct.username)
            continue
        user: dict = {"name": acct.username, "gecos": "TrueNorth range account", "shell": "/bin/bash",
                      "lock_passwd": False, "hashed_passwd": _sha512_crypt(acct.password.reveal())}
        if acct.admin and acct.username not in own:
            user["sudo"] = "ALL=(ALL:ALL) ALL"
        if groups := account_groups(acct):
            user["groups"] = ", ".join(groups)
        users.append(user)
    return users, skipped


ACCOUNT_CHECK = "account:"


def account_checks(names: list[str]) -> list[GuestCommand]:
    """One ``getent passwd <name>`` per account (as the install user; no root needed): exit 0
    when the account exists. Labelled ``account:<name>``; ``accounts_found`` reads them back."""
    return [GuestCommand(f"{ACCOUNT_CHECK}{n}", "/usr/bin/getent", f"passwd {shlex.quote(n)}") for n in names]


def accounts_found(result: dict) -> list[str]:
    """The accounts whose ``account_checks`` command succeeded in an ``install`` result."""
    return [p["name"][len(ACCOUNT_CHECK):] for p in result.get("packages") or []
            if p["name"].startswith(ACCOUNT_CHECK) and p["status"] == "ok"]


def linux_credentials() -> GuestCredentials:
    return GuestCredentials("linux", INSTALL_USER, Secret(secrets.token_urlsafe(24)))


def redact(text: str, *creds: GuestCredentials | RangeAccount | None) -> str:
    out = str(text)
    for c in creds:
        if c is not None and c.password.reveal():
            out = out.replace(c.password.reveal(), "***")
    return out


def _sha512_crypt(password: str) -> str:
    """A SHA-512-crypt hash (``$6$``), pure Python: never the plain password, on any platform."""
    return sha512_crypt(password)


def cloud_init_user(creds: GuestCredentials, today: _dt.date | None = None) -> dict:
    """cloud-config ``users`` entry for the ephemeral install user (passwordless sudo).

    Hashed (SHA-512-crypt), so the guestinfo vCenter readers can see holds no plaintext.
    The account expires after two days even if the clean-up command never runs.
    """
    expires = (today or _dt.datetime.now(_dt.UTC).date()) + _dt.timedelta(days=2)
    return {
        "name": creds.username,
        "gecos": "TrueNorth deploy-time installer (removed after install)",
        "shell": "/bin/sh",
        "sudo": "ALL=(ALL) NOPASSWD:ALL",
        "lock_passwd": False,
        "expiredate": expires.isoformat(),
        "hashed_passwd": _sha512_crypt(creds.password.reveal()),
    }


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class GuestCommand:
    label: str  # the software name, or the name of a bookkeeping step
    program: str
    arguments: str
    ok_codes: frozenset = frozenset({0})
    step: bool = False  # bookkeeping (apt update, cloud-init wait), not a package outcome


def windows_commands(specs: list[InstallSpec], choco_feed: str) -> list[GuestCommand]:
    """One ``choco install`` per catalogue entry, from the depot feed only."""
    out = []
    for spec in specs:
        args = f'install {" ".join(spec.packages)} -y --no-progress --source "{choco_feed}"'
        if spec.version:
            args += f" --version {spec.version}"
        out.append(GuestCommand(spec.name, CHOCO_EXE, args, CHOCO_OK))
    return out


def _sudo(shell: str) -> tuple[str, str]:
    """Run ``shell`` as root with its output appended to the install log in the guest."""
    return "/usr/bin/sudo", "-n /bin/sh -c " + shlex.quote(f"{{ {shell} ; }} >>{INSTALL_LOG} 2>&1")


# Root steps a catalogue entry may name (``linux.post``), run once after the installs; never a
# command from the catalogue itself. ``capture_group``: dumpcap and tcpdump (where installed)
# owned root:wireshark, mode 0750 (a dpkg statoverride where dpkg is, so upgrades keep owner
# and mode; an upgrade drops the capabilities, run the step again), with
# cap_net_raw,cap_net_admin: a ``wireshark`` group member captures without sudo (#621).
_CAPTURE_BINARIES = ("/usr/bin/dumpcap", "/usr/bin/tcpdump", "/usr/sbin/tcpdump")
LINUX_POST_STEPS: dict[str, str] = {
    "capture_group": (
        "getent group wireshark >/dev/null || groupadd --system wireshark; rc=0; "
        f"for b in {' '.join(_CAPTURE_BINARIES)}; do "
        '[ -f "$b" ] && [ ! -L "$b" ] || continue; '
        "if command -v dpkg-statoverride >/dev/null; then "
        'dpkg-statoverride --list "$b" >/dev/null || dpkg-statoverride --update --add root wireshark 0750 "$b" '
        "|| rc=1; "
        'else chgrp wireshark "$b" && chmod 0750 "$b" || rc=1; fi; '
        'setcap cap_net_raw,cap_net_admin=eip "$b" || rc=1; '
        "done; exit $rc"
    ),
}
# The sshd drop-ins cloud-init writes (``ssh_pwauth``: 50-cloud-init.conf, 0600) hold no
# secret; readable, a Student can see the SSH server's settings as sshd_config already shows
# them (issue #621).
SSHD_DROPINS_READABLE = GuestCommand(
    "sshd-config-readable", "/usr/bin/sudo",
    "-n /bin/sh -c " + shlex.quote("for f in /etc/ssh/sshd_config.d/*.conf; do [ -f \"$f\" ] && chmod 0644 \"$f\"; "
                                   "done; exit 0"),
    step=True)


def linux_commands(specs: list[InstallSpec], proxy: str) -> list[GuestCommand]:
    """Wait for cloud-init, refresh apt, then one install per catalogue entry, through the
    depot proxy, then the ``post`` steps the installed entries name (``LINUX_POST_STEPS``), once each."""
    out = [GuestCommand("cloud-init", *_sudo("cloud-init status --wait || true"), step=True)]
    p = shlex.quote(proxy)
    if any(s.manager == "apt" for s in specs):
        apt = (f"DEBIAN_FRONTEND=noninteractive apt-get -q -o Acquire::http::Proxy={p} "
               f"-o Acquire::https::Proxy={p} -o DPkg::Lock::Timeout=600")
        out.append(GuestCommand("apt-update", *_sudo(f"{apt} update"), step=True))
    for spec in specs:
        pkgs = " ".join(shlex.quote(x) for x in spec.packages)
        if spec.manager == "dnf":
            cmd = f"dnf -y -q --setopt=proxy={p} install {pkgs}"
        else:
            cmd = (f"{apt} -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "
                   f"install --no-install-recommends {pkgs}")
        out.append(GuestCommand(spec.name, *_sudo(cmd)))
    # After every install, so a step sees each package that names it (tshark and tcpdump).
    for step in dict.fromkeys(s for spec in specs for s in spec.post):
        if step in LINUX_POST_STEPS:
            out.append(GuestCommand(f"post:{step}", *_sudo(LINUX_POST_STEPS[step])))  # reported as a package
    return out


def linux_cleanup_command(username: str = INSTALL_USER) -> GuestCommand:
    """Lock and delete the install user, a few seconds after this guest operation returns.

    Delayed, because guest operations log in afresh on every call: locking the account at
    once would fail the poll that collects this command's own exit code.
    """
    u = shlex.quote(username)
    later = (f"sleep 15; passwd -l {u}; usermod --expiredate 1 {u}; pkill -KILL -u {u}; userdel -r {u}; "
             f"sed -i '/^{username}[[:space:]]/d' /etc/sudoers.d/90-cloud-init-users")
    shell = f"nohup /bin/sh -c {shlex.quote(later)} >/dev/null 2>&1 &"
    return GuestCommand("cleanup", "/usr/bin/sudo", "-n /bin/sh -c " + shlex.quote(shell), step=True)


# --------------------------------------------------------------------------- #
# Guest operations
# --------------------------------------------------------------------------- #


class GuestNotReadyError(RuntimeError):
    """Guest operations did not become usable before the deadline."""


AUTH_LOST_MIN_FAULTS = 3  # login faults in a row before GuestSession.run may report auth_lost
AUTH_LOST_MIN_AGE = 60  # seconds a login-fault streak must last before auth_lost, budget or not


def login_fault(exc: BaseException) -> bool:
    """True for the faults vCenter returns when the guest no longer accepts the session's
    login: ``InvalidGuestLogin``, or the general system error (``vmodl.fault.SystemError``,
    "vix error codes = (1, 0)") seen while a forest promotion converts the local SAM.
    Tools down, guest operations unavailable or a lost connection are not login faults."""
    if vim is None or vmodl is None:
        return False
    return isinstance(exc, (vim.fault.InvalidGuestLogin, vmodl.fault.SystemError))


class GuestSession:
    """Run programs inside one VM as ``creds`` (blocking pyVmomi; call through a thread)."""

    def __init__(self, content, vm, creds: GuestCredentials, *, poll: float = 5.0,
                 clock: Callable[[], float] | None = None, sleep: Callable[[float], None] | None = None,
                 transfer_host: str | None = None, put: Callable[[str, bytes], None] | None = None):
        gom = content.guestOperationsManager
        self._pm = gom.processManager
        self._am = gom.authManager
        self._fm = getattr(gom, "fileManager", None)
        self.vm = vm
        self.creds = creds
        self._poll = poll
        self._clock = clock or (lambda: time.monotonic())
        self._sleep = sleep or (lambda s: time.sleep(s))
        self._transfer_host = transfer_host  # the ESXi host that answers a `*` transfer URL
        self._put = put or _https_put
        self.listing_faults: dict[str, int] = {}  # the last run's failed listings, by fault type
        self.auth_lost_for = 0.0  # the last run's login-fault streak, when it returned auth_lost

    def _auth(self):
        return vim.vm.guest.NamePasswordAuthentication(
            username=self.creds.username, password=self.creds.password.reveal(), interactiveSession=False
        )

    def wait_ready(self, deadline: float) -> None:
        """Until VMware Tools runs, guest customization has finished and the login works."""
        last = "VMware Tools not running"
        while True:
            try:
                guest = self.vm.guest
                ready = bool(getattr(guest, "guestOperationsReady", False))
                if self.creds.family == "windows":
                    status = getattr(getattr(guest, "customizationInfo", None), "customizationStatus", None)
                    if status == "TOOLSDEPLOYPKG_FAILED":
                        raise GuestNotReadyError("guest customization (Sysprep) failed")
                    if status is not None and status != "TOOLSDEPLOYPKG_SUCCEEDED":
                        ready, last = False, f"guest customization {status}"
                if ready:
                    self._am.ValidateCredentialsInGuest(vm=self.vm, auth=self._auth())
                    return
            except GuestNotReadyError:
                raise
            except Exception as exc:  # noqa: BLE001 — not up yet: InvalidGuestLogin, GuestOperationsUnavailable…
                last = redact(getattr(exc, "msg", None) or type(exc).__name__, self.creds)
            if self._clock() >= deadline:
                raise GuestNotReadyError(f"guest operations not ready before the deadline: {last}")
            self._sleep(self._poll)

    def wait_tools(self, deadline: float) -> None:
        """Until VMware Tools reports guest operations ready, with no login (the password the
        guest has may be one of several). ``GuestNotReadyError`` at the deadline."""
        while not bool(getattr(getattr(self.vm, "guest", None), "guestOperationsReady", False)):
            if self._clock() >= deadline:
                raise GuestNotReadyError("guest operations not ready before the deadline: VMware Tools not running")
            self._sleep(self._poll)

    def try_login(self) -> bool | None:
        """One guest-operations login attempt as ``creds``, no retry: True accepted, False
        refused (``InvalidGuestLogin``), None when it says nothing about the password (guest
        operations unavailable, Tools not running, a vCenter error). Never raises."""
        try:
            self._am.ValidateCredentialsInGuest(vm=self.vm, auth=self._auth())
        except Exception as exc:  # noqa: BLE001 — classified, never re-raised (it may name the login)
            fault = getattr(getattr(vim, "fault", None), "InvalidGuestLogin", None) if vim is not None else None
            if (fault is not None and isinstance(exc, fault)) or type(exc).__name__ == "InvalidGuestLogin":
                return False
            return None
        return True

    def upload(self, path: str, data: bytes, deadline: float, *, overwrite: bool = True,
               posix_mode: int | None = None) -> None:
        """Write ``data`` to ``path`` in the guest over the file-transfer API (HTTPS PUT to the
        ESXi host). The payload never touches a guest command line: this is how a secret the
        setup needs reaches the guest. ``posix_mode`` (Linux): the file's permissions as
        created (0o600 for a secret). ``GuestNotReadyError`` wraps a transfer that cannot run
        (the worker must reach the ESXi host on 443; mblanke/TrueNorth#194)."""
        if self._fm is None:
            raise GuestNotReadyError("the guest file manager is unavailable (VMware Tools / vCenter)")
        attrs = (vim.vm.guest.FileManager.PosixFileAttributes(permissions=posix_mode) if posix_mode is not None
                 else vim.vm.guest.FileManager.FileAttributes())
        try:
            url = self._fm.InitiateFileTransferToGuest(
                vm=self.vm, auth=self._auth(), guestFilePath=path, fileAttributes=attrs,
                fileSize=len(data), overwrite=overwrite)
            if self._transfer_host:  # vCenter returns `*` for the host the VM runs on
                url = url.replace("https://*/", f"https://{self._transfer_host}/").replace(
                    "https://*:", f"https://{self._transfer_host}:")
            self._put(url, data)
        except GuestNotReadyError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GuestNotReadyError(
                f"could not transfer a file to the guest (reach the ESXi host on 443; #194): "
                f"{redact(getattr(exc, 'msg', None) or type(exc).__name__, self.creds)}") from None

    def start_detached(self, program: str, arguments: str) -> int:
        """Start a program and return its PID without waiting: a setup that outlives the
        guest-operations call (1-2 h), polled later through the status file it writes."""
        spec = vim.vm.guest.ProcessManager.ProgramSpec(programPath=program, arguments=arguments)
        return self._pm.StartProgramInGuest(vm=self.vm, auth=self._auth(), spec=spec)

    def _tools_state(self) -> tuple[str, object, str]:
        """(``toolsRunningStatus``, ``guestOperationsReady``, ``runtime.powerState``) as vCenter
        reports them now; ``("unreadable", None, "unreadable")`` when the read fails."""
        try:
            g = getattr(self.vm, "guest", None)
            power = str(getattr(getattr(self.vm, "runtime", None), "powerState", ""))
            return str(getattr(g, "toolsRunningStatus", "")), getattr(g, "guestOperationsReady", None), power
        except Exception:  # noqa: BLE001 — logged as unreadable, never raised mid-promotion
            return "unreadable", None, "unreadable"

    @staticmethod
    def _vm_known_off(state: tuple[str, object, str]) -> bool:
        """The VM reads as powered off or suspended: a login fault now is about the VM, not the
        login. Tools is not asked: on the work site a forest promotion stopped VMware Tools in
        the guest (2026-12-15: powered on, Tools not running for 15+ min) and, before that,
        guest operations read not ready (2026-12-14); both times the streak went uncounted and
        the run timed out on a working DC. The promotion runs with -NoRebootOnCompletion, so a
        powered-on guest is not rebooting."""
        return state[2] in ("poweredOff", "suspended")

    def run(self, cmd: GuestCommand, deadline: float, *, auth_lost_after: float | None = None,
            auth_lost_by: float | None = None, auth_lost_stop: float | None = None) -> tuple[str, int | None]:
        """Start ``cmd`` and wait for it: (``ok`` | ``failed`` | ``timeout`` | ``auth_lost``,
        exit code). ``listing_faults`` then counts, by fault type, the listings that failed.

        A failed listing is a transient guest-ops hiccup that the deadline bounds. With
        ``auth_lost_after`` (seconds), a streak of login faults (``login_fault``, unless the VM
        reads as powered off; at least ``AUTH_LOST_MIN_FAULTS``; no listing in between that worked) returns
        ``("auth_lost", None)`` once it has lasted that long, or at ``auth_lost_by`` (default
        ``deadline``) if that comes first: the command took the login away (a domain
        controller promotion converts the local SAM). Short of ``auth_lost_stop`` the streak
        has lasted at least ``AUTH_LOST_MIN_AGE``; ``auth_lost_for`` then holds how long it lasted, so a caller can
        tell a full settle window from one the budget cut short. While such a streak runs, the
        wait goes on past ``deadline`` up to ``auth_lost_by``, and never past ``auth_lost_stop``
        (then ``auth_lost`` whatever the streak's age). The process is not terminated then; it
        cannot be, and it is the one doing the work."""
        spec = vim.vm.guest.ProcessManager.ProgramSpec(programPath=cmd.program, arguments=cmd.arguments)
        pid = self._pm.StartProgramInGuest(vm=self.vm, auth=self._auth(), spec=spec)
        self.listing_faults = {}
        self.auth_lost_for = 0.0
        by = deadline if auth_lost_by is None else auth_lost_by
        lost_since: float | None = None  # first login fault since the last listing that worked
        faults = 0
        logged_state: tuple[str, object, str] | None = None
        while True:
            try:
                procs = self._pm.ListProcessesInGuest(vm=self.vm, auth=self._auth(), pids=[pid])
                lost_since, faults = None, 0
            except Exception as exc:  # noqa: BLE001 — classified below, never re-raised (it may name the login)
                procs = []
                kind = type(exc).__name__
                self.listing_faults[kind] = self.listing_faults.get(kind, 0) + 1
                if auth_lost_after is not None and login_fault(exc):
                    state = self._tools_state()
                    counted = not self._vm_known_off(state)
                    if state != logged_state:  # each change of Tools or power state during the streak
                        logged_state = state
                        logger.warning("%s: guest login refused while %s runs (%s; tools %s, guest operations "
                                       "ready %s, power %s; %s)", getattr(self.vm, "name", ""), cmd.label, kind,
                                       state[0], state[1], state[2],
                                       "counted" if counted else "not counted: the VM is off")
                    if counted:
                        if lost_since is None:
                            lost_since = self._clock()
                        faults += 1
            if procs and procs[0].endTime is not None:
                code = procs[0].exitCode
                return ("ok" if code in cmd.ok_codes else "failed"), code
            now = self._clock()
            if lost_since is not None and faults >= AUTH_LOST_MIN_FAULTS:
                age = now - lost_since
                if (age >= auth_lost_after or (now >= by and age >= AUTH_LOST_MIN_AGE)
                        or (auth_lost_stop is not None and now >= auth_lost_stop)):
                    self.auth_lost_for = age
                    return "auth_lost", None
            elif now >= deadline:
                with contextlib.suppress(Exception):
                    self._pm.TerminateProcessInGuest(vm=self.vm, auth=self._auth(), pid=pid)
                return "timeout", None
            self._sleep(self._poll)


def install(session: GuestSession, commands: list[GuestCommand], deadline: float,
            cleanup: GuestCommand | None = None) -> dict:
    """Run ``commands`` in order, then ``cleanup``. Returns the VM's software outcome.

    ``{"status": ok | partial | failed, "packages": [{"name", "status", "exit_code"}],
    "error": "..."}``; ``status`` is ``ok`` only when every package installed.
    """
    creds = session.creds
    packages: list[dict] = []
    error = ""
    names = [c.label for c in commands if not c.step]
    try:
        session.wait_ready(deadline)
    except Exception as exc:  # noqa: BLE001
        error = redact(str(exc), creds)
        packages = [{"name": n, "status": "not_run", "exit_code": None} for n in names]
        cleanup = None  # the login does not work, so neither would the clean-up
    else:
        try:
            for cmd in commands:
                if session._clock() >= deadline:
                    status, code = "timeout", None
                else:
                    logger.info("guest install on %s: %s", getattr(session.vm, "name", ""), cmd.label)
                    try:
                        status, code = session.run(cmd, deadline)
                    except Exception as exc:  # noqa: BLE001
                        status, code = "failed", None
                        error = error or redact(getattr(exc, "msg", None) or str(exc), creds)
                if cmd.step:
                    if status != "ok":
                        logger.warning("guest install step %s ended %s (exit %s)", cmd.label, status, code)
                    continue
                packages.append({"name": cmd.label, "status": status, "exit_code": code})
        finally:
            if cleanup is not None:
                try:
                    status, code = session.run(cleanup, max(deadline, session._clock() + CLEANUP_GRACE))
                except Exception as exc:  # noqa: BLE001
                    status, code = "failed", None
                    logger.warning("install user clean-up failed: %s", redact(str(exc), creds))
                if status != "ok":
                    error = error or f"could not remove the install user (clean-up {status}, exit {code})"
    good = sum(1 for p in packages if p["status"] == "ok")
    overall = "ok" if packages and good == len(packages) and not error else ("partial" if good else "failed")
    if not packages and not error:
        overall = "ok"
    out = {"status": overall, "packages": packages}
    if error:
        out["error"] = error
    return out
