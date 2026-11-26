"""Parti comuni alle copertine: tela, personaggi, logo, titolo vettoriale, PDF.

Ogni stile (vangogh.py, mucha.py, klimt.py) fornisce solo lo sfondo, le decorazioni e la
disposizione dei personaggi; qui c'è tutto ciò che è condiviso.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pymupdf as fitz
from PIL import Image, ImageChops, ImageFilter

ROOT = Path(__file__).resolve().parents[2]   # radice della repo
ASSETS = ROOT / "assets"                       # NON nella repo: illustrazioni e logo ufficiali (vedi docs/MAINTAINERS.md)
DPI = 300
S = DPI / 72.0
PAGE_W, PAGE_H = 487.559, 578.268
W, H = round(PAGE_W * S), round(PAGE_H * S)
RNG = np.random.default_rng(2026)

SPRITES = {
    k: f"characters/{k}.png" for k in ("gatto", "aquila", "coniglio", "volpe", "procione", "lontra", "talpa_guerriera",
                                        "talpa_ministro", "tasso", "ratto", "rana_arciere", "pipistrello", "rana_sacco", "puzzola")
}
LOGOS = {k: ASSETS / f"logo/{k}.png" for k in ("it", "en", "blank")}
LOGO = LOGOS["blank"]
SOURCES = ROOT / "sources"   # guide ufficiali scaricate (NON nella repo): da qui si ricava il font del titolo


def px(v: float) -> int:
    return int(round(v * S))


@lru_cache(maxsize=None)
def sprite(name: str) -> Image.Image:
    return Image.open(ASSETS / SPRITES[name]).convert("RGBA")


@dataclass(frozen=True)
class Place:
    name: str
    cx: float        # pt
    bottom: float    # pt
    height: float    # pt
    flip: bool = False
    rotate: float = 0.0


@dataclass(frozen=True)
class SpriteLook:
    outline: tuple | None = None      # (colore RGB, spessore pt) contorno da manifesto
    shadow: tuple | None = None       # (dx pt, dy pt, sfocatura pt, opacità, colore)
    tint: tuple | None = None         # (colore RGB, forza) velatura per integrare nella scena


def render_sprite(p: Place, look: SpriteLook = SpriteLook()) -> tuple[Image.Image, tuple[int, int]]:
    im = sprite(p.name)
    if p.flip:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    h = px(p.height)
    w = round(im.width * h / im.height)
    im = im.resize((w, h), Image.LANCZOS)
    if p.rotate:
        im = im.rotate(p.rotate, resample=Image.BICUBIC, expand=True)
    if look.tint:
        col, k = look.tint
        overlay = Image.new("RGB", im.size, col)
        rgb = Image.blend(im.convert("RGB"), ImageChops.multiply(im.convert("RGB"), overlay), k)
        rgb.putalpha(im.split()[3])
        im = rgb
    pad = px(6)
    canvas = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    a = Image.new("L", canvas.size, 0)
    a.paste(im.split()[3], (pad, pad))
    if look.outline:
        col, t = look.outline
        ring = a.filter(ImageFilter.MaxFilter(_odd(px(t) * 2 + 1))).filter(ImageFilter.GaussianBlur(0.8))
        canvas.alpha_composite(_solid(ring, col))
    canvas.alpha_composite(im, (pad, pad))
    x = px(p.cx) - canvas.width // 2
    y = px(p.bottom) - im.height - pad
    return canvas, (x, y)


def place_sprites(img: Image.Image, places: list[Place], look: SpriteLook = SpriteLook()) -> None:
    for p in places:
        sp, pos = render_sprite(p, look)
        if look.shadow:
            dx, dy, blur, op, col = look.shadow
            sh = _solid(sp.split()[3].filter(ImageFilter.GaussianBlur(px(blur))), col, op)
            paste(img, sh, (pos[0] + px(dx), pos[1] + px(dy)))
        paste(img, sp, pos)


def paste(dst: Image.Image, layer: Image.Image, pos) -> None:
    tmp = Image.new("RGBA", dst.size, (0, 0, 0, 0))
    tmp.paste(layer, pos, layer)
    dst.alpha_composite(tmp)


def _solid(mask: Image.Image, col, opacity=1.0) -> Image.Image:
    out = Image.new("RGBA", mask.size, tuple(col) + (0,))
    out.putalpha(mask.point(lambda v: int(v * opacity)))
    return out


def _odd(n: int) -> int:
    return n if n % 2 else n + 1


def grain(img: Image.Image, amount=6.0, blot=0.05, blot_scale=50) -> Image.Image:
    a = np.array(img.convert("RGB")).astype(np.float32)
    h, w = a.shape[:2]
    a += RNG.normal(0, amount, (h, w, 1))
    if blot:
        from scipy import ndimage
        b = ndimage.zoom(RNG.normal(0, 1, (h // blot_scale + 2, w // blot_scale + 2)), blot_scale, order=3)[:h, :w]
        a *= (1 + blot * b)[..., None]
    return Image.fromarray(a.clip(0, 255).astype(np.uint8)).convert("RGBA")


# ------------------------------------------------------------------ titolo e PDF
@dataclass
class TitleStyle:
    lines: list[tuple[str, float, float]]          # (testo, baseline pt, corpo pt)
    cx: float = PAGE_W / 2
    color: tuple = (1, 1, 1)
    stroke: tuple | None = None                    # (colore, spessore pt) contorno vettoriale
    shadow: tuple | None = None                    # (colore RGB 0-255, sfocatura pt, opacità, dx, dy)
    letter_spacing: float = 0.0


@dataclass
class Cover:
    raster: Image.Image
    title: TitleStyle
    logo_box: tuple[float, float, float, float]   # x0, y0, x1, y1 in pt (proporzioni del logo mantenute)
    extra_vector: list = field(default_factory=list)  # callable(page) per ornamenti vettoriali
    logo: Path = LOGO


@lru_cache(maxsize=1)
def _fonts() -> list[tuple[str, Path, fitz.Font]]:
    """Sottoinsiemi del font del titolo, dal più completo; ogni lettera usa il primo che la contiene."""
    found = {}
    for pdf in sorted(SOURCES.rglob("*.pdf")):
        d = fitz.open(pdf)
        for pno in range(min(len(d), 30)):
            for f in d.get_page_fonts(pno):
                if f[3].split("+")[-1] == "BaskervilleTenPro":
                    buf = d.extract_font(f[0])[3]
                    if buf and buf not in found:
                        found[buf] = fitz.Font(fontbuffer=buf)
    if not found:
        raise RuntimeError("Nessuna guida in sources/: servono per ricavare il font del titolo (vedi docs/MAINTAINERS.md)")
    out = [(f"bask{i}", buf, f) for i, (buf, f) in enumerate(found.items())]
    return sorted(out, key=lambda t: -t[2].glyph_count)


def _font_for(ch: str):
    for name, path, f in _fonts():
        if f.has_glyph(ord(ch)):
            return name, path, f
    raise ValueError(f"carattere {ch!r} assente da tutti i sottoinsiemi del font del titolo")


def _width(text, size, spacing):
    return sum(_font_for(c)[2].text_length(c, fontsize=size) for c in text) + spacing * (len(text) - 1)


def title_shadow_layer(t: TitleStyle) -> Image.Image | None:
    if not t.shadow or not t.lines:
        return None
    col, blur, op, dx, dy = t.shadow
    d = fitz.open()
    pg = d.new_page(width=PAGE_W, height=PAGE_H)
    pg.draw_rect(pg.rect, color=None, fill=(0, 0, 0))
    _write_title(pg, t, color=(1, 1, 1), shadow_pass=True)
    pm = pg.get_pixmap(dpi=DPI, colorspace=fitz.csGRAY)
    g = Image.frombytes("L", (pm.width, pm.height), pm.samples).resize((W, H))
    g = ImageChops.offset(g, px(dx), px(dy)).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(px(blur)))
    return _solid(g, col, op)


def _write_title(page, t: TitleStyle, color=None, shadow_pass=False):
    fill = color or t.color
    registered = set()
    for text, base, size in t.lines:
        x = t.cx - _width(text, size, t.letter_spacing) / 2
        for ch in text:
            name, path, f = _font_for(ch)
            if name not in registered:
                page.insert_font(fontname=name, fontbuffer=path)
                registered.add(name)
            if t.stroke and not shadow_pass:  # prima il contorno spesso, poi il riempimento sopra
                scol, sw = t.stroke
                page.insert_text((x, base), ch, fontname=name, fontsize=size, color=scol, fill=scol,
                                 render_mode=2, border_width=sw)
            page.insert_text((x, base), ch, fontname=name, fontsize=size, color=fill, render_mode=0)
            x += f.text_length(ch, fontsize=size) + t.letter_spacing


def build_pdf(cover: Cover, out_pdf: Path, preview: Path | None = None, preview_dpi=110) -> None:
    img = cover.raster.convert("RGBA")
    sh = title_shadow_layer(cover.title)
    if sh:
        img.alpha_composite(sh)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=93, dpi=(DPI, DPI))

    doc = fitz.open()
    page = doc.new_page(width=PAGE_W, height=PAGE_H)
    page.insert_image(page.rect, stream=buf.getvalue())
    for draw in cover.extra_vector:
        draw(page)
    logo = Image.open(cover.logo)
    x0, y0, x1, y1 = cover.logo_box
    lw = x1 - x0
    lh = lw * logo.height / logo.width
    lb = io.BytesIO()
    logo.save(lb, format="PNG")
    page.insert_image(fitz.Rect(x0, y0, x1, y0 + lh), stream=lb.getvalue())
    _write_title(page, cover.title)
    doc.set_metadata({"title": "Root – Guida Rapida Completa"})
    doc.save(out_pdf, garbage=3, deflate=True)
    if preview:
        page.get_pixmap(dpi=preview_dpi).save(preview)


def logo_height(width_pt: float) -> float:
    lg = Image.open(LOGO)
    return width_pt * lg.height / lg.width
