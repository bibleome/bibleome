# Copyright & Data Boundary Audit

This document records the licensing firewall enforced for the open-source **Bibleome** core repository and PyPI package.

## 1. Included Open-Source / Public Domain Seed Data

| Dataset / Table | Source | License | Bundled in Seed? |
| :--- | :--- | :--- | :---: |
| `books`, `book_names` | Canonical 66-book metadata & OSIS IDs | Public Domain (factual) | Yes |
| `verses` (`web`) | World English Bible | Public Domain | Yes (5 flagship chapters) |
| `verses` (`cut`) | Chinese Union Version (1919) | Public Domain | Yes (5 flagship chapters) |
| `verses` (`wlc`, `sblgnt`) | MorphHB / OpenGNT | CC-BY 4.0 / CC-BY-SA 4.0 | Yes (5 flagship chapters) |
| `words` | OpenScriptures MorphHB + OpenGNT | CC-BY 4.0 / CC-BY-SA 4.0 | Yes (2,138 tokens) |
| `lexicon` | Strong's Hebrew & Greek | Public Domain / CC-BY-SA | Yes (556 entries) |
| `cross_refs` | OpenBible.info TSK | CC-BY 4.0 | Yes (597 edges) |
| `passages`, `verse_metrics` | Algorithmic pericope & statistical metrics | Apache-2.0 (Bibleome) | Yes (44 passages) |

## 2. Strictly Excluded Data & Boundary Policy

The following categories of data are **never** bundled in the open-source repository or PyPI package:

- **Commercial / copyrighted Bible translations** — users bring their own legally obtained USFM/OSIS/TSV/JSON files via `bibleome import-pack` (BYO-Bible).
- **Operational telemetry, access logs, and internal job queues** — excluded from both schema and seed data.
- **Private deployment commentary or proprietary generated articles** — only the vendor-neutral schema `schemas/oia-v1.schema.json` and 2 minimal unit-test fixtures are included.
- **Credentials, API keys, private network addresses, hostnames, and deployment-specific secrets** — verified clean before every release.
