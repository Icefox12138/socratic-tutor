# dsh-socratic（教学插件骨架）

把 sidecar 的检索/页图/计算能力接进 DSH 的 Host 插件骨架。
**工具 + 内嵌卡片；教学行为（章程 / 每步摘要 / 流改写）在 [`dsh-socratic-persona`](../plugin-socratic-persona/README.md) 独立包里。状态机/判定/BKT/FSRS/critic 已接 sidecar。**

## 前置

1. **一个符合契约的 RAG 数据库**：库由使用者自建，格式见
   [`docs/RAG-DB-SCHEMA.md`](https://github.com/Icefox12138/socratic-tutor/blob/main/docs/RAG-DB-SCHEMA.md)；
   OCR/切块/向量化不在本仓库。没有库时工具会返回 `no_index`，不会崩。
2. sidecar 已启动：`http://127.0.0.1:8765`
2. DSH profile `tutor`（base + headless）

## 安装

```powershell
cd /path/to/socratic-tutor
dsh plugin --profile tutor add "link:/path/to/socratic-tutor/plugin-socratic"
dsh --profile tutor --dump-config | Select-String socratic
```

开发期必须用 `link:`；`file:` 是复制，改源码不生效。

## 配置

环境变量：

| 变量 | 默认 |
|---|---|
| `SOCRATIC_SIDECAR_URL` | `http://127.0.0.1:8765` |
| `SOCRATIC_TOKEN` | 空（与 sidecar 一致） |

## 人格层：装不装 persona 包

**0.5.0 起，教学行为已拆到独立包 [dsh-socratic-persona](../plugin-socratic-persona/README.md)。**

本包只提供 16 个工具与内嵌卡片，**不注入章程、不加状态摘要、不改写流**。
要教学行为，再装一个包即可：

```powershell
dsh plugin --profile tutor add "link:/path/to/socratic-tutor/plugin-socratic-persona"
```

| 安装 | 效果 |
|---|---|
| 只装本包 | 16 个工具 + 策略卡/徽章，普通助手人格 |
| 本包 + persona | 教学章程、每步状态摘要、引用/泄漏/单问硬拦截 |

0.4.x 的 `persona: false` 配置项已移除——"装不装 persona 包"就是开关。

## 工具

| 工具 | 用途 |
|---|---|
| `kb_search` | 检索 chunks，返回 citation + page_image；希腊命中 `text` 为空、`image_only:true`；可带 `book`+`chapter` 限定章回（扫描本回页图） |
| `chapter_lookup` | 按 `卷3`/`第7回`/标题片段查章回页码范围与页图；给 `page` 反查所在章回 |
| `kb_read` | 按 chunk_id 读取；希腊命中同样只回 citation + 页图 |
| `lexical_search` | grep 精确串 / lemma 词形归并；引文、人名、公式核验 |
| `lexicon_lookup` | 查词典/语法词条（词形→词元→词条）：先查 gloss/首义与 citation；gloss 是参见条目时看 `cross_ref`（或再查其 headword）；查不到返回 `not_found`，不编造释义；`area=grammar` 时 `q` 传 `§N`/`ag=N`/`smyth=N` |
| `cite_verify` | 取页图，返回状态/字节数；带 `quote` 时走 `/v1/verify` 页内文本比对 |
| `compute_math` | SymPy 白名单操作 |
| `ptc_calc` | PTC 试点：Node `vm` 沙箱，代码调 `compute_symbolic/compute_numeric`；`run_code` 名字被 DSH 保留 |
| `socratic_critic` | 多问/泄漏/无引用自检；多问时返回 rewrite |
| `socratic_init` | 初始化侧 sidecar 状态机（ALIGN） |
| `socratic_step` | 推进状态机（confirm_goal/diagnosed/.../answer） |
| `socratic_state` | 读取阶段、提示级别、尝试次数 |
| `socratic_health` | sidecar 健康检查 |
| `review_session` | 复盘当前会话：逐条判定、8 类错误、归因、复练卡（P3） |
| `cards_due` | 取到期复习卡（FSRS 队列）：`GET /v1/cards/due?limit=`（1–50，默认 20），返回 `cards[]`（id/term/definition/lang/due/reps/lapses）；空队列 `ok:true` + 提示 |
| `card_review` | 给复习卡评分：`POST /v1/cards/{id}/review`，`rating` 只能是 `again/hard/good/easy`；返回下次到期 `due` 与 `reps/lapses`；404/400 给出可操作 hint |

引用卡：希腊命中显示页图；扫描本章回命中（`lang="page"`）显示章回缩略图 + 「打开章回」深链。

REVIEW 阶段：先用 `cards_due` 取到期卡、逐张提问，学生作答后用 `card_review` 评分——不需要用 `pwsh` 调 HTTP，也不需要读 sidecar 源码。

`view` 只允许 `student|tutor`；`answer_key` 由 sidecar 拒绝。

## 解耦与降级

- 传输层在 `lib/transport.js`（baseUrl / token / sessionId / 探测 / 降级），领域代码只 import 它；
- 每个工具执行前探测 `/health`（缓存 5 s）：不可达时返回 `{"ok":false,"error":"sidecar_unreachable",...}`，不抛异常；
  `socratic_health` 例外，永远执行并报 `reachable:false`；
- 与 sidecar 的完整边界见 `docs/SIDECAR-CONTRACT.md`（完整端点表，含 policy/channels/curriculum，任何人可据此实现自己的 sidecar）；
- 契约测试：`node --test test/plugin.test.mjs`（不需要真 sidecar；含 `lexicon_lookup` 与 `cards_due`/`card_review` 的请求参数、空结果、404/400 与降级用例）。

## 流式开关

```
SOCRATIC_STREAM=buffer   (默认) 缓冲后改写，再一次性发出——单问/引用/泄漏拦截有效
SOCRATIC_STREAM=stream   逐字透传，只记审计日志（stream_passthrough），不拦截
```

硬拦截需要全文才能判断，所以默认是 buffer；stream 是给演示/关闭章程时用的，**代价是放弃拦截**。注意这不是 HTTP SSE：sidecar 不产生文本，流在 DSH 的 `llm/stream` 钩子里。

## 状态摘要（`agent/pre-step`）

- 签名实测：`(info, next)`；`info` 含 `messages/turn/step/signal/agent`；`next()` 返回 `{kind:'enter', messages}`。
- 每步向 sidecar 查询 `GET /v1/state/{session}`，把返回的 `summary` 插入一条 `runtime-context`：
  `【状态摘要】阶段=…；概念=…；提示=…；尝试=…；已揭示=…。`
- 状态由 sidecar 的确定性状态机维护，**已持久化到 `sidecar/state.db`**；重启不丢。
- 实测：`socratic_init` + `socratic_step(confirm_goal)` 后，下一步摘要为 `阶段=DIAGNOSE`，模型据此诊断。

## 试跑

```powershell
$env:DEEPSEEK_API_KEY=(Get-Content '/path/to/deepseek API key.txt' -Raw).Trim()
dsh --profile tutor headless "先用 kb_search 搜『微分』，报告第一条 citation；再用 cite_verify 核验它。"
```

## 硬拦截（`llm/stream`）

- 插件监听 DSH `llm/stream`，缓冲纯文本流，依次做**引用处理 → leak 处理 → 单问重写**；
- 有 `tool-call` 的流原样放行，避免破坏工具调用；
- 代价：**纯文本回复失去逐字流式**（等流结束再发）；
- 关闭单问：`SOCRATIC_HARD_REWRITE=0`；
- 引用模式：`SOCRATIC_CITATION_MODE=soften|mark|off`（默认 soften）；
- leak 模式：`SOCRATIC_LEAK_MODE=soften|mark|off`（默认 soften；L4+ 放行）。
- 实测：模型被要求问两个问题，210 字 → 209 字，最终只剩一个问句；无引用事实句被替换为“未核验”。

## 内嵌教学台（DSH Web）

- 包声明 `dsh.client`（`platform: web`）与 `exports["./client"]`；
- `client.js` 在 `conversation.composer.dock` 注册折叠面板：阶段/提示/掌握度/最近引用/页图；
- 同槽位还有**词条卡**（order 220）：输入词形或 `§N` 查 `/v1/lexicon`，显示 headword/POS/lemma/释义与层级徽章；变格形、带/不带长音符、`-que/-ve` 结尾都可直接查；词条若是参见条目（`cross_ref`）会显示「参见：…」，点击即可跳到目标词条；长词条按字符窗口分页（`更多 1200/24481`）；引用行上的「词条 ↗」直接从 locator 跳到对应词条；
- 在 `conversation.chat.turnTail` 注册**按回合引用卡**：`turn` 过滤 `/v1/citations`；
- 安装到 **web** profile 后，刷新 GUI 生效：

```powershell
dsh plugin --profile web add "link:/path/to/socratic-tutor/plugin-socratic"
```

- 侧边栏“新会话”进入对话后，composer 下方出现“教学台”。

## 已知缺口

- `locale/*.json` 与 `icon` 导出未做（Plugin Manager 显示元数据）；
- PTC 的 `vm` 超时不覆盖异步等待；
- 引用层级/重排由 sidecar 负责，插件只透传。
