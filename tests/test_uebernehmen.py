import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from vdnet import uebernehmen as u

SCHEMA_LOGINS = """CREATE TABLE logins (origin_url VARCHAR NOT NULL, action_url VARCHAR, username_element VARCHAR,
 username_value VARCHAR, password_element VARCHAR, password_value BLOB, signon_realm VARCHAR NOT NULL,
 date_created INTEGER NOT NULL, blacklisted_by_user INTEGER NOT NULL, scheme INTEGER NOT NULL,
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 UNIQUE (origin_url, username_element, username_value, password_element, signon_realm));"""
SCHEMA_VERLAUF = """CREATE TABLE urls(id INTEGER PRIMARY KEY AUTOINCREMENT, url LONGVARCHAR, title LONGVARCHAR,
 visit_count INTEGER DEFAULT 0 NOT NULL, typed_count INTEGER DEFAULT 0 NOT NULL, last_visit_time INTEGER NOT NULL,
 hidden INTEGER DEFAULT 0 NOT NULL);
 CREATE TABLE visits(id INTEGER PRIMARY KEY AUTOINCREMENT, url INTEGER NOT NULL, visit_time INTEGER NOT NULL,
 from_visit INTEGER, transition INTEGER DEFAULT 0 NOT NULL, visit_duration INTEGER DEFAULT 0 NOT NULL);"""

# Nur Testwerte.
SCHLUESSEL = {"Chrome": "test-quelle", "Chromium": "test-ziel"}


def schluessel(kwallet, dienst):
    return SCHLUESSEL[kwallet]


def anlegen(datei, schema, *befehle):
    with closing(sqlite3.connect(datei)) as db, db:
        db.executescript(schema)
        for sql, werte in befehle:
            db.execute(sql, werte)


def login(seite, name, wert):
    return ("INSERT INTO logins (origin_url, username_element, username_value, password_element, password_value,"
            " signon_realm, date_created, blacklisted_by_user, scheme) VALUES (?,'',?,'',?,?,1,0,0)",
            (seite, name, wert, seite))


class Uebernehmen(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.heim = Path(ordner.name)
        chrome = self.heim / ".config" / "google-chrome"
        (chrome / "Default").mkdir(parents=True)
        (chrome / "Local State").write_text(json.dumps({"profile": {"info_cache": {"Default": {"name": "Test"}}}}))
        anlegen(chrome / "Default" / "Login Data For Account", SCHEMA_LOGINS,
                login("https://a.test/", "anna", u.verschluesseln(b"eins", "test-quelle")),
                login("https://b.test/", "bert", u.verschluesseln(b"zwei", "")),
                login("https://c.test/", "cleo", u.verschluesseln(b"drei", "fremd")))
        anlegen(chrome / "Default" / "History", SCHEMA_VERLAUF,
                ("INSERT INTO urls (url, title, visit_count, last_visit_time) VALUES ('https://a.test/','A',1,100)", ()),
                ("INSERT INTO visits (url, visit_time) VALUES (1, 100)", ()))
        (chrome / "Default" / "Bookmarks").write_text(json.dumps({"roots": {"bookmark_bar": {"children": [
            {"type": "folder", "name": "Arbeit", "children": [
                {"type": "url", "name": "A", "url": "https://a.test/"}]}]}}}))
        self.profil = self.heim / "vdn"
        (self.profil / "Default").mkdir(parents=True)
        anlegen(self.profil / "Default" / "Login Data", SCHEMA_LOGINS)
        anlegen(self.profil / "Default" / "History", SCHEMA_VERLAUF)

    def lauf(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        auswahl = u.quellen(self.heim)
        bericht = u.vorbereiten(auswahl, list(u.TEILE), Path(tmp.name), self.profil, schluessel)
        return Path(tmp.name), "\n".join(bericht)

    def test_quelle_mit_profilnamen(self):
        self.assertEqual([q.titel for q in u.quellen(self.heim)], ["Google Chrome – Test"])

    def test_vorschau_aendert_nichts_und_anwenden_uebernimmt(self):
        tmp, bericht = self.lauf()
        self.assertIn("Passwörter: 2 neu, 0 doppelt (nur einmal übernommen), 1 NICHT lesbar", bericht)
        self.assertIn("Lesezeichen: 1 neu", bericht)
        self.assertIn("Verlauf: 1 Besuche neu", bericht)
        ziel = self.profil / "Default"
        self.assertEqual(u._zeilen(ziel / "Login Data", "SELECT * FROM logins"), [])
        self.assertFalse((ziel / "Bookmarks").exists())

        sicherung = u.anwenden(tmp, self.profil)
        zeilen = u._zeilen(ziel / "Login Data", "SELECT * FROM logins ORDER BY username_value")
        self.assertEqual([u.entschluesseln(z["password_value"], "test-ziel") for z in zeilen], [b"eins", b"zwei"])
        self.assertTrue(all(z["password_value"].startswith(b"v11") for z in zeilen))
        baum = json.loads((ziel / "Bookmarks").read_text())
        self.assertEqual(baum["roots"]["bookmark_bar"]["children"][0]["children"][0]["url"], "https://a.test/")
        self.assertTrue((sicherung / "Login Data").exists())

    def test_zweimal_uebernehmen_verdoppelt_nichts(self):
        tmp, _ = self.lauf()
        u.anwenden(tmp, self.profil)
        _, bericht = self.lauf()
        self.assertIn("Passwörter: 0 neu, 2 doppelt", bericht)
        self.assertIn("Lesezeichen: 0 neu", bericht)
        self.assertIn("Verlauf: 0 Besuche neu", bericht)

    def vorhandenes(self, seite, name, wert, stand):
        with closing(sqlite3.connect(self.profil / "Default" / "Login Data")) as db, db:
            db.execute("INSERT INTO logins (origin_url, username_element, username_value, password_element,"
                       " password_value, signon_realm, date_created, blacklisted_by_user, scheme)"
                       " VALUES (?,'anderes_feld',?,'',?,?,?,0,0)",
                       (seite + "login", name, u.verschluesseln(wert, "test-ziel"), seite, stand))

    def gespeichert(self, name):
        return [u.entschluesseln(z["password_value"], "test-ziel")
                for z in u._zeilen(self.profil / "Default" / "Login Data", "SELECT * FROM logins")
                if z["username_value"] == name]

    def test_dublette_trotz_anderer_feldnamen_nur_einmal(self):
        self.vorhandenes("https://a.test/", "anna", b"eins", 1)
        tmp, bericht = self.lauf()
        self.assertIn("Passwörter: 1 neu, 1 doppelt", bericht)
        u.anwenden(tmp, self.profil)
        self.assertEqual(self.gespeichert("anna"), [b"eins"])

    def test_abweichend_aelteres_in_vdn_wird_ersetzt(self):
        self.vorhandenes("https://a.test/", "anna", b"alt", 0)
        tmp, bericht = self.lauf()
        self.assertIn("neueres Passwort übernommen: a.test (anna)", bericht)
        self.assertNotIn("eins", bericht)
        u.anwenden(tmp, self.profil)
        self.assertEqual(self.gespeichert("anna"), [b"eins"])

    def test_abweichend_neueres_in_vdn_bleibt(self):
        self.vorhandenes("https://a.test/", "anna", b"frisch", 99)
        tmp, bericht = self.lauf()
        self.assertIn("das in VDN ist neuer und bleibt: a.test (anna)", bericht)
        u.anwenden(tmp, self.profil)
        self.assertEqual(self.gespeichert("anna"), [b"frisch"])

    def test_notiz_kommt_mit(self):
        notizen = ("CREATE TABLE password_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, parent_id INTEGER NOT NULL,"
                   " key VARCHAR NOT NULL, value BLOB, date_created INTEGER NOT NULL, confidential INTEGER,"
                   " UNIQUE (parent_id, key));")
        quelle = self.heim / ".config" / "google-chrome" / "Default" / "Login Data For Account"
        for datei, befehle in ((quelle, [("INSERT INTO password_notes (parent_id, key, value, date_created)"
                                          " VALUES (1,'',?,1)", (u.verschluesseln(b"Merkzettel", "test-quelle"),))]),
                               (self.profil / "Default" / "Login Data", [])):
            anlegen(datei, notizen, *befehle)
        tmp, _ = self.lauf()
        u.anwenden(tmp, self.profil)
        zeilen = u._zeilen(self.profil / "Default" / "Login Data",
                           "SELECT n.value FROM password_notes n JOIN logins l ON l.id = n.parent_id"
                           " WHERE l.username_value = 'anna'")
        self.assertEqual([u.entschluesseln(z["value"], "test-ziel") for z in zeilen], [b"Merkzettel"])

    def test_falscher_eigener_schluessel_bricht_ab(self):
        with closing(sqlite3.connect(self.profil / "Default" / "Login Data")) as db, db:
            db.execute(*login("https://z.test/", "zoe", u.verschluesseln(b"vier", "ganz-anders")))
        _, bericht = self.lauf()
        self.assertIn("ABGEBROCHEN", bericht)

    def test_laufender_browser_wird_erkannt(self):
        self.assertFalse(u.laeuft(self.profil))
        os.symlink(f"rechner-{os.getpid()}", self.profil / "SingletonLock")
        self.assertTrue(u.laeuft(self.profil))


if __name__ == "__main__":
    unittest.main()
