# -*- coding: utf-8 -*-
"""Create a transparent, approximate digitization of Liu Appendix A Fig. A2.

Source: mmc1.docx (Elsevier supplementary), Fig. A2, 24 hourly points.
The wind and PV-station curves are digitized from marker centres; the five IDC
irradiance curves overlap heavily in the rendered image, so the first pass uses
the PV-station shape scaled to the visible peak of each IDC curve.  This is
marked ``APPROX_SHARED_SHAPE`` and must be replaced by a manual WebPlotDigitizer
trace before the A2 benchmark is claimed as a precise reproduction.
"""
from pathlib import Path

import pandas as pd

# Digitized marker centres (approx) from Fig. A2; hours 1..24.
WIND_MPS = [7.46, 8.35, 7.36, 16.61, 13.72, 13.52, 9.94, 7.16, 6.07, 2.39,
            1.39, 2.78, 2.68, 2.19, 1.99, 3.78, 6.96, 9.15, 11.24, 15.91,
            18.10, 11.24, 5.97, 7.46]
PV_GHI_KW_M2 = [0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.045, 0.109, 0.189,
                0.403, 0.687, 0.980, 1.159, 1.219, 1.184, 0.985, 0.736,
                0.507, 0.204, 0.01, 0.01, 0.01, 0.01, 0.01]
# Visible peak ratios relative to PV station (approximate reading).
IDC_PEAK_RATIO = {"idc1": 0.97, "idc2": 1.05, "idc3": 0.99,
                  "idc4": 1.10, "idc5": 0.90}


def main():
    rows = []
    for i in range(24):
        row = {"hour": i + 1, "wind_mps": WIND_MPS[i], "ghi_pv_kw_m2": PV_GHI_KW_M2[i]}
        for key, ratio in IDC_PEAK_RATIO.items():
            row["ghi_%s_kw_m2" % key] = round(PV_GHI_KW_M2[i] * ratio, 4)
        rows.append(row)
    out = Path("data_processed/liu_a2_curves.csv")
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out, index=False, encoding="utf-8-sig")
    print(out)


if __name__ == "__main__":
    main()
