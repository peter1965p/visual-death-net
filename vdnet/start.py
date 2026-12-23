"""Startet Chromium als „Visual Death Net“: eigenes Profil, eigene Startseite, eigenes Design und die Anbindung für die
Claude-Erweiterung (Native-Messaging-Host im Profil). Der Motor ist ein ganz normales Chromium, also laufen die
Erweiterungen aus dem Chrome Web Store unverändert."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import VERSION

HIER = Path(__file__).resolve().parent
PROFIL = Path(os.environ.get("VDNET_PROFIL") or Path.home() / ".config" / "visual-death-net")
# So wenig Google wie möglich. Bewusst NICHT --disable-background-networking: sonst aktualisieren sich die Addons nicht mehr.
OHNE_GOOGLE = ["--disable-sync", "--disable-breakpad", "--disable-domain-reliability", "--no-pings"]
ABGESCHALTET = [
    "DisableLoadExtensionCommandLineSwitch",  # Chrome ab 137 sperrt --load-extension sonst
    "NtpFooter",  # Fußzeile „Chromium anpassen“
    "Translate", "OptimizationHints", "AutofillServerCommunication", "MediaRouter",
]
KLASSE = "visual-death-net"  # zugleich Name der .desktop-Datei: daran hängen Fenstername und Symbol
BASIS = ("chromium", "google-chrome-stable", "google-chrome", "brave", "chrome")  # erste Wahl zuerst
CLAUDE_ERWEITERUNG = "fcoeoabgfenejglbffodgkkbkcdhcgfn"
CLAUDE_HOST = "com.anthropic.claude_code_browser_extension"
CLAUDE_SEITE = f"https://chromewebstore.google.com/detail/{CLAUDE_ERWEITERUNG}"
ERWEITERUNGEN = ("startseite", "design")


# Der selbst gebaute Motor (gabel/), falls hier verknüpft. Er geht jedem fremden Chromium vor.
EIGENER_MOTOR = Path.home() / ".local" / "share" / "visual-death-net" / "motor" / "chrome"


def browser_finden(umgebung=None, suche=shutil.which) -> str | None:
    """Pfad zum Chromium: VDNET_BROWSER, sonst der eigene Motor, sonst der erste passende auf dem Rechner."""
    umgebung = os.environ if umgebung is None else umgebung
    wunsch = umgebung.get("VDNET_BROWSER")
    if wunsch:
        return suche(wunsch)
    for name in (str(EIGENER_MOTOR), *BASIS):
        pfad = suche(name)
        if pfad:
            return pfad
    return None


def claude_host_einrichten(profil: Path = PROFIL, host: Path | None = None) -> bool:
    """Legt im Profil die Verbindung zum Claude-Programm an, damit „Claude in Chrome“ auch hier mit Claude Code spricht.
    Gibt False zurück, wenn Claude Code den Host nicht installiert hat (dann gibt es nichts anzubinden)."""
    host = host or Path.home() / ".claude" / "chrome" / "chrome-native-host"
    if not host.exists():
        return False
    ziel = profil / "NativeMessagingHosts"
    ziel.mkdir(parents=True, exist_ok=True)
    (ziel / f"{CLAUDE_HOST}.json").write_text(json.dumps({
        "name": CLAUDE_HOST, "description": "Claude Code Browser Extension Native Host", "path": str(host), "type": "stdio",
        "allowed_origins": [f"chrome-extension://{CLAUDE_ERWEITERUNG}/"]}, indent=2), encoding="utf-8")
    return True


# Die Startprogramme von Arch setzen eigene Namen und Schalter. Wir nehmen den Motor direkt, damit VDN eigenständig bleibt.
DIREKT = {"/usr/bin/chromium": "/usr/lib/chromium/chromium"}


def motor_direkt(pfad: str, gibt_es=os.path.exists) -> str:
    ziel = DIREKT.get(pfad)
    return ziel if ziel and gibt_es(ziel) else pfad


def kommando(browser: str, profil: Path = PROFIL, urls=(), erstes_mal: bool = False) -> list[str]:
    erweiterungen = ",".join(str(HIER / "erweiterungen" / n) for n in ERWEITERUNGEN)
    k = [browser, f"--user-data-dir={profil}", f"--class={KLASSE}", f"--load-extension={erweiterungen}",
         "--disable-features=" + ",".join(ABGESCHALTET), *OHNE_GOOGLE,
         "--enable-features=SideBySide",  # geteilte Ansicht: zwei Seiten nebeneinander in einem Tab
         "--no-first-run", "--no-default-browser-check", "--ozone-platform-hint=auto"]
    urls = list(urls)
    if erstes_mal and not urls:
        urls = [CLAUDE_SEITE]  # beim allerersten Start: gleich die Claude-Erweiterung anbieten
    return k + urls


# Profile aus Zeiten des System-Chromiums tragen dessen Vorgabenamen gespeichert mit sich herum.
ALTE_PROFILNAMEN = {"Mein Chromium": "Mein Visual Death Net", "Your Chromium": "Your Visual Death Net"}


def profil_belegt(profil: Path) -> bool:
    """Läuft schon ein Browser mit diesem Profil? Die Sperre ist ein Verweis „rechner-prozessnummer“."""
    try:
        os.kill(int(os.readlink(profil / "SingletonLock").rsplit("-", 1)[1]), 0)
    except PermissionError:
        return True
    except (OSError, ValueError, IndexError):
        return False
    return True


def _json_aendern(datei: Path, aendern) -> bool:
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not aendern(daten):
        return False
    neu = datei.with_name(datei.name + ".vdnet")
    neu.write_text(json.dumps(daten, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    shutil.copymode(datei, neu)
    os.replace(neu, datei)
    return True


def _umbenennen(eintrag) -> bool:
    name = eintrag.get("name") if isinstance(eintrag, dict) else None
    if name not in ALTE_PROFILNAMEN:
        return False
    eintrag["name"] = ALTE_PROFILNAMEN[name]
    return True


def profilnamen_richten(profil: Path = PROFIL) -> bool:
    """Ersetzt den alten Vorgabenamen „Mein Chromium“. Selbst vergebene Namen bleiben, und bei laufendem Browser
    wird nichts angefasst (er würde beim Beenden alles wieder überschreiben)."""
    if profil_belegt(profil):
        return False
    ordner: list[str] = []

    def in_local_state(daten) -> bool:
        geaendert = False
        for name, eintrag in daten.get("profile", {}).get("info_cache", {}).items():
            ordner.append(name)
            geaendert = _umbenennen(eintrag) or geaendert
        return geaendert

    geaendert = _json_aendern(profil / "Local State", in_local_state)
    for name in ordner:
        geaendert = _json_aendern(profil / name / "Preferences", lambda d: _umbenennen(d.get("profile"))) or geaendert
    return geaendert


STANDARD_VERSION = 3  # erhöhen, wenn sich das Standardprofil ändert: es wird dann einmal neu angewendet


def erweiterungs_id(pfad: Path) -> str:
    """Die Kennung einer entpackt geladenen Erweiterung: SHA-256 des Pfads, Ziffern a–p."""
    h = hashlib.sha256(str(pfad).encode()).hexdigest()[:32]
    return "".join(chr(ord("a") + int(z, 16)) for z in h)


def startseite_url() -> str:
    return f"chrome-extension://{erweiterungs_id(HIER / 'erweiterungen' / 'startseite')}/neu.html"


def standard_einstellungen() -> dict:
    """Das Standardprofil von Visual Death Net: Start mit dem Neuen Tab (das ist unsere Startseite),
    Fensterrahmen und Titelleiste vom System (unter Visual Death OS ist das die blau-orange Dekoration).
    Keine feste Startadresse: die Erweiterungsseite wäre beim ersten Tab noch nicht geladen (ERR_BLOCKED_BY_CLIENT)."""
    return {
        "browser": {"custom_chrome_frame": False},
        "session": {"restore_on_startup": 5, "startup_urls": []},
        "profile": {"name": "Mein Visual Death Net"},
    }


def _zusammen(ziel: dict, quelle: dict) -> None:
    for k, v in quelle.items():
        if isinstance(v, dict) and isinstance(ziel.get(k), dict):
            _zusammen(ziel[k], v)
        else:
            ziel[k] = v


def standardprofil_richten(profil: Path = PROFIL) -> bool:
    """Legt das Standardprofil einmal pro Version über das Profil. Danach gehören die Einstellungen dem Nutzer.
    Läuft der Browser, wird nichts angefasst."""
    marke = profil / ".vdnet-standard"
    try:
        if int(marke.read_text().strip()) >= STANDARD_VERSION:
            return False
    except (OSError, ValueError):
        pass
    if profil_belegt(profil):
        return False
    pref = profil / "Default" / "Preferences"
    if pref.exists():
        if not _json_aendern(pref, lambda d: _zusammen(d, standard_einstellungen()) or True):
            return False
    else:
        pref.parent.mkdir(parents=True, exist_ok=True)
        pref.write_text(json.dumps(standard_einstellungen(), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    marke.write_text(str(STANDARD_VERSION))
    return True


def kaltstart(motor: str, profil: Path = PROFIL, zusatz=(), warten: float = 2.5, popen=subprocess.Popen,
              schlafen=time.sleep) -> None:
    """Startet den Browser zuerst ohne Fenster und wartet, bis die Erweiterungen geladen sind.
    Sonst wird der erste Neue Tab aufgelöst, bevor unsere Startseite da ist, und zeigt die Seite von Google."""
    popen(kommando(motor, profil) + ["--no-startup-window", *zusatz], start_new_session=True,
          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):  # höchstens 10 Sekunden auf die Sperre warten
        if profil_belegt(profil):
            break
        schlafen(0.25)
    schlafen(warten)


def starten(urls=()) -> int:
    browser = browser_finden()
    if not browser:
        print("Kein Chromium gefunden. Installieren: sudo pacman -S chromium", file=sys.stderr)
        return 1
    PROFIL.mkdir(parents=True, exist_ok=True)
    claude_host_einrichten()
    profilnamen_richten()
    standardprofil_richten()
    marke = PROFIL / ".vdnet-gestartet"
    erstes_mal = not marke.exists()
    marke.touch()
    os.environ["CHROME_DESKTOP"] = KLASSE + ".desktop"  # unter Wayland bildet Chromium daraus die Fensterkennung
    motor = motor_direkt(browser)
    if not profil_belegt(PROFIL):
        kaltstart(motor, PROFIL)
        urls = urls or ("chrome://newtab/",)  # jetzt ist unsere Startseite da: der Neue Tab zeigt sie
    os.execv(motor, kommando(motor, PROFIL, urls, erstes_mal))
    return 0


def info() -> str:
    b = browser_finden()
    version = ""
    if b:
        try:
            version = subprocess.run([b, "--version"], capture_output=True, text=True, timeout=15).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    host = (PROFIL / "NativeMessagingHosts" / f"{CLAUDE_HOST}.json").exists()
    return (f"Visual Death Net {VERSION}\nMotor: {version or 'nicht gefunden'} ({b or '–'})\nProfil: {PROFIL}\n"
            f"Claude-Anbindung: {'eingerichtet' if host else 'noch nicht (Claude Code muss installiert sein)'}")
