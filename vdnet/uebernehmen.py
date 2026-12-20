"""Übernimmt Passwörter, Lesezeichen und Verlauf aus Chrome, Brave, Chromium und Firefox in das VDN-Profil.

Alles bleibt auf diesem Rechner. Passwörter werden nur im Speicher entschlüsselt und sofort mit dem Schlüssel von VDN
neu verschlüsselt; im Klartext landen sie in keiner Datei und in keiner Ausgabe. Gearbeitet wird zuerst auf einer Kopie
des Profils (daraus stammt die Vorschau), erst nach dem Ja wird sie zurückgelegt – vorher wandert der alte Stand in
einen Sicherungsordner."""
import base64
import configparser
import ctypes
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from .start import PROFIL

TEILE = {"passwoerter": "Passwörter", "lesezeichen": "Lesezeichen", "verlauf": "Verlauf"}
# Name, Ort unter ~/.config, Name des Schlüssels in KWallet, Name im Secret Service
CHROMIUM_ARTIG = (
    ("Google Chrome", "google-chrome", "Chrome", "chrome"),
    ("Brave", "BraveSoftware/Brave-Browser", "Brave", "brave"),
    ("Chromium", "chromium", "Chromium", "chromium"),
)
EPOCHE_1601 = 11_644_473_600  # Sekunden zwischen 1601 (Chromium-Zeit) und 1970
FESTE_ORDNER = {
    "bookmark_bar": ("Lesezeichenleiste", "1", "0bc5d13f-2cba-5d74-951f-3f233fe6c908"),
    "other": ("Weitere Lesezeichen", "2", "82b081ec-3dd3-529c-8475-ab6c344590dd"),
    "synced": ("Mobile Lesezeichen", "3", "4cf2e351-0e85-532b-bb37-df045d8f8d0f"),
}


@dataclass
class Quelle:
    browser: str
    profil: str
    ordner: Path
    kwallet: str = ""
    dienst: str = ""

    @property
    def firefox(self) -> bool:
        return self.browser == "Firefox"

    @property
    def titel(self) -> str:
        return f"{self.browser} – {self.profil}"


def quellen(heim: Path | None = None) -> list[Quelle]:
    """Alle Profile, aus denen es etwas zu holen gibt."""
    heim = heim or Path.home()
    funde = []
    for browser, ort, kwallet, dienst in CHROMIUM_ARTIG:
        wurzel = heim / ".config" / ort
        namen = {}
        try:
            stand = json.loads((wurzel / "Local State").read_text(encoding="utf-8"))
            namen = {k: v.get("name") or k for k, v in stand["profile"]["info_cache"].items()}
        except (OSError, ValueError, KeyError):
            pass
        for ordner in sorted([*wurzel.glob("Default"), *wurzel.glob("Profile *")]):
            funde.append(Quelle(browser, namen.get(ordner.name, ordner.name), ordner, kwallet, dienst))
    for wurzel in (heim / ".config" / "mozilla" / "firefox", heim / ".mozilla" / "firefox"):
        ini = configparser.ConfigParser(interpolation=None)
        ini.read(wurzel / "profiles.ini", encoding="utf-8")
        for abschnitt in ini.sections():
            eintrag = ini[abschnitt]
            if not abschnitt.startswith("Profile") or "Path" not in eintrag:
                continue
            ordner = wurzel / eintrag["Path"] if eintrag.get("IsRelative", "1") == "1" else Path(eintrag["Path"])
            if (ordner / "places.sqlite").exists():
                funde.append(Quelle("Firefox", eintrag.get("Name", ordner.name), ordner))
    return funde


# ---------------------------------------------------------------- Schlüssel

def _ausgabe(befehl: list[str]) -> str:
    try:
        r = subprocess.run(befehl, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.rstrip("\n") if r.returncode == 0 else ""


def schluesselbund(kwallet: str, dienst: str) -> str:
    """Das Geheimnis eines Browsers aus KWallet oder dem Secret Service; leer, wenn es keins gibt."""
    antwort = _ausgabe(["busctl", "--user", "call", "org.kde.kwalletd6", "/modules/kwalletd6",
                        "org.kde.KWallet", "localWallet"])
    tasche = antwort.split('"')[1] if antwort.count('"') >= 2 else "kdewallet"
    return (_ausgabe(["kwallet-query", "-f", f"{kwallet} Keys", "-r", f"{kwallet} Safe Storage", tasche])
            or _ausgabe(["secret-tool", "lookup", "application", dienst]))


def _aes(geheimnis: str):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    schluessel = hashlib.pbkdf2_hmac("sha1", geheimnis.encode(), b"saltysalt", 1, 16)
    return Cipher(algorithms.AES(schluessel), modes.CBC(b" " * 16))


def entschluesseln(wert: bytes, geheimnis: str) -> bytes | None:
    """Ein Passwortfeld von Chromium öffnen (v10 = fester Schlüssel, v11 = aus dem Schlüsselbund)."""
    if not wert:
        return b""
    kennung, rest = wert[:3], wert[3:]
    if kennung == b"v10":
        geheimnis = "peanuts"
    elif kennung != b"v11" or not geheimnis:
        return None
    if not rest or len(rest) % 16:
        return None
    d = _aes(geheimnis).decryptor()
    roh = d.update(rest) + d.finalize()
    n = roh[-1]
    if not 1 <= n <= 16 or roh[-n:] != bytes([n]) * n:
        return None
    try:
        roh[:-n].decode("utf-8")
    except UnicodeDecodeError:
        return None
    return roh[:-n]


def verschluesseln(klar: bytes, geheimnis: str) -> bytes:
    if not klar:
        return b""
    n = 16 - len(klar) % 16
    e = _aes(geheimnis or "peanuts").encryptor()
    return (b"v11" if geheimnis else b"v10") + e.update(klar + bytes([n]) * n) + e.finalize()


# ---------------------------------------------------------------- Datenbanken

def _abzug(datei: Path, nach: Path) -> Path | None:
    """Kopie einer Datenbank, damit der andere Browser dabei offen bleiben darf."""
    if not datei.exists():
        return None
    ziel = nach / f"{uuid.uuid4().hex}.db"
    shutil.copy2(datei, ziel)
    for anhang in ("-wal", "-journal"):
        nebenbei = datei.with_name(datei.name + anhang)
        if nebenbei.exists():
            shutil.copy2(nebenbei, ziel.with_name(ziel.name + anhang))
    return ziel


def _zeilen(datei: Path, sql: str) -> list[dict]:
    with closing(sqlite3.connect(datei)) as db:
        db.row_factory = sqlite3.Row
        return [dict(z) for z in db.execute(sql)]


def _einfuegen(db, tabelle: str, werte: dict) -> sqlite3.Cursor:
    """Nimmt nur die Spalten, die das Ziel kennt, und füllt Pflichtfelder ohne Vorgabe."""
    zeile = {}
    for _, name, art, pflicht, vorgabe, hauptschluessel in db.execute(f"PRAGMA table_info({tabelle})"):
        if hauptschluessel:
            continue
        if name in werte and not (pflicht and werte[name] is None):
            zeile[name] = werte[name]
        elif pflicht and vorgabe is None:
            art = art.upper()
            zeile[name] = b"" if "BLOB" in art else "" if ("CHAR" in art or "TEXT" in art) else 0
    spalten = ",".join(f'"{s}"' for s in zeile)
    return db.execute(f"INSERT OR IGNORE INTO {tabelle} ({spalten}) VALUES ({','.join('?' * len(zeile))})",
                      list(zeile.values()))


def _hat_tabelle(datei: Path, tabelle: str) -> bool:
    return bool(_zeilen(datei, f"SELECT 1 FROM sqlite_master WHERE type='table' AND name='{tabelle}'"))


# ---------------------------------------------------------------- Passwörter

def _chromium_logins(quelle: Quelle, tmp: Path, schluessel) -> tuple[list[dict], int]:
    geheimnis, zeilen, unlesbar = None, [], 0
    for name in ("Login Data", "Login Data For Account"):
        datei = _abzug(quelle.ordner / name, tmp)
        if not datei:
            continue
        notizen = {}
        if _hat_tabelle(datei, "password_notes"):
            for n in _zeilen(datei, "SELECT * FROM password_notes"):
                notizen.setdefault(n["parent_id"], []).append(n)
        for z in _zeilen(datei, "SELECT * FROM logins"):
            if geheimnis is None:
                geheimnis = schluessel(quelle.kwallet, quelle.dienst)
            klar = entschluesseln(z.get("password_value") or b"", geheimnis)
            if klar is None:
                unlesbar += 1
                continue
            z["password_value"] = klar
            z["_notizen"] = []
            for n in notizen.get(z.get("id"), []):
                text = entschluesseln(n.get("value") or b"", geheimnis)
                if text:
                    z["_notizen"].append({**n, "value": text})
            zeilen.append(z)
    return zeilen, unlesbar


class _SECItem(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint), ("data", ctypes.c_void_p), ("len", ctypes.c_uint)]


def _firefox_logins(quelle: Quelle, tmp: Path) -> tuple[list[dict], int]:
    """Firefox verschlüsselt mit NSS – dieselbe Bibliothek macht die Einträge wieder auf."""
    try:
        eintraege = json.loads((quelle.ordner / "logins.json").read_text(encoding="utf-8"))["logins"]
    except (OSError, ValueError, KeyError):
        return [], 0
    if not eintraege:
        return [], 0
    kopie = tmp / f"ff-{uuid.uuid4().hex}"
    kopie.mkdir()
    for name in ("cert9.db", "key4.db", "pkcs11.txt"):
        if (quelle.ordner / name).exists():
            shutil.copy2(quelle.ordner / name, kopie / name)
    nss = ctypes.CDLL("libnss3.so")
    if nss.NSS_Init(f"sql:{kopie}".encode()) != 0:
        return [], len(eintraege)

    def auf(text: str) -> str | None:
        roh = base64.b64decode(text)
        puffer = ctypes.create_string_buffer(roh, len(roh))
        rein, raus = _SECItem(0, ctypes.cast(puffer, ctypes.c_void_p), len(roh)), _SECItem(0, None, 0)
        if nss.PK11SDR_Decrypt(ctypes.byref(rein), ctypes.byref(raus), None) != 0:
            return None  # z. B. Hauptpasswort gesetzt
        try:
            return ctypes.string_at(raus.data, raus.len).decode("utf-8")
        finally:
            nss.SECITEM_ZfreeItem(ctypes.byref(raus), 0)

    zeilen, unlesbar = [], 0
    try:
        for e in eintraege:
            name, passwort = auf(e.get("encryptedUsername", "")), auf(e.get("encryptedPassword", ""))
            seite = e.get("hostname", "")
            if name is None or passwort is None or not seite.startswith(("http://", "https://")):
                unlesbar += 1
                continue
            bereich = e.get("httpRealm")
            zeilen.append({
                "origin_url": seite + "/", "action_url": e.get("formSubmitURL") or "",
                "username_element": e.get("usernameField") or "", "username_value": name,
                "password_element": e.get("passwordField") or "", "password_value": passwort.encode(),
                "signon_realm": f"{seite}/{bereich or ''}", "scheme": 1 if bereich else 0,
                "date_created": (e.get("timeCreated", 0) // 1000 + EPOCHE_1601) * 1_000_000,
                "date_password_modified": ((e.get("timePasswordChanged") or e.get("timeCreated", 0)) // 1000
                                           + EPOCHE_1601) * 1_000_000,
                "blacklisted_by_user": 0,
            })
    finally:
        nss.NSS_Shutdown()
    return zeilen, unlesbar


def _paar(z: dict) -> tuple:
    """Woran Dubletten erkannt werden: Seite und Benutzername. Die Feldnamen des Formulars zählen nicht,
    denn die heißen in Firefox und Chrome oft verschieden."""
    return (z["signon_realm"], z.get("username_value") or "", bool(z.get("blacklisted_by_user")))


def _stand(z: dict) -> int:
    return z.get("date_password_modified") or z.get("date_created") or 0


def _nennen(paare: list[tuple]) -> str:
    liste = [f"{seite.split('://', 1)[-1].rstrip('/')} ({name or 'ohne Benutzername'})" for seite, name, _ in paare]
    mehr = f" und {len(liste) - 8} weitere" if len(liste) > 8 else ""
    return ", ".join(liste[:8]) + mehr


def passwoerter(quelle: Quelle, ziel: Path, tmp: Path, schluessel) -> str:
    datei = ziel / "Login Data"
    if not datei.exists():
        return "Passwörter: im VDN-Profil fehlt die Datenbank – VDN einmal starten und wieder schließen"
    eigenes = schluessel("Chromium", "chromium")
    bestand: dict[tuple, list[dict]] = {}
    for z in _zeilen(datei, "SELECT rowid AS _zeile, * FROM logins"):
        klar = entschluesseln(z["password_value"] or b"", eigenes)
        if klar is None:
            return "Passwörter: ABGEBROCHEN – der Schlüssel von VDN passt nicht zu den vorhandenen Einträgen"
        z["password_value"] = klar
        bestand.setdefault(_paar(z), []).append(z)
    zeilen, unlesbar = (_firefox_logins if quelle.firefox else
                        lambda q, t: _chromium_logins(q, t, schluessel))(quelle, tmp)
    mit_notizen = _hat_tabelle(datei, "password_notes")
    neu = gleich = 0
    ersetzt, behalten = [], []
    with closing(sqlite3.connect(datei)) as db, db:
        for z in zeilen:
            paar = _paar(z)
            vorhanden = bestand.get(paar, [])
            if any(v["password_value"] == z["password_value"] for v in vorhanden):
                gleich += 1
            elif vorhanden:  # gleiche Anmeldung, anderes Passwort: das zuletzt geänderte gilt
                if _stand(z) <= max(map(_stand, vorhanden)):
                    behalten.append(paar)
                    continue
                for v in vorhanden:
                    db.execute("UPDATE logins SET password_value = ? WHERE rowid = ?",
                               (verschluesseln(z["password_value"], eigenes), v["_zeile"]))
                    if "date_password_modified" in v:
                        db.execute("UPDATE logins SET date_password_modified = ? WHERE rowid = ?",
                                   (_stand(z), v["_zeile"]))
                    v.update(password_value=z["password_value"], date_password_modified=_stand(z))
                ersetzt.append(paar)
            else:
                eingefuegt = _einfuegen(db, "logins",
                                        {**z, "password_value": verschluesseln(z["password_value"], eigenes)})
                if not eingefuegt.rowcount:
                    gleich += 1
                    continue
                neu += 1
                bestand[paar] = [{**z, "_zeile": eingefuegt.lastrowid}]
                if mit_notizen:
                    for n in z.get("_notizen", []):
                        _einfuegen(db, "password_notes", {**n, "parent_id": eingefuegt.lastrowid,
                                                          "value": verschluesseln(n["value"], eigenes)})
    text = f"Passwörter: {neu} neu, {gleich} doppelt (nur einmal übernommen)"
    if unlesbar:
        text += f", {unlesbar} NICHT lesbar"
    if ersetzt:
        text += f"\n    Abweichend, neueres Passwort übernommen: {_nennen(ersetzt)}"
    if behalten:
        text += f"\n    Abweichend, das in VDN ist neuer und bleibt: {_nennen(behalten)}"
    return text


# ---------------------------------------------------------------- Lesezeichen

def _ordner(name: str, nummer: str, kennung: str) -> dict:
    return {"children": [], "date_added": "0", "date_modified": "0", "guid": kennung, "id": nummer,
            "name": name, "type": "folder"}


def _firefox_lesezeichen(quelle: Quelle, tmp: Path) -> dict:
    datei = _abzug(quelle.ordner / "places.sqlite", tmp)
    if not datei:
        return {}
    zeilen = _zeilen(datei, "SELECT b.id, b.type, b.parent, b.title, b.guid, p.url FROM moz_bookmarks b "
                            "LEFT JOIN moz_places p ON p.id = b.fk ORDER BY b.parent, b.position")
    kinder = {}
    for z in zeilen:
        kinder.setdefault(z["parent"], []).append(z)

    def bauen(eltern: int) -> list[dict]:
        liste = []
        for z in kinder.get(eltern, []):
            if z["type"] == 2:
                liste.append({"type": "folder", "name": z["title"] or "Ordner", "children": bauen(z["id"])})
            elif z["type"] == 1 and (z["url"] or "").startswith(("http://", "https://", "file:")):
                liste.append({"type": "url", "name": z["title"] or z["url"], "url": z["url"]})
        return liste

    wurzeln = {"toolbar_____": "bookmark_bar", "menu________": "other", "unfiled_____": "other", "mobile______": "synced"}
    ergebnis = {}
    for z in zeilen:
        if z["guid"] in wurzeln:
            ergebnis.setdefault(wurzeln[z["guid"]], []).extend(bauen(z["id"]))
    return ergebnis


def _chromium_lesezeichen(quelle: Quelle) -> dict:
    ergebnis = {}
    for name in ("Bookmarks", "AccountBookmarks"):
        try:
            wurzeln = json.loads((quelle.ordner / name).read_text(encoding="utf-8"))["roots"]
        except (OSError, ValueError, KeyError):
            continue
        for k in FESTE_ORDNER:
            ergebnis.setdefault(k, []).extend(wurzeln.get(k, {}).get("children", []))
    return ergebnis


def baum_mischen(baum: dict, herkunft: dict) -> int:
    """Ergänzt im Baum, was in herkunft (je fester Ordner eine Liste) noch fehlt; liefert die Zahl neuer Adressen."""
    def hoechste(knoten: dict) -> int:
        return max([int(knoten.get("id", 0)), *map(hoechste, knoten.get("children", []))])

    nummer = max([3, *map(hoechste, baum["roots"].values())])
    neu = 0

    def mischen(wohin: dict, kinder: list[dict]) -> None:
        nonlocal nummer, neu
        for k in kinder:
            vorhanden = wohin.setdefault("children", [])
            if k.get("type") == "url":
                if any(v.get("url") == k.get("url") for v in vorhanden):
                    continue
                nummer += 1
                neu += 1
                vorhanden.append({"date_added": k.get("date_added", "0"), "guid": str(uuid.uuid4()),
                                  "id": str(nummer), "name": k.get("name", ""), "type": "url", "url": k["url"]})
            else:
                ordner = next((v for v in vorhanden
                               if v.get("type") == "folder" and v.get("name") == k.get("name")), None)
                if ordner is None:
                    nummer += 1
                    ordner = _ordner(k.get("name", ""), str(nummer), str(uuid.uuid4()))
                    vorhanden.append(ordner)
                mischen(ordner, k.get("children", []))

    for schluessel, kinder in herkunft.items():
        mischen(baum["roots"].setdefault(schluessel, _ordner(*FESTE_ORDNER[schluessel])), kinder)
    return neu


def lesezeichen(quelle: Quelle, ziel: Path, tmp: Path) -> str:
    datei = ziel / "Bookmarks"
    if datei.exists():
        baum = json.loads(datei.read_text(encoding="utf-8"))
    else:
        baum = {"roots": {k: _ordner(*v) for k, v in FESTE_ORDNER.items()}, "version": 1}
    herkunft = _firefox_lesezeichen(quelle, tmp) if quelle.firefox else _chromium_lesezeichen(quelle)

    neu = baum_mischen(baum, herkunft)
    baum.pop("checksum", None)
    datei.write_text(json.dumps(baum, ensure_ascii=False, indent=1), encoding="utf-8")
    return f"Lesezeichen: {neu} neu"


# ---------------------------------------------------------------- Verlauf

def verlauf(quelle: Quelle, ziel: Path, tmp: Path) -> str:
    datei = ziel / "History"
    if not datei.exists():
        return "Verlauf: im VDN-Profil fehlt die Datenbank – VDN einmal starten und wieder schließen"
    herkunft = _abzug(quelle.ordner / ("places.sqlite" if quelle.firefox else "History"), tmp)
    if not herkunft:
        return "Verlauf: nichts da"
    if quelle.firefox:
        seiten = _zeilen(herkunft, "SELECT id, url, title, visit_count, hidden FROM moz_places "
                                   "WHERE url LIKE 'http%' AND visit_count > 0")
        besuche = _zeilen(herkunft, "SELECT place_id AS url, visit_date, visit_type FROM moz_historyvisits")
        for b in besuche:
            b["visit_time"] = (b["visit_date"] or 0) + EPOCHE_1601 * 1_000_000
            b["transition"] = 805306369 if b["visit_type"] == 2 else 805306368  # getippt / Link
    else:
        seiten = _zeilen(herkunft, "SELECT * FROM urls")
        besuche = _zeilen(herkunft, "SELECT * FROM visits")
    letzte = {}
    for b in besuche:
        letzte[b["url"]] = max(letzte.get(b["url"], 0), b["visit_time"])

    neu = 0
    with closing(sqlite3.connect(datei)) as db, db:
        bekannt = {url: nummer for nummer, url in db.execute("SELECT id, url FROM urls")}
        schon = set(db.execute("SELECT url, visit_time FROM visits"))
        nummern = {}
        for s in seiten:
            if s["url"] not in bekannt:
                werte = {**s, "title": s.get("title") or "", "typed_count": s.get("typed_count", 0),
                         "last_visit_time": s.get("last_visit_time") or letzte.get(s["id"], 0),
                         "visit_count": s.get("visit_count") or 0}
                bekannt[s["url"]] = _einfuegen(db, "urls", werte).lastrowid
            nummern[s["id"]] = bekannt[s["url"]]
        for b in besuche:
            nummer = nummern.get(b["url"])
            if nummer is None or (nummer, b["visit_time"]) in schon:
                continue
            schon.add((nummer, b["visit_time"]))
            _einfuegen(db, "visits", {**b, "url": nummer, "from_visit": 0, "opener_visit": 0})
            db.execute("UPDATE urls SET last_visit_time = max(last_visit_time, ?) WHERE id = ?",
                       (b["visit_time"], nummer))
            neu += 1
    return f"Verlauf: {neu} Besuche neu"


# ---------------------------------------------------------------- Ablauf

ZIELDATEIEN = ("Login Data", "Bookmarks", "History")


def laeuft(profil: Path = PROFIL) -> bool:
    """Läuft gerade ein VDN mit diesem Profil? (SingletonLock zeigt auf „rechner-PID“.)"""
    try:
        pid = int(os.readlink(profil / "SingletonLock").rsplit("-", 1)[1])
    except (OSError, ValueError, IndexError):
        return False
    return Path(f"/proc/{pid}").exists()


def vorbereiten(auswahl: list[Quelle], teile: list[str], tmp: Path, profil: Path = PROFIL,
                schluessel=schluesselbund) -> list[str]:
    """Führt die Übernahme auf einer Kopie in tmp/neu aus und liefert den Bericht."""
    neu = tmp / "neu"
    neu.mkdir(mode=0o700)
    for name in ZIELDATEIEN:
        if (profil / "Default" / name).exists():
            shutil.copy2(profil / "Default" / name, neu / name)
    bericht = []
    for quelle in auswahl:
        bericht.append(quelle.titel)
        for teil in teile:
            try:
                if teil == "passwoerter":
                    zeile = passwoerter(quelle, neu, tmp, schluessel)
                elif teil == "lesezeichen":
                    zeile = lesezeichen(quelle, neu, tmp)
                else:
                    zeile = verlauf(quelle, neu, tmp)
            except (OSError, sqlite3.Error, ValueError, KeyError, ImportError) as fehler:
                zeile = f"{TEILE[teil]}: Fehler – {type(fehler).__name__}: {fehler}"
            bericht.append("  " + zeile)
    return bericht


def anwenden(tmp: Path, profil: Path = PROFIL) -> Path:
    """Sichert den bisherigen Stand und legt die vorbereiteten Dateien ins Profil."""
    sicherung = profil / f"Sicherung-{time.strftime('%Y%m%d-%H%M%S')}"
    sicherung.mkdir(mode=0o700)
    ziel = profil / "Default"
    ziel.mkdir(exist_ok=True)
    for name in ZIELDATEIEN:
        if not (tmp / "neu" / name).exists():
            continue
        if (ziel / name).exists():
            shutil.copy2(ziel / name, sicherung / name)
        (ziel / f"{name}-journal").unlink(missing_ok=True)
        shutil.copy2(tmp / "neu" / name, ziel / name)
    return sicherung


# ---------------------------------------------------------------- Oberfläche

def _dialog(*args: str) -> tuple[bool, str]:
    r = subprocess.run(["kdialog", "--title", "Visual Death Net – Übernehmen", *args], capture_output=True, text=True)
    return r.returncode == 0, r.stdout.strip()


def _haken(frage: str, punkte: list[tuple[str, str]], vorab: bool) -> list[str]:
    if shutil.which("kdialog") and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        liste = [x for k, t in punkte for x in (k, t, "on" if vorab else "off")]
        ok, text = _dialog("--separate-output", "--checklist", frage, *liste)
        return text.split() if ok else []
    print(frage)
    for k, t in punkte:
        print(f"  {k}: {t}")
    return input("Nummern bzw. Namen, durch Leerzeichen getrennt: ").split()


def _frage(text: str) -> bool:
    if shutil.which("kdialog") and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        return _dialog("--yesno", text)[0]
    return input(f"{text}\n[j/N] ").strip().lower() == "j"


def _melden(text: str) -> None:
    print(text)
    if shutil.which("kdialog") and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        _dialog("--msgbox", text)


def kommandozeile() -> int:
    funde = quellen()
    if not funde:
        _melden("Keine anderen Browser-Profile gefunden.")
        return 1
    nummern = _haken("Woraus soll übernommen werden?", [(str(i), q.titel) for i, q in enumerate(funde)], False)
    auswahl = [funde[int(n)] for n in nummern if n.isdigit() and int(n) < len(funde)]
    if not auswahl:
        return 0
    teile = [t for t in _haken("Was soll mit?", list(TEILE.items()), True) if t in TEILE]
    if not teile:
        return 0
    while laeuft():
        if not _frage("Visual Death Net läuft noch. Bitte alle Fenster schließen.\n\nIst es zu?"):
            return 0
    with tempfile.TemporaryDirectory(prefix="vdn-") as ordner:
        tmp = Path(ordner)
        bericht = "\n".join(vorbereiten(auswahl, teile, tmp))
        print(bericht)
        if not _frage(f"{bericht}\n\nSo übernehmen?"):
            return 0
        if laeuft():
            _melden("Visual Death Net wurde inzwischen gestartet – nichts geändert.")
            return 1
        sicherung = anwenden(tmp)
    _melden(f"Übernommen.\nDer alte Stand liegt in {sicherung}")
    return 0
