"""Abgleich zwischen Rechnern: Passwörter, Lesezeichen und Kacheln der Startseite.

Der Stand verlässt den Rechner nur als eine Datei, verschlüsselt mit einem Kennwort, das nur du kennst
(scrypt + AES-256-GCM). Ablagen: ein Ordner, den PlexCloud abgleicht (AWS), und/oder ein S3-Speicher wie Garage auf
dem Proxmox. Zusammengeführt wird immer ergänzend; bei Passwörtern gewinnt die neuere Änderung. Gelöschtes wird nicht
weitergereicht."""
import base64
import gzip
import hashlib
import hmac
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import uebernehmen as u
from .start import PROFIL

MARKE = b"VDNSYNC1"
DATEI = "vdn-sync.vdn"
EINDEUTIG = ("origin_url", "username_element", "username_value", "password_element", "signon_realm")
PLEX_ORDNER = Path.home() / "Dokumente" / "Visual Death Net"
BUCKET = "vdn-sync"
MIN_KENNWORT = 10


# ---------------------------------------------------------------- Geheimnisse (KWallet über den Secret Service)

def geheim_lesen(name: str) -> str:
    return u._ausgabe(["secret-tool", "lookup", "application", "vdn-sync", "name", name])


def geheim_speichern(name: str, wert: str) -> bool:
    r = subprocess.run(["secret-tool", "store", f"--label=Visual Death Net Abgleich ({name})",
                        "application", "vdn-sync", "name", name], input=wert, text=True, capture_output=True, timeout=60)
    return r.returncode == 0


# ---------------------------------------------------------------- Verpackung

def _schluessel(kennwort: str, salz: bytes) -> bytes:
    return hashlib.scrypt(kennwort.encode(), salt=salz, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)


def packen(daten: dict, kennwort: str) -> bytes:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salz, einmalig = os.urandom(16), os.urandom(12)
    klar = gzip.compress(json.dumps(daten, sort_keys=True).encode())
    return MARKE + salz + einmalig + AESGCM(_schluessel(kennwort, salz)).encrypt(einmalig, klar, MARKE)


def auspacken(blob: bytes, kennwort: str) -> dict:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not blob.startswith(MARKE) or len(blob) < 52:
        raise ValueError("keine VDN-Abgleichdatei")
    salz, einmalig, rest = blob[8:24], blob[24:36], blob[36:]
    try:
        klar = AESGCM(_schluessel(kennwort, salz)).decrypt(einmalig, rest, MARKE)
    except InvalidTag:
        raise ValueError("Kennwort falsch oder Datei beschädigt") from None
    return json.loads(gzip.decompress(klar))


# ---------------------------------------------------------------- Ablagen

class Ordner:
    def __init__(self, pfad: Path, name: str = "PlexCloud"):
        self.pfad, self.name = Path(pfad) / DATEI, name

    def holen(self) -> bytes | None:
        try:
            return self.pfad.read_bytes()
        except FileNotFoundError:
            return None

    def ablegen(self, blob: bytes) -> None:
        self.pfad.parent.mkdir(parents=True, exist_ok=True)
        halb = self.pfad.with_suffix(".part")  # .part überträgt PlexCloud nicht
        halb.write_bytes(blob)
        halb.replace(self.pfad)


class S3:
    """Gerade so viel S3 (Signatur V4, Pfad-Stil), wie man zum Holen und Ablegen einer Datei braucht."""

    def __init__(self, endpunkte: list[str], bucket: str, kennung: str, geheimnis: str, region: str = "garage",
                 name: str = "Proxmox", frist: float = 6.0):
        self.endpunkte, self.bucket, self.region, self.name, self.frist = list(endpunkte), bucket, region, name, frist
        self.kennung, self.geheimnis = kennung, geheimnis

    def kopf(self, methode: str, endpunkt: str, daten: bytes, jetzt: datetime) -> tuple[str, dict]:
        pfad = f"/{self.bucket}/{DATEI}"
        host = endpunkt.split("://", 1)[1].rstrip("/")
        zeit, tag = jetzt.strftime("%Y%m%dT%H%M%SZ"), jetzt.strftime("%Y%m%d")
        summe = hashlib.sha256(daten).hexdigest()
        namen = "host;x-amz-content-sha256;x-amz-date"
        anfrage = "\n".join([methode, pfad, "",
                             f"host:{host}\nx-amz-content-sha256:{summe}\nx-amz-date:{zeit}\n", namen, summe])
        bereich = f"{tag}/{self.region}/s3/aws4_request"
        text = "\n".join(["AWS4-HMAC-SHA256", zeit, bereich, hashlib.sha256(anfrage.encode()).hexdigest()])
        k = f"AWS4{self.geheimnis}".encode()
        for teil in (tag, self.region, "s3", "aws4_request"):
            k = hmac.new(k, teil.encode(), hashlib.sha256).digest()
        unterschrift = hmac.new(k, text.encode(), hashlib.sha256).hexdigest()
        return endpunkt.rstrip("/") + pfad, {
            "x-amz-date": zeit, "x-amz-content-sha256": summe,
            "Authorization": f"AWS4-HMAC-SHA256 Credential={self.kennung}/{bereich}, "
                             f"SignedHeaders={namen}, Signature={unterschrift}"}

    def _anfrage(self, methode: str, daten: bytes = b"") -> bytes | None:
        letzter = OSError("keine Adresse eingetragen")
        for endpunkt in self.endpunkte:  # erst im Heimnetz, dann die Adresse von außen
            url, kopf = self.kopf(methode, endpunkt, daten, datetime.now(timezone.utc))
            kopf["User-Agent"] = "VisualDeathNet"  # die Standardkennung von Python weist Cloudflare ab
            anfrage = urllib.request.Request(url, data=daten if methode == "PUT" else None, headers=kopf,
                                             method=methode)
            try:
                with urllib.request.urlopen(anfrage, timeout=self.frist) as antwort:
                    return antwort.read()
            except urllib.error.HTTPError as fehler:
                if methode == "GET" and fehler.code == 404:
                    return None
                raise OSError(f"Speicher antwortet mit HTTP {fehler.code}") from None
            except (urllib.error.URLError, TimeoutError, OSError) as fehler:
                letzter = OSError(f"nicht erreichbar ({getattr(fehler, 'reason', fehler)})")
        raise letzter

    def holen(self) -> bytes | None:
        return self._anfrage("GET")

    def ablegen(self, blob: bytes) -> None:
        self._anfrage("PUT", blob)


# ---------------------------------------------------------------- Lokaler Stand

def _b64(wert: bytes) -> str:
    return base64.b64encode(wert).decode()


def _kachel_ordner(profil: Path) -> Path | None:
    """Wo Chromium die Kacheln der Startseite ablegt (die Kennung hängt am Installationsort)."""
    for name in ("Secure Preferences", "Preferences"):
        try:
            stand = json.loads((profil / "Default" / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for kennung, eintrag in stand.get("extensions", {}).get("settings", {}).items():
            if str(eintrag.get("path", "")).endswith("erweiterungen/startseite"):
                return profil / "Default" / "Local Extension Settings" / kennung
    return None


def _kacheln_lesen(ordner: Path | None) -> dict:
    if not ordner or not ordner.is_dir():
        return {}
    return {d.name: _b64(d.read_bytes()) for d in sorted(ordner.iterdir()) if d.is_file() and d.name != "LOCK"}


def _summe(wert) -> str:
    return hashlib.sha256(json.dumps(wert, sort_keys=True).encode()).hexdigest()


def sammeln(profil: Path, tmp: Path, schluessel) -> dict:
    daten = {"logins": [], "lesezeichen": {}, "kacheln": _kacheln_lesen(_kachel_ordner(profil))}
    datei = u._abzug(profil / "Default" / "Login Data", tmp)
    if datei:
        eigenes = schluessel("Chromium", "chromium")
        for z in u._zeilen(datei, "SELECT * FROM logins"):
            klar = u.entschluesseln(z.get("password_value") or b"", eigenes)
            if klar is None:
                raise ValueError("der Schlüssel von VDN passt nicht zu den gespeicherten Passwörtern")
            z["password_value"] = klar
            z.pop("id", None)
            daten["logins"].append({k: {"b": _b64(v)} if isinstance(v, bytes) else v for k, v in z.items()})
    try:
        wurzeln = json.loads((profil / "Default" / "Bookmarks").read_text(encoding="utf-8"))["roots"]
        daten["lesezeichen"] = {k: _nackt(wurzeln.get(k, {}).get("children", [])) for k in u.FESTE_ORDNER}
    except FileNotFoundError:
        pass
    return daten


def _nackt(kinder: list[dict]) -> list[dict]:
    """Nur Name, Art, Adresse und Inhalt – Nummern und Zeiten sind auf jedem Rechner anders."""
    return [{"type": "url", "name": k.get("name", ""), "url": k["url"]} if k.get("type") == "url"
            else {"type": "folder", "name": k.get("name", ""), "children": _nackt(k.get("children", []))}
            for k in kinder]


# ---------------------------------------------------------------- Zusammenführen

def _login_marke(z: dict) -> tuple:
    return tuple(z.get(f) or "" for f in EINDEUTIG)


def zusammenfuehren(eigen: dict, fremde: list[dict], zuletzt_kacheln: str) -> dict:
    logins = {}
    for stand in [eigen, *fremde]:
        for z in stand.get("logins", []):
            bisher = logins.get(_login_marke(z))
            if bisher is None or (z.get("date_password_modified") or 0) > (bisher.get("date_password_modified") or 0):
                logins[_login_marke(z)] = z

    baum = {"roots": {k: u._ordner(*v) for k, v in u.FESTE_ORDNER.items()}}
    for stand in [eigen, *fremde]:
        u.baum_mischen(baum, stand.get("lesezeichen", {}))

    # Kacheln lassen sich nicht mischen: hat dieser Rechner sie seit dem letzten Mal geändert, gelten seine.
    kacheln = eigen.get("kacheln") or {}
    if not kacheln or _summe(kacheln) == zuletzt_kacheln:
        kacheln = next((s["kacheln"] for s in fremde
                        if s.get("kacheln") and _summe(s["kacheln"]) != zuletzt_kacheln), kacheln)
    return {"logins": [logins[m] for m in sorted(logins)],
            "lesezeichen": {k: _nackt(baum["roots"][k]["children"]) for k in u.FESTE_ORDNER},
            "kacheln": kacheln}


def einspielen(daten: dict, eigen: dict, profil: Path, tmp: Path, schluessel) -> int:
    """Schreibt den gemeinsamen Stand ins Profil (VDN muss zu sein). Liefert die Zahl der Änderungen."""
    neu = tmp / "neu"
    neu.mkdir(mode=0o700, exist_ok=True)
    default = profil / "Default"
    default.mkdir(parents=True, exist_ok=True)
    aenderungen = 0

    hier = {_login_marke(z): z for z in eigen["logins"]}
    anders = [z for z in daten["logins"] if hier.get(_login_marke(z)) != z]
    if anders and (default / "Login Data").exists():
        eigenes = schluessel("Chromium", "chromium")
        shutil.copy2(default / "Login Data", neu / "Login Data")
        with closing(sqlite3.connect(neu / "Login Data")) as db, db:
            for z in anders:
                werte = {k: base64.b64decode(v["b"]) if isinstance(v, dict) else v for k, v in z.items()}
                werte["password_value"] = u.verschluesseln(werte.get("password_value") or b"", eigenes)
                if _login_marke(z) in hier:
                    wo = " AND ".join(f"IFNULL({f},'') = ?" for f in EINDEUTIG)
                    db.execute(f"UPDATE logins SET password_value = ?, date_password_modified = ? WHERE {wo}",
                               [werte["password_value"], werte.get("date_password_modified") or 0, *_login_marke(z)])
                    aenderungen += 1
                else:
                    aenderungen += u._einfuegen(db, "logins", werte).rowcount

    datei = default / "Bookmarks"
    baum = (json.loads(datei.read_text(encoding="utf-8")) if datei.exists()
            else {"roots": {k: u._ordner(*v) for k, v in u.FESTE_ORDNER.items()}, "version": 1})
    dazu = u.baum_mischen(baum, daten["lesezeichen"])
    if dazu:
        baum.pop("checksum", None)
        (neu / "Bookmarks").write_text(json.dumps(baum, ensure_ascii=False, indent=1), encoding="utf-8")
        aenderungen += dazu

    ordner = _kachel_ordner(profil)
    kacheln_neu = bool(ordner and daten["kacheln"] and daten["kacheln"] != eigen["kacheln"])

    if (neu / "Login Data").exists() or (neu / "Bookmarks").exists():
        u.anwenden(tmp, profil)
        _aufraeumen(profil)
    if kacheln_neu:
        shutil.rmtree(ordner, ignore_errors=True)
        ordner.mkdir(parents=True)
        for name, inhalt in daten["kacheln"].items():
            (ordner / Path(name).name).write_bytes(base64.b64decode(inhalt))
        aenderungen += 1
    return aenderungen


def _aufraeumen(profil: Path, behalten: int = 5) -> None:
    for alt in sorted(profil.glob("Sicherung-*"))[:-behalten]:
        shutil.rmtree(alt, ignore_errors=True)


# ---------------------------------------------------------------- Ablauf

def abgleichen(ablagen: list, kennwort: str, profil: Path = PROFIL, schluessel=u.schluesselbund) -> list[str]:
    bericht, fremde, staende, erreicht = [], [], {}, []
    for ablage in ablagen:
        try:
            blob = ablage.holen()
            stand = auspacken(blob, kennwort) if blob else None
        except (OSError, ValueError) as fehler:
            bericht.append(f"{ablage.name}: {fehler}")
            continue  # nicht gelesen heißt auch: nicht überschreiben
        erreicht.append(ablage)
        if stand:
            fremde.append(stand)
            staende[ablage.name] = _summe(stand)
    if not erreicht:
        return bericht + ["Nichts abgeglichen."]

    merkzettel = profil / "sync-stand.json"
    try:
        zuletzt = json.loads(merkzettel.read_text(encoding="utf-8")).get("kacheln", "")
    except (OSError, ValueError):
        zuletzt = ""

    with tempfile.TemporaryDirectory(prefix="vdn-sync-") as ordner:
        tmp = Path(ordner)
        eigen = sammeln(profil, tmp, schluessel)
        daten = zusammenfuehren(eigen, fremde, zuletzt)
        if u.laeuft(profil):
            bericht.append("VDN läuft: Neues von anderen Rechnern kommt beim nächsten Start dazu.")
        else:
            bericht.append(f"Hier übernommen: {einspielen(daten, eigen, profil, tmp, schluessel)} Änderungen")
            if not daten["kacheln"] or _kachel_ordner(profil):
                merkzettel.write_text(json.dumps({"kacheln": _summe(daten["kacheln"]), "zeit": int(time.time())}))

    for ablage in erreicht:
        if staende.get(ablage.name) == _summe(daten):
            bericht.append(f"{ablage.name}: aktuell")
            continue
        try:
            ablage.ablegen(packen(daten, kennwort))
            bericht.append(f"{ablage.name}: hochgeladen ({len(daten['logins'])} Passwörter)")
        except OSError as fehler:
            bericht.append(f"{ablage.name}: {fehler}")
    return bericht


# ---------------------------------------------------------------- Einrichtung

def einstellungen(profil: Path = PROFIL) -> dict:
    try:
        return json.loads((profil / "sync.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ablagen_bauen(e: dict) -> list:
    liste = []
    if "plexcloud" in e.get("ablagen", []):
        liste.append(Ordner(Path(e.get("ordner") or PLEX_ORDNER)))
    if "proxmox" in e.get("ablagen", []):
        kennung, _, geheimnis = geheim_lesen("s3").partition(":")
        if geheimnis:
            liste.append(S3(e.get("endpunkte") or [], e.get("bucket") or BUCKET, kennung, geheimnis))
    return liste


def beim_start() -> None:
    """Vor dem Öffnen des Browsers abgleichen. Darf den Start nie verhindern."""
    e = einstellungen()
    if not e.get("ablagen") or u.laeuft(PROFIL):
        return
    try:
        print("\n".join(abgleichen(ablagen_bauen(e), geheim_lesen("kennwort"))))
    except Exception as fehler:  # noqa: BLE001 – der Browser soll in jedem Fall starten
        print(f"Abgleich übersprungen: {type(fehler).__name__}: {fehler}")


def einrichten() -> int:
    auswahl = u._haken("Wohin soll abgeglichen werden?",
                       [("plexcloud", "PlexCloud (AWS)"), ("proxmox", "Proxmox / eigener S3-Speicher")], True)
    if not auswahl:
        return 0
    r = subprocess.run(["kdialog", "--title", "Visual Death Net – Abgleich", "--newpassword",
                        f"Kennwort für den Abgleich (mindestens {MIN_KENNWORT} Zeichen).\n"
                        "Auf allen Rechnern dasselbe. Ohne dieses Kennwort kommt niemand an die Daten – auch du nicht."],
                       capture_output=True, text=True)
    kennwort = r.stdout.rstrip("\n")
    if r.returncode != 0:
        return 0
    if len(kennwort) < MIN_KENNWORT:
        u._melden(f"Zu kurz – mindestens {MIN_KENNWORT} Zeichen. Nichts geändert.")
        return 1
    e = {"ordner": str(PLEX_ORDNER), "bucket": BUCKET, **einstellungen(), "ablagen": auswahl}
    if "proxmox" in auswahl and not e.get("endpunkte"):
        ok, text = u._dialog("--inputbox", "Adresse(n) des S3-Speichers, durch Leerzeichen getrennt:")
        e["endpunkte"] = text.split()
        if not ok or not all(a.startswith(("http://", "https://")) for a in e["endpunkte"]) or not e["endpunkte"]:
            return 0
    if "proxmox" in auswahl and not geheim_lesen("s3"):
        ok, kennung = u._dialog("--inputbox", "S3-Zugangsschlüssel (Key ID):")
        r = subprocess.run(["kdialog", "--password", "Geheimer S3-Schlüssel:"], capture_output=True, text=True)
        if not ok or r.returncode or not geheim_speichern("s3", f"{kennung}:{r.stdout.rstrip()}"):
            return 0
    if not geheim_speichern("kennwort", kennwort):
        u._melden("Das Kennwort ließ sich nicht im Passwortspeicher ablegen.")
        return 1
    PROFIL.mkdir(parents=True, exist_ok=True)
    (PROFIL / "sync.json").write_text(json.dumps(e, indent=2), encoding="utf-8")
    u._melden("\n".join(abgleichen(ablagen_bauen(e), kennwort)))
    return 0


def kommandozeile() -> int:
    e = einstellungen()
    if not e.get("ablagen"):
        return einrichten()
    u._melden("\n".join(abgleichen(ablagen_bauen(e), geheim_lesen("kennwort"))))
    return 0
