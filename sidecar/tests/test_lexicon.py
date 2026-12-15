"""Lexicon lookup (schema v2.1): exact headword / section, never vector."""
import json
import os
import sqlite3
import sys
import unittest
from unittest import mock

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


#: Entries for the D9-A dictionary-normalization tests. Each row is one TEI
#: sense chunk with its `sense_meta` gloss, so the top-level `gloss` is the
#: edition's own wording (the same shape as the real lexicon database).
#: (entry_id, lang, headword, homonym, gloss)
_NORM_ENTRIES = [
    # --- macrons / case / lemmatization ---------------------------------
    (100, "latin", "cano", 0, "to sing, celebrate, tell in song."),
    (101, "latin", "canus", 0, "white, hoary."),
    (102, "latin", "numen", 0, "divine will, deity."),
    (103, "latin", "laesus", 0, "a, um, Part., from laedo."),
    (104, "latin", "laedo", 0, "to hurt by striking, wound, injure."),
    (105, "latin", "fatum", 0, "that which is ordained, fate."),
    (106, "latin", "impello", 0, "to push, drive, strike against."),
    (107, "latin", "regina", 0, "a queen."),
    (108, "latin", "dolens", 0, "Part. and P. a., from doleo."),
    (109, "latin", "doleo", 0, "to feel pain, suffer pain."),
    (110, "latin", "colonus", 0, "a husbandman, tiller of the soil."),
    (111, "latin", "colo", 0, "to cultivate, till, tend."),
    (112, "latin", "teneo", 0, "to hold, keep, have in the hand."),
    (113, "latin", "Saturnius", 0, "Sātur-nĭus, ii, v. Saturnus, A."),
    (114, "latin", "Saturnus", 0, "the god Saturn, an ancient Italian deity."),
    (115, "latin", "metuo", 0, "to fear, be afraid."),
    # --- the Mūsa/mus and deum/de regressions ---------------------------
    (116, "latin", "Musa", 1, "a muse, one of the goddesses of poetry."),
    (117, "latin", "Musa", 2, "a Roman surname."),
    (118, "latin", "mus", 1, "a mouse."),
    (119, "latin", "causa", 0, "a cause, reason, motive."),
    (120, "latin", "memoro", 0, "to mention, recount, relate."),
    (121, "latin", "ego", 0, "I, myself."),
    (122, "latin", "Tyrius", 0, "a, um, v. Tyrus."),
    (123, "latin", "Tyrus", 0, "Tyre, a famous city of the Phoenicians."),
    (124, "latin", "Aeneas", 0, "son of Venus and Anchises, hero of the Aeneid."),
    (125, "latin", "aeneus", 0, "of copper, brazen."),
    # --- Latin J/I spellings (the real L&S is J-spelled) -----------------
    (126, "latin", "Juno", 0, "the goddess Juno, daughter of Saturn."),
    (127, "latin", "Juppiter", 0, "Jupiter, the chief god of the Romans."),
    (128, "latin", "Jovis", 0, "of Jupiter."),
    (129, "latin", "vir", 0, "a man, a husband."),
    (130, "latin", "quid", 0, "v. 1. quis."),
    (131, "latin", "quis", 1, "who? which? what?"),
    (132, "latin", "Troia", 0, "ae, v. 1. Tros, A."),
    (133, "latin", "Troja", 0, "ae, v. 1. Tros, A."),
    (134, "latin", "Tros", 1, "a king of Phrygia, after whom Troy was named."),
    (135, "latin", "Tros", 2, "ōis, m., v. 1. Tros, B. 4."),
    (136, "latin", "deus", 0, "a god, deity."),
    (137, "latin", "de", 1, "down, from."),
    (138, "latin", "profugus", 0, "that flees or has fled, fugitive."),
    (139, "latin", "arma", 0, "arms, weapons, implements of war."),
    (140, "latin", "auris", 0, "the ear, the organ of hearing."),
    (141, "latin", "ora", 1, "the border, brim, edge, margin, coast."),
    (142, "latin", "Ora", 2, "the name of Hersilia, as a goddess."),
    (143, "latin", "terra", 0, "the earth, land, ground."),
    (144, "latin", "Latium", 0, "Latium, a country of Italy."),
    (145, "latin", "latio", 0, "a bringing, proposing."),
    (146, "latin", "major", 0, "greater, larger."),
    (147, "latin", "ejus", 0, "of him, of her, of it."),
    (148, "latin", "is", 0, "he, she, it."),
    (149, "latin", "jam", 0, "now, already."),
    (150, "latin", "judicium", 0, "judgment, decision."),
    (151, "latin", "jubeo", 0, "to order, command."),
    (152, "latin", "quo", 0, "where, whither; for which reason."),
    # --- cross-reference sources and targets ----------------------------
    (153, "latin", "advoco", 0, "to call to, summon."),
    (154, "latin", "advocatus", 0,
     "a legal assistant, counsellor, etc., v. advoco fin."),
    (155, "latin", "cado", 0, "to fall, drop, fall down."),
    (156, "latin", "accido", 0,
     "sup., 3, v. n. cado, to fall upon or down upon a thing."),
    (157, "latin", "aegilopa", 0, "v. aegilops."),
    (158, "latin", "aegilops", 0, "v. capra."),
    (159, "latin", "capra", 0, "a she-goat."),
    (160, "latin", "selfref", 0, "v. selfref."),
    (161, "latin", "aliquis", 0, "v. 1. quīs."),
    (162, "latin", "Iunonigena", 0, "v. Iūnō."),
    (163, "latin", "abspello", 0, "v. asp-."),
    # --- enclitic guard words --------------------------------------------
    (164, "latin", "quisque", 0, "each, every."),
    (165, "latin", "deni", 0, "ten each."),
    (166, "latin", "ago", 0, "to drive, do, act."),
    (167, "latin", "inter", 0, "between, among."),
    (168, "latin", "super", 0, "above, over."),
    # --- Greek (accents are part of the headword) ------------------------
    (170, "greek", "μῆνις", 0, "wrath, anger; μῆνιν ἄειδε."),
    (171, "greek", "ἀείδω", 0, "to sing, celebrate."),
    (172, "greek", "ἀνήρ", 0, "a man, husband."),
]


def _norm_fixture(path):
    """A small lexicon with every shape the D9-A normalization handles."""
    schema.ensure_v2(path)
    con = sqlite3.connect(path)
    if "entry_id" not in {r[1] for r in con.execute("PRAGMA table_info(chunks)")}:
        con.execute("ALTER TABLE chunks ADD COLUMN entry_id INTEGER")
    con.execute("INSERT INTO sources(source_id, adapter, license) "
                "VALUES('ls','lexicon','CC BY-SA')")
    con.execute("INSERT INTO sources(source_id, adapter, license) "
                "VALUES('lsj','lexicon','CC BY-SA')")
    con.execute(
        "INSERT INTO documents(document_id, source_id, title, kind, canonical_url) "
        "VALUES('ls','ls','A Latin Dictionary','dictionary',"
        "'https://www.perseus.tufts.edu/hopper/text?doc=ls')")
    con.execute(
        "INSERT INTO documents(document_id, source_id, title, kind, canonical_url) "
        "VALUES('lsj','lsj','A Greek-English Lexicon','dictionary',"
        "'https://www.perseus.tufts.edu/hopper/text?doc=Perseus:text:1999.04.0057')")
    for entry_id, lang, headword, homonym, gloss in _NORM_ENTRIES:
        doc = "lsj" if lang == "greek" else "ls"
        source = "lsj" if lang == "greek" else "ls"
        con.execute(
            "INSERT INTO chunks(id, document_id, ordinal, section, text, stream,"
            " locator_json, entry_id) VALUES(?,?,?,?,?,'definition',?,?)",
            (entry_id, doc, entry_id, "I", gloss,
             json.dumps({"scheme": "dict", "headword": headword,
                         "homonym": homonym or None,
                         "lang": "grc" if lang == "greek" else "lat"},
                        ensure_ascii=False),
             entry_id))
        con.execute("INSERT INTO sense_meta(chunk_id, level, gloss, examples_json)"
                    " VALUES(?,?,?,NULL)", (entry_id, 1, gloss))
        con.execute(
            "INSERT INTO lexicon_headwords(lang, headword, lemma, pos, homonym,"
            " entry_id, source_id) VALUES(?,?,?,?,?,?,?)",
            (lang, headword, headword, "", homonym, entry_id, source))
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


class TestLexiconNormalization(unittest.TestCase):
    """D9-A: inflected/macronized forms, matched_by and cross_ref."""

    def setUp(self):
        self.old = config.LEXICON_DB
        self.addCleanup(self._restore)

    def _restore(self):
        config.LEXICON_DB = self.old
        lexicon.reset()

    def _lookup(self, form, path, **kwargs):
        return lexicon.lookup(form, lang="latin", path=path, **kwargs)

    @staticmethod
    def _heads(out):
        return [entry["headword"] for entry in out["entries"]]

    def _first(self, form, path, **kwargs):
        out = self._lookup(form, path, **kwargs)
        self.assertEqual(out["reason"], None, form)
        self.assertTrue(out["entries"], form)
        return out["entries"][0]

    def test_exact_headword_keeps_priority(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            arma = self._first("arma", path)
            self.assertEqual((arma["headword"], arma["matched_by"]),
                             ("arma", "exact"))
            cano = self._first("cano", path)
            self.assertEqual((cano["headword"], cano["matched_by"]),
                             ("cano", "exact"))

    def test_macrons_and_case_fold_to_the_headword(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            for form in ("Mūsa", "musa"):
                out = self._lookup(form, path)
                self.assertEqual(self._heads(out), ["Musa", "Musa"], form)
                self.assertNotIn("mus", self._heads(out), form)
                self.assertEqual([e["homonym"] for e in out["entries"]], [1, 2])
                self.assertEqual(out["entries"][0]["matched_by"], "folded")
            regina = self._first("rēgīna", path)
            self.assertEqual((regina["headword"], regina["matched_by"]),
                             ("regina", "folded"))
            upper = self._first("Cano", path)
            self.assertEqual((upper["headword"], upper["matched_by"]),
                             ("cano", "folded"))

    def test_latin_j_i_spellings(self):
        """L&S prints j, the lesson texts print i; both must reach the entry."""
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                cases = [
                    ("Iūnō", "Juno", "j_variant"),
                    ("Iuppiter", "Juppiter", "j_variant"),
                    ("eius", "ejus", "j_variant"),
                    ("maior", "major", "j_variant"),
                    ("iam", "jam", "j_variant"),
                    ("iudicium", "judicium", "j_variant"),
                    ("Juno", "Juno", "exact"),
                ]
                for form, headword, matched_by in cases:
                    first = self._first(form, path)
                    self.assertEqual((first["headword"], first["matched_by"]),
                                     (headword, matched_by), form)

    def test_lemma_is_run_on_the_folded_form(self):
        if lexicon._simplemma is None:
            self.skipTest("simplemma is not installed in this environment")
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            cases = [
                ("nūmine", "numen", "lemma"),
                ("fātō", "fatum", "lemma"),
                ("impulerit", "impello", "lemma"),
                ("colōnī", "colonus", "lemma"),
                ("tenuēre", "teneo", "lemma"),
                ("memorā", "memoro", "lemma"),
                ("mihī", "ego", "lemma"),
                ("virum", "vir", "lemma"),
                ("causās", "causa", "lemma"),
                ("Aenēās", "Aeneas", "folded"),
            ]
            for form, headword, matched_by in cases:
                first = self._first(form, path)
                self.assertEqual((first["headword"], first["matched_by"]),
                                 (headword, matched_by), form)
            # `colōnī` is a form of colonus, never the 4-character stem `colo`.
            coloni = self._lookup("colōnī", path)
            self.assertNotIn("colo", self._heads(coloni))
            # `deum` is a form of deus, never the 2-letter preposition `de`.
            deum = self._lookup("deum", path)
            self.assertEqual(self._heads(deum), ["deus"])
            # a J/I lemma: iussit -> iubeo -> jubeo in a J-spelled dictionary
            iussit = self._first("iussit", path)
            self.assertEqual((iussit["headword"], iussit["matched_by"]),
                             ("jubeo", "lemma"))

    def test_no_four_char_stem_matches_without_simplemma(self):
        """The old `_stem` keys produced mus/colo/de; they are gone."""
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                musa = self._lookup("Mūsa", path)
                self.assertEqual(self._heads(musa), ["Musa", "Musa"])
                self.assertNotIn("mus", self._heads(musa))
                self.assertNotIn("colo", self._heads(self._lookup("colōnī", path)))
                self.assertNotIn("de", self._heads(self._lookup("deum", path)))

    def test_candidates_work_without_simplemma(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                cases = [
                    ("causās", "causa", "candidate"),     # -as -> -a
                    ("causam", "causa", "candidate"),     # -am -> -a
                    ("fātō", "fatum", "candidate"),       # -o  -> -um
                    ("terris", "terra", "candidate"),     # -is -> -a
                    ("colonos", "colonus", "candidate"),  # -os -> -us
                    ("Troiae", "Troia", "candidate"),     # -ae -> -a
                ]
                for form, headword, matched_by in cases:
                    first = self._first(form, path)
                    self.assertEqual((first["headword"], first["matched_by"]),
                                     (headword, matched_by), form)
                # a candidate comes after the exact entry it competes with
                latio = self._lookup("latio", path)
                self.assertEqual(
                    [(e["headword"], e["matched_by"]) for e in latio["entries"]],
                    [("latio", "exact"), ("Latium", "candidate")])

    def test_or_is_lemma_before_candidate(self):
        """`oris` → auris (lemma) and ora (candidate); the noun `ora` first."""
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            out = self._lookup("oris", path)
            heads = self._heads(out)
            if lexicon._simplemma is not None:
                self.assertEqual(heads[0], "auris")
                self.assertEqual(out["entries"][0]["matched_by"], "lemma")
                self.assertLess(heads.index("auris"), heads.index("ora"))
            else:
                self.assertNotIn("auris", heads)
            self.assertIn("ora", heads)
            with mock.patch.object(lexicon, "_simplemma", None):
                bare = self._lookup("oris", path)
                self.assertEqual(self._heads(bare)[:2], ["ora", "Ora"])
                self.assertEqual(bare["entries"][0]["matched_by"], "candidate")

    def test_enclitics_work_without_simplemma(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                arma = self._first("armaque", path)
                self.assertEqual((arma["headword"], arma["matched_by"]),
                                 ("arma", "enclitic"))
                quid = self._first("quidve", path)
                self.assertEqual((quid["headword"], quid["matched_by"]),
                                 ("quid", "enclitic"))
                self.assertEqual(quid["cross_ref"]["headword"], "quis")
                quidne = self._first("quidne", path)
                self.assertEqual((quidne["headword"], quidne["matched_by"]),
                                 ("quid", "enclitic"))

    def test_enclitic_stem_is_lemmatized(self):
        if lexicon._simplemma is None:
            self.skipTest("simplemma is not installed in this environment")
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            vir = self._first("virumque", path)
            self.assertEqual((vir["headword"], vir["matched_by"]),
                             ("vir", "enclitic"))

    def test_enclitic_only_when_the_direct_stages_fail(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                # `quisque` is a headword: it is not `quis` + -que.
                out = self._lookup("quisque", path)
                self.assertEqual(self._heads(out), ["quisque"])
                self.assertEqual(out["entries"][0]["matched_by"], "exact")

    def test_lexical_words_ending_in_a_clitic_are_not_stripped(self):
        """`denique` is not deni + -que; `interne` is not inter + -ne."""
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                for form in ("denique", "interne", "superne"):
                    out = self._lookup(form, path)
                    self.assertEqual(out["reason"], "not_found", form)
                    self.assertEqual(out["entries"], [], form)

    def test_limit_still_truncates_in_key_order(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                one = self._lookup("Mūsa", path, limit=1)
                self.assertEqual(self._heads(one), ["Musa"])
                self.assertEqual(
                    len(self._lookup("Mūsa", path, limit=10)["entries"]), 2)

    def test_cross_ref_v_style_glosses(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                quid = self._first("quid", path)
                self.assertEqual(quid["gloss"], "v. 1. quis.")
                self.assertEqual(quid["cross_ref"],
                                 {"headword": "quis", "gloss": "who? which? what?"})
                troia = self._first("Troia", path)
                self.assertEqual(troia["gloss"], "ae, v. 1. Tros, A.")
                self.assertEqual(troia["cross_ref"]["headword"], "Tros")
                self.assertIn("king of Phrygia", troia["cross_ref"]["gloss"])
                saturnius = self._first("Saturnius", path)
                self.assertEqual(saturnius["gloss"],
                                 "Sātur-nĭus, ii, v. Saturnus, A.")
                self.assertEqual(saturnius["cross_ref"]["headword"], "Saturnus")
                tyrius = self._first("Tyrius", path)
                self.assertEqual(tyrius["cross_ref"]["headword"], "Tyrus")

    def test_cross_ref_from_style_glosses(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                laesus = self._first("laesus", path)
                self.assertEqual(laesus["gloss"], "a, um, Part., from laedo.")
                self.assertEqual(laesus["cross_ref"],
                                 {"headword": "laedo",
                                  "gloss": "to hurt by striking, wound, injure."})
                dolens = self._first("dolens", path)
                self.assertEqual(dolens["gloss"], "Part. and P. a., from doleo.")
                self.assertEqual(dolens["cross_ref"]["headword"], "doleo")

    def test_cross_ref_follows_one_hop_only(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                first = self._first("aegilopa", path)
                self.assertEqual(first["cross_ref"],
                                 {"headword": "aegilops", "gloss": "v. capra."})
                self.assertNotIn("cross_ref", first["cross_ref"])
                second = self._first("aegilops", path)
                self.assertEqual(second["cross_ref"]["headword"], "capra")

    def test_cross_ref_target_uses_the_same_normalization(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                aliquis = self._first("aliquis", path)        # target `quīs`
                self.assertEqual(aliquis["cross_ref"]["headword"], "quis")
                iunonigena = self._first("Iunonigena", path)  # target `Iūnō`
                self.assertEqual(iunonigena["cross_ref"]["headword"], "Juno")
                self.assertEqual(iunonigena["cross_ref"]["gloss"],
                                 "the goddess Juno, daughter of Saturn.")

    def test_cross_ref_ignores_definitions_and_missing_targets(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            with mock.patch.object(lexicon, "_simplemma", None):
                # definitions that merely mention `v.`/`from` are left alone
                for form in ("advocatus", "accido", "abspello", "selfref"):
                    entry = self._first(form, path)
                    self.assertNotIn("cross_ref", entry, form)
                self.assertEqual(self._first("abspello", path)["gloss"],
                                 "v. asp-.")
                # an ordinary definition is still trimmed at the citation
                self.assertIn("a legal assistant",
                              self._first("advocatus", path)["gloss"])

    def test_lemmas_helper_drops_the_stem_keys(self):
        with mock.patch.object(lexicon, "_simplemma", None):
            self.assertEqual(lexicon.lemmas("Mūsa"), ["Mūsa", "musa"])
            self.assertEqual(lexicon.lemmas("deum"), ["deum"])
            self.assertNotIn("de", lexicon.lemmas("deum"))
            self.assertIn("juno", lexicon.lemmas("Iūnō"))
            self.assertIn("causa", lexicon.lemmas("causās"))

    def test_greek_lemma_keeps_its_accents(self):
        if lexicon._simplemma is None:
            self.skipTest("simplemma is not installed in this environment")
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _norm_fixture(path)
            first = lexicon.lookup("μῆνιν", lang="greek", path=path)["entries"][0]
            self.assertEqual((first["headword"], first["matched_by"]),
                             ("μῆνις", "lemma"))
            aei = lexicon.lookup("ἄειδε", lang="greek", path=path)["entries"][0]
            self.assertEqual((aei["headword"], aei["matched_by"]),
                             ("ἀείδω", "lemma"))

    def test_grammar_entries_carry_matched_by_and_no_cross_ref(self):
        with TemporaryDirectory() as d:
            path = os.path.join(d, "lex.db")
            _fixture(path)
            out = lexicon.lookup("§212", area="grammar", path=path)
        self.assertEqual(out["entries"][0]["matched_by"], "exact")
        self.assertNotIn("cross_ref", out["entries"][0])

    def test_endpoint_serves_matched_by_and_cross_ref(self):
        from fastapi import HTTPException  # noqa: F401
        from app import main
        with TemporaryDirectory() as d:
            config.LEXICON_DB = os.path.join(d, "lex.db")
            _norm_fixture(config.LEXICON_DB)
            out = main.v1_lexicon(q="quidve", lang="latin", area="dict",
                                  view="student", limit=10)
        entry = out["entries"][0]
        self.assertEqual((entry["headword"], entry["matched_by"]),
                         ("quid", "enclitic"))
        self.assertEqual(entry["cross_ref"]["headword"], "quis")
        self.assertEqual(entry["gloss"], "v. 1. quis.")


if __name__ == "__main__":
    unittest.main()
