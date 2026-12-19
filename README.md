# Visual Death Net

Browser auf **Chromium-Basis**. Weil der Motor ein ganz normales Chromium ist, laufen auch die Erweiterungen aus dem Chrome Web Store – zum Beispiel **Claude in Chrome**, die mit Claude Code zusammenarbeitet.

Teil der Visual-Death-Familie (Orange und Blau).

## Was drin ist (0.1)

- **Eigenes Profil** (`~/.config/visual-death-net`), getrennt von Chrome und Brave.
- **Eigene Startseite** im Visual-Death-Look: Suche über DuckDuckGo, Kacheln, die man selbst hinzufügt und entfernt.
- **Eigenes Design** in Orange und Blau.
- **Claude-Anbindung:** Der Start legt im Profil die Verbindung zum Claude-Programm an (Native-Messaging-Host von Claude Code). Beim allerersten Start öffnet sich die Seite der Erweiterung im Web Store – einmal „Hinzufügen“, danach aktualisiert sie sich selbst.
- **Selbst-Update:** `vdnet --update` holt das neueste Release (Prüfsumme wird verglichen).

## So wenig Google wie möglich

Abgeschaltet sind Sync, Absturzberichte, Übersetzer, Optimierungshinweise, Autofill-Abgleich mit Google und Google Cast. Addons aus dem Web Store aktualisieren sich weiter. Safe Browsing (Warnung vor Schadseiten) bleibt an und lässt sich in den Einstellungen abschalten. Die Suchmaschine der Adressleiste stellt man einmal selbst um (`chrome://settings/search`).

## Einrichten

```
sudo pacman -S chromium          # der Motor (Open-Source-Build; Google Chrome und Brave sperren --load-extension)
sh scripts/installieren.sh       # Startbefehl vdnet, Menüeintrag, Symbol – ohne Root
vdnet --info                     # Motor, Profil und Claude-Anbindung anzeigen
```

Anderen Motor erzwingen: `VDNET_BROWSER=/pfad/zum/chromium vdnet`.

## Aufbau

- `vdnet/start.py` – findet Chromium, legt Profil und Claude-Anbindung an, startet.
- `vdnet/erweiterungen/startseite` – Neuer Tab (Manifest V3).
- `vdnet/erweiterungen/design` – Farbschema.
- `vdnet/update.py` – Selbst-Update über GitHub-Releases.

## Tests

```
python3 -m unittest discover -s tests
```

MIT-Lizenz.
