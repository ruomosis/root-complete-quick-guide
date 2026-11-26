"""Scarica le guide ufficiali nella cartella sources/ (non fa parte della repo).

Per ogni lingua in languages/*.json scarica le sezioni che hanno un "url" e che mancano.
Le guide senza link (es. quelle italiane) vanno copiate a mano nel percorso indicato da "file".

Uso:  python3 tools/fetch_sources.py            (tutte le lingue)
      python3 tools/fetch_sources.py it en      (solo alcune)
"""
import json
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def languages(codes):
    for p in sorted((REPO / "languages").glob("*.json")):
        if p.stem.startswith("_") or (codes and p.stem not in codes):
            continue
        yield p.stem, json.loads(p.read_text(encoding="utf-8"))


def main(codes):
    missing = []
    for code, cfg in languages(codes):
        for s in cfg.get("sections", []):
            dest = REPO / s["file"]
            if dest.exists():
                continue
            if not s.get("url"):
                missing.append(f"[{code}] {s['file']}")
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            print(f"[{code}] scarico {s['title']} …")
            req = urllib.request.Request(s["url"], headers={"User-Agent": "root-quick-guide"})
            with urllib.request.urlopen(req, timeout=120) as r:
                dest.write_bytes(r.read())
    if missing:
        print("\nDa copiare a mano (nessun link ufficiale):")
        print("\n".join("  " + m for m in missing))


if __name__ == "__main__":
    main(set(sys.argv[1:]))
