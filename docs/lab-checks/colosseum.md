# Acceptance checklist — range template `colosseum`

Derived from source only (no live range yet). Written 2026-11-30 from the owner's network diagram
"COLOSSEUM" (last updated 07 Jan 2025) and `content/ranges/colosseum/template.yaml`.

Labels: **OBSERVED** = read at the cited location. **INFERRED** = reasoned from what was read.
**UNKNOWN** = not derivable from source; do not guess it on site.

No course uses this template yet (no `lab_range.template: colosseum` in `content/courses/`).

---

## 1. Nodes

31 nodes, `vm_count: 31` (enforced by `tests/contracts/test_template_vm_count.py`).
`needs-image` = the tool has no golden image; the host boots a base image with the tool only as a
`services:` label until it is installed (per course, or after an image build).

| id | diagram name | OS | VLAN | IP | needs-image |
|---|---|---|---|---|---|
| rtr01 | core router (to CSTEU core, uplink 3198) | vyos | transit (+ greyspace) | 10.0.0.1 | |
| fw01 | FIREWALL (vMX in the diagram) | pfsense | transit (+ dmz, soc, domain, greyspace) | 10.0.0.2 | |
| ace | ACE — fake internet / traffic generation | greyspace-host | greyspace | 22.0.0.10 | |
| uas | User Agent Server | usersim | greyspace | 22.0.0.12 | |
| mail | Mail Server | ubuntu-2404 | greyspace | 22.0.0.14 | |
| rainloop | RainLoop | ubuntu-2404 | greyspace | 22.0.0.16 | yes |
| twitter | Twitter.com | ubuntu-2404 | greyspace | 22.0.0.17 | yes |
| opencti | OpenCTI | ubuntu-2404 | greyspace | 22.0.0.30 | yes |
| misp | MISP | ubuntu-2404 | greyspace | 22.0.0.31 | yes |
| caldera | Caldera (red) | ubuntu-2404 | greyspace | 22.0.0.35 | yes |
| teamserver | Team Server (red, DHCP in the diagram) | kali-2024 | greyspace | 22.0.0.50 | |
| kali | Kali (red, DHCP in the diagram) | kali-2024 | greyspace | 22.0.0.51 | |
| cms | CMS Web Server | ubuntu-2404 | dmz | 172.16.0.10 | yes |
| siem | SIEM (+ monitor NICs on both TAPs) | ubuntu-2404 | soc | 192.168.1.10 | yes |
| carbonblack | Carbon Black | ubuntu-2404 | soc | 192.168.1.11 | yes |
| velociraptor | Velociraptor | ubuntu-2404 | soc | 192.168.1.12 | yes |
| iris | IRIS-DFIR | ubuntu-2404 | soc | 192.168.1.13 | yes |
| arkime | Arkime (+ monitor NICs on both TAPs) | ubuntu-2404 | soc | 192.168.1.14 | yes |
| assemblyline | Assembly Line | ubuntu-2404 | soc | 192.168.1.15 | yes |
| analyst01 | Analyst-01 | windows-11 | soc | 192.168.1.101 | |
| dc | DC (corp.ca) | windows-server-2022 | domain | 10.10.0.10 | |
| exchange | EXCHANGE | windows-server-2022 (exchange_2019) | domain | 10.10.0.12 | |
| file | FILE | windows-server-2022 | domain | 10.10.0.14 | |
| wkstn-01 | WKSTN-01 Rick Sanchez | windows-11 | domain | 10.10.0.101 | |
| wkstn-02 | WKSTN-02 Natalie Simpson | windows-11 | domain | 10.10.0.102 | |
| wkstn-03 | WKSTN-03 Joseph Marshall | windows-11 | domain | 10.10.0.103 | |
| wkstn-04 | WKSTN-04 Cameron Hamilton | windows-11 | domain | 10.10.0.104 | |
| ansible | ANSIBLE (management) | ubuntu-2404 | domain | 10.10.0.199 | |
| plc | PLC | ubuntu-2404 (openplc) | domain | 10.10.0.201 | |
| hmi | HMI | windows-10-ltsc | domain | 10.10.0.220 | |
| historian | HISTORIAN | windows-server-2019 | domain | 10.10.0.225 | |

## 2. Networks and addressing

| VLAN | name | CIDR | diagram |
|---|---|---|---|
| 220 | greyspace | 22.0.0.0/16 | segment 0, GREYSPACE |
| 221 | transit | 10.0.0.0/24 | segment 1, CORP.CA (router eth2 .1, firewall vmx1 .2) |
| 222 | dmz | 172.16.0.0/24 | segment 2, firewall vmx2 |
| 223 | soc | 192.168.1.0/24 | segment 3, firewall vmx3 |
| 224 | domain | 10.10.0.0/24 | segment 4, firewall vmx0 |
| 225 | span_dmz | 10.250.225.0/24 | DMZ TAP; `isolated: true`, no addresses |
| 226 | span_domain | 10.250.226.0/24 | DOMAIN TAP; `isolated: true`, no addresses |

- **Issue #235 stopgap.** The worker cannot chain appliances yet. Until it can, `fw01` is `edge: true`:
  it takes the WAN uplink and holds every zone's gateway, greyspace's **22.0.0.1** included. `rtr01` holds
  10.0.0.1 on transit and **22.0.0.2** on greyspace (22.0.0.1 in the diagram) and sits beside the traffic
  path. When #235 lands: `rtr01` becomes the edge with 22.0.0.1, and `fw01` drops its greyspace leg.
- **TAPs**: mirror rules `dmz-tap` (dmz → span_dmz) and `domain-tap` (domain → span_domain); `siem` and
  `arkime` each have a `monitor: true` NIC on both span networks.
- **Firewall rules**: greyspace → dmz 80/443; greyspace → domain 25/443, else deny; domain → greyspace
  25/53/80/443; dmz → greyspace 53/80/443; dmz → domain deny; soc → all; all → soc logs
  (514/5044/9200/8000/8001).
- 22.0.0.0/16 is public address space, used here only inside the range, as the diagram draws it. It
  does not overlap the reserved site networks (10.30.30–32.0/24).

## 3. Accounts

All `generate: true`, no passwords in the repo (ADR 0012 §12 / ADR 0013 §3). Student-visible: `analyst` on
`analyst01`, `siem`, `velociraptor`, `iris` and `arkime`. Everything else is staff-only.
The four named domain users (Rick Sanchez, Natalie Simpson, Joseph Marshall, Cameron Hamilton) appear as
`user_profile` on their workstations. Whether a `user_profile` provisions a domain login: UNKNOWN.

## 4. On-site checks

1. Load the template (`scripts/load_content.py`) and confirm it lists as **Colosseum**.
2. Build it on vCenter. Confirm 31 VMs, fw01 with 5 NICs + uplink, rtr01 with 2, siem and arkime with 3.
3. From `wkstn-01`, reach `dc` (domain logon) and `22.0.0.10` (ACE) over 80/443.
4. From `kali`, confirm `10.10.0.0/24` is unreachable except mail (25/443 to `exchange`).
5. On `arkime`, capture on the two monitor NICs and see DMZ and DOMAIN traffic.
6. Install the `needs-image` tools, or plan their images (UNKNOWN: who installs them, and when).
7. Never commit `docs/Coloseum/Credentials_*.pdf` (see `docs/hardening/s0-baseline-2026-10-04.md`).
