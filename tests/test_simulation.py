import json
from pathlib import Path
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
    persons, firms, gov, rel, dw = generate(300, 1, params)
    eco = Economy(persons, firms, gov, params, Ledger(None), 1, rel, dwellings=dw)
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


def test_mean_ci():
    import numpy as np
    m, h = report.mean_ci(np.array([[1.0], [2.0], [3.0]]))
    assert m[0] == pytest.approx(2.0)
    assert h[0] == pytest.approx(4.303 * 1.0 / np.sqrt(3))
    _, h1 = report.mean_ci(np.array([[5.0]]))
    assert np.isnan(h1[0])


def test_multi_seed_paired_report(tmp_path):
    seeds = [11, 12, 13]
    base = simulation.run_many(policy.Scenario(), seeds, tmp_path / "base.db", 200, 4,
                               workers=2, verbose=False)
    sc = policy.Scenario("Recorte", "", [
        {"mes": 1, "tipo": "presupuesto_ministerio", "ministerio": "sanidad", "cambio_pct": -50}])
    alt = simulation.run_many(sc, seeds, tmp_path / "alt.db", 200, 4, workers=2, verbose=False)
    assert [p.name for p in base] == ["base_s11.db", "base_s12.db", "base_s13.db"]
    groups = report.group_runs(base + alt)
    assert [g["semillas"] for g in groups] == [seeds, seeds]
    # misma semilla y sin cambios hasta el mes 1 → diferencia emparejada exactamente 0 en el mes 0
    d, paired = report.diff_samples(groups[1], groups[0], "tasa_paro")
    assert paired and d.shape == (3, 4) and (d[:, 0] == 0).all()
    # el recorte reduce el empleo público con certeza
    m, h, n, paired = report.diff_ci(groups[1], groups[0], "empleo_publico", tail=True)
    assert paired and n == 3 and m < 0
    html_ = report.compare_html(base + alt, tmp_path / "c.html").read_text(encoding="utf-8")
    assert "IC 95" in html_ and "Diferencia con" in html_


def test_names_are_deterministic():
    from simespana.names import firm_name, person_name
    assert person_name(42, 7, "mujer") == person_name(42, 7, "mujer")
    assert person_name(42, 7, "mujer") != person_name(43, 7, "mujer")
    assert len(person_name(42, 7, "hombre").split()) >= 3
    assert firm_name(42, 3, "hosteleria").endswith(("S.L.", "S.A.", "S.Coop."))


def test_api(tmp_path):
    from fastapi.testclient import TestClient

    from simespana.api import create_app
    simulation.run(policy.Scenario(), 300, 4, seed=5, db_path=tmp_path / "sub" / "r.db",
                   verbose=False)
    c = TestClient(create_app(tmp_path))
    runs = c.get("/api/runs").json()
    assert [r["id"] for r in runs] == ["sub/r.db"]
    g = c.get("/api/graph", params={"run": "sub/r.db", "mes": 2}).json()
    ids = {n["id"] for n in g["nodes"]}
    assert g["mes"] == 2 and {n["tipo"] for n in g["nodes"]} >= {"persona", "empresa"}
    assert all(e["s"] in ids and e["t"] in ids for e in g["edges"])
    assert {"trabajo", "amistad"} <= {e["tipo"] for e in g["edges"]}
    worker = next(e for e in g["edges"] if e["tipo"] == "trabajo")
    p = c.get(f"/api/person/{worker['s'][1:]}", params={"run": "sub/r.db"}).json()
    assert p["nombre"] and len(p["serie"]) == 4
    assert any(f["tipo"] == "nomina" for f in p["flujos"])
    if worker["t"].startswith("F"):
        f = c.get(f"/api/firm/{worker['t'][1:]}", params={"run": "sub/r.db"}).json()
        assert f["impuestos"] and all(r["irpf_retenido"] >= 0 for r in f["impuestos"])
        for r in f["impuestos"]:          # Sociedades = tipo × beneficio (ventas − coste laboral)
            m = next(x for x in f["serie"] if x["mes"] == r["mes"])
            assert r["sociedades"] == pytest.approx(max(0, m["ventas"] - m["coste_laboral"]) * 0.25, abs=0.05)
    else:
        f = c.get(f"/api/ministry/{worker['t'][4:]}", params={"run": "sub/r.db"}).json()
    assert any(s["id"] == worker["s"] for s in f["plantilla"])
    assert len(c.get("/api/metrics", params={"run": "sub/r.db"}).json()) == 4
    assert c.get("/api/graph", params={"run": "../etc/passwd.db"}).status_code == 404


def test_fiscal_reconciles_with_state_revenue(tmp_path):
    """Lo atribuido a las personas + Sociedades = lo que recauda el Estado."""
    from simespana import fiscal
    db = tmp_path / "r.db"
    simulation.run(policy.Scenario(), 300, 6, seed=9, db_path=db, verbose=False)
    con = sqlite3.connect(db)
    for m in (2, 5):
        incomes = dict(con.execute("SELECT id, income FROM person_month WHERE month=?", (m,)))
        s = fiscal.month_summary(db, m, incomes)
        metrics = json.loads(con.execute("SELECT data FROM metrics WHERE month=?", (m,)).fetchone()[0])
        k = 12 * s["escala"] / 1e9
        assert s["recaudacion"]["total"] * k == pytest.approx(metrics["ingresos_publicos_mm"], abs=0.05)
        assert (s["atribuido_personas"] + s["recaudacion"]["sociedades"]) == pytest.approx(
            s["recaudacion"]["total"], rel=0.01)
        assert sum(t["personas"] for t in s["tramos"]) == len(incomes)
    serie = fiscal.person_series(db, int(con.execute(
        "SELECT dst FROM transactions WHERE kind='nomina' LIMIT 1").fetchone()[0][1:]))
    assert any(r["irpf_trabajo"] > 0 and r["iva"] > 0 for r in serie)


def test_social_network_does_not_change_economy(tmp_path):
    """La red social usa su propio RNG: con y sin ella, la economía es idéntica."""
    from simespana.economy import Economy
    from simespana.ledger import Ledger
    from simespana.population import generate
    from simespana.social import SocialNetwork

    def balances(with_social: bool):
        params = C.Params()
        persons, firms, gov, rel, dw = generate(300, 4, params)
        social = SocialNetwork(persons, [(a, b) for a, b, k in rel if k == "amistad"], 4) \
            if with_social else None
        eco = Economy(persons, firms, gov, params, Ledger(None), 4, rel, social, dw)
        for m in range(14):
            eco.month = m
            eco.step()
            eco.ledger.flush()
        return [p.balance for p in eco.persons], social

    plain, _ = balances(False)
    social_b, social = balances(True)
    assert plain == social_b
    assert len(social.edges) > 300 and all(a != b for a, b in social.edges)
    assert len(set(social.edges)) == len(social.edges)


def test_api_social_edges(tmp_path):
    from fastapi.testclient import TestClient

    from simespana.api import create_app
    simulation.run(policy.Scenario(), 300, 3, seed=5, db_path=tmp_path / "r.db", verbose=False)
    c = TestClient(create_app(tmp_path))
    g = c.get("/api/graph", params={"run": "r.db"}).json()
    soc = [e for e in g["edges"] if e["tipo"] == "red_social"]
    assert soc
    nodes = {n["id"]: n for n in g["nodes"]}
    target = soc[0]["t"]
    assert nodes[target]["seguidores"] == sum(e["t"] == target for e in soc)
    p = c.get(f"/api/person/{target[1:]}", params={"run": "r.db"}).json()
    assert any(r["tipo"] == "seguidor" and r["id"] == soc[0]["s"] for r in p["relaciones"])


def _small_economy(seed=3, n=300):
    from simespana.economy import Economy
    from simespana.ledger import Ledger
    from simespana.population import generate
    params = C.Params()
    persons, firms, gov, rel, dw = generate(n, seed, params)
    return Economy(persons, firms, gov, params, Ledger(None), seed, rel, dwellings=dw)


def test_eviction_after_unpaid_months():
    """El gran tenedor desahucia al cumplirse el plazo legal; el pequeño propietario espera
    SMALL_OWNER_TOLERANCE meses más."""
    for big in (True, False):
        eco = _small_economy(n=600)
        eco.params.eviction_months = 2
        t = next(p for p in eco.persons if p.home is not None and eco.dwellings[p.home].big == big)
        d = eco.dwellings[t.home]
        for m in range(12):
            eco.month = m
            t.balance = -50_000.0           # no puede pagar nunca
            eco.rents()
            eco.ledger.flush()
            if t.tenure != "alquiler":
                break
        assert t.tenure == "cedida" and t.home is None and d.tenant is None
        assert m == 2 + (0 if big else C.SMALL_OWNER_TOLERANCE)
        assert t.left_home_reason == "desahucio" and d.state in ("libre", "alquilada", "retirada")
        kinds = [r[0] for r in eco.ledger.db.execute("SELECT kind FROM events WHERE agent=?", (t.account,))]
        assert "impago_alquiler" in kinds and "desahucio" in kinds


def test_rent_cap_action():
    eco = simulation.run(policy.Scenario("t", "", [
        {"mes": 1, "tipo": "tope_alquiler", "maximo_mensual": 600},
        {"mes": 1, "tipo": "plazo_desahucio", "meses": 3}]), 300, 14, seed=2, verbose=False)
    rents = [d.rent for d in eco.dwellings if d.state == "alquilada"]
    assert rents and max(rents) <= 600          # también tras la actualización anual por IPC
    assert eco.params.eviction_months == 3


def test_housing_market_withdrawal_under_cap(tmp_path):
    """Con un tope muy por debajo del mercado, los propietarios retiran pisos (al quedar libres
    o al vencer el contrato); sin tope no. El tope a grandes tenedores no toca a los pequeños."""
    from simespana import metrics
    runs = {}
    for name, acts in (("base", []),
                       ("tope", [{"mes": 1, "tipo": "tope_alquiler", "maximo_mensual": 450}]),
                       ("grandes", [{"mes": 1, "tipo": "tope_alquiler_grandes", "maximo_mensual": 450}])):
        runs[name] = simulation.run(policy.Scenario(name, "", acts), 800, 24, seed=3,
                                    db_path=tmp_path / f"{name}.db", verbose=False)
    h = {k: metrics.housing(e, e.alive_persons()) for k, e in runs.items()}
    assert h["tope"]["pisos_retirados"] > h["base"]["pisos_retirados"] + 10
    assert h["tope"]["pisos_alquilados"] < h["base"]["pisos_alquilados"]
    assert h["grandes"]["pisos_retirados_pequenos"] <= h["base"]["pisos_retirados_pequenos"] + 2
    assert h["grandes"]["pisos_retirados_grandes"] > h["base"]["pisos_retirados_grandes"]
    big = [d for d in runs["grandes"].dwellings if d.big and d.state == "alquilada"]
    small = [d for d in runs["grandes"].dwellings if not d.big and d.state == "alquilada"]
    assert all(d.rent <= 450 for d in big) and max(d.rent for d in small) > 450
    assert 0.03 < h["base"]["cuota_grandes_tenedores"] < 0.15
    # contratos: los cerrados tienen motivo; cada vivienda alquilada tiene uno abierto
    con = sqlite3.connect(tmp_path / "tope.db")
    open_ = dict(con.execute("SELECT dwelling, tenant FROM tenancies WHERE end_month IS NULL"))
    e = runs["tope"]
    assert open_ == {d.id: d.tenant for d in e.dwellings if d.state == "alquilada"}
    reasons = {r[0] for r in con.execute("SELECT DISTINCT end_reason FROM tenancies WHERE end_month IS NOT NULL")}
    assert "fin_contrato" in reasons


def test_scenarios_api_end_to_end(tmp_path):
    import shutil
    import time as _t

    from fastapi.testclient import TestClient

    from simespana.api import create_app
    scen = tmp_path / "scenarios"
    scen.mkdir()
    shutil.copy(Path(__file__).parent.parent / "scenarios" / "base.json", scen / "base.json")
    c = TestClient(create_app(tmp_path / "runs", scen))
    assert any(lv["key"] == "tope_alquiler" for lv in c.get("/api/levers").json()["palancas"])
    assert c.post("/api/scenarios", json={"id": "base", "nombre": "x", "acciones": []}).status_code == 400
    bad = c.post("/api/scenarios", json={"nombre": "Malo", "acciones": [{"mes": 0, "tipo": "inventado"}]})
    assert bad.status_code == 400
    s = c.post("/api/scenarios", json={"nombre": "Recorte en Sanidad", "acciones": [
        {"mes": 1, "tipo": "presupuesto_ministerio", "ministerio": "sanidad", "cambio_pct": -40}]}).json()
    assert s["id"] == "recorte_en_sanidad"
    job = c.post("/api/simulations", json={"escenario": s["id"], "semillas": 2, "personas": 200,
                                            "meses": 3}).json()
    assert [t["escenario"] for t in job["tareas"]] == ["base", "recorte_en_sanidad"]
    for _ in range(300):
        st = next(j for j in c.get("/api/simulations").json() if j["id"] == job["id"])
        if st["estado"] in ("terminado", "error"):
            break
        _t.sleep(0.2)
    assert st["estado"] == "terminado", st
    lst = {x["id"]: x for x in c.get("/api/scenarios").json()}
    assert lst["recorte_en_sanidad"]["simulaciones"]["semillas"] == [42, 43]
    cmp = c.get("/api/compare", params={"escenario": s["id"]}).json()
    assert cmp["emparejado"] and cmp["meses"] == 3
    emp = next(k for k in cmp["kpis"] if k["key"] == "empleo_publico")
    assert emp["diferencia"]["media"] < 0
    # borrar ejecuciones (no se puede salir del directorio)
    assert c.post("/api/runs/delete", json={"runs": ["../scenarios/base.json"]}).status_code == 400
    runs = [r["id"] for r in c.get("/api/runs").json() if r["id"].startswith("escenarios/base/")]
    out = c.post("/api/runs/delete", json={"runs": runs}).json()
    assert sorted(out["borradas"]) == sorted(runs) and out["bytes_liberados"] > 0
    assert not (tmp_path / "runs" / "escenarios" / "base").exists()
    # al cambiar el escenario, sus simulaciones quedan desactualizadas
    c.post("/api/scenarios", json={"id": s["id"], "nombre": "Recorte en Sanidad", "acciones": []})
    lst = {x["id"]: x for x in c.get("/api/scenarios").json()}
    assert lst[s["id"]]["simulaciones"]["semillas"] == [] and lst[s["id"]]["simulaciones"]["desactualizadas"] == 2


def test_absolute_tax_actions():
    sc = policy.Scenario("t", "", [
        {"mes": 1, "tipo": "irpf_tramo", "tramo": 2, "nuevo": 0.33},
        {"mes": 1, "tipo": "iva_tipo", "tipo_iva": "reducido", "nuevo": 0.05},
    ])
    eco = simulation.run(sc, 200, 2, seed=1, verbose=False)
    assert [r for _, r in eco.params.irpf_brackets] == [0.19, 0.24, 0.33, 0.37, 0.45, 0.47]
    assert all(eco.params.vat_rates[s] == 0.05 for s in C.VAT_GROUPS["reducido"])
    assert eco.params.vat_rates["comercio"] == 0.21
    with pytest.raises(ValueError):
        policy.validate({"mes": 0, "tipo": "irpf_tramo", "tramo": 9, "nuevo": 0.3})
    with pytest.raises(ValueError):
        policy.validate({"mes": 0, "tipo": "iva_tipo", "tipo_iva": "lujo", "nuevo": 0.3})


def test_beliefs_read_only_and_bounded():
    """Las creencias leen la economía pero no la modifican; los valores quedan en rango."""
    from collections import defaultdict

    from simespana.beliefs import BeliefModel
    eco = _small_economy(seed=5)
    for m in range(3):
        eco.month = m
        eco.step()
    model = BeliefModel(eco.persons, 5)
    before = [(p.balance, p.status, p.employer, p.tenure) for p in eco.persons]
    follows = defaultdict(list)
    model.burn_in(eco, follows, eco.links)
    for _ in range(3):
        model.step(eco, follows, eco.links)
    assert before == [(p.balance, p.status, p.employer, p.tenure) for p in eco.persons]
    ids = [p.id for p in eco.persons if p.alive]
    for arr in (model.econ, model.cult):
        assert all(-1 <= arr[i] <= 1 for i in ids)
    for arr in (model.sat, model.trust):
        assert all(0 <= arr[i] <= 1 for i in ids)
    # un despido baja la satisfacción de esa persona
    p = next(q for q in eco.persons if q.status == "empleado")
    sat0 = model.sat[p.id]
    eco.fire(p, "despido")
    model.step(eco, follows, eco.links)
    assert model.sat[p.id] < sat0 - 0.1


def test_belief_metrics_and_table(tmp_path):
    db = tmp_path / "r.db"
    simulation.run(policy.Scenario(), 300, 3, seed=4, db_path=db, verbose=False)
    con = sqlite3.connect(db)
    m = json.loads(con.execute("SELECT data FROM metrics WHERE month=2").fetchone()[0])
    assert 1 <= m["ideologia_cis_media"] <= 10 and 0 <= m["satisfaccion_gobierno"] <= 1
    n_alive = con.execute("SELECT COUNT(*) FROM person_month WHERE month=2").fetchone()[0]
    assert con.execute("SELECT COUNT(*) FROM belief_month WHERE month=2").fetchone()[0] == n_alive


def test_social_diffusion_campaign(tmp_path):
    """Difusión por redes: el emisor se fija en el mensaje, sus seguidores cercanos se acercan,
    la economía no cambia y con otra semilla se usa el mismo puesto del ranking de seguidores."""
    import numpy as np

    from simespana.population import generate
    from simespana.social import SocialNetwork
    persons, _, _, rel, _ = generate(400, 7, C.Params())
    social = SocialNetwork(persons, [(a, b) for a, b, k in rel if k == "amistad"], 7)
    top = simulation.follower_rank(social)[:2]
    target = (0.6, 0.5)
    camp = {"mes": 2, "tipo": "difusion_redes", "personas": top, "rangos": [0, 1], "semilla_ref": 7,
            "econ": target[0], "cult": target[1], "intensidad": 5, "duracion_meses": None}
    policy.validate(camp)
    for name, acts in (("base", []), ("camp", [camp])):
        simulation.run(policy.Scenario(name, "", acts), 400, 10, seed=7, db_path=tmp_path / f"{name}.db",
                       verbose=False)
    b, c = sqlite3.connect(tmp_path / "base.db"), sqlite3.connect(tmp_path / "camp.db")
    q = "SELECT SUM(balance), COUNT(*) FROM person_month WHERE month = 9"
    assert b.execute(q).fetchone() == c.execute(q).fetchone()          # economía intacta
    assert sorted(int(r[0][1:]) for r in c.execute(
        "SELECT agent FROM events WHERE kind = 'difusion_redes'")) == sorted(top)
    for i in top:
        assert c.execute("SELECT econ, cult FROM belief_month WHERE month = 9 AND id = ?",
                         (i,)).fetchone() == target
    beliefs = lambda db, m: {r[0]: np.array(r[1:]) for r in db.execute(
        "SELECT id, econ, cult FROM belief_month WHERE month = ?", (m,))}
    b1, b9, c9 = beliefs(b, 1), beliefs(b, 9), beliefs(c, 9)
    fol = {r[0] for r in c.execute(f"SELECT a FROM relations WHERE kind = 'sigue_a' AND b IN ({top[0]}, {top[1]})")}
    near = [i for i in fol - set(top) if i in c9 and i in b1 and np.linalg.norm(b1[i] - target) < 0.6]
    assert near
    t = np.array(target)
    assert np.mean([np.linalg.norm(c9[i] - t) - np.linalg.norm(b9[i] - t) for i in near]) < -0.01
    assert all(np.allclose(b1[i], beliefs(c, 1)[i]) for i in b1)       # antes de la campaña, igual

    # otra semilla: emisores = mismos puestos del ranking de esa población
    from simespana.beliefs import BeliefModel
    m = BeliefModel(persons, 8)
    m.follower_rank = [50, 60, 70]
    assert m.resolve_emitters(camp) == [50, 60]
    with pytest.raises(ValueError):
        policy.validate({**camp, "econ": 2})
    with pytest.raises(ValueError):
        policy.validate({**camp, "personas": []})


def test_pension_and_benefit_actions():
    eco = _small_economy(seed=3)
    pr = eco.params
    retirees = [p for p in eco.persons if p.status == "jubilado"]
    before = {p.id: p.pension for p in retirees}
    policy.apply({"mes": 0, "tipo": "pensiones_recorte", "cambio_pct": -10}, eco)
    for p in retirees:
        assert p.pension == pytest.approx(max(before[p.id] * 0.9, min(before[p.id], pr.min_pension_monthly)), abs=0.01)
    policy.apply({"mes": 0, "tipo": "pension_minima", "nuevo_mensual": 1000}, eco)
    assert all(p.pension >= 1000 for p in retirees)
    for t, k, v, attr in [("pension_sustitucion", "nuevo", 0.5, "pension_replacement"),
                          ("pension_maxima", "nuevo_mensual", 3000, "max_pension_monthly"),
                          ("paro_sustitucion", "nuevo", 0.4, "unemployment_replacement"),
                          ("paro_tope", "nuevo_mensual", 900, "unemployment_cap_monthly"),
                          ("paro_duracion", "meses", 6, "unemployment_months"),
                          ("subsidio", "nuevo_mensual", 300, "subsidy_monthly"),
                          ("subsidio_duracion", "meses", 10, "subsidy_months")]:
        a = {"mes": 0, "tipo": t, k: v}
        policy.validate(a)
        policy.apply(a, eco)
        assert getattr(pr, attr) == v
    with pytest.raises(ValueError):
        policy.validate({"mes": 0, "tipo": "paro_duracion", "meses": -1})
    with pytest.raises(ValueError):
        policy.validate({"mes": 0, "tipo": "pensiones_recorte"})


def test_pension_cut_lowers_retirees_satisfaction(tmp_path):
    """Un recorte de pensiones baja la satisfacción de los jubilados (antes, al bajar su tipo
    de IRPF, la subía)."""
    cut = [{"mes": 2, "tipo": "pensiones_recorte", "cambio_pct": -20}]
    for name, acts in (("base", []), ("cut", cut)):
        simulation.run(policy.Scenario(name, "", acts), 300, 4, seed=6, db_path=tmp_path / f"{name}.db",
                       verbose=False)
    q = ("SELECT b.id, b.sat FROM belief_month b JOIN person_month p ON p.id = b.id AND p.month = b.month "
         "WHERE b.month = ? AND p.status = 'jubilado'")
    sat = lambda name, m: dict(sqlite3.connect(tmp_path / f"{name}.db").execute(q, (m,)).fetchall())
    assert sat("base", 1) == sat("cut", 1)
    b, c = sat("base", 2), sat("cut", 2)
    ids = b.keys() & c.keys()
    assert sum(c[i] - b[i] for i in ids) / len(ids) < -0.05
