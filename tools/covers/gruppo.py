"""Disposizione comune del gruppo di fazioni e del terreno su cui poggia.

Il terreno è descritto da due linee (in pt): la cresta dove sta la fila dietro e il prato
davanti; gli stili disegnano il paesaggio attorno a queste linee, così i piedi dei
personaggi toccano sempre il suolo.
"""
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).parent))
from common import H, PAGE_W, W, Place, SpriteLook, paste, px, render_sprite  # noqa: E402

BACK_FEET = 436     # pt: piedi della fila dietro
FRONT_FEET = 566    # pt: piedi della fila davanti
FOREST_SIDE = "left"

PLACES = [
    # fila dietro, sulla cresta (la rana arciere mira al pipistrello)
    Place("rana_arciere", 132, BACK_FEET + 2, 92), Place("tasso", 196, BACK_FEET, 100), Place("lontra", 258, BACK_FEET + 1, 94),
    Place("ratto", 322, BACK_FEET, 90), Place("talpa_ministro", 384, BACK_FEET + 1, 84), Place("aquila", 446, BACK_FEET, 100),
    # fila davanti
    Place("gatto", 70, FRONT_FEET, 128), Place("coniglio", 160, FRONT_FEET, 118), Place("volpe", 248, FRONT_FEET - 1, 120),
    Place("procione", 338, FRONT_FEET, 118), Place("puzzola", 434, FRONT_FEET - 2, 104),
]
FLYER = Place("pipistrello", 418, 312, 88)


def ridge_y(x_pt: float) -> float:
    """Bordo superiore della cresta (pt): appena sopra i piedi della fila dietro."""
    return BACK_FEET - 5 + 3 * math.sin(x_pt / 37) + 2 * math.sin(x_pt / 13 + 1)


def ridge_poly(step=4):
    pts = [(px(x), px(ridge_y(x))) for x in range(-10, int(PAGE_W) + 14, step)]
    return pts + [(W + 40, H + 40), (-40, H + 40)]


def front_y(x_pt: float) -> float:
    """Bordo del prato in primo piano, che sale un po' davanti alla fila dietro."""
    return 498 + 6 * math.sin(x_pt / 55 + 0.7)


def front_poly(step=4):
    pts = [(px(x), px(front_y(x))) for x in range(-10, int(PAGE_W) + 14, step)]
    return pts + [(W + 40, H + 40), (-40, H + 40)]


def place_group(img: Image.Image, look: SpriteLook, shadow_col=(20, 16, 10), shadow_op=0.45) -> None:
    """Disegna il gruppo con ombra di contatto sotto i piedi di ognuno."""
    def contact(p: Place):
        sp, pos = render_sprite(p, look)
        a = sp.split()[3]
        w = a.getbbox()[2] - a.getbbox()[0]
        cx, cy = px(p.cx), px(p.bottom)
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).ellipse((cx - w * 0.34, cy - px(3.2), cx + w * 0.34, cy + px(3.2)), fill=255)
        m = m.filter(ImageFilter.GaussianBlur(px(1.6)))
        lay = Image.new("RGBA", (W, H), shadow_col + (0,))
        lay.putalpha(m.point(lambda v: int(v * shadow_op)))
        img.alpha_composite(lay)
        paste(img, sp, pos)

    for p in PLACES[:6]:
        contact(p)
    for p in PLACES[6:]:
        contact(p)
    sp, pos = render_sprite(FLYER, look)
    paste(img, sp, pos)
