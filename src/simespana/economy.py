"""Motor económico mensual (reglas deterministas + azar con semilla, sin LLM).

Orden de cada mes:
  1. políticas programadas      5. alquileres
  2. actualizaciones anuales     6. consumo de los hogares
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
                    Firm, Government, Person)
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
                 relations: list[tuple[int, int, str]] | None = None, social=None):
        self.persons, self.firms, self.gov = persons, firms, gov
        self.params, self.ledger = params, ledger
        self.rng = np.random.default_rng(seed + 1_000_003)
        self.social = social     # SocialNetwork (con su propio RNG: no altera la economía)
        self.price_index = 1.0
        self.month = 0
        self.initial_population = len(persons)
        self.vacant: list[tuple[int, str, float]] = []    # (casero, comunidad, alquiler) libres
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
            if p.tenure == "alquiler":
                p.rent = self.capped_rent(p.rent * (1 + cpi))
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
        if p.tenure == "alquiler" and p.landlord is not None:
            self.persons[p.landlord].tenants.remove(p.id)
            self.vacant.append((p.landlord, p.region, p.rent))
        for t in p.tenants:                         # los inquilinos pasan al heredero
            self.persons[t].landlord = heir.id
            heir.tenants.append(t)
            self.add_relation(t, heir.id, "inquilino_de")
        if p.firm_owned is not None:
            f = self.firms[p.firm_owned]
            f.owner = heir.id
            if heir.firm_owned is None:
                heir.firm_owned = f.id
            L.event(m, "cambio_propietario", f.account, heir.account, {"motivo": "herencia"})
        p.tenants, p.firm_owned, p.landlord = [], None, None
        p.tenure, p.rent, p.pension = "ninguna", 0.0, 0.0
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

    def capped_rent(self, rent: float) -> float:
        cap = self.params.rent_cap_monthly
        return round(min(rent, cap) if cap is not None else rent, 2)

    def rents(self) -> None:
        pr, m, L = self.params, self.month, self.ledger
        self.evictions_month = 0
        for p in self.persons:
            if p.tenure != "alquiler" or p.landlord is None:
                continue
            ll = self.persons[p.landlord]
            if p.balance >= p.rent:
                ll.rental_income_month += L.transfer(m, "alquiler", p, ll, p.rent)
                p.months_arrears = 0
                if p.rent_arrears > 0:          # devuelve la deuda si le sobra dinero
                    back = L.transfer(m, "alquiler_atrasado", p, ll,
                                      min(p.rent_arrears, max(0.0, p.balance - p.rent)))
                    p.rent_arrears -= back
                    ll.rental_income_month += back
            else:                                # impago: no se paga, se acumula deuda
                p.rent_arrears += p.rent
                p.months_arrears += 1
                if p.months_arrears == 1:
                    L.event(m, "impago_alquiler", p.account, ll.account, {"alquiler": p.rent})
                if p.months_arrears > pr.eviction_months:
                    self.evict(p, ll)
        self.rerent()
        for ll in self.persons:
            if ll.rental_income_month <= 0:
                continue
            other = (ll.gross_salary if ll.status == EMPLEADO else ll.pension) * 12
            taxable = ll.rental_income_month * 12 * (1 - RENT_TAX_REDUCTION)
            tax = (irpf_annual(other + taxable, pr) - irpf_annual(other, pr)) / 12
            L.transfer(m, "irpf_alquiler", ll, self.gov, tax)
            self.gov.add_revenue("irpf", tax)
            ll.income_month += ll.rental_income_month - tax

    def evict(self, p: Person, ll: Person) -> None:
        """Desahucio: el inquilino vuelve con su familia y el casero pierde la deuda."""
        self.ledger.event(self.month, "desahucio", p.account, ll.account,
                          {"deuda": round(p.rent_arrears, 2), "meses": p.months_arrears})
        ll.tenants.remove(p.id)
        self.vacant.append((ll.id, p.region, p.rent))
        p.tenure, p.landlord, p.rent = "cedida", None, 0.0
        p.rent_arrears, p.months_arrears = 0.0, 0
        self.evictions_month += 1

    def rerent(self) -> None:
        """Los pisos libres se alquilan a alguien de la comunidad que pueda pagarlos."""
        still = []
        for ll_id, region, rent in self.vacant:
            ll = self.persons[ll_id]
            if not ll.alive or self.rng.random() > 0.3:
                if ll.alive:
                    still.append((ll_id, region, rent))
                continue
            rent = self.capped_rent(rent)
            pool = [q for q in self.persons if q.alive and q.region == region and q.tenure == "cedida"
                    and q.status == EMPLEADO and 22 <= q.age <= 55 and q.id != ll_id
                    and q.income_month >= 2.5 * rent]
            if not pool:
                still.append((ll_id, region, rent))
                continue
            q = pool[int(self.rng.integers(len(pool)))]
            q.tenure, q.landlord, q.rent = "alquiler", ll_id, rent
            ll.tenants.append(q.id)
            self.add_relation(q.id, ll_id, "inquilino_de")
            self.ledger.event(self.month, "nuevo_alquiler", q.account, ll.account, {"alquiler": rent})
        self.vacant = still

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
            disposable = p.income_month - (p.rent if p.tenure == "alquiler" else 0.0)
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
        self.rents()
        tables = self._sector_tables()
        self.consumption(tables)
        self.public_purchases(tables)
        self.firms_step()
        self.firm_entry()
        for p in self.persons:
            if p.status == PARADO:
                p.months_unemployed += 1
