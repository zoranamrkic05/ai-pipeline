# Procena uticaja na zaštitu podataka (DPIA) – Bezbedan recept (GDPR čl. 35)

## Opis obrade
Lekar proverava interakcije lekova na receptu. Aplikacija obrađuje nazive lekova, korisničko ime lekara,
vreme, rezultat i (opciono) obrazloženje odluke. Detalji u `docs/popis-podataka.md`.

## Nužnost i srazmernost
- Identitet pacijenta nije potreban za proveru interakcija i ne obrađuje se.
- Identitet lekara je neophodan zbog odgovornosti i sledljivosti (audit trail).
- Podaci se ne šalju trećim licima; baza interakcija je lokalna kopija javnog izvora.

## Rizici po prava lica i mere

| Rizik | Verovatnoća / uticaj | Mera |
|---|---|---|
| Lekar upiše podatke o pacijentu u obrazloženje | srednja / srednji | Upozorenje na ekranu; provera ličnih podataka u logovima i repou (medcomply `privacy.*`) |
| Neovlašćen uvid u audit log | niska / srednji | Kontrola pristupa po ulozi (planirani zahtev za API) |
| Curenje podataka kroz AI alate u razvoju | niska / visok | Guard rail: review agent ne šalje diff koji sadrži lične podatke; test podaci su izmišljeni |
| Gubitak sledljivosti odluke | niska / visok | Audit zapis se ne može izostaviti (greška pri upisu zaustavlja radnju) |

## Zaključak
Uz navedene mere preostali rizik po prava lica je nizak, jer aplikacija ne obrađuje identitet pacijenta.
Ako se aplikacija poveže sa elektronskim kartonom pacijenta, DPIA se mora ponoviti pre puštanja.

## Konsultacije
Pregled lica za zaštitu podataka ustanove beleži se kao potvrda u `compliance/attestations.yaml`.
