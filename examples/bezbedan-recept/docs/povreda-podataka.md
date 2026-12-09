# Procedura za povredu podataka – Bezbedan recept (GDPR čl. 33–34, HIPAA §164.308(a)(6))

## 1. Otkrivanje (odmah)
Povreda je svaki neovlašćen pristup, gubitak ili izmena podataka iz aplikacije (npr. kopija audit loga
van sistema, tajna ili lični podatak u git repou, kompromitovan nalog). Ko primeti, odmah obaveštava
odgovornu osobu ustanove i lice za zaštitu podataka.

## 2. Ograničavanje (u roku od nekoliko sati)
- Opozvati kompromitovane ključeve i naloge; tajnu iz git istorije ukloniti i smatrati otkrivenom.
- Zaustaviti dalji pristup (isključiti nalog, servis ili deljenje fajla).
- Sačuvati dokaze: audit log, git istoriju i logove servera.

## 3. Procena
Na osnovu audit loga utvrditi: koji podaci, čiji, od kada, ko je imao pristup. Proceniti rizik po prava
lica. Pošto aplikacija ne obrađuje identitet pacijenta, najčešće su pogođeni podaci zaposlenih.

## 4. Obaveštavanje
- Nadzorni organ (Poverenik za informacije od javnog značaja i zaštitu podataka o ličnosti, odnosno
  nadležni organ u EU) – **u roku od 72 sata** od saznanja, osim ako povreda verovatno ne predstavlja rizik.
- Lica čiji su podaci pogođeni – bez odlaganja, ako je rizik visok.

## 5. Posle incidenta
Uzrok se vodi kao problem (`docs/resavanje-problema.md`); dodaje se provera ili test koji bi sprečio
ponavljanje (npr. novo pravilo u medcomply proverama tajni ili ličnih podataka).
