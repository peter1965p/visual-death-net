// VDN: das Logo oben rechts, um das beim Laden die Kometen fliegen.

#include "chrome/browser/ui/views/toolbar/vdn_komet.h"

#include <algorithm>
#include <string>

#include "base/functional/bind.h"
#include "cc/paint/paint_flags.h"
#include "cc/paint/paint_shader.h"
#include "third_party/skia/include/core/SkColor.h"
#include "third_party/skia/include/core/SkPath.h"
#include "third_party/skia/include/core/SkPathBuilder.h"
#include "third_party/skia/include/core/SkRRect.h"
#include "ui/base/metadata/metadata_impl_macros.h"
#include "ui/gfx/canvas.h"
#include "ui/gfx/geometry/point_f.h"
#include "ui/gfx/geometry/rect_f.h"
#include "ui/gfx/geometry/vector2d.h"
#include "ui/gfx/scoped_canvas.h"

namespace {

constexpr int kKante = 34;
// Ein Durchlauf; so lange fliegt es mindestens, damit man auch etwas sieht.
constexpr base::TimeDelta kRunde = base::Milliseconds(2400);
constexpr base::TimeDelta kMindestens = base::Milliseconds(1200);
constexpr SkColor kOrange = SkColorSetRGB(0xF5, 0xA6, 0x23);
constexpr SkColor kBlau = SkColorSetRGB(0x5A, 0xA0, 0xE6);
constexpr SkColor kGruen = SkColorSetRGB(0x9F, 0xD3, 0x6B);
constexpr SkColor kDunkel = SkColorSetRGB(0x0D, 0x0F, 0x17);

cc::PaintFlags Fuellung(SkColor farbe) {
  cc::PaintFlags flags;
  flags.setAntiAlias(true);
  flags.setColor(farbe);
  return flags;
}

cc::PaintFlags Strich(SkColor farbe, float breite) {
  cc::PaintFlags flags = Fuellung(farbe);
  flags.setStyle(cc::PaintFlags::kStroke_Style);
  flags.setStrokeWidth(breite);
  flags.setStrokeCap(cc::PaintFlags::kRound_Cap);
  return flags;
}

// Weltkugel, N und Umlaufbahn wie in vdnet/icon.svg (256er Raster).
void ZeichneZeichen(gfx::Canvas* canvas) {
  canvas->DrawRoundRect(gfx::RectF(6, 6, 244, 244), 62, Fuellung(kDunkel));
  canvas->DrawCircle(gfx::PointF(128, 128), 86, Strich(kBlau, 10));

  SkPathBuilder hinten;
  hinten.moveTo(25, 152);
  hinten.cubicTo(41, 122, 116, 87, 186, 80);
  hinten.cubicTo(213, 77, 231, 82, 232, 93);
  canvas->DrawPath(hinten.detach(),
                   Strich(SkColorSetA(kOrange, 0x73), 11));

  SkPathBuilder n;
  n.moveTo(78, 186);
  n.lineTo(78, 70);
  n.lineTo(106, 70);
  n.lineTo(154, 137);
  n.lineTo(154, 70);
  n.lineTo(180, 70);
  n.lineTo(180, 186);
  n.lineTo(152, 186);
  n.lineTo(104, 119);
  n.lineTo(104, 186);
  n.close();
  canvas->DrawPath(n.detach(), Fuellung(kOrange));

  SkPathBuilder vorne;
  vorne.moveTo(232, 93);
  vorne.cubicTo(234, 123, 164, 166, 92, 178);
  vorne.cubicTo(49, 185, 18, 172, 25, 152);
  canvas->DrawPath(vorne.detach(), Strich(kOrange, 12));

  canvas->DrawCircle(gfx::PointF(208, 128), 20, Fuellung(kDunkel));
  canvas->DrawCircle(gfx::PointF(208, 128), 15, Fuellung(kGruen));
}

// Dieselben vier Bahnen wie auf der Startseite (132er Raster, 35 Grad).
void ZeichneKometen(gfx::Canvas* canvas, double sekunden) {
  struct Bahn {
    float x;
    float y;
    double verzug;
  };
  constexpr Bahn kBahnen[] = {
      {-40, 6, 0.0}, {30, -20, 0.6}, {-55, 44, 1.3}, {-10, -30, 1.8}};
  constexpr float kHalbX = 22.1f;  // 27 * cos(35°)
  constexpr float kHalbY = 15.5f;  // 27 * sin(35°)
  const double runde = kRunde.InSecondsF();

  for (const Bahn& bahn : kBahnen) {
    double t = sekunden - bahn.verzug;
    if (t < 0) {
      continue;
    }
    while (t >= runde) {
      t -= runde;
    }
    const float teil = static_cast<float>(t / runde);
    float deckung = 0.0f;
    if (teil < 0.15f) {
      deckung = teil / 0.15f;
    } else if (teil < 0.7f) {
      deckung = 1.0f - 0.1f * (teil - 0.15f) / 0.55f;
    } else {
      deckung = 0.9f * (1.0f - teil) / 0.3f;
    }
    const float x = bahn.x + 27 + 130 * teil;
    const float y = bahn.y + 1.5f + 91 * teil;
    const SkPoint punkte[2] = {SkPoint::Make(x - kHalbX, y - kHalbY),
                               SkPoint::Make(x + kHalbX, y + kHalbY)};
    const SkColor4f farben[3] = {
        SkColor4f::FromColor(SkColorSetA(kOrange, 0)),
        SkColor4f::FromColor(
            SkColorSetA(kOrange, static_cast<U8CPU>(255 * deckung))),
        SkColor4f::FromColor(
            SkColorSetA(SK_ColorWHITE, static_cast<U8CPU>(255 * deckung)))};
    const SkScalar stellen[3] = {0.0f, 0.6f, 1.0f};
    cc::PaintFlags flags = Strich(SK_ColorWHITE, 7);
    flags.setShader(cc::PaintShader::MakeLinearGradient(
        punkte, farben, stellen, 3, SkTileMode::kClamp));
    canvas->DrawLine(gfx::PointF(punkte[0].x(), punkte[0].y()),
                     gfx::PointF(punkte[1].x(), punkte[1].y()), flags);
  }
}

}  // namespace

VdnKomet::VdnKomet() {
  SetTooltipText(u"Visual Death Net");
}

VdnKomet::~VdnKomet() = default;

void VdnKomet::SetLaden(bool laedt) {
  if (laedt == laedt_) {
    return;
  }
  laedt_ = laedt;
  if (laedt_ && !timer_.IsRunning()) {
    beginn_ = base::TimeTicks::Now();
    timer_.Start(FROM_HERE, base::Milliseconds(30),
                 base::BindRepeating(&VdnKomet::Takt, base::Unretained(this)));
  }
}

void VdnKomet::Takt() {
  if (!laedt_ && base::TimeTicks::Now() - beginn_ >= kMindestens) {
    timer_.Stop();
  }
  SchedulePaint();
}

gfx::Size VdnKomet::CalculatePreferredSize(
    const views::SizeBounds& available_size) const {
  return gfx::Size(kKante, kKante);
}

void VdnKomet::OnPaint(gfx::Canvas* canvas) {
  views::View::OnPaint(canvas);
  const float kante = static_cast<float>(std::min(width(), height()));
  gfx::ScopedCanvas scoped_canvas(canvas);
  canvas->Translate(
      gfx::Vector2d((width() - static_cast<int>(kante)) / 2,
                    (height() - static_cast<int>(kante)) / 2));
  {
    gfx::ScopedCanvas zeichen(canvas);
    canvas->Scale(kante / 256.0f, kante / 256.0f);
    ZeichneZeichen(canvas);
  }
  if (!timer_.IsRunning()) {
    return;
  }
  canvas->Scale(kante / 132.0f, kante / 132.0f);
  SkPathBuilder ausschnitt;
  ausschnitt.addRRect(
      SkRRect::MakeRectXY(SkRect::MakeXYWH(3, 3, 126, 126), 30, 30));
  canvas->ClipPath(ausschnitt.detach(), true);
  ZeichneKometen(canvas, (base::TimeTicks::Now() - beginn_).InSecondsF());
}

BEGIN_METADATA(VdnKomet)
END_METADATA
