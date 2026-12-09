# Plan projekta – medcomply

Ovaj dokument je zajednička slika projekta za ceo tim i za Claude kod svakog člana.
Kratka pravila za rad su u [CLAUDE.md](../CLAUDE.md); ovde je **zašto** i **šta dalje**.

## 1. Šta pravimo (odluka mentora, 9.12.)

Proizvod je **pipeline (framework)** koji za **bilo koji medicinski softver** proverava da li
ispunjava regulatorne zahteve za medicinski softver i automatski pravi dokaze za reviziju.

- Aplikacija „Bezbedan recept“ (provera interakcija lekova) je **primer** na kome pokazujemo
  framework. Nalazi se u `examples/bezbedan-recept/`.
- Provere prema bazi znanja (golden testovi prema DDInter-u) ostaju: to je deo „provera prema
  izvoru istine“ koji svaka aplikacija dodaje za svoj domen.
- Termini mentora koje pokrivamo: traceability od prvog commita, AI SDLC (poreklo AI koda),
  zaštita podataka kao guard rail, šta mora u `.gitignore`, pravila prema GDPR/HIPAA,
  neurosimbolički pristup.

### Kako ga predstavljamo (važno)

Ne tvrdimo da framework **sertifikuje** softver ili da je softver „medical grade“. Odobrenje
daju notifikovano telo (CE/MDR), FDA ili ALIMS, i ono traži i sistem kvaliteta, kliničku
evaluaciju, upotrebljivost itd. Tvrdimo:

> Framework automatski sprovodi i dokumentuje softverski deo regulatornih zahteva od prvog
> commita, uključujući kod koji piše AI. Rezultat je softver **spreman za reviziju**: za svaki
> zahtev postoji dokaz, a za ono što mašina ne može da proveri izveštaj jasno kaže da je
> potrebna ljudska potvrda.

Razlika koju treba znati: **verifikacija** (napravljeno po zahtevima – to dokazujemo testovima)
nije **validacija** (pravi proizvod za lekare – za to trebaju lekari i studije; mi samo
proveravamo da validacioni dokumenti postoje i da su potpisani).

## 2. Izabrane regulative (profili)

| Profil | Izvor | Zašto |
|---|---|---|
| `iec62304` | IEC 62304 – životni ciklus medicinskog softvera | Jezgro; priznaju ga FDA i EU |
| `iso14971` | ISO 14971 – upravljanje rizikom | Jezgro; svaka opasnost → mera → dokaz |
| `gdpr` | GDPR (EU) i ZZPL (Srbija, usklađen sa GDPR) | Jezgro za zaštitu podataka |
| `hipaa` | HIPAA Security Rule §164.312, de-identifikacija §164.514 | Drugi profil – pokazuje da se profili menjaju |
| `fda-part11` | 21 CFR Part 11 – elektronski zapisi | Audit trail, odobravanje |
| `ai-sdlc` | Interni profil dobre prakse (izveden iz IEC 62304, Part 11, FDA GMLP, EU AI Act čl. 12/14) | Poreklo i ljudski pregled koda koji piše AI |
| `eu-ai-act` | EU AI Act čl. 9–15 | Samo za proizvode koji **sadrže** AI model |

HIPAA je američki; za Evropu važi GDPR. Profile bira projekat u svom `compliance.yaml`.

## 3. Statusi kontrola (nikad „usklađeno“ bez dokaza)

Isti princip kao u aplikaciji za lekove (odsustvo podataka nije „bezbedno“):

| Status | Značenje |
|---|---|
| `PASS` | Automatska provera je prošla |
| `FAIL` | Provera je pala (kritična kontrola blokira merge) |
| `ERROR` | Provera nije mogla da se izvrši – nikad se ne računa kao prolaz |
| `ATTESTED` | Čovek je potvrdio u repou (ko, uloga, datum, izjava) |
| `NEEDS_ATTESTATION` | Čeka potvrdu čoveka |
| `NOT_VERIFIED` | Provera nije implementirana ili nije pokrenuta |
| `NOT_APPLICABLE` | Ne važi za klasu bezbednosti projekta (IEC 62304 A/B/C) |

Svaka kontrola ima način provere:
- `automated` – mašina proverava u potpunosti;
- `evidence` – mašina proverava da artefakt (dokument, test, funkcija) postoji, sadržaj potvrđuje čovek;
- `attestation` – samo ljudska potvrda (pravni osnov, DPO, ugovori sa obrađivačima…).

Gruba procena za GDPR: ~trećina automatski, ~polovina delimično, ostatak samo čovek.

## 4. Šta se proverava (grupe kontrola)

Tačan spisak kontrola sa članovima standarda je u `src/medcomply/profiles/*.yaml`.

1. **Traceability** (IEC 62304 5.1–5.7, 8.2.4): commit pominje zahtev; svaki zahtev ima kod i
   test; svaki test ima rezultat; kod bez zahteva se prijavljuje; matrica se pravi pri svakom build-u.
2. **Poreklo AI koda** (ai-sdlc, Part 11, AI Act čl. 12/14): koji model je pisao, kada, ko je odobrio;
   AI kod ne ide u `main` bez odobrenja čoveka.
3. **Upravljanje rizikom** (ISO 14971): zahtev → opasnost → ozbiljnost → mera → test koji prolazi.
4. **Provera prema bazi znanja** (neurosimbolički): simbolički = golden testovi prema bazi istine;
   neuronski = Claude review agent po checklist-u iz profila. Agent savetuje, odlučuju simboličke
   provere i čovek.
5. **Zaštita podataka** (GDPR, HIPAA): nema tajni ni podataka o pacijentima u repou, test podacima,
   logovima i commitima; obavezan sadržaj `.gitignore`; rok čuvanja i brisanje; prava pacijenta
   (uvid, ispravka, brisanje, izvoz); konačna odluka na čoveku (čl. 22); lista spoljnih servisa (čl. 28);
   **guard rail: podaci pacijenta ne smeju u spoljni AI/servis van EU** (čl. 44).
6. **Audit trail u aplikaciji** (Part 11 §11.10(e), HIPAA §164.312(b)): ko, kada, šta; zapis se ne menja.
7. **Spoljne biblioteke (SOUP) i bezbednost** (IEC 62304 8.1.2, FDA §524B): SBOM, fiksirane verzije,
   ranjivosti (`pip-audit`), licence (npr. DDInter je CC BY-NC-SA).
8. **Pravila domena**: paket pravila po aplikaciji (za lekove: nema „SAFE“, greške se ne gutaju, A+B = B+A).
9. **Paket dokaza** (IEC 62304 5.8): izveštaj po commitu/release-u sa referencom na član standarda.

## 5. Arhitektura

```
Ciljni repo (bilo koja medicinska aplikacija)
  compliance.yaml                ← profili, klasa bezbednosti, putanje (zahtevi, testovi, baza znanja)
  compliance/attestations.yaml   ← ljudske potvrde (ko, uloga, datum, izjava)

Framework (src/medcomply/)
  profiles/*.yaml   ← kontrole: id, član standarda, ozbiljnost, način provere, ID provere
  checks/           ← simboličke provere (registrovane pod ID-jem iz profila)
  reviewer/         ← Claude review agent (neuronski deo)
  engine            ← kontrola + provera + potvrde → status
  report            ← tekst/JSON/HTML paket dokaza
  cli               ← medcomply check <putanja-projekta>

Pipeline:
  1. pre-commit  → tajne, podaci o pacijentima, .gitignore, REQ u commit poruci
  2. CI          → testovi, golden testovi, traceability, SBOM, ranjivosti, licence
  3. AI review   → Claude po checklist-u, nalaz vezan za član standarda
  4. gate        → pala kritična kontrola = merge blokiran
  5. izveštaj    → paket dokaza za reviziju
```

Kontrola čija provera još nije implementirana dobija `NOT_VERIFIED` – framework je pošten od prvog dana.

### Ugovor za rezultate testova (nezavisno od jezika)

Provere čitaju `paths.test_results` (JSON), koji svaki projekat proizvodi iz svog test alata
(primer: `examples/bezbedan-recept/tests/conftest.py`):

```
{"meta":  {"generated_at": "...", "commit": "<sha>", "run_by": "...", "data_version": "...", "dirty": false},
 "tests": {"<test id>": {"reqs": ["REQ-01"], "outcome": "passed|failed|skipped|error|not-run", "golden": true}}}
```

Rezultati moraju biti za trenutni commit (inače `tests.passing` pada). U CI-ju: prvo testovi, pa
`medcomply check`; checkout mora imati celu istoriju (`fetch-depth: 0`) zbog provera commitova.

## 6. Demo scenario

AI napravi pull request koji:
- uvodi grešku iz REQ-04 (nepoznat lek → „nema interakcija“),
- slučajno doda CSV sa podacima pacijenata,
- nema REQ oznaku u commitu.

Pipeline blokira merge i za svaki nalaz navodi član: ISO 14971 (golden/edge testovi),
GDPR čl. 32 (podaci pacijenata), IEC 62304 8.2.4 (traceability izmene).

## 7. Redosled rada

| # | Zadatak | Status |
|---|---|---|
| 1 | Aplikacija u `examples/bezbedan-recept/`, kostur frameworka, `compliance.yaml` | ✅ |
| 2 | Profili sa kontrolama (iec62304, iso14971, gdpr, hipaa, fda-part11, ai-sdlc, eu-ai-act) | ✅ 78 kontrola |
| 3 | Pre-commit provere: tajne, podaci o pacijentima, `.gitignore`, REQ u commitu | ✅ |
| 4 | Traceability provere i matrica (koristi `build/test_results.json` primera) | ✅ grana `feature/traceability-risk` |
| 5 | GitHub Actions CI + gate + izveštaj | ✅ (HTML izveštaj, artefakt, `pipefail`) |
| 6 | Claude review agent (`claude-opus-5-5`, anthropic SDK) | ✅ `medcomply review`, guard rail za lične podatke |
| 7 | Risk fajl za primer (opasnost → mera → REQ) | ✅ `examples/bezbedan-recept/risks.md` |
| 8 | Demo PR sa greškom + prezentacija | ✅ demo PR #7 (ne spaja se), `docs/DEMO.md`; ⏳ prezentacija |
| 9 | Preostale provere: dokumenti, SOUP (lock + pip-audit), konfiguracija, release, `control_evidence`, odobrenja PR-a | ✅ |
| 10 | Ekran za lekara (FastAPI + statični frontend, REQ-09 … REQ-11) | ✅ REQ-10/REQ-11 povezani u `control_evidence` |

Kako se dodaje provera: napravi modul u `src/medcomply/checks/`, funkciju označi sa
`@register("<check ID iz profila>")`, vrati `CheckOutcome(passed, details, evidence)` i dodaj test.
Spisak ID-jeva koje profili čekaju: `medcomply check examples/bezbedan-recept` (sve „NIJE PROVERENO“).

Zadaci 3, 4 i 6 su nezavisni – mogu ih raditi različiti članovi tima paralelno
(svako u svojoj grani, preko PR-a).

## 8. Otvorena pitanja

- Kako prikazati ~30.000 DDInter parova nivoa `Unknown` (pitanje za MedTech mentora).
- Brojevi u prezentaciji: predlog navodi 302.516 interakcija / 2.310 lekova, mi koristimo
  160.235 parova / 1.939 lekova.
- Klasa bezbednosti primera: predlog je C (propust interakcije može dovesti do ozbiljne povrede).
