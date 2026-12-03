"""Orquestación de una simulación completa."""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import config as C
from . import metrics, policy
from .economy import Economy
from .ledger import Ledger
from .population import generate
from .beliefs import BeliefModel
from .social import SocialNetwork


# Cambia cuando cambia el modelo: las ejecuciones guardadas con otra versión se marcan como
# desactualizadas en la pestaña Escenarios (no son comparables con las nuevas).
MODEL_VERSION = "2026.12-vivienda"


def run(scenario: policy.Scenario, n_persons: int = C.DEFAULT_PERSONS, months: int = 48,
        seed: int = 42, db_path: str | Path | None = None, verbose: bool = True) -> Economy:
    params = C.Params()
    ledger = Ledger(db_path)
    persons, firms, gov, relations, dwellings = generate(n_persons, seed, params)
    social = SocialNetwork(persons, [(a, b) for a, b, k in relations if k == "amistad"], seed)
    eco = Economy(persons, firms, gov, params, ledger, seed, relations, social, dwellings)
    beliefs = BeliefModel(persons, seed)     # RNG propio: no altera la economía
    beliefs.follower_rank = follower_rank(social)
    friendships = [(a, b) for a, b, k in relations if k == "amistad"]

    db = ledger.db
    meta = {"escenario": scenario.nombre, "descripcion": scenario.descripcion,
            "acciones": json.dumps(scenario.acciones, ensure_ascii=False),
            "personas": n_persons, "meses": months, "semilla": seed,
            "poblacion_representada": C.ADULT_POPULATION, "version_modelo": MODEL_VERSION}
    db.executemany("INSERT INTO meta VALUES (?,?)", [(k, str(v)) for k, v in meta.items()])
    db.executemany("INSERT INTO persons VALUES (?,?,?,?,?,?,?,?,?)", [
        (p.id, round(p.age, 2), p.sex, p.region, p.education, p.hours_week, p.shift,
         json.dumps(p.interests, ensure_ascii=False), p.tenure) for p in persons])
    db.executemany("INSERT INTO firms VALUES (?,?,?,?,?,?,?)",
                   [(f.id, f.sector, f.region, f.owner, 0, int(f.owner_works), int(f.national)) for f in firms])
    db.executemany("INSERT INTO relations VALUES (?,?,?,?)",
                   [(a, b, k, 0) for a, b, k in relations])
    db.executemany("INSERT INTO dwellings VALUES (?,?,?,?,?)",
                   [(d.id, d.region, d.owner, round(d.quality, 4), d.cost) for d in dwellings])
    # red social: dirigida, a = seguidor, b = seguido
    db.executemany("INSERT INTO relations VALUES (?,?,?,?)",
                   [(a, b, "sigue_a", 0) for a, b in social.edges])

    t0 = time.time()
    for month in range(months):
        eco.month = month
        for action in scenario.actions_for(month):
            policy.apply(action, eco, beliefs)
        start_tx = len(ledger._tx)
        eco.step()
        totals: dict[str, float] = defaultdict(float)
        for row in ledger._tx[start_tx:]:
            totals[row[1]] += row[4]
        m = metrics.compute(eco, totals)
        follows: dict[int, list[int]] = defaultdict(list)    # a quién sigue cada persona
        for a, b in social.edges:
            follows[a].append(b)
        if month == 0:
            beliefs.burn_in(eco, follows, eco.links)
        beliefs.step(eco, follows, eco.links)
        m.update(beliefs.summary(eco.persons, social.edges + friendships))
        db.executemany("INSERT INTO belief_month VALUES (?,?,?,?,?,?)", beliefs.rows(eco.persons, month))
        db.execute("INSERT INTO metrics VALUES (?,?)", (month, json.dumps(m, ensure_ascii=False)))
        db.executemany("INSERT INTO person_month VALUES (?,?,?,?,?,?,?,?,?)", [
            (month, p.id, p.status, p.employer, round(p.balance, 2), round(p.income_month, 2),
             round(p.spending_month, 2), round(p.gross_salary, 2), round(p.age, 2))
            for p in eco.persons if p.alive])
        db.executemany("INSERT INTO firm_month VALUES (?,?,?,?,?,?,?)", [
            (month, f.id, len(f.employees), round(f.balance, 2),
             round(f.revenue_hist[-1] if f.revenue_hist else 0, 2),
             round(f.cost_hist[-1] if f.cost_hist else 0, 2), int(f.alive))
            for f in eco.firms])
        ledger.flush()
        if verbose and (month % 6 == 0 or month == months - 1):
            print(f"  mes {month:>3} | paro {m['tasa_paro']:6.1%} | PIB {m['pib_anualizado_mm']:8.0f} mm€"
                  f" | déficit {m['deficit_pct_pib']:6.1%} | Gini riqueza {m['gini_riqueza']:.3f}"
                  f" | CIS {m['ideologia_cis_media']:.2f}"
                  f" | empresas {m['empresas_activas']}")
    db.executemany("INSERT INTO tenancies VALUES (?,?,?,?,?,?)", eco.tenancies)
    db.commit()
    if verbose:
        print(f"  completado en {time.time() - t0:.1f}s → {ledger.path}")
    ledger.close()
    return eco


def follower_rank(social: SocialNetwork) -> list[int]:
    """Usuarios de la red ordenados por seguidores iniciales (desempate por id)."""
    return sorted(social.users, key=lambda i: (-social.followers.get(i, 0), i))


def seed_path(out: str | Path, seed: int) -> Path:
    """runs/base.db + semilla 43 → runs/base_s43.db"""
    out = Path(out)
    return out.with_name(f"{out.stem}_s{seed}{out.suffix or '.db'}")


def _run_one(args: tuple) -> tuple[int, str, float]:
    scenario, n_persons, months, seed, path = args
    t0 = time.time()
    run(scenario, n_persons, months, seed, path, verbose=False)
    return seed, str(path), time.time() - t0


def run_many(scenario: policy.Scenario, seeds: list[int], out: str | Path,
             n_persons: int = C.DEFAULT_PERSONS, months: int = 48, workers: int | None = None,
             verbose: bool = True) -> list[Path]:
    """Ejecuta el mismo escenario con varias semillas en paralelo (un .db por semilla).

    Con las mismas semillas en todos los escenarios, cada pareja (escenario, base) parte
    de la misma población, y el informe puede comparar diferencias emparejadas.
    """
    jobs = [(scenario, n_persons, months, s, seed_path(out, s)) for s in seeds]
    workers = workers or min(len(jobs), os.cpu_count() or 1)
    paths = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for seed, path, dt in ex.map(_run_one, jobs):
            paths.append(Path(path))
            if verbose:
                print(f"  semilla {seed:>4} completada en {dt:.1f}s → {path}")
    return paths
