# VMware lab — on-site runbook

How to connect TrueNorth to the 4-host vSphere lab and get from "platform installed" to
"TrueNorth builds an isolated range on its own".

The lab itself (ESXi, vCenter, vDS, management VMs) is built and documented by the
deployment repo **`COTE/TrueNorth-Demo`**. Its `state/*.json` files are the authoritative
record of what exists. This runbook starts where that repo stops. Companion documents:

| Document | Use it for |
|---|---|
| [`vm-build-guide.md`](vm-build-guide.md) | Building every golden image (Windows, Linux, pfSense, Security Onion, VyOS…) |
| [`README.md`](README.md) | The read-only discovery script and its outputs |
| [`../../infra/vsphere/packer/README.md`](../../infra/vsphere/packer/README.md) | Packer details |
| [`../vm-build-sheet.md`](../vm-build-sheet.md) | What each template and role contains, and why |

---

## 1. What already exists (from `TrueNorth-Demo/state/`, last updated 2026-08-20)

| Item | State |
|---|---|
| Hosts | 4× Supermicro E300-9D (Xeon D-2146NT **8C/16T**, **512 GB**), ESXi 8.0.3, Enterprise Plus |
| vCenter | VCSA 8.0.3 on **esx01** (`vcsa.truenorth.lab`, 192.168.1.10). DC-Lab / CL-Lab, HA on (it cannot restart VMs: storage is local), DRS manual |
| Storage | **Local only**: `esx01-local` … `esx04-local`, 1.66 TB each. No vSAN, no shared datastore |
| Network | 1G `vSwitch0` = ESXi management on 192.168.1.0/24. 10G **`vDS-10G`** (MTU 9000): `dPG-vMotion` (20), `dPG-TN-MGMT` (30, 10.30.30.0/24, routed), `dPG-VM-40` (40) |
| Range VLANs | **100–199 reserved for TrueNorth**. On 2026-11-30, 100–156 (57) were created in UniFi as VLAN-only networks, so only those are trunked to the hosts (step 3 below) |
| TN-MGMT01 | Ubuntu 24.04, 12 vCPU / 64 GB, esx04, 10.30.30.20, `/srv/truenorth` 500 GB. Docker, Terraform and Packer installed |
| TN-DC01 | Server 2025, esx03, 10.30.30.10. AD `corp.tnrange.lab`, AD CS + LDAPS |
| vCenter accounts | `svc-truenorth` exists, **ReadOnly**. The `TrueNorth-Provision` role is staged but **not assigned** |
| ISOs | `[esx01-local] ISO/` holds 19 files (see the build guide §1) |
| Templates | `tmpl-ubuntu-2404`, `tmpl-ubuntu-2204`, `tmpl-ubuntu-2004`: inventory templates on esx01-local, cloud-init ready |
| Content Library | none |
| TrueNorth platform | **not installed yet** |

Rules carried over from the deployment repo, which still apply:
- **esx01 holds the VCSA.** Never reboot it, put it in maintenance mode or change its
  networking without a human confirming. Keep range VMs off it (`VSPHERE_EXCLUDE_HOSTS`).
- Run `govc` against hosts **by IP**. The control box cannot resolve `*.truenorth.lab`.
  Never run `govc vm.markastemplate` against a vCenter-managed host, because it creates
  ghost inventory objects. Mark templates through vCenter.
- IPMI (10.0.10.101–104) is the human's recovery path. Automation must not touch it.

> ⚠ **Security debt in the deployment repo.** Some committed files under `TrueNorth-Demo/`
> hold plaintext passwords and licence keys (`state/truenorth-resume.json`,
> `state/resume.json`, `state/mgmt-vms.json`, and `.env`, `vsphere.env` and `vmware.env`
> at the repo root). Rotate those credentials, then remove them from the repo and its history.

---

## 2. Before you leave

- [ ] This branch has been merged, or is reachable from the git remote TN-MGMT01 will pull
      from (`install/` `20-fetch-app` pins a ref).
- [ ] Copy `certs/corp-root-ca.cer` from `TrueNorth-Demo` to `install/files/`. Keycloak's
      LDAPS bind fails with a "PKIX path building failed" error without it.
- [ ] Have the `id_ed25519_lab` SSH key with you (it lets you log in to TN-MGMT01 as `tnadmin`).
- [ ] Pick the named AD account that will be `tn_bootstrap_admin_upn`.
- [ ] **Missing ISOs.** Download these where you have good internet, then upload them to
      `[esx01-local] ISO/` on site (build guide §1): Windows 10 Enterprise eval,
      Server 2019 and 2016 eval, pfSense CE 2.7.2, Security Onion 2.4, VyOS 1.4.
- [ ] Optional: a laptop with `govc` and Python 3.11 + `pyvmomi httpx`, if you want to run
      discovery from your laptop and not from TN-MGMT01.

---

## 3. Day 0 — connect and re-verify (read-only)

Nothing on this day changes the lab.

1. **Reachability.** From your laptop, check vCenter `https://192.168.1.10` and SSH to
   `tnadmin@10.30.30.20`.
2. **Discovery.** On TN-MGMT01, or on any box with pyvmomi:
   ```bash
   VSPHERE_PASSWORD='…' python3 scripts/vsphere-discover.py --host 192.168.1.10 --user administrator@vsphere.local --insecure --range-vlans 100-199
   ```
   This writes `docs/deployment/vsphere-inventory.{md,json}`. Read its **Verdicts** section:
   - storage: should say local-only
   - switch mode: should say `vds`
   - VLAN pool: should say `100-199` is free
   - vTPM key provider: decides how Windows 11 is built
   - ISO coverage table
   - readiness gate

   If anything disagrees with §1, stop and find out why before going on.
3. **Range isolation.** The ranges need their VLANs trunked on the 10G host ports of
   **every** range host, layer 2 only. UniFi carries only VLANs that exist as networks, so
   each pool VLAN must exist as a **VLAN-only** network (Settings → Networks → New Virtual
   Network → VLAN Only, or the controller API): no gateway, no DHCP, no SVI. Port profiles
   left at the default tag every defined network. In the UniFi console, confirm that every
   pool VLAN has such a network and that **none of them has a gateway or DHCP**. That way,
   the only exit from a range is a pfSense that TrueNorth deploys inside the range. If a
   gateway exists on any of those VLANs, ranges have egress.

   The gateway caps networks (64 here, counting the WANs and existing LANs), so the site
   has 57 range VLANs, 100–156: set `tn_vsphere_vlan_pool` to `"100-156"`, not the
   reserved 100–199, or ranges get VLANs no switch carries. Sizing: guide 01 §2.1. A
   missing VLAN shows as VMs of one range on different hosts that cannot reach each other
   or their gateway (ARP `INCOMPLETE`), while VMs on the same host can; check it by
   pinging a zone gateway from a VM on a different host than the range's firewall.

---

## 4. Day 1 — install the platform and grant provisioning

### 4.1 Platform

Follow [`install/README.md`](../../install/README.md) from your control node.

In `install/inventory/group_vars/all/main.yml` (most values are already set for this lab):

| Variable | Lab value |
|---|---|
| `tn_provisioner_backend` | `vsphere_api` |
| `tn_vcenter_host` | `192.168.1.10` |
| `tn_vcenter_user` | `svc-truenorth@vsphere.local` |
| `tn_vsphere_datacenter` / `tn_vsphere_cluster` | `DC-Lab` / `CL-Lab` |
| `tn_vsphere_datastore` | any; with `spread` placement each VM goes on its host's own local datastore |
| `tn_vsphere_range_switch_mode` / `tn_vsphere_range_dvs` | `vds` / `vDS-10G` |
| `tn_vsphere_vlan_pool` | `"100-199"` |
| `tn_vsphere_reserved_vlans` | `"30-32"`: never handed to a range, even if inside the pool (`VSPHERE_RESERVED_VLANS`) |
| `tn_range_reserved_cidrs` | `[10.30.30.0/24, 10.30.31.0/24, 10.30.32.0/24]`: a range template whose subnets overlap these is refused (`TN_RANGE_RESERVED_CIDRS`) |
| `tn_range_isolation_check` | `warn` (`RANGE_ISOLATION_CHECK`): isolation evidence is recorded on the certification record; `enforce` also fails a range that is not proven isolated. Stays `warn` until the network team signs off (#238) |
| `tn_range_isolation_probe_targets` | `[10.30.30.1:443, 10.30.30.10:53, 192.168.1.10:443, 10.30.30.30:22, 10.30.30.20:443]`: site addresses every range zone must be proven unable to reach, TCP and ICMP (`TN_RANGE_ISOLATION_PROBE_TARGETS`; `[v6]:port` for IPv6 targets) |
| `tn_range_isolation_exceptions` | `[10.30.32.10:8081, 10.30.32.10:3142]`: must connect from every zone; `tn_range_isolation_closed_ports` (`[22, 80, 443, 8080]`) of the same hosts must not |
| `tn_vsphere_placement` | `spread` (each VM goes on the host with the most vCPU headroom, on that host's local datastore) |
| `tn_vsphere_exclude_hosts` | `[esx01.truenorth.lab]` (the VCSA host) |
| `tn_vsphere_max_vcpu_per_thread` | `4` (see §8) |
| `tn_vsphere_mgmt_network` | `dPG-TN-MGMT`: the provisioner **refuses** to attach range VMs here |
| `tn_vsphere_network` | `""`: fallback only for a VM with no VLAN. Never set it to a management network |
| `tn_vsphere_content_library` | `""`: clone the inventory templates. Set it once a library exists |

Each `tn_vsphere_*` variable maps to a `VSPHERE_*` environment variable in
`.env.production`. The provisioner creates range port groups as `tn-<range8>-v<vlan>`,
puts VMs in folder `TrueNorth/Ranges/<range-name>-<first 12 hex digits of the range id>` (tagged `tn-type=range-vm`, `tn-range`), and records the VLANs it uses in the
range's `provisioner_output`.

**VLAN allocation is checked against the live switch** (range certification S1). Before
it reserves a range's VLANs, the worker reads every port group on the range vDS (trunk
ranges expanded, `*-DVUplinks-*` skipped) and records each pool VLAN used by something
other than a TrueNorth range as an `external` reservation (no range, holder
`external:<vCenter>/<switch>:<port group>`), so no range is given it. Each read replaces
that switch's earlier entries, so a VLAN freed outside TrueNorth becomes usable again.
Right before it creates each port group the provisioner reads the switch again: if the
VLAN or the port group's name appeared in between, the build stops without creating
anything further, removes the port groups it made in that step, releases the VLANs and
fails the range with the reason (it is not retried). A full pool error says how many
pool VLANs are in use outside TrueNorth.

> Windows range VMs are sysprepped at deploy with a **random local Administrator password
> that is not stored anywhere**. Range accounts must come from the template, a role
> snapshot, or post-deploy Ansible, not from that password.

```bash
cd install
ansible-playbook site.yml --ask-vault-pass --check
ansible-playbook site.yml --ask-vault-pass
ansible-playbook site.yml --ask-vault-pass   # a clean second run proves idempotency
```

### 4.1a Build and depot plane (ADR 0012; vm-build-sheet.md §1, §8)

**Current design: ADR 0012 and the work-site kit (#186, #187).** There is no TN-BUILD01.
TN-MGMT01 builds the golden templates on esx04, on the isolated build network, and
TN-DEPOT01 is the only machine that reaches the internet. The operator sequence, with exact
commands, is in [`install/lab/README.md`](../../install/lab/README.md), "Work site
(TN-MGMT01 build host)"; the addresses are in
[`install/lab/work-site/inventory/`](../../install/lab/work-site/inventory/).

| Port group | VLAN | Subnet | Gateway / DHCP | Who is on it | Egress |
|---|---:|---|---|---|---|
| `dPG-TN-MGMT` | 30 | 10.30.30.0/24 | UniFi .1 (routed), DNS 10.30.30.10 | TN-MGMT01 10.30.30.20; TN-DEPOT01 10.30.30.30 (SSH, TrueNorth, the depot's upstream path) | through .1, subject to the MGMT firewall |
| `dPG-TN-BUILD` | 31 | 10.30.31.0/24 | **No gateway.** DHCP .100–.199 from TN-MGMT01 (`tn-build-dhcp.service`, dnsmasq) | TN-MGMT01 `ens224` 10.30.31.20 (Packer HTTP 8800–8899, WinRM 5985 and SSH 22 callbacks); TN-DEPOT01 10.30.31.30 (8081 Nexus, 3142 apt-cacher-ng); build VMs | **none**: no route to the internet or to MGMT |
| `dPG-TN-SVC` (range uplink; **to create**, #214) | 32 | 10.30.32.0/24 | UniFi .1 (the range WANs' gateway), no DHCP | range firewall WANs .100–.199 (`tn_vsphere_range_uplink_pool`); TN-DEPOT01 10.30.32.10 (8081 Nexus, 3142 apt-cacher-ng, nothing else) | **none**: UniFi drops 10.30.32.0/24 → internet, MGMT, BUILD, 192.168.1.0/24 |

VLAN 31 is trunked only to esx04 for now (ADR 0012 §7), so a DRS "should run on esx04"
rule keeps TN-MGMT01 there.

| VM | NIC / port group | IP | Spec | Built from |
|---|---|---|---|---|
| TN-MGMT01 (build host) | NIC 0 `dPG-TN-MGMT` | 10.30.30.20 | §1 | already installed; `install/lab/build.yml` with the work-site inventory adds only what is missing (govc, xorriso, ...) |
| | NIC 1 `ens224`, `dPG-TN-BUILD` | 10.30.31.20 | | Packer callbacks and build-network DHCP |
| TN-DEPOT01 | NIC 0 `dPG-TN-MGMT` | 10.30.30.30/24, gw .1 | 4 vCPU / 16 GB / 100 GB + data disk | `scripts/lab/build-phase.sh depot` (`deploy-mgmt-vm.sh TN-DEPOT01 --site work`, a clone of `ubuntu-lts` on esx04), then `install/lab/depot.yml` |
| | NIC 1 `dPG-TN-BUILD`, always connected | 10.30.31.30/24, no gateway | | what builds use: `depot_url = http://10.30.31.30:8081/repository`, `apt_proxy = http://10.30.31.30:3142` (`scripts/lab/pkrvars-work.py --depot`) |
| | NIC 2 range uplink (`dPG-TN-SVC`), always connected (#214) | 10.30.32.10/24, no gateway | | what ranges use: `TN_DEPOT_URL=http://10.30.32.10`, ports 8081 and 3142 only. Added by `build-phase.sh depot` (step 3/5, y/N); `depot.yml` loads its firewall, then puts the address on it |

**Who fetches upstream: the depot, through `dPG-TN-MGMT`'s gateway.** A Nexus proxy
repository and apt-cacher-ng make the outbound request themselves, so a build VM asking
through them never touches the internet. The caches are offline by default
(`tn_depot_upstream_online: false`: apt-cacher-ng `Offlinemode`, Nexus proxies `blocked`);
egress control is that plus the MGMT firewall. There is no uplink NIC to disconnect, so
`scripts/lab/depot-uplink.sh` does not apply (it refuses the work-site depot), and the kit
does not run `prefetch.yml` (it would need internet on TN-MGMT01). Known gaps are in the
work-site README.

**Ranges reach the depot on its third NIC (owner decision 2026-10-20, #214).** Range
firewall WANs sit on the range uplink network (`dPG-TN-SVC`, VLAN 32), and TN-DEPOT01 has
a NIC there at 10.30.32.10. The range firewalls' `TN_DEPOT` rule is unchanged, and no range
gets a path to MGMT: the alternative (routing ranges to 10.30.30.30) was rejected for that
reason. These controls hold on the depot itself (`install/lab/roles/tn_depot`):
- **Host firewall** on that NIC (`nft` table `inet tn_depot_range`, loaded before the
  network at boot): only new TCP connections from 10.30.32.0/24 to 10.30.32.10 on 8081 and
  3142 come in. No SSH, no ICMP, no Docker registry ports (8082/8083), no other depot
  address; the depot opens nothing out of that NIC; nothing is forwarded into or out of it.
- **No forwarding:** `net.ipv4.ip_forward=0` and IPv6 forwarding off, dockerd with
  `"ip-forward": false`, Nexus on host networking (no Docker DNAT). `depot.yml` reads the
  kernel's values back after Nexus is up and fails if any is on.
- **No route out of it:** the NIC has no gateway and no DNS; the default route stays on
  MGMT. `depot.yml` fails if the default route is on it.
- **Fail closed:** the NIC is taken by its MAC only and renamed `tnrange0`; the firewall
  also matches the range subnet on any NIC. netplan never brings it up
  (`activation-mode: manual`); `tn-depot-range-link.service` does, after the firewall unit
  and a check of the live table, and `tn-depot-range-guard.timer` sets it DOWN within a
  minute if the table disappears (e.g. Ubuntu's `nftables.service` flushing the ruleset)
  or forwarding comes on.
- **Online windows:** going online (`prefetch.yml`) is refused while range VMs exist
  (override `tn_depot_force_online`), and the range network gets nothing while online.
- **Least privilege on the services:** apt-cacher-ng serves only Remap-ed repositories
  (`ForceManaged`, port 80; not an open proxy) and its admin pages need a depot-generated
  `AdminAuth`; Nexus anonymous reads only the Chocolatey feed, and Packer reads
  `installers` as `tn-build-read` with a secret generated on TN-MGMT01.
Order matters: cloud-init leaves the NIC unaddressed and DOWN, and `depot.yml` loads the
firewall before it puts 10.30.32.10 on it and before anything brings the link up.

> **Superseded design (noted 2026-10-19, #212).** Until ADR 0012 this section described a
> separate **TN-BUILD01** (10.30.31.10, "the only host with internet") and a depot on its
> own service network: TN-DEPOT01 at **10.30.32.10** on `dPG-TN-SVC` (VLAN 32), with an
> uplink NIC 10.30.31.11 on `dPG-TN-BUILD` connected only for a prefetch window
> (`depot-uplink.sh`). In that design `dPG-TN-BUILD` had a UniFi gateway (.1), DHCP
> .100–.200 and **internet egress**. ADR 0012 replaced it for the work vCenter: the build
> network has no gateway and no internet, and the depot is dual-homed on MGMT and BUILD.
> The TN-BUILD01 tooling (`install/lab/inventory/`, `create-portgroups.sh`,
> `depot-uplink.sh`, `prefetch.yml`) is still in the repo and still documented in the top
> half of `install/lab/README.md`; it is not what the work site runs.

> **KMS (TN-KMS01) is paused** and will come with future integration and testing.
> Templates and clones run unactivated until then. See §8 of the build sheet.

#### Range WAN uplink to the depot

> **Decided (2026-10-20, #214; was an open item of #212).** Range firewall WANs sit on
> `dPG-TN-SVC` (VLAN 32) and reach TN-DEPOT01's third NIC at 10.30.32.10, so the values
> below are the work site's again. `install/inventory/group_vars/all/main.yml` carries
> them (`tn_depot_url`, `tn_depot_choco_feed`, `tn_depot_apt_proxy`, `tn_depot_ports`).
> **TODO (site):** `dPG-TN-SVC` does not exist at the work site yet, so
> `tn_vsphere_range_uplink_network` stays empty (ranges isolated) until the operator steps
> in `install/lab/README.md`, "Ranges reach the depot", have passed; setting it is the
> last of them.

Until it is set, no software installs in any range, and the isolation check can never
certify one: the depot exceptions (`tn_range_isolation_exceptions`) must connect from every
zone, and without the uplink they cannot. So set it as soon as the depot uplink network
exists and the steps above have passed.

By default a range is fully isolated: its firewall gets one NIC per range zone and
nothing else, and no range VM can reach the depot. To give ranges the depot, set the
uplink (in `group_vars/all/main.yml`, or the `.env.production` keys in brackets):

| Variable | Lab value | Meaning |
|---|---|---|
| `tn_vsphere_range_uplink_network` (`VSPHERE_RANGE_UPLINK_NETWORK`) | `dPG-TN-SVC` | Network for the edge firewall's WAN. Empty = isolated (the default). The provisioner **refuses** it if it is listed in `VSPHERE_MGMT_NETWORK` |
| `tn_vsphere_range_uplink_pool` (`VSPHERE_RANGE_UPLINK_POOL`) | `10.30.32.100-10.30.32.199` | Static WAN addresses, one per range. Must not overlap anything else on VLAN 32 |
| `tn_vsphere_range_uplink_gateway` (`VSPHERE_RANGE_UPLINK_GATEWAY`) | `10.30.32.1` | WAN gateway |
| `tn_vsphere_range_uplink_prefix` (`VSPHERE_RANGE_UPLINK_PREFIX`) | `24` | WAN prefix length |
| `tn_depot_url` (`TN_DEPOT_URL`) | `http://10.30.32.10` | The depot as range guests reach it: scheme and IP address only, **no port, no path** (the worker appends `:8081/repository/chocolatey/` for the default feed; the firewalls' `TN_DEPOT` alias is its host). Empty = no deploy-time installs |
| `tn_depot_choco_feed` (`TN_DEPOT_CHOCO_FEED`) | `http://10.30.32.10:8081/repository/chocolatey/` (empty derives the same) | Nexus Chocolatey (NuGet) feed |
| `tn_depot_apt_proxy` (`TN_DEPOT_APT_PROXY`) | **`http://10.30.32.10:3142`** | HTTP **forward** proxy for apt/dnf: apt-cacher-ng on the depot. **Set it**: empty falls back to `TN_DEPOT_URL` (port 80), where nothing listens. Guests keep their stock sources; the Rocky template must use the `http://dl.rockylinux.org` `baseurl` (an HTTPS mirrorlist can only be tunnelled, and the depot refuses tunnels) |
| `tn_depot_ports` (`TN_DEPOT_PORTS`) | `8081,3142` | TCP ports of the depot each range firewall lets the zones reach through its WAN; everything else out of the WAN is blocked. The depot's own firewall admits exactly these |
| `tn_software_install_timeout` (`TN_SOFTWARE_INSTALL_TIMEOUT`) | `1800` | Seconds per VM for all of its installs |
| `tn_vsphere_provision_budget` (`VSPHERE_PROVISION_BUDGET`) | `3300` | No new provisioning work after this many seconds (Celery redelivers after 3600) |

With the uplink set, the range's **edge firewall** gets an extra NIC **first** (NIC 0 =
WAN) on `dPG-TN-SVC`; the zone NICs follow. The edge is a node with `edge: true` (or
`wan: true`) in the topology, else the first firewall (role `firewall`, or a
pfSense/OPNsense image), else the first router. Its WAN address is reserved from the
pool before the build (under the same lock as the VLANs), stored in the range's
`provisioner_output.uplink`, and released when the range is destroyed. `dPG-TN-SVC`
itself is never created or removed by TrueNorth.

**pfSense is configured per range at deploy.** The worker renders a `config.xml` for every
pfSense VM in the range (`control-plane/worker/worker/pfsense_config.py`) and writes it to
the VM's guestinfo (`guestinfo.tn.pfsense.config`, gzip + base64, plus
`guestinfo.tn.pfsense.ifmap` with the NICs' MACs) before the first power-on. The
template's boot script (`/usr/local/sbin/tn-pfsense-config`, an `earlyshellcmd`; build
guide, pfSense) applies it on first boot and reboots once into it. The config holds:
- WAN = NIC 0 (`vmx0`; matched by MAC in the guest), static, at
  `provisioner_output.uplink.ip`/`VSPHERE_RANGE_UPLINK_PREFIX`, gateway
  `VSPHERE_RANGE_UPLINK_GATEWAY`; then one interface per zone at the zone's `.1`. Without
  an uplink, the first zone takes pfSense's WAN slot (no gateway, NAT off).
- Outbound NAT on WAN (automatic), the DNS resolver on the zones, no DHCP.
- Rules: each zone → the firewall's DNS; each zone → `10.30.32.10` (the host of
  `TN_DEPOT_URL`) TCP `TN_DEPOT_PORTS` (default `8081,3142`: Nexus, apt-cacher-ng); the
  template's `network.firewall_rules` (`allow`/`deny`, `ports` as TCP/UDP, `dst: "*"` =
  every range subnet, never the internet; `mirror` is the promiscuous monitoring port
  group's job), or zone ↔ zone when the template has none. Floating rules on WAN: pass out
  to the depot ports, **block out everything else**; inbound on WAN is pfSense's default
  block. Template rules that cannot be translated are skipped and listed in
  `provisioner_output.warnings`.
- `provisioner_output.vms[].pfsense` records the interfaces and the config's sha256;
  `tn-pfsense-config status` in the firewall shell shows what guestinfo holds and what
  was applied (`/conf/tn-pfsense-config.log`).
- **Passwords:** none in guestinfo. Range firewalls keep the template's users, groups,
  web GUI/SSH settings and certificates; the admin user's hash alone is replaced by the
  range's own (a bcrypt hash in `guestinfo.tn.pfsense.admin`, cleared once applied; see
  "Range appliances (issue #248)" in §7.0a).
- The UniFi side of VLAN 32 denies `dPG-TN-SVC` → internet, MGMT, BUILD and
  192.168.1.0/24 (`scripts/lab/create-portgroups.sh --site work` prints the checklist).
  Three layers are needed: the UniFi rule and the depot's own firewall protect the
  platform if a student reconfigures pfSense.

**OPNsense and VyOS are configured per range too** (same policy as pfSense above):
- **OPNsense:** the same config, in OPNsense's legacy `config.xml` layout (root
  `<opnsense>`), in `guestinfo.tn.opnsense.config` / `.ifmap`. The boot script is the
  pfSense one installed as `/usr/local/sbin/tn-opnsense-config`; `tn-opnsense-config
  install` adds the hook `/usr/local/etc/rc.syshook.d/early/50-tn-opnsense-config`
  (build guide, OPNsense). It works on `/conf/config.xml` and logs to
  `/conf/tn-opnsense-config.log`. `provisioner_output.vms[].opnsense` records it.
- **VyOS:** configuration commands (`control-plane/worker/worker/vyos_config.py`) as
  cloud-init user data (`guestinfo.userdata`, `vyos_config_commands`), applied once per
  instance id by VyOS's cloud-init on first boot: `ethN` pinned to each NIC's MAC
  (`hw-id`), addresses, the default route to the uplink gateway, source NAT out of
  `eth0`, a forward filter with default **drop** (replies; zones → depot TCP
  `TN_DEPOT_PORTS`; the template's rules, or zone ↔ zone), and an input filter that drops
  new connections from the WAN. `TN_DEPOT_URL`'s host must be an IP address for the
  depot rule. `provisioner_output.vms[].vyos` records it.
- Neither has had a live run yet: both are tested against the renderers and the vSphere
  fakes (`tests/worker/test_appliance_configs.py`).

#### Per-VM software at deploy time

A Range Designer node's **`services`** field (comma-separated in the designer, a list in
the template) names software to put on that VM. After the VM is powered on, VMware Tools
is running and guest customization has finished, the worker installs it **inside the
guest through VMware guest operations** (vCenter starts the process; the worker polls its
exit code). The worker needs no network path into the range; the guest pulls packages
from the depot through its pfSense WAN.

- `content/catalogue/software_catalogue.yaml` maps each name (and aliases such as
  `chrome`, `notepad++`, `apache`) to a Chocolatey id for Windows and apt/dnf packages for
  Linux. Role names such as `dns`, `iis`, `dhcp` stay in `services` and are skipped
  silently, and so are Windows Server role names (`active_directory`, `dfs`, ...) on a
  Windows Server node, which the role step installs. Names in the catalogue's
  `not_installed` list are skipped with a warning that gives the reason (for example
  `opensearch`: not served by the depot yet); any other unknown name is skipped with a
  warning in the provision result. A contract test
  (`tests/contracts/test_template_services_resolve.py`) fails when a shipped template
  names something in none of these lists. A release that adds catalogue entries needs a
  depot prefetch window on site before ranges use them: until the depot has cached a
  package, its install fails and the range is marked partial (where the name used to be
  skipped with a warning). The worker refuses a malformed catalogue (for example a
  `not_installed` entry without a reason) and then skips every software install with a
  warning, so check a site-edited copy with the contract test first.
  Every package in the catalogue must be mirrored in the depot. The worker container
  reads the file from the `content/catalogue` mount (`TN_SOFTWARE_CATALOGUE`).
- **Windows**: `choco install <id> -y --no-progress --source <feed>`, one per entry, as
  the built-in Administrator with the random password Sysprep set. That password lives
  only in the worker's memory for the length of the provision task. Chocolatey must
  already be in the Windows templates (the build sheet §5.1 installs template software through it).
- **Linux**: cloud-init creates an ephemeral `tn-install` user (random password, sudo,
  expires in two days). The worker waits for `cloud-init status --wait`, runs
  `apt-get update`/`install` (or `dnf install`) with the depot as HTTP proxy, then locks
  and deletes the user and rewrites the VM's guestinfo without it. Output goes to
  `/var/log/tn-software-install.log` in the guest; Chocolatey's log is
  `C:\ProgramData\chocolatey\logs\chocolatey.log`.
- A Linux entry may name a fixed root step to run after the installs (`linux.post`); the
  only one is `capture_group`: `dumpcap` and `tcpdump` owned by group `wireshark`, mode
  0750, with `cap_net_raw,cap_net_admin`. An account declared with `groups: [wireshark]`
  then captures without sudo. It shows as `post:capture_group` in the VM's software results.
- Results are per VM per package in `provisioner_output.vms[].software`. A failed or
  timed-out package makes the range **partial** (it still goes to `ready`; the errors are
  in `provisioner_output.errors`), never failed. Without an uplink, a depot URL, or an
  edge firewall in the range, installs are skipped with a warning
  (`provisioner_output.warnings`).
- Installs run in the same Celery task as the build, `VSPHERE_CONCURRENCY` VMs at a time,
  bounded by `TN_SOFTWARE_INSTALL_TIMEOUT` per VM and `VSPHERE_PROVISION_BUDGET` overall,
  so the guest passwords never pass through Redis. A range whose build and installs need
  more than about 55 minutes gets its remaining installs skipped (warning), not a second
  build. Bake large or slow software into templates instead (build guide §4).

The vCenter role (§4.2) also needs `VirtualMachine.GuestOperations.Execute`, `.Query`
and `.Modify` for this.

### 4.2 Grant the vCenter role (a human decision)

Use `scripts/create-vcenter-provision-role.ps1` in **`TrueNorth-Demo`** to assign
`TrueNorth-Provision` to `svc-truenorth` at the **datacenter** level, with propagation on.

Check that the role includes these privileges, which the provisioner now uses:
- `Network.Assign`
- `DVPortgroup.Create` / `Modify` / `Delete`
- `Folder.Create` / `Delete`
- `VirtualMachine.Provisioning.Clone` / `DeployTemplate` / `Customize`
- `VirtualMachine.Config.*`
- `VirtualMachine.Interact.PowerOn` / `PowerOff`
- `VirtualMachine.State.*` (snapshots)
- `VirtualMachine.GuestOperations.Execute` / `Query` / `Modify` (deploy-time software, §4.1a)
- `Datastore.AllocateSpace`
- `Resource.AssignVMToPool`
- `InventoryService.Tagging.AttachTag` / `ObjectAttachable` / `DeleteTag` (Delete vSphere
  Tag: without it a destroyed range leaves its `tn-range` tag, #577)
- `ContentLibrary.*` (read and deploy)
- `Cryptographer.*`, only if you build Windows 11 with a vTPM

Then:
```bash
ansible-playbook playbooks/90-vsphere.yml --ask-vault-pass -e tn_fail_on_missing_vsphere_privs=true
```

### 4.3 Content Library (optional for now)

The provisioner clones **inventory templates** directly (cross-host shared-nothing copy), so a
Content Library is not required. Create one if you want OVF items:
```bash
govc library.create -ds esx01-local TrueNorth-Templates
```

---

## 5. Day 2 — first provision (smoke test)

1. Register the template that already exists. In TrueNorth:
   - `POST /api/golden-images/import-catalogue?hypervisor=vsphere`
   - `PATCH` the `ubuntu-lts` image with `template_name=tmpl-ubuntu-2404`, `build_status=built`
2. Create a one-VM range from Ubuntu in Range Designer and provision it. Check:
   - [ ] the VM lands on esx02, 03 or 04 (never esx01), on that host's local datastore
   - [ ] a port group `tn-<range>-v1xx` appears on `vDS-10G` with a VLAN from 100–199
   - [ ] the VM's NIC is on that port group, **not** `dPG-TN-MGMT`
   - [ ] the guest has the IP TrueNorth rendered (cloud-init `guestinfo`)
   - [ ] stop and start, then snapshot and revert, all work
   - [ ] destroy removes the VM, the port group and the range folder
3. Record the result in `RESUME.md`. If the result is 403, the role from §4.2 is missing
   a privilege; the error names it.
4. Then a three-VM Ubuntu range (the 2026-10-20 failures: two clones on esx02 given one
   MAC, spread putting all three on esx02, the range shown ready with an IP a VM never had):
   - [ ] the three VMs are on three hosts (esx02, 03, 04), each cloned from its host's
     `tmpl-ubuntu-2404@<host>-<date>` copy, and none on esx01
   - [ ] each NIC's MAC (VM → Edit Settings → Network adapter → MAC Address) is **Manual**,
     in this install's slice (`tn_vsphere_mac_pool` → `VSPHERE_MAC_POOL`; the work install:
     `00:50:56:3c:00:00`–`00:50:56:3d:ff:ff`), different on every VM, and equal to
     `provisioner_output.vms[].nics[].mac`
   - [ ] the range is `ready` only with every VM's `ip_verified: true`, and `ip` equal to
     the IP VMware Tools shows on the VM's Summary page. A VM whose planned IP Tools never
     reports within `VSPHERE_GUEST_IP_TIMEOUT` (600 s) makes the range `failed` with
     "built but not ready: VM …: planned address … not reported by VMware Tools"; the VMs
     stay recorded, so Destroy removes them.
   - [ ] if the build's own time ran out first (a big range, the last VMs powered on near
     the end), those VMs show `ip_check.status: running` and a "guest network not verified
     yet" warning on a `ready` range; the setup-reconcile beat (every 5 min) settles them
     before the 600 s window ends: `ip_verified: true`, or the range goes `failed` as above
     (from `ready` only: a range Students have already started keeps running and says why).
   A build refused with "MAC … is already used by VM '…' (vm-…), which is not this range's"
   means a VM anywhere in this vCenter already has a MAC from this install's slice: change
   its MAC or remove it. **Every TrueNorth install on a shared vCenter needs its own,
   non-overlapping `tn_vsphere_mac_pool`** (staging: `00:50:56:3e:00:00`–`00:50:56:3e:ff:ff`):
   each install reserves MACs in its own database, so two on one slice hand out the same
   MACs. A node built from a deliberately Tools-less image sets `verify_ip: false` (or the
   template does, for every node); its addresses are then recorded unverified.
   Abandoning a range that still records VMs is refused unless
   `force_release_resources: true` (the console asks for it, naming the VMs): it releases
   their VLANs and MACs to other ranges, so first check the VMs are really gone.

**Unverified until this test.** The provisioner has only run against fakes, built from
real pyVmomi spec objects. If the smoke test fails, the first places to look are:
1. Content Library `find` bodies: is it a bare `{"name": …}` or wrapped in `{"spec": …}`?
   This only matters once a library is set.
2. The response shape of OVF `?action=filter` (`networks`) and the `network_mappings` map.
3. A cross-host clone from `tmpl-ubuntu-2404` (esx01-local) into another host's local
   datastore through `RelocateSpec(host, pool, datastore)`.
4. Whether `CreateDVPortgroup_Task` on vDS-10G accepts the security policy (promiscuous,
   forged transmits and MAC changes off; promiscuous on for monitor/span networks).
5. Ubuntu 24.04 cloud-init applying `guestinfo.metadata` network v2, and re-running on the
   new `instance-id`.
6. Windows Sysprep customization: needs VMware Tools in the template, and maps each NIC
   by its reserved MAC (`AdapterMapping.macAddress`). A Windows client clone (10, 11) also
   logs on once as Administrator, which enables the account Sysprep disabled, then runs
   `net user Administrator /active:yes`, sets `AutoLogonCount` to 0, deletes any
   `DefaultPassword` and logs off (§7.4). Servers have no autologon.
7. The power endpoints, which report states as `POWERED_ON` / `POWERED_OFF`.
8. With the uplink on: the WAN NIC is NIC 0 in the pfSense guest (`vmx0`), on
   `dPG-TN-SVC`, and the zones follow in order.
8a. pfSense per-range config: on the firewall console, `tn-pfsense-config status` shows the
   same sha256 for "guestinfo config" and "applied"; `/conf/tn-pfsense-config.log` has one
   "applied … rebooting" line and the VM rebooted exactly once; Interfaces shows WAN at
   `provisioner_output.uplink.ip` and each zone at its `.1`; Firewall → Rules → Floating
   has the depot pass and the block. Not provable off site: that `vmtoolsd --cmd info-get`
   works as an `earlyshellcmd` this early in pfSense CE 2.7.2's boot, that the generated
   config loads without the GUI flagging anything, and the vmxN↔MAC mapping on a 6-NIC
   firewall (soc-training). If the log says "NOT applied", the firewall runs the template
   config: fix the cause, then `tn-pfsense-config apply`.
8b. vCenter task waits are bounded (`VSPHERE_SNAPSHOT_TIMEOUT` per task; each
   WaitForUpdatesEx call returns within 30 s): a clone or snapshot that hangs in vCenter
   fails that VM with "still running after …" instead of holding the worker.
9. Guest operations: `guest.customizationInfo` reports `TOOLSDEPLOYPKG_SUCCEEDED` after
   Sysprep; `StartProgramInGuest` as the Sysprep Administrator runs `choco.exe` elevated;
   cloud-init on Ubuntu 24.04 creates `tn-install` from `guestinfo.userdata` (`users:`
   with `hashed_passwd`), and the clean-up removes it (`getent passwd tn-install` is empty
   a minute after the install).

---

## 6. Days 2–4 — golden images

Follow [`vm-build-guide.md`](vm-build-guide.md). Build order:
`srv2022` → `win11` → `ubuntu-lts` (already done) → `pfsense` → `kali` → `securityonion`
→ `rocky` / `debian13` → `srv2025` → everything else.

Register each image after it builds. `build.sh` does this automatically when
`TN_API_URL` and `TN_API_TOKEN` are set.

---

## 7. First real range

Use soc-training, or a small PO range. Check:
- [ ] `curl https://1.1.1.1` from a range VM **fails** (no egress)
- [ ] with the uplink on: a range VM reaches TN-DEPOT01 on tcp/8081 (Nexus) and tcp/3142 (apt-cacher-ng) and
      nothing else on 10.30.32.0/24; the software in its `services` is installed and
      `provisioner_output.vms[].software` says `ok` (#214: a Chocolatey package on a
      Windows VM)
- [ ] from the range firewall's shell: 10.30.32.10 tcp/22, 8082, 8083 and ping get no
      answer; 10.30.30.30 and 10.30.31.30 are unreachable (#214)
- [ ] a range VM cannot reach 10.30.30.0/24, 192.168.1.0/24 or vCenter
- [ ] **isolation evidence** (range certification S4): the range's Certification card shows
      one row per zone under *Isolation evidence per zone*, each probed (a zone with no VM
      that has VMware Tools and a declared account says *No probe VM*). With owner approval
      only: plant a route out on the range firewall, press *Probe again*, and the verdict
      turns *Not safe* (Isolation: not isolated); remove it and probe again. The probes run
      through VMware guest operations, write no files, and take one to two minutes per zone
      (`TN_RANGE_ISOLATION_BUDGET`, default 900 s per range). Know what this evidence is:
      it is what the probe VM reported, from the account named on the card. Anyone who
      controls that guest can fake it; a re-probe can raise the verdict only from a
      `probe: true` VM using a staff-only account. Put a small single-homed `probe: true`
      VM in each zone of a template you want certified: a multi-homed probe cannot measure
      what its route sends out of another NIC, and a Linux guest behind systemd-resolved
      (127.0.0.53) cannot have its external-DNS check pinned. Side effect: the first
      guest-operations login as an account creates its Windows user profile (a Linux PAM
      stack may create a home directory); the probes themselves leave nothing. The route
      (TTL) check needs the first hop proven alive: a pfSense edge answers nothing for a
      blocked destination, so the probe shows it alive with a TTL-1 connect toward the
      first permitted exception (the depot on 8081); keep that exception allowed, or the
      route check stays inconclusive (with no exception configured it is advisory). In
      `enforce` mode a range not proven isolated fails and is powered off
- [ ] **isolation is certified by a re-probe after the build**, not by the build's own run.
      A build must finish in about 50 minutes (`worker/fencing.py`) and a range with AD
      roles spends about 31 of them there, so the build's probes usually end
      `budget_exhausted` on every zone. Once the range is `ready` (and its AD and product
      setups have ended), press *Probe again* on its Certification card
      (`POST /ranges/{id}/certification/isolation-check`). It raises the verdict only when
      every zone was measured from a `probe: true` node. Every shipped template marks one per
      addressed zone: an existing host only if it is single-homed, all its accounts are
      staff-only and no course step names it (a course may hand Students its admin login;
      `tests/contracts/test_template_isolation_probes.py`), else a `tn-probe-<zone>` VM
      (ubuntu-2404, 1 vCPU, 1 GB, no services, tag `truenorth-infrastructure`, one staff-only `ubuntu` login, the
      zone's `.240`). The card's *as measured from* line names each probe VM: check it is
      that node. VMs added per template: small-enterprise 3, medium-enterprise 4,
      greyspace-internet 3, soc-training 4, cloud-security 5, large-enterprise 7, red-team 5,
      red-vs-blue 6; the VLAN count does not change.
      What else every zone needs to grade *Isolated* (owner decisions 2026-12-01; checked per
      template by `test_every_zone_can_grade_isolated`): a self-test peer; a path to the edge
      for the depot (large-enterprise `ot_scada` gets it through ot-fw01's NATed `upstream`
      NIC on corporate_lan, at .254; nothing routes into the cell). DNS needs no firewall
      rule: each zone's DNS precondition asks its own gateway resolver (a pfSense/OPNsense
      gateway answers for `<its hostname>.range.local`; a VyOS gateway runs none, so that
      zone has no precondition and an external name's silence counts on a passing
      self-test). Check on site that the pfSense resolver answers that name. A port-mirror
      network where
      every NIC is a sensor's capture NIC with no address (large-enterprise and red-vs-blue
      `network_monitoring`) is not a zone: the card names it as not probed. Limits: in a
      zone where Students have root (red-team attacker_infra and pivot_network,
      red-vs-blue red_team) a Student can answer as the gateway on the wire and blackhole
      the rest, so a trusted probe proves its guest was not tampered with, not its LAN; and
      none of this has been run on hardware yet
- [ ] from the jump host, every range Windows VM answers ping (`vms[].icmp_echo.status`
      `ok`). The build adds one inbound Windows Firewall rule,
      `TrueNorth-Range-ICMPv4-Echo-In`: ICMPv4 echo request only, on the Domain, Private and
      Public profiles (`worker/provisioners/vsphere_icmp_echo.py`). It is added in the
      Administrator login that verifies the VM's accounts, or by the reconcile task once a
      late Sysprep has finished. A Windows 10/11 client also gets the same rule from its
      first-logon run-once (`netsh`), so it answers even if that later login fails. A server
      whose Administrator is never verified gets no rule, and its range shows the account
      warning. Ranges built before this change keep the old behaviour until they are rebuilt
- [ ] the pfSense LAN interface is the `.1` of each range subnet
- [ ] Security Onion is set up (`securityonion.status` `ok`, see **7.2**) and sees traffic
      on the monitoring port group (promiscuous mode is enabled only there)
- [ ] port mirroring (see **7.1**) copies each zone named in a `mirror` rule to the sensors
- [ ] in a range with Exchange, SharePoint SE or MECM (red-vs-blue, large-enterprise): the
      VM joined the range domain and `vms[].role_setup.status` reaches `ok` (see **7.3**;
      `running` at the end of the build is normal for Exchange: read `C:\TrueNorth\deploy\status`)
- [ ] the full lifecycle works: scenario → telemetry in OpenSearch → AAR → destroy, with
      nothing left in vCenter

### 7.0a Range accounts (ADR 0012)

A range template's `accounts:` are set at deploy: Windows `Administrator` through Sysprep,
Linux accounts through cloud-init (SHA-512-crypt hashes in the VM's `guestinfo.userdata`).
After first boot the worker logs in to each such Linux VM as the throwaway `tn-install`
user, waits for `cloud-init status --wait`, checks every account with `getent passwd`,
deletes `tn-install`, and rewrites `guestinfo.userdata` without the hashes. It waits at most
`VSPHERE_ACCOUNT_SCRUB_TIMEOUT` (default 300 s) and rewrites the guestinfo either way. The
build's warnings say what did not work:

- `the install login failed, so the ephemeral tn-install user may remain`: the VM keeps a
  passwordless-sudo `tn-install` account (random password, never shown) until it expires
  two days after deploy. Remove it by hand if the range lives longer or is shared:
  `sudo userdel -r tn-install` on that VM.
- `account(s) not verified, recorded as not set`: those accounts are shown to staff as
  "Not set by TrueNorth" and never to Students.

**To verify on the real vCenter (not yet done):** vCenter's events and task history may keep
the VM's `extraConfig` as it was before the rewrite (the reconfigure task's arguments), so
the account hashes may stay readable there to anyone with read access to the VM's events,
for vCenter's event retention period. Check `Monitor > Events` / the task details of a range
VM's first reconfigure, and shorten event retention or restrict read access to range VMs if
they show.

**No template password survives a deploy (ADR 0013 §3).** Every range, lab sessions
included, gets its own generated password for each built-in login a golden template carries
and the range template does not declare: the built-in Administrator (Sysprep), the Linux
build user `TN_TEMPLATE_LINUX_USER` (cloud-init; it keeps the passwordless sudo its image
gives it) and Security Onion's `soadmin` (changed last by its setup). There is no site-wide
range password (`TN_RANGE_DEFAULT_PASSWORD` is gone). A typed-in password is allowed only on
a `scenario: true` account, never on a staff login.

After a VM's own login worked, the worker tries the template password once
(`TN_TEMPLATE_WINDOWS_ADMIN_PASSWORD`, `TN_TEMPLATE_LINUX_USER` / `TN_TEMPLATE_LINUX_PASSWORD`,
`VSPHERE_SO_INSTALL_*`) and records `template_login` on the VM: `rejected` (pass),
`accepted` (Not safe: under `RANGE_TEMPLATE_LOGIN_CHECK=enforce`, the default, the VM is not
ready; `warn` makes it a warning) or `inconclusive`. The same applies to a Security Onion
node when the reconcile task finishes its setup. Under `enforce`, `worker-provision` (with
`PROVISIONER_BACKEND=vsphere_api`) **refuses to start** unless `TN_TEMPLATE_WINDOWS_ADMIN_PASSWORD`
and `TN_TEMPLATE_LINUX_PASSWORD` are set; installer preflight checks the same
(`tn_range_template_login_check`, default `enforce`). Staff reveal passwords one at a time on
the range's Credentials panel (each reveal is an audit row, `range_credential_reveal`); an
admin rotates an account there (`range_credential_rotate`; not for Security Onion or
appliance machines, which change only on a rebuild). Student-visible passwords are new after
every rebuild and every snapshot restore or lab reset; the worker sets them in the running
guests through an uploaded owner-only file, never a command line, and puts the previous
password back (audited, `range_credential_change`) whenever it cannot verify the new one.

**Range appliances (issue #248).** A pfSense, OPNsense or VyOS machine gets a generated,
sealed, **staff-only** admin row too (`admin`, `root`, `vyos`; a lab session's Student never
gets it: the firewall is what keeps the range isolated). At deploy the worker sends the
appliance only a **hash** of that password, never the password, through its existing boot
path (`control-plane/worker/worker/appliance_admin.py`):

- pfSense / OPNsense: bcrypt (`$2y$`) in `guestinfo.tn.<product>.admin`. The template's boot
  hook (`tn-pfsense-config boot`) writes it into the admin user (`bcrypt-hash`; OPNsense
  `root`'s `password`), reboots once into it, and on the boot that finds it in force writes
  `guestinfo.tn.<product>.admin_ack` (the first 16 hex digits of the hash's SHA-256) and
  clears the key. Anything that is not a bcrypt hash is refused (`failed ...` ack). One
  attempt per hash (`/conf/tn-admin-attempt`): if the hash is still not in force on the boot
  after the one that wrote it, the hook acknowledges `failed hash-not-applied` and stops
  rebooting.
- VyOS: `set system login user vyos authentication encrypted-password '$6$...'` in the
  cloud-init user data; `tn-admin-ack.service` (installed by the template finish) reports the
  fingerprint of the vyos login's shadow hash once it differs from the template's own
  (`/etc/tn-template-admin.fp`), checking every 15 s for at most 10 minutes, after which it
  reports `failed the vyos password is still the template's`.

The appliance's `template_login` records `status` and `method`:

| status | method | meaning | credential section |
| --- | --- | --- | --- |
| `rejected` | `ssh` | the worker reached the uplink address on port 22; after the range password logged in, the template password (`TN_TEMPLATE_APPLIANCE_PASSWORD`, else `TN_TEMPLATE_LINUX_PASSWORD`) was refused | pass ("refused") |
| `accepted` | `ssh` | the template password logs in | **fail** (Not safe; not ready under `enforce`) |
| `rejected_self_reported` | `guestinfo_ack` | the boot hook reported the range's hash in force; no login was tried | pass, worded "template password replaced, reported by the appliance", never "refused" |
| `unsupported_template` | `none` | the template's finish marker lacks `admin_ack=1`, or it publishes none within 3 minutes: built before this change | incomplete (warning: rebuild the template) |
| `inconclusive` | `none` / `guestinfo_ack` | no acknowledgement by the deadline, or a `failed ...` one | incomplete |

The worker image ships no SSH client and the range's own WAN policy blocks SSH by design, so
`rejected_self_reported` is the usual result. It passes the section because the report is the
appliance comparing the hash in force with the fingerprint of the one the worker generated
(the template's hash cannot match it), and a stronger proof is not reachable without opening
the firewall. The worker waits for the acknowledgement up to `RANGE_APPLIANCE_ACK_TIMEOUT`
(600 s, never past `VSPHERE_PROVISION_BUDGET`) and only from a template that offers it. After
the check, **whatever its outcome**, it removes the hash from the VM's configuration
(`admin_login.hash_cleared`); a proven change also marks the admin row applied. An appliance
that had not taken the hash by then keeps its template login, and its record says so.

**Needs rebuilt appliance templates.** The new boot hook, ack unit and `admin_ack=1` marker
are in `infra/vsphere/packer/files/{pfsense,vyos}`; a template built before this change is
recorded `unsupported_template` (not waited for). Rebuild the pfSense, OPNsense and VyOS
templates.

**Rotation, restore and reset.** An appliance admin row is a staff row: kept on a rebuild
(the rebuilt appliance gets the same password's new hash), never changed in a running range
(an admin rotation is refused: "rebuild the range to change them"). A snapshot restore or lab
reset brings the appliance back to the config it had when the snapshot was taken, which
already holds that same hash, and nothing rotates it; there is no snapshot-with-password path
for appliances. Security Onion's SOC web login is not rotated on a restore either (follow-up,
issue #269): it changes on a rebuild only.

**After the upgrade (migration `0a2276639b3c`):** check the migration output, the API log at
start, or the Ranges page for `ACTION NEEDED (ADR 0013)`: those templates carry a typed-in
password not on a `scenario: true` account and cannot be provisioned (scheduled bookings
included) until fixed.

**On site, with owner approval (issue #241):** deploy a range and confirm `template_login`
is `rejected` on every Windows and Linux VM; open the range's wiki page and confirm it shows
account names and no password; reveal one password and find the `range_credential_reveal`
row in the audit log; reset a lab (or restore a snapshot) and confirm the Student's password
changed and still logs in. For appliances (issue #248; this check closes it), with rebuilt
templates: confirm each pfSense/OPNsense/VyOS VM's `template_login` is `rejected` (`ssh`) or
`rejected_self_reported` (`guestinfo_ack`), that its console
refuses the template password and takes the revealed one, and that
`govc vm.info -e <vm>` no longer shows `guestinfo.tn.<product>.admin` (VyOS: no
`encrypted-password` in the decoded `guestinfo.userdata`). As with the Linux account hashes
above, the first reconfigure task's arguments in vCenter's event history still hold the hash.

### 7.1 Port mirroring (SPAN / TAP zones)

A `mirror` rule becomes two sessions on `vDS-10G` per sensor zone (`vsphere_infra.py`,
"Port mirroring"): `tn-<range8>-<zone>` (Distributed Port Mirroring (legacy):
the source zones' VM ports to the sensors' ports, plus one uplink tagged with the
range's RSPAN VLAN) and `tn-<range8>-<zone>-rx` (Remote Mirroring Destination: that
VLAN to the sensors' ports). The local session alone only reaches a sensor on the same
host as the source; the RSPAN VLAN carries the other hosts' copies. They are listed in
`provisioner_output.mirrors`, and the RSPAN VLAN in `networks[]` with `"rspan": true`.
vcsim does not model mirroring, so none of this has been run against a real vCenter.

Before the first range (network team): the RSPAN VLANs come from `VSPHERE_VLAN_POOL`, so
they are already trunked to esx02–04. **MAC learning must be off on the pool VLANs used
for RSPAN** (Cisco: `vlan N` / `remote-span`). Otherwise the switch learns the mirrored
MACs, stops flooding, and sensors miss traffic from other hosts. Which VLAN is RSPAN is
known only after the build (step 1), so the simplest fix is to turn learning off for the
whole pool. If the switch can't do that, use `VSPHERE_PLACEMENT=per-range-host`: with all
of a range's VMs on one host, the local session is all it needs.

Check after building soc-training (or another range with a sensor zone):
1. vSphere Client → `vDS-10G` → Configure → Port mirroring: the two sessions per sensor
   zone exist and are **enabled**; the sources are the zone VMs' ports, the destinations
   the sensors' ports (never the pfSense port), plus `dvUplink1` and the encapsulation
   VLAN on the first session. A `mirror …` line in the build's `errors` means vCenter
   refused a session. Check its fault text: if vCenter refuses a port as the destination
   of two sessions, report that.
2. Find which hosts the VMs are on. Pick a source VM on a **different** host from the
   sensor, and one on the **same** host.
3. On the sensor (`tcpdump -ni <span NIC> host <source VM IP>`; Security Onion:
   `so-tcpdump`), ping each source VM from its zone's gateway or another VM. Both must
   show up. If only the same-host VM shows up, the RSPAN path is broken: check the
   uplink and trunk, and MAC learning on the RSPAN VLAN.
4. Each ICMP request should appear **once**. Broadcasts (ARP) repeated once per VM in the
   zone mean the copy direction is reversed: set `VSPHERE_MIRROR_DIRECTION=transmitted`
   on the worker, then destroy and rebuild. Unicast packets doubled means it is `both`.
5. A non-range port group does not show the traffic: no leak out of the range.
6. Destroy the range: both sessions are gone from the vDS (destroy also removes any
   `tn-<range8>-*` session that was never recorded).

`VSPHERE_MIRROR_UPLINK` selects the uplink (default: the vDS's first uplink). It must be
an active uplink on every host.

### 7.2 Security Onion in SOC ranges (so-setup at deploy)

The `securityonion` template is the SO 2.4 ISO's OS install only (ADR 0012, decision 8).
At deploy, the worker sets up each VM of catalogue id `securityonion` as a **STANDALONE**
node in **airgap** mode (`worker/provisioners/vsphere_securityonion.py`):
- airgap installs everything from the ISO (`/nsm/repo`) and needs no internet or depot;
- management is the VM's non-monitor NIC, with a static address, gateway and DNS from the
  range plan (soc-training: `soc_tools`, 10.60.202.60);
- monitoring is the NIC on the zone a `mirror` rule targets, or one flagged
  `monitor: true` (soc-training: `network_monitoring`). That zone's port group is the only
  promiscuous one, and it is the mirror sessions' destination (7.1). The guest finds both
  NICs by MAC address.

SO 2.4 has no answer file. The worker runs so-setup with its built-in test profile, and
replaces the profile's hard-coded answers with the range's
(`/root/tn-so-answers.env`, deleted after setup). Setup runs detached in the guest, takes
20–60 minutes, and carries on even if the worker stops waiting. The build starts it and
records it `running`; the reconcile task (§7.3) reads its status later, verifies the accounts
and records the outcome.

Before the first SOC range, set on the worker (an installed host gets `VSPHERE_SO_INSTALL_*`
from the installer: `tn_vsphere_so_install_user` / `tn_vsphere_so_install_password`, default
`soadmin` with the template Linux build password; install/README.md "Range credentials"):

| Setting | Value |
|---|---|
| `VSPHERE_SO_INSTALL_USER` / `VSPHERE_SO_INSTALL_PASSWORD` | the template's build login (the user created in the SO installer; wiki). It runs guest operations and `sudo` until the setup gives `soadmin` the range's own generated password (last, once the node is healthy); the template-login check then tries it once and it must fail. Without these, the machine's `role: admin` account logs in, which works only for a template built with it. |
| `VSPHERE_SO_SETUP_TIMEOUT` | seconds from the start of setup until a node that is not healthy is a `timeout`, default `7200`. Read by the reconcile task; the build itself waits only `VSPHERE_SETUP_BUILD_WAIT` (default 0). |
| `TN_SECRETS_KEY` | already set for hypervisor passwords. A generated web password is stored sealed with it. |

Check after the build:
1. `provisioner_output.vms[].securityonion.status` is `ok` (`so-status` healthy). Other
   statuses are warnings, not a failed range:
   - `running`: still being set up; the reconcile task records the result within minutes of
     it finishing (the accounts appear, as "being set up" to staff until then);
   - `timeout`: `VSPHERE_SO_SETUP_TIMEOUT` ran out;
   - `failed`, with a reason: see `/root/tn-so-setup.log`, `/root/sosetup.log` and
     `/root/errors.log` in the guest;
   - `skipped`: no install login, one NIC only, or an answer so-setup would refuse.
   The current state is a number in `/var/lib/tn-so-setup/status`: 0 healthy, 2/3 running,
   10+ failed.
2. Accounts come from the range's `accounts:` for the machine (ADR 0012):
   - the **first `role: admin`** account becomes the node's OS admin: created if missing,
     password set, `wheel`;
   - the **first `role: user`** account (by username) is the SOC console login. It must be
     an e-mail address (soc-training: `analyst@range.local`, Student-visible); a name
     without `@` gets `@range.local`.
   Both passwords are on the range's Credentials panel. An account is marked applied (and
   shown to Students) only once verified in the guest: the admin by `getent passwd`, the
   web login by `so-user list`. Any other account declared for the machine is not set.
   Browse to `https://<management IP>`
   (`web_url`) from the SOC tools or management zone (`so_allow` on the node adds zones).
   With no `role: user` account, the login is `analyst@range.local` with a password
   generated by the worker, which is never displayed: it is in
   `/root/tn-so-web-credentials` in the guest (root only), and sealed in
   `securityonion.web_password_sealed`.
3. `so-tcpdump` on the monitor interface (`bond0`) sees the source VMs' traffic (7.1, step 3),
   and Zeek/Suricata events reach the Dashboards.

Only a real vCenter can show that the template has open-vm-tools running and that the
install login has sudo. The status is then `failed: could not start …`, or
`guest operations not ready`.

### 7.3 Exchange, SharePoint SE and MECM (product setup at deploy)

The role images `srv2022-exchange2019`, `srv2022-sharepointse`, `srv2022-sharepoint2019` and `srv2022-mecm`
(`infra/vsphere/packer/roles.pkr.hcl`) carry the prerequisites and the staged media only.
Each product needs the range's domain, so the worker finishes it per range
(`worker/provisioners/vsphere_products.py`). It runs on a VM whose node names the role
(`exchange`, `sharepoint_se`, `sccm` …, `windows-server-2022`) and which was cloned from the
role image. Until one of these three images is `built` (golden-image registry; other role images resolve as before) and present on the vCenter, a range builds the plain OS (`srv2022`) instead, with the warning "role image <id> not built — using srv2022; <role> not installed" and `role_setup` `skipped`. Nothing is set up on it, and the range is not partial for it.

Order, per VM:
1. After every VM's Windows roles, so the forest-root DC of the VM's domain has been
   promoted. The domain is the node's `ad_domain`, else the template's `ad_domain`, else
   the first `ad_forest` a DC names. If that DC did not end `ad-ds: ok`, the setup is
   `skipped`.
2. As the VM's local Administrator: check `C:\TrueNorth\role-image.json` (the staged-image
   marker the image build writes; missing = `skipped`, nothing runs). Make
   `C:\TrueNorth\deploy` readable only by Administrators and SYSTEM, deliver the DC's
   password to it by VMware **guest file transfer** (never a command line), set DNS to the
   DC, wait for it (up to 15 min), `Add-Computer` (the join reads then deletes the password
   file), reboot.
3. The VM's own deploy-time software (§4.1a), through the same VSPHERE_CONCURRENCY
   semaphore as the rest, so no package install races the product's installer.
4. If no status file exists yet: reboot first when the software installs left one pending
   (waiting for VMware Tools), then deliver the runner, the (non-secret) parameters and, for
   SharePoint, a secrets file (the
   product key and farm passphrase) by guest file transfer into that folder, then start the
   setup **detached through VMware guest operations authenticated as `<DOMAIN>\Administrator`**.
   There is no scheduled task and no stored Windows credential: the password reaches only the
   vSphere API auth of the guest-operations call. The started process keeps running after the
   call returns (1–2 h). The runner reads its inputs from the delivered file and deletes it in
   a `finally`; a fresh attempt also deletes any leftover, so nothing secret lingers.
   - **Exchange 2019**: `Setup.exe /PrepareSchema`, `/PrepareAD /OrganizationName:"<range name>"`,
     `/Mode:Install /Role:Mailbox`, each with `/IAcceptExchangeServerLicenseTerms_DiagnosticDataOFF`.
   - **SharePoint SE**: only with a product key. It completes the image's own SQL Server 2022
     (`/ACTION=CompleteImage`), runs `setup.exe /config` with the key, then builds a
     single-server farm (`New-SPConfigurationDatabase -LocalServerRole SingleServerFarm`,
     Central Administration on port 9999, farm account `<DOMAIN>\Administrator`). The key is
     masked from the SharePoint setup logs after install. A range SQL VM is not used:
     TrueNorth does not build `srv2022-sql2022` or join SQL VMs to the domain (a warning says so).
   - **SharePoint Server 2019** (Large Enterprise, service `sharepoint_2019`; `sharepoint_se` picks SE):
     the same steps as SE, from `srv2022-sharepoint2019` (Microsoft Learn, *Hardware and software
     requirements for SharePoint Server 2019*, lists Windows Server 2022 and SQL Server 2022 as
     supported). Its prerequisites are installed in the image one by one from the depot: offline
     and deterministic. The documented alternative is `prerequisiteinstaller.exe` with local files
     (`/SQLNCli:`, `/Sync:`, `/AppFabric:`, `/IDFX11:`, `/MSIPCClient:`, `/KB3092423:`,
     `/WCFDataServices56:`, `/DotNet472:`, `/MSVCRT11:`, `/MSVCRT141:`). Upload
     to `installers/roles/sharepoint2019/`: `sqlncli.msi`, `Synchronization.msi`,
     `MicrosoftIdentityExtensions-64.msi`, `setup_msipc_x64.exe`, `WcfDataServices.exe`,
     `vcredist_x64.exe` (VC++ 2012), `VC_redist.x64.exe` (VC++ 2015-2022),
     `WindowsServerAppFabricSetup_x64.exe`, `AppFabric-KB3092423-x64-ENU.exe`.
   - **MECM**: SQL `/ACTION=CompleteImage` (`SQL_Latin1_General_CP1_CI_AS`), `extadsch.exe`,
     the `System Management` container (Full Control for the site server's computer
     account), then `setup.exe /SCRIPT <ini> /NOUSERINPUT`. The ini makes a primary site:
     `ProductID=EVAL` (180 days from install, longer than a range lives), site code `T` plus
     the first two hex digits of the range id, SDK/MP/DP on the server, no service
     connection point.
5. The build waits at most `VSPHERE_SETUP_BUILD_WAIT` (default 0), records the setup
   `running` with its status file, and finishes within its budget. The **reconcile task**
   (`worker.setup_reconcile.reconcile_setups`, beat, every 5 min, worker-provision queue)
   reads the status file in the guest later — re-authenticating as the domain Administrator,
   whose password it re-reads from the range's credentials each run, never stored in the
   output — and records `ok` / `failed` / `timeout`, verifying and marking the accounts
   `applied`. Until then staff see those accounts as **"being set up"** (not the real
   password rows — those are the declared/generated ones they already see; the *applied*
   state is what changes); Students see them only once verified.
   The reconcile follows the range through every live state (ready, running, stopping,
   stopped, starting), so a stop/start mid-setup does not strand it. The timeout is checked
   before any guest operation: a VM that is powered off, unreachable or no longer accepts the
   login still ends `timeout`. One run at a time (Redis lock), at most 90 s of guest waiting per
   VM and 240 s per range (`SETUP_RECONCILE_RANGE_SECONDS`), 1200 s per run
   (`SETUP_RECONCILE_RUN_SECONDS`). Lab-session ranges are skipped. Security Onion: the SOC web
   login is recorded under its declared username; an admin account that is the install login
   gets its declared password first; an admin is applied only once a login with its declared
   password works.

The domain Administrator is the DC's built-in Administrator after forest promotion. A range
with a product role image gets a **per-range generated Administrator** for the product VM
and the domain controllers when the template declares none (the credential service, #183;
staff-visible, sealed), so one range's compromise does not expose another range's domain
admin. A declared `Administrator` for the DC (`accounts:`, §7.0a) is used instead when
present. The site-wide template default is no longer the fallback for these machines.

> **To verify on the first real build:** the built-in domain Administrator (RID 500) is
> assumed to get a full (unfiltered) token under the default UAC policy, so a guest-operations
> process started as it can run Exchange / ConfigMgr / SharePoint setup. If a real build shows
> a filtered token, that is a follow-up (a stored-credential scheduled task would be the
> fallback), not this change. A filtered token shows up as `failed` with "the status file ...
> exists but the domain Administrator cannot read it (access denied)" (status read exit 201).
> The worker must also reach each ESXi host on **443** for the
> guest file transfer (mblanke/TrueNorth#194); if it cannot, the setup is `failed` with that
> reason and nothing is left half-done.

Settings (worker):

| Setting | Value |
|---|---|
| `TN_SHAREPOINT_PRODUCT_KEY` (installer `vault_sharepoint_product_key`) | the site's SharePoint key from the Visual Studio subscription, for the SharePoint product its ranges use: SharePoint Server 2019 for Large Enterprise, SE for an SE range. One variable for both; a site running SE and 2019 ranges at once would need two keys, which is not supported yet. A key for the wrong version fails setup (status 13). SharePoint 2019 also has a public 180-day trial key on Microsoft's download page; TrueNorth does not embed it. Empty: the role is `skipped`, "staged (no product key)", and nothing runs on the VM. Never logged; preflight checks its form. |
| `VSPHERE_ROLE_SETUP_TIMEOUT` (installer `tn_vsphere_role_setup_timeout`) | seconds before a setup still running is a `timeout`, default `7200`. Measured from the domain join and read by the reconcile task, not waited on in the build. |
| `VSPHERE_SETUP_BUILD_WAIT` | seconds the build itself waits for a setup after starting it, default `0` (record `running`, leave it to the reconcile task). |
| `TN_DEPOT_URL` | MECM only. When the image has no `C:\TrueNorth\media\mecm-prereqs`, the runner downloads `<TN_DEPOT_URL>:8081/repository/installers/roles/mecm/configmgr-prereqs.zip` through the range uplink. |

**ConfigMgr prerequisite files.** ConfigMgr setup needs the files `setupdl.exe` downloads
(`SMSSETUP\BIN\X64\setupdl.exe <folder>` on a machine with internet, same ConfigMgr
version as the ISO). Zip that folder's contents and upload it once as the `tn-prefetch`
user:
`curl -u tn-prefetch --upload-file configmgr-prereqs.zip http://10.30.30.30:8081/repository/installers/roles/mecm/configmgr-prereqs.zip`.
With it on the depot at image build time, `role-image.ps1` stages it in the image and no
range downloads it. Also put `msodbcsql18.msi` there: current ConfigMgr setup refuses a
site server without ODBC Driver 18.

Check after the build:
1. `provisioner_output.vms[].role_setup.status` (also on `roles.<role>`). Anything other
   than `ok` is a warning, never a partial range:
   - `running`: still being set up — the reconcile task finishes it (normal at the end of a
     build; Exchange takes 1–2 h); `timeout`: not healthy within `VSPHERE_ROLE_SETUP_TIMEOUT`;
   - `failed`, with a reason: see `C:\TrueNorth\deploy\runner.log` and the product log the
     reason names (`C:\ExchangeSetupLogs`, `C:\ConfigMgrSetup.log`, `C:\ExtADSch.log`, the
     SharePoint Setup log in `C:\TrueNorth\deploy`);
   - `skipped`: no product key (SharePoint), not a staged image, no DC of the domain, the DC
     not promoted, or no budget left.
   The current state is a number in `C:\TrueNorth\deploy\status`: 0 done, 2–9 running, 10+
   failed (`vsphere_products.STATUS`). The runner never starts twice on one VM: a
   redelivered build (or the reconcile task) finds that status file and only reads it.
2. `accounts_applied`: the VM's own Administrator, plus (once the reconcile task verifies the
   setup) any account the product sets. Staff see an unverified account on a still-running
   machine as "being set up" on the Credentials panel and the wiki page.

### 7.4 Windows domain members and the Windows 11 Administrator

Every Windows node of a template whose DC creates a forest joins it: file servers,
workstations, any server that is not a DC (`worker/provisioners/vsphere_domain_join.py`;
product images join in §7.3). The domain is the node's `ad_domain`, else the domain of a DC
on its own zone, else the template's `ad_domain`, else the first `ad_forest` a DC names.
`ad_join: false` on a node keeps it in workgroup `RANGE`; `ad_join: <domain>` names the
domain. A node on an `isolated: true` zone with no DC of its domain beside it is not joined
(nothing routes there).

Order, per VM: after every VM's Windows roles. If the forest-root DC did not end
`ad-ds: ok`, the VM is not joined. Otherwise, as its local Administrator:
1. Deliver the DC's Administrator password into `C:\TrueNorth\deploy` (Administrators and
   SYSTEM only) by guest file transfer.
2. Wait for the DC's SRV record, asking the DC directly (`VSPHERE_DOMAIN_JOIN_DC_WAIT`,
   default 120 s), then point every up adapter's DNS at the DC. A DC that never answers leaves
   the VM's DNS servers as they were.
3. Run `Add-Computer`, then reboot.
4. Check `PartOfDomain` for that domain and `Test-ComputerSecureChannel`.
5. Install the VM's own software.

The VM's `ad_join` is `{status, detail, domain, dc}`. Anything but `ok` is a range error
(`partial`, as a failed role) and a range warning, which the range pages show: the stored
range output keeps warnings, not errors, and `partial` is recorded `ready`. One VM's join is bounded by `VSPHERE_DOMAIN_JOIN_TIMEOUT` (default 1800 s) and
never runs past the build budget.

The firewall must let the member's zone reach the DC (DNS, Kerberos, LDAP, SMB, RPC and the
dynamic RPC range), or the join fails with "the domain controller's DNS did not answer".

Windows 11 (any client edition): on site (2026-11-30), `ValidateCredentialsInGuest` with the
range password answered `vix error codes = (1, 0)`, while a wrong password answered
`InvalidGuestLogin`. We read this as the built-in Administrator being disabled after
`sysprep /generalize` (an inference from that error; Microsoft Learn says generalize disables
it). The
customization spec therefore sets `autoLogon` (once) for client clones. Microsoft Learn,
*Enable and Disable the Built-in Administrator Account*: AutoLogon as Administrator "will
enable the built-in Administrator account". Its first-logon commands (GuiRunOnce) then:
- enable the account again (`net user Administrator /active:yes`);
- set `AutoLogonCount` to 0, Microsoft's workaround for the LogonCount +1 issue (*LogonCount*,
  unattend reference);
- delete any plaintext `DefaultPassword` under `Winlogon` (Winlogon is expected to clear it
  once the count is 0, not verified; this step cannot fail, so the logoff always runs);
- log the session off.

To check on a new clone:
- `ValidateCredentialsInGuest` with the range Administrator password succeeds;
- no user is signed in on the console afterwards;
- `reg query "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon"` shows no
  `DefaultPassword` and `AutoAdminLogon` 0 after the next reboot;
- a later interactive Administrator logon is not logged off.

### 7.5 The domain after the promotion, and the range's clocks (#621)

After the forest-root DC ends `ad-ds: ok`, and before any member joins, the worker finishes
the domain as the DC's Administrator (`worker/provisioners/vsphere_domain_setup.py`; outcome
in `vms[].domain_setup`):
- every other account the template declares on the DC becomes a domain user (`role: user`:
  Domain Users only; `role: admin`: also Domain Admins). Each password goes into
  `C:\TrueNorth\deploy` by guest file transfer, is read and deleted by the script, and is
  proven with `ValidateCredentials`. Only a proven user is marked set on the Credentials panel.
  A Student's console for such a `role: user` account is on the domain's joined Windows client
  workstations, not on the DC or member servers
  (`app/classes/consoles.py` `account_machines`). After a lab reset the new password is
  proven the same way in the guest, since Domain Users may not log on to a DC;
- the DC is the domain's reliable time source (`w32tm /config /reliable:yes`,
  `LocalClockDispersion` 0, or systemd-timesyncd and ntpd refuse it for its root distance),
  and VMware Tools' periodic time sync is turned on for the DC only;
- DNS query logging (`%SystemRoot%\System32\dns\dns.log`) and the DNS Server Analytical log;
- when the DC's gateway is the range's pfSense firewall (else `dns_forwarder: skipped`), names outside the domain are
  forwarded to it, with root hints off;
- last, account lockout for Students only (ADR 0022 §6): every Student-visible `role: user`
  domain user is put in the group `TrueNorth Students`, and a fine-grained password policy
  (`TrueNorth Students lockout`: 5 attempts, 15 minutes) applies to that group. The Default
  Domain Policy keeps threshold 0, so the domain and local Administrators TrueNorth manages the
  VMs with never lock. The group may read the policy object. A course step that reads
  `Get-ADDefaultDomainPasswordPolicy` sees 0: it must read the Student's resultant policy
  (`Get-ADUserResultantPasswordPolicy student`, or the policy object over LDAP from jump-box).

Windows reads the hardware clock as UTC (`RealTimeIsUniversal`): the DC from the reboot after
its role install, a member from a reboot before its domain join when its clock is more than
120 s off its ESXi host's (the flag only takes effect at boot), so it joins in step with the DC.
vSphere keeps a VM's clock in UTC, and a range in Eastern was 5 h ahead in UTC before this.
Members follow the domain hierarchy. A node with `time_source: true` (one static address)
is the range's clock: Ubuntu and Debian VMs (cloud-init, systemd-timesyncd) and the pfSense
firewall (ntpd) sync to it; small-enterprise marks dc-01.

The pfSense firewall answers DNS outside its system domain with NXDOMAIN (`local-zone: "."
static`), blocks its own DNS to the internet without logging it, and logs the template's pass
rules.

To check on a new small-enterprise range:
- `vms[].domain_setup.status` is `ok` and `student`, `student2` are on the Credentials panel;
  `RANGE\student` signs in on ws-01;
- lockout: on dc-01 `Get-ADUserResultantPasswordPolicy student` shows `LockoutThreshold 5`,
  `Get-ADDefaultDomainPasswordPolicy` still 0, and `net accounts` on ws-01 shows threshold 0
  (Never); signed in as `student`, the same resultant-policy read works (the group's read
  right); 5 wrong passwords lock `student2`; guest operations as Administrator still work after
  5 wrong SMB logons to ws-01 as Administrator;
- a Student's console list shows ws-01..ws-03 (not dc-01) once `student` is applied;
- `w32tm /query /source` on dc-01 shows `Local CMOS Clock` and `w32tm /query /status` stratum 1,
  leap indicator 0; on ws-01 the source is dc-01; `Get-Date` on both matches UTC (no 5 h);
- on jump-box, `timedatectl timesync-status` shows dc-01 as server (systemd-timesyncd
  refuses an unsynchronised server, so this proves the DC announces itself);
- `Get-DnsServerDiagnostics` shows `Queries True`; the Analytical log is enabled;
- on fw-01, `filter.log` holds pass lines for `user-to-srv-ad`, `dig example.com @10.0.1.1`
  from jump-box answers NXDOMAIN at once, and `filter.log` grows far slower than the ~2.9 M lines in 19 h of 2026-12-01;
- on jump-box as analyst: `journalctl -u ssh`, `tail /var/log/auth.log`, `tshark -c 1`,
  `tcpdump -c 1`, `ldapsearch`, `smbclient -L`, `pyflakes3 --version`, `sshd -T` (needs root;
  `cat /etc/ssh/sshd_config.d/*.conf` works).

---

## 8. Capacity — what fits

The range hosts are esx02–04: 24 physical cores, 48 threads, about 1.5 TB of RAM and
about 4.9 TB of thin-provisioned storage. **CPU is the bottleneck, not RAM.** How many
ranges fit depends entirely on how far you overcommit vCPUs. Range sizes are the shipped
`content/ranges/*/template.yaml` as of 2026-11-30 (isolation probe VMs included); ranges are sized for realism and quotas
govern capacity, so these are not targets. The management VMs (TN-MGMT01 and the others)
use about 34 of the vCPUs below. Recompute after any template change with
`.venv/bin/python scripts/range-capacity.py` (add `--vcpu-per-thread 2` for the
4-per-core column).

| Range | vCPU | RAM | Fits at 4 vCPU/core (96 vCPU, ~62 after mgmt VMs; discovery's conservative figure) | Fits at 4 vCPU/thread (192 vCPU, 158 after mgmt VMs; the provisioner default `VSPHERE_MAX_VCPU_PER_THREAD=4`) |
|---|---:|---:|---|---|
| medium-enterprise | 24 | 48 GB | 2 | 6 |
| cloud-security | 57 | 131 GB | 1 | 2 |
| soc-training | 73 | 161 GB | 0 | 2 |
| red-team | 72 | 154 GB | 0 | 2 |
| red-vs-blue | 88 | 168 GB | 0 | 1 |
| large-enterprise | 149 | 382 GB | 0 | 1 (disk: 7.4 TB provisioned; only fits thin) |

Counts are per range type on an otherwise empty lab; mixed ranges share the same 158 vCPU
(for example one red-team + one cloud-security = 127). The provisioner
places per host (64 vCPU each at 4/thread, less the management VMs on that host), so a
range larger than one host's headroom is split across hosts.

Exercise VMs mostly sit idle, so 4 vCPU per thread (8 per hyper-threaded core) is workable for training.
Watch CPU ready time in vCenter: above about 10%, students will feel it. To run more or
larger ranges, the next step is linked clones (not built yet).

### Where a build's time goes

A vSphere build records wall-clock seconds per phase. A build that leaves at least one VM
stores them with the range
(`timings` in the range's provisioner output, staff only): for the range (`prepare`, `vms`,
`mirrors`, `roles`, `software_and_products`, `securityonion`, `verify_accounts`,
`template_login_check`) and for each VM (`queued`, `create`, `customize`, `power_on`,
`guest_network`, `sysprep`). Phases overlap, since VMs are built side by side, so they do not
sum to `total_seconds`. The worker also logs one line per build:
`vSphere range <id> build took 1840s; longest phases: roles 1290s, vms 410s, ...`.
That line is all that is left of a build that failed with nothing built: its output is not
stored.

Two phases time only the start of the work, not the work: `securityonion` (so-setup is
started and then runs in the guest for 20 to 60 minutes) and, for Exchange, SharePoint and
MECM, `software_and_products` (a setup still running when the build's time budget ends is
handed to the reconcile task). A range with those products is ready later than
`total_seconds` says.

Measured on 2026-11-30 on this site's hardware (3 range hosts, local datastores):

| Range | Build | Of which |
|---|---|---|
| 5 VMs, Linux only | about 5 min | |
| small-enterprise and medium-enterprise (with an AD forest) | about 51 min each | about 31 min in the AD role |
| Teardown of a range | about 30 s | |

Read these before changing how ranges are built: they say whether the minutes go to cloning
(which linked clones would remove) or to Sysprep and the role installs (which they would not).

---

## 9. Stop conditions

Stop and ask the human if any of these happen:
- discovery disagrees with §1
- a range VM gets an address on 10.30.30.0/24 or 192.168.1.0/24
- anything targets esx01 for a change
- any privilege is granted above datacenter level
