# Author: Marc-Andre Blanke
# Created: 2026-11-30T23:10:34Z
"""Every shipped range template can have its isolation certified by a staff re-probe.

Site, 2026-11-30: a build must finish within about 50 minutes (worker/fencing.py) and the AD
roles alone take about 31, so the build's own isolation probes ran out of time
(``budget_exhausted``) on every zone. The verdict can then only come from a re-probe after
the build (``POST /ranges/{id}/certification/isolation-check``), and a re-probe may raise it
only when every zone was measured from a ``probe: true`` node whose accounts are all
staff-only (worker/range_isolation.py ``trusted_probe``, app/range_certification/evidence.py).
No shipped template marked any node ``probe: true``, so none could ever be certified.

These tests run the worker's own choice (``probe_candidates``, ``logins``, ``trusted_probe``)
on each rendered template, with the accounts the API would create for it, both for a class
range and for a lab session's range (whose implicit logins are the Student's).
"""

from __future__ import annotations

import ipaddress
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "control-plane/worker"))
sys.path.insert(0, str(ROOT / "control-plane/api"))

from app.range_credentials import accounts as account_rules  # noqa: E402
from worker import range_isolation as ri  # noqa: E402
from worker.provisioners.vsphere_guest import Secret  # noqa: E402
from worker.provisioners.vsphere_infra import os_family  # noqa: E402
from worker.render import render_topology  # noqa: E402

TEMPLATES = sorted((ROOT / "content/ranges").glob("*/template.yaml"))
RANGE_ID = "abcdef12-3456-7890-abcd-ef1234567890"
PROBE_SPECS = {"cores": 1, "memory_mb": 1024, "disk_gb": 32}  # disk: the ubuntu-2404 golden's (never shrunk)
# Port-mirror destinations where every NIC is a sensor's monitor NIC with no address: no VM
# can probe from them (no address, no gateway, no peer to self-test against), so the
# worker reports them ``no_probe`` and such a range stays ``incomplete``. Known gap, an
# owner decision (exclude them from the zones, as the RSPAN networks are, or not); this
# list may only shrink.
SPAN_ONLY = {"large-enterprise": ["network_monitoring"], "red-vs-blue": ["network_monitoring"]}


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _built(template: dict) -> dict:
    return render_topology(template, RANGE_ID, lambda alias: alias)


def _output(built: dict) -> dict:
    """The shape of a vSphere build's provisioner output that range_isolation reads."""
    vms = [
        {
            "vm_id": f"vm-{i}",
            "name": v["name"],
            "node_id": v["node_id"],
            "family": os_family(v),
            "nics": [{"network": n["network"], "ip": n.get("ip")} for n in v["nics"]],
        }
        for i, v in enumerate(built["vm_definitions"])
    ]
    return {"vms": vms, "networks": built["network_definitions"]}


def _accounts(template: dict, *, lab: bool) -> dict[str, list[ri.ProbeAccount]]:
    """Node id -> the accounts the API creates for a range of ``template``
    (range_credentials/service.declared), as the worker loads them."""
    specs, errors = account_rules.parse(template, tenant_id=None)
    assert errors == []
    rows = specs + account_rules.implicit_staff_logins(template, specs, student_visible=lab)
    out: dict[str, list[ri.ProbeAccount]] = {}
    for a in rows:
        out.setdefault(a.machine, []).append(
            ri.ProbeAccount(a.username, Secret("x"), a.role == "admin", a.student_visible)
        )
    return out


def _nodes(template: dict) -> dict[str, dict]:
    return {str(n["id"]): n for n in template.get("nodes") or []}


def test_there_are_templates_to_check():
    assert len(TEMPLATES) >= 8


@pytest.mark.parametrize("lab", [False, True], ids=["class", "lab_session"])
@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_every_zone_is_probed_first_from_a_trusted_node(path, lab):
    """The worker picks a ``probe: true`` node first in every zone, logs in to it with a
    staff-only account, and a re-probe from it may raise the verdict."""
    template = _load(path)
    output = _output(_built(template))
    accounts = _accounts(template, lab=lab)
    flagged = ri.flagged_probes(template)
    keys = {k for z in ri.zones(output) for k in (z["key"], z["zone"])}
    problems, span_only = [], []
    for z in ri.zones(output):
        if not any(n.get("ip") for v in output["vms"] for n in ri._on(v, z)):
            span_only.append(z["zone"])
            continue
        candidates = ri.probe_candidates(output, z, flagged, RANGE_ID, keys)
        first = candidates[0] if candidates else None
        if first is None or ri.node_of(first, RANGE_ID) not in flagged:
            problems.append(f"{z['zone']}: no probe: true node (first choice {first and first['name']})")
            continue
        logins = ri.logins(first, accounts, RANGE_ID)
        if not logins:
            problems.append(f"{z['zone']}: {first['name']} has no account to log in with")
            continue
        _, _, cls = logins[0]
        if not ri.trusted_probe(first, accounts, RANGE_ID, True, cls):
            problems.append(f"{z['zone']}: {first['name']} is not trusted (login {cls}, or a Student-visible account)")
    assert problems == []
    assert span_only == SPAN_ONLY.get(path.parent.name, [])


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_probe_nodes_are_single_homed_servers(path):
    """A ``probe: true`` node is single-homed (a multi-homed probe cannot measure what its
    route sends out of another NIC), Linux or Windows Server (a Windows client edition is a
    noise agent with a second NIC, and a Student's desk), and declares the login the probe
    uses as staff-only, so a lab session's range does not hand it to its Student."""
    template = _load(path)
    built = {v["node_id"]: v for v in _built(template)["vm_definitions"]}
    specs, _ = account_rules.parse(template, tenant_id=None)
    declared = {(a.machine, a.username.casefold()): a for a in specs}
    for node_id in ri.flagged_probes(template):
        vm = built[node_id]
        assert len(vm["nics"]) == 1, node_id
        family = os_family(vm)
        assert family in ("linux", "windows"), node_id
        assert not account_rules.is_securityonion(str(vm.get("os") or "")), node_id
        if family == "windows":
            assert "server" in str(vm["os"]).lower(), f"{node_id}: a Windows client edition"
        login = "administrator" if family == "windows" else account_rules.linux_build_user().casefold()
        spec = declared.get((node_id, login))
        assert spec is not None and spec.student_visible is False, f"{node_id}: {login} not declared staff-only"
        assert all(not a.student_visible for a in specs if a.machine == node_id), node_id


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_added_probe_vms_are_minimal_and_invisible_to_scenarios(path):
    """A ``probe-<zone>`` VM: the ubuntu-2404 golden at its smallest, one staff-only login,
    no services, no tags (scenarios find hosts by tag, hostname and address), its address
    inside its zone's CIDR."""
    template = _load(path)
    cidrs = {v["name"]: ipaddress.ip_network(v["cidr"]) for v in template["network"]["vlans"]}
    specs, _ = account_rules.parse(template, tenant_id=None)
    for node in template.get("nodes") or []:
        if not str(node["id"]).startswith("probe-"):
            continue
        assert node["id"] == f"probe-{node['vlan']}"
        assert node.get("probe") is True and node["os"] == "ubuntu-2404" and node.get("role") == "probe"
        assert node.get("specs") == PROBE_SPECS
        assert not node.get("tags") and not node.get("services") and not node.get("interfaces")
        assert ipaddress.ip_address(node["ip"]) in cidrs[node["vlan"]]
        mine = [a for a in specs if a.machine == node["id"]]
        assert [(a.username, a.generate, a.student_visible) for a in mine] == [("ubuntu", True, False)]


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_no_two_nics_share_an_address(path):
    built = _built(_load(path))["vm_definitions"]
    ips = [n["ip"] for v in built for n in v["nics"] if n.get("ip")]
    assert sorted(ip for ip in set(ips) if ips.count(ip) > 1) == []
