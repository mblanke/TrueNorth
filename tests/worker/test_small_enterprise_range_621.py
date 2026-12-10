# Author: Marc-Andre Blanke
# Created: 2026-12-01T18:05:00Z
"""What the small-enterprise courses' labs need from the range (issue #621), end to end in pure code.

On 2026-12-01 every lab step of the 20 small-enterprise courses ran on a real range: the jump
host had no AD, SMB, capture or lint tools, its ``analyst`` could not read the journal or
auth.log or capture packets, and its clock ran on its own. Held here: the catalogue entries and
their root step, an account's ``groups`` from the template to cloud-init, the range's
``time_source`` node to cloud-init and the firewall, and that every shipped template still renders
and fits its firewall config into guestinfo.
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
import yaml
from pyVmomi import vim  # noqa: F401 — vsphere_infra needs the SDK loaded
from worker import pfsense_config as pf
from worker import range_accounts, render
from worker import software_catalogue as cat
from worker.provisioners import vsphere_guest as guest
from worker.provisioners import vsphere_infra as infra

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "content/ranges/small-enterprise/template.yaml"
RANGE_ID = "abcdef12-3456-7890-abcd-ef1234567890"


def _template() -> dict:
    return yaml.safe_load(TEMPLATE.read_text())


def _rendered(template: dict | None = None) -> dict[str, dict]:
    out = render.render_topology(template or _template(), RANGE_ID, lambda alias: alias)
    return {v["node_id"]: v for v in out["vm_definitions"]}


# --------------------------------------------------------------------------- #
# jump-box software
# --------------------------------------------------------------------------- #


def test_the_jump_hosts_tools_resolve_to_ubuntu_archive_packages():
    jump = _rendered()["jump-box"]
    specs, warnings = cat.resolve(jump["services"], "linux", jump["os"], cat.load())
    assert warnings == []
    pkgs = {p for s in specs for p in s.packages}
    assert {"ldap-utils", "smbclient", "samba-common-bin", "traceroute", "tshark", "tcpdump", "pyflakes3"} <= pkgs
    assert {s.name: s.post for s in specs if s.post} == {"tshark": ("capture_group",), "tcpdump": ("capture_group",)}


def test_ldap_is_still_a_role_name_ldap_utils_is_software():
    specs, warnings = cat.resolve(["ldap", "ldap-utils", "ldapsearch"], "linux", "ubuntu-2404", cat.load())
    assert [s.name for s in specs] == ["ldap-utils"] and warnings == []


def test_the_capture_step_runs_once_after_every_install_and_is_reported():
    specs, _ = cat.resolve(["tshark", "nginx", "tcpdump"], "linux", "ubuntu-2404", cat.load())
    cmds = guest.linux_commands(specs, "http://10.30.32.10:3142")
    assert [c.label for c in cmds] == ["cloud-init", "apt-update", "tshark", "nginx", "tcpdump", "post:capture_group"]
    post = cmds[-1]
    assert post.step is False  # a failure shows on the range as a package outcome
    for part in (
        "groupadd --system wireshark",
        "dpkg-statoverride --update --add root wireshark 0750",
        "setcap cap_net_raw,cap_net_admin=eip",
        "/usr/bin/dumpcap",
        "/usr/bin/tcpdump",
    ):
        assert part in post.arguments


def test_a_post_step_the_worker_does_not_know_is_never_run():
    spec = cat.InstallSpec("x", "apt", ("x",), post=("rm -rf /",))
    assert [c.label for c in guest.linux_commands([spec], "http://p")] == ["cloud-init", "apt-update", "x"]


def test_sshd_drop_ins_are_made_readable_never_anything_else():
    cmd = guest.SSHD_DROPINS_READABLE
    assert cmd.step and cmd.program == "/usr/bin/sudo"
    assert "/etc/ssh/sshd_config.d/*.conf" in cmd.arguments and "chmod 0644" in cmd.arguments


# --------------------------------------------------------------------------- #
# Account groups
# --------------------------------------------------------------------------- #


def test_the_template_gives_analyst_journal_log_and_capture_groups_and_nothing_privileged():
    groups = range_accounts.declared_groups(_template())
    assert groups == {("jump-box", "analyst"): ("adm", "systemd-journal", "wireshark")}
    assert not set(groups[("jump-box", "analyst")]) & guest.PRIVILEGED_GROUPS


def test_attach_hands_the_groups_to_the_account(monkeypatch):
    monkeypatch.setattr(
        range_accounts,
        "load",
        lambda session, rid: {
            "jump-box": [
                guest.RangeAccount("analyst", guest.Secret("Pw-1!aaaa")),
                guest.RangeAccount("ubuntu", guest.Secret("Pw-2!bbbb"), True),
            ]
        },
    )
    tpl = {**_template(), "vms": [{"name": f"{RANGE_ID[:8]}-jump-box", "node_id": "jump-box"}]}
    (vm,) = range_accounts.attach(tpl, None, RANGE_ID)["vms"]
    by_name = {a.username: a for a in vm["_accounts"]}
    assert by_name["analyst"].groups == ("adm", "systemd-journal", "wireshark")
    assert by_name["ubuntu"].groups == ()
    assert by_name["analyst"].password.reveal() == "Pw-1!aaaa"


def test_a_machine_named_by_its_node_name_matches_too():
    tpl = {
        "nodes": [{"id": "jb", "name": "Jump Host"}],
        "accounts": [{"machine": "Jump Host", "username": "Analyst", "groups": ["adm"]}],
    }
    assert range_accounts.declared_groups(tpl) == {("jb", "analyst"): ("adm",)}


def test_cloud_init_gets_the_groups_and_a_user_never_a_privileged_one():
    users, _ = guest.account_users(
        [
            guest.RangeAccount("analyst", guest.Secret("Pw-1!aaaa"), groups=("adm", "systemd-journal", "wireshark")),
            guest.RangeAccount("sneaky", guest.Secret("Pw-2!bbbb"), groups=("sudo", "docker", "adm", "Bad Name")),
            guest.RangeAccount("ops", guest.Secret("Pw-3!cccc"), True, groups=("docker",)),
        ]
    )
    by_name = {u["name"]: u for u in users}
    assert by_name["analyst"]["groups"] == "adm, systemd-journal, wireshark"
    assert by_name["sneaky"]["groups"] == "adm" and "sudo" not in by_name["sneaky"]
    assert by_name["ops"]["groups"] == "docker"  # an admin may (it has sudo anyway)


# --------------------------------------------------------------------------- #
# Time source
# --------------------------------------------------------------------------- #


def test_every_vm_but_the_dc_gets_the_dcs_address_as_its_time_source():
    vms = _rendered()
    assert "ntp_servers" not in vms["dc-01"]
    assert {n: v.get("ntp_servers") for n, v in vms.items() if n != "dc-01"} == {
        n: ["10.0.2.10"]
        for n in ("jump-box", "ws-01", "ws-02", "ws-03", "fw-01", "tn-probe-mgmt", "tn-probe-srv", "tn-probe-user")
    }


@pytest.mark.parametrize("marked", [{}, {"fw": "yes"}, {"fw": True}, {"b": True}])
def test_no_time_source_without_one_static_address(marked):
    nodes = [
        {"id": "a", "os": "ubuntu-2404", "ip": "10.0.0.5"},
        {"id": "fw", "os": "pfsense", "count": 2},
        {"id": "b", "os": "ubuntu-2404"},
    ]
    tpl = {"nodes": [{**n, **({"time_source": marked[n["id"]]} if n["id"] in marked else {})} for n in nodes]}
    assert render.time_source(tpl["nodes"]) == ("", "")
    assert not any("ntp_servers" in v for v in _rendered(tpl).values())


def _userdata(vm_def: dict) -> dict:
    opts = {o.key: o.value for o in infra.linux_guestinfo(vm_def, ["00:50:56:00:00:01"] * len(vm_def["nics"]))}
    return yaml.safe_load(base64.b64decode(opts["guestinfo.userdata"]))


def test_the_jump_host_syncs_to_the_dc_with_systemd_timesyncd():
    jump = _rendered()["jump-box"]
    assert _userdata(jump)["ntp"] == {"enabled": True, "ntp_client": "systemd-timesyncd", "servers": ["10.0.2.10"]}


def test_an_image_that_is_not_ubuntu_or_debian_keeps_its_own_time_setup():
    jump = {**_rendered()["jump-box"], "os": "rocky-9"}
    assert "ntp" not in _userdata(jump)
    assert infra.timesyncd_config({"os": "ubuntu-2404"}) is None  # no time source, nothing


# --------------------------------------------------------------------------- #
# Every shipped template still renders, and its firewall config fits guestinfo
# --------------------------------------------------------------------------- #

TEMPLATES = sorted((ROOT / "content/ranges").glob("*/template.yaml"))


@pytest.mark.parametrize("path", TEMPLATES, ids=[p.parent.name for p in TEMPLATES])
def test_every_template_renders_and_its_firewalls_config_fits(path):
    template = yaml.safe_load(path.read_text())
    if not (template.get("nodes") or template.get("assets")):
        pytest.skip("no machines")
    out = render.render_topology(template, RANGE_ID, lambda alias: alias)
    rules = ((template.get("network") or {}) if isinstance(template.get("network"), dict) else {}).get(
        "firewall_rules"
    ) or []
    for vm in out["vm_definitions"]:
        if product := pf.product_of(vm):
            nics = [{**dict(n), "uplink": False} for n in vm["nics"]]
            if not nics or not all(n.get("ip") for n in nics):
                continue
            cfg = pf.build_config(
                {**vm, "nics": nics},
                networks=out["network_definitions"],
                rules=rules,
                product=product,
                time_servers=vm.get("ntp_servers"),
            )
            assert len(pf.encode(cfg.xml)) < pf.MAX_GUESTINFO


def test_load_marks_student_logins_and_treats_unknown_visibility_as_staff(monkeypatch):
    """ADR 0022 §6: only Student logins are ever made lockable (vsphere_domain_setup)."""
    from contextlib import nullcontext

    rows = [("dc-01", "student", "Pw-1!aaaa", "user"), ("dc-01", "scorer", "Pw-2!bbbb", "user")]
    monkeypatch.setattr(range_accounts.db_ops, "range_accounts", lambda db, rid: rows)
    monkeypatch.setattr(
        range_accounts.db_ops,
        "range_account_visibility",
        lambda db, rid: {("dc-01", "student"): True, ("dc-01", "scorer"): False},
    )
    got = {a.username: a.student_visible for a in range_accounts.load(lambda: nullcontext(None), RANGE_ID)["dc-01"]}
    assert got == {"student": True, "scorer": False}

    def broken(db, rid):
        raise RuntimeError("db down")

    monkeypatch.setattr(range_accounts.db_ops, "range_account_visibility", broken)
    got = {a.username: a.student_visible for a in range_accounts.load(lambda: nullcontext(None), RANGE_ID)["dc-01"]}
    assert got == {"student": False, "scorer": False}
