# KirraDeploy How-to + SOP

![Wizard](screenshot-kirradeploy-wizard.png)
![Server](screenshot-kirradeploy-server.png)

## Deploy one PC from USB/share (Phase 1)
1. Boot **KirraRescue Live** USB (UEFI, Secure Boot shim) → **KirraDeploy wizard**.
2. **Find image:** plug USB, or connect SMB/NFS share, or type server IP.
   Wizard lists `.img .vhdx .vmdk .qcow2 .vdi .wim .esd .ova` + partclone image folders.
3. **Preview:** check OS, virtual size fits target, partitions, SHA-256 OK. **?** help per topic.
4. **Target disk:** visual bar, model/serial/size. Rescue USB + pool members protected.
5. **Confirm:** read dry-run plan, type `ERASE /dev/<disk>` exactly.
6. **Restore:** progress + ETA; expand to fill disk; EFI/GRUB/BCD boot repair; drivers injected.
7. **Verify:** boot files checked, PDF report saved, remove USB, reboot, first-boot check.

## Capture a golden image
1. Windows: Sysprep/generalise. Linux: cloud-init clean (machine-id, SSH keys).
2. Wizard **Capture** → source disk → destination server/share/USB → name/version/notes.
3. Used-blocks only + zstd + SHA-256 manifest. Test-boot in VM before marking deployable.

## SOP
- **Before:** backup target user data (KirraBackup), confirm image version approved, disk health SMART OK.
- **During:** one operator, typed confirmation, never deploy to pool/rescue disk, LAN/VLAN only.
- **After:** verify boot + hostname + patch status in KirraWatch, file PDF audit, update asset record.
- **Classroom (Phase 3):** multicast PIN session, pending-approval hosts, progress wall, slow-host split.

## Honest limits
Proprietary `.tib` convert-first · snapshot files merge-first · BitLocker needs
your key (no bypass) · bad sectors: ddrescue image first, replace disk.
