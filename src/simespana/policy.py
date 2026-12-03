"""Escenarios de política: lista de acciones programadas por mes.

Formato JSON:
{
  "nombre": "Subida de IRPF",
  "descripcion": "...",
  "acciones": [
    {"mes": 12, "tipo": "irpf_tipos", "delta_puntos": 2},
    {"mes": 12, "tipo": "presupuesto_ministerio", "ministerio": "sanidad", "cambio_pct": -10}
  ]
}

Tipos de acción admitidos:
  irpf_tramo               tramo (0–5), nuevo  (tipo de ese tramo, p. ej. 0.30)
  irpf_tipos               delta_puntos, [desde_tramo]  (0 = primer tramo)
  iva_tipo                 tipo_iva (general | reducido | alimentacion), nuevo
  iva                      sector ("*" = todos), nuevo | delta_puntos
  sociedades               nuevo
  cotizacion_empresa       nuevo
  cotizacion_trabajador    nuevo
  smi                      nuevo_mensual | cambio_pct
  pensiones_revalorizacion pct  (null = con el IPC)
  salarios_publicos        pct  (null = con el IPC)
  presupuesto_ministerio   ministerio, cambio_pct  (sobre el presupuesto actual)
  pensiones_recorte        cambio_pct  (sobre las pensiones en curso, de una vez; respeta la
                           pensión mínima: quien cobra la mínima no baja de ella)
  pension_sustitucion      nuevo  (pensión nueva = último salario × tasa; 0.65 por defecto)
  pension_minima           nuevo_mensual  (sube las pensiones en curso que queden por debajo)
  pension_maxima           nuevo_mensual  (solo para las pensiones nuevas)
  paro_sustitucion         nuevo  (prestación = último salario × tasa; 0.65)
  paro_tope                nuevo_mensual  (tope de la prestación contributiva)
  paro_duracion            meses  (de prestación contributiva)
  subsidio                 nuevo_mensual  (en euros del mes 0; se actualiza con el IPC)
  subsidio_duracion        meses  (de subsidio, tras agotar la prestación)
  imv                      nuevo
  edad_jubilacion          nueva
  ipc                      nuevo  (inflación anual)
  tope_alquiler            maximo_mensual (€/mes; null = sin tope) — todos los propietarios
  tope_alquiler_grandes    maximo_mensual (€/mes; null = sin tope) — solo grandes tenedores
  plazo_desahucio          meses (de impago antes del desahucio)
  difusion_redes           personas (ids de los emisores), econ, cult (−1…+1, el mensaje),
                           [intensidad] (1 = normal), [duracion_meses] (null = hasta el final),
                           [semilla_ref, rangos]: con otra semilla, los emisores son quienes
                           ocupan esos puestos en el ranking de seguidores (ver beliefs.py)
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .config import MINISTRIES, SECTORS, VAT_GROUPS


@dataclass
class Scenario:
    nombre: str = "Base"
    descripcion: str = "Sin cambios de política."
    acciones: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path | None) -> "Scenario":
        if not path:
            return cls()
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        sc = cls(data.get("nombre", Path(path).stem), data.get("descripcion", ""),
                 data.get("acciones", []))
        for a in sc.acciones:
            validate(a)
        return sc

    def actions_for(self, month: int) -> list[dict]:
        return [a for a in self.acciones if int(a.get("mes", 0)) == month]


VALID = {"irpf_tipos", "iva", "sociedades", "cotizacion_empresa", "cotizacion_trabajador",
         "smi", "pensiones_revalorizacion", "salarios_publicos", "presupuesto_ministerio",
         "imv", "edad_jubilacion", "ipc", "tope_alquiler", "tope_alquiler_grandes", "plazo_desahucio",
         "irpf_tramo", "iva_tipo", "difusion_redes",
         "pensiones_recorte", "pension_sustitucion", "pension_minima", "pension_maxima",
         "paro_sustitucion", "paro_tope", "paro_duracion", "subsidio", "subsidio_duracion"}


# campos obligatorios y rango admitido de las acciones de pensiones y prestaciones
RANGES: dict[str, dict[str, tuple[float, float]]] = {
    "pensiones_recorte": {"cambio_pct": (-90, 100)},
    "pension_sustitucion": {"nuevo": (0, 1.5)},
    "pension_minima": {"nuevo_mensual": (0, 5000)},
    "pension_maxima": {"nuevo_mensual": (0, 20000)},
    "paro_sustitucion": {"nuevo": (0, 1.5)},
    "paro_tope": {"nuevo_mensual": (0, 10000)},
    "paro_duracion": {"meses": (0, 120)},
    "subsidio": {"nuevo_mensual": (0, 5000)},
    "subsidio_duracion": {"meses": (0, 240)},
}


def validate(a: dict) -> None:
    t = a.get("tipo")
    if t not in VALID:
        raise ValueError(f"Tipo de acción desconocido: {t!r}. Válidos: {sorted(VALID)}")
    for k, (lo, hi) in RANGES.get(t, {}).items():
        v = a.get(k)
        if not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise ValueError(f"{t}: «{k}» debe ser un número entre {lo} y {hi} (recibido {v!r})")
    if t == "presupuesto_ministerio" and a.get("ministerio") not in MINISTRIES:
        raise ValueError(f"Ministerio desconocido: {a.get('ministerio')!r}. "
                         f"Válidos: {list(MINISTRIES)}")
    if t == "irpf_tramo" and a.get("tramo") not in range(6):
        raise ValueError(f"Tramo de IRPF no válido: {a.get('tramo')!r} (0–5)")
    if t == "iva_tipo" and a.get("tipo_iva") not in VAT_GROUPS:
        raise ValueError(f"Tipo de IVA no válido: {a.get('tipo_iva')!r}. Válidos: {list(VAT_GROUPS)}")
    if t == "iva" and a.get("sector", "*") != "*" and a["sector"] not in SECTORS:
        raise ValueError(f"Sector desconocido: {a['sector']!r}. Válidos: {list(SECTORS)}")
    if t == "difusion_redes":
        ps = a.get("personas")
        if not isinstance(ps, list) or not ps or not all(isinstance(i, int) and i >= 0 for i in ps):
            raise ValueError("La difusión por redes necesita al menos una persona emisora (ids)")
        for k in ("econ", "cult"):
            if not isinstance(a.get(k), (int, float)) or not -1 <= a[k] <= 1:
                raise ValueError(f"Difusión por redes: {k} debe estar entre −1 y 1")
        if not 0 < float(a.get("intensidad", 1)) <= 20:
            raise ValueError("Difusión por redes: la intensidad debe estar entre 0 y 20")
        if a.get("duracion_meses") is not None and int(a["duracion_meses"]) < 1:
            raise ValueError("Difusión por redes: la duración debe ser de al menos 1 mes")
        if a.get("rangos") is not None and len(a["rangos"]) != len(ps):
            raise ValueError("Difusión por redes: «rangos» debe tener un puesto por persona")


def apply(action: dict, economy, beliefs=None) -> None:
    """Aplica una acción sobre los parámetros (y, si hace falta, sobre los agentes).

    La difusión por redes no toca la economía: se la pasa al modelo de creencias.
    """
    pr, t = economy.params, action["tipo"]
    if t == "difusion_redes":
        if beliefs is None:
            raise ValueError("La difusión por redes necesita el modelo de creencias")
        followers = economy.social.followers if economy.social else {}
        for i in beliefs.add_campaign(action, economy.month):
            economy.ledger.event(economy.month, "difusion_redes", f"P{i}", None, {
                "econ": action["econ"], "cult": action["cult"],
                "intensidad": action.get("intensidad", 1), "duracion_meses": action.get("duracion_meses"),
                "seguidores": followers.get(i, 0)})
    elif t == "irpf_tipos":
        d, start = action["delta_puntos"] / 100, int(action.get("desde_tramo", 0))
        pr.irpf_brackets = [(u, max(0.0, r + d) if i >= start else r)
                            for i, (u, r) in enumerate(pr.irpf_brackets)]
    elif t == "irpf_tramo":
        i, rate = int(action["tramo"]), float(action["nuevo"])
        pr.irpf_brackets = [(u, rate if k == i else r) for k, (u, r) in enumerate(pr.irpf_brackets)]
    elif t == "iva_tipo":
        for s in VAT_GROUPS[action["tipo_iva"]]:
            pr.vat_rates[s] = float(action["nuevo"])
    elif t == "iva":
        sectors = list(SECTORS) if action.get("sector", "*") == "*" else [action["sector"]]
        for s in sectors:
            pr.vat_rates[s] = (action["nuevo"] if "nuevo" in action
                               else max(0.0, pr.vat_rates[s] + action["delta_puntos"] / 100))
    elif t == "sociedades":
        pr.corporate_tax = action["nuevo"]
    elif t == "cotizacion_empresa":
        pr.ss_employer = action["nuevo"]
    elif t == "cotizacion_trabajador":
        pr.ss_employee = action["nuevo"]
    elif t == "smi":
        pr.smi_monthly = (action["nuevo_mensual"] if "nuevo_mensual" in action
                          else pr.smi_monthly * (1 + action["cambio_pct"] / 100))
        for p in economy.persons:   # nadie cobra por debajo del nuevo SMI
            floor = pr.smi_monthly * min(p.hours_week, 40) / 40
            if p.status == "empleado" and p.gross_salary < floor:
                p.gross_salary = round(floor, 2)
    elif t == "pensiones_revalorizacion":
        pr.pension_revaluation = None if action.get("pct") is None else action["pct"] / 100
    elif t == "salarios_publicos":
        pr.public_wage_growth = None if action.get("pct") is None else action["pct"] / 100
    elif t == "presupuesto_ministerio":
        m = action["ministerio"]
        pr.ministry_budget[m] = max(0.0, pr.ministry_budget[m] * (1 + action["cambio_pct"] / 100))
        economy.set_ministry_headcount(m)
    elif t == "pensiones_recorte":
        f = 1 + action["cambio_pct"] / 100
        for p in economy.persons:
            if p.status == "jubilado" and p.alive:
                floor = min(p.pension, pr.min_pension_monthly)   # la mínima no se perfora
                p.pension = round(max(p.pension * f, floor), 2)
    elif t == "pension_sustitucion":
        pr.pension_replacement = float(action["nuevo"])
    elif t == "pension_minima":
        pr.min_pension_monthly = float(action["nuevo_mensual"])
        for p in economy.persons:
            if p.status == "jubilado" and p.alive and p.pension < pr.min_pension_monthly:
                p.pension = round(pr.min_pension_monthly, 2)
    elif t == "pension_maxima":
        pr.max_pension_monthly = float(action["nuevo_mensual"])
    elif t == "paro_sustitucion":
        pr.unemployment_replacement = float(action["nuevo"])
    elif t == "paro_tope":
        pr.unemployment_cap_monthly = float(action["nuevo_mensual"])
    elif t == "paro_duracion":
        pr.unemployment_months = int(action["meses"])
    elif t == "subsidio":
        pr.subsidy_monthly = float(action["nuevo_mensual"])
    elif t == "subsidio_duracion":
        pr.subsidy_months = int(action["meses"])
    elif t == "imv":
        pr.imv_monthly = action["nuevo"]
    elif t == "edad_jubilacion":
        pr.retirement_age = action["nueva"]
    elif t == "ipc":
        pr.cpi_annual = action["nuevo"]
    elif t in ("tope_alquiler", "tope_alquiler_grandes"):
        cap = action.get("maximo_mensual")
        cap = None if cap is None else float(cap)
        if t == "tope_alquiler":
            pr.rent_cap_monthly = cap
        else:
            pr.rent_cap_large_monthly = cap
        for d in economy.dwellings:      # también los contratos vigentes
            if d.state == "alquilada":
                d.rent = economy.capped_rent(d, d.rent)
    elif t == "plazo_desahucio":
        pr.eviction_months = int(action["meses"])
    economy.ledger.event(economy.month, "politica", "GOV", None, action)
