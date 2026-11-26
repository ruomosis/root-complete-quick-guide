# Maintainers guide

This page is only for whoever **publishes new releases** (new language, new expansion...).
Players don't need any of this: they just download the PDFs from the Releases page.

## What lives where

| Folder              | In Git?      | What                                                                               |
| ------------------- | ------------ | ---------------------------------------------------------------------------------- |
| `languages/`        | ✅           | One JSON per language: texts, cover title, guides in order                         |
| `tools/`            | ✅           | Scripts                                                                            |
| `sources/`          | ❌ (ignored) | The official guides, downloaded or copied by hand                                  |
| `assets/`           | ❌ (ignored) | Official artwork: character cut-outs and the ROOT logos, plus the generated covers |
| `cache/`, `models/` | ❌ (ignored) | Upscaled images and the Real-ESRGAN model                                          |
| `dist/`             | ❌ (ignored) | Files ready to attach to a release                                                 |

Official material never enters Git: if a rights holder asks, deleting the releases removes everything.

## One-time setup

```
pip install -r requirements.txt
```

Put the official artwork in `assets/`. It is the "Root" media kit published by Leder Games, see
[ledergames.com/resources](https://ledergames.com/resources/):

```
assets/logo/en.png      ROOT logo, English subtitle
assets/logo/it.png      ROOT logo, Italian subtitle
assets/logo/blank.png   ROOT logo without subtitle
assets/characters/<name>.png   transparent cut-outs: gatto, aquila, coniglio, volpe, procione, lontra,
                               talpa_guerriera, talpa_ministro, tasso, ratto, rana_arciere,
                               pipistrello, rana_sacco, puzzola
```

## Making a release

```
python3 tools/fetch_sources.py          # downloads the guides that have an official link
                                        # (copy the others by hand to the path in "file")
python3 tools/make_release.py --upscale # builds everything into dist/
gh release create v1.1 dist/* --title "v1.1" --notes-file CHANGELOG.md
```

`make_release.py`, for every language:

1. uses `"prebuilt"` as it is if a contributor sent a finished PDF;
2. otherwise generates the cover (`tools/covers/carta.py <code>`) if missing, and merges the guides
   with cover, table of contents and bookmarks (`tools/build.py`).

With `--upscale` the images inside the guides are enlarged 3× with Real-ESRGAN before merging.
The first run takes about an hour of CPU time (the model is downloaded automatically). Later runs reuse
`cache/`, and images shared between languages are processed only once.

The table of contents is read from the contents list printed on the first page of each guide. If a guide
has no such list, write its entries in the section:
`"entries": [{"title": "Faction X", "page": 2}, …]`.
Guides with a different page size are scaled to fit, keeping their proportions.

## Handling a "new language" issue

- **Finished PDF (option A).** Save it as `sources/<code>/Root_Quick_Guide_<CODE>.pdf` and create
  `languages/<code>.json` with `code`, `language` and
  `"prebuilt": "sources/<code>/Root_Quick_Guide_<CODE>.pdf"`. Add a row to the download table in both READMEs.
- **Build it (option B).** Copy `languages/_template.json`, fill it with the contributor's texts and
  links, put the guides in `sources/<code>/` and run `make_release.py <code> --upscale`. For a language
  without its own logo subtitle, use `"cover_logo": "blank"`.

Then bump `"version"` in the language files you touched and add a line to `CHANGELOG.md`.

## Changing the version

Each language file has `"version"`, e.g. `"v1.1 – December 2026"`. It is printed under the
table-of-contents title. Use the same version as the release tag.
