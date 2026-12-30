import json, os, pathlib, re, shutil, struct, subprocess, sys, tempfile, time, unittest
os.environ["KIRRADEPLOY_DATA"] = tempfile.mkdtemp()
ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import app, customize, debloat, kirra_sources as src, oem, preinstall as pre


def make_wim(path):
    xml = ('<WIM><IMAGE INDEX="1"><NAME>Windows 11 Pro</NAME>'
           '<DISPLAYNAME>Windows 11 Pro</DISPLAYNAME>'
           '<DESCRIPTION>Windows 11 Pro</DESCRIPTION>'
           '<WINDOWS><ARCH>9</ARCH></WINDOWS></IMAGE>'
           '<IMAGE INDEX="2"><NAME>Windows 11 Home</NAME>'
           '<DISPLAYNAME>Windows 11 Home</DISPLAYNAME></IMAGE></WIM>')
    xml_b = xml.encode("utf-16-le")
    head = bytearray(208)
    head[0:8] = b"MSWIM\x00\x00\x00"
    struct.pack_into("<I", head, 44, 2)               # image count
    head[72:79] = len(xml_b).to_bytes(7, "little")    # xml size
    struct.pack_into("<Q", head, 80, 208)             # xml offset
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(head) + xml_b)


def make_synthetic_windows_iso(tmp):
    tree = pathlib.Path(tmp) / "tree"
    (tree / "sources").mkdir(parents=True)
    make_wim(tree / "sources" / "install.wim")
    (tree / "sources" / "boot.wim").write_bytes(b"boot")
    (tree / "boot").mkdir()
    (tree / "boot" / "etfsboot.com").write_bytes(b"\x00" * 2048)
    efi = tree / "efi" / "microsoft" / "boot"
    efi.mkdir(parents=True)
    (efi / "efisys.bin").write_bytes(b"\x00" * 2048)
    (tree / "setup.exe").write_bytes(b"MZ")
    iso = pathlib.Path(tmp) / "Win11-test.iso"
    subprocess.run(["xorriso", "-as", "mkisofs", "-iso-level", "3", "-J",
                    "-joliet-long", "-V", "WIN11_TEST", "-o", str(iso),
                    "-b", "boot/etfsboot.com", "-no-emul-boot",
                    "-boot-load-size", "8", "-eltorito-alt-boot",
                    "-e", "efi/microsoft/boot/efisys.bin", "-no-emul-boot",
                    str(tree)], check=True, capture_output=True)
    return iso


class DebloatCustomizeTests(unittest.TestCase):
    def test_debloat_catalogue_recommended_summary(self):
        cat = debloat.catalogue()
        for c in ("Built-in apps", "Capabilities", "Privacy / AI", "Services"):
            self.assertIn(c, cat["categories"])
        self.assertGreater(cat["recommended_count"], 10)
        s = debloat.summary(None)
        self.assertEqual(s["count"], cat["recommended_count"])
        self.assertIn("Debloat:", s["line"])
        self.assertEqual(debloat.summary([])["count"], 0)
        self.assertFalse(debloat.summary(["nope"])["ok"])
        lines = "\n".join(debloat.first_boot_lines(["remove-xbox", "disable-recall",
                                                    "svc-diagtrack", "cap-xps"]))
        for needle in ("Remove-AppxPackage", "DisableAIDataAnalysis",
                       "DiagTrack", "Remove-WindowsCapability"):
            self.assertIn(needle, lines)

    def test_customize_sections_summary_conflicts(self):
        cat = customize.catalogue()
        self.assertEqual([s for s, _ in customize.SECTIONS],
                         ["debloat", "privacy", "optimize", "customize",
                          "region", "accounts", "apps", "drivers", "branding"])
        self.assertIn("optimize", cat["sections"])
        self.assertIn("customize", cat["sections"])
        s = customize.summary(None)
        self.assertIn("Customise:", s["line"])
        self.assertFalse(customize.summary(["theme-dark", "theme-light"])["ok"])
        lines = "\n".join(customize.first_boot_lines(
            ["power-balanced", "update-no-auto-restart", "taskbar-align-left"]))
        self.assertIn("powercfg", lines)
        self.assertIn("TaskbarAl", lines)

    def test_preinstall_checklist_debloat_customise(self):
        cl = pre.build_checklist({
            "device": {"manufacturer": "HP", "model": "EliteBook", "serial": "5DXXXXXX"},
            "intune": "skip", "debloat": ["remove-xbox", "disable-recall"],
            "customize": ["theme-dark", "power-balanced"]})
        self.assertEqual(cl["debloat_summary"]["count"], 2)
        self.assertTrue(any("Debloat: 2 of" in x for x in cl["summary"]))
        script = pre.first_boot_script(cl)
        self.assertIn("KirraDeploy Debloat: 2", script)
        self.assertIn("Optimize/Customize: 2", script)
        # default = recommended ticked
        cl2 = pre.build_checklist({"device": {"manufacturer": "HP", "serial": "X1"}})
        self.assertGreater(cl2["debloat_summary"]["count"], 10)
        with self.assertRaises(ValueError):
            pre.build_checklist({"device": {}, "debloat": ["bogus"]})

    def test_oem_profile_debloat_customise_first_logon(self):
        p, err = oem.oem_validate_profile({
            "name": "T", "debloat": ["remove-copilot"], "customize": ["theme-dark"],
            "winget_apps": ["7zip.7zip"]})
        self.assertIsNone(err)
        script = oem.oem_first_logon_script(p)
        self.assertIn("Remove Copilot", script)
        self.assertIn("winget install -e --id 7zip.7zip", script)
        p2, err2 = oem.oem_validate_profile({"winget_apps": ["bad id!"]})
        self.assertIsNotNone(err2)


class SourcesExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["KIRRADEPLOY_BROWSE_ROOTS"] = self.tmp
        self.iso = pathlib.Path(self.tmp) / "Win11.iso"
        self.iso.write_bytes(b"iso-bytes" * 1000)

    def tearDown(self):
        os.environ.pop("KIRRADEPLOY_BROWSE_ROOTS", None)

    def test_browse_and_safe_path(self):
        r = src.browse(self.tmp)
        self.assertTrue(r["ok"])
        self.assertTrue(any(e["iso"] for e in r["entries"]))
        self.assertIsNone(src.safe_path("/etc/passwd"))
        self.assertIsNotNone(src.safe_path(str(self.iso)))

    def test_export_plan_kinds_and_refusals(self):
        dest = pathlib.Path(self.tmp) / "out"; dest.mkdir()
        plan = src.export_plan(str(self.iso), "server", str(dest))
        self.assertTrue(plan["ok"]); self.assertIn("SHA-256", " ".join(plan["steps"]))
        self.assertTrue(src.export_plan(str(self.iso), "this-computer", "")["ok"])
        self.assertTrue(src.export_plan(str(self.iso), "rclone", "mycloud:ISOs/")["ok"])
        self.assertFalse(src.export_plan(str(self.iso), "rclone", "https://x/y")["ok"])
        self.assertFalse(src.export_plan(str(self.iso), "server", self.tmp)["ok"])  # = source
        self.assertFalse(src.export_plan(str(self.iso), "server", "/etc")["ok"])
        (dest / "Win11.iso").write_bytes(b"x")
        self.assertFalse(src.export_plan(str(self.iso), "server", str(dest))["ok"])
        self.assertTrue(src.export_plan(str(self.iso), "server", str(dest),
                                        overwrite=True)["ok"])

    def test_export_execute_copy_checksum(self):
        dest = pathlib.Path(self.tmp) / "nas"; dest.mkdir()
        r = oem.oem_action({"action": "export", "source": str(self.iso),
                            "dest_kind": "server", "dest": str(dest)})
        self.assertTrue(r["ok"], r)
        for _ in range(100):
            st = oem.job_status(r["job"])["job"]
            if st["status"] in ("done", "failed"):
                break
            time.sleep(0.05)
        self.assertEqual(st["status"], "done", st)
        self.assertTrue((dest / "Win11.iso").exists())
        self.assertEqual(st["result"]["sha256"], src.sha256_file(self.iso))

    def test_rclone_parse_and_fake_list(self):
        entries = src.parse_rclone_lsf("Win11.iso;12345\nISOs/;\n")
        self.assertTrue(entries[0]["iso"]); self.assertTrue(entries[1]["dir"])
        self.assertTrue(src.valid_rclone_target("mycloud:ISOs/Win11.iso"))
        self.assertFalse(src.valid_rclone_target("-v"))
        class R: returncode = 0; stdout = "Win11.iso;999\n"; stderr = ""
        r = src.rclone_list("mycloud:ISOs", runner=lambda cmd: R())
        self.assertTrue(r["ok"])
        self.assertEqual(r["entries"][0]["path"], "mycloud:ISOs/Win11.iso")
        opts = src.source_options()
        self.assertEqual([o["id"] for o in opts["options"]],
                         ["server", "this-computer", "network", "rclone", "download"])
        self.assertIn("never bundled", opts["never_bundled"])


@unittest.skipUnless(shutil.which("xorriso") and shutil.which("7z"),
                     "xorriso+7z needed for synthetic ISO build")
class IsoInspectBuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["KIRRADEPLOY_BROWSE_ROOTS"] = self.tmp

    def tearDown(self):
        os.environ.pop("KIRRADEPLOY_BROWSE_ROOTS", None)

    def test_inspect_synthetic_windows_iso(self):
        iso = make_synthetic_windows_iso(self.tmp)
        info = oem.oem_inspect(str(iso))
        self.assertTrue(info["ok"], info)
        self.assertTrue(info["is_windows_iso"])
        self.assertTrue(info["bootable_bios"]); self.assertTrue(info["bootable_uefi"])
        self.assertEqual([e["name"] for e in info["editions"]],
                         ["Windows 11 Pro", "Windows 11 Home"])
        self.assertEqual(len(info["sha256"]), 64)

    def test_build_plan_and_bootable_custom_iso(self):
        iso = make_synthetic_windows_iso(self.tmp)
        profile = {"name": "Rasel OEM", "edition": "Windows 11 Pro",
                   "computer_name": "PC1", "user_name": "rasel",
                   "oem_manufacturer": "Kirra", "debloat": ["remove-xbox"],
                   "customize": ["theme-dark"], "winget_apps": ["7zip.7zip"]}
        plan = oem.build_plan(str(iso), profile)
        self.assertTrue(plan["ok"], plan)
        self.assertTrue(plan["can_build"])
        self.assertEqual(plan["debloat"]["count"], 1)
        r = oem.oem_action({"action": "build", "iso": str(iso),
                            "profile": json.dumps(profile),
                            "output_name": "Win11-KirraOEM-test", "overwrite": "1"})
        self.assertTrue(r["ok"], r)
        for _ in range(200):
            st = oem.job_status(r["job"])["job"]
            if st["status"] in ("done", "failed"):
                break
            time.sleep(0.1)
        self.assertEqual(st["status"], "done", st.get("log"))
        out = pathlib.Path(st["result"]["path"])
        self.assertTrue(out.exists())
        self.assertEqual(st["result"]["sha256"], src.sha256_file(out))
        entries, _label = oem.iso9660_list(out)
        names = [e["path"].lower() for e in entries]
        self.assertTrue(any(n.endswith("autounattend.xml") for n in names), names)
        self.assertTrue(any("kirraoem-firstlogon" in n for n in names), names)
        info = oem.oem_inspect(str(out))
        self.assertTrue(info["bootable_uefi"])


class PortableAuditTests(unittest.TestCase):
    def test_version_consistent_049(self):
        self.assertEqual((ROOT / "VERSION").read_text().strip(), "0.5.0")
        self.assertEqual(app.VERSION, "0.5.0")
        self.assertEqual(oem.VERSION, "0.5.0")
        for rel in ("desktop/windows-oembuilder/KirraOEMBuilder.iss",
                    "desktop/windows-oembuilder/KirraOEMBuilder.wxs"):
            self.assertIn("0.5.0", (ROOT / rel).read_text(), rel)
        build = (ROOT / "desktop/windows-oembuilder/Build-All.cmd").read_text()
        self.assertNotIn("0.4.8", build)
        self.assertIn("set /p VERSION=", build)

    def test_portable_zip_contents_contract(self):
        build = (ROOT / "desktop/windows-oembuilder/Build-All.cmd").read_text()
        for needle in ("portable.flag", "KirraOEMBuilder.cmd", "Get-Tools.ps1",
                       "README-PORTABLE.txt", "debloat.py", "customize.py",
                       "kirra_sources.py", "python-embed", "SHA256SUMS",
                       "no ISO bundled", "ensure_runtime_tools",
                       "7zip.7zip", "Rclone.Rclone", "Microsoft.WindowsADK"):
            self.assertIn(needle, build, needle)
        launcher = (ROOT / "desktop/windows-oembuilder/KirraOEMBuilder.cmd").read_text()
        for needle in ("KIRRADEPLOY_PORTABLE=1", "127.0.0.1", "no admin",
                       "python\\python.exe", "winget install"):
            self.assertIn(needle, launcher, needle)
        tray = (ROOT / "desktop/windows-oembuilder/KirraOEMBuilder-Tray.ps1").read_text()
        for needle in ("portable.flag", "Start local service (no admin)",
                       "Start as Administrator", "Open config / data folder",
                       "Export drivers", "Help -> About", "Stop local service"):
            self.assertIn(needle, tray, needle)
        # installer must NOT ship portable.flag (installed = ProgramData)
        for rel in ("desktop/windows-oembuilder/KirraOEMBuilder.iss",
                    "desktop/windows-oembuilder/KirraOEMBuilder.wxs"):
            self.assertNotIn("portable.flag", (ROOT / rel).read_text(), rel)
        # no ISO anywhere in the repo downloads / source tree
        self.assertEqual(list(ROOT.rglob("*.iso")), [])

    def test_install_ships_all_modules(self):
        install = (ROOT / "install.sh").read_text()
        for mod in ("app.py", "oem.py", "preinstall.py", "debloat.py",
                    "customize.py", "kirra_sources.py", "xorriso", "rclone"):
            self.assertIn(mod, install, mod)


class UiSectionMarkerTests(unittest.TestCase):
    def test_customisation_submenus_both_tabs(self):
        page = app.PAGE
        for label in ("🧹 Debloat", "🔒 Privacy / AI", "⚡ Optimize",
                      "🎨 Customize", "🌏 Region / Locale",
                      "👤 Accounts / OOBE", "📦 Apps / WinGet",
                      "🧩 Drivers", "🏷 Branding"):
            self.assertIn(label, page, label)
        for sec in ("debloat", "privacy", "optimize", "customize", "region",
                    "accounts", "apps", "drivers", "branding"):
            self.assertIn(f"pre-sec-{sec}", page, sec)
            self.assertIn(f"oem-sec-{sec}", page, sec)
        for needle in ("togglecard", "★ Recommended", "updateSums",
                       "pre-debloat", "oem-debloat", "pre-customize",
                       "oem-customize", "sumbar", "goSec",
                       "Browse server / NAS", "This computer",
                       "Network share", "rclone / cloud",
                       "Official download link", "Export destination",
                       "This computer (save/download)", "sourcePicker",
                       "exportPicker", "uploadIso", "pollJob",
                       "Inspect ISO (SHA-256 + editions)",
                       "Check build plan", "Build custom ISO",
                       "never bundled"):
            self.assertIn(needle, page, needle)

    def test_page_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        js = re.findall(r"<script>(.*?)</script>", app.PAGE, re.S)[-1]
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(js); path = f.name
        try:
            r = subprocess.run([node, "--check", path],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
