# SIDECAR-CONTRACT（插件与 sidecar 的边界）

这份文件是 `plugin-socratic` 与 `sidecar` 之间的**唯一契约**。任何实现只要满足下面**全部端点组**，插件就能工作；插件本身不假设 sidecar 是 Python、FastAPI，还是别的什么。

- 基础地址：`SOCRATIC_SIDECAR_URL`（默认 `http://127.0.0.1:8765`）或插件配置 `baseUrl`
- 鉴权：若 `SOCRATIC_TOKEN` 非空，接受两种头——
  `Authorization: Bearer <token>`（社区标准）或 `X-Sidecar-Token: <token>`（DSH 插件默认）。
  服务端未配置 token 时忽略鉴权；配置了 `SOCRATIC_REQUIRE_AUTH=1` 却无 token 时返回 503
- 自描述：`GET /openapi.json`（FastAPI 自动生成）与 `/docs` 无需鉴权，可直接当契约校验用
- 所有响应：`application/json`，错误体 `{"detail": "..."}` + 非 2xx
- 插件在每次工具调用前探测一次 `/health`（缓存 5 秒）；**探测失败时工具返回结构化错误，不抛异常**

## 1. 健康

```
GET /health -> 200 {"ok": true, "chunks": 167192, "bge": "ready", ...}
```

任何 2xx 视为可用；插件只关心可达性。

## 2. 检索

```
GET /v1/search?q=&view=&limit=&source=&lang=&book=&chapter=&document_id=&section=&scope=&session_id=&turn=&step=&call_id=
```

| 字段 | 说明 |
|---|---|
| `view` | `student` / `tutor`（服务端必须过滤 `answer_key`；v2 还会隐藏非 `text` 流） |
| `book` + `chapter` | 可选，把范围收窄到一个章回；扫描本返回 `mode: "page_only"` |
| `document_id` + `section` | v2 公开语料的范围收窄；`chapter` 是 `section` 的别名 |
| `source` | v1 是语料桶（`library`…），v2 是 `source_id`（`wikisource:zh`…） |
| `scope` | `auto`（默认，只查当前库）/ `all`（v1+v2 联邦）/ `routed`（按语言/覆盖路由到一个库，需两库路径） |
| `subject` + `doc_kind` | 可选，只在 `scope=all` 时影响命中哪条策略规则；回显 `policy_input` 与 `rule_cite`，便于区分"显式指定"与"兜底规则" |
| `session_id/turn/step/call_id` | 可选，服务端据此写引用流水 |

`citation` 里还会出现 `doc_kind` / `subject`（仅当 `book_meta.json` 覆盖该书）：
来源是 rag-build 产出的书级元数据，只对 `library` 语料生效，缺失时字段整体不出现。
`GET /v1/policy` 的 `book_meta` 段报告它的路径、条数与读取错误。

响应：

```json
{"query": "...", "view": "student", "schema": "v2", "mode": "fts-public",
 "results": [{"chunk_id": 1, "document_id": "wikisource:zh:史記/卷001",
              "source": "wikisource:zh", "book": "史記/卷001", "lang": "zh-classical",
              "page": null, "section": "黃帝", "stream": "text",
              "positions": {"char_start": 0, "char_end": 601}, "bbox": null,
              "text": "黃帝者……", "score": 0.8, "similarity": 0.8,
              "citation": {"scheme": "mediawiki", "locator": "《史記/卷001》黃帝（Wikisource rev 11133934）",
                           "url": "https://zh.wikisource.org/wiki/…?oldid=11133934#黃帝",
                           "image": null, "page_image": null,
                           "tier": "A", "tier_estimated": false, "role": "cite",
                           "policy_version": "bb263d1e4d64",
                           "license": "PD-old", "revision": "11133934"}}],
 "chapter": null, "took_ms": 12.3, "cached": false}
```

`citation.tier` 是可信度层级（`A` 校对文本 / `B` 原页渲染 / `C` OCR 文本 /
`D` 机器生成），由服务端引用策略决定：v2 按语料源查表，v1 的页级引用为 `B`
并带 `tier_estimated: true`（库内没有逐 chunk 的校对层元数据）。
`citation.role` 目前恒为 `cite`；`tier_estimated` 为真表示该层级是粗判而非实测。
`citation.policy_version` 是生效策略的内容哈希，见
[CITATION-POLICY-PLAN.md](CITATION-POLICY-PLAN.md)。

`mode` 取值：`fts` / `bge+rerank` / `page_only`（v1）、`fts-public` /
`bge+rerank-public`（v2；有 BGE 向量时是后者，否则自动退回 `fts-public`）、
`federated`（`scope=all`）、`routed`（`scope=routed`）。
`federated` 响应额外带 `schemas: ["v1","v2"]`，每条结果带 `schema`，
两库各取 `limit` 后按 RRF 合并；某库失败写 `errors`，另一库仍返回。
合并由引用策略决定，响应带 `merge: {mode, anchor, weights}`
（`mode` 默认 `rrf`，与历史行为逐位相同），每条结果的
`citation.role_in_answer` 为 `anchor` 或 `corroborating`——只标注，不改变顺序。
`routed` 只查一个库，响应带 `routed_to` / `route_reason` / `route_probe`。
详见 [FEDERATED-SEARCH.md](FEDERATED-SEARCH.md)。
v2 还可能带 `translated: true` 与
`translations: [{"lang":"greek","text":"…","source":"glossary|llm"}]`；
翻译只用于扩展检索，不是引用证据。v2 搜索默认还融合 grep/lemma，
响应带 `"lexical": {"grep": n, "lemma": n}`（`SOCRATIC_LEXICAL=off` 可关）。
插件对 `lang="page"` 与 `image_only=true` 有特殊渲染（页图卡）；v2 用 `citation.url`。

## 3. 片段 / 章回

```
GET /v1/chunks/{id}?view=student|tutor
GET /v1/chapter?source=&book=&q=卷3|第7回|标题片段   （或 ?page=50 反查）
```

`/v1/chapter` 返回 `{chapter, prev, next, pages}`，`page_image` 必须可直接 GET。

## 4. 页图

```
GET /v1/pages?source=&book=&page=&dpi=72..300[&bbox=x0,y0,x1,y1]
-> 200 image/png
```

v2（公开语料）没有页图：`citation.page_image` 为 `null`，用 `citation.url` 打开原文。

## 4b. 公开语料（schema v2）

```
GET /v1/sources
-> {"schema": "v2", "sources": [{"source_id","adapter","base_url","license",
                                 "redistribution","rate_limit", ...}]}

GET /v1/documents?source=&lang=&limit=&offset=
-> {"schema": "v2", "documents": [{"document_id","title","lang","license","chunks"}]}

GET /v1/documents/{document_id}
-> {"document_id","title","author","lang","license","canonical_url","scheme",
    "chunks": 28, "sections": [{"section","ord","chunks"}]}

GET /v1/verify?document_id=&quote=&section=&revision=
-> {"verified": true, "method": "text", "scheme": "mediawiki",
    "document_id": "...", "revision": "11133934", "chunks": 5, "reason": ""}
```

`document_id` 里可以含 `/`（如 `wikisource:zh:史記/卷001`），路径按 `:path` 转发。
给定 `revision` 时，索引里的 revision 不一致会直接 `verified=false`（reason 写明 mismatch）。
校对忽略变音符与全半角（`Arma virumque cano` 能核对到 `canō`，`θεὰ`=`θεά`）；**v1 库**没有
`locator_json`，`document_id` 按 `source:book` 解释：给了 `page` 就核对该页，否则核对整本书
（以前这里会 503 `no such column: locator_json`）。v1 的 `book`+`page` 写法不变。

## 4c. 词法通道（grep / lemma）

```
GET /v1/grep?q=&view=&limit=&source=&lang=&book=&document_id=&section=
GET /v1/lemma?q=&view=&limit=&source=&lang=&book=&document_id=&section=
```

- `grep`：精确子串（Unicode casefold + 变音符折叠），v1/v2 都可用；用于引文、人名、公式、标识符。
  原始 SQL 预筛是逐字符比较：查询没标长音（`cano`）而库里是 `canō` 时，若原始匹配为空
  会退回一次折叠扫描（按过滤后的行）；`match.start/end` 仍指向原文（含组合符）。
  已知局限：若原始匹配已有结果，不会再扫折叠变体（混合标音库里的同形词可能漏掉另一写法）。
- `lemma`：词形归并，**只支持 v2 干净文本**；v1 返回 400。
- 响应：

```json
{"query": "μῆνις", "view": "student", "schema": "v2", "mode": "lemma",
 "results": [{"chunk_id": 1, "document_id": "...", "section": "1.1",
              "citation": {"locator": "...", "url": "..."},
              "match": {"coverage": 1.0, "lemmas": ["μῆνις"], "exact": false}}],
 "took_ms": 3.2}
```

`grep` 的 `match` 是 `{start,end,snippet,count}`；`lemma` 的 `match` 是
`{coverage,lemmas,exact}`。两者都只返回 `visibility='tutor'` 的行；
v2 的 student 视图按**文档 `kind`** 决定可见 stream（见 RAG-DB-SCHEMA-V2 §4）。

## 4d. 词目查表（v2.1 索引 + v2.2 义项层）

```
GET /v1/lexicon?q=&lang=&area=dict|grammar&view=&limit=&entry_offset=&entry_limit=
                &sense_offset=&sense_limit=&sense_chars=&examples=&examples_per_sense=
```

- `area=dict`：`q` 是词形 → 先归并到词元，再按 `lexicon_headwords` 查表；
  **词形归一（0.3.6 起，D9）**按以下顺序尝试，每个 entry 带 `matched_by` 说明命中方式：
  1. 原始输入精确 `headword`（保证带重音的希腊词可直接查）；
  2. 折叠变音 + 小写后查 `lower(headword)`（`nūmine`→`numine`、`Mūsa`→`musa`、`Troiae`→`troiae`）；
     拉丁词再试 J/I 互换（`Iūnō`→`Juno`、`Iuppiter`→`Juppiter`）；
  3. 对**折叠后**形式跑 `simplemma`（`la`/`grc`）得到词元再查（`numine`→`numen`、`fateri`→…）；
     拉丁词元同样试 J/I；
  4. 以上都无结果时，剥后附词 `-que` / `-ve` / `-ne` 再走 2–3（`virumque`→`vir`、`quidve`→`quid`、
     `tantaene`→`tantus`）；
  5. 形态候选兜底（`matched_by:"candidate"`，排在词元结果之后）：`-is`→`stem+a`（`oris`→`ora`）、
     `-o`→`stem+um`（`latio`→`latium`）、`-ae`/`-am`/`-as`→`stem+a`、`-os`→`stem+us`；
  不再用「后缀剥离 + 取前 4 字符」的检索词干做词条匹配（它会把 `Mūsa` 命中成 `mus`、
     `colōnī` 命中成 `colo`、`deum` 命中成 `de`）。`simplemma` 自 0.3.6 起是核心依赖；
  - **交叉引用**：若顶层 `gloss` 是纯参见条目（`v. 1. quis` / `, ae, v. 1. Tros, A.` /
    `Part. and P. a., from doleo.`），条目带 `cross_ref: {headword, gloss}`（目标词条的一跳释义，
    目标不存在则不带；不覆盖原 `gloss`）；
- `area=grammar`：`q` 是 `§212` / `212`；A&G（拉丁）与 Smyth（希腊）**共用 § 编号**，
  裸 `§N` 返回两本书各自的节（各带自己的 citation/URL），前缀 `ag=212` / `smyth=212` /
  `smythp=2297` 指定一本（`smythp=` 是 Perseus 锚，与 §N 同号时作为别名去重）；
- **义项层（v2.2）**：词典库把 TEI 的每个 `<sense>` 存成一条 `chunks` 行
  （`entry_id` 分组、`section` = 义项号）。端点把它们作为 `senses[]` 返回，并给一条
  可读的 `gloss` 一行释义：

```
entry.gloss         一行释义（≤240 字符），gloss_source = tei|chunk|title|none
entry.senses[]      {n, level, gloss, gloss_source, text, text_chars, truncated,
                     examples?, examples_total?}
entry.senses_total / senses_truncated / next_sense_offset
```

  - `sense_offset`（默认 0）/ `sense_limit`（默认 8，≤50）按**义项**分页；
    `sense_chars`（默认 320）是每个义项 `text` 的字符窗口；
    `examples=true` 才下发 `<cit>` 例句（每义项 ≤ `examples_per_sense`，默认 2）；
  - 数据来源：可选的 `sense_meta(chunk_id, level, gloss, examples_json)` 表
    （`e7_parse.py` 新建库时写入，`e7_enrich.py` 给老库回填）。**没有该表也能用**：
    `gloss` 由 chunk 文本启发式截取、`level` 由义项号猜，`gloss_source` 标为 `chunk`；
  - 语法书条目 `senses` 恒为 `[]`，`gloss` = 节标题（`gloss_source: "title"`）；
- **重复词条折叠**：同一 `source` 下 headword 与正文（所有 sense 文本拼接后归一）
  完全相同的条目视为重复，只保留先出现的一个（homonym 最小），其余计数在响应的
  `duplicates_hidden` 里；正文不同的同名条目（真同形词，如 `in` 介词 / `in-` 前缀）
  照常全部返回。Perseus 拉丁 TEI 把 L&S/1879 收了**两份**（`lat.ls.perseus-eng1` 与
  `eng2` 有 51,564/51,596 个词条键相同），老库因此整部词典重复一遍；数据侧
  `e7_parse.py` 已按词条键 + 内容去重，这里的折叠是给存量库的兜底。
- `entry_offset` / `entry_limit`：按**字符**分页长词条正文（λόγος 约 24 KB，**旧字段，
  保留兼容**）；条目额外返回 `definition_offset` / `definition_total` /
  `definition_truncated` / `next_offset`，窗口到达结尾时 `truncated=false`；
- 返回：`{query, area, lang, available, streams, entries:[{headword, lemma, pos,
  homonym, entry_id, document_id, gloss, gloss_source, matched_by, cross_ref?,
  senses, senses_total, senses_truncated, next_sense_offset, definition,
  definition_offset, definition_total, definition_truncated, next_offset,
  locator, citation}], duplicates_hidden, reason}`；
- 降级：没有 `lexicon.db` → `reason:"no_lexicon"`；查不到 → `"not_found"`；
- **不做向量检索**：词条本身就是答案；`citation.tier` 为 A，`role` 为 `cite`。
- 契约的设计依据与实测见 `review/D6-LEXICON-CONTRACT.md`。

## 4e. 课程（框架化，schema v1）

```
GET /v1/curriculum -> {"lessons":[{"lesson_id","line","unit","lesson","title","passage","file"}]}
GET /v1/curriculum/{lesson_id} -> 完整一课（vocab 解析结果，缺库时 entry:null；glosses 原样返回；未知 id -> 404）
```

引擎**不发布课程**：`SOCRATIC_CURRICULUM` 指向一个装满 `*.json` 课程包的目录，
`python scripts/curriculum_check.py --dir <目录>` 校验语法。详见 [CURRICULUM-SCHEMA.md](CURRICULUM-SCHEMA.md)。

## 5. 计算

```
GET  /v1/compute/backends
POST /v1/compute {"expression": "...", "operation": "...", "variable": "x",
                  "point": "0", "backend": "auto|sympy|scipy|pint|control|wolfram|lean",
                  "target": "上界/目标单位", "data": {"num": [], "den": []}}
-> {"ok": true, "backend": "scipy", "engine_version": "...", "result": ...,
    "latex": "...", "numeric": ..., "details": ...,
    "verification": {"method": "quad_error", "ok": true, "error": ...},
    "cross_check": {"backend": "sympy", "value": ..., "difference": ...},
    "disputed": false,
    "sandbox": "audit-only",
    "credentials": {"backend": "...", "input_sha256": "...",
                    "assumptions": {...}, "verification": {...},
                    "sandbox": "audit-only", "generated_at": "..."}}
```

| backend | operations | 说明 |
|---|---|---|
| `sympy` | simplify/diff/integrate/solve/limit/value/latex/factor/expand | 符号；默认 |
| `scipy` | quad/minimize/root | 数值；`quad` 用 `point`/`target` 作上下界 |
| `pint` | convert | `expression="3 m"`, `target="ft"`；可选 |
| `control` | step | `data={"num":[1],"den":[1,2,1]}`；可选 |
| `wolfram` | eval | 需 `wolframscript` + `SOCRATIC_COMPUTE_EXTERNAL=1` |
| `lean` | check | 需 `lean`/`lake` + `SOCRATIC_COMPUTE_EXTERNAL=1` |

- 不可用后端返回 **503** `{"code":"backend_unavailable","detail":...,"backends":...}`，
  不返回假结果。
- `auto` 按 operation 推断后端；未知 operation/backend 返回 400。
- SymPy/SciPy/pint 仍做表达式黑名单校验；Wolfram/Lean 是外部代码，默认关闭。
- 本地后端在**可 kill 的子进程 worker** 中执行；worker 使用 **audit-only** 沙箱
  （仅审计钩子，非 OS 隔离；禁 socket/子进程、只写 per-run temp）。
  `credentials` 带 `input_sha256/assumptions/verification/sandbox`；SciPy quad
  会用 SymPy 积分 cross-check，超差标 `disputed: true`。
- `GET /v1/compute/backends` 返回每个后端的 `available/version/operations/install`
  以及 `sandbox` 状态。

## 5b. 引用策略与通道（只读）

```
GET  /v1/policy        -> {"version","tiers","sources","channels","education","book_meta",...}
GET  /v1/channels      -> {"channels":[...]}
POST /v1/policy/reload -> 重新加载 YAML 策略
```

`version` 是生效策略的内容哈希（与 `citation.policy_version` 同值）；`book_meta`
段报告书级元数据的路径、条数与读取错误。插件卡片直接依赖这三个端点（PolicyCard
读 `/v1/policy` 与 `/v1/channels`），实现方必须提供。详见
[CITATION-POLICY.md](CITATION-POLICY.md)。

## 6. 教学状态机

```
POST /v1/state/init {"session_id","goal","concept","lang","learn?","review?","lesson?"}
POST /v1/state/step {"session_id","event","result?","text?","rubric?","expected?"}
GET  /v1/state/{session_id}
GET  /v1/state/{session_id}/events
POST /v1/state/{session_id}/replay
```

`step` 返回 `{state, action: {kind, phase, hint, instruction}, summary, allowed_events}`；`summary` 会被插件注入到下一轮上下文。
`action` / 顶层可能带 `warnings`（见下）。

**判定的两条硬规则（v0.3.5 起）**：

- `answer` 的规则判定忽略变音符：`canō` / `cano`、`Ītaliam` / `Italiam`、`θεὰ` / `θεά`、
  全角 `ｃａｎｏ` 都视为同一答案（NFKC + 去组合符 + casefold）。之前只做小写与去空白，
  标音文本（Steadman 全篇标长音）的学生答对也会被判 0 命中。
- `rubric` 是**评分点**列表（用 `,，;；|` 分隔），规则判定要求命中 ≥80% 才算 correct。
  因此**问题问几件、rubric 给几个点**必须一致：`asked` 事件里若 rubric 的点数多于问题
  的要求数（`？` 数 + 说明/指出/说出/… 等祈使词 + 分别/至少两… + "、什么/哪/几…" 这类
  并列疑问），响应会带
  `warnings: [...]`，`action.instruction` 里也会提示"收窄 rubric 或把问题改成多项"。
  警告同时写进 `state.scope_warning` 并出现在 `summary` 的 `注意=…` 里，下一次 `asked`
  改对后清零——不依赖 tutor 记住上一步的警告（v0.3.6）。
  `expected` 是单 token 题的快捷通道（先于 rubric 做忽略变音符的精确匹配）；可写
  `A|B` 列出多个可接受答案（如 `词尾|-ō`），命中任一即 correct（v0.3.6）。
- **评分键只在 `asked` 时设定**：`answer` 事件里带的 `rubric` / `expected` 会被忽略，
  若与状态里的不同会在响应 `warnings` 里说明（tutor 不能在看到学生答案后放宽评分键）。
  `asked` 在 `ASK` / `WAIT` / `HINT` / `TRANSFER` 四个阶段都允许，迁移题也要先 `asked`
  记录问题与 rubric 再等回答（v0.3.6）；**在 `WAIT` 里重发 `asked`** 用来在 `warnings`
  之后修正问题/rubric/expected（不消耗尝试数，学生尚未作答），不必也不应该手改
  `state.db`（D9：第三轮 dogfood 里 tutor 曾直接 `UPDATE state_events` + `replay` 绕过）。
  `WAIT` 的 `allowed_events` 是 `answer / asked / hint_request / stop`。
- `result` 字段保留给人工测试/宿主直接推进；插件的 `socratic_step` 工具不暴露它（判定由
  sidecar 做）。

`/v1/state/init` 的三个可选字段（v0.3.0 起）：`learn: true` 在 DIAGNOSE 之后插入
LEARN 阶段（讲解 + worked example + 回讲）；`review: true` 从 REVIEW 阶段开场
（宿主先取 `/v1/cards/due`）；`lesson` 指定课程包 `lesson_id`。两者默认 `false`，
不传时行为与旧版逐位相同。详见 [CURRICULUM-SCHEMA.md](CURRICULUM-SCHEMA.md)。

传了 `lesson` 时（v0.3.2 起），响应额外带 `lesson` 与 `cards`：引擎把该课
`review_cards` 导入 FSRS 队列（按 term 去重，重复 init 不会重复入队），
`cards: {"added":[{id,term}],"skipped":n}`。课程包声明卡片、引擎只导入，不自行造卡；
未装 `fsrs`（extra `cards`）时 `cards: {"error":"fsrs not installed"}`，init 本身不受影响。

## 6b. 学习者模型 / 章回辅助

```
GET  /v1/cards/due?limit=20      -> {"cards":[...]}
POST /v1/cards                   {"term","definition","lang"}
POST /v1/cards/{card_id}/review  {"rating"}
GET  /v1/mastery[/{concept}]     -> {"mastery":[...]} / 单个概念
GET  /v1/books                   -> {"books":[...]}（v2 库额外带 documents）
GET  /v1/toc?source=&book=       -> {"source","book","pages","chapters"}
```

`/v1/cards/due` 是 REVIEW 阶段的入口；`/v1/books` 与 `/v1/toc` 同时是 §11 契约探针的
检查项；`/v1/mastery` 供内嵌教学台显示掌握度。

## 7. 判定 / 自检

```
POST /v1/critic {"text","hint_level","has_citation"}
POST /v1/critic/rewrite {"text"}
POST /v1/critic/citation {"text","mode"}
POST /v1/critic/leak {"text","hint_level","mode"}
```

## 8. 引用流水

```
GET /v1/citations/{session_id}?turn=&limit=
-> {"citations": [{"id","locator","lang","snippet","page_image",
                   "document_id","scheme","url",
                   "tier","tier_estimated","role","role_in_answer",
                   "policy_version", ...}]}
```

turnTail 卡片只读这个端点。

`tier` / `tier_estimated` 是引用层级（见 §5），`role` 恒为 `cite`，
`role_in_answer` 为 `anchor`（该 catalogue 是本次锚点）或 `corroborating`，
`policy_version` 是写入该行时的策略哈希。历史行（这些列加入之前）为 `NULL`——
插件应把 `NULL` 当作"未知"而不是 `unknown` 层级，两者语义不同。


## 9. 复盘

```
POST /v1/review {"session_id","state?","answers?","record?"}
-> {"claims": [...], "summary": {...}, "practice": [...], "digest"}
```

---

## 10. 兼容字段（社区对齐）

每条 result 同时给原生字段与社区通用别名，方便把 RAGFlow/Onyx 的客户端接过来：

| 字段 | 值 |
|---|---|
| `document_id` | `<source>:<book>` |
| `page` | 页码（原生） |
| `similarity` | 与 `score` 同值 |
| `positions` / `bbox` | `null`（本实现是页级 chunk，没有块级坐标） |

`citation.document_id` 也同步给出。

## 10b. 计算后端

`/v1/compute` 与 `/v1/compute/backends` 的实现来自独立包 **calcbox**（MIT）。请求与响应字段不变；
`sandbox` 恒为 `audit-only`（仅审计钩子，非 OS 隔离）。契约权威版在 calcbox 仓库的 `docs/CONTRACT.md`
（当前为 README 的 Contract 一节）。

## 11. 契约探针

```bash
python scripts/contract_check.py --base http://127.0.0.1:8765 [--token X] [--expect-auth]
```

9 项检查：openapi、必需端点、health、search、result shape、page image、books、toc、chapter；`--expect-auth` 再加一条"无 token 必须 401"。
v2 库会把 page image 换成 `citation scheme` / `citation url` / `sources` 三项检查。
若服务暴露 `/v1/grep` / `/v1/lemma`，会额外探测（旧服务自动跳过）；若暴露 `/v1/compute/backends`，另测六后端状态。
退出码 0 表示"插件/MCP 可用"。

## 12. MCP 包装

`packages/socratic-mcp` 把同一组能力暴露成 MCP tools（`kb_search` / `kb_lexical` / `kb_read` / `chapter_lookup` / `review_session` / `socratic_state` / `socratic_health`，共 7 个），任何 MCP host 可直接接入，不必实现本契约的 HTTP 细节。
`kb_search` 透传 `source` / `lang` / `book` / `chapter`，v2 另接受 `document_id` / `section`。

---

## 降级契约

| 情况 | 插件行为 |
|---|---|
| `/health` 不可达 | 所有需要 sidecar 的工具返回 `{"ok":false,"error":"sidecar_unreachable","tool":...,"hint":...}` |
| 工具返回非 2xx | 原样透传状态与响应体（`{"ok":false,"status":500,"body":{...}}`） |
| `socratic_health` | 永远执行，返回 `{"reachable": false, "base": ...}` |
| 流式拦截 | 只在有教学工具参与的请求上启用（`kb_*`/`socratic_*`/`cite_verify`） |

## 参考实现

`sidecar/` 是本契约的参考实现（FastAPI + SQLite + pypdfium2；页图渲染用 BSD-3-Clause 的 pypdfium2，不用 AGPL 的 PyMuPDF）。实现自己的 sidecar 只需满足上表；不需要 Python。
