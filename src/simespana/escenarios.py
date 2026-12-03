"""Escenarios desde la interfaz: catálogo de palancas, edición, simulación en segundo plano
y comparación de agregados con la base.

Las ejecuciones de cada escenario van a runs/escenarios/<id>/sim_s<semilla>.db. Una ejecución
está «desactualizada» si sus acciones o su tamaño no coinciden con el escenario guardado.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from . import config as C
from . import policy, report, simulation
from .names import person_name
from .population import generate
from .social import SocialNetwork

REF_SEED = 42      # semilla con la que se eligen los emisores de la difusión por redes

# --------------------------------------------------------------------------- palancas
# Cada palanca produce una acción {"mes", "tipo", campo: valor·escala, **extra}.
_P = C.Params()


def _eur(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".")


def _bracket_label(i: int) -> str:
    lo = 0 if i == 0 else _P.irpf_brackets[i - 1][0]
    hi = _P.irpf_brackets[i][0]
    if i == 0:
        return f"hasta {_eur(hi)} €"
    if hi == float("inf"):
        return f"más de {_eur(lo)} €"
    return f"{_eur(lo)}–{_eur(hi)} €"

LEVERS: list[dict] = [
    # impuestos
    *[{"key": f"irpf_{i}", "grupo": "Impuestos", "etiqueta": f"IRPF · {_bracket_label(i)}",
       "ayuda": "Tipo marginal de este tramo (escala estatal + autonómica media).", "unidad": "%",
       "tipo": "irpf_tramo", "campo": "nuevo", "escala": 0.01, "extra": {"tramo": i},
       "defecto": round(rate * 100, 2), "min": 0, "max": 70, "paso": 0.5}
      for i, (_, rate) in enumerate(_P.irpf_brackets)],
    *[{"key": f"iva_{g}", "grupo": "Impuestos", "etiqueta": etiqueta, "ayuda": ayuda, "unidad": "%",
       "tipo": "iva_tipo", "campo": "nuevo", "escala": 0.01, "extra": {"tipo_iva": g},
       "defecto": round(_P.vat_rates[C.VAT_GROUPS[g][0]] * 100, 2), "min": 0, "max": 30, "paso": 0.5}
      for g, etiqueta, ayuda in [
          ("general", "IVA general", "Comercio, servicios, industria y construcción."),
          ("reducido", "IVA reducido", "Hostelería y transporte."),
          ("alimentacion", "IVA de la alimentación", "Tipo medio de la cesta de alimentación.")]],
    {"key": "sociedades", "grupo": "Impuestos", "etiqueta": "Impuesto de Sociedades", "unidad": "%",
     "tipo": "sociedades", "campo": "nuevo", "escala": 0.01, "defecto": _P.corporate_tax * 100,
     "min": 0, "max": 50, "paso": 0.5},
    {"key": "cot_empresa", "grupo": "Impuestos", "etiqueta": "Cotización a cargo de la empresa", "unidad": "%",
     "tipo": "cotizacion_empresa", "campo": "nuevo", "escala": 0.01, "defecto": _P.ss_employer * 100,
     "min": 15, "max": 45, "paso": 0.5},
    {"key": "cot_trabajador", "grupo": "Impuestos", "etiqueta": "Cotización del trabajador", "unidad": "%",
     "tipo": "cotizacion_trabajador", "campo": "nuevo", "escala": 0.01, "defecto": _P.ss_employee * 100,
     "min": 0, "max": 15, "paso": 0.25},
    # gasto
    *[{"key": f"presupuesto_{m}", "grupo": "Gasto público", "etiqueta": etiqueta,
       "ayuda": "Plantilla y compras del ministerio, sobre el presupuesto actual.", "unidad": "%",
       "tipo": "presupuesto_ministerio", "campo": "cambio_pct", "extra": {"ministerio": m},
       "defecto": 0, "min": -50, "max": 50, "paso": 1}
      for m, etiqueta in [("sanidad", "Sanidad"), ("educacion", "Educación"), ("defensa", "Defensa"),
                          ("interior", "Interior y seguridad"), ("infraestructuras", "Infraestructuras"),
                          ("otros", "Otras administraciones")]],
    # rentas
    {"key": "smi", "grupo": "Rentas y salarios", "etiqueta": "Salario mínimo (SMI)",
     "ayuda": "Bruto mensual en 12 pagas, a jornada completa.", "unidad": "€/mes", "tipo": "smi",
     "campo": "nuevo_mensual", "defecto": round(_P.smi_monthly), "min": 800, "max": 2500, "paso": 10},
    {"key": "smi_pct", "grupo": "Rentas y salarios", "etiqueta": "Salario mínimo · subida",
     "ayuda": "Subida sobre el SMI vigente en ese momento.", "unidad": "%", "tipo": "smi",
     "campo": "cambio_pct", "defecto": 0, "min": -20, "max": 50, "paso": 1},
    {"key": "salarios_publicos", "grupo": "Rentas y salarios", "etiqueta": "Subida de salarios públicos",
     "ayuda": "Subida anual. Por defecto, con el IPC.", "unidad": "%/año", "tipo": "salarios_publicos",
     "campo": "pct", "defecto": _P.cpi_annual * 100, "min": -5, "max": 10, "paso": 0.1},
    # pensiones y prestaciones
    {"key": "pensiones_recorte", "grupo": "Pensiones y prestaciones", "etiqueta": "Pensiones en curso · cambio inmediato",
     "ayuda": "Sube o recorta de una vez todas las pensiones que ya se cobran. Nadie baja de la pensión mínima.",
     "unidad": "%", "tipo": "pensiones_recorte", "campo": "cambio_pct", "defecto": 0, "min": -50, "max": 30, "paso": 1},
    {"key": "pensiones", "grupo": "Pensiones y prestaciones", "etiqueta": "Revalorización de pensiones",
     "ayuda": "Subida anual (meses 12, 24 y 36). Por defecto, con el IPC; por debajo pierden poder adquisitivo.",
     "unidad": "%/año", "tipo": "pensiones_revalorizacion",
     "campo": "pct", "defecto": _P.cpi_annual * 100, "min": -5, "max": 10, "paso": 0.1},
    {"key": "pension_sustitucion", "grupo": "Pensiones y prestaciones", "etiqueta": "Pensiones nuevas · tasa de sustitución",
     "ayuda": "Pensión inicial de quien se jubila, en % de su último salario bruto.", "unidad": "%",
     "tipo": "pension_sustitucion", "campo": "nuevo", "escala": 0.01, "defecto": _P.pension_replacement * 100,
     "min": 20, "max": 100, "paso": 1},
    {"key": "pension_minima", "grupo": "Pensiones y prestaciones", "etiqueta": "Pensión mínima", "unidad": "€/mes",
     "ayuda": "Si sube, se suben las pensiones en curso que queden por debajo.",
     "tipo": "pension_minima", "campo": "nuevo_mensual", "defecto": _P.min_pension_monthly, "min": 0, "max": 2000, "paso": 10},
    {"key": "pension_maxima", "grupo": "Pensiones y prestaciones", "etiqueta": "Pensión máxima", "unidad": "€/mes",
     "ayuda": "Tope de las pensiones nuevas (las que ya se cobran no se tocan).",
     "tipo": "pension_maxima", "campo": "nuevo_mensual", "defecto": round(_P.max_pension_monthly), "min": 1000, "max": 8000, "paso": 50},
    {"key": "jubilacion", "grupo": "Pensiones y prestaciones", "etiqueta": "Edad de jubilación", "unidad": "años",
     "tipo": "edad_jubilacion", "campo": "nueva", "defecto": _P.retirement_age, "min": 60, "max": 72, "paso": 1},
    {"key": "paro_sustitucion", "grupo": "Pensiones y prestaciones", "etiqueta": "Prestación por desempleo · cuantía",
     "ayuda": "En % del último salario bruto (con el tope de abajo).", "unidad": "%", "tipo": "paro_sustitucion",
     "campo": "nuevo", "escala": 0.01, "defecto": _P.unemployment_replacement * 100, "min": 0, "max": 100, "paso": 1},
    {"key": "paro_tope", "grupo": "Pensiones y prestaciones", "etiqueta": "Prestación por desempleo · tope", "unidad": "€/mes",
     "tipo": "paro_tope", "campo": "nuevo_mensual", "defecto": _P.unemployment_cap_monthly, "min": 0, "max": 3000, "paso": 25},
    {"key": "paro_duracion", "grupo": "Pensiones y prestaciones", "etiqueta": "Prestación por desempleo · duración",
     "ayuda": "Meses de prestación contributiva; después viene el subsidio.", "unidad": "meses",
     "tipo": "paro_duracion", "campo": "meses", "defecto": _P.unemployment_months, "min": 0, "max": 48, "paso": 1},
    {"key": "subsidio", "grupo": "Pensiones y prestaciones", "etiqueta": "Subsidio por desempleo · cuantía", "unidad": "€/mes",
     "ayuda": "En euros de hoy (se actualiza con el IPC).", "tipo": "subsidio", "campo": "nuevo_mensual",
     "defecto": _P.subsidy_monthly, "min": 0, "max": 1500, "paso": 10},
    {"key": "subsidio_duracion", "grupo": "Pensiones y prestaciones", "etiqueta": "Subsidio por desempleo · duración",
     "ayuda": "Meses de subsidio tras agotar la prestación.", "unidad": "meses", "tipo": "subsidio_duracion",
     "campo": "meses", "defecto": _P.subsidy_months, "min": 0, "max": 60, "paso": 1},
    {"key": "imv", "grupo": "Pensiones y prestaciones", "etiqueta": "Ingreso mínimo vital", "unidad": "€/mes",
     "ayuda": "Para mayores de 23 sin ingresos y con menos de 2.000 € ahorrados.",
     "tipo": "imv", "campo": "nuevo", "defecto": _P.imv_monthly, "min": 0, "max": 1500, "paso": 10},
    # vivienda
    {"key": "tope_alquiler", "grupo": "Vivienda", "etiqueta": "Precio máximo del alquiler · todos",
     "ayuda": "Tope en €/mes para los alquileres vigentes y los nuevos, de cualquier propietario. "
              "Si alquilar deja de compensar, los propietarios retiran pisos al quedar libres o al "
              "vencer el contrato. Vacío = sin tope.", "unidad": "€/mes",
     "tipo": "tope_alquiler", "campo": "maximo_mensual", "defecto": None, "nullable": True,
     "min": 200, "max": 3000, "paso": 25},
    {"key": "tope_alquiler_grandes", "grupo": "Vivienda", "etiqueta": "Precio máximo del alquiler · grandes tenedores",
     "ayuda": "Tope solo para las empresas con muchos pisos (≈ 8 % del alquiler), como en la Ley de "
              "Vivienda. Los pequeños propietarios no se ven afectados. Vacío = sin tope.", "unidad": "€/mes",
     "tipo": "tope_alquiler_grandes", "campo": "maximo_mensual", "defecto": None, "nullable": True,
     "min": 200, "max": 3000, "paso": 25},
    {"key": "desahucio", "grupo": "Vivienda", "etiqueta": "Tiempo de desocupación",
     "ayuda": "Meses que un inquilino puede estar sin pagar antes de ser desahuciado.", "unidad": "meses",
     "tipo": "plazo_desahucio", "campo": "meses", "defecto": _P.eviction_months, "min": 1, "max": 48, "paso": 1},
    # contexto
    {"key": "ipc", "grupo": "Contexto", "etiqueta": "Inflación (IPC)", "unidad": "%/año", "tipo": "ipc",
     "campo": "nuevo", "escala": 0.01, "defecto": _P.cpi_annual * 100, "min": -2, "max": 15, "paso": 0.1},
]

# --------------------------------------------------------------------------- indicadores
KPIS: list[dict] = [
    {"key": "tasa_paro", "etiqueta": "Paro", "fmt": "pct"},
    {"key": "pib_real_anualizado_mm", "etiqueta": "PIB real", "fmt": "mm"},
    {"key": "consumo_hogares_mm", "etiqueta": "Consumo de los hogares", "fmt": "mm"},
    {"key": "deficit_pct_pib", "etiqueta": "Déficit (% PIB)", "fmt": "pct"},
    {"key": "deuda_pct_pib", "etiqueta": "Deuda (% PIB)", "fmt": "pct0"},
    {"key": "deuda_mm", "etiqueta": "Deuda pública", "fmt": "mm"},
    {"key": "ingresos_publicos_mm", "etiqueta": "Recaudación", "fmt": "mm"},
    {"key": "gasto_publico_mm", "etiqueta": "Gasto público", "fmt": "mm"},
    {"key": "riesgo_pobreza", "etiqueta": "Riesgo de pobreza", "fmt": "pct"},
    {"key": "gini_renta", "etiqueta": "Gini de renta", "fmt": "dec3"},
    {"key": "gini_riqueza", "etiqueta": "Gini de riqueza", "fmt": "dec3"},
    {"key": "renta_mediana_mensual", "etiqueta": "Renta neta mediana", "fmt": "eur"},
    {"key": "saldo_mediano", "etiqueta": "Saldo bancario mediano", "fmt": "eur"},
    {"key": "pct_saldo_negativo", "etiqueta": "Personas en números rojos", "fmt": "pct"},
    {"key": "empresas_activas", "etiqueta": "Empresas activas", "fmt": "int"},
    {"key": "empleo_publico", "etiqueta": "Empleados públicos", "fmt": "int"},
    {"key": "alquiler_medio", "etiqueta": "Alquiler medio", "fmt": "eur"},
    {"key": "hogares_impago", "etiqueta": "Inquilinos en impago", "fmt": "int"},
    {"key": "desahucios_mes", "etiqueta": "Desahucios al mes", "fmt": "dec1"},
    {"key": "pisos_alquilados", "etiqueta": "Pisos alquilados", "fmt": "int"},
    {"key": "pisos_retirados", "etiqueta": "Pisos retirados del alquiler", "fmt": "int"},
    {"key": "pisos_retirados_pequenos", "etiqueta": "· de pequeños propietarios", "fmt": "int"},
    {"key": "pisos_retirados_grandes", "etiqueta": "· de grandes tenedores", "fmt": "int"},
    {"key": "contratos_no_renovados_mes", "etiqueta": "Contratos no renovados al mes", "fmt": "dec1"},
    {"key": "renta_neta_piso_pequenos", "etiqueta": "Rendimiento neto por piso · pequeños", "fmt": "eur"},
    {"key": "renta_neta_piso_grandes", "etiqueta": "Rendimiento neto por piso · grandes", "fmt": "eur"},
    {"key": "jovenes_sin_emancipar", "etiqueta": "Jóvenes (25–39) sin emancipar", "fmt": "pct"},
    {"key": "ideologia_cis_media", "etiqueta": "Autoubicación media (1–10)", "fmt": "dec2"},
    {"key": "ideologia_econ_media", "etiqueta": "Eje económico medio", "fmt": "dec2"},
    {"key": "ideologia_cult_media", "etiqueta": "Eje cultural medio", "fmt": "dec2"},
    {"key": "ideologia_dispersion", "etiqueta": "Polarización (dispersión)", "fmt": "dec2"},
    {"key": "ideologia_extremos", "etiqueta": "Extremos (1–2 o 9–10)", "fmt": "pct"},
    {"key": "satisfaccion_gobierno", "etiqueta": "Satisfacción con el gobierno", "fmt": "pct"},
    {"key": "confianza_institucional", "etiqueta": "Confianza institucional", "fmt": "pct"},
]


def _kpi_value(m: dict, key: str) -> float:
    if key == "deuda_mm":
        return m.get("deuda_pct_pib", 0.0) * m.get("pib_anualizado_mm", 0.0)
    return float(m.get(key, 0.0))


# --------------------------------------------------------------------------- emisores
_people_cache: dict[tuple[int, int], list[dict]] = {}


def _fold(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def social_accounts(seed: int = REF_SEED, n: int = C.DEFAULT_PERSONS) -> list[dict]:
    """Cuentas de la red social de la población inicial, ordenadas por seguidores.

    Es la misma población (y red) con la que arranca cualquier simulación con esa semilla,
    así que los ids sirven para la acción «difusion_redes». Se genera una vez (≈ 1 s).
    """
    key = (seed, n)
    if key not in _people_cache:
        persons, _, _, relations, _ = generate(n, seed, C.Params())
        social = SocialNetwork(persons, [(a, b) for a, b, k in relations if k == "amistad"], seed)
        out = []
        for rank, i in enumerate(simulation.follower_rank(social)):
            p = persons[i]
            name = person_name(seed, i, p.sex)
            out.append({"id": i, "nombre": name, "seguidores": social.followers.get(i, 0), "rango": rank,
                        "edad": int(p.age), "region": p.region, "intereses": p.interests, "_q": _fold(name)})
        _people_cache[key] = out
    return _people_cache[key]


# --------------------------------------------------------------------------- utilidades
def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:60] or "escenario"


def _norm_actions(acts) -> str:
    if isinstance(acts, str):
        acts = json.loads(acts)
    return json.dumps(sorted(acts, key=lambda a: json.dumps(a, sort_keys=True)), sort_keys=True)


class ScenarioIn(BaseModel):
    id: str | None = None
    nombre: str
    descripcion: str = ""
    acciones: list[dict] = []


class DeleteRunsIn(BaseModel):
    runs: list[str]


class SimulationIn(BaseModel):
    escenario: str
    semillas: int = 3
    personas: int = C.DEFAULT_PERSONS
    meses: int = 48
    con_base: bool = True


@dataclass
class Job:
    id: str
    escenario: str
    tareas: list[tuple[str, list[int]]]          # (id de escenario, semillas)
    personas: int
    meses: int
    estado: str = "en_cola"                      # en_cola | ejecutando | terminado | error
    error: str | None = None
    inicio: float | None = None
    fin: float | None = None
    total: int = 0
    paths: list[Path] = field(default_factory=list)


# --------------------------------------------------------------------------- registro
def register(app: FastAPI, runs_root: Path, scenarios_dir: Path) -> None:
    runs_root = Path(runs_root).resolve()
    scenarios_dir = Path(scenarios_dir).resolve()
    out_root = runs_root / "escenarios"
    jobs: dict[str, Job] = {}
    lock = threading.Lock()
    queue: list[str] = []

    def scen_path(sid: str) -> Path:
        p = (scenarios_dir / f"{sid}.json").resolve()
        if p.parent != scenarios_dir or not re.fullmatch(r"[a-z0-9_]+", sid):
            raise HTTPException(400, "Identificador de escenario no válido")
        return p

    def load(sid: str) -> dict:
        p = scen_path(sid)
        if not p.exists():
            raise HTTPException(404, f"No existe el escenario {sid}")
        sc = policy.Scenario.load(p)
        return {"id": sid, "nombre": sc.nombre, "descripcion": sc.descripcion, "acciones": sc.acciones}

    def runs_of(sid: str) -> list[dict]:
        """Ejecuciones guardadas de un escenario, con su semilla y si están al día."""
        d = out_root / sid
        if not d.exists():
            return []
        try:
            cur = _norm_actions(load(sid)["acciones"])
        except HTTPException:
            cur = None
        busy = {p for j in jobs.values() if j.estado in ("en_cola", "ejecutando") for p in j.paths}
        out = []
        for p in sorted(d.glob("sim_s*.db")):
            if p in busy:
                continue
            try:
                db = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
                meta = dict(db.execute("SELECT key, value FROM meta"))
                n = db.execute("SELECT COUNT(*) FROM metrics").fetchone()[0]
                db.close()
            except sqlite3.Error:
                continue
            if n < int(meta.get("meses", 0)):
                continue                          # incompleta
            out.append({"path": p, "run": str(p.relative_to(runs_root)), "semilla": int(meta["semilla"]),
                        "personas": int(meta["personas"]), "meses": int(meta["meses"]),
                        "al_dia": cur is not None and _norm_actions(meta.get("acciones", "[]")) == cur
                        and meta.get("version_modelo") == simulation.MODEL_VERSION})
        return out

    # --- catálogo y escenarios ------------------------------------------------------
    @app.get("/api/levers")
    def levers() -> dict:
        return {"palancas": LEVERS, "kpis": KPIS}

    @app.get("/api/social/accounts")
    def accounts(q: str = "", limit: int = 20) -> dict:
        """Buscador de emisores para la difusión por redes (por nombre; vacío = los más seguidos)."""
        words = _fold(q).split()
        rows = [r for r in social_accounts() if all(w in r["_q"] for w in words)]
        return {"semilla": REF_SEED, "total": len(social_accounts()),
                "cuentas": [{k: v for k, v in r.items() if k != "_q"} for r in rows[:max(1, min(limit, 100))]]}

    @app.get("/api/scenarios")
    def scenarios() -> list[dict]:
        out = []
        for p in sorted(scenarios_dir.glob("*.json")):
            try:
                s = load(p.stem)
            except Exception:                     # JSON roto o inválido: se omite
                continue
            rs = runs_of(p.stem)
            ok = [r for r in rs if r["al_dia"]]
            s["simulaciones"] = {"semillas": sorted(r["semilla"] for r in ok), "desactualizadas": len(rs) - len(ok),
                                 "personas": ok[0]["personas"] if ok else None,
                                 "runs": sorted((r["run"] for r in ok), key=lambda x: x)}
            s["protegido"] = p.stem == "base"
            out.append(s)
        out.sort(key=lambda s: (s["id"] != "base", s["nombre"].lower()))
        return out

    @app.post("/api/scenarios")
    def save(sc: ScenarioIn) -> dict:
        sid = sc.id or slugify(sc.nombre)
        if sid == "base":
            raise HTTPException(400, "El escenario base no se puede modificar; duplícalo.")
        for a in sc.acciones:
            if not isinstance(a.get("mes"), int) or a["mes"] < 0:
                raise HTTPException(400, f"Mes no válido en la acción {a}")
            try:
                policy.validate(a)
            except ValueError as e:
                raise HTTPException(400, str(e)) from e
        acts = sorted(sc.acciones, key=lambda a: a["mes"])
        p = scen_path(sid)
        p.write_text(json.dumps({"nombre": sc.nombre.strip() or sid, "descripcion": sc.descripcion,
                                 "acciones": acts}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return load(sid)

    @app.delete("/api/scenarios/{sid}")
    def delete(sid: str) -> dict:
        if sid == "base":
            raise HTTPException(400, "El escenario base no se puede borrar.")
        p = scen_path(sid)
        if not p.exists():
            raise HTTPException(404, f"No existe el escenario {sid}")
        p.unlink()
        return {"ok": True}

    # --- simulaciones en segundo plano ---------------------------------------------
    def progress(j: Job) -> float:
        if j.estado == "terminado":
            return 1.0
        done = 0
        for p in j.paths:
            if p.exists():
                try:
                    db = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
                    done += db.execute("SELECT COUNT(*) FROM metrics").fetchone()[0]
                    db.close()
                except sqlite3.Error:
                    pass
        return min(1.0, done / max(1, j.total))

    def job_view(j: Job) -> dict:
        return {"id": j.id, "escenario": j.escenario, "estado": j.estado, "error": j.error,
                "progreso": round(progress(j), 3), "inicio": j.inicio, "fin": j.fin,
                "tareas": [{"escenario": s, "semillas": len(seeds)} for s, seeds in j.tareas]}

    def worker() -> None:
        while True:
            with lock:
                jid = queue[0] if queue else None
            if jid is None:
                time.sleep(0.3)
                continue
            j = jobs[jid]
            j.estado, j.inicio = "ejecutando", time.time()
            try:
                for sid, seeds in j.tareas:
                    sc = policy.Scenario.load(scen_path(sid))
                    simulation.run_many(sc, seeds, out_root / sid / "sim.db", j.personas, j.meses,
                                        verbose=False)
                j.estado = "terminado"
            except Exception as e:                # se informa en la interfaz
                j.estado, j.error = "error", f"{type(e).__name__}: {e}"
            j.fin = time.time()
            with lock:
                queue.pop(0)

    threading.Thread(target=worker, daemon=True, name="simulaciones").start()

    @app.post("/api/simulations")
    def simulate(req: SimulationIn) -> dict:
        load(req.escenario)
        if not 1 <= req.semillas <= 50 or not 200 <= req.personas <= 20000 or not 1 <= req.meses <= 120:
            raise HTTPException(400, "Parámetros fuera de rango")
        seeds = list(range(42, 42 + req.semillas))

        def missing(sid: str) -> list[int]:
            ok = {r["semilla"] for r in runs_of(sid)
                  if r["al_dia"] and r["personas"] == req.personas and r["meses"] == req.meses}
            return [s for s in seeds if s not in ok]

        tareas = []
        if req.con_base and req.escenario != "base" and missing("base"):
            tareas.append(("base", missing("base")))
        tareas.append((req.escenario, seeds))
        for sid, _ in tareas:                     # se descartan ejecuciones antiguas de otro tamaño
            for r in runs_of(sid):
                if not r["al_dia"] or r["personas"] != req.personas or r["meses"] != req.meses:
                    r["path"].unlink(missing_ok=True)
        j = Job(id=uuid.uuid4().hex[:8], escenario=req.escenario, tareas=tareas,
                personas=req.personas, meses=req.meses)
        j.paths = [simulation.seed_path(out_root / sid / "sim.db", s) for sid, ss in tareas for s in ss]
        j.total = len(j.paths) * req.meses
        with lock:
            jobs[j.id] = j
            queue.append(j.id)
        return job_view(j)

    @app.post("/api/runs/delete")
    def delete_runs(req: DeleteRunsIn) -> dict:
        """Borra ejecuciones (.db) dentro del directorio de ejecuciones. No toca las que se están simulando."""
        busy = {p for j in jobs.values() if j.estado in ("en_cola", "ejecutando") for p in j.paths}
        deleted, freed = [], 0
        for run in req.runs:
            p = (runs_root / run).resolve()
            if runs_root not in p.parents or p.suffix != ".db":
                raise HTTPException(400, f"Ruta no válida: {run}")
            if p in busy:
                raise HTTPException(409, f"{run} se está simulando ahora mismo")
            if p.exists():
                freed += p.stat().st_size
                p.unlink()
                Path(str(p) + "-journal").unlink(missing_ok=True)
                deleted.append(run)
        for d in sorted({(runs_root / r).resolve().parent for r in deleted}, reverse=True):
            while d != runs_root and d.is_dir() and not any(d.iterdir()):   # carpetas vacías
                d.rmdir()
                d = d.parent
        return {"borradas": deleted, "bytes_liberados": freed}

    @app.get("/api/simulations")
    def simulations() -> list[dict]:
        return [job_view(j) for j in sorted(jobs.values(), key=lambda j: j.inicio or 1e18, reverse=True)]

    # --- comparación de agregados ---------------------------------------------------
    @app.get("/api/compare")
    def compare(escenario: str, base: str = "base") -> dict:
        def group(sid: str) -> dict:
            rs = [r for r in runs_of(sid) if r["al_dia"]]
            if not rs:
                raise HTTPException(404, f"«{sid}» no tiene simulaciones al día")
            rs.sort(key=lambda r: r["semilla"])
            runs = [report.load_run(r["path"]) for r in rs]
            n = min(len(r["metrics"]) for r in runs)
            return {"semillas": [r["semilla"] for r in rs], "n": n, "runs": runs}

        gb, ge = group(base), group(escenario)
        n = min(gb["n"], ge["n"])
        for g in (gb, ge):
            g["series"] = {k["key"]: np.array([[_kpi_value(m, k["key"]) for m in r["metrics"][:n]]
                                               for r in g["runs"]]) for k in KPIS}
        out = []
        for k in KPIS:
            key = k["key"]
            vals = {}
            for name, g in (("base", gb), ("escenario", ge)):
                m, h = report.mean_ci(g["series"][key][:, -report.TAIL_MONTHS:].mean(axis=1))
                vals[name] = {"media": float(m), "ic": None if np.isnan(h) else float(h)}
            dm, dh, nn, paired = report.diff_ci(ge, gb, key, tail=True)
            sm, sh, _, _ = report.diff_ci(ge, gb, key, tail=False)
            dm, dh = float(dm), float(dh)
            out.append({**k, **vals,
                        "diferencia": {"media": dm, "ic": None if np.isnan(dh) else dh,
                                       "significativa": bool(not np.isnan(dh) and abs(dm) > dh),
                                       "relativa": dm / vals["base"]["media"] if vals["base"]["media"] else None},
                        "serie": {"media": [round(float(x), 6) for x in sm],
                                  "ic": [None if np.isnan(x) else round(float(x), 6) for x in sh]}})
        common = sorted(set(gb["semillas"]) & set(ge["semillas"]))
        return {"base": {"id": base, "nombre": load(base)["nombre"], "semillas": gb["semillas"]},
                "escenario": {"id": escenario, "nombre": load(escenario)["nombre"], "semillas": ge["semillas"]},
                "emparejado": bool(common), "semillas_comunes": len(common), "meses": n,
                "cola_meses": report.TAIL_MONTHS, "kpis": out}
