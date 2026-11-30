"""Optional semantic vector plugin (gracefully degrades to lexical search when absent)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from typing import Any

from .db import BibleomeDB


def _tokenize(text: str) -> list[str]:
    # Language-neutral tokenization: Latin/Greek/Hebrew/Arabic words + CJK bigrams/unigrams
    tokens = re.findall(r"[A-Za-z0-9\u0370-\u03ff\u0590-\u05ff\u0600-\u06ff]+|[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text.lower())
    return tokens


def hash_embed(text: str, dim: int = 256) -> list[float]:
    """Deterministic zero-dependency feature-hashing vector (used when no external embedding model is configured)."""
    vec = [0.0] * dim
    for tok in _tokenize(text):
        h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


class VectorIndex:
    """Optional .npy vector index loader; completely safe when numpy or .npy files are absent."""

    def __init__(self, vectors_dir: str | None = None) -> None:
        self.vectors_dir = vectors_dir or os.environ.get("BIBLEOME_VECTORS_DIR", "")
        self.available = False
        self.dim = 256
        self._np: Any = None
        self._matrix: Any = None
        self._keys: list[dict[str, Any]] = []
        self.reload()

    def reload(self) -> bool:
        self.available = False
        self._matrix = None
        self._keys = []
        if not self.vectors_dir:
            return False
        npy_path = os.path.join(self.vectors_dir, "verses.npy")
        meta_path = os.path.join(self.vectors_dir, "verses_meta.json")
        if not (os.path.isfile(npy_path) and os.path.isfile(meta_path)):
            return False
        try:
            import numpy as np  # type: ignore

            self._np = np
            self._matrix = np.load(npy_path)
            with open(meta_path, encoding="utf-8") as f:
                meta = json.load(f)
            self._keys = meta.get("keys", [])
            self.dim = int(meta.get("dim", self._matrix.shape[1] if len(self._matrix.shape) == 2 else 256))
            self.available = len(self._keys) == int(self._matrix.shape[0]) and len(self._keys) > 0
            return self.available
        except Exception:
            self.available = False
            return False

    def search(self, query: str, translation: str | None = None, limit: int = 10) -> list[dict[str, Any]]:
        if not self.available or self._matrix is None or self._np is None:
            return []
        qvec = self._np.array(hash_embed(query, dim=self.dim), dtype=self._np.float32)
        scores = self._matrix @ qvec
        order = self._np.argsort(-scores)
        out: list[dict[str, Any]] = []
        for idx in order:
            k = self._keys[int(idx)]
            if translation and k.get("translation") != translation:
                continue
            sc = float(scores[int(idx)])
            if sc <= 0:
                continue
            item = dict(k)
            item["score"] = round(sc, 4)
            out.append(item)
            if len(out) >= limit:
                break
        return out


def build_vectors(db: BibleomeDB, out_dir: str, translation: str | None = None, dim: int = 256) -> dict[str, Any]:
    """Build optional verses.npy + verses_meta.json from the Bibleome DB."""
    try:
        import numpy as np  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Building vectors requires numpy. Install with: pip install 'bibleome[vectors]'") from exc

    os.makedirs(out_dir, exist_ok=True)
    if translation:
        rows = db.query_all(
            "SELECT translation, book_no, chapter, verse, text FROM verses WHERE translation=? ORDER BY book_no, chapter, verse",
            (translation,),
        )
    else:
        rows = db.query_all(
            "SELECT translation, book_no, chapter, verse, text FROM verses ORDER BY translation, book_no, chapter, verse"
        )
    if not rows:
        return {"count": 0, "dim": dim, "out_dir": out_dir}

    mat = np.zeros((len(rows), dim), dtype=np.float32)
    keys = []
    for i, r in enumerate(rows):
        mat[i] = hash_embed(r["text"], dim=dim)
        keys.append({
            "translation": r["translation"],
            "book_no": r["book_no"],
            "chapter": r["chapter"],
            "verse": r["verse"],
        })
    np.save(os.path.join(out_dir, "verses.npy"), mat)
    with open(os.path.join(out_dir, "verses_meta.json"), "w", encoding="utf-8") as f:
        json.dump({"dim": dim, "count": len(keys), "keys": keys}, f, ensure_ascii=False)
    return {"count": len(keys), "dim": dim, "out_dir": out_dir}
