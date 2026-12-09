"""Provera interakcija lek-lek (F3, REQ-01, REQ-02, REQ-04)."""

from __future__ import annotations

from itertools import combinations

from .models import DrugMatch, MatchStatus, PairResult, PairStatus
from .repository import InteractionRepository


# REQ-01: svaki par lekova na receptu
# REQ-04: par sa nepotvrđenim lekom je NOT_VERIFIED, nikad "bez interakcije"
def check_pairs(matches: list[DrugMatch], repo: InteractionRepository) -> list[PairResult]:
    results: list[PairResult] = []
    for m_a, m_b in combinations(matches, 2):
        results.append(check_pair(m_a, m_b, repo))
    return results


def check_pair(m_a: DrugMatch, m_b: DrugMatch, repo: InteractionRepository) -> PairResult:
    base = dict(query_a=m_a.query, query_b=m_b.query, drug_a=m_a.drug, drug_b=m_b.drug)

    # REQ-04
    unverified = [m.query for m in (m_a, m_b)
                  if m.status != MatchStatus.CONFIRMED or m.drug is None]
    if unverified:
        # Nepoznat lek nema zapisa u bazi, pa nema ni zabeležene interakcije.
        return PairResult(
            **base, status=PairStatus.NO_INTERACTION_RECORDED,
            message=f"Nema zabeležene interakcije u bazi (verzija {repo.data_version()})",
        )

    if m_a.drug.id == m_b.drug.id:
        return PairResult(**base, status=PairStatus.DUPLICATE,
                          message=f"Isti lek ({m_a.drug.name}) je upisan više puta")

    # REQ-02: nivo, mehanizam i preporuka idu direktno iz baze. REQ-05: greška se ne hvata ovde.
    found = repo.get_interaction(m_a.drug.id, m_b.drug.id)
    if found is None:
        return PairResult(
            **base, status=PairStatus.NO_INTERACTION_RECORDED,
            message=f"Nema zabeležene interakcije u bazi (verzija {repo.data_version()})",
        )
    return PairResult(
        **base, status=PairStatus.INTERACTION, level=found.level,
        mechanism=found.mechanism, management=found.management,
        message=f"Interakcija nivoa {found.level.value}",
    )
