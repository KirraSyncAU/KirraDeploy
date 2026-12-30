import unittest
import json, os, pathlib, sys, tempfile, unittest
os.environ["KIRRADEPLOY_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import app

class DeployTests(unittest.TestCase):
    def test_pxe_menu_from_images(self):
        imgs=[{"id":"a1","name":"Win11 OEM","os":"Windows","size_h":"6 GB"},
              {"id":"b2","name":"Ubuntu 24.04","os":"Linux","size_h":"3 GB"}]
        c=app.pxe_configs("192.168.11.40",imgs)
        self.assertIn("Win11 OEM",c["menu_ipxe"]); self.assertIn("kirradeploy.image=a1",c["menu_ipxe"])
        self.assertIn("proxy",c["dnsmasq"]); self.assertIn("never bundled"," ".join(c["notes"]))
    def test_job_lifecycle_resume(self):
        st={"images":[{"id":"i1","name":"img"}],"hosts":[{"id":"h1","name":"pc1"}],"jobs":[],"profiles":[]}
        j=app.create_job(st,"h1","i1"); self.assertEqual(j["status"],"queued")
        app.job_progress(st,j["id"],55,"applying image")
        self.assertEqual(st["jobs"][0]["progress"],55)  # resume state kept
        app.job_progress(st,j["id"],100,"done")
        self.assertEqual(st["jobs"][0]["status"],"done")
        with self.assertRaises(ValueError): app.create_job(st,"nope","i1")
    def test_discovery(self):
        d=app.discovery_info(); self.assertEqual(d["mdns"],"_kirradeploy._tcp.local")
        self.assertEqual(d["port"],8773)
    def test_password_acl_hash(self):
        h=app.hash_pw("secret1"); self.assertTrue(app.check_pw("secret1",h))
        self.assertFalse(app.check_pw("wrong",h))
    def test_human(self): self.assertEqual(app.human(2048),"2.0 KB")
if __name__=="__main__": unittest.main()

class OemTests(unittest.TestCase):
    def test_oem_profile_autounattend(self):
        import oem
        p, err = oem.oem_validate_profile({"name": "Rasel OEM", "edition": "Windows 11 Pro",
                                           "computer_name": "PC1", "debloat": ["remove-xbox"]})
        self.assertIsNone(err)
        au = oem.oem_autounattend(p)
        self.assertIn("PC1", au); self.assertIn("windows 11 pro", au.lower())
    def test_oem_overview_tools_honest(self):
        import oem
        ov = oem.oem_overview()
        self.assertIn("tools", ov); self.assertIn("debloat", ov)
        self.assertGreaterEqual(len(ov["debloat"]), 5)
    def test_linux_preseed_cloudinit(self):
        import oem
        r = oem.linux_preseed({"computer_name": "test-pc", "user_name": "rasel"})
        self.assertTrue(r["ok"]); self.assertIn("test-pc", r["preseed"])
        self.assertIn("#cloud-config", r["cloud_init"])
    def test_oem_build_without_iso_refused(self):
        import oem
        r = oem.oem_action({"action": "build", "iso": "", "profile": "{}"})
        self.assertFalse(r.get("ok", True))

class OemCatalogueTests(unittest.TestCase):
    def test_settings_catalogue(self):
        import oem
        c = oem.oem_settings_catalogue()
        labels = [s["label"] for ss in c["categories"].values() for s in ss]
        for needle in ("Copilot", "Recall", "OneDrive", "WinGet", "telemetry"):
            self.assertTrue(any(needle.lower() in l.lower() for l in labels), needle)
        self.assertTrue(all(s["technical"] for ss in c["categories"].values() for s in ss))
    def test_profile_review_warnings(self):
        import oem
        r = oem.oem_profile_review({"settings": ["remove-edge", "remove-copilot"]})
        self.assertEqual(r["selected_count"], 2)
        self.assertTrue(any("not reversible" in w for w in r["warnings"]))


class TestVisualUi(unittest.TestCase):
    def test_visual_markers(self):
        import app as _app
        for m in ['rel="icon"','id=submenu','const SUB=','diskcard','donut','partbar',
                  'gauges','chip','progBar','taskbar','logchart','⭐ Image Library','⭐ Hosts']:
            self.assertIn(m, _app.PAGE)

class TestTopMenuLayout(unittest.TestCase):
    def test_top_menu_and_sticky_left(self):
        import app as _app
        for m in ['id=topmenu','aria-label="Main menu"','#topmenu{','#topmenu button.on',
                  'id=submenu','aria-label="Section submenu"','#submenu{display:flex;flex-direction:column',
                  'position:sticky;top:112px','overscroll-behavior:contain',
                  'id=layout','function tabs()','cur=t;tabs()','subhead']:
            self.assertIn(m, _app.PAGE)

class TestPageJsSyntax(unittest.TestCase):
    def test_page_js_syntax(self):
        import app as _app, re, shutil, subprocess, tempfile, os
        node = shutil.which("node")
        if not node: self.skipTest("node not available")
        js = re.findall(r"<script>(.*?)</script>", _app.PAGE, re.S)[-1]
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(js); path = f.name
        try:
            r = subprocess.run([node, "--check", path], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        finally: os.unlink(path)

class TestSopAudit(unittest.TestCase):
    def test_sop_every_tab(self):
        import app as _app
        self.assertGreaterEqual(_app.PAGE.count("guide('"), 10)
        for m in ['id=topmenu','id=submenu','class=dock','id=taskbar','taskprog',
                  'taskProgress','logchart','logFilter','Agent token panel',
                  'Agent URL','auto-hides in 60s','tokCopy','tokHide',
                  'copySysInfo','Releases / updates','Report an issue',
                  'skeleton(','AbortController','dropzone','imgDrop',
                  'Advanced mode','/favicon.ico','Help → About']:
            self.assertIn(m, _app.PAGE)
    def test_sop_checklist_doc(self):
        import pathlib
        doc = pathlib.Path(__file__).parent.parent / "docs" / "SOP-CHECKLIST.md"
        self.assertTrue(doc.exists())
