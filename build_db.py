#!/usr/bin/env python3
"""Build indonesia_4island.sqlite (Temoa v4) from the CSVs in data/.

Regions JAVA, SUMATRA, KALIMANTAN, SULAWESI; no transmission between them.
Periods 2026 (2026-2029) and 2030 (2030-2034); 2035 closes the horizon.
Time: 2 seasons (wet, dry) x 24 hours = 48 slices per year.

Load: a daily sine, 1 + amplitude*cos(2*pi*(h - peak_hour)/24), scaled so
each region's annual total is data/load.csv's annual_mwh.
Solar: a half-sine from 06:00 to 18:00, scaled to each bin's mean capacity
factor. Wind: a mild day/night swing (+-15%), scaled to each bin's mean.

Usage:  python build_db.py            (overwrites indonesia_4island.sqlite)
        python build_db.py --out other.sqlite
"""
from __future__ import annotations

import argparse
import math
import sqlite3
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
D = HERE / "data"
REGIONS = ["JAVA", "SUMATRA", "KALIMANTAN", "SULAWESI"]
EXISTING_VINTAGE = 2020
PERIODS = [2026, 2030]
HORIZON_END = 2035
SEASONS = {"wet": 0.5, "dry": 0.5}      # season: fraction of the year
HOURS = range(1, 25)                    # tod 1..24; tod h covers clock hour h-1 to h
C2A = 8760.0                            # MW of capacity -> MWh per year


def solar_shape(h):
    mid = h - 0.5
    return max(0.0, math.sin(math.pi * (mid - 6) / 12)) if 6 <= mid <= 18 else 0.0


def wind_shape(h):
    return 1 + 0.15 * math.cos(2 * math.pi * (h - 3) / 24)   # windier at night


def profile(shape, mean_cf):
    raw = [shape(h) for h in HOURS]
    scale = mean_cf * len(raw) / sum(raw)
    out = [min(1.0, r * scale) for r in raw]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=HERE / "indonesia_4island.sqlite")
    a = ap.parse_args()
    a.out.unlink(missing_ok=True)
    con = sqlite3.connect(a.out)
    con.executescript((HERE / "schema.sql").read_text())
    ins = lambda table, cols, rows: con.executemany(
        f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", rows)

    tp = pd.read_csv(D / "tech_params.csv")
    fuel = pd.read_csv(D / "fuel_prices.csv")
    load = pd.read_csv(D / "load.csv")
    exist = pd.read_csv(D / "existing_capacity.csv")
    caps = pd.read_csv(D / "resource_caps.csv")

    # ---- metadata, regions, time ----
    ins("metadata", ["element", "value", "notes"], [
        ("DB_MAJOR", 4, ""), ("DB_MINOR", 0, ""), ("days_per_period", 365, "")])
    ins("metadata_real", ["element", "value", "notes"], [
        ("global_discount_rate", 0.02, "same as OEO US"),
        ("default_loan_rate", 0.075, "same as OEO US loan_rate")])
    ins("region", ["region", "notes"], [(r, "") for r in REGIONS])
    ins("sector_label", ["sector", "notes"], [
        ("electricity", "generation"), ("supply", "fuel supply"), ("distribution", "delivery to demand")])
    ins("time_period", ["sequence", "period", "flag"],
        [(1, EXISTING_VINTAGE, "e")] + [(i + 2, p, "f") for i, p in enumerate(PERIODS + [HORIZON_END])])
    ins("time_season", ["sequence", "season", "segment_fraction", "notes"],
        [(i + 1, s, f, "") for i, (s, f) in enumerate(SEASONS.items())])
    ins("time_of_day", ["sequence", "tod", "hours", "notes"], [(h, str(h), 1.0, "") for h in HOURS])

    # ---- commodities ----
    ins("commodity", ["name", "flag", "description", "units"], [
        ("ethos", "s", "free source commodity", None),
        ("NATURAL_GAS", "p", "natural gas, MWh thermal", "MWh"),
        ("COAL", "p", "coal, MWh thermal", "MWh"),
        ("ELC", "p", "electricity at the busbar", "MWh"),
        ("DEMAND_ELC", "d", "end-use electricity demand", "MWh"),
        ("CO2", "e", "CO2 emissions", "t")])

    # ---- technologies ----
    techs = [  # tech, flag, sector, curtail, unlim_cap, description
        ("IMP_GAS", "p", "supply", 0, 1, "natural gas supply at US AEO 2026 reference price"),
        ("IMP_COAL", "p", "supply", 0, 1, "coal supply at US AEO 2026 reference price"),
        ("ELC_DIST", "p", "distribution", 0, 1, "busbar to demand, lossless"),
    ]
    for t in tp.tech.unique():
        techs.append((t, "p", "electricity", int(t.startswith(("SOLAR", "WIND"))), 0,
                      tp[tp.tech == t].us_tech.iloc[0]))
    ins("technology", ["tech", "flag", "sector", "curtail", "unlim_cap", "description"], techs)

    eff, ci, cf, cv, lt, lr, emis, c2a = [], [], [], [], [], [], [], []
    for r in REGIONS:
        # fuel supply and distribution: vintage = existing period, never retire
        for t, out in [("IMP_GAS", "NATURAL_GAS"), ("IMP_COAL", "COAL")]:
            eff.append((r, "ethos", t, EXISTING_VINTAGE, out, 1.0))
        eff.append((r, "ELC", "ELC_DIST", EXISTING_VINTAGE, "DEMAND_ELC", 1.0))
        for t in ["IMP_GAS", "IMP_COAL", "ELC_DIST"]:
            lt.append((r, t, 1000))
        for f in fuel.itertuples():
            t = "IMP_GAS" if f.fuel == "NATURAL_GAS" else "IMP_COAL"
            cv.append((r, f.period, t, EXISTING_VINTAGE, f.usd_per_mwh_thermal, "$/MWh"))
            emis_row = (r, "CO2", "ethos", t, EXISTING_VINTAGE, f.fuel, f.co2_t_per_mwh_thermal, "t/MWh")
            if emis_row not in emis:
                emis.append(emis_row)

        for x in tp.itertuples():
            inp = {"COAL": "COAL", "GAS_": "NATURAL_GAS"}.get(x.tech[:4], "ethos")
            eff.append((r, inp, x.tech, int(x.vintage), "ELC", x.efficiency))
            if not pd.isna(x.capex_usd_per_mw):
                ci.append((r, x.tech, int(x.vintage), x.capex_usd_per_mw, "$/MW"))
                lr.append((r, x.tech, int(x.vintage), x.loan_rate))
            for p in PERIODS:
                if p >= x.vintage:
                    cf.append((r, p, x.tech, int(x.vintage), x.fom_usd_per_mw_yr, "$/MWyr"))
                    if x.vom_usd_per_mwh > 0:
                        cv.append((r, p, x.tech, int(x.vintage), x.vom_usd_per_mwh, "$/MWh"))
        for t, g in tp.groupby("tech"):
            lt.append((r, t, float(g.lifetime_yr.iloc[0])))
            c2a.append((r, t, C2A, "MWh/MW-yr"))

    ins("efficiency", ["region", "input_comm", "tech", "vintage", "output_comm", "efficiency"], eff)
    ins("cost_invest", ["region", "tech", "vintage", "cost", "units"], ci)
    ins("cost_fixed", ["region", "period", "tech", "vintage", "cost", "units"], cf)
    ins("cost_variable", ["region", "period", "tech", "vintage", "cost", "units"], cv)
    ins("lifetime_tech", ["region", "tech", "lifetime"], lt)
    ins("loan_rate", ["region", "tech", "vintage", "rate"], lr)
    ins("emission_activity", ["region", "emis_comm", "input_comm", "tech", "vintage",
                              "output_comm", "activity", "units"], emis)
    ins("capacity_to_activity", ["region", "tech", "c2a", "units"], c2a)

    # ---- existing capacity and resource caps ----
    ins("existing_capacity", ["region", "tech", "vintage", "capacity", "units", "notes"],
        [(e.region, e.tech, EXISTING_VINTAGE, e.capacity_mw, "MW", e.notes) for e in exist.itertuples()])
    ins("limit_capacity", ["region", "period", "tech_or_group", "operator", "capacity", "units", "notes"],
        [(c.region, p, c.tech, "le", c.max_capacity_mw, "MW", c.notes)
         for c in caps.itertuples() for p in PERIODS])

    # ---- solar and wind hourly capacity factors (same in both seasons) ----
    cft = []
    for t, g in tp[tp.cf_mean.notna()].groupby("tech"):
        prof = profile(solar_shape if t.startswith("SOLAR") else wind_shape, g.cf_mean.iloc[0])
        cft += [(r, s, str(h), t, prof[h - 1]) for r in REGIONS for s in SEASONS for h in HOURS]
    ins("capacity_factor_tech", ["region", "season", "tod", "tech", "factor"], cft)

    # ---- demand and its sine distribution ----
    ins("demand", ["region", "period", "commodity", "demand", "units", "notes"],
        [(l.region, l.period, "DEMAND_ELC", l.annual_mwh, "MWh", l.notes) for l in load.itertuples()])
    dsd = []
    for l in load.itertuples():
        w = {(s, h): frac / len(HOURS) * (1 + l.amplitude * math.cos(2 * math.pi * (h - l.peak_hour) / 24))
             for s, frac in SEASONS.items() for h in HOURS}
        tot = sum(w.values())
        dsd += [(l.region, l.period, s, str(h), "DEMAND_ELC", v / tot) for (s, h), v in w.items()]
    ins("demand_specific_distribution", ["region", "period", "season", "tod", "demand_name", "dsd"], dsd)

    con.commit()
    bad = con.execute("PRAGMA foreign_key_check").fetchall()
    con.close()
    print(f"Wrote {a.out}  ({len(eff)} efficiency rows, {len(cft)} capacity factors, {len(dsd)} dsd rows)")
    if bad:
        print("FOREIGN KEY PROBLEMS:", bad[:10])


if __name__ == "__main__":
    main()
