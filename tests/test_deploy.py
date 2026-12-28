import sys, os, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from kirradeploy import *

assert detect_format("win11.vhdx")["engine"] == "qemu-img"
assert detect_format("diskgenius.img")["kind"] == "raw"
assert detect_format("a.tib")["kind"] == "proprietary"
assert detect_format("notes.txt") is None

with tempfile.TemporaryDirectory() as d:
    open(os.path.join(d,"golden.vhdx"),"wb").write(b"x"*2048)
    open(os.path.join(d,"backup.img"),"wb").write(b"y"*1024)
    cz = os.path.join(d,"clonezilla-img"); os.mkdir(cz)
    open(os.path.join(cz,"parts"),"w").write("sda1")
    open(os.path.join(cz,"sda1.ntfs-ptcl-img.gz"),"wb").write(b"z"*512)
    found = scan_images([d, "/nonexistent-usb"])
    kinds = {f.get("kind") for f in found}
    assert {"vhdx","raw","clonezilla"} <= kinds, found
    assert any("error" in f for f in found)
    prev = image_preview(os.path.join(d,"golden.vhdx"))
    assert prev["deployable"] and prev["size_gb"] >= 0
    plan = restore_plan(os.path.join(d,"golden.vhdx"), "/dev/nvme0n1", 1000,
                        image_virtual_gb=255, hostname="LAB-PC01")
    assert plan["confirm"] == "ERASE /dev/nvme0n1" and plan["dry_run"]
    assert any(s["step"]=="expand" for s in plan["steps"])
    assert any("qemu-img" in str(s.get("cmd")) for s in plan["steps"])

for bad in [("a.vhdx","/dev/sda; rm -rf /",100), ("a.tib","/dev/sda",100)]:
    try: restore_plan(bad[0], bad[1], bad[2]); assert False, bad
    except ValueError: pass
try: restore_plan("a.vhdx","/dev/sda",100,image_virtual_gb=500); assert False
except ValueError: pass
assert capture_plan("/dev/sda","/mnt/images","win11-golden")["destructive"] is False
assert SERVER["phases"][1].startswith("Rescue wizard")
assert len(WIZARD_STEPS) == 6
print("kirradeploy tests OK")
