"""Curriculum packs (schema v1): the engine consumes lessons, it does not ship them."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _tmp import TemporaryDirectory  # noqa: E402
from app import config, curriculum  # noqa: E402


def _pack(**over):
    p = {
        "schema": 1,
        "lesson_id": "demo-lesson",
        "line": "demo",
        "title": "Demo lesson",
        "unit": 1,
        "lesson": 1,
        "passage": {"source": "demo", "book": "synthetic-book.pdf",
                    "page_start": 1, "page_end": 2},
        "background": "bg",
        "worked_example": "we",
        "vocab": [{"headword": "arma", "lang": "latin", "gloss": "weapons"}],
        "grammar": [{"scheme": "grammar", "section": "§419"}],
        "questions": [{"q": "what?", "rubric": "r",
                       "answer_loc": {"source": "demo", "book": "b", "page": 2}}],
        "review_cards": [{"term": "arma", "definition": "weapons"}],
    }
    p.update(over)
    return p


class TestCurriculum(unittest.TestCase):
    def setUp(self):
        self.old = config.CURRICULUM
        self.addCleanup(self._restore)

    def _restore(self):
        config.CURRICULUM = self.old

    def _dir_with(self, packs):
        d = TemporaryDirectory()
        self.addCleanup(lambda: d.__exit__(None, None, None))
        for name, pack in packs.items():
            with open(os.path.join(d.name, name), "w", encoding="utf-8") as fh:
                json.dump(pack, fh, ensure_ascii=False)
        return d.name

    def test_valid_pack_passes_validation(self):
        self.assertEqual(curriculum.validate(_pack()), [])

    def test_catalog_lists_only_valid_packs(self):
        d = self._dir_with({"a.json": _pack(),
                            "b.json": _pack(lesson_id="broken", questions=[])})
        config.CURRICULUM = d
        cat = curriculum.catalog()
        self.assertEqual([x["lesson_id"] for x in cat["lessons"]], ["demo-lesson"])

    def test_lesson_resolves_and_degrades_without_lexicon(self):
        d = self._dir_with({"a.json": _pack()})
        config.CURRICULUM = d
        out = curriculum.lesson("demo-lesson")
        self.assertIsNotNone(out)
        self.assertTrue(out["available"])
        # no lexicon.db in this environment: entry is None, gloss kept
        self.assertEqual(out["vocab"][0]["headword"], "arma")
        self.assertIn("entry", out["vocab"][0])

    def test_unknown_or_invalid_lesson_is_none(self):
        d = self._dir_with({"a.json": _pack()})
        config.CURRICULUM = d
        self.assertIsNone(curriculum.lesson("nope"))
        bad = self._dir_with({"b.json": _pack(lesson_id="Bad ID")})
        config.CURRICULUM = bad
        self.assertIsNone(curriculum.lesson("Bad ID"))

    def test_missing_dir_is_empty(self):
        config.CURRICULUM = os.path.join(TemporaryDirectory().name, "absent")
        self.assertEqual(curriculum.catalog()["lessons"], [])

    def test_validation_catches_field_problems(self):
        errs = curriculum.validate(_pack(schema=2, unit=0,
                                         passage={"source": "", "book": "",
                                                  "page_start": 5, "page_end": 2},
                                         review_cards=[]))
        joined = " | ".join(errs)
        for needle in ("schema", "unit", "passage.source", "page_end", "review_cards"):
            self.assertIn(needle, joined)

    def test_validation_catches_a_rubric_that_grades_more_than_asked(self):
        """A narrow question with a three-point rubric marks a correct answer wrong."""
        pack = _pack(questions=[{"q": "主动词是哪一个词？",
                                 "rubric": "cano；人称；主语"}])
        errs = curriculum.validate(pack)
        self.assertTrue(any("收窄" in e for e in errs), errs)

    def test_validation_rejects_slash_in_a_rubric(self):
        """`/` is not a separator: the whole point would be compared as one string."""
        pack = _pack(questions=[{"q": "哪两件事？分别是什么？",
                                 "rubric": "A / B"}])
        errs = curriculum.validate(pack)
        self.assertTrue(any("不是评分点分隔符" in e for e in errs), errs)

    def test_validation_accepts_an_expected_answer(self):
        ok = _pack(questions=[{"q": "主动词是哪个词？", "rubric": "cano",
                               "expected": "cano"}])
        self.assertEqual(curriculum.validate(ok), [])
        bad = _pack(questions=[{"q": "主动词是哪个词？", "rubric": "cano",
                                "expected": 1}])
        self.assertTrue(any("expected" in e for e in curriculum.validate(bad)))

    def test_validation_accepts_glosses_and_catches_bad_ones(self):
        ok = _pack(glosses=[{"headword": "arma", "gloss": "武器"},
                            {"headword": "cano", "gloss": "歌唱"}])
        self.assertEqual(curriculum.validate(ok), [])
        bad = _pack(glosses=[{"headword": "", "gloss": "x"},
                             {"headword": "arma", "gloss": ""},
                             {"headword": "arma", "gloss": "武器"}])
        joined = " | ".join(curriculum.validate(bad))
        for needle in ("glosses[0].headword", "glosses[1].gloss", "duplicates"):
            self.assertIn(needle, joined)
        self.assertTrue(any("glosses must be a list" in e for e in
                            curriculum.validate(_pack(glosses={"arma": "武器"}))))

    def test_lesson_returns_glosses_without_lexicon_lookup(self):
        d = self._dir_with({"a.json": _pack(glosses=[
            {"headword": "arma", "gloss": "武器"},
            {"headword": "cano", "gloss": "歌唱"}])})
        config.CURRICULUM = d
        out = curriculum.lesson("demo-lesson")
        self.assertEqual([g["headword"] for g in out["glosses"]], ["arma", "cano"])
        self.assertEqual(out["glosses"][0]["gloss"], "武器")

    def test_endpoints_serve_the_catalog_and_one_lesson(self):
        from fastapi import HTTPException
        from app import main
        d = self._dir_with({"a.json": _pack()})
        config.CURRICULUM = d
        cat = main.v1_curriculum()
        self.assertEqual(len(cat["lessons"]), 1)
        one = main.v1_curriculum_lesson("demo-lesson")
        self.assertEqual(one["lesson_id"], "demo-lesson")
        with self.assertRaises(HTTPException) as ctx:
            main.v1_curriculum_lesson("absent")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_state_init_imports_lesson_review_cards(self):
        """Binding a lesson imports its review_cards exactly once."""
        from app import learner, main
        if not learner._SCHED:
            self.skipTest("fsrs not installed")
        d = self._dir_with({"a.json": _pack()})
        config.CURRICULUM = d
        state = TemporaryDirectory()
        self.addCleanup(lambda: state.__exit__(None, None, None))
        old_state = config.STATE_DB
        config.STATE_DB = os.path.join(state.name, "state.db")
        self.addCleanup(lambda: setattr(config, "STATE_DB", old_state))

        body = main.StateInitIn(session_id="s-lex", lesson="demo-lesson")
        first = main.state_init(body)
        self.assertEqual(first["lesson"], "demo-lesson")
        self.assertEqual([c["term"] for c in first["cards"]["added"]], ["arma"])
        self.assertEqual(first["cards"]["skipped"], 0)
        second = main.state_init(body)
        self.assertEqual(second["cards"]["added"], [])
        self.assertEqual(second["cards"]["skipped"], 1)


if __name__ == "__main__":
    unittest.main()
