# Notice

**This is an unofficial fan project.** It is not affiliated with, sponsored by or endorsed by
Leder Games, MS Edizioni or any other publisher of Root. It is free and will never be sold.

## Third-party material (NOT covered by the Unlicense)

The released PDFs contain material that belongs to its owners. None of it is stored in this repository,
and the public-domain dedication in [LICENSE](LICENSE) does **not** apply to it.

| Material | Owner |
|---|---|
| *Root*, its name, logo, rules, character art and iconography | © Leder Games (game by Cole Wehrle, art by Kyle Ferrin) |
| English "Learning to Play" guides | © Leder Games, freely published at [ledergames.com/resources](https://ledergames.com/resources/) |
| Italian quick guides ("Guida Rapida") | © MS Edizioni (Italian edition), © Leder Games |
| Fonts embedded in the PDFs: Baskerville Ten Pro, Luminari | their foundries, see [docs/FONTS.md](docs/FONTS.md) |

If you hold rights to any of this material and want something changed or removed, please open an issue
or contact the maintainer: we will comply promptly.

## Original work (Unlicense, public domain)

- the build scripts in `tools/` and the language files in `languages/`;
- the cover background ("paper theatre": sky, moon, hills, forest, meadow) and its layout;
- the table-of-contents pages and the documentation.

## Other open-source components used by the scripts

- [PyMuPDF](https://github.com/pymupdf/PyMuPDF) (AGPL-3.0), [pikepdf](https://github.com/pikepdf/pikepdf) (MPL-2.0),
  Pillow, NumPy, SciPy, fontTools, ONNX Runtime: installed separately, not bundled.
- Image upscaling (from v1.1): [Real-ESRGAN](https://github.com/xinntao/Real-ESRGAN) "anime 6B" model
  (BSD-3-Clause), downloaded on first use, not bundled.
