"""Combine the v0.2 corrections of the step repositories into one LCOH table (10 MW, 1000 degC).

The five step repos were each extended once after the final report (v0.2.0, 2026-11-27 .. 12-03),
and each tested *one* correction on its own:

* dispatch (4d2a9c8): O5 ex-ante dispatch - only the committed day's prices are known (O4 also used
  the next day's realised prices as look-ahead);
* LCOH (c307a6c): electricity network charges and levies (Eurostat nrg_pc_205_c, DE 2025) with or
  without the EnWG section 118(6) electrolyser exemption;
* plant model (6ea2d6d): carbon (graphite) screening - the 50 % partial-methanation design is not
  carbon-free at 300 degC / 10 bar;
* scenarios (92ac31b): equilibrium flame check - no feasibility flag changes;
* dashboard (6f7ece6): switching values - no headline number changes.

This script stacks the two corrections that change costs (ex-ante dispatch, network charges) on the
same chains and re-sizes the electrolyser under the ex-ante strategy, because an operator who can
only dispatch ex ante would also size for it. It needs the three step packages installed at the
commits above (editable installs from clones; see report/data/PROVENANCE.md):

    pip install numpy pandas scipy matplotlib
    pip install --no-deps -e biomass-heat-plant-model -e biomass-heat-electrolysis-dispatch -e biomass-heat-lcoh
    python report/scripts/v02_combined.py

It first reproduces the report's copied v0.1 central LCOH (report/data/lcoh_results.csv) and stops
if any chain differs by more than 1e-6 EUR/MWh.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import bhlcoh
from bhlcoh import costs as C
from bhlcoh.chains import chain_inputs, lcoh_breakdown
from bhlcoh.dispatch import ELECTROLYSER_CONFIGS, prices, run_dispatch
from bhlcoh.reference import breakeven_co2_price, ng_lcoh

REPORT = Path(__file__).resolve().parents[1]
DATA, FIG = REPORT / "data", REPORT / "figures"
ORDER = ["air", "oxy_none", "steam_dfb", "oxy_none_elec", "oxy_partial", "oxy_full"]
CF_GRID = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0)
SH_GRID = (0.0, 3.0, 6.0, 12.0, 24.0, 48.0)
O4, O5 = "O4_rolling_day_ahead", "O5_exante_weekly"
GRID = {"DA only": dict(grid_charges="none"),
        "network, electrolyser exempt": dict(grid_charges="exempt_electrolyser"),
        "network on all electricity": dict(grid_charges="all")}
CARBON_NOTE = {"oxy_partial": "not carbon-free as designed (plant model v0.2: graphite at 300 degC / 10 bar; "
                              "needs >= 71 % of stoichiometric H2)"}


def _commit(module) -> str:
    root = Path(module.__file__).resolve().parents[2]
    try:
        return subprocess.check_output(["git", "-C", str(root), "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:  # pragma: no cover - not a git checkout
        return "unknown"


def best_sizing(cfg: str, strategy: str, base) -> tuple[dict, pd.DataFrame]:
    """LCOH-optimal (capacity factor, storage hours) on the same grid as the LCOH repo, DA-only costs."""
    mean_p = float(np.mean(prices()))
    rows = []
    for cf in CF_GRID:
        for sh in SH_GRID:
            d = run_dispatch(cfg, cf, sh, strategy)
            if d["h2_unserved_kg"] > 1.0:
                continue
            rows.append({**d, "lcoh": lcoh_breakdown(chain_inputs(cfg, mean_p, d), base)["total"]})
    g = pd.DataFrame(rows)
    r = g.loc[g.lcoh.idxmin()]
    return run_dispatch(cfg, float(r.capacity_factor), float(r.storage_h), strategy), g


def main() -> int:
    import bhed
    import biomass_heat

    base = C.central_inputs()
    mean_p = float(np.mean(prices()))
    print(f"bhlcoh {_commit(bhlcoh)}, bhed {_commit(bhed)}, biomass_heat {_commit(biomass_heat)}; "
          f"{len(prices())} h, mean DA {mean_p:.2f} EUR/MWh")
    disp, grids = {O4: {}, O5: {}}, []
    for strat in (O4, O5):
        for cfg in ELECTROLYSER_CONFIGS:
            disp[strat][cfg], g = best_sizing(cfg, strat, base)
            grids.append(g.assign(sized_for=strat))
            d = disp[strat][cfg]
            print(f"  {strat:22s} {cfg:14s} optimum {d['capacity_factor']}x / {d['storage_h']} h, "
                  f"electricity {d['electricity_eur_per_mwh_heat']:.2f} EUR/MWh_heat", flush=True)
    # O5 dispatch on the O4-optimal size (isolates the forecast effect from re-sizing)
    disp["O5_on_O4_size"] = {cfg: run_dispatch(cfg, disp[O4][cfg]["capacity_factor"], disp[O4][cfg]["storage_h"], O5)
                             for cfg in ELECTROLYSER_CONFIGS}

    ref = pd.read_csv(DATA / "lcoh_results.csv").query("scenario == 'central'").set_index("config")["lcoh"]
    rows = []
    for dname, dset in (("O4 (v0.1)", disp[O4]), ("O5 weekly, O4 size", disp["O5_on_O4_size"]),
                        ("O5 weekly, re-sized", disp[O5])):
        for gname, gkw in GRID.items():
            c = base.with_(**gkw)
            ng = ng_lcoh(c)["total"]
            for cfg in ORDER:
                d = dset.get(cfg)
                b = lcoh_breakdown(chain_inputs(cfg, mean_p, d), c)
                rows.append({"dispatch": dname, "grid": gname, "config": cfg, "lcoh": b["total"],
                             "electricity_da": b["electricity"], "electricity_network": b["electricity_network"],
                             "gap_to_ng": b["total"] - ng, "ng_lcoh": ng,
                             "breakeven_co2_eur_t": breakeven_co2_price(b["total"], c),
                             "capacity_factor": None if d is None else d["capacity_factor"],
                             "storage_h": None if d is None else d["storage_h"],
                             "carbon_screen": CARBON_NOTE.get(cfg, "ok")})
    res = pd.DataFrame(rows)
    v01 = res.query("dispatch == 'O4 (v0.1)' and grid == 'DA only'").set_index("config")["lcoh"]
    diff = (v01 - ref.reindex(v01.index)).abs().max()
    if not diff < 1e-6:
        print(f"v0.1 central LCOH NOT reproduced (max diff {diff:.3g} EUR/MWh); check package commits", file=sys.stderr)
        return 1
    print(f"v0.1 central LCOH reproduced (max diff {diff:.1e} EUR/MWh)")
    DATA.mkdir(exist_ok=True)
    res.to_csv(DATA / "v02_combined_lcoh.csv", index=False, float_format="%.4f")
    pd.concat(grids).to_csv(DATA / "v02_sizing_grid_O4_O5.csv", index=False, float_format="%.4f")

    piv = res.pivot_table(index="config", columns=["dispatch", "grid"], values="lcoh").reindex(ORDER)
    print(piv.round(1).to_string())
    _figure(res)
    return 0


def _figure(res: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cases = [("O4 (v0.1)", "DA only", "v0.1 central"),
             ("O5 weekly, re-sized", "DA only", "+ ex-ante dispatch (O5)"),
             ("O5 weekly, re-sized", "network, electrolyser exempt", "+ network, electrolyser exempt"),
             ("O5 weekly, re-sized", "network on all electricity", "+ network on all electricity")]
    fig, ax = plt.subplots(figsize=(10, 4.8))
    w = 0.2
    x = np.arange(len(ORDER))
    for i, (dn, gn, lab) in enumerate(cases):
        v = res.query("dispatch == @dn and grid == @gn").set_index("config").reindex(ORDER)["lcoh"]
        ax.bar(x + (i - 1.5) * w, v, w, label=lab)
    ng = res.query("grid == 'DA only'")["ng_lcoh"].iloc[0]
    ax.axhline(ng, color="k", ls="--", lw=1)
    ax.text(len(ORDER) - 0.5, ng + 8, f"natural gas + EUA {ng:.1f}", ha="right", fontsize=8)
    ax.set_xticks(x, ["air", "oxy ASU", "steam DFB", "oxy elec. O2", "oxy partial\n(not carbon-free)", "oxy full meth."])
    ax.set_ylabel("LCOH (EUR/MWh_heat)")
    ax.set_title("10 MW, 1000 degC: v0.1 central vs the stacked v0.2 corrections", fontsize=10)
    ax.legend(fontsize=8)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    FIG.mkdir(exist_ok=True)
    fig.savefig(FIG / "08_v02_combined.png", dpi=150)


if __name__ == "__main__":
    raise SystemExit(main())
