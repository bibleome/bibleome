"""End-to-end test suite for Bibleome open-source core."""

from __future__ import annotations

import json
import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from bibleome.app import create_app
from bibleome.db import BibleomeDB
from bibleome.oia import load_oia_schema, validate_oia_payload
from bibleome.packs import import_translation_pack
from bibleome.seed_builder import init_seed_db
from bibleome.vectors import build_vectors

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


class TestBibleomeCore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.db_url = f"sqlite:///{self.db_path}"
        self.db = BibleomeDB(self.db_url)
        self.seed_stats = init_seed_db(self.db)
        self.app = create_app(db_url=self.db_url)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_seed_and_health(self) -> None:
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(d["status"], "ok")
        self.assertEqual(d["db_backend"], "sqlite")
        self.assertGreater(d["counts"]["verses"], 300)
        self.assertGreater(d["counts"]["words"], 1500)
        self.assertFalse(d["capabilities"]["semantic_vectors"])

    def test_scripture_chapter_verse_lexicon_and_group(self) -> None:
        rc = self.client.get("/api/chapter/Rom/8?translation=web&lang=en")
        self.assertEqual(rc.status_code, 200)
        cd = rc.json()
        self.assertEqual(cd["book"]["osis"], "Rom")
        self.assertEqual(cd["translation"]["direction"], "ltr")
        self.assertGreater(len(cd["verses"]), 20)

        rv = self.client.get("/api/verse/Gen/1/1?translation=cut&lang=zh-HK")
        self.assertEqual(rv.status_code, 200)
        vd = rv.json()
        self.assertGreater(len(vd["words"]), 3)
        strong = vd["words"][0]["strong_no"]
        rl = self.client.get(f"/api/lexicon/{strong}?lang=en")
        self.assertEqual(rl.status_code, 200)
        self.assertEqual(rl.json()["strong_no"], strong)

        pid = cd["passages"][0]["passage_id"]
        rg = self.client.get(f"/api/group/{pid}?translation=web&lang=en")
        self.assertEqual(rg.status_code, 200)
        self.assertEqual(rg.json()["passage_id"], pid)

    def test_multilingual_translation_packs_usfm_osis_tsv_and_rtl(self) -> None:
        # 1. USFM pack (Spanish)
        es_dir = os.path.join(self.tmp.name, "pack_es")
        os.makedirs(es_dir)
        with open(os.path.join(es_dir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump({
                "code": "rv1909", "name": "Reina-Valera 1909", "lang": "es", "format": "usfm",
                "license": "Public Domain", "book_names": {"Gen": "Génesis"},
            }, f)
        with open(os.path.join(es_dir, "01GEN.usfm"), "w", encoding="utf-8") as f:
            f.write("\\id GEN\n\\c 1\n\\v 1 En el principio crió Dios los cielos y la tierra.\n")
        res_es = import_translation_pack(self.db, es_dir)
        self.assertEqual(res_es["verses_imported"], 1)
        self.assertEqual(res_es["direction"], "ltr")

        # 2. OSIS XML pack (Japanese)
        ja_dir = os.path.join(self.tmp.name, "pack_ja")
        os.makedirs(ja_dir)
        with open(os.path.join(ja_dir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump({
                "code": "ja_kougo", "name": "口語訳聖書", "lang": "ja", "format": "osis",
                "license": "Public Domain", "book_names": {"Gen": "創世記"},
            }, f)
        with open(os.path.join(ja_dir, "gen.xml"), "w", encoding="utf-8") as f:
            f.write('<osis><verse osisID="Gen.1.1">はじめに神は天と地とを創造された。</verse></osis>')
        res_ja = import_translation_pack(self.db, ja_dir)
        self.assertEqual(res_ja["verses_imported"], 1)

        # 3. TSV pack (Arabic RTL)
        ar_dir = os.path.join(self.tmp.name, "pack_ar")
        os.makedirs(ar_dir)
        with open(os.path.join(ar_dir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump({
                "code": "ar_svd", "name": "فان دايك", "lang": "ar", "format": "tsv",
                "license": "Public Domain", "book_names": {"Gen": "التكوين"},
            }, f)
        with open(os.path.join(ar_dir, "verses.tsv"), "w", encoding="utf-8") as f:
            f.write("Gen\t1\t1\tفي البدء خلق الله السماوات والأرض.\n")
        res_ar = import_translation_pack(self.db, ar_dir)
        self.assertEqual(res_ar["verses_imported"], 1)
        self.assertEqual(res_ar["direction"], "rtl")

        # Verify third-language + RTL queries return 0 errors
        for tr, lang, expected_dir, expected_book in [
            ("rv1909", "es", "ltr", "Génesis"),
            ("ja_kougo", "ja", "ltr", "創世記"),
            ("ar_svd", "ar", "rtl", "التكوين"),
        ]:
            rc = self.client.get(f"/api/chapter/Gen/1?translation={tr}&lang={lang}")
            self.assertEqual(rc.status_code, 200)
            self.assertEqual(rc.json()["translation"]["direction"], expected_dir)
            self.assertEqual(rc.json()["book"]["name"], expected_book)
            rv = self.client.get(f"/api/verse/Gen/1/1?translation={tr}&lang={lang}")
            self.assertEqual(rv.status_code, 200)
            self.assertFalse(rv.json()["degraded"]["has_alignments"])

    def test_oia_schema_validates_real_zh_and_en_samples_and_import_endpoint(self) -> None:
        schema = load_oia_schema()
        self.assertEqual(schema["$id"], "https://bibleome.org/schemas/oia-v1.schema.json")

        for fname, lang, pid in [
            ("oia_sample_zh.json", "zh-HK", 18255),
            ("oia_sample_en.json", "en", 17956),
        ]:
            with open(os.path.join(FIXTURES_DIR, fname), encoding="utf-8") as f:
                sample = json.load(f)
            ok, errs = validate_oia_payload(sample)
            self.assertTrue(ok, f"{fname} failed validation: {errs}")
            r = self.client.post("/api/oia/import", json={
                "passage_id": pid, "lang": lang, "model": "test-model", "content": sample,
            })
            self.assertEqual(r.status_code, 200, r.text)
            rg = self.client.get(f"/api/oia/{pid}?lang={lang}")
            self.assertEqual(rg.status_code, 200)
            self.assertEqual(rg.json()["content"]["meta"]["title"], sample["meta"]["title"])

        # Reject invalid payload
        bad = self.client.post("/api/oia/import", json={"passage_id": 1, "lang": "en", "content": {"meta": {}}})
        self.assertEqual(bad.status_code, 422)

        # Reject stray foreign-script token leak (Devanagari / Hangul) inside zh-HK OIA
        with open(os.path.join(FIXTURES_DIR, "oia_sample_zh.json"), encoding="utf-8") as f:
            leaked = json.load(f)
        leaked["meta"]["principle"] = leaked["meta"]["principle"] + " दैट 라"
        bad_script = self.client.post(
            "/api/oia/import",
            json={"passage_id": pid, "lang": "zh-HK", "model": "test", "content": leaked},
        )
        self.assertEqual(bad_script.status_code, 422)
        self.assertTrue(any("foreign-script" in e for e in bad_script.json()["detail"]["errors"]))

        # Reject non-string layer_notes fields (e.g. list emitted by LLM)
        with open(os.path.join(FIXTURES_DIR, "oia_sample_en.json"), encoding="utf-8") as f:
            bad_ln = json.load(f)
        bad_ln["layer_notes"] = {"cues": ["not", "a", "string"]}
        r_ln = self.client.post("/api/oia/import", json={"passage_id": 17956, "lang": "en", "content": bad_ln})
        self.assertEqual(r_ln.status_code, 422)
        self.assertTrue(any("layer_notes.cues" in e for e in r_ln.json()["detail"]["errors"]))

        # Multi-version OIA preservation & switching via ?oia_id=
        with open(os.path.join(FIXTURES_DIR, "oia_sample_en.json"), encoding="utf-8") as f:
            v2_sample = json.load(f)
        v2_sample["meta"]["title"] = "Updated Gateway Study Title"
        r2 = self.client.post("/api/oia/import", json={
            "passage_id": 17956, "lang": "en", "model": "gateway-v2", "content": v2_sample,
        })
        self.assertEqual(r2.status_code, 200)
        rg_latest = self.client.get("/api/oia/17956?lang=en").json()
        self.assertEqual(rg_latest["content"]["meta"]["title"], "Updated Gateway Study Title")
        self.assertEqual(len(rg_latest["versions"]), 2)
        old_id = rg_latest["versions"][-1]["oia_id"]
        rg_old = self.client.get(f"/api/oia/17956?lang=en&oia_id={old_id}").json()
        self.assertNotEqual(rg_old["content"]["meta"]["title"], "Updated Gateway Study Title")

        # Brand SVG assets served cleanly
        for asset in ("logo-dark.svg", "logo-light.svg", "favicon-dark.svg", "favicon-light.svg"):
            ra = self.client.get(f"/static/brand/{asset}")
            self.assertEqual(ra.status_code, 200)
            self.assertIn("<svg", ra.text)

    def test_optional_vectors_degrade_and_activate(self) -> None:
        # Without vectors -> lexical search works
        r1 = self.client.get("/api/search?q=beginning&translation=web")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["mode_used"], "lexical")
        self.assertGreater(len(r1.json()["results"]), 0)

        # Build vectors -> semantic search activates cleanly
        vec_dir = os.path.join(self.tmp.name, "vecs")
        stats = build_vectors(self.db, vec_dir, translation="web", dim=128)
        self.assertGreater(stats["count"], 50)
        app2 = create_app(db_url=self.db_url, vectors_dir=vec_dir)
        c2 = TestClient(app2)
        self.assertTrue(c2.get("/api/health").json()["capabilities"]["semantic_vectors"])
        r2 = c2.get("/api/search?q=beginning+God+created&translation=web&mode=semantic")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["mode_used"], "semantic")
        self.assertGreater(len(r2.json()["results"]), 0)

    def test_spa_and_locales_served(self) -> None:
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.head("/").status_code, 200)
        en_keys = set(self.client.get("/static/locales/en.json").json().keys())
        for loc in ("en", "zh-HK", "ja", "ar"):
            r = self.client.get(f"/static/locales/{loc}.json")
            self.assertEqual(r.status_code, 200)
            data = r.json()
            self.assertEqual(set(data.keys()), en_keys, f"Locale key mismatch in {loc}")
            self.assertIn("legend_loss_title", data)
            if loc == "ar":
                self.assertEqual(data["direction"], "rtl")

    def test_passage_signals_and_lexicon_explorer(self) -> None:
        # Romans 8 should expose computed deterministic passage signals + verse metrics
        ch = self.client.get("/api/chapter/45/8?trans=cut&lang=zh-HK")
        self.assertEqual(ch.status_code, 200)
        body = ch.json()
        self.assertGreater(len(body["passages"]), 0)
        first_p = body["passages"][0]
        self.assertIn("signals", first_p)
        self.assertGreater(len(first_p["signals"]), 0)

        # Signal drill-down endpoint
        sig = self.client.get(f"/api/passage/{first_p['passage_id']}/signals?trans=cut&lang=zh-HK")
        self.assertEqual(sig.status_code, 200)
        sdata = sig.json()
        self.assertIn("xrefs", sdata)
        self.assertIn("loss_verses", sdata)
        self.assertIn("repeats", sdata)

        # Original terms explorer endpoint + book distribution
        lx = self.client.get("/api/lexicon?testament=NT&limit=10")
        self.assertEqual(lx.status_code, 200)
        items = lx.json()["items"]
        self.assertGreater(len(items), 0)
        top_strong = items[0]["strong_no"]
        det = self.client.get(f"/api/lexicon/{top_strong}?lang=en")
        self.assertEqual(det.status_code, 200)
        self.assertGreater(len(det.json()["book_distribution"]), 0)

        # Search endpoint returns lexicon_hits alongside verses
        sr = self.client.get("/api/search?q=God&translation=web")
        self.assertEqual(sr.status_code, 200)
        self.assertIn("lexicon_hits", sr.json())

    def test_v030_open_data_client_full_pack_and_oia_jsonl(self) -> None:
        import gzip
        import hashlib
        from bibleome.data_client import download_and_import_pack, import_oia_jsonl, init_full_db

        # 1. Prepare a miniature core_full.sqlite.gz + extra.pack.gz + manifest.json locally
        core_gz = os.path.join(self.tmp.name, "core.sqlite.gz")
        with open(self.db_path, "rb") as fin, gzip.open(core_gz, "wb") as fout:
            fout.write(fin.read())
        with open(core_gz, "rb") as f:
            core_sha = hashlib.sha256(f.read()).hexdigest()

        extra_gz = os.path.join(self.tmp.name, "extra.pack.gz")
        with gzip.open(extra_gz, "wt", encoding="utf-8") as fout:
            fout.write(json.dumps({
                "format": "bibleome-pack-bundle-v1",
                "license": "Public Domain",
                "translations": [
                    {"code": "kjv", "name": "King James Version", "lang": "en", "direction": "ltr", "license": "Public Domain", "source": "PD", "is_original": False}
                ],
            }) + "\n")
            fout.write(json.dumps(["kjv", 1, 1, 1, "In the beginning God created the heaven and the earth."]) + "\n")
        with open(extra_gz, "rb") as f:
            extra_sha = hashlib.sha256(f.read()).hexdigest()

        mf_path = os.path.join(self.tmp.name, "manifest.json")
        with open(mf_path, "w", encoding="utf-8") as f:
            json.dump({
                "release_tag": "data-test",
                "assets": {
                    "core_full": {"url": core_gz, "sha256": core_sha},
                    "translations_extra": {"url": extra_gz, "sha256": extra_sha},
                },
            }, f)

        # 2. init_full_db verifies SHA256 and extracts cleanly
        target_db = BibleomeDB(os.path.join(self.tmp.name, "restored.db"))
        r_full = init_full_db(target_db, manifest_url=mf_path)
        self.assertTrue(r_full["sha256_verified"])
        self.assertGreater(r_full["verses"], 300)

        # 3. Checksum mismatch must raise ValueError
        bad_mf = os.path.join(self.tmp.name, "bad_manifest.json")
        with open(bad_mf, "w", encoding="utf-8") as f:
            json.dump({"assets": {"core_full": {"url": core_gz, "sha256": "0" * 64}}}, f)
        with self.assertRaises(ValueError):
            init_full_db(BibleomeDB(os.path.join(self.tmp.name, "bad.db")), manifest_url=bad_mf)

        # 4. download_and_import_pack imports extra PD translation
        r_pack = download_and_import_pack(target_db, "extra", manifest_url=mf_path)
        self.assertEqual(r_pack["translations_imported"], ["kjv"])
        self.assertEqual(r_pack["verses_imported"], 1)

        # 5. import_oia_jsonl validates, skips stray-script leaks, and is idempotent
        with open(os.path.join(FIXTURES_DIR, "oia_sample_zh.json"), encoding="utf-8") as f:
            good_oia = json.load(f)
        bad_oia = json.loads(json.dumps(good_oia))
        bad_oia["meta"]["principle"] += " दैट"
        oia_gz = os.path.join(self.tmp.name, "oia.jsonl.gz")
        with gzip.open(oia_gz, "wt", encoding="utf-8") as fout:
            fout.write(json.dumps({"passage_id": 18255, "lang": "zh-HK", "schema_ver": "v1", "model": "test", "content": good_oia}, ensure_ascii=False) + "\n")
            fout.write(json.dumps({"passage_id": 18256, "lang": "zh-HK", "schema_ver": "v1", "model": "test", "content": bad_oia}, ensure_ascii=False) + "\n")

        r_oia1 = import_oia_jsonl(target_db, oia_gz)
        self.assertEqual(r_oia1["inserted"], 1)
        self.assertEqual(r_oia1["skipped"], 1)
        r_oia2 = import_oia_jsonl(target_db, oia_gz)
        self.assertEqual(r_oia2["inserted"], 0)
        self.assertEqual(r_oia2["updated"], 1)

    def test_v040_oia_insight_hashtags_and_explorer(self) -> None:
        with open(os.path.join(FIXTURES_DIR, "oia_sample_zh.json"), encoding="utf-8") as f:
            payload = json.load(f)

        payload["insight"] = {
            "body": "耶穌以無條件的愛作核心標記，使信徒的身份建立在彼此相愛之中。",
            "support": [{"b": 43, "c": 3, "v": 16}],
        }
        payload["hashtags"] = [
            {
                "slug": "love-and-grace",
                "label": "愛與恩典",
                "category": "spiritual-tension",
                "source": "insight",
                "why": "直接對應核心救贖應許。",
                "is_canonical": True,
            },
            {
                "slug": "identity-in-christ",
                "label": "基督裡的身份",
                "category": "relational",
                "source": "application",
                "why": "塑造門徒群體的自我認知。",
                "is_canonical": True,
            },
        ]

        # Validate both lightweight validator and full JSON Schema v1
        ok, errs = validate_oia_payload(payload, lang="zh-HK")
        self.assertTrue(ok, errs)
        try:
            import jsonschema
            jsonschema.validate(instance=payload, schema=load_oia_schema())
        except ImportError:
            pass

        # Reject malformed insight / hashtags
        bad_ins = json.loads(json.dumps(payload))
        bad_ins["insight"]["support"] = [{"b": 99, "c": 1, "v": 1}]
        ok_bad, errs_bad = validate_oia_payload(bad_ins, lang="zh-HK")
        self.assertFalse(ok_bad)
        self.assertTrue(any("insight.support" in e for e in errs_bad))

        bad_ht = json.loads(json.dumps(payload))
        bad_ht["hashtags"] = [{"slug": "", "label": "空標籤"}]
        ok_ht, errs_ht = validate_oia_payload(bad_ht, lang="zh-HK")
        self.assertFalse(ok_ht)
        self.assertTrue(any("hashtags[0].slug" in e for e in errs_ht))

        # Import and query /api/oia/hashtags summary + drill-down
        r_imp = self.client.post(
            "/api/oia/import",
            json={"passage_id": 18255, "lang": "zh-HK", "model": "test-v10", "schema_ver": "v1", "content": payload},
        )
        self.assertEqual(r_imp.status_code, 200, r_imp.text)

        r_tags = self.client.get("/api/oia/hashtags", params={"lang": "zh-HK"})
        self.assertEqual(r_tags.status_code, 200)
        body = r_tags.json()
        slugs = [t["slug"] for t in body["tags"]]
        self.assertIn("love-and-grace", slugs)
        self.assertIn("identity-in-christ", slugs)

        r_slug = self.client.get("/api/oia/hashtags", params={"lang": "zh-HK", "slug": "love-and-grace"})
        self.assertEqual(r_slug.status_code, 200)
        sbody = r_slug.json()
        self.assertEqual(sbody["count"], 1)
        self.assertEqual(sbody["passages"][0]["passage_id"], 18255)


if __name__ == "__main__":
    unittest.main()
