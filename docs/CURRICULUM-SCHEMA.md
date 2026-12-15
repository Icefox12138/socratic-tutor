# Curriculum schema v1（课程包契约）

> 引擎**不发布课程**。它发布这份契约与 `GET /v1/curriculum` 端点：任何人把课程写成 JSON 放进 `SOCRATIC_CURRICULUM` 指向的目录，引擎即可消费。发布者只维护契约与引擎。

## 1. 存储位置

- 环境变量 `SOCRATIC_CURRICULUM`（默认 `<repo>/curriculum`），目录下每个 **`*.json` = 一课**。
- 一篇课程 = `line（语种线）→ course → unit → lesson`；MVP 不做 course 层文件，用 `line + unit + lesson` 字段表达顺序。

## 2. 一课的最小形状

```json
{
  "schema": 1,
  "lesson_id": "latin-vergil-1-01",
  "line": "latin",
  "title": "Aeneid I.1–11",
  "unit": 1,
  "lesson": 1,
  "passage": {"source": "demo", "book": "synthetic-book.pdf",
              "page_start": 1, "page_end": 2},
  "background": "本课目标与背景（可空字符串）",
  "worked_example": "预习阶段用的例子/示范（可选）",
  "vocab": [{"headword": "arma", "lang": "latin", "gloss": "武器"}],
  "glosses": [{"headword": "arma", "gloss": "武器"}, {"headword": "cano", "gloss": "歌唱"}],
  "grammar": [{"scheme": "grammar", "section": "§419", "note": "独立夺格"}],
  "questions": [{"q": "…", "rubric": "…",
                 "answer_loc": {"source": "demo", "book": "synthetic-book.pdf", "page": 2}}],
  "review_cards": [{"term": "arma", "definition": "武器"}]
}
```

### 字段规则（`scripts/curriculum_check.py` 的 `curriculum.validate`）

> `worked_example` / `grammar[]` 元素目前**仅按约定**写入、不做强校验（`validate` 只检查
> `grammar` 是 list）；`lesson_id` 唯一性由发布方保证，工具逐个文件校验、不检查跨文件唯一。

| 字段 | 必填 | 规则 |
|---|---|---|
| `schema` | 是 | 必须为 `1` |
| `lesson_id` | 是 | `[a-z0-9][a-z0-9._-]{0,63}`；全局唯一（约定，工具不检查） |
| `line` / `title` | 是 | 非空字符串 |
| `unit` / `lesson` | 是 | 整数 ≥ 1（用于排序与目录展示） |
| `passage` | 是 | `source`、`book` 非空；`page_start` ≥ 1 且 ≤ `page_end` |
| `background` | 是（可空串） | 字符串；预习阶段的讲解文案 |
| `worked_example` | 否 | 字符串（仅约定，不校验）；预习阶段的一个示范 |
| `vocab[]` | 否 | 每项 `headword` 非空；`lang` 可选；带 lexicon.db 时解析出词条（5–8 个关键词，供复习卡/词条卡） |
| `glosses[]` | 否 | 选文**逐词释义**（v0.1.4 起，可选）：每项 `headword` 非空且不重复、`gloss` 非空；**不查 lexicon.db**；按原文出现顺序写；进 `lessonText` 注入，要求导师先给词义再讲形态/句法（见 §2.1） |
| `grammar[]` | 否 | `{scheme, section}`（元素仅约定，不校验）；数据入库后由 `/v1/lexicon?area=grammar` 解析 |
| `questions[]` | 是 | 至少 1 条，每条 `q` 非空；`answer_loc` 用于引用锚点 |
| `review_cards[]` | 是 | 至少 1 条，每条 `term` 非空；SUMMARY 时写入 FSRS 卡片 |

### `questions[].rubric` 与 `questions[].expected`（v0.3.5 起强校验）

`rubric` 是**评分点列表**，用 `,` `，` `;` `；` `|` 分隔；规则判定要求命中 ≥80% 的点才
算 correct（旁注：`/` **不是**分隔符，写进去会被当成字面文本，整条 rubric 永远无法命中，
校验会报错）。因此校验器强制一条**同粒度规则**：

> rubric 的评分点数 ≤ 问题的要求数
> （要求数 = `？` 数 + 说明/指出/说出/写出/列出/举出/概括/比较/解释/判断/回答/翻译 等
> 祈使词数 + "分别"/"各自"/"至少两件"这类补充标记数，至少为 1）。

问题只问一件事却给三个评分点，会让答对的学生只命中 1/3 → 被判 wrong；这正是
`review/D7-ANSWER-JUDGE.md` 记录的真实故障。校验器报错时会直接给出"收窄 rubric，或把
问题改成多项"的提示。修正方式二选一：

1. 把问题写成多项（每个 `？` 对应一个评分点）；
2. 把 rubric 收窄到本题真正要的那几项——单 token 题也可以只写一个点。

`expected`（可选，字符串）是单 token 题的快捷通道：判定器先做**忽略变音符与全半角**的
精确匹配，命中即 correct，再回落到 rubric。适合 `canō` / `cano` 这类标音分歧；也可以用
`A|B` 列出多个可接受答案（命中任一即 correct）——例如答"词形"或答"术语"都算对：

```json
{"q": "第 1 行的主动词是哪个词？", "rubric": "cano", "expected": "cano"}
{"q": "这一句的主语由词的哪一部分表达？", "rubric": "词尾", "expected": "词尾|-ō"}
```

### 2.1 逐词释义 `glosses`（v0.1.4 起，D9）

`vocab` 是 5–8 个"本课关键词"（会解析词典词条、进复习卡）；`glosses` 是**整段选文的逐词释义表**（自写中文短义，按原文顺序，不查词典），用于解决"导师只讲性数格/句法、不讲生词词义"的问题：

- 课程插件注入的 `【当前课】` 块会把 `glosses` 压成一行 `词义表（先给词义再讲形态/句法；表外生词用 lexicon_lookup 查词形…）：word=义；…`；该块在每回合第一步注入一次，所以 `glosses` 要短（每条 ≤ 24 个汉字）。
- 导师章程（persona 规则 14）要求：**先逐词给释义，再讲形态/句法**；词义表外的生词先用 `lexicon_lookup` 查（支持长音符/变格形/`-que`/`-ve`/`-ne`），查不到就说「词条未收」，不得编造。
- 校验（`curriculum.validate`）：`glosses` 必须是 list；每项 `headword` 非空且**同一课不重复**（大小写不敏感）；`gloss` 非空。可以没有 `glosses`（旧课程包兼容，注入会退回"生词讲解"提示行）。

## 3. 引擎如何使用

1. `GET /v1/curriculum` → 目录（按 `line/unit/lesson` 排序）；
2. `GET /v1/curriculum/{lesson_id}` → 完整一课（`vocab` 已解析出 lexicon 词条，缺库时 `entry: null`；`glosses` 原样返回）；
3. 会话：`POST /v1/state/init` 带 `lesson`、`learn`（预习）、`review`（复习）；
   - `learn=true`：DIAGNOSE 后插入 **LEARN** 阶段（讲解 + worked example + 让学习者回讲），`learn_done` 后进 PLAN；
   - `review=true`：从 **REVIEW** 阶段开场（宿主从 `/v1/cards/due` 取到期卡），`review_done` 后进 DIAGNOSE；
4. 校验：`python scripts/curriculum_check.py --dir <目录>`。

## 4. 版权边界

课程引用的 `passage` 是**书库相对路径**：课程包本身可自由分发（JSON + 文案），但被引的页图/文本是否可分发取决于书源。公开课程请只用公版或合成样张（见 `samples/curriculum/demo-five-page-types.json`）。
