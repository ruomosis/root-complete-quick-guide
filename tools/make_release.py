"""Prepara in dist/ tutti i file da allegare a una release GitHub.

Per ogni lingua in languages/*.json:
  - se c'è "prebuilt" (PDF finito inviato da un contributore) lo usa così com'è;
  - altrimenti genera la copertina (se manca) e unisce le guide con build.py;
    con --upscale prima migliora le immagini delle guide (Real-ESRGAN, vedi enhance_pdf.py).
Poi crea:
  dist/Root_Quick_Guide_<CODICE>.pdf          un PDF per lingua
  dist/Root_Quick_Guide_All_Languages.zip     tutte le lingue
  dist/Root_Covers.zip                        copertine (anche quella senza titolo)
  dist/cover-preview.jpg                      anteprima mostrata nel README

Uso:  python3 tools/make_release.py [--upscale] [codici lingua…]
"""
import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pymupdf as fitz

REPO = Path(__file__).resolve().parents[1]
DIST = REPO / "dist"
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "tools" / "covers"))


def asset_name(code: str) -> str:
    return f"Root_Quick_Guide_{code.upper()}.pdf"


def ensure_cover(code: str, cfg: dict) -> None:
    cover = REPO / cfg["cover"]
    if not cover.exists():
        import carta
        carta.build(code, cover)


def enhanced_files(cfg: dict) -> dict:
    from enhance_pdf import enhance
    out = {}
    for s in cfg["sections"]:
        src = REPO / s["file"]
        dst = REPO / "cache" / "enhanced" / s["file"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
            enhance(src, dst)
        out[str(src)] = dst
    return out


def build_language(code: str, cfg: dict, upscale: bool) -> Path:
    dest = DIST / asset_name(code)
    if cfg.get("prebuilt"):
        shutil.copyfile(REPO / cfg["prebuilt"], dest)
        return dest
    from build import GuideBuilder
    ensure_cover(code, cfg)
    files = enhanced_files(cfg) if upscale else None
    return GuideBuilder(REPO / "languages" / f"{code}.json", output=dest, files=files).build()


def covers_zip(codes) -> None:
    import carta
    blank = REPO / "assets" / "covers" / "cover_blank.pdf"
    if not blank.exists():
        carta.build("blank", blank)
    png = blank.with_suffix(".png")
    fitz.open(blank)[0].get_pixmap(dpi=300).save(png)
    with zipfile.ZipFile(DIST / "Root_Covers.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.write(blank, "cover_blank.pdf")
        z.write(png, "cover_blank_300dpi.png")
        for code in codes:
            c = REPO / "assets" / "covers" / f"cover_{code}.pdf"
            if c.exists():
                z.write(c, c.name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*")
    ap.add_argument("--upscale", action="store_true", help="migliora le immagini delle guide (lento la prima volta)")
    a = ap.parse_args()
    DIST.mkdir(exist_ok=True)
    built = []
    for p in sorted((REPO / "languages").glob("*.json")):
        code = p.stem
        if code.startswith("_") or (a.codes and code not in a.codes):
            continue
        cfg = json.loads(p.read_text(encoding="utf-8"))
        try:
            print(f"== {cfg['language']} ({code})")
            built.append((code, build_language(code, cfg, a.upscale)))
        except FileNotFoundError as e:
            print(f"   saltata: manca {e.filename} (lancia tools/fetch_sources.py o copia la guida a mano)")
    with zipfile.ZipFile(DIST / "Root_Quick_Guide_All_Languages.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for _, pdf in built:
            z.write(pdf, pdf.name)
    covers_zip([c for c, _ in built])
    first = built[0][1] if built else None
    if first:
        fitz.open(first)[0].get_pixmap(dpi=60).save(DIST / "cover-preview.jpg")
    print("\nFile pronti in dist/. Per pubblicarli:")
    print('  gh release create v1 dist/* --title "v1" --notes-file CHANGELOG.md')


if __name__ == "__main__":
    main()
