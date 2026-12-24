"""Selbst-Update auf das neueste GitHub-Release.

Git-Ordner: das Release-Tag holen und nur vorwärts übernehmen (eigene Änderungen werden nie überschrieben).
Entpacktes Paket: laden, Prüfsumme vergleichen, Programmordner ersetzen. Die Prüfsumme stammt aus demselben
Release und schützt vor kaputten Downloads, nicht vor einem übernommenen GitHub-Konto.
"""
import hashlib
import io
import json
import os
import sys
import time
import shutil
import subprocess
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from . import VERSION

REPO = "peter1965p/visual-death-net"
NEUESTES = f"https://api.github.com/repos/{REPO}/releases/latest"
PAKET = "VisualDeathNet-Linux.tar.gz"
SUMMEN = "SHA256SUMS.txt"
ORT = Path(__file__).resolve().parent.parent


def nummer(text: str) -> tuple:
    return tuple(int(t) for t in "".join(c if c.isdigit() else " " for c in text).split())


MANIFEST = "https://vd-downloads.paeffgen.workers.dev/versionen.json"      # Versionsliste, die jedes Release mitschreibt


class _KeineWeiterleitung(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None


def tag_per_weiterleitung(repo: str = REPO, frist: int = 15) -> str:
    """Neueste Version über github.com/<repo>/releases/latest (Weiterleitung auf …/tag/vX). Anders als die API
    (60 Anfragen pro Stunde und Netzadresse) ist das praktisch nicht begrenzt. „“ = unbekannt."""
    anfrage = urllib.request.Request(f"https://github.com/{repo}/releases/latest", method="HEAD", headers={"User-Agent": "VisualDeath"})
    try:
        urllib.request.build_opener(_KeineWeiterleitung).open(anfrage, timeout=frist)
    except urllib.error.HTTPError as e:
        ziel = e.headers.get("Location", "") if e.code in (301, 302, 303, 307, 308) else ""
        return ziel.rsplit("/tag/", 1)[1] if "/tag/" in ziel else ""
    except OSError:
        return ""
    return ""


def release_angaben(holen, tag: str = "") -> dict:
    """API-förmige Angaben (tag_name, body, assets) zum neuesten Release. Erst die Versionsliste, die API nur im Notfall."""
    try:
        eintrag = json.loads(holen(MANIFEST)).get(REPO)
        if isinstance(eintrag, dict) and (not tag or eintrag.get("tag_name", "").lstrip("v") == tag.lstrip("v")):
            return eintrag
    except (OSError, ValueError, AttributeError):
        pass
    return json.loads(holen(NEUESTES))


def laden(url: str, frist: int = 60) -> bytes:
    anfrage = urllib.request.Request(url, headers={"User-Agent": "VisualDeathNet"})
    with urllib.request.urlopen(anfrage, timeout=frist) as r:
        return r.read()


def pruefen(holen=laden, version: str = VERSION, tag_holen=None) -> dict | None:
    """Angaben zur neueren Version oder None. Wirft bei Netzfehlern. Normalfall ohne GitHub-API: Weiterleitung, dann Versionsliste."""
    if tag_holen is None:      # mit eigenem `holen` (Tests) gibt es keine Weiterleitungsabfrage
        tag_holen = tag_per_weiterleitung if holen is laden else (lambda: "")
    tag = tag_holen()
    if tag and nummer(tag) <= nummer(version):
        return None            # aktuell – ohne einen Aufruf der API
    d = release_angaben(holen, tag)
    tag = d.get("tag_name", "")
    if nummer(tag) <= nummer(version):
        return None
    dateien = {a["name"]: a["browser_download_url"] for a in d.get("assets", [])}
    return {"version": tag, "notizen": d.get("body") or "", "paket": dateien.get(PAKET), "summen": dateien.get(SUMMEN)}


def _git(ort: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(ort), *args], capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise RuntimeError(f"git {args[0]} fehlgeschlagen: {r.stderr.strip()[:300]}")
    return r.stdout.strip()


def git_einspielen(tag: str, ort: Path = ORT) -> None:
    if not (tag.startswith("v") and tag[1:].replace(".", "").isdigit()):
        raise RuntimeError("Unerwarteter Versionsname – nichts verändert.")
    if _git(ort, "status", "--porcelain", "--untracked-files=no"):
        raise RuntimeError("Im Ordner liegen eigene Änderungen – nichts verändert.")
    _git(ort, "fetch", "--quiet", "origin", f"refs/tags/{tag}:refs/tags/{tag}")
    _git(ort, "merge", "--quiet", "--ff-only", f"refs/tags/{tag}")


def paket_einspielen(paket: bytes, summen: str, ort: Path = ORT) -> None:
    erwartet = next((z.split()[0] for z in summen.splitlines() if z.strip().endswith(PAKET)), "")
    if hashlib.sha256(paket).hexdigest() != erwartet:
        raise RuntimeError("Die Prüfsumme passt nicht – nichts verändert.")
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(paket), mode="r:gz") as t:
            t.extractall(tmp, filter="data")
        neu = Path(tmp) / "VisualDeathNet"
        if not (neu / "vdnet" / "__main__.py").is_file():
            raise RuntimeError("Das Paket ist unvollständig – nichts verändert.")
        alt = ort / "vdnet.alt"
        shutil.rmtree(alt, ignore_errors=True)
        (ort / "vdnet").rename(alt)  # alter Stand bleibt, falls das Kopieren scheitert
        try:
            shutil.copytree(neu, ort, dirs_exist_ok=True)
        except OSError:
            shutil.rmtree(ort / "vdnet", ignore_errors=True)
            alt.rename(ort / "vdnet")
            raise
        shutil.rmtree(alt, ignore_errors=True)


def aktualisieren(angaben: dict, ort: Path = ORT) -> None:
    if (ort / ".git").exists():
        return git_einspielen(angaben["version"], ort)
    if not angaben["paket"] or not angaben["summen"]:
        raise RuntimeError("Dem Release fehlt das Paket – nichts verändert.")
    paket_einspielen(laden(angaben["paket"]), laden(angaben["summen"]).decode(), ort)


TAGESFRIST = 24 * 3600
STARTFRIST = 5  # Sekunden: ein Start darf nie an GitHub hängen


def _melden(titel: str, text: str) -> None:
    try:
        subprocess.run(["notify-send", "-a", "Visual Death Net", "-i", "visual-death-net", titel, text], timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def automatisch(profil: Path | None = None, pruefen_=None, einspielen=None, jetzt=time.time, melden=_melden, laeuft=None) -> str | None:
    """Beim Start höchstens einmal am Tag nachsehen und ein neues Release einspielen, bevor der Browser startet.

    Nie während der Browser läuft (sonst würden ihm die Dateien unter den Füßen ausgetauscht), nie bei Netzfehlern
    länger als STARTFRIST, nie bei eigenen Änderungen im Ordner. Ausschalten: Umgebungsvariable VDNET_KEIN_UPDATE
    oder eine leere Datei „kein-update“ im Profilordner. Gibt die neue Version zurück, sonst None."""
    from . import start
    profil = profil or start.PROFIL
    if os.environ.get("VDNET_KEIN_UPDATE") or (profil / "kein-update").exists():
        return None
    marke = profil / ".update-geprueft"
    try:
        if jetzt() - marke.stat().st_mtime < TAGESFRIST:
            return None
    except OSError:
        pass
    if (laeuft or start.profil_belegt)(profil):
        return None
    try:
        profil.mkdir(parents=True, exist_ok=True)
        marke.touch()  # auch bei Fehlern erst morgen wieder: kein Dauerwarten beim Start
        neu = (pruefen_ or (lambda: pruefen(lambda u: laden(u, STARTFRIST))))()
        if not neu:
            return None
        (einspielen or aktualisieren)(neu)
    except Exception as e:  # noqa: BLE001 – der Browser soll in jedem Fall starten
        print(f"Update übersprungen: {str(e)[:200]}", file=sys.stderr)
        return None
    melden("Visual Death Net aktualisiert", f"Version {neu['version'].lstrip('v')} ist jetzt aktiv.")
    return neu["version"]


def kommandozeile() -> int:
    """`vdnet --update`: nachsehen und – wenn es etwas Neues gibt – einspielen."""
    try:
        neu = pruefen()
        if not neu:
            print(f"Visual Death Net {VERSION} ist aktuell.")
            return 0
        print(f"Neue Version {neu['version']} wird eingespielt …")
        aktualisieren(neu)
        print("Fertig. Beim nächsten Start läuft die neue Version.")
        return 0
    except Exception as e:  # noqa: BLE001
        print(f"Update nicht möglich: {str(e)[:300]}", file=sys.stderr)
        return 1
