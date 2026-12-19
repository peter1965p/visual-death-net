// VDN: das Logo oben rechts, um das beim Laden die Kometen fliegen.

#ifndef CHROME_BROWSER_UI_VIEWS_TOOLBAR_VDN_KOMET_H_
#define CHROME_BROWSER_UI_VIEWS_TOOLBAR_VDN_KOMET_H_

#include "base/time/time.h"
#include "base/timer/timer.h"
#include "ui/base/metadata/metadata_header_macros.h"
#include "ui/views/view.h"

class VdnKomet : public views::View {
  METADATA_HEADER(VdnKomet, views::View)

 public:
  VdnKomet();
  VdnKomet(const VdnKomet&) = delete;
  VdnKomet& operator=(const VdnKomet&) = delete;
  ~VdnKomet() override;

  void SetLaden(bool laedt);

  // views::View:
  gfx::Size CalculatePreferredSize(
      const views::SizeBounds& available_size) const override;
  void OnPaint(gfx::Canvas* canvas) override;

 private:
  void Takt();

  bool laedt_ = false;
  base::TimeTicks beginn_;
  base::RepeatingTimer timer_;
};

#endif  // CHROME_BROWSER_UI_VIEWS_TOOLBAR_VDN_KOMET_H_
