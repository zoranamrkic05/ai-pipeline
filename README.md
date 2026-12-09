# medcomply

Pipeline (framework) koji proverava da li medicinski softver ispunjava regulatorne zahteve
(IEC 62304, ISO 14971, GDPR, HIPAA, 21 CFR Part 11, AI SDLC) i automatski pravi dokaze za reviziju,
od prvog commita, uključujući kod koji piše AI.

Ne sertifikuje: izveštaj pokazuje šta je dokazano automatski, šta je potvrdio čovek i šta nedostaje.

- Plan i odluke: [docs/PLAN.md](docs/PLAN.md)
- Uputstvo za razvoj (i za Claude): [CLAUDE.md](CLAUDE.md)
- Primer aplikacije: [examples/bezbedan-recept](examples/bezbedan-recept) – provera interakcija lekova prema DDInter 2.0

```
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]" -e "examples/bezbedan-recept[dev]"
.venv/Scripts/medcomply profiles
.venv/Scripts/medcomply check examples/bezbedan-recept --json build/report.json
```
