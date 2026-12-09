# Upravljanje rizikom – Bezbedan recept (ISO 14971)

## Plan upravljanja rizikom

- **Obuhvat:** softverski modul za proveru interakcija lek-lek i lek-hrana na receptu (namena u `compliance.yaml`).
  Hardver, mreža i organizacija klinike nisu obuhvaćeni.
- **Odgovornosti:** razvojni tim identifikuje opasnosti i mere; lekar savetnik (MedTech mentor) pregleda
  ozbiljnost i verovatnoću; odgovorna osoba potvrđuje preostali rizik (`compliance/attestations.yaml`).
- **Skala ozbiljnosti (S):** 1 zanemarljiva, 2 mala (privremena nelagodnost), 3 ozbiljna (zahteva intervenciju),
  4 kritična (trajno oštećenje), 5 katastrofalna (smrt).
- **Skala verovatnoće (P):** 1 neverovatna, 2 retka, 3 povremena, 4 verovatna, 5 česta. Procenjuje se za ceo
  tok do štete, uključujući proveru lekara.
- **Kriterijum prihvatljivosti:** rizik R = S × P. R ≥ 8 (`settings.risk_acceptance_threshold`) je neprihvatljiv
  i zahteva meru kontrole; preostali rizik posle mera mora biti ispod praga.
- **Verifikacija mera:** svaka mera je zahtev iz `requirements.md`; mera je dokazana kada svi testovi tog zahteva
  prolaze (proverava medcomply: `risk.controls_verified`).
- **Napomena:** procene S i P su predlog razvojnog tima i čekaju pregled lekara.

## Analiza rizika

| ID | Opasnost | Sekvenca događaja → šteta | S | P | Mere kontrole (zahtevi) | P posle mera |
|----|----------|---------------------------|---|---|-------------------------|--------------|
| RISK-01 | Lek koji nije u bazi prikazan kao „bez interakcija“ | Lekar veruje da je kombinacija proverena → propiše opasnu kombinaciju → teško trovanje ili smrt | 5 | 3 | REQ-04 | 1 |
| RISK-02 | Nivo rizika prikazan blaže nego u izvoru | Major prikazan kao Moderate ili Unknown kao Minor → lekar ne reaguje → krvarenje, aritmija | 4 | 3 | REQ-02 | 1 |
| RISK-03 | Greška baze prikazana kao prazan rezultat | Baza nedostupna → prazna lista izgleda kao „nema interakcija“ → opasna kombinacija propisana | 5 | 2 | REQ-05 | 1 |
| RISK-04 | Pogrešno prepoznat lek | Sličan naziv ili greška u kucanju → proveren drugi lek → stvarna interakcija propuštena | 4 | 3 | REQ-06 | 1 |
| RISK-05 | Par lekova nije proveren ili rezultat zavisi od redosleda | A+B daje drugačiji rezultat od B+A ili par izostane → interakcija propuštena | 4 | 2 | REQ-01 | 1 |
| RISK-06 | Major interakcija izdata bez svesne odluke lekara | Upozorenje se previdi → recept izdat → ozbiljna neželjena reakcija | 4 | 3 | REQ-03 | 1 |
| RISK-07 | Propuštena interakcija lek-hrana | Pacijent nije upozoren (npr. varfarin i vitamin K) → smanjen efekat terapije | 3 | 3 | REQ-07 | 1 |
| RISK-08 | Ne može se utvrditi ko je i na osnovu kojih podataka doneo odluku | Incident se ne može istražiti → ponavljanje greške | 2 | 3 | REQ-08 | 1 |
| RISK-09 | Lekar previdi ili pogrešno protumači upozorenje zbog prikaza | Neproveren lek ili „nema zapisa“ izgleda kao potvrda (npr. zelena oznaka) → lekar veruje da je kombinacija proverena → opasna kombinacija propisana | 5 | 3 | REQ-09, REQ-04 | 1 |
| RISK-10 | Neovlašćeno izdavanje recepta | Osoba bez ovlašćenja (ili anoniman zahtev) izda recept → nema lekarske odluke ni odgovornosti → neodgovarajuća terapija | 4 | 3 | REQ-10 | 1 |
| RISK-11 | Izmenjen, obrisan ili nedostupan audit zapis | Zapis o proveri ili obrazloženju se izmeni ili ne može izvesti → incident se ne može istražiti, odgovornost se ne može utvrditi | 3 | 3 | REQ-11, REQ-08 | 1 |
