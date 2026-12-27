"""Facts quoted in the text of the green-caribou paper's PyPSA-Earth comparison (Section 3.4, Appendix F).

The table of results by scenario comes from paper_metrics.py; this script gives the other numbers:
store cycling and charging/discharging times, where the stores are, the hydro reservoir swing, ammonia
dispatch by month, nuclear output, gas use and CO2 under the carbon price, and the surplus electricity
that the ammonia chain uses.

Usage: .venv/bin/python notebooks/paper_facts.py [SET] [NETWORKS]     as in paper_metrics.py

Definitions, as in the paper:
- Cycling frequency f: energy charged into a carrier's stores over the year (equal to the energy
  discharged, since the stores are cyclic and lossless) divided by their energy capacity.
- Charging and discharging times: energy capacity divided by the charging or discharging power,
  both on the store side (charger, pump, synthesis or compressor output; discharger, turbine or CCGT
  input).
- Surplus electricity: at each node and in each time step, the wind, solar and run-of-river output that
  is available but not used, compared with the electricity drawn by electrolysis and ammonia synthesis.
"""
import sys
from pathlib import Path

import pandas as pd
import pypsa

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paper_metrics import RESULTS, SCENARIOS, SET  # noqa: E402

# store carrier: (charging link carrier, discharging link carrier)
STORE_LINKS = {
    "battery": ("battery charger", "battery discharger"),
    "PHS": ("PHS pump", "PHS turbine"),
    "NH3": ("NH3 synthesis", "CCGT NH3"),
    "H2": ("H2 compressor", "H2 store discharge"),
}
FOSSIL = ["CCGT", "OCGT", "coal", "lignite", "oil"]
VRE = ["solar", "onwind", "offwind-ac", "offwind-dc", "ror"]
SURPLUS_PRICE = 1.0  # EUR/MWh: below it, a node's price shows that more renewable output is available than used
CO2_PRICE = 60.0  # EUR/t in co2_price


def store_facts(n, carrier):
    w = n.snapshot_weightings.generators
    stores = n.stores.index[n.stores.carrier == carrier]
    energy = n.stores.loc[stores, "e_nom_opt"].sum()
    if energy <= 1e-3:
        return {}
    charge, discharge = STORE_LINKS[carrier]
    lc = n.links[n.links.carrier == charge]
    ld = n.links[n.links.carrier == discharge]
    charge_power = (lc.p_nom_opt * lc.efficiency).sum()
    discharge_power = ld.p_nom_opt.sum()
    charged = n.stores_t.p[stores].clip(upper=0).abs().mul(w, axis=0).sum().sum()
    soc = n.stores_t.e[stores].sum(axis=1)
    return {
        f"{carrier}_energy_TWh": energy / 1e6,
        f"{carrier}_cycles": charged / energy,
        f"{carrier}_charge_h": energy / charge_power if charge_power > 0 else float("nan"),
        f"{carrier}_discharge_h": energy / discharge_power if discharge_power > 0 else float("nan"),
        f"{carrier}_soc_min_date": soc.idxmin().strftime("%d %b"),
        f"{carrier}_soc_max_date": soc.idxmax().strftime("%d %b"),
    }


def cavern_facts(n):
    w = n.snapshot_weightings.generators
    su = n.storage_units
    caverns = su.index[su.carrier == "H2 cavern"]
    energy = (su.p_nom_opt[caverns] * su.max_hours[caverns]).sum()
    if energy <= 1e-3:
        return {}
    soc = n.storage_units_t.state_of_charge[caverns].sum(axis=1)
    built = su.p_nom_opt[caverns] * su.max_hours[caverns]
    return {
        "H2_cavern_energy_TWh": energy / 1e6,
        "H2_cavern_cycles": n.storage_units_t.p_store[caverns].mul(w, axis=0).sum().sum() / energy,
        "H2_cavern_nodes_above_1GWh": int((built > 1e3).sum()),
        "H2_cavern_soc_min_date": soc.idxmin().strftime("%d %b"),
        "H2_cavern_soc_max_date": soc.idxmax().strftime("%d %b"),
    }


def by_country(capacity, unit, top=5):
    """The countries with most of a capacity in MWh or MW, given in units of `unit` MWh or MW."""
    total = capacity.groupby(capacity.index.str[:2]).sum().sort_values(ascending=False) / unit
    return ", ".join(f"{c} {v:.2f}" for c, v in total.head(top).items() if v >= 0.005)


def pumped_hydro_facts(n):
    w = n.snapshot_weightings.generators
    row = {}
    old = n.storage_units[n.storage_units.carrier == "PHS"]
    energy = (old.p_nom_opt * old.max_hours).sum()
    if energy > 0:
        row["existing_PHS_cycles"] = n.storage_units_t.p_dispatch[old.index].div(old.efficiency_dispatch).mul(w, axis=0).sum().sum() / energy
    new = n.stores[n.stores.carrier == "PHS"]
    if len(new):
        row["PHS_nodes_above_1GWh"] = int((new.e_nom_opt > 1e3).sum())
        row["PHS_nodes_at_limit"] = " ".join(new.index[new.e_nom_opt > 0.99 * new.e_nom_max].str.removesuffix(" PHS"))
        row["PHS_share_of_potential"] = new.e_nom_opt.sum() / new.e_nom_max.sum()
        turbines = n.links[n.links.carrier == "PHS turbine"]
        row["PHS_turbine_GW"] = (turbines.p_nom_opt * turbines.efficiency).sum() / 1e3
        row["PHS_where_TWh"] = by_country(new.e_nom_opt, 1e6)
    return row


def location_facts(n):
    row = {}
    nh3 = n.stores.e_nom_opt[n.stores.carrier == "NH3"]
    if len(nh3):
        row["NH3_where_TWh"] = by_country(nh3, 1e6)
    su = n.storage_units[n.storage_units.carrier == "H2 cavern"]
    if len(su):
        built = su.p_nom_opt * su.max_hours
        row["H2_cavern_where_TWh"] = by_country(built, 1e6)
        row["H2_cavern_largest_share_of_potential"] = (su.p_nom_opt / su.p_nom_max).max()
    for carrier, name in (("H2 electrolysis", "electrolysis"), ("NH3 synthesis", "synthesis"), ("CCGT NH3", "NH3_CCGT"), ("CCGT H2", "H2_CCGT")):
        links = n.links[n.links.carrier == carrier]
        if len(links):
            row[f"{name}_where_GW"] = by_country(links.p_nom_opt * links.efficiency, 1e3)
    return row


def surplus_facts(n):
    w = n.snapshot_weightings.generators
    electrolysis = n.links.index[n.links.carrier == "H2 electrolysis"]
    synthesis = n.links.index[n.links.carrier == "NH3 synthesis"]
    if not len(synthesis):
        return {}
    vre = n.generators.index[n.generators.carrier.isin(VRE)]
    available = n.get_switchable_as_dense("Generator", "p_max_pu")[vre] * n.generators.p_nom_opt[vre]
    curtailed = (available - n.generators_t.p[vre]).clip(lower=0)
    curtailed = curtailed.T.groupby(n.generators.bus[vre]).sum().T
    use = n.links_t.p0[electrolysis].clip(lower=0).T.groupby(n.links.bus0[electrolysis]).sum().T
    use = use.add(n.links_t.p2[synthesis].clip(lower=0).T.groupby(n.links.bus2[synthesis]).sum().T, fill_value=0.0)
    total = use.mul(w, axis=0).sum().sum()
    covered = use.clip(upper=curtailed.reindex(columns=use.columns, fill_value=0.0))
    low_price = use.where(n.buses_t.marginal_price[use.columns] < SURPLUS_PRICE, 0.0)
    return {
        "chain_electricity_TWh": total / 1e6,
        "chain_share_covered_by_curtailment": covered.mul(w, axis=0).sum().sum() / total,
        "chain_share_at_price_below_1": low_price.mul(w, axis=0).sum().sum() / total,
        "vre_curtailed_TWh": curtailed.mul(w, axis=0).sum().sum() / 1e6,
    }


def facts(n):
    w = n.snapshot_weightings.generators
    demand = n.loads_t.p_set.mul(w, axis=0).sum().sum()
    row = {"demand_TWh": demand / 1e6}
    for carrier in STORE_LINKS:
        row.update(store_facts(n, carrier))
    row.update(cavern_facts(n))
    row.update(pumped_hydro_facts(n))
    row.update(location_facts(n))
    row.update(surplus_facts(n))

    # electricity delivered by ammonia CCGTs, by month
    idx = n.links.index[n.links.carrier == "CCGT NH3"]
    if len(idx):
        out = (-n.links_t.p1[idx]).clip(lower=0).sum(axis=1).mul(w)
        monthly = out.groupby(out.index.month).sum()
        row["NH3_delivered_TWh"] = out.sum() / 1e6
        row["NH3_share_Jan_Feb"] = monthly.loc[[1, 2]].sum() / out.sum() if out.sum() > 0 else float("nan")

    # hydro reservoirs (storage units with carrier hydro)
    hydro = n.storage_units.index[n.storage_units.carrier == "hydro"]
    if len(hydro):
        soc = n.storage_units_t.state_of_charge[hydro].sum(axis=1)
        row["hydro_soc_max_TWh"] = soc.max() / 1e6
        row["hydro_soc_min_TWh"] = soc.min() / 1e6
        row["hydro_soc_min_date"] = soc.idxmin().strftime("%d %b")
        row["hydro_drawdown_from_Jan_TWh"] = (soc.loc[soc.index.month == 1].max() - soc.min()) / 1e6

    # generation by carrier
    gen = n.generators_t.p.mul(w, axis=0).sum().groupby(n.generators.carrier).sum()
    gens = n.generators[n.generators.carrier != "load shedding"]
    nuc = gens[gens.carrier == "nuclear"]
    row["nuclear_GW"] = nuc.p_nom_opt.sum() / 1e3
    row["nuclear_new_GW"] = (nuc.p_nom_opt - nuc.p_nom).clip(lower=0).sum() / 1e3
    row["nuclear_cf"] = gen.get("nuclear", 0.0) / (nuc.p_nom_opt.sum() * w.sum()) if nuc.p_nom_opt.sum() > 0 else float("nan")
    row["gas_TWh"] = (gen.get("CCGT", 0.0) + gen.get("OCGT", 0.0)) / 1e6
    row["coal_lignite_TWh"] = (gen.get("coal", 0.0) + gen.get("lignite", 0.0)) / 1e6
    row["gas_share_of_demand"] = row["gas_TWh"] * 1e6 / demand
    row["existing_fossil_TW"] = gens.loc[gens.carrier.isin(FOSSIL), "p_nom"].sum() / 1e6

    # CO2 from fossil generators: output / efficiency * emission factor of the fuel
    fuel_co2 = n.carriers.co2_emissions
    p = n.generators_t.p.mul(w, axis=0).sum()
    fossil = n.generators.index[n.generators.carrier.isin(FOSSIL)]
    co2 = (p[fossil] / n.generators.loc[fossil, "efficiency"] * n.generators.loc[fossil, "carrier"].map(fuel_co2)).sum()
    row["co2_Mt"] = co2 / 1e6
    row["co2_payment_EUR_per_MWh"] = CO2_PRICE * co2 / demand
    return row


if __name__ == "__main__":
    rows = {}
    for label, opts in SCENARIOS.items():
        path = RESULTS / f"elec_s_140_ec_lcopt_{opts}.nc"
        if path.exists():
            rows[label] = facts(pypsa.Network(str(path)))
        else:
            print(f"missing: {path.name}")
    table = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_colwidth", 60)
    print(table.map(lambda v: f"{v:,.3f}" if isinstance(v, float) else v).to_string())
    out = RESULTS.parent / f"paper_facts_{SET}.csv"
    table.to_csv(out)
    print(f"written: {out}")
