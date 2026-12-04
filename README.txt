TEMOA INDONESIA: 4-ISLAND TOY MODEL
===================================

A small Temoa v4 capacity-expansion model of Indonesia's four largest power systems.
It is a starting skeleton: the costs are real (US OEO numbers), while the loads and the
existing fleet are rough approximations to be replaced.

  Regions       JAVA (Java-Madura-Bali grid), SUMATRA, KALIMANTAN, SULAWESI.
                No transmission between them.
  Periods       2026 (covers 2026-2029) and 2030 (covers 2030-2034).
                2035 only closes the horizon.
  Time          2 seasons (wet, dry; half a year each) x 24 hours = 48 slices per year
  Technologies  existing coal, existing gas; new gas CC, new gas CT;
                solar and wind in 3 performance bins each (_LOW, _MID, _HIGH)
  Load          a daily sine curve (peak at 19:00, +-20%) scaled to each island's annual demand
  Solve time    about 1 second with HiGHS

Java is used instead of Papua because Papua is larger by area but has very little load.
Java-Madura-Bali carries about 70% of national demand.


SET UP THE ENVIRONMENT (ONCE)
-----------------------------

You need Python 3.12 or 3.13 and git. Everything else is in requirements.txt: Temoa 4.1.0
from GitHub, Pyomo 6.9.5, the HiGHS solver, and pandas, geopandas and matplotlib for the plots.

    cd ~/Desktop/Todo/Hubs/temoa-indonesia
    python3 -m venv .venv
    source .venv/bin/activate
    pip install --upgrade pip
    pip install -r requirements.txt
    temoa --version                                      # should print 4.1.0
    python -c "import pyomo; print(pyomo.__version__)"   # must be < 6.10 (6.9.5)

- With conda: run "conda create -n temoa-indonesia python=3.13", then
  "conda activate temoa-indonesia" and the same "pip install -r requirements.txt".
- Keep Pyomo below 6.10. Version 6.10.0 builds models about 10x slower. Re-check after any
  later pip install, because another package can pull a newer Pyomo in.
- Gurobi is optional: run "pip install gurobipy", have a license, and set
  solver = "gurobi" in config.toml.
- On David's machine, the sibling repo's environment already has everything:
      source ../temoa/temoa_env/bin/activate


RUN IT FROM THE COMMAND LINE
----------------------------

    cd ~/Desktop/Todo/Hubs/temoa-indonesia
    source .venv/bin/activate            # or the environment from the setup step
    temoa run config.toml --silent       # solve (about 1 s)
    python plot_results.py               # figures/ (bar charts and maps)

To rebuild the database from the CSVs first, run "python build_db.py".

- Results are written into indonesia_4island.sqlite (the output_* tables).
- A spreadsheet and the log go to output_files/<timestamp>/indonesia_4island.xlsx.
- Without --silent, Temoa asks you to confirm the settings first (answer y).
- To use Gurobi instead of HiGHS, set solver = "gurobi" in config.toml.

Quick look at results:

    sqlite3 -header -column indonesia_4island.sqlite \
      "SELECT region, period, tech, ROUND(SUM(flow)/1e6,1) AS TWh FROM output_flow_out
       WHERE output_comm='ELC' GROUP BY 1,2,3 ORDER BY 1,2,4 DESC"
    sqlite3 indonesia_4island.sqlite "SELECT * FROM output_objective"
    sqlite3 -header -column indonesia_4island.sqlite "SELECT * FROM output_net_capacity"


FILES
-----

  indonesia_4island.sqlite        The model database. It is input for Temoa, and Temoa writes
                                  its results back into it.
  config.toml                     Temoa run settings
  data/*.csv                      The editable inputs build_db.py reads (see EDITING THE DATA)
  build_db.py                     Rebuilds the sqlite from data/*.csv and schema.sql.
                                  THIS OVERWRITES THE SQLITE, including any results in it.
  derive_us_costs.py              Regenerates data/tech_params.csv and data/fuel_prices.csv
                                  from the US OEO database
  requirements.txt                Pinned Python packages (see SET UP THE ENVIRONMENT)
  schema.sql                      Empty Temoa v4 schema, copied from the OEO US 26-zone database
  plot_results.py                 Bar charts and island maps of a solved run, written to figures/
  label_declutter.py              Helper that keeps map labels from overlapping
  maps/indonesia_regions.geojson  The four model regions, plus OTHER as grey context (0.5 MB)
  maps/make_island_map.py         Rebuilds that geojson from the province file
  maps/source/                    Original province boundaries (geoBoundaries IDN ADM1,
                                  simplified) and their metadata


PLOTTING THE RESULTS
--------------------

After a run:

    python plot_results.py            # newest scenario in indonesia_4island.sqlite -> figures/
    python plot_results.py --db other.sqlite --scenario my_run --out figures_my_run

  bars_generation.png      annual generation by technology, per island and period (TWh/yr)
  bars_capacity.png        installed capacity by technology (GW)
  bars_new_capacity.png    new capacity built in each period (GW)
  bars_costs.png           average annual cost by component: investment, fixed O&M,
                           variable O&M, fuel ($B/yr, undiscounted)
  map_generation_mix.png   islands shaded by generation, with a pie of the mix on each
  map_avg_cost.png         average system cost per MWh of demand ($/MWh)
  map_new_capacity.png     new capacity built (GW)
  map_co2.png              CO2 emissions (Mt/yr)

- Each map stacks the two periods vertically.
- Colours are fixed per technology (coal black, gas brown, solar yellow, wind cyan), so charts
  from different runs can be compared directly.
- To add a technology family, extend family() and TECH_COLORS at the top of plot_results.py.

Map files. Province boundaries come from geoBoundaries gbOpen IDN ADM1 (2017 boundaries).
That data is built from OpenStreetMap and licensed under ODbL 1.0, so any published figure
must carry the credit:

    Boundaries (c) OpenStreetMap contributors, via geoBoundaries

maps/make_island_map.py groups the provinces into the model regions:

  JAVA        Banten, Jakarta, West, Central and East Java, Yogyakarta, Bali
  SUMATRA     the ten Sumatran provinces, including Riau Islands and Bangka-Belitung
  KALIMANTAN  the five Kalimantan provinces
  SULAWESI    the six Sulawesi provinces

To change the grouping, edit PROVINCE_TO_REGION in that script and rerun
"python maps/make_island_map.py". For example, you might move West Nusa Tenggara (Lombok)
into JAVA, or add a fifth region.


WHERE THE NUMBERS COME FROM
---------------------------

Costs and performance: the US OEO 26-zone database (../temoa/v1_26z_conus.sqlite, which is
the published usp_26z_base.sqlite; ATB 2024 moderate, AEO 2026 reference fuel prices).
Each value is the median over all US regions. Our 2026 vintage uses the US 2027 vintage.

  Tech                US source                       Capex $/kW        Fixed O&M   Var O&M  Effic-  Mean CF
                                                      2026 / 2030       $/kW-yr     $/MWh    iency
  COAL_EXIST          conventional_steam_coal_2       existing only     77          2.06     0.285   -
  GAS_CC_EXIST        natural_gas_fired_comb._cycle_1 existing only     13          3.96     0.438   -
  GAS_CC_NEW          naturalgas_hframe_cc_moderate_0 1477 / 2202       31 / 30     2.0      0.558   -
  GAS_CT_NEW          naturalgas_fframe_ct_moderate_0 1106 / 1539       25 / 24     6.75     0.351   -
  SOLAR_LOW/MID/HIGH  utilitypv_class1, CF terciles   ~1410-1520 /      21 / 19     0        -       0.245 / 0.257 / 0.286
                                                      ~1260-1360
  WIND_LOW/MID/HIGH   landbasedwind_class3, terciles  ~1740-1940 /      30 / 29     0        -       0.318 / 0.427 / 0.490
                                                      ~1650-1850

The "performance bins" work like this. OEO has hundreds of US resource-region variants for
solar and wind, each with its own capacity-factor profile and cost. They are ranked by annual
capacity factor and split into three terciles. Each bin takes its tercile's median capacity
factor and cost. Exact values are in data/tech_params.csv.

- Loan rate is 7.5%, lifetime 30 years for new plants, and the discount rate is 2%
  (all as in OEO).
- Fuel: gas $13.1 / $15.8 per MWh-thermal, coal $8.8 / $8.6 per MWh-thermal (2026 / 2030).
- CO2: 0.181 t/MWh-thermal for gas and 0.326 for coal, charged on the fuel-supply technologies.
- OEO has no new-build coal, so coal here is existing-only. See ADDING A TECHNOLOGY to add one.

Hourly shapes are synthetic. Solar is a half-sine from 06:00 to 18:00, wind has a +-15%
day/night swing, and each is scaled to its bin's mean capacity factor. Both seasons use the
same shapes. Note that US resource quality is not Indonesian resource quality: equatorial wind
is mostly weak, so the US wind bins are optimistic.

Loads (data/load.csv): APPROXIMATE.
- PLN sold 285.2 TWh in 2023, and 270.8 TWh in 2022.
- The 2022 split was Java-Madura-Bali 194.4 TWh, Sumatra + Kalimantan 56.05 TWh, and
  Sulawesi + Maluku + Papua + Nusa Tenggara 20.34 TWh.
- Sumatra and Kalimantan are split about 76/24, and Sulawesi gets about 60% of the
  eastern group.
- Everything is grown at 5% a year: 2026 = 237 / 52 / 16 / 15 TWh, and 2030 is 1.05^4
  times that.
- These are retail sales, so network losses and captive (off-grid industrial) load are
  excluded.
- Sources: https://en.tempo.co/read/1821447/plns-electricity-sales-up-5-32-to-285-23-twh-in-2023
           https://voi.id/en/amp/252417

Existing capacity (data/existing_capacity.csv) and resource caps (data/resource_caps.csv):
PLACEHOLDERS.
- Fleet sizes are order-of-magnitude guesses, e.g. Java 30 GW coal and 14 GW gas.
- All gas is lumped into one combined-cycle class.
- Hydro, geothermal, diesel and biomass are left out.
- Caps on the better solar and wind bins are arbitrary. Without some cap, every bin but the
  best is pointless.


EDITING THE DATA
----------------

There are two ways. Route A is preferred because the CSVs stay the record of what went in.

Route A: edit the CSVs, rebuild

    # edit data/load.csv, data/existing_capacity.csv, data/resource_caps.csv, ...
    python build_db.py          # overwrites indonesia_4island.sqlite (and any results in it)
    temoa run config.toml --silent

  load.csv               region, period, annual_mwh, amplitude, peak_hour, notes
                         Annual energy plus the shape of the daily sine.
  existing_capacity.csv  region, tech, capacity_mw, notes
                         Built before 2026 (vintage 2020).
  resource_caps.csv      region, tech, max_capacity_mw, notes
                         Upper bound on total capacity in each period.
  tech_params.csv        tech, vintage, us_tech, capex_usd_per_mw, fom_usd_per_mw_yr,
                         vom_usd_per_mwh, efficiency, lifetime_yr, loan_rate, cf_mean
                         One row per vintage. Gas techs must start with GAS_ and coal with
                         COAL; anything else is treated as renewable (input ethos).
  fuel_prices.csv        fuel, period, usd_per_mwh_thermal, co2_t_per_mwh_thermal

To change the time resolution (more seasons, different hours), edit SEASONS and HOURS at the
top of build_db.py.

Route B: edit the sqlite directly

Use this when the new data is already an hourly table. Open it with
"sqlite3 indonesia_4island.sqlite" or DB Browser for SQLite. The tables that matter:

  demand                         annual demand, MWh
                                 keys: region, period, commodity=DEMAND_ELC
  demand_specific_distribution   fraction of annual demand in each slice;
                                 MUST SUM TO 1 per region and period
                                 keys: region, period, season, tod, demand_name, dsd
  existing_capacity              MW built before 2026
                                 keys: region, tech, vintage=2020
  capacity_factor_tech           hourly availability, 0-1, for solar/wind
                                 keys: region, season, tod, tech, factor
  limit_capacity                 caps (le) or floors (ge) on total MW
                                 keys: region, period, tech_or_group, operator
  cost_invest / cost_fixed /     $/MW, $/MW-yr, $/MWh
  cost_variable                  keys: region, (period), tech, vintage
  efficiency                     defines which processes exist: input -> tech -> output
                                 keys: region, input_comm, tech, vintage, output_comm
  time_season / time_of_day      the slices; segment_fraction must sum to 1

Examples (type these inside sqlite3):

Change an island's annual load:

    UPDATE demand SET demand = 245e6 WHERE region='JAVA' AND period=2026;

Replace the sine with a real load curve. Put it in a CSV load_curve.csv with columns
region,period,season,tod,mw (tod 1-24, season wet/dry):

    .mode csv
    .import load_curve.csv lc_raw          -- first line of the CSV becomes the column names
    -- weight each hour by its season's share of the year, then normalise to sum to 1
    CREATE TEMP TABLE lc AS
      SELECT l.region, l.period, l.season, l.tod, l.mw * s.segment_fraction AS w
      FROM lc_raw l JOIN time_season s USING (season);
    UPDATE demand_specific_distribution AS d
      SET dsd = (SELECT w / (SELECT SUM(w) FROM lc t WHERE t.region=d.region AND t.period=d.period)
                 FROM lc WHERE lc.region=d.region AND lc.period=d.period
                   AND lc.season=d.season AND lc.tod=d.tod)
      WHERE EXISTS (SELECT 1 FROM lc WHERE lc.region=d.region AND lc.period=d.period);
    DROP TABLE lc_raw;
    -- check: every row should be 1.0
    SELECT region, period, ROUND(SUM(dsd), 6) FROM demand_specific_distribution GROUP BY 1, 2;

Set the existing fleet:

    UPDATE existing_capacity SET capacity = 31500 WHERE region='JAVA' AND tech='COAL_EXIST';

Replace a solar profile, e.g. with hourly capacity factors from renewables.ninja averaged to
the 48 slices:

    UPDATE capacity_factor_tech SET factor = 0.62
     WHERE region='SULAWESI' AND tech='SOLAR_MID' AND season='dry' AND tod='12';

Add existing solar or wind. Any tech can have existing capacity, but it needs a vintage-2020
efficiency row:

    INSERT INTO efficiency (region, input_comm, tech, vintage, output_comm, efficiency)
      VALUES ('SULAWESI', 'ethos', 'WIND_MID', 2020, 'ELC', 1.0);
    INSERT INTO existing_capacity (region, tech, vintage, capacity, units)
      VALUES ('SULAWESI', 'WIND_MID', 2020, 147, 'MW');   -- e.g. Sidrap + Tolo
    INSERT INTO cost_fixed (region, period, tech, vintage, cost, units)
      SELECT 'SULAWESI', period, 'WIND_MID', 2020, 30045, '$/MWyr'
      FROM time_period WHERE flag='f' AND period<2035;


ADDING A TECHNOLOGY
-------------------

A new tech needs a row in the technology table. Then, for each region and vintage, it needs
rows in efficiency, lifetime_tech, capacity_to_activity (8760 MWh per MW-yr), cost_invest
plus loan_rate, and cost_fixed / cost_variable for each period it runs in. A capacity factor
profile is optional. The easiest way is to add rows to data/tech_params.csv, which
build_db.py turns into all of those tables.

For example, new coal at US ATB-like costs could be added like this (name it COAL_NEW so it
burns COAL; columns as in tech_params.csv, cf_mean left empty):

    COAL_NEW,2026,ATB new coal (user supplied),<capex $/MW>,<fom $/MW-yr>,<vom $/MWh>,0.39,40,0.075,

To add storage or transmission, copy the pattern from the US database
(../temoa/v1_26z_conus.sqlite: the batteries_* and transmission techs). Storage needs
flag='ps' in the technology table and a storage_duration row. Transmission is a technology
with exchange=1, and its efficiency rows use a linked region name such as JAVA-SUMATRA.


CHECKS AFTER EDITING
--------------------

    temoa run config.toml --build-only                           # validates without solving
    sqlite3 indonesia_4island.sqlite "PRAGMA foreign_key_check"  # should print nothing

If a run is infeasible, the usual cause is too little existing capacity combined with caps
that stop new builds, or a demand_specific_distribution that doesn't sum to 1.
