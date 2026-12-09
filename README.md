# Bibleome

**Open-source multilingual computational Bible engine**: original Hebrew/Greek genomics (MorphHB + OpenGNT + Strong's + TSK cross-references), pluggable **Translation Packs** for any language (USFM / OSIS / TSV / JSON, including RTL), optional semantic vector search, and a vendor-neutral **OIA (Observation / Interpretation / Application) JSON Schema v1**.

- **Website**: [bibleome.org](https://bibleome.org)
- **Live instance**: [bibleome.com](https://bibleome.com)
- **Open Data Releases**: [github.com/bibleome/bibleome-data](https://github.com/bibleome/bibleome-data)
- **HuggingFace Parquet Dataset**: [huggingface.co/datasets/bibleome/bibleome-open-data](https://huggingface.co/datasets/bibleome/bibleome-open-data)
- **GitHub Organization**: [github.com/bibleome](https://github.com/bibleome)
- **Optional Lamellar OIA plate** (zero-hallucination local LLM study runner): [lamellar26/lamellar-pack-bibleome](https://github.com/lamellar26/lamellar-pack-bibleome)

## Quickstart (3 minutes, zero external DB)

```bash
pip install bibleome

# Option A: Bundled 5-chapter Public Domain starter seed (~1 MB)
bibleome init

# Option B: Full 66-book SQLite database (4 core texts, 445k words, 344k cross-refs, signals, metrics — ~29 MB gzip)
bibleome init --full

# Optional: Add 9 more Public Domain translations (KJV, ASV, YLT, Darby, BBE, Webster, CUS, CHIUNL, LXX)
bibleome pack download extra

# Optional: Import verified OIA Schema v1 study snapshots (rolling release)
bibleome oia import-jsonl https://github.com/bibleome/bibleome-data/releases/latest/download/bibleome-oia-zh.jsonl.gz

bibleome serve
```

Open `http://127.0.0.1:8080/` in your browser (or `http://127.0.0.1:8080/docs` for the OpenAPI explorer).

### Docker Compose

```bash
docker compose up --build
```

## Architecture

- **Dual database engine**: SQLite-first out of the box (`sqlite:///~/.bibleome/bibleome.db`) with seamless MySQL support (`pip install "bibleome[mysql]"` + `BIBLEOME_DB_URL=mysql://user:pass@host:3306/bibleome`).
- **Strictly language-neutral core**: No hardcoded bilingual assumptions. Add Japanese, Korean, Spanish, French, Arabic (RTL), Hebrew, Indonesian, or any other translation via standard Translation Packs.
- **Unified multi-language SPA (`web/`)**: Single frontend with community-contributed `locales/*.json` (`en`, `zh-HK`, `ja`, `ar`), automatic `dir="rtl"` switching, and graceful degradation when optional word alignments, OIA notes, or semantic vectors are not installed.
- **Copyright firewall (BYO-Bible)**: Only Public Domain / CC-BY seed data (WEB, CUV 1919, MorphHB, OpenGNT, Strong's, OpenBible TSK) is bundled. See [COPYRIGHT_AUDIT.md](COPYRIGHT_AUDIT.md) and [NOTICE](NOTICE).

## Translation Pack Protocol (BYO-Bible)

Import any USFM, OSIS XML, TSV, or JSON translation pack:

```text
my-spanish-pack/
├── manifest.json
└── rv1909.tsv        # or *.usfm / *.xml / *.json
```

Example `manifest.json`:

```json
{
  "code": "rv1909",
  "name": "Reina-Valera 1909",
  "lang": "es",
  "direction": "ltr",
  "format": "tsv",
  "license": "Public Domain",
  "book_names": { "Gen": "Génesis", "Rom": "Romanos" }
}
```

```bash
bibleome import-pack ./my-spanish-pack
```

## Optional Semantic Vector Search

Bibleome starts cleanly with lexical search and zero `.npy` files. To enable vector search:

```bash
pip install "bibleome[vectors]"
bibleome build-vectors --out ~/.bibleome/vectors
bibleome serve --vectors ~/.bibleome/vectors
```

## Open OIA JSON Schema v1 (Zero Vendor Lock-in)

Any LLM, scholar, or script can validate and import inductive OIA study notes:

```bash
bibleome validate-oia my_study.json
curl -X POST http://127.0.0.1:8080/api/oia/import \
  -H "Content-Type: application/json" \
  -d '{"passage_id": 17956, "lang": "en", "model": "my-model", "content": ...}'
```

Set `BIBLEOME_IMPORT_KEY` to protect the import endpoint with an `X-Import-Key` header.

For automated local-GPU zero-hallucination OIA generation with 5 deterministic verification gates, see the independent Lamellar plate [lamellar26/lamellar-pack-bibleome](https://github.com/lamellar26/lamellar-pack-bibleome).

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
