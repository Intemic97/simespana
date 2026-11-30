"""Informes: comparativa de escenarios (HTML) e historial de una persona."""
from __future__ import annotations

import html
import json
import sqlite3
from pathlib import Path

import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .names import person_name

PANELS = [
    ("pib_real_anualizado_mm", "PIB real anualizado (mm €)", None),
    ("tasa_paro", "Tasa de paro", ".1%"),
    ("deficit_pct_pib", "Déficit público (% PIB, mensual)", ".1%"),
    ("deuda_pct_pib", "Deuda pública (% PIB)", ".0%"),
    ("gini_riqueza", "Gini de riqueza (saldo bancario)", ".3f"),
    ("riesgo_pobreza", "Riesgo de pobreza (<60 % renta mediana)", ".1%"),
    ("saldo_mediano", "Saldo bancario mediano (€)", None),
    ("renta_mediana_mensual", "Renta neta mediana mensual (€)", None),
    ("ingresos_publicos_mm", "Ingresos públicos anualizados (mm €)", None),
    ("empleo_publico", "Empleados públicos (agentes)", None),
    ("empresas_activas", "Empresas activas", None),
    ("pct_saldo_negativo", "Personas en números rojos", ".1%"),
]
COLORS = ["#2563eb", "#dc2626", "#16a34a", "#9333ea", "#ea580c", "#0891b2"]
FILLS = ["rgba(37,99,235,.15)", "rgba(220,38,38,.15)", "rgba(22,163,74,.15)",
         "rgba(147,51,234,.15)", "rgba(234,88,12,.15)", "rgba(8,145,178,.15)"]
TAIL_MONTHS = 12   # la tabla resume la media de los últimos 12 meses de cada semilla

# t de Student bilateral al 95 % por grados de libertad (sin depender de scipy)
_T95 = [12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228,
        2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086,
        2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042]


def t95(df: int) -> float:
    if df < 1:
        return float("nan")
    return _T95[df - 1] if df <= len(_T95) else 1.96


def mean_ci(samples: np.ndarray, axis: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Media y semiamplitud del IC 95 % de la media a lo largo de `axis` (NaN si n < 2)."""
    n = samples.shape[axis]
    mean = samples.mean(axis=axis)
    if n < 2:
        return mean, np.full_like(mean, np.nan, dtype=float)
    half = t95(n - 1) * samples.std(axis=axis, ddof=1) / np.sqrt(n)
    return mean, half


def load_run(path: str | Path) -> dict:
    db = sqlite3.connect(path)
    meta = dict(db.execute("SELECT key, value FROM meta"))
    metrics = [json.loads(r[0]) for r in db.execute("SELECT data FROM metrics ORDER BY month")]
    db.close()
    return {"path": str(path), "meta": meta, "metrics": metrics}


def group_runs(paths: list[str | Path]) -> list[dict]:
    """Agrupa las ejecuciones por escenario (en orden de aparición); cada grupo = sus semillas.

    Devuelve por grupo: nombre, descripción, semillas y, por indicador, una matriz
    semillas × meses.
    """
    groups: dict[str, list[dict]] = {}
    for p in paths:
        r = load_run(p)
        groups.setdefault(r["meta"].get("escenario", Path(p).stem), []).append(r)
    n_months = min(len(r["metrics"]) for rs in groups.values() for r in rs)
    out = []
    for name, rs in groups.items():
        rs.sort(key=lambda r: int(r["meta"].get("semilla", 0)))
        out.append({
            "nombre": name,
            "descripcion": rs[0]["meta"].get("descripcion", ""),
            "semillas": [int(r["meta"].get("semilla", 0)) for r in rs],
            "meta": rs[0]["meta"],
            "meses": [m["mes"] for m in rs[0]["metrics"][:n_months]],
            "series": {key: np.array([[m[key] for m in r["metrics"][:n_months]] for r in rs],
                                     dtype=float) for key, _, _ in PANELS},
        })
    return out


def diff_samples(g: dict, base: dict, key: str) -> tuple[np.ndarray, bool]:
    """Diferencias escenario − base. Emparejadas por semilla si comparten semillas.

    Devuelve (matriz de diferencias por semilla × meses, emparejado). Si no hay semillas
    comunes, devuelve None y False (se usa la comparación no emparejada).
    """
    common = sorted(set(g["semillas"]) & set(base["semillas"]))
    if not common:
        return None, False
    gi = [g["semillas"].index(s) for s in common]
    bi = [base["semillas"].index(s) for s in common]
    return g["series"][key][gi] - base["series"][key][bi], True


def diff_ci(g: dict, base: dict, key: str, tail: bool) -> tuple:
    """Media e IC 95 % de la diferencia con la base (por mes, o en la media de la cola)."""
    pick = (lambda a: a[:, -TAIL_MONTHS:].mean(axis=1)) if tail else (lambda a: a)
    d, paired = diff_samples(g, base, key)
    if paired:
        m, h = mean_ci(pick(d))
        return m, h, len(d), True
    # no emparejado (Welch con gl conservadores)
    a, b = pick(g["series"][key]), pick(base["series"][key])
    na, nb = len(a), len(b)
    m = a.mean(axis=0) - b.mean(axis=0)
    if min(na, nb) < 2:
        return m, np.full_like(m, np.nan, dtype=float), min(na, nb), False
    se = np.sqrt(a.var(axis=0, ddof=1) / na + b.var(axis=0, ddof=1) / nb)
    return m, t95(min(na, nb) - 1) * se, min(na, nb), False


def _fmt(v: float, fmt: str | None, sign: bool = False) -> str:
    if v != v:  # NaN
        return "—"
    f = fmt or ",.0f"
    return format(v, ("+" if sign else "") + f)


def _band_traces(fig, x, mean, half, color, fill, name, show_legend, row, col, fmt):
    hov = f"{name}<br>mes %{{x}}: %{{y:{fmt or ',.0f'}}}<extra></extra>"
    if not np.all(np.isnan(half)):
        fig.add_trace(go.Scatter(x=list(x) + list(x)[::-1],
                                 y=list(mean + half) + list(mean - half)[::-1],
                                 fill="toself", fillcolor=fill, line=dict(width=0),
                                 hoverinfo="skip", legendgroup=name, showlegend=False),
                      row=row, col=col)
    fig.add_trace(go.Scatter(x=x, y=mean, name=name, legendgroup=name, showlegend=show_legend,
                             mode="lines", line=dict(color=color, width=2),
                             hovertemplate=hov), row=row, col=col)


def _panel_figure() -> go.Figure:
    return make_subplots(rows=4, cols=3, subplot_titles=[t for _, t, _ in PANELS],
                         vertical_spacing=0.07, horizontal_spacing=0.06)


def _finish(fig: go.Figure, height: int) -> None:
    for pi, (_, _, fmt) in enumerate(PANELS):
        if fmt:
            fig.update_yaxes(tickformat=fmt, row=pi // 3 + 1, col=pi % 3 + 1)
    fig.update_layout(height=height, template="plotly_white", hovermode="x unified",
                      legend=dict(orientation="h", y=1.04, x=0),
                      margin=dict(l=40, r=20, t=80, b=40))
    fig.update_xaxes(title_text="mes")


def compare_html(paths: list[str], out: str | Path) -> Path:
    groups = group_runs(paths)
    base = groups[0]
    multi = any(len(g["semillas"]) > 1 for g in groups)

    # 1) niveles: media entre semillas ± IC 95 %
    fig = _panel_figure()
    for gi, g in enumerate(groups):
        for pi, (key, _, fmt) in enumerate(PANELS):
            mean, half = mean_ci(g["series"][key])
            _band_traces(fig, g["meses"], mean, half, COLORS[gi % len(COLORS)],
                         FILLS[gi % len(FILLS)], g["nombre"], pi == 0,
                         pi // 3 + 1, pi % 3 + 1, fmt)
    _finish(fig, 1250)

    # 2) diferencias con la base (emparejadas por semilla)
    fig_d = None
    if len(groups) > 1:
        fig_d = _panel_figure()
        for gi, g in enumerate(groups[1:], start=1):
            for pi, (key, _, fmt) in enumerate(PANELS):
                m, h, _, _ = diff_ci(g, base, key, tail=False)
                _band_traces(fig_d, g["meses"], m, h, COLORS[gi % len(COLORS)],
                             FILLS[gi % len(FILLS)], f"{g['nombre']} − {base['nombre']}",
                             pi == 0, pi // 3 + 1, pi % 3 + 1, fmt)
        for pi in range(len(PANELS)):
            fig_d.add_hline(y=0, line=dict(color="#9ca3af", width=1, dash="dot"),
                            row=pi // 3 + 1, col=pi % 3 + 1)
        _finish(fig_d, 1250)

    # tabla: media de los últimos meses, con IC entre semillas y diferencia con la base
    head = "".join(f"<th>{html.escape(g['nombre'])}<br><span class='d'>n = {len(g['semillas'])}"
                   f"</span></th>" for g in groups)
    body = ""
    for key, title, fmt in PANELS:
        cells = ""
        for g in groups:
            tail = g["series"][key][:, -TAIL_MONTHS:].mean(axis=1)
            m, h = mean_ci(tail)
            txt = _fmt(float(m), fmt) + (f" <span class='d'>± {_fmt(float(h), fmt)}</span>"
                                         if h == h else "")
            if g is not base:
                dm, dh, _, _ = diff_ci(g, base, key, tail=True)
                dm, dh = float(dm), float(dh)
                sig = dh == dh and abs(dm) > dh
                dtxt = _fmt(dm, fmt, sign=True)
                if dh == dh:
                    dtxt += f" ± {_fmt(dh, fmt)}"
                txt += f"<br><span class='{'sig' if sig else 'd'}'>Δ {dtxt}{' *' if sig else ''}</span>"
            cells += f"<td>{txt}</td>"
        body += f"<tr><td>{html.escape(title)}</td>{cells}</tr>"

    def seeds_txt(g):
        s = g["semillas"]
        return (f"semilla {s[0]}" if len(s) == 1 else
                f"semillas {s[0]}–{s[-1]}" if s == list(range(s[0], s[-1] + 1)) else
                "semillas " + ", ".join(map(str, s)))
    scen = "".join(
        f"<li><b>{html.escape(g['nombre'])}</b> ({seeds_txt(g)}): "
        f"{html.escape(g['descripcion'])}</li>" for g in groups)
    m0 = base["meta"]
    paired = all(set(g["semillas"]) == set(base["semillas"]) for g in groups)
    stat_note = (
        "Cada cifra es la media entre semillas y <b>± la semiamplitud del IC 95 %</b> "
        "(t de Student). La Δ es la diferencia con el primer escenario"
        + (", <b>emparejada por semilla</b> (misma población inicial), lo que elimina buena parte "
           "del ruido" if paired else ", sin emparejar porque no comparten las mismas semillas")
        + ". <span class='sig'>*</span> = el IC 95 % de la diferencia no incluye el cero."
        if multi else
        "Solo hay una semilla por escenario: no se pueden calcular intervalos y las diferencias "
        "pequeñas pueden ser ruido. Usa <code>simespana ejecutar --semillas 10</code>.")
    diff_section = ""
    if fig_d is not None:
        diff_section = (f"<h2>Diferencia con «{html.escape(base['nombre'])}» (media ± IC 95 %)</h2>"
                        + fig_d.to_html(full_html=False, include_plotlyjs=False))
    page = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SimEspaña · comparativa</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>body{{font-family:system-ui,sans-serif;margin:24px;color:#111;background:#fff}}
table{{border-collapse:collapse;margin:12px 0 24px}}td,th{{border-bottom:1px solid #e5e7eb;
padding:6px 12px;text-align:right;vertical-align:top}}td:first-child,th:first-child{{text-align:left}}
.d{{color:#6b7280;font-size:.9em}}.sig{{color:#b45309;font-weight:600;font-size:.9em}}
.note{{color:#6b7280;font-size:.9em;max-width:900px}}</style>
</head><body>
<h1>SimEspaña: comparativa de escenarios</h1>
<p class="note">{m0.get('personas')} agentes que representan {int(m0.get('poblacion_representada', 0)):,} adultos ·
{m0.get('meses')} meses. Calibración aproximada: los niveles absolutos son orientativos; lo
informativo es la <b>diferencia entre escenarios</b>. El PIB solo incluye consumo de los hogares
y gasto público (sin inversión ni sector exterior).</p>
<p class="note">{stat_note}</p>
<ul>{scen}</ul>
<h2>Media de los últimos {TAIL_MONTHS} meses</h2>
<table><tr><th>Indicador</th>{head}</tr>{body}</table>
<h2>Evolución (media entre semillas ± IC 95 %)</h2>
{fig.to_html(full_html=False, include_plotlyjs=False)}
{diff_section}
</body></html>"""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    return out


def person_history(path: str | Path, pid: int) -> dict:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    prof = db.execute("SELECT * FROM persons WHERE id=?", (pid,)).fetchone()
    if prof is None:
        raise SystemExit(f"No existe la persona {pid}")
    acc = f"P{pid}"
    months = [dict(r) for r in db.execute(
        "SELECT month, status, employer, balance, income, spending, gross_salary, age "
        "FROM person_month WHERE id=? ORDER BY month", (pid,))]
    events = [dict(r) for r in db.execute(
        "SELECT month, kind, agent, other, detail FROM events WHERE agent=? OR other=? "
        "ORDER BY month", (acc, acc))]
    tx = [dict(r) for r in db.execute(
        "SELECT month, kind, src, dst, amount FROM transactions WHERE src=? OR dst=? "
        "ORDER BY month", (acc, acc))]
    rels = [dict(r) for r in db.execute(
        "SELECT CASE WHEN a=? THEN b ELSE a END AS other, kind, since_month FROM relations "
        "WHERE a=? OR b=?", (pid, pid, pid))]
    employer = months[-1]["employer"] if months else None
    coworkers = []
    if employer:
        last = months[-1]["month"]
        coworkers = [r[0] for r in db.execute(
            "SELECT id FROM person_month WHERE month=? AND employer=? AND id<>? LIMIT 50",
            (last, employer, pid))]
    seed = int(dict(db.execute("SELECT key, value FROM meta")).get("semilla", 0))
    db.close()
    return {"nombre": person_name(seed, pid, prof["sex"]), "perfil": dict(prof),
            "meses": months, "eventos": events,
            "transacciones": tx, "relaciones": rels, "companeros": coworkers}


def print_person(path: str | Path, pid: int, max_tx: int = 25) -> None:
    h = person_history(path, pid)
    p = h["perfil"]
    print(f"\n=== {h['nombre']} (persona {pid}) ===")
    print(f"{p['sex']}, {p['age']:.0f} años al inicio · {p['region']} · estudios {p['education']}"
          f" · vivienda: {p['tenure']} · jornada {p['hours_week']} h ({p['shift']})")
    print(f"Intereses: {', '.join(json.loads(p['interests']))}")
    rel = {}
    for r in h["relaciones"]:
        rel.setdefault(r["kind"], []).append(str(r["other"]))
    for k, v in rel.items():
        print(f"{k}: {', '.join(v)}")
    if h["companeros"]:
        print(f"compañeros de trabajo: {', '.join(map(str, h['companeros'][:20]))}"
              f"{' …' if len(h['companeros']) > 20 else ''}")
    print("\nmes  situación    empleador      saldo €   ingreso €   gasto €")
    for m in h["meses"]:
        if m["month"] % 3 == 0 or m is h["meses"][-1]:
            print(f"{m['month']:>3}  {m['status']:<11}  {str(m['employer'] or '-'):<12} "
                  f"{m['balance']:>10,.0f} {m['income']:>10,.0f} {m['spending']:>9,.0f}")
    print("\nEventos:")
    for e in h["eventos"]:
        print(f"  mes {e['month']:>3}: {e['kind']}  {e['agent']} → {e['other'] or ''}  {e['detail'] or ''}")
    print(f"\nÚltimas {max_tx} transacciones:")
    for t in h["transacciones"][-max_tx:]:
        sign = "-" if t["src"] == f"P{pid}" else "+"
        other = t["dst"] if sign == "-" else t["src"]
        print(f"  mes {t['month']:>3}: {sign}{t['amount']:>9,.2f} €  {t['kind']:<22} {other}")
