# Banking chatbot — rješenje praktičnog zadatka

Rješenje tri praktična zadatka za demonstracijski bankarski chatbot (Raiffeisenbank Hrvatska). Autor: Matej Starčević.

Upute za aplikaciju (arhitektura, konfiguracija ruta, akcije, pokretanje) nalaze se u [`CANDIDATE_GUIDE.md`](CANDIDATE_GUIDE.md). Ovaj dokument daje pregled rješenja: što je napravljeno, gdje se nalazi i kako se provjerava.

## Pregled

| Zadatak | Što je napravljeno | Obrazloženje i rezultati |
|---|---|---|
| **1. Proširenje bankarskih tema** | Tri nove rute: `account_fees` (RAG, simulirani cjenik), `card_management` (RAG, vodič za kartice) i `branch_contact_info` (statička, kontakt i poslovnice); alat za automatsku provjeru routinga | [`docs/zadatak-1-nove-rute.md`](docs/zadatak-1-nove-rute.md) |
| **2. Nagradna igra „Najbrži prst”** | Ruta za prijavu i ruta za pravila i stanje igre; akcija s atomskom Lua skriptom u Redisu; alat za organizatora; scenarijski testovi, uključujući istodobne prijave | [`docs/zadatak-2-najbrzi-prst.md`](docs/zadatak-2-najbrzi-prst.md) |
| **3. Analiza povijesti razgovora** | Jupyter bilježnica s metrikama i grafovima, ručne oznake namjere, provjera povijesnih poruka današnjim routerom, izvještaj s prioritiziranim preporukama | [`analysis/izvjestaj.md`](analysis/izvjestaj.md) |

### Zadatak 1 — nove rute

- **`account_fees` (`rag`):** naknade za račune, kartice, prijenose i podizanje gotovine. Izvor je simulirani cjenik [`bot/corpus/account_fees.md`](bot/corpus/account_fees.md), a odgovor mora navesti točan iznos ili reći da naknada nije u cjeniku.
- **`card_management` (`rag`):** aktivacija, PIN, limiti, Apple/Google Pay, odbijena plaćanja i obnova kartice. Izvor je [`bot/corpus/card_management.md`](bot/corpus/card_management.md).
- **`branch_contact_info` (`static`):** kontakt podaci i radno vrijeme. Odgovor je statičan, jer takvi podaci ne smiju varirati.
- **Alat za provjeru routinga:** [`bot/tests/eval_routes.py`](bot/tests/eval_routes.py) koristi isti router, model i prag kao API. Za svaku testnu poruku ispisuje odabranu rutu, score i najbližu konkurentsku rutu, te označava dvosmislene slučajeve i slučajeve blizu praga. Slučajevi su u [`bot/tests/route_cases.yaml`](bot/tests/route_cases.yaml), a izvještaji svih iteracija u [`bot/tests/results/`](bot/tests/results/).
- **Rezultat:** postojeće rute zadržale su isti rezultat kao prije promjena (baseline 22/24). Nove grupe: `account_fees` 11/12, `card_management` 11/13, `branch_contact_info` 9/12.
- **Naknadni popravak:** granica „limit podizanja” naspram „naknade za bankomat” popravljena je nakon što ju je otkrila analiza u Zadatku 3. Opisano je u dokumentu Zadatka 1.

### Zadatak 2 — „Najbrži prst”

- **Rute:** `fastest_finger_entry` za prijavu i `fastest_finger_info` za pravila i broj preostalih nagrada. Obje su statične rute s akcijom [`bot/actions/fastest_finger.py`](bot/actions/fastest_finger.py).
- **Atomska dodjela nagrada:** cijela odluka (je li korisnik već sudjelovao, je li fond iscrpljen, koja je sljedeća nagrada) izvodi se u **jednoj Lua skripti**. Redis Stream čuva službeni redoslijed prijava, a Hash omogućuje provjeru ponovne prijave po `user_id` i po korisničkom imenu. Istodobne prijave zato ne mogu dobiti istu nagradu, a isti korisnik ne može osvojiti dvije.
- **Odgovori bez LLM-a:** svi odgovori dolaze iz akcije (`assistant_message_override`), pa model ne može krivo navesti nagradu. Kod tehničke greške korisnik dobiva poruku da prijava nije potvrđena.
- **Samo jasna želja za prijavom:** akcija dodatno provjerava je li poruka jasna želja za prijavom (čl. 5 pravila), jer router ne razlikuje pitanje o igri od zahtjeva za prijavu.
- **Testovi:** [`bot/tests/fastest_finger_test.py`](bot/tests/fastest_finger_test.py) prolazi 67/67 provjera. Pokriva sve scenarije iz zadatka, 20 istodobnih prijava, nedostupan Redis i end-to-end provjeru kroz chat engine.
- **Alat za organizatora:** [`bot/tools/fastest_finger_admin.py`](bot/tools/fastest_finger_admin.py) s naredbama `status`, `winners` (popis dobitnika nakon igre) i `reset`.

### Zadatak 3 — analiza povijesti razgovora

- **Datoteke:**
  - [`analysis/analiza_razgovora.ipynb`](analysis/analiza_razgovora.ipynb): izvršena bilježnica u kojoj nastaju sve brojke i grafovi;
  - [`analysis/izvjestaj.md`](analysis/izvjestaj.md): glavni izvještaj, s odvojenim činjenicama, metrikama, interpretacijom i ograničenjima;
  - [`analysis/oznake_namjera.csv`](analysis/oznake_namjera.csv): ručne oznake očekivane rute;
  - [`analysis/metrike.json`](analysis/metrike.json) i [`analysis/figures/`](analysis/figures/): brojke i grafovi.
- **Glavni nalazi:**
  - Pogrešna ruta uzrokuje 19 od 35 negativnih ocjena, a nijedan odgovor na pogrešnoj ruti nije ocijenjen pozitivno.
  - Najozbiljniji su pogrešni odgovori u hitnim kartičnim situacijama i promašeni zahtjevi za čovjekom (4 od 12).
  - Fallback je ocijenjen negativno u svih 13 ocijenjenih slučajeva.
  - Svih 28 različitih poruka iz povijesti provučeno je kroz današnji router (27/28, [`bot/tests/history_cases.yaml`](bot/tests/history_cases.yaml)). Povijesne pogreške routinga nisu reproducibilne s današnjom konfiguracijom.
- **Preporuke** su u poglavlju 12 izvještaja, poredane prema riziku i trudu.

## Pokretanje

Aplikacija se pokreće prema uputama iz [`CANDIDATE_GUIDE.md`](CANDIDATE_GUIDE.md), iz korijenskog direktorija repozitorija:

```bash
docker compose up --build
```

Chat: http://localhost:5173, API: http://localhost:8000. Nakon izmjene datoteka u `bot/` potrebno je ponovno pokrenuti API (`docker compose restart api`).

## Kako provjeriti rješenje

Naredbe se izvršavaju dok aplikacija radi, iz korijenskog direktorija repozitorija.

```bash
# Zadatak 1: routing svih testnih slučajeva (bez poziva LLM-a)
docker compose exec -T api uv run python bot/tests/eval_routes.py
docker compose exec -T api uv run python bot/tests/eval_routes.py --group account_fees --fails-only

# Zadatak 2: scenariji nagradne igre (koriste privremene igre i brišu ih na kraju)
docker compose exec -T api uv run python bot/tests/fastest_finger_test.py

# Zadatak 2: stanje igre, popis dobitnika, reset
docker compose exec -T api uv run python bot/tools/fastest_finger_admin.py status
docker compose exec -T api uv run python bot/tools/fastest_finger_admin.py winners
docker compose exec -T api uv run python bot/tools/fastest_finger_admin.py reset --confirm najbrzi-prst-2026-12

# Zadatak 3: poruke iz povijesti razgovora kroz današnji router
docker compose exec -T api uv run python bot/tests/eval_routes.py --cases bot/tests/history_cases.yaml
```

Bilježnica Zadatka 3 pokreće se izvan Dockera, iz direktorija `analysis/`, uz pakete iz [`analysis/requirements.txt`](analysis/requirements.txt). Čita `data/app.db` i uzima samo priložene razgovore (prije 1. 6. 2026.).

## Izmjene izvan direktorija `bot/`

- **`Dockerfile`:** u `COPY` je dodana datoteka `.python-version`. Bez nje `uv` instalira najnoviji Python, za koji ovisnost `onnxruntime` nema wheel, pa build ne uspije. Izmjena je bila nužna za pokretanje i ne mijenja ponašanje aplikacije (detalji u dokumentu Zadatka 1).
- **Dokumentacija i analiza:** `docs/` (obrazloženja Zadataka 1 i 2), `analysis/` (Zadatak 3, prema uputi zadatka) i ovaj `README.md`.

Kod u `core/`, `api/` i `frontend/` nije mijenjan. `data/app.db` sadrži izvorni dataset, a razgovori nastali tijekom testiranja nisu dio repozitorija.

## Struktura dodanih datoteka

```text
bot/
├── actions/fastest_finger.py         # Zadatak 2: akcija nagradne igre
├── corpus/account_fees.md            # Zadatak 1: simulirani cjenik
├── corpus/card_management.md         # Zadatak 1: vodič za upravljanje karticom
├── routes.yaml                       # nove rute (Zadaci 1 i 2)
├── tests/eval_routes.py              # provjera routinga
├── tests/route_cases.yaml            # testni slučajevi routinga
├── tests/history_cases.yaml          # poruke iz povijesti razgovora (Zadatak 3)
├── tests/fastest_finger_test.py      # scenariji nagradne igre
├── tests/results/                    # izvještaji svih pokretanja testova
└── tools/fastest_finger_admin.py     # alat za organizatora igre
docs/
├── zadatak-1-nove-rute.md
└── zadatak-2-najbrzi-prst.md
analysis/
├── izvjestaj.md
├── analiza_razgovora.ipynb
├── oznake_namjera.csv
├── metrike.json
├── requirements.txt
└── figures/
```
