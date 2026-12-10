# medcomply – pipeline za usklađenost medicinskog softvera

**medcomply** proverava da li medicinski softver ispunjava regulatorne zahteve i pri svakoj izmeni
automatski pravi dokaze za reviziju – od prvog commita, uključujući kod koji piše AI.

> Ne sertifikujemo softver i ne tvrdimo „medical grade“: odobrenje daju notifikovano telo (CE/MDR),
> FDA ili ALIMS. Tvrdimo **spremnost za reviziju**: za svaki zahtev postoji dokaz, a izveštaj jasno
> kaže šta je dokazala mašina, šta je potvrdio čovek i šta nedostaje.

Hakaton First Aid, izazov 3. Primer na kome pipeline pokazujemo je aplikacija **Bezbedan recept**
(provera interakcija lekova prema bazi DDInter 2.0) u [`examples/bezbedan-recept`](examples/bezbedan-recept).

## Problem
Kod za medicinski softver sve češće piše AI. Regulative (IEC 62304, ISO 14971, GDPR…) traže da se za
svaku izmenu zna **zašto** je napravljena, **ko** ju je napisao i pregledao, **kako** je verifikovana i
da **podaci pacijenata** nisu ugroženi. Ručno skupljanje tih dokaza je najskuplji deo pripreme za
reviziju i radi se tek na kraju – kada je kasno.

## Šta pipeline proverava

| Regulativa / standard | Šta se proverava (primeri) |
|---|---|
| **IEC 62304** – životni ciklus softvera | zahtevi → kod → test → rezultat; svaki commit vezan za zahtev; SOUP i ranjivosti; release sa poznatim anomalijama |
| **ISO 14971** – upravljanje rizikom | opasnost → ozbiljnost × verovatnoća → mera (zahtev) → test koji prolazi; provera prema bazi znanja (golden testovi) |
| **GDPR** / ZZPL (EU, Srbija) | nema tajni ni podataka pacijenata u repou i logovima; guard rail: diff sa ličnim podacima ili tajnama se ne šalje AI-u; kontrola pristupa; DPIA i ostali dokumenti |
| **21 CFR Part 11** (FDA) | audit trail koji se ne može menjati; izvoz zapisa; odobrenja sa imenom i vremenom |
| **AI SDLC** (interni profil dobre prakse) | poreklo AI koda u svakom commitu; AI kod ne ulazi bez odobrenja čoveka; nalaz AI review-a se čuva |
| **HIPAA**, **EU AI Act** | dodatni profili – projekat bira koje regulative važe za njega |

**7 profila, 78 kontrola**, svaka sa tačnim članom standarda: 47 proverava mašina u potpunosti,
22 traže dokument koji mašina pronađe a čovek potvrdi, 9 su organizacione obaveze (samo ljudska potvrda).

Primer Bezbedan recept koristi **5 profila (59 kontrola)**: IEC 62304, ISO 14971, GDPR, 21 CFR Part 11 i
AI SDLC. HIPAA važi za tržište SAD, a EU AI Act za proizvode koji sadrže AI model, pa ih primer ne uključuje.

### Nikad „usklađeno“ bez dokaza

| Status | Značenje |
|---|---|
| PROŠLO | automatska provera je prošla |
| PALO / GREŠKA | kritična kontrola blokira merge; greška u proveri nikad nije prolaz |
| POTREBNA POTVRDA / POTVRĐENO | čeka ili ima potpis odgovorne osobe (ko, uloga, datum, izjava) |
| NIJE PROVERENO | nema dokaza – i to se piše, ne skriva |

## Kako radi (neurosimbolički pipeline)

```
commit ──► 1. pre-commit hook   tajne i podaci pacijenata ne mogu ni da uđu u commit
  PR   ──► 2. CI                testovi + golden testovi prema bazi znanja (DDInter)
       ──► 3. Claude review     AI pregleda diff po checklist-u i ostavlja komentar na PR-u – savet,
                                ne ulazi u gate; diff sa ličnim podacima ili tajnama se NE šalje AI-u
       ──► 4. odobrenje čoveka  recenzent koji nije autor odobrava PR
       ──► 5. gate              medcomply check (78 kontrola): pala kritična kontrola ili nema
                                odobrenja čoveka → merge blokiran
       ──► 6. paket dokaza      JSON + HTML izveštaj sa traceability matricom, čuva se uz svaki build
```

**Simbolički deo** (deterministične provere i testovi prema izvoru istine) odlučuje o spajanju.
**Neuronski deo** (Claude) pregleda izmenu kao recenzent i daje savet čoveku koji odobrava.

Framework ne zna ništa o konkretnoj aplikaciji: projekat opisuje sebe u jednom fajlu,
[`compliance.yaml`](examples/bezbedan-recept/compliance.yaml) (klasa bezbednosti, profili, gde su zahtevi,
testovi, rizici i dokumenti).

## Šta je pipeline uhvatio tokom našeg razvoja
- **Izotopi joda** „Iodide I-123“ i „Iodide I-131“ stapali su se u isti naziv, pa bi sistem tiho izabrao
  pogrešan lek – uhvatio golden test prema DDInter-u (commit `d402226`, REQ-06).
- **Merge commit bez REQ reference**: kada je `main` spojen u granu preko GitHub-a, nastao je commit bez
  REQ oznake i bez izjave o poreklu – kontrola traceability-ja je oborila `main` dok pravilo nije popravljeno (PR #5).
- **PR bez odobrenja čoveka**: PR #3 je bio crven dok ga recenzent koji nije autor nije odobrio; posle
  odobrenja CI se ponovo pokrenuo i prošao.

## Pokretanje

```
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev,review]" -e "examples/bezbedan-recept[dev]"   # Linux/macOS: .venv/bin/python
cd examples/bezbedan-recept && ../../.venv/Scripts/python scripts/import_ddinter.py && cd ../..   # DDInter → SQLite (~5 s)
.venv/Scripts/python -m pytest -q                                          # framework + primer (uključujući 550 golden parova)
.venv/Scripts/medcomply check examples/bezbedan-recept --html build/report.html   # izveštaj usklađenosti
```

Otvori `build/report.html` za izveštaj sa traceability matricom (zahtev → kod → test → rezultat → rizik).

**Ekran za lekara** (primer aplikacije):

```
cd examples/bezbedan-recept
../../.venv/Scripts/uvicorn bezbedan_recept.api:app --reload      # http://127.0.0.1:8000
```

Izaberi izmišljenog korisnika (lekar ili sestra), unesi npr. „Farin“ i „Brufen 400“: rezultat je
interakcija nivoa Major i recept traži obrazloženje lekara. Nepoznat lek nikad nije prikazan kao „bezbedan“.

Ostale komande: `medcomply profiles` (spisak profila), `medcomply lock <projekat>` (SBOM),
`medcomply review <projekat> --base origin/main` (Claude review; traži `ANTHROPIC_API_KEY`).

## Struktura
- [`src/medcomply/`](src/medcomply) – framework: `profiles/*.yaml` (kontrole), `checks/` (provere), `reviewer/`
  (Claude agent), `engine.py`, `report.py`, `cli.py`, `hooks.py`.
- [`examples/bezbedan-recept/`](examples/bezbedan-recept) – primer: zahtevi, rizici, dokumenti, kod, testovi, DDInter podaci.
- [`.github/workflows/ci.yml`](.github/workflows/ci.yml) – CI pipeline sa gate-om.
- [`docs/PLAN.md`](docs/PLAN.md) – plan i odluke; [`docs/CINJENICE.md`](docs/CINJENICE.md) – brojevi i tvrdnje za prezentaciju;
  [`CLAUDE.md`](CLAUDE.md) – pravila za razvoj uz AI asistenta.

## Ograničenja (pošteno)
- Pipeline proverava softverski deo regulative. Sistem kvaliteta (ISO 13485), kliničku evaluaciju,
  upotrebljivost (IEC 62366) i klasifikaciju sredstva rade ljudi.
- SOUP provere za sada podržavaju Python projekte; ugovor za rezultate testova je nezavisan od jezika.
- DDInter licenca je CC BY-NC-SA 4.0 (nekomercijalno) – u redu za prototip, za proizvod treba licencirana baza.
- Claude review agent je spreman, ali radi tek kada se doda API ključ; bez njega kontrola ostaje NIJE PROVERENO.
