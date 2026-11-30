"""Línea de comandos.

  simespana ejecutar  --escenario scenarios/subida_irpf.json --salida runs/irpf.db
  simespana comparar  runs/base.db runs/irpf.db --salida informes/comparativa.html
  simespana persona   runs/base.db 123
  simespana buscar    runs/base.db --situacion parado --region Madrid
"""
from __future__ import annotations

import argparse
import sqlite3

from . import policy, report, simulation


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="simespana", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("ejecutar", help="lanzar una simulación")
    r.add_argument("--escenario", help="JSON de escenario (por defecto: base sin cambios)")
    r.add_argument("--personas", type=int, default=2000)
    r.add_argument("--meses", type=int, default=48)
    r.add_argument("--semilla", type=int, default=42)
    r.add_argument("--salida", required=True, help="fichero SQLite de resultados")

    c = sub.add_parser("comparar", help="informe HTML comparando simulaciones")
    c.add_argument("dbs", nargs="+")
    c.add_argument("--salida", default="informes/comparativa.html")

    p = sub.add_parser("persona", help="historial completo de una persona")
    p.add_argument("db")
    p.add_argument("id", type=int)
    p.add_argument("--transacciones", type=int, default=25)

    b = sub.add_parser("buscar", help="buscar personas por características (último mes)")
    b.add_argument("db")
    b.add_argument("--situacion")
    b.add_argument("--region")
    b.add_argument("--limite", type=int, default=15)

    a = ap.parse_args(argv)
    if a.cmd == "ejecutar":
        sc = policy.Scenario.load(a.escenario)
        print(f"Escenario: {sc.nombre} · {a.personas} personas · {a.meses} meses · semilla {a.semilla}")
        simulation.run(sc, a.personas, a.meses, a.semilla, a.salida)
    elif a.cmd == "comparar":
        print(f"Informe: {report.compare_html(a.dbs, a.salida)}")
    elif a.cmd == "persona":
        report.print_person(a.db, a.id, a.transacciones)
    elif a.cmd == "buscar":
        db = sqlite3.connect(a.db)
        last = db.execute("SELECT MAX(month) FROM person_month").fetchone()[0]
        q = ("SELECT pm.id, p.sex, pm.age, p.region, pm.status, pm.employer, pm.balance, pm.income "
             "FROM person_month pm JOIN persons p ON p.id = pm.id WHERE pm.month = ?")
        args: list = [last]
        if a.situacion:
            q += " AND pm.status = ?"
            args.append(a.situacion)
        if a.region:
            q += " AND p.region = ?"
            args.append(a.region)
        q += " ORDER BY RANDOM() LIMIT ?"
        args.append(a.limite)
        print("  id  sexo    edad  región              situación    empleador        saldo €  ingreso €")
        for row in db.execute(q, args):
            print(f"{row[0]:>4}  {row[1]:<6} {row[2]:>5.0f}  {row[3]:<18}  {row[4]:<11}  "
                  f"{str(row[5] or '-'):<13} {row[6]:>10,.0f} {row[7]:>9,.0f}")


if __name__ == "__main__":
    main()
