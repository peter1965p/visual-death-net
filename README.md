# Visual Death Net

Browser auf **Chromium-Basis**. Weil der Motor ein ganz normales Chromium ist, laufen auch die Erweiterungen aus dem Chrome Web Store – zum Beispiel **Claude in Chrome**, die mit Claude Code zusammenarbeitet.

Teil der Visual-Death-Familie (Orange und Blau).

## Was drin ist (0.2)

- **Eigenes Profil** (`~/.config/visual-death-net`), getrennt von Chrome und Brave.
- **Eigene Startseite** im Visual-Death-Look: Suche über die eingestellte Suchmaschine, Kacheln, die man selbst hinzufügt und entfernt.
- **Eigenes Design** in Orange und Blau.
- **Claude-Anbindung:** Der Start legt im Profil die Verbindung zum Claude-Programm an (Native-Messaging-Host von Claude Code). Beim allerersten Start öffnet sich die Seite der Erweiterung im Web Store – einmal „Hinzufügen“, danach aktualisiert sie sich selbst.
- **Selbst-Update:** `vdnet --update` holt das neueste Release (Prüfsumme wird verglichen).

## Geteilte Ansicht

Rechtsklick auf einen Tab oder Link → geteilte Ansicht: zwei Seiten nebeneinander in einem Tab.

## So wenig Google wie möglich

Abgeschaltet sind Sync, Absturzberichte, Übersetzer, Optimierungshinweise, Autofill-Abgleich mit Google und Google Cast. Addons aus dem Web Store aktualisieren sich weiter. Safe Browsing (Warnung vor Schadseiten) bleibt an und lässt sich in den Einstellungen abschalten. Die Suchmaschine bleibt, wie sie eingestellt ist (Standard: Google).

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

## Aus anderem Browser übernehmen

Rechtsklick auf das VDN-Symbol → „Aus anderem Browser übernehmen“ (oder `vdnet --uebernehmen`). Holt Passwörter,
Lesezeichen und Verlauf aus Chrome, Brave, Chromium und Firefox. Doppelte Anmeldungen (gleiche Seite und gleicher
Benutzername) kommen nur einmal an; weicht das Passwort ab, gilt das zuletzt geänderte, und die Vorschau nennt die Seite. Vor dem Schreiben gibt es eine Vorschau mit Anzahlen,
der alte Stand wird gesichert. Alles bleibt auf dem Rechner. Anmeldungen (Cookies) und Addons werden nicht übernommen.

## Abgleich zwischen Rechnern

Rechtsklick auf das VDN-Symbol → „Abgleich einrichten“: Ziel wählen (PlexCloud und/oder Proxmox) und ein Kennwort
vergeben (für den S3-Speicher zusätzlich Adresse und Zugangsschlüssel). Abgeglichen werden Passwörter, Lesezeichen und die Kacheln der Startseite, automatisch vor jedem Start und
über „Jetzt abgleichen“. Die Daten werden vor dem Verlassen des Rechners verschlüsselt. Gelöschtes wird nicht
weitergereicht; Verlauf und Einstellungen bleiben auf dem Rechner.

## Der eigene Browser (in Arbeit)

`gabel/` baut aus dem Chromium-Quellcode ein eigenes Visual Death Net: runde Tabs mit orangem Rand, eigener Name und
eigene Logos, und oben rechts das Logo, um das beim Laden die Kometen fliegen. `sh gabel/bauen.sh <src-Verzeichnis>`
(Quellcode vorher mit depot_tools holen; der erste Build dauert viele Stunden). Noch nicht Teil eines Releases.

MIT-Lizenz.
