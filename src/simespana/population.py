"""Generación de la población sintética inicial."""
from __future__ import annotations

import numpy as np

from . import config as C
from .model import (EMPLEADO, ESTUDIANTE, INACTIVO, JUBILADO, PARADO, Dwelling, Firm,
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
    """Devuelve (personas, empresas, gobierno, relaciones, viviendas en alquiler)."""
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

    # --- Empresas (tamaños de Cifras PYME a escala) ------------------------------------
    firms = _make_firms(rng, persons, private, params, regions)

    # --- Vivienda: pequeños propietarios, grandes tenedores e inquilinos -----------------
    n_landlords = max(1, int(n * C.LANDLORD_SHARE))
    landlords = sorted((p for p in persons if p.age > 35),
                       key=lambda q: -(q.balance * rng.random()))[:n_landlords]
    landlord_ids = {q.id for q in landlords}
    renters: list[Person] = []
    for p in persons:
        if p.id in landlord_ids:
            continue
        r = rng.random()
        renter_p = C.RENTER_SHARE * (2.2 if p.age < 35 else 0.7)
        if r < renter_p:
            renters.append(p)
        elif r < renter_p + 0.07 or p.status == ESTUDIANTE:
            p.tenure = "cedida"
    dwellings = _make_housing(rng, persons, firms, landlords, renters, params)
    return persons, firms, gov, _social_relations(rng, persons, n), dwellings


def _make_housing(rng, persons: list[Person], firms: list[Firm], landlords: list[Person],
                  renters: list[Person], params: C.Params) -> list[Dwelling]:
    """Un piso por inquilino. Una parte (más en las grandes ciudades) es de grandes tenedores
    (empresas con decenas de pisos a escala); el resto, de pequeños propietarios (personas)."""
    conc = {r: C.BIG_HOLDER_CONCENTRATION.get(r, C.BIG_HOLDER_OTHER) for r in C.REGIONS}
    mean_conc = np.mean([conc[p.region] for p in renters]) if renters else 1.0
    n_big = sum(1 for _ in renters) * C.BIG_HOLDER_SHARE
    holders: list[Firm] = []
    rich = sorted(persons, key=lambda q: -q.balance)[: max(10, len(persons) // 50)]
    for _ in range(max(1, round(n_big / C.BIG_HOLDER_FLATS)) if renters else 0):
        owner = rich[int(rng.integers(len(rich)))]
        f = Firm(id=len(firms), sector="inmobiliaria",
                 region=_choice(rng, {r: w for r, w in C.BIG_HOLDER_CONCENTRATION.items()}),
                 owner=owner.id, balance=0.0, wage_level=1.0, housing=True)
        firms.append(f)
        holders.append(f)
    dwellings: list[Dwelling] = []
    for p in renters:
        market = C.BASE_RENT * C.REGIONS[p.region][1]
        quality = float(rng.lognormal(0, 0.25))
        big = holders and rng.random() < C.BIG_HOLDER_SHARE * conc[p.region] / mean_conc
        if big:
            f = holders[int(rng.integers(len(holders)))]
            owner_acc, kind = f.account, "empresa"
        else:
            ll = landlords[int(rng.integers(len(landlords)))]
            owner_acc, kind = ll.account, "persona"
        d = Dwelling(id=len(dwellings), region=p.region, owner=owner_acc, quality=quality,
                     cost=round(C.HOUSING_COST_SHARE[kind] * market * quality, 2),
                     rent=round(market * quality, 2), tenant=p.id,
                     contract_end=int(rng.integers(1, C.CONTRACT_YEARS[kind] * 12 + 1)))
        dwellings.append(d)
        (f.properties if big else ll.properties).append(d.id)
        p.tenure, p.home = "alquiler", d.id
    for f in holders:            # colchón inicial: seis meses de gastos
        f.balance = round(6 * sum(dwellings[i].cost for i in f.properties) + 10_000, 2)
    return dwellings


def _social_relations(rng, persons: list[Person], n: int) -> list[tuple[int, int, str]]:
    """Amistad y familia, con homofilia por comunidad y edad."""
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
    return sorted(set(relations))


def _firm_sizes(rng, n_workers: int) -> list[tuple[str, int]]:
    """Clase y nº de trabajadores de cada empresa, con las proporciones reales por tamaño."""
    total_emp = sum(c[3] for c in C.FIRM_CLASSES)
    out: list[tuple[str, int]] = []
    for key, _, n_firms, emp, lo, hi in C.FIRM_CLASSES:
        target = n_workers * emp / total_emp                  # trabajadores de esta clase
        if key == "grande":
            continue
        k = max(1, round(n_firms * n_workers / total_emp))
        if lo == hi:
            out += [(key, lo)] * k
            continue
        # lognormal truncada, reescalada para que el empleo de la clase cuadre con el real
        raw = rng.lognormal(0, 0.6, k)
        sizes = np.clip(np.round(raw / raw.mean() * target / k), lo, hi)
        for _ in range(3):
            sizes = np.clip(np.round(sizes * target / sizes.sum()), lo, hi)
        out += [(key, int(x)) for x in sizes]
    rest = n_workers - sum(s for _, s in out)
    n_large = max(C.MIN_LARGE_FIRMS, round(C.FIRM_CLASSES[-1][2] * n_workers / total_emp))
    out += [("grande", max(1, rest // n_large))] * n_large
    return out


def _make_firms(rng, persons: list[Person], private: list[Person], params: C.Params,
                regions: dict[str, float]) -> list[Firm]:
    """Crea las empresas con su tamaño real y reparte a los ocupados del sector privado.

    Las grandes son nacionales (plantilla de todas las comunidades); el resto se reparte por
    comunidades para cuadrar con sus ocupados. En autónomos y microempresas el dueño trabaja
    en la empresa; en las demás, el dueño es una persona con ahorro de la comunidad.
    """
    sizes = _firm_sizes(rng, len(private))
    rng.shuffle(sizes)
    workers_by_region: dict[str, list[Person]] = {}
    for p in private:
        workers_by_region.setdefault(p.region, []).append(p)
    for ws in workers_by_region.values():
        rng.shuffle(ws)
    # comunidad de cada empresa no grande: la que tenga más trabajadores sin asignar
    large_share = sum(s for k, s in sizes if k == "grande") / max(1, len(private))
    capacity = {r: len(ws) * (1 - large_share) for r, ws in workers_by_region.items()}
    plan = []
    for key, size in sorted(sizes, key=lambda x: -x[1]):
        if key == "grande":
            plan.append((key, size, None))
            continue
        r = max(capacity, key=lambda r: capacity[r])
        capacity[r] -= size
        plan.append((key, size, r))

    rich = sorted(persons, key=lambda q: -q.balance)
    demand = sector_demand()
    firms: list[Firm] = []
    staff_of: dict[int, list[Person]] = {}
    # grandes (nacionales) primero, en los sectores con más demanda; el resto, por comunidad,
    # en el sector con más demanda todavía sin cubrir en esa comunidad
    assigned = {s: 0.0 for s in demand}
    leftovers: list[Person] = []
    larges = [(k, sz) for k, sz, r in plan if k == "grande"]
    n_private = max(1, len(private))
    for key, size, region in plan:
        if key == "grande":
            continue
        pool = workers_by_region.get(region, [])
        staff = [pool.pop() for _ in range(min(size, len(pool)))]
        if not staff:
            continue
        f = Firm(id=len(firms), sector="", region=region, owner=-1, balance=0.0,
                 wage_level=float(rng.lognormal(0, 0.15)), owner_works=key in ("autonomo", "micro"))
        firms.append(f)
        staff_of[f.id] = staff
    for ws in workers_by_region.values():
        leftovers += ws
    rng.shuffle(leftovers)
    # como en España: supermercados (alimentación), bancos y telecos (servicios), industria…
    large_sectors = ["alimentacion", "servicios", "industria", "comercio"]
    for n, (key, size) in enumerate(larges):
        staff = leftovers[n::len(larges)]
        hq = _choice(rng, {"Madrid": 0.5, "Cataluña": 0.3, "País Vasco": 0.1, "C. Valenciana": 0.1})
        sector = large_sectors[n % len(large_sectors)]
        f = Firm(id=len(firms), sector=sector, region=hq, owner=-1, balance=0.0,
                 wage_level=float(rng.lognormal(0.08, 0.1)), national=True)
        firms.append(f)
        staff_of[f.id] = staff
        assigned[sector] += len(staff)
    # sector de las empresas regionales: cuadrar el empleo de cada sector con su demanda
    # (nacional para las que venden en toda España; regional para el resto)
    pop_by_region = {}
    for p in persons:
        pop_by_region[p.region] = pop_by_region.get(p.region, 0) + 1
    n_pop = max(1, len(persons))
    reg_assigned: dict[tuple[str, str], float] = {}
    for f in sorted((f for f in firms if not f.national), key=lambda f: -len(staff_of[f.id])):
        size = len(staff_of[f.id])
        if size >= C.NATIONAL_SALES_FROM:
            gap = {s: demand[s] * n_private - assigned[s] for s in demand}
        else:
            share = pop_by_region.get(f.region, 0) / n_pop
            gap = {s: demand[s] * n_private * share - reg_assigned.get((f.region, s), 0.0)
                   - assigned[s] * share for s in demand}
        f.sector = max(gap, key=lambda s: gap[s] + rng.random() * 1e-6)
        reg_assigned[(f.region, f.sector)] = reg_assigned.get((f.region, f.sector), 0.0) + size

    for f in firms:
        staff = staff_of[f.id]
        if f.owner_works:
            owner = staff[0]
        else:
            top = rich[: max(10, len(rich) // 50)] if f.national else \
                [q for q in rich if q.region == f.region][: max(3, len(rich) // 100)] or rich[:10]
            owner = top[int(rng.integers(len(top)))]
        f.owner = owner.id
        if owner.firm_owned is None:
            owner.firm_owned = f.id
        for p in staff:
            f.employees.append(p.id)
            p.employer = f.account
            p.gross_salary = sample_salary(rng, p.education, C.SECTORS[f.sector][1], f.wage_level,
                                           params.smi_monthly, hours_week=p.hours_week)
        payroll = sum(persons[i].gross_salary for i in f.employees) * (1 + params.ss_employer)
        f.balance = round(max(payroll * 3, 3_000 if f.owner_works else 15_000), 2)
    return firms


def firm_class(n_employees: int, owner_works: bool, national: bool = False) -> str:
    """Clase de tamaño según los asalariados (el dueño que trabaja no cuenta como asalariado)."""
    asal = n_employees - (1 if owner_works and n_employees > 0 else 0)
    if national and asal >= 250:
        return "grande"
    if asal <= 0:
        return "autonomo" if owner_works else "micro"
    return "micro" if asal < 10 else "pequena" if asal < 50 else "mediana" if asal < 250 else "grande"


def sector_demand() -> dict[str, float]:
    """Peso de cada sector en la demanda total: consumo de los hogares + compras públicas."""
    total_purchases = sum(v[1] for v in C.MINISTRIES.values())
    public = {s: 0.0 for s in C.SECTORS}
    for _, per_adult, sector in C.MINISTRIES.values():
        public[sector] += per_adult / total_purchases
    # ≈ 86 % consumo de los hogares y 14 % compras públicas a empresas
    d = {s: 0.86 * C.CONSUMPTION_SHARES.get(s, 0.0) + 0.14 * public[s] for s in C.SECTORS}
    tot = sum(d.values())
    return {s: v / tot for s, v in d.items()}
