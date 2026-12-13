# Zadatak 2 — Nagradna igra „Najbrži prst”

## Sažetak

Dodane su dvije rute i jedna akcija. Sve izmjene implementacije nalaze se u direktoriju `bot/`.

| Datoteka | Što radi |
|---|---|
| `bot/routes.yaml` | ruta `fastest_finger_entry` (prijava u igru) i ruta `fastest_finger_info` (pravila i trenutačno stanje igre); obje su `static` s akcijom `on_enter` |
| `bot/actions/fastest_finger.py` | akcija u dva načina: `enter` evidentira prijavu i odmah vraća ishod, `info` samo čita stanje igre |
| `bot/tools/fastest_finger_admin.py` | alat za organizatora: `status`, `winners` (popis dobitnika nakon igre), `reset` |
| `bot/tests/fastest_finger_test.py` | automatski scenariji, uključujući istodobne prijave i nedostupan Redis |
| `bot/tests/route_cases.yaml` | 12 novih slučajeva za provjeru routinga (grupa `fastest_finger`) |

Pozdravna poruka i fallback odgovor spominju i nagradnu igru.

Mogući ishodi prijave: `won`, `already_entered`, `exhausted`, `anonymous_rejected`, `clarification_needed` i `error`.

## Model stanja u Redisu

Svaka igra ima svoj `game_id` (trenutačno `najbrzi-prst-2026-12`, u `routes.yaml`). Svi ključevi imaju prefiks `fastest_finger:` i `game_id`, pa se igre međusobno ne miješaju.

| Ključ | Struktura | Sadržaj |
|---|---|---|
| `fastest_finger:{game_id}:winners` | Stream | jedna poruka po valjanoj prijavi, redom kojim ih je Redis prihvatio; polja `rank`, `prize_code`, `user_id`, `username` |
| `fastest_finger:{game_id}:entries` | Hash | identifikator korisnika → JSON zapis njegove prijave (`rank`, `prize_code`, `entry_id`) |

**Stream je službena evidencija igre.** Svaka poruka dobiva ID koji generira Redis, a ID počinje vremenom poslužitelja u milisekundama. Taj ID je ujedno „podatak potreban za utvrđivanje redoslijeda prijava” iz čl. 7 pravila. `XLEN` daje broj već dodijeljenih nagrada u konstantnom vremenu. `XRANGE` vraća sve dobitnike točnim redoslijedom. Stream se samo dopunjuje, pa postojeći zapisi ostaju nepromijenjeni.

**Hash služi za brzu provjeru je li korisnik već sudjelovao.** Korisnik se zapisuje pod svakim identifikatorom koji sustav za njega zna: `user_id:<id>` i `username:<ime>`. Time je zatvoren slučaj u kojem bi ista osoba prvi put došla samo s korisničkim imenom, a drugi put i s ID-om. API takve razgovore ionako veže uz isti korisnički profil. Ako se korisnik vrati s identifikatorom koji je sustav prvi put vidio, taj se identifikator veže uz njegov postojeći zapis.

Nagrade i njihov redoslijed zadani su u `routes.yaml` (čl. 6 pravila). Popis se preko YAML anchora dijeli između obje rute, pa ga je dovoljno promijeniti na jednom mjestu.

## Sprječavanje dvostruke prijave i dvostruke dodjele

Cijela odluka izvodi se u jednoj Lua skripti (`ENTER_SCRIPT` u akciji):

1. Ako za bilo koji identifikator korisnika postoji zapis u Hashu, vrati taj zapis kao `already_entered`.
2. Ako je `XLEN` streama veći ili jednak broju nagrada, vrati `exhausted`.
3. Inače: sljedeći rang je `XLEN + 1`. Upiši prijavu u Stream (`XADD`), upiši isti zapis u Hash za svaki identifikator i vrati `won`.

Redis izvršava Lua skriptu atomski: dok se skripta izvršava, nijedna druga naredba ne može se ubaciti između čitanja i pisanja. Dvije prijave koje stignu u istoj milisekundi zato se obrađuju jedna za drugom. Prva dobiva rang N, druga rang N+1. Ista nagrada ne može se dodijeliti dvaput, a isti korisnik ne može dobiti dvije nagrade.

Zašto ne neke jednostavnije naredbe:

- **Samo `INCR` brojača** rješava redoslijed, ali ne provjerava je li korisnik već sudjelovao. Između provjere i `INCR` ostaje razmak u kojem dva paralelna zahtjeva istog korisnika mogu oba proći.
- **`WATCH` / `MULTI` / `EXEC`** su ispravni, ali kod mnogo istodobnih prijava transakcije se međusobno poništavaju, pa klijent mora ponavljati pokušaje. Upravo u trenutku „najbržeg prsta” to bi bilo nepredvidljivo.
- **Lua skripta** provjeru i upis radi u jednom koraku, bez ponavljanja i bez zaključavanja u Pythonu.

Ponovljena prijava je idempotentna: korisnik koji je već sudjelovao uvijek dobiva svoj izvorni ishod (rang, nagradu i vrijeme prijave), bez obzira na to iz kojeg razgovora piše.

## Samo jasna želja za prijavom (čl. 5)

Pravila traže da korisnik „jasno izrazi želju za prijavom”. Pitanje o igri ne smije ga prijaviti. Testiranje routinga pokazalo je da semantički router to ne može pouzdano razlikovati. Na primjer, „How do I take part in the prize game?” dobiva 0.911 za rutu prijave i 0.900 za info rutu (vidi *Iteracije*).

Zato akcija prije upisa radi dodatnu, determinističku provjeru (`require_clear_intent: true`). Prijava se evidentira samo ako su ispunjena oba uvjeta:

- poruka spominje igru (game, giveaway, contest, prize …);
- poruka nije pitanje. Pitanjem se smatra poruka koja počinje upitnom riječi (how, what, who, is, are, do …), ili riječima can/could/may/will/would iza kojih ne dolazi you/I/we. Zato je „Can you enter me in the prize game?” prijava, a „Can anonymous users join the prize game?” pitanje.

Ako uvjeti nisu ispunjeni, ishod je `clarification_needed`. U Redis se ništa ne zapisuje, a korisnik dobiva kratko objašnjenje igre i točnu rečenicu kojom se može prijaviti.

Info ruta `fastest_finger_info` odgovara na pitanja o pravilima i prikazuje koliko je nagrada još dostupno. Nikad ništa ne zapisuje.

## Rezultat akcije

Svi odgovori korisniku dolaze iz akcije preko `assistant_message_override`, a ne iz LLM-a. Razlog je nalaz iz ručnog testiranja postojeće rute `weather_lookup`: LLM je izmislio temperaturu iako je akcija javila grešku. Za nagradnu igru to bi značilo obećanje nagrade koja nije dodijeljena.

`variables` u `ActionResult` sadrže sve što treba za naknadnu provjeru:

| Polje | Značenje |
|---|---|
| `outcome` | `won`, `already_entered`, `exhausted`, `anonymous_rejected`, `clarification_needed`, `error` |
| `entry_recorded`, `prize_awarded` | je li ovim zahtjevom upisana prijava, odnosno dodijeljena nagrada; kod greške je `entry_recorded` `null` (nepoznato) |
| `rank`, `prize_code`, `prize_name` | redni broj valjane prijave i nagrada |
| `entry_id`, `entered_at` | ID poruke u Redis Streamu i vrijeme prihvaćanja prijave (UTC); iz `entry_id` se zapis može pronaći u Redisu |
| `game_id`, `prizes_total`, `prizes_awarded`, `prizes_remaining` | o kojoj se igri radi i koliko je nagrada dodijeljeno |
| `intent_check` | razlog za `clarification_needed` (`question_about_game` ili `game_not_mentioned`) |
| `identified_by`, `mode`, `processed_at` | po čemu je korisnik identificiran, način rada akcije i vrijeme obrade |

Primjer iz ručnog testa, za trećeg dobitnika:

```json
{"mode": "enter", "game_id": "najbrzi-prst-2026-12", "prizes_total": 6,
 "identified_by": "user_id", "outcome": "won", "entry_recorded": true,
 "prize_awarded": true, "rank": 3, "prize_code": "mobile_phone",
 "prize_name": "a mobile phone", "entry_id": "1797196992882-0",
 "entered_at": "2026-12-13T21:23:12.882+00:00"}
```

Korisnički ID i korisničko ime namjerno nisu u rezultatu (čl. 9). Rezultat se sprema uz poruku u razgovoru, a razgovor je već vezan uz korisnika. Identitet se čuva samo u Redisu, gdje je potreban za evidenciju iz čl. 7.

## Tehničke greške (čl. 8)

- **Redis nije dostupan ili javlja grešku.** Akcija vraća `ok: false`, ishod `error` i `prize_awarded: false`. Poruka korisniku kaže da prijava nije potvrđena i da mu se nagrada ne može obećati. Klijent ima vremensko ograničenje od 2 sekunde, pa greška stiže brzo.
- **Akcija se sruši ili istekne prije nego vrati rezultat.** Chat engine tada prikazuje `static_response` rute, koji također ne obećava nagradu.
- **Istek vremena nakon što je Redis već upisao prijavu.** Korisnik dobiva poruku da prijava nije potvrđena, a njegova nagrada ostaje zapisana. Kad pokuša ponovno, dobiva svoj stvarni ishod (`already_entered` s nagradom), jer je prijava idempotentna. Poruka o grešci to i kaže korisniku.

## Dohvat prijava nakon igre, nova igra i reset

Popis dobitnika:

```
docker compose exec -T api uv run python bot/tools/fastest_finger_admin.py winners
docker compose exec -T api uv run python bot/tools/fastest_finger_admin.py winners --json
```

Primjer izlaza iz ručnog testa je u `bot/tests/results/fastest_finger_manual_winners.txt`. Isti podaci dostupni su i izravno u Redisu (`XRANGE fastest_finger:najbrzi-prst-2026-12:winners - +`). Za analizu su dostupni i u bazi razgovora, jer se `ActionResult` sprema uz svaku poruku (`chatmessage.action_result`). Baza sadrži i neuspjele pokušaje (`exhausted`, `anonymous_rejected`, `clarification_needed`).

- **Nova igra:** u `routes.yaml` se promijeni `game_id` (na obje rute). Nova igra počinje prazna, a rezultati stare ostaju u Redisu za naknadnu provjeru.
- **Reset iste igre:** `fastest_finger_admin.py reset --confirm <game_id>`. Alat traži ponovni unos ID-a igre kao potvrdu, a briše samo ključeve te igre.

Testna skripta koristi vlastite privremene igre (`test-<vrijeme>-<naziv>`) i na kraju ih briše, pa ne dira pravu igru.

## Metoda provjere

**Automatski scenariji (`bot/tests/fastest_finger_test.py`).** Akcija se poziva točno onako kako je poziva API: ruta se učitava iz `routes.yaml` i izvršava kroz `RouteActionRunner`, kao zaseban proces s JSON-om na ulazu i izlazu. Na kraju skripta šalje prave poruke kroz `ChatEngine` (router + ruta + akcija).

| Scenarij | Rezultat |
|---|---|
| anonimni korisnik pokušava sudjelovati | odbijen s razlogom, u Redisu ništa |
| prvi poznati korisnik | osobni automobil, rang 1 |
| isti korisnik ponovno, isti razgovor | `already_entered`, izvorni `entry_id` |
| isti korisnik iz novog razgovora / samo s korisničkim imenom | `already_entered` |
| korisnici 2–6 | laptop, mobitel, 3 × privjesak, točnim redom |
| sedmi korisnik | `exhausted`, poruka ne obećava nagradu |
| `ActionResult` naspram zapisa u Redisu | rang, nagrada, `entry_id` i vrijeme identični |
| 20 različitih korisnika istodobno (zasebni procesi) | točno 6 dobitnika, rangovi 1–6 po jednom, 14 × `exhausted` |
| isti korisnik 20 puta istodobno | 1 × `won`, 19 × `already_entered` |
| 300 prijava od 200 korisnika u 50 dretvi | točno 6 nagrada, 6 različitih korisnika, ispravan redoslijed |
| Redis nedostupan | `ok: false`, `error`, bez nagrade; info ruta pada na statična pravila |
| pitanja o igri i „I want to win a car” | `clarification_needed`, u Redisu ništa |
| postojeće rute (`account_fees`, `card_blocking`) | i dalje ispravne |

Završni rezultat: **67/67 provjera** (`bot/tests/results/fastest_finger.txt`).

**Routing (`bot/tests/eval_routes.py`).** Grupa `fastest_finger` ima 5 jasnih prijava, 5 pitanja o igri i 2 nepovezane poruke.

**Ručni test u Chatu (13. 12. 2026.).** Prošli su svi koraci: anonimno odbijanje, pravila sa statusom „6 preostalo”, pobjeda, ponovna prijava u istom i u novom razgovoru, „How do I take part…” (`clarification_needed`, iako ga je router poslao na rutu prijave), korisnici 2–6 redom i sedmi korisnik s porukom o iscrpljenom fondu. Popis dobitnika iz Redisa (`fastest_finger_manual_winners.txt`) podudara se s `ActionResult` zapisima u exportu razgovora: isti `entry_id` i vrijeme. Igra je nakon testa resetirana.

### Iteracije

| Verzija | Promjena | Scenariji | Routing: `fastest_finger` | Routing: baseline |
|---|---|---|---|---|
| v1 | prva verzija | 55/55 | 10/12 | 21/24 |
| v2 | provjera jasne namjere u akciji; info primjer „Who can take part…” zamijenjen; dodan „How do I enter the Fastest Finger game?” | 65/65 | 8/12 | 22/24 |
| v3 | uklonjen primjer „How do I enter…”, dodan „Do I need to be signed in…”; provjera namjere prepoznaje i can/could/… pitanja | 67/67 | 9/12 | 22/24 |

- **v1:** „Who won the football match last night?” otišao je na info rutu preko primjera „Who can take part in the prize game?”, pa je baseline pao s 22 na 21. Važnije: „How do I take part in the prize game?” i „I want to win a car” otišli su na rutu prijave. To je bio razlog za provjeru namjere u akciji.
- **v2:** novi info primjer „How do I enter…” povukao je pravu prijavu „I'd like to enter the Fastest Finger game” na info rutu (0.961 naspram 0.941). Pitanje „Can anonymous users join the prize game?” otišlo je na rutu prijave, a tadašnja provjera nije prepoznavala „can” kao pitanje.
- **v3:** svih 5 jasnih prijava ide na rutu prijave. Preostala 3 neuspjela slučaja routing šalje na rutu prijave, ali akcija ih prepoznaje kao `clarification_needed` i ne zapisuje ništa. Očekivanja u `route_cases.yaml` namjerno nisu prilagođena, da izvještaj pokazuje što router sam ne razlikuje. Ostale grupe imaju iste rezultate kao na kraju Zadatka 1.

Izvještaji svih iteracija nalaze se u `bot/tests/results/fastest_finger_routing_v1.txt` do `_v3.txt`.

## Poznata ograničenja

- **Provjera namjere je jednostavno pravilo na engleskom.** Pokriva testirane formulacije, ali ne razumije jezik. Neobična formulacija prijave može dobiti `clarification_needed`. To je sigurniji smjer pogreške: korisnik dobiva rečenicu kojom se može prijaviti, a nagrada se ne dodjeljuje greškom. Bolje rješenje bila bi potvrda u dva koraka („Želite li se prijaviti? Da/Ne”), no trenutačni engine nema stanje razgovora između poruka.
- **Trajnost podataka u Redisu.** `redis:7-alpine` u `docker-compose.yml` koristi zadane RDB snimke. Kod pada Redisa mogle bi se izgubiti prijave zapisane nakon zadnje snimke. Za stvarnu igru trebalo bi uključiti AOF (`appendonly yes`, `appendfsync always` ili `everysec`). Konfiguracija nije mijenjana jer je izvan direktorija `bot/`.
- **Isto korisničko ime smatra se istom osobom.** Ovo je u skladu s načinom na koji API pronalazi korisnički profil. Sustav ne provjerava autentičnost korisnika; to bi u stvarnom kanalu radila prijava u mobilno ili internetsko bankarstvo.
- **Neuspjeli pokušaji ne spremaju se u Redis.** Pokušaji nakon iscrpljenja fonda, anonimni pokušaji i pitanja ne ulaze u Redis (čl. 9, minimalni podaci). Vidljivi su samo u bazi razgovora, kroz `action_result`.
- **Početak i kraj igre određuje samo `game_id`.** Ne postoji zaseban prekidač za aktivaciju igre (čl. 3). Igra je aktivna dok je ruta u `routes.yaml`.

## Opažanje za Zadatak 3

Semantički router dobro prepoznaje temu, ali ne razlikuje pitanje od zahtjeva unutar iste teme. Rezultati ruta prijave i informacija iznose 0.84–0.96, a razlike između njih samo 0.01–0.07. Svaka promjena primjera pomakne neki drugi slučaj. Za rute koje imaju nuspojave (upis, blokada kartice, prijenos na agenta) zato nije dovoljno osloniti se samo na routing; potrebna je dodatna provjera u akciji ili eksplicitna potvrda korisnika.

## Izmjene izvan direktorija `bot/`

Nema. Ovaj dokument (`docs/`) nije dio implementacije.
