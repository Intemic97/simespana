"""Creencias políticas como vectores (fase 3, sin LLM).

Cada persona tiene:
  - econ:  eje económico   −1 = redistribución y más Estado  ·  +1 = mercado y menos impuestos
  - cult:  eje cultural    −1 = progresista                  ·  +1 = conservador
  - sat:   satisfacción con el gobierno (0–1)
  - trust: confianza institucional (0–1)
  - ancla: posición «natural» según su perfil (edad, estudios, riqueza, situación, región…)
  - susceptibilidad: cuánto se deja mover por su entorno

Dinámica mensual (Friedkin-Johnsen con confianza acotada):
  1. Influencia social por el grafo (familia > amistad > compañeros > cuentas que sigue). Solo
     atrae quien está cerca (distancia < EPS_ATTRACT); quien está muy lejos repele un poco
     (efecto rebote → polarización); en medio, se ignora.
  2. El ancla tira hacia la posición natural: un empujón temporal se disipa si no se mantiene.
  3. Experiencia económica propia (despido, desahucio, renta neta, escala de IRPF) y del país
     (paro): mueven sobre todo la satisfacción y, algo, el eje económico.
     - La satisfacción responde al cambio de la renta neta *real* (deflactada por el IPC) de
       nómina, pensión, prestación o IMV, con aversión a la pérdida. Así un recorte de pensiones
       o prestaciones baja la satisfacción, y una subida de impuestos también (vía renta neta).
       No se aplica el mes en que cambia la situación (despido, jubilación…): ese tiene su shock.
     - El eje económico solo responde a cambios de la *escala* de IRPF (se recalcula el tipo
       con el salario del mes anterior), no a que la renta suba o baje de tramo.
  4. Mucha insatisfacción radicaliza un poco (aleja del centro).
  5. Difusión por redes (escenarios): unas cuentas emisoras difunden una posición fija del
     plano. Mientras dura la campaña, el emisor se queda en esa posición y pesa más para sus
     seguidores (CAMPAIGN_WEIGHT × intensidad, en vez del peso normal de una cuenta seguida).
     A partir de ahí la idea se propaga sola por el grafo con las reglas del punto 1: atrae a
     quien está cerca, se ignora a media distancia y provoca rechazo en quien está lejos.

Usa su propio RNG: no altera la economía. Coeficientes aproximados; pendiente de calibrar
con los microdatos del CIS (autoubicación 1–10 y su relación con edad, estudios, región…).
"""
from __future__ import annotations

import numpy as np

from .economy import irpf_annual
from .model import EMPLEADO, FALLECIDO, JUBILADO, PARADO, Person

BELIEF_SEED_SALT = 7_777

# --- influencia social ---------------------------------------------------------------
TIE_WEIGHT = {"familia": 1.0, "amistad": 0.7, "trabajo": 0.3, "red_social": 0.25}
MAX_COWORKERS = 6            # compañeros considerados por mes (muestra)
EPS_ATTRACT = 0.7            # distancia (en el plano 2D) por debajo de la cual se atrae
EPS_REPEL = 1.3              # distancia por encima de la cual se repele
REPULSION = 0.25             # fuerza relativa de la repulsión
SOCIAL_RATE = 0.25           # paso de la influencia social (× susceptibilidad)
ANCHOR_RATE = 0.08           # tirón mensual hacia el ancla
NOISE = 0.015                # deriva aleatoria mensual

# --- experiencia económica -------------------------------------------------------------
SHOCK_LAYOFF = {"sat": -0.15, "trust": -0.05, "econ": -0.06}
SHOCK_HIRED = {"sat": 0.06, "trust": 0.02, "econ": 0.05}   # simétrico al despido: sin deriva
SHOCK_EVICTION = {"sat": -0.20, "trust": -0.10, "econ": -0.06}
SHOCK_NONRENEWAL = {"sat": -0.10, "trust": -0.04, "econ": -0.04}   # el casero no renueva
TAX_ECON = 1.5               # Δ tipo efectivo de IRPF por cambio de escala → eje económico
INCOME_SAT_LOSS = 0.6        # caída relativa de la renta neta real → satisfacción (−10 % → −0,06)
INCOME_SAT_GAIN = 0.3        # subida relativa (la mitad: aversión a la pérdida)
INCOME_FLOOR = 300.0         # €/mes reales: base mínima para calcular la variación relativa
INCOME_MAX_CHANGE = 0.6      # tope de la variación relativa considerada en un mes
SOCIOTROPIC_UNEMPLOYMENT = 1.5   # Δ paro nacional (mes a mes) → satisfacción de todos
SAT_REVERSION = 0.03         # vuelta mensual de la satisfacción a su nivel habitual
RADICALIZATION = 0.012       # deriva hacia los extremos si la satisfacción es muy baja

# --- difusión por redes ----------------------------------------------------------------
CAMPAIGN_WEIGHT = 1.0        # peso de un emisor en campaña para sus seguidores (× intensidad);
                             # una cuenta seguida normal pesa TIE_WEIGHT["red_social"] = 0,25

# --- distribución inicial (calibrada para parecerse a la autoubicación del CIS: media ≈ 4,7,
#     desviación ≈ 2, tras el rodaje) ----------------------------------------------------
LR_SD = 0.36                 # identidad izquierda–derecha compartida por los dos ejes
AXIS_SD = 0.36               # componente propia de cada eje
ECON_OFFSET = -0.14
CULT_OFFSET = -0.22
SQUASH = 1.25               # escala antes de la tanh
BURN_IN_MONTHS = 36          # rodaje antes del mes 0: la sociedad llega a su equilibrio

REGION_ECON = {"Madrid": 0.10, "Cataluña": -0.05, "País Vasco": -0.08, "Andalucía": -0.06,
               "Extremadura": -0.06, "Asturias": -0.08, "Navarra": -0.03, "Murcia": 0.05,
               "C. Valenciana": 0.02, "Castilla y León": 0.05}
REGION_CULT = {"Cataluña": -0.18, "País Vasco": -0.22, "Navarra": -0.08, "Asturias": -0.06,
               "Madrid": 0.05, "Castilla y León": 0.10, "Murcia": 0.12, "Castilla-La Mancha": 0.08,
               "Andalucía": 0.0, "La Rioja": 0.08, "Ceuta y Melilla": 0.15}
INTEREST_CULT = {"religión": 0.30, "toros": 0.22, "motor": 0.05, "arte": -0.10, "lectura": -0.06,
                 "naturaleza": -0.04, "redes sociales": -0.04}


def cis_scale(econ: np.ndarray, cult: np.ndarray) -> np.ndarray:
    """Equivalente a la autoubicación del CIS (1 = extrema izquierda, 10 = extrema derecha)."""
    return np.clip(5.5 + 4.5 * (0.5 * econ + 0.5 * cult), 1, 10)


class BeliefModel:
    def __init__(self, persons: list[Person], seed: int):
        self.rng = np.random.default_rng([seed, BELIEF_SEED_SALT])
        self.n = 0
        cap = len(persons) * 2
        self.econ = np.zeros(cap)
        self.cult = np.zeros(cap)
        self.anchor_econ = np.zeros(cap)
        self.anchor_cult = np.zeros(cap)
        self.sat = np.zeros(cap)
        self.sat_base = np.zeros(cap)
        self.trust = np.zeros(cap)
        self.susc = np.zeros(cap)
        self.prev_status: dict[int, str] = {}
        self.prev_tenure: dict[int, str] = {}
        self.prev_gross: dict[int, float] = {}        # base del IRPF del mes anterior
        self.prev_tax_rate: dict[int, float] = {}     # tipo efectivo de esa base el mes anterior
        self.prev_income: dict[int, float] = {}       # renta neta regular real del mes anterior
        self.prev_unemployment: float | None = None
        self.seed = seed
        self.campaigns: list[dict] = []          # difusión por redes (ver add_campaign)
        self.follower_rank: list[int] = []       # ids por nº de seguidores (lo fija simulation.run)
        wealth = np.array([max(1.0, p.balance) for p in persons])
        self._wealth_mu, self._wealth_sd = float(np.log(wealth).mean()), float(np.log(wealth).std() or 1)
        for p in persons:
            self._add(p)

    # ------------------------------------------------------------------ perfil → ancla
    def _ensure(self, pid: int) -> None:
        if pid < len(self.econ):
            return
        grow = max(pid + 1, len(self.econ) * 2) - len(self.econ)
        for name in ("econ", "cult", "anchor_econ", "anchor_cult", "sat", "sat_base", "trust", "susc"):
            setattr(self, name, np.concatenate([getattr(self, name), np.zeros(grow)]))

    def _anchor(self, p: Person) -> tuple[float, float]:
        r = self.rng
        zw = (np.log(max(1.0, p.balance)) - self._wealth_mu) / self._wealth_sd
        # identidad izquierda–derecha común a los dos ejes (correlación entre ejes ≈ 0,6)
        lr = r.normal(0, LR_SD)
        econ = (lr + 0.12 * np.clip(zw, -2.5, 2.5)
                + (0.20 if p.firm_owned is not None else 0.0)
                + (0.12 if p.properties else 0.0)
                - (0.10 if p.status == PARADO else 0.0)
                - (0.08 if (p.employer or "").startswith("GOV:") else 0.0)
                - (0.05 if p.tenure == "alquiler" else 0.0)
                + REGION_ECON.get(p.region, 0.0)
                + ECON_OFFSET + r.normal(0, AXIS_SD))
        cult = (lr + 0.011 * (p.age - 48)
                - {"superior": 0.14, "media": 0.0, "basica": -0.08}.get(p.education, 0.0)
                + (0.05 if p.sex == "hombre" else -0.02)
                + REGION_CULT.get(p.region, 0.0)
                + sum(INTEREST_CULT.get(i, 0.0) for i in p.interests)
                + CULT_OFFSET + r.normal(0, AXIS_SD))
        # compresión suave (sin acumular gente en el borde ±1)
        return float(np.tanh(econ * SQUASH)), float(np.tanh(cult * SQUASH))

    def _add(self, p: Person) -> None:
        self._ensure(p.id)
        i = p.id
        ae, ac = self._anchor(p)
        self.anchor_econ[i], self.anchor_cult[i] = ae, ac
        self.econ[i] = np.clip(ae + self.rng.normal(0, 0.05), -1, 1)
        self.cult[i] = np.clip(ac + self.rng.normal(0, 0.05), -1, 1)
        self.sat_base[i] = float(np.clip(0.45 + self.rng.normal(0, 0.12) - (0.08 if p.status == PARADO else 0), 0.05, 0.95))
        self.sat[i] = self.sat_base[i]
        self.trust[i] = float(np.clip(0.45 + 0.003 * (p.age - 45) + self.rng.normal(0, 0.12), 0.05, 0.95))
        heavy = "redes sociales" in p.interests
        self.susc[i] = float(np.clip(0.30 + (0.15 if p.age < 30 else 0.0) + (0.10 if heavy else 0.0)
                                     - (0.10 if p.age > 65 else 0.0) + self.rng.normal(0, 0.06), 0.05, 0.7))
        self.n = max(self.n, i + 1)

    # ------------------------------------------------------------------ difusión por redes
    def resolve_emitters(self, action: dict) -> list[int]:
        """Emisores de una campaña en esta semilla.

        En la semilla de referencia (la que se usó al elegirlos en el editor) son esas personas.
        Con otra semilla la población es otra, así que se toma a quien ocupa el mismo puesto en
        el ranking de seguidores: se conserva el alcance de la campaña, no la identidad.
        """
        ids = [int(i) for i in action.get("personas", [])]
        ref = action.get("semilla_ref")
        ranks = action.get("rangos")
        if ref is None or int(ref) == self.seed or not ranks or not self.follower_rank:
            return ids
        return [self.follower_rank[min(int(r), len(self.follower_rank) - 1)] for r in ranks]

    def add_campaign(self, action: dict, month: int) -> list[int]:
        emitters = self.resolve_emitters(action)
        dur = action.get("duracion_meses")
        self.campaigns.append({
            "emisores": emitters, "econ": float(np.clip(action["econ"], -1, 1)),
            "cult": float(np.clip(action["cult"], -1, 1)),
            "peso": CAMPAIGN_WEIGHT * float(action.get("intensidad", 1.0)),
            "desde": month, "hasta": None if dur in (None, "") else month + int(dur)})
        return emitters

    def _active_campaigns(self, month: int) -> list[dict]:
        return [c for c in self.campaigns
                if c["desde"] <= month and (c["hasta"] is None or month < c["hasta"])]

    def _pin(self, campaigns: list[dict], persons: list[Person]) -> None:
        for c in campaigns:
            for i in c["emisores"]:
                if i < len(persons) and persons[i].alive and i < len(self.econ):
                    self.econ[i], self.cult[i] = c["econ"], c["cult"]

    # ------------------------------------------------------------------ paso mensual
    def burn_in(self, eco, follows, links) -> None:
        """Rodaje sin shocks antes del mes 0, para que la distribución de partida sea estable."""
        for _ in range(BURN_IN_MONTHS):
            self.step(eco, follows, links, shocks=False)
        self.prev_unemployment = None

    def step(self, eco, follows: dict[int, list[int]], links: dict[int, list[tuple[int, str]]],
             shocks: bool = True) -> None:
        persons = eco.persons
        for p in persons[self.n:]:
            if p.alive:
                self._add(p)
        alive = [p for p in persons if p.alive]
        ids = np.array([p.id for p in alive])
        # campañas de difusión (no durante el rodaje): el emisor se fija en su mensaje
        campaigns = self._active_campaigns(eco.month) if shocks else []
        self._pin(campaigns, persons)
        boost: dict[int, float] = {}
        for c in campaigns:
            for i in c["emisores"]:
                boost[i] = max(boost.get(i, 0.0), c["peso"])
        x0e, x0c = self.econ.copy(), self.cult.copy()

        # compañeros de trabajo (por empleador, este mes)
        by_employer: dict[str, list[int]] = {}
        for p in alive:
            if p.employer:
                by_employer.setdefault(p.employer, []).append(p.id)

        # paro nacional → componente «sociotrópica»
        active = sum(p.status in (EMPLEADO, PARADO) for p in alive)
        u = sum(p.status == PARADO for p in alive) / max(1, active)
        du = 0.0 if self.prev_unemployment is None else u - self.prev_unemployment
        self.prev_unemployment = u

        de = np.zeros_like(self.econ)
        dc = np.zeros_like(self.cult)
        for p in alive:
            i = p.id
            neigh: list[tuple[int, float]] = []
            for j, kind in links.get(i, []):
                if kind in TIE_WEIGHT and persons[j].alive:
                    neigh.append((j, TIE_WEIGHT[kind]))
            if p.employer:
                mates = [j for j in by_employer.get(p.employer, []) if j != i]
                if len(mates) > MAX_COWORKERS:
                    mates = list(self.rng.choice(mates, size=MAX_COWORKERS, replace=False))
                neigh += [(j, TIE_WEIGHT["trabajo"]) for j in mates]
            neigh += [(j, boost.get(j, TIE_WEIGHT["red_social"])) for j in follows.get(i, [])
                      if persons[j].alive]

            pull_e = pull_c = tot = 0.0
            for j, w in neigh:
                ve, vc = x0e[j] - x0e[i], x0c[j] - x0c[i]
                dist = (ve * ve + vc * vc) ** 0.5
                if dist < EPS_ATTRACT:
                    pull_e += w * ve; pull_c += w * vc; tot += w
                elif dist > EPS_REPEL:
                    pull_e -= REPULSION * w * ve / dist * 0.3
                    pull_c -= REPULSION * w * vc / dist * 0.3
                    tot += REPULSION * w
            if tot > 0:
                de[i] += SOCIAL_RATE * self.susc[i] * pull_e / tot
                dc[i] += SOCIAL_RATE * self.susc[i] * pull_c / tot

            # experiencia económica propia
            if not shocks:
                continue
            prev = self.prev_status.get(i)
            if prev == EMPLEADO and p.status == PARADO:
                self._shock(i, SHOCK_LAYOFF, de)
            elif prev == PARADO and p.status == EMPLEADO:
                self._shock(i, SHOCK_HIRED, de)
            if p.left_home_month == eco.month:
                if p.left_home_reason == "desahucio":
                    self._shock(i, SHOCK_EVICTION, de)
                elif p.left_home_reason == "fin_contrato":
                    self._shock(i, SHOCK_NONRENEWAL, de)
            same = prev == p.status
            # escala de IRPF: tipo de hoy sobre la base del mes pasado (aísla el cambio de política)
            g0 = self.prev_gross.get(i, 0.0)
            if same and g0 > 0:
                d = irpf_annual(g0 * 12, eco.params) / (g0 * 12) - self.prev_tax_rate[i]
                if abs(d) > 1e-4:
                    de[i] += TAX_ECON * d
            gross = p.gross_salary if p.status == EMPLEADO else (p.pension if p.status == JUBILADO else 0.0)
            self.prev_gross[i] = gross
            self.prev_tax_rate[i] = irpf_annual(gross * 12, eco.params) / (gross * 12) if gross > 0 else 0.0
            # renta neta regular real (nómina, pensión, prestación o IMV)
            income = p.regular_income_month / eco.price_index
            if same and i in self.prev_income:
                rel = (income - self.prev_income[i]) / max(self.prev_income[i], INCOME_FLOOR)
                rel = float(np.clip(rel, -INCOME_MAX_CHANGE, INCOME_MAX_CHANGE))
                if abs(rel) > 1e-3:
                    self.sat[i] += (INCOME_SAT_LOSS if rel < 0 else INCOME_SAT_GAIN) * rel
            self.prev_income[i] = income
            self.prev_status[i], self.prev_tenure[i] = p.status, p.tenure

        # aplicar: social + ancla + ruido + radicalización por insatisfacción
        e, c = self.econ[ids], self.cult[ids]
        e = e + de[ids] + ANCHOR_RATE * (self.anchor_econ[ids] - e) + self.rng.normal(0, NOISE, len(ids))
        c = c + dc[ids] + ANCHOR_RATE * (self.anchor_cult[ids] - c) + self.rng.normal(0, NOISE, len(ids))
        angry = self.sat[ids] < 0.25
        e[angry] += RADICALIZATION * np.sign(e[angry])
        c[angry] += RADICALIZATION * np.sign(c[angry])
        self.econ[ids], self.cult[ids] = np.clip(e, -1, 1), np.clip(c, -1, 1)
        self._pin(campaigns, persons)

        s = self.sat[ids] - SOCIOTROPIC_UNEMPLOYMENT * du
        s += SAT_REVERSION * (self.sat_base[ids] - s)
        self.sat[ids] = np.clip(s, 0, 1)
        t = self.trust[ids] + 0.03 * (self.sat[ids] - 0.5)
        self.trust[ids] = np.clip(t, 0, 1)

    def _shock(self, i: int, shock: dict[str, float], de: np.ndarray) -> None:
        self.sat[i] = float(np.clip(self.sat[i] + shock.get("sat", 0.0), 0, 1))
        self.trust[i] = float(np.clip(self.trust[i] + shock.get("trust", 0.0), 0, 1))
        de[i] += shock.get("econ", 0.0)

    # ------------------------------------------------------------------ salidas
    def rows(self, persons: list[Person], month: int) -> list[tuple]:
        return [(month, p.id, round(float(self.econ[p.id]), 4), round(float(self.cult[p.id]), 4),
                 round(float(self.sat[p.id]), 4), round(float(self.trust[p.id]), 4))
                for p in persons if p.alive]

    def summary(self, persons: list[Person], edges: list[tuple[int, int]]) -> dict:
        ids = np.array([p.id for p in persons if p.alive])
        e, c = self.econ[ids], self.cult[ids]
        cis = cis_scale(e, c)
        alive = set(ids.tolist())
        pairs = np.array([(a, b) for a, b in edges if a in alive and b in alive]) if edges else np.empty((0, 2))
        homophily = float(np.corrcoef(self.cult[pairs[:, 0]], self.cult[pairs[:, 1]])[0, 1]) \
            if len(pairs) > 10 else 0.0

        def bimodality(x: np.ndarray) -> float:
            # coeficiente de bimodalidad de Sarle: > 0,555 sugiere dos modas
            n = len(x)
            s, k = float(((x - x.mean()) ** 3).mean() / x.std() ** 3), float(((x - x.mean()) ** 4).mean() / x.std() ** 4 - 3)
            return (s * s + 1) / (k + 3 * (n - 1) ** 2 / ((n - 2) * (n - 3)))

        return {
            "ideologia_econ_media": round(float(e.mean()), 4),
            "ideologia_cult_media": round(float(c.mean()), 4),
            "ideologia_cis_media": round(float(cis.mean()), 3),
            "ideologia_dispersion": round(float(np.sqrt(e.var() + c.var())), 4),
            "ideologia_extremos": round(float(((cis <= 2.5) | (cis >= 8.5)).mean()), 4),   # 1–2 o 9–10
            "ideologia_bimodalidad": round(bimodality(0.5 * e + 0.5 * c), 4),
            "ideologia_izquierda": round(float((cis < 4.5).mean()), 4),
            "ideologia_derecha": round(float((cis > 6.5).mean()), 4),
            "homofilia_ideologica": round(homophily, 4),
            "satisfaccion_gobierno": round(float(self.sat[ids].mean()), 4),
            "confianza_institucional": round(float(self.trust[ids].mean()), 4),
        }
