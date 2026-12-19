import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from vdnet import sync, uebernehmen as u

SCHEMA = """CREATE TABLE logins (origin_url VARCHAR NOT NULL, action_url VARCHAR, username_element VARCHAR,
 username_value VARCHAR, password_element VARCHAR, password_value BLOB, signon_realm VARCHAR NOT NULL,
 date_created INTEGER NOT NULL, blacklisted_by_user INTEGER NOT NULL, scheme INTEGER NOT NULL,
 date_password_modified INTEGER NOT NULL DEFAULT 0, form_data BLOB, id INTEGER PRIMARY KEY AUTOINCREMENT,
 UNIQUE (origin_url, username_element, username_value, password_element, signon_realm));"""
KENNWORT = "nur-ein-testkennwort"  # Testwert
KACHELN = "Local Extension Settings/abc"


def schluessel(kwallet, dienst):
    return "test-schluessel"


class Rechner:
    def __init__(self, wurzel: Path):
        self.profil = wurzel
        default = wurzel / "Default"
        default.mkdir(parents=True)
        with closing(sqlite3.connect(default / "Login Data")) as db, db:
            db.executescript(SCHEMA)
        (default / "Preferences").write_text(json.dumps(
            {"extensions": {"settings": {"abc": {"path": "/x/vdnet/erweiterungen/startseite"}}}}))

    def passwort(self, seite, wert, stand=1):
        with closing(sqlite3.connect(self.profil / "Default" / "Login Data")) as db, db:
            db.execute("DELETE FROM logins WHERE origin_url = ?", (seite,))
            u._einfuegen(db, "logins", {"origin_url": seite, "signon_realm": seite, "username_value": "n",
                                        "username_element": "", "password_element": "", "date_password_modified": stand,
                                        "password_value": u.verschluesseln(wert, "test-schluessel")})

    def passwoerter(self):
        return {z["origin_url"]: u.entschluesseln(z["password_value"], "test-schluessel")
                for z in u._zeilen(self.profil / "Default" / "Login Data", "SELECT * FROM logins")}

    def kacheln(self, inhalt=None):
        datei = self.profil / "Default" / KACHELN / "000003.log"
        if inhalt is not None:
            datei.parent.mkdir(parents=True, exist_ok=True)
            datei.write_bytes(inhalt)
        return datei.read_bytes() if datei.exists() else None

    def abgleich(self, *ablagen):
        return "\n".join(sync.abgleichen(list(ablagen), KENNWORT, self.profil, schluessel))


class Abgleich(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.heim = Path(ordner.name)
        self.wolke = sync.Ordner(self.heim / "wolke", "Wolke")
        self.a, self.b = Rechner(self.heim / "a"), Rechner(self.heim / "b")

    def test_datei_ist_verschluesselt_und_kennwort_noetig(self):
        self.a.passwort("https://geheim.test/", b"streng-geheim")
        self.a.abgleich(self.wolke)
        blob = self.wolke.holen()
        self.assertNotIn(b"geheim", blob)
        with self.assertRaises(ValueError):
            sync.auspacken(blob, "falsches-kennwort")

    def test_beide_rechner_bekommen_alles(self):
        self.a.passwort("https://a.test/", b"eins")
        self.b.passwort("https://b.test/", b"zwei")
        self.a.abgleich(self.wolke)
        self.b.abgleich(self.wolke)
        self.a.abgleich(self.wolke)
        erwartet = {"https://a.test/": b"eins", "https://b.test/": b"zwei"}
        self.assertEqual(self.a.passwoerter(), erwartet)
        self.assertEqual(self.b.passwoerter(), erwartet)
        self.assertIn("Wolke: aktuell", self.a.abgleich(self.wolke))
        self.assertIn("Hier übernommen: 0 Änderungen", self.a.abgleich(self.wolke))

    def test_neueres_passwort_gewinnt(self):
        self.a.passwort("https://a.test/", b"alt", 1)
        self.a.abgleich(self.wolke)
        self.b.abgleich(self.wolke)
        self.b.passwort("https://a.test/", b"neu", 2)
        self.b.abgleich(self.wolke)
        self.a.abgleich(self.wolke)
        self.assertEqual(self.a.passwoerter(), {"https://a.test/": b"neu"})

    def test_lesezeichen_und_kacheln(self):
        (self.a.profil / "Default" / "Bookmarks").write_text(json.dumps({"roots": {"bookmark_bar": {"children": [
            {"type": "url", "name": "A", "url": "https://a.test/", "id": "7"}]}}}))
        self.a.kacheln(b"meine")
        self.a.abgleich(self.wolke)
        self.b.abgleich(self.wolke)
        baum = json.loads((self.b.profil / "Default" / "Bookmarks").read_text())
        self.assertEqual(baum["roots"]["bookmark_bar"]["children"][0]["url"], "https://a.test/")
        self.assertEqual(self.b.kacheln(), b"meine")
        self.b.kacheln(b"geaendert")
        self.b.abgleich(self.wolke)
        self.a.abgleich(self.wolke)
        self.assertEqual(self.a.kacheln(), b"geaendert")

    def test_laufender_browser_wird_nicht_angefasst(self):
        self.a.passwort("https://a.test/", b"eins")
        self.a.abgleich(self.wolke)
        os.symlink(f"rechner-{os.getpid()}", self.b.profil / "SingletonLock")
        self.assertIn("VDN läuft", self.b.abgleich(self.wolke))
        self.assertEqual(self.b.passwoerter(), {})

    def test_unlesbare_ablage_wird_nicht_ueberschrieben(self):
        self.wolke.ablegen(b"kaputt")
        self.assertIn("Nichts abgeglichen", self.a.abgleich(self.wolke))
        self.assertEqual(self.wolke.holen(), b"kaputt")


if __name__ == "__main__":
    unittest.main()
