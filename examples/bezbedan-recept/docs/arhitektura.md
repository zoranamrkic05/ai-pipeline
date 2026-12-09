# Arhitektura softvera – Bezbedan recept (IEC 62304 5.3)

## Komponente

| Komponenta | Modul | Odgovornost | Zahtevi |
|---|---|---|---|
| Uvoz podataka | `importer.py` | DDInter CSV → SQLite; parovi kanonski (A < B); kod konflikta najteži nivo | REQ-01, REQ-02 |
| Pristup podacima | `repository.py` | Jedini pristup bazi; svaka greška → `DataSourceError` | REQ-05 |
| Prepoznavanje naziva | `normalize.py`, `name_matching.py` | Tačan naziv, sinonim, približna pretraga (samo predlog) | REQ-06 |
| Provera parova | `interactions.py` | Svaki par; nepotvrđen lek → `NOT_VERIFIED` | REQ-01, REQ-02, REQ-04 |
| Recept | `prescription.py` | Provera, izdavanje, blokada Major bez obrazloženja, lek-hrana | REQ-03, REQ-04, REQ-07 |
| Audit log | `audit.py` | Zapis ko, kada, šta, rezultat, verzija podataka | REQ-08 |

## Tok podataka
Lekar unosi nazive lekova → prepoznavanje naziva (potvrda lekara za približan poklop) → provera svih
parova i upozorenja lek-hrana iz lokalne baze → rezultat sa verzijom podataka → audit zapis.
Aplikacija ne prima podatke o pacijentu i ne poziva spoljne servise tokom rada.

## Elementi bitni za bezbednost
- `repository.py` je jedina tačka pristupa podacima: greška izvora se ne može pretvoriti u prazan rezultat.
- Približna pretraga je odvojena od provere interakcija i nikad ne potvrđuje lek sama.
- Statusi ne sadrže „bezbedno“: nedostatak podataka je uvek `NOT_VERIFIED`.

## SOUP
Python standardna biblioteka (sqlite3), FastAPI i uvicorn (sloj za API/ekran) sa tranzitivnim
zavisnostima – tačne verzije u `requirements.lock`. DDInter 2.0 je spoljni izvor podataka
(licenca CC BY-NC-SA 4.0), uvozi se offline i verzioniše oznakom `DATA_VERSION` + heš sadržaja.
