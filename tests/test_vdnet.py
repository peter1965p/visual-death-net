import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from vdnet import start, update  # noqa: E402

HIER = Path(start.__file__).resolve().parent


class Starter(unittest.TestCase):
    def test_browser_reihenfolge_und_wunsch(self):
        da = {"google-chrome-stable": "/usr/bin/google-chrome-stable", "brave": "/usr/bin/brave"}
        self.assertEqual(start.browser_finden({}, da.get), "/usr/bin/google-chrome-stable")
        da["chromium"] = "/usr/bin/chromium"
        self.assertEqual(start.browser_finden({}, da.get), "/usr/bin/chromium")  # Chromium hat Vorrang
        self.assertEqual(start.browser_finden({"VDNET_BROWSER": "brave"}, da.get), "/usr/bin/brave")
        self.assertIsNone(start.browser_finden({}, lambda n: None))

    def test_motor_ohne_fremdes_startprogramm(self):
        self.assertEqual(start.motor_direkt("/usr/bin/chromium", lambda p: True), "/usr/lib/chromium/chromium")
        self.assertEqual(start.motor_direkt("/usr/bin/chromium", lambda p: False), "/usr/bin/chromium")
        self.assertEqual(start.motor_direkt("/usr/bin/brave", lambda p: True), "/usr/bin/brave")

    def test_kommando(self):
        k = start.kommando("/usr/bin/chromium", Path("/p"), ["https://a.de"], False)
        self.assertEqual(k[0], "/usr/bin/chromium")
        self.assertIn("--user-data-dir=/p", k)
        self.assertIn("--class=visual-death-net", k)
        self.assertEqual(k[-1], "https://a.de")
        lade = next(a for a in k if a.startswith("--load-extension="))
        self.assertIn("startseite", lade)
        self.assertIn("design", lade)
        aus = next(a for a in k if a.startswith("--disable-features="))
        self.assertIn("DisableLoadExtensionCommandLineSwitch", aus)
        self.assertIn("--disable-sync", k)
        self.assertNotIn("--disable-background-networking", k)  # sonst keine Addon-Updates
        # beim ersten Start wird die Claude-Erweiterung angeboten, aber nie über eine gewünschte Adresse gelegt
        self.assertEqual(start.kommando("/b", Path("/p"), [], True)[-1], start.CLAUDE_SEITE)
        self.assertEqual(start.kommando("/b", Path("/p"), ["https://x.de"], True)[-1], "https://x.de")

    def test_claude_host_nur_wenn_claude_code_ihn_hat(self):
        with tempfile.TemporaryDirectory() as t:
            profil = Path(t) / "profil"
            self.assertFalse(start.claude_host_einrichten(profil, Path(t) / "gibt-es-nicht"))
            host = Path(t) / "chrome-native-host"
            host.write_text("#!/bin/sh\n")
            self.assertTrue(start.claude_host_einrichten(profil, host))
            d = json.loads((profil / "NativeMessagingHosts" / f"{start.CLAUDE_HOST}.json").read_text())
            self.assertEqual(d["path"], str(host))
            self.assertEqual(d["allowed_origins"], [f"chrome-extension://{start.CLAUDE_ERWEITERUNG}/"])
            self.assertEqual(d["type"], "stdio")


class Erweiterungen(unittest.TestCase):
    def test_manifeste(self):
        for n in start.ERWEITERUNGEN:
            m = json.loads((HIER / "erweiterungen" / n / "manifest.json").read_text())
            self.assertEqual(m["manifest_version"], 3)
            self.assertTrue(m["name"].startswith("Visual Death Net"))
        s = json.loads((HIER / "erweiterungen" / "startseite" / "manifest.json").read_text())
        self.assertEqual(s["chrome_url_overrides"], {"newtab": "neu.html"})
        self.assertTrue((HIER / "erweiterungen" / "startseite" / "neu.html").is_file())
        self.assertNotIn("host_permissions", s)  # die Startseite braucht keinen Zugriff auf Webseiten


class Aktualisierung(unittest.TestCase):
    def test_nummer_und_pruefen(self):
        self.assertGreater(update.nummer("v0.2.0"), update.nummer("0.1.9"))
        neu = json.dumps({"tag_name": "v9.0.0", "body": "x", "assets": [
            {"name": update.PAKET, "browser_download_url": "u1"}, {"name": update.SUMMEN, "browser_download_url": "u2"}]}).encode()
        self.assertEqual(update.pruefen(lambda url: neu, "0.1.0")["paket"], "u1")
        self.assertIsNone(update.pruefen(lambda url: neu, "9.0.0"))


if __name__ == "__main__":
    unittest.main()
