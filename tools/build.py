"""Unisce le guide rapide di Root in un unico PDF con copertina, indice generale e segnalibri.

Tutto è guidato dai file languages/<codice>.json: per aggiungere un'espansione basta aggiungere una voce a
"sections". Le voci dell'indice vengono lette dall'indice stampato sulla copertina di ogni
guida (si possono forzare con "entries": [{"title": ..., "page": ...}] nella sezione).

Uso:  python3 tools/build.py languages/it.json   (il PDF finisce in dist/)
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Protocol

import io

import pymupdf as fitz
from fontTools.cffLib import CFFFontSet
from fontTools.ttLib import TTFont

REPO = Path(__file__).resolve().parents[1]
INK = (0.075, 0.067, 0.047)          # stesso nero caldo delle guide (#13110c)
RULE = (0.45, 0.36, 0.25)


# ============================================================== modello
@dataclass(frozen=True)
class TocEntry:
    title: str
    page: int  # numero stampato nella guida (1 = copertina della guida)


@dataclass
class Section:
    title: str
    label: str
    path: Path
    entries: list[TocEntry] = field(default_factory=list)
    doc: fitz.Document | None = None
    start: int = 0          # indice (0-based) della prima pagina nel PDF finale
    padded: bool = False    # aggiunta una pagina bianca per il fronte-retro
    note: str = ""          # nota breve accanto all'intestazione (es. "in inglese")

    @property
    def page_count(self) -> int:
        return len(self.doc)

    def target(self, local_page: int) -> int:
        return self.start + local_page - 1


# ============================================================== estrazione indice
class TocExtractor(Protocol):
    def extract(self, doc: fitz.Document) -> list[TocEntry]: ...


class CoverTocExtractor:
    """Legge le righe 'Titolo ........ N' dall'indice stampato in copertina."""

    LINE = re.compile(r"^(?P<title>.+?)\s*\.+[\s.]*(?P<page>\d+)$")

    def extract(self, doc: fitz.Document) -> list[TocEntry]:
        rows: dict[int, list] = {}
        for w in doc[0].get_text("words"):
            rows.setdefault(round((w[1] + w[3]) / 6), []).append(w)
        entries = []
        for key in sorted(rows):
            text = " ".join(w[4] for w in sorted(rows[key], key=lambda w: w[0])).replace("\x08", "")
            m = self.LINE.match(text)
            if m and 1 <= int(m["page"]) <= len(doc):
                entries.append(TocEntry(m["title"].strip(), int(m["page"])))
        return entries


class ConfigTocExtractor:
    def __init__(self, raw: list[dict]):
        self.raw = raw

    def extract(self, doc: fitz.Document) -> list[TocEntry]:
        return [TocEntry(e["title"], int(e["page"])) for e in self.raw]


# ============================================================== font
class FontChain:
    """Un font ricostruito dai sottoinsiemi incorporati nei PDF: ogni carattere usa il primo
    sottoinsieme che lo contiene (stesse metriche, quindi il testo resta uniforme)."""

    def __init__(self, fonts: list[tuple[fitz.Font, set[int]]], fallback: "FontChain | None" = None):
        self.fonts, self.fallback = fonts, fallback

    @staticmethod
    def drawn_chars(buf: bytes, ext: str, font: fitz.Font) -> set[int]:
        """Caratteri con un disegno reale: i sottoinsiemi spesso mappano glifi vuoti."""
        if ext == "cff":
            cs = CFFFontSet()
            cs.decompile(io.BytesIO(buf), None)
            names = set(cs[0].CharStrings.keys())
            return {c for c in range(32, 0x2100) if font.has_glyph(c)} if len(names) > 1 else set()
        tt = TTFont(io.BytesIO(buf))
        if "glyf" not in tt:
            return {c for c in range(32, 0x2100) if font.has_glyph(c)}
        glyf, order = tt["glyf"], tt.getGlyphOrder()
        out = {32}
        for code in range(33, 0x2100):
            gid = font.has_glyph(code)  # indice del glifo secondo la mappatura usata da MuPDF
            if gid and gid < len(order) and glyf[order[gid]].numberOfContours != 0:
                out.add(code)
        return out

    def covers(self, text: str) -> bool:
        return all(any(ord(ch) in cov for _, cov in self.fonts) for ch in text)

    def chain_for(self, text: str) -> "FontChain":
        """Tutta la stringa nello stesso font: se questo non la copre, si passa al fallback."""
        if self.covers(text) or not self.fallback:
            return self
        return self.fallback.chain_for(text)

    @classmethod
    def from_pdfs(cls, paths: Iterable[Path], base_name: str, fallback=None) -> "FontChain":
        found: dict[bytes, tuple[fitz.Font, set[int]]] = {}
        for p in paths:
            d = fitz.open(p)
            seen = set()
            for pno in range(len(d)):
                for f in d.get_page_fonts(pno):
                    if f[0] in seen or f[3].split("+")[-1] != base_name:
                        continue
                    seen.add(f[0])
                    _, ext, _, buf = d.extract_font(f[0])
                    if buf and buf not in found:
                        font = fitz.Font(fontbuffer=buf)
                        found[buf] = (font, cls.drawn_chars(buf, ext, font))
        fonts = sorted(found.values(), key=lambda fc: -len(fc[1]))
        if not fonts:
            raise RuntimeError(f"Font {base_name} non trovato nei PDF")
        return cls(fonts, fallback)

    def _font_for(self, ch: str):
        for f, cov in self.fonts:
            if ord(ch) in cov:
                return self, f
        if self.fallback:
            return self.fallback._font_for(ch)
        return self, self.fonts[0][0]

    def runs(self, text: str):
        out: list[tuple[fitz.Font, str]] = []
        for ch in text:
            _, f = self._font_for(ch)
            if out and out[-1][0] is f:
                out[-1] = (f, out[-1][1] + ch)
            else:
                out.append((f, ch))
        return out

    def width(self, text: str, size: float) -> float:
        if self.chain_for(text) is not self:
            return self.chain_for(text).width(text, size)
        return sum(f.text_length(t, fontsize=size) for f, t in self.runs(text))

    def write(self, tw: fitz.TextWriter, x: float, y: float, text: str, size: float) -> float:
        if self.chain_for(text) is not self:
            return self.chain_for(text).write(tw, x, y, text, size)
        for f, t in self.runs(text):
            tw.append((x, y), t, font=f, fontsize=size)
            x += f.text_length(t, fontsize=size)
        return x


@dataclass
class Typography:
    serif: FontChain
    italic: FontChain
    display: FontChain
    ornament: "Ornament | None" = None   # fregio sotto i titoli d'indice delle guide

    @classmethod
    def from_guides(cls, paths: list[Path]) -> "Typography":
        serif = FontChain.from_pdfs(paths, "BaskervilleTenPro")
        return cls(serif=serif,
                   italic=FontChain.from_pdfs(paths, "BaskervilleTenPro-Italic", fallback=serif),
                   display=FontChain.from_pdfs(paths, "Luminari-Regular", fallback=serif),
                   ornament=Ornament.find(paths))


class Ornament:
    """Il fregio (la "Y" isolata sotto l'indice in copertina), copiato in vettoriale dalla guida.

    Il font lo associa a un codice interno, quindi riscriverlo come testo darebbe una "Y" normale:
    si copia il disegno originale, togliendo prima le immagini della pagina sorgente.
    """

    def __init__(self, doc: fitz.Document, clip: fitz.Rect):
        self.doc, self.clip = doc, clip

    @classmethod
    def find(cls, paths: list[Path]) -> "Ornament | None":
        for p in paths:
            src = fitz.open(p)
            for block in src[0].get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    for span in line["spans"]:
                        if span["text"].strip() == "Y":
                            doc = cls._vector_only(src)
                            return cls(doc, cls._ink_box(doc, fitz.Rect(span["bbox"])))
        return None

    @staticmethod
    def _ink_box(doc: fitz.Document, r: fitz.Rect) -> fitz.Rect:
        """Riduce il ritaglio al solo disegno del fregio (escludendo filetti e cornici vicine)."""
        import numpy as np
        from scipy import ndimage
        zoom = 12
        pix = doc[0].get_pixmap(clip=r, matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY, alpha=False)
        ink = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width) < 128
        lab, n = ndimage.label(ink)
        if not n:
            return r
        sizes = ndimage.sum(ink, lab, range(1, n + 1))
        cy, cx = pix.height / 2, pix.width / 2
        # tiene le parti vicine al centro, scarta le linee lunghe e sottili ai bordi
        keep = np.zeros_like(ink)
        for i in range(1, n + 1):
            ys, xs = np.nonzero(lab == i)
            thin = xs.max() - xs.min() < pix.width * 0.06 and ys.max() - ys.min() > pix.height * 0.6
            if not thin and sizes[i - 1] > 4:
                keep |= lab == i
        ys, xs = np.nonzero(keep)
        pad = 1
        return fitz.Rect(r.x0 + (xs.min() - pad) / zoom, r.y0 + (ys.min() - pad) / zoom,
                         r.x0 + (xs.max() + pad) / zoom, r.y0 + (ys.max() + pad) / zoom)

    @staticmethod
    def _vector_only(src: fitz.Document) -> fitz.Document:
        d = fitz.open()
        d.insert_pdf(src, from_page=0, to_page=0)
        blank = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 1, 1), 1)
        blank.clear_with(0)
        for im in d[0].get_images(full=True):
            d[0].replace_image(im[0], pixmap=blank)
        return d

    def _png(self) -> bytes:
        """Inchiostro del fregio su fondo trasparente, a 1200 dpi (il fondo del cartiglio resta fuori)."""
        import io
        import numpy as np
        from PIL import Image
        zoom = 1200 / 72
        pix = self.doc[0].get_pixmap(clip=self.clip, matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY, alpha=False)
        g = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).astype(np.float32)
        bg = np.percentile(g, 95)
        alpha = np.clip((bg - g) / max(1.0, bg - 20), 0, 1)
        img = Image.new("RGBA", (pix.width, pix.height), (19, 17, 12, 0))
        img.putalpha(Image.fromarray((alpha * 255).astype(np.uint8)))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def draw(self, page: fitz.Page, cx: float, baseline: float, height: float = 16) -> None:
        h = height * 0.75
        w = h * self.clip.width / self.clip.height
        page.insert_image(fitz.Rect(cx - w / 2, baseline - h, cx + w / 2, baseline), stream=self._png())


# ============================================================== testi
@dataclass(frozen=True)
class Texts:
    """Scritte delle pagine aggiunte, configurabili per lingua in languages/<codice>.json ("texts")."""
    index_title: str = "Indice dei Contenuti"
    continued: str = "(segue)"
    note: str = "I numeri di pagina sono quelli stampati in ciascuna guida."
    cover: str = "Copertina"
    subject: str = "Guide rapide di Root riunite"
    version: str = ""        # es. "v1 – novembre 2026": compare nella riga sotto il titolo dell'indice

    @classmethod
    def from_config(cls, cfg: dict) -> "Texts":
        raw = dict(cfg.get("texts", {}))
        if "version" in cfg:
            raw.setdefault("version", cfg["version"])
        return cls(**raw)

    @property
    def index_note(self) -> str:
        return f"{self.version}  —  {self.note}" if self.version else self.note


# ============================================================== pagine di servizio
class Parchment:
    """Sfondo pergamena preso dalla copertina di una guida (immagine a tutta pagina)."""

    def __init__(self, path: Path):
        d = fitz.open(path)
        page = d[0]
        full = [i for i in page.get_image_info(xrefs=True)
                if i["xref"] and fitz.Rect(i["bbox"]).contains(page.rect)]
        self.xref_img = d.extract_image(full[0]["xref"])["image"]
        self.rect = page.rect

    def new_page(self, doc: fitz.Document, at: int = -1) -> fitz.Page:
        p = doc.new_page(at, width=self.rect.width, height=self.rect.height)
        p.insert_image(p.rect, stream=self.xref_img)
        return p


@dataclass(frozen=True)
class IndexLayout:
    margin_x: float = 48
    top: float = 150
    bottom: float = 548
    gap: float = 32
    heading_size: float = 15
    entry_size: float = 10
    line: float = 14.6
    block_gap: float = 16

    def heading_h(self) -> float:
        return self.heading_size + 10

    def block_h(self, s: Section) -> float:
        return self.heading_h() + len(s.entries) * self.line + self.block_gap


class IndexRenderer:
    """Indice generale su due colonne; se le sezioni crescono, continua su altre pagine."""

    def __init__(self, typo: Typography, parchment: Parchment, texts: Texts, layout=IndexLayout()):
        self.t, self.bg, self.L, self.texts = typo, parchment, layout, texts

    def paginate(self, sections: list[Section]) -> list[list[list[Section]]]:
        col_h = self.L.bottom - self.L.top
        pages, cols, cur, used = [], [], [], 0.0
        for s in sections:
            h = self.L.block_h(s)
            if cur and used + h > col_h:
                cols.append(cur); cur, used = [], 0.0
                if len(cols) == 2:
                    pages.append(cols); cols = []
            cur.append(s); used += h
        cols.append(cur)
        pages.append(cols)
        return pages

    def render(self, doc: fitz.Document, at: int, columns: list[list[Section]], first: bool) -> None:
        L, t = self.L, self.t
        page = doc[at]
        W = page.rect.width
        tw = fitz.TextWriter(page.rect, color=INK)
        title = self.texts.index_title if first else f"{self.texts.index_title} {self.texts.continued}"
        t.display.write(tw, (W - t.display.width(title, 26)) / 2, 82, title, 26)
        if t.ornament is not None:  # fregio delle guide
            t.ornament.draw(page, W / 2, 104)
        note = self.texts.index_note
        t.italic.write(tw, (W - t.italic.width(note, 9)) / 2, 124, note, 9)

        col_w = (W - 2 * L.margin_x - L.gap) / 2
        for ci, col in enumerate(columns):
            x0 = L.margin_x + ci * (col_w + L.gap)
            y = L.top
            for s in col:
                y = self._block(page, tw, s, x0, col_w, y)
        tw.write_text(page)

    def _block(self, page, tw, s: Section, x0, w, y) -> float:
        L, t = self.L, self.t
        base = y + L.heading_size
        t.display.write(tw, x0, base, s.title, L.heading_size)
        if s.note:
            nw = t.italic.width(s.note, 8.5)
            t.italic.write(tw, x0 + w - nw, base, s.note, 8.5)
        page.draw_line((x0, base + 4), (x0 + w, base + 4), color=RULE, width=0.6)
        page.insert_link({"kind": fitz.LINK_GOTO, "page": s.start,
                          "from": fitz.Rect(x0, y, x0 + w, base + 5)})
        y += L.heading_h()
        dot_w = t.serif.width(".", L.entry_size)
        for e in s.entries:
            yb = y + L.entry_size
            end = t.serif.write(tw, x0 + 4, yb, e.title, L.entry_size)
            num = str(e.page)
            nw = t.serif.width(num, L.entry_size)
            t.serif.write(tw, x0 + w - nw, yb, num, L.entry_size)
            n = int((x0 + w - nw - 3 - (end + 3)) / (dot_w * 1.6))
            for k in range(max(0, n)):
                t.serif.write(tw, x0 + w - nw - 3 - (k + 1) * dot_w * 1.6, yb, ".", L.entry_size)
            page.insert_link({"kind": fitz.LINK_GOTO, "page": s.target(e.page),
                              "from": fitz.Rect(x0, y, x0 + w, y + L.line)})
            y += L.line
        return y + L.block_gap


# ============================================================== assemblaggio
class GuideBuilder:
    def __init__(self, config_path: Path, output: Path | None = None, files: dict | None = None):
        """config_path: languages/<codice>.json. I percorsi nel file sono relativi alla radice della repo.
        files: sostituzioni facoltative {percorso originale: percorso da usare} (es. guide migliorate)."""
        self.root = REPO
        self.output = output
        self.files = files or {}
        self.cfg = json.loads(config_path.read_text(encoding="utf-8"))
        self.sections = [self._section(s) for s in self.cfg["sections"]]
        self.duplex = bool(self.cfg.get("duplex", True))
        self.parchment = Parchment(self.root / self.cfg["background_from"])
        self.typo = Typography.from_guides([s.path for s in self.sections])
        self.texts = Texts.from_config(self.cfg)
        self.index = IndexRenderer(self.typo, self.parchment, self.texts)

    def _section(self, raw: dict) -> Section:
        path = self.root / raw["file"]
        s = Section(raw["title"], raw.get("label", raw["title"]), Path(self.files.get(str(path), path)), note=raw.get("note", ""))
        s.doc = fitz.open(s.path)
        extractor: TocExtractor = ConfigTocExtractor(raw["entries"]) if "entries" in raw else CoverTocExtractor()
        s.entries = extractor.extract(s.doc)
        if not s.entries:
            print(f"ATTENZIONE: nessuna voce d'indice trovata in {s.path.name}; usa \"entries\" in languages/<codice>.json")
        return s

    def _pad(self, out: fitz.Document) -> bool:
        if self.duplex and len(out) % 2:
            self.parchment.new_page(out)
            return True
        return False

    def _append(self, out: fitz.Document, src: fitz.Document) -> None:
        """Copia le pagine; se il formato è diverso le adatta (proporzioni mantenute) su pergamena."""
        target = self.parchment.rect
        for pno, page in enumerate(src):
            same = abs(page.rect.width - target.width) < 1 and abs(page.rect.height - target.height) < 1
            if same:
                out.insert_pdf(src, from_page=pno, to_page=pno)
            else:
                dst = self.parchment.new_page(out)
                dst.show_pdf_page(dst.rect, src, pno, keep_proportion=True)

    def build(self) -> Path:
        out = fitz.open()
        out.insert_pdf(fitz.open(self.root / self.cfg["cover"]))
        index_pages = self.index.paginate(self.sections)
        first_index = len(out)
        for _ in index_pages:
            self.parchment.new_page(out)
        self._pad(out)
        front_len = len(out)

        for s in self.sections:
            s.start = len(out)
            self._append(out, s.doc)
            s.padded = self._pad(out)

        for i, cols in enumerate(index_pages):
            self.index.render(out, first_index + i, cols, first=(i == 0))

        self._toc(out, first_index)
        self._labels(out, front_len)
        out.set_metadata({"title": self.cfg["title"], "subject": self.texts.subject,
                          "creator": "build.py"})
        dest = self.output or (self.root / "dist" / f"Root_Quick_Guide_{self.cfg['code'].upper()}.pdf")
        dest.parent.mkdir(parents=True, exist_ok=True)
        out.save(dest, garbage=4, deflate=True, deflate_fonts=True, deflate_images=True)
        self._report(out, front_len)
        return dest

    def _toc(self, out, first_index):
        toc = [[1, self.texts.cover, 1], [1, self.texts.index_title, first_index + 1]]
        for s in self.sections:
            toc.append([1, f"{s.title} ({s.note})" if s.note else s.title, s.start + 1])
            toc += [[2, e.title, s.target(e.page) + 1] for e in s.entries]
        out.set_toc(toc)

    def _labels(self, out, front_len):
        labels = [{"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1}]
        for s in self.sections:
            labels.append({"startpage": s.start, "prefix": f"{s.label} ", "style": "D", "firstpagenum": 1})
        out.set_page_labels(labels)

    def _report(self, out, front_len):
        print(f"Pagine totali: {len(out)} (apertura: {front_len})")
        for s in self.sections:
            pad = " + 1 bianca" if s.padded else ""
            print(f"  {s.title:<26} pagine {s.start + 1:>3}-{s.start + s.page_count:<3}{pad}  voci: {len(s.entries)}")


if __name__ == "__main__":
    print("Creato:", GuideBuilder(Path(sys.argv[1])).build())
