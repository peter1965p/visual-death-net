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


# Ganze Texte, die einen eigenen Namen bekommen (nur bei genauer Übereinstimmung).
EIGENE_TEXTE = {
    "Google und ich": "Visual Death und ich",
    "You and Google": "You and Visual Death",
    "KI in Chrome": "KI in Visual Death Net",
    "AI in Chrome": "AI in Visual Death Net",
}


def ueber_seite(text):
    """Zusatz hinter dem Namen auf der Seite „Über Visual Death Net“."""
    alt = '<div class="product-title">$i18n{aboutProductTitle}</div>'
    return einmal(
        text,
        alt,
        '<!-- VDN: -->\n'
        '    <div class="product-title">$i18n{aboutProductTitle}'
        ' | Redefined by Peter P&auml;ffgen &copy; 2026</div>',
        "about_page.html.ts",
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
        "        r'\\bChromium\\b(?![ -]?(?:OS\\b|Authors|Autoren|[Oo]pen|[Pp]roje[ck]t)|</a>)',\n"
        "        'Visual Death Net', message)\n"
        f"    message = {EIGENE_TEXTE!r}.get(message, message)\n"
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


TOOLBAR = "chrome/browser/ui/views/toolbar/"


def stellen(datei, *paare):
    """Liefert eine Änderung aus (Fundstelle, Ersatz)-Paaren."""
    def aendern(text):
        for alt, neu in paare:
            text = einmal(text, alt, neu, datei)
        return text
    return aendern


def komet():
    """Das Logo oben rechts, das beim Laden seine Kometen fliegen lässt."""
    build = TOOLBAR + "BUILD.gn"
    kopf = TOOLBAR + "toolbar_view.h"
    rumpf = TOOLBAR + "toolbar_view.cc"
    fenster = "chrome/browser/ui/views/frame/browser_view.cc"
    return {
        build: stellen(
            build,
            ('    "toolbar_view.h",\n', '    "toolbar_view.h",\n    "vdn_komet.h",  # VDN:\n'),
            ('    "toolbar_view.cc",\n', '    "toolbar_view.cc",\n    "vdn_komet.cc",\n'),
        ),
        kopf: stellen(
            kopf,
            ("class OverflowButton;\n", "class OverflowButton;\nclass VdnKomet;\n"),
            ("  void Update(content::WebContents* tab);\n",
             "  void Update(content::WebContents* tab);\n\n"
             "  // VDN: Kometen fliegen, solange der aktive Tab lädt.\n"
             "  void SetVdnLaden(bool laedt);\n"),
            ("  raw_ptr<BrowserAppMenuButton> app_menu_button_ = nullptr;\n",
             "  raw_ptr<BrowserAppMenuButton> app_menu_button_ = nullptr;\n"
             "  raw_ptr<VdnKomet> vdn_komet_ = nullptr;\n"),
        ),
        rumpf: stellen(
            rumpf,
            ('#include "chrome/browser/ui/views/toolbar/webui_toolbar_web_view.h"\n',
             '#include "chrome/browser/ui/views/toolbar/vdn_komet.h"\n'
             '#include "chrome/browser/ui/views/toolbar/webui_toolbar_web_view.h"\n'),
            ("  LoadImages();\n\n  // Set the button icon based on the system state.",
             "  // VDN: ganz rechts, wie früher.\n"
             "  if (display_mode_ == DisplayMode::kNormal) {\n"
             "    vdn_komet_ = AddChildView(std::make_unique<VdnKomet>());\n"
             "  }\n\n"
             "  LoadImages();\n\n  // Set the button icon based on the system state."),
            ("void ToolbarView::InitLayout() {\n",
             "void ToolbarView::SetVdnLaden(bool laedt) {\n"
             "  if (vdn_komet_) {\n"
             "    vdn_komet_->SetLaden(laedt);\n"
             "  }\n"
             "}\n\n"
             "void ToolbarView::InitLayout() {\n"),
        ),
        fenster: stellen(
            fenster,
            ("    reload_button->ChangeMode(mode, force);\n  }\n}\n",
             "    reload_button->ChangeMode(mode, force);\n  }\n"
             "  // VDN: Kometen oben rechts.\n"
             "  if (toolbar_) {\n"
             "    toolbar_->SetVdnLaden(is_loading);\n"
             "  }\n}\n"),
        ),
    }


def schreiben_wenn_neu(ziel, inhalt):
    if ziel.is_file() and ziel.read_bytes() == inhalt:
        return False
    ziel.write_bytes(inhalt)
    return True


def neue_dateien(src):
    """Eigene Quelldateien in den Baum legen."""
    wurzel = VDN / "gabel" / "dateien"
    for quelle in sorted(wurzel.rglob("*")):
        if quelle.is_file():
            if schreiben_wenn_neu(src / quelle.relative_to(wurzel), quelle.read_bytes()):
                print(f"neu: {quelle.relative_to(wurzel)}")


VDN_SYMBOL = (
    '<g id="chrome-product" viewBox="0 0 24 24"><!-- VDN: -->'
    '<path fill-rule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 1.8a8.2 8.2 0 1 1 0 16.4'
    ' 8.2 8.2 0 0 1 0-16.4z"></path>'
    '<path d="M8 16.5v-9h1.9l4.2 5.6V7.5H16v9h-1.9L9.9 10.9v5.6z"></path></g>'
)


def symbol(datei):
    """Das Chrome-Ring-Symbol der Einstellungen wird das VDN-Symbol (Kugel mit N)."""
    def aendern(text):
        neu, n = re.subn(r'<g id="chrome-product"[^>]*>.*?</g>', lambda m: VDN_SYMBOL,
                         text, flags=re.S)
        if n == 0:
            sys.exit(f"{datei}: kein chrome-product-Symbol gefunden")
        return neu
    return aendern


AENDERUNGEN = {
    **komet(),
    TABS: tabs,
    "tools/grit/grit/node/message.py": lambda t: grit_import(produktname(t)),
    "chrome/app/theme/chromium/BRANDING": branding,
    "chrome/browser/resources/settings/about_page/about_page.html.ts": ueber_seite,
    **{d: symbol(d) for d in (
        "ui/webui/resources/cr_elements/icons.html.ts",
        "chrome/browser/resources/settings/icons.html.ts",
    )},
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
        png = subprocess.run(["rsvg-convert", "-w", str(breite), "-h", str(hoehe),
                              "-a", str(svg)], check=True, capture_output=True).stdout
        schreiben_wenn_neu(bild, png)
    schreiben_wenn_neu(theme / "chromium" / "product_logo.svg", svg.read_bytes())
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
    neue_dateien(src)
    print(f"Logos ersetzt: {logos(src)}")


if __name__ == "__main__":
    main(sys.argv)
