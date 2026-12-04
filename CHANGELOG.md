# Changelog

## 2026-12-04 - report section 3.6: v0.2 corrections stacked

- New `report/scripts/v02_combined.py`: stacks the two cost-changing v0.2 corrections of the step
  repos (ex-ante O5 electrolyser dispatch from biomass-heat-electrolysis-dispatch `4d2a9c8`; sourced
  network charges with / without the EnWG section 118(6) electrolyser exemption from
  biomass-heat-lcoh `c307a6c`) on all six chains at 10 MW / 1000 degC, re-runs the electrolyser
  sizing grid under O5, and flags the plant-model v0.2 carbon screen (`6ea2d6d`). Reproduces the
  v0.1 central LCOH exactly and the LCOH repo's published network cases.
- Result: ranking unchanged; steam DFB 268.2 -> 268.8 EUR/MWh_heat (break-even 453 -> 454 EUR/t);
  O5 adds 2.3-6.4 EUR/MWh_heat to the electrolyser chains (optimal sizing unchanged at 2.5x / 24 h);
  full methanation 575.3 -> 583.0 with the exemption, 654.4 (break-even 1,454 EUR/t) without it.
- New data `report/data/v02_combined_lcoh.csv`, `v02_sizing_grid_O4_O5.csv`, figure
  `report/figures/08_v02_combined.png`, offline checks `report/tests/test_report_data.py` (4 tests),
  updated summary, limitations, reproduction steps, provenance and roadmap.

## 2026-11-10 - final report (step 7)

- Final report, synthesis figures and provenance; series complete.
