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

    def test_eigener_motor_geht_vor(self):
        eigener = str(start.EIGENER_MOTOR)
        da = {eigener: eigener, "chromium": "/usr/bin/chromium", "brave": "/usr/bin/brave"}
        self.assertEqual(start.browser_finden({}, da.get), eigener)
        self.assertEqual(start.browser_finden({"VDNET_BROWSER": "brave"}, da.get), "/usr/bin/brave")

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

    def test_standardprofil_neu_und_bestehend(self):
        with tempfile.TemporaryDirectory() as d:
            neu = Path(d) / "neu"
            self.assertTrue(start.standardprofil_richten(neu))
            p = json.loads((neu / "Default" / "Preferences").read_text())
            self.assertEqual(p["session"]["restore_on_startup"], 5)  # Neuer Tab = unsere Startseite
            self.assertEqual(p["session"]["startup_urls"], [])  # keine feste Adresse (Erweiterung beim Start noch nicht geladen)
            self.assertIs(p["browser"]["custom_chrome_frame"], False)  # Rahmen und Titelleiste vom System
            self.assertFalse(start.standardprofil_richten(neu))  # nur einmal pro Version
            alt = Path(d) / "alt"
            (alt / "Default").mkdir(parents=True)
            (alt / "Default" / "Preferences").write_text(json.dumps({"session": {"x": 1}, "andere": 2}))
            self.assertTrue(start.standardprofil_richten(alt))
            p = json.loads((alt / "Default" / "Preferences").read_text())
            self.assertEqual((p["session"]["x"], p["andere"], p["session"]["restore_on_startup"]), (1, 2, 5))
            # spätere Änderungen des Nutzers bleiben
            p["session"]["restore_on_startup"] = 1
            (alt / "Default" / "Preferences").write_text(json.dumps(p))
            self.assertFalse(start.standardprofil_richten(alt))
            self.assertEqual(json.loads((alt / "Default" / "Preferences").read_text())["session"]["restore_on_startup"], 1)

    def test_kacheln_verschiebbar_mit_fester_farbe(self):
        js = (HIER / "erweiterungen" / "startseite" / "neu.js").read_text()
        css = (HIER / "erweiterungen" / "startseite" / "neu.css").read_text()
        for teil in ("a.draggable = true", "dragstart", "drop", "verschieben(", "kacheln: liste"):
            self.assertIn(teil, js)
        self.assertIn(".kachel .p.f1", css)  # Farbe hängt an der Kachel, nicht an der Position
        self.assertNotIn(".kachel:nth-child", css)

    def test_erweiterungs_id_wie_chromium(self):
        self.assertEqual(start.erweiterungs_id(Path("/home/peter/Dev/visual-death-net/vdnet/erweiterungen/startseite")),
                         "plepcalfodgandacjlbahfnenhdhhcbg")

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


class Profilname(unittest.TestCase):
    def _profil(self, t, name):
        profil = Path(t)
        (profil / "Default").mkdir()
        (profil / "Local State").write_text(json.dumps({"profile": {"info_cache": {"Default": {"name": name}}}}))
        (profil / "Default" / "Preferences").write_text(json.dumps({"profile": {"name": name}, "rest": 1}))
        os.chmod(profil / "Local State", 0o600)
        return profil

    def _namen(self, profil):
        a = json.loads((profil / "Local State").read_text())["profile"]["info_cache"]["Default"]["name"]
        b = json.loads((profil / "Default" / "Preferences").read_text())
        self.assertEqual(b["rest"], 1)
        return a, b["profile"]["name"]

    def test_alter_vorgabename_wird_ersetzt(self):
        with tempfile.TemporaryDirectory() as t:
            profil = self._profil(t, "Mein Chromium")
            self.assertTrue(start.profilnamen_richten(profil))
            self.assertEqual(self._namen(profil), ("Mein Visual Death Net",) * 2)
            self.assertEqual((profil / "Local State").stat().st_mode & 0o777, 0o600)
            self.assertFalse(start.profilnamen_richten(profil))

    def test_eigener_name_und_laufender_browser_bleiben(self):
        with tempfile.TemporaryDirectory() as t:
            profil = self._profil(t, "Peter")
            self.assertFalse(start.profilnamen_richten(profil))
            self.assertEqual(self._namen(profil), ("Peter",) * 2)
        with tempfile.TemporaryDirectory() as t:
            profil = self._profil(t, "Mein Chromium")
            os.symlink(f"rechner-mit-strich-{os.getpid()}", profil / "SingletonLock")
            self.assertFalse(start.profilnamen_richten(profil))
            self.assertEqual(self._namen(profil), ("Mein Chromium",) * 2)


class Erweiterungen(unittest.TestCase):
    def test_manifeste(self):
        for n in start.ERWEITERUNGEN:
            m = json.loads((HIER / "erweiterungen" / n / "manifest.json").read_text())
            self.assertEqual(m["manifest_version"], 3)
            self.assertTrue(m["name"].startswith("Visual Death Net"))
        s = json.loads((HIER / "erweiterungen" / "startseite" / "manifest.json").read_text())
        # Der Dienst holt den ersten Neuen Tab nach, der beim Start noch vor der Erweiterung aufgelöst wird
        self.assertTrue((HIER / "erweiterungen" / "startseite" / s["background"]["service_worker"]).exists())
        self.assertIn("tabs", s["permissions"])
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


class AutomatischesUpdate(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.profil = Path(self.d.name)
        self.gemeldet, self.eingespielt = [], []
        self.neu = {"version": "v9.9.9", "notizen": "", "paket": None, "summen": None}

    def tearDown(self):
        self.d.cleanup()

    def lauf(self, **kw):
        a = dict(profil=self.profil, pruefen_=lambda: self.neu, einspielen=self.eingespielt.append,
                 melden=lambda t, x: self.gemeldet.append((t, x)), laeuft=lambda p: False)
        a.update(kw)
        return update.automatisch(**a)

    def test_neues_release_wird_vor_dem_start_eingespielt_und_gemeldet(self):
        self.assertEqual(self.lauf(), "v9.9.9")
        self.assertEqual(self.eingespielt, [self.neu])
        self.assertIn("9.9.9", self.gemeldet[0][1])

    def test_hoechstens_einmal_am_tag(self):
        self.lauf()
        self.assertIsNone(self.lauf())
        self.assertEqual(len(self.eingespielt), 1)
        spaeter = lambda: __import__("time").time() + 2 * 24 * 3600
        self.assertEqual(self.lauf(jetzt=spaeter), "v9.9.9")

    def test_nichts_wenn_der_browser_laeuft(self):
        self.assertIsNone(self.lauf(laeuft=lambda p: True))
        self.assertEqual(self.eingespielt, [])

    def test_ausschalter_datei_und_umgebung(self):
        (self.profil / "kein-update").touch()
        self.assertIsNone(self.lauf())
        (self.profil / "kein-update").unlink()
        os.environ["VDNET_KEIN_UPDATE"] = "1"
        try:
            self.assertIsNone(self.lauf())
        finally:
            del os.environ["VDNET_KEIN_UPDATE"]
        self.assertEqual(self.eingespielt, [])

    def test_fehler_verhindern_den_start_nie(self):
        def kaputt():
            raise OSError("kein Netz")
        self.assertIsNone(self.lauf(pruefen_=kaputt))
        self.assertTrue((self.profil / ".update-geprueft").exists())  # morgen wieder, nicht bei jedem Start

    def test_nichts_neues_meldet_nichts(self):
        self.assertIsNone(self.lauf(pruefen_=lambda: None))
        self.assertEqual(self.gemeldet, [])


class StartseiteDienst(unittest.TestCase):
    """Der erste Tab darf beim Kaltstart nie mit der Erweiterungsadresse in der Adresszeile stehen bleiben."""

    def setUp(self):
        self.js = (start.HIER / "erweiterungen" / "startseite" / "start.js").read_text(encoding="utf-8")

    def test_start_zieht_die_eigene_adresse_gerade(self):
        self.assertIn("chrome.runtime.getURL(\"neu.html\")", self.js)
        self.assertIn("nachholen(true)", self.js)

    def test_eigene_adresse_wird_nur_beim_start_angefasst(self):
        # der Aufruf beim bloßen Wecken des Dienstes bekommt den Zusatz nicht, sonst würde eine offene Startseite neu geladen
        self.assertIn("\nnachholen();", self.js)
