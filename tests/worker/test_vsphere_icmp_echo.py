# Author: Marc-Andre Blanke
# Created: 2026-12-01T00:20:00Z
"""Range Windows VMs answer ICMPv4 echo from inside the range (vsphere_icmp_echo.py).

Site, 2026-11-30: on a small-enterprise range the firewall and the DC answered ping from the
jump host, the Windows 11 workstations did not (Windows Firewall drops inbound echo
requests by default), so a course step "ping each host the range documentation lists"
failed for a Student. The build now adds one inbound rule, ICMPv4 echo request only, on
every profile, in the guest-operations login that verifies each Windows VM's Administrator.
"""

from __future__ import annotations

import base64
import re

import test_vsphere_provision as _vsp
from test_range_accounts_deploy import DC_PW, _acct, _with
from test_vsphere_provision import R8, RANGE_ID, TEMPLATE, _prov, _rendered, _run, _vm_out
from worker.provisioners import vsphere_icmp_echo as icmp_echo
from worker.provisioners import vsphere_roles

vc = _vsp.vc
worker_reserves = _vsp.worker_reserves

TWO_WINDOWS = {**TEMPLATE, "nodes": [*TEMPLATE["nodes"], {**TEMPLATE["nodes"][2], "id": "fs01", "ip": "10.60.201.11"}]}


def _script(arguments: str) -> str:
    return base64.b64decode(arguments.rsplit(" ", 1)[-1]).decode("utf-16-le")


def _echo_runs(vc) -> list[tuple[str, str]]:
    """(VM, login) of every guest command that is the echo rule."""
    args = icmp_echo.command().arguments
    return [(s[0], s[1]) for s in vc.guest_ops.started if s[2] == vsphere_roles.POWERSHELL and s[3] == args]


class TestTheRule:
    def test_it_allows_inbound_icmpv4_echo_request_on_every_profile_and_nothing_else(self):
        cmd = icmp_echo.command()
        assert cmd.program == vsphere_roles.POWERSHELL and cmd.ok_codes == frozenset({0})
        script = _script(cmd.arguments)
        new = re.search(r"New-NetFirewallRule (.*?)\| Out-Null", script.replace("`\n", " "), re.S).group(1)
        params = dict(re.findall(r"-(\w+) (\S+)", new))
        assert params == {
            "Name": "$name",
            "DisplayName": "'TrueNorth",
            "Direction": "Inbound",
            "Protocol": "ICMPv4",
            "IcmpType": "8",
            "Action": "Allow",
            "Profile": "Domain,Private,Public",
            "Enabled": "True",
        }
        # Only its own rule, by name: no built-in group enabled, no profile or policy changed.
        verbs = set(re.findall(r"\b[A-Z][a-z]+-Net\w+", script))
        assert verbs == {"Get-NetFirewallRule", "Remove-NetFirewallRule", "New-NetFirewallRule"}
        assert f"$name = '{icmp_echo.RULE_NAME}'" in script
        for forbidden in ("DisplayGroup", "Group", "RemotePort", "LocalPort", "Outbound", "Block"):
            assert forbidden not in script

    def test_outcomes(self):
        class Session:
            def __init__(self, result):
                self.result = result

            def run(self, cmd, deadline):
                if isinstance(self.result, Exception):
                    raise self.result
                return self.result

        assert icmp_echo.allow(Session(("ok", 0)), 0)["status"] == "ok"
        assert icmp_echo.allow(Session(("failed", 1)), 0) == {
            "status": "failed",
            "detail": "the firewall rule command exited 1",
        }
        assert icmp_echo.allow(Session(("timeout", None)), 0)["status"] == "timeout"
        assert icmp_echo.allow(Session(RuntimeError("secret-ish")), 0) == {
            "status": "failed",
            "detail": "guest operation failed (RuntimeError)",
        }
        assert icmp_echo.warning("vm", {"status": "ok"}) is None
        assert icmp_echo.warning("vm", {"status": "failed", "detail": "x"}).startswith("VM vm: does not answer ping")


class TestInTheBuild:
    def test_every_windows_vm_gets_it_as_its_administrator_and_no_other_vm_does(self, vc):
        accounts = {
            "dc01": [_acct("Administrator", DC_PW, True)],
            "fs01": [_acct("Administrator", "Fs-Decl-1!x", True)],
        }
        result = _run(_prov(vc).provision(RANGE_ID, _with(_rendered(TWO_WINDOWS), accounts), {}))
        assert result.status == "ok", result.errors
        assert sorted(_echo_runs(vc)) == [(f"{R8}-dc01", "Administrator"), (f"{R8}-fs01", "Administrator")]
        for node in ("dc01", "fs01"):
            assert _vm_out(result, node)["icmp_echo"]["status"] == "ok"
        assert "icmp_echo" not in _vm_out(result, "web01") and "icmp_echo" not in _vm_out(result, "fw")

    def test_not_without_a_verified_administrator_login(self, vc):
        result = _run(_prov(vc).provision(RANGE_ID, _rendered(), {}))
        assert result.status == "ok", result.errors
        assert _echo_runs(vc) == [] and "icmp_echo" not in _vm_out(result, "dc01")

    def test_a_failed_rule_is_a_warning_not_a_failed_range(self, vc):
        vc.guest_ops.exit_codes = {icmp_echo.command().arguments[-40:]: 1}
        result = _run(
            _prov(vc).provision(RANGE_ID, _with(_rendered(), {"dc01": [_acct("Administrator", DC_PW, True)]}), {})
        )
        assert result.status == "ok", result.errors
        assert _vm_out(result, "dc01")["icmp_echo"]["status"] == "failed"
        assert any(w.startswith(f"VM {R8}-dc01: does not answer ping") for w in result.warnings)
        assert _vm_out(result, "dc01")["accounts_applied"] == ["Administrator"]  # the login itself still counts
