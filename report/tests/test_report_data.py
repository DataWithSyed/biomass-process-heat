"""Offline consistency checks of the report data (no step packages needed).

Run: pip install pandas pytest && pytest report/tests
"""
from pathlib import Path

import pandas as pd
import pytest

DATA = Path(__file__).resolve().parents[1] / "data"
ORDER = ["air", "oxy_none", "steam_dfb", "oxy_none_elec", "oxy_partial", "oxy_full"]
ELEC = ["oxy_none_elec", "oxy_partial", "oxy_full"]


@pytest.fixture(scope="module")
def comb():
    return pd.read_csv(DATA / "v02_combined_lcoh.csv")


def _v(df, dispatch, grid):
    return df[(df.dispatch == dispatch) & (df.grid == grid)].set_index("config").reindex(ORDER)


def test_v01_central_reproduced(comb):
    ref = pd.read_csv(DATA / "lcoh_results.csv").query("scenario == 'central'").set_index("config")["lcoh"]
    got = _v(comb, "O4 (v0.1)", "DA only")["lcoh"]
    assert (got - ref.reindex(ORDER)).abs().max() < 1e-3


def test_network_case_matches_lcoh_repo_published_values(comb):
    # biomass-heat-lcoh v0.2.0 (c307a6c) README / CHANGELOG: full methanation 576.6 (exempt) and 647.8 (all)
    full = comb[(comb.dispatch == "O4 (v0.1)") & (comb.config == "oxy_full")].set_index("grid")["lcoh"]
    assert full["network, electrolyser exempt"] == pytest.approx(576.6, abs=0.05)
    assert full["network on all electricity"] == pytest.approx(647.8, abs=0.05)


def test_corrections_only_raise_electrolyser_chains_and_keep_ranking(comb):
    base = _v(comb, "O4 (v0.1)", "DA only")["lcoh"]
    o5 = _v(comb, "O5 weekly, re-sized", "DA only")["lcoh"]
    assert (o5[ELEC] > base[ELEC]).all()
    assert (o5.drop(ELEC) - base.drop(ELEC)).abs().max() < 1e-9  # no electrolyser -> no dispatch effect
    for d in comb.dispatch.unique():
        for g in comb.grid.unique():
            assert _v(comb, d, g)["lcoh"].idxmin() == "steam_dfb"
    assert set(comb.loc[comb.config == "oxy_partial", "carbon_screen"]) != {"ok"}


def test_sizing_grid_has_both_strategies():
    g = pd.read_csv(DATA / "v02_sizing_grid_O4_O5.csv")
    assert set(g.sized_for) == {"O4_rolling_day_ahead", "O5_exante_weekly"}
    assert g.h2_unserved_kg.max() <= 1.0
