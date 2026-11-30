"""Language-neutral relational schema for Bibleome (SQLite + MySQL compatible)."""

from __future__ import annotations

from .db import BibleomeDB

SQLITE_DDL = [
    """CREATE TABLE IF NOT EXISTS translations (
        code TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        lang TEXT NOT NULL,
        direction TEXT NOT NULL DEFAULT 'ltr',
        license TEXT NOT NULL DEFAULT 'Public Domain',
        source TEXT NOT NULL DEFAULT '',
        is_original INTEGER NOT NULL DEFAULT 0,
        metadata_json TEXT NOT NULL DEFAULT '{}'
    )""",
    """CREATE TABLE IF NOT EXISTS books (
        book_no INTEGER PRIMARY KEY,
        osis TEXT NOT NULL UNIQUE,
        testament TEXT NOT NULL,
        genre TEXT NOT NULL DEFAULT ''
    )""",
    """CREATE TABLE IF NOT EXISTS book_names (
        book_no INTEGER NOT NULL,
        lang TEXT NOT NULL,
        name TEXT NOT NULL,
        short_name TEXT NOT NULL DEFAULT '',
        PRIMARY KEY (book_no, lang)
    )""",
    """CREATE TABLE IF NOT EXISTS verses (
        translation TEXT NOT NULL,
        book_no INTEGER NOT NULL,
        chapter INTEGER NOT NULL,
        verse INTEGER NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY (translation, book_no, chapter, verse)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_verses_bcv ON verses(book_no, chapter, verse)",
    """CREATE TABLE IF NOT EXISTS words (
        word_id INTEGER PRIMARY KEY,
        source TEXT NOT NULL,
        book_no INTEGER NOT NULL,
        chapter INTEGER NOT NULL,
        verse INTEGER NOT NULL,
        position INTEGER NOT NULL,
        surface TEXT NOT NULL,
        lemma TEXT NOT NULL DEFAULT '',
        strong_no TEXT NOT NULL DEFAULT '',
        morph TEXT NOT NULL DEFAULT '',
        translit TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS idx_words_bcv ON words(book_no, chapter, verse, position)",
    "CREATE INDEX IF NOT EXISTS idx_words_strong ON words(strong_no)",
    """CREATE TABLE IF NOT EXISTS lexicon (
        strong_no TEXT PRIMARY KEY,
        original TEXT NOT NULL DEFAULT '',
        translit TEXT NOT NULL DEFAULT '',
        definition TEXT NOT NULL DEFAULT ''
    )""",
    """CREATE TABLE IF NOT EXISTS cross_refs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        from_book INTEGER NOT NULL,
        from_ch INTEGER NOT NULL,
        from_v INTEGER NOT NULL,
        to_book INTEGER NOT NULL,
        to_ch INTEGER NOT NULL,
        to_v INTEGER NOT NULL,
        to_v_end INTEGER NOT NULL DEFAULT 0,
        votes INTEGER NOT NULL DEFAULT 1
    )""",
    "CREATE INDEX IF NOT EXISTS idx_xref_from ON cross_refs(from_book, from_ch, from_v)",
    """CREATE TABLE IF NOT EXISTS passages (
        passage_id INTEGER PRIMARY KEY,
        book_no INTEGER NOT NULL,
        chapter INTEGER NOT NULL,
        v_start INTEGER NOT NULL,
        v_end INTEGER NOT NULL,
        n_verses INTEGER NOT NULL DEFAULT 1,
        method TEXT NOT NULL DEFAULT 'curated',
        title_json TEXT NOT NULL DEFAULT '{}',
        cut_score REAL DEFAULT 0.0,
        turning_verse INTEGER DEFAULT 0,
        cut_cue TEXT DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS idx_passages_bc ON passages(book_no, chapter, v_start)",
    """CREATE TABLE IF NOT EXISTS verse_metrics (
        book_no INTEGER NOT NULL,
        chapter INTEGER NOT NULL,
        verse INTEGER NOT NULL,
        loss REAL DEFAULT 0.0,
        loss_pct REAL DEFAULT 0.0,
        ctx_gap REAL DEFAULT 0.0,
        ctx_gap_pct REAL DEFAULT 0.0,
        xt_var REAL DEFAULT 0.0,
        xt_var_pct REAL DEFAULT 0.0,
        PRIMARY KEY (book_no, chapter, verse)
    )""",
    # Language-neutral replacements for zh_gloss / alignments / same_zh
    """CREATE TABLE IF NOT EXISTS term_glosses (
        strong_no TEXT NOT NULL,
        lang TEXT NOT NULL,
        book_no INTEGER NOT NULL DEFAULT 0,
        gloss TEXT NOT NULL,
        freq INTEGER NOT NULL DEFAULT 1,
        rank_no INTEGER NOT NULL DEFAULT 1,
        PRIMARY KEY (strong_no, lang, book_no, gloss)
    )""",
    """CREATE TABLE IF NOT EXISTS word_alignments (
        translation TEXT NOT NULL,
        word_id INTEGER NOT NULL,
        book_no INTEGER NOT NULL,
        chapter INTEGER NOT NULL,
        verse INTEGER NOT NULL,
        strong_no TEXT NOT NULL DEFAULT '',
        span_text TEXT NOT NULL,
        span_start INTEGER NOT NULL DEFAULT 0,
        span_end INTEGER NOT NULL DEFAULT 0,
        src TEXT NOT NULL DEFAULT 'stat',
        PRIMARY KEY (translation, word_id)
    )""",
    """CREATE TABLE IF NOT EXISTS term_collisions (
        translation TEXT NOT NULL,
        book_no INTEGER NOT NULL,
        chapter INTEGER NOT NULL,
        verse INTEGER NOT NULL,
        rendered_term TEXT NOT NULL,
        strongs TEXT NOT NULL,
        conf REAL NOT NULL DEFAULT 0.0,
        PRIMARY KEY (translation, book_no, chapter, verse, rendered_term)
    )""",
    """CREATE TABLE IF NOT EXISTS passage_oia (
        oia_id INTEGER PRIMARY KEY AUTOINCREMENT,
        passage_id INTEGER NOT NULL,
        lang TEXT NOT NULL,
        schema_ver TEXT NOT NULL DEFAULT 'v1',
        model TEXT NOT NULL DEFAULT 'external',
        content_json TEXT NOT NULL,
        citations_ok INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )""",
    "CREATE INDEX IF NOT EXISTS idx_oia_pid_lang ON passage_oia(passage_id, lang)",
]

MYSQL_DDL = [
    """CREATE TABLE IF NOT EXISTS translations (
        code VARCHAR(32) PRIMARY KEY,
        name VARCHAR(128) NOT NULL,
        lang VARCHAR(16) NOT NULL,
        direction VARCHAR(8) NOT NULL DEFAULT 'ltr',
        license VARCHAR(128) NOT NULL DEFAULT 'Public Domain',
        source VARCHAR(255) NOT NULL DEFAULT '',
        is_original TINYINT NOT NULL DEFAULT 0,
        metadata_json TEXT NOT NULL
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS books (
        book_no INT PRIMARY KEY,
        osis VARCHAR(16) NOT NULL UNIQUE,
        testament VARCHAR(8) NOT NULL,
        genre VARCHAR(64) NOT NULL DEFAULT ''
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS book_names (
        book_no INT NOT NULL,
        lang VARCHAR(16) NOT NULL,
        name VARCHAR(128) NOT NULL,
        short_name VARCHAR(32) NOT NULL DEFAULT '',
        PRIMARY KEY (book_no, lang)
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS verses (
        translation VARCHAR(32) NOT NULL,
        book_no INT NOT NULL,
        chapter INT NOT NULL,
        verse INT NOT NULL,
        text MEDIUMTEXT NOT NULL,
        PRIMARY KEY (translation, book_no, chapter, verse),
        INDEX idx_verses_bcv (book_no, chapter, verse)
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS words (
        word_id INT PRIMARY KEY,
        source VARCHAR(32) NOT NULL,
        book_no INT NOT NULL,
        chapter INT NOT NULL,
        verse INT NOT NULL,
        position INT NOT NULL,
        surface VARCHAR(128) NOT NULL,
        lemma VARCHAR(128) NOT NULL DEFAULT '',
        strong_no VARCHAR(24) NOT NULL DEFAULT '',
        morph VARCHAR(64) NOT NULL DEFAULT '',
        translit VARCHAR(128) NOT NULL DEFAULT '',
        INDEX idx_words_bcv (book_no, chapter, verse, position),
        INDEX idx_words_strong (strong_no)
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS lexicon (
        strong_no VARCHAR(24) PRIMARY KEY,
        original VARCHAR(128) NOT NULL DEFAULT '',
        translit VARCHAR(128) NOT NULL DEFAULT '',
        definition TEXT NOT NULL
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS cross_refs (
        id INT AUTO_INCREMENT PRIMARY KEY,
        from_book INT NOT NULL,
        from_ch INT NOT NULL,
        from_v INT NOT NULL,
        to_book INT NOT NULL,
        to_ch INT NOT NULL,
        to_v INT NOT NULL,
        to_v_end INT NOT NULL DEFAULT 0,
        votes INT NOT NULL DEFAULT 1,
        INDEX idx_xref_from (from_book, from_ch, from_v)
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS passages (
        passage_id INT PRIMARY KEY,
        book_no INT NOT NULL,
        chapter INT NOT NULL,
        v_start INT NOT NULL,
        v_end INT NOT NULL,
        n_verses INT NOT NULL DEFAULT 1,
        method VARCHAR(32) NOT NULL DEFAULT 'curated',
        title_json TEXT NOT NULL,
        cut_score DOUBLE DEFAULT 0.0,
        turning_verse INT DEFAULT 0,
        cut_cue VARCHAR(64) DEFAULT '',
        INDEX idx_passages_bc (book_no, chapter, v_start)
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS verse_metrics (
        book_no INT NOT NULL,
        chapter INT NOT NULL,
        verse INT NOT NULL,
        loss DOUBLE DEFAULT 0.0,
        loss_pct DOUBLE DEFAULT 0.0,
        ctx_gap DOUBLE DEFAULT 0.0,
        ctx_gap_pct DOUBLE DEFAULT 0.0,
        xt_var DOUBLE DEFAULT 0.0,
        xt_var_pct DOUBLE DEFAULT 0.0,
        PRIMARY KEY (book_no, chapter, verse)
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS term_glosses (
        strong_no VARCHAR(24) NOT NULL,
        lang VARCHAR(16) NOT NULL,
        book_no INT NOT NULL DEFAULT 0,
        gloss VARCHAR(128) NOT NULL,
        freq INT NOT NULL DEFAULT 1,
        rank_no INT NOT NULL DEFAULT 1,
        PRIMARY KEY (strong_no, lang, book_no, gloss)
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS word_alignments (
        translation VARCHAR(32) NOT NULL,
        word_id INT NOT NULL,
        book_no INT NOT NULL,
        chapter INT NOT NULL,
        verse INT NOT NULL,
        strong_no VARCHAR(24) NOT NULL DEFAULT '',
        span_text VARCHAR(128) NOT NULL,
        span_start INT NOT NULL DEFAULT 0,
        span_end INT NOT NULL DEFAULT 0,
        src VARCHAR(32) NOT NULL DEFAULT 'stat',
        PRIMARY KEY (translation, word_id)
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS term_collisions (
        translation VARCHAR(32) NOT NULL,
        book_no INT NOT NULL,
        chapter INT NOT NULL,
        verse INT NOT NULL,
        rendered_term VARCHAR(128) NOT NULL,
        strongs VARCHAR(255) NOT NULL,
        conf DOUBLE NOT NULL DEFAULT 0.0,
        PRIMARY KEY (translation, book_no, chapter, verse, rendered_term)
    ) CHARACTER SET utf8mb4""",
    """CREATE TABLE IF NOT EXISTS passage_oia (
        oia_id INT AUTO_INCREMENT PRIMARY KEY,
        passage_id INT NOT NULL,
        lang VARCHAR(16) NOT NULL,
        schema_ver VARCHAR(16) NOT NULL DEFAULT 'v1',
        model VARCHAR(64) NOT NULL DEFAULT 'external',
        content_json MEDIUMTEXT NOT NULL,
        citations_ok TINYINT NOT NULL DEFAULT 1,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_oia_pid_lang (passage_id, lang)
    ) CHARACTER SET utf8mb4""",
]


def ensure_schema(db: BibleomeDB) -> None:
    stmts = SQLITE_DDL if db.backend == "sqlite" else MYSQL_DDL
    with db.session() as conn:
        cur = conn.cursor()
        for stmt in stmts:
            cur.execute(stmt)
