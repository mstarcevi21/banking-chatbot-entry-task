# Zadatak 1 — Proširenje bankarskih tema

## Sažetak

Dodane su tri nove rute. Sve izmjene implementacije nalaze se u direktoriju `bot/`.

| Ruta | Tip | Izvor odgovora | Što pokriva |
|---|---|---|---|
| `account_fees` | `rag` | `bot/corpus/account_fees.md` | naknade za račune, kartice, prijenose, međunarodna plaćanja, podizanje gotovine, popusti |
| `card_management` | `rag` | `bot/corpus/card_management.md` | aktivacija kartice, PIN, limiti, beskontaktno plaćanje i Apple/Google Pay, online plaćanja, obnova kartice |
| `branch_contact_info` | `static` | `static_response` u `routes.yaml` | kontakt telefon i e-mail, radno vrijeme poslovnica, lokator poslovnica i bankomata |

Pozdravna poruka i fallback odgovor ažurirani su tako da nabrajaju i nove teme.

Uz rute je dodan alat za automatsku provjeru routinga, `bot/tests/eval_routes.py`, s testnim slučajevima u `bot/tests/route_cases.yaml`. Izvještaji svih iteracija nalaze se u `bot/tests/results/`.

## Odabir tema i tipova ruta

**Naknade (`rag`).** Pitanja o cijeni usluga među najčešćima su u bankarskoj korisničkoj podršci. Cjenik je tipičan održavani dokument: mijenja se bez izmjene koda, a bot ne smije izmišljati iznose. Ručnim testiranjem uočeno je da postojeća ruta `loan_info` izmišlja kamatne stope kojih nema u `loans.md` (vidi *Opažanja o postojećim rutama*). Zato je cjenik napisan s konkretnim iznosima, a `response_style` traži doslovno navođenje iznosa i priznavanje kada naknada nije navedena.

**Upravljanje karticom (`rag`).** Procedure (aktivacija, PIN, limiti) dolaze iz vodiča i trebaju biti održavane izvan koda. Tema je namjerno izabrana kao *susjedna* postojećoj ruti `card_blocking`, kako bi se provjerilo razdvajanje bliskih namjera („zaboravio sam PIN" naspram „izgubio sam karticu").

**Kontakt i poslovnice (`static`).** Kontakt podaci i radno vrijeme moraju biti uvijek identični i ne smiju varirati. Postojeća RAG ruta `card_blocking` u jednom je odgovoru generirala placeholder „[phone number]", što pokazuje rizik prepuštanja takvih podataka LLM-u. Statička ruta jamči točan odgovor bez generiranja. Svi podaci su jasno označeni kao demo (`+385 1 000 0000`, rezervirana domena `demobank.example`).

Svi novi dokumenti i odgovori odnose se na izmišljenu „Demo Bank", isto kao priloženi dokument s pravilima nagradne igre, i označeni su kao simulirani. Iznosi u dva corpus dokumenta međusobno su usklađeni (npr. novi PIN poštom 3,00 € naveden je u oba).

## Kako su birani primjeri

- Router uspoređuje poruku s **pojedinačnim primjerima** i bira najsličniji (`core/semantic_router.py`). Opis rute ne sudjeluje u routingu. Zato jedan preopćenit primjer može privući nepovezane poruke.
- Primjeri pokrivaju različite podteme i formulacije iste namjere, a ne varijacije iste rečenice.
- Svaki primjer sadrži **pojam specifičan za domenu** (npr. *fee*, *bank*, *Demo Bank*, *branch*). Testiranje je pokazalo da općeniti primjeri („How much does it cost…", „What are your opening hours?") privlače svako pitanje o cijeni ili radnom vremenu.
- Primjeri rute `card_management` namjerno ne sadrže riječi *lost, stolen, block, freeze*, koje pripadaju ruti `card_blocking`.
- Primjeri rute `branch_contact_info` traže *podatak* (broj, adresu, radno vrijeme), a ne da netko nazove korisnika, jer to pripada ruti `agent_handoff`.
- Bot i svi primjeri su na engleskom, kao i postojeće rute. Nijedna od 110 korisničkih poruka u priloženoj povijesti razgovora nije na hrvatskom.

## Metoda provjere

`eval_routes.py` koristi isti router, embedding model i prag kao API, ali ne poziva LLM. Za svaku testnu poruku ispisuje očekivanu i odabranu rutu, score, najbliži primjer i najbližu konkurentsku rutu, uz oznake `AMBIGUOUS` (razlika do druge rute < 0,03) i `NEAR-THRESHOLD` (score unutar 0,03 od praga 0,55).

Testne poruke su parafraze, a ne kopije primjera. Za svaku novu rutu postoje tri vrste slučajeva:

1. parafraze namjere;
2. susjedne namjere koje moraju ostati na postojećim rutama;
3. nebankarske poruke sa sličnim riječima, koje moraju završiti u fallbacku.

Prije dodavanja ruta snimljen je **baseline** postojećih ruta. Nakon svake promjene test je ponovno pokrenut na **svim** slučajevima, kako bi se otkrile regresije.

Pokretanje (iz korijena repozitorija, dok radi Docker okruženje):

```bash
docker compose exec -T api uv run python bot/tests/eval_routes.py
```

Uz automatski test svaka je ruta ručno provjerena u sučelju. Na ekranu History provjereni su prepoznata ruta, dohvaćeni RAG chunkovi i sadržaj odgovora.

## Rezultati

Završno stanje (`bot/tests/results/branch_contact_info_v2.txt`):

| Grupa testova | Prolazi | Napomena |
|---|---|---|
| `baseline` (postojeće rute) | 22/24 | jednako kao prije dodavanja ruta; oba pada postojala su i prije |
| `account_fees` | 11/12 | 7/7 parafraza, 3/3 susjedne namjere |
| `card_management` | 11/13 | 7/7 parafraza, 4/4 susjedne namjere |
| `branch_contact_info` | 9/12 | 4/6 parafraza, 4/4 susjedne namjere |
| `language_probe` (hrvatski) | 1/8 | izvan opsega, samo mjerenje |

Svi padovi u novim grupama spadaju u dvije kategorije opisane u *Poznatim ograničenjima*: nebankarske poruke tik iznad praga i dvosmislena granica kontakt/handoff.

### Iteracije

| Ruta | Problem otkriven testom | Promjena | Rezultat |
|---|---|---|---|
| `account_fees` | „How much do I pay for a replacement card?" odlazi na `card_blocking`; „How much does a new iPhone cost?" i „price of a cinema ticket" odlaze na naknade | primjeri preformulirani tako da svaki sadrži *fee*; dodan primjer za zamjensku karticu | 9/12 → 11/12; zamjenska kartica 0,929; iPhone → fallback |
| `card_management` | na „How do I add my card to Google Pay?" model ignorira dohvaćeni chunk i izmišlja korake (fotografiranje kartice, CVV); pooštreni `response_style` nije pomogao | odjeljak u corpusu prepisan iz opisne rečenice („…or directly in the wallet app") u numerirane korake | odgovor u dva uzastopna pokušaja doslovno slijedi korake iz dokumenta |
| `branch_contact_info` | **regresija postojeće rute**: „Can I get a call from a bank employee?" prelazi s `agent_handoff` na novu rutu; „supermarket opening hours" i „nearest pharmacy" uvjerljivo na novoj ruti | primjeri vezani uz banku; primjeri o telefonu traže broj, a ne poziv | baseline vraćen na 22/24; ljekarna → fallback |

Najvažnija lekcija: **kvaliteta RAG odgovora više je ovisila o strukturi corpus dokumenta nego o uputama u `response_style`.** Dokumenti su zato pisani kao kratki odjeljci s jasnim naslovima, tako da svaki chunk (700 znakova) počinje vlastitim naslovom. To je provjereno pokretanjem istog text splittera koji koristi aplikacija.

## Poznata ograničenja

- **Nebankarske poruke tik iznad praga.** „What is the price of a cinema ticket?" (0,556 → `account_fees`), „How do I reset my Netflix password?" (0,552 → `card_management`), „What time does the supermarket open?" (0,720 → `branch_contact_info`). Prag je zadan u `settings.yaml` i nije mijenjan. Posljedice su ublažene: na pitanje o kinu bot je odgovorio da ta informacija nije u cjeniku i nije izmislio cijenu, a na pitanje o supermarketu korisnik dobiva kontakt podatke banke.
- **Granica kontakt ↔ handoff je stvarno dvosmislena.** „Which number should I call for help?" i „Can I send you an email with my question?" završavaju na `agent_handoff` s razlikom manjom od 0,02. Daljnje mijenjanje primjera pomicalo je pogreške s jedne strane na drugu, pa je to svjesno prihvaćeno. Posljedica je benigna: korisnik dobiva ljudskog agenta. Statički odgovor kontakt rute, obrnuto, na kraju nudi spajanje s agentom.
- **Mali LLM povremeno spaja susjedne činjenice.** Na „Can I use Apple Pay with your card?" model je pravilo o PIN-u za beskontaktna plaćanja karticom iznad 50 € pripisao i plaćanju mobitelom.
- **Hrvatski jezik nije podržan** (vidi `language_probe`: 1/8, svi scoreovi ispod praga). Izvan je opsega zadatka i naveden je kao preporuka u analizi (Zadatak 3).

## Opažanja o postojećim rutama

Tijekom testiranja uočeni su problemi u postojećim rutama. U okviru ovog zadatka nisu mijenjani, nego su proslijeđeni u analizu (Zadatak 3):

1. **`card_blocking` traži osobne podatke.** Na poruku „My card was stolen and I can't remember my PIN" bot je zatražio datum rođenja, adresu i broj telefona. Toga nema u corpus dokumentu, a bankarski chatbot koji u razgovoru traži osobne podatke predstavlja sigurnosni rizik (isti obrazac koriste phishing napadi).
2. **`loan_info` izmišlja kamatne stope i naknade** („6 % do 12 %", tablica naknada 0,5–3 %), jer `loans.md` sadrži samo tri opće rečenice.
3. **`weather_lookup` izmišlja temperaturu kad akcija ne uspije.** Akcija je vratila `ok: false` (DNS greška), a model je unatoč uputi u `llm_context` naveo „oko 22 °C". Sigurniji obrazac je `assistant_message_override` za neuspjele akcije.
4. **Primjer „What is the weather in Zagreb?" privlači nepovezane poruke** („What's the capital of Croatia?", score 0,612).
5. **„What can you do?" završava na `loan_info`** s izjednačenim scoreom prema `agent_handoff`, jer `small_talk` nema primjer o mogućnostima bota.

## Naknadni popravak (nakon analize u Zadatku 3)

Analiza povijesti razgovora (Zadatak 3, `analysis/izvjestaj.md`, poglavlje 8) provukla je 28 različitih poruka iz priloženih razgovora kroz današnji router. Pritom je otkrila granicu koju testovi ovog zadatka nisu dovoljno jasno pokazali: „What is the daily ATM withdrawal limit?" odlazio je na `account_fees` (0,698) umjesto na `card_management`. Poruku je privukao primjer „Is there an ATM fee for withdrawing cash at another bank?". Odgovor (dnevni limit podizanja 1.000 €) postoji u `card_management.md`, pa je korisnik ostajao bez podatka koji bot ima.

Znak upozorenja postojao je već ovdje. Test „How do I set a higher ATM withdrawal limit?" prošao je kao `AMBIGUOUS`, s razlikom od samo 0,015 prema `account_fees`, ali to nije bilo navedeno među poznatim ograničenjima.

- **Promjena:** u `card_management` dodan je primjer „How much cash can I withdraw per day?".
- **Rezultat:** poruka iz povijesti sada ide na `card_management` (0,813, razlika 0,115). Svih 81 slučajeva u `route_cases.yaml` daje identične rezultate kao prije promjene (`bot/tests/results/atm_limit_fix.txt`), pa regresija nema.
- **Ograničenje:** primjer je dodan nakon što je poruka iz povijesti viđena, pa njezin prolaz nije neovisan dokaz. Test „How do I set a higher ATM withdrawal limit?" i dalje je `AMBIGUOUS` (0,666 naspram 0,651), pa granica limit ↔ naknada za bankomat ostaje osjetljiva.

## Izmjene izvan direktorija `bot/`

- `Dockerfile`: u `COPY` dodana je datoteka `.python-version`. Bez nje `uv` instalira najnoviji Python (3.15), za koji `onnxruntime` 1.27 nema wheel, pa build ne uspije. Izmjena je bila nužna za pokretanje okruženja i ne mijenja ponašanje aplikacije.
- `docs/`: ovaj dokument.
