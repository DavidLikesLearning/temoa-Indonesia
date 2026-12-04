#!/usr/bin/env python3
"""Derive US cost and performance values for the Indonesia model.

Reads the OEO US 26-zone Temoa database (v1_26z_conus.sqlite = published
usp_26z_base.sqlite) and writes data/tech_params.csv: one row per technology
and vintage, using the median over all US regions.

  * Gas and coal: OEO's new-build ATB 2024 moderate gas plants and its
    existing coal/gas clusters. OEO has no new-build coal, so neither does
    this model.
  * Solar and wind: every US resource-region variant of utilitypv_class1 and
    landbasedwind_class3 is ranked by annual capacity factor and split into
    terciles (low, mid, high). Each bin gets the median capacity factor and
    median cost of its tercile.
  * The 2026 vintage takes the US 2027 vintage; the 2030 vintage takes 2030.

Usage:
  python derive_us_costs.py --us-db ../temoa/v1_26z_conus.sqlite
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
VINTAGE_MAP = {2026: 2027, 2030: 2030}   # our vintage -> US vintage
FOSSIL = {  # our tech: (US tech, new build?)
    "COAL_EXIST": ("conventional_steam_coal_2", False),
    "GAS_CC_EXIST": ("natural_gas_fired_combined_cycle_1", False),
    "GAS_CC_NEW": ("naturalgas_hframe_cc_moderate_0", True),
    "GAS_CT_NEW": ("naturalgas_fframe_ct_moderate_0", True),
}
VRE = {"SOLAR": "utilitypv_class1%", "WIND": "landbasedwind_class3%"}


def med(con, sql, params=()):
    s = pd.read_sql(sql, con, params=params).iloc[:, 0]
    return float(s.median()) if len(s) else float("nan")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--us-db", type=Path, default=HERE.parent / "temoa/v1_26z_conus.sqlite")
    ap.add_argument("--out", type=Path, default=HERE / "data/tech_params.csv")
    a = ap.parse_args()
    con = sqlite3.connect(f"file:{a.us_db}?mode=ro", uri=True)
    rows = []

    for tech, (us, new) in FOSSIL.items():
        eff = med(con, "SELECT efficiency FROM efficiency WHERE tech=?", (us,))
        life = med(con, "SELECT lifetime FROM lifetime_tech WHERE tech=?", (us,))
        vintages = VINTAGE_MAP.items() if new else [(2020, 2000)]
        for ours, usv in vintages:
            rows.append(dict(
                tech=tech, vintage=ours, us_tech=us,
                capex_usd_per_mw=med(con, "SELECT cost FROM cost_invest WHERE tech=? AND vintage=?", (us, usv)) if new else None,
                fom_usd_per_mw_yr=med(con, "SELECT cost FROM cost_fixed WHERE tech=? AND vintage=? AND period=?",
                                      (us, usv, usv if new else 2030)),
                vom_usd_per_mwh=med(con, "SELECT cost FROM cost_variable WHERE tech=? AND vintage=? AND period=?",
                                    (us, usv, usv if new else 2030)),
                efficiency=eff, lifetime_yr=life, loan_rate=0.075 if new else None, cf_mean=None))

    cf = pd.read_sql("""SELECT f.region, f.tech, SUM(f.factor*s.segment_fraction)/168.0 AS cf
                        FROM capacity_factor_tech f JOIN time_season s USING (season)
                        WHERE f.tech LIKE 'utilitypv_class1%' OR f.tech LIKE 'landbasedwind_class3%'
                        GROUP BY f.region, f.tech""", con)
    ci = pd.read_sql("SELECT region, tech, vintage, cost AS capex FROM cost_invest", con)
    fo = pd.read_sql("SELECT region, tech, vintage, cost AS fom FROM cost_fixed WHERE period=vintage", con)
    life = pd.read_sql("SELECT region, tech, lifetime FROM lifetime_tech", con)
    for kind, pattern in VRE.items():
        g = cf[cf.tech.str.match(pattern.replace("%", ".*"))].copy()
        g["bin"] = pd.qcut(g.cf, 3, labels=["LOW", "MID", "HIGH"])
        g = g.merge(life, on=["region", "tech"])
        for b, gb in g.groupby("bin", observed=True):
            for ours, usv in VINTAGE_MAP.items():
                k = gb[["region", "tech"]]
                cap = k.merge(ci[ci.vintage == usv], on=["region", "tech"]).capex.median()
                fom = k.merge(fo[fo.vintage == usv], on=["region", "tech"]).fom.median()
                rows.append(dict(tech=f"{kind}_{b}", vintage=ours, us_tech=pattern + f" ({b.lower()} CF tercile, n={len(gb)})",
                                 capex_usd_per_mw=cap, fom_usd_per_mw_yr=fom, vom_usd_per_mwh=0.0,
                                 efficiency=1.0, lifetime_yr=gb.lifetime.median(), loan_rate=0.075,
                                 cf_mean=gb.cf.median()))

    out = pd.DataFrame(rows)
    out.to_csv(a.out, index=False, float_format="%.6g")
    print(out.to_string(index=False))

    # Fuel prices (US AEO 2026 reference, median over census divisions) and CO2 factors
    fuel = []
    for name, like in [("NATURAL_GAS", "import_%_reference_naturalgas"), ("COAL", "import_%_reference_coal")]:
        co2 = med(con, "SELECT activity FROM emission_activity WHERE tech LIKE ? AND emis_comm='CO2'", (like,))
        for ours, usv in VINTAGE_MAP.items():
            fuel.append(dict(fuel=name, period=ours, usd_per_mwh_thermal=med(
                con, "SELECT cost FROM cost_variable WHERE tech LIKE ? AND period=?", (like, usv)),
                co2_t_per_mwh_thermal=co2))
    pd.DataFrame(fuel).to_csv(a.out.parent / "fuel_prices.csv", index=False, float_format="%.6g")
    print(pd.DataFrame(fuel).to_string(index=False))


if __name__ == "__main__":
    main()
