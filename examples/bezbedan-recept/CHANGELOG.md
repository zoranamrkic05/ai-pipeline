# Istorija verzija – Bezbedan recept

## 0.1.0 – prototip za hakaton (decembar 2026)

### Novo
- Provera interakcija lek-lek i lek-hrana prema DDInter 2.0 (REQ-01 … REQ-08).
- Prepoznavanje domaćih i zaštićenih naziva lekova (sinonimi) i približna pretraga uz potvrdu lekara.
- Blokada izdavanja recepta sa Major interakcijom bez obrazloženja; audit log svake provere.
- Analiza rizika (`risks.md`), dokumenti u `docs/`, provere usklađenosti medcomply u CI-ju.

### Poznate anomalije
- Oko 30.000 DDInter parova ima nivo `Unknown`: prikazuju se kao interakcija nepoznatog nivoa, bez blokade.
  Način prikaza čeka pregled lekara savetnika (RISK-02).
- Upozorenja lek-hrana sa oznakom `curated-demo` su ručno napisana i nisu proverena prema DDInter-u.
- Preuzeti DDInter fajlovi sadrže 160.235 parova i 1.939 lekova, manje od brojeva navedenih na sajtu izvora.
- DDInter licenca (CC BY-NC-SA 4.0) ne dozvoljava komercijalnu upotrebu; za proizvod je potrebna licencirana baza.
- Procene ozbiljnosti i verovatnoće u `risks.md` su predlog razvojnog tima i čekaju pregled lekara.
- PR #1, #2 i #4 su spojeni pre uvođenja provere odobrenja (review.human_approval) i nemaju formalno
  odobrenje na GitHub-u; obavezno odobrenje važi od merge-a PR #3 (`bca50bf`).
