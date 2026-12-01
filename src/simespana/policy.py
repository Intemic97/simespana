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
  imv                      nuevo
  edad_jubilacion          nueva
  ipc                      nuevo  (inflación anual)
  tope_alquiler            maximo_mensual (€/mes; null = sin tope)
  plazo_desahucio          meses (de impago antes del desahucio)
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
         "imv", "edad_jubilacion", "ipc", "tope_alquiler", "plazo_desahucio",
         "irpf_tramo", "iva_tipo"}


def validate(a: dict) -> None:
    t = a.get("tipo")
    if t not in VALID:
        raise ValueError(f"Tipo de acción desconocido: {t!r}. Válidos: {sorted(VALID)}")
    if t == "presupuesto_ministerio" and a.get("ministerio") not in MINISTRIES:
        raise ValueError(f"Ministerio desconocido: {a.get('ministerio')!r}. "
                         f"Válidos: {list(MINISTRIES)}")
    if t == "irpf_tramo" and a.get("tramo") not in range(6):
        raise ValueError(f"Tramo de IRPF no válido: {a.get('tramo')!r} (0–5)")
    if t == "iva_tipo" and a.get("tipo_iva") not in VAT_GROUPS:
        raise ValueError(f"Tipo de IVA no válido: {a.get('tipo_iva')!r}. Válidos: {list(VAT_GROUPS)}")
    if t == "iva" and a.get("sector", "*") != "*" and a["sector"] not in SECTORS:
        raise ValueError(f"Sector desconocido: {a['sector']!r}. Válidos: {list(SECTORS)}")


def apply(action: dict, economy) -> None:
    """Aplica una acción sobre los parámetros (y, si hace falta, sobre los agentes)."""
    pr, t = economy.params, action["tipo"]
    if t == "irpf_tipos":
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
    elif t == "imv":
        pr.imv_monthly = action["nuevo"]
    elif t == "edad_jubilacion":
        pr.retirement_age = action["nueva"]
    elif t == "ipc":
        pr.cpi_annual = action["nuevo"]
    elif t == "tope_alquiler":
        cap = action.get("maximo_mensual")
        pr.rent_cap_monthly = None if cap is None else float(cap)
        if cap is not None:
            for p in economy.persons:
                if p.tenure == "alquiler" and p.rent > cap:
                    p.rent = round(float(cap), 2)
    elif t == "plazo_desahucio":
        pr.eviction_months = int(action["meses"])
    economy.ledger.event(economy.month, "politica", "GOV", None, action)
