# Author: Marc-Andre Blanke
# Created: 2026-10-19T15:09:55Z
"""The API decides which machines are Windows exactly as the worker does (ADR 0012).

A typed-in password for a Windows machine must meet Windows complexity
(app/range_credentials/accounts.py), because Sysprep sets it; the worker decides what is
Windows from the rendered template (worker/render.py, provisioners/vsphere_infra.os_family).
The API may not import the worker, so it mirrors that decision: if they drift, a weak
password reaches Sysprep (and fails the build) or a Linux password is refused for nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "control-plane/worker"))
sys.path.insert(0, str(ROOT / "control-plane/api"))

from app.range_credentials import accounts  # noqa: E402
from worker.provisioners.vsphere_infra import os_family  # noqa: E402
from worker.render import render_topology  # noqa: E402

RANGE_ID = "abcdef12-3456-7890-abcd-ef1234567890"

CASES = {
    "os": {"nodes": [{"id": "a", "os": "windows-server-2022"}, {"id": "b", "os": "ubuntu-2404"}]},
    "os_template": {"nodes": [{"id": "a", "os_template": "win-2019"}, {"id": "b", "os_template": "kali-2024"}]},
    "type": {"nodes": [{"id": "a", "type": "windows-11"}, {"id": "b", "type": "workstation"}]},
    "default": {"nodes": [{"id": "a"}]},
    "assets": {"assets": [{"role": "dc", "os": "windows-server-2022", "type": "vm", "count": 1},
                          {"role": "web", "type": "vm", "count": 1}]},
    "nodes_win_over_assets": {"nodes": [{"id": "a", "os": "windows-11"}],
                              "assets": [{"role": "kali", "os": "kali-2024", "type": "vm", "count": 1}]},
}
CASES.update({
    f"content:{p.parent.name}": yaml.safe_load(p.read_text(encoding="utf-8-sig"))
    for p in sorted(ROOT.glob("content/ranges/*/template.yaml"))
})


CASES.update({
    "appliances": {"nodes": [{"id": "fw", "os": "pfsense"}, {"id": "r", "os": "vyos-1.4"},
                             {"id": "g", "os": "ubuntu-2404", "role": "gateway"}, {"id": "o", "os": "opnsense"},
                             {"id": "l", "os": "ubuntu-2404", "role": "web_server"}]},
})


@pytest.mark.parametrize("name", sorted(CASES))
def test_machine_families_match(name):
    """accounts.machine_families (which built-in login a machine's implicit staff row is for,
    ADR 0013 §3) == the worker's os_family, and Security Onion as the worker recognises it."""
    from worker.provisioners.vsphere_securityonion import is_securityonion

    doc = CASES[name]
    rendered = render_topology(doc, RANGE_ID, lambda alias: None)["vm_definitions"]
    assert accounts.machine_families(doc) == {str(vm["node_id"]): os_family(vm) for vm in rendered}, name
    os_of = accounts.machine_os(doc)
    assert {m for m in os_of if accounts.is_securityonion(os_of[m])} == {
        str(vm["node_id"]) for vm in rendered if is_securityonion(vm)}, name


@pytest.mark.parametrize("name", sorted(CASES))
def test_windows_machines_match(name):
    doc = CASES[name]
    rendered = render_topology(doc, RANGE_ID, lambda alias: None)["vm_definitions"]
    worker = {str(vm["node_id"]): os_family(vm) == "windows" for vm in rendered}
    api = {m: accounts.is_windows(os) for m, os in accounts.machine_os(doc).items()}
    assert api == worker, name


@pytest.mark.parametrize("name", sorted(CASES))
def test_appliance_admin_logins_match(name):
    """Issue #248: the API gives an appliance machine an implicit admin row exactly when the
    worker sets that login (worker/appliance_admin.py), and for the same user name."""
    from worker import appliance_admin

    doc = CASES[name]
    rendered = render_topology(doc, RANGE_ID, lambda alias: None)["vm_definitions"]
    worker = {str(vm["node_id"]): appliance_admin.ADMIN_USERS[product] for vm in rendered
              if os_family(vm) == "appliance" and (product := appliance_admin.product_of(vm)) is not None}
    assert accounts.appliance_admins(doc) == worker, name
    assert accounts.APPLIANCE_ADMINS == appliance_admin.ADMIN_USERS


def test_account_group_rules_match():
    """#621: ``groups`` on an account. The API refuses a privileged group on a role: user account
    and the worker drops one again (vsphere_guest.account_groups): the two lists and the name
    pattern must be the same, or one side lets through what the other refuses."""
    from worker.provisioners import vsphere_guest

    assert accounts.PRIVILEGED_GROUPS == vsphere_guest.PRIVILEGED_GROUPS
    assert accounts.GROUP_RE.pattern == vsphere_guest.POSIX_GROUP.pattern
