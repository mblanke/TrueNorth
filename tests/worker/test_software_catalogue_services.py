# Author: Marc-Andre Blanke
# Created: 2026-11-30T21:00:00Z
"""How the software catalogue treats a node's ``services`` names (range builds of 2026-11-30).

Real builds warned ``software 'active_directory' is not in the software catalogue`` on dc01
(already promoted by the ad-ds role), and the same for dfs, php, dovecot, opensearch and
filebeat. Each name now resolves to an install, a Windows Server role, a descriptive role
name, or an explicit "not installed" entry whose warning gives the reason.
"""

from __future__ import annotations

import pytest
from worker import software_catalogue as cat


@pytest.fixture(scope="module")
def catalogue():
    return cat.load()  # the real content/catalogue/software_catalogue.yaml


class TestWindowsRoles:
    def test_role_names_on_a_windows_server_are_left_to_the_role_step(self, catalogue):
        specs, warnings = cat.resolve(
            ["active_directory", "dfs", "smb", "dns"], "windows", "windows-server-2022", catalogue
        )
        assert specs == [] and warnings == []
        assert cat.classify("active_directory", "windows", "windows-server-2022", catalogue) == "windows_role"
        assert cat.classify("DFS", "windows", "windows-server-2019", catalogue) == "windows_role"

    def test_role_names_elsewhere_are_not_silently_dropped(self, catalogue):
        # render.py gives roles to Windows Server nodes only; on Linux `dfs` installs nothing.
        assert cat.classify("dfs", "linux", "ubuntu-2404", catalogue) == "unknown"
        _, warnings = cat.resolve(["dfs"], "linux", "ubuntu-2404", catalogue)
        assert warnings == ["software 'dfs' is not in the software catalogue; skipped"]


class TestNewPackages:
    def test_php_is_fpm_beside_nginx_not_apache_mod_php(self, catalogue):
        (spec,), warnings = cat.resolve(["php"], "linux", "ubuntu-2404", catalogue)
        assert warnings == []
        assert spec.manager == "apt" and set(spec.packages) == {"php-fpm", "php-cli"}
        assert not any("apache" in p for p in spec.packages)

    def test_dovecot_installs_imap_and_pop3(self, catalogue):
        (spec,), warnings = cat.resolve(["dovecot"], "linux", "ubuntu-2404", catalogue)
        assert warnings == []
        assert spec.packages == ("dovecot-imapd", "dovecot-pop3d")
        (rpm,), _ = cat.resolve(["dovecot"], "linux", "rocky-9", catalogue)
        assert rpm.packages == ("dovecot",)


class TestNotInstalled:
    @pytest.mark.parametrize("name", ["opensearch", "filebeat"])
    def test_siem_packages_warn_with_the_real_reason(self, catalogue, name):
        specs, (warning,) = cat.resolve([name], "linux", "ubuntu-2404", catalogue)
        assert specs == []
        assert cat.classify(name, "linux", "ubuntu-2404", catalogue) == "not_installed"
        assert warning.startswith(f"software {name!r} is not installed at deploy time: ")
        assert "not in the software catalogue" not in warning
        assert "Ubuntu" in warning  # names the actual gap, not a generic miss

    def test_reason_is_given_for_any_os_family(self):
        c = cat.parse({"software": {}, "not_installed": {"zeek": "no depot source"}})
        _, warnings = cat.resolve(["Zeek"], "windows", "windows-11", c)
        assert warnings == ["software 'Zeek' is not installed at deploy time: no depot source; skipped"]

    @pytest.mark.parametrize(
        "doc",
        [
            {"software": {}, "not_installed": ["zeek"]},
            {"software": {}, "not_installed": {"zeek": ""}},
            {"software": {}, "not_installed": {"zeek": None}},
            {"software": {"zeek": {"linux": {"apt": ["zeek"]}}}, "not_installed": {"zeek": "x"}},
            {"software": {"bro": {"aliases": ["zeek"], "linux": {"apt": ["zeek"]}}}, "not_installed": {"zeek": "x"}},
            {"software": {}, "roles": ["zeek"], "not_installed": {"zeek": "x"}},
        ],
    )
    def test_malformed_or_ambiguous_entries_are_refused(self, doc):
        with pytest.raises(cat.CatalogueError):
            cat.parse(doc)


def test_a_software_name_may_not_be_a_windows_role_name():
    # It would be skipped silently on every Windows Server node: the role step owns it.
    with pytest.raises(cat.CatalogueError, match="Windows Server role names: vpn"):
        cat.parse({"software": {"openvpn": {"aliases": ["vpn"], "windows": {"choco": "openvpn"}}}})


def test_an_invented_name_is_unknown(catalogue):
    assert cat.classify("frobnicator", "linux", "ubuntu-2404", catalogue) == "unknown"
    assert cat.classify("", "linux", "ubuntu-2404", catalogue) == "empty"
