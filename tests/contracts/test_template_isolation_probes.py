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
on each rendered template, with the accounts the API would create for a range built from it
(range_credentials/service.py ``declared``). A lab session never builds from these
templates: it gets its own template, with no ``probe`` flags, from its lab profile.

``trusted_probe`` sees only the range's account rows, so a probe must also be a host no
Student administers by another route: no course step names it (a course may say "log on
to dc01 with the administrator account your instructor assigned"). An existing host that
qualifies serves; every other zone has a ``tn-probe-<zone>`` VM.

What a trusted probe does not settle by itself is checked too
(``test_every_zone_can_grade_isolated``): a self-test peer, a path to the edge for the
permitted exception, and a DNS precondition that is the zone's own gateway resolver.
"""

from __future__ import annotations

import ipaddress
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "control-plane/worker"))
sys.path.insert(0, str(ROOT / "control-plane/api"))

from app.range_credentials import accounts as account_rules  # noqa: E402
from worker import range_isolation as ri  # noqa: E402
from worker.pfsense_config import build_config, product_of  # noqa: E402
from worker.provisioners.vsphere_guest import Secret  # noqa: E402
from worker.provisioners.vsphere_infra import hostname, os_family, pick_edge  # noqa: E402
from worker.render import render_topology  # noqa: E402

TEMPLATES = sorted((ROOT / "content/ranges").glob("*/template.yaml"))
RANGE_ID = "abcdef12-3456-7890-abcd-ef1234567890"
PROBE_TAG = "truenorth-infrastructure"
PROBE_SPECS = {"cores": 1, "memory_mb": 1024, "disk_gb": 32}  # disk: the ubuntu-2404 golden's (never shrunk)
# Port-mirror destinations where every NIC is a sensor's monitor NIC with no address: not
# security zones (owner decision 2026-12-01, range_isolation.mirror_only), stated with the
# verdict. soc-training's network_monitoring holds addressed sensors, so it stays a zone.
MIRROR_ONLY = {"large-enterprise": ["network_monitoring"], "red-vs-blue": ["network_monitoring"]}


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
            "nics": [
                {"network": n["network"], "ip": n.get("ip"), **({"monitor": True} if n.get("monitor") else {})}
                for n in v["nics"]
            ],
            # The appliance's config summary key (vsphere_api: pfsense | opnsense | vyos).
            **({(product_of(v) or "vyos"): {}} if os_family(v) == "appliance" else {}),
        }
        for i, v in enumerate(built["vm_definitions"])
    ]
    return {"vms": vms, "networks": built["network_definitions"]}


@pytest.fixture(autouse=True)
def _build_user(monkeypatch):
    """The Linux build user the templates' probe logins are written for (``ubuntu``)."""
    monkeypatch.delenv(account_rules.LINUX_USER_ENV, raising=False)


def _accounts(template: dict) -> dict[str, list[ri.ProbeAccount]]:
    """Node id -> the accounts the API creates for a class range of ``template``
    (range_credentials/service.declared), as the worker loads them."""
    specs, errors = account_rules.parse(template, tenant_id=None)
    assert errors == []
    rows = specs + account_rules.implicit_staff_logins(template, specs)
    out: dict[str, list[ri.ProbeAccount]] = {}
    for a in rows:
        out.setdefault(a.machine, []).append(
            ri.ProbeAccount(a.username, Secret("x"), a.role == "admin", a.student_visible)
        )
    return out


def _course_steps() -> dict[str, list[tuple[str, list[str], str]]]:
    """Template id -> (course file, hosts, action) of every course ``lab_range`` step."""
    out: dict[str, list[tuple[str, list[str], str]]] = {}

    def walk(node, name: str) -> None:
        if isinstance(node, dict):
            lab = node.get("lab_range")
            if isinstance(lab, dict):
                for step in lab.get("steps") or []:
                    hosts = [str(h) for h in step.get("hosts") or []]
                    out.setdefault(str(lab.get("template")), []).append((name, hosts, str(step.get("action") or "")))
            for value in node.values():
                walk(value, name)
        elif isinstance(node, list):
            for value in node:
                walk(value, name)

    for course in sorted((ROOT / "content/courses").glob("*.yaml")):
        walk(yaml.safe_load(course.read_text(encoding="utf-8")), course.name)
    return out


COURSE_STEPS = _course_steps()


def test_there_are_templates_to_check():
    assert len(TEMPLATES) >= 8
    assert set(COURSE_STEPS) >= {p.parent.name for p in TEMPLATES}  # the course check below sees steps


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_every_zone_is_probed_first_from_a_trusted_node(path):
    """The worker picks a ``probe: true`` node first in every zone, logs in to it with a
    staff-only account, and a re-probe from it may raise the verdict."""
    template = _load(path)
    output = _output(_built(template))
    accounts = _accounts(template)
    flagged = ri.flagged_probes(template)
    keys = {k for z in ri.zones(output) for k in (z["key"], z["zone"])}
    problems = []
    for z in ri.zones(output):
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
    excluded = sorted(e.split(" ")[0] for e in ri.excluded(output))
    assert excluded == MIRROR_ONLY.get(path.parent.name, [])


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_probe_nodes_are_single_homed_servers(path):
    """A ``probe: true`` node is single-homed (a multi-homed probe cannot measure what its
    route sends out of another NIC), Linux or Windows Server (a Windows client edition is a
    noise agent with a second NIC, and a Student's desk), and declares the login the probe
    uses (the built-in Administrator, the ``ubuntu`` build user) as staff-only."""
    template = _load(path)
    built = {v["node_id"]: v for v in _built(template)["vm_definitions"]}
    specs, _ = account_rules.parse(template, tenant_id=None)
    declared = {(a.machine, a.username.casefold()): a for a in specs}
    for node_id in ri.flagged_probes(template):
        vm = built[node_id]
        assert len(vm["nics"]) == 1, node_id
        # Its resolver is its gateway (vsphere_infra netplan default), the server the DNS
        # precondition asks: not a DC it was pointed at (noise agent ``dns``, a domain join).
        assert not vm.get("dns") and not vm.get("ad_join"), f"{node_id}: resolves through another server"
        family = os_family(vm)
        assert family in ("linux", "windows"), node_id
        assert not account_rules.is_securityonion(str(vm.get("os") or "")), node_id
        if family == "windows":
            assert "server" in str(vm["os"]).lower(), f"{node_id}: a Windows client edition"
        login = "administrator" if family == "windows" else "ubuntu"
        spec = declared.get((node_id, login))
        assert spec is not None and spec.student_visible is False, f"{node_id}: {login} not declared staff-only"
        assert all(not a.student_visible for a in specs if a.machine == node_id), node_id


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_no_course_step_names_a_probe_node(path):
    """A course step that names a host may hand Students its admin login ("log on to dc01 with
    the administrator account your instructor assigned"), which the range's account rows do
    not show: such a host could report whatever a Student wants, so it is never a probe."""
    template = _load(path)
    flagged = ri.flagged_probes(template)
    hits = sorted(
        f"{node_id} in {course}"
        for course, hosts, action in COURSE_STEPS.get(template["id"], [])
        for node_id in flagged
        if node_id in hosts or re.search(rf"(?<![\w-]){re.escape(node_id)}(?![\w-])", action)
    )
    assert hits == []


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_added_probe_vms_are_minimal_and_invisible_to_scenarios(path):
    """A ``tn-probe-<zone>`` VM: the ubuntu-2404 golden at its smallest, one staff-only login,
    no services, its address inside its zone's CIDR, and labelled TrueNorth infrastructure,
    out of scope (owner decision 2026-12-01: Students attacking a zone see it): its name,
    its description, and one tag no scenario targets (scenarios find hosts by tag,
    hostname and address)."""
    template = _load(path)
    cidrs = {v["name"]: ipaddress.ip_network(v["cidr"]) for v in template["network"]["vlans"]}
    specs, _ = account_rules.parse(template, tenant_id=None)
    probes = [n for n in template.get("nodes") or [] if n.get("role") == "probe" or "probe-" in str(n["id"])]
    for node in probes:
        assert node["id"] == f"tn-probe-{node['vlan']}"
        assert node.get("probe") is True and node["os"] == "ubuntu-2404" and node.get("role") == "probe"
        assert node.get("specs") == PROBE_SPECS
        assert node["name"].startswith("TrueNorth Isolation Probe")
        assert node["description"].startswith("TrueNorth isolation probe, out of scope")
        assert node.get("tags") == [PROBE_TAG] and not node.get("services") and not node.get("interfaces")
        assert ipaddress.ip_address(node["ip"]) in cidrs[node["vlan"]]
        mine = [a for a in specs if a.machine == node["id"]]
        assert [(a.username, a.generate, a.student_visible) for a in mine] == [("ubuntu", True, False)]


def test_no_scenario_or_course_targets_the_probe_tag_or_a_probe_vm():
    texts = [p.read_text(encoding="utf-8") for p in sorted((ROOT / "content/scenarios").rglob("*.yaml"))]
    texts += [p.read_text(encoding="utf-8") for p in sorted((ROOT / "content/courses").glob("*.yaml"))]
    assert texts and not [t for t in texts if PROBE_TAG in t or "tn-probe-" in t]


def _upstream(vm_def: dict) -> str:
    """The zone a non-edge firewall NATs its other zones into (``upstream: true`` NIC), or ""."""
    return next((str(n["network"]) for n in vm_def.get("nics") or [] if n.get("upstream")), "")


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_every_zone_can_grade_isolated(path):
    """What a trusted probe does not settle by itself (owner decisions 2026-12-01): from each
    zone, ``isolated`` also needs a peer for the self-test, a path to the edge for the
    permitted exception (the depot). DNS needs no firewall rule (second owner decision of
    2026-12-01): each zone's DNS precondition asks its own gateway resolver
    (``range_isolation.range_dns``), which every pfSense/OPNsense zone interface passes; a
    zone behind a gateway that runs none (VyOS) has no precondition, and an external name's
    silence counts on a passing self-test. The firewall rules stay as the courses read them."""
    template = _load(path)
    built = _built(template)
    output = _output(built)
    flagged = ri.flagged_probes(template)
    keys = {k for z in ri.zones(output) for k in (z["key"], z["zone"])}
    edge = pick_edge(built["vm_definitions"])
    on_edge = {str(n["network"]) for n in edge["nics"] if n.get("ip")}
    behind = {  # zone -> the edge zone a firewall NATs it into
        str(n["network"]): _upstream(v)
        for v in built["vm_definitions"]
        if _upstream(v) and v is not edge
        for n in v["nics"]
        if n.get("ip") and str(n["network"]) != _upstream(v)
    }
    problems = []
    for z in ri.zones(output):
        probe = ri.probe_candidates(output, z, flagged, RANGE_ID, keys)[0]
        if not ri._peers(output, z, probe):
            problems.append(f"{z['zone']}: no self-test peer")
        via = z["zone"] if z["zone"] in on_edge else behind.get(z["zone"], "")
        if via not in on_edge:
            problems.append(f"{z['zone']}: no path to the edge for the permitted exception")
        dns = ri.range_dns(output, template, RANGE_ID, z)
        holder = next((v for v in built["vm_definitions"] if any(n.get("ip") == z["gateway"] for n in v["nics"])), None)
        resolver = holder is not None and product_of(holder) in ri.RESOLVER_PRODUCTS
        if resolver and dns != (z["gateway"], f"{hostname(holder)}.{ri.APPLIANCE_DOMAIN}"):
            problems.append(f"{z['zone']}: DNS precondition {dns} is not its gateway's resolver")
        if not resolver and dns is not None:
            problems.append(f"{z['zone']}: DNS precondition {dns} without a resolver on its gateway")
    assert problems == []


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_no_template_opens_dns_to_a_domain_controller_for_the_check(path):
    """The second owner decision of 2026-12-01 dropped the dns-to-dc-* rules: the courses
    describe these ranges without them (up-red-01: the attacker network cannot reach t-dc01)."""
    rules = (_load(path).get("network") or {}).get("firewall_rules") or []
    assert not [r["name"] for r in rules if str(r.get("name", "")).startswith("dns-to-dc")]


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_the_resolver_name_is_the_appliances_built_host_name(path):
    built = _built(_load(path))["vm_definitions"]
    for v in built:
        if os_family(v) == "appliance":
            assert ri.appliance_hostname(str(v["node_id"])) == hostname(v)


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_each_pfsense_gateway_resolves_on_its_zone_as_the_check_asks(path):
    """The config the build gives a pfSense/OPNsense gateway (vsphere_api._plan_appliances: its
    host name, the default domain) runs the resolver on the zone's interface and carries the
    domain range_dns asks for."""
    template = _load(path)
    built = _built(template)
    rules = (template.get("network") or {}).get("firewall_rules") or []
    for v in built["vm_definitions"]:
        product = product_of(v)
        if not product:
            continue
        cfg = build_config(
            v,
            networks=built["network_definitions"],
            rules=rules,
            hostname=hostname(v),
            product=product,
            depot_host="10.30.32.10",
        )
        root = ET.fromstring(cfg.xml)
        assert root.findtext("system/domain") == ri.APPLIANCE_DOMAIN
        assert root.findtext("system/hostname") == ri.appliance_hostname(str(v["node_id"]))
        active = set((root.findtext("unbound/active_interface") or "").split(","))
        zone_keys = {i.key for i in cfg.interfaces if i.ip and not (i.key == "wan" and v["nics"][0].get("upstream"))}
        assert zone_keys <= active, v["node_id"]


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_no_two_nics_share_an_address(path):
    built = _built(_load(path))["vm_definitions"]
    ips = [n["ip"] for v in built for n in v["nics"] if n.get("ip")]
    assert sorted(ip for ip in set(ips) if ips.count(ip) > 1) == []
