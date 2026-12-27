"""Potential for new pumped hydro at each node of the 140-node Europe network.

Usage: .venv/bin/python build_phs_potentials.py NETWORK
  NETWORK   networks/europe-year-140/elec_s_140.nc, for its nodes and existing hydro plants

The potential of each country is the realisable potential found by the European Commission's Joint
Research Centre (Gimeno-Gutiérrez and Lacal-Arántegui 2013, https://doi.org/10.2790/86815, Table 13)
for joining an existing reservoir to a new one within 5 km, with a head of at least 150 m, outside
Natura 2000 areas and at least 500 m from inhabited sites. Every site needs an existing reservoir, so
a country's potential is shared among its nodes in proportion to the power of their existing hydro
reservoirs and pumped hydro plants, or equally where the network has none (Cyprus). Countries that
the report does not cover (Denmark, Estonia, Latvia, Lithuania, Luxembourg, Malta and the
Netherlands) or finds without potential (Finland and North Macedonia) get no new pumped hydro.
Writes pypsa-earth/data/phs_potentials_s_140.csv, read through electricity: new_phs: potentials.
"""
import sys
from pathlib import Path

import pandas as pd
import pypsa

ROOT = Path(__file__).resolve().parent / "pypsa-earth"
POTENTIAL_GWH = {
    "AL": 71, "AT": 120, "BA": 36, "BE": 4, "BG": 76, "CH": 197, "CY": 18, "CZ": 79, "DE": 139,
    "ES": 915, "FR": 631, "GB": 750, "GR": 110, "HR": 47, "HU": 3, "IE": 9, "IT": 633, "ME": 69,
    "NO": 2356, "PL": 15, "PT": 99, "RO": 83, "RS": 109, "SE": 283, "SI": 11, "SK": 3,
}


def main(network_path):
    n = pypsa.Network(network_path)
    country = n.buses.country[n.buses.carrier == "AC"]
    hydro = n.storage_units[n.storage_units.carrier.isin(["hydro", "PHS"])]
    out = pd.DataFrame({"country": country})
    out["existing_hydro_MW"] = hydro.p_nom.groupby(hydro.bus).sum().reindex(out.index).fillna(0.0)
    total = out.existing_hydro_MW.groupby(out.country).transform("sum")
    equal = 1 / out.country.map(out.country.value_counts())
    share = (out.existing_hydro_MW / total).where(total > 0, equal)
    out["e_nom_max_MWh"] = share * out.country.map(POTENTIAL_GWH).fillna(0.0) * 1e3
    out = out[out.e_nom_max_MWh > 0].round(3)
    out.index.name = "name"
    path = ROOT / "data/phs_potentials_s_140.csv"
    out.to_csv(path)
    print(path, len(out), "nodes,", round(out.e_nom_max_MWh.sum() / 1e6, 2), "TWh")
    return out


if __name__ == "__main__":
    main(sys.argv[1])
