# Uporabniška dokumentacija

[English](user-guide.md)

Video Anonymizer v videoposnetkih zakrije registrske tablice in obraze. Posnetki ne zapustijo vašega računalnika. Splet se uporabi samo ob prvem zagonu, ko se prenese model za tablice.

> **Zaznava ni popolna.** Rezultat pred objavo vedno preglejte ([Pregled pred objavo](#pregled-pred-objavo)).

## Kazalo
1. [Zahteve](#zahteve)
2. [Namestitev](#namestitev)
3. [Hitri začetek](#hitri-začetek)
4. [Delo v oknu](#delo-v-oknu)
5. [Delo v ukazni vrstici](#delo-v-ukazni-vrstici)
6. [Pregled pred objavo](#pregled-pred-objavo)
7. [Nastavljanje pragov](#nastavljanje-pragov)
8. [Kdaj se zakrivanje začne in konča](#kdaj-se-zakrivanje-začne-in-konča)
9. [Ukazi in možnosti](#ukazi-in-možnosti)
10. [Kaj nastane na disku](#kaj-nastane-na-disku)
11. [Omejitve, ki jih morate poznati](#omejitve-ki-jih-morate-poznati)
12. [Odpravljanje težav](#odpravljanje-težav)

## Zahteve
- Mac z Apple Silicon. Razvito in preizkušeno na M2 Pro s 16 GB pomnilnika in macOS 27.
- `ffmpeg` s podporo za `hevc_videotoolbox` in `uv`. Oboje namestite s Homebrew: `brew install ffmpeg uv`.
- Prostor na disku: izhodni video je približno tako velik kot izvirnik.
- Čas: zaznavanje obdela približno 4,7 sličice na sekundo, torej traja okoli 6-krat dlje od posnetka s 30 sličicami na sekundo. Za 331 s dolg posnetek 2560×1920 je trajalo 34 minut, izdelava videa pa še okoli 2 minuti.

## Namestitev
V mapi projekta zaženite:
```bash
uv sync
```
Ukaz namesti Python 3.13 in knjižnice. Potrebna sta še dva modela:

- **Model za tablice** se ob prvem zagonu prenese sam.
- **Model za obraze** (`models/yolov8l-face-960x1280.mlpackage`) pripravite enkrat:
  ```bash
  uv run scripts/export_face_model.py
  ```
  Skripta prenese uteži (88 MB) in knjižnice za izvoz, preveri kontrolno vsoto uteži in shrani model v `models/`.

Modela imata svoje licenčne pogoje. Preverite jih, preden orodje ali modela delite ali uporabite komercialno: [Licence in odvisnosti](tehnicna-dokumentacija.md#licence-in-odvisnosti).

## Hitri začetek
V oknu:
```bash
uv run video-anonymizer gui posnetek.mp4
```

V ukazni vrstici, za posnetek ene kamere:
```bash
uv run video-anonymizer run posnetek.mp4
```

Če so v eni sliki štiri kamere (mozaik 2×2):
```bash
uv run video-anonymizer run posnetek.mp4 --grid 2x2
```

Rezultat je `output/posnetek_anon.mp4`. Drugo mapo izberete z `-o`.

## Delo v oknu
```bash
uv run video-anonymizer gui
```
Dodate lahko ime videa in izhodno mapo: `gui posnetek.mp4 -o output`. Okno in ukazna vrstica uporabljata iste shranjene zaznave, zato jih okno prepozna tudi, če ste jih naredili z ukazom `run`.

Jezik izberete desno zgoraj in izbira se zapomni. Prvič okno uporabi jezik sistema, če prevoda zanj ni, pa angleščino.

### 1. Zaznavanje
Pri *Kamere v sliki* izberite razpored. Napačen razpored poslabša zaznavo, zato ga preverite pred dolgim zaznavanjem. Nato izberite:
- **Poskus**: obdela kratek izsek, privzeto 20 sekund. Shrani se v ločene datoteke (`posnetek_poskus_anon…`) in ne prepiše zaznav celotnega videa.
- **Zaznaj v celotnem videu**: traja dlje, vendar ga potrebujete samo enkrat.

Med delom vidite preostali čas, računalnik pa ne zaspi. Če obdelavo prekličete, se nedokončano zaznavanje zavrže.

### 2. Predogled
Spremembe nastavitev se takoj pokažejo na izbrani sličici.
- Trakova pod sliko kažeta, kje v videu so zakriti obrazi (rdeče) in tablice (rumeno). S klikom skočite na izbrano mesto.
- Puščici levo in desno premikata po eno sličico, s tipko Shift po 30.
- *Izvirnik* pokaže sliko brez zakrivanja.
- *Kandidati* pokaže šibkejše zaznave, ki ostanejo **nezakrite**.

### 3. Označevanje
Z označevanjem ugotovite, kateri pragovi so primerni za vaše posnetke. Na vsaki kartici presodite, ali je v okvirju res obraz ali tablica.

| Tipka | Pomen |
|---|---|
| `P` (ali `Y`) | pravilno: to je res obraz ali tablica |
| `N` | napačno |
| `U` | počisti oznako |
| puščice | premik med karticami |

- Najprej so prikazani neoznačeni **kandidati**. Pri njih »pravilno« pomeni, da bi jih bilo treba zakriti, pa zdaj niso.
- Če niste prepričani, kartico pustite neoznačeno.
- Naj ostane izbran *Naključni vrstni red*. Potem je že prvih nekaj strani pošten vzorec in vam ni treba označiti vsega. Za prvo oceno zadošča približno 5 strani obrazov in 5 strani tablic.
- Oznake se shranjujejo sproti in ostanejo veljavne tudi po spremembi pragov.
- Oznake iz HTML pregleda prevzamete z gumbom *Prevzemi oznake iz HTML pregleda*. Datoteka `posnetek_anon_labels.json` mora biti v mapi `posnetek_anon_report/`, gumb pa se pokaže le, dokler v oknu še nimate oznak.

### 4. Ocena pragov
Kliknite *Izračunaj*. Tabela za vsak prag pokaže, koliko pravih in koliko napačnih označenih mest bi bilo zakritih. Z gumbom *Uporabi* prag prevzamete. Kako izbrati, je opisano v razdelku [Nastavljanje pragov](#nastavljanje-pragov).

### 5. Izdelava videa
*Izdelaj anonimiziran video* uporabi trenutne nastavitve. Obstoječo datoteko zamenja šele po vaši potrditvi.

> Predogled z vključenim *Izvirnikom* in zavihek *Označevanje* kažeta **nezamegljene** slike. Na disk se ne shranijo, zaslona pa takrat ne delite.

## Delo v ukazni vrstici
Sporočila ukazne vrstice so v angleščini.

### 1. Preglejte posnetek
```bash
uv run video-anonymizer info posnetek.mp4
```
Izpiše ločljivost, število sličic na sekundo, trajanje in ali ima posnetek zvok.

### 2. Naredite poskus
Obdelajte 20 sekund od 100. sekunde naprej in rezultat preglejte:
```bash
uv run video-anonymizer run posnetek.mp4 -o poskus --start 100 --limit 20 --report poskus
```

### 3. Obdelajte celoten posnetek
```bash
caffeinate -i uv run video-anonymizer run posnetek.mp4 -o output --report output
```
`caffeinate -i` poskrbi, da računalnik med delom ne zaspi. Če obdelavo prekinete s Ctrl-C ali spodleti, ne ostane delno izdelan video.

### 4. Obdelajte celo mapo
```bash
uv run video-anonymizer run mapa/s/posnetki -o output
```
- Obdelajo se vse datoteke `.mp4`, `.mov`, `.mkv` in `.m4v`, tudi v podmapah. Podmape se ohranijo v izhodu.
- Že izdelani videi se **preskočijo**, zato lahko prekinjeno obdelavo mape nadaljujete z istim ukazom.
- Če en video spodleti, se obdelava nadaljuje z naslednjim. Na koncu se izpiše seznam neuspelih, izhodna koda pa je 1.
- Možnosti, na primer `--grid`, veljajo za vse videe v mapi.

### Sprememba nastavitev brez ponovnega zaznavanja
Zaznave se shranijo in znova uporabijo, zato novo različico istega videa dobite brez dolgega čakanja (331 s posnetek v približno 2 minutah):
```bash
uv run video-anonymizer run posnetek.mp4 -o output --mode mask --overwrite
```
Ukazna vrstica si nastavitev **ne zapomni**. Ob vsakem zagonu znova navedite vse, kar ni privzeto, tudi `--grid` in pragove. Tudi nastavitev iz okna ne prevzame.

Novo zaznavanje je potrebno, če spremenite:
- vhodno datoteko, `--start` ali `--limit`,
- `--grid`, `--detect-every`, `--backend` ali `--plate-backend`,
- prag na vrednost, **nižjo** od najnižje shranjene. To je najnižja od vrednosti `--weak-conf` in praga iz prvega zaznavanja, torej s privzetimi nastavitvami 0,10.

## Pregled pred objavo
Izdelani video si vedno oglejte v celoti. Pri tem pomagata poročilo in pregled z označevanjem.

### Poročilo (`--report`)
Mapa `posnetek_anon_report/` vsebuje:
- `frame_….jpg`: vsako 60. sličico, **že anonimizirano**, z narisanimi okvirji. Rdeč okvir je obraz, rumen tablica. Debel okvir pomeni zaznavo, tanek (oznaka `held`) pa sličico, ki je dopolnjena med zaznavami ali ob njih. `FACE #3 0.47` pomeni obraz, sled številka 3, zaupanje 0,47.
- `report.json`: seznam vseh sledi s kamero, časom in zaupanjem.

Predogledi so anonimizirani tako kot video, zato lahko tudi na njih ostane kaj nezakritega. Pred deljenjem preglejte tudi te.

### HTML pregled (`--review-dir`): ni za deljenje
Večino tega dela lažje opravite v [oknu](#3-označevanje). HTML pregled je uporaben, če želite označevati v brskalniku.
```bash
uv run video-anonymizer run posnetek.mp4 -o output --report output --review-dir zasebno --overwrite
```
Nastane `zasebno/posnetek_anon_review_PRIVATE/review_UNBLURRED.html` z izrezki **izvirnih, nezamegljenih** slik. Hranite ga ločeno od izhoda in ga nikomur ne pošiljajte.

- Kartice označite s *Pravilno* ali *Napačno*. Oznake se hranijo v brskalniku.
- *Izvozi oznake (JSON)* prenese `posnetek_anon_labels.json`.
- Kartice z napisom KANDIDAT niso zakrite, kartice z napisom ODSTRANJENA pa je izločil `--min-hits`.
- Jezik izberete v meniju na vrhu.
- Kamere so tu oštevilčene od 0, v oknu od 1.

## Nastavljanje pragov
Zaznava dela dve vrsti napak:
- **spregledano**: obraz ali tablica ostane vidna,
- **odvečno**: zakrito je nekaj, kar ni ne obraz ne tablica.

Za zasebnost je spregledano hujše, zato so privzeti pragovi nizki (0,25). **Nižji prag** zakrije več in povzroči več odvečnih zakritij. **Višji prag** zakrije manj.

### V oknu
1. Označite vzorec kandidatov in nekaj zakritih sledi.
2. V *Oceni pragov* kliknite *Izračunaj*.
3. Izberite najvišji prag, pri katerem so še zakrita vsa prava mesta, ali nižjega, če je odvečnih zakritij malo.
4. Učinek preverite v *Predogledu*.

### Z ukazom `tune`
1. Zaženite `run` z `--report` in `--review-dir`, označite 100 do 300 kartic in oznake izvozite.
2. Zaženite:
   ```bash
   uv run video-anonymizer tune output/posnetek_anon_report/report.json posnetek_anon_labels.json
   ```
3. Prva tabela pokaže, koliko pravih in napačnih sledi bi izgubili z višjim pragom. Predlagan je najvišji prag, pri katerem ne izgubite nobene pravilno označene sledi.
4. Če ste označili kandidate, druga tabela pokaže, koliko pravih in napačnih sledi bi dodal nižji prag.

`tune` je približek, ker sledi ne sestavi znova. Okno je natančnejše.

### Kandidati pod pragom
Kandidati so zaznave z zaupanjem od 0,25 do izbranega praga, ki ostanejo večinoma nezakrite. Z njimi izmerite, kaj z izbranim pragom izgubljate. **Pri privzetih pragovih 0,25 kandidatov ni**, pojavijo se šele, ko prag zvišate. V HTML pregledu spodnjo mejo spremenite z `--candidate-min-conf`.

### Česa oznake ne povedo
Oznake obsegajo le tisto, kar je detektor vsaj šibko zaznal. Obraz ali tablica, ki je sploh ni zaznal, se ne pokaže nikjer. To odkrijete samo z ogledom videa.

### Izkušnja z vzorčnim posnetkom
Na 331 s dolgem mozaiku s pragoma 0,55 (obrazi) in 0,6 (tablice) je bilo med označenimi zakritimi sledmi pravih 92 % obrazov (228 od 247) in 98 % tablic (330 od 336). Višja pragova bi že izgubljala prave sledi. Podatki veljajo za en posnetek in eno osebo, ki je označevala. Koliko je bilo spregledanega, še ni izmerjeno.

## Kdaj se zakrivanje začne in konča
Detektor tarčo pogosto opazi nekoliko prepozno ali jo prezgodaj izgubi. Zakrivanje se zato na obeh koncih podaljša:
1. **Do šibkih zaznav.** Če je detektor tarčo tam še delno videl (zaupanje med `--weak-conf` in pragom), se zakrivanje razteza do te zaznave, vendar največ `--max-missed` sličic daleč.
2. **Za varnostno rezervo.** Doda se še `--lead` sličic pred začetkom in `--tail` sličic po koncu, privzeto po 5.

Koliko okvirjev je zakritih na vzorčnem posnetku (331 s, pragova 0,55 in 0,6):

| `--lead` / `--tail` | Obrazi | Tablice |
|---|---|---|
| 5 / 15 | 15.633 | 27.281 |
| **5 / 5 (privzeto)** | **9.133** | **18.459** |
| 2 / 3 | 5.883 | 14.000 |
| 0 / 0 | 2.633 | 9.540 |

Če se zakrivanje predolgo vleče, zmanjšajte `--tail`, če se začne prezgodaj, pa `--lead`. Manjša rezerva pomeni večje tveganje, da ostane tarča na začetku ali koncu za hip vidna. Če je zasebnost pomembnejša od videza, vrednosti povečajte.

## Ukazi in možnosti

### `info <datoteka|mapa>`
Izpiše lastnosti videov.

### `gui [datoteka]`
Odpre okno. Možnosti: `-o`/`--output` (privzeto `output`) in `--models-dir` (privzeto `models`).

### `run <datoteka|mapa>`

**Vhod in izhod**

| Možnost | Privzeto | Pomen |
|---|---|---|
| `-o`, `--output` | `output` | Izhodna mapa. |
| `--grid SxV` | `1x1` | Razpored kamer v sliki: stolpci x vrstice. |
| `--overwrite` | ne | Zamenja obstoječe izdelke. |
| `--start`, `--limit` | 0, do konca | Začetek in dolžina obdelave v sekundah. |
| `--bitrate` | kot vir | Bitna hitrost izhoda v bitih na sekundo. |

**Zakrivanje**

| Možnost | Privzeto | Pomen |
|---|---|---|
| `--mode` | `pixelate` | `pixelate` (pikselizacija) ali `mask` (črna maska, močnejše). |
| `--cells` | `6` | Število blokov čez daljšo stranico okvirja. Manj blokov zakrije močneje. |
| `--pad` | `0.25` | Rob okoli okvirja kot delež njegove velikosti. |

**Zaznavanje in pragovi**

| Možnost | Privzeto | Pomen |
|---|---|---|
| `--face-conf` | `0.25` | Najnižje zaupanje za obraz. |
| `--plate-conf` | `0.25` | Najnižje zaupanje za tablico. |
| `--weak-conf` | `0.10` | Zaznave od te vrednosti do praga samo podaljšajo obstoječo sled. Vrednost, ki ni nižja od pragov, to izklopi. |
| `--detect-every` | `1` | Zaznavanje na vsaki N-ti sličici. Hitrejše, a najde občutno manj. |
| `--redetect` | ne | Zazna znova, tudi če so zaznave shranjene. |
| `--backend` | `native` | Izvajanje modela za obraze: `native` (Neural Engine, najhitrejše), `coreml` ali `cpu`. Zadnja dva potrebujeta model ONNX. `cpu` velja tudi za tablice. |
| `--plate-backend` | `coreml` | Izvajanje modela za tablice: `coreml` ali `cpu`. |
| `--models-dir` | `models` | Mapa z modelom za obraze. |

**Sledenje**

| Možnost | Privzeto | Pomen |
|---|---|---|
| `--max-missed` | `15` | Najdaljša vrzel med zaznavami (v sličicah), ki se še zakrije kot ena sled. Omejuje tudi podaljšanje s šibkimi zaznavami. |
| `--lead`, `--tail` | `5`, `5` | Rezerva pred začetkom in po koncu, v sličicah. |
| `--min-hits` | `1` | Izloči sledi z manj zaznavami. **Vrednost 2 je na vzorcu odstranila prave tablice in obraze.** |
| `--solo-conf` | `0.5` | Sled, ki bi jo izločil `--min-hits`, ostane, če ima zaznavo s tem zaupanjem. |

**Poročilo in pregled**

| Možnost | Privzeto | Pomen |
|---|---|---|
| `--report MAPA` | ne | Zapiše poročilo in anonimizirane predoglede. |
| `--report-every` | `60` | Razmik med predogledi v sličicah. |
| `--review-dir MAPA` | ne | Zapiše **nezamegljen** HTML pregled. Zahteva `--report`. |
| `--report-max-crops` | `600` | Največ sledi v HTML pregledu, izbranih enakomerno po zaupanju. |
| `--candidate-min-conf` | `0.25` | Spodnja meja zaupanja za kandidate v HTML pregledu. |
| `--report-max-candidates` | `200` | Največ kandidatov za vsako vrsto (obrazi, tablice). |

### `tune <report.json> <labels.json>`
Iz oznak predlaga pragove. Možnost `--min-precision` (privzeto `0.7`) določa, kolikšen delež sledi, ki jih doda nižji prag, mora biti pravih.

## Kaj nastane na disku
Za `posnetek.mp4` z `-o output --report output --review-dir zasebno`:

| Pot | Vsebina | Deljenje |
|---|---|---|
| `output/posnetek_anon.mp4` | anonimiziran video | po pregledu |
| `output/posnetek_anon_report/` | poročilo in anonimizirani predogledi | po pregledu |
| `output/posnetek_anon.detections.npz` | shranjene zaznave (samo okvirji, brez slik) | ni potrebno |
| `output/posnetek_anon.project.json` | nastavitve in oznake iz okna (brez slik) | ni potrebno |
| `output/posnetek_poskus_anon…` | datoteke poskusa iz okna | ni potrebno |
| `zasebno/posnetek_anon_review_PRIVATE/` | **nezamegljeni** izrezki | **nikoli** |

Datoteke `.detections.npz` ne brišite, če nameravate nastavitve še spreminjati, sicer bo potrebno novo zaznavanje. V `.project.json` so vaše oznake.

O izdelanem videu:
- Ločljivost se ohrani, zvok se kopira nespremenjen. Video s spremenljivo hitrostjo sličic se pretvori v stalno, trajanje pa ostane enako.
- Izvirni metapodatki, na primer lokacija, naprava in čas snemanja, ter poglavja se odstranijo.
- **Ime datoteke** izhaja iz izvirnika in lahko razkrije datum ali kraj. Pred objavo ga po potrebi spremenite.

## Omejitve, ki jih morate poznati
- **Nekaj lahko ostane vidnega.** Spregledane so predvsem majhne in oddaljene tablice (okoli 15 slikovnih pik) ter majhni in zamegljeni obrazi.
- **Zakrito je tudi kaj odvečnega**, na primer deli stavb ali kolesa.
- **Zvok ni anonimiziran.** Govor v posnetku ostane.
- **Pikselizacija je šibkejša od maske.** Za občutljive posnetke uporabite `--mode mask`.
- **Prekinjeno zaznavanje se začne od začetka.** Vmesnega shranjevanja ni.
- **Orodje samo ne zagotavlja skladnosti z GDPR.** Pregled človeka je še vedno potreben.
- **Manj preizkušeno:** zvok, zasukani videi (na primer s telefona) in spremenljiva hitrost sličic so preizkušeni samo na umetnih posnetkih. Od več podatkovnih tokov se ohranita le slika in zvok.

## Odpravljanje težav

| Sporočilo ali težava | Kaj storiti |
|---|---|
| `face model not found` | Pripravite model za obraze: `uv run scripts/export_face_model.py`. |
| `No module named 'cv2'` | Zaženite `uv sync --reinstall-package opencv-python-headless`. |
| `skipped, … exists` | Izdelek že obstaja. Če ga želite zamenjati, dodajte `--overwrite`. |
| `was made from another video` ali v oknu »podatki drugega videa« | V izhodni mapi je izdelek drugega videa z istim imenom ali starejše različice istega. Izberite drugo mapo z `-o`. |
| `INCOMPLETE: the last …s` | Konca videa ni bilo mogoče prebrati, izvirnik je verjetno okrnjen. Izdelek pokriva samo prebrani del. |
| `plate detector failed` | Model za tablice je odpovedal. Obdelava se namenoma ustavi, da ne bi nastal video z vidnimi tablicami. Poskusite z `--plate-backend cpu`. |
| `detections cache not reusable` | Ni napaka. Sprememba nastavitev zahteva novo zaznavanje, ki se začne samo. Če tega niste želeli, ga prekinite s Ctrl-C in preverite možnosti. |
| `frame count mismatch` | Videa ob izdelavi ni bilo mogoče prebrati enako kot ob zaznavanju. Izdelek ni nastal. Zaženite z `--redetect`. |
| `ffmpeg decode failed` ali `ffmpeg encode failed` | Vzrok je v izpisu nad sporočilom. Preverite, ali `ffmpeg -encoders` navaja `hevc_videotoolbox`. Če ima video zvok, je lahko vzrok njegov zapis: v `.mp4` ni mogoče kopirati vseh. |
| V oknu kartice dolgo kažejo »Nalagam …« | Stran se običajno naloži v 2 do 3 sekundah, med zaznavanjem lahko traja dlje. |
| V oknu ni kandidatov | Prag je na spodnji meji 0,25. Kandidati se pojavijo, ko ga zvišate. |
| V oknu ni mogoče znižati praga | Nižje zaznave niso shranjene. Potrebno je novo zaznavanje. |
| Obdelava je počasna | To je pričakovano. Za poskuse uporabite kratek izsek. |
