> [English](README.md) | **Français**

# CatatoGIF : l'échelle de catatonie de Bush-Francis en GIF

**Site : https://catatogif.olicorne.org**

[![capture de CatatoGIF](docs/screenshot.fr.webp)](https://catatogif.olicorne.org)

> [!WARNING]
> Support pédagogique non officiel et non commercial, sans lien avec l'University of Rochester Medical Center (URMC) ni approuvé par lui. Ni certifié, ni relu par des pairs, ni un avis médical. Reportez-vous à la [playlist YouTube](https://www.youtube.com/playlist?list=PLDIWX3558_y9P1hTkbqnofVMGlnW1JjyI) originale et à la [page BFCRS de l'URMC](https://www.urmc.rochester.edu/psychiatry/divisions/collaborative-care-and-wellness/bush-francis-catatonia-rating-scale).

Une page statique bilingue (anglais/français) avec de courtes boucles GIF pour chacun des 23 items de la BFCRS, extraites des vidéos de formation de l'URMC (patients standardisés). Chaque GIF renvoie au moment exact sur YouTube, et les dialogues sont incrustés en sous-titres. Le texte anglais de l'échelle est cité mot pour mot, et `scripts/verify_quotes.py` le compare au PDF de l'URMC à chaque génération. Les textes français sont des traductions non officielles.

Réalisé avec Claude Code et Mistral Vibe.

## Références

- Bush G, Fink M, Petrides G, Dowling F, Francis A. Catatonia. I. Rating scale and standardized examination. *Acta Psychiatr Scand*. 1996;93(2):129-136.
- Wortzel JR, Maeng DD, Francis A, Oldham MA. Evaluating the effectiveness of an educational module for the Bush-Francis Catatonia Rating Scale. *Acad Psychiatry*. 2022;46(2):185-193.
- Wortzel JR, Maeng DD, Francis A, Oldham MA. Prevalent gaps in understanding the features of catatonia among psychiatrists, psychiatry trainees, and medical students. *J Clin Psychiatry*. 2021;82(5):21m14025.
- Oldham MA, Francis A. [BFCRS Training Manual and Coding Guide](https://www.urmc.rochester.edu/MediaLibraries/URMCMedia/psychiatry/documents/BFCRS-Training-Manual-22-02-24.pdf). URMC, 2020, révisé en 2022.

## Droits d'auteur

Les vidéos, cartons, l'échelle et le manuel appartiennent au département de psychiatrie de l'URMC (vidéos de Josh Wortzel et Mark Oldham). Les GIF sont des extraits courts, muets, en basse résolution, marqués d'un filigrane et liés aux originaux. Les PDF de l'URMC ne sont pas redistribués. Les ayants droit peuvent ouvrir une issue ou me contacter via [olicorne.org](https://olicorne.org/fr) : le contenu sera retiré rapidement.

Le code est sous licence GNU AGPL v3 ([LICENSE](LICENSE)), qui ne couvre pas le matériel de l'URMC. La police Atkinson Hyperlegible Next (Braille Institute) dans `site/vendor/` est sous SIL Open Font License 1.1 (`OFL.txt` à côté).

## Génération

Nécessite `uv`, `ffmpeg` (avec libass), `gifski`, `pdftotext` et `yt-dlp`. Placer le [PDF de l'échelle](https://www.urmc.rochester.edu/MediaLibraries/URMCMedia/psychiatry/about/docs/BFCRS-with-Manual-links.pdf) dans `ref/`.

```sh
data/download.sh                          # vidéos de l'URMC, dans data/videos_ignore_backups/
uv run scripts/extract_bfcrs_items.py     # items de l'échelle depuis le PDF
uv run scripts/build_site.py              # GIF + pages depuis segments.json, puis vérification des citations
uv run scripts/dev_server.py              # http://127.0.0.1:8000, avec les en-têtes de production
```

`segments.json` contient les extraits, légendes et sous-titres choisis à la main. `scripts/detect_segments.py` et `scripts/transcribe.py` n'ont servi qu'à l'écrire.

Tests : `uv run tests/run.py` (pytest et node, sans installation). `git config core.hooksPath .githooks` les lance, avec une vérification du JavaScript, avant chaque push. La version est dans `VERSION` et chaque version a ses notes dans `docs/changelog/<version>/changelog.md` (anglais et français), affichées sur le site dans une fenêtre « Nouveautés » ; le build refuse une version sans notes. Comment les pièces s'assemblent : [ARCHITECTURE.md](ARCHITECTURE.md) (en anglais).

Mesure d'audience [umami](https://umami.is/) optionnelle : les pages chargent `app-config.js`, affiché par `uv run scripts/app_config.py js` à partir des variables `ANALYTICS_*` du `.env` (voir `env.example`). Il ne fait pas partie de `site/` : en local, le fichier manque et les pages fonctionnent sans mesure d'audience. Le même script affiche les en-têtes HTTP que le serveur doit envoyer (`uv run scripts/app_config.py caddy`) : une Content-Security-Policy stricte qui n'autorise que le site lui-même et l'origine de la mesure d'audience, les en-têtes de sécurité habituels, et la politique de cache (GIF gardés indéfiniment sous leur nom haché, le reste revalidé).
