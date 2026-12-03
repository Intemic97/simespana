"""API HTTP de solo lectura sobre las ejecuciones guardadas (para la interfaz web).

  uv run simespana servir --runs runs          # http://localhost:8000

Todas las rutas reciben `run` = ruta del .db relativa al directorio de ejecuciones.
"""
from __future__ import annotations

import json
import sqlite3
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import escenarios, fiscal
from . import config as C
from .names import firm_name, ministry_name, person_name
from .population import firm_class

WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


def create_app(runs_dir: str | Path = "runs", scenarios_dir: str | Path = "scenarios") -> FastAPI:
    root = Path(runs_dir).resolve()
    app = FastAPI(title="SimEspaña API")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST", "DELETE"],
                       allow_headers=["*"])

    def resolve(run: str) -> Path:
        p = (root / run).resolve()
        if root not in p.parents or p.suffix != ".db" or not p.exists():
            raise HTTPException(404, f"No existe la ejecución {run}")
        return p

    def connect(run: str) -> sqlite3.Connection:
        path = resolve(run)
        _ensure_indexes(str(path), path.stat().st_mtime)
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db

    # ---------------------------------------------------------------- ejecuciones
    @app.get("/api/runs")
    def runs() -> list[dict]:
        out = []
        for p in sorted(root.rglob("*.db")):
            try:
                db = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
                meta = dict(db.execute("SELECT key, value FROM meta"))
                db.close()
            except sqlite3.Error:
                continue
            out.append({"id": str(p.relative_to(root)), "escenario": meta.get("escenario"),
                        "descripcion": meta.get("descripcion"),
                        "semilla": int(meta.get("semilla", 0)),
                        "personas": int(meta.get("personas", 0)),
                        "meses": int(meta.get("meses", 0)),
                        "modificado": p.stat().st_mtime, "bytes": p.stat().st_size})
        out.sort(key=lambda r: (r["id"].count("/"), r["id"]))
        return out

    @app.get("/api/metrics")
    def metrics(run: str) -> list[dict]:
        db = connect(run)
        rows = [json.loads(r[0]) for r in db.execute("SELECT data FROM metrics ORDER BY month")]
        db.close()
        return rows

    @app.get("/api/escala")
    def escala() -> dict:
        """Escala del modelo y estructura real de las empresas (para comparar en la interfaz)."""
        return {"escala": C.SCALE, "poblacion_adulta": C.ADULT_POPULATION,
                "empresas": [{"clase": k, "etiqueta": lab, "empresas": n, "empleo": e}
                             for k, lab, n, e, _, _ in C.FIRM_CLASSES],
                "fuente": "Cifras PYME (Ministerio de Industria), mayo de 2026; INE, 1-ene-2025"}

    @app.get("/api/fiscal")
    def fiscal_month(run: str, mes: int | None = Query(None, ge=0)) -> dict:
        db = connect(run)
        last = db.execute("SELECT MAX(month) FROM person_month").fetchone()[0]
        m = last if mes is None else min(mes, last)
        incomes = dict(db.execute("SELECT id, income FROM person_month WHERE month = ?", (m,)))
        db.close()
        return fiscal.month_summary(resolve(run), m, incomes)

    # ---------------------------------------------------------------------- grafo
    @app.get("/api/graph")
    def graph(run: str, mes: int | None = Query(None, ge=0)) -> dict:
        db = connect(run)
        seed = _seed(db)
        last = db.execute("SELECT MAX(month) FROM person_month").fetchone()[0]
        m = last if mes is None else min(mes, last)

        nodes, edges = [], []
        person_ids = set()
        for r in db.execute(
                "SELECT pm.id, pm.status, pm.employer, pm.balance, pm.income, pm.age, "
                "p.sex, p.region, p.education, p.tenure FROM person_month pm "
                "JOIN persons p ON p.id = pm.id WHERE pm.month = ?", (m,)):
            pid = r["id"]
            person_ids.add(pid)
            nodes.append({"id": f"P{pid}", "tipo": "persona",
                          "nombre": person_name(seed, pid, r["sex"]),
                          "situacion": r["status"], "saldo": r["balance"],
                          "renta": r["income"], "edad": round(r["age"]), "sexo": r["sex"],
                          "region": r["region"], "estudios": r["education"],
                          "vivienda": r["tenure"]})
            if r["employer"]:
                edges.append({"s": f"P{pid}", "t": r["employer"], "tipo": "trabajo"})

        beliefs = _beliefs_at(db, m)
        for n in nodes:
            b = beliefs.get(n["id"])
            if b:
                n["econ"], n["cult"], n["sat"] = b
        owners = _firm_owners(db, m)
        flags = _firm_flags(db)
        for r in db.execute(
                "SELECT f.id, f.sector, f.region, fm.employees, fm.balance, fm.revenue "
                "FROM firm_month fm JOIN firms f ON f.id = fm.id "
                "WHERE fm.month = ? AND fm.alive = 1", (m,)):
            fid = r["id"]
            works, national = flags.get(fid, (False, False))
            nodes.append({"id": f"F{fid}", "tipo": "empresa",
                          "nombre": firm_name(seed, fid, r["sector"]), "sector": r["sector"],
                          "region": r["region"], "empleados": r["employees"],
                          "saldo": r["balance"], "ventas": r["revenue"],
                          "clase": "gran_tenedor" if r["sector"] == "inmobiliaria"
                          else firm_class(r["employees"], works, national), "nacional": national})
            if owners.get(fid) in person_ids:
                edges.append({"s": f"P{owners[fid]}", "t": f"F{fid}", "tipo": "propiedad"})

        node_ids = {n["id"] for n in nodes}
        ministries: dict[str, int] = {}
        for e in edges:
            if e["t"].startswith("GOV:"):
                ministries[e["t"]] = ministries.get(e["t"], 0) + 1
        for key, n in ministries.items():
            nodes.append({"id": key, "tipo": "ministerio",
                          "nombre": ministry_name(key.split(":", 1)[1]), "empleados": n})
            node_ids.add(key)
        edges = [e for e in edges if e["t"] in node_ids]

        followers: dict[str, int] = {}
        following: dict[str, int] = {}
        # contratos de alquiler terminados por desahucio hasta este mes
        evicted = {frozenset((int(r[0][1:]), int(r[1][1:]))): r[2] for r in db.execute(
            "SELECT agent, other, MAX(month) FROM events WHERE kind = 'desahucio' AND month <= ? "
            "GROUP BY agent, other", (m,))}
        # alquiler: contratos vigentes este mes (inquilino → propietario, persona o empresa)
        tenancies = _has_table(db, "tenancies")
        if tenancies:
            for r in db.execute("SELECT tenant, owner FROM tenancies WHERE start_month <= ? "
                                "AND (end_month IS NULL OR end_month > ?)", (m, m)):
                a = f"P{r['tenant']}"
                if a in node_ids and r["owner"] in node_ids and a != r["owner"]:
                    edges.append({"s": a, "t": r["owner"], "tipo": "alquiler"})
        for r in db.execute("SELECT a, b, kind, since_month FROM relations WHERE since_month <= ?", (m,)):
            if r["kind"] == "inquilino_de":
                if tenancies:
                    continue
                end = evicted.get(frozenset((r["a"], r["b"])))
                if end is not None and r["since_month"] <= end:
                    continue
            if r["a"] in person_ids and r["b"] in person_ids and r["a"] != r["b"]:
                kind = {"inquilino_de": "alquiler", "sigue_a": "red_social"}.get(r["kind"], r["kind"])
                a, b = f"P{r['a']}", f"P{r['b']}"
                edges.append({"s": a, "t": b, "tipo": kind})   # red social: s sigue a t
                if kind == "red_social":
                    following[a] = following.get(a, 0) + 1
                    followers[b] = followers.get(b, 0) + 1
        for n in nodes:
            if n["tipo"] == "persona":
                n["seguidores"] = followers.get(n["id"], 0)
                n["siguiendo"] = following.get(n["id"], 0)
        db.close()
        return {"mes": m, "meses": last + 1, "nodes": nodes, "edges": edges}

    # --------------------------------------------------------------------- fichas
    @app.get("/api/person/{pid}")
    def person(pid: int, run: str) -> dict:
        db = connect(run)
        seed = _seed(db)
        prof = db.execute("SELECT * FROM persons WHERE id = ?", (pid,)).fetchone()
        if prof is None:
            raise HTTPException(404, f"No existe la persona {pid}")
        acc = f"P{pid}"
        names = _Namer(db, seed)
        months = [dict(r) for r in db.execute(
            "SELECT month AS mes, status AS situacion, employer AS empleador, balance AS saldo, "
            "income AS ingresos, spending AS gasto, gross_salary AS salario_bruto, age AS edad "
            "FROM person_month WHERE id = ? ORDER BY month", (pid,))]
        cur = months[-1] if months else {}

        rels = []
        for r in db.execute("SELECT a, b, kind, since_month FROM relations "
                            "WHERE (a = ? OR b = ?) AND kind <> 'inquilino_de'", (pid, pid)):
            other = r["b"] if r["a"] == pid else r["a"]
            kind = r["kind"]
            if kind == "sigue_a":   # dirigida: a sigue a b
                kind = "sigue_a" if r["a"] == pid else "seguidor"
            rels.append({"id": f"P{other}", "nombre": names(f"P{other}"), "tipo": kind,
                         "desde": r["since_month"]})
        # alquiler: la dirección sale de los pagos (inquilino → casero)
        landlords, tenants = set(), set()
        for r in db.execute("SELECT DISTINCT src, dst FROM transactions WHERE kind = 'alquiler' "
                            "AND (src = ? OR dst = ?)", (acc, acc)):
            (landlords if r["src"] == acc else tenants).add(r["dst"] if r["src"] == acc
                                                             else r["src"])
        rels += [{"id": a, "nombre": names(a), "tipo": "casero"} for a in sorted(landlords)]
        rels += [{"id": a, "nombre": names(a), "tipo": "inquilino"} for a in sorted(tenants)]
        owned = [f"F{fid}" for fid, o in _firm_owners(db, cur.get("mes", 0)).items() if o == pid]
        rels += [{"id": a, "nombre": names(a), "tipo": "propietario_de"} for a in owned]
        if cur.get("empleador"):
            e = cur["empleador"]
            rels.append({"id": e, "nombre": names(e), "tipo": "trabaja_en"})
            n_cw = db.execute("SELECT COUNT(*) FROM person_month WHERE month = ? AND employer = ?"
                              " AND id <> ?", (cur["mes"], e, pid)).fetchone()[0]
        else:
            n_cw = 0

        events = []
        for r in db.execute("SELECT month, kind, agent, other, detail FROM events "
                            "WHERE agent = ? OR other = ? ORDER BY month", (acc, acc)):
            other = r["other"] if r["agent"] == acc else r["agent"]
            events.append({"mes": r["month"], "tipo": r["kind"], "con": other,
                           "rol": "sujeto" if r["agent"] == acc else "contraparte",
                           "con_nombre": names(other) if other else None,
                           "detalle": json.loads(r["detail"]) if r["detail"] else None})

        flows = []
        for r in db.execute(
                "SELECT kind, src, dst, COUNT(*) n, SUM(amount) total, MIN(month) desde, "
                "MAX(month) hasta FROM transactions WHERE src = ? OR dst = ? "
                "GROUP BY kind, src, dst ORDER BY total DESC", (acc, acc)):
            out_ = r["src"] == acc
            other = r["dst"] if out_ else r["src"]
            flows.append({"tipo": r["kind"], "con": other, "con_nombre": names(other),
                          "sentido": "salida" if out_ else "entrada", "n": r["n"],
                          "total": round(r["total"], 2), "desde": r["desde"],
                          "hasta": r["hasta"]})
        recent = [{"mes": r["month"], "tipo": r["kind"],
                   "sentido": "salida" if r["src"] == acc else "entrada",
                   "con": r["dst"] if r["src"] == acc else r["src"],
                   "importe": r["amount"]} for r in db.execute(
            "SELECT month, kind, src, dst, amount FROM transactions "
            "WHERE (src = ? OR dst = ?) AND kind <> 'consumo' ORDER BY rowid DESC LIMIT 40",
            (acc, acc))]
        for t in recent:
            t["con_nombre"] = names(t["con"])
        try:
            creencias = [{"mes": r[0], "econ": r[1], "cult": r[2], "sat": r[3], "trust": r[4]} for r in db.execute(
                "SELECT month, econ, cult, sat, trust FROM belief_month WHERE id = ? ORDER BY month", (pid,))]
        except sqlite3.OperationalError:          # ejecuciones anteriores a la fase 3
            creencias = []
        db.close()
        impuestos = fiscal.person_series(resolve(run), pid)
        # impuestos retenidos o incluidos en otros pagos, como flujos hacia el Estado
        for campo, tipo in (("irpf_trabajo", "irpf_nomina"), ("cot_trabajador", "cotizacion_trabajador"),
                            ("irpf_pension", "irpf_pension"), ("iva", "iva_estimado"),
                            ("dividendos", "impuesto_dividendos")):
            meses = [r for r in impuestos if r[campo] > 0]
            if meses:
                flows.append({"tipo": tipo, "con": "GOV", "con_nombre": "Estado", "sentido": "salida",
                              "n": len(meses), "total": round(sum(r[campo] for r in meses), 2),
                              "desde": meses[0]["mes"], "hasta": meses[-1]["mes"],
                              "estimado": campo == "iva"})
        flows.sort(key=lambda f: -f["total"])
        return {"id": acc, "nombre": person_name(seed, pid, prof["sex"]), "impuestos": impuestos,
                "creencias": creencias,
                "sexo": prof["sex"], "edad_inicial": prof["age"], "region": prof["region"],
                "estudios": prof["education"], "jornada_horas": prof["hours_week"],
                "turno": prof["shift"], "vivienda": prof["tenure"],
                "intereses": json.loads(prof["interests"]), "actual": cur,
                "serie": months, "relaciones": rels, "companeros": n_cw,
                "eventos": events, "flujos": flows, "recientes": recent}

    @app.get("/api/firm/{fid}")
    def firm(fid: int, run: str) -> dict:
        db = connect(run)
        seed = _seed(db)
        f = db.execute("SELECT * FROM firms WHERE id = ?", (fid,)).fetchone()
        if f is None:
            raise HTTPException(404, f"No existe la empresa {fid}")
        names = _Namer(db, seed)
        serie = [dict(r) for r in db.execute(
            "SELECT month AS mes, employees AS empleados, balance AS saldo, revenue AS ventas, "
            "labor_cost AS coste_laboral, alive AS activa FROM firm_month WHERE id = ? "
            "ORDER BY month", (fid,))]
        last = serie[-1]["mes"] if serie else 0
        owner = _firm_owners(db, last).get(fid, f["owner"])
        staff = [{"id": f"P{r[0]}", "nombre": names(f"P{r[0]}")} for r in db.execute(
            "SELECT id FROM person_month WHERE month = ? AND employer = ? LIMIT 300",
            (last, f"F{fid}"))]
        acc = f"F{fid}"
        events = [{"mes": r["month"], "tipo": r["kind"],
                   "con": r["other"] if r["agent"] == acc else r["agent"],
                   "rol": "sujeto" if r["agent"] == acc else "contraparte"}
                  for r in db.execute("SELECT month, kind, agent, other FROM events "
                                      "WHERE agent = ? OR other = ? ORDER BY month DESC "
                                      "LIMIT 80", (acc, acc))]
        for e in events:
            e["con_nombre"] = names(e["con"]) if e["con"] else None
        # impuestos que ingresa la empresa, mes a mes
        tax: dict[int, dict[str, float]] = {}
        def row(m: int) -> dict[str, float]:
            return tax.setdefault(m, dict.fromkeys(
                ("sociedades", "cot_empresa", "iva", "irpf_retenido", "cot_trabajador", "dividendos"), 0.0))
        for m, kind, amount in db.execute(
                "SELECT month, kind, SUM(amount) FROM transactions WHERE src = ? AND kind IN "
                "('iva','impuesto_sociedades','impuesto_dividendos') GROUP BY month, kind", (acc,)):
            row(m)[{"iva": "iva", "impuesto_sociedades": "sociedades",
                    "impuesto_dividendos": "dividendos"}[kind]] += amount
        for m, irpf, sst, sse in db.execute(
                "SELECT month, SUM(json_extract(detail,'$.irpf')), SUM(json_extract(detail,'$.ss_trabajador')),"
                " SUM(json_extract(detail,'$.ss_empresa')) FROM transactions WHERE src = ? AND kind = 'nomina' "
                "GROUP BY month", (acc,)):
            r = row(m)
            r["irpf_retenido"] += irpf or 0.0
            r["cot_trabajador"] += sst or 0.0
            r["cot_empresa"] += sse or 0.0
        impuestos = [{"mes": m, **{k: round(v, 2) for k, v in r.items()}} for m, r in sorted(tax.items())]
        db.close()
        works, national = _firm_flags(sqlite3.connect(resolve(run))).get(fid, (False, False))
        n_emp = serie[-1]["empleados"] if serie else 0
        housing = f["sector"] == "inmobiliaria"
        return {"id": acc, "nombre": firm_name(seed, fid, f["sector"]), "sector": f["sector"],
                "clase": "gran_tenedor" if housing else firm_class(n_emp, works, national),
                "nacional": national, "duenio_trabaja": works,
                "viviendas": _firm_dwellings(resolve(run), acc) if housing else None,
                "impuestos": impuestos,
                "region": f["region"], "creada_mes": f["created_month"],
                "propietario": {"id": f"P{owner}", "nombre": names(f"P{owner}")},
                "serie": serie, "plantilla": staff, "eventos": events}

    @app.get("/api/ministry/{key}")
    def ministry(key: str, run: str) -> dict:
        db = connect(run)
        seed = _seed(db)
        acc = f"GOV:{key}"
        names = _Namer(db, seed)
        serie = [{"mes": r[0], "empleados": r[1]} for r in db.execute(
            "SELECT month, COUNT(*) FROM person_month WHERE employer = ? GROUP BY month "
            "ORDER BY month", (acc,))]
        last = serie[-1]["mes"] if serie else 0
        staff = [{"id": f"P{r[0]}", "nombre": names(f"P{r[0]}")} for r in db.execute(
            "SELECT id FROM person_month WHERE month = ? AND employer = ? LIMIT 300",
            (last, acc))]
        db.close()
        return {"id": acc, "nombre": ministry_name(key), "serie": serie, "plantilla": staff}

    escenarios.register(app, root, scenarios_dir)

    if WEB_DIST.exists():
        app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
    return app


# ------------------------------------------------------------------------ utilidades
@lru_cache(maxsize=64)
def _ensure_indexes(path: str, _mtime: float) -> None:
    """Las ejecuciones antiguas no tienen índice por mes: se crea una vez."""
    db = sqlite3.connect(path)
    db.execute("CREATE INDEX IF NOT EXISTS ix_pm_month ON person_month(month)")
    db.execute("CREATE INDEX IF NOT EXISTS ix_fm_month ON firm_month(month)")
    db.commit()
    db.close()


def _beliefs_at(db: sqlite3.Connection, month: int) -> dict[str, tuple[float, float, float]]:
    try:
        return {f"P{r[0]}": (r[1], r[2], r[3]) for r in db.execute(
            "SELECT id, econ, cult, sat FROM belief_month WHERE month = ?", (month,))}
    except sqlite3.OperationalError:              # ejecuciones anteriores a la fase 3
        return {}


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _firm_dwellings(path, acc: str) -> dict:
    """Pisos de un gran tenedor: cuántos tiene al principio y cuántos alquila al final."""
    db = sqlite3.connect(path)
    total = db.execute("SELECT COUNT(*) FROM dwellings WHERE owner = ?", (acc,)).fetchone()[0]
    rented = db.execute("SELECT COUNT(*) FROM tenancies WHERE owner = ? AND end_month IS NULL",
                        (acc,)).fetchone()[0]
    withdrawn = db.execute("SELECT COUNT(*) FROM events WHERE agent = ? AND kind = 'piso_retirado'",
                           (acc,)).fetchone()[0]
    back = db.execute("SELECT COUNT(*) FROM events WHERE agent = ? AND kind = 'piso_vuelve_al_mercado'",
                      (acc,)).fetchone()[0]
    db.close()
    return {"total": total, "alquiladas": rented, "retiradas": withdrawn - back}


def _firm_flags(db: sqlite3.Connection) -> dict[int, tuple[bool, bool]]:
    """(el dueño trabaja en ella, nacional) de cada empresa; ejecuciones antiguas: (False, False)."""
    try:
        return {r[0]: (bool(r[1]), bool(r[2])) for r in db.execute("SELECT id, owner_works, national FROM firms")}
    except sqlite3.OperationalError:
        return {}


def _seed(db: sqlite3.Connection) -> int:
    r = db.execute("SELECT value FROM meta WHERE key = 'semilla'").fetchone()
    return int(r[0]) if r else 0


def _firm_owners(db: sqlite3.Connection, month: int) -> dict[int, int]:
    """Propietario de cada empresa en `month` (el inicial, actualizado por herencias)."""
    owners = {r[0]: r[1] for r in db.execute("SELECT id, owner FROM firms")}
    for r in db.execute("SELECT agent, other FROM events WHERE kind = 'cambio_propietario' "
                        "AND month <= ? ORDER BY month, rowid", (month,)):
        owners[int(r[0][1:])] = int(r[1][1:])
    return owners


class _Namer:
    """Nombre legible de cualquier cuenta del ledger (P…, F…, GOV…)."""

    def __init__(self, db: sqlite3.Connection, seed: int):
        self.db, self.seed = db, seed
        self.sex: dict[int, str] | None = None
        self.sector: dict[int, str] | None = None

    def __call__(self, acc: str | None) -> str | None:
        if not acc:
            return None
        if acc == "GOV":
            return "Estado"
        if acc.startswith("GOV:"):
            return ministry_name(acc[4:])
        if acc.startswith("P"):
            if self.sex is None:
                self.sex = dict(self.db.execute("SELECT id, sex FROM persons"))
            pid = int(acc[1:])
            return person_name(self.seed, pid, self.sex.get(pid, "mujer"))
        if acc.startswith("F"):
            if self.sector is None:
                self.sector = dict(self.db.execute("SELECT id, sector FROM firms"))
            fid = int(acc[1:])
            return firm_name(self.seed, fid, self.sector.get(fid, ""))
        return acc
