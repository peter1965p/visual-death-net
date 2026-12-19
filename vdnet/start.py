"""Startet Chromium als „Visual Death Net“: eigenes Profil, eigene Startseite, eigenes Design und die Anbindung für die
Claude-Erweiterung (Native-Messaging-Host im Profil). Der Motor ist ein ganz normales Chromium, also laufen die
Erweiterungen aus dem Chrome Web Store unverändert."""
import json
import os
import shutil
import subprocess
import sys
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


def browser_finden(umgebung=None, suche=shutil.which) -> str | None:
    """Pfad zum Chromium: VDNET_BROWSER, sonst der erste passende auf dem Rechner."""
    umgebung = os.environ if umgebung is None else umgebung
    wunsch = umgebung.get("VDNET_BROWSER")
    if wunsch:
        return suche(wunsch)
    for name in BASIS:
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


def starten(urls=()) -> int:
    browser = browser_finden()
    if not browser:
        print("Kein Chromium gefunden. Installieren: sudo pacman -S chromium", file=sys.stderr)
        return 1
    PROFIL.mkdir(parents=True, exist_ok=True)
    claude_host_einrichten()
    marke = PROFIL / ".vdnet-gestartet"
    erstes_mal = not marke.exists()
    marke.touch()
    os.environ["CHROME_DESKTOP"] = KLASSE + ".desktop"  # unter Wayland bildet Chromium daraus die Fensterkennung
    motor = motor_direkt(browser)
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
