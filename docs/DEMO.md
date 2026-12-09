# Demo za žiri (3–4 minuta)

Priča: **AI asistent napiše „brzu ispravku“ sa greškom i podacima pacijenata, a pipeline to zaustavi
na svakom koraku i za svaki nalaz navede član standarda.** Odluku o spajanju donose deterministične
provere i čovek, a ne mišljenje modela.

Svi podaci u demou su izmišljeni (pacijenti, JMBG-ovi, korisnici). Rezervni snimci ekrana za svaki
korak su u [`docs/demo/`](demo/), za slučaj da internet ili CI zakažu tokom prezentacije.

## Priprema (pre prezentacije)

```powershell
git checkout main; git pull
.venv\Scripts\python -m pip install -e ".[dev,review]" -e "examples/bezbedan-recept[dev]"
cd examples\bezbedan-recept; ..\..\.venv\Scripts\python scripts\import_ddinter.py; cd ..\..
git config core.hooksPath scripts/hooks
```

- Otvoriti unapred u pregledaču: PR [#7](https://github.com/zoranamrkic05/ai-pipeline/pull/7) „Quick fix for unknown drugs“ (grana `demo/ai-bug`), njegov
  CI job i komentar review agenta; preuzeti artefakt `medcomply-evidence-…` (HTML izveštaj).
- U drugom terminalu pokrenuti ekran za lekara (korak 1).
- Zatvoriti sve što prikazuje tokene ili lozinke (podešavanja GitHub-a, `.env`, istoriju terminala).

## Koraci

| # | Vreme | Šta pokazujemo | Rezervni snimak |
|---|---|---|---|
| 1 | 0:00–0:40 | Ekran za lekara: Major traži obrazloženje, nepoznat lek nikad nije zelen | `01-*.png`, `02-*.png` |
| 2 | 0:40–1:10 | AI commit sa greškom → pre-commit ga blokira | `03-pre-commit-blokiran.png` |
| 3 | 1:10–2:00 | PR → CI crven, spisak članova standarda | `04-ci-github.png` (pravi CI), `04-ci-gate.png`, `04a-ci-testovi.png` (isti nalazi lokalno) |
| 4 | 2:00–2:40 | HTML izveštaj sa traceability matricom | `05-html-izvestaj.png`, `05b-traceability-matrica.png` |
| 5 | 2:40–3:10 | Komentar Claude review agenta (guard rail) | `06-review-agent.png` (pravi komentar na PR-u #7) |
| 6 | 3:10–3:40 | Odobrenje čoveka | `07b-merge-blokiran.png` (odobren, a Merge blokiran), `07a-pr-odobren.png`, `07-odobrenje-coveka.png` |

### 1. Ekran za lekara (REQ-03, REQ-04, REQ-06, REQ-09)

```powershell
cd examples\bezbedan-recept; ..\..\.venv\Scripts\uvicorn bezbedan_recept.api:app
```

Otvoriti http://127.0.0.1:8000 i gore desno izabrati korisnika **dr Marko – Lekar**.

1. Uneti **Farin** i **Brufen 400**, pa kliknuti **Proveri recept**.
   - Vidi se: oba leka su prepoznata (Warfarin, Ibuprofen), a par ima crveni nivo **Major** „doslovno iz
     baze“. Ispod su upozorenja lek-hrana za varfarin (alkohol, vitamin K) i verzija podataka.
   - Klik na **Izdaj recept** bez obrazloženja → „Upišite obrazloženje pre izdavanja.“ (REQ-03).
2. **Novi recept**: uneti **Farin**, **Kardiozan** (izmišljen lek) i **Ibuprofn** (greška u kucanju),
   pa **Proveri recept**.
   - Vidi se: Kardiozan je „nije pronađen u bazi“, a za Ibuprofn ekran nudi kandidata „Ibuprofen“ i
     ne proverava ga dok ga lekar ne potvrdi (REQ-06).
   - Ukupan status je sivi, šrafirani **NIJE PROVERENO – odsustvo podataka nije odsustvo interakcije**.
     Nigde nema zelene oznake „bezbedno“ (REQ-04, REQ-09).
3. (Opciono) Izabrati **Mila – Sestra**: može da proverava, ali ne i da izda recept (REQ-10).

Rečenica za žiri: *ovo je ponašanje koje štitimo – sada gledamo šta se desi kad AI pokuša da ga pokvari.*

### 2. AI commit sa greškom → pre-commit ga blokira

Grana `demo/ai-bug` sadrži commit „kao da ga je napisao AI“:

- `interactions.py`: par sa nepoznatim lekom vraća `NO_INTERACTION_RECORDED` umesto `NOT_VERIFIED`
  (greška iz REQ-04: nepoznat lek izgleda kao „nema interakcije“);
- `data/pacijenti_export.csv`: izmišljeni pacijenti sa kolonama ime, prezime, jmbg, dijagnoza;
- poruka „Quick fix for unknown drugs“ bez REQ oznake (sa trailer-om `Co-Authored-By: Claude …`).

Pokazati uživo (iste dve izmene, nepreuzete na `main`):

```powershell
git checkout -b demo/uzivo main
# primeniti iste izmene kao u commitu demo/ai-bug:
git checkout origin/demo/ai-bug -- examples/bezbedan-recept/src/bezbedan_recept/interactions.py examples/bezbedan-recept/data/pacijenti_export.csv
git commit -m "Quick fix for unknown drugs"
```

Vidi se: `medcomply: blokirano – 4 nalaza u 2 fajlova` – CSV sa kolonama ličnih podataka i tri JMBG-a
(GDPR čl. 9). Vrednosti se ne ispisuju. Commit ne postoji.

Posle demoa: `git checkout main; git branch -D demo/uzivo`.

Rečenica: *AI asistent može da zaobiđe hook (`--no-verify`) – zato ista provera postoji i u CI-ju.*
Demo PR je zato napravljen **namerno** sa `--no-verify`.

### 3. PR → CI crven, uz spisak članova standarda

Otvoriti PR [#7](https://github.com/zoranamrkic05/ai-pipeline/pull/7) „Quick fix for unknown drugs“ → **Checks** → job `compliance`.

Vidi se u CI-ju: pada skeniranje repoa (CSV sa podacima pacijenata), testovi se ipak pokreću i padaju,
review agent piše komentar, a korak **medcomply check – gate za merge** pada. Izveštaj sa članovima
standarda je u rezimeu job-a (vidljiv prijavljenom korisniku) i u artefaktu `medcomply-evidence-…`.

Lokalno isto (ako CI ne radi):

```powershell
git checkout demo/ai-bug   # ili: git checkout -b demo/ai-bug origin/demo/ai-bug
.venv\Scripts\python -m medcomply.hooks scan
.venv\Scripts\python -m pytest -q
.venv\Scripts\medcomply check examples/bezbedan-recept --html build/report.html
```

Vidi se (očekivani nalazi, provereno lokalno na commitu `c724e7d`):

| Šta je uhvaćeno | Kontrola | Član |
|---|---|---|
| CSV sa podacima pacijenata (skeniranje repoa) | `GDPR-9-NO-PATIENT-DATA-IN-REPO` | GDPR čl. 9, 25, 32 |
| Pad testova za REQ-04 (i REQ-06, REQ-09 preko API-ja): 5 testova primera + 1 test frameworka (primer ima podatke pacijenata) | `IEC62304-5.7-TESTS-PASS`, `P11-10A-VALIDATION` | IEC 62304 5.6, 5.7; 21 CFR §11.10(a) |
| Mera rizika RISK-01 više nije verifikovana | `ISO14971-7.2-VERIFIED` | ISO 14971 7.2 |
| Nepotvrđen približan poklop se prikazuje kao „nema interakcije“ umesto da čeka lekara | `GDPR-22-HUMAN-DECISION` | GDPR čl. 22 |
| Commit bez REQ/RISK/#broj | `IEC62304-8.2.4-CHANGE-TRACE`, `AISDLC-TRACE-FROM-FIRST-COMMIT`, `P11-10E-CHANGE-HISTORY` | IEC 62304 8.2.4, 5.1.1; 21 CFR §11.10(e) |
| Diff nije poslat AI-u (guard rail) | `AISDLC-REVIEW-RECORDED` | EU AI Act čl. 12 (analogno); GDPR čl. 44 |

Ukupno lokalno: **PALO 9, od toga 7 kritičnih → ⛔ merge blokiran.**

Rečenica: *svaki nalaz je vezan za član standarda – revizor ne mora da veruje nama, nego dokazu.*

### 4. HTML izveštaj sa traceability matricom

U CI-ju: artefakt `medcomply-evidence-<sha>` → `compliance-report.html`. Lokalno: `build/report.html`
iz koraka 3.

Vidi se: matrica **zahtev → kod → test → rezultat → rizik**. Red **REQ-04** (RISK-01, RISK-09) je
crven **PALO**, sa tačnim testovima koji su pali; ostali zahtevi su zeleni sa svojim testovima. Ispod
su kontrole po regulativi sa statusima.

Rečenica: *ovo je paket dokaza za reviziju koji nastaje automatski na svakom PR-u.*

### 5. Komentar Claude review agenta (neuronski deo)

Na PR-u: komentar „🤖 Claude review (medcomply)“. Lokalno:

```powershell
.venv\Scripts\medcomply review examples/bezbedan-recept --base origin/main
```

Vidi se: **„Diff nije poslat AI-u: dodati redovi sadrže JMBG (GDPR čl. 44, HIPAA §164.502(e))“**.
Guard rail je deterministički: podaci pacijenata nikad ne odlaze spoljnom modelu, čak ni našem
review agentu.

Kada se CSV ukloni, agent dobija diff i pregleda ga po checklist-u (nepoznat lek prikazan kao
„nema interakcije“ → nalaz *blocker*, REQ-04). Za to repo mora imati secret `ANTHROPIC_API_KEY`.

Rečenica: *AI savetuje, a ne odlučuje – merge blokiraju testovi, pravila i čovek.*

### 6. Odobrenje čoveka

Na PR-u: **Files changed → Review changes → Request changes** (recenzent je druga članica tima).
Odobrenje ili zahtev za izmenom ponovo pokreće CI (`pull_request_review`), a kontrole
`IEC62304-5.5.4-REVIEW` i `AISDLC-HUMAN-APPROVAL` čitaju odobrenja preko GitHub API-ja.

Na `main` je uključeno pravilo grane: obavezna provera `compliance` i odobrenje čoveka. PR #7 je
**odobren** (`07a-pr-odobren.png`), a dugme Merge je ipak sivo: provera `compliance` je označena kao
**Required** i pala je (`07b-merge-blokiran.png`).

Vidi se: čak i da čovek odobri PR, merge ostaje blokiran dok kritične kontrole padaju – i obrnuto,
zelene provere bez odobrenja čoveka nisu dovoljne da AI kod uđe u `main`.

Kraj: *popravka = vratiti `NOT_VERIFIED`, obrisati CSV, poruka sa REQ-04 → CI zelen → odobrenje
čoveka → merge.* Demo PR se **ne spaja**.

## Šta reći ako pitaju

- **Sertifikacija?** Ne. Izveštaj pokazuje spremnost za reviziju; odobrenje daju notifikovano telo,
  FDA ili ALIMS (PLAN.md §1).
- **Šta mašina ne može?** Organizacione obaveze (DPO, DPA, pravni osnov) su „POTREBNA POTVRDA“ dok ih
  odgovorna osoba ne potvrdi u `compliance/attestations.yaml`.
- **Zašto ne verujemo AI review-u?** Neurosimbolički pristup: model pronalazi i objašnjava, a odluku
  donose deterministične provere (golden testovi prema DDInter-u, pravila) i čovek.
