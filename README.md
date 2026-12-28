# KirraDeploy — Capture once. Deploy anywhere.

![KirraDeploy rescue wizard](docs/screenshot-kirradeploy-wizard.png)
![KirraDeploy server](docs/screenshot-kirradeploy-server.png)

OS deployment for the **KirraDisk Suite** (approved by Rasel Mahmud,
27 Dec 2026): **KirraDeploy** server + **KirraDisk** disk/partition/pool
manager + **KirraRescue Live** USB/ISO/PXE client.

## Phase 1 (this build) — rescue wizard universal restore
Boot KirraRescue Live → wizard finds image on **USB / SMB / NFS / local /
server** → plain-English preview → visual target disk → dry-run plan +
typed `ERASE /dev/<disk>` → restore + expand + boot repair + drivers →
verify + PDF report.

**Universal restore (unique):** DiskGenius `.img/.pmf`, raw/dd, VHD/VHDX,
VMDK/OVA/OVF, qcow2, VDI, WIM/ESD, Clonezilla + FOG folders, ISO unattended.
Acronis `.tib` honest limit: proprietary, convert first.

Engine `kirradeploy.py` (stdlib, plan generators + discovery, **no disk
writes** — job runner executes only after typed confirmation), tests
`tests/test_deploy.py` pass.

## Server (Phase 2 design, LXC-ready)
[server/README-LXC.md](server/README-LXC.md) — proxyDHCP (UniFi DHCP
untouched), TFTP signed iPXE only, HTTPS image library on ZFS/Btrfs/NAS,
pending-approval hosts, MFA/passkey, KirraNAS SSO, PBS backup.
Install via KirraRescue menu / KirraNAS app store / LXC / VM / Docker.

## Docs
- [docs/HOW-TO.md](docs/HOW-TO.md) — step-by-step wizard + SOP
- Research/design: `kirradisk-next/docs/OS-DEPLOYMENT.md`
  (FOG/Clonezilla/MDT/WDS — MDT retired, WDS deprecated)

## Security — Essential Eight (all Kirra apps)
HTTPS own CA, MFA TOTP/passkey, KirraNAS SSO, pending-approval PXE hosts,
PIN sessions, no secrets in TFTP/unattend, signed boot, least privilege,
audit every capture/deploy/wipe, patch + tested backup.

Credit: Concept, idea and project management — Rasel Mahmud.
Developers: Ashi and Arizrah, KirraSync AU team. MIT.

## ⭐ Agent Actions (planned)
Following KirraWatch: visible Agent Actions log in the portal menu reporting
every agent task — image capture, deploy, wipe, verify — in plain English
with expandable technical detail. Agents auto-create Cases and auto-close
only when checksum-verified, with an Action Needed list. Planned, not yet built.

## Standards
Floating bottom menu dock (☰ Menu, ↑ Top, ⚠ Action Needed count in dock +
menu top, logo click to top), live demo before install (sample data, DEMO
banner), email/webhook notifications, case-insensitive usernames.
Honest status: Phase 1 plan-only, no disk writes in this build.
