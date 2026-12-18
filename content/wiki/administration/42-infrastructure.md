---
title: Infrastructure
tags: administration,infrastructure,hypervisor,hosts,golden-images
---

# Infrastructure

**Admin → Infrastructure** shows the hypervisors TrueNorth builds ranges on, the hosts found through them, the golden images and the storage and network inventory.

## Who sees what

| Role | What they get |
|---|---|
| Range Ops, Admin | The whole screen, including connections: add, edit, test, discover, set primary, delete |
| Instructor | The page opens, but the connection list and the virtual machine list need the right to change infrastructure, so they can read only the summary, host and discovery-age figures the API gives at read level |

The API decides this, not the screen: every connection route needs the infrastructure write right (Range Ops and Admin).

## The tabs

| Tab | What it shows |
|---|---|
| **Overview** | **Cluster load** (CPU, memory, storage and how many hosts are reporting), one tile per host, and totals for connections, nodes, vCPUs, RAM, disk and VMs |
| **Compute** | **Hypervisor Connections** and the **Compute Nodes** found through them |
| **Virtual machines** | The VMs of one connection, grouped by their TrueNorth tags: **Golden templates**, **Host copies**, **Range VMs**, **Other** |
| **Golden images** | The image library and its builds (below) |
| **Storage** | Storage appliances you register: vendor, model, protocol, raw and usable capacity |
| **Network** | Network devices you register: vendor, model, role, port count, firmware |

The Storage and Network tabs are an inventory that people keep by hand; TrueNorth does not discover them.

## Freshness

The header says **Updated** with the age of the oldest successful discovery among the active connections, and how many connections are **failing**. The API rediscovers the hypervisors on a schedule (`INFRA_DISCOVERY_SECONDS`, five minutes by default; `0` turns it off, and the figures then change only on **Refresh now**). The open page re-reads what is stored every minute while the tab is visible; that never contacts a hypervisor. **Refresh now** rediscovers every connection immediately. A failing connection shows an error icon in the **Updated** column with the last error.

## Hypervisor connections

The **Type** list offers VMware vSphere (vCenter), Proxmox VE and Microsoft Hyper-V; the API describes Proxmox and Hyper-V as legacy beside vSphere.

1. **Compute → Add Connection**.
2. Fill in **Name**, **Type**, **Host**, **Port** (the default follows the type), **Username** and **Password / Token**. For vSphere, **Datacenter (optional)** may be left blank to use the platform default.
3. **Verify TLS certificate** is on by default. Turn it off for a vCenter using its own (VMCA) certificate.
4. **Save**, then **Test** (the network-check icon) to check it, and **Discover Nodes** (the search icon) to fill in hosts and VMs.

Edit a connection with its pencil; leaving the password blank keeps the saved one. A connection of a type that needs a password must carry its own; the platform never falls back to another one. Get the account from whoever runs the hypervisor, and never write it in a wiki page or ticket.

| Button | Effect |
|---|---|
| **Test** | Checks the connection and reports the result |
| **Discover Nodes** | Rediscovers that connection now. A second discovery while one runs is answered "already running" and its result shows shortly |
| **Set Primary** | Makes it the tenant's preferred connection of its type (the star). Refused (409) if that would move ranges that did not record their own connection |
| **Delete** | Removes the connection with the hosts and pools found through it. Refused (409) while ranges that are not yet destroyed are on it |

Connections belong to your organisation: other organisations' connections are not found.

## Golden images

The tab lists each image with its **Status** (built, building, planned, failed or disabled), **Promoted build**, checksum and **Needs promotion** where an enabled, built image has no promoted build. Filters: **Status**, **Promoted**, **Sort by** (**Needs action first**, **Name**, **Status**); the default puts images waiting for promotion first.

Ranges clone only an image's **promoted** build, on every host it is placed on. A build the template kit registered is not used until it is promoted. **Builds** opens an image: each build with checksum, ISO checksum, host copies, hosts with no copy (placement skips them), who registered it and who promoted it, plus the audit trail.

**Promote** appears only for the platform administrator; the screen says "Only the platform administrator can promote a build" to anyone else. It asks for confirmation and states what it replaces. A build that cannot be promoted shows the reason on its row. For the procedure see [Golden images](wiki:administration/golden-images).

## What Range Ops can do

Everything on this page except promoting a build, plus provisioning and range work elsewhere. For ranges in operation see [Templates and ranges in operation](wiki:administration/templates-and-ranges-in-operation), and for host load against bookings see [Capacity and maintenance](wiki:administration/capacity-and-maintenance).
