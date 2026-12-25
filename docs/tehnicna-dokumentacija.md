# Tehnična dokumentacija

Dokument opisuje zgradbo, algoritme, formate in znane omejitve. Uporaba je opisana v [uporabniški dokumentaciji](uporabniska-dokumentacija.md), odprto delo v [TODO.md](../TODO.md).

**Stanje (25. 12. 2026):** zaznava, sledenje, zakrivanje, okno in poročila delujejo od konca do konca. Celoten 331 s mozaik (9942 sličic) je bil obdelan in delno ročno označen. Zvok, zasuk in spremenljiva hitrost sličic so preizkušeni samo na umetnih posnetkih, priklic pa ni izmerjen. Koda je pod licenco MIT.

## Kazalo
1. [Pregled](#pregled)
2. [Struktura repozitorija](#struktura-repozitorija)
3. [Cevovod](#cevovod)
4. [Varovala](#varovala)
5. [Moduli](#moduli)
6. [Algoritmi](#algoritmi)
7. [Konfiguracija (`Options`)](#konfiguracija-options)
8. [Formati podatkov](#formati-podatkov)
9. [Model za obraze: priprava](#model-za-obraze-priprava)
10. [Zmogljivost](#zmogljivost)
11. [Zasebnost in varnost podatkov](#zasebnost-in-varnost-podatkov)
12. [Testiranje](#testiranje)
13. [Razvoj](#razvoj)
14. [Rezultati na vzorčnem posnetku](#rezultati-na-vzorčnem-posnetku)
15. [Znane omejitve in tveganja](#znane-omejitve-in-tveganja)
16. [Licence in odvisnosti](#licence-in-odvisnosti)
17. [Dnevnik odločitev](#dnevnik-odločitev)

## Pregled
Orodje zakrije registrske tablice in obraze v videu. Deluje v dveh prehodih:

```
                 pass 1: DETECT (počasen, enkrat)                      pass 2: RENDER (hiter)
 video ──ffmpeg──► okvirji ──► okna ──► detektorji ──► merge ──►  .detections.npz
 (VideoToolbox)    (bgr24)     (po toku)  (Neural Engine/CoreML)       │
                                                                       ▼
                                                         PLAN (offline.py): link → select → expand
                                                                       │
 video ──ffmpeg──► okvirji ──► zakrij po načrtu ──► ffmpeg ──► <ime>_anon.mp4.part ──rename──► <ime>_anon.mp4
 (VideoToolbox)                (pikselizacija/maska) (hevc_videotoolbox + zvok)
```

Glavne odločitve:
- **Ločen prehod zaznave in izrisa.** Zaznava je 95 % časa. Njen rezultat (samo okvirji) se shrani, tako da se načrt ponovi v manj kot sekundi, izris pa v približno 6 % časa zaznave.
- **Offline sledenje.** Ker so vse zaznave znane, se sled dopolni z interpolacijo in razširi pred prvo zaznavo. Prejšnji sprotni sledilnik je puščal sličice pred prvo zaznavo nezakrite.
- **Zanesljivost pred hitrostjo.** Zakrije se tudi dvomljive zaznave. Filter šibkih sledi je privzeto izključen.

Okolje: Apple Silicon (razvito na M2 Pro, 16 GB), Python 3.13 (pripet v `.python-version`, ker `onnxruntime` nima wheelov za 3.15), `ffmpeg` z `hevc_videotoolbox`, `uv`.

## Struktura repozitorija
```
pyproject.toml          odvisnosti (uv), vstopna točka `video-anonymizer`
src/video_anonymizer/
  cli.py                argparse: info, run, gui, tune
  media.py              iskanje videov, izhodne poti, ffprobe (VideoInfo), posamezna sličica
  pipeline.py           orkestracija: FrameReader/Writer, detect_pass, make_plan, render_pass, anonymize
  detectors.py          FaceDetector (CoreML/ONNX), PlateDetector (open-image-models)
  windows.py            razrez toka v okna s prekrivanjem + združevanje zaznav
  tracker.py            BoxTracker (greedy IoU) – uporablja ga offline.link
  offline.py            link, select, attach_weak, expand, build_plan, kandidati
  detections.py         medpomnilnik zaznav (.npz) in pravila ponovne uporabe
  obscure.py            pad_box, obscure (pikselizacija/maska)
  report.py             Report: report.json, predogledi, HTML pregled
  report_html.py        predloga HTML pregleda
  tune.py               predlog pragov iz report.json + labels.json
  i18n.py, locales/     besedila okna in HTML pregleda, ena datoteka JSON na jezik
  gui/                  okno: session.py (logika brez GUI knjižnice), app.py (pywebview), index.html (stran)
tests/                  pytest (107 testov)
scripts/                export_face_model.py: prenos in izvoz modela za obraze
bench/                  skripte za primerjavo modelov (bench.py, faces2.py, review.py, profile.py)
models/                 (izven gita) modeli za obraze
sample_videos/          (izven gita) vzorčni posnetki
output/, zasebno/       (izven gita) izdelki in nezamegljeni pregledi
docs/                   dokumentacija
TODO.md                 odprto delo in poskusi
CLAUDE.md               zapiski za Claude Code
.claude/skills/         projektni skill-i za Claude Code (anonymize-video, tune-detection, export-face-model, publish-check, gui-window)
```
`.gitignore` izključuje `.venv/`, `models/`, `output/`, `sample_videos/`, `zasebno/`, `*_review_PRIVATE/` in `*_labels.json`.

## Cevovod

### Geometrija: tok in okna
`--grid CxR` razdeli sličico na **neodvisne kamere** (tokove): `sw = width // cols`, `sh = height // rows`. Vsak tok ima svoje sledi. Tok, večji od vhoda modela za obraze (`face.w × face.h`, 1280×960), se razreže v **okna** (`windows.split_windows`):
- Število oken po osi je `ceil(n / max)`, zato prekrivanje ne doda vrstice ali stolpca.
- Okna se prekrivajo za 128 px (`OVERLAP_PX`): velikost okna je `ceil((n + (k-1)·128) / k)`, zato je nekoliko večje od vhoda modela in se pomanjša (približno 5 % pri 2560×1920).
- Tok, ki gre v eno okno (npr. ploščica 1280×960 mozaika), ima eno okno.
- Zaznave več oken se združijo z `merge_detections` (IoU > 0,5 ali > 80 % površine vsebovane v boljšem okvirju, obdrži se najvišje zaupanje).

Neodvisni toki se ne združujejo. Ostanek pri deljenju (`width % cols`) ni pokrit z zaznavo.

### Pass 1: zaznava (`pipeline.detect_pass`)
- `FrameReader`: ffmpeg `-hwaccel videotoolbox … -fps_mode passthrough -f rawvideo -pix_fmt bgr24 -`, bere v niti (čakalna vrsta globine 4). Zasuk uporabi ffmpeg, zato sta `VideoInfo.width/height` prikazani velikosti. Pri spremenljivi hitrosti se doda filter `fps=R:start_time=0`, ker surova cev ne prenaša časov.
- Za vsako sličico (vsako `detect_every`-to) se pošljejo opravila (tok × vrsta × okno) v `ThreadPoolExecutor(8)`. Rezultati se zbirajo z zamikom dveh sličic (`pending`), da pospeševalnik ne čaka.
- Zaznave okna se preslikajo v koordinate toka. Rezultat so vrstice `[frame, x1, y1, x2, y2, conf]` na (tok, vrsta).
- Rezultat se shrani v `<izhod>.detections.npz` (atomarno prek `.part.npz`).
- Napaka ali Ctrl-C: ffmpeg se ubije, nič se ne shrani.

### Načrt (`pipeline.make_plan` → `offline.build_plan`)
Pragova: `face_conf` se pretvori z `effective_face_conf` (nativni model: `conf − 0,03`), tablice neposredno. Detektor teče pri nižjem pragu `min(prag, weak_conf)` (`pipeline._floor`), da pošlje tudi šibke zaznave; v načrtu so močne zaznave tiste z zaupanjem ≥ pragu, šibke pa ostale. Za vsak (tok, vrsta):
1. `link`: zaznave po sličicah se povežejo v sledi z `BoxTracker` (IoU ≥ 0,2, vrzel do `max_missed` sličic, kjer štejejo le sličice, na katerih je detektor tekel).
2. `select`: sled je izločena, če ima manj kot `min_hits` zaznav in najvišje zaupanje < `solo_conf`.
3. `attach_weak`: šibke zaznave (zaupanje med `weak_conf` in pragom) se verižijo navzven od prve (nazaj) in zadnje (naprej) močne zaznave (glej [Algoritmi](#algoritmi)). Šibke zaznave same nikoli ne ustvarijo sledi.
4. `expand`: za vsako ohranjeno sled se za vsako sličico določi okvir (glej [Algoritmi](#algoritmi)).

Rezultat je `Plan`: `frames[f]` = seznam `FrameBox` za zakrivanje, `dropped[f]` = zaznave izločenih sledi (samo za poročilo), `tracks` = vse sledi.

Z `--review-dir` se doda še `Plan.candidates`/`cand_frames` (`pipeline.add_candidates`): zaznave v `[candidate_min_conf, prag)` se povežejo v sledi (`offline.link`), obdržijo se tiste, katerih zaznave so večinoma izven zakritih okvirjev (`offline.uncovered_candidates`: zaznava je pokrita, če ≥ 50 % njene površine leži v kakršnemkoli zakritem, `--pad` razširjenem okvirju istega toka; sled je kandidat, če je ≥ 50 % zaznav nepokritih). Izris jih samo opazuje (izrezek za pregled), nikoli ne zakrije.

### Pass 2: izris (`pipeline.render_pass`)
- Ponovno dekodiranje, za vsak `FrameBox` se okvir razširi (`pad_box`, rob `--pad`, najmanj 4 px, omejeno na tok), preslika v koordinate sličice in zakrije (`obscure`).
- Izhod: `FrameWriter` (ffmpeg `rawvideo → hevc_videotoolbox`, `-b:v` iz vira, `-tag:v hvc1`, `-pix_fmt yuv420p`, `-c:a copy`, `-map_metadata -1`, `-map_chapters -1`, `-movflags +faststart`, `-f mp4`) v `<izhod>.part`.
- Po uspešnem koncu `os.replace(part, dst)`. Ob napaki ali Ctrl-C se ffmpeg procesa ubijeta in `.part` zbriše (medpomnilnik zaznav ostane).

### `anonymize` (orkestracija)
1. `get_detections` izračuna `meta` in poskusi naložiti `<izhod>.detections.npz`. Če je uporaben (`detections.reusable`), preskoči zaznavo in sploh ne naloži modelov (parameter `detectors` je lahko tudi funkcija, ki se pokliče le ob potrebi).
2. Sicer `get_detections` pokliče `detect_pass` in shrani medpomnilnik.
3. `make_plan` → `render_pass` → opcijsko `Report.finish`.
4. Vrne statistiko (`frames`, `seconds`, `detections_reused`, `missing_seconds`, `box_frames`, `tracks`, `weak_support`, `dropped_tracks`, po potrebi `report`).

Parametra `progress(stopnja, število)` in `cancel` (`threading.Event`, sproži `Cancelled`) uporablja okno.

### CLI (`cli.py`)
- `run`: izhodne poti določi `media.output_paths` (podmape vira se ohranijo, pri enakem imenu z različno končnico se ta doda). Obstoječ izhod preskoči brez `--overwrite`. Napaka enega videa ne ustavi ostalih. Izhodna koda je 1, če je kateri odpovedal ali ni bil prebran do konca. Modeli se zgradijo ob prvi potrebi in enkrat za vse videe. Poročila in pregledi sledijo podmapam.
- `gui`: odpre okno (`gui.app.run`).
- `--review-dir` zahteva `--report` (`parser.error` sicer).
- `tune`: kliče `tune.tune(report.json, labels.json, min_precision)`.

## Varovala
Vsako od teh pravil preprečuje napako, pri kateri bi program javil uspeh, tablice ali videi pa bi ostali nezakriti. Preverja jih predvsem `tests/test_robustness.py`.

| Varovalo | Kje | Zakaj |
|---|---|---|
| Neznana napaka modela za tablice ustavi video | `detectors._CheckedSession` | `open_image_models` vsako napako vrne kot »ni tablic«. Dovoljena je samo znana napaka CoreML ob sliki brez zaznav (`zero elements`). |
| Število sličic pri izrisu mora biti enako kot pri zaznavi | `render_pass` | Sicer bi nastal nezakrit rep (`frame count mismatch`). |
| Izhod se pojavi šele po uspehu | `render_pass` | Piše se v `.part`, ob napaki ali prekinitvi se ta izbriše. |
| Obstoječ izhod velja za narejenega samo, če je iz istega vira | `cli`, `detections.same_source` | Istoimenski videi iz različnih map so bili prej tiho preskočeni. Vir se preveri po velikosti in času spremembe v shranjenih zaznavah. Če teh ni, se izhod preskoči z opozorilom. |
| Lastni izdelki niso vhod | `media.find_videos` | Izpustijo se videi ob svoji datoteki zaznav in gnezdena izhodna mapa. |
| Okrnjen vhod da izhodno kodo 1 | `media.missing_seconds` | Prebrani del je zakrit, konec pa manjka. |
| Pregled zahteva ločeno možnost | `cli`, `Report` | Izvirni piksli se brez `--review-dir` ne hranijo niti v pomnilniku. |

## Moduli

### `detectors.py`
- `FaceDetector(model, backend, conf, nms_iou=0.45)`:
  - `native`: `coremltools` `MLModel` (fp16 `.mlpackage`), `ComputeUnit.CPU_AND_NE`. Vhod je slika (`imageType`), velikost se prebere iz modela.
  - `coreml`/`cpu`: ONNX prek `onnxruntime`.
  - Predobdelava: letterbox v velikost modela (če okno že ustreza, brez kopiranja), BGR→RGB. Izhod YOLOv8-face `(1, 5, N)` (cx, cy, w, h, conf), filter po pragu, NMS (`cv2.dnn.NMSBoxes`), preslikava nazaj v koordinate okna.
  - **Odmik 0,03** (`NATIVE_CONF_OFFSET`): fp16 model daje nekoliko nižja zaupanja kot ONNX. Na 240 sličicah vzorca odmik povrne vse zaznave ONNX modela pri pragu 0,25. Uporabljata ga `FaceDetector` in `pipeline` (`effective_face_conf`).
  - **Ključavnica** (`_lock`): en model si deli več niti. `coremltools` ne dokumentira varnosti `predict()` med nitmi, pospeševalnik pa klice tako ali tako izvaja zaporedno. Zdaj zajema tudi pripravo slike. Premik priprave iz ključavnice bi po oceni prihranil do 10 % časa.
- `PlateDetector(backend, conf)`: ovojnica okoli `open_image_models.LicensePlateDetector` (`yolo-v9-s-608-license-plate-end2end`). Na CoreML knjižnica ob sličici brez zaznav zabeleži napako (`dynamic shape … zero elements`), ki je neškodljiva. Vsako drugo napako `_CheckedSession` sproži znova (glej [Varovala](#varovala)). Logerji `open_image_models*` in `onnxruntime` so utišani.

### `tracker.py`
`BoxTracker(max_missed, match_iou=0.2)`: požrešno združevanje po IoU (padajoče), hitrost je glajena (0,5 · prejšnja + 0,5 · nova). `Track.last_det` pove, katera zaznava je bila zadnja ujemana (za `offline.link`). Napovedani okvir pri zgrešitvah: `box + vel · min(missed, 5)`.

### `offline.py`
Glej [Algoritmi](#algoritmi).

### `report.py`
Glej [Formati podatkov](#formati-podatkov). `Report.observe` hrani izrezek izvirne sličice z najvišjim zaupanjem **samo**, če je nastavljen `review_dir` (izvirni piksli se sicer ne hranijo niti v pomnilniku). Izrezki se pomanjšajo na 128 px.

### `tune.py`
Za vsako vrsto: izpiše tabelo (prag zaupanja → izgubljene pravilne sledi, odstranjene napačne sledi in sličice). Predlog: najvišji prag, pri katerem se ne izgubi nobena označena pravilna sled (za obraze se prišteje 0,03 zaradi odmika). Sledi z `dropped: true` obravnava ločeno in opozori, če je filter `min-hits` že odstranil pravilne sledi. Z označenimi kandidati (`cand:` ključi) doda razdelek za vsako vrsto: za vsak mogoč nižji prag T vzame kandidate z `max_conf ≥ T` in izpiše dodane prave in napačne sledi, natančnost dodanih in napačne sličice; predlog je najnižji T z natančnostjo ≥ `--min-precision` (privzeto 0,7). Pri obrazih predlog prišteje 0,03 (odmik nativnega modela, v poročilu se ne beleži zaledje, zato velja za `--backend native`).

### `gui/`
`Session` drži stanje in vso logiko, njene javne metode kliče stran prek mostu `pywebview` (`window.pywebview.api`). `Api` v `app.py` doda le pogovorna okna za datoteke. Stran se naloži kot niz, lokalnega spletnega strežnika ni, nezamegljene slike potujejo samo v procesu.
- **Predogled:** `media.grab_frame` dekodira eno sličico (~0,15 s) z iskanjem pol sličice prej, preverjeno enako zaporednemu dekodiranju. Zakrije jo ista koda kot izris. Načrt (~0,5 s za 9942 sličic) je v majhnem predpomnilniku po nastavitvah.
- **Oznake so sidra** `(vrsta, tok, sličica, okvir najboljše zaznave)`, ne id-ji sledi. Id-ji se ob drugem pragu preštevilčijo, sidro ostane. Sled je označena, če vsebuje zaznavo na sidru z IoU > 0,7.
- **Ocena** (`evaluate`) za vsak prag sestavi nov načrt in preveri, ali je sidro zakrito (≥ 50 % površine). Zato nima približka `max_conf`, ki ga uporablja `tune`. Meri pa samo na sličici sidra.
- **Prevzem starih oznak:** `report.json` ne beleži nastavitev, zato se praga izpeljeta iz najšibkejših sledi, vsaka označena sled pa se primerja s poročilom (število zaznav, zaupanje). Ob enem samem neujemanju se ne uvozi nič.
- **Nalaganje izrezkov:** vsak izrezek zahteva dekodiranje sličice (~0,15 s, pri štirih hkrati ~0,3 s). Stran hkrati zahteva največ 4 in ob menjavi strani opusti čakajoče (`loadShot`, `pump`). Že naložene hrani v pomnilniku (do 480).
- **Jezik:** vsa besedila strani in sporočil so v `locales/<jezik>.json` (`i18n.say`). Stran dobi vse jezike vgrajene, zato preklop ne zahteva ponovnega nalaganja. Izbira se shrani v `~/Library/Application Support/video-anonymizer/window.json`, prvič pa velja jezik sistema (`i18n.system_language`), sicer angleščina. HTML pregled ima svoj meni. Ukazna vrstica in napake jedra ostanejo angleške.
- **Istovetnost videa:** `Session` zavrne izhodno mapo, v kateri so zaznave ali oznake drugega videa z istim imenom.
- **Opravila** tečejo v eni niti, z `progress` in `cancel` (`pipeline.Cancelled`). Izris nikoli ne zažene zaznavanja. Pragov pod shranjenimi okno ne dovoli. Poskus ima svoje ime (`<ime>_poskus`), da ne prepiše zaznav celotnega videa.

## Algoritmi

### `link(per_frame, kind, stream, max_gap)`
`per_frame[f]` je seznam zaznav ali `None` (detektor na tej sličici ni tekel, glej `--detect-every`). Za vsako sličico z zaznavami se pokliče `BoxTracker.update`. Za vsako sled s `last_det ≥ 0` se zabeleži `(frame, okvir, zaupanje)` v `TrackRec`.

### `select(tracks, min_hits, solo_conf)`
`dropped = len(frames) < min_hits and max_conf < solo_conf`. Privzeto `min_hits = 1`, torej se nič ne izloči.

### `attach_weak(track, weak, reach)`
Verižno od prve močne zaznave nazaj in od zadnje naprej, vsako do `reach` (= `max_missed`) sličic. Na vsaki sličici se vzame šibka zaznava z največjim IoU s trenutnim okvirjem (prag `WEAK_MATCH_IOU = 0,1`, ohlapnejši kot pri povezovanju, ker so šibke zaznave manjše in bolj zamegljene). Veriga se ustavi po več kot `WEAK_MAX_GAP = 2` zaporednih sličicah brez zadetka ali na robu videa. Sličice, na katerih detektor ni tekel (`None`), se preskočijo in se ne štejejo kot zgrešitev. Rezultat sta `track.pre` (zaporedje od najzgodnejše) in `track.post`.

### `expand(track, n_frames, tail, lead)`
Vrne `frame → (okvir, zaupanje, missed)`:
- sličice z močno zaznavo: okvir zaznave, `missed = 0`;
- sličice šibkih verig: okvir šibke zaznave, `missed = 1`;
- med zaporednimi zapisi (šibki in močni skupaj): linearna interpolacija (`missed = 1`), zaupanje bližnjega;
- pred najzgodnejšim zapisom `lead` sličic in po najkasnejšem `tail` sličic: okvir ± hitrost (prvih/zadnjih dveh zapisov, dušena z 0,5) × `min(k, 5)`, torej ekstrapolacija največ 5 sličic, nato se okvir drži. Omejeno na `[0, n_frames)`.

Brez šibkih dokazov se zakrivanje torej začne `lead` sličic pred prvo in konča `tail` sličic po zadnji zaznavi. Prvotno je bilo oboje fiksnih 15 sličic. Meritev na 10 s vzorca je pokazala, da šibke zaznave v povprečju podprejo le 2,3 od 15 sličic pred prvo zaznavo (mediana 0, 40 od 79 sledi brez dokaza), zato je bila slepa razširitev večinoma odvečna. Za rep takšna meritev ni bila narejena: privzeta vrednost 5 je presoja, ne izmerjena meja.

### `merge_detections`
Padajoče po zaupanju, vsaka zaznava se zavrže, če je IoU z že sprejeto > 0,5 ali če je > 80 % njene površine v sprejeti (odrezan objekt na robu okna).

### `obscure`
`pixelate`: ROI se pomanjša (`INTER_AREA`) tako, da ima daljša stran `cells` blokov, nato poveča (`INTER_NEAREST`). `mask`: ROI = 0.

## Konfiguracija (`Options`)
Vse možnosti `run` so polja `pipeline.Options` (privzete vrednosti so tam in v `cli.py`); opis za uporabnika je v [uporabniški dokumentaciji](uporabniska-dokumentacija.md#ukazi-in-možnosti).

| Skupina | Polja | Kje se uporabijo |
|---|---|---|
| Geometrija | `grid` | `_geometry`, `split_windows` (detect pass), `make_plan`, `render_pass` |
| Zaznava | `face_conf`, `plate_conf`, `weak_conf`, `backend`, `plate_backend`, `detect_every`, `redetect`, `models_dir` | `build_detectors` (detektor teče pri `min(prag, weak_conf)`), `_meta` (pravila medpomnilnika), `detect_pass` |
| Sledenje | `max_missed`, `lead`, `tail`, `min_hits`, `solo_conf` | `make_plan` → `offline.build_plan` |
| Zakrivanje | `mode`, `cells`, `pad` | `render_pass` → `obscure.pad_box`, `obscure.obscure` |
| Izhod | `bitrate`, `start_seconds`, `limit_seconds` | `_encode_cmd`, `_decode_cmd` |
| Poročilo | `report_dir`, `report_every`, `report_max_crops`, `review_dir`, `candidate_min_conf`, `report_max_candidates` | `Report`, `add_candidates` |

Spremembe, ki zahtevajo novo zaznavo (ne ponovnega izrisa): vhodna datoteka, `grid`, `detect_every`, `backend`, `plate_backend`, `start`/`limit`, nižji `face_conf`/`plate_conf`/`weak_conf` od shranjenih (`detections.reusable`). Vse ostalo (`mode`, `cells`, `pad`, `max_missed`, `lead`, `tail`, `min_hits`, `solo_conf`, višji pragovi, `candidate_min_conf`) se uporabi iz medpomnilnika.

## Formati podatkov

### `<izhod>.detections.npz`
Datoteka `np.savez_compressed` (brez pickle):
- `meta`: niz JSON z `version` (1), `face_floor`/`plate_floor` (najnižji prag, pri katerem je teklo zaznavanje, to je `min(prag, weak_conf)`), `src_size`, `src_mtime_ns`, `width`, `height`, `fps`, `grid`, `detect_every`, `backend`, `plate_backend`, `start`, `limit`, `face_model`, `plate_model`, `seconds_detect`.
- `n_frames`: število sličic.
- `d_<tok>_<vrsta>` (npr. `d_0_plate`): tabela `(N, 6)` float32 `[frame, x1, y1, x2, y2, conf]`, koordinate relativne na tok.

**Ponovna uporaba** (`detections.reusable`): morajo biti enaki `version, src_size, src_mtime_ns, width, height, fps, grid, detect_every, backend, plate_backend, start, limit, face_model, plate_model`. Pragova ne smeta biti nižja od shranjenih (`face_floor`, `plate_floor`), kar velja tudi za `--weak-conf`. Poškodovana datoteka se naloži kot `None` (zazna se znova).

### `<izhod>.project.json`
Nastavitve in oznake iz okna, brez slik. Zapiše se atomarno ob vsaki spremembi.
```json
{ "version": 1, "video": "<ime>.mp4", "source": {"src_size": 0, "src_mtime_ns": 0},
  "settings": {"face_conf": 0.55, "plate_conf": 0.6, "lead": 5},
  "labels": [ {"kind": "plate", "stream": 0, "frame": 40, "box": [10.0, 20.0, 60.0, 40.0], "ok": true} ] }
```
`settings` vsebuje vsa polja iz `session.SETTINGS` in `mode`. `box` je v koordinatah toka. Poškodovane datoteke okno ne prepiše, ampak javi napako.

### `report.json`
```json
{ "video": "<ime>_anon", "frames": 300, "fps": 30.0,
  "tracks_by_kind": {"face": 25, "plate": 92, "dropped_face": 0, "dropped_plate": 0},
  "tracks": [ {"key": "plate:0:12", "id": 12, "stream": 0, "kind": "plate",
               "first_frame": 40, "last_frame": 81, "first_s": 1.33, "last_s": 2.7,
               "detected_frames": 20, "coasted_frames": 22, "max_conf": 0.81, "dropped": false} ] }
```
`key = <vrsta>:<tok>:<id>` je enolična v okviru videa. Ob `--review-dir` je poleg `tracks` še `candidates` (isti zapis, ključ `cand:<vrsta>:<tok>:<id>`, `tracks_by_kind` pa dobi `candidates_face`/`candidates_plate`). Kandidati niso del `tracks`. `tune` jih bere ločeno.

### Predogledi (`frame_NNNNNN_<s>s.jpg`)
Anonimizirana sličica (pomanjšana na 1600 px širine) z okvirji (rdeča = obraz, rumena = tablica, debel = zaznava, tanek = dopolnjen), oznako `KIND #id conf [held]` in legendo na vrhu.

### `<ime>_anon_review_PRIVATE/review_UNBLURRED.html`
Samostojna stran (podatki kot base64 JPEG, JSON v skriptu, `</` izogibano). Kartice kandidatov imajo črtkan rob in filter *Kartice* (vse / zakriti / kandidati); vzorec kandidatov je enakomeren po zaupanju za vsako vrsto posebej (`--report-max-candidates`). Oznake se hranijo v `localStorage` (ključ `va-labels:<ime>`). Izvoz: `<ime>_anon_labels.json` (`<ime>` je tu ime vira; kamere so v HTML pregledu oštevilčene od 0, v oknu od 1):
```json
{ "video": "<ime>_anon", "labels": { "plate:0:12": "true", "face:2:5": "false" } }
```
Povezave na predoglede so relativne (`os.path.relpath`) iz ločene mape pregleda v mapo poročila.

## Model za obraze: priprava
Model `models/yolov8l-face-960x1280.mlpackage` ni del repozitorija. Ustvari ga skripta:
```bash
uv run scripts/export_face_model.py        # --weights <pot> uporabi že preneseno datoteko, --force zamenja obstoječi model
```
1. Prenese `yolov8l-face.pt` iz <https://github.com/akanametov/yolo-face/releases/tag/1.0.0>. Datoteka `.pt` lahko ob nalaganju zažene kodo, zato skripta sprejme samo datoteko z znano vsoto SHA-256. Vsota je izračunana iz datoteke, s katero je bil projekt razvit, ker je avtor ne objavlja.
2. Izvozi jo s **starejšim naborom knjižnic** v ločenem okolju (na torch 2.14 + numpy 2.5 izvoz CoreML odpove z `only 0-dimensional arrays can be converted to Python scalars`). Različice so pripete v glavi skripte in v `export_face_model.py.lock`; po spremembi zaženite `uv lock --script scripts/export_face_model.py`.
3. Preveri velikost vhoda in izvede poskusno napoved. Šele nato model prestavi v `models/`.

Preverjeno 2026-12-25: novi model daje na 80 izrezih vzorca povsem enake zaznave kot prej uporabljeni.

Za zaledji `coreml`/`cpu` je potreben ONNX model `models/yolov8l-face-960x1280.onnx`: `YOLO('yolov8l-face.pt').export(format='onnx', imgsz=[960,1280], simplify=True, opset=17)` (skupina `bench`: `uv sync --group bench`).

Licence uteži in odvisnosti so opisane v razdelku [Licence in odvisnosti](#licence-in-odvisnosti).

## Zmogljivost
Meritve na M2 Pro (16 GB), mozaik 2×2, 1280×960 na ploščico.

| Komponenta | Meritev |
|---|---|
| Obrazi, nativni fp16 (Neural Engine) | 46–49 ms na okno (ONNX CoreML EP: 68–73 ms, MPS torch: 139 ms za yolov8l) |
| Tablice, CoreML EP | ~10 ms na okno (CPU: 88 ms) |
| Pospeševalnik | Vzporedni klici se zaporedijo: 4 vzporedni klici obraznega modela trajajo 4-krat toliko kot en klic. GPU kot drugi izvajalec upočasni (178 → 257 ms na sličico). |
| Zaznava (mozaik) | ~4,7 fps; 10 s (300 sličic) ≈ 60 s |
| Izris iz shranjenih zaznav | 10 s ≈ 4 s |
| Celoten 331 s mozaik (9942 sličic), izmerjeno | zaznava 34,1 min (2044 s) + izris ≈ 2 min; izhod 620 MB (enako kot vhod) |

Hitrost omejuje model za obraze: od približno 51 ms na ploščico porabi samo omrežje okoli 45 ms. Prepis v Swift, Rust ali C zato ne bi bistveno pomagal. `--detect-every 3` je približno 2-krat hitrejši, a najde občutno manj okvirjev.

**Možnosti pohitritve.** Simulacija na shranjenih zaznavah 331 s posnetka in 558 oznakah pravih tarč. Časi so ocene, nič od tega še ni vgrajeno:

| Možnost | Klicev modela za obraze | Še zakrite označene tarče |
|---|---|---|
| Obrazi na vsaki 2. sličici, vmesne samo ob zaznavi ≥ 0,07 v bližini | 65 % | 228 od 228 obrazov |
| Enako na vsaki 3. | 53 % | 227 od 228 obrazov |
| Obrazi na vsaki 2., brez dopolnjevanja | 50 % | 173 od 228 obrazov |
| Tablice na vsaki 2. (`--detect-every 2`) | | 267 od 330 tablic |

Priprava slike zunaj ključavnice in prva možnost bi skupaj zaznavo skrajšali s 34 na približno 20 minut.

Poraba pomnilnika: nekaj sličic hkrati (vrste globine 4 + zamik 2), vsaka približno 14,7 MB pri 2560×1920.

## Zasebnost in varnost podatkov
- Vse teče lokalno. Edini omrežni dostop je prenos modela za tablice ob prvem zagonu (open-image-models).
- Izhodni video nima izvirnih metapodatkov (`-map_metadata -1`) in poglavij (`-map_chapters -1`; brez tega so v izhodu ostali časi poglavij, čeprav brez naslovov). Preverja `test_source_metadata_and_chapters_do_not_reach_the_output`.
- Ime izhodne datoteke je `<ime vira>_anon.mp4` in lahko izdaja datum ali kraj.
- Okno prikazuje nezamegljene slike, vendar jih ne zapisuje na disk in nima lokalnega strežnika.
- Nezamegljeni izrezki se zapišejo samo ob `--review-dir`, v ločeno mapo `…_review_PRIVATE` z opozorilom. Brez te možnosti se izvirni piksli ne hranijo niti v pomnilniku.
- `report.json` in predogledi vsebujejo samo izpeljane podatke ali anonimizirane sličice.
- `.detections.npz` vsebuje samo okvirje in čase, ne slik.

## Testiranje
```bash
uv run pytest -q                                     # vseh 107 testov
uv run pytest tests/test_offline.py -q               # en sklop
uv run pytest tests/test_pipeline_e2e.py::test_frame_count_mismatch_refuses_to_write_an_unobscured_tail
```

| Sklop | Kaj preverja |
|---|---|
| `test_tracker_obscure.py` | sled preživi zgrešitve in poteče, stabilni id-ji, `pad_box`, pikselizacija/maska |
| `test_media.py` | iskanje videov po končnicah |
| `test_windows.py` | pokritost slike z okni, število oken, prekrivanje, objekt na meji, združevanje zaznav |
| `test_offline.py` | povezovanje (vrzeli, `None` sličice), `select`, interpolacija, neodvisna `tail`/`lead`, verige šibkih zaznav nazaj in naprej (vrzeli, oddaljene zaznave, `reach`, rob videa), načrt (pokritje pred pozno prvo zaznavo, razširitev nazaj in naprej samo ob dokazu, izločene sledi) |
| `test_detections_cache.py` | zapis/branje, `per_frame` z `detect_every`, poškodovana datoteka, pravila `reusable` |
| `test_detector_lock.py` | klici modela so serializirani (lažna seja, 6 niti) |
| `test_candidates_report_tune.py` | kandidati ločeno od sledi (ključi `cand:`, povzetek, kartice, omejitev po vrsti), brez izrezkov brez `review_dir`, `tune` s kandidati (tabela, predlog, odmik obrazov, strogi `min_precision`, stari `report.json`) |
| `test_robustness.py` | odpoved modela za tablice ustavi obdelavo, istoimenski videi in lastni izdelki, zasuk, VFR (časovni potek, ista sličica v oknu kot pri zaznavi), okrnjen vhod |
| `test_gui_page.py` | vsak gumb in izbirnik ima pripeto dejanje, skript strani se prevede, listanje opusti zahteve zapuščenih strani (zadnja dva prek `osascript`) |
| `test_i18n.py` | vsi jeziki imajo ista besedila in vstavke, koda uporablja natanko obstoječa, v kodi ni ostalo slovensko besedilo, izbira in pomnjenje jezika |
| `test_gui_session.py` | logika okna: podatki so JSON, natančno branje sličice, oznake preživijo spremembo praga, ocena s ponovnim načrtom, potrditev pred zamenjavo, poskus ne prepiše zaznav, preklic, omejitev nastavitev, poškodovana datoteka oznak, prevzem oznak |
| `test_report_private.py` | brez `review_dir` ni originalnih pikslov ali HTML, ločena zasebna mapa, relativne povezave |
| `test_pipeline_e2e.py` | umetni video + lažni detektorji: izhod le po uspehu, zakrito območje, metapodatki in poglavja vira ne pridejo v izhod, čiščenje `.part` ob napaki (zaznava in izris), zgodnje sličice zakrite, šibki dokaz razširi sled nazaj in naprej (slepa `lead=0`/`tail=0` pa ne) in `--weak-conf` ga izklopi, ponovna uporaba medpomnilnika in ponovno zaznavanje ob spremembi nastavitev, neujemanje števila sličic, CLI preskok/`--overwrite`, nadaljevanje po neuspelem videu, `--review-dir` brez `--report` |

E2E testi zahtevajo `ffmpeg` z delujočim `hevc_videotoolbox` (poskusno kodirajo nekaj sličic), sicer se preskočijo. Detektorji so v testih nadomeščeni z lažnimi razredi (parameter `detectors` v `anonymize`), prave modele tako uporabljajo samo ročni zagoni.

**CI** (`.github/workflows/tests.yml`) ob vsakem potisku na `main` in ob vsakem PR na Macu z Apple Silicon zažene teste, izdela paket in ga preizkusi v praznem okolju. Teste, ki kodirajo video, tam preskoči (`SKIP_VIDEOTOOLBOX=1`) in to izpiše kot opozorilo: na GitHubovih navideznih Macih je `ffmpeg` z VideoToolbox obvisel, prvi zagon CI pa je potekel po 30 minutah. Pred izdajo zato vedno zaženite vse teste na pravem Macu.

Mutacijski preizkus: ključavnica, prekrivanje oken, čiščenje `.part` in razširitev pred prvo zaznavo so bili namerno pokvarjeni; testi so vsakič padli.

**Pravo okno** se preveri s skripto, ki klika z miško (na kopiji izhodne mape):
```bash
uv run python .claude/skills/gui-window/scripts/drive_window.py <video> <kopija_izhodne_mape>
```
Testi namreč ne odkrijejo vsega: zavihki so bili nekoč brez dejanj, vsi testi pa uspešni.

Testi NE pokrivajo: kakovost pravih detektorjev, celoten dolg posnetek (obdelan je bil ročno, ne v testih), kakovost kopiranega zvoka (e2e test preveri le, da zvočni tok v izhodu obstaja), HTML v brskalniku (samodejnega testa ni; uporabnik je v njem ročno označil 583 sledi, kartice kandidatov pa so bile preizkušene le z nadomestnim DOM).

## Razvoj

### Orodja in odvisnosti
```bash
uv sync                    # glavne odvisnosti (+ dev: pytest)
uv sync --group bench      # še ultralytics, onnx, coremltools… za izvoz in primerjave
```
`pyproject.toml` ima `exclude-dependencies`, ki izključi `opencv-python` (ultralytics ga vleče). Deli mapo `cv2/` s paketom `opencv-python-headless`, menjava med `uv sync` in `uv sync --group bench` pa je prej izbrisala `cv2`.

### Skripte v `bench/`
- `bench.py <mapa_sličic> <izhod> plates|faces`: hitrost in število zaznav kandidatnih modelov.
- `faces2.py`: ONNX obrazni modeli in SCRFD.
- `review.py`: kontaktni listi izrezkov zaznav.
- `profile.py`: čas posameznih stopenj.

Rezultati primerjave modelov (60 s mozaika, brez oznak, ocena z očesom): tablice, `s-608` je našel skoraj vse vidne (87 zaznav), `t-640` 82; obrazi, `yolov8l-face` najboljši (22), `yolov8n` 18, YuNet 9, SCRFD-500m večinoma napačni (kolesa), SCRFD-10g 11. Podrobnosti v CLAUDE.md.

### Razširitve (kam v kodi)
- Nov detektor: razred, ki ga kličeš z `ndarray` (BGR) in vrne `(x1, y1, x2, y2, conf)`. Dodaj v `build_detectors` in `KINDS` (`pipeline.py`) ter barvo v `report.COLORS`.
- Drugačno sledenje: zamenjaj `offline.link` (vmesnik: `per_frame → list[TrackRec]`).
- Drugačno zakrivanje: `obscure.py` (podpis `obscure(img, box, mode, cells)`).
- Format zaznav: spremeni `FORMAT_VERSION` v `detections.py`, da se stari medpomnilniki zavržejo.

## Rezultati na vzorčnem posnetku
Vzorčni mozaik (331 s, 2×2, posnetek ni del repozitorija), zagon z `--face-conf 0.55 --plate-conf 0.6 --lead 2 --tail 3`, zaznave pri nižjem pragu shranjene (obrazi 0,07, tablice 0,10).

| | Sledi | Z eno zaznavo | Zakritih okvirjev | Od tega dopolnjenih | Šibka veriga |
|---|---|---|---|---|---|
| Obrazi | 650 | 502 | 5883 | 4328 | +886 |
| Tablice | 894 | 467 | 14000 | 8198 | +3057 |

Prvo ročno označevanje (583 od 1544 sledi; uporabnik je označil, kar je prepoznal na izrezkih 128 px): obrazi 228 pravilnih / 19 napačnih (92 %), tablice 330 / 6 (98 %). Napačne sledi so zakrile 148 oziroma 73 sličic (6,7 % oziroma 1,3 % označenih zakritij). Med pravilnimi ima eno samo zaznavo 174 od 228 obrazov (76 %) in 160 od 330 tablic. `--min-hits 2` bi zato odstranil 187 pravilnih obrazov in 189 pravilnih tablic. Višji prag izgubi pravilne sledi (npr. obrazi 0,57: 37 od 228; tablice 0,63: 20 od 330). `tune` zato ni predlagal višjega praga: vsak višji izgubi pravilne označene sledi.

Zakriti okvirji celotnega posnetka glede na rezervo in šibke zaznave (izračun iz shranjenih zaznav, `max_missed` 15):

| `lead` / `tail` | Šibke zaznave | Obrazi (0,55) | Tablice (0,6) | Obrazi (0,25) | Tablice (0,25) |
|---|---|---|---|---|---|
| 15 / 15 (prvotno) | ne | 21145 | 33094 | 67080 | 61435 |
| 5 / 15 | da | 15633 | 27281 | 48353 | 47678 |
| **5 / 5 (privzeto)** | da | 9133 | 18459 | 27576 | 31526 |
| 5 / 5 | ne | 8145 | 15322 | 25492 | 28965 |
| 2 / 3 | da | 5883 | 14000 | 17175 | 23390 |
| 0 / 0 | da | 2633 | 9540 | 6774 | 15256 |

Primer koristi šibke verige: obraz na kameri 3 pri sličicah 3187–3197 ima le dve zaznavi ≥ 0,55 in je kljub temu v celoti zakrit zaradi šibke verige. Pri pragih 0,55/0,6 je 1350 sledi obrazov (83 % z eno zaznavo) in 706 sledi tablic pod pragom, ki jih načrt ne pokrije (kandidati); njihovo označevanje v oknu poteka.

Kar iz teh številk ne sledi: priklic (koliko obrazov in tablic ni zaznanih), splošnost na drugih posnetkih, in zanesljivost označb (ena oseba, majhni izrezki).

## Znane omejitve in tveganja
1. **Povezovanje sledi je šibko** pri hitro premikajočih se ciljih (IoU med zaporednimi sličicami < 0,2). Posledica: prava sled se razbije v več sledi z eno zaznavo. Zato je `--min-hits` privzeto 1. Predlagana rešitev: povezovanje po razdalji in hitrosti.
2. **Priklic majhnih ciljev** (tablice okoli 15 px, obrazi): model za tablice dobi sliko 1280×960 pomanjšano na 608 px. Predlog: zaznava vozil/oseb in nato zaznava na povečanih izrezkih. Priklica ne moremo meriti brez označenih sličic (`tune` meri samo napačne zaznave med označenimi sledmi).
3. **Ni vmesne shranitve zaznave.** Napaka med zaznavo izgubi celoten prvi prehod.
4. **Nedeterminizem CoreML EP za tablice**: 1 od 7 enakih zagonov je dal 1710 namesto 1694 sličic z okvirjem. Vzrok ni raziskan.
5. **Zasukani videi**: `probe` upošteva zasuk, izhod je pokončen. Preizkušeno z umetnimi posnetki (90°, 180°, 270°), ne s pravim s telefona.
6. **Spremenljiv fps** (VFR): `probe` primerja čase sličic s povprečno hitrostjo; če odstopajo za več kot pol sličice, se video pri dekodiranju pretvori v stalno hitrost (`fps` filter, `start_time=0`). Posamezne sličice lahko pri tem odpadejo ali se podvojijo, časovni potek ostane. Preizkušeno z umetnim posnetkom.
7. **Zvok**: `-c:a copy` v mp4 lahko odpove za nekatere kodeke. Videi z več tokovi (podatki, podnapisi) izgubijo vse razen videa in zvoka.
8. **Barvni prostor**: pretvorba v bgr24 in nazaj brez prenosa barvnih oznak lahko rahlo premakne barve.
9. **Ostanek pri deljenju mreže** (`width % cols`) ni pokrit z zaznavo.
10. **Pikselizacija** je šibkejša od maske. Najmanjša velikost bloka ni določena: pri `--cells 16` ostane 16 px širok okvir nespremenjen (privzetih 6 blokov te težave nima). Obnovljivost pikselizacije ni preverjena.
11. **Licence**: glej [Licence in odvisnosti](#licence-in-odvisnosti).
12. **HTML pregled** nima samodejnega testa v brskalniku. Označevanje in izvoz sta se izkazala v praksi (583 oznak), novejše kartice kandidatov in njihov filter pa v brskalniku še niso potrjeni.
13. **Zamenjan model z istim imenom**: shranjene zaznave tega ne opazijo. Po zamenjavi uporabite `--redetect`.
14. **`--review-dir` dovoli isto mapo kot `--report`**, čeprav naj bi bila ločena.

## Licence in odvisnosti
Povzetek stanja (ni pravni nasvet; stanje: oktober 2026, pridobljeno iz metapodatkov paketov in spletnih strani repozitorijev; besedila licenc niso bila v celoti pregledana).

**Lastna koda:** MIT. Licenca ne zajema odvisnosti in uteži modelov. Skripti `bench/bench.py` in `bench/review.py` uvažata knjižnico AGPL (glej spodaj).

**Odvisnosti zagona** (skupina `dependencies`):

| Paket | Licenca (po metapodatkih) | Opomba |
|---|---|---|
| coremltools 9.0 | BSD-3-Clause | |
| numpy 2.5.4 | BSD-3-Clause (+ 0BSD, MIT, Zlib, CC0) | |
| onnxruntime 1.31.0 | MIT | |
| open-image-models 0.6.0 | MIT | koda; za uteži glej spodaj |
| opencv-python-headless 5.0.0.93 | Apache-2.0 | kolo vsebuje vgrajene knjižnice (npr. FFmpeg, LGPL) in jih distribuira projekt opencv-python |
| pillow 13.0.0 | MIT-CMU (HPND) | |
| pywebview 6.2.1 | BSD-3-Clause | okno; potegne pyobjc, bottle in proxy-tools (vsi MIT) |

Posredne odvisnosti, ki so jih namestili ti paketi: attrs, cattrs (MIT), flatbuffers (Apache-2.0), mpmath, sympy (BSD), protobuf (BSD), pyaml (WTFPL), PyYAML (MIT), tqdm (MPL-2.0 + MIT), rich, markdown-it-py, mdurl (MIT), Pygments (BSD-2), typing_extensions (PSF-2.0), packaging (Apache-2.0 ali BSD-2). `pytest` (MIT, skupina `dev`). Nobena ni močni copyleft; `tqdm` (MPL-2.0) je copyleft na ravni datotek in ne vpliva na licenco naše kode, če je ne spreminjamo.

**Orodje, ki ga projekt kliče kot proces:** `ffmpeg` (Homebrew sestava je `--enable-gpl --enable-version3`, torej GPL v2+/v3). Projekt ga samo zažene kot ločen proces prek cevi (`subprocess`), ni z njim povezan v isti program, zato se licenca ne prenese na našo kodo. Če bi ffmpeg skupaj s projektom distribuirali (npr. v aplikaciji), bi veljale njegove licenčne obveznosti.

**Skupina `bench`** (samo za razvoj, ni potrebna za `run`): `ultralytics` (AGPL-3.0), `onnx`, `onnxslim`, `dill`, `coremltools`. `bench/bench.py` in `bench/review.py` uvažata `ultralytics`. Če bi ti skripti objavili pod drugo licenco, je to treba posebej presoditi (glej priporočila spodaj); preostale skripte v `bench/` (`faces2.py`, `profile.py`) ne uvažajo `ultralytics`.

**Uteži modelov** (niso del repozitorija, uporabnik jih pridobi sam):

| Model | Vir | Licenčno stanje |
|---|---|---|
| Obrazi: `yolov8l-face` | repozitorij `akanametov/yolo-face` (fork Ultralytics) | Repozitorij kaže licenco GPL-3.0; temelj so Ultralytics YOLOv8 uteži (Ultralytics: AGPL-3.0 ali plačljiva Enterprise licenca). Podatki: WIDER FACE (pogoji uporabe niso preverjeni). Za uteži izrecna licenca ni navedena. Obravnavajte kot copyleft (GPL/AGPL), pri deljenju ali komercialni uporabi preverite. |
| Tablice: `yolo-v9-s-608-license-plate-end2end` | `open-image-models` (prenese se ob prvem zagonu) | Koda MIT. Za uteži ni navedenih pogojev, izvor učnih podatkov ni naveden. Arhitektura/učenje temelji na YOLOv9 (WongKinYiu/yolov9, GPL-3.0). Licenčno stanje uteži je nejasno. |
| Neuporabljen kandidat | SCRFD (InsightFace) | Uteži InsightFace so nekomercialne; v projektu niso uporabljene (samo v primerjavi `bench/faces2.py`). |

**Pravila za javni repozitorij:**
- Uteži modelov in posnetki ne sodijo vanj (izključuje jih `.gitignore`), enako `output/`, `zasebno/` in poročila, ker izhajajo iz resničnih posnetkov.
- `src/` ne sme uvažati `ultralytics`. Skripti v `bench/`, ki ga uvažata, sta v glavi označeni.
- README mora ohraniti opozorilo, da zaznava ni popolna in da orodje ne zagotavlja skladnosti z GDPR.

## Dnevnik odločitev
| Odločitev | Razlog |
|---|---|
| Vsaka neznana napaka modela za tablice ustavi video | Knjižnica jo vrne kot »ni tablic«; `_CheckedSession` prepusti le znano napako CoreML ob izrezku brez zaznav (`zero elements`). |
| Izhod drugega videa z istim imenom je napaka, ne preskok | Preskok z izhodno kodo 0 je pomenil, da neobdelan video ostane neopažen. Lastništvo se preveri po velikosti in času vira v medpomnilniku. |
| Okrnjen vhod: izdelek nastane, izhodna koda 1 | Prebrani del je pravilno zakrit, uporabnik pa mora vedeti, da manjka konec. |
| Licenca MIT za lastno kodo | Odvisnosti zagona so permisivne. Uteži niso priložene, ker uteži za obraze (GPL/AGPL) in tablice (nejasno) omejujejo, kaj lahko projekt priloži ali priporoči; glej razdelek Licence. |
| Python + CoreML/ONNX, najprej CLI | Hiter razvoj in strojno pospeševanje na Apple Silicon. |
| Okno s `pywebview` | Isto jedro v Pythonu, brez ločene aplikacije v SwiftUI in brez lokalnega strežnika, ki bi nezamegljene slike izpostavil brskalniku. |
| Oznake kot sidra, ne id-ji sledi | Id-ji se ob spremembi praga preštevilčijo, oznake morajo preživeti. |
| yolov8l-face (nativni fp16) za obraze | Največ zaznav v primerjavi; nativni CoreML je ~1,5-krat hitrejši od ONNX CoreML EP. SCRFD ni boljši. |
| `s-608` za tablice | Večji model najde več majhnih tablic kot `t-640`. |
| Ločena prehoda | Zaznava je dražja od vsega ostalega. Medpomnilnik omogoča hitro ponavljanje sledenja in izrisa. |
| Offline sledenje z razširitvijo v obe smeri | Odpravi uhajanje pred prvo zaznavo. |
| Kartice kandidatov pod pragom (`--candidate-min-conf`) | Označeni sledi nad pragom merijo samo natančnost. Kandidati, ki jih načrt ne zakrije, dajo priklic: kaj bi nižji prag dodal in po kakšni ceni. |
| Razširitev podprta z dokazom (`--weak-conf`) + kratka `--lead` in `--tail` (5) | Fiksnih 15 slepo razširjenih sličic je bilo pred prvo zaznavo večinoma brez dokaza o tarči in je zakrivalo prazno ozadje. Šibke zaznave povedo, do kod je tarča še vidna. Učinek je v tabeli pri [rezultatih](#rezultati-na-vzorčnem-posnetku). Tveganje: krajši rep pomeni manj rezerve, če detektor izgubi še vidno tarčo. |
| `min-hits = 1` | Na vzorcu je 2 odstranil prave tablice in obraz. |
| Okna s prekrivanjem 128 px, enako število oken | Brez prekrivanja so robovi oken dajali lažne zaznave. Več oken bi podražilo zaznavo 2,25-krat. |
| `.part` in preimenovanje | Izhod nikoli ni delna datoteka. |
| Nezamegljeni pregled v ločeni mapi, samo na zahtevo | Preprečuje nehoteno objavo. |
| Ključavnica na modelu | Varnost med nitmi brez izgube hitrosti. |
| Izvoz modela v starejšem okolju | Nova različica torch/numpy ruši izvoz v CoreML. |
