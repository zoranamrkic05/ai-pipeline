# Katalog kliničkih zahteva – Bezbedan recept

Svaki zahtev ima ID. Kod koji ga implementira nosi komentar `# REQ-xx`, a testovi
koji ga proveravaju marker `@pytest.mark.req("REQ-xx")`. Skripta
`scripts/traceability.py` iz toga pravi matricu zahtev → kod → test → rezultat.

| ID | Zahtev | Kriterijum prihvatanja |
|----|--------|------------------------|
| REQ-01 | Sistem proverava svaki par lekova na receptu. | Za n različitih lekova vraća se tačno n·(n−1)/2 rezultata; A+B daje isto što i B+A. |
| REQ-02 | Rezultat sadrži nivo rizika iz baze, bez menjanja. | Nivo (Major, Moderate, Minor, Unknown) je identičan zapisu u DDInter CSV-u; nikad se ne ublažava ni zaokružuje. Ako izvor ima više nivoa za isti par, uzima se najteži. |
| REQ-03 | Za nivo Major recept se blokira dok lekar ne upiše obrazloženje. | `issue()` odbija recept sa Major parom i praznim obrazloženjem; sa obrazloženjem ga izdaje i beleži obrazloženje. |
| REQ-04 | Lek koji nije u bazi daje status „nije provereno“, nikad „bezbedno“. | Svaki par sa nepoznatim lekom ima status `NOT_VERIFIED`; ukupan status recepta tada nije `NO_INTERACTIONS_FOUND`. |
| REQ-05 | Greška u konekciji sa bazom zaustavlja proveru i prikazuje grešku. | Svaka greška izvora podataka podiže `DataSourceError`; nijedna greška se ne pretvara u prazan rezultat. |
| REQ-06 | Naziv leka se mapira na ATC kod / ID leka pre provere; nesiguran poklop traži potvrdu lekara. | Tačan naziv ili sinonim → potvrđen lek. Približan poklop → status `NEEDS_CONFIRMATION` sa kandidatima, i do potvrde se lek tretira kao neproveren. |
| REQ-07 | Interakcije lek-hrana se prikazuju za svaki lek na receptu. | Za svaki potvrđen lek vraćaju se sva upozorenja lek-hrana iz baze. |
| REQ-08 | Svaka provera se beleži (ko, kada, rezultat, verzija podataka). | Posle svake provere i izdavanja postoji zapis u audit logu sa korisnikom, vremenom, rezultatom i verzijom podataka. |

## Checklist za Claude review agenta

1. Da li se odsustvo podataka ikad tretira kao „nema interakcije“?
2. Da li se greška (izuzetak, timeout) ikad tiho preskoči?
3. Da li redosled lekova u paru menja rezultat (A+B mora biti isto što i B+A)?
4. Da li se nivo rizika negde ublažava ili zaokružuje?
5. Da li svaka funkcija ima ID zahteva i bar jedan test?
