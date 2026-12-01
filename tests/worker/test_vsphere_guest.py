# Author: Marc-Andre Blanke
# Created: 2026-10-07T14:21:59Z
"""Deploy-time software: the catalogue, the guest commands, guest-ops sessions, uplink pool.

The end-to-end provision flow (customization -> guest ops -> result) is in
test_vsphere_provision.py; these are the pieces on their own.
"""

from __future__ import annotations

import datetime as dt
import pickle
from types import SimpleNamespace

import pytest
from pyVmomi import vim
from worker import software_catalogue as cat
from worker import uplink_pool
from worker.provisioners import vsphere_guest as guest
from worker.provisioners import vsphere_infra as infra

# --------------------------------------------------------------------------- #
# Catalogue
# --------------------------------------------------------------------------- #


@pytest.fixture(scope="module")
def catalogue():
    return cat.load()  # the real content/catalogue/software_catalogue.yaml


class TestCatalogue:
    def test_the_shipped_file_loads_and_covers_the_build_sheet(self, catalogue):
        for name in ("7zip", "googlechrome", "firefoxesr", "notepadplusplus", "vscode", "git", "python",
                     "wireshark", "sysinternals", "putty", "winscp", "adobereader", "vlc", "nginx", "apache2",
                     "mariadb-server", "postgresql", "redis", "bind9", "postfix", "tcpdump"):
            assert name in catalogue.entries, name
        assert {"dns", "iis", "dhcp"} <= catalogue.roles

    def test_windows_maps_to_chocolatey(self, catalogue):
        specs, warnings = cat.resolve(["7zip", "Chrome", "notepad++"], "windows", "windows-server-2022", catalogue)
        assert [(s.name, s.manager, s.packages) for s in specs] == [
            ("7zip", "choco", ("7zip",)), ("googlechrome", "choco", ("googlechrome",)),
            ("notepadplusplus", "choco", ("notepadplusplus",))]
        assert warnings == []

    def test_linux_apt_or_dnf_by_distro(self, catalogue):
        apt, _ = cat.resolve(["apache", "bind9"], "linux", "ubuntu-2404", catalogue)
        assert [(s.manager, s.packages) for s in apt] == [("apt", ("apache2",)), ("apt", ("bind9", "bind9-utils"))]
        dnf, _ = cat.resolve(["apache", "bind9"], "linux", "rocky-9", catalogue)
        assert [(s.manager, s.packages) for s in dnf] == [("dnf", ("httpd",)), ("dnf", ("bind", "bind-utils"))]

    def test_unknown_warns_roles_are_silent_and_duplicates_collapse(self, catalogue):
        specs, warnings = cat.resolve(["dns", "IIS", "frobnicator", "git", "Git"], "windows", "win11", catalogue)
        assert [s.name for s in specs] == ["git"]
        assert warnings == ["software 'frobnicator' is not in the software catalogue; skipped"]

    def test_known_but_not_for_this_os_family_warns(self, catalogue):
        specs, warnings = cat.resolve(["sysinternals"], "linux", "ubuntu-2404", catalogue)
        assert specs == [] and "no apt install" in warnings[0]
        specs, warnings = cat.resolve(["nginx"], "windows", "srv2022", catalogue)
        assert specs == [] and "no windows install" in warnings[0]

    def test_pinned_version(self):
        c = cat.parse({"software": {"python": {"windows": {"choco": "python", "version": "3.12.7"}}}})
        (spec,), _ = cat.resolve(["python"], "windows", "win", c)
        assert spec.version == "3.12.7"
        assert guest.windows_commands([spec], "http://d/")[0].arguments.endswith("--version 3.12.7")

    def test_offline_flag(self):
        c = cat.parse({"software": {
            "wrapper": {"windows": {"choco": "wrapper"}},  # no flag on a Windows entry: false
            "internal": {"windows": {"choco": "internal"}, "offline": True},
            "both": {"windows": {"choco": "both"}, "linux": {"apt": ["both"]}, "offline": False},
            "aptonly": {"linux": {"apt": ["aptonly"]}},
        }})
        win, _ = cat.resolve(["wrapper", "internal", "both"], "windows", "win11", c)
        assert {s.name: s.offline for s in win} == {"wrapper": False, "internal": True, "both": False}
        lin, _ = cat.resolve(["both", "aptonly"], "linux", "ubuntu-2404", c)
        assert all(s.offline for s in lin)  # apt/dnf: the depot's caching proxy
        assert cat.is_offline({"linux": {"apt": ["x"]}}) and not cat.is_offline({"windows": {"choco": "x"}})

    def test_shipped_windows_entries_are_offline_ready(self, catalogue):
        names = [n for n, e in catalogue.entries.items() if (e.get("windows") or {}).get("choco")]
        specs, _ = cat.resolve(names, "windows", "win11", catalogue)
        assert specs and all(s.offline for s in specs), [s.name for s in specs if not s.offline]

    def test_worker_warns_when_installing_a_non_offline_package(self, caplog):
        from worker.provisioners import vsphere_api

        specs = [cat.InstallSpec("7zip", "choco", ("7zip",), offline=True),
                 cat.InstallSpec("wrapper", "choco", ("wrapper",), offline=False)]
        with caplog.at_level("WARNING", logger=vsphere_api.logger.name):
            assert vsphere_api.warn_not_offline("WS01", specs) == ["wrapper"]
        assert any("WS01" in r.getMessage() and "wrapper" in r.getMessage() and "not offline-ready"
                   in r.getMessage() for r in caplog.records)
        assert vsphere_api.warn_not_offline("WS01", specs[:1]) == []

    def test_bad_or_missing_file(self, tmp_path):
        with pytest.raises(cat.CatalogueError):
            cat.load(tmp_path / "nope.yaml")
        (tmp_path / "bad.yaml").write_text("roles: []\n")
        with pytest.raises(cat.CatalogueError):
            cat.load(tmp_path / "bad.yaml")

    def test_env_overrides_the_path(self, tmp_path, monkeypatch):
        f = tmp_path / "c.yaml"
        f.write_text("software:\n  foo:\n    linux: {apt: [foo]}\n")
        monkeypatch.setenv("TN_SOFTWARE_CATALOGUE", str(f))
        assert set(cat.load().entries) == {"foo"}


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #


class TestCommands:
    def test_choco_from_the_depot_feed_only(self):
        specs = [cat.InstallSpec("7zip", "choco", ("7zip",))]
        (cmd,) = guest.windows_commands(specs, "http://10.30.32.10:8081/repository/chocolatey/")
        assert cmd.program == r"C:\ProgramData\chocolatey\bin\choco.exe"
        assert cmd.arguments == 'install 7zip -y --no-progress --source "http://10.30.32.10:8081/repository/chocolatey/"'
        assert 3010 in cmd.ok_codes and 1 not in cmd.ok_codes

    def test_apt_through_the_depot_proxy(self):
        cmds = guest.linux_commands([cat.InstallSpec("nginx", "apt", ("nginx",))], "http://10.30.32.10")
        assert [c.label for c in cmds] == ["cloud-init", "apt-update", "nginx"]
        assert [c.step for c in cmds] == [True, True, False]
        assert all(c.program == "/usr/bin/sudo" and c.arguments.startswith("-n /bin/sh -c ") for c in cmds)
        assert "Acquire::http::Proxy=http://10.30.32.10" in cmds[2].arguments
        assert "Acquire::https::Proxy=http://10.30.32.10" in cmds[2].arguments
        assert ">>/var/log/tn-software-install.log" in cmds[2].arguments

    def test_dnf_through_the_depot_proxy(self):
        cmds = guest.linux_commands([cat.InstallSpec("nginx", "dnf", ("nginx",))], "http://10.30.32.10")
        assert [c.label for c in cmds] == ["cloud-init", "nginx"]  # no apt update
        assert "dnf -y -q --setopt=proxy=http://10.30.32.10 install nginx" in cmds[1].arguments

    def test_cleanup_locks_and_deletes_the_user(self):
        cmd = guest.linux_cleanup_command()
        for part in ("passwd -l", "usermod --expiredate 1", "pkill -KILL -u", "userdel -r", "nohup", "sleep 15"):
            assert part in cmd.arguments

    def test_cloud_init_user(self):
        creds = guest.linux_credentials()
        user = guest.cloud_init_user(creds, today=dt.date(2026, 10, 3))
        assert user["name"] == "tn-install" and user["lock_passwd"] is False
        assert user["expiredate"] == "2026-10-05"
        hashed = user.get("hashed_passwd")
        assert hashed.startswith("$6$") if hashed else user["plain_text_passwd"] == creds.password.reveal()


# --------------------------------------------------------------------------- #
# Secrets
# --------------------------------------------------------------------------- #


class TestSecret:
    def test_never_prints_or_pickles(self):
        creds = guest.windows_credentials()
        pw = creds.password.reveal()
        assert pw not in repr(creds) and pw not in str(creds.password) and pw not in f"{creds}"
        with pytest.raises(TypeError):
            pickle.dumps(creds)
        assert guest.redact(f"bad {pw} here", creds, None) == "bad *** here"

    def test_windows_password_meets_complexity_and_is_used_by_sysprep(self):
        creds = guest.windows_credentials()
        pw = creds.password.reveal()
        assert any(c.isdigit() for c in pw) and any(c.isalpha() for c in pw) and "!" in pw
        vm_def = {"name": "r-dc01", "node_id": "dc01", "nics": [{"ip": "10.0.0.5", "gateway": "10.0.0.1"}]}
        spec = infra.windows_customization(vm_def, pw)
        assert spec.identity.guiUnattended.password.value == pw
        other = infra.windows_customization(vm_def)
        assert other.identity.guiUnattended.password.value not in ("", pw)


class TestWindowsTimeZone:
    """#526: the work site's vCenter 8.0.3 refused govc's Windows customization with -tz 85 /
    -tz 035: govc reads -tz as hex, so those were 133 and 53, not valid indexes. The default is
    35, Eastern Standard Time (owner decision 2026-11-23); VSPHERE_WINDOWS_TIMEZONE sets another
    decimal index from the Microsoft table (0 for the wire default govc sends without -tz)."""

    VM = {"name": "r-ws01", "node_id": "ws01", "nics": [{"ip": "10.0.0.7", "gateway": "10.0.0.1"}]}

    def test_the_default_is_eastern_standard_time(self, monkeypatch):
        from pyVmomi.SoapAdapter import Serialize

        monkeypatch.delenv("VSPHERE_WINDOWS_TIMEZONE", raising=False)
        spec = infra.windows_customization(self.VM, "Pw-1234567!")
        assert spec.identity.guiUnattended.timeZone == 35
        assert b"<timeZone>35</timeZone>" in Serialize(spec)  # decimal on the wire, not govc's hex

    def test_blank_setting_is_the_default(self, monkeypatch):
        monkeypatch.setenv("VSPHERE_WINDOWS_TIMEZONE", "  ")
        assert infra.windows_customization(self.VM, "Pw-1234567!").identity.guiUnattended.timeZone == 35

    @pytest.mark.parametrize(("raw", "index"), [("85", 85), (" 085 ", 85), ("0", 0), ("210", 210)])
    def test_a_configured_index_is_passed_through(self, monkeypatch, raw, index):
        monkeypatch.setenv("VSPHERE_WINDOWS_TIMEZONE", raw)  # decimal: 35 Eastern, 85 GMT
        assert infra.windows_customization(self.VM, "Pw-1234567!").identity.guiUnattended.timeZone == index

    # 133 and 53: what the site's "govc -tz 85" / "-tz 035" really sent (hex), not indexes.
    @pytest.mark.parametrize("raw", ["0x55", "GMT", "-1", "85.0", "+85", "133", "53", "2147483648"])
    def test_a_malformed_index_is_refused_with_the_setting_named(self, monkeypatch, raw):
        monkeypatch.setenv("VSPHERE_WINDOWS_TIMEZONE", raw)
        with pytest.raises(ValueError, match="VSPHERE_WINDOWS_TIMEZONE"):
            infra.windows_customization(self.VM, "Pw-1234567!")


class TestWindowsClientAdministrator:
    """Site, 2026-11-30 (vCenter 8, ESXi 8): on Windows 11 clones the range Administrator
    password got ``SystemError ... vix error codes = (1, 0)`` from ValidateCredentialsInGuest
    while a wrong one got InvalidGuestLogin: Sysprep /generalize leaves the built-in
    Administrator disabled on a client edition. Server 2022 clones with the same spec log in.
    A client clone now logs on once as Administrator (AutoLogon with Administrator enables the
    account, Microsoft Learn), and its first-logon commands enable it, stop further autologons
    (the LogonCount +1 issue) and log the session off. Servers keep the old spec."""

    PW = "Pw-1234567!"

    @staticmethod
    def _vm(os_name: str = "", template: str = "") -> dict:
        vm = {"name": "r-ws01", "node_id": "ws01", "nics": [{"ip": "10.0.0.7", "gateway": "10.0.0.1"}]}
        return {**vm, **({"os": os_name} if os_name else {}), **({"template_name": template} if template else {})}

    @pytest.mark.parametrize(("os_name", "template"), [("windows-11", ""), ("windows-10-ltsc", ""),
                                                       ("", "win11-analyst"), ("win10-22h2", "")])
    def test_a_client_clone_logs_on_once_as_administrator_and_enables_it(self, os_name, template):
        spec = infra.windows_customization(self._vm(os_name, template), self.PW)
        unattended = spec.identity.guiUnattended
        assert unattended.autoLogon is True and unattended.autoLogonCount == 1
        assert unattended.password.value == self.PW
        commands = list(spec.identity.guiRunOnce.commandList)
        assert commands[0] == "net user Administrator /active:yes"
        assert any("AutoLogonCount /t REG_DWORD /d 0 /f" in c for c in commands)
        # Deletes a plaintext DefaultPassword and can never fail, so the logoff after it runs.
        assert any(c.startswith("cmd /c reg delete") and "/v DefaultPassword /f" in c and c.endswith("& exit 0")
                   for c in commands)
        assert commands[-1] == "shutdown /l"  # the autologon session is logged off last
        assert all(self.PW not in c for c in commands)  # never a password on a command line
        # Answers ping from inside the range even if the build's Administrator login later fails
        # (vsphere_icmp_echo then replaces it by this display name): echo request in, nothing else.
        from worker.provisioners import vsphere_icmp_echo as icmp_echo

        rules = [c for c in commands if c.startswith("netsh")]
        assert rules == [f'netsh advfirewall firewall add rule name="{icmp_echo.DISPLAY_NAME}" dir=in action=allow '
                         "protocol=icmpv4:8,any profile=domain,private,public"]

    @pytest.mark.parametrize(("os_name", "template"), [("windows-server-2022", ""), ("windows-server-2019", ""),
                                                       ("", "srv2022-exchange2019"), ("", "srv2025")])
    def test_a_server_clone_keeps_the_spec_that_works_on_site(self, os_name, template):
        from pyVmomi.SoapAdapter import Serialize

        spec = infra.windows_customization(self._vm(os_name, template), self.PW)
        assert spec.identity.guiUnattended.autoLogon is False and spec.identity.guiUnattended.autoLogonCount == 0
        assert spec.identity.guiRunOnce is None
        assert b"guiRunOnce" not in Serialize(spec)

    def test_client_detection(self):
        assert infra.windows_client({"os": "windows-11"})
        assert not infra.windows_client({"os": "windows-server-2022"})
        assert not infra.windows_client({"os": "ubuntu-2404"})
        assert not infra.windows_client({"template_name": "srv2022"})
        assert not infra.windows_client({"os": "win2022"}) and not infra.windows_client({"os": "windows-2019"})


# --------------------------------------------------------------------------- #
# Guest-ops session
# --------------------------------------------------------------------------- #


class FakeOps:
    def __init__(self, ready_after=0, codes=None, hang=False):
        self.processManager = self.authManager = self
        self.ready_after = ready_after
        self.codes = list(codes or [])
        self.hang = hang
        self.validations = 0
        self.terminated = []

    def ValidateCredentialsInGuest(self, vm, auth):  # noqa: N802
        self.validations += 1
        if self.validations <= self.ready_after:
            raise vim.fault.InvalidGuestLogin()

    def StartProgramInGuest(self, vm, auth, spec):  # noqa: N802
        return 7

    def ListProcessesInGuest(self, vm, auth, pids):  # noqa: N802
        if self.hang:
            return [SimpleNamespace(endTime=None, exitCode=None)]
        return [SimpleNamespace(endTime="t", exitCode=self.codes.pop(0) if self.codes else 0)]

    def TerminateProcessInGuest(self, vm, auth, pid):  # noqa: N802
        self.terminated.append(pid)


def _session(ops, family="linux", status="TOOLSDEPLOYPKG_SUCCEEDED"):
    clock = [0.0]
    vm = SimpleNamespace(name="vm", guest=SimpleNamespace(
        guestOperationsReady=True, customizationInfo=SimpleNamespace(customizationStatus=status)))
    creds = guest.windows_credentials() if family == "windows" else guest.linux_credentials()
    s = guest.GuestSession(SimpleNamespace(guestOperationsManager=ops), vm, creds, poll=10,
                           clock=lambda: clock[0], sleep=lambda d: clock.__setitem__(0, clock[0] + d))
    return s, clock


SPECS = [cat.InstallSpec("nginx", "apt", ("nginx",)), cat.InstallSpec("redis", "apt", ("redis-server",))]


class TestGuestInstall:
    def test_waits_for_the_login_then_runs_everything(self):
        ops = FakeOps(ready_after=3)
        s, _ = _session(ops)
        out = guest.install(s, guest.linux_commands(SPECS, "http://d"), 1000, guest.linux_cleanup_command())
        assert out == {"status": "ok", "packages": [
            {"name": "nginx", "status": "ok", "exit_code": 0}, {"name": "redis", "status": "ok", "exit_code": 0}]}
        assert ops.validations == 4

    def test_failed_package_is_partial(self):
        ops = FakeOps(codes=[0, 0, 100, 0, 0])  # cloud-init, update, nginx=100, redis, cleanup
        s, _ = _session(ops)
        out = guest.install(s, guest.linux_commands(SPECS, "http://d"), 1000, guest.linux_cleanup_command())
        assert out["status"] == "partial"
        assert out["packages"][0] == {"name": "nginx", "status": "failed", "exit_code": 100}

    def test_never_ready_means_nothing_ran(self):
        ops = FakeOps(ready_after=10**6)
        s, _ = _session(ops)
        out = guest.install(s, guest.linux_commands(SPECS, "http://d"), 100, guest.linux_cleanup_command())
        assert out["status"] == "failed" and "not ready" in out["error"]
        assert [p["status"] for p in out["packages"]] == ["not_run", "not_run"]

    def test_windows_waits_while_sysprep_runs(self):
        ops = FakeOps()
        s, _ = _session(ops, family="windows", status="TOOLSDEPLOYPKG_RUNNING")
        with pytest.raises(guest.GuestNotReadyError, match="TOOLSDEPLOYPKG_RUNNING"):
            s.wait_ready(50)
        assert ops.validations == 0
        s, _ = _session(FakeOps(), family="windows", status="TOOLSDEPLOYPKG_FAILED")
        with pytest.raises(guest.GuestNotReadyError, match="Sysprep"):
            s.wait_ready(50)

    def test_timeout_terminates_and_skips_the_rest(self):
        ops = FakeOps(hang=True)
        s, clock = _session(ops, family="windows")
        cmds = guest.windows_commands([cat.InstallSpec("a", "choco", ("a",)), cat.InstallSpec("b", "choco", ("b",))],
                                      "http://d/")
        out = guest.install(s, cmds, 100)
        assert out["packages"] == [{"name": "a", "status": "timeout", "exit_code": None},
                                   {"name": "b", "status": "timeout", "exit_code": None}]
        assert out["status"] == "failed" and ops.terminated == [7]


# --------------------------------------------------------------------------- #
# Uplink pool and the edge firewall
# --------------------------------------------------------------------------- #


class TestUplinkPool:
    def test_parse(self):
        assert uplink_pool.parse_ip_pool("10.30.32.100-10.30.32.102") == ["10.30.32.100", "10.30.32.101",
                                                                          "10.30.32.102"]
        assert uplink_pool.parse_ip_pool("10.30.32.100-101, 10.30.32.150") == ["10.30.32.100", "10.30.32.101",
                                                                              "10.30.32.150"]
        with pytest.raises(ValueError):
            uplink_pool.parse_ip_pool("")
        with pytest.raises(ValueError):
            uplink_pool.parse_ip_pool("10.0.0.9-10.0.0.1")


class TestPickEdge:
    def test_order(self):
        vyos = {"name": "r", "os": "vyos", "role": "router"}
        fw = {"name": "f", "os": "pfsense", "role": "firewall"}
        flagged = {"name": "g", "os": "opnsense", "role": "gateway", "edge": True}
        web = {"name": "w", "os": "ubuntu-2404", "role": "server"}
        assert infra.pick_edge([web, vyos, fw]) is fw
        assert infra.pick_edge([web, vyos, fw, flagged]) is flagged
        assert infra.pick_edge([web, vyos]) is vyos
        assert infra.pick_edge([web]) is None


# --------------------------------------------------------------------------- #
# Guest file transfer (secrets reach the guest this way, never a command line)
# --------------------------------------------------------------------------- #


class _FM:
    def __init__(self):
        self.calls = []

    def InitiateFileTransferToGuest(self, vm, auth, guestFilePath, fileAttributes, fileSize, overwrite):  # noqa: N802, N803
        self.calls.append((guestFilePath, fileSize, overwrite))
        return "https://*/guestFile?id=7&token=ticket-secret-123"


def _upload_session(put):
    gom = SimpleNamespace(processManager=object(), authManager=object(), fileManager=_FM())
    creds = guest.GuestCredentials("windows", "CORP\\Administrator", guest.Secret("Dc-Pass-1!"))
    return guest.GuestSession(SimpleNamespace(guestOperationsManager=gom), SimpleNamespace(name="vm"), creds,
                              transfer_host="esx02.lab", put=put), gom.fileManager


def test_upload_puts_the_bytes_to_the_esxi_host_not_a_command_line():
    sent = []
    s, fm = _upload_session(lambda url, data: sent.append((url, data)))
    s.upload("C:\\TrueNorth\\deploy\\secrets.json", b"{\"k\": 1}", 100)
    assert fm.calls == [("C:\\TrueNorth\\deploy\\secrets.json", 8, True)]
    assert sent == [("https://esx02.lab/guestFile?id=7&token=ticket-secret-123", b"{\"k\": 1}")]


def test_an_unreachable_esxi_host_is_a_clear_error_without_the_password():
    def fail(url, data):
        raise ConnectionError("connect timeout")

    s, _ = _upload_session(fail)
    with pytest.raises(guest.GuestNotReadyError, match="#194") as exc:
        s.upload("C:\\x", b"x", 100)
    assert "Dc-Pass-1!" not in str(exc.value)


def test_the_transfer_url_never_reaches_a_log_line(monkeypatch, caplog):
    import httpx

    caplog.set_level("DEBUG")
    transport = httpx.MockTransport(lambda request: httpx.Response(200))
    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=transport, **kw))
    url = "https://esx02.lab/guestFile?id=7&token=ticket-secret-123"
    guest._https_put(url, b"data")
    assert "ticket-secret-123" not in caplog.text and "/guestFile" not in caplog.text
