"""Informes: comparativa de escenarios (HTML) e historial de una persona."""
from __future__ import annotations

import html
import json
import sqlite3
from pathlib import Path

import plotly.graph_objects as go
from plotly.subplots import make_subplots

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


def load_run(path: str | Path) -> dict:
    db = sqlite3.connect(path)
    meta = dict(db.execute("SELECT key, value FROM meta"))
    metrics = [json.loads(r[0]) for r in db.execute("SELECT data FROM metrics ORDER BY month")]
    db.close()
    return {"path": str(path), "meta": meta, "metrics": metrics}


def compare_html(paths: list[str], out: str | Path) -> Path:
    runs = [load_run(p) for p in paths]
    rows, cols = 4, 3
    fig = make_subplots(rows=rows, cols=cols, subplot_titles=[t for _, t, _ in PANELS],
                        vertical_spacing=0.07, horizontal_spacing=0.06)
    for ri, run in enumerate(runs):
        months = [m["mes"] for m in run["metrics"]]
        name = run["meta"].get("escenario", Path(run["path"]).stem)
        for pi, (key, _, fmt) in enumerate(PANELS):
            fig.add_trace(go.Scatter(
                x=months, y=[m[key] for m in run["metrics"]], name=name,
                legendgroup=name, showlegend=pi == 0, mode="lines",
                line=dict(color=COLORS[ri % len(COLORS)], width=2),
                hovertemplate=f"{name}<br>mes %{{x}}: %{{y{':' + fmt if fmt else ':,.0f'}}}<extra></extra>",
            ), row=pi // cols + 1, col=pi % cols + 1)
            if fmt:
                fig.update_yaxes(tickformat=fmt, row=pi // cols + 1, col=pi % cols + 1)
    fig.update_layout(height=1250, template="plotly_white", hovermode="x unified",
                      legend=dict(orientation="h", y=1.04, x=0),
                      margin=dict(l=40, r=20, t=80, b=40))
    fig.update_xaxes(title_text="mes")

    # tabla resumen: valores finales y diferencia respecto al primer escenario
    base = runs[0]["metrics"][-1]
    head = "".join(f"<th>{html.escape(r['meta'].get('escenario', ''))}</th>" for r in runs)
    body = ""
    for key, title, fmt in PANELS:
        cells = ""
        for r in runs:
            v = r["metrics"][-1][key]
            txt = format(v, fmt) if fmt else f"{v:,.0f}"
            if r is not runs[0]:
                d = v - base[key]
                dtxt = format(d, "+" + fmt) if fmt else f"{d:+,.0f}"
                txt += f" <span class='d'>({dtxt})</span>"
            cells += f"<td>{txt}</td>"
        body += f"<tr><td>{html.escape(title)}</td>{cells}</tr>"
    scen = "".join(
        f"<li><b>{html.escape(r['meta'].get('escenario', ''))}</b>: "
        f"{html.escape(r['meta'].get('descripcion', ''))}</li>" for r in runs)
    m0 = runs[0]["meta"]
    page = f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SimEspaña · comparativa</title>
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>body{{font-family:system-ui,sans-serif;margin:24px;color:#111;background:#fff}}
table{{border-collapse:collapse;margin:12px 0 24px}}td,th{{border-bottom:1px solid #e5e7eb;
padding:6px 12px;text-align:right}}td:first-child,th:first-child{{text-align:left}}
.d{{color:#6b7280;font-size:.9em}}.note{{color:#6b7280;font-size:.9em;max-width:900px}}</style>
</head><body>
<h1>SimEspaña: comparativa de escenarios</h1>
<p class="note">{m0.get('personas')} agentes que representan {int(m0.get('poblacion_representada', 0)):,} adultos ·
{m0.get('meses')} meses · semilla {m0.get('semilla')}. Calibración aproximada: los niveles absolutos son
orientativos; lo informativo es la <b>diferencia entre escenarios</b> con la misma semilla.
El PIB solo incluye consumo de los hogares y gasto público (sin inversión ni sector exterior).</p>
<ul>{scen}</ul>
<h2>Valores al final de la simulación</h2>
<table><tr><th>Indicador</th>{head}</tr>{body}</table>
{fig.to_html(full_html=False, include_plotlyjs=False)}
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
    db.close()
    return {"perfil": dict(prof), "meses": months, "eventos": events,
            "transacciones": tx, "relaciones": rels, "companeros": coworkers}


def print_person(path: str | Path, pid: int, max_tx: int = 25) -> None:
    h = person_history(path, pid)
    p = h["perfil"]
    print(f"\n=== Persona {pid} ===")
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
