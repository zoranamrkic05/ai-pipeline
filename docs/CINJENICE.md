# Činjenice za prezentaciju

Jedno mesto sa brojevima i tvrdnjama koje smemo da izgovorimo pred žirijem. Svaki broj je proveren
na repou 9.12.2026. Ako nešto menjaš u kodu, ažuriraj i ovaj fajl.

## Jedna rečenica
medcomply je pipeline koji pri svakoj izmeni medicinskog softvera – uključujući kod koji piše AI –
proverava zahteve regulativa i automatski pravi dokaze za reviziju.

## Brojevi

| Šta | Broj | Odakle |
|---|---|---|
| Profila (regulativa) | **7** | `src/medcomply/profiles/` |
| Kontrola ukupno | **78** | IEC 62304: 16, ISO 14971: 8, GDPR: 20, Part 11: 8, HIPAA: 12, AI SDLC: 7, EU AI Act: 7 |
| – potpuno automatske | **47** | mašina proverava i odlučuje |
| – dokument + potvrda čoveka | **22** | mašina nađe dokument, čovek potvrdi sadržaj |
| – samo potvrda čoveka | **9** | organizacione/pravne obaveze (npr. DPO, ugovori sa obrađivačima) |
| Testova (framework + primer) | **228** | `pytest -q` |
| Golden parova iz DDInter-a | **550** | 125 po nivou rizika (Major, Moderate, Minor, Unknown) + 50 bez interakcije; pola u obrnutom redosledu |
| DDInter 2.0 | **160.235** parova, **1.939** lekova | sirovi CSV-ovi u primeru |
| Zahteva u primeru | **11** (REQ-01 … REQ-11) | `examples/bezbedan-recept/requirements.md` |
| Rizika u primeru | **11** (RISK-01 …) | `examples/bezbedan-recept/risks.md` |
| Profila koje primer koristi | **5** | IEC 62304, ISO 14971, GDPR, Part 11, AI SDLC (59 kontrola) |

### Izveštaj za primer (lokalno, posle povezivanja REQ-10/REQ-11)

| PROŠLO | POTREBNA POTVRDA | NIJE PROVERENO | PALO |
|---|---|---|---|
| 32 | 20 | 7 | 0 |

Šta znači 7 „nije provereno“ – i zašto je to **dobro**, a ne loše:
- 3 kontrole odobrenja PR-a prolaze tek u CI-ju (proveravaju se preko GitHub API-ja) – lokalno nema dokaza, pa ne tvrdimo.
- Claude review: agent je spreman, ali za sada nismo dodali plaćeni API ključ.
- Rok čuvanja, prava lica (uvid/brisanje/izvoz) i enkripcija: aplikacija ih još ne podržava. Pipeline to **pošteno prikazuje**
  umesto da ih proglasi usklađenim – to je suština pristupa „nikad usklađeno bez dokaza“.

## Šta smemo da tvrdimo
- „Spremno za reviziju“: za svaki zahtev postoji dokaz, a izveštaj kaže ko je šta dokazao.
- „Traceability od prvog commita“: zahtev → kod (`# REQ-xx`) → test → rezultat → rizik, automatski.
- „Neurosimbolički“: o spajanju odlučuju deterministične provere i čovek; AI (Claude) samo savetuje.
- „Guard rail“: diff koji sadrži tajne ili lične podatke ne šalje se spoljnom AI-u; pre-commit hook ih ne pušta ni u commit.
- „Framework, ne jedna aplikacija“: projekat se opisuje u jednom fajlu (`compliance.yaml`), framework ne zna ništa o aplikaciji.

## Šta NE smemo da tvrdimo
- ❌ „Sertifikovano“, „usklađeno sa MDR/FDA“, „medical grade“ – to daju notifikovano telo, FDA ili ALIMS, ne alat.
- ❌ „Pokriva celu regulativu“ – pokrivamo softverski deo. ISO 13485 (sistem kvaliteta), klinička evaluacija,
  IEC 62366 (upotrebljivost) i klasifikacija sredstva ostaju ljudima.
- ❌ „AI odlučuje“ – AI daje savet; gate je deterministički, odobrava čovek.
- ❌ „Spremno za produkciju“ – DDInter je CC BY-NC-SA 4.0 (nekomercijalno); za proizvod treba licencirana baza.
- ❌ Brojeve iz predloga projekta (302.516 parova / 2.310 lekova) – stvarni fajlovi imaju 160.235 / 1.939.

## Regulative i članovi (za pitanja žirija)

| Regulativa | Primeri članova koje proveravamo |
|---|---|
| IEC 62304 | 4.3 klasa bezbednosti; 5.1.1 i 5.7 traceability; 5.5.3–5.5.4 pregled koda; 7.1.3 i 8.1.2 SOUP; 8.2.4 izmene vezane za zahtev; 9 rešavanje problema |
| ISO 14971 | 4.4 plan; 5.4–5.5 opasnosti i procena; 7.1 mere; 7.2 verifikacija mera; 8 preostali rizik; 10 praćenje posle puštanja |
| GDPR | čl. 5(1)(f) i 32 bezbednost; čl. 9 posebni podaci; čl. 22 odluku donosi čovek; čl. 25 privatnost po dizajnu; čl. 28 i 44–49 obrađivači i prenos van EU; čl. 30 evidencija; čl. 35 DPIA |
| 21 CFR Part 11 | §11.10(a) validacija; §11.10(b) izvoz zapisa; §11.10(d) kontrola pristupa; §11.10(e) audit trail; §11.50 potpisi |
| AI SDLC | poreklo AI koda u svakom commitu; AI kod ne ulazi bez odobrenja čoveka; nalaz AI review-a se čuva (EU AI Act čl. 12 i 14, analogno) |

Klasa bezbednosti primera je **C**: propuštena interakcija lekova može dovesti do ozbiljne povrede (RISK-01, RISK-03).

## Priče koje pokazuju da pipeline radi (stvarno se desilo)
1. **Izotopi joda.** Normalizacija naziva je brisala broj posle crtice, pa su se „Iodide I-123“ i „Iodide I-131“
   stopili u jedan naziv – sistem bi tiho izabrao pogrešan lek. Uhvatio golden test prema DDInter-u (commit `d402226`).
2. **Gate koji nikad ne pada.** U CI-ju je `medcomply check | tee` vraćao izlazni kod od `tee` (uvek 0), pa merge nikad
   ne bi bio blokiran. Otkriveno i ispravljeno sa `set -o pipefail`.
3. **Merge commit bez reference.** Kad je `main` spojen u granu preko GitHub-a, nastao je commit bez REQ oznake i bez
   izjave o poreklu – pipeline je oborio `main`. Popravljeno pravilom: merge commitovi se preskaču, a proverava se
   svaki commit koji spajaju (PR #5).
4. **Odobrenje čoveka.** PR #3 je bio crven dok ga koleginica nije odobrila; posle odobrenja CI se sam ponovo pokrenuo i prošao.

## Demo
Scenario korak po korak: [`docs/DEMO.md`](DEMO.md) (priprema koleginica).
