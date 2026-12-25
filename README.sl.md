# Video Anonymizer

[English](README.md)

Orodje za anonimizacijo videoposnetkov: zakrije **registrske tablice vozil** in **obraze ljudi**. Namenjeno posnetkom Tesla Dashcam in podobnim. Deluje lokalno na Apple Silicon Macih (Neural Engine, VideoToolbox).

Potrebujete `ffmpeg`, `uv` in model za obraze, ki ga enkrat pripravite sami ([namestitev](docs/uporabniska-dokumentacija.md#namestitev)).

```bash
git clone https://github.com/s56oa/video-anonymizer.git
cd video-anonymizer
uv sync
uv run scripts/export_face_model.py                           # enkrat: model za obraze
uv run video-anonymizer run posnetek.mp4 -o output            # ena kamera
uv run video-anonymizer run posnetek.mp4 -o output --grid 2x2 # mozaik 4 kamer v eni datoteki
```

Ista opravila v oknu, s predogledom, označevanjem in izbiro pragov (slovensko in angleško):

```bash
uv run video-anonymizer gui posnetek.mp4
```

- [Uporabniška dokumentacija](docs/uporabniska-dokumentacija.md) ([English](docs/user-guide.md)): namestitev, delo v oknu in ukazni vrstici, pregled pred objavo, nastavitve, odpravljanje težav.
- [Tehnična dokumentacija](docs/tehnicna-dokumentacija.md): arhitektura, varovala, algoritmi, formati, meritve, omejitve, licence, razvoj in testiranje.
- [SECURITY.md](SECURITY.md) in [CHANGELOG.md](CHANGELOG.md) (angleško): prijava težav z zasebnostjo in spremembe po različicah.
- [TODO.md](TODO.md): načrt nadaljnjega dela in tuniranja po prioritetah.
- [CLAUDE.md](CLAUDE.md): kratki zapiski za razvoj z Claude Code.

**Pomembno:** avtomatska zaznava ni popolna. Majhne, oddaljene ali zamegljene tablice in obrazi se lahko zgrešijo. Pred objavo posnetka vedno preglejte rezultat. Orodje samo ne zagotavlja skladnosti z GDPR.

## Licenca
Koda projekta je pod licenco MIT. Odvisnosti zagona so permisivne. Uteži modelov niso del repozitorija in imajo svoje pogoje (obrazi: GPL-3.0/AGPL-3.0 po izvoru, tablice: nejasno). Podrobnosti: [Licence in odvisnosti](docs/tehnicna-dokumentacija.md#licence-in-odvisnosti).
