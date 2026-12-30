import pathlib, re, unittest
R = pathlib.Path(__file__).resolve().parent.parent
APP = (R / "app.py").read_text()
MODS = ["postinstall.py","preinstall_images.py","preinstall_essential8.py",
        "preinstall_kirrasecure.py","preinstall_kirraapps.py","preinstall_drivers.py"]

class Parity(unittest.TestCase):
    def test_sections_in_ui(self):
        for label in ["Wallpaper/Lock/Logon","Essential Eight","KirraSecure Firewall",
                      "Windows ISO Browse","Export destination","Create custom ISO",
                      "⭐ Post-Install","Patch applications","Uninstall applications",
                      "Install allowed apps","KirraWatch"]:
            self.assertIn(label, APP)
    def test_submenu_ids(self):
        for i in ["pre-sec-wallpaper","pre-sec-essential8","pre-sec-kirrasecure",
                  "pre-sec-isobrowse","pre-sec-export","pre-sec-createiso",
                  "oem-sec-build","sec-post-patch","sec-post-uninstall"]:
            self.assertIn(i, APP)
    def test_api_routes(self):
        for r in ['"/api/postinstall"','"/api/postinstall/apps"',
                  '"/api/postinstall/patchable"','"/api/postinstall/job"']:
            self.assertIn(r, APP)
    def test_no_browser_popups(self):
        self.assertIsNone(re.search(r'(?<![\w.])alert\(', APP))
        self.assertIsNone(re.search(r'(?<![\w.])confirm\(', APP))
    def test_packaging_modules(self):
        for rel in ["desktop/windows-installer/KirraDeploy.iss",
                    "desktop/windows-installer/KirraDeploy.wxs",
                    "desktop/windows-oembuilder/KirraOEMBuilder.iss",
                    "desktop/windows-oembuilder/KirraOEMBuilder.wxs",
                    "install.sh"]:
            t = (R / rel).read_text()
            for m in MODS:
                self.assertIn(m, t, f"{m} missing in {rel}")
    def test_catalogue_parity(self):
        import preinstall
        c = preinstall.catalogue()
        self.assertIn("Wallpaper/Lock/Logon", c["parity_sections"])
        self.assertIn("Post-Install", c["parity_sections"])
        self.assertTrue(c["essential8"]["controls"])
        self.assertTrue(c["kirrasecure"]["categories"])
    def test_postinstall_policy(self):
        import postinstall
        p = postinstall.build_policy({"patch_apps": True, "intune": "hash"})
        self.assertEqual(p["kind"], "kirra-postinstall")
        self.assertTrue(p["patch_apps"])
        self.assertIn("winget", postinstall.script(p).lower())

if __name__ == "__main__":
    unittest.main()
