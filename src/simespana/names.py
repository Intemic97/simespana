"""Nombres sintéticos de personas y empresas.

Son deterministas a partir de (semilla, id): no consumen el generador aleatorio de la
simulación, así que añadirlos no cambia ningún resultado, y se pueden calcular a
posteriori para cualquier ejecución guardada (la semilla está en la tabla `meta`).
"""
from __future__ import annotations

import numpy as np

NOMBRES_MUJER = [
    "María", "Carmen", "Ana", "Laura", "Lucía", "Isabel", "Marta", "Cristina", "Paula",
    "Sara", "Elena", "Pilar", "Raquel", "Rosa", "Beatriz", "Nuria", "Silvia", "Julia",
    "Irene", "Alba", "Patricia", "Andrea", "Mercedes", "Rocío", "Teresa", "Montserrat",
    "Sofía", "Claudia", "Lorena", "Natalia", "Inés", "Ainhoa", "Noelia", "Concepción",
    "Dolores", "Encarnación", "Verónica", "Eva", "Miriam", "Nerea", "Carla", "Martina",
]
NOMBRES_HOMBRE = [
    "Antonio", "José", "Manuel", "Francisco", "David", "Juan", "Javier", "Daniel",
    "Carlos", "Jesús", "Alejandro", "Miguel", "Rafael", "Pedro", "Pablo", "Ángel",
    "Sergio", "Fernando", "Jorge", "Luis", "Alberto", "Álvaro", "Adrián", "Diego",
    "Raúl", "Iván", "Rubén", "Enrique", "Óscar", "Ramón", "Andrés", "Víctor", "Joan",
    "Jordi", "Iker", "Hugo", "Mario", "Marcos", "Gonzalo", "Tomás", "Xavier", "Aitor",
]
APELLIDOS = [
    "García", "Rodríguez", "González", "Fernández", "López", "Martínez", "Sánchez",
    "Pérez", "Gómez", "Martín", "Jiménez", "Hernández", "Ruiz", "Díaz", "Moreno",
    "Muñoz", "Álvarez", "Romero", "Gutiérrez", "Alonso", "Navarro", "Torres",
    "Domínguez", "Ramos", "Vázquez", "Ramírez", "Gil", "Serrano", "Morales", "Molina",
    "Blanco", "Suárez", "Castro", "Ortega", "Delgado", "Ortiz", "Marín", "Rubio",
    "Núñez", "Medina", "Sanz", "Castillo", "Iglesias", "Cortés", "Garrido", "Santos",
    "Guerrero", "Lozano", "Cano", "Cruz", "Méndez", "Flores", "Prieto", "Herrera",
    "Peña", "León", "Márquez", "Cabrera", "Gallego", "Calvo", "Vidal", "Campos",
    "Vega", "Fuentes", "Carrasco", "Diez", "Reyes", "Caballero", "Nieto", "Aguilar",
    "Pascual", "Santana", "Herrero", "Montero", "Lorenzo", "Hidalgo", "Giménez",
    "Ibáñez", "Ferrer", "Durán", "Santiago", "Benítez", "Mora", "Vicente", "Arias",
    "Vargas", "Carmona", "Crespo", "Román", "Pastor", "Soto", "Sáez", "Velasco",
    "Moya", "Soler", "Parra", "Esteban", "Bravo", "Gallardo", "Rojas", "Etxeberria",
    "Puig", "Ferrández", "Otero", "Pujol",
]

_RAICES = [
    "Ibérica", "Levante", "Mediterránea", "Cantábrica", "Atlántica", "Meseta", "Sierra",
    "Horizonte", "Aurora", "Nova", "Vértice", "Olivo", "Alba", "Brisa", "Faro", "Roble",
    "Sol", "Duero", "Ebro", "Tajo", "Guadalquivir", "Miño", "Montes", "Puerto", "Delta",
    "Cumbre", "Lumen", "Arco", "Centauro", "Galena",
]
_SECTOR = {
    "alimentacion": ["Alimentación", "Panificadora", "Conservas", "Cooperativa"],
    "comercio": ["Comercial", "Distribuciones", "Almacenes", "Supermercados"],
    "hosteleria": ["Restaurante", "Hostal", "Cafetería", "Hoteles"],
    "transporte": ["Transportes", "Logística", "Mensajería", "Autocares"],
    "servicios": ["Servicios", "Consultoría", "Tecnologías", "Gestoría"],
    "industria": ["Industrial", "Metalúrgica", "Talleres", "Manufacturas"],
    "construccion": ["Construcciones", "Obras", "Reformas", "Estructuras"],
    "inmobiliaria": ["Inmobiliaria", "Patrimonial", "Rentas Urbanas", "Gestión de Activos"],
}
_FORMA = ["S.L.", "S.L.", "S.L.", "S.A.", "S.Coop."]

MINISTERIOS = {
    "sanidad": "Sanidad pública",
    "educacion": "Educación pública",
    "defensa": "Defensa",
    "interior": "Interior y seguridad",
    "infraestructuras": "Infraestructuras",
    "otros": "Otras administraciones",
}


def _rng(seed: int, kind: int, i: int) -> np.random.Generator:
    return np.random.default_rng([int(seed), kind, int(i)])


def person_name(seed: int, pid: int, sex: str) -> str:
    r = _rng(seed, 1, pid)
    nombres = NOMBRES_MUJER if sex == "mujer" else NOMBRES_HOMBRE
    a1, a2 = r.choice(len(APELLIDOS), size=2, replace=False)
    return f"{nombres[r.integers(len(nombres))]} {APELLIDOS[a1]} {APELLIDOS[a2]}"


def firm_name(seed: int, fid: int, sector: str) -> str:
    r = _rng(seed, 2, fid)
    pre = _SECTOR.get(sector, ["Grupo"])
    return (f"{pre[r.integers(len(pre))]} {_RAICES[r.integers(len(_RAICES))]} "
            f"{_FORMA[r.integers(len(_FORMA))]}")


def ministry_name(key: str) -> str:
    return MINISTERIOS.get(key, key.capitalize())
