# Author: Marc-Andre Blanke
# Created: 2026-11-30T21:00:00Z
"""Every ``services`` name in a shipped range template is accounted for.

Range builds of 2026-11-30 warned ``software '<name>' is not in the software catalogue``
for names nobody had decided about (active_directory, dfs, php, dovecot, opensearch,
filebeat and about 120 more). Each name a template sends to the deploy-time installer
must now be one of: a catalogue install, a Windows Server role (windows_roles.py, on a
Windows Server node), a descriptive name (catalogue ``roles``), or an explicit
``not_installed`` entry whose warning gives the reason. A new name in a template fails here
until someone makes that choice.

Templates are rendered with the worker's real code, and the VMs are filtered with the
provisioner's own rule (vsphere_api.installs_software), so appliances and Security Onion,
whose services the installer never sees, are left out as they are on a real build.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "control-plane/worker"))

from worker import software_catalogue as cat  # noqa: E402
from worker.provisioners import vsphere_api  # noqa: E402
from worker.provisioners import vsphere_infra as infra  # noqa: E402
from worker.render import render_topology  # noqa: E402

TEMPLATES = sorted((ROOT / "content/ranges").glob("*/template.yaml"))
RANGE_ID = "abcdef12-3456-7890-abcd-ef1234567890"


def _unaccounted(vm_defs: list[dict], catalogue: cat.Catalogue) -> list[str]:
    """Each warning the software step would give a VM, except the deliberate
    ``not_installed`` ones: unknown names, and entries with no install for the VM's OS."""
    out = []
    for vm in vm_defs:
        if not vsphere_api.installs_software(vm):
            continue
        _, warnings = cat.resolve(vm["services"], infra.os_family(vm), str(vm.get("os") or ""), catalogue)
        out += [f"{vm['name']} ({vm.get('os')}): {w}" for w in warnings if "is not installed at deploy time" not in w]
    return out


@pytest.fixture(scope="module")
def catalogue():
    return cat.load()


def test_there_are_templates_to_check():
    assert len(TEMPLATES) >= 8


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.parent.name)
def test_every_service_name_is_accounted_for(path, catalogue):
    vms = render_topology(yaml.safe_load(path.read_text()), RANGE_ID, lambda alias: alias)["vm_definitions"]
    assert any(vsphere_api.installs_software(v) for v in vms), "nothing to check"
    assert _unaccounted(vms, catalogue) == []


def test_an_invented_name_fails(catalogue):
    vm = {"name": "web01", "os": "ubuntu-2404", "role": "web", "services": ["nginx", "frobnicator"]}
    assert _unaccounted([vm], catalogue) == [
        "web01 (ubuntu-2404): software 'frobnicator' is not in the software catalogue; skipped"
    ]


def test_a_windows_role_name_on_a_linux_node_fails(catalogue):
    vm = {"name": "fs01", "os": "ubuntu-2404", "role": "file", "services": ["dfs"]}
    assert _unaccounted([vm], catalogue) == [
        "fs01 (ubuntu-2404): software 'dfs' is not in the software catalogue; skipped"
    ]


def test_an_entry_with_no_install_for_the_os_fails(catalogue):
    vm = {"name": "ws01", "os": "windows-11", "role": "workstation", "services": ["nginx"]}
    assert _unaccounted([vm], catalogue) == [
        "ws01 (windows-11): software 'nginx' has no windows install in the catalogue; skipped"
    ]


def test_appliances_and_security_onion_are_not_sent_to_the_installer():
    assert not vsphere_api.installs_software({"name": "fw", "os": "pfsense", "role": "firewall", "services": ["nat"]})
    assert not vsphere_api.installs_software(
        {"name": "so", "os": "securityonion", "role": "siem", "services": ["zeek"]}
    )
    assert not vsphere_api.installs_software({"name": "x", "os": "ubuntu-2404", "services": []})
    assert vsphere_api.installs_software({"name": "x", "os": "ubuntu-2404", "services": ["nginx"]})
