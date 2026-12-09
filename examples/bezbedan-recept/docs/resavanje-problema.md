# Rešavanje problema – Bezbedan recept (IEC 62304 pogl. 9)

## Prijava
Svaki problem (greška u kodu, netačan podatak, pritužba lekara, nalaz review agenta ili CI-ja) se
prijavljuje kao GitHub issue sa: opisom, koracima za ponavljanje, verzijom softvera (commit) i
verzijom podataka (`data_version` iz rezultata ili audit loga).

## Istraga i procena
1. Utvrđuje se uzrok i da li problem utiče na bezbednost pacijenta (veza sa opasnostima u `risks.md`).
2. Problem koji može da sakrije interakciju ili prikaže blaži nivo se tretira kao kritičan:
   ispravlja se pre svake druge izmene, a korisnici se obaveštavaju.
3. Ako problem otkriva novu opasnost, dodaje se u `risks.md` sa merom (zahtevom).

## Ispravka
Ispravka ide kroz uobičajeni tok (grana → testovi → review → CI). Commit navodi broj problema (`#broj`)
i zahtev. Za svaki ispravljen problem dodaje se test koji bi ga uhvatio (regresioni test).

## Primeri iz razvoja
- Izotopi „Iodide I-123“ i „Iodide I-131“ su se stapali u isti naziv: uhvatio golden test; ispravljeno u
  normalizaciji naziva, dodat test za dvosmislen naziv (REQ-06).
- Sinonim za aspirin je bio vezan za naziv koji ne postoji u DDInter-u: uhvatilo upozorenje pri uvozu.

## Praćenje trendova
Problemi se pregledaju pri svakom puštanju verzije; ponovljeni problemi iste vrste otvaraju pregled
procesa (npr. novo pravilo za review agenta ili nova provera u pipeline-u).
