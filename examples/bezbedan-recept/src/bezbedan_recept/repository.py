"""Sloj pristupa podacima. Logika ne zna da li je izvor DDInter, DrugBank ili nešto treće –
dovoljno je implementirati InteractionRepository."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Protocol

from .models import Drug, FoodInteraction, Interaction, Severity


class DataSourceError(RuntimeError):
    """REQ-05: svaka greška izvora podataka zaustavlja proveru. Nikad se ne guta."""


class InteractionRepository(Protocol):
    def data_version(self) -> str: ...
    def metadata(self) -> dict[str, str]: ...
    def get_drug(self, drug_id: str) -> Drug | None: ...
    def find_exact(self, name_norm: str) -> list[Drug]: ...
    def find_synonym(self, name_norm: str) -> Drug | None: ...
    def all_names(self) -> list[tuple[str, Drug]]: ...
    def get_interaction(self, id_a: str, id_b: str) -> Interaction | None: ...
    def get_food_interactions(self, drug_id: str) -> list[FoodInteraction]: ...


class SQLiteRepository:
    # REQ-05
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise DataSourceError(f"Baza interakcija ne postoji: {self.db_path}")
        try:
            uri = f"file:{self.db_path.as_posix()}?mode=ro"
            self._con = sqlite3.connect(uri, uri=True, check_same_thread=False)
            self._con.row_factory = sqlite3.Row
            self._version = self._query_one("SELECT value FROM meta WHERE key='data_version'")
        except sqlite3.Error as exc:
            raise DataSourceError(f"Ne mogu da otvorim bazu {self.db_path}: {exc}") from exc
        if self._version is None:
            raise DataSourceError("Baza nema verziju podataka (meta.data_version)")
        self._names_cache: list[tuple[str, Drug]] | None = None

    # REQ-05: svi upiti idu kroz ove dve metode, koje grešku pretvaraju u DataSourceError
    def _query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        try:
            return self._con.execute(sql, params).fetchall()
        except sqlite3.Error as exc:
            raise DataSourceError(f"Greška u upitu nad bazom interakcija: {exc}") from exc

    def _query_one(self, sql: str, params: tuple = ()):
        rows = self._query(sql, params)
        return rows[0][0] if rows else None

    def close(self) -> None:
        self._con.close()

    def data_version(self) -> str:
        return self._version

    # REQ-09: verzija i izvor podataka se prikazuju uz svaki rezultat
    def metadata(self) -> dict[str, str]:
        rows = self._query("SELECT key, value FROM meta ORDER BY key")
        return {r["key"]: r["value"] for r in rows}

    @staticmethod
    def _drug(row) -> Drug:
        return Drug(id=row["id"], name=row["name"], atc=row["atc"])

    def get_drug(self, drug_id: str) -> Drug | None:
        rows = self._query("SELECT id, name, atc FROM drugs WHERE id=?", (drug_id,))
        return self._drug(rows[0]) if rows else None

    def find_exact(self, name_norm: str) -> list[Drug]:
        """Svi lekovi sa tim normalizovanim nazivom (može ih biti više, npr. I-123 / I-131)."""
        rows = self._query("SELECT id, name, atc FROM drugs WHERE name_norm=? ORDER BY id", (name_norm,))
        return [self._drug(r) for r in rows]

    def find_synonym(self, name_norm: str) -> Drug | None:
        rows = self._query(
            "SELECT d.id, d.name, d.atc FROM synonyms s JOIN drugs d ON d.id=s.drug_id "
            "WHERE s.alias_norm=?", (name_norm,))
        return self._drug(rows[0]) if rows else None

    def all_names(self) -> list[tuple[str, Drug]]:
        if self._names_cache is None:
            rows = self._query(
                "SELECT name_norm AS n, id, name, atc FROM drugs "
                "UNION ALL SELECT s.alias_norm AS n, d.id, d.name, d.atc "
                "FROM synonyms s JOIN drugs d ON d.id=s.drug_id")
            self._names_cache = [(r["n"], self._drug(r)) for r in rows]
        return self._names_cache

    # REQ-01: par se traži kanonski (sortirano), pa A+B == B+A
    # REQ-02: nivo se vraća tačno kako je u bazi
    def get_interaction(self, id_a: str, id_b: str) -> Interaction | None:
        a, b = sorted((id_a, id_b))
        rows = self._query(
            "SELECT drug_a, drug_b, level, mechanism, management FROM ddi WHERE drug_a=? AND drug_b=?",
            (a, b))
        if not rows:
            return None
        r = rows[0]
        return Interaction(r["drug_a"], r["drug_b"], Severity(r["level"]), r["mechanism"], r["management"])

    def get_food_interactions(self, drug_id: str) -> list[FoodInteraction]:
        rows = self._query(
            "SELECT drug_id, food, level, description, management, source FROM food "
            "WHERE drug_id=? ORDER BY food", (drug_id,))
        return [FoodInteraction(**dict(r)) for r in rows]
