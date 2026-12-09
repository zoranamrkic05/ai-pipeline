# Plan razvoja softvera – Bezbedan recept (IEC 62304 5.1)

## Namena i klasa
Podrška lekaru pri proveri interakcija lekova na receptu (namena u `compliance.yaml`).
Klasa bezbednosti softvera: **C** (obrazloženje u `compliance.yaml`, opasnosti u `risks.md`).

## Model životnog ciklusa
Iterativni razvoj u kratkim ciklusima. Svaka izmena prolazi isti tok:

1. **Zahtev** – nov ili izmenjen zahtev u `requirements.md` (ID, opis, kriterijum prihvatanja).
2. **Rizik** – procena uticaja na opasnosti u `risks.md`; nova opasnost dobija meru (zahtev).
3. **Implementacija** – u posebnoj git grani; kod nosi oznaku `# REQ-xx`. Kod može da piše AI asistent
   uz pravila iz `CLAUDE.md`; poreklo se navodi u commitu (`Co-Authored-By` ili `AI-Assisted: no`).
4. **Verifikacija** – testovi sa markerom `@pytest.mark.req("REQ-xx")`; golden testovi prema DDInter 2.0
   (očekivanja iz sirovih CSV fajlova, nezavisno od koda aplikacije).
5. **Pregled** – pull request: Claude review agent daje nalaz po checklist-u, a čovek (ne autor) odobrava.
6. **Integracija** – CI pokreće testove i `medcomply check`; pala kritična kontrola blokira merge.
7. **Puštanje** – verzija u `pyproject.toml`, unos u `CHANGELOG.md` sa poznatim anomalijama, paket dokaza
   (JSON/HTML izveštaj) se čuva kao artefakt CI-ja.

## Isporučevine
Katalog zahteva, analiza rizika, kod, testovi i rezultati (`build/test_results.json`), traceability
matrica, SBOM (`requirements.lock`), izveštaj usklađenosti, dokumenti u `docs/`.

## Traceability
Zahtev → kod (oznake) → test (marker) → rezultat → rizik; matricu automatski pravi `medcomply check --html`.

## Upravljanje konfiguracijom (pogl. 8)
Sav kod, podaci (DDInter CSV sa oznakom `DATA_VERSION`), konfiguracija i dokumenti su u git-u.
Spoljne biblioteke (SOUP) su zaključane u `requirements.lock` i proveravaju se na ranjivosti.

## Rešavanje problema (pogl. 9)
Postupak je opisan u `docs/resavanje-problema.md`.

## Standardi i alati
Python 3.12 (CI), pytest, SQLite, FastAPI; pravila kodiranja u `CLAUDE.md` (bez tihog gutanja grešaka,
odsustvo podataka nikad nije „bezbedno“, nivo rizika se ne menja).
