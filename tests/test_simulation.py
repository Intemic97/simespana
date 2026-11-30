import json
import sqlite3

import pytest

from simespana import config as C
from simespana import policy, report, simulation
from simespana.economy import irpf_annual, tax_scale
from simespana.metrics import gini


def total_money(eco) -> float:
    return (sum(p.balance for p in eco.persons) + sum(f.balance for f in eco.firms)
            + eco.gov.balance)


def test_tax_scale_progressive():
    br = C.Params().irpf_brackets
    assert tax_scale(10_000, br) == pytest.approx(1_900)
    assert tax_scale(20_200, br) == pytest.approx(12_450 * .19 + (20_200 - 12_450) * .24)


def test_irpf_zero_for_low_income_and_rising():
    pr = C.Params()
    assert irpf_annual(7_000, pr) == 0
    assert 0 < irpf_annual(30_000, pr) < irpf_annual(60_000, pr) < irpf_annual(120_000, pr)


def test_gini_bounds():
    assert gini([1, 1, 1, 1]) == pytest.approx(0)
    assert gini([0, 0, 0, 100]) == pytest.approx(0.75)


def test_money_is_conserved():
    """Todo movimiento es una transferencia: el dinero total no cambia."""
    from simespana.economy import Economy
    from simespana.ledger import Ledger
    from simespana.population import generate

    params = C.Params()
    persons, firms, gov, rel = generate(300, 1, params)
    eco = Economy(persons, firms, gov, params, Ledger(None), 1, rel)
    start = total_money(eco)
    for m in range(14):
        eco.month = m
        gov_before = eco.gov.balance
        eco.step()
        # el saldo del Estado cambia exactamente en ingresos - gastos contabilizados
        assert eco.gov.balance - gov_before == pytest.approx(
            sum(eco.gov.revenue_month.values()) - sum(eco.gov.spending_month.values()), abs=1.0)
        eco.ledger.flush()
    assert total_money(eco) == pytest.approx(start, abs=1.0)


def test_reproducible_with_same_seed():
    a = simulation.run(policy.Scenario(), 200, 6, seed=7, verbose=False)
    b = simulation.run(policy.Scenario(), 200, 6, seed=7, verbose=False)
    assert [p.balance for p in a.persons] == [p.balance for p in b.persons]


def test_policy_actions_apply(tmp_path):
    sc = policy.Scenario("t", "", [
        {"mes": 1, "tipo": "irpf_tipos", "delta_puntos": 2},
        {"mes": 1, "tipo": "presupuesto_ministerio", "ministerio": "sanidad", "cambio_pct": -50},
        {"mes": 1, "tipo": "iva", "sector": "*", "nuevo": 0.25},
    ])
    eco = simulation.run(sc, 400, 3, seed=3, db_path=tmp_path / "r.db", verbose=False)
    assert eco.params.irpf_brackets[0][1] == pytest.approx(0.21)
    assert eco.params.ministry_budget["sanidad"] == pytest.approx(0.5)
    assert all(v == 0.25 for v in eco.params.vat_rates.values())
    base = eco.gov.base_headcount["sanidad"]
    assert len(eco.gov.employees["sanidad"]) == round(base * 0.5)


def test_invalid_action_rejected(tmp_path):
    f = tmp_path / "bad.json"
    f.write_text(json.dumps({"acciones": [{"mes": 0, "tipo": "inventado"}]}))
    with pytest.raises(ValueError):
        policy.Scenario.load(f)


def test_outputs_and_person_history(tmp_path):
    db = tmp_path / "r.db"
    simulation.run(policy.Scenario(), 300, 4, seed=5, db_path=db, verbose=False)
    con = sqlite3.connect(db)
    assert con.execute("SELECT COUNT(*) FROM metrics").fetchone()[0] == 4
    assert con.execute("SELECT COUNT(*) FROM transactions WHERE kind='nomina'").fetchone()[0] > 0
    pid = con.execute("SELECT id FROM person_month WHERE status='empleado' LIMIT 1").fetchone()[0]
    h = report.person_history(db, pid)
    assert len(h["meses"]) == 4
    assert any(t["kind"] == "nomina" for t in h["transacciones"])
    out = report.compare_html([db, db], tmp_path / "c.html")
    assert "Tasa de paro" in out.read_text(encoding="utf-8")


def test_all_example_scenarios_valid():
    from pathlib import Path
    for f in (Path(__file__).parent.parent / "scenarios").glob("*.json"):
        policy.Scenario.load(f)
