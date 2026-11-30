# SimEspaña · interfaz web

React + Vite + TypeScript, con sigma.js 3 (WebGL) y graphology para el grafo.

```bash
npm install
npm run dev      # http://localhost:5173 (requiere la API: `uv run simespana servir`)
npm run build    # genera dist/, que `simespana servir` sirve en http://127.0.0.1:8000
```

| Fichero | Qué hace |
|---|---|
| `src/GraphView.tsx` | Canvas del grafo: reducers de sigma (resaltado, vecindario), ForceAtlas2, capa del mapa |
| `src/geo.ts`, `src/data/ccaa.json` | Contornos de las CCAA y colocación de cada nodo dentro de su comunidad |
| `src/colors.ts` | Modos de color y paleta categórica validada (el orden de los huecos es fijo) |
| `src/panels/` | Fichas (persona, empresa, empleador público), resumen del Estado y ajustes de vista |

Parámetros de URL: `?mes=10` (mes inicial), `?vecindario=1|2` y `#P123` (ficha abierta).
