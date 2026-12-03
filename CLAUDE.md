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
  model.py       Person, Firm, Dwelling (vivienda en alquiler), Government (dataclasses)
  population.py  población sintética inicial (generate) y nuevas cohortes (new_adult)
  economy.py     motor mensual: demografía, nóminas, prestaciones, alquileres, consumo,
                 compras públicas, empresas (IVA, Sociedades, dividendos, contratación,
                 despido, cierre y apertura)
  ledger.py      SQLite: transactions, events, person_month, firm_month, relations, metrics
  policy.py      escenarios JSON y aplicación de acciones de política
  metrics.py     indicadores agregados mensuales
  simulation.py  bucle principal (run)
  report.py      informe HTML comparativo (plotly) e historial de una persona
  cli.py         comandos: ejecutar, comparar, persona, buscar, servir
  names.py       nombres sintéticos deterministas por (semilla, id): no tocan el RNG
  beliefs.py     creencias (fase 3, sin LLM): eje económico y cultural (−1…+1), satisfacción con el
                 gobierno y confianza. Ancla según el perfil (factor izquierda–derecha común a los
                 dos ejes, edad, estudios, riqueza, situación, región, intereses) y dinámica mensual
                 Friedkin-Johnsen con confianza acotada y rebote, más shocks económicos (despido,
                 contratación, desahucio, paro nacional). La satisfacción responde al cambio de la
                 renta neta real regular (`Person.regular_income_month`: nómina, pensión,
                 prestación o IMV, sin alquileres ni dividendos), con aversión a la pérdida; el eje
                 económico, solo a cambios de la escala de IRPF (no a cambiar de tramo). Rodaje de 36 meses antes del mes 0
                 para que la base sea estable. RNG propio: no altera la economía. Tabla belief_month.
                 Difusión por redes (acción `difusion_redes`): los emisores se fijan en un punto del
                 plano y pesan CAMPAIGN_WEIGHT × intensidad para sus seguidores; se propaga con las
                 mismas reglas (atrae cerca, rechazo lejos). Los emisores se eligen en la semilla 42;
                 en otras semillas se usa el mismo puesto del ranking de seguidores (`rangos`).
  social.py      red social genérica (seguidores, dirigida): uso según edad, afinidad por intereses,
                 edad y región, popularidad de cola larga; RNG propio → no altera la economía
                 (test_social_network_does_not_change_economy). En `relations`: kind `sigue_a`,
                 a = seguidor, b = seguido. NO va en `Economy.links` (lo usa la economía).
  api.py         API FastAPI de solo lectura sobre runs/*.db (grafo, fichas, métricas, fiscal)
  escenarios.py  API de escenarios para la web: catálogo de palancas (unidades legibles → acción del
                 motor), guardar/borrar scenarios/*.json, cola de simulaciones en segundo plano
                 (runs/escenarios/<id>/sim_s<semilla>.db; progreso = filas de `metrics` escritas) y
                 comparación de agregados con la base (cola de 12 meses, IC 95 %, emparejada por semilla).
                 Una ejecución está desactualizada si sus acciones difieren del JSON actual.
  fiscal.py      qué paga y recibe cada persona del Estado, mes a mes, reconstruido del ledger
                 (IRPF y cotizaciones del detalle de la nómina, IVA con el tipo efectivo del mes);
                 personas + Sociedades = recaudación (lo comprueba un test)
scenarios/       base, subida_irpf, austeridad, expansion
tests/
web/             interfaz: React + Vite + TypeScript + sigma.js 3 (WebGL) + graphology
  src/GraphView.tsx    canvas del grafo (reducers de sigma, ForceAtlas2 en worker, encuadre)
  src/colors.ts        modos de color; paleta categórica validada (orden fijo, no reordenar)
  src/panels/          fichas de persona, empresa y empleador público; resumen; vista
```

Cuentas en el ledger: `P<id>` = persona, `F<id>` = empresa, `GOV` = Estado,
`GOV:<ministerio>` = empleador público.

## Comandos

```bash
uv sync
uv run pytest
uv run simespana ejecutar --escenario scenarios/austeridad.json --salida runs/austeridad.db
uv run simespana comparar runs/base.db runs/austeridad.db --salida informes/comparativa.html
# varias semillas (en paralelo): genera runs/multi/base_s42.db … base_s51.db
uv run simespana ejecutar --escenario scenarios/base.json --semillas 10 --salida runs/multi/base.db
uv run simespana comparar runs/multi/base_s*.db runs/multi/austeridad_s*.db --salida informes/c.html
uv run simespana buscar runs/base.db --situacion parado --region Madrid
uv run simespana persona runs/base.db 123

# interfaz web (hito 1 de la fase 5)
cd web && npm install && npm run build && cd ..
uv run simespana servir --runs runs          # http://127.0.0.1:8000 (API + web compilada)
cd web && npm run dev                        # desarrollo: http://localhost:5173, /api → :8000
```

Grafo de la interfaz (solo disposición geográfica; la de fuerzas se eliminó): nodos = personas
(círculos), empresas y empleadores públicos (anillos); aristas = trabajo, familia, amistad,
alquiler (inquilino–casero), propiedad de empresa y red social (sigue a). La
dirección inquilino → casero se deduce de las transacciones `alquiler`, porque `add_relation`
guarda las parejas ordenadas por id. Se usa sigma **3** a propósito: la 4 cambió la API.

Rendimiento de referencia: 4.050 personas × 48 meses ≈ 16 s y unos 175 MB de SQLite.

`comparar` agrupa las `.db` por nombre de escenario (meta `escenario`); el primer escenario es la
referencia. La tabla usa la media de los últimos 12 meses de cada semilla, con IC 95 % (t de
Student). Las diferencias se **emparejan por semilla** (misma población inicial), así que hay que
usar las mismas semillas en todos los escenarios.

## Estado actual de la calibración

Escala 1:10.000 (`C.SCALE`): 4.050 agentes adultos ≈ 40,5 millones de adultos (el modelo no simula
menores). Empresas con la estructura real de Cifras PYME (mayo de 2026): ~150 autónomos, ~115
micro, ~18 pequeñas, 3 medianas y 2 grandes nacionales (a escala serían 0,6; se usan 2 para
respetar su ≈ 39 % del empleo sin depender de una sola). En autónomos y micro el dueño trabaja en
la empresa y cobra el 80 % del margen; cierra si gana < ½ SMI durante 9 meses y un parado de la
comunidad emprende en su lugar. Los sectores de las empresas cuadran con la demanda (consumo +
compras públicas); las de 50+ empleados venden en toda España; cada persona tiene su tienda
habitual por sector (cambia un 5 % al mes); la demanda se reparte en proporción a los empleados.

Base (semillas 42–43, últimos 12 meses): paro ≈ 11,5–13 % (real ≈ 10,5 %), déficit ≈ 2 % del PIB,
deuda ≈ 108 %, rotación de empresas ≈ 22–26 % anual (real ≈ 10 %; los autónomos rotan más).
Una simulación de 48 meses tarda ≈ 14 s y ocupa ≈ 150 MB.

Empleo regional: el paro inicial de cada comunidad sigue la EPA (`REGION_UNEMPLOYMENT`); las
empresas se reparten por cuotas según los ocupados; el 70 % del consumo es local
(`LOCAL_CONSUMPTION`) y las contrataciones son locales en un 90 % (`LOCAL_HIRING`). Las grandes
comunidades siguen el orden real (Andalucía > Madrid/Cataluña), pero con 2.000 agentes las
pequeñas (La Rioja, Cantabria, Ceuta y Melilla) tienen 1–2 empresas y su paro es ruido: para
análisis regional hay que simular más agentes.

Ideología (base, semilla 42): autoubicación media ≈ 4,8 (CIS ≈ 4,7), desviación ≈ 1,9, estable en
los 48 meses salvo una deriva lenta a la izquierda por relevo generacional. Pendiente: la forma
(el CIS concentra mucha gente en el 5) y la homofilia (0,08; en redes reales 0,3–0,5). La
satisfacción con el gobierno baja con el tiempo (desgaste: los despidos pesan más que las
contrataciones). `MODEL_VERSION` (simulation.py) marca como desactualizadas las ejecuciones de
versiones anteriores: súbela al cambiar el modelo.

Vivienda: cada piso en alquiler es un `Dwelling` (comunidad, propietario, calidad, gastos fijos,
contrato). Propietarios: pequeños (personas, ~92 %) y grandes tenedores (empresas del sector
`inmobiliaria`, `Firm.housing`, ~8 %, concentrados en Madrid y Cataluña; ni venden bienes ni
contratan). Los gastos fijos (IBI, comunidad, mantenimiento; 20 % / 15 % del alquiler de mercado)
se pagan también con el piso libre, a empresas de construcción o servicios de la comunidad. Al
quedar libre o vencer el contrato (LAU: 5 años persona, 7 empresa), el propietario compara alquilar
(con tope, menos gastos y riesgo de impago) con la alternativa (`ALT_RETURN`: vender, temporada,
turístico) y puede retirar el piso; vuelve si compensa. Sin tope no se retira ninguno. Quien no
paga acumula deuda y es desahuciado tras `eviction_months` (el pequeño propietario espera 3 meses
más). Contratos en la tabla `tenancies` (el grafo los usa para las aristas de alquiler, también
inquilino → empresa). Coeficientes de `config.py` sin calibrar: comparar escenarios, no cifras.
Referencia (3 semillas, últimos 12 meses): tope de 900 € → ≈ 6 % de los pisos retirados y −4 %
alquilados; tope de 900 € solo a grandes tenedores → ≈ ¼ de sus pisos retirados.

## Limitaciones conocidas

Sin inversión, sector exterior, banca, hipotecas ni crédito (por eso un tope no arruina a nadie
con hipoteca, y la «venta» de un piso retirado no se modela: sale del mercado). El precio de
mercado del alquiler es exógeno (IPC), no depende de la tensión entre oferta y demanda. Precios exógenos (el IPC es un
parámetro). Sin hogares ni hijos. Las CCAA solo afectan al alquiler y a la búsqueda de empleo.
Con una sola semilla las diferencias pequeñas pueden ser ruido: usa `--semillas` (≥ 10) y mira
el asterisco de significación del informe.

## Hoja de ruta

1. ✅ Motor económico, historial y escenarios
2. ✅ Comparativa de políticas (informe HTML)
3. ✅ Varias semillas por escenario e intervalos en el informe (diferencias emparejadas)
4. Fase 3: creencias e ideología por agente (vectores, sin LLM).
   - ✅ Entrega 1: dos ejes, satisfacción y confianza; influencia social por el grafo; efecto de la
     economía personal y del país; mapa coloreado por ideología, plano ideológico en la ficha y
     en el resumen; indicadores de opinión en la comparación de escenarios.
   - ⏳ Entrega 2: contenidos y campañas en la red social (cascadas, amplificación del algoritmo,
     influencers) y cámaras de eco (dejar de seguir / seguir por afinidad). ✅ Campañas de difusión
     por redes en los escenarios (emisores + posición + mes + duración + intensidad). Pendiente:
     medios de comunicación (TV, prensa), algoritmo, persuasión persistente (hoy el efecto se
     disipa al acabar la campaña porque el ancla no se mueve).
   - ⏳ Entrega 3: intención de voto por partido y calibración con microdatos del CIS.
5. ⏳ Fase 4: red social. ✅ Ya existe el grafo de seguidores (social.py). Falta: publicaciones y
   vídeos, difusión, cámaras de eco. Modelos clásicos de opinión (DeGroot, *bounded confidence*) para toda la población y un
   LLM para los agentes "con voz". Se puede valorar OASIS (camel-ai).
6. ⏳ Fase 5: interfaz web.
   - ✅ Hito 1: grafo (mapa de España o red de fuerzas), colorear por variable, ficha de persona,
     empresa y empleador público, búsqueda, tema claro/oscuro, enlace `#P123`.
   - ✅ Hito 2a: contornos de las CCAA (activables; `web/src/data/ccaa.json`, simplificado de
     click_that_hood) con cada persona colocada dentro de su comunidad, y barra de tiempo con
     reproducción (`?mes=N`). El dominio de las escalas de color se fija con el primer grafo de
     la ejecución para que el color no cambie de significado entre meses.
   - ✅ Hito 2b: modo vecindario (1–2 saltos), cuentas del Estado (deuda, recaudación por impuesto,
     gasto por partida), quién paga por tramo de ingresos, e impuestos de cada persona en su ficha
     y en sus flujos de dinero.
   - ✅ Red social genérica (≈15.000 seguimientos con 2.000 agentes; ~70 % usa redes), colorear y
     dimensionar por seguidores; el vecindario solo muestra aristas entre niveles consecutivos.
   - ⏳ Pendiente: filtros por región, mapa coropleta por CCAA.
   - ✅ Hito 3a: pestaña Escenarios: lista, editor por palancas (impuestos, gasto por ministerio,
     SMI, pensiones y prestaciones —recorte inmediato, revalorización, tasa de sustitución,
     mínima y máxima, cuantía, tope y duración del paro y del subsidio, IMV—, jubilación, tope de
     alquiler, tiempo de desocupación, IPC) con mes de
     entrada en vigor, simulación con N semillas (y la base si falta) y comparación de agregados.
   - ⏳ Hito 3b: comparación persona a persona (mapa de ganadores y perdedores, ficha comparada).
   - ⏳ Hito 4 (con la fase 3): colorear por ideología y ver la evolución de las creencias.

## Riesgos a tener presentes en las fases con LLM

- Los LLM tienden a dar opiniones moderadas y parecidas entre sí, y suelen suavizar o rechazar
  personajes extremistas. Habrá que calibrar la distribución ideológica con datos reales.
- Los agentes LLM son demasiado complacientes y fáciles de convencer: hay que vigilar la
  dinámica de persuasión.
- Coste: llamar al LLM solo ante eventos, no en cada paso de cada agente.
- Validez: es un laboratorio de escenarios, no una predicción electoral. Lo ideal sería un
  *backtest* que arranque en un año pasado y compare con lo que ocurrió.
