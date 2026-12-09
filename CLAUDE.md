# medcomply – uputstvo za Claude

Hakaton projekat (First Aid, izazov 3). Rok: 10.12.2026. u 16h. **Žiri ocenjuje pipeline (50% ocene).**

Po odluci mentora (9.12.) proizvod je **framework/pipeline koji proverava da li bilo koji medicinski
softver ispunjava regulatorne zahteve** (IEC 62304, ISO 14971, GDPR, HIPAA, 21 CFR Part 11, AI SDLC)
i pravi dokaze za reviziju. Aplikacija „Bezbedan recept“ (interakcije lekova prema DDInter 2.0) je
**primer** na kome ga pokazujemo.

**Pre rada pročitaj [docs/PLAN.md](docs/PLAN.md)**: izabrane regulative, statusi, arhitektura, demo, redosled zadataka.

## Pokretanje

```
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev,review]" -e "examples/bezbedan-recept[dev]"   # Linux/macOS: .venv/bin/python
cd examples/bezbedan-recept && ../../.venv/Scripts/python scripts/import_ddinter.py && cd ../..
.venv/Scripts/python -m pytest -q                    # testovi frameworka + primera; svi moraju proći
.venv/Scripts/medcomply check examples/bezbedan-recept --html build/report.html   # izveštaj + traceability matrica
.venv/Scripts/medcomply lock examples/bezbedan-recept      # posle izmene zavisnosti primera (SBOM, requirements.lock)
.venv/Scripts/medcomply review examples/bezbedan-recept --base origin/main   # Claude review (traži ANTHROPIC_API_KEY)
.venv/Scripts/medcomply check examples/bezbedan-recept     # izveštaj usklađenosti za primer
cd examples/bezbedan-recept && ../../.venv/Scripts/uvicorn bezbedan_recept.api:app --reload   # ekran za lekara: http://127.0.0.1:8000
```

Redosled je bitan: prvo testovi (pišu `build/test_results.json` za trenutni commit), pa `medcomply check`.
Review agent se u CI-ju pokreće na svakom PR-u; za to repo mora imati secret `ANTHROPIC_API_KEY`.

`build/` nije u git-u: posle kloniranja ili izmene podataka primera ponovo pokreni uvoz.

### Pre-commit hook (obavezno, jednom po klonu)

```
git config core.hooksPath scripts/hooks
```

Pre svakog commita hook (`scripts/hooks/pre-commit` → `python -m medcomply.hooks pre-commit`) proverava
fajlove koji ulaze u commit: tajne (ključevi, lozinke, `.env`, `*.pem` …) i podatke o pacijentima (JMBG,
LBO, e-mail, telefon, CSV kolone tipa `jmbg`/`prezime`). Nalaz blokira commit; vrednost se ne ispisuje.
Hook koristi `.venv` iz korena repoa, pa venv mora postojati (koraci iznad).

- Ceo repo ručno (isto radi CI): `.venv/Scripts/python -m medcomply.hooks scan`.
- Nalaz je lažan (npr. dokumentacija formata)? Dodaj `medcomply: ignore` u taj red; broj izuzetih
  redova ide u izveštaj, pa ga revizor vidi. **Ne koristi `git commit --no-verify`** – CI ionako pada.
- Test podaci u kodu testova se sklapaju u runtime-u (npr. `"ana" + "@" + "gmail.com"`), da ni test
  fajl ne sadrži nešto što liči na pravi podatak (vidi `tests/test_checks_privacy.py`).

## Struktura

- `docs/PLAN.md` – plan projekta, odluke, redosled rada. **Izvor istine za pravac.**
- `src/medcomply/` – framework:
  - `profiles/*.yaml` – kontrole po regulativi (id, član standarda, ozbiljnost, način provere, ID provere);
  - `models.py`, `profiles.py`, `project.py`, `registry.py`, `engine.py`, `report.py`, `cli.py`;
  - `evidence.py` – čitanje dokaza (zahtevi, oznake, rezultati testova, rizici, git);
  - `checks/` – implementacije provera, registrovane pod ID-jem iz profila; `mapped.py` povezuje
    kontrole sa testovima zahteva (`settings.control_evidence`) i dokumentima (`settings.documents`);
  - `reviewer/` – Claude review agent (neuronski deo; savetuje, ne odlučuje);
  - `hooks.py` – pre-commit provere; `lock.py` – SBOM za Python projekte.
- `tests/` – testovi frameworka.
- `examples/bezbedan-recept/` – primer aplikacije:
  - `compliance.yaml` – koje profile primer koristi, klasa bezbednosti, putanje;
  - `requirements.md` – zahtevi (izvor istine za ponašanje aplikacije); `risks.md` – ISO 14971;
  - `docs/` – plan razvoja, arhitektura, DPIA, …; `CHANGELOG.md` (poznate anomalije); `requirements.lock`;
  - `src/bezbedan_recept/`, `tests/` (ivični slučajevi + 550 golden parova iz DDInter-a), `data/`, `scripts/`.

## Pravila za kod (obavezno)

Framework:
1. **Nikad „usklađeno“ bez dokaza.** Neimplementirana ili nepokrenuta provera → `NOT_VERIFIED`
   (provera koja nema kontekst baca `NotVerified` sa razlogom);
   greška u proveri → `ERROR` (nikad prolaz); organizaciona obaveza → `NEEDS_ATTESTATION` dok čovek
   ne potvrdi u `compliance/attestations.yaml`. Ne uvoditi status tipa „COMPLIANT“.
2. **Svaka kontrola navodi tačan član standarda** (`clause`). Ne izmišljaj članove; ako nisi siguran, napiši to u PR-u.
3. **Provera se registruje pod ID-jem iz profila** (`@register("security.no_secrets")`); profil i kod moraju da se slažu (test to proverava).
4. Framework ne zna ništa o konkretnoj aplikaciji – sve specifično ide u `compliance.yaml` projekta.
5. Ne tvrdimo sertifikaciju ni „medical grade“, nego „spremno za reviziju“ (vidi PLAN.md §1).

Primer aplikacije (važe i dalje):
6. Svaka funkcija koja implementira zahtev nosi `# REQ-xx`, svaki test `@pytest.mark.req("REQ-xx")`.
7. Odsustvo podataka nikad nije „bezbedno“ (`NOT_VERIFIED`, bez statusa „SAFE“). Nivo rizika doslovno iz baze; kod konflikta najteži.
8. Greške se ne gutaju (`DataSourceError`). A+B == B+A (kanonski parovi). Približna pretraga samo za nazive → `NEEDS_CONFIRMATION`.
9. Golden očekivanja dolaze iz sirovih CSV-ova, nikad iz koda aplikacije. Sav pristup podacima kroz `repository.py`.

Za sve:
10. Ne menjaj test da bi prošao. Ako test pada, prvo proveri da li je kod pogrešan.
11. U repo nikad ne idu tajne ni podaci pravih pacijenata (ni u test podacima, logovima, commitima).
12. Radi u svojoj grani i preko PR-a. **Commit koji menja primer** (`examples/…`) mora da navede
    `REQ-xx`, `RISK-xx` ili `#broj` problema, i **svaki commit** izjavljuje poreklo: trailer
    `Co-Authored-By: <AI model>` ili `AI-Assisted: no` (provere `trace.commit_references`, `ai.provenance`).

## Konvencije

- Tekst za korisnika i dokumentacija na srpskom (latinica); identifikatori u kodu na engleskom.
- Novi lek u demou: dodaj ga u `examples/bezbedan-recept/data/synonyms.csv` i ponovo pokreni uvoz.
- Posle izmene DDInter podataka: ažuriraj `DATA_VERSION`, pokreni `generate_golden.py`, pa testove.
- Lokalno se golden testovi preskaču ako nema `build/ddinter.db`; u CI-ju (`CI` env) to je pad.
- Claude API (review agent): model `claude-opus-5-5`, paket `anthropic`.

## Status (9.12.)

Gotovo: framework sa 7 profila (78 kontrola) i provere za traceability, testove, rizik, zaštitu podataka,
SOUP, dokumente, release i review; pre-commit hook; CI sa gate-om i paketom dokaza; Claude review agent.
Ekran za lekara (FastAPI + statični frontend, REQ-09 … REQ-11); kontrola pristupa i audit log povezani u
`settings.control_evidence`. Izveštaj za primer (lokalno): 32 PROŠLO, 20 POTREBNA POTVRDA, 7 NIJE PROVERENO, 0 PALO.
Od 7 otvorenih: 3 kontrole odobrenja PR-a prolaze tek u CI-ju (GitHub API); review agent čeka `ANTHROPIC_API_KEY`
(za sada ga ne plaćamo); rok čuvanja, prava lica i enkripcija aplikacija još ne podržava – namerno ostaju otvoreni.
Demo: PR #7 (`demo/ai-bug`) je **namerno crven i ne spaja se** – bag u REQ-04, CSV sa izmišljenim pacijentima,
commit bez REQ; scenario i rezervni snimci u `docs/DEMO.md` i `docs/demo/` (PR #9). README za žiri i
`docs/CINJENICE.md` (proverene brojke za prezentaciju) su gotovi.
Sledeće: proba demoa po `docs/DEMO.md`, prezentacija (treći član tima).

## Napomene

- DDInter licenca je CC BY-NC-SA 4.0 (nekomercijalno): u redu za prototip.
- DDInter fajlovi imaju 160.235 parova i 1.939 lekova (predlog navodi 302.516 / 2.310). Oko 30.000 parova je nivoa `Unknown`.
