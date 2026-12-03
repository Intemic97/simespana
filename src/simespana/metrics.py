"""Indicadores agregados mensuales."""
from __future__ import annotations

import numpy as np

from . import config as C
from .model import EMPLEADO, JUBILADO, PARADO


def gini(values) -> float:
    x = np.sort(np.clip(np.asarray(values, dtype=float), 0, None))
    if x.sum() == 0:
        return 0.0
    n = len(x)
    return float((2 * np.arange(1, n + 1) - n - 1).dot(x) / (n * x.sum()))


def compute(economy, tx_totals: dict[str, float]) -> dict:
    """tx_totals: importes del mes por tipo de transacción (consumo, compras, etc.)."""
    persons, gov = economy.alive_persons(), economy.gov
    scale = C.ADULT_POPULATION / economy.initial_population                     # habitantes por agente
    balances = np.array([p.balance for p in persons])
    incomes = np.array([p.income_month for p in persons])
    employed = sum(p.status == EMPLEADO for p in persons)
    unemployed = sum(p.status == PARADO for p in persons)
    tenants = [p for p in persons if p.tenure == "alquiler"]

    consumption = tx_totals.get("consumo", 0.0)
    public_payroll = sum(v for k, v in gov.spending_month.items() if k.startswith("personal:"))
    public_purchases = sum(v for k, v in gov.spending_month.items() if k.startswith("compras:"))
    gdp_month = consumption + public_payroll + public_purchases
    revenue, spending = sum(gov.revenue_month.values()), sum(gov.spending_month.values())
    if gov.initial_debt == 0 and gdp_month > 0:
        gov.initial_debt = gdp_month * 12 * 1.0        # deuda inicial ≈ 100 % del PIB
    debt = gov.initial_debt - gov.balance
    median_income = float(np.median(incomes))

    bn = 1e9  # miles de millones
    return {
        "mes": economy.month,
        "ipc_indice": round(economy.price_index, 4),
        "pib_anualizado_mm": round(gdp_month * 12 * scale / bn, 2),
        "pib_real_anualizado_mm": round(gdp_month * 12 * scale / bn / economy.price_index, 2),
        "consumo_hogares_mm": round(consumption * 12 * scale / bn, 2),
        "gasto_publico_consumo_mm": round((public_payroll + public_purchases) * 12 * scale / bn, 2),
        "tasa_paro": round(unemployed / max(1, employed + unemployed), 4),
        "ocupados": employed,
        "parados": unemployed,
        "jubilados": sum(p.status == JUBILADO for p in persons),
        "poblacion_viva": len(persons),
        "empleo_publico": sum(len(v) for v in gov.employees.values()),
        "empresas_activas": sum(f.alive for f in economy.firms),
        "gini_riqueza": round(gini(balances), 4),
        "gini_renta": round(gini(incomes), 4),
        "saldo_mediano": round(float(np.median(balances)), 2),
        "saldo_medio": round(float(balances.mean()), 2),
        "pct_saldo_negativo": round(float((balances < 0).mean()), 4),
        "renta_mediana_mensual": round(median_income, 2),
        "riesgo_pobreza": round(float((incomes < 0.6 * median_income).mean()), 4),
        "ingresos_publicos_mm": round(revenue * 12 * scale / bn, 2),
        "gasto_publico_mm": round(spending * 12 * scale / bn, 2),
        "deficit_pct_pib": round((spending - revenue) / gdp_month, 4) if gdp_month else 0.0,
        "deuda_pct_pib": round(debt / (gdp_month * 12), 4) if gdp_month else 0.0,
        "ingresos_por_tipo": {k: round(v * 12 * scale / bn, 2) for k, v in gov.revenue_month.items()},
        "gastos_por_tipo": {k: round(v * 12 * scale / bn, 2) for k, v in gov.spending_month.items()},
        "presupuesto_ministerios": dict(economy.params.ministry_budget),
        "inquilinos": len(tenants),
        "alquiler_medio": round(float(np.mean([economy.dwellings[p.home].rent for p in tenants])), 2)
        if tenants else 0.0,
        "hogares_impago": sum(p.months_arrears > 0 for p in tenants),
        "desahucios_mes": economy.evictions_month,
        **housing(economy, persons),
    }


def housing(economy, persons) -> dict:
    """Mercado de alquiler: oferta, pisos retirados y rentabilidad por tipo de propietario."""
    ds = economy.dwellings
    if not ds:
        return {}
    state = {"alquilada": 0, "libre": 0, "retirada": 0}
    big_withdrawn = big_total = 0
    for d in ds:
        state[d.state] += 1
        big_total += d.big
        big_withdrawn += d.big and d.state == "retirada"
    # rendimiento neto por piso en el mercado (alquiler cobrado − gastos fijos), del mes
    net = {True: [0.0, 0], False: [0.0, 0]}
    for d in ds:
        if d.state != "retirada":
            net[d.big][1] += 1
            net[d.big][0] += (d.rent if d.state == "alquilada" and economy.persons[d.tenant].months_arrears == 0
                              else 0.0) - d.cost
    young = [p for p in persons if 25 <= p.age < 40]
    hm = economy.housing_month
    return {
        "pisos_en_alquiler": state["alquilada"] + state["libre"],
        "pisos_alquilados": state["alquilada"],
        "pisos_libres": state["libre"],
        "pisos_retirados": state["retirada"],
        "pisos_retirados_grandes": big_withdrawn,
        "pisos_retirados_pequenos": state["retirada"] - big_withdrawn,
        "cuota_grandes_tenedores": round(big_total / len(ds), 4),
        "renta_neta_piso_pequenos": round(net[False][0] / max(1, net[False][1]), 2),
        "renta_neta_piso_grandes": round(net[True][0] / max(1, net[True][1]), 2),
        "nuevos_alquileres_mes": hm.get("nuevos_alquileres", 0),
        "contratos_no_renovados_mes": hm.get("no_renovados", 0),
        "pisos_retirados_mes": hm.get("retirados", 0),
        "jovenes_sin_emancipar": round(sum(p.tenure == "cedida" for p in young) / max(1, len(young)), 4),
    }
