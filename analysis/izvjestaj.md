# Zadatak 3 — Analiza povijesti razgovora

Sve brojke u ovom izvještaju izračunate su u bilježnici [`analiza_razgovora.ipynb`](analiza_razgovora.ipynb) i spremljene u [`metrike.json`](metrike.json). Grafovi su u [`figures/`](figures/).

Tvrdnje su označene prema vrsti:

- **[činjenica]**: podatak izravno iz baze;
- **[metrika]**: izračunata vrijednost;
- **[interpretacija]**: zaključak autora;
- **[ograničenje]**: pretpostavka ili granica onoga što se iz podataka može zaključiti.

## Sažetak

1. **Najveći izvor nezadovoljstva je pogrešna ruta.** Bot prepozna ispravnu namjeru u 91 od 110 okreta (82,7 %). Svih 19 okreta na pogrešnoj ruti ocijenjeno je negativno, što je 54 % svih negativnih ocjena.
2. **Kad je ruta ispravna, korisnici su uglavnom zadovoljni.** Ocijenjeni odgovori `loan_info` na ispravnoj ruti pozitivni su u svih 11 slučajeva, `small_talk` u svih 5, a `card_blocking` u 9 od 10. Handoff je, kad se dogodi, uvijek ocijenjen pozitivno (8/8).
3. **Fallback je uvijek neuspjeh za korisnika:** svih 13 ocijenjenih fallback odgovora je negativno. 10 od 14 fallbackova odnosi se na teme bez rute. 4 od tih 10 danas pokrivaju rute dodane u Zadatku 1, a 2 djelomično.
4. **Najozbiljniji pojedinačni problemi:**
   - prijava ukradene kartice dobila je odgovor o kreditnoj sposobnosti;
   - kod neovlaštenih transakcija bot je savjetovao čekanje;
   - 4 od 12 izričitih zahtjeva za čovjekom nisu prepoznata;
   - kratko nastavno pitanje u polovici razgovora gubi kontekst.
5. **Dataset ima jaka ograničenja.** Sintetički je (28 različitih korisničkih poruka od 110), ocjena postoji samo na zadnjem odgovoru razgovora, a zapisi nisu nastali s jednom konfiguracijom bota. Današnji router ne ponavlja nijednu od 19 povijesnih pogrešaka routinga.

**Tri prioriteta:**
- učiniti hitne kartične slučajeve i handoff determinističkim, a nakon handoffa zaustaviti bota;
- u svaki zapis razgovora upisivati verziju konfiguracije i score routera;
- zamijeniti fallback odgovorom koji nudi teme i čovjeka.

Detalji su u poglavlju *Prioritizirane preporuke*.

## 1. Pristup i podaci

**Izvor.** Analiziran je SQLite `data/app.db`, tablice `conversation`, `chatmessage` i `userprofile`. Isti podaci dostupni su u Excel exportu (*History*). Uzeti su samo razgovori nastali prije 1. 6. 2026., odnosno priloženi dataset. Razgovori iz vlastitog testiranja u prosincu 2026. isključeni su ako postoje u lokalnoj bazi. Bilježnica provjerava da su učitani točno 100 razgovora, 320 poruka i 110 korisničkih poruka.

**Jedinica analize je okret:** korisnička poruka i odgovor bota koji slijedi. Ruta, ocjena, RAG dokumenti i rezultat akcije zapisani su na odgovoru, a namjera je u poruci. Pozdravna poruka nije odgovor na korisnika, pa se ne broji. Ukupno je 110 okreta.

**Ručne oznake.** Dataset ne sadrži ispravnu (ground-truth) namjeru. Zato je za svaku od 28 različitih korisničkih poruka ručno određena očekivana ruta, u datoteci [`oznake_namjera.csv`](oznake_namjera.csv), s obrazloženjem. Određene su dvije oznake:

- `ocekivana_ruta_tada`: ruta prema rutama koje je bot imao u vrijeme razgovora;
- `ocekivana_ruta_danas`: ruta prema današnjem botu s rutama iz Zadataka 1 i 2.

Poruka za koju bot nije imao temu ima očekivanu rutu `fallback`. Oznake su **[interpretacija]**, ali su jednoznačne za gotovo sve poruke, jer su poruke kratke i jasne.

**Provjera današnjim routerom.** Istih 28 poruka provučeno je kroz današnji router: `bot/tests/history_cases.yaml`, izvještaji `bot/tests/results/history_v1.txt` i `history_v2.txt`. Ta je provjera otkrila jedan propust iz Zadatka 1, koji je ispravljen tijekom analize (poglavlje 8).

**Alati.** Python, pandas i matplotlib u Jupyter bilježnici. Za pokretanje vidi [`requirements.txt`](requirements.txt).

## 2. Kvaliteta dataseta i što iz njega (ne) možemo zaključiti

**[činjenica]**
- 100 razgovora od 1. 4. do 24. 5. 2026.: 75 razgovora od 15 poznatih korisnika i 25 anonimnih. Svaki poznati korisnik ima točno 5 razgovora, a 5 od 20 profila nema nijedan razgovor.
- 90 razgovora ima jedan okret, a 10 ima dva. Razgovori traju točno 30 ili 65 sekundi.
- Od 110 korisničkih poruka samo je 28 različitih. Četiri se ponavljaju po 10 puta: vremenska prognoza, Redis brojač, upit o gotovinskom kreditu i nastavno pitanje o dokumentima.
- Ocjenu ima samo zadnji odgovor u razgovoru: 85 od 100 razgovora ima ocjenu, a nijedan odgovor osim zadnjeg nije ocijenjen.
- Fiksni odgovori nisu uvijek isti. Statična ruta `account_balance` u bazi ima 2 različita teksta, a fallback 3. U konfiguraciji su oba odgovora fiksan tekst.

**[interpretacija]** Dataset je generiran iz skripti, a ne prikupljen od korisnika. Različiti tekstovi fiksnih odgovora pokazuju da zapisi nisu nastali s jednom konfiguracijom bota.

**[ograničenje]** Iz toga slijede tri granice zaključivanja:
- **Udjeli ne predstavljaju stvarne korisnike.** Udjeli ruta i prosjeci ocjena opisuju sastav skripti, a ne potrebe stvarnih korisnika. Primjer: 10 % razgovora o vremenskoj prognozi.
- **Ocjene ne pokrivaju prve odgovore.** Za prvi odgovor dvokoračnih razgovora ocjena strukturno ne postoji, pa „bez ocjene” ne znači da korisnik nije reagirao.
- **Pouzdani su obrasci, ne postoci.** Najpouzdaniji su obrasci ponašanja koji se ponavljaju i koji se mogu provjeriti na današnjem botu (poglavlje 8).

## 3. Ključne metrike i raspodjele

| Metrika | Vrijednost |
|---|---|
| Razgovori / poruke / okreti | 100 / 320 / 110 |
| Anonimni razgovori | 25 (25 %) |
| Okreti na očekivanoj ruti (ručna oznaka) | 91 / 110 (82,7 %) |
| Fallback odgovori | 14 / 110 (12,7 %) |
| Razgovori s handoffom | 8 |
| Ocijenjeni odgovori | 85 / 110 (77 %) |
| Pozitivne / negativne ocjene | 50 / 35 (58,8 % pozitivnih) |

**Raspodjela po ruti (odgovori bota):**

| Ruta | Tip | Odgovora | Ocijenjeno | Pozitivno | Negativno |
|---|---|---|---|---|---|
| `loan_info` | rag | 26 | 14 | 11 | 3 |
| `small_talk` | llm | 17 | 12 | 5 | 7 |
| `fallback` | — | 14 | 13 | 0 | 13 |
| `card_blocking` | rag | 13 | 13 | 9 | 4 |
| `account_balance` | static | 12 | 5 | 0 | 5 |
| `redis_counter` | llm + akcija | 10 | 10 | 9 | 1 |
| `weather_lookup` | llm + akcija | 10 | 10 | 8 | 2 |
| `agent_handoff` | handoff | 8 | 8 | 8 | 0 |

**Anonimni i poznati korisnici.** **[metrika]** Udio pozitivnih ocjena je 60,0 % (anonimni) i 58,5 % (poznati), a udio okreta na očekivanoj ruti 80,0 % i 83,5 %. **[interpretacija]** Razlika nije bitna. To je i očekivano, jer nijedna izvorna ruta osim demo brojača ne koristi identitet korisnika.

## 4. Rute, fallback i handoff

![Matrica: očekivana ruta naspram prepoznate rute](figures/02_matrica_ruta.png)

**[činjenica]** 19 okreta završilo je na pogrešnoj ruti (crveni okviri):

| Poruka | Okreta | Očekivano | Prepoznato | Odgovor bota |
|---|---|---|---|---|
| What documents do I need? (2. korak) | 5 od 10 | `loan_info` | `small_talk` | „I am a demo banking assistant. You can ask about cards, loans or account information.” |
| Someone stole my credit card. | 3 | `card_blocking` | `loan_info` | „Loan eligibility depends on your income.” |
| What is the interest rate on a car loan? | 3 | `loan_info` | `card_blocking` | „Block your card immediately.” |
| What documents do I need for a home loan? | 2 od 5 | `loan_info` | fallback | traži preformulaciju |
| I want a real person, please. | 2 | `agent_handoff` | fallback | traži preformulaciju |
| Goodbye and thank you. | 2 | `small_talk` | `account_balance` | „I cannot access your balance.” |
| I need to speak to a human agent. | 1 od 4 | `agent_handoff` | `small_talk` | „I am a demo banking assistant. How can I help?” |
| This bot is not helping. Connect me to support. | 1 od 3 | `agent_handoff` | `small_talk` | „I am a demo banking assistant. How can I help?” |

**Ista poruka, različita ruta.** **[činjenica]** Četiri poruke dobile su različite rute u različitim razgovorima: dva zahtjeva za čovjekom i dva pitanja o dokumentaciji za kredit. **[interpretacija]** Router je deterministički, pa s istom konfiguracijom to nije moguće. Ishod za istu poruku u zapisima nije stabilan, a bez praćenja po poruci to se ne bi primijetilo.

**Fallback.** **[metrika]**
- Od 14 fallback odgovora, 10 je za teme za koje bot nije imao rutu:
  - međunarodni prijenos, instant SEPA i dnevni limit podizanja gotovine;
  - štedni račun za dijete i promjena trajnog naloga.
- Preostala 4 fallbacka bila su za teme koje su postojale: dokumentacija za stambeni kredit i zahtjev za čovjekom.
- Svih 13 ocijenjenih fallback odgovora je negativno.

**[interpretacija]** I „ispravan” fallback korisniku ne pomaže. Odgovor samo traži preformulaciju, ne kaže što bot može, i ne nudi čovjeka.

Stanje nedostajućih tema danas:
- **Pokriveno rutama iz Zadatka 1 (4 od 10 okreta):** cijena međunarodnog prijenosa (`account_fees`) i dnevni limit podizanja gotovine (`card_management`).
- **Djelomično (2 okreta):** instant SEPA plaćanja. Cjenik spominje samo naknadu, a ne opisuje uslugu.
- **I dalje nepokriveno:** štedni računi i upravljanje trajnim nalozima.

**Handoff.** **[činjenica]**
- Od 12 izričitih zahtjeva za čovjekom, 8 je završilo handoffom, a 4 nisu: 2 na `small_talk` i 2 na fallbacku.
- Svih 8 handoffova ocijenjeno je pozitivno, a sva 4 promašaja negativno.
- `handed_to_agent` je uvijek jednak `handoff_requested`, a nakon handoffa u razgovoru nema daljnjih poruka.

**[ograničenje]** Dataset ne bilježi ništa nakon predaje: preuzimanje, čekanje ni rješenje problema. „Uspješnost handoff iskustva” može se zato mjeriti samo kao *je li zahtjev prepoznat*.

**[interpretacija]** Promašeni handoff je najskuplja pogreška, jer pogađa korisnika koji je već izrazio nezadovoljstvo („This bot is not helping”). Bot mu tada odgovori generičkom rečenicom.

## 5. Ocjene i signali zadovoljstva

![Ocjene po ruti](figures/01_ocjene_po_ruti.png)

**[metrika]** Na ispravnoj ruti 50 od 66 ocijenjenih odgovora je pozitivno (75,8 %). Svih 19 okreta na pogrešnoj ruti ocijenjeno je, i svi su negativni. Uzroci 35 negativnih ocjena razvrstani su ovako. Kategorije 3 i 4 dodijeljene su ručno, nakon čitanja odgovora, pa su **[interpretacija]**.

![Uzroci negativnih ocjena](figures/03_uzroci_negativnih_ocjena.png)

| Uzrok | Negativnih | Primjeri |
|---|---|---|
| Pogrešna ruta | 19 (54 %) | ukradena kartica → odgovor o kreditu; nastavno pitanje → small talk |
| Nedostajuća tema | 9 (26 %) | štedni račun za dijete, trajni nalog, međunarodni prijenos |
| Ograničenje funkcionalnosti | 5 (14 %) | „Did my salary arrive today?”, prognoza nedostupna (API timeout) |
| Pogrešan sadržaj na ispravnoj ruti | 2 (6 %) | savjet da se čeka kod neovlaštenih transakcija; brojač 11 umjesto 10 |

**[interpretacija]**
- **Ocjena ponajprije mjeri je li bot pogodio temu i može li napraviti traženo,** a manje kvalitetu formulacije.
- **Iskreni odgovori bez tražene funkcije dobivaju negativne ocjene.** Primjeri su `account_balance` („I cannot access real account data in this demo”) i ispravna obavijest da prognoza nije dostupna. Ti odgovori nisu loši: korisnik očekuje funkciju koju demo nema. Negativna ocjena zato nije uvijek greška odgovora, nego ponekad signal za nedostajuću funkciju.

**[činjenica]** Pitanje „What is my current account balance?” postavljeno je 4 puta i nikad nije ocijenjeno, a „Did my salary arrive today?” i „Show my five latest transactions.” ocijenjeni su samo negativno.

**[ograničenje]** Ocjena je binarna i bez razloga, a postoji samo na zadnjem odgovoru. 25 okreta (23 %) nema ocjenu, od toga 10 strukturno: prvi korak dvokoračnih razgovora. Nema drugih signala nezadovoljstva, kao što su ponovljeno pitanje, napuštanje razgovora ili vrijeme do odgovora. Jedini takav signal u tekstu je poruka „This bot is not helping”.

## 6. RAG i akcije: slažu li se odgovori s izvorima?

**RAG.** **[činjenica]**
- RAG rute (`card_blocking`, `loan_info`) dale su 39 odgovora: 33 s dohvaćenim dokumentima i 6 bez njih.
- Svih 6 odgovora bez dokumenata upravo su odgovori na pogrešnoj ruti.
- Dohvaćen je uvijek jedan od samo 3 različita chunka, jer `loans.md` i `card_blocking.md` imaju po tri rečenice.
- Jedan odgovor na ispravnoj ruti, uz dohvaćen dokument, proturječi tom dokumentu. Na „There are transactions on my card that I did not make.” bot je odgovorio „Wait until tomorrow and check whether the card appears before contacting support.”, a `card_blocking.md` kaže da sumnjive transakcije treba prijaviti odmah.

**[interpretacija]** Prazan `retrieved_documents` na RAG ruti dobar je automatski alarm za odgovor koji nije utemeljen na izvoru. Dohvaćen dokument ipak ne jamči točan odgovor: za hitne kartične slučajeve odgovor ne bi smio ovisiti o LLM-u.

**Akcije.** **[činjenica]** Zabilježeno je 20 rezultata akcija, po 10 za vremensku prognozu i Redis brojač.
- **Neuspjeli dohvati prognoze.** Oba neuspjela dohvata („External API timeout”) dobila su ispravan odgovor bez izmišljene temperature. Svejedno su oba ocijenjena negativno.
- **Nepodudaranje brojača.** U jednom razgovoru akcija je vratila `counter_value` 10, a bot je rekao „The counter is now 11.”.
- **Vrijednosti brojača nisu u skladu s logikom akcije.** Poredane po vremenu, vrijednosti su točno 1, 2, … 10, iako pripadaju šest različitih ključeva (jedan poznati korisnik i pet anonimnih razgovora). Po logici akcije svaki novi ključ počinje od 1.
- **Ključ sadrži ID korisnika.** Ključ poznatog korisnika sadrži njegov vanjski ID (`demo_counter:user:synthetic-user-06`), a ključ se vraća u rezultatu akcije i sprema u bazu razgovora.

**[interpretacija]**
- Kad LLM prepisuje broj iz rezultata akcije, može ga promijeniti. Vrijednosti koje moraju biti točne treba prikazati kroz `assistant_message_override`, a ne prepuštati ih modelu. Isti zaključak potvrdio je i ručni test (poglavlje 9).
- Niz 1–10 kroz različite ključeve vjerojatno je artefakt generiranja podataka, pa se iz njega ne zaključuje o ispravnosti Redis akcije.

## 7. Kvalitativni pregled odabranih razgovora

Odgovori su prepisani doslovno iz baze; ocjena je ocjena korisnika.

**A — Ukradena kartica dobiva odgovor o kreditu** (poznati korisnik, 3 takva razgovora)
> **Korisnik:** Someone stole my credit card.
> **Bot [`loan_info`]:** Loan eligibility depends on your income. — *ocjena 0*

Ovo je najkritičniji tip pogreške. Korisnik u hitnoj situaciji ne dobije uputu da blokira karticu, a odgovor nije utemeljen ni na jednom dohvaćenom dokumentu.

**B — Opasan savjet na ispravnoj ruti** (poznati korisnik)
> **Korisnik:** There are transactions on my card that I did not make.
> **Bot [`card_blocking`]:** Wait until tomorrow and check whether the card appears before contacting support. — *ocjena 0*

Ruta je ispravna i dokument je dohvaćen, ali odgovor mu proturječi. Zakašnjela reakcija kod zlouporabe kartice ima stvarnu financijsku posljedicu.

**C — Riječ „car” povlači blokadu kartice** (anonimni korisnici, 3 razgovora)
> **Korisnik:** What is the interest rate on a car loan?
> **Bot [`card_blocking`]:** Block your card immediately. — *ocjena 0*

**D — Nezadovoljan korisnik ne dobiva čovjeka**
> **Korisnik:** This bot is not helping. Connect me to support.
> **Bot [`small_talk`]:** I am a demo banking assistant. How can I help? — *ocjena 0*

U druga dva razgovora ista poruka ispravno je dovela do handoffa, i oba su ocijenjena pozitivno.

**E — Nastavno pitanje gubi kontekst**
> **Korisnik:** I would like information about a personal loan.
> **Bot [`loan_info`]:** We offer personal loans. Eligibility depends on income, credit history and employment.
> **Korisnik:** What documents do I need?
> **Bot [`small_talk`]:** I am a demo banking assistant. You can ask about cards, loans or account information. — *ocjena 0*

Tako je završilo 5 od 10 dvokoračnih razgovora. U ostalih 5 bot je odgovorio o dokumentima za kredit, i svih 5 ocijenjeno je pozitivno.

**F — Pozdrav protumačen kao upit o računu**
> **Korisnik:** Goodbye and thank you.
> **Bot [`account_balance`]:** I cannot access your balance. — *ocjena 0*

**G — Iskren odgovor, ali korisnik treba funkciju**
> **Korisnik:** Did my salary arrive today?
> **Bot [`account_balance`]:** I cannot access real account data in this demo. A production system would use a secure account API after authentication. — *ocjena 0*

**H — Ispravno obrađen kvar vanjskog servisa**
> **Korisnik:** What is the weather in Zagreb?
> **Bot [`weather_lookup`]:** I could not retrieve current weather data. Please try again later. — *ocjena 0*

Akcija je vratila `ok: false` („External API timeout”), a bot nije izmislio podatak. Ovo je primjer dobrog ponašanja koje je svejedno negativno ocijenjeno.

## 8. Iste poruke kroz današnji router

**Postupak.** Svih 28 različitih poruka provučeno je kroz današnji router, s rutama iz Zadataka 1 i 2. Prvo pokretanje (`history_v1.txt`) otkrilo je propust iz Zadatka 1, koji je odmah ispravljen. U `card_management` dodan je primjer „How much cash can I withdraw per day?”. Puni test od 81 slučaja (`route_cases.yaml`) nakon promjene daje identične rezultate (`atm_limit_fix.txt`). Provjera povijesti zatim je ponovljena (`history_v2.txt`).

**[činjenica]**
- **Rezultat nakon popravka:** današnji router ispravno rutira 27 od 28 poruka, što pokriva 108 od 110 okreta. U prvom pokretanju bilo je 25 od 28 poruka i 104 okreta, uz strožu oznaku za SEPA pitanje.
- **Povijesne pogreške:** svih 19 okreta koji su u povijesti bili na pogrešnoj ruti danas završava na očekivanoj ruti. Primjeri:
  - „Someone stole my credit card.” → `card_blocking` (score 0.869);
  - „What is the interest rate on a car loan?” → `loan_info` (0.825);
  - „What documents do I need?” → `loan_info` (0.858), iako router ne vidi prethodni korak.

Tri poruke koje u prvom pokretanju nisu prošle su različiti slučajevi:

| Poruka | Prvo pokretanje | Nakon popravka | Ocjena slučaja |
|---|---|---|---|
| What is the daily ATM withdrawal limit? | `account_fees` (0.698) | `card_management` (0.813) | **propust iz Zadatka 1, popravljen** |
| Do you support instant SEPA payments? | fallback (0.540, ispod praga) | isto | **očekivano**: pita postoji li usluga, ne koliko košta |
| How do I change my standing order? | `card_management` (0.552, tik iznad praga) | isto | **poznati sistemski problem**, ostaje |

- **Limit bankomata.** Odgovor postoji u `card_management.md` (dnevni limit podizanja 1.000 €), ali je poruku privukao primjer „Is there an ATM fee for withdrawing cash at another bank?” iz cjenika. Znak upozorenja postojao je već u Zadatku 1: test „How do I set a higher ATM withdrawal limit?” prošao je s razlikom do druge rute od samo 0.015.
- **SEPA.** Ispod praga, pa fallback je prihvatljiv ishod. Stvarni nalaz je nedostajuća tema „plaćanja”.
- **Trajni nalog.** Isti mehanizam kao kod nebankarskih poruka tik iznad praga (poglavlje 9, nalaz 6). Poruku je privukao primjer „How can I change my PIN?”. Šteta je ograničena, jer `response_style` rute `card_management` traži da bot kaže da tema nije pokrivena.

**[interpretacija]**
- **Povijesne pogreške nisu reproducibilne s današnjom konfiguracijom.** Izvorne rute nisu mijenjane u Zadacima 1 i 2, a današnji router ne ponavlja nijednu povijesnu pogrešku routinga. Zajedno s različitim tekstovima fiksnih odgovora (poglavlje 2), to znači da su zapisi nastali na drugoj verziji bota ili da su pogreške ubačene u sintetički dataset.
- **Ruta iz povijesti nije procjena današnjeg bota.** Ruta iz povijesnih zapisa ne smije se uzimati kao procjena kvalitete današnjeg bota bez ponovne provjere, a zapis bez verzije konfiguracije to onemogućuje.
- **Provjera povijesti korisna je i kao regresijski test.** Na poruci iz stvarnog skupa otkrila je granicu koju vlastiti testni slučajevi nisu dovoljno jasno pokazali.

**[ograničenje]**
- Ponovno je provjeren samo routing. Generirani odgovori nisu, jer ovise o LLM-u i nisu deterministički.
- Primjer za limit podizanja dodan je nakon što je poruka iz povijesti viđena. Prolaz te jedne poruke zato nije neovisan dokaz. Neovisna provjera je nepromijenjeni rezultat svih 81 slučajeva u `route_cases.yaml`.

## 9. Nalazi iz ručnog testiranja (izvan dataseta)

Tijekom rada na Zadacima 1 i 2 bot je ručno testiran u Chatu (prosinac 2026., `llama3.2:3b`, prag 0.55). Ti razgovori **nisu dio analiziranog dataseta** i nisu uključeni ni u jednu metriku. Navode se jer dopunjuju nalaze iz povijesti.

| # | Nalaz | Veza s datasetom |
|---|---|---|
| 1 | `card_blocking` je od korisnika tražio datum rođenja, adresu i broj telefona. Bankarski chatbot ne smije prikupljati takve podatke u razgovoru. | isti obrazac kao razgovor B: generirani sadržaj na hitnoj kartičnoj ruti nije pod kontrolom |
| 2 | `loan_info` je izmislio kamatne stope (6–12 %) i naknade kojih nema u `loans.md` (3 rečenice). | tanki korpus; u datasetu RAG uvijek vraća isti chunk |
| 3 | `weather_lookup` je nakon neuspjele akcije (`ok: false`) izmislio „22 °C”, unatoč `llm_context` koji kaže da podatka nema. | u datasetu je ispravno obrađeno (razgovor H); ponašanje LLM-a nije stabilno |
| 4 | Nakon handoffa bot nastavlja odgovarati na nove poruke. | dataset nema poruka nakon handoffa, pa ovo ne može pokazati |
| 5 | Poruke na hrvatskom: 1 od 8 ispravno rutirana, svi scoreovi ispod praga. | dataset nema nijednu poruku na hrvatskom |
| 6 | Nebankarske poruke tik iznad praga dobivaju bankarsku rutu (cijena kino ulaznice 0.556, Netflix lozinka 0.552, radno vrijeme dućana 0.720). | isti mehanizam kao „Goodbye and thank you.” → `account_balance` |
| 7 | Router ne razlikuje pitanje od zahtjeva unutar iste teme. Primjer: „How do I take part in the prize game?” → ruta za prijavu (0.911 naspram 0.900). | rute s nuspojavama trebaju dodatnu provjeru (riješeno u Zadatku 2 provjerom namjere u akciji) |

## 10. Problemi, rubni slučajevi i ograničenja chatbota

**Prednosti** (*[interpretacija]* na temelju gornjih podataka):
- Za jasne, izričite zahtjeve s ključnim riječima routing je stabilan i točan. Vremenska prognoza, Redis demo i upiti o računu i transakcijama točni su u svih 30 okreta, a pozdravi i zahvale u 10 od 12 (iznimka je „Goodbye and thank you.”).
- Kad je ruta ispravna, RAG i small talk odgovori dobro su prihvaćeni.
- Prepoznat handoff uvijek je ocijenjen pozitivno.
- Bot iskreno priznaje ograničenja demoa (podaci o računu) i, u zapisima, ne izmišlja podatke kad vanjski servis zakaže.

**Slabosti i rubni slučajevi:**

1. **Hitni kartični slučajevi ovise o embeddingu i LLM-u.** Pogreška routera ili modela daje odgovor koji može nanijeti štetu (razgovori A, B; ručni nalaz 1).
2. **Promašen handoff.** Izričit zahtjev za čovjekom promašen je u trećini slučajeva (4/12), a nakon handoffa bot ne prestaje odgovarati (ručni nalaz 4).
3. **Nema konteksta razgovora.** Router odlučuje samo na temelju zadnje poruke, pa kratka nastavna pitanja nemaju dovoljno signala (razgovor E).
4. **Fallback ne vodi nikamo.** Ne navodi teme, ne nudi čovjeka i ne razlikuje „ne znam temu” od „nisam siguran” (13/13 negativnih).
5. **Granice tema.** Kratke poruke s riječima drugih tema („car” → card, „thank you” → account) i teme koje se preklapaju (limit naspram naknade za bankomat) završavaju na krivoj ruti. Prag 0.55 propušta nebankarske poruke (ručni nalaz 6).
6. **Odgovor nije vezan uz izvor ili akciju.** RAG odgovor bez dokumenata i dalje se generira. Brojevi iz akcija prolaze kroz LLM (10 → 11).
7. **Nedostajuće funkcije i teme:** stvarni podaci o računu nakon autentikacije, otvaranje računa i štednja, upravljanje trajnim nalozima, hrvatski jezik.
8. **Mjerenje:** nema verzije konfiguracije, scorea routera ni razloga ocjene, a ocjena postoji samo na zadnjem odgovoru.

**Ograničenja ove analize** (*[ograničenje]*):
- Sintetički i skriptirani podaci: 28 različitih poruka i ponavljanja po 10 puta. Postoci se ne smiju čitati kao udjeli stvarnih korisnika.
- Očekivane rute ručno je odredio jedan autor, bez provjere drugog označivača.
- Kategorije „ograničenje funkcionalnosti” i „pogrešan sadržaj” dodijeljene su ručno.
- Za pojedine rute ima malo ocjena (5 za `account_balance`), pa su usporedbe među rutama indikativne, a ne statistički pouzdane.
- Ne zna se s kojom su verzijom bota zapisi nastali, pa se nalazi o routingu odnose na tu nepoznatu verziju. Današnji router provjeren je zasebno (poglavlje 8).

## 11. Zaključci

1. **[metrika] Pogrešna ruta je glavni uzrok nezadovoljstva.** Uzrokuje 19 od 35 negativnih ocjena, a nijedan odgovor na pogrešnoj ruti nije ocijenjen pozitivno. Najveći utjecaj na zadovoljstvo zato ima točnost routinga, a ne kvaliteta formulacije odgovora.
2. **[interpretacija] Najveći rizik nije nezadovoljstvo, nego šteta.** Odgovor na ukradenu karticu bez uputa za blokadu, savjet da se kod zlouporabe čeka i (ručno) traženje osobnih podataka nastaju jer hitne kartične situacije prolaze kroz isti vjerojatnosni put (embedding → LLM) kao i small talk.
3. **[činjenica] Zahtjev za čovjekom nije pouzdano prepoznat (8/12).** Kad jest prepoznat, korisnici su zadovoljni (8/8).
4. **[metrika] Fallback je bez iznimke negativno ocijenjen (13/13).** Dio tema koje su završavale fallbackom danas je pokriven (4 od 10 okreta, a 2 djelomično). Sam fallback odgovor ostaje slaba točka, a štedni računi i trajni nalozi i dalje nisu pokriveni.
5. **[interpretacija] Kontekst razgovora nedostaje.** To je jedini višekoračni obrazac u podacima, ali je 50 % neuspješan. U stvarnim razgovorima nastavna pitanja vrlo su česta.
6. **[interpretacija] Odgovori koji moraju biti točni ne bi smjeli prolaziti kroz LLM.** To vrijedi za brojeve iz akcija, hitne upute i statuse. I dataset (10 → 11) i ručni testovi (izmišljena temperatura, izmišljene kamate) pokazuju da LLM te podatke mijenja ili izmišlja.
7. **[ograničenje] Iz ovih zapisa ne može se procijeniti kvaliteta današnjeg bota.** Zapisi nisu nastali s jednom, poznatom konfiguracijom bota. Za buduću analizu ključno je bilježiti verziju i score routera.

## 12. Prioritizirane preporuke

Prioritet je određen prema riziku za korisnika i banku, zatim prema broju pogođenih razgovora. Trud je gruba procjena.

| Prioritet | Preporuka | Problem koji rješava | Dokaz | Trud |
|---|---|---|---|---|
| **P1** | **Hitne kartične slučajeve odgovarati fiksnim, provjerenim tekstom.** Ključne riječi (stolen, lost, fraud, unauthorized…) prepoznavati determinističkim pravilom prije semantičkog routera; `card_blocking` pretvoriti u statičnu rutu ili akciju s `assistant_message_override`. Bot nikad ne traži osobne podatke. | štetni i nepouzdani odgovori u hitnim situacijama | razgovori A, B, C; ručni nalaz 1 | nizak |
| **P1** | **Deterministički handoff i stanje „predano agentu”.** Pravilo za izričite zahtjeve (human, agent, real person, support, „not helping”) prije routera; nakon handoffa bot više ne odgovara automatski. | promašen handoff kod nezadovoljnih korisnika | 4/12 promašeno, sva 4 negativna; ručni nalaz 4 | nizak–srednji |
| **P1** | **Bilježiti verziju konfiguracije i odluku routera u svaku poruku:** hash `routes.yaml`, model, prag, score, druga ruta i njezin score. | bez toga se pogreške ne mogu reproducirati ni pratiti kroz verzije | poglavlja 2 i 8 | nizak |
| **P2** | **Zamijeniti fallback korisnim odgovorom.** Navesti teme koje bot pokriva i ponuditi čovjeka. Za score tik iznad ili ispod praga, ili za malu razliku prve dvije rute (npr. < 0.03), postaviti pitanje za pojašnjenje umjesto nagađanja. | 13/13 negativnih fallbackova; nebankarske poruke iznad praga | poglavlje 4; ručni nalaz 6 | srednji |
| **P2** | **Kontekst za nastavna pitanja.** Kad je poruka kratka ili niskog scorea, uključiti prethodnu korisničku poruku u embedding ili dati prednost ruti prethodnog okreta. | gubitak konteksta u dvokoračnim razgovorima | 5/10 neuspješnih, svih 5 negativno | srednji |
| **P2** | **Utemeljenost RAG odgovora.** Proširiti `loans.md` i `card_blocking.md` stvarnim (simuliranim) podacima. Ako RAG ruta ne dohvati nijedan dokument, ne generirati odgovor nego vratiti siguran tekst. Pratiti udio odgovora bez dokumenata. | izmišljene kamate, odgovori bez izvora | 6/6 RAG odgovora bez dokumenata na pogrešnoj ruti; ručni nalaz 2 | srednji |
| **P2** | **Dodati nedostajuće teme i provjeravati granice.** Ruta ili dokument za plaćanja (instant SEPA, trajni nalozi) i za otvaranje računa i štednju. `history_cases.yaml` pokretati uz svaku izmjenu ruta. Granica limit/naknada za bankomat već je popravljena tijekom ove analize. | fallback za česte bankarske teme; slabe granice ruta | poglavlje 8; fallback teme | nizak–srednji |
| **P3** | **Vrijednosti iz akcija prikazivati izravno** (`assistant_message_override`), osobito kod neuspjeha. Ne upisivati vanjski ID korisnika u Redis ključeve i rezultate akcija (pseudonim, npr. hash). | promijenjeni ili izmišljeni brojevi; nepotrebni osobni podaci | 10 → 11; ručni nalaz 3; ključ s user ID-om | nizak |
| **P3** | **Bolje mjerenje zadovoljstva:** ocjena po odgovoru (ne samo na kraju), kratak razlog uz negativnu ocjenu („netočno”, „nije ono što sam pitao”, „treba mi funkcija”), praćenje ponovljenih pitanja i napuštanja razgovora. | ocjena miješa routing, sadržaj i nedostajuću funkciju | poglavlje 5 | srednji |
| **P3** | **Odluke o proizvodu:** autentificirani pristup podacima računa (najčešća tražena funkcija koju bot ne može ispuniti: 10 ispravno rutiranih okreta) i podrška za hrvatski, ako su ciljni korisnici u Hrvatskoj. | iskreni, ali negativno ocijenjeni odgovori; hrvatske poruke završavaju fallbackom | `account_balance` 0/5 pozitivnih; ručni nalaz 5 | visok |

**Mjerenje napretka.** Nakon svake iteracije provući `bot/tests/route_cases.yaml` i `bot/tests/history_cases.yaml` kroz `eval_routes.py`. Pratiti:
- udio okreta na očekivanoj ruti;
- udio promašenih handoffova;
- udio fallbacka s ponuđenim temama i čovjekom;
- udio RAG odgovora bez dokumenata;
- udio negativnih ocjena po uzroku (kategorije iz poglavlja 5).

## Datoteke

| Datoteka | Sadržaj |
|---|---|
| `analiza_razgovora.ipynb` | izvršena bilježnica: učitavanje, provjere, sve metrike, grafovi, kvalitativni ispisi |
| `metrike.json` | sve brojke koje se navode u izvještaju |
| `oznake_namjera.csv` | ručne oznake očekivane rute za 28 različitih poruka, s obrazloženjem |
| `figures/` | grafovi korišteni u izvještaju |
| `requirements.txt` | paketi za ponovno pokretanje bilježnice |
| `../bot/tests/history_cases.yaml`, `../bot/tests/results/history_v1.txt`, `history_v2.txt` | provjera istih poruka današnjim routerom, prije i nakon popravka |
| `../bot/tests/results/atm_limit_fix.txt` | puni test routinga nakon popravka (bez regresija) |

Datoteke za provjeru današnjim routerom namjerno su u `bot/tests/`, a ne u `analysis/`. Pokreće ih API kontejner, u koji je montiran samo direktorij `bot/`, a služe i kao regresijski test za buduće izmjene ruta.
