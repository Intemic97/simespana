# SimEspaña

Simulación basada en agentes de la economía española. Cada agente es una persona adulta con
edad, comunidad autónoma, estudios, empleo, horario, gustos, vivienda y **cuenta bancaria**.
Las personas se relacionan con empresas, caseros, familia, amigos y el Estado. Cada mes se
cobran nóminas, se pagan impuestos, alquileres y consumo, y el Estado paga pensiones,
prestaciones y compras de cada ministerio. Todo queda registrado.

> **Fase 1: motor económico, sin LLM.** Es la base sobre la que se añadirán las creencias
> políticas (fase 3) y la red social con difusión de ideas (fase 4).

## Instalación y uso

```bash
uv sync

# 1. Ejecutar escenarios (48 meses = una legislatura)
uv run simespana ejecutar --escenario scenarios/base.json        --salida runs/base.db
uv run simespana ejecutar --escenario scenarios/austeridad.json  --salida runs/austeridad.db

# 2. Comparar en un informe HTML interactivo
uv run simespana comparar runs/base.db runs/austeridad.db --salida informes/comparativa.html

# 3. Explorar personas
uv run simespana buscar  runs/base.db --situacion parado --region Madrid
uv run simespana persona runs/base.db 123

# Tests
uv run pytest
```

Opciones de `ejecutar`: `--personas 2000`, `--meses 48`, `--semilla 42`. Si comparas escenarios
**con la misma semilla**, todos parten de la misma población inicial.

### Varias semillas e intervalos de confianza

Con una sola semilla, una diferencia pequeña entre escenarios puede ser ruido. `--semillas N`
ejecuta N semillas consecutivas en paralelo, empezando en `--semilla`, y guarda una `.db` por
semilla:

```bash
for s in base subida_irpf austeridad expansion; do
  uv run simespana ejecutar --escenario scenarios/$s.json --semillas 10 --salida runs/multi/$s.db
done
uv run simespana comparar runs/multi/base_s*.db runs/multi/austeridad_s*.db \
    --salida informes/comparativa.html
```

`comparar` agrupa las ejecuciones por escenario y muestra:

- la media entre semillas con una banda de **IC 95 %**;
- la **diferencia con el primer escenario, emparejada por semilla**. Cada pareja parte de la misma
  población, así que el intervalo es de 2 a 4 veces más estrecho que sin emparejar;
- una tabla con la media de los últimos 12 meses, donde `*` marca las diferencias cuyo IC 95 % no
  incluye el cero.

## Interfaz web

```bash
cd web && npm install && npm run build && cd ..
uv run simespana servir --runs runs     # abre http://127.0.0.1:8000
```

A la izquierda está el grafo de la población: personas, empresas y empleadores públicos,
unidos por relaciones de trabajo, familia, amistad, alquiler y propiedad. Se puede ver sobre el
mapa de España o como red de fuerzas. En la pestaña **Vista** se elige la variable que da color
a los nodos: situación laboral, riqueza, renta, edad, comunidad autónoma, estudios, vivienda o
sexo. Al hacer clic en un nodo, el panel derecho muestra su ficha: perfil, gustos, evolución del
saldo, relaciones, flujos de dinero por contraparte e historial de eventos.

La pestaña **Escenarios** permite crear políticas moviendo palancas (impuestos, presupuesto de
cada ministerio, SMI, pensiones, IMV, edad de jubilación, precio máximo del alquiler, tiempo de
desocupación antes del desahucio, IPC), simularlas con varias semillas en segundo plano y
compararlas con la base: diferencia de cada indicador con su IC 95 %, emparejada por semilla. Para desarrollar la
interfaz: `cd web && npm run dev`, con la API en marcha.

## Qué se modela

| Bloque | Detalle |
|---|---|
| Población | Pirámide de edad, 17 CCAA + Ceuta y Melilla, estudios, paro (más alto en jóvenes), jubilados, estudiantes, inactivos |
| Demografía | Envejecimiento, jubilación, mortalidad con herencias (saldo, viviendas, empresa) y nuevas cohortes de 18 años |
| Trabajo | Empresas de 7 sectores, contratación y despido según ventas y costes, cierres y nuevas empresas; empleo público por ministerio |
| Impuestos | IRPF progresivo (retenciones mensuales), cotizaciones de trabajador y empresa, IVA por sector, Sociedades, impuesto sobre dividendos, IRPF sobre alquileres |
| Prestaciones | Pensiones (con revalorización), paro contributivo, subsidio e Ingreso Mínimo Vital |
| Vivienda | Propietarios, inquilinos y caseros, con alquiler indexado al IPC |
| Consumo | Gasto según renta y ahorro, con preferencias de sector propias de cada persona |
| Estado | 6 ministerios, cada uno con plantilla y compras a empresas; déficit y deuda |

**Conservación del dinero**: todo movimiento es una transferencia entre cuentas. El dinero no se
crea ni se destruye; el déficit aparece como saldo negativo del Estado. Hay un test que lo comprueba.

## Escenarios

Un escenario es un JSON con acciones programadas por mes. En [policy.py](src/simespana/policy.py)
están todos los tipos de acción: `irpf_tramo` (tipo de un tramo), `irpf_tipos` (puntos sobre la
escala), `iva_tipo` (general, reducido o alimentación), `iva` (por sector), `sociedades`,
`cotizacion_empresa`, `cotizacion_trabajador`, `smi`, `pensiones_revalorizacion`,
`salarios_publicos`, `presupuesto_ministerio`, `imv`, `edad_jubilacion`, `ipc`, `tope_alquiler` y
`plazo_desahucio`.

```json
{"nombre": "Recorte en Defensa", "descripcion": "...",
 "acciones": [{"mes": 6, "tipo": "presupuesto_ministerio", "ministerio": "defensa", "cambio_pct": -25}]}
```

## Base de datos de resultados (SQLite)

| Tabla | Contenido |
|---|---|
| `transactions` | Cada movimiento de dinero: mes, tipo (nómina, alquiler, consumo, IVA, pensión…), origen, destino, importe y detalle |
| `events` | Contrataciones, despidos, jubilaciones, fallecimientos, cierres y aperturas de empresas, políticas aplicadas |
| `person_month` | Estado de cada persona cada mes: situación, empleador, saldo, ingresos, gasto |
| `firm_month` | Estado de cada empresa cada mes |
| `relations` | Familia, amistad y relaciones de alquiler (los compañeros de trabajo se deducen del empleador) |
| `metrics` | Indicadores agregados por mes, en JSON |

Cuentas: `P<id>` = persona, `F<id>` = empresa, `GOV` = Estado, `GOV:<ministerio>` = empleador público.

## Limitaciones conocidas

- **Calibración aproximada** ([config.py](src/simespana/config.py)). Lo informativo es la
  *diferencia entre escenarios*, no el nivel absoluto.
- El PIB solo incluye consumo de los hogares y gasto público: no hay inversión, sector exterior,
  banca, hipotecas ni crédito.
- Precios exógenos: el IPC es un parámetro, no surge de la oferta y la demanda.
- Sin hogares ni hijos: cada adulto es una unidad económica.
- Las CCAA solo afectan al alquiler y a la búsqueda de empleo; no hay presupuestos autonómicos.

## Hoja de ruta

1. ✅ Motor económico, historial y escenarios
2. ✅ Comparativa de políticas
3. ⏳ Creencias e ideología por agente (vector numérico) y reacciones con LLM ante eventos
4. ⏳ Red social: publicaciones y vídeos, difusión de ideas, cámaras de eco
5. ⏳ Interfaz web: ficha de cada persona y grafo animado en el tiempo
