#!/usr/bin/env python3
"""KirraDeploy Phase 1 — rescue wizard universal restore engine.

Plan generators + image discovery only. NO disk writes in this module:
every restore is a reviewed dry-run plan with typed ERASE confirmation,
executed later by the KirraRescue Live job runner. Stdlib only.
Concept, idea and project management — Rasel Mahmud, KirraSync AU. MIT.
"""
import os, re, hashlib, json

# --- Universal image formats ---------------------------------------------
# ext -> (kind, engine, plain-English note)
FORMATS = {
 ".img":  ("raw",       "ddrescue/dd", "DiskGenius / raw disk image"),
 ".pmf":  ("raw",       "ddrescue/dd", "DiskGenius partition image (verify header)"),
 ".dd":   ("raw",       "ddrescue/dd", "Raw disk copy"),
 ".raw":  ("raw",       "ddrescue/dd", "Raw disk image"),
 ".vhd":  ("vhd",       "qemu-img",    "Hyper-V virtual disk"),
 ".vhdx": ("vhdx",      "qemu-img",    "Hyper-V virtual disk (new)"),
 ".vmdk": ("vmdk",      "qemu-img",    "VMware virtual disk"),
 ".ova":  ("ova",       "tar+qemu-img","VMware appliance (tar + VMDK)"),
 ".ovf":  ("ovf",       "qemu-img",    "VMware descriptor + VMDK"),
 ".qcow2":("qcow2",     "qemu-img",    "QEMU/Proxmox virtual disk"),
 ".vdi":  ("vdi",       "qemu-img",    "VirtualBox virtual disk"),
 ".wim":  ("wim",       "wimlib/DISM", "Windows install image"),
 ".esd":  ("wim",       "wimlib/DISM", "Windows install image (compressed)"),
 ".iso":  ("iso",       "installer",   "Install media (unattended answer file)"),
 ".tib":  ("proprietary","convert-first","Acronis — proprietary, convert first (honest limit)"),
}
IMAGE_EXTS = tuple(FORMATS)
DEV_RE = re.compile(r"^/dev/(sd[a-z]|nvme\d+n\d+|vd[a-z]|mmcblk\d+)$")

def detect_format(path):
    """Return format info for a file or Clonezilla/FOG folder, else None."""
    if os.path.isdir(path):
        names = os.listdir(path)
        if any(n.endswith(("-ptcl-img.gz","-ptcl-img.zst","-ptcl-img")) or
               n in ("parts","disk","blkdev.list") for n in names):
            return {"kind":"clonezilla","engine":"partclone",
                    "note":"Clonezilla image folder"}
        if any(n.endswith(".img") for n in names) and \
           any(n in ("d1.partitions","d1.fixed_size_partitions") for n in names):
            return {"kind":"fog","engine":"partclone","note":"FOG image folder"}
        return None
    ext = os.path.splitext(path)[1].lower()
    if ext in FORMATS:
        kind, engine, note = FORMATS[ext]
        return {"kind":kind,"engine":engine,"note":note}
    return None

def scan_images(roots, max_depth=3):
    """Wizard step 2: browse USB / SMB / NFS / local for deployable images."""
    found = []
    for root in roots:
        if not os.path.exists(root):
            found.append({"path":root,"error":"not mounted / not found"}); continue
        for dirpath, dirs, files in os.walk(root):
            depth = dirpath[len(root):].count(os.sep)
            if depth > max_depth: dirs[:] = []; continue
            fmt = detect_format(dirpath) if dirpath != root else None
            if fmt and fmt["kind"] in ("clonezilla","fog"):
                found.append({"path":dirpath, **fmt,
                              "size_gb": round(dir_size(dirpath)/1e9,2)})
                dirs[:] = []; continue
            for f in files:
                p = os.path.join(dirpath, f)
                fmt = detect_format(p)
                if fmt:
                    found.append({"path":p, **fmt,
                                  "size_gb": round(os.path.getsize(p)/1e9,2)})
    return sorted(found, key=lambda x: x.get("path",""))

def dir_size(path):
    total = 0
    for dp, _, fs in os.walk(path):
        for f in fs:
            try: total += os.path.getsize(os.path.join(dp,f))
            except OSError: pass
    return total

def sha256_file(path, chunk=1<<20):
    h = hashlib.sha256()
    with open(path,"rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b: break
            h.update(b)
    return h.hexdigest()

def image_preview(path):
    """Wizard step 3: plain-English preview before any target is chosen."""
    fmt = detect_format(path)
    if not fmt: raise ValueError(f"Unknown image type: {path}")
    size = dir_size(path) if os.path.isdir(path) else os.path.getsize(path)
    return {"path":path, **fmt, "size_gb":round(size/1e9,2),
            "deployable": fmt["kind"] != "proprietary",
            "warning": ("Convert to VHDX/raw with the original tool first."
                        if fmt["kind"]=="proprietary" else
                        "Snapshot/checkpoint file? Merge snapshots first."
                        if re.search(r"-\d{6}\.vmdk$|checkpoint", path, re.I)
                        else None),
            "checksum_step":"SHA-256 verified before restore starts"}

def restore_plan(image, target, target_gb, image_virtual_gb=None,
                 expand=True, boot_repair=True, hostname=None):
    """Wizard steps 4-6: dry-run universal restore plan. No writes here."""
    if not DEV_RE.match(target or ""):
        raise ValueError(f"Target must be a whole disk like /dev/sda, got {target!r}")
    prev = image_preview(image) if os.path.exists(image) else None
    kind = prev["kind"] if prev else detect_format(image) and detect_format(image)["kind"]
    if not kind: raise ValueError(f"Unknown image type: {image}")
    if kind == "proprietary":
        raise ValueError("Acronis .tib is proprietary — convert to VHDX/raw first.")
    if image_virtual_gb and image_virtual_gb > target_gb:
        raise ValueError(f"Image needs {image_virtual_gb} GB, target is {target_gb} GB. "
                         "Shrink-to-fit only works if used data fits — capture again smaller.")
    steps = [
      {"step":"verify-image","plain":"Check image checksum (SHA-256) — stop if damaged"},
      {"step":"guard-target","plain":"Confirm target is not the rescue USB, not a pool member, "
                                      "show model/serial/size"},
      {"step":"confirm","plain":f"Typed confirmation: ERASE {target}"},
    ]
    if kind == "raw":
        steps.append({"step":"restore","cmd":["ddrescue","-f",image,target],
                      "plain":"Copy raw/DiskGenius image to disk (bad-sector safe)"})
    elif kind in ("vhd","vhdx","vmdk","qcow2","vdi"):
        steps.append({"step":"restore",
                      "cmd":["qemu-img","convert","-p","-O","raw",image,target],
                      "plain":f"Stream {kind.upper()} virtual disk onto real disk (V2P)"})
    elif kind in ("ova","ovf"):
        steps.append({"step":"restore","plain":"Extract appliance VMDK, then qemu-img stream to disk"})
    elif kind == "wim":
        steps.append({"step":"restore","plain":"Partition GPT (EFI+MSR+Windows), "
                      "wimlib apply WIM/ESD, bcdboot — Windows deploy"})
    elif kind in ("clonezilla","fog"):
        steps.append({"step":"restore","plain":"partclone restore each partition, "
                      "recreate table from image metadata"})
    elif kind == "iso":
        steps.append({"step":"restore","plain":"Unattended install from ISO + answer file"})
    if expand:
        steps.append({"step":"expand","plain":"Grow last partition + filesystem to fill disk "
                                              "(NTFS/ext4/XFS/Btrfs; ZFS pool autoexpand)"})
    if boot_repair:
        steps.append({"step":"boot-repair","plain":"EFI entry / GRUB / BCD repair, "
                                                   "inject virtio/NVMe/network drivers"})
    if hostname:
        steps.append({"step":"identity","plain":f"Set hostname {hostname}, "
                      "unattend/cloud-init, no secrets in plain files"})
    steps += [
      {"step":"verify-boot","plain":"Check boot files present, report PDF, audit log"},
      {"step":"reboot","plain":"Remove USB, reboot, first-boot check"},
    ]
    return {"image":image,"kind":kind,"target":target,"target_gb":target_gb,
            "destructive":True,"dry_run":True,"confirm":f"ERASE {target}",
            "steps":steps}

def capture_plan(source, dest, name, compress="zstd"):
    """Golden-image capture plan (server or USB/share destination)."""
    if not DEV_RE.match(source or ""):
        raise ValueError(f"Source must be a whole disk like /dev/sda, got {source!r}")
    return {"source":source,"dest":dest,"name":name,"destructive":False,
      "steps":[
        {"step":"sysprep-reminder","plain":"Windows: Sysprep/generalise first. "
         "Linux: remove machine-id/SSH host keys (cloud-init clean)"},
        {"step":"shrink","plain":"Shrink filesystem metadata so image fits smaller disks"},
        {"step":"capture","plain":f"partclone used-blocks only + {compress} + manifest.json"},
        {"step":"checksum","plain":"SHA-256 manifest, version + notes in library"},
        {"step":"test-boot","plain":"Test-boot image in VM before marking deployable"},
      ]}

# --- KirraDeploy server (Phase 2 design, LXC-ready) ----------------------
SERVER = {
 "name":"KirraDeploy","tagline":"Capture once. Deploy anywhere.",
 "install":["KirraRescue Live menu","KirraNAS app store","LXC","VM","Docker","native Linux"],
 "lxc":{"cores":2,"ram_gb":4,"disk_gb":32,"image_store":"NAS share / ZFS / Btrfs dataset",
        "onboot":True,"unprivileged":True},
 "services":{
   "proxyDHCP":"Answers PXE only — no clash with UniFi DHCP (or DHCP options 66/67)",
   "tftp":"Small iPXE boot file only (BIOS + UEFI + Secure Boot shim)",
   "https":"Portal + image transfer, own CA, MFA/passkey, KirraNAS SSO",
   "multicast":"udp-sender sessions with PIN join (Phase 3)",
   "wol":"Wake-on-LAN scheduled deploy (Phase 3)"},
 "security":["Pending-approval hosts (PXE is unauthenticated by nature)",
   "PIN join for multicast/classroom sessions","No secrets in TFTP/unattend",
   "Signed boot files","Audit every capture/deploy/wipe","LAN/VLAN only",
   "Essential Eight baseline (see SECURITY doc)"],
 "phases":{1:"Rescue wizard USB/share universal restore + boot repair (this build)",
           2:"Server LXC proxyDHCP/TFTP/iPXE/HTTPS library, unicast capture/deploy",
           3:"Multicast/torrent, groups, snapins, driver packs, scheduling, reports",
           4:"KirraNAS app-store + SSO, Windows/Linux manage GUI"},
}
WIZARD_STEPS = ["1 Find image (server / USB / share / local)",
  "2 Preview image (OS, size, partitions, checksum)",
  "3 Choose target disk (visual, model/serial/size)",
  "4 Dry-run plan + typed ERASE confirmation",
  "5 Restore + expand + boot repair + drivers",
  "6 Verify + report + reboot"]

if __name__ == "__main__":
    print(json.dumps({"wizard":WIZARD_STEPS,"formats":sorted(FORMATS),
                      "server":SERVER["name"]}, indent=1))
