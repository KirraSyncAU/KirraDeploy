# KirraDeploy server — LXC design (Phase 2, ready to build)

Concept, idea and project management — Rasel Mahmud, KirraSync AU.

| Item | Value |
|---|---|
| Container | LXC unprivileged, onboot, 2 cores / 4 GB / 32 GB rootfs |
| Image library | Bind-mount NAS share or ZFS/Btrfs dataset (snapshots, scrub, quotas) |
| Network | LAN/VLAN only, fixed IP, **proxyDHCP** (PXE answers only — UniFi DHCP untouched) or UniFi DHCP options 66/67 |
| TFTP | iPXE boot file only: BIOS + UEFI + Secure Boot shim |
| HTTPS | Portal + image transfer, own CA + fingerprint, MFA TOTP/passkey, KirraNAS SSO |
| Backup | PBS daily + KirraBackup image-library job |

## Services (Phase 2)
1. `kirradeploy-portal` — HTTPS GUI: hosts (pending approval), groups, image
   library (version/SHA-256/notes), tasks capture/deploy/wipe/memtest, audit.
2. `dnsmasq --enable-tftp --dhcp-proxy` style proxyDHCP+TFTP, or KirraDeploy
   built-in equivalent; TFTP serves only signed iPXE, never secrets/images.
3. Image transfer HTTPS unicast with resume + checksum; Phase 3 multicast
   udp-sender PIN sessions + torrent option, WoL, scheduling, snapins.

## Host flow
PXE boot → KirraRescue Live wizard → auto-register (MAC/serial/model) →
**pending approval** in portal → admin approves + assigns image →
deploy task → wizard dry-run + typed ERASE (or zero-touch for approved MAC) →
restore/expand/boot-repair/drivers → verify → PDF audit report.

## Security (Essential Eight)
PXE unauthenticated by nature: pending approval, PIN sessions, signed boot,
authenticated HTTPS tasks/images, no secrets in TFTP/unattend, MFA/passkey,
least privilege, audit every deploy/wipe, patch reporting, tested restore.

## Install routes
KirraRescue Live menu ("Install KirraDeploy server") · KirraNAS app store ·
standalone LXC/VM/Docker/native. Same GUI everywhere.
