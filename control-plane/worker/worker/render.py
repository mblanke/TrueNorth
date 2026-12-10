# Author: Marc-Andre Blanke
# Created: 2026-07-19T14:26:35Z
"""Topology → VM-definitions renderer (worker-side, self-contained).

Converts a range template (`nodes` / `assets` + `network.vlans` / `inputs`) into
concrete `vm_definitions` the provisioners consume, resolving each node's OS alias
to a hypervisor template name via the golden-image registry and allocating static
IPs within each VLAN's CIDR. The only renderer: scenario-engine's template_engine (a
Terraform-variables renderer nothing imported) was deleted in v1.2.0.
"""

from __future__ import annotations

import contextlib
import ipaddress
import re
from collections.abc import Callable
from typing import Any

from . import windows_roles

# Renamed OS identifiers and the spellings of one golden image. Vendored copy of the
# tables in control-plane/api/app/golden_images.py; tests/api/test_os_aliases.py
# fails if they drift apart.
DEPRECATED_OS_ALIASES: dict[str, str] = {
    "ubuntu-2204": "ubuntu-2404",
    "ubuntu2204": "ubuntu-2404",
    "ubuntu-22.04": "ubuntu-24.04",
}
EQUIVALENT_OS_ALIASES: tuple[tuple[str, ...], ...] = (
    ("ubuntu-2404", "ubuntu-24.04", "ubuntu-2204", "ubuntu-22.04", "ubuntu2204"),
)
DEFAULT_OS = "ubuntu-2404"


def canonical_os(os_alias: str) -> str:
    """Map a deprecated OS identifier to its current name; anything else is unchanged."""
    alias = (os_alias or "").strip()
    return DEPRECATED_OS_ALIASES.get(alias, alias)


def os_alias_candidates(os_alias: str) -> list[str]:
    """Identifiers to try, in order: the current name, as given, then its equivalents."""
    alias = (os_alias or "").strip()
    out = [canonical_os(alias), alias]
    for group in EQUIVALENT_OS_ALIASES:
        if alias in group:
            out.extend(group)
    return list(dict.fromkeys(a for a in out if a))


def _extract_vlans(t: dict) -> list[dict]:
    if isinstance(t.get("network"), dict) and t["network"].get("vlans"):
        return t["network"]["vlans"]
    segments: list[dict] = []
    for key, val in (t.get("inputs") or {}).items():
        if key.startswith("cidr_"):
            name = key[len("cidr_"):]
            segments.append({"name": name, "cidr": val, "description": name})
    return segments or [{"name": "default", "cidr": "10.0.0.0/24", "description": "Default"}]


# Range Designer exports written before the designer emitted `os`/`specs` carry the
# node's stencil type and `os_template`/`vcpu`/`ram_mb`/`disk_gb` instead. Zones,
# switches and clouds in those files are drawing, not VMs.
_DESIGNER_NON_VM_TYPES = frozenset({"switch", "cloud", "subnet", "dmz"})


def _node_os(node: dict) -> str:
    return str(node.get("os") or node.get("os_template") or node.get("type") or DEFAULT_OS)


def _node_specs(node: dict) -> dict:
    specs = dict(node.get("specs") or {}) if isinstance(node.get("specs"), dict) else {}
    for legacy, key in (("vcpu", "cores"), ("ram_mb", "memory_mb"), ("disk_gb", "disk_gb")):
        if key not in specs and node.get(legacy) not in (None, ""):
            with contextlib.suppress(TypeError, ValueError):
                specs[key] = int(node[legacy])
    return specs


def _extract_nodes(t: dict) -> list[dict]:
    if t.get("nodes"):
        return t["nodes"]
    if t.get("assets"):
        return [
            {"id": a.get("role", "vm"), "role": a.get("role", "generic"),
             "os": a.get("os", DEFAULT_OS), "type": a.get("type", "vm"),
             "count": a.get("count", 1), "tags": a.get("tags", []),
             "services": a.get("services", [])}
            for a in t["assets"]
        ]
    return []


# -- Background-noise management NIC -------------------------------------
# Which nodes get an agent mirrors control-plane/api/app/noise/topology.py (agent_nodes);
# tests/api/test_noise_topology.py fails if the two disagree. Their addresses are NOT
# derived here: the API reserves them when it accepts the provision (app/noise/mgmt.py)
# and passes them to provision_range. A node with no reserved address gets no NIC.
NOISE_AGENT_ROLES = frozenset({"workstation", "usersim", "traffic_generator"})
_NOISE_DEFAULT_EXCLUDE = re.compile(r"red|blue|soc|mgmt|management", re.I)
NOISE_DEFAULT_MGMT = {"vlan_id": 4001, "cidr": "10.255.0.0/24"}


def _noise_block(t: dict) -> dict:
    return t["noise"] if isinstance(t.get("noise"), dict) else {}


def _is_noise_agent(node: dict, block: dict) -> bool:
    opt = node.get("noise") if isinstance(node.get("noise"), dict) else {}
    if "agent" in opt:
        return bool(opt["agent"])
    vlan = str(node.get("vlan", ""))
    excluded = (
        (vlan in set(block.get("exclude_vlans") or []))
        if "exclude_vlans" in block
        else bool(_NOISE_DEFAULT_EXCLUDE.search(vlan))
    )
    return node.get("role") in NOISE_AGENT_ROLES and not excluded


def noise_mgmt_plan(template: dict, addresses: dict[str, str] | None = None) -> tuple[dict | None, dict[str, dict]]:
    """(management network definition, {vm hostname: mgmt nic}) for the agent nodes that
    hold a reserved address in ``addresses``. Empty unless noise is on and some do."""
    block = _noise_block(template)
    if not block.get("enabled") or not addresses:
        return None, {}
    mgmt = {**NOISE_DEFAULT_MGMT, **(block.get("mgmt") or {})}
    net = ipaddress.ip_network(mgmt["cidr"], strict=False)
    nics: dict[str, dict] = {}
    for node in template.get("nodes") or []:  # noise is a `nodes`-format feature only
        count = int(node.get("count", 1) or 1)
        for r in range(count):
            host = f"{node.get('id', 'vm')}-{r}" if count > 1 else str(node.get("id", "vm"))
            if _is_noise_agent(node, block) and addresses.get(host):
                nics[host] = {"vlan_id": int(mgmt["vlan_id"]), "ip": addresses[host], "prefix": net.prefixlen}
    if not nics:
        return None, {}
    network = {
        "name": "noise_mgmt",
        "vlan_id": int(mgmt["vlan_id"]),
        "cidr": str(net),
        "gateway": "",  # deliberately unrouted: it reaches the controller and nothing else
        "description": "Background-noise control channel (white cell, out of bounds)",
    }
    return network, nics


# What a domain join needs from the member's zone to the DC's (TCP, the pfSense rule's
# tcp/udp covers UDP 53/88 too): DNS, Kerberos, the RPC endpoint mapper, LDAP, SMB (SAMR,
# LSA), and the dynamic RPC range Netlogon's secure channel uses (one port stands for it).
AD_JOIN_PORTS = (53, 88, 135, 389, 445, 49152)


def _port_listed(port: int, ports: list) -> bool:
    for p in ports:
        lo, _, hi = str(p).strip().partition("-")
        with contextlib.suppress(ValueError):
            if int(lo) <= port <= int(hi or lo):
                return True
    return False


def zone_blocks(rules: list, src: str, dst: str, ports: tuple[int, ...] = AD_JOIN_PORTS) -> list[int]:
    """The ``ports`` the range firewall does not pass from zone ``src`` to zone ``dst``, read
    as pfsense_config / vyos_config build them: no filter rule in the template passes every
    zone to every zone; otherwise each zone's rules in template order, first match wins
    (``*``/``any`` match every zone; a rule without ``ports`` matches every port), and
    anything unmatched is the default deny. One zone is one L2 network: nothing between."""
    if src == dst:
        return []
    filters = [r for r in rules if isinstance(r, dict) and str(r.get("action") or "allow").lower() != "mirror"]
    if not filters:
        return []
    blocked = []
    for port in ports:
        for r in filters:
            if (str(r.get("src") or "*") in (src, "*", "any") and str(r.get("dst") or "*") in (dst, "*", "any")
                    and (not r.get("ports") or _port_listed(port, r["ports"] if isinstance(r["ports"], list)
                                                            else [r["ports"]]))):
                if str(r.get("action") or "allow").lower() not in ("allow", "pass"):
                    blocked.append(port)
                break
        else:
            blocked.append(port)
    return blocked


def _join_blocked(domain: str, blocked: list[int], zone: str, dc_zone: str) -> str:
    return (f"not joined to {domain}: the range firewall does not pass {', '.join(map(str, blocked))} "
            f"from zone {zone} to the domain controller's zone {dc_zone} (template firewall_rules)")


_ROUTER_ROLES = frozenset({"firewall", "router", "gateway"})
_ROUTER_OS_PREFIXES = ("pfsense", "opnsense", "vyos")


def _is_router(node: dict, os_alias: str) -> bool:
    """A firewall/router: holds each zone's gateway (.1) and gets one NIC per zone."""
    return str(node.get("role", "")).lower() in _ROUTER_ROLES or os_alias.lower().startswith(_ROUTER_OS_PREFIXES)


def _next_ip(netinfo: dict, routes: bool) -> str:
    """The zone gateway for a router (first come), else the next free host address."""
    if routes and not netinfo.get("gateway_taken"):
        netinfo["gateway_taken"] = True
        return netinfo["gateway"]
    ip = str(ipaddress.ip_address(netinfo["next"]))
    netinfo["next"] += 1
    return ip


def _render_nics(node: dict, vlan_name: str, vid: int, ip: str, vlan_map: dict, net_by_name: dict,
                 routes: bool, single: bool) -> list[dict]:
    """One entry per NIC, in NIC order: the node's `interfaces` if it declares any (a
    firewall spanning zones), else just its own VLAN. The node's own VLAN (the one
    `vlan_id`/`ip` describe) is always present, first if `interfaces` leaves it out.
    Interfaces on a VLAN the template does not define are dropped. A NIC on a segment
    with a `port_group` (a lab session's leased network) carries it: the provisioner
    attaches it there instead of to a per-range port group."""
    names: list[str] = []
    by_name: dict[str, dict] = {}
    for iface in node.get("interfaces") or []:
        name = str(iface.get("vlan")) if isinstance(iface, dict) else ""
        if (name == vlan_name or name in vlan_map) and name not in by_name:
            names.append(name)
            by_name[name] = iface
    if vlan_name not in by_name:
        names.insert(0, vlan_name)
    nics: list[dict] = []
    for name in names:
        info = net_by_name.get(name)
        # A sensor's monitor NIC (`monitor: true`) sniffs: it has no address of its own.
        monitor = bool(name in by_name and isinstance(by_name[name], dict) and by_name[name].get("monitor"))
        if monitor:
            nic_ip = ""
        elif name == vlan_name:
            nic_ip = ip
        else:
            nic_ip = str(by_name[name].get("ip") or "") if single else ""
            if not nic_ip and info:
                nic_ip = _next_ip(info, routes)
        gateway = info["gateway"] if info else ""
        nic = {
            "vlan": vid if name == vlan_name else vlan_map[name], "network": name, "ip": nic_ip,
            "prefix": info["net"].prefixlen if info else 24,
            "netmask": str(info["net"].netmask) if info else "255.255.255.0",
            # A router is the gateway; it does not route through itself.
            "gateway": "" if nic_ip == gateway else gateway,
        }
        if info and info.get("port_group"):
            nic["port_group"] = info["port_group"]
        if monitor:
            nic["monitor"] = True
        # A non-edge firewall's way out (`upstream: true`): its WAN, NATed, default route via
        # that zone's gateway (pfsense_config "upstream"). Only with an address of its own.
        if (name in by_name and isinstance(by_name[name], dict) and by_name[name].get("upstream")
                and nic_ip and nic["gateway"]):
            nic["upstream"] = True
        nics.append(nic)
    return nics


def time_source(nodes: list[dict]) -> tuple[str, str]:
    """(node id, address) of the first node marked ``time_source: true``, or ("", "") when none
    is, or it has no one static address (a ``count`` > 1 node, a node with no ``ip``). A node
    key, so the Range Designer keeps it (``template_extra``)."""
    node = next((n for n in nodes if isinstance(n, dict) and n.get("time_source") is True), None)
    if node is None or int(node.get("count", 1) or 1) != 1:
        return "", ""
    try:
        return str(node.get("id")), str(ipaddress.ip_address(str(node.get("ip") or "").strip()))
    except ValueError:
        return "", ""


def render_topology(
    template: dict,
    range_id: str,
    resolve_template: Callable[[str], str | None],
    vlan_base: int = 100,
    noise_mgmt: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Return {range_name, vm_definitions, network_definitions, vlan_map, unresolved}.

    Each vm_definition carries: name, node_id, role, os, template_name, vlan_id/vlan_tag,
    ip, gateway, netmask, prefix, port_group, cores, memory/memory_mb, disk_gb, and `nics`:
    one {vlan, network, ip, prefix, netmask, gateway[, port_group]} per NIC, in NIC order.
    VLAN ids here are the template's, logical; vSphere maps them to physical VLANs.

    Windows Server nodes whose ``services`` name roles (windows_roles.py) are sized to at
    least their roles' minimum, clone the role's image when it has one, and carry
    ``roles`` / ``role_features`` (and, for DCs, ``ad_domain`` / ``ad_forest_root``; for a
    member whose role needs AD, ``ad_join``: its ``ad_domain``, else the template's, else the
    first forest a DC names). Every other Windows node (server or client, not a DC) gets
    ``ad_join`` when a DC of the template creates that domain: its ``ad_domain``, else the
    domain of a DC on its own zone, else as above; unless the node says ``ad_join: false``,
    or sits on an ``isolated`` zone with no DC of that domain on it (nothing routes there), or
    the template's ``firewall_rules`` do not pass AD_JOIN_PORTS from its zone to the zone of
    the domain's forest-root DC (``zone_blocks``): then ``ad_join_blocked`` says why instead.
    ``role_errors`` lists placements that cannot be built (two product images on one VM).
    A node with ``time_source: true`` and a static address (typically the DC): every other VM
    gets ``ntp_servers`` = [its address]; Linux VMs (cloud-init, systemd-timesyncd) and the pfSense
    firewall (ntpd) use it, Windows members follow the domain hierarchy (issue #621).
    """
    range_name = template.get("name") or template.get("id") or range_id

    vlans = _extract_vlans(template)
    vlan_map: dict[str, int] = {}
    networks: list[dict] = []
    net_by_name: dict[str, dict] = {}
    for offset, seg in enumerate(vlans):
        name = seg.get("name", f"seg{offset}")
        vid = int(seg["id"]) if str(seg.get("id", "")).strip().isdigit() else vlan_base + offset
        vlan_map[name] = vid
        cidr = seg.get("cidr") or f"10.{vlan_base}.{offset}.0/24"
        try:
            net = ipaddress.ip_network(cidr, strict=False)
        except ValueError:
            net = ipaddress.ip_network("10.0.0.0/24")
        gw = str(net.network_address + 1)
        # port_group: a pre-created, isolated hypervisor network this segment must use
        # (a lab session's leased network); empty means the provisioner's default.
        port_group = str(seg.get("port_group") or "")
        networks.append({"name": name, "vlan_id": vid, "cidr": str(net), "gateway": gw,
                         "description": seg.get("description", ""), "port_group": port_group})
        net_by_name[name] = {"net": net, "gateway": gw, "next": int(net.network_address) + 10,
                             "port_group": port_group}

    nodes = _extract_nodes(template)
    time_node, time_ip = time_source(nodes)
    vms: list[dict] = []
    unresolved: list[str] = []
    role_errors, _ = windows_roles.check_nodes(
        [{**n, "os": canonical_os(_node_os(n))} for n in nodes if isinstance(n, dict)]
    )
    # The first forest a DC of the template names: the domain a member server joins when
    # neither it nor the template names one (large-enterprise: corp.truenorth.local).
    first_forest = next((str(n.get("ad_domain") or n.get("ad_forest")) for n in nodes if isinstance(n, dict)
                         and (n.get("ad_domain") or n.get("ad_forest"))
                         and "ad-ds" in windows_roles.roles_of(n.get("services"))), "")
    default_domain = str(template.get("ad_domain") or template.get("domain") or "range.local")
    join_domain = str(template.get("ad_domain") or template.get("domain") or first_forest or "range.local")
    forests: set[str] = set()  # AD domains whose first (forest-root) DC is already assigned
    # Every AD domain a DC of the template creates (a DC may be listed after its members).
    dc_nodes = [n for n in nodes if isinstance(n, dict) and "ad-ds" in windows_roles.roles_of(n.get("services"))
                and windows_roles.is_windows_server(canonical_os(_node_os(n)))]
    dc_domains = {str(n.get("ad_domain") or n.get("ad_forest") or default_domain) for n in dc_nodes}
    # The domain of the first DC on each zone: a plain member naming no domain joins the forest
    # of a DC on its own zone (large-enterprise: ws09, fs02 beside dc03 join its forest B).
    zone_domain: dict[str, str] = {}
    dc_zones: set[tuple[str, str]] = set()  # (domain, zone) of every DC
    for n in dc_nodes:
        dom = str(n.get("ad_domain") or n.get("ad_forest") or default_domain)
        zone_domain.setdefault(str(n.get("vlan", "default")), dom)
        dc_zones.add((dom, str(n.get("vlan", "default"))))
    # Zones nothing routes to (``isolated: true``): a member there reaches only a DC beside it.
    isolated = {str(seg.get("name")) for seg in vlans if isinstance(seg, dict) and seg.get("isolated")}
    # The zone of each domain's forest-root DC (its first DC): the one a member joins through
    # (vsphere_products.find_dc), so the range firewall must pass the join's ports to it.
    root_zone: dict[str, str] = {}
    for n in dc_nodes:
        root_zone.setdefault(str(n.get("ad_domain") or n.get("ad_forest") or default_domain), str(n.get("vlan", "default")))
    tpl_net = template.get("network") if isinstance(template.get("network"), dict) else {}
    fw_rules = [r for r in (tpl_net.get("firewall_rules") or []) if isinstance(r, dict)]
    for node in nodes:
        if (not node.get("os") and not node.get("os_template")
                and str(node.get("type", "")) in _DESIGNER_NON_VM_TYPES):
            continue
        vlan_name = node.get("vlan", "default")
        vid = vlan_map.get(vlan_name, vlan_base)
        netinfo = net_by_name.get(vlan_name)
        count = int(node.get("count", 1) or 1)
        for r in range(count):
            suffix = f"{node.get('id', 'vm')}-{r}" if count > 1 else node.get("id", "vm")
            name = f"{range_id[:8]}-{suffix}"
            given_os = _node_os(node)
            os_alias = canonical_os(given_os)
            roles = windows_roles.roles_of(node.get("services")) if windows_roles.is_windows_server(os_alias) else []
            # A pre-built role image (build sheet, stage R; registered as a golden-image
            # variant) replaces the bare OS template. Not registered yet: the bare OS is
            # built and the image role reports skipped, rather than the VM failing.
            role_image = windows_roles.role_image(roles, os_alias)
            template_name = resolve_template(role_image) if role_image else None
            missing_image = role_image if role_image and template_name is None else ""
            os_template = next((t for t in map(resolve_template, os_alias_candidates(given_os)) if t), None)
            if template_name is None:
                template_name = os_template
            if template_name is None:
                unresolved.append(os_alias)
                template_name = os_alias  # best-effort; provisioning will surface the miss
            routes = _is_router(node, os_alias)
            ip = node.get("ip", "") if count == 1 else ""
            if not ip and netinfo:
                ip = _next_ip(netinfo, routes)
            specs = _node_specs(node)
            role_plan: dict[str, Any] = {}
            if roles:
                floor = windows_roles.min_specs(roles)
                for src, dst in (("vcpu", "cores"), ("ram_mb", "memory_mb"), ("disk_gb", "disk_gb")):
                    specs[dst] = max(int(specs.get(dst) or 0), floor[src])
                role_plan = {"roles": roles, "role_features": windows_roles.role_features(roles)}
                if missing_image:
                    role_plan["role_image_missing"] = missing_image
                elif role_image and os_template and os_template != template_name:
                    # The plain OS to build instead when the role image is not on the
                    # hypervisor after all (vsphere_api: _role_image_fallback).
                    role_plan["role_fallback_template"] = os_template
                if "ad-ds" in roles:
                    domain = str(node.get("ad_domain") or node.get("ad_forest") or default_domain)
                    role_plan["ad_domain"] = domain
                    role_plan["ad_forest_root"] = domain not in forests
                    forests.add(domain)
                elif any(("in_range", "ad-ds") in windows_roles.BY_ID[r].get("requires", ()) for r in roles):
                    # A member server's domain: the deploy-time product setup joins it
                    # (provisioners/vsphere_products.py; Exchange 2019 / SharePoint (SE, 2019) / MECM).
                    role_plan["ad_join"] = str(node.get("ad_domain") or join_domain)
            if ("ad-ds" not in roles and "ad_join" not in role_plan and node.get("ad_join") is not False
                    and str(os_alias or template_name).lower().startswith("win")):
                # A plain domain member (file server, workstation): joins the forest its DC
                # creates after the DC is up (provisioners/vsphere_domain_join.py).
                # ``ad_join: false`` on the node keeps it in the workgroup; ``ad_join: <domain>``
                # names the domain, as ``ad_domain`` does.
                named = node.get("ad_join") if isinstance(node.get("ad_join"), str) else ""
                domain = str(named or node.get("ad_domain") or zone_domain.get(str(vlan_name)) or join_domain)
                unreachable = str(vlan_name) in isolated and (domain, str(vlan_name)) not in dc_zones
                blocked = (zone_blocks(fw_rules, str(vlan_name), root_zone[domain])
                           if domain in root_zone and not unreachable else [])
                if domain in dc_domains and not unreachable and not blocked:
                    role_plan["ad_join"] = domain
                elif domain in dc_domains and blocked:
                    # Not joined (a join could only time out): the template's firewall_rules do
                    # not pass the join's ports to the DC's zone. Recorded on the VM's outcome.
                    role_plan["ad_join_blocked"] = _join_blocked(domain, blocked, vlan_name, root_zone[domain])
            elif role_plan.get("ad_join") in root_zone:
                # A member whose role needs the domain (ADCS, AAD Connect, a product image) keeps
                # ``ad_join`` (its role or product setup needs it), but the plain join below does
                # not run where the firewall keeps it from the DC; the range is told why.
                domain = str(role_plan["ad_join"])
                blocked = zone_blocks(fw_rules, str(vlan_name), root_zone[domain])
                if blocked:
                    role_plan["ad_join_blocked"] = _join_blocked(domain, blocked, vlan_name, root_zone[domain])
            gateway = netinfo["gateway"] if netinfo else ""
            netmask = str(netinfo["net"].netmask) if netinfo else "255.255.255.0"
            prefix = netinfo["net"].prefixlen if netinfo else 24
            if netinfo and ip == netinfo["gateway"]:
                netinfo["gateway_taken"] = True
            nics = _render_nics(node, vlan_name, vid, ip, vlan_map, net_by_name, routes, count == 1)
            vms.append({
                "name": name, "node_id": node.get("id", suffix), "role": node.get("role", "generic"),
                "os": os_alias, "template_name": template_name,
                "vlan_id": vid, "vlan_tag": vid,
                "ip": ip, "gateway": gateway, "netmask": netmask, "prefix": prefix,
                "port_group": netinfo["port_group"] if netinfo else "",
                "nics": nics,
                "cores": specs.get("cores", 2),
                "memory": specs.get("memory_mb", 4096), "memory_mb": specs.get("memory_mb", 4096),
                "disk_gb": specs.get("disk_gb", 60),
                "services": node.get("services", []),
                **role_plan,
                # Security Onion: zones/CIDRs besides its management zone that may reach its console.
                **({"so_allow": list(node["so_allow"])} if isinstance(node.get("so_allow"), list) else {}),
                # The range's edge firewall (WAN uplink to the depot); see vsphere_infra.pick_edge.
                **({"edge": True} if node.get("edge") or node.get("wan") else {}),
                # The range's clock (``time_source``), on every VM but the source itself.
                **({"ntp_servers": [time_ip]} if time_ip and str(node.get("id")) != time_node else {}),
                # ``verify_ip: false`` (the node's, else the template's): a deliberately Tools-less
                # image whose addresses are recorded unverified, never failing the range
                # (provisioners/vsphere_readiness.py).
                **({"verify_ip": False} if node.get("verify_ip", template.get("verify_ip", True)) is False else {}),
            })

    noise_net, noise_nics = noise_mgmt_plan(template, noise_mgmt)
    if noise_net:
        networks.append(noise_net)
        # Agent VMs get a full guest network config (vSphere guestinfo), so they need
        # the range's resolvers: its domain controllers / DNS servers.
        dns = [
            str(n.get("ip"))
            for n in template.get("nodes") or []
            if n.get("ip")
            and (n.get("role") == "domain_controller" or "dns" in {str(s).lower() for s in n.get("services") or []})
        ]
        domain = str(_noise_block(template).get("domain") or "corp.local")
        for vm in vms:
            host = vm["name"][len(range_id[:8]) + 1 :]
            if host in noise_nics:
                vm["mgmt"] = noise_nics[host]
                if dns:
                    vm["dns"] = dns
                vm["dns_search"] = [domain]

    return {
        "range_id": range_id, "range_name": range_name,
        "vm_definitions": vms, "network_definitions": networks,
        "vlan_map": vlan_map, "unresolved": sorted(set(unresolved)),
        "role_errors": role_errors,
    }


# The role images whose product is finished at deploy (provisioners/vsphere_products.py
# SETUP_IMAGES; a test keeps the two equal). Only these wait for ``build_status = built``.
DEPLOY_SETUP_IMAGES = frozenset({"srv2022-exchange2019", "srv2022-sharepointse", "srv2022-sharepoint2019", "srv2022-mecm"})


def golden_image_resolver(db, hypervisor: str = "vsphere") -> Callable[[str], str | None]:
    """Build an os-alias -> template_name resolver from the golden_images table.

    The product role images with a deploy-time setup (``DEPLOY_SETUP_IMAGES``:
    Exchange 2019 / SharePoint (SE, 2019) / MECM) resolve only once they are ``built``: their rows are
    enabled before the images exist, so render_topology builds the plain OS instead and the
    role reports itself not installed. Every other image (srv2022-sql2022,
    srv2019-sharepoint2019, ERP, historian, ...) resolves as before, whatever its build_status."""
    import json as _json

    from .db_ops import enabled_golden_images, unbuilt_golden_images

    rows = enabled_golden_images(db, hypervisor)
    unbuilt = unbuilt_golden_images(db, hypervisor) & DEPLOY_SETUP_IMAGES
    by_id: dict[str, str] = {}
    by_alias: dict[str, str] = {}
    for cid, tname, aliases_json in rows:
        if cid in unbuilt:
            continue
        tn = tname or cid
        by_id[cid] = tn
        try:
            for a in _json.loads(aliases_json or "[]"):
                by_alias.setdefault(a, tn)
        except (ValueError, TypeError):
            pass

    def _resolve(os_alias: str) -> str | None:
        if not os_alias:
            return None
        return by_id.get(os_alias) or by_alias.get(os_alias)

    return _resolve
