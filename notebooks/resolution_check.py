"""Temporal resolution table of the green-caribou paper (Appendix F): co2-zero-nh3 at 1 h against 3 h.

Usage: .venv/bin/python notebooks/resolution_check.py [SET]     default TD30-Caverns-PHS, the paper's runs
"""
import sys
from pathlib import Path

import pandas as pd
import pypsa

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paper_metrics import metrics  # noqa: E402

NETWORKS = Path(__file__).resolve().parents[1] / "results/europe-year-140/networks"
SET = sys.argv[1] if len(sys.argv) > 1 else "TD30-Caverns-PHS"

rows = {}
for res in ("3h", "1h"):
    n = pypsa.Network(str(NETWORKS / f"elec_s_140_ec_lcopt_Co2zero-{res}-NH3-{SET}.nc"))
    row = metrics(n)
    gens = n.generators[n.generators.carrier != "load shedding"].groupby("carrier").p_nom_opt.sum() / 1e3
    row["battery_charger_GW"] = n.links.p_nom_opt[n.links.carrier == "battery charger"].sum() / 1e3
    for carrier in ("solar", "onwind", "nuclear"):
        row[f"{carrier}_GW"] = gens.get(carrier, 0.0)
    rows[res] = row

table = pd.DataFrame(rows)
table.loc["capacity_H2_caverns_and_tanks_GWh"] = table.loc["capacity_H2_GWh"] + table.loc["capacity_H2_cavern_GWh"]
keep = ["LCOE_EUR_per_MWh", "lost_load_TWh", "capacity_battery_GWh", "battery_charger_GW", "delivered_battery_TWh",
        "capacity_PHS_GWh", "delivered_PHS_TWh", "capacity_H2_caverns_and_tanks_GWh", "capacity_NH3_GWh",
        "delivered_NH3_TWh", "solar_GW", "onwind_GW", "nuclear_GW"]
table = table.loc[keep].astype(float)
table["change_%"] = 100 * (table["1h"] / table["3h"] - 1)
print(table.round(2).to_string())
