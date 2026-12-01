"""Red social genérica (tipo Instagram, X o TikTok): grafo dirigido de seguidores.

Es la base de la fase 4 (difusión de ideas). Reglas:
  - Uso: la probabilidad de tener cuenta baja con la edad; quien tiene «redes sociales»
    entre sus intereses la usa siempre y sigue a más cuentas.
  - A quién sigue: popularidad («fama», muy desigual) × afinidad (intereses en común, edad
    parecida y, algo menos que en la amistad, la misma comunidad). Además sigue a buena
    parte de sus amigos que también usan redes.
  - Popularidad de cola larga: unas pocas cuentas acumulan muchos seguidores.

Usa su propio generador aleatorio (derivado de la semilla), así que añadir la red social
no cambia ningún resultado económico de la simulación.
"""
from __future__ import annotations

import numpy as np

from .config import INTERESTS
from .model import Person

SOCIAL_SEED_SALT = 4_242
MEAN_FOLLOWS = 5             # cuentas seguidas (sin contar amigos) por un usuario típico
FRIEND_FOLLOW_PROB = 0.7     # prob. de seguir a un amigo que también usa redes
_IDX = {k: i for i, k in enumerate(INTERESTS)}


def use_probability(age: float) -> float:
    for limit, prob in ((25, 0.95), (35, 0.9), (45, 0.82), (55, 0.7), (65, 0.55)):
        if age < limit:
            return prob
    return 0.35


class SocialNetwork:
    def __init__(self, persons: list[Person], friendships: list[tuple[int, int]], seed: int):
        self.rng = np.random.default_rng([seed, SOCIAL_SEED_SALT])
        self.users: set[int] = set()
        self.fame: dict[int, float] = {}
        self.followers: dict[int, int] = {}
        self.edges: list[tuple[int, int]] = []      # (seguidor, seguido)
        self._generate(persons, friendships)

    # ------------------------------------------------------------------ inicial
    def _new_user(self, p: Person) -> bool:
        if p.status == "fallecido":
            return False
        heavy = "redes sociales" in p.interests
        if not heavy and self.rng.random() >= use_probability(p.age):
            return False
        self.users.add(p.id)
        self.fame[p.id] = float(self.rng.lognormal(0.0, 1.3)) * (3.0 if heavy else 1.0) \
            * (1.4 if p.age < 35 else 1.0)
        self.followers.setdefault(p.id, 0)
        return True

    def _n_follows(self, p: Person) -> int:
        k = self.rng.lognormal(np.log(MEAN_FOLLOWS), 0.8) * (2.0 if "redes sociales" in p.interests else 1.0)
        return int(np.clip(round(k), 1, 200))

    def _affinity(self, p: Person, cand: list[Person], interests: np.ndarray, ages: np.ndarray,
                  regions: np.ndarray) -> np.ndarray:
        mine = np.zeros(len(INTERESTS))
        mine[[_IDX[i] for i in p.interests if i in _IDX]] = 1
        shared = interests @ mine
        w = np.array([self.fame[q.id] for q in cand])
        w *= (1.0 + 1.5 * shared) * np.exp(-np.abs(ages - p.age) / 12.0)
        w *= np.where(regions == p.region, 1.6, 1.0)
        return w

    def _generate(self, persons: list[Person], friendships: list[tuple[int, int]]) -> None:
        users = [p for p in persons if self._new_user(p)]
        if len(users) < 2:
            return
        interests = np.zeros((len(users), len(INTERESTS)))
        for row, q in enumerate(users):
            interests[row, [_IDX[i] for i in q.interests if i in _IDX]] = 1
        ages = np.array([q.age for q in users])
        regions = np.array([q.region for q in users])
        pos = {q.id: row for row, q in enumerate(users)}
        seen: set[tuple[int, int]] = set()

        def follow(a: int, b: int) -> None:
            if a != b and (a, b) not in seen:
                seen.add((a, b))
                self.edges.append((a, b))
                self.followers[b] = self.followers.get(b, 0) + 1

        for a, b in friendships:
            if a in pos and b in pos:
                if self.rng.random() < FRIEND_FOLLOW_PROB:
                    follow(a, b)
                if self.rng.random() < FRIEND_FOLLOW_PROB:
                    follow(b, a)
        for p in users:
            w = self._affinity(p, users, interests, ages, regions)
            w[pos[p.id]] = 0.0
            k = min(self._n_follows(p), int((w > 0).sum()))
            for j in self.rng.choice(len(users), size=k, replace=False, p=w / w.sum()):
                follow(p.id, users[j].id)

    # ------------------------------------------------------ nuevos adultos (18 años)
    def add_adult(self, p: Person, persons: list[Person]) -> list[tuple[int, int]]:
        """Alta de una persona que entra en la simulación; devuelve los nuevos seguimientos."""
        if not self._new_user(p):
            return []
        cand = [q for q in persons if q.id in self.users and q.id != p.id and q.status != "fallecido"]
        if not cand:
            return []
        interests = np.zeros((len(cand), len(INTERESTS)))
        for row, q in enumerate(cand):
            interests[row, [_IDX[i] for i in q.interests if i in _IDX]] = 1
        w = self._affinity(p, cand, interests, np.array([q.age for q in cand]),
                           np.array([q.region for q in cand]))
        k = min(self._n_follows(p), len(cand))
        new = [(p.id, cand[j].id) for j in self.rng.choice(len(cand), size=k, replace=False, p=w / w.sum())]
        for _, b in new:
            self.followers[b] = self.followers.get(b, 0) + 1
        self.edges.extend(new)
        return new
