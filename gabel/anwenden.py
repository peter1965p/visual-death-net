#!/usr/bin/env python3
"""Macht aus einem Chromium-Quellbaum Visual Death Net.

Aufruf: anwenden.py <src-Verzeichnis> [--pruefen]
Jede Stelle wird genau einmal erwartet; passt eine nach einem Chromium-Update
nicht mehr, bricht das Skript ab, bevor irgendetwas geschrieben wird.
"""
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

VDN = Path(__file__).resolve().parent.parent
MARKE = "VDN:"
TABS = "chrome/browser/ui/views/tabs/common/horizontal_tab_style_views.cc"


def einmal(text, alt, neu, datei):
    if text.count(alt) != 1:
        sys.exit(f"{datei}: Stelle {text.count(alt)}x statt 1x gefunden:\n{alt}")
    return text.replace(alt, neu)


def tabs(text):
    """Jeder Tab wird eine freischwebende Pille, der aktive mit orangem Rand."""
    text = einmal(
        text,
        """  // Selected, hover, and inactive tab fills are a detached squarcle tab.
  if (path_type == TabStyle::PathType::kHighlight ||
      path_type == TabStyle::PathType::kHitTest) {
""",
        """  // VDN: jeder Tab ist eine freischwebende Pille, auch der aktive.
  {
""",
        TABS,
    )
    text = einmal(
        text,
        "    // Radii are clockwise from top left.\n",
        """    // VDN: Rand mittig auf der Kante, Ecken voll rund.
    float pill_bottom = bottom;
    if (path_type == TabStyle::PathType::kActiveTab ||
        path_type == TabStyle::PathType::kBorder) {
      const float halber_rand = 0.5f * stroke_thickness * scale;
      left += halber_rand;
      right -= halber_rand;
      top += halber_rand;
      pill_bottom -= halber_rand;
    }
    if (path_type != TabStyle::PathType::kHitTest) {
      const float pille = std::max(
          0.0f, std::min((pill_bottom - top) / 2.0f, (right - left) / 2.0f));
      for (float* radius :
           {&top_left_corner_radius, &top_right_corner_radius,
            &bottom_left_corner_radius, &bottom_right_corner_radius}) {
        if (*radius > 0) {
          *radius = pille;
        }
      }
    }

    // Radii are clockwise from top left.
""",
        TABS,
    )
    text = einmal(
        text,
        "        SkRect::MakeLTRB(left, top, right, bottom), radii));\n\n"
        "    // Convert path to be relative to the tab origin.",
        "        SkRect::MakeLTRB(left, top, right, pill_bottom), radii));\n\n"
        "    // Convert path to be relative to the tab origin.",
        TABS,
    )
    # Der alte Umriss (Tab mit angewachsenen Füßen) entfällt ganz.
    anfang = "  // Compute `extension` as the width outside the separators."
    ende = "std::optional<SkPath> HorizontalTabStyleViews::GetChildClipPath("
    if text.count(anfang) != 1 or text.count(ende) != 1:
        sys.exit(f"{TABS}: alter Umriss nicht eindeutig gefunden")
    a, e = text.index(anfang), text.index(ende)
    rest = text[a:e]
    davor = text[:a].rstrip() + "\n}\n"
    # Kommentare zwischen den beiden Funktionen behalten.
    schluss = rest[rest.rindex("\n}\n") + 3:]
    text = davor + schluss + text[e:]
    return einmal(
        text,
        "  PaintBackgroundStroke(canvas, group_color.value_or(tab_stroke_color));\n",
        """  PaintBackgroundStroke(canvas, group_color.value_or(tab_stroke_color));
  if (delegate_->IsActive()) {
    // VDN: oranger Rand um den aktiven Tab.
    const SkPath ring =
        GetPath(TabStyle::PathType::kBorder, canvas->image_scale(), {});
    gfx::ScopedCanvas scoped_canvas(canvas);
    const float scale = canvas->UndoDeviceScaleFactor();
    cc::PaintFlags flags;
    flags.setAntiAlias(true);
    flags.setColor(SkColorSetRGB(0xF5, 0xA6, 0x23));
    flags.setStyle(cc::PaintFlags::kStroke_Style);
    flags.setStrokeWidth(1.5f * scale);
    canvas->DrawPath(ring, flags);
  }
""",
        TABS,
    )


def produktname(text):
    """Ersetzt den Namen erst beim Packen: IDs und Übersetzungen bleiben gültig."""
    datei = "tools/grit/grit/node/message.py"
    return einmal(
        text,
        "    message = self.ws_at_start + self.Translate(lang, gender) + self.ws_at_end\n"
        "    return util.Encode(message, encoding)\n",
        "    message = self.ws_at_start + self.Translate(lang, gender) + self.ws_at_end\n"
        "    # VDN: eigener Name; Urhebervermerke und ChromiumOS bleiben stehen.\n"
        "    message = re.sub(\n"
        "        r'\\bChromium\\b(?![ -]?(?:OS\\b|Authors|Autoren|[Oo]pen|[Pp]roje[ck]t))',\n"
        "        'Visual Death Net', message)\n"
        "    return util.Encode(message, encoding)\n",
        datei,
    )


def grit_import(text):
    if re.search(r"^import re$", text, re.M):
        return text
    treffer = re.search(r"^(import |from )", text, re.M)
    return text[: treffer.start()] + "import re\n" + text[treffer.start():]


def branding(text):
    datei = "chrome/app/theme/chromium/BRANDING"
    for alt, neu in (
        ("PRODUCT_FULLNAME=Chromium\n", "PRODUCT_FULLNAME=Visual Death Net\n"),
        ("PRODUCT_SHORTNAME=Chromium\n", "PRODUCT_SHORTNAME=Visual Death Net\n"),
    ):
        text = einmal(text, "\n" + alt, "\n" + neu, datei)
    return text


AENDERUNGEN = {
    TABS: tabs,
    "tools/grit/grit/node/message.py": lambda t: grit_import(produktname(t)),
    "chrome/app/theme/chromium/BRANDING": branding,
}


def png_groesse(pfad):
    kopf = pfad.read_bytes()[:24]
    return struct.unpack(">II", kopf[16:24])


def logos(src):
    """Alle Produktlogos in ihrer jeweiligen Größe aus dem VDN-Icon rechnen."""
    svg = VDN / "vdnet" / "icon.svg"
    theme = src / "chrome/app/theme"
    bilder = [
        *theme.glob("chromium/product_logo_*.png"),
        *theme.glob("chromium/linux/product_logo_*.png"),
        *theme.glob("default_*_percent/chromium/product_logo_[0-9]*.png"),
        *theme.glob("default_*_percent/chromium/linux/product_logo_*.png"),
    ]
    if not bilder:
        sys.exit("Keine Produktlogos gefunden")
    for bild in bilder:
        breite, hoehe = png_groesse(bild)
        subprocess.run(["rsvg-convert", "-w", str(breite), "-h", str(hoehe),
                        "-a", "-o", str(bild), str(svg)], check=True)
    shutil.copyfile(svg, theme / "chromium" / "product_logo.svg")
    return len(bilder)


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    src = Path(argv[1])
    pruefen = "--pruefen" in argv
    neu = {}
    for datei, aendern in AENDERUNGEN.items():
        text = (src / datei).read_text(encoding="utf-8")
        if MARKE in text or "PRODUCT_SHORTNAME=Visual Death Net" in text:
            print(f"schon angepasst: {datei}")
            continue
        neu[datei] = aendern(text)
    if pruefen:
        print(f"alle Stellen gefunden ({len(neu)} Dateien)")
        return
    for datei, text in neu.items():
        (src / datei).write_text(text, encoding="utf-8")
        print(f"angepasst: {datei}")
    print(f"Logos ersetzt: {logos(src)}")


if __name__ == "__main__":
    main(sys.argv)
