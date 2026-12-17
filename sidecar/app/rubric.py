"""Rubric scope: what a question asks for versus what the grader must see.

A rubric is a list of AND-points separated by ``,``, ``，``, ``;``, ``；`` or
``|``; the rule evaluator in `app/evaluator.py` needs 80% of them to call an
answer correct. A question that asks one thing while its rubric grades three
therefore guarantees false negatives — the learner answers correctly and still
scores 1/3. Packs and the state machine share this checker, so a mismatched
pack is caught when the course is written and a narrower re-ask is flagged at
the moment the tutor sets the question.
"""
import re

#: The same separators `evaluator._rubric_items` splits on.
SPLIT = re.compile(r"[,，;；|]")
#: Imperative verbs that each mark one thing the learner is asked to state.
ASK_VERBS = ("说明", "指出", "说出", "写出", "列出", "举出", "概括", "比较",
             "解释", "判断", "答出", "回答", "翻译")
#: "分别" / "各自" / "至少两件" add one more requirement even without a "？".
PART_MARK = re.compile(r"分别|各自|至少.{0,4}[两二三四五1-9]")
#: An interrogative joined to the previous clause with "、" or a comma:
#: "第几人称、什么数？" asks two things in one sentence (D8 P1-7).
JOINED_ASK = re.compile(r"[、，,;；]\s*(?:什么|哪|几|多少|为何|为什么|谁|是否|如何)")


def points(rubric):
    """The rubric as graded units (empty strings dropped)."""
    if not rubric:
        return []
    if isinstance(rubric, (list, tuple)):
        return [str(item).strip() for item in rubric if str(item).strip()]
    return [item.strip() for item in SPLIT.split(str(rubric)) if item.strip()]


def asks(question):
    """How many things the question text asks for, at least 1.

    Question marks plus one per imperative verb plus "分别/各自/至少两…" plus
    one per interrogative joined with "、"/"，" ("第几人称、什么数？" is two).
    Deliberately rough: it only has to notice that "主动词是哪一个词？" is one
    ask while "是什么格？表示什么关系？与哪个词搭配？" is three.
    """
    text = str(question or "")
    count = text.count("？") + text.count("?")
    count += sum(1 for verb in ASK_VERBS if verb in text)
    count += len(PART_MARK.findall(text))
    count += len(JOINED_ASK.findall(text))
    return max(1, count)


def warnings(question, rubric):
    """Problems that would make a correct answer score below the threshold."""
    out = []
    text = str(rubric or "")
    if "/" in text:
        out.append("rubric 里的 '/' 不是评分点分隔符，会被当成字面文本（整条都无法命中），"
                   "请改用 ； 分点")
    needed = len(points(rubric))
    allowed = asks(question)
    if needed > allowed:
        out.append("问题只有 %d 个要求，rubric 却有 %d 个评分点（, ， ; ； | 都是分隔符）："
                   "请把 rubric 收窄到本题要的那几项，或把问题改成多项；"
                   "单个评分点内不要用逗号，改用顿号、括号或换句式" % (allowed, needed))
    return out
