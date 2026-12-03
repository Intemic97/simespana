"""Calibración aproximada de España (≈2024-2025).

IMPORTANTE: son valores orientativos redondeados a partir de órdenes de magnitud
públicos (INE, AEAT, Seguridad Social). Antes de sacar conclusiones hay que
revisarlos y sustituirlos por series oficiales.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

# Población adulta (18+) que representa la muestra en conjunto.
# Escala: cada agente representa a SCALE personas reales. El modelo solo simula adultos
# (≈ 40,5 millones de los 49,1 millones de habitantes a 1-ene-2025, INE).
SCALE = 10_000
ADULT_POPULATION = 40_500_000
DEFAULT_PERSONS = round(ADULT_POPULATION / SCALE)      # 4.050 agentes

# Comunidades autónomas: (peso poblacional, multiplicador del alquiler)
REGIONS: dict[str, tuple[float, float]] = {
    "Andalucía": (0.180, 0.80),
    "Cataluña": (0.165, 1.35),
    "Madrid": (0.145, 1.45),
    "C. Valenciana": (0.110, 0.95),
    "Galicia": (0.056, 0.70),
    "Castilla y León": (0.050, 0.65),
    "Canarias": (0.047, 0.95),
    "País Vasco": (0.046, 1.20),
    "Castilla-La Mancha": (0.043, 0.60),
    "Murcia": (0.032, 0.70),
    "Aragón": (0.028, 0.75),
    "Baleares": (0.025, 1.40),
    "Extremadura": (0.022, 0.55),
    "Asturias": (0.021, 0.70),
    "Navarra": (0.014, 0.90),
    "Cantabria": (0.012, 0.80),
    "La Rioja": (0.007, 0.70),
    "Ceuta y Melilla": (0.003, 0.75),
}

# Pirámide de adultos: (edad_min, edad_max, peso)
AGE_BINS = [
    (18, 24, 0.09), (25, 34, 0.13), (35, 44, 0.16), (45, 54, 0.18),
    (55, 64, 0.16), (65, 74, 0.13), (75, 90, 0.15),
]

# Nivel educativo: (peso, multiplicador salarial)
EDUCATION = {"basica": (0.35, 0.80), "media": (0.23, 1.00), "superior": (0.42, 1.35)}

# Sectores privados: (peso en el empleo privado, multiplicador salarial, tipo de IVA)
SECTORS: dict[str, tuple[float, float, float]] = {
    "alimentacion": (0.12, 0.85, 0.07),
    "comercio": (0.18, 0.85, 0.21),
    "hosteleria": (0.14, 0.75, 0.10),
    "transporte": (0.10, 1.00, 0.10),
    "servicios": (0.26, 1.15, 0.21),
    "industria": (0.13, 1.15, 0.21),
    "construccion": (0.07, 1.00, 0.21),
}

# Cesta de consumo de los hogares (sin vivienda, que va aparte)
CONSUMPTION_SHARES = {
    "alimentacion": 0.24, "comercio": 0.20, "hosteleria": 0.16,
    "transporte": 0.14, "servicios": 0.18, "industria": 0.08,
}

# Ministerios: (peso en el empleo público, compras €/adulto/mes, sector proveedor)
# Tipos de IVA: cada sector pertenece al grupo de su tipo inicial
VAT_GROUPS: dict[str, list[str]] = {
    "general": [s for s, v in SECTORS.items() if v[2] >= 0.2],
    "reducido": [s for s, v in SECTORS.items() if 0.08 <= v[2] < 0.2],
    "alimentacion": [s for s, v in SECTORS.items() if v[2] < 0.08],
}

MINISTRIES: dict[str, tuple[float, float, str]] = {
    "sanidad": (0.28, 55.0, "industria"),
    "educacion": (0.30, 20.0, "servicios"),
    "defensa": (0.08, 25.0, "industria"),
    "interior": (0.14, 10.0, "servicios"),
    "infraestructuras": (0.05, 45.0, "construccion"),
    "otros": (0.15, 40.0, "servicios"),
}

PUBLIC_EMPLOYMENT_SHARE = 0.16      # de los ocupados
UNEMPLOYMENT_RATE = 0.115
YOUTH_UNEMPLOYMENT_RATE = 0.26
# Tasa de paro por comunidad (aprox. EPA, final de 2024). Escala el paro inicial de cada región;
# como las empresas se reparten según los ocupados, la diferencia regional persiste.
REGION_UNEMPLOYMENT = {
    "Andalucía": 0.158, "Cataluña": 0.086, "Madrid": 0.089, "C. Valenciana": 0.114,
    "Galicia": 0.089, "Castilla y León": 0.089, "Canarias": 0.139, "País Vasco": 0.065,
    "Castilla-La Mancha": 0.116, "Murcia": 0.109, "Aragón": 0.072, "Baleares": 0.077,
    "Extremadura": 0.150, "Asturias": 0.096, "Navarra": 0.080, "Cantabria": 0.074,
    "La Rioja": 0.086, "Ceuta y Melilla": 0.230,
}
SHOP_SWITCH = 0.05                  # prob. mensual de cambiar de tienda habitual en un sector
LOCAL_CONSUMPTION = 0.7             # parte del gasto que va a empresas de la propia comunidad
REMOTE_WORK_SHARE = 0.08            # ocupados en una empresa de otra comunidad
LOCAL_HIRING = 0.9                  # prob. de que una vacante se cubra con un parado local
RENTER_SHARE = 0.19
LANDLORD_SHARE = 0.06               # adultos con viviendas en alquiler
BASE_RENT = 750.0                   # €/mes, antes del multiplicador regional

# --- Mercado de alquiler: pequeños propietarios (personas) y grandes tenedores (empresas) ---
# Coeficientes aproximados, pendientes de calibrar. Claves: "persona" | "empresa".
BIG_HOLDER_SHARE = 0.08             # pisos en alquiler de grandes tenedores (4–10 % según la fuente)
BIG_HOLDER_FLATS = 12               # pisos por gran tenedor en el modelo (≈ 120.000 reales a escala)
# los grandes tenedores se concentran en las grandes ciudades (peso relativo por comunidad)
BIG_HOLDER_CONCENTRATION = {"Madrid": 2.5, "Cataluña": 2.5, "C. Valenciana": 1.2, "Andalucía": 1.0,
                            "Baleares": 1.5, "País Vasco": 1.0, "Canarias": 0.8}
BIG_HOLDER_OTHER = 0.3              # peso del resto de comunidades
HOUSING_COST_SHARE = {"persona": 0.20, "empresa": 0.15}   # gastos fijos / alquiler de mercado
# alternativa a alquilar (vender, temporada, turístico…), en fracción del alquiler de mercado sin
# tope: si alquilar rinde menos, el propietario retira el piso cuando queda libre o vence el contrato
ALT_RETURN = {"persona": 0.60, "empresa": 0.72}
WITHDRAW_PROB = {"persona": 0.25, "empresa": 0.60}    # prob. de retirarlo en cada decisión
RETURN_PROB = 0.04                  # prob. mensual de que un piso retirado vuelva si ya compensa
CONTRACT_YEARS = {"persona": 5, "empresa": 7}         # duración mínima legal (LAU)
DEFAULT_RISK = 0.04                 # prob. anual de impago grave (coste esperado ∝ plazo de desahucio)
SMALL_OWNER_TOLERANCE = 3           # meses que un pequeño propietario espera además del plazo legal
RERENT_PROB = 0.3                   # prob. mensual de encontrar inquilino para un piso libre
MEDIAN_GROSS_ANNUAL_SALARY = 25_000.0   # a tiempo completo; se prorratea por jornada
MEDIAN_INITIAL_BALANCE = 6_000.0
# Empresas por tamaño (Cifras PYME, Ministerio de Industria, mayo de 2026; datos de la
# Seguridad Social). (clave, etiqueta, nº de empresas, empleo, trabajadores mín., máx.).
# El empleo incluye al autónomo como un trabajador más de su empresa.
FIRM_CLASSES = [
    ("autonomo", "Autónomo sin asalariados", 1_614_181, 1_614_181, 1, 1),
    ("micro", "Microempresa (1–9 asalariados)", 1_143_130, 3_510_065, 2, 10),
    ("pequena", "Pequeña (10–49)", 181_605, 3_615_966, 10, 49),
    ("mediana", "Mediana (50–249)", 30_288, 3_055_470, 50, 249),
    ("grande", "Grande (250 o más)", 6_456, 7_667_451, 250, 100_000),
]
OWNER_MIN_SMI = 0.5          # el autónomo cierra si gana menos de ½ SMI…
OWNER_GIVE_UP_MONTHS = 9     # …durante 9 meses seguidos
NATIONAL_SALES_FROM = 50     # las empresas con 50+ empleados venden en toda España
MIN_LARGE_FIRMS = 2          # a escala real serían 0,6: se usan 2 para no depender de una sola
# Sector más probable según el tamaño (los autónomos y micro, en comercio, hostelería y servicios)
SECTOR_BY_CLASS = {
    "autonomo": {"comercio": .25, "servicios": .35, "construccion": .15, "hosteleria": .12,
                 "transporte": .08, "alimentacion": .03, "industria": .02},
    "micro": {"comercio": .25, "hosteleria": .20, "servicios": .30, "construccion": .12,
              "alimentacion": .06, "industria": .04, "transporte": .03},
    "grande": {"industria": .30, "comercio": .30, "servicios": .25, "transporte": .15},
}

INTERESTS = [
    "fútbol", "música", "viajes", "cocina", "tecnología", "política", "cine",
    "videojuegos", "moda", "naturaleza", "lectura", "religión", "motor",
    "fitness", "redes sociales", "economía", "toros", "arte",
]
SHIFTS = ["mañana", "tarde", "partido", "noche", "rotativo"]


@dataclass
class Params:
    """Parámetros de política. Los escenarios los modifican durante la simulación."""

    # IRPF (escala estatal + autonómica media): (límite superior anual, tipo)
    irpf_brackets: list[tuple[float, float]] = field(default_factory=lambda: [
        (12_450, 0.19), (20_200, 0.24), (35_200, 0.30),
        (60_000, 0.37), (300_000, 0.45), (float("inf"), 0.47),
    ])
    irpf_personal_minimum: float = 5_550.0
    irpf_work_expenses: float = 2_000.0
    ss_employee: float = 0.0647
    ss_employer: float = 0.31
    ss_max_base_monthly: float = 4_909.5
    corporate_tax: float = 0.25
    dividend_tax: float = 0.21
    vat_rates: dict[str, float] = field(
        default_factory=lambda: {s: v[2] for s, v in SECTORS.items()})
    smi_monthly: float = 16_576.0 / 12           # SMI 2025 anual / 12
    cpi_annual: float = 0.025
    pension_revaluation: float | None = None     # None => se revaloriza con el IPC
    public_wage_growth: float | None = None      # None => crece con el IPC
    min_pension_monthly: float = 750.0
    max_pension_monthly: float = 3_267.0 * 14 / 12
    pension_replacement: float = 0.65
    unemployment_replacement: float = 0.65
    unemployment_cap_monthly: float = 1_225.0
    unemployment_months: int = 24
    subsidy_monthly: float = 480.0
    subsidy_months: int = 30
    imv_monthly: float = 658.0                   # Ingreso Mínimo Vital (aprox. 1 adulto)
    imv_wealth_threshold: float = 2_000.0
    retirement_age: int = 67
    # vivienda
    rent_cap_monthly: float | None = None        # tope de alquiler (€/mes); None = sin tope
    rent_cap_large_monthly: float | None = None  # tope solo para grandes tenedores
    eviction_months: int = 12                    # meses de impago antes del desahucio
    ministry_budget: dict[str, float] = field(
        default_factory=lambda: {m: 1.0 for m in MINISTRIES})

    def copy(self) -> "Params":
        return copy.deepcopy(self)
