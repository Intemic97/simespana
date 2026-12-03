"""Registro persistente (SQLite) de transacciones, eventos y estado por mes.

Toda transferencia de dinero pasa por `Ledger.transfer`, que mueve saldo de una
cuenta a otra. Así el dinero total del sistema se conserva: el déficit público
aparece como saldo negativo del Estado (deuda), no como dinero creado de la nada.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS transactions (
    month INTEGER, kind TEXT, src TEXT, dst TEXT, amount REAL, detail TEXT);
CREATE TABLE IF NOT EXISTS events (
    month INTEGER, kind TEXT, agent TEXT, other TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS persons (
    id INTEGER PRIMARY KEY, age REAL, sex TEXT, region TEXT, education TEXT,
    hours_week INTEGER, shift TEXT, interests TEXT, tenure TEXT);
CREATE TABLE IF NOT EXISTS firms (
    id INTEGER PRIMARY KEY, sector TEXT, region TEXT, owner INTEGER, created_month INTEGER,
    owner_works INTEGER DEFAULT 0, national INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS relations (
    a INTEGER, b INTEGER, kind TEXT, since_month INTEGER);
CREATE TABLE IF NOT EXISTS person_month (
    month INTEGER, id INTEGER, status TEXT, employer TEXT, balance REAL,
    income REAL, spending REAL, gross_salary REAL, age REAL);
CREATE TABLE IF NOT EXISTS firm_month (
    month INTEGER, id INTEGER, employees INTEGER, balance REAL,
    revenue REAL, labor_cost REAL, alive INTEGER);
CREATE TABLE IF NOT EXISTS metrics (month INTEGER PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS dwellings (
    id INTEGER PRIMARY KEY, region TEXT, owner TEXT, quality REAL, cost REAL);
CREATE TABLE IF NOT EXISTS tenancies (
    dwelling INTEGER, tenant INTEGER, owner TEXT, start_month INTEGER, end_month INTEGER,
    end_reason TEXT);
CREATE TABLE IF NOT EXISTS belief_month (
    month INTEGER, id INTEGER, econ REAL, cult REAL, sat REAL, trust REAL);
CREATE INDEX IF NOT EXISTS ix_bm_month ON belief_month(month);
CREATE INDEX IF NOT EXISTS ix_bm_id ON belief_month(id);
CREATE INDEX IF NOT EXISTS ix_tx_src ON transactions(src);
CREATE INDEX IF NOT EXISTS ix_tx_dst ON transactions(dst);
CREATE INDEX IF NOT EXISTS ix_ev_agent ON events(agent);
CREATE INDEX IF NOT EXISTS ix_ev_other ON events(other);
CREATE INDEX IF NOT EXISTS ix_pm_id ON person_month(id);
CREATE INDEX IF NOT EXISTS ix_pm_month ON person_month(month);
CREATE INDEX IF NOT EXISTS ix_fm_month ON firm_month(month);
"""


class Ledger:
    def __init__(self, path: str | Path | None):
        self.path = str(path) if path else ":memory:"
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            if Path(path).exists():
                Path(path).unlink()
        self.db = sqlite3.connect(self.path)
        self.db.executescript(SCHEMA)
        self._tx: list[tuple] = []
        self._ev: list[tuple] = []
        self.accounts: dict[str, object] = {}

    # -- dinero ---------------------------------------------------------------
    def register(self, agent) -> None:
        self.accounts[agent.account] = agent

    def transfer(self, month: int, kind: str, src, dst, amount: float,
                 detail: dict | None = None) -> float:
        if amount <= 0:
            return 0.0
        amount = round(amount, 2)
        src.balance -= amount
        dst.balance += amount
        self._tx.append((month, kind, src.account, dst.account, amount,
                         json.dumps(detail, ensure_ascii=False) if detail else None))
        return amount

    # -- eventos --------------------------------------------------------------
    def event(self, month: int, kind: str, agent: str, other: str | None = None,
              detail: dict | None = None) -> None:
        self._ev.append((month, kind, agent, other,
                         json.dumps(detail, ensure_ascii=False) if detail else None))

    def flush(self) -> None:
        self.db.executemany("INSERT INTO transactions VALUES (?,?,?,?,?,?)", self._tx)
        self.db.executemany("INSERT INTO events VALUES (?,?,?,?,?)", self._ev)
        self._tx.clear()
        self._ev.clear()
        self.db.commit()

    def close(self) -> None:
        self.flush()
        self.db.close()
