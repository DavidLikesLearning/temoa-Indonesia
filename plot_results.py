#!/usr/bin/env python3
"""Plot a solved Indonesia model: bar charts and island maps.

Reads Temoa's output tables from the sqlite and writes PNGs to figures/:

  bars_generation.png       annual generation by technology, per island and period (TWh/yr)
  bars_capacity.png         installed capacity by technology (GW)
  bars_new_capacity.png     new capacity built in each period (GW)
  bars_costs.png            average annual cost by component ($B/yr, undiscounted)
  map_generation_mix.png    islands shaded by generation, pie of the mix on each
  map_avg_cost.png          average system cost per MWh of demand ($/MWh)
  map_new_capacity.png      new capacity built (GW)
  map_co2.png               CO2 emissions (Mt/yr)

Each map stacks the two periods vertically.

Usage:
  python plot_results.py                         # newest scenario in indonesia_4island.sqlite
  python plot_results.py --db other.sqlite --scenario my_scenario --out figures_other
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize
from matplotlib.patches import Patch

from label_declutter import declutter_labels

HERE = Path(__file__).resolve().parent
REGIONS = ["JAVA", "SUMATRA", "KALIMANTAN", "SULAWESI"]
REGION_NAMES = {"JAVA": "Java-Bali", "SUMATRA": "Sumatra", "KALIMANTAN": "Kalimantan", "SULAWESI": "Sulawesi"}
# Fixed stack order and colours, shared by every technology chart
TECH_COLORS = {"Coal": "black", "Natural gas": "#8c564b", "Solar": "#E6C200", "Wind": "tab:cyan"}
COST_COLORS = dict(zip(["Investment", "Fixed O&M", "Variable O&M", "Fuel"],
                       plt.get_cmap("Dark2").colors[:4]))


def family(tech: str) -> str | None:
    for prefix, fam in [("COAL", "Coal"), ("GAS_", "Natural gas"), ("SOLAR", "Solar"), ("WIND", "Wind")]:
        if tech.startswith(prefix):
            return fam
    return None   # fuel supply and distribution are not generators


# ---------------------------------------------------------------- data

def load(db: Path, scenario: str | None):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    q = lambda s, *p: pd.read_sql(s, con, params=p)
    if scenario is None:
        scenario = con.execute("SELECT scenario FROM output_objective ORDER BY rowid DESC LIMIT 1").fetchone()
        if scenario is None:
            raise SystemExit(f"No results in {db}. Run: temoa run config.toml --silent")
        scenario = scenario[0]
    periods = [p for (p,) in con.execute("SELECT period FROM time_period WHERE flag='f' ORDER BY period")]
    length = dict(zip(periods[:-1], np.diff(periods)))          # years each period represents
    periods = periods[:-1]

    gen = q("SELECT region, period, tech, SUM(flow) v FROM output_flow_out "
            "WHERE scenario=? AND output_comm='ELC' GROUP BY 1,2,3", scenario)
    cap = q("SELECT region, period, tech, SUM(capacity) v FROM output_net_capacity "
            "WHERE scenario=? GROUP BY 1,2,3", scenario)
    new = q("SELECT region, vintage AS period, tech, SUM(capacity) v FROM output_built_capacity "
            "WHERE scenario=? GROUP BY 1,2,3", scenario)
    cost = q("SELECT region, period, tech, SUM(invest) invest, SUM(fixed) fixed, SUM(var) var "
             "FROM output_cost WHERE scenario=? GROUP BY 1,2,3", scenario)
    co2 = q("SELECT region, period, SUM(emission) v FROM output_emission "
            "WHERE scenario=? AND emis_comm='CO2' GROUP BY 1,2", scenario)
    dem = q("SELECT region, period, demand v FROM demand")
    con.close()

    for d in (gen, cap, new):
        d["family"] = d.tech.map(family)
    gen, cap, new = (d.dropna(subset=["family"]) for d in (gen, cap, new))
    new = new[new.period.isin(periods)]

    # costs: period totals -> average per year, split into components
    cost["years"] = cost.period.map(length)
    is_fuel = cost.tech.str.startswith("IMP_")
    comp = pd.concat([
        cost.assign(component="Investment", v=cost.invest),
        cost.assign(component="Fixed O&M", v=cost.fixed),
        cost[~is_fuel].assign(component="Variable O&M", v=cost[~is_fuel]["var"]),
        cost[is_fuel].assign(component="Fuel", v=cost[is_fuel]["var"]),
    ])
    comp["v"] = comp.v / comp.years
    return scenario, periods, gen, cap, new, comp, co2, dem


def pivot(d, col, order):
    p = d.pivot_table(index=["region", "period"], columns=col, values="v", aggfunc="sum").fillna(0)
    return p[[c for c in order if c in p.columns]]


# ---------------------------------------------------------------- bars

def stacked_bars(table, periods, colors, ylabel, title, path):
    fig, ax = plt.subplots(figsize=(10, 5.5), facecolor="white")
    ax.set_facecolor("white")
    width, gap = 0.38, 0.06
    xticks, xlabels = [], []
    for i, r in enumerate(REGIONS):
        for j, p in enumerate(periods):
            x = i * (len(periods) * (width + gap) + 0.5) + j * (width + gap)
            bottom = 0.0
            row = table.loc[(r, p)] if (r, p) in table.index else pd.Series(dtype=float)
            for k in colors:
                v = float(row.get(k, 0.0))
                if v:
                    ax.bar(x, v, width, bottom=bottom, color=colors[k], edgecolor="none")
                    bottom += v
            ax.text(x, bottom, f"{bottom:,.0f}" if bottom >= 10 else f"{bottom:.1f}",
                    ha="center", va="bottom", fontsize=8)
            xticks.append(x)
            xlabels.append(f"{p}\n{REGION_NAMES[r]}" if j == 0 else str(p))
    ax.set_xticks(xticks, xlabels, fontsize=9)
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=13, weight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    present = [k for k in colors if k in table.columns and table[k].abs().sum() > 0]
    handles = [Patch(color=colors[k], label=k) for k in present] or [Patch(color="white", label="(none)")]
    ax.legend(handles=handles[::-1], frameon=False, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    ax.margins(y=0.12)
    fig.tight_layout()
    fig.savefig(path, dpi=200, facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------- maps

def base_map(ax, regions, values, norm, cmap):
    ax.set_facecolor("white")
    other = regions[regions.region == "OTHER"]
    model = regions[regions.region != "OTHER"].copy()
    model["v"] = model.region.map(values)
    other.plot(ax=ax, color="#e6e6e6", edgecolor="#bbbbbb", linewidth=0.3)
    model.plot(ax=ax, color=[cmap(norm(v)) for v in model.v], edgecolor="#555555", linewidth=0.5)
    ax.set_xlim(94.5, 142)
    ax.set_ylim(-11.5, 6.5)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)


def map_figure(regions, periods, per_period, title, unit, fmt, path, cmap="YlOrRd", pies=None,
               zero_based=True):
    """per_period: {period: {region: value}}. pies: {period: DataFrame region x family}."""
    vals = [v for d in per_period.values() for v in d.values()]
    vmax = max(vals) if vals and max(vals) > 0 else 1.0
    vmin = 0.0 if zero_based or not vals else min(vals) - 0.15 * (vmax - min(vals) or 1.0)
    norm, cm = Normalize(vmin, vmax), plt.get_cmap(cmap)
    fig, axes = plt.subplots(len(periods), 1, figsize=(12, 3.9 * len(periods) + 1.2), facecolor="white",
                             gridspec_kw=dict(hspace=0.08))
    axes = np.atleast_1d(axes)
    anchor = regions.set_index("region")[["label_lon", "label_lat"]]
    for ax, p in zip(axes, periods):
        base_map(ax, regions, per_period[p], norm, cm)
        ax.set_title(str(p), fontsize=11, loc="left")
        if pies is not None:
            mix = pies[p]
            for r in REGIONS:
                if r not in mix.index or mix.loc[r].sum() <= 0:
                    continue
                lon, lat = anchor.loc[r]
                parts = [(mix.loc[r].get(k, 0.0), c) for k, c in TECH_COLORS.items()]
                parts = [(v, c) for v, c in parts if v > 0]       # zero wedges draw stray lines
                ins = ax.inset_axes([lon - 1.4, lat - 1.4, 2.8, 2.8], transform=ax.transData)
                ins.pie([v for v, _ in parts], colors=[c for _, c in parts],
                        wedgeprops=dict(linewidth=0.6, edgecolor="white"))
                ins.set_aspect("equal")
        anchors = {r: (anchor.loc[r, "label_lon"] + (0 if pies is None else 2.2),
                       anchor.loc[r, "label_lat"] - (0 if pies is None else 1.6)) for r in REGIONS}
        labels = {r: f"{REGION_NAMES[r]}\n{fmt(per_period[p].get(r, 0.0))}" for r in REGIONS}
        declutter_labels(ax, fig, anchors, labels, fontsize=8.5)
    fig.suptitle(title, fontsize=14, weight="bold", y=0.995)
    sm = ScalarMappable(norm=norm, cmap=cm)
    cbar = fig.colorbar(sm, ax=list(axes), orientation="horizontal", fraction=0.035, pad=0.03, aspect=50)
    cbar.set_label(unit)
    if pies is not None:
        fig.legend(handles=[Patch(color=c, label=k) for k, c in TECH_COLORS.items()],
                   loc="upper center", bbox_to_anchor=(0.5, 0.965), frameon=False, ncol=4)
    fig.savefig(path, dpi=200, facecolor="white", bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, default=HERE / "indonesia_4island.sqlite")
    ap.add_argument("--scenario", default=None, help="default: the most recent solved scenario")
    ap.add_argument("--map", type=Path, default=HERE / "maps/indonesia_regions.geojson")
    ap.add_argument("--out", type=Path, default=HERE / "figures")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    scenario, periods, gen, cap, new, comp, co2, dem = load(a.db, a.scenario)
    fams = list(TECH_COLORS)
    g = pivot(gen.assign(v=gen.v / 1e6), "family", fams)
    c = pivot(cap.assign(v=cap.v / 1e3), "family", fams)
    n = pivot(new.assign(v=new.v / 1e3), "family", fams)
    k = pivot(comp.assign(v=comp.v / 1e9), "component", list(COST_COLORS))

    stacked_bars(g, periods, TECH_COLORS, "Generation (TWh per year)", "Electricity generation by island", a.out / "bars_generation.png")
    stacked_bars(c, periods, TECH_COLORS, "Installed capacity (GW)", "Installed capacity by island", a.out / "bars_capacity.png")
    stacked_bars(n, periods, TECH_COLORS, "New capacity (GW)", "New capacity built in each period", a.out / "bars_new_capacity.png")
    stacked_bars(k, periods, COST_COLORS, "Average cost ($ billion per year, undiscounted)", "Power system cost by island", a.out / "bars_costs.png")

    regions = gpd.read_file(a.map)
    tot = lambda t: {p: t.xs(p, level="period").sum(axis=1).to_dict() if p in t.index.get_level_values("period") else {}
                     for p in periods}
    demand = dem.set_index(["region", "period"]).v
    total_cost = k.sum(axis=1) * 1e9
    avg_cost = {p: {r: total_cost.get((r, p), 0.0) / demand[(r, p)] for r in REGIONS if (r, p) in demand}
                for p in periods}
    co2p = {p: (co2[co2.period == p].set_index("region").v / 1e6).to_dict() for p in periods}
    pies = {p: g.xs(p, level="period") if p in g.index.get_level_values("period") else pd.DataFrame()
            for p in periods}

    map_figure(regions, periods, tot(g), "Electricity generation and mix by island",
               "Generation (TWh per year)", lambda v: f"{v:,.0f} TWh", a.out / "map_generation_mix.png",
               cmap="Blues", pies=pies)
    map_figure(regions, periods, avg_cost, "Average power system cost per MWh of demand",
               "Average cost ($/MWh, undiscounted)", lambda v: f"${v:,.0f}/MWh", a.out / "map_avg_cost.png", cmap="YlOrRd",
               zero_based=False)
    map_figure(regions, periods, tot(n), "New capacity built by island",
               "New capacity (GW)", lambda v: f"{v:,.1f} GW", a.out / "map_new_capacity.png", cmap="Greens")
    map_figure(regions, periods, co2p, "CO2 emissions from power by island",
               "CO2 (Mt per year)", lambda v: f"{v:,.0f} Mt", a.out / "map_co2.png", cmap="Greys")
    print(f"Scenario {scenario}: wrote {len(list(a.out.glob('*.png')))} figures to {a.out}")


if __name__ == "__main__":
    main()
