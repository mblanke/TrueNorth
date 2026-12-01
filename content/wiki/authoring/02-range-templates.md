---
title: Range templates and ranges
parent: overview
tags: range,template,accounts
---

# Range templates and ranges

A **range template** is a YAML file that says what a range is made of. A **range** is one build of it. Templates live in **Authoring Studio → Content**; ranges in **Authoring Studio → Ranges**.

## What a template contains

Eight templates ship in `content/ranges/`: small, medium and large enterprise, cloud security, red team, red versus blue, SOC training and a small office with a Greyspace internet. The only key the schema requires is `name`; shipped templates use these:

| Key | What it holds |
|---|---|
| `id`, `name`, `version`, `description`, `difficulty` | Identity and a short description. |
| `vm_count` | The number of VMs the nodes build (some templates omit it). |
| `network` | `vlans` (id, name, CIDR, description) and `firewall_rules` (name, source, destination, ports, action, note). |
| `nodes` | One entry per machine: `id`, `name`, `role`, `os`, `vlan`, `ip`, `specs` (cores, memory, disk), `services`, optional `tags` and `interfaces`. |
| `policies` | For example `egress: restricted`. |
| `accounts` | The logins TrueNorth sets at deploy (below). |
| `greyspace` | An optional simulated internet. See [Greyspace and noise](wiki:authoring/greyspace-and-noise). |

A machine, from the small-enterprise template (address omitted here):

```yaml
nodes:
  - id: dc-01
    name: Domain Controller
    role: domain_controller
    os: windows-server-2022
    vlan: srv
    specs: { cores: 2, memory_mb: 4096, disk_gb: 60 }
    services: [active_directory, dns]
```

The `os` value names a golden template in the catalogue. See [Golden templates](wiki:authoring/golden-templates).

## The accounts block

`accounts:` lists the logins TrueNorth sets on the range's machines at deploy. Each entry has:

| Field | Meaning |
|---|---|
| `machine` | A node `id` or `name` of this template. |
| `username` | Letters, digits and `. _ @ - \`; once per machine, ignoring case. |
| `generate: true` | TrueNorth creates a unique password for this range. Set exactly one of `generate` and a typed-in password. |
| `role` | `admin` or `user` (default `user`). |
| `student_visible` | Required. `true` hands the login to Students taking part in the range. |
| `notes` | Optional text, up to 500 characters. |
| `scenario: true` | For a typed-in password that is part of an exercise. Only these accounts may carry a typed-in password. |

From the small-enterprise template:

```yaml
accounts:
  - { machine: dc-01, username: Administrator, generate: true, role: admin, student_visible: false }
  - { machine: jump-box, username: analyst, generate: true, role: user, student_visible: true,
      notes: "The way in: SSH on the jump host" }
```

Rules (ADR 0013):

- Every password is generated per range, except a scenario account's typed-in value, which is kept as authored and not rotated.
- A scenario account is never a staff login: not `role: admin`, not the built-in Windows Administrator, the Linux build user (named by `TN_TEMPLATE_LINUX_USER`), Security Onion's login (named by `VSPHERE_SO_INSTALL_USER`), or a router or firewall appliance's admin login.
- A built-in login you do not declare still gets a generated entry, so no machine keeps its image's build password. Student-visible accounts get new passwords on every reset or rebuild; staff accounts stay stable until an administrator rotates them.
- A typed-in value is stored sealed, never as typed. Readers without `range:credentials_read` see it masked.
- A typed-in value for a Windows machine must meet Windows complexity.

Staff read a range's logins on its **Machine accounts** panel; every reveal is audited. Where to find them: [Range credentials](wiki:administration/range-credentials).

## What the API checks

**Saving** a template (Content → **New Template** / **Edit**) is refused when:

- the YAML cannot be read safely (aliases, or too large);
- it has a `credentials` key;
- a node sets `port_group` (the platform assigns lab networks);
- a subnet overlaps a reserved site network (`tn_range_reserved_cidrs`);
- `accounts` has an error: unknown machine, repeated username, a typed-in password without `scenario: true`, and so on.

The **Validate** button adds the full schema check and the Windows Server role rules (two product images on one VM, conflicting roles). Validate before you save; a template can save without passing the schema check. Content cards also show **Validated**, **Public** or **Private**, and a **Proven** chip.

Editing a template regenerates the accounts of ranges that are not yet built.

## Building a range

1. **Ranges → New Range**: give a name and a template, then **Create**. The range is `created`.
2. **Provision** (rocket icon). The range moves through `provisioning` to `ready`. It is asynchronous: 202 means accepted, not done.
3. **Stop** powers the machines off (`stopped`); **Start** powers them on (`running`).
4. **Destroy** tears it down (`destroying`, then `destroyed`). It is offered from ready, running, stopped, failed, stopping and starting.

Provision and normal destroy are refused inside a maintenance window. Only an administrator's **Emergency teardown** works inside one; it needs a reason, which is audited.

Other row icons: **Open in Designer**, **Background noise**, **Rename** (created or stopped), and a description and documents panel.

## The range page

Click a range's name for its page:

- **Topology**, with **Open 3D** and **Open in designer**.
- **Operations**: what was asked, and how it ended. **Abandon** gives up on an operation that will not finish.
- **Worker lease and recovery**. An administrator can force-release a lease when the screen says it is safe.
- **Network reservations**: the VLANs and addresses the range holds.
- **Certification** and drift: see [Range certification](wiki:authoring/range-certification).
- **Machine accounts**.
- **Snapshots**: **Take snapshot** (ready, running or stopped ranges), **Restore**, **Delete**. Restore is refused inside a maintenance window.

I found no range-level "reset" button. Use snapshots, or the **Reset lab** action on a Student's lab in the Ops Center.

## Range Designer

**Ranges → Open Designer** opens a canvas. Start from a saved range, a template, or blank. **Save** keeps the drawing; **Save topology** makes it the topology the range provisions, and is refused once the range has VMs. A template that is shared or used by another range is copied, never changed. **Export YAML**, **Import YAML** and **Import Nmap** are also there.
