"""Sostituisce le immagini raster di un PDF con versioni ingrandite (Real-ESRGAN).

Lavora sugli oggetti immagine dell'intero documento (anche quelli annidati in gruppi e
form, dove si trovano le icone), non pagina per pagina.
- Decodifica: PyMuPDF (gestisce tutti i filtri e spazi colore). Scrittura: pikepdf.
- Saltati: pergamena di sfondo (texture, non serve), maschere stencil, immagini con
  maschera a chiave di colore, immagini già grandi.
- Strisce e sfumature di pochi pixel: ingrandimento bicubico (il modello non serve).
- Le soft mask (trasparenza) si ingrandiscono in modo morbido (Lanczos) insieme all'immagine.
- Cache su disco per contenuto: immagini uguali tra PDF diversi (IT/EN) si elaborano
  una sola volta e il lavoro si può riprendere a più riprese (--budget in secondi).
Uso: python3 -I enhance_pdf.py in.pdf out.pdf [--budget 540] [--factor 3]
"""
from __future__ import annotations

import argparse
import hashlib
import io
import sys
import time
import zlib
from pathlib import Path

import numpy as np
import pikepdf
import pymupdf as fitz
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from upscale import Upscaler, convert  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]   # radice della repo
MODEL_PTH = ROOT / "models/anime6B.pth"
MODEL_URL = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth"  # BSD-3-Clause


def ensure_model() -> Path:
    """Scarica il modello Real-ESRGAN (circa 18 MB) la prima volta e lo converte in ONNX."""
    onnx_path = MODEL_PTH.with_suffix(".onnx")
    if not onnx_path.exists():
        if not MODEL_PTH.exists():
            import urllib.request
            MODEL_PTH.parent.mkdir(parents=True, exist_ok=True)
            print("Scarico il modello Real-ESRGAN…")
            urllib.request.urlretrieve(MODEL_URL, MODEL_PTH)
        convert(MODEL_PTH, onnx_path)
    return onnx_path
CACHE = ROOT / "cache/upscaled"
MAX_SIDE = 1400   # oltre questa misura l'immagine è già abbastanza definita


class ImageCache:
    def __init__(self, folder: Path, factor: float):
        self.folder, self.factor, self._up = folder, factor, None
        folder.mkdir(parents=True, exist_ok=True)

    def _path(self, img: Image.Image) -> Path:
        h = hashlib.sha1(img.mode.encode() + str(img.size).encode() + img.tobytes()).hexdigest()
        return self.folder / f"{h}_x{self.factor:g}.png"

    def get(self, img):
        p = self._path(img)
        return Image.open(p) if p.exists() else None

    def compute(self, img):
        if self._up is None:
            self._up = Upscaler(ensure_model(), threads=2)
        out = self._up.upscale(img, self.factor)
        out.save(self._path(img))
        return out


def decode(doc: fitz.Document, xref: int, gray_ok=True) -> Image.Image:
    pix = fitz.Pixmap(doc, xref)
    if pix.alpha:
        pix = fitz.Pixmap(pix, 0)
    if pix.colorspace is None or pix.colorspace.n not in (1, 3) or (pix.colorspace.n == 1 and not gray_ok):
        pix = fitz.Pixmap(fitz.csRGB, pix)
    mode = "L" if pix.n == 1 else "RGB"
    return Image.frombytes(mode, (pix.width, pix.height), pix.samples)


def parchment_xrefs(doc: fitz.Document) -> set[int]:
    out = set()
    for page in doc:
        area = page.rect.width * page.rect.height
        for i in page.get_image_info(xrefs=True):
            if i["xref"] and fitz.Rect(i["bbox"]).get_area() > 0.8 * area:
                out.add(i["xref"])
    return out


class Enhancer:
    def __init__(self, src: Path, factor: float):
        self.src, self.factor = src, factor
        self.fz = fitz.open(src)
        self.pk = pikepdf.open(src)
        self.cache = ImageCache(CACHE, factor)
        self.skip = parchment_xrefs(self.fz)

    def candidates(self):
        smasks = set()
        images = []
        for obj in self.pk.objects:
            if not (isinstance(obj, pikepdf.Stream) and obj.get("/Subtype") == "/Image"):
                continue
            if "/SMask" in obj:
                smasks.add(obj.SMask.objgen[0])
            images.append(obj)
        for obj in images:
            x = obj.objgen[0]
            w, h = int(obj.Width), int(obj.Height)
            if (x in self.skip or x in smasks or obj.get("/ImageMask", False) or isinstance(obj.get("/Mask"), pikepdf.Array)
                    or min(w, h) < 1 or max(w, h) > MAX_SIDE):
                continue
            yield obj

    def _upscaled(self, img, budget_left):
        if min(img.size) < 8:  # strisce/sfumature di pochi pixel: basta un ingrandimento morbido
            k = max(self.factor, min(32 / min(img.size), 1024 / max(img.size)))
            return img.resize((max(1, round(img.width * k)), max(1, round(img.height * k))), Image.BICUBIC)
        up = self.cache.get(img)
        if up is None and budget_left > 0:
            up = self.cache.compute(img)
        return up

    def run(self, budget: float) -> tuple[int, int]:
        t0, done, missing = time.time(), 0, 0
        for obj in list(self.candidates()):
            x = obj.objgen[0]
            img = decode(self.fz, x)
            up = self._upscaled(img, budget - (time.time() - t0))
            sm = obj.get("/SMask")
            up_mask = None
            if up is not None and sm is not None:
                # trasparenza: ingrandimento morbido, il modello indurirebbe le sfumature
                up_mask = decode(self.fz, sm.objgen[0]).convert("L").resize(up.size, Image.LANCZOS)
            if up is None:
                missing += 1
                continue
            self._write(obj, img, up, up_mask)
            done += 1
        return done, missing

    def _write(self, obj, img, up, up_mask):
        gray = img.mode == "L"
        data = up.convert("L" if gray else "RGB")
        buf = io.BytesIO()
        data.save(buf, format="JPEG", quality=90, optimize=True)
        cs = obj.get("/ColorSpace")
        keep_cs = cs is not None and not isinstance(cs, pikepdf.Array) and str(cs) in ("/DeviceRGB", "/DeviceGray")
        if isinstance(cs, pikepdf.Array) and str(cs[0]) == "/ICCBased" and int(cs[1].get("/N", 0)) == (1 if gray else 3):
            keep_cs = True
        obj.write(buf.getvalue(), filter=pikepdf.Name.DCTDecode)
        obj.Width, obj.Height = data.width, data.height
        obj.BitsPerComponent = 8
        if not keep_cs:
            obj.ColorSpace = pikepdf.Name.DeviceGray if gray else pikepdf.Name.DeviceRGB
        for k in ("/Decode", "/DecodeParms"):
            if k in obj:
                del obj[k]
        if up_mask is not None:
            m = np.asarray(up_mask.convert("L").resize(data.size, Image.LANCZOS))
            sm = obj.SMask
            sm.write(zlib.compress(m.tobytes(), 6), filter=pikepdf.Name.FlateDecode)
            sm.Width, sm.Height, sm.BitsPerComponent = data.width, data.height, 8
            sm.ColorSpace = pikepdf.Name.DeviceGray
            for k in ("/Decode", "/DecodeParms", "/Matte"):
                if k in sm:
                    del sm[k]

    def save(self, dst: Path):
        self.pk.save(dst, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)


def enhance(src: Path, dst: Path, budget: float = 1e9, factor: float = 3.0) -> bool:
    t0 = time.time()
    e = Enhancer(src, factor)
    done, missing = e.run(budget)
    e.save(dst)
    print(f"{src.name}: {done} immagini migliorate, mancanti {missing}, {time.time() - t0:.0f}s")
    return missing == 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    ap.add_argument("--budget", type=float, default=1e9)
    ap.add_argument("--factor", type=float, default=3.0)
    a = ap.parse_args()
    sys.exit(0 if enhance(a.src, a.dst, a.budget, a.factor) else 3)
