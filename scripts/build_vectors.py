#!/usr/bin/env python3
"""Optional semantic vector builder for Bibleome.

Usage:
    python3 scripts/build_vectors.py --db ~/.bibleome/bibleome.db --out ~/.bibleome/vectors
"""

from __future__ import annotations

import argparse
import json

from bibleome.db import BibleomeDB
from bibleome.vectors import build_vectors


def main() -> int:
    ap = argparse.ArgumentParser(description="Build optional semantic search vectors for Bibleome.")
    ap.add_argument("--db", default=None, help="Database URL or SQLite path (defaults to BIBLEOME_DB_URL).")
    ap.add_argument("--out", required=True, help="Output directory for verses.npy and verses_meta.json.")
    ap.add_argument("--translation", default=None, help="Restrict to a single translation code.")
    ap.add_argument("--dim", type=int, default=256, help="Vector dimension (default: 256).")
    args = ap.parse_args()
    db = BibleomeDB(args.db)
    res = build_vectors(db, args.out, translation=args.translation, dim=args.dim)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
