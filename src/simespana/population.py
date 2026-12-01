"""Generación de la población sintética inicial."""
from __future__ import annotations

import numpy as np

from . import config as C
from .model import (EMPLEADO, ESTUDIANTE, INACTIVO, JUBILADO, PARADO, Firm,
                    Government, Person)


def _choice(rng: np.random.Generator, options: dict[str, float]) -> str:
    keys = list(options)
    p = np.array([options[k] for k in keys], dtype=float)
    return keys[rng.choice(len(keys), p=p / p.sum())]


def sample_salary(rng, education: str, sector_mult: float, firm_mult: float,
                  smi_monthly: float, price_index: float = 1.0, hours_week: int = 40) -> float:
    """Salario bruto mensual, proporcional a la jornada (40 h = tiempo completo)."""
    annual = (C.MEDIAN_GROSS_ANNUAL_SALARY * C.EDUCATION[education][1]
              * sector_mult * firm_mult * rng.lognormal(0.0, 0.35))
    part = min(hours_week, 40) / 40
    return round(max(annual / 12 * price_index, smi_monthly) * part, 2)


def compute_pension(params: C.Params, last_salary: float, rng) -> float:
    if last_salary > 0:
        p = last_salary * params.pension_replacement
    else:
        p = 1_300 * rng.lognormal(0.0, 0.30)
    return round(min(max(p, params.min_pension_monthly), params.max_pension_monthly), 2)


def new_adult(rng, pid: int, params: C.Params) -> Person:
    """Persona que cumple 18 años y entra en la simulación."""
    regions = {r: w for r, (w, _) in C.REGIONS.items()}
    edu = _choice(rng, {"basica": 0.4, "media": 0.6})
    prefs = rng.dirichlet(np.array(list(C.CONSUMPTION_SHARES.values())) * 40)
    return Person(
        id=pid, age=18.0, sex="mujer" if rng.random() < 0.49 else "hombre",
        region=_choice(rng, regions), education=edu,
        status=ESTUDIANTE if rng.random() < 0.55 else PARADO,
        balance=round(500 * rng.lognormal(0, 0.8), 2),
        hours_week=int(rng.choice([40, 30, 20])), shift=str(rng.choice(C.SHIFTS)),
        interests=list(rng.choice(C.INTERESTS, size=rng.integers(2, 5), replace=False)),
        consumption_prefs=dict(zip(C.CONSUMPTION_SHARES, prefs.round(4))),
        tenure="cedida",
    )


def generate(n: int, seed: int, params: C.Params):
    """Devuelve (personas, empresas, gobierno, relaciones)."""
    rng = np.random.default_rng(seed)
    regions = {r: w for r, (w, _) in C.REGIONS.items()}
    persons: list[Person] = []

    for i in range(n):
        lo, hi, _ = C.AGE_BINS[rng.choice(len(C.AGE_BINS),
                                          p=np.array([b[2] for b in C.AGE_BINS]))]
        age = float(rng.integers(lo, hi + 1)) + rng.random()
        region = _choice(rng, regions)
        edu = _choice(rng, {k: v[0] for k, v in C.EDUCATION.items()})
        if age < 25 and edu == "superior" and rng.random() < 0.5:
            edu = "media"
        if age >= params.retirement_age or (age >= 63 and rng.random() < 0.3):
            status = JUBILADO
        elif age < 25 and rng.random() < 0.45:
            status = ESTUDIANTE
        elif age >= 25 and rng.random() < 0.13:
            status = INACTIVO
        else:
            u = C.YOUTH_UNEMPLOYMENT_RATE if age < 25 else C.UNEMPLOYMENT_RATE * 0.82
            u *= C.REGION_UNEMPLOYMENT[region] / C.UNEMPLOYMENT_RATE
            status = PARADO if rng.random() < min(0.9, u) else EMPLEADO

        prefs = rng.dirichlet(np.array(list(C.CONSUMPTION_SHARES.values())) * 40)
        p = Person(
            id=i, age=age, sex="mujer" if rng.random() < 0.515 else "hombre",
            region=region, education=edu, status=status,
            balance=round(C.MEDIAN_INITIAL_BALANCE * rng.lognormal(0, 1.1)
                          * (1 + max(0, age - 30) / 40), 2),
            hours_week=int(rng.choice([40, 40, 40, 37, 30, 20])),
            shift=str(rng.choice(C.SHIFTS, p=[.35, .15, .3, .08, .12])),
            interests=list(rng.choice(C.INTERESTS, size=rng.integers(2, 5), replace=False)),
            consumption_prefs=dict(zip(C.CONSUMPTION_SHARES, prefs.round(4))),
        )
        if status == JUBILADO:
            p.pension = compute_pension(params, 0.0, rng)
        if status == PARADO:
            p.months_unemployed = int(rng.integers(0, 30))
            p.last_salary = sample_salary(rng, edu, 1.0, 1.0, params.smi_monthly)
        persons.append(p)

    # --- Estado: empleo público ------------------------------------------------
    gov = Government()
    employed = [p for p in persons if p.status == EMPLEADO]
    rng.shuffle(employed)
    n_public = int(len(employed) * C.PUBLIC_EMPLOYMENT_SHARE)
    public, private = employed[:n_public], employed[n_public:]
    ministries = {m: v[0] for m, v in C.MINISTRIES.items()}
    gov.employees = {m: [] for m in C.MINISTRIES}
    for p in public:
        m = _choice(rng, ministries)
        p.employer = f"GOV:{m}"
        p.gross_salary = sample_salary(rng, p.education, 1.10, 1.0, params.smi_monthly,
                                       hours_week=p.hours_week)
        gov.employees[m].append(p.id)
    gov.base_headcount = {m: len(v) for m, v in gov.employees.items()}

    # --- Empresas ---------------------------------------------------------------------
    # Se reparten entre comunidades en proporción a los ocupados del sector privado; el
    # dueño se busca entre las personas con más ahorro de esa misma comunidad.
    n_firms = max(len(C.SECTORS), n // C.PERSONS_PER_FIRM)
    sector_w = {s: v[0] for s, v in C.SECTORS.items()}
    sizes = rng.pareto(1.2, n_firms) + 1
    workers_by_region: dict[str, int] = {}
    for p in private:
        workers_by_region[p.region] = workers_by_region.get(p.region, 0) + 1
    rich = sorted(persons, key=lambda q: -q.balance)
    # cuotas por comunidad (resto mayor) para que las regiones pequeñas no dependan del azar
    total_w = sum(workers_by_region.values()) or 1
    quota = {r: n_firms * w / total_w for r, w in workers_by_region.items()}
    seats = {r: int(q) for r, q in quota.items()}
    for r in sorted(quota, key=lambda r: -(quota[r] - seats[r]))[: n_firms - sum(seats.values())]:
        seats[r] += 1
    firm_regions = [r for r, k in seats.items() for _ in range(k)] or [_choice(rng, regions)] * n_firms
    rng.shuffle(firm_regions)
    firms: list[Firm] = []
    for j in range(n_firms):
        sector = list(C.SECTORS)[j] if j < len(C.SECTORS) else _choice(rng, sector_w)
        region = firm_regions[j]
        local = [q for q in rich if q.region == region][:max(3, len(rich) // 20)]
        pool = local or rich[: max(n_firms * 3, 1)]
        owner = pool[int(rng.integers(len(pool)))]
        f = Firm(id=j, sector=sector, region=region, owner=owner.id, balance=0.0,
                 wage_level=float(rng.lognormal(0, 0.15)))
        firms.append(f)
        if owner.firm_owned is None:
            owner.firm_owned = j
    # cada trabajador, en una empresa de su comunidad (con peso por tamaño); una parte
    # trabaja fuera (desplazados o en remoto) o no hay empresas en su comunidad
    by_region: dict[str, list[int]] = {}
    for f in firms:
        by_region.setdefault(f.region, []).append(f.id)
    all_ids = [f.id for f in firms]
    for p in private:
        ids = by_region.get(p.region)
        if not ids or rng.random() < C.REMOTE_WORK_SHARE:
            ids = all_ids
        w = sizes[ids] / sizes[ids].sum()
        f = firms[ids[rng.choice(len(ids), p=w)]]
        f.employees.append(p.id)
        p.employer = f.account
        p.gross_salary = sample_salary(rng, p.education, C.SECTORS[f.sector][1],
                                       f.wage_level, params.smi_monthly,
                                       hours_week=p.hours_week)
    for f in firms:  # colchón inicial: 3 meses de coste laboral
        payroll = sum(persons[i].gross_salary for i in f.employees) * (1 + params.ss_employer)
        f.balance = round(max(payroll * 3, 15_000), 2)

    # --- Vivienda: caseros e inquilinos --------------------------------------------
    n_landlords = max(1, int(n * C.LANDLORD_SHARE))
    landlords = sorted((p for p in persons if p.age > 35),
                       key=lambda q: -(q.balance * rng.random()))[:n_landlords]
    landlord_ids = {q.id for q in landlords}
    for p in persons:
        if p.id in landlord_ids:
            continue
        r = rng.random()
        renter_p = C.RENTER_SHARE * (2.2 if p.age < 35 else 0.7)
        if r < renter_p:
            ll = landlords[int(rng.integers(len(landlords)))]
            p.tenure, p.landlord = "alquiler", ll.id
            p.rent = round(C.BASE_RENT * C.REGIONS[p.region][1] * rng.lognormal(0, 0.25), 2)
            ll.tenants.append(p.id)
        elif r < renter_p + 0.07 or p.status == ESTUDIANTE:
            p.tenure = "cedida"

    # --- Relaciones sociales (amistad y familia, con homofilia) ----------------------
    relations: list[tuple[int, int, str]] = []
    by_region: dict[str, list[Person]] = {}
    for p in persons:
        by_region.setdefault(p.region, []).append(p)
    for p in persons:
        pool = by_region[p.region]
        for _ in range(int(rng.integers(2, 6))):
            q = pool[int(rng.integers(len(pool)))] if rng.random() < 0.8 \
                else persons[int(rng.integers(n))]
            if q.id != p.id and abs(q.age - p.age) < 15 + 20 * rng.random():
                relations.append((min(p.id, q.id), max(p.id, q.id), "amistad"))
        if rng.random() < 0.5:
            q = pool[int(rng.integers(len(pool)))]
            if q.id != p.id:
                relations.append((min(p.id, q.id), max(p.id, q.id), "familia"))
    relations = sorted(set(relations))
    return persons, firms, gov, relations
