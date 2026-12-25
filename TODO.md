# TODO: nadaljnje delo in tuniranje

Stanje na 2026-12-25. Prioritete: **P0** zasebnost/pravilnost, **P1** meritve in kakovost zaznave, **P2** robustnost, **P3** kakovost kode in izkušnja. Vsaka točka ima kriterij zaključka. Kontekst: [uporabniška](docs/uporabniska-dokumentacija.md) in [tehnična dokumentacija](docs/tehnicna-dokumentacija.md), [CLAUDE.md](CLAUDE.md).

## Naslednji koraki (priporočen vrstni red)
1. Dokončati označevanje kandidatov v oknu in skupaj izbrati pragova (P1-1).
2. Označiti okvirje za priklic na vzorcu sličic (P1-2).
3. Objaviti na GitHubu po skillu `publish-check`: potrebna sta prazen repozitorij in naslov `noreply` (P2-9).
4. Boljše povezovanje sledi (P1-3), nato ponovno oceniti `--min-hits`.

## P0: zasebnost in pravilnost
- [ ] **Priklic pod pragom je neznan.** Pri 0,55/0,6 je 1350 sledi obrazov in 706 sledi tablic pod pragom, ki jih načrt ne zakrije (kandidati). Označiti jih in izmeriti, koliko je pravih (glej P1-1). *Konec:* `tune` izpiše tabelo kandidatov na označenem vzorcu in izberemo prag (ali ga ohranimo z utemeljitvijo).
- [ ] **Preveriti, da je izhod res zakrit tam, kjer so označene sledi.** Ročno pogledati 10 do 20 mest iz poročila (predogledi `frame_*.jpg`) in nekaj naključnih mest v izhodnem videu. *Konec:* seznam zgrešenih/odvečnih primerov z sekundo in kamero.
- [ ] **Ime izhoda in poročila izdajata datum/kraj** (`<ime vira>_anon.mp4`). Dodati `--rename` ali privzeto nevtralno ime. *Konec:* ime izhoda ne razkriva kraja ali datuma.
- [x] **Poglavja in metapodatki tokov** (2026-12-25): časi poglavij so ostajali v izhodu; dodan `-map_chapters -1` in test.

## P1: meritve in kakovost zaznave

### Meritve
- [ ] **P1-1 Kandidati.** Najlažje v oknu (`video-anonymizer gui`): *Prevzemi oznake iz HTML pregleda*, označiti kandidate, *Ocena pragov*. Prek HTML pregleda (izrisan 2026-10-25): izbrati *Kartice → kandidati*, označiti (Pravilno = je res obraz/tablica), izvoziti, `tune ... --min-precision 0.7`. Stanje 2026-12-25: označevanje v oknu poteka (ob 846 oznakah je bilo novih 263; vmesno: obrazi 87 pravih / 90 napačnih, tablice 84 / 2); sledi *Izračunaj* in skupen pregled. *Konec:* predlagan prag za obraze in za tablice z oceno dodanih pravih/napačnih sledi.
- [ ] **P1-2 Priklic na sličicah.** Izbrati 100 do 300 naključnih sličic, označiti vidne obraze/tablice (okvirji), izračunati, katere zakritje pokrije. Edino tako izmerimo, kaj detektor sploh ne zazna. *Konec:* priklic (pokritost označenih okvirjev) po vrsti in po kameri. Morda dodati ukaz `eval`.
- [ ] **P1-4 Tail in lead.** Na označenih sličicah izmeriti, koliko sličic po zadnji/pred prvo zaznavo je še/že res cilj, in iz tega izbrati `--lead`/`--tail` (zdaj 5/5, uporabnik uporablja 2/3). Narediti analizo repa po vzoru analize glave (šibke zaznave podprejo le ~2,3 od 15 sličic pred prvo zaznavo). *Konec:* priporočena vrednost z grafom ali tabelo.
- [x] **Tune z zaupanjem po sličici, ne samo `max_conf`.** Rešeno v oknu (*Ocena pragov* za vsak prag sestavi nov načrt); ukaz `tune` ostaja približek. Prej sled preživi prag, če je njeno najvišje zaupanje dovolj visoko (približek). Shraniti zaupanja po sličicah ali simulirati ponovno sledenje. *Konec:* predlog praga se ujema z novim izrisom na vzorcu.
- [ ] **Preveriti nedeterminizem plate detektorja na CoreML EP** (1 od 7 enakih zagonov: 1710 namesto 1694). Ponoviti 10×, primerjati CPU/CoreML, morda uporabiti fiksen način računanja. *Konec:* razlaga ali omilitev.

### Algoritmi
- [ ] **P1-3 Boljše povezovanje sledi** (razdalja in hitrost poleg IoU, ocena velikosti), da se hitre tarče ne razbijejo v sledi z eno zaznavo (502 od 650 obraznih sledi, 467 od 894 tablic). Šele nato je `--min-hits 2` varen (zdaj bi odstranil 187 pravilnih obrazov in 189 pravilnih tablic). *Konec:* delež sledi z eno zaznavo pade, `tune` pokaže 0 izgubljenih pravilnih sledi pri `--min-hits 2`.
- [ ] **Majhne tablice in obrazi.** Model za tablice dobi 1280×960 pomanjšano na 608 px. Preizkusiti zaznavo vozil/oseb (npr. RF-DETR iz `open-image-models`, licenca Apache-2.0 po navedbi) in zaznavo na povečanih izrezkih, ali zaznavo tablic v oknih 640×640 brez pomanjševanja. Meriti na označenih sličicah (P1-2). *Konec:* priklic majhnih tarč se izboljša ob sprejemljivem času.
- [ ] **Obrazi: večji model/ločljivost ali drug model.** Razmisliti o obrazih na izrezkih oseb. SCRFD ni bil boljši (nekomercialna licenca). *Konec:* primerjava na označenem vzorcu.
- [ ] **Pikselizacija proti maski.** Za občutljive primere privzeto `--mode mask`? Preveriti obnovljivost pikselizacije pri majhnih celicah.

### Tuniranje (poskusi z ukazi; ponovni izris iz medpomnilnika ≈ 2 min)
- [ ] Mreža pragov: `--face-conf` 0,35 / 0,45 / 0,55 in `--plate-conf` 0,4 / 0,5 / 0,6; za vsako število sledi, zakritih okvirjev in `tune` ocena.
- [ ] `--weak-conf` 0,05 / 0,10 / 0,15 / 0,25: koliko sličic doda šibka veriga in ali so potrjene (nižji prag od shranjenega zahteva novo zaznavo, ~34 min).
- [ ] `--lead`/`--tail` 0 / 2 / 5 / 10 po primerjavi s P1-4.
- [ ] `--max-missed` 5 / 10 / 15 / 30: premostitev vrzeli in doseg šibke verige.
- [ ] `--pad` 0,15 / 0,25 / 0,4 in `--cells` 4 / 6 / 8: kolikšen robni prostor in moč pikselizacije.
- [ ] `--candidate-min-conf` 0,15 / 0,25 / 0,35: koliko kandidatov in kakšen delež pravih.
- [ ] `--detect-every` 2 / 3 z interpolacijo: primerjati število pokritih označenih sličic in čas (zdaj ~2× hitreje, a manj zaznav).
- [ ] Drugi posnetki (en kamera, `--grid 1x1`, druga vozila/čas dneva): ponoviti označevanje, da vemo, če pragovi veljajo splošno.

## P2: robustnost
- [x] **Zasukani videi** (2026-12-25): zasuk se upošteva, test z umetnimi posnetki. Ostane preizkus s pravim posnetkom s telefona.
- [x] **Spremenljiv fps (VFR)** (2026-12-25): pretvorba v stalno hitrost z ohranjenim časom. Ostane preizkus s pravim posnetkom.
- [ ] **Zvok in tokovi:** `-c:a copy` v mp4 lahko odpove za nekatere kodeke (npr. PCM). Preklop na AAC ob nezdružljivosti in opozorilo o izpuščenih tokovih (podnapisi, podatki). Preizkusiti posnetek z zvokom (vzorca zvoka nimata).
- [ ] **Barvni prostor:** prenesti barvne oznake vira (`-colorspace`, `-color_trc`, `-color_primaries`, `-color_range`), preveriti premik barv.
- [ ] **Ostanek pri deljenju mreže** (`width % cols`) ni pokrit z zaznavo, in neparne dimenzije za `hevc_videotoolbox`.
- [ ] **Vmesna shranitev zaznave** (npr. vsakih 1000 sličic): napaka po 30 minutah zdaj izgubi celoten prvi prehod. Nadaljevanje iz delne datoteke.
- [ ] **Napredek in čas:** izpisati odstotek in ocenjen čas (trajanje vira je znano), samodejno `caffeinate` med tekom.
- [x] **Skripta za izvoz modela** (`scripts/export_face_model.py`, 2026-12-25): pripete različice, preverjena vsota SHA-256.
- [ ] **Hitrost zaznave** (zdaj ~4,7 fps, 6,4× počasneje od realnega časa): cenejši model za obraze na delih slike z osebami, manjša ločljivost v območjih brez vozil, ali kombinacija z zaznavo vozil/oseb (glej P1). Meriti priklic ob vsaki spremembi.
  - Meritev 2026-12-25 (simulacija na shranjenih zaznavah posnetka 331 s in 558 pravilnih oznakah; časi so ocene, ne meritve):
    1. Priprava slike zunaj ključavnice modela: do ~10 % hitreje, zaznave enake (34 → ~31 min).
    2. Obrazi na vsaki 2. sličici, vmesne samo ob zaznavi z zaupanjem ≥ 0,07 v bližini: 65 % klicev modela, zakritih ostane 228/228 označenih obrazov (z 1. korakom ~20 min). Na vsaki 3.: 53 % klicev, 227/228. Najprej kot možnost, privzeto izklopljena.
    3. Slabo: obrazi na vsaki 2. sličici brez dopolnjevanja (173/228) in `--detect-every 2` za tablice (267/330).
  - Prepis v Swift/Rust/C ne pomaga bistveno: 45 od 51 ms na ploščico porabi sam model na Neural Engine.
- [ ] **Drugi Macih:** preveriti `native` backend brez Neural Engine ali na M1/M3/M4, fallback na CPU z jasnim sporočilom.

- [ ] **Ugotovitve pregleda kode 2026-12-25, še odprte:** najmanjša velikost bloka pri pikselizaciji (pri 16 blokih se okvir 16 px ne spremeni), medpomnilnik ne opazi zamenjanega modela z istim imenom, `--review-dir` dovoli mapo poročila, priprava slike čaka v ključavnici modela, HTML pregled in `tune` podvajata okno.

## P2-9: licence in objava
- [x] **Izbrati licenco** (2026-12-25): MIT.
- [x] Dodati datoteko `LICENSE` na GitHubu. Glej [Licence in odvisnosti](docs/tehnicna-dokumentacija.md#licence-in-odvisnosti).
- [ ] **Uteži za obraze** (izvor Ultralytics, repozitorij kaže GPL-3.0, Ultralytics sam AGPL-3.0, WIDER FACE pogoji nepreverjeni): preveriti ali nadomestiti z modelom, ki ga lahko brez težav priporočate ali deliti (npr. lastno učenje z dovoljenimi podatki, ali drug model).
- [ ] **Uteži za tablice** (`open-image-models`: ni pogojev za uteži, YOLOv9 je GPL-3.0): razjasniti pri avtorju ali zamenjati.
- [x] `bench/bench.py` in `bench/review.py` uvažata AGPL `ultralytics`: v glavi označeni (2026-12-25).
- [x] Lokalni `git init` in prvi commit (2026-12-25), `uv.lock` je vključen.
- [x] CI, `SECURITY.md`, `CHANGELOG.md`, slika okna na narisanem posnetku (2026-12-25).
- [x] Objava na GitHubu (2026-12-25), licenca MIT dodana.
- [x] CI: E2E testi na navideznem Macu obvisijo, zato so tam preskočeni.
- [ ] Program ob obešenem `ffmpeg` čaka neomejeno: dodati časovno omejitev brez napredka z jasno napako.
- [x] GitHub: zasebna prijava ranljivosti, zaščita veje `main` (brez brisanja in prepisovanja), oznake (2026-12-25).
- [x] Izdaja v0.1.0 (2026-12-25).
- [x] Angleški `README.md`, `CONTRIBUTING.md`, predloga za prijavo napak z opozorilom o zasebnosti (2026-12-25).

## P3: kakovost kode in izkušnja
- [ ] Razdeliti `pipeline.py` (`anonymize`, `detect_pass`, `render_pass`) v manjše enote; `cli.py`: odpraviti `__import__` v `tune`.
- [ ] Linter in oblikovalnik (npr. ruff) v `pyproject.toml`; tipi (mypy/pyright).
- [ ] CI (GitHub Actions) za teste, ki ne potrebujejo VideoToolbox; e2e testi so označeni s preskokom.
- [ ] HTML pregled: avtomatski test v brskalniku (zdaj samo razčlenitev JS in izris s stubbed DOM; uporabnik ga je dejansko uporabil za označevanje 583 sledi, torej deluje na vzorcu). Možnost označevanja s tipkovnico, hiter pregled "naslednja neoznačena".
- [ ] `tune` izpis kot tabela/JSON (`--json`) in grafi pragov.
- [ ] Predogledni video z okvirji namesto posameznih sličic (možnost iz prvega vprašalnika).
- [ ] Preveriti, da `docs/` ostanejo sinhrone z `--help` (preprost test).
- [x] Grafični vmesnik (2026-12-25): predogled, označevanje, ocena pragov, izdelava.
- [x] Angleščina v oknu, HTML pregledu in uporabniški dokumentaciji (2026-12-25).
- [ ] Nadaljnji jeziki (najprej nemščina), angleška tehnična dokumentacija.
- [ ] Vmesnik: predvajanje videa, obdelava več datotek, povleci in spusti, samostojna aplikacija (.app), samodejni test strani (delno: `tests/test_gui_page.py` in skripta v skillu `gui-window`).

## Znana dejstva za odločanje
- Pri pragih 0,55/0,6 je natančnost označenih sledi 92 % (obrazi) in 98 % (tablice); lažna zakritja so le 6,7 % in 1,3 % označenih zakritih sličic. Višji prag izgubi pravilne sledi.
- `--min-hits 2` je nevaren zaradi razbitih sledi (glej P1-3).
- Zaznava traja 34 min na 331 s posnetka, ponovni izris iz medpomnilnika ≈ 2 min.
