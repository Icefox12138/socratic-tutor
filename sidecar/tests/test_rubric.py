"""Rubric scope: a question must ask for as many things as the grader grades."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import rubric  # noqa: E402


class TestRubric(unittest.TestCase):
    def test_points_use_the_evaluator_separators(self):
        self.assertEqual(rubric.points("cano；人称；主语"), ["cano", "人称", "主语"])
        self.assertEqual(rubric.points("a,b;c|d"), ["a", "b", "c", "d"])
        self.assertEqual(rubric.points(["a", " b ", ""]), ["a", "b"])
        self.assertEqual(rubric.points(""), [])

    def test_asks_count_question_marks_and_imperatives(self):
        self.assertEqual(rubric.asks("主动词是哪一个词？"), 1)
        self.assertEqual(rubric.asks("是什么格？说明搭配。"), 2)
        self.assertEqual(rubric.asks("请分别说出两件事"), 2)
        self.assertEqual(rubric.asks("请至少说出两件"), 2)
        self.assertGreaterEqual(rubric.asks(""), 1)

    def test_a_joined_interrogative_counts_as_a_second_ask(self):
        """`canō 是第几人称、什么数？` asks two things in one sentence (D8 P1-7)."""
        self.assertEqual(rubric.asks("canō 是第几人称、什么数？"), 2)
        self.assertEqual(rubric.asks("它是什么格、什么数？"), 2)
        # "哪个词" is not joined to another clause: still one ask
        self.assertEqual(rubric.asks("第 1 行的主动词是哪个词？"), 1)
        self.assertEqual(
            rubric.warnings("canō 是第几人称、什么数？", "第一人称；单数"), [])

    def test_slash_is_reported(self):
        warns = rubric.warnings("哪两件事？分别是什么？", "A / B")
        self.assertTrue(any("不是评分点分隔符" in w for w in warns), warns)

    def test_a_question_that_asks_less_than_it_grades_is_reported(self):
        warns = rubric.warnings("主动词是哪一个词？", "cano；人称；主语")
        self.assertEqual(len(warns), 1)
        self.assertIn("收窄", warns[0])

    def test_a_comma_inside_one_point_is_reported(self):
        """D10: round 4 got three scope warnings from commas inside one point."""
        warns = rubric.warnings(
            "fertur 与 coluisse 合起来应该怎样理解？",
            "fertur 加完成不定式表传闻，即“据说朱诺曾珍爱（迦太基）”")
        self.assertEqual(len(warns), 1)
        self.assertIn("收窄", warns[0])
        self.assertIn("分隔符", warns[0])
        self.assertIn("逗号", warns[0])
        # The same point without the comma is one graded unit: quiet.
        self.assertEqual(rubric.warnings(
            "fertur 与 coluisse 合起来应该怎样理解？",
            "fertur 加完成不定式表传闻（即“据说朱诺曾珍爱迦太基”）"), [])

    def test_a_matched_rubric_is_quiet(self):
        self.assertEqual(rubric.warnings("是什么格？与哪个词搭配？",
                                         "夺格；与 profugus 搭配"), [])
        self.assertEqual(rubric.warnings("哪个词？", "cano"), [])


if __name__ == "__main__":
    unittest.main()
