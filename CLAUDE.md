# Bezbedan recept – uputstvo za Claude

Hakaton projekat (First Aid, izazov 3). Modul za privatne klinike proverava interakcije
lekova na receptu (lek-lek, kao dodatak i lek-hrana), a razvija se kroz pipeline u kome
se svaki kod koji AI napiše testira prema DDInter 2.0 bazi. **Žiri ocenjuje pipeline
(50% ocene)**, a aplikacija je proizvod na kome ga pokazujemo. Rok: 10.12.2026. u 16h.

## Pokretanje

```
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"      # Linux/macOS: .venv/bin/python
.venv/Scripts/python scripts/import_ddinter.py       # data/ -> build/ddinter.db (~5 s)
.venv/Scripts/python -m pytest -q                    # svi testovi moraju proći
```

`build/` nije u git-u: posle kloniranja ili izmene `data/` ponovo pokreni uvoz.

## Struktura

- `requirements.md` – katalog kliničkih zahteva REQ-01 … REQ-08 i checklist za review. **Izvor istine za ponašanje.**
- `data/ddinter/` – sirovi DDInter CSV fajlovi (ATC grupe A, B, D, H, L, P, R, V). Ne menjati ručno.
- `data/synonyms.csv` – domaći/zaštićeni nazivi → generički naziv iz DDInter-a (npr. Brufen → Ibuprofen).
- `data/food_interactions.csv` – lek-hrana; zapisi `curated-demo` su ručno napisani i **nisu provereni** prema DDInter-u.
- `data/DATA_VERSION` – oznaka verzije podataka; baza čuva `oznaka+heš sadržaja CSV-a`.
- `src/bezbedan_recept/` – `importer` (CSV → SQLite), `repository` (jedini pristup podacima), `normalize` + `name_matching` (prepoznavanje naziva), `interactions` (parovi), `prescription` (provera/izdavanje), `audit`.
- `scripts/` – `download_ddinter.py`, `import_ddinter.py`, `generate_golden.py`.
- `tests/test_requirements.py` – ivični slučajevi nad **izmišljenim** lekovima iz `tests/fixtures/` (testira logiku).
- `tests/test_golden.py` + `tests/golden/golden_pairs.csv` – 550 parova iz pravog DDInter-a (testira medicinsku tačnost).

## Pravila za kod (obavezno)

1. **Svaka funkcija koja implementira zahtev nosi komentar `# REQ-xx`**, a svaki test marker
   `@pytest.mark.req("REQ-xx")`. Od toga zavisi traceability matrica.
2. **Odsustvo podataka nikad nije „bezbedno“.** Nepoznat ili nepotvrđen lek → `NOT_VERIFIED`.
   Ne uvoditi status tipa „SAFE“. Za poznate lekove bez zapisa piše se „nema zabeležene
   interakcije u verziji X“.
3. **Nivo rizika se ne menja.** Doslovno iz baze; `Unknown` nije blag nivo; kod konflikta važi najteži.
4. **Greške se ne gutaju.** Greška izvora podataka podiže `DataSourceError`; nema
   `except: return []` niti tihog preskakanja.
5. **A+B == B+A.** Parovi se čuvaju i traže kanonski (sortirani ID-jevi).
6. **Približna pretraga služi samo za prepoznavanje naziva**, nikad za proveru interakcija.
   Približan ili dvosmislen poklop → `NEEDS_CONFIRMATION`, lekar bira.
7. **Golden očekivanja dolaze iz sirovih CSV fajlova**, nikad iz koda aplikacije
   (`generate_golden.py` namerno ne importuje paket).
8. Sav pristup podacima ide kroz `repository.py`, da bi DDInter mogao da se zameni drugom bazom.
9. Ne menjaj test da bi prošao. Ako test pada, prvo proveri da li je kod pogrešan.

## Konvencije

- Tekst za korisnika i dokumentacija na srpskom (latinica); identifikatori u kodu na engleskom.
- Novi lek iz demoa: dodaj ga u `synonyms.csv`, ponovo pokreni uvoz i proveri da se nijedan
  sinonim ne prijavljuje kao „nije nađen“.
- Posle izmene `data/ddinter/`: ažuriraj `DATA_VERSION`, pokreni `generate_golden.py`, pa testove.
- Lokalno se golden testovi preskaču ako nema `build/ddinter.db`; u CI-ju (`CI` env) to je pad.

## Status (9.12.)

Gotovo: zahtevi, uvoz podataka, osnovna logika za REQ-01 … REQ-08, testovi (40, svi prolaze).

Čeka odluku mentora (da li je proizvod samo pipeline ili cela aplikacija), pa još nije rađeno:
GitHub Actions CI, Claude review agent, traceability izveštaj, API i ekran za lekara,
demo greška (REQ-04).

## Napomene

- DDInter licenca je CC BY-NC-SA 4.0 (nekomercijalno): u redu za prototip, za proizvod treba komercijalna baza.
- Preuzeti fajlovi imaju 160.235 različitih parova i 1.939 lekova (predlog navodi 302.516 / 2.310).
- Oko 30.000 parova ima nivo `Unknown`. Prikazuju se kao interakcija nepoznatog nivoa, bez blokade.
