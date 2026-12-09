"""Prepoznavanje naziva leka (F2, REQ-06).

Redosled: tačan generički naziv -> tabela sinonima -> vektorska pretraga.
Vektorska pretraga NIKAD ne potvrđuje lek sama: vraća kandidate i status
NEEDS_CONFIRMATION, pa lekar bira. Provera interakcija posle toga ide tačnim
lookup-om po ID-u leka – približna pretraga se ne koristi za bezbednosnu odluku.

Vektorski indeks je za sada indeks karakter-trigrama (kosinusna sličnost), bez
spoljnih zavisnosti. Interfejs `VectorIndex.search` je dovoljan da se kasnije
zameni embedding modelom + FAISS/pgvector.
"""

from __future__ import annotations

import math
from collections import Counter

from .models import Drug, DrugMatch, MatchStatus
from .normalize import normalize_name
from .repository import InteractionRepository

MIN_SIMILARITY = 0.45
MAX_CANDIDATES = 3


def _trigrams(text: str) -> Counter:
    padded = f"  {text} "
    return Counter(padded[i:i + 3] for i in range(len(padded) - 2))


class VectorIndex:
    def __init__(self, entries: list[tuple[str, Drug]]):
        self._entries = []
        for name, drug in entries:
            vec = _trigrams(name)
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self._entries.append((name, drug, vec, norm))

    def search(self, query_norm: str, k: int = MAX_CANDIDATES) -> list[tuple[float, Drug]]:
        q = _trigrams(query_norm)
        qn = math.sqrt(sum(v * v for v in q.values())) or 1.0
        best: dict[str, tuple[float, Drug]] = {}
        for _name, drug, vec, norm in self._entries:
            dot = sum(c * vec.get(t, 0) for t, c in q.items())
            score = dot / (qn * norm)
            if score > best.get(drug.id, (0.0, drug))[0]:
                best[drug.id] = (score, drug)
        ranked = sorted(best.values(), key=lambda x: (-x[0], x[1].id))
        return ranked[:k]


class DrugMatcher:
    def __init__(self, repo: InteractionRepository):
        self.repo = repo
        self._index: VectorIndex | None = None

    @property
    def index(self) -> VectorIndex:
        if self._index is None:
            self._index = VectorIndex(self.repo.all_names())
        return self._index

    # REQ-06
    def match(self, query: str) -> DrugMatch:
        norm = normalize_name(query)
        if not norm:
            return DrugMatch(query=query, status=MatchStatus.NOT_FOUND)

        exact = self.repo.find_exact(norm)
        if len(exact) > 1:
            # REQ-06: dvosmislen naziv se nikad ne razrešava tiho
            return DrugMatch(query=query, status=MatchStatus.NEEDS_CONFIRMATION,
                             candidates=exact, score=1.0)
        drug = exact[0] if exact else self.repo.find_synonym(norm)
        if drug is not None:
            return DrugMatch(query=query, status=MatchStatus.CONFIRMED, drug=drug, score=1.0)

        hits = [(s, d) for s, d in self.index.search(norm) if s >= MIN_SIMILARITY]
        if hits:
            return DrugMatch(
                query=query,
                status=MatchStatus.NEEDS_CONFIRMATION,  # nikad automatski CONFIRMED
                candidates=[d for _, d in hits],
                score=round(hits[0][0], 3),
            )
        return DrugMatch(query=query, status=MatchStatus.NOT_FOUND)

    # REQ-06: lekar potvrđuje izbor po ID-u leka
    def confirm(self, query: str, drug_id: str) -> DrugMatch:
        drug = self.repo.get_drug(drug_id)
        if drug is None:
            return DrugMatch(query=query, status=MatchStatus.NOT_FOUND)
        return DrugMatch(query=query, status=MatchStatus.CONFIRMED, drug=drug, score=1.0)
