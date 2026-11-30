"""Reconstrucción de lo que cada persona paga al Estado y recibe de él, mes a mes.

Todo sale del ledger de una ejecución:
  - IRPF y cotizaciones de la nómina: detalle de cada transacción `nomina`
    (incluye a los empleados públicos, cuya nómina no genera transferencia de impuestos).
  - IRPF de la pensión: detalle de cada `pension`.
  - IRPF del alquiler: transferencia `irpf_alquiler` del casero al Estado.
  - Impuesto sobre dividendos: lo transfiere la empresa el mismo mes que paga el
    `dividendo`, y se atribuye a quien lo cobra.
  - IVA: va dentro del `consumo`. Se estima con el tipo efectivo del mes
    (IVA recaudado / consumo total), de modo que la suma de todas las personas coincide
    con el IVA recaudado; la cifra individual es aproximada (no distingue el tipo de cada sector).

La recaudación del Estado = suma de lo atribuido a las personas + Impuesto de Sociedades.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

PAGA = ["irpf_trabajo", "irpf_pension", "irpf_alquiler", "cot_trabajador", "cot_empresa",
        "iva", "dividendos"]
RECIBE = ["pension", "desempleo", "imv"]
CAMPOS = PAGA + RECIBE

# tramos de ingresos netos mensuales (€ de la simulación)
TRAMOS = [(0, 1, "Sin ingresos"), (1, 800, "< 800 €"), (800, 1200, "800–1.200 €"),
          (1200, 1800, "1.200–1.800 €"), (1800, 2500, "1.800–2.500 €"),
          (2500, 4000, "2.500–4.000 €"), (4000, float("inf"), "≥ 4.000 €")]


@lru_cache(maxsize=8)
def _load(path: str, _mtime: float) -> dict:
    db = sqlite3.connect(path)
    per: dict[tuple[int, int], dict[str, float]] = defaultdict(lambda: dict.fromkeys(CAMPOS, 0.0))

    def pid(acc: str) -> int:
        return int(acc[1:])

    for m, dst, irpf, sst, sse in db.execute(
            "SELECT month, dst, json_extract(detail,'$.irpf'), json_extract(detail,'$.ss_trabajador'),"
            " json_extract(detail,'$.ss_empresa') FROM transactions WHERE kind='nomina'"):
        r = per[(m, pid(dst))]
        r["irpf_trabajo"] += irpf or 0.0
        r["cot_trabajador"] += sst or 0.0
        r["cot_empresa"] += sse or 0.0
    for m, dst, amount, irpf in db.execute(
            "SELECT month, dst, amount, json_extract(detail,'$.irpf') FROM transactions "
            "WHERE kind='pension'"):
        r = per[(m, pid(dst))]
        r["irpf_pension"] += irpf or 0.0
        r["pension"] += amount + (irpf or 0.0)          # pensión bruta
    for m, src, amount in db.execute(
            "SELECT month, src, amount FROM transactions WHERE kind='irpf_alquiler'"):
        per[(m, pid(src))]["irpf_alquiler"] += amount
    for m, dst, tax in db.execute(
            "SELECT d.month, d.dst, t.amount FROM transactions d JOIN transactions t "
            "ON t.kind='impuesto_dividendos' AND t.src=d.src AND t.month=d.month "
            "WHERE d.kind='dividendo'"):
        per[(m, pid(dst))]["dividendos"] += tax
    for kind, field in (("prestacion_paro", "desempleo"), ("subsidio_paro", "desempleo"),
                        ("ingreso_minimo_vital", "imv")):
        for m, dst, amount in db.execute(
                "SELECT month, dst, amount FROM transactions WHERE kind=?", (kind,)):
            per[(m, pid(dst))][field] += amount

    consumo: dict[int, float] = defaultdict(float)
    cons_pp: list[tuple[int, int, float]] = []
    for m, src, amount in db.execute(
            "SELECT month, src, SUM(amount) FROM transactions WHERE kind='consumo' "
            "GROUP BY month, src"):
        consumo[m] += amount
        cons_pp.append((m, pid(src), amount))
    totals = {m: dict(rows) for m, rows in _group(db.execute(
        "SELECT month, kind, SUM(amount) FROM transactions WHERE kind IN "
        "('iva','impuesto_sociedades','impuesto_dividendos') GROUP BY month, kind"))}
    rate = {m: totals.get(m, {}).get("iva", 0.0) / c if c else 0.0 for m, c in consumo.items()}
    for m, p, amount in cons_pp:
        per[(m, p)]["iva"] += amount * rate.get(m, 0.0)

    meta = dict(db.execute("SELECT key, value FROM meta"))
    db.close()
    by_person: dict[int, dict[int, dict]] = defaultdict(dict)
    for (m, p), r in per.items():
        by_person[p][m] = r
    return {"per": per, "by_person": by_person, "totals": totals, "rate": rate,
            "escala": float(meta.get("poblacion_representada", 0)) / max(1, int(meta.get("personas", 1)))}


def _group(rows):
    g: dict[int, list] = defaultdict(list)
    for m, k, v in rows:
        g[m].append((k, v))
    return g.items()


def load(path: str | Path) -> dict:
    p = Path(path)
    return _load(str(p), p.stat().st_mtime)


def paga(r: dict) -> float:
    return sum(r[k] for k in PAGA)


def recibe(r: dict) -> float:
    return sum(r[k] for k in RECIBE)


def person_series(path: str | Path, pid: int) -> list[dict]:
    """Impuestos y prestaciones de una persona, mes a mes (€ del mes)."""
    d = load(path)
    out = []
    for m, r in sorted(d["by_person"].get(pid, {}).items()):
        out.append({"mes": m, **{k: round(v, 2) for k, v in r.items()},
                    "paga": round(paga(r), 2), "recibe": round(recibe(r), 2)})
    return out


def month_summary(path: str | Path, month: int, incomes: dict[int, float]) -> dict:
    """Recaudación del mes, parte atribuible a las personas y desglose por tramo de ingresos.

    `incomes`: ingreso neto del mes de cada persona viva (person_month.income).
    """
    d = load(path)
    tot = d["totals"].get(month, {})
    rows = {p: d["per"].get((month, p)) for p in incomes}
    zero = dict.fromkeys(CAMPOS, 0.0)
    rows = {p: (r or zero) for p, r in rows.items()}
    irpf = sum(r["irpf_trabajo"] + r["irpf_pension"] + r["irpf_alquiler"] for r in rows.values())
    cot = sum(r["cot_trabajador"] + r["cot_empresa"] for r in rows.values())
    recaudacion = {
        "irpf": irpf, "cotizaciones": cot, "iva": tot.get("iva", 0.0),
        "dividendos": tot.get("impuesto_dividendos", 0.0),
        "sociedades": tot.get("impuesto_sociedades", 0.0),
    }
    recaudacion["total"] = sum(recaudacion.values())
    atribuido = sum(paga(r) for r in rows.values())

    tramos = []
    for lo, hi, name in TRAMOS:
        ps = [p for p, inc in incomes.items() if lo <= inc < hi]
        pag = sum(paga(rows[p]) for p in ps)
        rec = sum(recibe(rows[p]) for p in ps)
        n = len(ps)
        tramos.append({
            "tramo": name, "desde": lo, "hasta": None if hi == float("inf") else hi,
            "personas": n,
            "renta_media": round(sum(incomes[p] for p in ps) / n, 2) if n else 0.0,
            "paga_media": round(pag / n, 2) if n else 0.0,
            "recibe_media": round(rec / n, 2) if n else 0.0,
            "paga_total": round(pag, 2), "recibe_total": round(rec, 2),
            "pct_recaudacion": round(pag / recaudacion["total"], 4) if recaudacion["total"] else 0.0,
        })
    return {
        "mes": month, "escala": d["escala"], "tipo_iva_efectivo": round(d["rate"].get(month, 0.0), 4),
        "recaudacion": {k: round(v, 2) for k, v in recaudacion.items()},
        "atribuido_personas": round(atribuido, 2),
        "tramos": tramos,
        # lo que paga cada persona (ordenado) para situar a alguien en la distribución
        "distribucion": sorted(round(paga(r), 2) for r in rows.values()),
    }
