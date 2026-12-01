"""Agentes del modelo: personas, empresas y el Estado."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

# Situaciones laborales
EMPLEADO, PARADO, JUBILADO, ESTUDIANTE, INACTIVO, FALLECIDO = (
    "empleado", "parado", "jubilado", "estudiante", "inactivo", "fallecido")


@dataclass(slots=True)
class Person:
    id: int
    age: float
    sex: str
    region: str
    education: str
    status: str
    balance: float
    hours_week: int
    shift: str
    interests: list[str]
    consumption_prefs: dict[str, float]
    tenure: str = "propietario"          # propietario | alquiler | cedida
    landlord: int | None = None
    rent: float = 0.0
    employer: str | None = None          # "F12" o "GOV:sanidad"
    gross_salary: float = 0.0            # bruto mensual
    last_salary: float = 0.0
    pension: float = 0.0
    months_unemployed: int = 0
    firm_owned: int | None = None
    tenants: list[int] = field(default_factory=list)
    rent_arrears: float = 0.0            # alquiler impagado acumulado
    months_arrears: int = 0              # meses seguidos sin pagar el alquiler
    shops: dict[str, int] = field(default_factory=dict)   # tienda habitual por sector (id de empresa)
    # acumuladores del mes en curso
    income_month: float = 0.0
    rental_income_month: float = 0.0
    spending_month: float = 0.0

    @property
    def account(self) -> str:
        return f"P{self.id}"

    @property
    def alive(self) -> bool:
        return self.status != FALLECIDO


@dataclass(slots=True)
class Firm:
    id: int
    sector: str
    region: str
    owner: int
    balance: float
    wage_level: float                    # multiplicador salarial propio
    employees: list[int] = field(default_factory=list)
    alive: bool = True
    revenue_month: float = 0.0
    labor_cost_month: float = 0.0
    vat_due: float = 0.0
    revenue_hist: deque = field(default_factory=lambda: deque(maxlen=3))
    cost_hist: deque = field(default_factory=lambda: deque(maxlen=3))
    closed_month: int | None = None
    owner_works: bool = False            # autónomos y microempresas: el dueño trabaja en ella
    national: bool = False               # grandes empresas: plantilla de todas las comunidades
    low_months: int = 0                  # meses seguidos en que el dueño-trabajador gana < ½ SMI

    @property
    def account(self) -> str:
        return f"F{self.id}"


@dataclass
class Government:
    balance: float = 0.0
    initial_debt: float = 0.0
    employees: dict[str, list[int]] = field(default_factory=dict)
    base_headcount: dict[str, int] = field(default_factory=dict)
    revenue_month: dict[str, float] = field(default_factory=dict)
    spending_month: dict[str, float] = field(default_factory=dict)

    account = "GOV"

    def reset_month(self) -> None:
        self.revenue_month = {}
        self.spending_month = {}

    def add_revenue(self, kind: str, amount: float) -> None:
        self.revenue_month[kind] = self.revenue_month.get(kind, 0.0) + amount

    def add_spending(self, kind: str, amount: float) -> None:
        self.spending_month[kind] = self.spending_month.get(kind, 0.0) + amount
