# Popis podataka o ličnosti – Bezbedan recept (GDPR čl. 5(1)(c), minimizacija)

| Podatak | Gde | Svrha | Lični podatak? | Rok čuvanja |
|---|---|---|---|---|
| Korisničko ime lekara | audit log (`user`) | Odgovornost i sledljivost odluke (REQ-08, Part 11) | Da (zaposleni) | Kao medicinska dokumentacija ustanove |
| Nazivi lekova na receptu | audit log (`drugs`, `result`) | Dokaz šta je provereno i sa kojim rezultatom | Ne sam po sebi – nije vezan za pacijenta | Kao gore |
| Obrazloženje za Major interakciju | audit log (`justification`) | Dokaz svesne odluke lekara (REQ-03) | Može sadržati podatke o pacijentu ako ih lekar upiše – ekran upozorava da se ne upisuju | Kao gore |
| Vreme i verzija podataka | audit log | Sledljivost | Ne | Kao gore |

## Šta se namerno NE obrađuje
Ime, JMBG, LBO, datum rođenja, dijagnoza ili bilo koji drugi identifikator pacijenta. Provera interakcija
ne zahteva identitet pacijenta, pa ga aplikacija ne traži (privatnost od dizajna, čl. 25).

## Pravilo za izmene
Novo polje sa ličnim podatkom u bazi, API-ju ili logu zahteva dopunu ove tabele (svrha, osnov, rok) i
pregled DPIA (`docs/dpia.md`) pre spajanja izmene.
