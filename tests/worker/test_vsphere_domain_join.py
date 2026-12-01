# Author: Marc-Andre Blanke
# Created: 2026-11-30T17:54:43Z
"""Plain Windows domain members join the range's forest (worker/provisioners/vsphere_domain_join.py).

Site, 2026-11-30, medium-enterprise range: the file server stayed in workgroup RANGE with
its DNS on the firewall, and the workstations were never joined. Only the product images
(Exchange, SharePoint, MECM) were ever joined. Held here: which nodes render.py gives
``ad_join`` (and the ``ad_join: false`` opt-out), and the guest steps of a join (secret by
file transfer, DNS to the DC, Add-Computer, reboot, then a separate PartOfDomain check).
Guest operations are faked at the GuestSession level; the order against the DC in the
provision flow is in test_vsphere_provision.py, TestDomainMembers.
"""

from __future__ import annotations

import base64
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from worker import render
from worker.provisioners import vsphere_domain_join as dj
from worker.provisioners import vsphere_guest as guest
from worker.provisioners import vsphere_products as vp

ROOT = Path(__file__).resolve().parents[2]
WS22 = "windows-server-2022"
DC_PASSWORD = "Dc-Secret-Pass-1!"
LOCAL_PASSWORD = "Local-Secret-Pass-2!"


def _decode(arguments: str) -> str:
    return base64.b64decode(arguments.rsplit(" ", 1)[1]).decode("utf-16-le")


# --------------------------------------------------------------------------- #
# render.py: who joins
# --------------------------------------------------------------------------- #


def _render(nodes, **tpl) -> dict[str, dict]:
    out = render.render_topology({"name": "t", "nodes": nodes, **tpl}, "ab12cd34", lambda _: "tmpl")
    return {v["node_id"]: v for v in out["vm_definitions"]}


def test_every_windows_member_of_a_forest_template_joins_it_dc_and_linux_do_not():
    vms = _render(
        [
            {"id": "fs01", "os": WS22, "services": ["smb", "dfs"]},
            {"id": "ws01", "os": "windows-11"},
            {"id": "ws02", "os": "windows-10-ltsc"},
            {"id": "web01", "os": "ubuntu-2404"},
            {"id": "fw01", "os": "pfsense", "role": "firewall"},
            {"id": "dc01", "os": WS22, "services": ["active_directory", "dns", "dhcp"]},  # listed last
        ]
    )
    assert vms["dc01"]["ad_domain"] == "range.local" and vms["dc01"]["ad_forest_root"] is True
    assert {n for n, v in vms.items() if v.get("ad_join")} == {"fs01", "ws01", "ws02"}
    assert {vms[n]["ad_join"] for n in ("fs01", "ws01", "ws02")} == {"range.local"}
    assert "ad_join" not in vms["dc01"]


def test_the_member_joins_the_forest_the_dc_names_or_its_own_domain():
    vms = _render(
        [
            {"id": "ws01", "os": "windows-11"},
            {"id": "ws02", "os": "windows-11", "ad_domain": "corp.test"},
            {"id": "dc01", "os": WS22, "services": ["active_directory"], "ad_forest": "corp.test"},
        ]
    )
    assert vms["ws01"]["ad_join"] == vms["ws02"]["ad_join"] == "corp.test"


def test_a_node_can_opt_out_with_ad_join_false():
    vms = _render(
        [
            {"id": "ws01", "os": "windows-11", "ad_join": False},
            {"id": "ws02", "os": "windows-11"},
            {"id": "dc01", "os": WS22, "services": ["active_directory"]},
        ]
    )
    assert "ad_join" not in vms["ws01"] and vms["ws02"]["ad_join"] == "range.local"


def test_no_forest_in_the_template_means_no_join_for_plain_members():
    vms = _render([{"id": "fs01", "os": WS22, "services": ["smb"]}, {"id": "ws01", "os": "windows-11"}])
    assert not any(v.get("ad_join") for v in vms.values())


def test_a_member_naming_a_domain_no_dc_creates_does_not_join():
    vms = _render(
        [
            {"id": "ws01", "os": "windows-11", "ad_domain": "other.test"},
            {"id": "dc01", "os": WS22, "services": ["active_directory"], "ad_forest": "corp.test"},
        ]
    )
    assert "ad_join" not in vms["ws01"]


def test_the_shipped_medium_enterprise_range_joins_its_file_server_and_workstations():
    tpl = yaml.safe_load((ROOT / "content/ranges/medium-enterprise/template.yaml").read_text())
    out = render.render_topology(tpl, "ab12cd34", lambda _: "tmpl")
    joined = {v["node_id"]: v["ad_join"] for v in out["vm_definitions"] if v.get("ad_join")}
    assert joined == {"fs01": "range.local", "ws01": "range.local", "ws02": "range.local"}


# --------------------------------------------------------------------------- #
# Which VMs and the plan
# --------------------------------------------------------------------------- #


def _dc(**extra) -> dict:
    return {
        "name": "r-dc01",
        "node_id": "dc01",
        "os": WS22,
        "roles": ["ad-ds", "dns"],
        "ad_domain": "corp.range.local",
        "ad_forest_root": True,
        "nics": [{"ip": "10.60.201.10"}],
        "_guest": guest.windows_credentials(DC_PASSWORD),
        **extra,
    }


def _ws(**extra) -> dict:
    return {
        "name": "r-ws01",
        "node_id": "ws01",
        "os": "windows-11",
        "ad_join": "corp.range.local",
        "nics": [{"ip": "10.60.100.10"}],
        "_guest": guest.windows_credentials(LOCAL_PASSWORD),
        **extra,
    }


def test_members_are_plain_windows_vms_with_a_domain_not_dcs_or_product_images():
    exch = {"name": "r-exch", "os": WS22, "roles": ["exchange"], "ad_join": "corp.range.local"}
    linux = {"name": "r-web", "os": "ubuntu-2404", "ad_join": "corp.range.local"}
    bare = {
        "name": "r-exch2",
        "os": WS22,
        "roles": ["exchange"],
        "ad_join": "corp.range.local",
        "role_image_missing": "srv2022-exchange2019",
    }  # the plain OS: nothing else joins it
    assert [v["name"] for v in dj.members([_dc(), _ws(), exch, linux, bare, _ws(name="r-ws02", ad_join="")])] == [
        "r-ws01",
        "r-exch2",
    ]


def test_the_plan_takes_the_forest_root_dcs_address_and_administrator():
    p = dj.plan(_ws(), [_dc(), _ws()])
    assert (p.dc_name, p.dc_ip, p.domain, p.domain_user) == (
        "r-dc01",
        "10.60.201.10",
        "corp.range.local",
        "CORP\\Administrator",
    )
    assert p.domain_password.reveal() == DC_PASSWORD and p.local.password.reveal() == LOCAL_PASSWORD
    assert DC_PASSWORD not in repr(p) and LOCAL_PASSWORD not in repr(p)


def test_no_forest_root_dc_is_a_plan_error():
    with pytest.raises(vp.PlanError, match="no forest-root domain controller of corp.range.local"):
        dj.plan(_ws(), [_dc(ad_forest_root=False), _ws()])
    with pytest.raises(vp.PlanError, match="no guest login"):
        dj.plan(_ws(_guest=None), [_dc()])


# --------------------------------------------------------------------------- #
# The guest steps
# --------------------------------------------------------------------------- #


class FakeSession:
    """GuestSession's surface. ``codes`` maps a command label to its exit codes in turn (the
    last repeats); unlisted labels exit 0. Uploads are kept in ``files``."""

    def __init__(self, codes: dict | None = None, raise_on: str = "", timeouts=()):
        self.vm = SimpleNamespace(name="r-ws01")
        self.creds = None
        self.codes = {k: list(v) for k, v in (codes or {}).items()}
        self.raise_on = raise_on
        self.timeouts = set(timeouts)
        self.ran: list[tuple[str, str]] = []
        self.files: dict[str, bytes] = {}
        self.sent: dict[str, bytes] = {}
        self._clock = lambda: 0.0

    def wait_ready(self, deadline):
        pass

    def upload(self, path, data: bytes, deadline, *, overwrite=True):
        self.files[path] = self.sent[path] = data

    def run(self, cmd, deadline):
        self.ran.append((cmd.label, _decode(cmd.arguments)))
        if self.raise_on == cmd.label:
            raise RuntimeError(f"guest ops refused for {DC_PASSWORD}")
        if cmd.label in self.timeouts:
            return "timeout", None
        if cmd.label == "role-setup-cleanup":
            self.files.pop(vp.JOIN_SECRET, None)
        seq = self.codes.get(cmd.label)
        code = (seq.pop(0) if len(seq) > 1 else seq[0]) if seq else 0
        return ("ok" if code in cmd.ok_codes else "failed"), code

    def labels(self) -> list[str]:
        return [label for label, _ in self.ran]


def _session_for(s: FakeSession):
    def make(creds):
        s.creds = creds
        return s

    return make


def _plan() -> dj.JoinPlan:
    return dj.plan(_ws(), [_dc(), _ws()])


def test_join_sets_dns_to_the_dc_joins_with_the_password_from_a_file_reboots_then_verifies():
    s = FakeSession({"domain-join": [3010]})
    reboots: list[float] = []
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: reboots.append(d))
    assert out == {
        "status": "ok",
        "detail": "joined corp.range.local (domain controller r-dc01)",
        "domain": "corp.range.local",
        "dc": "r-dc01",
    }
    assert s.labels() == ["role-setup-init", "domain-clock", "domain-join", "domain-verify"]
    assert reboots == [100]
    assert s.creds.username == "Administrator" and s.creds.password.reveal() == LOCAL_PASSWORD
    assert s.sent[vp.JOIN_SECRET] == DC_PASSWORD.encode()  # by file transfer only
    join = dict(s.ran)["domain-join"]
    assert DC_PASSWORD not in join and "Get-Content -Raw 'C:\\TrueNorth\\deploy\\join.secret'" in join
    assert "Set-DnsClientServerAddress -InterfaceIndex $_.ifIndex -ServerAddresses '10.60.201.10'" in join
    assert f"AddSeconds({dj.DC_WAIT})" in join  # bounded below the products' 900 s wait
    verify = dict(s.ran)["domain-verify"]
    assert "$cs.PartOfDomain" in verify and "$domain = 'corp.range.local'" in verify
    assert "Test-ComputerSecureChannel" in verify
    assert all(DC_PASSWORD not in script and LOCAL_PASSWORD not in script for _, script in s.ran)


def test_before_the_join_the_rtc_is_read_as_utc_and_the_clock_follows_the_domain():
    # #621: Windows read vSphere's UTC hardware clock as Eastern local time (5 h ahead in UTC).
    s = FakeSession({"domain-join": [3010]})
    reboots: list[float] = []
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: reboots.append(d))
    clock = dict(s.ran)["domain-clock"]
    assert "-Name RealTimeIsUniversal -PropertyType DWord -Value 1" in clock
    assert "w32tm.exe /config /syncfromflags:domhier /update" in clock
    assert "ToUnixTimeSeconds()" in clock and "exit 10" in clock
    # A Windows 11 clone's first-logon commands delete the autologon password first (#621 review).
    assert clock.index("-Name DefaultPassword") < clock.index("RealTimeIsUniversal")
    assert reboots == [100] and out["detail"] == "joined corp.range.local (domain controller r-dc01)"


def test_the_clock_is_compared_with_the_guests_esxi_host_not_the_worker():
    import datetime as dt

    from worker.provisioners import vsphere_roles as roles

    stamp = dt.datetime(2026, 12, 1, 18, 0, tzinfo=dt.UTC)
    host = SimpleNamespace(configManager=SimpleNamespace(dateTimeSystem=SimpleNamespace(QueryDateTime=lambda: stamp)))
    session = SimpleNamespace(vm=SimpleNamespace(runtime=SimpleNamespace(host=host)))
    assert roles.host_clock(session) == stamp.timestamp()
    s = FakeSession()
    s.vm = session.vm
    dj.join(_session_for(s), _plan(), 100, lambda session, d: None)
    assert f"- {int(stamp.timestamp())})" in dict(s.ran)["domain-clock"]
    assert roles.host_clock(SimpleNamespace(vm=None)) > stamp.timestamp() - 10**9  # no host: the worker's


def test_a_reboot_slower_than_its_grace_is_waited_out_before_the_join():
    s = FakeSession({"domain-clock": [10, 0], "domain-join": [3010]})
    calls = {"n": 0}
    run = s.run

    def flaky(cmd, deadline):
        if cmd.label == "domain-clock" and calls["n"] == 1:
            calls["n"] += 1
            raise RuntimeError("guest is restarting")
        if cmd.label == "domain-clock":
            calls["n"] += 1
        return run(cmd, deadline)

    s.run = flaky
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: None)
    assert out["status"] == "ok" and "clock" not in out["detail"]
    assert s.labels().count("domain-clock") == 2


def test_a_clock_off_the_workers_is_fixed_by_a_reboot_before_the_join():
    """The DC reads its clock right from its promotion reboot on; a member must too before it
    joins, or it joins 5 h off the DC (Kerberos allows 5 minutes; review of #621)."""
    s = FakeSession({"domain-clock": [10, 0], "domain-join": [3010]})
    reboots: list[str] = []
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: reboots.append(s.labels()[-1]))
    assert s.labels() == ["role-setup-init", "domain-clock", "domain-clock", "domain-join", "domain-verify"]
    assert reboots == ["domain-clock", "domain-join"]  # once for the clock, once for the join
    assert out["status"] == "ok" and "clock" not in out["detail"]


@pytest.mark.parametrize(
    ("codes", "raise_on", "text"),
    [
        ({"domain-clock": [10]}, "", "more than 120s off its host's after a reboot"),
        ({"domain-clock": [7]}, "", "could not be checked (failed, exit 7)"),
        ({}, "domain-clock", "could not be checked (RuntimeError)"),
    ],
)
def test_a_clock_that_stays_off_does_not_stop_the_join(codes, raise_on, text):
    s = FakeSession(codes, raise_on=raise_on)
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: None)
    assert out["status"] == "ok" and text in out["detail"]
    assert "domain-join" in s.labels() and DC_PASSWORD not in out["detail"]


def test_an_already_joined_vm_is_not_rebooted_but_still_verified():
    s = FakeSession({"domain-join": [0]})
    reboots: list[float] = []
    assert dj.join(_session_for(s), _plan(), 100, lambda session, d: reboots.append(d))["status"] == "ok"
    assert reboots == [] and s.labels()[-1] == "domain-verify"


@pytest.mark.parametrize(
    ("code", "text"), [(40, "not a member of corp.range.local"), (41, "secure channel to the domain controller")]
)
def test_a_join_that_does_not_hold_after_the_reboot_fails(code, text):
    s = FakeSession({"domain-join": [3010], "domain-verify": [code]})
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: None)
    assert out["status"] == "failed" and text in out["detail"]


@pytest.mark.parametrize(
    ("code", "text"), [(30, "DNS did not answer"), (31, "Add-Computer failed"), (33, "was not delivered")]
)
def test_a_failed_join_fails_and_removes_the_password_file(code, text):
    s = FakeSession({"domain-join": [code]})
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: None)
    assert out["status"] == "failed" and text in out["detail"]
    assert vp.JOIN_SECRET not in s.files and "domain-verify" not in s.labels()


def test_a_timed_out_join_removes_the_password_file():
    s = FakeSession(timeouts={"domain-join"})
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: None)
    assert out["status"] == "failed" and vp.JOIN_SECRET not in s.files


def test_an_unprotected_state_folder_gets_no_secret():
    s = FakeSession({"role-setup-init": [34]})
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: None)
    assert out["status"] == "failed" and "icacls" in out["detail"] and not s.sent


def test_a_guest_ops_error_is_scrubbed_and_cleans_up():
    s = FakeSession(raise_on="domain-join")
    out = dj.join(_session_for(s), _plan(), 100, lambda session, d: None)
    assert out["status"] == "failed" and DC_PASSWORD not in out["detail"] and "***" in out["detail"]
    assert vp.JOIN_SECRET not in s.files


def test_a_member_beside_a_second_forests_dc_joins_that_forest():
    """large-enterprise: ws09, ws10 and fs02 sit on ad_forest_b with dc03 (subsidiary forest)."""
    tpl = yaml.safe_load((ROOT / "content/ranges/large-enterprise/template.yaml").read_text())
    out = render.render_topology(tpl, "ab12cd34", lambda _: "tmpl")
    joined = {v["node_id"]: v.get("ad_join") for v in out["vm_definitions"]}
    assert {joined[n] for n in ("ws09", "ws10", "fs02")} == {"subsidiary.truenorth.local"}
    assert joined["ws01"] == joined["fs01"] == "corp.truenorth.local"
    assert joined["dc03"] is None and joined["dc01"] is None


def test_a_member_on_an_isolated_zone_without_its_dc_is_not_joined():
    """large-enterprise ot_scada: ``isolated: true``, nothing routes to it (issue #235)."""
    vlans = [
        {"id": 10, "name": "corp", "cidr": "10.0.10.0/24"},
        {"id": 20, "name": "ot", "cidr": "10.0.20.0/24", "isolated": True},
    ]
    vms = _render(
        [
            {"id": "hmi01", "os": "windows-10-ltsc", "vlan": "ot"},
            {"id": "ws01", "os": "windows-11", "vlan": "corp"},
            {"id": "dc01", "os": WS22, "vlan": "corp", "services": ["active_directory"]},
        ],
        network={"vlans": vlans},
    )
    assert "ad_join" not in vms["hmi01"] and vms["ws01"]["ad_join"] == "range.local"
    tpl = yaml.safe_load((ROOT / "content/ranges/large-enterprise/template.yaml").read_text())
    joined = {
        v["node_id"]
        for v in render.render_topology(tpl, "ab12cd34", lambda _: "t")["vm_definitions"]
        if v.get("ad_join")
    }
    assert not joined & {"historian01", "hmi01", "hmi02", "eng-ws01"}


AD_RULE = {
    "src": "user",
    "dst": "srv",
    "action": "allow",
    "ports": [53, 88, 123, 135, 389, 445, 464, 636, "49152-65535"],
}


@pytest.mark.parametrize(
    ("rules", "blocked"),
    [
        ([], []),  # no rules: every zone to every zone
        ([{"src": "user", "dst": "srv", "action": "allow"}], []),  # no ports: every port
        ([{"src": "user", "dst": "*", "action": "allow"}], []),
        ([{"src": "any", "dst": "srv", "action": "allow"}], []),
        ([AD_RULE], []),  # small-enterprise / red-vs-blue's AD rule
        ([{"src": "srv", "dst": "user", "action": "allow"}], list(render.AD_JOIN_PORTS)),  # other way
        ([{"src": "user", "dst": "srv", "action": "allow", "ports": [80, 443, 445, 389]}], [53, 88, 135, 49152]),
        ([{"src": "user", "dst": "srv", "action": "deny"}, AD_RULE], list(render.AD_JOIN_PORTS)),  # first match
        ([{"src": "user", "dst": "srv", "action": "mirror"}], []),  # SPAN only: no filter rule
        ([{"src": "x", "dst": "y", "action": "allow"}], list(render.AD_JOIN_PORTS)),  # default deny
    ],
)
def test_zone_blocks_reads_the_rules_as_the_range_firewall_builds_them(rules, blocked):
    assert render.zone_blocks(rules, "user", "srv") == blocked
    assert render.zone_blocks(rules, "srv", "srv") == []  # one zone, no firewall between


def test_a_member_the_firewall_keeps_from_its_dc_is_not_joined_and_says_why():
    vlans = [
        {"id": 10, "name": "srv", "cidr": "10.0.10.0/24"},
        {"id": 20, "name": "user", "cidr": "10.0.20.0/24"},
        {"id": 30, "name": "db", "cidr": "10.0.30.0/24"},
    ]
    rules = [AD_RULE, {"src": "srv", "dst": "db", "action": "allow"}]
    vms = _render(
        [
            {"id": "dc01", "os": WS22, "vlan": "srv", "services": ["active_directory"]},
            {"id": "ws01", "os": "windows-11", "vlan": "user"},
            {"id": "sql01", "os": WS22, "vlan": "db"},
        ],
        network={"vlans": vlans, "firewall_rules": rules},
    )
    assert vms["ws01"]["ad_join"] == "range.local" and "ad_join_blocked" not in vms["ws01"]
    assert "ad_join" not in vms["sql01"]
    assert vms["sql01"]["ad_join_blocked"] == (
        "not joined to range.local: the range firewall does not pass 53, 88, 135, 389, 445, 49152 "
        "from zone db to the domain controller's zone srv (template firewall_rules)"
    )


def test_every_shipped_templates_firewall_lets_its_members_reach_their_dc():
    """Review of #609: large-enterprise server_vlan, management and cloud_hybrid, and red-team
    target_db, had no rule to their DC's zone, so those joins could only time out. The
    templates now carry AD rules (server-to-corp-ad, mgmt-to-corp-ad, hybrid-to-corp-ad,
    db-to-corp-ad); no shipped member may be ``ad_join_blocked`` again."""

    def render_shipped(path):
        tpl = yaml.safe_load(path.read_text())
        return {v["node_id"]: v for v in render.render_topology(tpl, "ab12cd34", lambda _: "t")["vm_definitions"]}

    for path in sorted((ROOT / "content/ranges").glob("*/template.yaml")):
        vms = render_shipped(path)
        assert not {n for n, v in vms.items() if v.get("ad_join_blocked")}, path.parent.name

    large = render_shipped(ROOT / "content/ranges/large-enterprise/template.yaml")
    assert {v["node_id"] for v in dj.members(list(large.values()))} == {
        "jump01",
        "fs01",
        "print01",
        *(f"ws{i:02d}" for i in range(1, 11)),
        "fs02",
        "sql01",
        "sql02",
        "erp01",
        "ca01",
        "wsus01",
        "aadconnect01",
        "appproxy01",
    }
    # The product images there (their own setup joins) reach the DC's global catalog too.
    rules = yaml.safe_load((ROOT / "content/ranges/large-enterprise/template.yaml").read_text())["network"]
    assert render.zone_blocks(rules["firewall_rules"], "server_vlan", "corporate_lan", (3268, 3269)) == []
    red = render_shipped(ROOT / "content/ranges/red-team/template.yaml")
    assert red["t-sql01"]["ad_join"] == red["p-jump02"]["ad_join"] == "targetcorp.local"


def test_record_blocked_gives_the_vm_an_outcome_and_the_range_a_warning():
    defs = [
        {"name": "r-sql01", "ad_join_blocked": "not joined to x.local: ..."},
        {"name": "r-ws01", "ad_join": "x.local"},
    ]
    out = [{"name": "r-sql01"}, {"name": "r-ws01"}]
    warnings: list[str] = []
    dj.record_blocked(defs, out, warnings)
    assert out[0]["ad_join"] == {"status": "not_joined", "detail": "not joined to x.local: ..."}
    assert "ad_join" not in out[1]
    assert warnings == ["VM r-sql01: not joined to x.local: ..."]


def test_ad_join_may_name_the_domain():
    vms = _render(
        [
            {"id": "ws01", "os": "windows-11", "ad_join": "b.test"},
            {"id": "dc01", "os": WS22, "services": ["active_directory"], "ad_forest": "a.test"},
            {"id": "dc02", "os": WS22, "services": ["active_directory"], "ad_forest": "b.test"},
        ]
    )
    assert vms["ws01"]["ad_join"] == "b.test"


def test_the_dns_servers_change_only_once_the_dc_answers():
    """A DC the member cannot reach (exit 30) leaves its DNS servers as they were."""
    join = vp.join_command(_plan(), wait=dj.DC_WAIT).arguments
    script = _decode(join)
    assert script.index("Resolve-DnsName -Type SRV") < script.index("Set-DnsClientServerAddress")
    assert script.index("exit 30") < script.index("Set-DnsClientServerAddress")


def test_a_check_killed_by_a_slow_reboot_is_run_once_more():
    s = FakeSession({"domain-join": [3010]})
    calls = {"n": 0}
    run = s.run

    def flaky(cmd, deadline):
        if cmd.label == "domain-verify" and calls["n"] == 0:
            calls["n"] += 1
            raise RuntimeError("guest operations: the process was terminated")
        return run(cmd, deadline)

    s.run = flaky
    assert dj.join(_session_for(s), _plan(), 100, lambda session, d: None)["status"] == "ok"
    assert s.labels().count("domain-verify") == 1 and calls["n"] == 1


def test_the_dc_readiness_check_asks_the_dcs_own_dns_as_its_administrator():
    s = FakeSession()
    dc_login = guest.windows_credentials(DC_PASSWORD)
    assert dj.dc_ready(_session_for(s), dc_login, _plan(), 100) == ""
    assert s.creds is dc_login and s.labels() == ["domain-dc-ready"]
    script = dict(s.ran)["domain-dc-ready"]
    assert "-Server 127.0.0.1" in script and "_ldap._tcp.dc._msdcs.$domain" in script
    assert f"AddSeconds({dj.DC_READY_WAIT})" in script and DC_PASSWORD not in script


def test_a_dc_that_does_not_answer_or_errors_is_reported_scrubbed():
    dc_login = guest.windows_credentials(DC_PASSWORD)
    why = dj.dc_ready(_session_for(FakeSession({"domain-dc-ready": [30]})), dc_login, _plan(), 100)
    assert "r-dc01 did not answer for corp.range.local" in why
    why = dj.dc_ready(_session_for(FakeSession(raise_on="domain-dc-ready")), dc_login, _plan(), 100)
    assert "guest operations" in why and DC_PASSWORD not in why
