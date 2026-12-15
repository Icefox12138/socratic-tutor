"""`POST /v1/state/step`: the grading key comes from the state, not from answer.

D8 P1-6: a tutor could pass `rubric`/`expected` on the `answer` event and loosen
the key after seeing the learner's text (turn 14 of the dogfood round). `asked`
is now also allowed in TRANSFER, so the transfer question can be recorded
properly instead of being smuggled in on the answer event.

D9: `asked` is also allowed in WAIT, so a question that came back with a scope
`warnings` can be re-registered with a corrected rubric/expected through the
normal tool call (the dogfood tutor edited state.db + replayed instead).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _tmp import TemporaryDirectory  # noqa: E402
from app import config, main  # noqa: E402


class TestStateStep(unittest.TestCase):
    def setUp(self):
        self.old_state = config.STATE_DB
        self.tmp = TemporaryDirectory()
        config.STATE_DB = os.path.join(self.tmp.name, "state.db")
        self.addCleanup(self._restore)
        self.sid = "s-step"

    def _restore(self):
        config.STATE_DB = self.old_state
        main._SESSIONS.pop(self.sid, None)

    def _init(self):
        main.state_init(main.StateInitIn(session_id=self.sid, goal="g", concept="c"))
        for event in ("confirm_goal", "diagnosed", "plan_ready"):
            main.state_step(main.StateStepIn(session_id=self.sid, event=event))

    def _asked(self, question, rubric="cano"):
        return main.state_step(main.StateStepIn(
            session_id=self.sid, event="asked", text=question, rubric=rubric))

    def _answer(self, text, **kw):
        return main.state_step(main.StateStepIn(
            session_id=self.sid, event="answer", text=text, **kw))

    def test_answer_ignores_a_rubric_override(self):
        self._init()
        self._asked("主动词是哪一个词？", "cano")
        out = self._answer("amo", rubric="amo")
        self.assertEqual(out["state"]["history"][-1]["result"], "wrong")
        self.assertTrue(any("rubric" in w for w in out.get("warnings", [])),
                        out.get("warnings"))

    def test_answer_ignores_an_expected_override(self):
        self._init()
        self._asked("主语由词的哪一部分表达？", "词尾")
        out = self._answer("性数格", expected="性数格")
        self.assertEqual(out["state"]["history"][-1]["result"], "wrong")
        self.assertTrue(any("expected" in w for w in out.get("warnings", [])),
                        out.get("warnings"))

    def test_expected_alternatives_accept_either_form(self):
        self._init()
        main.state_step(main.StateStepIn(
            session_id=self.sid, event="asked", text="主语由词的哪一部分表达？",
            rubric="词尾", expected="词尾|-ō"))
        out = self._answer("-ō，canō精确含义为“我唱”")
        self.assertEqual(out["state"]["history"][-1]["result"], "correct")
        self.assertEqual(out["state"]["phase"], "ADVANCE")

    def test_transfer_question_is_recorded_through_asked(self):
        self._init()
        self._asked("主动词是哪一个词？", "cano")
        self._answer("cano")                      # correct #1 -> ADVANCE
        main.state_step(main.StateStepIn(session_id=self.sid, event="next"))
        self._asked("fātō 是什么格？", "夺格")
        self._answer("原因夺格")                  # correct #2 -> ADVANCE
        r = main.state_step(main.StateStepIn(session_id=self.sid, event="next"))
        self.assertEqual(r["state"]["phase"], "TRANSFER")
        self.assertIn("asked", r["allowed_events"])
        # "是第几人称、什么数？" is two asks joined by 、: two points are in scope.
        r = self._asked("vēnit 是第几人称、什么数？", "第三人称；单数")
        self.assertEqual(r["state"]["phase"], "WAIT")
        self.assertNotIn("warnings", r)
        self.assertEqual(r["state"]["question"], "vēnit 是第几人称、什么数？")
        self.assertEqual(r["state"]["rubric"], "第三人称；单数")
        r = self._answer("第三人称单数")
        self.assertEqual(r["state"]["phase"], "ADVANCE")
        self.assertEqual(r["state"]["history"][-1]["result"], "correct")

    def test_a_scope_warning_lives_in_the_state_and_summary(self):
        self._init()
        r = self._asked("主动词是哪一个词？", "cano；人称；主语")
        self.assertTrue(r["state"]["scope_warning"])
        self.assertIn("收窄", r["state"]["scope_warning"])
        self.assertIn("注意=", r["summary"])
        # a later, well-scoped question clears it — re-asking is allowed in
        # WAIT, so the warning can be fixed with a normal tool call (D9: the
        # dogfood tutor could not re-ask and edited state.db instead).
        self.assertIn("asked", r["allowed_events"])
        r = self._asked("是什么格？与哪个词搭配？", "夺格；与 profugus 搭配")
        self.assertEqual(r["state"]["phase"], "WAIT")
        self.assertEqual(r["state"]["scope_warning"], "")
        self.assertNotIn("注意=", r["summary"])

    def test_reasking_in_wait_replaces_the_question_without_consuming_an_attempt(self):
        self._init()
        r = self._asked("第 8–11 行第一个间接疑问是什么？", "哪一种神意/哪一位神被冒犯")
        self.assertIn("warnings", r)
        self.assertIn("asked", r["allowed_events"])
        # the tutor fixes the rubric/expected and re-issues asked (no phase hack)
        r = main.state_step(main.StateStepIn(
            session_id=self.sid, event="asked",
            text="第 8–11 行第一个间接疑问问的是什么？",
            rubric="哪一种神意被冒犯",
            expected="哪一种神意被冒犯|哪一位神被冒犯|哪位神被冒犯"))
        self.assertNotIn("warnings", r)
        self.assertEqual(r["state"]["question"], "第 8–11 行第一个间接疑问问的是什么？")
        self.assertEqual(r["state"]["rubric"], "哪一种神意被冒犯")
        self.assertEqual(r["state"]["expected"], "哪一种神意被冒犯|哪一位神被冒犯|哪位神被冒犯")
        self.assertEqual(r["state"]["attempts"], 0)
        out = self._answer("哪一位神被冒犯")
        self.assertEqual(out["state"]["history"][-1]["result"], "correct")
        self.assertEqual(out["state"]["attempts"], 1)

    def test_replay_rebuilds_the_scope_warning(self):
        self._init()
        self._asked("主动词是哪一个词？", "cano；人称；主语")
        # a restart drops the in-memory session; the state is replayed from events
        main._SESSIONS.pop(self.sid, None)
        state = main.state_get(self.sid)
        self.assertIn("收窄", state["state"]["scope_warning"])
        self.assertIn("注意=", state["summary"])


if __name__ == "__main__":
    unittest.main()
