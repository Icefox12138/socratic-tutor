# 项目当前状态（canonical）

> 快照日期 **2026-12-17**（PyPI 发布已自动化：`publish-pypi.yml`；`classics-index` 0.1.4 / `socratic-mcp` 0.2.1 已发布）。**最后核对：2026-12-17，`ci` 绿；sidecar 0.3.7 / `dsh-socratic` 0.5.6 / `dsh-socratic-persona` 0.1.4 / `dsh-socratic-curriculum` 0.1.5 / `dsh-socratic-preset` 0.1.1 已发布（D10 修复）。** 历史报告保留原始结论；与旧文档冲突时，以本文件 + [USER-GUIDE.md](USER-GUIDE.md) 为准。

| 项 | 值 |
|---|---|
| 仓库位置 | **`D:\Guo-Code\classics\socratic-tutor`**（2026-11-23 与 library/models/rag-build/calcbox 一并归入 `classics\`；历史文档里的旧路径为当时快照） |
| 范围 | **教学运行时**：sidecar + 四个 DSH 插件（工具 / 人格 / 课程 / 教学 preset）+ MCP + 章回索引器 + 发布工作流 |
| 不含 | OCR / 解析 / 切块 / 向量化 / RAG 库构建 → 私有工程 `rag-build`（见 [SPLIT-PLAN.md](SPLIT-PLAN.md)） |
| 数据 | 外部：符合 [RAG-DB-SCHEMA.md](RAG-DB-SCHEMA.md)（私有 PDF）或 [RAG-DB-SCHEMA-V2.md](RAG-DB-SCHEMA-V2.md)（公开语料，**v2.1**：`documents.kind` / 扩 stream / `lexicon_headwords`；**v2.2** 增量：可选 `sense_meta` 义项层）的库；`book_meta.json` 可选 |
| 发布 | npm **`dsh-socratic` 0.5.6**、**`dsh-socratic-persona` 0.1.4**、**`dsh-socratic-curriculum` 0.1.5**、**`dsh-socratic-preset` 0.1.1**（OIDC trusted publishing，带 SLSA provenance；persona/curriculum/preset 0.1.4/0.1.5/0.1.1 于 2026-12-17 发布，D10 修复；`engines.dsh` 起支持 0.3.0-rc.1）；PyPI **`classics-index` 0.1.4**、**`socratic-mcp` 0.2.1**、**`socratic-sidecar` 0.3.7**（tag 驱动 `publish-pypi.yml`，OIDC trusted publishing，带 attestations；0.3.7 于 2026-12-17 发布，D10 修复）；`dsh-socratic-preset` 0.0.1/0.0.0-stage 为一次性 bootstrap 占位（非发布）；`calcbox` 0.4.0（独立仓库，2026-11-23 发布，mcp extra 收紧到 `mcp>=2`；sidecar 依赖 `calcbox>=0.3,<0.5`） |
| 插件形态 | **四个 bundle**：工具包（16 工具 + 卡片）、人脑包（16 规则章程 / 每步摘要 / 流改写；D10 分块 LEARN）、课程层（`glosses` 词义表注入，D10 标记备查/分块）、教学 preset（默认 `socratic`，无 `read/grep/pwsh` 等编码工具、无 Computer Use `cua_run_code`；只装专用教学 profile）。desktop 只装工具，`tutor` / `web` 两个都装 |
| DSH 兼容 | 运行时实测 **0.2.2-rc.2 / rc.5**、**0.3.0-rc.3**（D10 第四轮 dogfood，`socratic` preset）；**0.3.0-rc.1** 已完成源码级审计（接口逐条比对，见 `review/D3-DSH-0.3-COMPAT.md`）；`engines.dsh` = `>=0.2.1-rc.2 <0.3.0-0 \|\| >=0.2.2-rc.2 <0.3.0-0 \|\| >=0.3.0-rc.1 <0.4.0-0`（2026-12-14 起放行 0.3 线） |
| 引用策略 | **M0–M5 消费端全部落地** + **词典/语法规则**：`/v1/policy`、`/v1/channels`、`/v1/policy/reload`；页图根由通道表派生；`tier`/`tier_estimated` 查表；`scope=all` 支持 `rrf`/`weighted`/`tiered`；`book_meta` → `doc_kind`/`subject`；`doc_kind=dictionary|grammar` 选 `dict-lsj` / `grammar-*`（tier A，`catalogue: lexicon`）。**默认路径与改前逐位相同** |
| 词目查表 | **数据已建（M1，2026-11-23；v2.2 重建 2026-12-14）**：`lexicon.db` **168,159 条目 / 283,115 义项**（LSJ 1940 版 + L&S；释义已 beta→Unicode）；`/v1/lexicon` 按 `chunks.entry_id` 读回整条词目，**v2.2 起返回 `senses[]`（一个 TEI sense 一条，带 `level` 与 `gloss`）与一行 `gloss`**，按 `sense_offset`/`sense_limit`/`sense_chars` 分页；旧字段 `definition` + 字符窗口保留兼容（λόγος 24 KB）。v2.2 同时修正 `sense_text()` 丢 `tail` 的断句 bug（词条正文与 FTS 都缺词），并**按词条键 + 内容去重**（Perseus 拉丁 TEI 把 L&S/1879 收了两份：跳过 51,579 条重复词条；sidecar 对存量库再按"同 source + 正文完全相同"折叠，响应带 `duplicates_hidden`）；**语法两套已入库（M3，2026-11-24）**：A&G 640/642 节（§1–§640；§641–§642 为附录表）+ **Smyth §1–§3048 全量**（3048 节）；两书共用 § 编号，裸 `§N` 返回两者（A&G 在前的入库顺序），`ag=N` / `smyth=N` / `smythp=N` 前缀指定一本；缺库显式降级 `no_lexicon`。**0.3.6（D9）**：词形归一（原始精确 → 折叠+小写+J/I → simplemma lemma（先折叠）→ 无结果时剥 `-que/-ve/-ne` → 形态候选）、去掉 4 字符截断词干、`matched_by` 与交叉引用 `cross_ref`（`laesō→laesus→laedo`、`quid→quis`）；`simplemma` 入核心依赖；`tests/test_lexicon.py` 新增用例 |
| 课程契约 | **框架化（schema v1，2026-11-23）**：`/v1/curriculum` 与 `/v1/curriculum/{lesson_id}` 消费 `SOCRATIC_CURRICULUM` 目录里的课程包；`LEARN`/`REVIEW` 阶段按需开启（`/v1/state/init` 的 `learn`/`review`）；**绑定课即导入 `review_cards`（0.3.2：去重、响应带 `cards:{added,skipped}`）**；引擎不发布课程，内容由第三方按契约提供（见 [CURRICULUM-SCHEMA.md](CURRICULUM-SCHEMA.md)） |
| 测试 | sidecar **476**、plugin 工具 19 + 客户端 9 + 人格 20 + 课程 12 + preset 6、classics-index **20**、socratic-mcp **6** |
| CI | 全绿：`ci.yml` 四组 job + `publish-npm.yml`（tag 触发，OIDC）+ `publish-pypi.yml`（tag 触发，OIDC） |
| 人工评分 | **延后**（用户决定）；仍不能声称人类验证 |

---

## 1. 运行时能力

| 模块 | 状态 | 说明 |
|---|---|---|
| 检索 | 完成 | FTS5（中文二元组）+ BGE-M3 + reranker；v1 0.80–0.82、v2 R@5 0.977；`scope=all` 联邦 |
| 页图 | 完成（可选） | pypdfium2 按需渲染（加锁串行，防 PDFium 线程崩溃）；`SOCRATIC_RENDER=off` 为纯文本模式 |
| 引用核验 | 完成 | 页图（`/v1/pages`）或页内文本比对（`/v1/verify`）；v1 库可用 `document_id`（`source:book`）核对，比对折叠变音符与全半角（`cano`=`canō`） |
| 章回 | 完成 | `classics-index` 产出的 卷/篇/回；`toc` 可存 `state.db` 或 RAG 库 |
| 状态机 | 完成 | 初始化 / 推进 / 判定 / critic；判定忽略变音符与全半角（`canō`=`cano`）；`rubric` 与问题同粒度校验、`expected` 支持 `A\|B` 备选、`answer` 不接受临时改评分键、`asked` 在 TRANSFER 与 **WAIT** 也可用（warnings 后可用工具重发改题，不必改 `state.db`）、粒度警告写入 `state`/`summary`（D10 起警告文案点名分隔符/逗号；见 `review/D7-ANSWER-JUDGE.md`、`D8-DOGFOOD-ROUND2.md`、`D9-DOGFOOD-ROUND3.md`、`D10-DOGFOOD-ROUND4.md`） |
| 学习者模型 | 完成 | BKT + FSRS（`fsrs` 缺省时跳过） |
| 复盘 | 完成 | 判定 100%、错误分类 **86.7%**（留出集）、undetermined 0% |
| 内嵌 UI | 完成 | 引用卡（含 tier / 锚点角色）、引用策略卡、页图、提示级别 |
| 计算后端 | 完成 | 实现已迁到独立包 **calcbox 0.4.0**（PyPI, MIT）；`sidecar/app/compute.py` 只是适配层 |
| DSH 插件 | 完成（已拆包） | `dsh-socratic` 16 工具（含 `lexicon_lookup`、`cards_due`、`card_review`）+ `client.js` 卡片；`dsh-socratic-persona` 章程（16 规则）+ `agent/pre-step` + `llm/stream`；`dsh-socratic-curriculum` 课程层（`glosses` 词义表注入）；`dsh-socratic-preset` 教学 preset（默认 `socratic`，禁用编码 preset 与 Computer Use；见 `review/D9-DOGFOOD-ROUND3.md`、`D10-DOGFOOD-ROUND4.md`） |
| PTC | 条件通过 | 原生 `run_code` 可用；token −2.2%，**不默认** |
| 公开语料 | 完成（首版） | schema v2 + Wikisource/CTS + BGE + OOV 闸门；130 人工题 R@5 0.977 / R@1 0.862 |
| 词法通道 | 完成（含融合） | `/v1/grep`、`/v1/lemma`；已作为 v2 检索的 RRF 列表 |
| 词目查表 | **完成（M1 数据 + M2 分页/提速 + M3 语法数据 + D9 词形归一）** | `/v1/lexicon`（词形→词元→词条；`§N` 小节；`entry_offset`/`entry_limit` 分页）；`lexicon_headwords` 精确索引、不建向量；D9 起长短音/大小写/J-I/后附词/变格形可查，带 `matched_by` 与 `cross_ref`；缺库 → `no_lexicon` |
| 统一检索 | 完成（首版） | `scope=all` 合并、`scope=routed` 路由 |
| 打包 | 完成 | `Dockerfile` / `docker-compose.yml`；跨平台路径见 [PORTABILITY.md](PORTABILITY.md) |

## 2. 关键数字（运行时侧）

| 项 | 值 |
|---|---|
| RAG 库 | chunks **167,192**（tutor 148,261 / answer_key 18,931） |
| 向量 | 148,261 × 1024 fp16，与 ids 对齐 |
| 书目标注 | `book_meta.json` **800 条**；其中 **61 本**有 chunk（14 本 unknown 属正常） |
| 检索质量 | 单语 **0.80–0.82**（< 0.85）、跨语言 **0.667**（< 0.70） |
| 引用泄漏 | L4 0 / 266 |
| 性能 | 检索毫秒级；页图 ~0.2 s/页（150 dpi） |

> 26 本书的 OCR/解析类结论（K5 希腊文 0.709、K6 拉丁 CER 0.128、表格 TEDS 等）随管线迁往 `rag-build`，不在本仓库维护。

## 3. 明确的限制

1. **检索门未过**：单语 0.82、跨语言 0.667，均低于自设门槛；
2. **人工验证为 0**：任何"人类评分"表述都不成立；
3. **数据质量不由本仓库保证**：引用是否准确取决于使用者自建的库；
4. **`answer_key` 过滤器不等同于防泄漏审计**：它只保证学生视图不返回答案键；
5. **公开语料评估仍是小集**：130 人工题 / 7 书 / 331 chunks 的 R@5 0.977，不等于 P1 的 100 问口径；
6. **LLM 只在 OOV 时启用**（默认 `auto`）：已知词表/中国史问题不调；无 key 自动退化为纯词表；
7. **lemma 只支持 v2 干净文本**；v1 仍只有独立 grep；
8. **希腊专项未稳定提升**：lemma/注释页索引均默认关闭；v1 希腊 0.417–0.583；
9. **`book_meta` 只覆盖 `library` 语料**：Steadman/Teubner 的 `book` 是 slug 不是书库路径，查不到就整体不输出 `doc_kind`/`subject`；800 条里 739 本没有 chunk 是正常现象，不是缺漏；
10. **人格包是 profile 级**：`dsh-socratic-persona` 的章程、每步摘要、流改写对**该 profile 的所有会话**生效，**不能按会话切换**。开发用只装工具包的 profile，教学用另装人格包的 profile；
11. **npm 发布走 OIDC**：`publish-npm.yml` 需要与 npm 上 Trusted Publisher 配置的文件名逐字一致；手工 `npm publish` 在启用 "disallow tokens" 后不再可用；
12. **DSH 0.2.2 会深冻结 `llm/stream` 的 options**，`agent/pre-step` 的 decision 也已改为**返回新对象**而不是原地 `unshift`；
13. **DSH 沙箱与本地跑测试**：`tempfile.mkdtemp()` 建的目录带 owner-only DACL，`workspace-write` 下不可写 → 用 `sidecar/tests/_tmp.py`；`node --test` 需 `--test-isolation=none`（默认 spawn 子进程会 `EPERM`）；`git push` 走 SSH 时 git 会 spawn `sh` 建管道，沙箱内失败，需放宽一次权限；
14. **词典数据与两套语法均可用**：`lexicon.db`（M1，2026-11-23）219,738 词条；`/v1/lexicon` 按 `chunks.entry_id` 读回整条词目，长词条按字符窗口分页（M2，2026-11-24：λόγος 24 KB，`entry_offset`/`entry_limit` + `next_offset`；索引命中后单次 ~0.3 ms）；**语法（M3，2026-11-24）**：A&G 640/642 节（§1–§640；§607–629、§639–642 用 Perseus 同一 1903 版补齐，§641–§642 为附录表）+ **Smyth §1–§3048 全量**（Digital Smyth TEI，3048 节，`smythp=N` 锚别名）；两书共用 § 编号，裸 `§N` 返回两者，`ag=N`/`smyth=N`/`smythp=N` 前缀指定一本；插件侧词条卡 UI 已做（dsh-socratic 0.5.2）。
15. **`smythp` 与 `§N` 是两套编号**：语法 locator 的 `section`（§N）与 Perseus `smythp=NNNN` 不互相推导，查 `smythp=` 只按精确键匹配；
16. **按类型定流会改变学生可见内容**：`documents.kind` 一旦填上 `dictionary/grammar/textbook/edition`，学生视图会比只给 `text` 时多出定义/表格/注释等；这是有意的，但部署方必须知道自己开了什么（`/v1/policy` 的 `education` 段可核对）；
17. **项目整体不是生产级**：v1 recall 0.80–0.82 未过门槛、计算后端为 SymPy/SciPy/pint/control（Wolfram/Lean 未装）、人工评分为 0。
18. **词典顶层 `gloss` 仍有坏值/残片**：`metuo`/`metuens`（`nimis ante metutum` / `fin.`）、`Juppiter`（`p`）、`Aeneas`（`gen. sometimes Aeneā`）来自 L&S 文本与启发式截取；0.3.6 以 `cross_ref`、`senses[].text` 与课程 `glosses` 兜底，数据侧 gloss 抽取规则待修（D6 遗留）。同形歧义（`ōrīs` 同时给出 `auris` 与候选 `ora`）需按上下文/书注选择。
19. **`simplemma` 是核心依赖**（0.3.6 起；纯 Python，约 18 MB）：没有它时分类学词条仍会漏（`nūmine`→`numen` 等）；旧的 `pip install .[lemma]` 仍可执行（空别名）。
20. **工具范围靠 `dsh-socratic-preset` 显式收窄**：不装它时，教学 profile 若用默认 `standard` preset，tutor 仍会拿到 `read/grep/pwsh` 等编码工具（dogfood 第三轮里它因此读了 sidecar 源码、改 `state.db`、用 pwsh 调 HTTP）。预设只适合**专用教学 profile**（会禁用 `standard/chat/ptc/minimal/cordis`、`tool-agent-team`/`workspace-dependencies` 及 Computer Use 的 `ui-cua`/`cua-runtime`——后者给非 `ptc` preset 注册 `cua_run_code`，D10 修复）；已有会话保留旧 preset，需开新会话才生效。
21. **已续接/seed 的会话（D10 验证）**：DSH 会给新会话一个新 id（如 `session-e51954f7…`），而教学状态仍在旧 `session_id`（`session-ce511f3f…`）；persona 摘要会提示“未找到本会话的教学状态”，curriculum 块不再注入。Tutor 按规则 12 显式带旧 id 调 `socratic_state`/`socratic_step` 可继续（第四轮 turn 32 实测成功）；会话中途 seed 时课程块缺失仍是待改进项（见 `review/D10-DOGFOOD-ROUND4.md`）。

## 4. 与旧快照的差异

| 旧（2026-11-06） | 新（2026-11-23） |
|---|---|
| npm `dsh-socratic` 0.4.0（单包，含人格） | 0.5.1 工具包 + `dsh-socratic-persona` 0.1.1，**拆包**；OIDC 发布带 provenance |
| 引用策略 M0–M4 | M0–**M5 消费端** + **dict/grammar 规则**（`doc_kind` 选源，tier A，`catalogue: lexicon`） |
| schema v2（`documents` 无 `kind`；stream 四种） | **schema v2.1**：`documents.kind`、stream 扩到十种、`lexicon_headwords` |
| 学生视图只有 `stream='text'` | 按文档 `kind` 定档（字典含 definition/example；教材含 formula/table/code…），`SOCRATIC_STUDENT_STREAMS` 仍可整表覆盖 |
| 测试 264 / 8 | sidecar **383** / plugin **6 + 13** |
| 计算在 `sidecar/app/compute.py` | 迁到 **calcbox 0.4.0**，此处只剩适配层 |
| 未验证 DSH 升级 | 实测 **0.2.2-rc.2 / rc.5**，`engines` 放宽为并集 |
| 无 npm 发布流水线 | `publish-npm.yml`：打 tag 即发布，无长期 token |
| 测试用 `tempfile.mkdtemp()` | `_tmp.py`；插件测试 `--test-isolation=none` |
| 无词目查表 | `/v1/lexicon`（M1 数据 + M2 分页 + M3 A&G 语法 §；`area=grammar` 已可用） |
