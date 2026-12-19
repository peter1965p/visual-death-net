"""Selbst-Update auf das neueste GitHub-Release.

Git-Ordner: das Release-Tag holen und nur vorwärts übernehmen (eigene Änderungen werden nie überschrieben).
Entpacktes Paket: laden, Prüfsumme vergleichen, Programmordner ersetzen. Die Prüfsumme stammt aus demselben
Release und schützt vor kaputten Downloads, nicht vor einem übernommenen GitHub-Konto.
"""
import hashlib
import io
import json
import sys
import shutil
import subprocess
import tarfile
import tempfile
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


def laden(url: str) -> bytes:
    anfrage = urllib.request.Request(url, headers={"User-Agent": "VisualDeathNet"})
    with urllib.request.urlopen(anfrage, timeout=60) as r:
        return r.read()


def pruefen(holen=laden, version: str = VERSION) -> dict | None:
    """Angaben zur neueren Version oder None. Wirft bei Netzfehlern."""
    d = json.loads(holen(NEUESTES))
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
