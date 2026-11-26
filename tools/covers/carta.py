"""Copertina "Teatro di carta": paesaggio a strati di carta ritagliata con ombre portate.

Cielo notturno a fasce, luna di carta con anelli, stelle ritagliate, colline a strati,
bosco di abeti di carta a sinistra, cresta e prato con bordi d'erba a dentelli.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).parent))
from common import H, PAGE_W, RNG, W, Cover, SpriteLook, TitleStyle, build_pdf, px  # noqa: E402
from gruppo import front_y, place_group, ridge_y  # noqa: E402


def fibre():
    f = ndimage.gaussian_filter(RNG.normal(0, 1, (H, W)), 0.9) * 0.6 + ndimage.zoom(
        RNG.normal(0, 1, (H // 30 + 2, W // 30 + 2)), 30, order=3)[:H, :W] * 0.4
    return f


FIBRE = None


def layer(img: Image.Image, pts_or_mask, color, shadow=px(3.5), blur=px(3), op=0.45, light_edge=True):
    """Incolla un foglio di carta: ombra portata, colore con fibra, filo di luce sul bordo alto."""
    global FIBRE
    if FIBRE is None:
        FIBRE = fibre()
    if isinstance(pts_or_mask, Image.Image):
        m = pts_or_mask
    else:
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).polygon(pts_or_mask, fill=255)
    sh = m.filter(ImageFilter.GaussianBlur(blur)).transform((W, H), Image.AFFINE, (1, 0, -shadow * 0.4, 0, 1, -shadow))
    s = Image.new("RGBA", (W, H), (8, 10, 24, 0))
    s.putalpha(sh.point(lambda v: int(v * op)))
    img.alpha_composite(s)
    rgb = np.empty((H, W, 3), np.float32)
    rgb[:] = color
    rgb *= (1 + 0.045 * FIBRE)[..., None]
    sheet = Image.fromarray(rgb.clip(0, 255).astype(np.uint8)).convert("RGBA")
    sheet.putalpha(m)
    img.alpha_composite(sheet)
    if light_edge:
        mm = np.asarray(m, np.float32) / 255
        edge = np.clip(mm - ndimage.shift(mm, (px(0.9), 0), order=0), 0, 1)
        hl = Image.new("RGBA", (W, H), (255, 255, 255, 0))
        hl.putalpha(Image.fromarray((edge * 70).astype(np.uint8)))
        img.alpha_composite(hl)


def profile(base, amp, freq, phase, step=3, teeth=0.0):
    pts = []
    for i, x in enumerate(range(-10, int(PAGE_W) + 14, step)):
        y = base + amp * math.sin(x / freq + phase) + amp * 0.35 * math.sin(x / (freq / 2.6) + phase * 1.7)
        if teeth and i % 2:
            y -= teeth * RNG.uniform(0.6, 1.2)
        pts.append((px(x), px(y)))
    return pts + [(W + 40, H + 40), (-40, H + 40)]


def edge_profile(fn, teeth, step=3):
    """Bordo d'erba a dentelli che segue una linea del terreno."""
    pts = []
    for i, x in enumerate(np.arange(-10, PAGE_W + 14, step)):
        y = fn(x) - (teeth * RNG.uniform(0.5, 1.3) if i % 2 else 0)
        pts.append((px(x), px(y)))
    return pts + [(W + 40, H + 40), (-40, H + 40)]


def star(cx, cy, r, n=5):
    pts = []
    for k in range(n * 2):
        a = -math.pi / 2 + k * math.pi / n
        rr = r if k % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def circle(cx, cy, r, n=90):
    return [(cx + r * math.cos(t), cy + r * math.sin(t)) for t in np.linspace(0, 2 * math.pi, n, endpoint=False)]


def pine(cx, base, h, w, tiers=4):
    """Abete di carta: triangoli sovrapposti con il bordo inferiore a festoni."""
    pts = [(cx, base - h)]
    for k in range(tiers):
        t = (k + 1) / tiers
        y = base - h + h * t * 0.86
        hw = w * (0.3 + 0.7 * t) / 2
        pts.append((cx + hw, y))
        pts.append((cx + hw * 0.45, y - h * 0.05))
    pts += [(cx + w * 0.06, base - h * 0.14), (cx + w * 0.06, base), (cx - w * 0.06, base), (cx - w * 0.06, base - h * 0.14)]
    for k in reversed(range(tiers)):
        t = (k + 1) / tiers
        y = base - h + h * t * 0.86
        hw = w * (0.3 + 0.7 * t) / 2
        pts.append((cx - hw * 0.45, y - h * 0.05))
        pts.append((cx - hw, y))
    return pts


def build_raster():
    img = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    bands = [(20, 30, 70), (30, 44, 92), (44, 62, 112), (62, 84, 130), (86, 108, 146), (112, 130, 158)]
    for k, col in enumerate(bands):  # cielo a fasce di carta, ognuna con bordo ondulato
        if k == 0:
            layer(img, [(0, 0), (W, 0), (W, H), (0, H)], col, shadow=0, light_edge=False)
            continue
        base = 60 + k * 58
        layer(img, profile(base, 7, 48, k * 1.3, step=6), col, shadow=px(2), op=0.35)
    # luna con anelli concentrici
    cx, cy = px(402), px(228)
    for r, col in ((48, (128, 142, 170)), (40, (170, 176, 186)), (33, (238, 228, 196))):
        layer(img, circle(cx, cy, px(r)), col, shadow=px(2.5), op=0.4)
    for dx, dy, r in ((-9, -8, 7), (10, 8, 5), (2, 16, 3.5)):
        layer(img, circle(cx + px(dx), cy + px(dy), px(r), 30), (218, 206, 172), shadow=px(1), op=0.25, light_edge=False)
    for x, y, r in ((52, 46, 7), (300, 150, 5), (460, 126, 6), (140, 270, 5), (246, 300, 4), (470, 320, 4.5), (28, 210, 5), (190, 118, 4)):
        layer(img, star(px(x), px(y), px(r)), (246, 222, 140), shadow=px(1.5), op=0.4)
    # colline
    for base, amp, freq, col in ((360, 14, 60, (70, 88, 120)), (384, 11, 44, (58, 84, 96)), (404, 8, 36, (56, 92, 82))):
        layer(img, profile(base, amp, freq, RNG.uniform(0, 6)), col)
    # bosco a sinistra: tre file di abeti, più scuri davanti
    for row, (col, scale, y_off) in enumerate((((44, 78, 74), 1.05, -22), ((34, 66, 60), 1.2, -10), ((24, 52, 48), 1.35, 0))):
        for k, x in enumerate((8, 40, 72, 104, 130)[: 5 - row]):
            h = px((150 - k * 22) * scale + RNG.uniform(-8, 8))
            base = px(ridge_y(x) + y_off + 6)
            layer(img, pine(px(x + row * 12), base, h, h * 0.5), col)
    # cresta e prato con bordo d'erba a dentelli
    layer(img, edge_profile(ridge_y, 3.0), (92, 128, 70))
    layer(img, edge_profile(lambda x: ridge_y(x) + 26, 2.5), (82, 116, 62), op=0.3)
    layer(img, edge_profile(front_y, 3.5), (120, 140, 70))
    layer(img, edge_profile(lambda x: front_y(x) + 40, 3.0), (108, 128, 62), op=0.3)
    # fiori di carta nel prato
    for _ in range(26):
        x = RNG.uniform(10, PAGE_W - 10)
        y = RNG.uniform(front_y(x) + 10, 572)
        col = [(236, 120, 96), (246, 222, 140), (240, 236, 222), (184, 140, 210)][RNG.integers(0, 4)]
        layer(img, star(px(x), px(y), px(3.2), n=5), col, shadow=px(1), op=0.35, light_edge=False)
        layer(img, circle(px(x), px(y), px(1.1), 16), (246, 196, 70), shadow=0, light_edge=False)
    return img


def build(code: str, out_pdf: Path | None = None, preview: Path | None = None) -> Path:
    """Copertina per la lingua `code` (languages/<code>.json, campi "cover_title" e "cover_logo").
    Con code="blank" produce la copertina senza titolo e con il logo senza sottotitolo."""
    import json
    from common import LOGOS, ROOT
    if code == "blank":
        lines, logo = [], "blank"
    else:
        cfg = json.loads((ROOT / "languages" / f"{code}.json").read_text(encoding="utf-8"))
        lines = [(cfg["cover_title"][i], (172, 224)[i], 50) for i in range(len(cfg["cover_title"][:2]))]
        logo = cfg.get("cover_logo", "blank")
    out_pdf = out_pdf or ROOT / "assets" / "covers" / f"cover_{code}.pdf"
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    img = build_raster()
    place_group(img, SpriteLook(outline=((250, 246, 236), 1.3), shadow=(1.6, 2.6, 2.2, 0.5, (8, 10, 24))),
                shadow_col=(10, 14, 20), shadow_op=0.45)
    title = TitleStyle(lines=lines, color=(0.99, 0.95, 0.84), shadow=((6, 8, 26), 2.4, 1.0, 1.6, 2.2))
    lw = 300
    build_pdf(Cover(img, title, logo_box=((PAGE_W - lw) / 2, 20, (PAGE_W + lw) / 2, 0), logo=LOGOS[logo]), out_pdf, preview)
    return out_pdf


if __name__ == "__main__":
    # uso: python3 tools/covers/carta.py <codice lingua | blank> [anteprima.png]
    print("Creata:", build(sys.argv[1], preview=Path(sys.argv[2]) if len(sys.argv) > 2 else None))
