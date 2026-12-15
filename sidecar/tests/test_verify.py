"""Answer verification: v1 and v2 targets, diacritics folded.

`/v1/verify` used to return 503 for a v1 document when addressed by
`document_id` (the v1 table has no `locator_json`), and it compared raw
characters, so an unmacronised quote (`Arma virumque cano`) did not verify
against a macronised edition (`canō`). Both are regressions reported in
review/D8-DOGFOOD-ROUND2.md.
"""
import json
import os
import shutil
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _tmp import mkdtemp  # noqa: E402

from fastapi.testclient import TestClient

from app import config, main, schema, search

DOC_V2 = "urn:cts:latinLit:phi0690.phi003.perseus-lat1"
LOCATOR_V2 = {"scheme": "cts",
              "urn": DOC_V2 + ":1.1",
              "work": DOC_V2,
              "book": "1", "line_start": 1, "line_end": 1,
              "revision": "r1"}


def _v1_db(path):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE chunks (id INTEGER PRIMARY KEY, source TEXT, book TEXT,"
                " lang TEXT, page INTEGER, text TEXT, visibility TEXT)")
    con.execute("CREATE VIRTUAL TABLE chunks_fts USING fts5(text, tokenize='unicode61')")
    rows = [
        (1, "library", "b.pdf", "latin", 10,
         "Arma virumque cano, Troiae qui primus ab oris", "tutor"),
        (2, "library", "b.pdf", "latin", 11, "Musa, mihi causas memora", "tutor"),
        (3, "library", "b.pdf", "latin", 12,
         "Arma virumque canō, Troiae quī prīmus ab ōrīs", "tutor"),
        (4, "library", "b.pdf", "greek", 13,
         "μῆνιν ἄειδε θεὰ Πηληϊάδεω Ἀχιλῆος", "tutor"),
    ]
    con.executemany("INSERT INTO chunks VALUES (?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()


def _v2_db(path):
    schema.ensure_v2(path)
    con = sqlite3.connect(path)
    con.execute("INSERT INTO sources(source_id, adapter, license)"
                " VALUES('perseus','tei','CC BY-SA')")
    con.execute("INSERT INTO documents(document_id, source_id, title, kind,"
                " canonical_url) VALUES(?,?,?,?,?)",
                (DOC_V2, "perseus", "Aeneid", "edition", "https://example.invalid"))
    con.execute(
        "INSERT INTO chunks(document_id, ordinal, section, text, lang, stream,"
        " visibility, locator_json, citation_label) VALUES(?,?,?,?,?,?,?,?,?)",
        (DOC_V2, 1, "1.1", "Arma virumque canō, Troiae quī prīmus ab ōrīs",
         "latin", "text", "tutor", json.dumps(LOCATOR_V2, ensure_ascii=False),
         "Aeneid 1.1"))
    con.commit()
    con.close()


class _Base(unittest.TestCase):
    make = None

    def setUp(self):
        self.tmp = mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = os.path.join(self.tmp, "search.db")
        self.make(self.db)
        self.old = (config.DB, config.SCHEMA, config.BGE)
        config.DB, config.SCHEMA, config.BGE = self.db, "auto", False
        self.addCleanup(self._restore)

    def _restore(self):
        config.DB, config.SCHEMA, config.BGE = self.old


class TestVerifyV1(_Base):
    make = staticmethod(_v1_db)

    def test_unmacronised_quote_matches_a_macronised_page(self):
        out = search.verify(book="b.pdf", page=12, quote="Arma virumque cano")
        self.assertTrue(out["verified"], out)
        self.assertEqual(out["method"], "text")

    def test_macronised_quote_matches_an_unmacronised_page(self):
        out = search.verify(book="b.pdf", page=10, quote="Arma virumque canō")
        self.assertTrue(out["verified"], out)

    def test_greek_breathings_fold(self):
        out = search.verify(book="b.pdf", page=13, quote="μηνιν αειδε θεα")
        self.assertTrue(out["verified"], out)

    def test_document_id_on_a_v1_index_checks_that_page(self):
        """Was a 503: "no such column: locator_json" from the v2 query."""
        out = search.verify(document_id="library:b.pdf", page=10,
                            quote="Arma virumque cano")
        self.assertTrue(out["verified"], out)
        self.assertEqual(out["document_id"], "library:b.pdf")
        self.assertEqual(out["book"], "b.pdf")
        self.assertEqual(out["source"], "library")
        self.assertEqual(out["page"], 10)

    def test_document_id_without_page_checks_the_whole_book(self):
        out = search.verify(document_id="library:b.pdf", quote="Musa, mihi causas memora")
        self.assertTrue(out["verified"], out)
        self.assertIsNone(out["page"])
        self.assertGreaterEqual(out["chunks"], 4)

    def test_document_id_wrong_quote_reports_why(self):
        out = search.verify(document_id="library:b.pdf", page=10, quote="nonsense here")
        self.assertFalse(out["verified"])
        self.assertIn("not found", out["reason"])

    def test_document_id_unknown_book_reports_why(self):
        out = search.verify(document_id="library:absent.pdf", page=1, quote="x")
        self.assertFalse(out["verified"])
        self.assertIn("no text", out["reason"])
        whole = search.verify(document_id="library:absent.pdf", quote="x")
        self.assertFalse(whole["verified"])
        self.assertIn("no text", whole["reason"])

    def test_endpoint_document_id_on_v1_is_not_503(self):
        r = TestClient(main.app).get("/v1/verify", params={
            "document_id": "library:b.pdf", "page": 10,
            "quote": "Arma virumque cano"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue(body["verified"], body)
        self.assertEqual(body["document_id"], "library:b.pdf")

    def test_endpoint_unmacronised_quote_on_macronised_page(self):
        r = TestClient(main.app).get("/v1/verify", params={
            "book": "b.pdf", "page": 12, "quote": "Arma virumque cano"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["verified"])


class TestVerifyV2(_Base):
    make = staticmethod(_v2_db)

    def test_v2_document_id_still_uses_the_v2_path(self):
        out = search.verify(document_id=DOC_V2, quote="Arma virumque cano")
        self.assertTrue(out["verified"], out)
        self.assertEqual(out["scheme"], "cts")
        self.assertEqual(out["revision"], "r1")
        self.assertEqual(out["locator"], "Aeneid 1.1")

    def test_v2_macronised_quote_also_matches(self):
        out = search.verify(document_id=DOC_V2,
                            quote="Arma virumque canō, Troiae quī prīmus ab ōrīs")
        self.assertTrue(out["verified"], out)

    def test_v2_wrong_quote_and_revision_mismatch(self):
        bad = search.verify(document_id=DOC_V2, quote="nonsense here")
        self.assertFalse(bad["verified"])
        wrong = search.verify(document_id=DOC_V2, quote="Arma virumque cano",
                              revision="r2")
        self.assertFalse(wrong["verified"])
        self.assertIn("revision mismatch", wrong["reason"])


if __name__ == "__main__":
    unittest.main()
