# CLAUDE.md

Contexto para Claude Code al trabajar en este repositorio. El usuario escribe en español:
responde en español.

## Objetivo del proyecto

Simular una muestra de habitantes de **España** como agentes para estudiar cómo afectan las
decisiones de gobierno (impuestos, recortes o subidas por ministerio, SMI, pensiones, leyes)
durante una **legislatura (48 meses)**. Lo que se quiere observar:

- **Variables numéricas**: PIB, paro, déficit, deuda, desigualdad (Gini), pobreza y la riqueza
  de cada persona (saldo bancario).
- **Historial por persona**: transacciones (nómina, alquiler al casero, consumo, impuestos),
  relaciones (empresa, compañeros, amigos, familia, casero) y, en fases futuras, sus
  pensamientos y su satisfacción a lo largo del tiempo.
- **Difusión de ideas en redes sociales** (fase 4): cómo se propagan por el grafo social
  ideologías políticas (socialismo, fascismo, etc.) y contenidos como los vídeos, y cómo
  afectan a quien los ve.

El proyecto nació al analizar MiroFish (`~/software/MiroFish`), un motor de agentes LLM sobre
redes sociales (OASIS + grafo en Zep). Se decidió **no adaptar MiroFish**, porque no tiene estado
económico numérico, y crear este proyecto nuevo. Más adelante se pueden reutilizar ideas o
piezas de MiroFish: los prompts de personas, OASIS para la red social y la visualización del grafo.

## Decisiones de arquitectura (no deshacer sin motivo)

1. **Arquitectura híbrida por capas.** La economía la mueve un motor **determinista de reglas,
   sin LLM**. El LLM (fase 3) solo interviene ante eventos relevantes (despido, subida del
   alquiler, nueva ley, vídeo viral) o en encuestas periódicas. Así se controlan el coste y la
   exactitud: un LLM no sabe llevar saldos bancarios.
2. **Conservación del dinero.** Todo movimiento pasa por `Ledger.transfer` (de una cuenta a otra).
   No se crea ni se destruye dinero; el déficit es saldo negativo del Estado.
   `tests/test_simulation.py::test_money_is_conserved` lo verifica. Si añades un flujo
   monetario, tiene que ser una transferencia; ya hubo un fallo por crear dinero para los nuevos
   jóvenes de 18 años.
3. **Contabilidad del Estado.** `gov.add_revenue` y `gov.add_spending` deben cuadrar con el cambio
   real de `gov.balance`, y hay un test que lo comprueba. Los empleados públicos se pagan en neto,
   y su IRPF y cotizaciones se apuntan a la vez como gasto bruto y como ingreso.
4. **Creencias como números** (fase 3). Cada agente tendrá un vector: eje económico, eje
   autoritario–libertario, satisfacción con el gobierno, confianza institucional e intención de
   voto. El LLM devolverá el cambio del vector y una justificación en texto, que irá al historial.
5. **Reproducibilidad.** Con la misma semilla, todos los escenarios parten de la misma población.
   Se comparan diferencias entre escenarios, no niveles absolutos.
6. **Estado e historial en SQLite** (un `.db` por ejecución), no en Zep ni en otro servicio externo.

## Estructura

```
src/simespana/
  config.py      calibración aproximada de España + Params (parámetros de política)
  model.py       Person, Firm, Government (dataclasses)
  population.py  población sintética inicial (generate) y nuevas cohortes (new_adult)
  economy.py     motor mensual: demografía, nóminas, prestaciones, alquileres, consumo,
                 compras públicas, empresas (IVA, Sociedades, dividendos, contratación,
                 despido, cierre y apertura)
  ledger.py      SQLite: transactions, events, person_month, firm_month, relations, metrics
  policy.py      escenarios JSON y aplicación de acciones de política
  metrics.py     indicadores agregados mensuales
  simulation.py  bucle principal (run)
  report.py      informe HTML comparativo (plotly) e historial de una persona
  cli.py         comandos: ejecutar, comparar, persona, buscar
scenarios/       base, subida_irpf, austeridad, expansion
tests/
```

Cuentas en el ledger: `P<id>` = persona, `F<id>` = empresa, `GOV` = Estado,
`GOV:<ministerio>` = empleador público.

## Comandos

```bash
uv sync
uv run pytest
uv run simespana ejecutar --escenario scenarios/austeridad.json --salida runs/austeridad.db
uv run simespana comparar runs/base.db runs/austeridad.db --salida informes/comparativa.html
uv run simespana buscar runs/base.db --situacion parado --region Madrid
uv run simespana persona runs/base.db 123
```

Rendimiento de referencia: 2.000 personas × 48 meses ≈ 8 s y unos 75 MB de SQLite.

## Estado actual de la calibración

Escenario base, media de los últimos 12 meses con semilla 42: paro ≈ 10 %, déficit ≈ 2 % del
PIB, deuda ≈ 106 %, Gini de riqueza ≈ 0,57. El PIB sale bajo (~790 mm €) porque solo incluye
consumo de los hogares y gasto público. Los parámetros más sensibles para el paro son
`MEDIAN_GROSS_ANNUAL_SALARY` (25.000 € a tiempo completo, prorrateado por jornada) y los
umbrales de contratación y despido en `Economy.firms_step` (1,25 y 0,95).

## Limitaciones conocidas

Sin inversión, sector exterior, banca, hipotecas ni crédito. Precios exógenos (el IPC es un
parámetro). Sin hogares ni hijos. Las CCAA solo afectan al alquiler y a la búsqueda de empleo.
Cada escenario se ejecuta con **una sola semilla**, así que las diferencias pequeñas pueden ser ruido.

## Hoja de ruta

1. ✅ Motor económico, historial y escenarios
2. ✅ Comparativa de políticas (informe HTML)
3. ⏳ **Siguiente propuesto:** ejecutar varias semillas por escenario e incluir intervalos en el informe
4. ⏳ Fase 3: creencias e ideología por agente (vector numérico) más reacciones con LLM ante
   eventos y encuestas mensuales (satisfacción, intención de voto). Calibrar la distribución
   inicial con datos del CIS.
5. ⏳ Fase 4: red social (publicaciones y vídeos, seguidores con homofilia, difusión, cámaras de
   eco). Modelos clásicos de opinión (DeGroot, *bounded confidence*) para toda la población y un
   LLM para los agentes "con voz". Se puede valorar OASIS (camel-ai).
6. ⏳ Fase 5: interfaz web con la ficha de cada persona y un grafo animado en el tiempo.

## Riesgos a tener presentes en las fases con LLM

- Los LLM tienden a dar opiniones moderadas y parecidas entre sí, y suelen suavizar o rechazar
  personajes extremistas. Habrá que calibrar la distribución ideológica con datos reales.
- Los agentes LLM son demasiado complacientes y fáciles de convencer: hay que vigilar la
  dinámica de persuasión.
- Coste: llamar al LLM solo ante eventos, no en cada paso de cada agente.
- Validez: es un laboratorio de escenarios, no una predicción electoral. Lo ideal sería un
  *backtest* que arranque en un año pasado y compare con lo que ocurrió.
