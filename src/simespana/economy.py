"""Motor económico mensual (reglas deterministas + azar con semilla, sin LLM).

Orden de cada mes:
  1. políticas programadas      5. alquileres: cobro, impagos y desahucios, gastos de los pisos,
  2. actualizaciones anuales        vencimiento de contratos y decisión del propietario
                                    (alquilar o retirar el piso), nuevos alquileres
                                 6. consumo de los hogares
  3. envejecimiento/jubilación   7. compras públicas por ministerio
  4. nóminas, pensiones, paro    8. empresas: IVA, Sociedades, dividendos,
                                    contratación/despido, cierres y altas
"""
from __future__ import annotations

import json

import numpy as np

from . import config as C
from .ledger import Ledger
from .model import (EMPLEADO, ESTUDIANTE, FALLECIDO, INACTIVO, JUBILADO, PARADO,
                    Dwelling, Firm, Government, Person)
from .population import compute_pension, new_adult, sample_salary

SUBSISTENCE = 450.0          # gasto mínimo mensual (€ de partida)
MPC = 0.80                   # propensión marginal a consumir la renta
WEALTH_SPEND = 0.01          # % mensual del ahorro por encima del colchón que se gasta
SAVINGS_BUFFER = 3_000.0
OVERDRAFT = 2_000.0          # descubierto máximo para gasto de subsistencia
RENT_TAX_REDUCTION = 0.50    # reducción por alquiler de vivienda habitual
ENTRY_RATE_ANNUAL = 0.012    # nuevas cohortes de 18 años (≈ 480.000/año sobre 40 M)


def death_prob_monthly(age: float) -> float:
    """Mortalidad tipo Gompertz: ≈0,2 %/año a los 50, ≈5 % a los 80, ≈14 % a los 90."""
    return min(1.0, float(np.exp(-10.8 + 0.098 * age))) / 12


def tax_scale(base: float, brackets) -> float:
    tax, lower = 0.0, 0.0
    for upper, rate in brackets:
        if base <= lower:
            break
        tax += (min(base, upper) - lower) * rate
        lower = upper
    return tax


def irpf_annual(gross_annual: float, params: C.Params, ss_rate: float = 0.0) -> float:
    """Cuota anual aproximada de IRPF sobre rendimientos del trabajo o pensiones."""
    base = max(0.0, gross_annual * (1 - ss_rate) - params.irpf_work_expenses)
    tax = tax_scale(base, params.irpf_brackets)
    tax -= tax_scale(min(base, params.irpf_personal_minimum), params.irpf_brackets)
    return max(0.0, tax)


class Economy:
    def __init__(self, persons: list[Person], firms: list[Firm], gov: Government,
                 params: C.Params, ledger: Ledger, seed: int,
                 relations: list[tuple[int, int, str]] | None = None, social=None,
                 dwellings: list[Dwelling] | None = None):
        self.persons, self.firms, self.gov = persons, firms, gov
        self.params, self.ledger = params, ledger
        self.rng = np.random.default_rng(seed + 1_000_003)
        self.social = social     # SocialNetwork (con su propio RNG: no altera la economía)
        self.price_index = 1.0
        self.month = 0
        self.initial_population = len(persons)
        self.dwellings: list[Dwelling] = dwellings or []
        # contratos de alquiler: [vivienda, inquilino, propietario, mes inicio, mes fin, motivo]
        self.tenancies: list[list] = [[d.id, d.tenant, d.owner, 0, None, None]
                                      for d in self.dwellings if d.tenant is not None]
        self._open_tenancy = {row[0]: k for k, row in enumerate(self.tenancies)}
        self.housing_month: dict[str, int] = {}          # contadores del mes (ver rents)
        self.evictions_month = 0
        # empresas por reponer: (sector, comunidad, el dueño trabaja en ella, nacional)
        self.pending_entries: list[tuple[str, str, bool, bool]] = []
        self.links: dict[int, list[tuple[int, str]]] = {}
        for a, b, kind in relations or []:
            self.links.setdefault(a, []).append((b, kind))
            self.links.setdefault(b, []).append((a, kind))
        for a in [*persons, *firms, gov]:
            ledger.register(a)

    def alive_persons(self) -> list[Person]:
        return [p for p in self.persons if p.alive]

    def add_relation(self, a: int, b: int, kind: str) -> None:
        self.links.setdefault(a, []).append((b, kind))
        self.links.setdefault(b, []).append((a, kind))
        self.ledger.db.execute("INSERT INTO relations VALUES (?,?,?,?)",
                               (min(a, b), max(a, b), kind, self.month))

    # ------------------------------------------------------------------ utils
    def employer_of(self, p: Person):
        if p.employer is None:
            return None
        if p.employer.startswith("GOV:"):
            return self.gov
        return self.firms[int(p.employer[1:])]

    def unemployment_benefit(self, p: Person) -> tuple[float, str]:
        pr = self.params
        if p.last_salary > 0 and p.months_unemployed < pr.unemployment_months:
            return min(pr.unemployment_cap_monthly,
                       p.last_salary * pr.unemployment_replacement), "prestacion_paro"
        if p.last_salary > 0 and p.months_unemployed < pr.unemployment_months + pr.subsidy_months:
            return pr.subsidy_monthly * self.price_index, "subsidio_paro"
        return 0.0, ""

    def fire(self, p: Person, reason: str) -> None:
        if p.employer is None:
            return
        emp = p.employer
        if emp.startswith("GOV:"):
            self.gov.employees[emp[4:]].remove(p.id)
        else:
            self.firms[int(emp[1:])].employees.remove(p.id)
        p.last_salary, p.gross_salary = p.gross_salary, 0.0
        p.employer, p.months_unemployed = None, 0
        if reason != "jubilacion":
            p.status = PARADO
        self.ledger.event(self.month, reason, p.account, emp,
                          {"salario_bruto": p.last_salary})

    def hire(self, employer: str, prefer_region: str | None = None) -> Person | None:
        pool = [p for p in self.persons if p.status == PARADO]
        if not pool:
            return None
        if prefer_region and self.rng.random() < C.LOCAL_HIRING:
            local = [p for p in pool if p.region == prefer_region]
            pool = local or pool
        p = pool[int(self.rng.integers(len(pool)))]
        if employer.startswith("GOV:"):
            self.gov.employees[employer[4:]].append(p.id)
            p.gross_salary = sample_salary(self.rng, p.education, 1.10, 1.0,
                                           self.params.smi_monthly, self.price_index,
                                           p.hours_week)
        else:
            f = self.firms[int(employer[1:])]
            f.employees.append(p.id)
            p.gross_salary = sample_salary(self.rng, p.education, C.SECTORS[f.sector][1],
                                           f.wage_level, self.params.smi_monthly,
                                           self.price_index, p.hours_week)
        p.status, p.employer, p.months_unemployed = EMPLEADO, employer, 0
        self.ledger.event(self.month, "contratacion", p.account, employer,
                          {"salario_bruto": p.gross_salary})
        return p

    def set_ministry_headcount(self, ministry: str) -> None:
        target = round(self.gov.base_headcount[ministry] * self.params.ministry_budget[ministry])
        staff = self.gov.employees[ministry]
        while len(staff) > target:
            self.fire(self.persons[staff[int(self.rng.integers(len(staff)))]], "despido_publico")
        while len(staff) < target:
            if self.hire(f"GOV:{ministry}") is None:
                break

    # ------------------------------------------------------------------- pasos
    def annual_update(self) -> None:
        pr = self.params
        cpi = pr.cpi_annual
        self.price_index *= 1 + cpi
        pr.smi_monthly *= 1 + cpi
        pension_up = cpi if pr.pension_revaluation is None else pr.pension_revaluation
        public_up = cpi if pr.public_wage_growth is None else pr.public_wage_growth
        for f in self.firms:
            if not f.alive:
                continue
            healthy = f.cost_hist and np.mean(f.revenue_hist) > 1.1 * np.mean(f.cost_hist)
            up = cpi if healthy else cpi * 0.3
            for i in f.employees:
                p = self.persons[i]
                p.gross_salary = round(max(p.gross_salary * (1 + up),
                                          pr.smi_monthly * min(p.hours_week, 40) / 40), 2)
        for staff in self.gov.employees.values():
            for i in staff:
                self.persons[i].gross_salary = round(
                    self.persons[i].gross_salary * (1 + public_up), 2)
        for p in self.persons:
            if p.status == JUBILADO:
                p.pension = round(p.pension * (1 + pension_up), 2)
        for d in self.dwellings:
            d.cost = round(d.cost * (1 + cpi), 2)
            if d.state == "alquilada":
                d.rent = self.capped_rent(d, d.rent * (1 + cpi))
        self.ledger.event(self.month, "actualizacion_anual", "GOV", None,
                          {"ipc": cpi, "pensiones": pension_up, "salarios_publicos": public_up})

    def pick_heir(self, p: Person) -> Person:
        family = [i for i, k in self.links.get(p.id, []) if k == "familia" and self.persons[i].alive]
        others = [i for i, _ in self.links.get(p.id, []) if self.persons[i].alive]
        pool = family or others
        if pool:
            return self.persons[pool[int(self.rng.integers(len(pool)))]]
        alive = self.alive_persons()
        return alive[int(self.rng.integers(len(alive)))]

    def die(self, p: Person) -> None:
        m, L = self.month, self.ledger
        if p.employer:
            self.fire(p, "baja_por_fallecimiento")
        heir = self.pick_heir(p)
        if p.balance > 0:
            L.transfer(m, "herencia", p, heir, p.balance)
        elif p.balance < 0:
            L.transfer(m, "deuda_heredada", heir, p, -p.balance)
        if p.home is not None:
            self._end_tenancy(self.dwellings[p.home], "fallecimiento")
        for i in p.properties:                      # los pisos (y sus inquilinos) pasan al heredero
            self._change_owner(self.dwellings[i], heir)
        if p.firm_owned is not None:
            f = self.firms[p.firm_owned]
            f.owner = heir.id
            if heir.firm_owned is None:
                heir.firm_owned = f.id
            L.event(m, "cambio_propietario", f.account, heir.account, {"motivo": "herencia"})
        p.properties, p.firm_owned = [], None
        p.tenure, p.pension = "ninguna", 0.0
        p.status = FALLECIDO
        L.event(m, "fallecimiento", p.account, heir.account, {"edad": round(p.age, 1)})

    def births(self) -> None:
        """Nuevas personas que cumplen 18 años (mantiene la población estable)."""
        k = self.rng.poisson(self.initial_population * ENTRY_RATE_ANNUAL / 12)
        for _ in range(k):
            p = new_adult(self.rng, len(self.persons), self.params)
            start_money, p.balance = p.balance, 0.0   # el dinero inicial lo aporta la familia
            self.persons.append(p)
            self.ledger.register(p)
            self.ledger.db.execute(
                "INSERT INTO persons VALUES (?,?,?,?,?,?,?,?,?)",
                (p.id, p.age, p.sex, p.region, p.education, p.hours_week, p.shift,
                 json.dumps(p.interests, ensure_ascii=False), p.tenure))
            parents = [q for q in self.persons if q.alive and q.region == p.region
                       and 40 <= q.age <= 60]
            if parents:
                parent = parents[int(self.rng.integers(len(parents)))]
                self.add_relation(p.id, parent.id, "familia")
                if parent.balance > start_money:
                    self.ledger.transfer(self.month, "ayuda_familiar", parent, p, start_money)
            self.ledger.event(self.month, "mayoria_de_edad", p.account, None,
                              {"situacion": p.status})
            if self.social is not None:
                self.ledger.db.executemany("INSERT INTO relations VALUES (?,?,?,?)", [
                    (a, b, "sigue_a", self.month) for a, b in self.social.add_adult(p, self.persons)])

    def demographics(self) -> None:
        for p in self.persons:
            if not p.alive:
                continue
            p.age += 1 / 12
            if self.rng.random() < death_prob_monthly(p.age):
                self.die(p)
                continue
            if p.status != JUBILADO and p.age >= self.params.retirement_age:
                last = p.gross_salary or p.last_salary
                if p.employer:
                    self.fire(p, "jubilacion")
                p.status = JUBILADO
                p.pension = compute_pension(self.params, last, self.rng)
                self.ledger.event(self.month, "jubilacion", p.account, None,
                                  {"pension": p.pension})
            elif p.status == ESTUDIANTE and p.age >= 24.5:
                p.status, p.months_unemployed = PARADO, 0
                self.ledger.event(self.month, "entra_mercado_laboral", p.account)

    def payroll_and_transfers(self) -> None:
        pr, m, L, gov = self.params, self.month, self.ledger, self.gov
        for p in self.persons:
            p.income_month = p.rental_income_month = p.spending_month = 0.0
            if p.status == EMPLEADO and p.employer:
                g = p.gross_salary
                ss_emp = min(g, pr.ss_max_base_monthly) * pr.ss_employee
                ss_er = min(g, pr.ss_max_base_monthly) * pr.ss_employer
                irpf = irpf_annual(g * 12, pr, pr.ss_employee) / 12
                net = g - ss_emp - irpf
                payer = self.employer_of(p)
                detail = {"bruto": round(g, 2), "irpf": round(irpf, 2),
                          "ss_trabajador": round(ss_emp, 2), "ss_empresa": round(ss_er, 2)}
                L.transfer(m, "nomina", payer, p, net, detail)
                p.income_month += net
                if payer is gov:
                    gov.add_spending(f"personal:{p.employer[4:]}", g + ss_er)
                else:
                    L.transfer(m, "retenciones_y_cotizaciones", payer, gov,
                               irpf + ss_emp + ss_er, {"trabajador": p.id})
                    payer.labor_cost_month += g + ss_er
                gov.add_revenue("irpf", irpf)
                gov.add_revenue("cotizaciones", ss_emp + ss_er)
            elif p.status == JUBILADO:
                irpf = irpf_annual(p.pension * 12, pr) / 12
                L.transfer(m, "pension", gov, p, p.pension - irpf, {"bruta": p.pension,
                                                                    "irpf": round(irpf, 2)})
                gov.add_spending("pensiones", p.pension)
                gov.add_revenue("irpf", irpf)
                p.income_month += p.pension - irpf
            elif p.status == PARADO:
                amount, kind = self.unemployment_benefit(p)
                if amount > 0:
                    L.transfer(m, kind, gov, p, amount)
                    gov.add_spending("desempleo", amount)
                    p.income_month += amount
            if (p.income_month == 0 and p.status in (PARADO, INACTIVO) and p.age >= 23
                    and p.balance < pr.imv_wealth_threshold):
                amount = pr.imv_monthly * self.price_index
                L.transfer(m, "ingreso_minimo_vital", gov, p, amount)
                gov.add_spending("imv", amount)
                p.income_month += amount
            p.regular_income_month = p.income_month

    # ------------------------------------------------------------------- vivienda
    def owner_of(self, d: Dwelling):
        return self.firms[int(d.owner[1:])] if d.big else self.persons[int(d.owner[1:])]

    @staticmethod
    def owner_kind(d: Dwelling) -> str:
        return "empresa" if d.big else "persona"

    def market_rent(self, d: Dwelling) -> float:
        """Alquiler de mercado (sin tope) de esa vivienda este mes."""
        return C.BASE_RENT * C.REGIONS[d.region][1] * d.quality * self.price_index

    def rent_cap(self, d: Dwelling) -> float | None:
        pr = self.params
        caps = [c for c in (pr.rent_cap_monthly, pr.rent_cap_large_monthly if d.big else None)
                if c is not None]
        return min(caps) if caps else None

    def capped_rent(self, d: Dwelling, rent: float) -> float:
        cap = self.rent_cap(d)
        return round(min(rent, cap) if cap is not None else rent, 2)

    def eviction_limit(self, d: Dwelling) -> int:
        """Meses de impago tras los que el propietario desahucia (el pequeño espera algo más)."""
        return self.params.eviction_months + (0 if d.big else C.SMALL_OWNER_TOLERANCE)

    def renting_pays(self, d: Dwelling) -> bool:
        """¿Alquilar (con el tope vigente) rinde al menos lo que la alternativa (vender,
        temporada, turístico…)? Neto = alquiler − gastos fijos − riesgo de impago."""
        market = self.market_rent(d)
        ask = self.capped_rent(d, market)
        risk = C.DEFAULT_RISK * self.eviction_limit(d) / 12 * ask
        return ask - d.cost - risk >= C.ALT_RETURN[self.owner_kind(d)] * market

    def _count(self, key: str) -> None:
        self.housing_month[key] = self.housing_month.get(key, 0) + 1

    def _start_tenancy(self, d: Dwelling, p: Person, rent: float) -> None:
        d.tenant, d.rent, d.state = p.id, rent, "alquilada"
        d.contract_end = self.month + C.CONTRACT_YEARS[self.owner_kind(d)] * 12
        p.tenure, p.home = "alquiler", d.id
        self._open_tenancy[d.id] = len(self.tenancies)
        self.tenancies.append([d.id, p.id, d.owner, self.month, None, None])
        self.ledger.event(self.month, "nuevo_alquiler", p.account, d.owner,
                          {"alquiler": rent, "vivienda": d.id, "gran_tenedor": d.big})
        self._count("nuevos_alquileres")

    def _close_record(self, d: Dwelling, reason: str) -> None:
        k = self._open_tenancy.pop(d.id, None)
        if k is not None:
            self.tenancies[k][4:6] = [self.month, reason]

    def _end_tenancy(self, d: Dwelling, reason: str) -> None:
        """El inquilino deja la vivienda (vuelve con su familia); el piso queda libre."""
        p = self.persons[d.tenant]
        self._close_record(d, reason)
        p.tenure, p.home = "cedida", None
        p.rent_arrears, p.months_arrears = 0.0, 0
        p.left_home_month, p.left_home_reason = self.month, reason
        d.tenant, d.state = None, "libre"

    def _change_owner(self, d: Dwelling, heir: Person) -> None:
        d.owner = heir.account
        heir.properties.append(d.id)
        if d.tenant is not None:                     # el contrato sigue, con el nuevo propietario
            self._close_record(d, "herencia")
            self._open_tenancy[d.id] = len(self.tenancies)
            self.tenancies.append([d.id, d.tenant, d.owner, self.month, None, None])

    def _withdraw(self, d: Dwelling) -> None:
        d.state = "retirada"
        self.ledger.event(self.month, "piso_retirado", d.owner, None,
                          {"vivienda": d.id, "comunidad": d.region, "alquiler_mercado": round(self.market_rent(d), 2),
                           "tope": self.rent_cap(d)})
        self._count("retirados")

    def rents(self, tables=None) -> None:
        pr, m, L = self.params, self.month, self.ledger
        self.housing_month = {}
        self.evictions_month = 0
        collected: dict[str, float] = {}             # alquiler cobrado por propietario
        costs: dict[str, float] = {}                 # gastos fijos pagados por propietario
        for d in self.dwellings:
            if d.state != "alquilada":
                continue
            p, owner = self.persons[d.tenant], self.owner_of(d)
            if p.balance >= d.rent:
                collected[d.owner] = collected.get(d.owner, 0.0) + L.transfer(m, "alquiler", p, owner, d.rent)
                p.months_arrears = 0
                if p.rent_arrears > 0:          # devuelve la deuda si le sobra dinero
                    back = L.transfer(m, "alquiler_atrasado", p, owner,
                                      min(p.rent_arrears, max(0.0, p.balance - d.rent)))
                    p.rent_arrears -= back
                    collected[d.owner] += back
            else:                                # impago: no se paga, se acumula deuda
                p.rent_arrears += d.rent
                p.months_arrears += 1
                if p.months_arrears == 1:
                    L.event(m, "impago_alquiler", p.account, d.owner, {"alquiler": d.rent})
                if p.months_arrears > self.eviction_limit(d):
                    self.evict(d)

        # gastos fijos (IBI, comunidad, seguro, mantenimiento): también con el piso vacío
        tables = tables or self._sector_tables()
        local = tables["__local__"]
        for d in self.dwellings:
            if d.state == "retirada" or d.cost <= 0:
                continue
            firms, w = (local.get(("construccion", d.region)) or local.get(("servicios", d.region))
                        or local.get(d.region) or tables.get("servicios") or (None, None))
            if not firms:
                continue
            f = firms[int(self.rng.choice(len(firms), p=w))]
            amt = L.transfer(m, "gastos_vivienda", self.owner_of(d), f, d.cost, {"vivienda": d.id})
            f.revenue_month += amt
            costs[d.owner] = costs.get(d.owner, 0.0) + amt

        self.contract_renewals()
        self.rerent()

        # rendimiento neto: IRPF para las personas; los grandes tenedores, en firms_step
        for acc in set(collected) | set(costs):
            inc, cost = collected.get(acc, 0.0), costs.get(acc, 0.0)
            if acc.startswith("F"):
                f = self.firms[int(acc[1:])]
                f.revenue_month += inc
                f.labor_cost_month += cost
                continue
            ll = self.persons[int(acc[1:])]
            ll.rental_income_month = inc
            other = (ll.gross_salary if ll.status == EMPLEADO else ll.pension) * 12
            taxable = max(0.0, inc - cost) * 12 * (1 - RENT_TAX_REDUCTION)
            tax = (irpf_annual(other + taxable, pr) - irpf_annual(other, pr)) / 12
            tax = L.transfer(m, "irpf_alquiler", ll, self.gov, tax)
            self.gov.add_revenue("irpf", tax)
            ll.income_month += inc - cost - tax
            ll.regular_income_month += inc - cost - tax

    def evict(self, d: Dwelling) -> None:
        """Desahucio: el inquilino vuelve con su familia y el propietario pierde la deuda."""
        p = self.persons[d.tenant]
        self.ledger.event(self.month, "desahucio", p.account, d.owner,
                          {"deuda": round(p.rent_arrears, 2), "meses": p.months_arrears,
                           "gran_tenedor": d.big})
        self._end_tenancy(d, "desahucio")
        self.evictions_month += 1

    def contract_renewals(self) -> None:
        """Al vencer un contrato, el propietario renueva o, si alquilar ya no compensa, puede
        no renovar y retirar el piso. Si duda y renueva, vuelve a decidir al año (prórroga)."""
        for d in self.dwellings:
            if d.state != "alquilada" or d.contract_end > self.month:
                continue
            kind = self.owner_kind(d)
            if self.renting_pays(d):
                d.contract_end = self.month + C.CONTRACT_YEARS[kind] * 12
            elif self.rng.random() < C.WITHDRAW_PROB[kind]:
                tenant = self.persons[d.tenant]
                self.ledger.event(self.month, "fin_contrato", tenant.account, d.owner,
                                  {"vivienda": d.id, "motivo": "el propietario retira el piso",
                                   "gran_tenedor": d.big})
                self._end_tenancy(d, "fin_contrato")
                self._withdraw(d)
                self._count("no_renovados")
            else:
                d.contract_end = self.month + 12

    def rerent(self) -> None:
        """Pisos libres: el propietario los retira si alquilar no compensa o busca inquilino
        solvente en la comunidad. Los retirados vuelven al mercado si vuelve a compensar."""
        pool_cache: dict[str, list[Person]] = {}
        for d in self.dwellings:
            kind = self.owner_kind(d)
            if d.state == "retirada":
                if self.renting_pays(d) and self.rng.random() < C.RETURN_PROB:
                    d.state = "libre"
                    self.ledger.event(self.month, "piso_vuelve_al_mercado", d.owner, None, {"vivienda": d.id})
                    self._count("vuelven")
                continue
            if d.state != "libre":
                continue
            if not self.renting_pays(d) and self.rng.random() < C.WITHDRAW_PROB[kind]:
                self._withdraw(d)
                continue
            if self.rng.random() > C.RERENT_PROB:
                continue
            rent = self.capped_rent(d, self.market_rent(d))
            if d.region not in pool_cache:
                pool_cache[d.region] = [q for q in self.persons if q.alive and q.region == d.region
                                        and q.tenure == "cedida" and q.status == EMPLEADO
                                        and 22 <= q.age <= 55]
            pool = [q for q in pool_cache[d.region] if q.tenure == "cedida" and q.income_month >= 2.5 * rent
                    and q.account != d.owner]
            if not pool:
                continue
            self._start_tenancy(d, pool[int(self.rng.integers(len(pool)))], rent)

    def _sector_tables(self):
        """Empresas vivas por sector (y por sector y comunidad), con peso por tamaño."""
        tables, local = {}, {}
        groups: dict[tuple[str, str], list[Firm]] = {}
        for s in C.SECTORS:
            alive = [f for f in self.firms if f.alive and f.sector == s]
            if alive:
                w = np.array([max(1.0, len(f.employees)) for f in alive])
                tables[s] = (alive, w / w.sum())
            for f in alive:
                groups.setdefault((s, f.region), []).append(f)
        # las grandes y medianas (50+ empleados) venden en todas las comunidades
        national = [f for f in self.firms if f.alive and (f.national or len(f.employees) >= C.NATIONAL_SALES_FROM)]
        regions = {r for _, r in groups} | {p.region for p in self.persons if p.alive}
        for f in national:
            for r in regions:
                if f not in groups.setdefault((f.sector, r), []):
                    groups[(f.sector, r)].append(f)
        by_region: dict[str, list[Firm]] = {}
        for (s, r), fs in groups.items():
            by_region.setdefault(r, []).extend(fs)
        for key, fs in list(groups.items()) + list(by_region.items()):
            w = np.array([max(1.0, len(f.employees)) for f in fs])
            local[key] = (fs, w / w.sum())
        tables["__local__"] = local
        return tables

    def consumption(self, tables) -> None:
        m, L, pr = self.month, self.ledger, self.params
        base = SUBSISTENCE * self.price_index
        for p in self.persons:
            if not p.alive:
                continue
            disposable = p.income_month - (self.dwellings[p.home].rent if p.home is not None else 0.0)
            desired = (base + MPC * max(0.0, disposable - base)
                       + WEALTH_SPEND * max(0.0, p.balance - SAVINGS_BUFFER))
            spend = max(0.0, min(desired, p.balance + OVERDRAFT))
            if spend <= 0:
                continue
            local = tables["__local__"]
            for sector, share in p.consumption_prefs.items():
                if sector not in tables:
                    continue
                # cada persona tiene su tienda habitual por sector; cambia de vez en cuando o si cierra
                fid = p.shops.get(sector)
                if fid is not None and self.firms[fid].alive and self.rng.random() >= C.SHOP_SWITCH:
                    f = self.firms[fid]
                else:
                    firms, w = tables[sector]
                    if self.rng.random() < C.LOCAL_CONSUMPTION:
                        # gasto local: empresa del sector en la comunidad o, si no hay, otra de la comunidad
                        firms, w = local.get((sector, p.region)) or local.get(p.region) or (firms, w)
                    f = firms[self.rng.choice(len(firms), p=w)]
                    p.shops[sector] = f.id
                amount = L.transfer(m, "consumo", p, f, spend * share, {"sector": sector})
                vat = amount * pr.vat_rates[sector] / (1 + pr.vat_rates[sector])
                f.vat_due += vat
                f.revenue_month += amount - vat
                p.spending_month += amount

    def public_purchases(self, tables) -> None:
        n = self.initial_population
        for ministry, (_, per_adult, sector) in C.MINISTRIES.items():
            if sector not in tables:
                continue
            total = per_adult * n * self.params.ministry_budget[ministry] * self.price_index
            firms, w = tables[sector]
            picks = self.rng.choice(len(firms), size=min(5, len(firms)), p=w)
            for k in picks:
                f = firms[k]
                amt = self.ledger.transfer(self.month, "compra_publica", self.gov, f,
                                           total / len(picks), {"ministerio": ministry})
                f.revenue_month += amt
                self.gov.add_spending(f"compras:{ministry}", amt)

    def firms_step(self) -> None:
        pr, m, L, gov = self.params, self.month, self.ledger, self.gov
        for f in self.firms:
            if not f.alive:
                continue
            if f.vat_due > 0:
                L.transfer(m, "iva", f, gov, f.vat_due)
                gov.add_revenue("iva", f.vat_due)
            profit = f.revenue_month - f.labor_cost_month
            if profit > 0:
                tax = L.transfer(m, "impuesto_sociedades", f, gov, profit * pr.corporate_tax)
                gov.add_revenue("sociedades", tax)
            f.revenue_hist.append(f.revenue_month)
            f.cost_hist.append(f.labor_cost_month)
            avg_rev, avg_cost = np.mean(f.revenue_hist), np.mean(f.cost_hist)

            buffer = max(4 * avg_cost, 15_000)
            if f.balance > buffer:
                gross = (f.balance - buffer) * 0.4
                owner = self.persons[f.owner]
                tax = gross * pr.dividend_tax
                L.transfer(m, "dividendo", f, owner, gross - tax)
                L.transfer(m, "impuesto_dividendos", f, gov, tax)
                gov.add_revenue("ahorro", tax)
                owner.income_month += gross - tax

            if f.housing:                    # gran tenedor: solo alquila (no contrata ni vende)
                f.revenue_month = f.labor_cost_month = f.vat_due = 0.0
                continue

            # autónomos y micro: el dueño cobra lo que deja el negocio (80 % del margen sobre el
            # resto de la plantilla; el 20 % se queda en la empresa). Contrata si el margen da para
            # otro sueldo, despide si no llega a ½ SMI y cierra si así sigue 6 meses.
            if f.owner_works and f.owner in f.employees:
                owner = self.persons[f.owner]
                others = max(0.0, avg_cost - owner.gross_salary * (1 + pr.ss_employer))
                margin = (avg_rev - others) / (1 + pr.ss_employer)
                floor = pr.smi_monthly * C.OWNER_MIN_SMI
                f.low_months = f.low_months + 1 if margin < floor else 0
                firable = [i for i in f.employees if i != f.owner]
                if f.low_months >= C.OWNER_GIVE_UP_MONTHS or f.balance < -6 * max(avg_cost, 1.0):
                    self.close_firm(f)
                elif margin > 2 * pr.smi_monthly and f.balance > 3 * (others + pr.smi_monthly) \
                        and self.rng.random() < 0.5:
                    self.hire(f.account, f.region)
                elif margin < floor and firable and self.rng.random() < 0.5:
                    self.fire(self.persons[firable[int(self.rng.integers(len(firable)))]], "despido")
                owner.gross_salary = round(float(np.clip(0.8 * margin, floor, 4 * pr.smi_monthly)), 2)
                f.revenue_month = f.labor_cost_month = f.vat_due = 0.0
                continue

            k = max(1, round((0.02 if f.national else 0.05) * len(f.employees)))
            firable = list(f.employees)
            if f.balance < -avg_cost or (f.balance < 0 and not f.employees):
                self.close_firm(f)
            elif avg_rev > 1.25 * avg_cost and f.balance > 2 * avg_cost and self.rng.random() < 0.6:
                for _ in range(k):
                    self.hire(f.account, None if f.national else f.region)
            elif (avg_rev < 0.95 * avg_cost or f.balance < avg_cost) and firable \
                    and self.rng.random() < 0.6:
                for _ in range(min(k, len(firable))):
                    i = firable.pop(int(self.rng.integers(len(firable))))
                    self.fire(self.persons[i], "despido")
            f.revenue_month = f.labor_cost_month = f.vat_due = 0.0

    def close_firm(self, f: Firm) -> None:
        for i in list(f.employees):
            self.fire(self.persons[i], "despido_cierre")
        f.alive, f.closed_month = False, self.month
        owner = self.persons[f.owner]
        if owner.firm_owned == f.id:
            owner.firm_owned = None
        self.ledger.event(self.month, "cierre_empresa", f.account, owner.account,
                          {"sector": f.sector, "saldo": round(f.balance, 2)})
        self.pending_entries.append((f.sector, f.region, f.owner_works, f.national))

    def firm_entry(self) -> None:
        """Cada empresa cerrada se repone con probabilidad 0,35 al mes (en su misma comunidad)."""
        pending, self.pending_entries = self.pending_entries, []
        for entry in pending:
            if self.rng.random() > 0.35:
                self.pending_entries.append(entry)
            else:
                self._open_firm(*entry)

    def _open_firm(self, sector: str, region: str, owner_works: bool, national: bool) -> None:
        if owner_works:                 # autónomos y micro: emprende un parado de la comunidad
            self.start_own_business(sector, region)
            return
        rich = [p for p in self.persons if p.balance > 30_000 and p.firm_owned is None
                and p.status != JUBILADO]
        if not rich:
            return
        # la nueva empresa sustituye a la cerrada en su misma comunidad; el dueño, de allí si es posible
        local = [p for p in rich if p.region == region]
        pool = local or rich
        owner = pool[int(self.rng.integers(len(pool)))]
        f = Firm(id=len(self.firms), sector=sector, region=region, owner=owner.id,
                 balance=0.0, wage_level=float(self.rng.lognormal(0, 0.15)), national=national)
        self.firms.append(f)
        self.ledger.register(f)
        owner.firm_owned = f.id
        self.ledger.transfer(self.month, "capital_inicial", owner, f, 15_000.0)
        self.ledger.event(self.month, "apertura_empresa", f.account, owner.account,
                          {"sector": sector})
        self.ledger.db.execute("INSERT INTO firms VALUES (?,?,?,?,?,?,?)",
                               (f.id, f.sector, f.region, f.owner, self.month, 0, int(f.national)))
        self.hire(f.account, None if f.national else f.region)

    def start_own_business(self, sector: str, region: str) -> None:
        """Un parado de la comunidad se hace autónomo: aporta capital y trabaja en su empresa."""
        pool = [p for p in self.persons if p.status == PARADO and p.region == region
                and p.balance > 1_000 and p.firm_owned is None and 22 <= p.age <= 62]
        if not pool:
            self.pending_entries.append((sector, region, True, False))   # se reintenta más tarde
            return
        owner = pool[int(self.rng.integers(len(pool)))]
        f = Firm(id=len(self.firms), sector=sector, region=region, owner=owner.id, balance=0.0,
                 wage_level=float(self.rng.lognormal(0, 0.15)), owner_works=True)
        self.firms.append(f)
        self.ledger.register(f)
        owner.firm_owned = f.id
        self.ledger.transfer(self.month, "capital_inicial", owner, f, min(3_000.0, owner.balance * 0.6))
        self.ledger.event(self.month, "apertura_empresa", f.account, owner.account,
                          {"sector": sector, "autonomo": True})
        self.ledger.db.execute("INSERT INTO firms VALUES (?,?,?,?,?,?,?)",
                               (f.id, f.sector, f.region, f.owner, self.month, 1, 0))
        f.employees.append(owner.id)
        owner.gross_salary = sample_salary(self.rng, owner.education, C.SECTORS[sector][1], f.wage_level,
                                           self.params.smi_monthly, self.price_index, owner.hours_week)
        owner.status, owner.employer, owner.months_unemployed = EMPLEADO, f.account, 0
        self.ledger.event(self.month, "contratacion", owner.account, f.account,
                          {"salario_bruto": owner.gross_salary, "autonomo": True})

    def step(self) -> None:
        self.gov.reset_month()
        if self.month > 0 and self.month % 12 == 0:
            self.annual_update()
        self.demographics()
        self.births()
        self.payroll_and_transfers()
        tables = self._sector_tables()
        self.rents(tables)
        self.consumption(tables)
        self.public_purchases(tables)
        self.firms_step()
        self.firm_entry()
        for p in self.persons:
            if p.status == PARADO:
                p.months_unemployed += 1
