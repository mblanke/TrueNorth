# Author: Marc-Andre Blanke
# Created: 2026-12-01T18:05:00Z
"""The forest-root DC's domain once the forest is up (worker/provisioners/vsphere_domain_setup.py).

Issue #621 (all 20 small-enterprise courses run on a real range, 2026-12-01): the domain held
no user a Student could sign in with, lockout was off, dc-01 kept no DNS query log and its
clock was 5 h off in UTC. Held here: which accounts become domain users, that their passwords
reach the guest only by file transfer and are proven there, what the domain settings script
does, and how its outcome is read. Guest operations are faked at the GuestSession level; the
order in the provision flow is in test_vsphere_provision.py, TestDomainMembers.
"""

from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest
from worker.provisioners import vsphere_domain_setup as ds
from worker.provisioners import vsphere_guest as guest
from worker.provisioners import vsphere_products as vp

ADMIN_PW = "Dc-Admin-Pass-1!"
STUDENT_PW = "Student-Pass-2!"
SECOND_PW = "Student-Pass-3!"


def _decode(arguments: str) -> str:
    return base64.b64decode(arguments.rsplit(" ", 1)[1]).decode("utf-16-le")


def _acct(name: str, pw: str, admin: bool = False, student: bool = False) -> guest.RangeAccount:
    return guest.RangeAccount(name, guest.Secret(pw), admin, student_visible=student)


def _dc(**over) -> dict:
    return {
        "name": "r-dc01",
        "roles": ["ad-ds", "dns"],
        "ad_domain": "range.local",
        "ad_forest_root": True,
        "nics": [{"ip": "10.0.2.10", "gateway": "10.0.2.1"}],
        "_guest": guest.GuestCredentials("windows", "Administrator", guest.Secret(ADMIN_PW)),
        "_accounts": [
            _acct("Administrator", ADMIN_PW, True),
            _acct("student", STUDENT_PW, student=True),
            _acct("student2", SECOND_PW, student=True),
            _acct("helpdesk", "Helpdesk-Pass-4!", True),
            _acct("RANGE\\bad", "Bad-Pass-5!"),
            _acct("a-name-longer-than-twenty", "Long-Pass-6!"),
        ],
        **over,
    }


FIREWALL = {"name": "r-fw01", "os": "pfsense", "nics": [{"ip": "10.0.1.1"}, {"ip": "10.0.2.1"}]}


def _plan(**over) -> ds.SetupPlan:
    dc = _dc(**over)
    return ds.plan(dc, [dc, FIREWALL])


class FakeSession:
    """GuestSession's surface. ``codes``: label -> exit codes in turn (the last repeats); a
    user's label is ``domain-user:<name>``. Unlisted labels exit 0."""

    def __init__(self, codes: dict | None = None, raise_on: str = ""):
        self.vm = SimpleNamespace(name="r-dc01")
        self.creds = None
        self.codes = {k: list(v) for k, v in (codes or {}).items()}
        self.raise_on = raise_on
        self.ran: list[tuple[str, str]] = []
        self.files: dict[str, bytes] = {}
        self.sent: list[tuple[str, bytes]] = []
        self._clock = lambda: 0.0

    def wait_ready(self, deadline):
        pass

    def upload(self, path, data: bytes, deadline, *, overwrite=True):
        self.files[path] = data
        self.sent.append((path, data))

    def run(self, cmd, deadline):
        self.ran.append((cmd.label, _decode(cmd.arguments)))
        if self.raise_on and cmd.label == self.raise_on:
            raise RuntimeError(f"guest ops refused for {ADMIN_PW}")
        seq = self.codes.get(cmd.label)
        default = ds.SETTINGS_BASE if cmd.label == "domain-settings" else 0  # all settings applied
        code = (seq.pop(0) if len(seq) > 1 else seq[0]) if seq else default
        if cmd.label.startswith("domain-user") or cmd.label == "domain-user-cleanup":
            self.files.pop(ds.USER_SECRET, None)  # the script deletes it in its finally
        return ("ok" if code in cmd.ok_codes else "failed"), code

    def labels(self) -> list[str]:
        return [label for label, _ in self.ran]


def _session_for(s: FakeSession):
    def make(creds):
        s.creds = creds
        return s

    return make


# --------------------------------------------------------------------------- #
# What becomes a domain user
# --------------------------------------------------------------------------- #


def test_every_declared_account_but_administrator_that_ad_takes_becomes_a_domain_user():
    users, skipped = ds.domain_accounts(_dc())
    assert [(u.username, u.admin) for u in users] == [("student", False), ("student2", False), ("helpdesk", True)]
    assert skipped == ["RANGE\\bad", "a-name-longer-than-twenty"]


@pytest.mark.parametrize("over", [{"ad_forest_root": False}, {"roles": ["dns"]}])
def test_only_on_the_forest_root_dc(over):
    assert ds.domain_accounts(_dc(**over)) == ([], [])
    with pytest.raises(vp.PlanError):
        ds.plan(_dc(**over))


def test_plan_uses_the_dc_login_and_its_gateway_and_never_prints_a_password():
    p = _plan()
    assert (p.domain, p.gateway, p.login.password.reveal()) == ("range.local", "10.0.2.1", ADMIN_PW)
    # A gateway that is no pfSense firewall of the range (a VyOS router serves the zones no DNS):
    # no forwarder, root hints untouched.
    assert ds.plan(_dc()).gateway == ""
    assert ds.plan(_dc(), [_dc(), {"os": "vyos", "nics": [{"ip": "10.0.2.1"}]}]).gateway == ""
    assert ADMIN_PW not in repr(p) and STUDENT_PW not in repr(p)
    with pytest.raises(vp.PlanError) as exc:
        ds.plan(_dc(_guest=None))
    assert exc.value.status == "failed"


# --------------------------------------------------------------------------- #
# The guest steps
# --------------------------------------------------------------------------- #


def test_users_by_file_then_the_domain_settings_and_no_secret_on_a_command_line():
    s = FakeSession()
    out = ds.run(_session_for(s), _plan(), 100)
    assert out["status"] == "ok", out
    assert out["users"] == ["student", "student2", "helpdesk"]
    assert out["settings"] == {"time_source": "ok", "dns_query_log": "ok", "dns_forwarder": "ok", "lockout": "ok"}
    assert s.labels() == [
        "role-setup-init",
        "domain-user:student",
        "domain-user:student2",
        "domain-user:helpdesk",
        "domain-settings",
    ]
    assert s.creds.username == "Administrator" and s.creds.password.reveal() == ADMIN_PW
    # one password per upload, each into the locked-down deploy folder, and gone afterwards
    assert s.sent == [
        (ds.USER_SECRET, STUDENT_PW.encode()),
        (ds.USER_SECRET, SECOND_PW.encode()),
        (ds.USER_SECRET, b"Helpdesk-Pass-4!"),
    ]
    assert ds.USER_SECRET.startswith(vp.STATE_DIR) and ds.USER_SECRET not in s.files
    for _, script in s.ran:
        for pw in (ADMIN_PW, STUDENT_PW, SECOND_PW, "Helpdesk-Pass-4!"):
            assert pw not in script
    assert pw not in repr(out)


def test_the_user_script_creates_or_resets_then_proves_the_password():
    s = FakeSession()
    ds.run(_session_for(s), _plan(), 100)
    scripts = dict(s.ran)
    student, helpdesk = scripts["domain-user:student"], scripts["domain-user:helpdesk"]
    assert "$name = 'student'" in student and f"$f = '{ds.USER_SECRET}'" in student
    assert "New-ADUser -Name $name -SamAccountName $name" in student
    assert "Set-ADAccountPassword -Identity $u -Reset -NewPassword $pw" in student  # a retried build
    assert "ValidateCredentials($name, $plain)" in student
    assert "Remove-Item -LiteralPath $f" in student.split("finally")[-1]
    assert "if ($false -and -not (Get-ADGroupMember -Identity 'Domain Admins'" in student
    assert "if ($true -and -not (Get-ADGroupMember -Identity 'Domain Admins'" in helpdesk
    # A Student (role: user) joins the lockout policy's group; an admin never does (ADR 0022 §6).
    assert "if ($true) {  # a Student" in student and "if ($false) {  # a Student" in helpdesk
    assert "Unlock-ADAccount -Identity $u" in student  # a rebuild over a locked Student account
    # Retried builds: membership is checked before it is added (no "already a member" failure).
    assert "if (-not (Get-ADGroupMember -Identity $group | Where-Object" in student
    assert (
        f"$group = '{ds.STUDENTS_GROUP}'" in student and "Add-ADGroupMember -Identity $group -Members $name" in student
    )


def test_the_domain_settings_script():
    s = FakeSession()
    ds.run(_session_for(s), _plan(), 100)
    script = dict(s.ran)["domain-settings"]
    assert "w32tm.exe /config /reliable:yes /update" in script
    assert "-Name LocalClockDispersion -Value 0" in script  # timesyncd and ntpd accept the DC
    assert script.rstrip().endswith("exit (100 + $rc)")
    assert "Set-DnsServerDiagnostics -Queries $true" in script and "-EnableLoggingToFile $true" in script
    assert "wevtutil.exe sl 'Microsoft-Windows-DNSServer/Analytical' /e:true /q:true" in script
    assert "$gw = '10.0.2.1'" in script and "Set-DnsServerForwarder -IPAddress $gw -UseRootHint $false" in script
    # Lockout only for the Students group, as a fine-grained password policy (ADR 0022 §6); the
    # Default Domain Policy, and so every Administrator TrueNorth uses, is never touched.
    assert f"$pso = '{ds.PSO_NAME}'" in script and f"$group = '{ds.STUDENTS_GROUP}'" in script
    assert "New-ADFineGrainedPasswordPolicy -Name $pso -Precedence 10" in script
    assert "-LockoutThreshold 5 -LockoutDuration (New-TimeSpan -Minutes 15)" in script
    assert "Add-ADFineGrainedPasswordPolicySubject -Identity $pso -Subjects $group" in script
    assert "-MinPasswordAge 0" in script  # Students may change the generic password (ADR 0022 §4)
    assert "-MaxPasswordAge (New-TimeSpan -Days 3650) -PasswordHistoryCount 0" in script
    assert "Set-ADFineGrainedPasswordPolicy -Identity $pso -LockoutThreshold 5" in script  # a retried build
    assert "if (-not (Get-ADFineGrainedPasswordPolicySubject -Identity $pso | Where-Object" in script
    assert 'dsacls.exe $dn /G "$($d.NetBIOSName)\\$group`:GR"' in script  # Students read their policy
    for never in ("Set-ADDefaultDomainPasswordPolicy", "GptTmpl", "SYSVOL", "gpupdate"):
        assert never not in script
    assert script.index("w32tm") < script.index("Set-DnsServerDiagnostics") < script.index("FineGrained")


@pytest.mark.parametrize(
    ("code", "text"),
    [
        (52, "user student2 was set but its password does not validate"),
        (51, "user student2 could not be created or reset"),
        (50, "user student2 the AD cmdlets did not answer"),
    ],
)
def test_a_user_that_is_not_proven_is_not_reported_and_its_file_is_removed(code, text):
    s = FakeSession({"domain-user:student2": [code]})
    out = ds.run(_session_for(s), _plan(), 100)
    assert out["status"] == "partial" and text in out["detail"]
    assert out["users"] == ["student", "helpdesk"]
    assert s.labels().count("domain-user-cleanup") == 1 and ds.USER_SECRET not in s.files


def test_a_guest_error_on_one_user_leaves_the_others():
    s = FakeSession(raise_on="domain-user:student")
    out = ds.run(_session_for(s), _plan(), 100)
    assert out["users"] == ["student2", "helpdesk"] and out["status"] == "partial"
    assert ADMIN_PW not in out["detail"]


@pytest.mark.parametrize(
    ("code", "settings", "status"),
    [
        (108, {"time_source": "ok", "dns_query_log": "ok", "dns_forwarder": "ok", "lockout": "failed"}, "partial"),
        (103, {"time_source": "failed", "dns_query_log": "failed", "dns_forwarder": "ok", "lockout": "ok"}, "partial"),
    ],
)
def test_each_setting_that_failed_is_named(code, settings, status):
    s = FakeSession({"domain-settings": [code]})
    out = ds.run(_session_for(s), _plan(), 100)
    assert (out["status"], out["settings"]) == (status, settings)
    assert "not applied: " in out["detail"]


@pytest.mark.parametrize("code", [0, 1, 7])
def test_powershells_own_exit_codes_are_never_read_as_applied(code):
    s = FakeSession({"domain-settings": [code]})
    out = ds.run(_session_for(s), _plan(), 100)
    assert set(out["settings"].values()) == {"failed"} and out["status"] == "partial"


def test_ad_that_never_answers_fails_everything():
    s = FakeSession(
        {
            "domain-user:student": [50],
            "domain-user:student2": [50],
            "domain-user:helpdesk": [50],
            "domain-settings": [50],
        }
    )
    out = ds.run(_session_for(s), _plan(), 100)
    assert out["status"] == "failed" and out["users"] == []
    assert set(out["settings"].values()) == {"failed"}


def test_a_folder_that_cannot_be_locked_down_gets_no_password():
    s = FakeSession({"role-setup-init": [34]})
    out = ds.run(_session_for(s), _plan(), 100)
    assert out["status"] == "failed" and s.sent == [] and s.labels() == ["role-setup-init"]


def test_no_pfsense_gateway_means_no_forwarder_and_says_so():
    s = FakeSession()
    out = ds.run(_session_for(s), ds.plan(_dc()), 100)
    assert out["status"] == "ok" and out["settings"]["dns_forwarder"] == "skipped"
    assert "$gw = ''" in dict(s.ran)["domain-settings"]


def test_a_student_not_in_the_lockout_group_is_not_reported():
    s = FakeSession({"domain-user:student": [54]})
    out = ds.run(_session_for(s), _plan(), 100)
    assert "student" not in out["users"] and "group (no lockout for it)" in out["detail"]


def test_a_dc_with_no_other_accounts_still_gets_its_settings():
    s = FakeSession()
    out = ds.run(_session_for(s), _plan(_accounts=[_acct("Administrator", ADMIN_PW, True)]), 100)
    assert out["status"] == "ok" and out["users"] == [] and s.labels() == ["role-setup-init", "domain-settings"]


def test_a_staff_role_user_account_on_the_dc_is_never_made_lockable():
    """ADR 0022 §6: lockout for Student logins only. A role: user account that is not
    Student-visible (a probe or scoring login) stays out of the group."""
    staff = _acct("scorer", "Scorer-Pass-7!")
    script = ds.user_command(staff).arguments
    assert "if ($false) {  # a Student" in _decode(script)
