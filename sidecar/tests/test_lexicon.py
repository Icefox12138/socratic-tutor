"""Lexicon lookup (schema v2.1): exact headword / section, never vector."""
import json
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _tmp import TemporaryDirectory  # noqa: E402
from app import citation_policy, config, lexicon, schema  # noqa: E402


def _fixture(path):
    schema.ensure_v2(path)
    con = sqlite3.connect(path)
    con.execute("INSERT INTO sources(source_id, adapter, license) "
                "VALUES('lsj','lexicon','CC BY-SA')")
    con.execute("INSERT INTO sources(source_id, adapter, license) "
                "VALUES('smyth','lexicon','public-domain')")
    con.execute(
        "INSERT INTO documents(document_id, source_id, title, kind, canonical_url) "
        "VALUES('d-lsj','lsj','A Greek-English Lexicon','dictionary',"
        "'https://www.perseus.tufts.edu/hopper/text?doc=Perseus:text:1999.04.0057')")
    con.execute(
        "INSERT INTO documents(document_id, source_id, title, kind) "
        "VALUES('d-smyth','smyth','A Greek Grammar','grammar')")
    # entry body: a definition chunk whose locator is the dict scheme
    con.execute(
        "INSERT INTO chunks(id, document_id, ordinal, section, text, stream, "
        "locator_json) VALUES(1,'d-lsj',1,'λύω','λύω, ἔλυσα: to loose, untie.',"
        "'definition',?)",
        (json.dumps({"scheme": "dict", "headword": "λύω", "pos": "v",
                     "sense": "1", "page": 345}, ensure_ascii=False),))
    con.execute(
        "INSERT INTO chunks(id, document_id, ordinal, section, text, stream, "
        "locator_json) VALUES(2,'d-smyth',1,'§212','Absolute ablative.',"
        "'paradigm',?)",
        (json.dumps({"scheme": "grammar", "section": "§212",
                     "title": "Absolute ablative", "smythp": "2297"},
                    ensure_ascii=False),))
    con.execute("INSERT INTO lexicon_headwords(lang, headword, lemma, pos, homonym,"
                " entry_id, source_id) VALUES('greek','λύω','λύω','v',0,1,'lsj')")
    con.execute("INSERT INTO lexicon_headwords(lang, headword, lemma, pos, homonym,"
                " entry_id, source_id) VALUES('greek','§212','Absolute ablative',"
                "'',0,2,'smyth')")
    con.commit()
    con.close()


def _dict_fixture(path, with_meta=True, with_examples=True):
    """One L&S-style entry: four sense chunks (I, I, A. 1., 2) plus metadata."""
    schema.ensure_v2(path)
    con = sqlite3.connect(path)
    if "entry_id" not in {r[1] for r in con.execute("PRAGMA table_info(chunks)")}:
        con.execute("ALTER TABLE chunks ADD COLUMN entry_id INTEGER")
    con.execute("INSERT INTO sources(source_id, adapter, license) "
                "VALUES('ls','lexicon','CC BY-SA')")
    con.execute("INSERT INTO documents(document_id, source_id, title, kind,"
                " canonical_url) VALUES('ls','ls','A Latin Dictionary',"
                "'dictionary','https://www.perseus.tufts.edu/hopper/text?doc=ls')")
    senses = [
        {"id": 10, "n": "I", "level": 1,
         "text": "gen. plur. armūm, Lucil. ap. Non. p. 495",
         "gloss": "gen. plur. armūm, Lucil. ap. Non. p. 495"},
        {"id": 11, "n": "I", "level": 1, "text": "Lit.", "gloss": "Lit."},
        {"id": 12, "n": "A. 1.", "level": 1,
         "text": "What is fitted to the body for its protection, defensive"
                 " armor, Liv. 45, 39: induere arma, id. 30, 31.",
         "gloss": "What is fitted to the body for its protection, defensive armor"},
        {"id": 13, "n": "2", "level": 3,
         "text": "Specifically, a shield: super arma ferebant, Verg. A. 10, 841.",
         "gloss": "a shield"},
    ]
    examples = json.dumps([
        {"q": "tot milia armorum", "t": None, "a": "Liv.", "r": "45, 39"},
        {"q": "induere arma", "t": None, "a": "id.", "r": "30, 31"},
    ], ensure_ascii=False)
    for sense in senses:
        con.execute(
            "INSERT INTO chunks(id, document_id, ordinal, section, text, stream,"
            " locator_json, entry_id) VALUES(?,?,?,?,?,'definition',?,10)",
            (sense["id"], "ls", sense["id"], sense["n"], sense["text"],
             json.dumps({"scheme": "dict", "headword": "arma", "homonym": None,
                         "sense": sense["n"], "lang": "lat"},
                        ensure_ascii=False)))
        if with_meta:
            con.execute("INSERT INTO sense_meta(chunk_id, level, gloss,"
                        " examples_json) VALUES(?,?,?,?)",
                        (sense["id"], sense["level"], sense["gloss"],
                         examples if (with_examples and sense["id"] == 12) else None))
    con.execute("INSERT INTO lexicon_headwords(lang, headword, lemma, pos, homonym,"
                " entry_id, source_id) VALUES('latin','arma','arma','',0,10,'ls')")
    con.commit()
    con.close()


def _dup_fixture(path):
    """The Perseus Latin TEI ships L&S/1879 twice: same word, same text, twice."""
    schema.ensure_v2(path)
    con = sqlite3.connect(path)
    if "entry_id" not in {r[1] for r in con.execute("PRAGMA table_info(chunks)")}:
        con.execute("ALTER TABLE chunks ADD COLUMN entry_id INTEGER")
    con.execute("INSERT INTO sources(source_id, adapter, license)"
                " VALUES('ls','lexicon','CC BY-SA')")
    con.execute("INSERT INTO documents(document_id, source_id, title, kind)"
                " VALUES('ls','ls','A Latin Dictionary','dictionary')")
    entries = [
        # (chunk id, headword, homonym, text)
        (20, "arma", 0, "arms, weapons. Liv. 45, 39."),
        (21, "arma", 1, "arms, weapons. Liv. 45, 39."),     # byte-identical copy
        (22, "in", 0, "in, within, among (prep. with abl.)."),
        (23, "in", 1, "in-, un- (inseparable negative prefix)."),
    ]
    for chunk_id, headword, homonym, text in entries:
        con.execute(
            "INSERT INTO chunks(id, document_id, ordinal, section, text, stream,"
            " locator_json, entry_id) VALUES(?,?,?,?,?,'definition',?,?)",
            (chunk_id, "ls", chunk_id, "I", text,
             json.dumps({"scheme": "dict", "headword": headword,
                         "homonym": homonym or None, "sense": "I",
                         "lang": "lat"}, ensure_ascii=False),
             chunk_id))
        con.execute("INSERT INTO lexicon_headwords(lang, headword, lemma, pos,"
                    " homonym, entry_id, source_id) VALUES('latin',?,?,?,?,?,?)",
                    (headword, headword, "", homonym, chunk_id, "ls"))
    con.commit()
    con.close()


class TestLexiconLookup(unittest.TestCase):
    def setUp(self):
        self.old = config.LEXICON_DB
        self.addCleanup(self._restore)

    def _restore(self):
        config.LEXICON_DB = self.old
        lexicon.reset()

    def test_schema_creates_the_table(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            schema.ensure_v2(path)
            con = sqlite3.connect(path)
            tables = {r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            con.close()
            self.assertIn("lexicon_headwords", tables)

    def test_dictionary_entry_with_body_and_citation(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            out = lexicon.lookup("λύω", lang="greek", path=path)
            self.assertTrue(out["available"])
            self.assertEqual(out["reason"], None)
            entry = out["entries"][0]
            self.assertEqual(entry["headword"], "λύω")
            self.assertIn("to loose", entry["definition"])
            self.assertEqual(entry["citation"]["scheme"], "dict")
            self.assertEqual(entry["citation"]["tier"], "A")
            self.assertIn("λύω", entry["citation"]["label"])

    def test_grammar_section_accepts_several_spellings(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            for form in ("§212", "212"):
                out = lexicon.lookup(form, area="grammar", path=path)
                self.assertEqual(len(out["entries"]), 1, form)
                citation = out["entries"][0]["citation"]
                self.assertEqual(citation["scheme"], "grammar")
                self.assertIn("smythp=2297", citation["url"] or "")
            # smythp numbers the same paragraph in the Smyth document, so it
            # resolves there; a section the document does not have stays missing.
            out = lexicon.lookup("smythp=2297", area="grammar", path=path)
        self.assertEqual(out["reason"], "not_found")

    def test_grammar_prefixes_disambiguate_shared_section_numbers(self):
        """A&G and Smyth both number sections §1…; the prefix picks one."""
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            con = sqlite3.connect(path)
            # realistic document ids: the prefix of "ag=212" is document 'ag'
            con.execute("UPDATE documents SET document_id='smyth'"
                        " WHERE document_id='d-smyth'")
            con.execute("UPDATE chunks SET document_id='smyth'"
                        " WHERE document_id='d-smyth'")
            con.execute("INSERT INTO documents(document_id, source_id, title, kind)"
                        " VALUES('ag','alpheios','A&G','grammar')")
            con.execute(
                "INSERT INTO chunks(id, document_id, ordinal, section, text, stream,"
                " locator_json) VALUES(9,'ag',1,'§212','Ablative absolute.',"
                "'text',?)",
                (json.dumps({"scheme": "grammar", "section": "212",
                             "title": "Ablative"}, ensure_ascii=False),))
            con.execute(
                "INSERT INTO lexicon_headwords(lang, headword, lemma, pos, homonym,"
                " entry_id, source_id) VALUES('latin','§212','Ablative','',0,9,"
                "'alpheios')")
            # alias headword on the Smyth entry (Perseus anchor)
            con.execute(
                "INSERT INTO lexicon_headwords(lang, headword, lemma, pos, homonym,"
                " entry_id, source_id) VALUES('greek','smythp=212',"
                "'Absolute ablative','',0,2,'smyth')")
            con.commit()
            con.close()
            plain = lexicon.lookup("§212", area="grammar", path=path)
            self.assertEqual({e["document_id"] for e in plain["entries"]},
                             {"smyth", "ag"})
            ag = lexicon.lookup("ag=212", area="grammar", path=path)
            self.assertEqual([e["document_id"] for e in ag["entries"]], ["ag"])
            sm = lexicon.lookup("smyth=212", area="grammar", path=path)
            self.assertEqual([e["document_id"] for e in sm["entries"]], ["smyth"])
            alias = lexicon.lookup("smythp=212", area="grammar", path=path)
            self.assertEqual(len(alias["entries"]), 1)   # alias, not a duplicate

    def test_missing_database_degrades(self):
        with TemporaryDirectory() as d:
            out = lexicon.lookup("λύω", path=os.path.join(d, "absent.db"))
        self.assertFalse(out["available"])
        self.assertEqual(out["reason"], "no_lexicon")
        self.assertEqual(out["entries"], [])

    def test_unknown_headword_reports_not_found(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            out = lexicon.lookup("ἄγνωστος", lang="greek", path=path)
        self.assertEqual(out["reason"], "not_found")

    def test_unknown_source_falls_back_through_the_policy(self):
        """No source name is hardcoded: the policy rule decides the tier."""
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            con = sqlite3.connect(path)
            con.execute("UPDATE lexicon_headwords SET source_id = NULL")
            con.commit()
            con.close()
            old = citation_policy.resolve
            citation_policy.resolve = lambda subject=None, doc_kind=None: {
                "cite": ["wikisource"]}
            try:
                out = lexicon.lookup("λύω", lang="greek", path=path)
            finally:
                citation_policy.resolve = old
                lexicon.reset()
        entry = out["entries"][0]
        self.assertEqual(entry["citation"]["tier"], "A")
        self.assertEqual(entry["source"], "lsj")     # the document's own name

    def test_student_streams_include_definitions_for_a_dictionary(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            out = lexicon.lookup("λύω", lang="greek", path=path)
        self.assertIn("definition", out["streams"])

    def test_all_senses_of_an_entry_are_joined(self):
        """v2.1 lexicon databases set chunks.entry_id on every sense chunk."""
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            con = sqlite3.connect(path)
            con.execute("ALTER TABLE chunks ADD COLUMN entry_id INTEGER")
            con.execute("UPDATE chunks SET entry_id = 1 WHERE id = 1")
            con.execute(
                "INSERT INTO chunks(id, document_id, ordinal, section, text, stream,"
                " locator_json, entry_id) VALUES(3,'d-lsj',3,'λ',"
                "'λύω: a second sense, to loosen.',"
                "'definition',?,1)",
                (json.dumps({"scheme": "dict", "headword": "λύω", "pos": "v",
                             "sense": "2"}, ensure_ascii=False),))
            con.commit()
            con.close()
            out = lexicon.lookup("λύω", lang="greek", path=path)
        self.assertEqual(len(out["entries"]), 1)
        body = out["entries"][0]["definition"]
        self.assertIn("to loose", body)
        self.assertIn("second sense", body)

    def test_a_long_entry_pages_by_character_window(self):
        """λόγος is ~24 KB: the caller gets a slice plus next_offset."""
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            con = sqlite3.connect(path)
            con.execute("ALTER TABLE chunks ADD COLUMN entry_id INTEGER")
            con.execute("UPDATE chunks SET entry_id = 1 WHERE id = 1")
            con.execute(
                "INSERT INTO chunks(id, document_id, ordinal, section, text, stream,"
                " locator_json, entry_id) VALUES(3,'d-lsj',3,'λ',?,"
                "'definition',?,1)",
                ("B" * 40, json.dumps({"scheme": "dict", "headword": "λύω",
                                       "pos": "v", "sense": "2"})))
            con.commit()
            con.close()

            full = lexicon.lookup("λύω", lang="greek", path=path)["entries"][0]
            total = full["definition_total"]
            self.assertGreater(total, 50)
            self.assertFalse(full["definition_truncated"])
            self.assertIsNone(full["next_offset"])

            page = lexicon.lookup("λύω", lang="greek", path=path,
                                 entry_offset=0, entry_limit=10)["entries"][0]
            self.assertEqual(len(page["definition"]), 10)
            self.assertTrue(page["definition_truncated"])
            self.assertEqual(page["next_offset"], 10)
            self.assertEqual(page["definition_total"], total)
            # the second window continues exactly where the first stopped
            tail = lexicon.lookup("λύω", lang="greek", path=path,
                                 entry_offset=10, entry_limit=10)["entries"][0]
            self.assertEqual(tail["definition_offset"], 10)
            self.assertEqual(len(tail["definition"]), 10)
            # a window that reaches the end is not truncated
            end = lexicon.lookup("λύω", lang="greek", path=path,
                                entry_offset=total - 5)["entries"][0]
            self.assertFalse(end["definition_truncated"])
            self.assertIsNone(end["next_offset"])


class TestLexiconSenses(unittest.TestCase):
    """Schema v2.2: one TEI sense per chunk, served as a list plus one-liner."""

    def setUp(self):
        self.old = config.LEXICON_DB
        self.addCleanup(self._restore)

    def _restore(self):
        config.LEXICON_DB = self.old
        lexicon.reset()

    @staticmethod
    def _entry(path, **kwargs):
        out = lexicon.lookup("arma", lang="latin", path=path, **kwargs)
        assert len(out["entries"]) == 1, out
        return out["entries"][0]

    def test_sense_meta_gives_labels_levels_and_the_edition_gloss(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _dict_fixture(path)
            entry = self._entry(path)
        self.assertEqual(entry["senses_total"], 4)
        self.assertEqual([s["n"] for s in entry["senses"]], ["I", "I", "A. 1.", "2"])
        self.assertEqual([s["level"] for s in entry["senses"]], [1, 1, 1, 3])
        self.assertEqual([s["gloss_source"] for s in entry["senses"]], ["tei"] * 4)
        # the grammar note ("gen. plur.") and the bare marker ("Lit.") are not
        # what a learner should read first
        self.assertEqual(entry["gloss"],
                         "What is fitted to the body for its protection,"
                         " defensive armor")
        self.assertEqual(entry["gloss_source"], "tei")
        self.assertFalse(entry["senses_truncated"])
        self.assertIsNone(entry["next_sense_offset"])

    def test_without_sense_meta_the_gloss_is_a_marked_heuristic(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _dict_fixture(path, with_meta=False)
            entry = self._entry(path)
        self.assertEqual([s["gloss_source"] for s in entry["senses"]], ["chunk"] * 4)
        # labels still yield a nesting guess: I → 1, A. 1. → 2, 2 → 3
        self.assertEqual([s["level"] for s in entry["senses"]], [1, 1, 2, 3])
        self.assertIn("What is fitted", entry["gloss"])
        self.assertEqual(entry["gloss_source"], "chunk")

    def test_senses_page_by_index_and_bodies_by_characters(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _dict_fixture(path)
            page = self._entry(path, sense_offset=2, sense_limit=1, sense_chars=40)
            tail = self._entry(path, sense_offset=3, sense_limit=5)
            past = self._entry(path, sense_offset=99, sense_limit=5)
        self.assertEqual([s["n"] for s in page["senses"]], ["A. 1."])
        self.assertEqual(page["senses_total"], 4)
        self.assertTrue(page["senses_truncated"])
        self.assertEqual(page["next_sense_offset"], 3)
        self.assertTrue(page["senses"][0]["truncated"])
        self.assertEqual(len(page["senses"][0]["text"]), 40)
        self.assertGreater(page["senses"][0]["text_chars"], 40)
        self.assertEqual([s["n"] for s in tail["senses"]], ["2"])
        self.assertFalse(tail["senses_truncated"])
        self.assertIsNone(tail["next_sense_offset"])
        self.assertEqual(past["senses"], [])
        self.assertIsNone(past["next_sense_offset"])

    def test_examples_are_opt_in(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _dict_fixture(path)
            quiet = self._entry(path)
            loud = self._entry(path, examples=True, examples_per_sense=1)
        self.assertNotIn("examples", quiet["senses"][2])
        example = loud["senses"][2]
        self.assertEqual(len(example["examples"]), 1)
        self.assertEqual(example["examples"][0]["a"], "Liv.")
        self.assertEqual(example["examples_total"], 2)

    def test_a_legacy_entry_without_entry_id_is_one_sense(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)          # no chunks.entry_id: one chunk per entry
            entry = lexicon.lookup("λύω", lang="greek", path=path)["entries"][0]
        self.assertEqual(entry["senses_total"], 1)
        self.assertEqual(len(entry["senses"]), 1)
        self.assertIn("to loose", entry["gloss"])
        self.assertEqual(entry["senses"][0]["gloss_source"], "chunk")

    def test_grammar_gloss_is_the_section_title(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            entry = lexicon.lookup("§212", area="grammar", path=path)["entries"][0]
        self.assertEqual(entry["senses"], [])
        self.assertEqual(entry["gloss"], "Absolute ablative")
        self.assertEqual(entry["gloss_source"], "title")

    def test_the_entry_one_liner_skips_grammar_notes(self):
        """`vir` opens with "In gen.:", `cano` with "imp. cante = …"."""
        cases = [
            ([("In gen.:", "tei"), ("a man, a husband", "tei")],
             ("a man, a husband", "tei")),
            ([("imp. cante = canite,", "tei"), ("to sing, celebrate", "tei")],
             ("to sing, celebrate", "tei")),
            ([("Lit.", "tei")], ("Lit.", "tei")),        # nothing better: keep it
            ([], (None, "none")),
        ]
        for glosses, expected in cases:
            self.assertEqual(lexicon._entry_gloss(glosses), expected, glosses)


class TestLexiconDuplicates(unittest.TestCase):
    """Two copies of one edition (the Perseus L&S TEI) must read as one entry."""

    def setUp(self):
        self.old = config.LEXICON_DB
        self.addCleanup(self._restore)

    def _restore(self):
        config.LEXICON_DB = self.old
        lexicon.reset()

    def test_byte_identical_entries_are_collapsed(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _dup_fixture(path)
            out = lexicon.lookup("arma", lang="latin", path=path, limit=10)
        self.assertEqual(len(out["entries"]), 1)
        self.assertEqual(out["entries"][0]["homonym"], 0)
        self.assertEqual(out["duplicates_hidden"], 1)

    def test_real_homonyms_survive(self):
        """`in` prep. and `in-` prefix share a headword but not their text."""
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _dup_fixture(path)
            out = lexicon.lookup("in", lang="latin", path=path, limit=10)
        self.assertEqual(len(out["entries"]), 2)
        self.assertEqual(out["duplicates_hidden"], 0)
        bodies = {entry["definition"] for entry in out["entries"]}
        self.assertEqual(len(bodies), 2)

    def test_the_endpoint_reports_what_it_hid(self):
        from fastapi import HTTPException  # noqa: F401
        from app import main
        with TemporaryDirectory() as d:
            config.LEXICON_DB = os.path.join(d, "lex.db")
            _dup_fixture(config.LEXICON_DB)
            out = main.v1_lexicon(q="arma", lang="latin", area="dict",
                                  view="student", limit=10)
        self.assertEqual(len(out["entries"]), 1)
        self.assertEqual(out["duplicates_hidden"], 1)


class TestLexiconEndpoint(unittest.TestCase):
    def setUp(self):
        self.old = config.LEXICON_DB
        self.addCleanup(self._restore)

    def _restore(self):
        config.LEXICON_DB = self.old
        lexicon.reset()

    def test_endpoint_returns_entries(self):
        from fastapi import HTTPException  # noqa: F401
        from app import main
        with TemporaryDirectory() as d:
            config.LEXICON_DB = os.path.join(d, "lex.db")
            _fixture(config.LEXICON_DB)
            out = main.v1_lexicon(q="λύω", lang="greek", area="dict",
                                  view="student", limit=10)
        self.assertEqual(len(out["entries"]), 1)

    def test_endpoint_pages_a_long_entry(self):
        from fastapi import HTTPException  # noqa: F401
        from app import main
        with TemporaryDirectory() as d:
            config.LEXICON_DB = os.path.join(d, "lex.db")
            _fixture(config.LEXICON_DB)
            out = main.v1_lexicon(q="λύω", lang="greek", area="dict",
                                  view="student", limit=10,
                                  entry_offset=0, entry_limit=5)
        entry = out["entries"][0]
        self.assertEqual(len(entry["definition"]), 5)
        self.assertTrue(entry["definition_truncated"])
        self.assertEqual(entry["next_offset"], 5)

    def test_endpoint_serves_senses_and_the_one_liner(self):
        from fastapi import HTTPException  # noqa: F401
        from app import main
        with TemporaryDirectory() as d:
            config.LEXICON_DB = os.path.join(d, "lex.db")
            _dict_fixture(config.LEXICON_DB)
            out = main.v1_lexicon(q="arma", lang="latin", area="dict",
                                  view="student", limit=10,
                                  sense_limit=2, sense_chars=40)
        entry = out["entries"][0]
        self.assertEqual(len(entry["senses"]), 2)
        self.assertEqual(entry["next_sense_offset"], 2)
        self.assertIn("What is fitted", entry["gloss"])

    def test_endpoint_rejects_a_bad_area(self):
        from fastapi import HTTPException
        from app import main
        with self.assertRaises(HTTPException) as ctx:
            main.v1_lexicon(q="λύω", lang=None, area="etymology",
                            view="student", limit=10)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_policy_names_a_lexicon_catalogue(self):
        policy = citation_policy.effective()
        self.assertEqual(policy["sources"]["dict-lsj"]["locator_scheme"], "dict")
        self.assertEqual(policy["sources"]["grammar-smyth"]["catalogue"], "lexicon")
        kinds = {c["kind"] for c in policy["channels"]}
        self.assertIn("lexicon-sqlite", kinds)


if __name__ == "__main__":
    unittest.main()
